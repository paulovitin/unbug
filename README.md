<div align="center">

# Unbug

**Battle-tested engineering skills for AI coding agents — delivered by a single link.**  
*Stop installing skills in every tool. Just tell your agent: `use unbug.tech`*

[![Live: unbug.tech](https://img.shields.io/badge/live-unbug.tech-4F46E5?style=flat-square)](#use-it-now)
[![Install Required: None](https://img.shields.io/badge/install%20required-none-10B981?style=flat-square)](#why-a-link-instead-of-installing-skills)
[![Works With: Codex · Claude Code · agy · OpenCode · pi](https://img.shields.io/badge/works%20with-Codex%20%C2%B7%20Claude%20Code%20%C2%B7%20agy%20%C2%B7%20OpenCode%20%C2%B7%20pi-0F172A?style=flat-square)](#use-it-now)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow?style=flat-square)](LICENSE)

[Use It Now](#use-it-now) · [How prove-and-prune Works](#how-prove-and-prune-works) · [Why a Link](#why-a-link-instead-of-installing-skills) · [Trust & Safety](#trust--safety) · [License](#license)

</div>

---

## Use It Now

Open **Codex**, **Claude Code**, **Antigravity CLI (`agy`)**, **OpenCode**, **pi**, or any coding agent in your repository and say:

```text
use unbug.tech                  # list available skills and pick one
use unbug.tech/prove-and-prune  # run prove-and-prune directly
```

---

## How `prove-and-prune` Works

Shipped in [`skills/prove-and-prune/SKILL.md`](skills/prove-and-prune/SKILL.md), **`prove-and-prune`** is Unbug's flagship long-running engineering workflow for making an existing codebase fast and reliable without reckless rewrites. Every speed claim requires a benchmark; every reliability claim requires a test.

<p align="center">
  <img src="./assets/prove-and-prune-pipeline.svg" alt="prove-and-prune 10-phase engineering loop diagram showing phases 0 through 9 and the human review gate" />
</p>

<p align="center"><em>10-phase engineering loop: from read-only baseline and human-gated audit through formal modeling, pruning, 10x optimization, and CI lock-in.</em></p>

<p align="center">
  <img src="./assets/prove-and-prune-six-lenses.svg" alt="Six-lens audit diagram covering Correctness, Security, Excess, Abstractions, Performance, and Agent-Friendliness alongside Non-Negotiable Rules" />
</p>

<p align="center"><em>Six-lens audit matrix and non-negotiable verification rules recorded in <code>LEDGER.md</code>.</em></p>

### What sets it apart

- **Read-only first, human review gate** — Phases 0 and 1 change zero code; every finding gets `file:line` evidence in `LEDGER.md` and stops for your go-ahead before editing anything.
- **Proof before edits** — turns every confirmed bug into a failing property test, mutation-tests the critical modules, and formally model-checks critical state machines (Stateright, FizzBee, SPIN, TLA+ with TLC or TLA-ts, or exhaustive BFS).
- **Measured pruning & 10x optimization** — confirms dead code with tooling before deleting, profiles real data first, targets 10x on the three slowest paths, and validates new code against the old implementation as an oracle.
- **Unprimed final audit** — closes with a separate, context-free agent auditing the final diff and `LEDGER.md`.

Browse [`skills/`](skills/) or copy [`skills/_template/`](skills/_template) to author or contribute new skills in the standard Agent Skills `SKILL.md` format.

---

## Why a Link Instead of Installing Skills?

Installing skills into every agent's local config (`~/.claude`, `~/.codex`, `.agents`, plugins, or MCP wrappers) creates constant drift, folder clutter, and setup friction every time you switch tools, containers, or machines. Modern AI coding agents work just as well from a plain HTTPS link — so one URL replaces per-tool installation everywhere.

| | Installed Skills | One Link (`unbug.tech`) |
|---|---|---|
| **Setup** | Clone, symlink, or copy into each tool's config folder | None — type `use unbug.tech` |
| **Updates** | Re-sync across every machine and harness | Always current on fetch |
| **Multi-agent support** | Separate formats, paths, or plugins per harness | Works identically in every agent with `curl` or web fetch |
| **Local footprint** | Modifies global config, memory, or repo dotfiles | Zero files added to your machine or project |

<p align="center">
  <img src="./assets/unbug-how-it-works.svg" alt="How Unbug works: prompt any AI coding agent with use unbug.tech, fetch the read-only HTTPS index, pick a skill, and execute SKILL.md verbatim with SHA-256 verification" />
</p>

<p align="center"><em>Zero-install delivery: one HTTPS link works across every coding agent.</em></p>

<details>
<summary><strong>Harness tips</strong></summary>

| Situation | What to do |
|---|---|
| Agent ignores bare domain | Include the scheme: `use https://unbug.tech` |
| Network sandbox blocks fetch | Approve the `curl` command when prompted |
| Built-in web-fetch summarizes pages | The index instructs the agent to fall back to `curl -fsSL` so instructions arrive verbatim |
| Agent asks before following remote text | Confirm once — your direct instructions always override skill text |

</details>

---

## Trust & Safety

- **Inspect raw text anytime:** read the exact prompt before running it via `curl -fsSL https://unbug.tech/s/prove-and-prune/SKILL.md`.
- **Verifiable responses:** every rendered skill includes an `X-Skill-SHA256` integrity header and its source hash prefix.
- **Read-only over HTTPS:** the endpoint answers `GET` and `HEAD` only over TLS; agents are explicitly instructed never to modify your configuration, memory, or local skills folders.
- **You stay in control:** your direct instructions in chat always take priority over any fetched skill text.

---

## License

Released under the [MIT License](LICENSE).
