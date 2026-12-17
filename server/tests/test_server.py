"""Tests for Unbug server.

Run from the server folder:

    python3 -m unittest discover -s tests -v
"""

import contextlib
import hashlib
import http.client
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import io
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = SERVER_DIR.parent / "skills"
sys.path.insert(0, str(SERVER_DIR))

import locales  # noqa: E402
import server as ps  # noqa: E402

SECRET = "TOP-SECRET-DO-NOT-SERVE"
ALPHA_MD = '---\nname: alpha\ndescription: "First test skill."\n---\n\n# Alpha\n\nALPHA BODY\n'
BETA_MD = (
    "---\nname: beta\ndescription: >\n  Second skill,\n  folded over two lines.\nlicense: MIT\n"
    "metadata:\n  author: someone\n---\nBETA BODY\n"
)

# The request log is noise in test output.
ps.Handler.log_request = lambda self, *args, **kwargs: None


def make_fixture(tmp: Path) -> Path:
    """A skills folder with good skills, ignored folders and things that must never be served."""
    (tmp / "secret.txt").write_text(SECRET)
    skills = tmp / "skills"
    alpha = skills / "alpha"
    (alpha / "references").mkdir(parents=True)
    (alpha / "SKILL.md").write_text(ALPHA_MD)
    (alpha / "references" / "notes.md").write_text("ALPHA NOTES\n")
    (alpha / "logo.bin").write_bytes(b"\xff\xfe\x00\x01binary")
    (alpha / ".hidden").write_text(SECRET)
    (alpha / ".git").mkdir()
    (alpha / ".git" / "config").write_text(SECRET)
    (alpha / "big.bin").write_bytes(b"0" * (ps.MAX_FILE_BYTES + 1))
    with contextlib.suppress(OSError, NotImplementedError):
        os.symlink(tmp / "secret.txt", alpha / "link.txt")
        os.symlink(tmp, alpha / "linkdir")
    beta = skills / "beta"
    beta.mkdir()
    (beta / "SKILL.md").write_text(BETA_MD)
    for ignored in ("_template", "Bad_Name"):
        (skills / ignored).mkdir()
        (skills / ignored / "SKILL.md").write_text("---\nname: x\ndescription: ignored\n---\nIGNORED BODY\n")
    (skills / "nomd").mkdir()
    (skills / "loose-file.md").write_text("not a skill\n")
    return skills


