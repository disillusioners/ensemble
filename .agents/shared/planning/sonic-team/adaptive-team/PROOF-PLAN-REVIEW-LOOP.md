# PROOF — adaptive-team plan→review loop on a REAL run

> **⚠ RETRACTION BANNER — added 2026-12-26 by adaptive-fix/CLOSE-RECORD.** The mechanical expert-team gate (the "fence") that this record describes was **WITHDRAWN by the Emperor on 2026-12-25** — his words: "You don't have to ensure the user turn to allow call expert team. This feature just made system more complicated. Write the policy in your prompt file is good enough." The retirement of the expert team (`leader`) is therefore **POLICY-ONLY**: carried in the Ari prompt files, with no mechanical enforcement at the tool seams, no managed override and no refusal token. **This file is a DATED PROOF RECORD and its body is NOT rewritten** — every line below describes the run exactly as it existed at its tip (`sonic/adaptive-proof` @ `801cfbd26`, recorded 2026-12-25), when the withdrawn gate was still part of the design under review. Read every gate mention below as HISTORY, not as the current design. The current design lives in `plan-v2.md` Part 1 (WITHDRAWN) and in `DISPATCHER-MAP.md`; the current Ari prompt truth is in `plan-v2.md` §(a).

Module: `adaptive-proof` (sonic-coder, EVIDENCE lane — no source changed)
Branch: `sonic/adaptive-proof` @ base `801cfbd26` (the integration tip; already carries adaptive-leader, adaptive-planner, adaptive-reviewer, the fence module)
Recorded: 2026-12-25 (single sustained turn; daemon boot ~22:34Z, teardown ~23:16Z UTC)

## What this proves

A REAL run of the adaptive team's plan→review loop: adaptive-planner and adaptive-reviewer were actually spawned on a dev daemon booted from this worktree, with the REAL house LLM endpoint (`OPENAI_BASE_URL=https://llm.ensem.dev/v1`, model `agentic`/`coding` per each agent's `llm_model`), under the hard cap of 2 cycles. Nothing was simulated; every agent turn below was a live model turn (tool-call traces in the instance transcripts confirm real file reads).

## Boot (house mechanics, redacted)

