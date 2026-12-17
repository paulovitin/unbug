"""HTML builders for the Unbug Galley Proof website (stdlib only, strict CSP)."""

from __future__ import annotations

import html
from typing import Any, Dict, List
from urllib.parse import quote, urlsplit

import locales

REPO_URL = "https://github.com/paulovitin/unbug"
LICENSE_URL = REPO_URL + "/blob/main/LICENSE"


def _esc(value: str) -> str:
    return html.escape(value, quote=True)


def _hreflang_links(base: str) -> str:
    lines = [
        '  <link rel="alternate" hreflang="%s" href="%s/%s/" />' % (code, _esc(base), code)
        for code in locales.LANG_ORDER
    ]
    lines.append('  <link rel="alternate" hreflang="x-default" href="%s/" />' % _esc(base))
    return "\n".join(lines)


def _lang_menu_items(current_lang: str, base_prefix: str = "") -> str:
    items = []
    for code in locales.LANG_ORDER:
        loc = locales.LOCALES[code]
        current = ' aria-current="true"' if code == current_lang else ""
        items.append(
            '        <li><a href="%s/%s/" hreflang="%s"%s><span>%s</span>'
            '<span class="lang-code">%s</span></a></li>'
            % (base_prefix, code, code, current, _esc(loc["lang_name"]), code)
        )
    return "\n".join(items)


def _masthead(loc: Dict[str, Any], host_label: str, home_href: str) -> str:
    lang = loc["lang"]
    return """<header class="masthead">
  <div class="galley masthead-inner">
    <a class="wordmark" href="{home_href}">{host_label}</a>
    <nav class="masthead-nav" aria-label="Primary">
      <a href="{home_href}#skills">{nav_skills}</a>
      <a href="/llms.txt">{nav_source}</a>
      <a href="{repo_url}" rel="noopener">GitHub</a>
    </nav>
    <button type="button" class="lang-trigger" popovertarget="lang-menu" aria-label="{nav_lang_label}">
      <span>{lang_name}</span>
      <span aria-hidden="true">▾</span>
    </button>
  </div>
  <div id="lang-menu" popover="auto" class="lang-popover">
    <ul class="lang-list">
{menu_items}
    </ul>
  </div>
</header>""".format(
        home_href=_esc(home_href),
        host_label=_esc(host_label),
        nav_skills=_esc(loc["nav_skills"]),
        nav_source=_esc(loc["nav_source"]),
        repo_url=_esc(REPO_URL),
        nav_lang_label=_esc(loc["nav_lang_label"]),
        lang_name=_esc(loc["lang_name"]),
        menu_items=_lang_menu_items(lang),
    )


def _footer(loc: Dict[str, Any]) -> str:
    return """<footer class="site-footer">
  <div class="galley footer-inner">
    <span>unbug.tech</span>
    <div class="footer-links">
      <a href="/llms.txt">{footer_llms}</a>
      <a href="/llms-full.txt">{footer_llms_full}</a>
      <a href="/s/prove-and-prune">{footer_skill}</a>
      <a href="{repo_url}" rel="noopener">GitHub</a>
      <a href="{license_url}" rel="noopener">{footer_license}</a>
    </div>
  </div>
</footer>""".format(
        footer_llms=_esc(loc["footer_llms"]),
        footer_llms_full=_esc(loc["footer_llms_full"]),
        footer_skill=_esc(loc["footer_skill"]),
        repo_url=_esc(REPO_URL),
        license_url=_esc(LICENSE_URL),
        footer_license=_esc(loc["footer_license"]),
    )


