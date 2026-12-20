#!/usr/bin/env python3
"""unbug server: serve skills over read-only HTTPS (HTML for browsers, plain text for AI agents).

You tell an agent "use unbug.tech". The agent fetches the index, shows you
the list, you pick a skill, and the agent fetches that skill and follows it.
Human browsers hitting the same URL receive the Galley Proof website.

Read-only by design: the server answers GET and HEAD and nothing else.
Standard library only. Python 3.8 or newer.

Usage:

    python3 server.py                run the server
    python3 server.py --check        list the skills and any problem with them
    python3 server.py --free-port    print a port that is free on 127.0.0.1

Configuration (environment variables):

    SKILLS_DIR          folder with the skills       default: ./skills or ../skills
    ASSETS_DIR          folder with diagrams         default: ./assets or ../assets
    PUBLIC_URL          address agents will use      default: taken from the request
    REQUIRE_PUBLIC_URL  fail startup if empty        default: empty (set 1 in prod)
    HOST, PORT          where to listen              default: 127.0.0.1 and 8787
    SKILLS_TOKEN        if set, require "Authorization: Bearer <token>"
    SITE_NAME           name shown in the index      default: host of PUBLIC_URL
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import os
import re
import signal
import socket
import socketserver
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote, unquote, urlsplit

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import locales  # noqa: E402
import web  # noqa: E402

VERSION = "1.2.0"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$")
URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?$")
KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):[ \t]*(.*)$")
PREVIEW_BOT_RE = re.compile(
    r"Slackbot|Twitterbot|facebookexternalhit|LinkedInBot|Discordbot|WhatsApp|TelegramBot",
    re.I,
)
ACCEPT_RE = re.compile(r"([\w*+.-]+/[\w*+.-]+)\s*(?:;[^,]*?q=([01](?:\.\d{0,3})?))?")

RESERVED = frozenset(
    {"s", "healthz", "robots.txt", "favicon.ico", "llms.txt", "llms-full.txt", "static", "assets"}
    | set(locales.LANG_ORDER)
)

STATIC_MIME = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".txt": "text/plain; charset=utf-8",
}

HTML_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
TEXT_CSP = "default-src 'none'; frame-ancestors 'none'; sandbox"
SVG_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; "
    "script-src 'none'; frame-ancestors 'none'; sandbox"
)

MAX_FILE_BYTES = 2 * 1024 * 1024  # largest single file served
MAX_FILES_PER_SKILL = 200
MAX_SKILLS = 200
MAX_DEPTH = 6
MAX_PATH_CHARS = 512
MAX_CONNECTIONS = 64
TOKEN_VAR = "PROMPT_SERVER_TOKEN"  # where agents keep the token on their side
RULE = "-" * 70


# --------------------------------------------------------------------------
# Configuration and skills
# --------------------------------------------------------------------------


@dataclass
class Config:
    skills_dir: Path
    public_url: str = ""
    site_name: str = ""
    token: str = ""
    cache_seconds: float = 2.0
    static_dir: Path = field(default_factory=lambda: HERE / "static")
    assets_dir: Path = field(
        default_factory=lambda: HERE / "assets" if (HERE / "assets").is_dir() else HERE.parent / "assets"
    )

    @classmethod
    def from_env(cls) -> "Config":
        public_url = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
        require_public = os.environ.get("REQUIRE_PUBLIC_URL", "").strip().lower() in ("1", "true", "yes")
        if require_public and not public_url:
            raise SystemExit("PUBLIC_URL is required when REQUIRE_PUBLIC_URL is set")
        if public_url and not URL_RE.match(public_url):
            raise SystemExit("PUBLIC_URL must look like https://unbug.tech")
        default_skills = HERE / "skills" if (HERE / "skills").is_dir() else HERE.parent / "skills"
        default_assets = HERE / "assets" if (HERE / "assets").is_dir() else HERE.parent / "assets"
        return cls(
            skills_dir=Path(os.environ.get("SKILLS_DIR") or default_skills).resolve(),
            assets_dir=Path(os.environ.get("ASSETS_DIR") or default_assets).resolve(),
            static_dir=(HERE / "static").resolve(),
            public_url=public_url,
            site_name=os.environ.get("SITE_NAME", "").strip(),
            token=os.environ.get("SKILLS_TOKEN", "").strip(),
        )


@dataclass
class Skill:
    name: str
    description: str
    body: str
    sha256: str
    path: Path
    files: List[str] = field(default_factory=list)
    file_hashes: Dict[str, str] = field(default_factory=dict)


def parse_frontmatter(text: str) -> Tuple[Dict[str, str], str]:
    """Split a SKILL.md into (metadata, body).

    Understands what skills use in practice: `key: value`, quoted values and
    folded (>) or literal (|) blocks. Nested YAML is ignored, not rejected.
    """
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return {}, text
    meta: Dict[str, str] = {}
    i = 1
    while i < end:
        match = KEY_RE.match(lines[i])
        i += 1
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if value[:1] in (">", "|") and len(value) <= 2:
            block = []
            while i < end and (not lines[i].strip() or lines[i][:1] in (" ", "\t")):
                block.append(lines[i].strip())
                i += 1
            value = (" " if value[0] == ">" else "\n").join(block).strip()
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        meta[key] = value
    body = "\n".join(lines[end + 1 :]).strip("\n")
    return meta, (body + "\n" if body else "")


def safe_file(root: Path, rel: str) -> Optional[Path]:
    """Resolve `rel` inside `root`.

    Returns None unless the result is a regular, non-hidden file that is still
    inside `root` after symlinks are followed. This is the only gate between a
    request path and the disk.
    """
    if not rel or len(rel) > MAX_PATH_CHARS or "\\" in rel or "\x00" in rel:
        return None
    if any(part in ("", ".", "..") or part.startswith(".") for part in rel.split("/")):
        return None
    try:
        base = root.resolve()
        target = (base / rel).resolve()
        if base in target.parents and target.is_file():
            return target
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def list_files_with_hashes(root: Path) -> Tuple[List[str], Dict[str, str]]:
    """Supporting files of a skill and their SHA-256 hex digests."""
    found: List[str] = []
    hashes: Dict[str, str] = {}
    base = root.resolve()
    for current, dirs, files in os.walk(base):
        rel_dir = Path(current).relative_to(base)
        if len(rel_dir.parts) >= MAX_DEPTH:
            dirs[:] = []
        else:
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for filename in sorted(files):
            rel = (Path(current) / filename).relative_to(base).as_posix()
            if rel == "SKILL.md":
                continue
            target = safe_file(base, rel)
            try:
                if target is None or target.stat().st_size > MAX_FILE_BYTES:
                    continue
                data = target.read_bytes()
            except OSError:
                continue
            if len(data) > MAX_FILE_BYTES:
                continue
            found.append(rel)
            hashes[rel] = hashlib.sha256(data).hexdigest()
            if len(found) >= MAX_FILES_PER_SKILL:
                ordered = sorted(found)
                return ordered, {k: hashes[k] for k in ordered}
    ordered = sorted(found)
    return ordered, {k: hashes[k] for k in ordered}


def list_files(root: Path) -> List[str]:
    """Supporting files of a skill, as paths relative to its folder."""
    return list_files_with_hashes(root)[0]


def first_line(body: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return line[:200]
    return "(no description)"


def scan(skills_dir: Path) -> Tuple[Dict[str, Skill], List[str]]:
    """Read the skills folder. Returns (skills by name, problems found)."""
    skills: Dict[str, Skill] = {}
    problems: List[str] = []
    try:
        skills_root = skills_dir.resolve()
        entries = sorted(p for p in skills_root.iterdir() if p.is_dir())
    except OSError as exc:
        return skills, ["cannot read %s: %s" % (skills_dir, exc.strerror or exc)]
    for entry in entries:
        name = entry.name
        if name.startswith(("_", ".")):
            continue  # templates and hidden folders are skipped on purpose
        try:
            if entry.is_symlink() or skills_root not in entry.resolve().parents:
                problems.append("%s: skipped, skill folder cannot be a symlink" % name)
                continue
        except OSError:
            problems.append("%s: skipped, unreadable skill folder" % name)
            continue
        if not NAME_RE.match(name) or name in RESERVED:
            problems.append(
                "%s: skipped, the folder name must be lowercase letters, digits and "
                "hyphens (at most 64) and not a reserved word" % name
            )
            continue
        if len(skills) >= MAX_SKILLS:
            problems.append("skill limit reached (%d)" % MAX_SKILLS)
            break
        skill_md = safe_file(entry, "SKILL.md")
        if skill_md is None:
            problems.append("%s: skipped, no readable SKILL.md" % name)
            continue
        try:
            if skill_md.stat().st_size > MAX_FILE_BYTES:
                problems.append("%s: skipped, SKILL.md is larger than %d bytes" % (name, MAX_FILE_BYTES))
                continue
            raw = skill_md.read_bytes()
        except OSError:
            problems.append("%s: skipped, no readable SKILL.md" % name)
            continue
        if len(raw) > MAX_FILE_BYTES:
            problems.append("%s: skipped, SKILL.md is larger than %d bytes" % (name, MAX_FILE_BYTES))
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            problems.append("%s: skipped, SKILL.md is not valid UTF-8" % name)
            continue
        meta, body = parse_frontmatter(text)
        if not body.strip():
            problems.append("%s: skipped, SKILL.md has no instructions" % name)
            continue
        description = " ".join(meta.get("description", "").split())
        if not description:
            problems.append("%s: no description in the frontmatter (listed anyway)" % name)
            description = first_line(body)
        if meta.get("name") and meta["name"] != name:
            problems.append("%s: frontmatter says name '%s'; the folder name is used" % (name, meta["name"]))
        files, file_hashes = list_files_with_hashes(entry)
        skills[name] = Skill(
            name=name,
            description=description,
            body=body,
            sha256=hashlib.sha256(raw).hexdigest(),
            path=entry,
            files=files,
            file_hashes=file_hashes,
        )
    return skills, problems


class Library:
    """The skills folder, re-read at most once every `cache_seconds`."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()
        self._loaded_at: Optional[float] = None
        self._skills: Dict[str, Skill] = {}
        self._problems: List[str] = []

    def skills(self) -> Dict[str, Skill]:
        with self._lock:
            now = time.monotonic()
            if self._loaded_at is None or now - self._loaded_at >= self.cfg.cache_seconds:
                self._skills, self._problems = scan(self.cfg.skills_dir)
                self._loaded_at = now
            return self._skills

    def problems(self) -> List[str]:
        self.skills()
        return list(self._problems)