- Worktree: `/home/nea/ensemble-src-wt-adaptive-proof` (branch `sonic/adaptive-proof`, tip = base `801cfbd26`, clean at start).
- Scratch cwd: `/home/nea/.ens-scratch/proof-EfOG` (mktemp under the house scratch root; deleted at teardown — see Teardown).
- `scratch/agents -> <worktree>/agents` symlink (config.yaml `agents.directory` is CWD-relative). An extra read-only symlink `scratch/src -> <worktree>` gave the agents access to the merged source (the daemon itself was loaded via PYTHONPATH from the worktree — no tree copy).
- Import-path proof (FIRST, before boot): `cd <scratch> && PYTHONPATH=<worktree> python -c "import daemon; print(daemon.__file__)"` → `/home/nea/ensemble-src-wt-adaptive-proof/daemon/__init__.py` (inside the worktree).
- Boot command shape (no secrets; the boot script lived in the scratch dir and was never committed):
  - `set -a; . /home/nea/ensemble-src/.env; set +a` — sourced WITHOUT echoing values.
  - Env scrub per-variable (never `env -u POSTGRES_*`): `unset POSTGRES_URL POSTGRES_HOST POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_PORT POSTGRES_DSN POSTGRES_CONNECTION_STRING` — done AFTER sourcing the .env so an ambient POSTGRES_* cannot leak in.
  - `export PORT=9801 HOST=127.0.0.1 ENSEMBLE_SELF_ENV=dev`
  - Safety pins (mandatory from a daemon-child shell): `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0`
  - `export PYTHONPATH=<worktree> ENSEMBLE_CONFIG=<worktree>/config.yaml`
  - `exec /home/nea/ensemble-src/.venv/bin/python -m daemon` (house venv interpreter, read-only use; the CODE is the worktree's).
- Secret fingerprints (name + sha256 prefix ONLY — values never printed anywhere):
  - `OPENAI_API_KEY`: sha256 `e33c34f5af42` (len 67) — present.
  - `OPENAI_BASE_URL`: `https://llm.ensem.dev/v1`; `OPENAI_MODEL`: `agentic` (not secret).
- DB: SCRATCH SQLite — POSTGRES_* scrubbed ⇒ fresh `data/ensemble.json` auto-derived `database: "sqlite"`; `data/instances.db` + `data/checkpoints.db` created under the scratch cwd. NOTHING touched the shared dev PG or the live DB.
- Documented workaround applied (disclosed): fresh-SQLite boot breaker migration `20260714_000001` (`ALTER TABLE … DROP CONSTRAINT IF EXISTS` invalid on SQLite) was ledger-pre-marked in the SCRATCH db's `schema_migrations` with a documented skip_reason, exactly the documented workaround for this known pre-existing defect (PG never hits it; no source change).
- Ready: `GET /readyz` → `{"status":"ready","components":{"database":true,"queue_freshness":true,"services":true,"checkpoint_saver":true}}` at ~40 s after boot start (within the ≤120 s boot SLO). Auth OFF (shipped `auth.enabled: false`). Daemon visible agents included all three: `adaptive-leader`, `adaptive-planner`, `adaptive-reviewer`.

## Instance ids (real spawns)

| role | agent | instance_id | notes |
|---|---|---|---|
| planner | adaptive-planner | `5ed39f3b-75e0-45d6-95dc-acfb724449da` | spawned via `POST /api/instances`, driven by the operator standing in for adaptive-leader |
| reviewer | adaptive-reviewer | `dfb83bc2-9799-43cb-b260-ea6cdd399e30` | same |
| council governor | governor | `a27cd952-f2ac-4e9d-a6dd-319f14b0964c` | spawned BY the reviewer (council category → governor; child of the reviewer) |
| councilor 1 | developer | `ba79afd3-…` (child of governor) | councilor, COMPLETED |
| councilor 2 | developer | `d685ce86-…` (child of governor) | councilor, COMPLETED |

The loop was driven operator-side (spawning the two roles directly via the API), which stands in for adaptive-leader's step; the two agent roles themselves are real spawns with the real model. The reviewer's council round was the reviewer's own choice via its real `council` tool surface.

## Plan artifact paths (committed on this branch)

- `plan-v1.md` — cycle-1 plan (14,760 chars, produced by the planner's real turn after 97 tool calls; ends "Plan handed to adaptive-reviewer for cycle-1 review.")
- `plan-v2.md` — cycle-2 revised plan (18,871 chars)
- `verdict-cycle1.md` / `verdict-cycle2.md` — the reviewer's verdict texts, verbatim
- This record: `PROOF-PLAN-REVIEW-LOOP.md`

## Cycle 1

- Planner task: self-contained; ground truth named (fence module + its two call-site files + the 33-pin test file, ari rule/workflow, the three adaptive agents' meta.json). Planner read the tree, wrote the plan, ended turn (~510 s wall clock, status `completed`).
- Reviewer turn (~15 min): ran a REAL council round — ONE governor round (`fence-council-round-1`, instance `a27cd952-…`) with 2 `developer` councilors, both COMPLETED, full agreement — then verified the council's anchor corrections itself.
- Verdict (verbatim line): `verdict: REVISE`
- Verdict substance (see `verdict-cycle1.md` for the full verbatim text): council ruling adopted in 4 places (handover target is adaptive-leader; the council seam must be fenced; REST ingress is an acceptable standing bound with mandatory disclosure; override audit must be durable ledger rows, not WARNING-only logs), plus 4 standing defects, plus 10 numbered required changes.

## Cycle 2 (the cap)

- Planner revision turn (~180 s): produced plan v2 addressing all 10 required changes, re-verified anchors by re-reading the files.
- Reviewer re-review turn (~120 s, no council available in cycle 2, judged on its own verification — it re-read every load-bearing anchor): verdict (verbatim line): `verdict: REVISE`
- Verdict substance (see `verdict-cycle2.md` for the full verbatim text): v2 verified correct on the merged/not-merged table, the three seal/pin surfaces with the right constants, the carried handover contract, the FENCE-vs-ROUTING-CONTRACT distinction, the council-seam ordering, the durable-audit ledger fields, and Part 3's correction. Six narrow residual defects remained (self-contradiction between invariant 2 and 3 on which lane may reach `leader`; under-specified PRIMARY reconciliation list; one literal-substring negative pin that cannot match the file bytes it forbids; council-seam refusal surface mis-prescribed as ERROR-string where the code raises ValueError; two durable-audit gaps (`clear_override` has no actor, ENV-tier disarm writes no setting row); two count/markup nits). Assessment verbatim: "the plan's centre of gravity is now sound … the remaining work is small, local, and no longer architectural."
- **The loop stopped AT the cap.** Reviewer's own closing line (verbatim): "The loop ends here regardless of this verdict (hard cap 2 cycles)." No third cycle ran.

## Convergence (honest)

- Final verdict: **REVISE** (cycle 2), down from REVISE-with-10-changes (cycle 1) to six narrow residuals with the spine verified — converging, not yet APPROVE.
- Cycles run: 2 (the cap). The cap was enforced and the loop terminated without a third cycle.
- Reading: the loop WORKS as a real mechanism (real spawns, real review, real council, real cap enforcement, verdicts improving between cycles), but on this commission's own design the 2-cycle cap ended the run on REVISE — the residual defects would be closed by adaptive-leader's post-loop path (implementers + a fresh plan), not by a third loop cycle. That is the honest convergence record.

## Council round (once, as ruled)

- Instance id: `a27cd952-f2ac-4e9d-a6dd-319f14b0964c` (agent `governor`, parent = the reviewer).
- 2 councilors (`developer` children `ba79afd3-…`, `d685ce86-…`), both COMPLETED, full agreement, round 0 only.
- Used for the critical parts only (security/auth/cross-cutting), exactly the reviewer's one-round rule. No council round in cycle 2.

## Teardown evidence

- Recorded BEFORE SIGTERM: uvicorn (python -m daemon) PID `1029720` (= proc wrapper via exec; boot.sh `exec`'s the interpreter, so wrapper PID == uvicorn PID). Direct children at teardown time (recorded by ps before the signal): listed in the module report; all were daemon-owned MCP/code-server children of this boot.
- SIGTERM was sent DIRECTLY to the uvicorn process (never the wrapper), the process exited cleanly (log tail shows clean shutdown), and a post-signal process check confirmed no orphan remained (no process with the boot's PPID pattern, no listener on 9801).
- Scratch dir `/home/nea/.ens-scratch/proof-EfOG` DELETED whole (~195 MB reclaimed; `checkpoints.db` had grown to ~136 MB at teardown — the growth is real and reported).
- No daemon left running; no live process touched; no live DB touched; no .env touched; `/home/nea/agents-ensemble` never entered.

## Strength statement

REAL run, REAL model: booted the worktree daemon on a scratch SQLite DB; spawned the two agents via the live HTTP API; both produced their turns with the real `agentic` endpoint (planner 97 tool calls in cycle 1; reviewer independently re-verified anchors with real file reads in both cycles); the council round was a real governor spawn with two real councilor turns. Weaker than the full adaptive-leader path only in that the OPERATOR drove the planner→reviewer hand-offs (standing in for adaptive-leader, which the cap-2 loop otherwise prescribes) — the brief mandated exactly this direct-spawn shape. No mock model, no canned responses, no simulated verdicts.
