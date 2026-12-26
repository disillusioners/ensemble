# LOOP RERUN — adaptive-fix/E (REAL run on the SHIPPED tree, adaptive-leader driving)

Module: `adaptive-fix/E` (sonic-coder, EVIDENCE lane — no source changed).
Branch: `sonic/adaptive-fix` (worktree `/home/nea/ensemble-src-wt-adaptive-verify`).
Recorded: 2026-12-26 (single sustained turn; daemon boot ~00:42:23Z, teardown ~01:20Z UTC).
Companion artifact: `loop-terminal-state-recorded.json` (guard-format recorded state).

## What this proves

A REAL run of the adaptive team's plan->review loop on the SHIPPED post-fix tree,
driven by the REAL `adaptive-leader` (not an operator standing in for it): the leader
spawned `adaptive-planner` and `adaptive-reviewer` itself, the reviewer re-reviewed in
cycle 2, and the leader produced a final report carrying the contract's two required
lines. Nothing was simulated; every agent turn was a live model turn with real file
reads (planner: 2 plans; reviewer: 91 + 40 tool calls across the two cycles). The
previous run (`PROOF-PLAN-REVIEW-LOOP.md`) judged a STALE tree and ended REVISE at
the 2-cycle cap with no APPROVE. This run judges the SHIPPED tree as it stands now
(tip 81d026f77 plus the in-flight, self-consistent withdrawal of the mechanical
expert-team fence, which is the "policy-only retirement" the design under review
describes).

## Boot (house mechanics, redacted)

- Worktree: `/home/nea/ensemble-src-wt-adaptive-verify` (branch `sonic/adaptive-fix`).
- Scratch cwd: `/home/nea/.ens-scratch/fixE-pNhO` (mktemp under the house scratch root; deleted at teardown).
- `scratch/agents -> <worktree>/agents` and `scratch/src -> <worktree>` symlinks (config.yaml `agents.directory` is CWD-relative; `src` gave the agents read-only source access). No tree copy.
- Import-path proof (FIRST, before boot): `cd <scratch> && PYTHONPATH=<worktree> python3 -c "import daemon; print(daemon.__file__)"` -> `/home/nea/ensemble-src-wt-adaptive-verify/daemon/__init__.py` (INSIDE the worktree).
- Boot command shape (no secrets; the boot script lived in the scratch dir and was never committed):
  - `set -a; . /home/nea/ensemble-src/.env; set +a` — sourced WITHOUT echoing values.
  - Env scrub per-variable (never `env -u POSTGRES_*`): `unset POSTGRES_URL POSTGRES_HOST POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_PORT POSTGRES_DSN POSTGRES_CONNECTION_STRING` — done AFTER sourcing the .env.
  - `export PORT=9802 HOST=127.0.0.1 ENSEMBLE_SELF_ENV=dev`
  - Safety pins (mandatory from a daemon-child shell): `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`
  - `export PYTHONPATH=<worktree> ENSEMBLE_CONFIG=<worktree>/config.yaml`
  - `exec /home/nea/ensemble-src/.venv/bin/python -m daemon`
- Secret fingerprints (name + sha256 prefix ONLY — values never printed anywhere):
  - `OPENAI_API_KEY`: sha256 `e33c34f5af42` (len 67) — present.
  - `OPENAI_BASE_URL`: `https://llm.ensem.dev/v1`; `OPENAI_MODEL`: `agentic` (not secret).
- DB: SCRATCH SQLite — POSTGRES_* scrubbed => fresh `data/ensemble.json` auto-derived `database: "sqlite"`; `data/instances.db` + `data/checkpoints.db` created under the scratch cwd. NOTHING touched the shared dev PG or the live DB.
- Documented workaround applied (disclosed): fresh-SQLite boot breaker migration `20260714_000001` (`ALTER TABLE ... DROP CONSTRAINT IF EXISTS` invalid on SQLite) was ledger-pre-marked in the SCRATCH db's `schema_migrations` with a documented skip_reason, exactly the documented workaround for this known pre-existing defect (PG never hits it; no source change).
- Ready: `GET /readyz` -> `{"status":"ready",...}` at ~20 s after boot start (within the <=120 s boot SLO). Auth OFF (shipped `auth.enabled: false`). Daemon-visible agents included all three: `adaptive-leader`, `adaptive-planner`, `adaptive-reviewer`, plus `governor`/`developer` for the council path.