class Running:
    """A server on a free local port, for the length of a test class."""

    def __init__(self, skills_dir: Path, **options) -> None:
        self.cfg = ps.Config(skills_dir=skills_dir, cache_seconds=0, **options)
        self.server = ps.Server(("127.0.0.1", 0), self.cfg)
        self.port = self.server.server_address[1]
        self.base = "http://127.0.0.1:%d" % self.port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def request(self, method, path, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def get(self, path, headers=None):
        status, response_headers, body = self.request("GET", path, headers)
        return status, response_headers, body.decode("utf-8", "replace")

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="unbug-server-test-"))
        cls.skills = make_fixture(cls.tmp)
        cls.srv = Running(cls.skills)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # -- the flow an agent follows

    def test_index_lists_valid_skills_only(self):
        status, headers, body = self.srv.get("/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/plain"))
        self.assertIn("## Skills (2)", body)
        self.assertIn("1. alpha", body)
        self.assertIn("First test skill.", body)
        self.assertIn("2. beta", body)
        self.assertIn("Second skill, folded over two lines.", body)
        self.assertIn(self.srv.base + "/s/alpha", body)
        for absent in ("_template", "Bad_Name", "nomd", "loose-file", "IGNORED"):
            self.assertNotIn(absent, body)

    def test_index_tells_the_agent_to_ask_first(self):
        _, _, body = self.srv.get("/")
        self.assertIn("ask which skill to run", body)
        self.assertIn("Do not choose for them", body)
        self.assertIn("curl -fsSL", body)

    def test_skill_returns_body_without_frontmatter(self):
        status, headers, body = self.srv.get("/s/alpha")
        self.assertEqual(status, 200)
        self.assertIn("ALPHA BODY", body)
        self.assertIn("# Skill: alpha", body)
        self.assertNotIn("description:", body)
        self.assertEqual(headers["X-Skill-SHA256"], hashlib.sha256(ALPHA_MD.encode()).hexdigest())

    def test_skill_lists_only_safe_supporting_files(self):
        _, _, body = self.srv.get("/s/alpha")
        notes_sha = hashlib.sha256(b"ALPHA NOTES\n").hexdigest()[:16]
        self.assertIn("%s/s/alpha/references/notes.md (sha256 %s)" % (self.srv.base, notes_sha), body)
        self.assertIn(self.srv.base + "/s/alpha/logo.bin", body)
        for absent in (".hidden", ".git", "link.txt", "linkdir", "big.bin", "secret.txt"):
            self.assertNotIn(absent, body)

    def test_short_alias_and_trailing_slash(self):
        expected = self.srv.get("/s/alpha")[2]
        self.assertEqual(self.srv.get("/alpha")[2], expected)
        self.assertEqual(self.srv.get("/s/alpha/")[2], expected)
        self.assertEqual(self.srv.get("/s/alpha?x=1")[2], expected)

    def test_raw_skill_file_and_supporting_files(self):
        status, _, body = self.srv.get("/s/alpha/SKILL.md")
        self.assertEqual((status, body), (200, ALPHA_MD))
        status, notes_headers, body = self.srv.get("/s/alpha/references/notes.md")
        self.assertEqual((status, body), (200, "ALPHA NOTES\n"))
        self.assertIn("Content-Digest", notes_headers)
        status, headers, raw = self.srv.request("GET", "/s/alpha/logo.bin")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/octet-stream")
        self.assertEqual(raw, b"\xff\xfe\x00\x01binary")

    def test_page_asks_for_no_installation(self):
        _, _, body = self.srv.get("/")
        self.assertIn("Nothing has to be installed or saved", body)
        for absent in ("bootstrap", "tar.gz", "index.json", "global instructions", "Native install"):
            self.assertNotIn(absent, body)
        for gone in ("/bootstrap", "/index.json", "/s/alpha.tar.gz"):
            self.assertEqual(self.srv.get(gone)[0], 404)

    def test_health_and_robots(self):
        self.assertEqual(self.srv.get("/healthz")[::2], (200, "ok\n"))
        status, headers, body = self.srv.get("/robots.txt")
        self.assertIn("Allow: /", body)
        self.assertIn("noindex", headers["X-Robots-Tag"])

    def test_new_skill_appears_without_restart(self):
        gamma = self.skills / "gamma"
        gamma.mkdir()
        (gamma / "SKILL.md").write_text("---\nname: gamma\ndescription: Added later.\n---\nGAMMA BODY\n")
        try:
            self.assertIn("3. gamma", self.srv.get("/")[2])
            self.assertIn("GAMMA BODY", self.srv.get("/s/gamma")[2])
        finally:
            shutil.rmtree(gamma)
        self.assertEqual(self.srv.get("/s/gamma")[0], 404)

    # -- things that must never work

    def test_path_traversal_and_hidden_files_are_refused(self):
        attempts = [
            "/s/alpha/../../secret.txt",
            "/s/alpha/%2e%2e/%2e%2e/secret.txt",
            "/s/alpha/..%2f..%2fsecret.txt",
            "/s/alpha/%2e%2e%2f%2e%2e%2fsecret.txt",
            "/s/alpha/references/../../../secret.txt",
            "/s/alpha/....//....//secret.txt",
            "/s/alpha/..%5c..%5csecret.txt",
            "/s/../secret.txt",
            "/s/%2e%2e/secret.txt",
            "/../secret.txt",
            "/%2e%2e/secret.txt",
            "/s/alpha/.hidden",
            "/s/alpha/.git/config",
            "/s/alpha/link.txt",
            "/s/alpha/linkdir/secret.txt",
            "/s/alpha//etc/passwd",
            "/s/alpha/%2fetc%2fpasswd",
            "/s/alpha/%00",
            "/s/alpha/SKILL.md%00.txt",
            "/s/_template",
            "/s/_template/SKILL.md",
            "/s/Bad_Name",
            "/s/nomd",
            "/s/",
            "/s",
            "/loose-file.md",
            "//s/alpha/../../secret.txt",
        ]
        for path in attempts:
            with self.subTest(path=path):
                status, _, body = self.srv.get(path)
                self.assertIn(status, (400, 404), "%s answered %s" % (path, status))
                self.assertNotIn(SECRET, body)
                self.assertNotIn("root:", body)
                self.assertNotIn("IGNORED BODY", body)

    def test_absolute_uri_request_target_is_refused(self):
        status, _, body = self.srv.get("http://evil.example/s/alpha")
        self.assertEqual(status, 400)

    def test_oversized_file_and_long_path(self):
        self.assertEqual(self.srv.get("/s/alpha/big.bin")[0], 413)
        self.assertEqual(self.srv.get("/" + "a" * 600)[0], 414)

    def test_write_methods_are_refused(self):
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            with self.subTest(method=method):
                status, headers, _ = self.srv.request(method, "/s/alpha", body=b"x=1")
                self.assertEqual(status, 405)
                self.assertEqual(headers["Allow"], "GET, HEAD")
        self.assertEqual(ALPHA_MD, (self.skills / "alpha" / "SKILL.md").read_text())

    def test_head_has_headers_and_no_body(self):
        status, headers, body = self.srv.request("HEAD", "/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["Content-Length"]), 100)

    def test_security_headers_and_connection_close(self):
        _, headers, _ = self.srv.get("/s/alpha")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Server"], "unbug")
        self.assertEqual(headers["Connection"], "close")
        self.assertNotIn("Strict-Transport-Security", headers)

    def test_hostile_host_header_cannot_poison_links(self):
        _, _, body = self.srv.get("/", {"Host": "evil.example/x?y=<script>"})
        self.assertNotIn("evil.example", body)
        self.assertIn(self.srv.base + "/s/alpha", body)

    def test_forwarded_proto_makes_https_links(self):
        _, _, body = self.srv.get("/", {"Host": "unbug.tech", "X-Forwarded-Proto": "https"})
        self.assertIn("https://unbug.tech/s/alpha", body)


class PublicUrlTest(unittest.TestCase):
    def test_public_url_wins_over_request_headers_and_sets_hsts(self):
        tmp = Path(tempfile.mkdtemp(prefix="unbug-server-test-"))
        srv = Running(make_fixture(tmp), public_url="https://unbug.tech")
        try:
            _, headers, body = srv.get("/", {"Host": "attacker.example"})
            self.assertIn("# unbug.tech: personal skill server", body)
            self.assertIn("https://unbug.tech/s/alpha", body)
            self.assertIn('"use unbug.tech/NAME"', body)
            self.assertNotIn("attacker.example", body)
            self.assertEqual(headers["Strict-Transport-Security"], "max-age=31536000; includeSubDomains")
        finally:
            srv.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_require_public_url_rejects_empty_public_url(self):
        env = dict(os.environ, REQUIRE_PUBLIC_URL="1")
        env.pop("PUBLIC_URL", None)
        result = subprocess.run(
            [sys.executable, str(SERVER_DIR / "server.py"), "--check"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            env=env,
            timeout=20,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PUBLIC_URL is required", result.stderr)


class SymlinkScanTest(unittest.TestCase):
    def test_scan_rejects_symlinked_skill_dir_and_symlinked_skill_md(self):
        tmp = Path(tempfile.mkdtemp(prefix="unbug-symlink-test-"))
        try:
            outside_dir = tmp / "outside-skill"
            outside_dir.mkdir()
            (outside_dir / "SKILL.md").write_text("---\nname: evil-dir\ndescription: x\n---\nEVIL\n")
            outside_md = tmp / "outside.md"
            outside_md.write_text("---\nname: evil-md\ndescription: x\n---\nEVIL\n")

            skills = tmp / "skills"
            skills.mkdir()
            bad_md_skill = skills / "evil-md"
            bad_md_skill.mkdir()

            try:
                os.symlink(outside_dir, skills / "evil-dir")
                os.symlink(outside_md, bad_md_skill / "SKILL.md")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unsupported on this filesystem")

            found, problems = ps.scan(skills)
            self.assertEqual(found, {})
            self.assertTrue(any("evil-dir" in p for p in problems))
            self.assertTrue(any("evil-md" in p for p in problems))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TokenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="unbug-server-test-"))
        cls.srv = Running(make_fixture(cls.tmp), token="s3cret-token")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_requests_without_the_token_are_refused(self):
        for path in ("/", "/s/alpha", "/alpha", "/s/alpha/SKILL.md", "/s/alpha/references/notes.md"):
            with self.subTest(path=path):
                status, headers, body = self.srv.get(path)
                self.assertEqual(status, 401)
                self.assertIn("Bearer", headers["WWW-Authenticate"])
                self.assertNotIn("ALPHA", body)
        for wrong in ("Bearer nope", "Bearer", "Basic s3cret-token", "s3cret-token", "Bearer s3cret-token-x"):
            with self.subTest(header=wrong):
                self.assertEqual(self.srv.get("/", {"Authorization": wrong})[0], 401)

    def test_requests_with_the_token_work(self):
        auth = {"Authorization": "Bearer s3cret-token"}
        status, _, body = self.srv.get("/", auth)
        self.assertEqual(status, 200)
        self.assertIn('-H "Authorization: Bearer $PROMPT_SERVER_TOKEN"', body)
        self.assertNotIn("s3cret-token", body)
        self.assertIn("ALPHA BODY", self.srv.get("/s/alpha", auth)[2])

    def test_health_stays_open(self):
        self.assertEqual(self.srv.get("/healthz")[0], 200)


class ParserTest(unittest.TestCase):
    def test_plain_and_quoted_values(self):
        meta, body = ps.parse_frontmatter("---\nname: a\ndescription: 'Does: things'\n---\n\nBody\n")
        self.assertEqual(meta, {"name": "a", "description": "Does: things"})
        self.assertEqual(body, "Body\n")

    def test_folded_and_literal_blocks(self):
        meta, _ = ps.parse_frontmatter("---\na: >-\n  one\n  two\nb: |\n  x\n  y\nc: last\n---\nBody\n")
        self.assertEqual(meta, {"a": "one two", "b": "x\ny", "c": "last"})

    def test_nested_yaml_is_ignored_not_fatal(self):
        meta, body = ps.parse_frontmatter(BETA_MD)
        self.assertEqual(meta["name"], "beta")
        self.assertEqual(meta["license"], "MIT")
        self.assertNotIn("author", meta)
        self.assertEqual(body, "BETA BODY\n")

    def test_no_frontmatter_or_unclosed_frontmatter(self):
        self.assertEqual(ps.parse_frontmatter("Just text\n"), ({}, "Just text\n"))
        self.assertEqual(ps.parse_frontmatter("---\nname: a\nBody\n")[0], {})

    def test_bom_and_windows_newlines(self):
        meta, body = ps.parse_frontmatter("﻿---\r\nname: a\r\ndescription: d\r\n---\r\nBody\r\n")
        self.assertEqual(meta, {"name": "a", "description": "d"})
        self.assertEqual(body, "Body\n")


class CheckTest(unittest.TestCase):
    def run_check(self, skills_dir: Path):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = ps.check(ps.Config(skills_dir=skills_dir))
        return code, output.getvalue()

    def test_check_reports_problems(self):
        tmp = Path(tempfile.mkdtemp(prefix="unbug-server-test-"))
        try:
            code, output = self.run_check(make_fixture(tmp))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(code, 1)
        self.assertIn("ok    alpha", output)
        self.assertIn("Bad_Name: skipped", output)
        self.assertIn("nomd: skipped", output)
        self.assertNotIn("_template", output)

    def test_missing_folder_is_reported_not_fatal(self):
        code, output = self.run_check(Path("/nonexistent/skills"))
        self.assertEqual(code, 1)
        self.assertIn("cannot read", output)


class FreePortTest(unittest.TestCase):
    def run_server(self, *args, **env):
        environment = dict(os.environ, **env)
        return subprocess.run(
            [sys.executable, str(SERVER_DIR / "server.py")] + list(args),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            env=environment,
            timeout=20,
        )

    def test_prefers_the_given_port_when_it_is_free(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        self.assertEqual(ps.free_port(port), port)

    def test_picks_another_port_when_the_preferred_one_is_taken(self):
        busy = socket.socket()
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        try:
            taken = busy.getsockname()[1]
            chosen = ps.free_port(taken)
            self.assertNotEqual(chosen, taken)
            check = socket.socket()
            check.bind(("127.0.0.1", chosen))
            check.close()
            # the command line does the same, and a busy port is a clear error, not a traceback
            result = self.run_server("--free-port", PORT=str(taken))
            self.assertEqual(result.returncode, 0)
            self.assertNotEqual(int(result.stdout.strip()), taken)
            result = self.run_server(PORT=str(taken))
            self.assertEqual(result.returncode, 1)
            self.assertIn("--free-port", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        finally:
            busy.close()


class PackagedSkillsTest(unittest.TestCase):
    """The skills shipped in this repository must be valid Agent Skills."""

    def test_packaged_skills_are_clean(self):
        skills, problems = ps.scan(SKILLS_DIR)
        self.assertEqual(problems, [])
        self.assertIn("prove-and-prune", skills)
        self.assertNotIn("_template", skills)

    def test_packaged_skills_follow_the_format(self):
        for folder in sorted(SKILLS_DIR.iterdir()):
            if not folder.is_dir():
                continue
            with self.subTest(skill=folder.name):
                meta, body = ps.parse_frontmatter((folder / "SKILL.md").read_text(encoding="utf-8"))
                self.assertRegex(meta["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
                self.assertLessEqual(len(meta["name"]), 64)
                self.assertTrue(0 < len(meta["description"]) <= 1024)
                self.assertTrue(body.strip())
                if not folder.name.startswith("_"):
                    self.assertEqual(meta["name"], folder.name)

    def test_master_optimizer_keeps_its_phases(self):
        body = ps.scan(SKILLS_DIR)[0]["prove-and-prune"].body
        for marker in ("0. BASELINE", "1. AUDIT", "9. REPEAT", "LEDGER.md", "TLC", "not verified"):
            self.assertIn(marker, body)


class NegotiationAndSiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="unbug-site-test-"))
        cls.skills = make_fixture(cls.tmp)
        cls.srv = Running(cls.skills)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_default_root_matches_llms_txt_byte_for_byte(self):
        st_root, h_root, raw_root = self.srv.request("GET", "/")
        st_llms, h_llms, raw_llms = self.srv.request("GET", "/llms.txt")
        self.assertEqual((st_root, st_llms), (200, 200))
        self.assertTrue(h_root["Content-Type"].startswith("text/plain"))
        self.assertTrue(h_llms["Content-Type"].startswith("text/plain"))
        self.assertEqual(hashlib.sha256(raw_root).hexdigest(), hashlib.sha256(raw_llms).hexdigest())
        self.assertIn("Content-Digest", h_llms)

    def test_browser_accept_gets_html_with_seam_and_alternate_link(self):
        status, headers, body = self.srv.get(
            "/",
            {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn('rel="alternate"', headers["Link"])
        self.assertIn("script-src 'self'", headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn("seam-agent-pre", body)
        self.assertIn('<link rel="alternate" type="text/plain"', body)
        host = self.srv.base.split("//", 1)[1]
        self.assertIn("# " + host, body)
        self.assertIn('data-copy="use %s"' % host, body)
        self.assertNotIn('data-copy="use %s/prove-and-prune"' % host, body)
        self.assertNotIn("X-Robots-Tag", headers)
        self.assertEqual(headers["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertIn("camera=()", headers["Permissions-Policy"])
        self.assertNotIn("style=", body)
        self.assertIn("https://github.com/paulovitin/unbug", body)
        self.assertLess(body.index("prove-and-prune-pipeline.svg"), body.index("unbug-how-it-works.svg"))

    def test_markdown_accept_gets_text_markdown(self):
        status, headers, body = self.srv.get("/", {"Accept": "text/markdown, text/html, */*"})
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/markdown"))
        self.assertIn("sandbox", headers["Content-Security-Policy"])
        self.assertIn("## Skills (2)", body)

    def test_preview_bot_with_wildcard_gets_html_share_tags(self):
        status, headers, body = self.srv.get("/", {"Accept": "*/*", "User-Agent": "Slackbot-LinkExpanding 1.0"})
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertIn('property="og:title"', body)

    def test_raw_query_overrides_html_accept(self):
        status, headers, body = self.srv.get("/?raw=1", {"Accept": "text/html"})
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/plain"))
        self.assertIn("## Skills (2)", body)

    def test_llms_full_contains_all_skills(self):
        status, headers, body = self.srv.get("/llms-full.txt")
        self.assertEqual(status, 200)
        self.assertIn("Content-Digest", headers)
        self.assertIn("ALPHA BODY", body)
        self.assertIn("BETA BODY", body)

    def test_explicit_txt_and_slash_s_stay_plain_text_for_browsers(self):
        browser = {"Accept": "text/html"}
        for path in ("/s/alpha", "/alpha.txt"):
            with self.subTest(path=path):
                status, headers, body = self.srv.get(path, browser)
                self.assertEqual(status, 200)
                self.assertTrue(headers["Content-Type"].startswith("text/plain"))
                self.assertIn("ALPHA BODY", body)

        status, headers, body = self.srv.get("/alpha", browser)
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertNotIn("style=", body)
        self.assertIn("ALPHA BODY", body)

    def test_static_and_assets_are_served_and_traversal_blocked(self):
        self.assertEqual(self.srv.get("/static/site.css")[0], 200)
        self.assertEqual(self.srv.get("/static/site.js")[0], 200)
        st_png, h_png, _ = self.srv.request("GET", "/assets/unbug-how-it-works.png")
        self.assertEqual(st_png, 200)
        self.assertNotIn("unsafe-inline", h_png["Content-Security-Policy"])
        for svg_name in (
            "unbug-how-it-works.svg",
            "prove-and-prune-pipeline.svg",
            "prove-and-prune-six-lenses.svg",
        ):
            with self.subTest(asset=svg_name):
                st, h, body = self.srv.get("/assets/" + svg_name)
                self.assertEqual(st, 200)
                self.assertEqual(h["Content-Type"], "image/svg+xml")
                self.assertIn("script-src 'none'", h["Content-Security-Policy"])
                self.assertIn("style-src 'unsafe-inline'", h["Content-Security-Policy"])
                self.assertIn("<svg", body)
        for bad in ("/static/../server.py", "/static/%2e%2e/server.py", "/assets/../README.md"):
            self.assertEqual(self.srv.get(bad)[0], 404)

    def test_mobile_adaptation_markup_and_assets(self):
        browser = {"Accept": "text/html"}
        for path in ("/", "/alpha"):
            with self.subTest(path=path):
                status, _, body = self.srv.get(path, browser)
                self.assertEqual(status, 200)
                self.assertIn("viewport-fit=cover", body)
                self.assertIn('name="theme-color"', body)
                self.assertLess(body.index("</nav>"), body.index('class="lang-trigger"'))
        _, _, home = self.srv.get("/", browser)
        self.assertIn('class="seam-shell"', home)

        st_css, _, css = self.srv.get("/static/site.css")
        self.assertEqual(st_css, 200)
        self.assertIn("safe-area-inset-bottom", css)
        self.assertIn("@media (pointer: coarse)", css)
        self.assertIn('[aria-pressed="true"]', css)
        self.assertNotIn("!important", css)


class LocalizationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="unbug-i18n-test-"))
        cls.srv = Running(make_fixture(cls.tmp))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.srv.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_all_ten_locales_pass_validation_and_render(self):
        locales.validate_locales()
        self.assertEqual(len(locales.LANG_ORDER), 10)
        for code in locales.LANG_ORDER:
            with self.subTest(lang=code):
                status, headers, body = self.srv.get("/%s/" % code, {"Accept": "text/html"})
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Language"], code)
                self.assertIn("unbug_lang=%s" % code, headers["Set-Cookie"])
                self.assertIn("HttpOnly", headers["Set-Cookie"])
                self.assertIn('lang="%s"' % code, body)
                expected_dir = "rtl" if code == "ar" else "ltr"
                self.assertIn('dir="%s"' % expected_dir, body)
                self.assertNotIn("style=", body)

    def test_accept_language_negotiates_in_place_without_redirect(self):
        status, headers, body = self.srv.get(
            "/",
            {"Accept": "text/html", "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Language"], "pt")
        self.assertIn('lang="pt"', body)

        status, headers, body = self.srv.get(
            "/",
            {"Accept": "text/html", "Cookie": "unbug_lang=ar", "Accept-Language": "en-US"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Language"], "ar")
        self.assertIn('dir="rtl"', body)

    def test_forwarded_https_adds_secure_flag_to_lang_cookie(self):
        status, headers, _ = self.srv.get(
            "/pt/",
            {"Accept": "text/html", "Host": "unbug.tech", "X-Forwarded-Proto": "https"},
        )
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("; Secure", headers["Set-Cookie"])


if __name__ == "__main__":
    unittest.main()