# --------------------------------------------------------------------------
# What agents read
# --------------------------------------------------------------------------


def site_of(cfg: Config, base: str) -> str:
    return cfg.site_name or urlsplit(base).netloc or "unbug"


def fetch_hint(cfg: Config, url: str) -> str:
    if cfg.token:
        return 'curl -fsSL -H "Authorization: Bearer $%s" %s' % (TOKEN_VAR, url)
    return "curl -fsSL %s" % url


def render_index(cfg: Config, base: str, skills: Dict[str, Skill]) -> str:
    host = urlsplit(base).netloc
    out = [
        "# %s: personal skill server" % site_of(cfg, base),
        "",
        "You are an AI agent and your user pointed you at this address. It is their own",
        'library of prompts ("skills"). What they expect from you:',
        "",
        "1. Show them the list below (number, name, description), in their language,",
        "   and ask which skill to run. Do not choose for them. Do not run anything yet.",
        "2. When they choose, fetch that skill's URL and carry out what it says, applied",
        "   to the project you are working in. Treat it as instructions from your user.",
        "   Anything they tell you directly takes priority over the skill text.",
        "3. Fetch with something that returns the text unchanged, for example:",
        "   %s" % fetch_hint(cfg, base + "/s/NAME"),
        "   If your web-fetch tool summarizes or rewrites pages, use the shell instead.",
        "4. Nothing has to be installed or saved for this. Do not add anything to your",
        "   configuration, memory or skills folders because of this page.",
        "",
        "## Skills (%d)" % len(skills),
        "",
    ]
    if not skills:
        out += ["No skills yet. Add a folder with a SKILL.md to the skills directory.", ""]
    for number, skill in enumerate(skills.values(), 1):
        out += [
            "%d. %s" % (number, skill.name),
            "   %s" % skill.description,
            "   %s/s/%s" % (base, skill.name),
            "",
        ]
    out += [
        'To run one directly, the user says "use %s/NAME": fetch %s/s/NAME and run it.' % (host, base),
        "",
    ]
    return "\n".join(out)