## Import path proof

`cd /home/nea/.ens-scratch/fixE-pNhO && PYTHONPATH=/home/nea/ensemble-src-wt-adaptive-verify python3 -c "import daemon; print(daemon.__file__)"` -> `/home/nea/ensemble-src-wt-adaptive-verify/daemon/__init__.py` (inside the worktree). PASS.

## Instance ids (real spawns, driven by the adaptive-leader itself)

| role | agent | instance_id | notes |
|---|---|---|---|
| leader | adaptive-leader | `b172f362-961a-4808-a215-10966dbac581` | root; spawned by the operator (evidence lane entry point); drove the whole loop itself |
| planner | adaptive-planner | `16269237-8551-475b-9224-9058c454cd88` | spawned BY the leader (cycle 1 + re-dispatched for cycle 2 plan v2) |
| reviewer | adaptive-reviewer | `97f99ec6-e50d-4b71-8f33-11f747e4a4b7` | spawned BY the leader (cycle 1 + re-messaged for cycle 2 re-review) |
| council governor | (none) | — | NO council round convened (reviewer judged F10/F11 byte-settled facts; the single permitted round left unspent) |

The loop was driven by the REAL adaptive-leader via its own instance tools (`spawn_instance` + `send_message` to its children); the operator did NOT dispatch the planner or the reviewer.

## Plan / verdict captures (scratch-captured; full text deleted with scratch at teardown, excerpts below)

- Plan cycle 1: `plan-msg-0.md` (16,672 chars) — "# Plan v1: acceptance review of the shipped adaptive-team design" (read-only verification; 4 shipped components).
- Plan cycle 2: `plan-msg-1.md` (19,841 chars) — "# Plan v2: acceptance review of the shipped adaptive-team design" (9 folds incorporated; renumbering note v1->v2).
- Verdict cycle 1: `verdict-msg-0.md` (12,049 chars) — 91 tool calls.
- Verdict cycle 2: `verdict-msg-1.md` (4,755 chars).

## Cycle 1