def render_home_html(
    base: str,
    lang: str,
    skills: Dict[str, Any],
    raw_index: str,
    raw_index_sha256: str,
) -> str:
    loc = locales.LOCALES[lang]
    host = urlsplit(base).netloc or "unbug.tech"
    byte_len = len(raw_index.encode("utf-8"))
    sha16 = raw_index_sha256[:16]

    featured = skills.get("prove-and-prune")
    featured_sha = featured.sha256[:16] if featured is not None else sha16
    featured_url = "%s/s/prove-and-prune" % base

    cmd_prompt = "use %s" % host
    verify_index_cmd = "curl -fsS %s/ | sha256sum" % base
    verify_skill_cmd = "curl -fsSL %s" % featured_url

    how_steps_html = "\n".join(
        "          <li><strong>%s</strong> — %s</li>" % (_esc(title), _esc(desc))
        for title, desc in loc["how_steps"]
    )

    phase_tabs_html = "\n".join(
        '          <button type="button" class="phase-tab" role="tab" data-index="%d">'
        '<span class="phase-dot" aria-hidden="true">·</span>'
        '<span>%s</span></button>' % (idx, _esc(p["code"]))
        for idx, p in enumerate(loc["phases"])
    )

    phase_fallback_html = "\n".join(
        '        <li data-code="%s" data-tag="%s" data-title="%s" data-summary="%s" data-ledger="%s">'
        "<strong>%s</strong> <code>%s</code> — %s<br/><code>%s</code></li>"
        % (
            _esc(p["code"]),
            _esc(p["en_tag"]),
            _esc(p["title"]),
            _esc(p["summary"]),
            _esc(p["ledger"]),
            _esc(p["title"]),
            _esc(p["en_tag"]),
            _esc(p["summary"]),
            _esc(p["ledger"]),
        )
        for p in loc["phases"]
    )

    lenses_html = "\n".join(
        '          <li><div><span class="lens-title">%s</span>'
        '<span class="lens-en">%s</span></div>'
        '<p class="lens-desc">%s</p></li>'
        % (_esc(item["title"]), _esc(item["en_name"]), _esc(item["desc"]))
        for item in loc["lenses"]
    )

    home_href = "/" if lang == "en" else "/%s/" % lang
    canonical = "%s/" % base if lang == "en" else "%s/%s/" % (base, lang)

    return """<!doctype html>
<html lang="{lang}" dir="{dir}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="theme-color" content="#F8FAFC" />
  <title>{meta_title}</title>
  <meta name="description" content="{meta_desc}" />
  <link rel="canonical" href="{canonical}" />
  <link rel="alternate" type="text/plain" href="{base}/llms.txt" title="LLM plain-text instructions" />
{hreflangs}
  <meta property="og:title" content="{meta_title}" />
  <meta property="og:description" content="{meta_desc}" />
  <meta property="og:type" content="website" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:image" content="{base}/assets/unbug-how-it-works.png" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="stylesheet" href="/static/site.css" />
  <script src="/static/site.js" defer></script>
</head>
<body>
  <a class="skip-link" href="#main-content">{skip_to_content}</a>
{masthead}

  <main id="main-content">
    <div class="seam-shell">
    <section class="seam-stage" data-mode="human" aria-label="{seam_slider_label}">
      <div class="seam-layer seam-human">
        <div class="galley grid-12">
          <div class="seam-human-col">
            <h1 class="hero-h1">{hero_title_before}<bdi dir="ltr" class="hero-domain">{host}</bdi>{hero_title_after}</h1>
            <p class="hero-lead">{hero_lead}</p>
            <div class="cmd-bar">
              <code>{cmd_prompt}</code>
              <button type="button" class="btn" data-copy="{cmd_prompt}" data-copied="{cmd_copied}">{cmd_copy}</button>
            </div>
            <p class="hero-meta">{cmd_compat}</p>
            <div class="hero-links">
              <a href="/s/prove-and-prune">{read_exact_link}</a>
              <a href="#skills">{phases_title}</a>
            </div>
          </div>
        </div>
      </div>

      <div class="seam-layer seam-agent">
        <div class="galley grid-12">
          <div class="seam-agent-col">
            <div class="agent-status">
              <span class="agent-status-ok">GET /llms.txt</span>
              <span id="seam-agent-stats" data-fallback-sha="{sha16}">200 · {byte_len} B · sha256 {sha16}</span>
            </div>
            <div class="seam-agent-pre-wrap">
              <pre id="seam-agent-pre" class="agent-pre">{raw_index}</pre>
            </div>
            <div class="agent-verify">
              <span>{seam_verify_prefix}</span>
              <code>{verify_index_cmd}</code>
            </div>
          </div>
        </div>
      </div>

      <div class="seam-line" aria-hidden="true">
        <div class="seam-handle" title="{seam_slider_label}">◧</div>
      </div>
    </section>

    <div class="seam-controls">
      <div class="galley seam-controls-inner">
        <span class="seam-hint">{seam_hint}</span>
        <div class="seam-slider-wrap">
          <span>{seam_human}</span>
          <input type="range" class="seam-slider" min="8" max="92" value="62" aria-label="{seam_slider_label}" />
          <span>{seam_agent}</span>
        </div>
        <div class="seam-mobile-toggle" role="group" aria-label="{seam_slider_label}">
          <button type="button" class="btn btn-secondary" data-seam-mode="human" aria-pressed="true">{seam_human}</button>
          <button type="button" class="btn btn-secondary" data-seam-mode="agent" aria-pressed="false">{seam_agent}</button>
        </div>
      </div>
    </div>
    </div>

    <section id="skills" class="proof-section">
      <div class="galley grid-12">
        <div class="margin-col">{phases_margin}</div>
        <div class="content-col">
          <h2 class="section-title">{phases_title}</h2>
          <p class="section-lead">{phases_lead}</p>

          <img class="proof-figure" src="/assets/prove-and-prune-pipeline.svg" alt="prove-and-prune 10-phase engineering loop" width="1200" height="580" />
          <a class="figure-link" href="/assets/prove-and-prune-pipeline.svg">{how_view_full}</a>

          <div id="phase-inspector" class="inspector inspector-wrap">
            <div class="phase-rail" role="tablist" aria-label="{phases_title}">
{phase_tabs_html}
            </div>

            <div class="inspector-body">
              <div class="inspector-code-pane">
                <div class="inspector-phase-head">
                  <h3 id="ins-title" class="inspector-phase-title">{p0_title}</h3>
                  <span id="ins-tag" class="inspector-phase-tag">{p0_tag}</span>
                </div>
                <p id="ins-summary" class="inspector-phase-summary">{p0_summary}</p>
                <pre id="ins-code" class="code-proof"><code>def charge_with_retry(order, gateway):
    for attempt in range(3):
        try:
            return gateway.charge(order.id, order.cents)
        except TimeoutError:
            continue</code></pre>
                <div id="ins-trace" class="trace-strip" hidden>trace: send → timeout → send → ack → ack = charged twice</div>

                <div id="ins-gate" class="gate-panel" hidden>
                  <strong>{phases_gate_title}</strong>
                  <p>{phases_gate_body}</p>
                  <button type="button" id="ins-gate-approve" class="btn btn-judge">{phases_gate_btn}</button>
                </div>

                <p id="ins-lock-msg" class="hero-meta" hidden>{phases_locked_hint}</p>

                <div id="ins-gate-done" class="gate-status-bar" hidden>
                  <span>✓ {phases_gate_approved}</span>
                  <button type="button" id="ins-gate-reset" class="btn btn-secondary">{phases_gate_reset}</button>
                </div>

                <div class="inspector-nav">
                  <button type="button" id="ins-prev" class="btn btn-secondary">{phases_prev}</button>
                  <button type="button" id="ins-next" class="btn">{phases_next}</button>
                </div>
              </div>

              <aside class="inspector-ledger-pane">
                <h4 class="ledger-head">{phases_ledger_title}</h4>
                <ul id="ins-ledger" class="ledger-list">
                  <li class="is-current">{p0_ledger}</li>
                </ul>
              </aside>
            </div>

            <ol class="phase-fallback">
{phase_fallback_html}
            </ol>
          </div>
        </div>
      </div>
    </section>

    <section id="lenses" class="proof-section proof-section-wide-gap">
      <div class="galley grid-12">
        <div class="margin-col">{lenses_margin}</div>
        <div class="content-col">
          <h2 class="section-title">{lenses_title}</h2>
          <p class="section-lead">{lenses_caption}</p>
          <img class="proof-figure" src="/assets/prove-and-prune-six-lenses.svg" alt="{lenses_img_alt}" width="1200" height="560" loading="lazy" />
          <a class="figure-link" href="/assets/prove-and-prune-six-lenses.svg">{lenses_view_full}</a>
          <ul class="lenses-list">
{lenses_html}
          </ul>
        </div>
      </div>
    </section>

    <section id="how" class="proof-section">
      <div class="galley grid-12">
        <div class="margin-col">{how_margin}</div>
        <div class="content-col">
          <h2 class="section-title">{how_title}</h2>
          <p class="section-lead">{how_caption}</p>
          <ol class="how-steps-list">
{how_steps_html}
          </ol>
        </div>
        <div class="content-col">
          <img class="proof-figure" src="/assets/unbug-how-it-works.svg" alt="{how_img_alt}" width="1200" height="540" loading="lazy" />
          <a class="figure-link" href="/assets/unbug-how-it-works.svg">{how_view_full}</a>
        </div>
      </div>
    </section>

    <section id="trust" class="trust-band">
      <div class="galley grid-12">
        <div class="margin-col">{trust_margin}</div>
        <div class="content-col">
          <h2 class="section-title">{trust_title}</h2>
          <p>{trust_body}</p>
          <div class="trust-facts">
            <div>
              <div class="trust-label">{trust_sha_label}</div>
              <div class="trust-value">{featured_sha}</div>
            </div>
            <div>
              <div class="trust-label">{trust_raw_label}</div>
              <div class="trust-value"><a href="/s/prove-and-prune">{featured_url}</a></div>
            </div>
          </div>
          <p>{trust_pinned_note}</p>
          <div class="trust-cmd">
            <div>
              <div class="trust-label">{trust_verify_cmd_label}</div>
              <code>{verify_skill_cmd}</code>
            </div>
            <button type="button" class="btn btn-secondary" data-copy="{verify_skill_cmd}" data-copied="{cmd_copied}">{cmd_copy}</button>
          </div>
        </div>
      </div>
    </section>
  </main>

{footer}
</body>
</html>
""".format(
        lang=_esc(lang),
        dir=_esc(loc["dir"]),
        meta_title=_esc(loc["meta_title"]),
        meta_desc=_esc(loc["meta_desc"]),
        canonical=_esc(canonical),
        base=_esc(base),
        hreflangs=_hreflang_links(base),
        skip_to_content=_esc(loc["skip_to_content"]),
        masthead=_masthead(loc, host, home_href),
        seam_slider_label=_esc(loc["seam_slider_label"]),
        hero_title_before=_esc(loc["hero_title_before"]),
        hero_title_after=_esc(loc["hero_title_after"]),
        host=_esc(host),
        hero_lead=_esc(loc["hero_lead"]),
        cmd_prompt=_esc(cmd_prompt),
        cmd_copied=_esc(loc["cmd_copied"]),
        cmd_copy=_esc(loc["cmd_copy"]),
        cmd_compat=_esc(loc["cmd_compat"]),
        read_exact_link=_esc(loc["read_exact_link"]),
        phases_title=_esc(loc["phases_title"]),
        sha16=_esc(sha16),
        byte_len=byte_len,
        raw_index=_esc(raw_index),
        seam_verify_prefix=_esc(loc["seam_verify_prefix"]),
        verify_index_cmd=_esc(verify_index_cmd),
        seam_hint=_esc(loc["seam_hint"]),
        seam_human=_esc(loc["seam_human"]),
        seam_agent=_esc(loc["seam_agent"]),
        how_margin=_esc(loc["how_margin"]),
        how_title=_esc(loc["how_title"]),
        how_caption=_esc(loc["how_caption"]),
        how_steps_html=how_steps_html,
        how_img_alt=_esc(loc["how_img_alt"]),
        how_view_full=_esc(loc["how_view_full"]),
        phases_margin=_esc(loc["phases_margin"]),
        phases_lead=_esc(loc["phases_lead"]),
        phase_tabs_html=phase_tabs_html,
        p0_title=_esc(loc["phases"][0]["title"]),
        p0_tag=_esc(loc["phases"][0]["en_tag"]),
        p0_summary=_esc(loc["phases"][0]["summary"]),
        p0_ledger=_esc(loc["phases"][0]["ledger"]),
        phases_gate_title=_esc(loc["phases_gate_title"]),
        phases_gate_body=_esc(loc["phases_gate_body"]),
        phases_gate_btn=_esc(loc["phases_gate_btn"]),
        phases_locked_hint=_esc(loc["phases_locked_hint"]),
        phases_gate_approved=_esc(loc["phases_gate_approved"]),
        phases_gate_reset=_esc(loc["phases_gate_reset"]),
        phases_prev=_esc(loc["phases_prev"]),
        phases_next=_esc(loc["phases_next"]),
        phases_ledger_title=_esc(loc["phases_ledger_title"]),
        phase_fallback_html=phase_fallback_html,
        lenses_margin=_esc(loc["lenses_margin"]),
        lenses_title=_esc(loc["lenses_title"]),
        lenses_caption=_esc(loc["lenses_caption"]),
        lenses_img_alt=_esc(loc["lenses_img_alt"]),
        lenses_view_full=_esc(loc["lenses_view_full"]),
        lenses_html=lenses_html,
        trust_margin=_esc(loc["trust_margin"]),
        trust_title=_esc(loc["trust_title"]),
        trust_body=_esc(loc["trust_body"]),
        trust_sha_label=_esc(loc["trust_sha_label"]),
        featured_sha=_esc(featured_sha),
        trust_raw_label=_esc(loc["trust_raw_label"]),
        featured_url=_esc(featured_url),
        trust_pinned_note=_esc(loc["trust_pinned_note"]),
        trust_verify_cmd_label=_esc(loc["trust_verify_cmd_label"]),
        verify_skill_cmd=_esc(verify_skill_cmd),
        footer=_footer(loc),
    )