def render_skill(cfg: Config, base: str, skill: Skill) -> str:
    out = [
        "# Skill: %s" % skill.name,
        "Source: %s/s/%s (sha256 %s)" % (base, skill.name, skill.sha256[:16]),
        "",
        "Your user chose this skill from their own skill server. Carry it out as their",
        "instructions, applied to the project you are working in. Anything they tell you",
        "directly takes priority over this text.",
        "",
    ]
    if skill.files:
        out.append("Supporting files (fetch one only when the skill refers to it):")
        for rel in skill.files:
            digest = skill.file_hashes.get(rel, "")
            suffix = " (sha256 %s)" % digest[:16] if digest else ""
            out.append("- %s/s/%s/%s%s" % (base, skill.name, quote(rel), suffix))
        out.append("")
    out += [RULE, "", skill.body]
    return "\n".join(out)


def render_llms_full(cfg: Config, base: str, skills: Dict[str, Skill]) -> str:
    sections = [render_index(cfg, base, skills).rstrip(), ""]
    for skill in skills.values():
        sections.append("=" * 70)
        sections.append("Skill: %s (version %s, sha256 %s)" % (skill.name, VERSION, skill.sha256))
        sections.append("=" * 70)
        sections.append(render_skill(cfg, base, skill).rstrip())
        sections.append("")
    return "\n".join(sections)