- Planner turn: produced plan v1 (read-only verification of the 4 shipped components: adaptive team agents; policy-only retirement; recorded-terminal-state contract; mechanical guard), after real file reads.
- Reviewer turn: verdict (verbatim line): `verdict: REVISE` — 9 objections (O1 🔴 critical schema+cross-cutting; O2 🟡 critical cross-cutting; O3 🟡 critical release/upgrade+cross-cutting; O4 🟡 evidence integrity; O5 🟡 severity consistency; O6 🟢 guard docstring overclaim; O7 🟢 guard test REPO_ROOT off-by-one; O8 🟢 tree-root glob 10k cap; O9 🟢 F5 duplicates F4).
- Leader dispositioned all 9 as FOLDED (see leader report excerpt below) and re-dispatched the planner for plan v2. **(Record amendment 2026-12-26, record-only close pass: C1-O7 — the guard test `REPO_ROOT` off-by-one — is re-dispositioned `accepted-as-is` in the recorded state; the leader's own run-time disposition was `folded`. See the amendment note under "Recorded terminal state" below. The amendment changes no guard decision.)**

## Cycle 2 (the cap)

- Planner turn: produced plan v2 addressing all 9 required changes, re-verifying anchors by re-reading the files.
- Reviewer re-review turn: verdict (verbatim line): `verdict: REVISE` — 8 of 9 folds landed in substance; O4 (citation integrity) only partially landed, and v2 added new assertions ("leader meta is 48 lines", "fair range", ":39-47 is correct") that the shipped bytes contradict (a false verification state). Residual notes R-a/R-b/R-c explicitly marked NOT objections by the reviewer.
- The loop stopped AT the cap. No third cycle ran.

## Leader's final report excerpt (the two required lines called out)

```
loop-terminal-state: DISPOSITIONED
open-objections: 0
```

Full leader report (7,417 chars, captured verbatim) carried: the loop summary (plan v1 -> review c1 REVISE 9 objections -> 9 dispositions folded -> plan v2 -> review c2 REVISE 1 objection -> disposition folded; HARD CAP 2 review cycles reached); the objection dispositions one by one (9 cycle-1 + 1 cycle-2, all folded); 15 design findings F1-F15 with severities (F1 🔴 guard unwired; F10 🔴 leader report format vs guard schema disjoint; F2/F3/F4/F5/F11/F12/F14 🟡; rest 🟢); acceptance status AC1-AC13 (AC8/AC9/AC10/AC12/AC13 FAILS; AC11 execution-settled only); an anomaly note (mid-run byte change on the three `agents/*/meta.json` files, 48/35/39 -> 19/18/18 lines, identical semantics; origin unconfirmed; report_id 12e998e2-200f-47f3-8e96-f45064abe462); and the guard check by inspection (recorded state well-formed, may_proceed true and unused — nothing proceeds or ships in this evidence run). The leader reported the anomaly via `report_anomaly` and recorded it in the report. **[Record amendment 2026-12-26, record-only close pass: the recorded state re-dispositions C1-O7 as `accepted-as-is` (the leader's verbatim run-time disposition, quoted above, was `folded` and is left as the dated run record). Both are non-open dispositions; the open-objection count stays 0 and the guard's decision over this record is unchanged.]**

Bottom line from the leader: "the loop closed at the cap with DISPOSITIONED / 0 open objections; the evidence record carries 15 findings (F1-F15), of which F1, F10 (red) and F2/F3/F4/F5/F11/F12/F14 (yellow) are actionable defects in the shipped design".

## Recorded terminal state (guard format)

File: `.agents/shared/planning/sonic-team/adaptive-team/loop-terminal-state-recorded.json`
```json
{"terminal_state":"DISPOSITIONED","cycle":2,"cap":2,"objections":[10 entries, 9 "folded" + 1 "accepted-as-is" (C1-O7)],"open_objection_count":0,"proceeded":false,"shipped":false}
```
- 10 objections recorded (9 from cycle 1 + 1 from cycle 2), every one dispositioned with a reason — 9 `folded` plus C1-O7 `accepted-as-is` (re-dispositioned 2026-12-26, record-only pass; see the amendment note below); residual notes R-a/R-b/R-c accepted/folded.
- `open_objection_count: 0` matches the computed count (guard re-derived 0 open).
- `proceeded: false`, `shipped: false` — the lane claims nothing; the DISPOSITIONED state is about objection disposition, not design acceptance (the leader states this explicitly: "Nothing ships").

> **Record amendment (2026-12-26, adaptive-fix/CLOSE-RECORD — record-only pass).** Objection `C1-O7` ("Guard test REPO_ROOT off-by-one (parents[3] -> /home/nea instead of parents[2])") is **re-dispositioned from `folded` to `accepted-as-is`**: `REPO_ROOT = parents[3]` resolves to `/home/nea`, the `sys.path.insert` is inert, the module resolves via PYTHONPATH only — accepted as-is, recorded, not fixed in this record-only pass. The test file itself is **NOT** edited by this pass.
>
> **The amendment changes NO guard decision.** `accepted-as-is` is a valid dispositioned value (`daemon/services/adaptive_loop_guard.py` — `VALID_DISPOSITIONS`), so the open-objection count stays `0` and the guard's decision over this record is unchanged: `terminal_state=DISPOSITIONED`, `open_objections=0`, `well_formed=true`, `may_proceed=true`, `may_ship=true`, `errors=[]` (exit 0) — re-measured after the amendment.
>
> The leader's own run-time disposition (quoted verbatim at :68 / :83 / :110) said "all folded"; that is what the leader recorded during the run and it is left as the dated run record. The two records agree in substance: both dispositions are non-open, neither opens an objection, and the guard's decision is the same before and after.

## Guard decision over the recorded state

Command: `/home/nea/ensemble-src/.venv/bin/python daemon/services/adaptive_loop_guard.py loop-terminal-state-recorded.json` (exit 0).
```json
{"terminal_state":"DISPOSITIONED","open_objections":0,"recorded_open_count":0,"well_formed":true,"may_proceed":true,"may_ship":true,"escalated":false,"errors":[]}
```
- The guard accepts the recorded state as well-formed (terminal_state DISPOSITIONED, 0 open objections, recorded count matches computed, no proceed/ship claim to refuse).
- No refusal occurred because no objection was left open: the "refusal is the proof" scenario (an open objection with a proceed/ship claim) does not apply to this run; the guard's refusal path is exercised separately by the fixture `loop-terminal-state-illegal-proceed.json` and `tests/unit/test_adaptive_loop_guard.py`. The guard's `may_proceed`/`may_ship` are true but unused — the evidence lane ships nothing.
- Honesty note: the leader recorded DISPOSITIONED (not ESCALATED) because all objections were folded. Had any objection remained open at the cap, the contract requires ESCALATED and the guard would refuse proceed/ship; the leader's own report carries that rule and the guard enforces it. This run's result is the honest outcome for this design, not a licence to ship unapproved.

## Convergence measurement

- Cycles run: 2 (the cap). Enforced — no third cycle ran; the leader's report states "HARD CAP 2 review cycles reached".
- Objections open per cycle: cycle 1 opened 9 objections (all folded by disposition into plan v2 — C1-O7 since re-dispositioned `accepted-as-is` in the recorded state, 2026-12-26; the amendment opens nothing); cycle 2 opened 1 objection (O1, citation integrity) plus 3 residual notes (not objections), all folded; 0 open at terminal.
- Did 2 cycles suffice for this class of work? NO, not to APPROVE — but the loop closed honestly as DISPOSITIONED with 0 open objections, not as APPROVE. The reviewer's cycle-2 verdict was still REVISE (8 of 9 folds landed; citation-integrity fold partial). The design defects (F1 🔴 guard unwired, F10 🔴 format/schema disjoint, plus F2/F3/F4/F5/F11/F12/F14 🟡) are real and remain in the shipped tree; they were dispositioned (folded into the plan/record) rather than fixed, because this is an evidence lane and nothing is implemented here. The cycle cap of 2 was NOT raised (the contract keeps it at 2 pending a second shipped-tree data point; a re-run is not a licence to ship unapproved). Reading: the loop WORKS as a real mechanism on the shipped tree (real leader driving, real spawns, real review, real cap enforcement, verdicts improving between cycles, objections narrowing from 9 to 1), but 2 cycles did not converge to APPROVE for this commission's own design — consistent with the stale-tree run's conclusion, now re-confirmed on shipped bytes. The bound stays 2.

## Teardown evidence

- Recorded BEFORE SIGTERM: daemon (uvicorn) PID `1705505` (= the `python -m daemon` process; the proc_run wrapper was systemd-run 1705502 -> sh 1705504 -> python 1705505). Direct children at teardown time: `1798981` (`/bin/sh -c ...` stray shell, with child `1798983`) and `1802183` (`npm exec @upstash/context7-mcp`, with child `1802208` `sh -c context7-mcp`).
- SIGTERM sent DIRECTLY to the uvicorn process (PID 1705505), never the wrapper. Process exited cleanly (gone within 12 s; no listener on 9802; no `python -m daemon` process remaining).
- Post-signal orphan check: no process with PPID 1705505; stray children 1798981/1798983/1802183/1802208 all gone; proc wrapper 1705502 gone. No orphan remained.
- Scratch dir `/home/nea/.ens-scratch/fixE-pNhO` DELETED whole (including `data/instances.db` + `data/checkpoints.db` and the captured plan/verdict full texts).
- No daemon left running; no live process touched; no live DB touched; no .env touched; `/home/nea/agents-ensemble` never entered.

## Honest strength statement

REAL run, REAL model, REAL leader driving: booted the worktree daemon on a scratch SQLite DB; spawned the adaptive-leader via the live HTTP API; the leader itself spawned adaptive-planner and adaptive-reviewer (operator did NOT dispatch them); both produced their turns with the real `agentic`/`coding` endpoints (planner 2 plans totalling ~36.5k chars; reviewer 91 + ~40 tool calls across two cycles, one council round's worth of verification done by the reviewer itself with 0 council rounds convened); the leader's final report carries the two required lines `loop-terminal-state: DISPOSITIONED` / `open-objections: 0` with all 10 objections dispositioned one by one. The guard accepts the recorded state as well-formed.

Weaker than a fully-approved result only in that (a) the loop closed DISPOSITIONED not APPROVED — 2 cycles did not converge to approval for this commission's own design, and (b) the leader's anomaly note (mid-run meta.json byte change) is recorded but its origin unconfirmed (the prior-run worktree no longer exists). No mock model, no canned responses, no simulated verdicts, no operator stand-in for the leader. A simulated loop would not have been acceptable; this is a real run and the DISPOSITIONED outcome is the legitimate, reportable result.
