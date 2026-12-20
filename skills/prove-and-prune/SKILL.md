---
name: prove-and-prune
description: Full audit and hardening run that makes a codebase fast and reliable. A six-lens audit recorded in a ledger, confirmed bugs turned into property tests, model checking of the critical state machines, removal of excess code, measured optimization and CI gates. Long-running. Starts read-only and stops for review after the audit.
---

# Prove and prune

HOW TO RUN: start with phases 0 and 1 only. Then stop, show me the ledger and wait for my go-ahead before changing any code.

GOAL: make this software fast and reliable. Every speed claim needs a benchmark; every reliability claim needs a test. Work in phases. Do not move on without showing the evidence for the current phase.

## 0. BASELINE

Build, run the full test suite and record what passes, what is flaky, coverage, lines of code and benchmark numbers for the main paths. Confirm that the model checker, the profiler and the test tools actually run. Make the feedback loop fast: one command to build, one to test, and a subset of tests that runs in seconds; write them in AGENTS.md (or CLAUDE.md). Create LEDGER.md: log every claim with its evidence and status, and reread it at the start of each phase.

## 1. AUDIT (no code changes)

List every module in LEDGER.md. Make one pass per lens and give every module a verdict for each lens. "Nothing found" is a valid verdict; "not reviewed" is not.

- Correctness: implicit state machines (states, transitions, triggers), undeclared invariants, error paths, concurrency.
- Security: trust boundaries, input validation, authentication and authorization, injection, secrets, vulnerable dependencies.
- Excess: dead code, duplication, unused dependencies, features nobody calls.
- Abstractions: layers with a single implementation or that only forward calls (inline them); logic repeated in three or more places (extract it).
- Performance: hot paths, N+1 queries, needless I/O, allocations in loops, blocking calls.
- Agent-friendliness: slow or flaky tests, hidden global state, magic that grep cannot follow, huge files, missing types, vague error messages.

Every finding gets file:line, evidence, confidence and a type: BUG (violates the documented intent or the repo's own convention), DESIGN (a conscious decision: cite where it is recorded), RISK (depends on a scenario not yet observed: cite the assumption) or IMPROVEMENT (works as intended, could be better). Only a BUG gets a severity.

Before recording a finding as a BUG, run three checks and write the evidence for each in LEDGER.md:

- Convention: does a similar flow in the repo do the same (the sale split and the anticipation split, say)? If so, it is not a bug in this flow; at most it is one finding about the whole convention.
- Recorded decision: do an ADR, the docs, a runbook, an alert, a DLQ or "not observed" notes already cover the case? If so, it is DESIGN or RISK, not BUG.
- Real impact: what actually happens to the money, the customer and operations? "Stuck until someone reprocesses the DLQ" is not "money is lost".

Inconsistency inside the code itself is strong evidence of a BUG: hunt for it on purpose. Example: every call to a provider treats 429 as throttling, except one.

Then show me the BUGs as a separate list, for someone who knows the domain to confirm or dismiss each one before any test or fix. Log each verdict in the ledger. A BUG goes on to phases 2 to 6 only after it is confirmed.

Show the invariants as a second list. Each one cites where the intent is recorded; one you only inferred needs the same confirmation before it becomes a property or an assertion.

## 2. SAFETY NET

Turn every confirmed BUG into a failing property test, marked as an expected failure until its fix. The value is in the bugs that still exist: regression tests for bugs that were already fixed (git history, issues) are optional, so ask before writing them. Run the suite under the race detector or sanitizers if the language has them. Then run mutation testing on the critical modules: every surviving mutant is a blind spot, so add tests until it dies.

## 3. MODEL

Model the critical state machines only, using the invariants
from phase 1 as properties. Include what people and the
infrastructure do (DLQ reprocessing, runbooks, alerts, queue
retries): without them the checker only confirms the
modeler's assumptions. Split an action wherever another actor
can step in, and keep together what the code makes atomic.
Assume a step eventually happens (fairness) only where
something guarantees it, and cite it: a queue that retries
does, a person who may never look does not. Pick the checker
that fits the project and say why:

- Stateright when the code is Rust, so the model is the real
  code. Its liveness checks are incomplete: use it for safety.
- FizzBee or SPIN (Promela) otherwise; both check liveness
  with fairness. In SPIN, use the breadth-first mode to get
  the shortest trace for safety properties.
- TLA+ with TLC when Java is available, or with TLA-ts
  (`npx tla Spec.tla`) when only Node is.
- A hand-written exhaustive BFS in the project's language only
  for a small machine with safety properties. It must print
  the shortest counterexample.

Run the checker and show the output, the bounds used, the
number of distinct states explored and anything it skipped: a
skipped action, a parse error or an unfinished search is not
a pass, whatever the exit status. Show that the checker
catches a bug you plant on purpose. Point out where the model
simplifies the code. For each counterexample, say whether it
depends on a model assumption that real operations already
cover; if it does, fix the model, not the code. Never weaken
a property, shrink a bound or add a constraint to make a run
pass.

## 4. COUNTEREXAMPLES

Every counterexample trace becomes a test against the real code. If it does not reproduce, the model is wrong: fix the model. If it reproduces, it is a new finding: put it through phase 1 (type, three checks, confirmation) before any fix, because the property may be what is wrong. Once it is confirmed, fix the code, one fix per commit. Then add stateful property tests: random sequences of events against the real code, checking every invariant after each step.

## 5. MAKE IT EXPLICIT

Rewrite each implicit state machine as one state type plus one transition function, so an invalid transition fails to compile or trips an assertion. Add the phase 1 invariants to the code as assertions.

## 6. FIX AND DELETE (only when everything is green)

Work through the confirmed BUGs by severity. Every bug or security fix starts with a failing test. Confirm dead code, duplication and unused dependencies with tools (coverage, static analysis) before removing them. Report the lines removed.

## 7. OPTIMIZE

Profile first, on realistic data. Target: 10x on the three slowest paths from phase 0. If you fall short, report the real number and what blocks the rest. Go in this order: algorithms and data structures, I/O (batching, N+1 queries), caching, allocations, micro-optimizations last. Keep the old implementation as an oracle and compare old against new on random inputs before removing it. Never trade correctness for speed.

## 8. LOCK IN

Put the property tests, the model checker run and the benchmarks in CI with regression thresholds.

## 9. REPEAT

Run the audit again. Stop when a full pass finds nothing new of medium severity or higher.

## RULES

- Never claim anything you did not run. If you could not verify it, write "not verified".
- A finding that the feature's owner can dismiss with a doc link was not verified. Check the docs first.
- Before a subagent's finding enters the ledger, check the intent yourself, not just that the line of code exists.
- A critical security finding jumps the queue: fix it right after phase 2.
- Small reversible commits, tests green on each one.
- Ask before changing a public API or observable behavior.
- At the end, have a separate agent with no context of this work audit the diff and the ledger.