def render_skill_html(base: str, lang: str, skill: Any, raw_skill: str) -> str:
    loc = locales.LOCALES[lang]
    host = urlsplit(base).netloc or "unbug.tech"
    home_href = "/" if lang == "en" else "/%s/" % lang
    prompt_cmd = "use %s/%s" % (host, skill.name)
    raw_txt_url = "/%s.txt" % skill.name

    diagram_block = ""
    if skill.name == "prove-and-prune":
        diagram_block = (
            '<div class="skill-diagram">'
            '<img class="proof-figure" src="/assets/prove-and-prune-pipeline.svg" '
            'alt="prove-and-prune 10-phase loop" width="1200" height="580" loading="lazy" />'
            '<a class="figure-link" href="/assets/prove-and-prune-pipeline.svg">%s</a>'
            "</div>" % _esc(loc["how_view_full"])
        )

    files_block = ""
    if skill.files:
        links = "\n".join(
            '            <li><a href="/s/%s/%s"><code>%s</code></a></li>'
            % (_esc(skill.name), quote(rel), _esc(rel))
            for rel in skill.files
        )
        files_block = """
          <div class="skill-files">
            <strong>{label}</strong>
            <ul>
{links}
            </ul>
          </div>""".format(label=_esc(loc["skill_files_label"]), links=links)

    return """<!doctype html>
<html lang="{lang}" dir="{dir}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <meta name="theme-color" content="#F8FAFC" />
  <title>{name} — Unbug</title>
  <meta name="description" content="{desc}" />
  <link rel="alternate" type="text/plain" href="{base}/s/{name}" title="Verbatim skill text" />
  <link rel="stylesheet" href="/static/site.css" />
  <script src="/static/site.js" defer></script>
</head>
<body>
  <a class="skip-link" href="#main-content">{skip_to_content}</a>
{masthead}

  <main id="main-content" class="skill-page">
    <div class="galley grid-12">
      <div class="margin-col">
        <a href="{home_href}">{skill_back}</a>
      </div>
      <div class="content-col">
        <h1 class="hero-h1 skill-h1">{name}</h1>
        <p class="hero-lead">{desc}</p>
        <div class="cmd-bar">
          <code>{prompt_cmd}</code>
          <button type="button" class="btn" data-copy="{prompt_cmd}" data-copied="{cmd_copied}">{cmd_copy}</button>
        </div>
        <div class="hero-links">
          <a href="{raw_txt_url}">{skill_raw_label}</a>
          <span><code>{skill_sha_label}: {sha16}</code></span>
        </div>
{diagram_block}
{files_block}
        <h2 class="section-title skill-verbatim-heading">{verbatim_title}</h2>
        <pre class="skill-verbatim">{raw_skill}</pre>
      </div>
    </div>
  </main>

{footer}
</body>
</html>
""".format(
        lang=_esc(lang),
        dir=_esc(loc["dir"]),
        name=_esc(skill.name),
        desc=_esc(skill.description or loc["skill_meta_desc"]),
        base=_esc(base),
        skip_to_content=_esc(loc["skip_to_content"]),
        masthead=_masthead(loc, host, home_href),
        home_href=_esc(home_href),
        skill_back=_esc(loc["skill_back"]),
        prompt_cmd=_esc(prompt_cmd),
        cmd_copied=_esc(loc["cmd_copied"]),
        cmd_copy=_esc(loc["cmd_copy"]),
        raw_txt_url=_esc(raw_txt_url),
        skill_raw_label=_esc(loc["skill_raw_label"]),
        skill_sha_label=_esc(loc["skill_sha_label"]),
        sha16=_esc(skill.sha256[:16]),
        diagram_block=diagram_block,
        files_block=files_block,
        verbatim_title=_esc(loc["skill_verbatim_title"]),
        raw_skill=_esc(raw_skill),
        footer=_footer(loc),
    )