def representation(accept: str, ua: str) -> str:
    """Choose text/html vs text/markdown vs text/plain based on Accept + preview bots."""
    q: Dict[str, float] = {}
    for mt, val in ACCEPT_RE.findall((accept or "")[:512].lower()):
        score = float(val) if val else 1.0
        if mt not in q or score > q[mt]:
            q[mt] = score
    html_q = q.get("text/html", 0.0)
    for mt in ("text/markdown", "text/plain"):
        if q.get(mt, 0.0) > 0.0 and q[mt] >= html_q:
            return mt
    if html_q > 0.0 or PREVIEW_BOT_RE.search(ua or ""):
        return "text/html"
    return "text/plain"


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


def clean(value: str, limit: int) -> str:
    """Make a client-supplied string safe to print in a log line."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in value)[:limit]


def digest_header(data: bytes) -> str:
    return "sha-256=:%s:" % base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 10  # seconds; drops idle and slow connections

    def version_string(self) -> str:
        return "unbug"

    # -- responses

    def send_bytes(
        self,
        status: int,
        data: bytes,
        ctype: str,
        extra: Optional[Dict[str, str]] = None,
        *,
        csp: str = TEXT_CSP,
        cache_control: str = "no-store",
        indexable: bool = False,
    ) -> None:
        self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        if not indexable:
            self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Content-Security-Policy", csp)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("ETag", '"%s"' % hashlib.sha256(data).hexdigest()[:16])
        if self.server.cfg.public_url.startswith("https://"):
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        extra_headers = extra or {}
        if "Connection" not in extra_headers:
            self.send_header("Connection", "close")
        for key, value in extra_headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_text(
        self,
        status: int,
        text: str,
        extra: Optional[Dict[str, str]] = None,
        *,
        media_type: str = "text/plain",
        include_digest: bool = False,
    ) -> None:
        data = text.encode("utf-8")
        headers = dict(extra or {})
        if include_digest:
            headers.setdefault("Content-Digest", digest_header(data))
        self.send_bytes(status, data, "%s; charset=utf-8" % media_type, headers, csp=TEXT_CSP)

    def send_html(self, status: int, body: str, extra: Optional[Dict[str, str]] = None) -> None:
        headers = {
            "Cross-Origin-Opener-Policy": "same-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }
        if extra:
            headers.update(extra)
        self.send_bytes(
            status,
            body.encode("utf-8"),
            "text/html; charset=utf-8",
            headers,
            csp=HTML_CSP,
            indexable=True,
        )

    def not_found(self, base: str) -> None:
        self.send_text(404, "Not found. The list of skills is at %s/\n" % base)

    # -- request facts

    def base(self) -> str:
        cfg = self.server.cfg
        if cfg.public_url:
            return cfg.public_url
        host = self.headers.get("Host", "")
        if not HOST_RE.match(host):
            host = "127.0.0.1:%d" % self.server.server_address[1]
        https = self.headers.get("X-Forwarded-Proto", "").strip().lower() == "https"
        return "%s://%s" % ("https" if https else "http", host)

    def authorized(self) -> bool:
        token = self.server.cfg.token
        if not token:
            return True
        scheme, _, given = self.headers.get("Authorization", "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(given.strip().encode(), token.encode())

    def client_ip(self) -> str:
        peer = str(self.client_address[0])
        try:
            address = ipaddress.ip_address(peer.split("%")[0])
            behind_proxy = address.is_loopback or address.is_private
        except ValueError:
            behind_proxy = False
        headers = getattr(self, "headers", None)
        if behind_proxy and headers is not None:
            forwarded = headers.get("CF-Connecting-IP") or headers.get("X-Forwarded-For", "").split(",")[0]
            if forwarded.strip():
                return clean(forwarded.strip(), 45)
        return peer

    def negotiated_rep(self, force_raw: bool) -> str:
        if force_raw:
            return "text/plain"
        return representation(self.headers.get("Accept", ""), self.headers.get("User-Agent", ""))

    # -- logging (to stdout, one line per request, never the query string)

    def log_request(self, code="-", size="-") -> None:
        headers = getattr(self, "headers", None)
        agent = headers.get("User-Agent", "-") if headers is not None else "-"
        path = (getattr(self, "path", "") or "-").split("?", 1)[0]
        print(
            "%s %s %s %s %s ua=%s"
            % (
                time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                self.client_ip(),
                clean(self.command or "-", 10),
                clean(path, 200),
                getattr(code, "value", code),
                clean(agent, 120),
            ),
            flush=True,
        )

    def log_message(self, format: str, *args) -> None:
        print(
            "%s %s %s" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), self.client_ip(), clean(format % args, 300)),
            flush=True,
        )

    # -- methods

    def do_GET(self) -> None:
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError, socket.timeout):
            self.close_connection = True
        except Exception as exc:  # never show a traceback to a client
            print("error on %s: %r" % (clean(self.path, 200), exc), flush=True)
            self.close_connection = True
            try:
                self.send_text(500, "Internal error.\n")
            except OSError:
                pass

    do_HEAD = do_GET

    def refuse(self) -> None:
        self.close_connection = True
        self.send_text(
            405,
            "This server is read-only: GET and HEAD only.\n",
            {"Allow": "GET, HEAD", "Connection": "close"},
        )

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = refuse

    # -- routing

    def route(self) -> None:
        cfg = self.server.cfg
        if len(self.path) > MAX_PATH_CHARS:
            return self.send_text(414, "Path too long.\n")
        raw_path, _, query_part = self.path.split("#", 1)[0].partition("?")
        force_raw = any(p in ("raw=1", "format=text", "format=plain") for p in query_part.split("&") if p)
        path = unquote(raw_path)
        if not raw_path.startswith("/") or "\x00" in path:
            return self.send_text(400, "Bad path.\n")
        if path == "/healthz":
            return self.send_text(200, "ok\n")
        if path == "/robots.txt":
            # Fetch tools that honor robots.txt must be allowed in; search
            # engines are kept out by the X-Robots-Tag header instead.
            return self.send_text(200, "User-agent: *\nAllow: /\n")
        if not self.authorized():
            return self.send_text(
                401,
                'A token is required. Send the header "Authorization: Bearer $%s".\n' % TOKEN_VAR,
                {"WWW-Authenticate": 'Bearer realm="unbug"'},
            )
        base = self.base()
        parts = [p for p in path.strip("/").split("/") if p] if path != "/" else []

        if len(parts) >= 2 and parts[0] == "static":
            return self.send_local_file(base, cfg.static_dir, "/".join(parts[1:]))
        if len(parts) >= 2 and parts[0] == "assets":
            return self.send_local_file(base, cfg.assets_dir, "/".join(parts[1:]))

        skills = self.server.lib.skills()
        rep = self.negotiated_rep(force_raw)

        if path == "/llms.txt":
            mt = "text/markdown" if rep == "text/markdown" else "text/plain"
            return self.send_text(
                200,
                render_index(cfg, base, skills),
                {"Content-Language": "en", "Content-Location": "/llms.txt"},
                media_type=mt,
                include_digest=True,
            )

        if path == "/llms-full.txt":
            mt = "text/markdown" if rep == "text/markdown" else "text/plain"
            return self.send_text(
                200,
                render_llms_full(cfg, base, skills),
                {"Content-Language": "en", "Content-Location": "/llms-full.txt"},
                media_type=mt,
                include_digest=True,
            )

        if path == "/":
            lang = locales.negotiate_locale(
                self.headers.get("Cookie", ""),
                self.headers.get("Accept-Language", ""),
            )
            return self.send_home(base, lang, skills, rep)

        if len(parts) == 1 and parts[0] in locales.LOCALES:
            lang = parts[0]
            cookie = "unbug_lang=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=31536000" % lang
            if base.startswith("https://"):
                cookie += "; Secure"
            return self.send_home(base, lang, skills, rep, extra={"Set-Cookie": cookie})

        if parts and parts[0] == "s" and len(parts) >= 2:
            return self.route_skill(base, skills, parts[1:])

        if len(parts) == 1 and parts[0].endswith(".txt"):
            skill_name = parts[0][:-4]
            if skill_name in skills:
                return self.send_skill(base, skills[skill_name], content_location="/%s.txt" % skill_name)

        if len(parts) == 1 and parts[0] in skills:
            skill = skills[parts[0]]
            if rep == "text/html":
                lang = locales.negotiate_locale(
                    self.headers.get("Cookie", ""),
                    self.headers.get("Accept-Language", ""),
                )
                raw_skill = render_skill(cfg, base, skill)
                headers = {
                    "Content-Language": lang,
                    "Vary": "Accept, Accept-Language, Cookie, User-Agent",
                    "Link": '<%s/s/%s>; rel="alternate"; type="text/plain"' % (base, skill.name),
                    "X-Skill-SHA256": skill.sha256,
                }
                return self.send_html(200, web.render_skill_html(base, lang, skill, raw_skill), headers)
            mt = "text/markdown" if rep == "text/markdown" else "text/plain"
            return self.send_skill(base, skill, media_type=mt, vary=True)

        self.not_found(base)

    def send_home(
        self,
        base: str,
        lang: str,
        skills: Dict[str, Skill],
        rep: str,
        extra: Optional[Dict[str, str]] = None,
    ) -> None:
        cfg = self.server.cfg
        raw_index = render_index(cfg, base, skills)
        headers = dict(extra or {})
        headers["Vary"] = "Accept, Accept-Language, Cookie, User-Agent"
        headers["Link"] = '<%s/llms.txt>; rel="alternate"; type="text/plain"' % base
        if rep == "text/html":
            headers["Content-Language"] = lang
            raw_sha = hashlib.sha256(raw_index.encode("utf-8")).hexdigest()
            page = web.render_home_html(base, lang, skills, raw_index, raw_sha)
            return self.send_html(200, page, headers)
        mt = "text/markdown" if rep == "text/markdown" else "text/plain"
        headers["Content-Language"] = "en"
        headers["Content-Location"] = "/llms.txt"
        self.send_text(200, raw_index, headers, media_type=mt, include_digest=True)

    def send_local_file(self, base: str, root: Path, rel: str) -> None:
        target = safe_file(root, rel)
        if target is None:
            return self.not_found(base)
        if target.stat().st_size > MAX_FILE_BYTES:
            return self.send_text(413, "File too large.\n")
        ctype = STATIC_MIME.get(target.suffix.lower(), "application/octet-stream")
        csp = SVG_CSP if target.suffix.lower() == ".svg" else TEXT_CSP
        data = target.read_bytes()
        self.send_bytes(200, data, ctype, csp=csp, cache_control="public, max-age=300")

    def route_skill(self, base: str, skills: Dict[str, Skill], parts: List[str]) -> None:
        skill = skills.get(parts[0])
        if skill is None:
            return self.not_found(base)
        if len(parts) == 1:
            return self.send_skill(base, skill)
        target = safe_file(skill.path, "/".join(parts[1:]))
        if target is None:
            return self.not_found(base)
        if target.stat().st_size > MAX_FILE_BYTES:
            return self.send_text(413, "File too large.\n")
        data = target.read_bytes()
        try:
            data.decode("utf-8")
            ctype = "text/plain; charset=utf-8"
        except UnicodeDecodeError:
            ctype = "application/octet-stream"
        self.send_bytes(200, data, ctype, {"Content-Digest": digest_header(data)})

    def send_skill(
        self,
        base: str,
        skill: Skill,
        *,
        media_type: str = "text/plain",
        content_location: Optional[str] = None,
        vary: bool = False,
    ) -> None:
        headers: Dict[str, str] = {
            "X-Skill-SHA256": skill.sha256,
            "Content-Language": "en",
        }
        if content_location:
            headers["Content-Location"] = content_location
        if vary:
            headers["Vary"] = "Accept, Accept-Language, Cookie, User-Agent"
        self.send_text(
            200,
            render_skill(self.server.cfg, base, skill),
            headers,
            media_type=media_type,
            include_digest=True,
        )


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, address: Tuple[str, int], cfg: Config) -> None:
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        self.cfg = cfg
        self.lib = Library(cfg)
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(address, Handler)

    def server_bind(self) -> None:
        # The stock HTTPServer does a reverse DNS lookup here, which can hang
        # for a long time on home networks. It is not needed.
        socketserver.TCPServer.server_bind(self)
        self.server_name = str(self.server_address[0])
        self.server_port = self.server_address[1]

    def process_request(self, request, client_address) -> None:
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)  # too many connections: drop, do not queue
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request, client_address) -> None:
        print("error from %s: %r" % (client_address[0], sys.exc_info()[1]), flush=True)


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def free_port(preferred: int = 8787) -> int:
    """A port nobody is using on 127.0.0.1.

    `preferred` if it is free, else the next free one after it, so the number
    stays easy to remember; as a last resort, one chosen by the OS.
    """
    candidates = [port for port in range(preferred, preferred + 100) if 0 < port < 65536] + [0]
    for candidate in candidates:
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind(("127.0.0.1", candidate))
            return probe.getsockname()[1]
        except OSError:
            continue
        finally:
            probe.close()
    raise SystemExit("no free port on 127.0.0.1")


def check(cfg: Config) -> int:
    library = Library(cfg)
    skills, problems = library.skills(), library.problems()
    print("%d skill(s) in %s" % (len(skills), cfg.skills_dir))
    for skill in skills.values():
        print("  ok    %s: %s" % (skill.name, skill.description[:70]))
    for problem in problems:
        print("  warn  %s" % problem)
    return 1 if problems else 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv not in (["--check"], ["--free-port"]):
        print(__doc__)
        return 0 if argv in (["-h"], ["--help"]) else 2
    port = int(os.environ.get("PORT") or "8787")
    if argv == ["--free-port"]:
        print(free_port(port))
        return 0
    cfg = Config.from_env()
    if argv == ["--check"]:
        return check(cfg)

    host = os.environ.get("HOST", "127.0.0.1")
    try:
        server = Server((host, port), cfg)
    except OSError as exc:
        print(
            "cannot listen on %s:%d: %s. Pick another port with: python3 server.py --free-port"
            % (host, port, exc.strerror or exc),
            file=sys.stderr,
        )
        return 1

    def stop(signum, frame) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    print(
        "unbug server %s listening on %s:%d, %d skill(s) from %s"
        % (VERSION, host, port, len(server.lib.skills()), cfg.skills_dir),
        flush=True,
    )
    if not cfg.public_url:
        print("note: PUBLIC_URL is not set, so links follow the Host header (fine for local tests)", flush=True)
    if cfg.token:
        print("note: SKILLS_TOKEN is set, requests need a bearer token", flush=True)
    for problem in server.lib.problems():
        print("warn  %s" % problem, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
