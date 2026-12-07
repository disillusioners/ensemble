# HANDOFF — one-time-task-ledger (sonic-team, FROZEN [sonic-handoff-v2])

**Commission:** a one-time / config-check task list for the weekly maintenance run — the catalog
says WHAT the tasks are, the ledger says WHAT HAS RUN, and a task is done only because it was
VERIFIED. **STAGE ONLY — no promote, no nonce, no live contact.**

> **ROUND 2 (this revision).** Round 1 shipped as **v0.32.33** and the one-wave verification returned
> **SPLIT**: sonic-tester **PASS**, sonic-reviewer **NEEDS-REVISION** (10 findings). This revision is
> the single permitted fix round. Every finding is dispositioned in **§ Review round — findings and
> dispositions** below. v0.32.33 was NOT re-cut; the fixes land as a NEW integration and take the
> next free tag slot.

## Provenance

| Fact | Value |
|---|---|
| Integration base (`origin/latest` at round-1 worktree creation) | `5609f62dbe0be3f77dc20067cb990d4a5c410409` (v0.32.31) |
| Round-1 integration tip (pre-bump) | `33e1d24dff3af605287328ff0e0787cab2bf6117` |
| **v0.32.33 tag tip** (round 1, merged+pushed+staged) | `97b103270dcc9db14a80ee3878003042f797ff94` |
| **Round-2 integration tip (pre-bump)** | `fdd1b44f579ea662ef5b660ed0ef8eb21c55f174` |
| Round-1 module tips | catalog `eb704736d` · ledger `83daf7aab` · engine `f09b46412` · delivery `1ccf47425` |
| Round-2 module tips | code `5364b9848` · docs `32a6add4d` · evidence `cc50aca78` |
| Round-2 merge commits | `5a5138af8` (evidence) · `9abe210f1` (docs) · `fdd1b44f5` (code) |
| Plan-open explore | **TIMED OUT at 300 s and returned nothing.** The one-explore bound is hard, so it was not re-called; the module briefs carried source-derived house findings instead. No stored experience was consumed by this commission. |
| Release slot | Round 1 = **v0.32.33** (re-derived: v0.32.32 was already tagged *and* staged). Round 2 = **next free slot, re-derived at push time** (expected v0.32.34; never assumed). |

## Files touched across modules

**Round 1 — otl-catalog** (`eb704736d`): `agents/maintenancer/one-time-tasks.yaml` (NEW) ·
`daemon/services/maintenance_task_catalog.py` (NEW) · `tests/unit/services/test_maintenance_task_catalog.py` (NEW)

**Round 1 — otl-ledger** (`83daf7aab`): `daemon/repositories/maintenance_task_ledger/{__init__,models,repository}.py` (NEW) ·
`daemon/migrations/versions/20261206_013000_create_maintenance_task_ledger.sql` (NEW) ·
`daemon/repositories/__init__.py` (EDIT — model registration) · `daemon/repositories/factory.py` (EDIT — factory builder) ·
`tests/unit/repositories/test_maintenance_task_ledger_repository.py` (NEW)

**Round 1 — otl-engine** (`f09b46412`): `daemon/services/maintenance_task_engine.py` (NEW) ·
`daemon/services/maintenance_task_verifiers.py` (NEW) · `tests/unit/services/test_maintenance_task_engine.py` (NEW) ·
`tests/unit/services/test_maintenance_task_verifiers.py` (NEW)

**Round 1 — otl-delivery** (`1ccf47425`): `scripts/maintenance/one_time_tasks.py` (NEW) ·
`agents/maintenancer/skills-template/one-time-task-ledger.md` (NEW — skill v1.0.0) ·
`agents/maintenancer/skill-set.yaml` (EDIT — 14th skill) · `tests/unit/test_maintenance_task_ledger_cli.py` (NEW) ·
`tests/unit/test_maintenance_task_ledger_skill_pin.py` (NEW) · `test/packs/maintenance_task_ledger_unit_test.sh` (NEW) ·
`.agents/tester/PACKS.md` (EDIT — registration row) · `docs/runbooks/maintenance-task-ledger.md` (NEW) ·
`tests/unit/test_maintenancer_skill_versions_consistent.py` (EDIT — exact-set pin 13 → 14)

**Round 2 — otl-r2-code** (`5364b9848`): `daemon/services/maintenance_task_verifiers.py` ·
`daemon/services/maintenance_task_engine.py` · `daemon/services/maintenance_task_catalog.py` ·
`scripts/maintenance/one_time_tasks.py` · `tests/unit/services/test_maintenance_task_verifiers.py` ·
`tests/unit/services/test_maintenance_task_engine.py` · `tests/unit/services/test_maintenance_task_catalog.py` ·
`tests/unit/test_maintenance_task_ledger_cli.py`

**Round 2 — otl-r2-docs** (`32a6add4d`): `docs/runbooks/maintenance-task-ledger.md` ·
`agents/maintenancer/skills-template/one-time-task-ledger.md`

**Round 2 — otl-r2-evidence** (`cc50aca78`): `tests/unit/repositories/test_maintenance_task_ledger_repository.py` ·
`test/packs/maintenance_task_ledger_unit_test.sh`

**Cumulative since the integration base:** 40 files, +10343 / −63.

## What changed

A maintenance capability ships, dormant by design (the weekly lane stays paused):

1. **The catalog is the WHAT.** `agents/maintenancer/one-time-tasks.yaml` — versioned in the repo,
   never generated at runtime, shipped in the payload (`stage.sh` copies `agents/`), so an installed
   tree reads `<install>/current/agents/maintenancer/one-time-tasks.yaml`. It carries **path + key
   name only — no secret value and not even a hash**; the loader's lint rejects secret-shaped field
   names and values (including a bare sha256 digest). Entry #1 (`agent-browser-idle-timeout-2h`) is
   the worked example.
2. **The ledger is the WHAT-HAS-RUN.** Postgres table `maintenance_task_ledger` (composite PK
   `task_id`+`window_key`; `status` ∈ pending | unverified | failed | done; TEXT ISO timestamps;
   `evidence_json` JSONB). It is the ONLY source of truth for done-ness — editing the catalog can
   never silently un-do work.
3. **Selection, per weekly run.** `run-once` is selected iff it has no verified `done` row; once
   verified it is NEVER re-selected or re-applied. `check-config` is re-verified when its last
   SUCCESSFUL check is ≥ 30 days old (measured from `latest_success`, the newest `done` row), and it
   is READ-ONLY. Every task answers "why selected / why skipped".
4. **Done == verified.** `run()` verifies FIRST and applies nothing when the checks already hold
   (never clobber a working config); it applies a declared change only when a check fails, then
   re-verifies. A failed check never sets `completed_at`, so a broken config cannot silence itself.
   **The 3-attempt bound and escalation apply to `run-once` only** — `check-config` is deliberately
   NOT attempt-bounded (read-only; re-verification IS its contract; a failing check-config is
   surfaced on every run and never marked done). Its `attempts` counter is informational.
5. **Plan mode mutates nothing — provably.** `plan`/`check` open the ledger with
   `create_tables=False`, probe table presence read-only, and use a null ledger whose write methods
   RAISE. Proven end to end: no row change (count + content hash), no file change, and on a fresh
   database not even the SQLite file is created.
6. **Seeding is evidence-gated.** `seed` registers a task `done` ONLY if its chain verifies at seed
   time; otherwise `unverified` — a first-class honest state carrying the measured gap.
7. **Retention bound.** One row per run-once task plus one row per check-config task per monthly
   window, pruned to the newest 12; run-once rows are never pruned and each task's newest successful
   check-config row is protected. **The bound is OPERATOR-ENFORCED**: `run()`/`seed()` never invoke
   `prune()`, and the weekly lane is paused by design, so nothing auto-prunes. The bound holds when
   an operator runs `one_time_tasks.py prune` (documented in the runbook).
8. **Delivery.** Operator CLI (`plan`/`check` read-only; `seed`/`run`/`prune` mutating), fenced
   fail-closed: the resolved database NAME must be named in `--allow-db`, and `run` refuses without
   `--confirm`. Skill `one-time-task-ledger` v1.0.0 ships in `skills-template/` + `skill-set.yaml`
   (version pinned by a test); the exact-set skill pin moved 13 → 14. Durable design:
   `docs/runbooks/maintenance-task-ledger.md`.
9. **`daemon-env` resolution (round 2).** Candidates are matched on **argv[0] basename ==
   `ensemble-prod`** (never a bare cmdline substring — a shell that merely MENTIONS the binary is not
   a daemon). An explicit selector wins: `--daemon-pid` on the CLI, or `pid`/`pidfile` on the catalog
   check (mutually exclusive). Otherwise the scan filters by the running install root and collapses
   daemon CHILDREN (a candidate whose PPID is also a candidate is dropped), so each install resolves
   to its tree root. Measured on this host: live → pid 3217783, demo → pid 3061628; with no selector
   and no install root the resolver REFUSES and names all four candidates plus the remedy.

**Entry #1 — measured state and the discrepancy.** The entry is a REGISTRATION of an intended config,
not a pending task. Re-measured independently on this host on 2026-12-06 (read-only):

- `/home/nea/.agent-browser/` EXISTS, but **`config.json` is ABSENT** — the file the task references does not exist.
- `AGENT_BROWSER_IDLE_TIMEOUT_MS` is present in **NO** process environment (full `/proc/*/environ`
  scan), **NO** systemd unit `Environment=` (`ensemble-main.service`, `ensemble-demo.service`),
  **NO** unit file, **NO** `.env` file, and **NOWHERE** in the repository.
- Live daemon `/home/nea/agents-ensemble/current/ensemble-prod` (pid 3217783; the unit MainPID
  3217646 is the launcher shell); demo daemon pid 3061628.

⇒ **The three-link chain is NOT reproducible on this host.** Entry #1 is therefore NOT seeded as
`done`: a seed lands **`unverified`** with the measured gap recorded. The never-re-apply guarantee
applies to VERIFIED-done entries only.

## Review round — findings and dispositions

Round 1 verification was **SPLIT**: tester PASS on `97b103270` (v0.32.33); reviewer NEEDS-REVISION
with 10 findings. All ten are dispositioned:

| # | Finding | Disposition |
|---|---|---|
| 1 | `daemon-env` permanently unresolvable (single-candidate scan; 4 daemons on this host; no selector existed) | **FIXED** (`5364b9848`): argv[0]-basename matching (also kills the false candidate from any shell that merely mentions the binary), explicit `--daemon-pid` / catalog `pid` / `pidfile` (mutually exclusive), install-root filter + daemon-child collapse. Measured: live → 3217783, demo → 3061628; no selector → loud refusal naming all 4 + the remedy. Precondition documented. |
| 2 | Runbook selection step contradicted the 30-day gate | **FIXED** (`32a6add4d`): step 3 rewritten to `latest_success` + age ≥ 30 days; the "current window row exists ⇒ skip" rule removed. |
| 3 | "3 attempts" stated unqualified; only run-once is bounded | **MY DECISION: scope the wording to run-once** (do not bound check-config). Rationale: bounding a read-only check would retire the checking that is its purpose and silence a broken config. Both docs now say so; code unchanged and consistent with them. |
| 4 | HANDOFF `plan` example used two `$(mktemp -d)` ⇒ fence refuses | **FIXED** (this revision): one shell variable feeds both arguments (see § How to verify). |
| 5 | Claimed MigrationRunner round-trip unbacked by the tree | **MY DECISION: COMMIT THE TEST** (`cc50aca78`). Real runner over a scratch `migrations_dir` holding only my migration: apply → idempotent re-apply → rollback → re-apply. Mutation-proven (renaming the table in a scratch COPY reddens it). |
| 6 | "All defects were in fixtures, none in product code" was FALSE | **CORRECTED** (this revision). Two product-code defects were found in round 1 and fixed by their owners: `f09b46412` (engine — dry-run mutated; zero-check task could be marked done) and `abdc5475e` (CLI — a read-only command created the ledger table). Round 2 added a third product-code defect (`5364b9848`, the resolver). The fixture/pack defects were additional. |
| 7 | "Measured on the integration tip 33e1d24df" predated the absorb + bump | **CORRECTED** (this revision): the measurements below are on the ROUND-2 tip `fdd1b44f5`; the tester's PASS was on `97b103270` (v0.32.33). Both are stated explicitly. |
| 8 | Retention bound exists but nothing invokes `prune` | **MY DECISION: DISCLOSE as operator-enforced** (do not wire). The weekly lane is paused by constraint 4, so no auto-invocation is correct; adding a DELETE path to the mutating commands in the only fix round would be an untested mutation. Disclosed in the runbook and in § What changed (7). |
| 9 | CLI's narrower `create(checkfirst=True)` fallback unreachable because the factory declares `create_tables` | **ACCEPTED AS DISCLOSED** (reviewer: acceptable). Documented in the runbook: the mutating commands' `create_all` breadth is disclosed and bounded (no-op on a live DB where the tables exist). |
| 10 | Pack merge scar (duplicated control-2 comment fragment) | **FIXED** (`cc50aca78`). |

## What is UNTESTED

Aggregate of every module report PLUS the integration seams:

- **Postgres-side `create_all` for the new table.** Only SQLite was exercised. On a real Postgres the
  table is created by `SQLModel.metadata.create_all()` at the next daemon boot after a promote — NOT
  exercised here (no live contact). The SQLite migration IS now round-tripped through the real
  `MigrationRunner` by a committed test (round 2, finding 5).
- **Entry #1's apply against the real `~/.agent-browser/config.json`** was never executed. On this
  host a real `run` would CREATE that file and then record `failed` on the env link.
- **The CLI against a real Postgres DSN** — only SQLite was exercised.
- **The CLI `--daemon-pid` end-to-end** — the flag's forwarding is pinned by the stub harness; a real
  end-to-end CLI run needs a database.
- **`self` mode of the daemon-env resolver** (the process IS the daemon binary) — not provable from
  this lane's shells; the explicit and scanned paths are measured.
- **End-to-end monthly-window pruning** — the repository prune is unit-tested and the engine's
  delegation is tested with fakes; no real monthly cycle ran. (And nothing auto-invokes it — see 7.)
- **The skill's effect on the live `skill_bank`** — the template ships and its pins are tested; the
  boot seed service was not run here.
- **Concurrency of two ledger writers** — `ON CONFLICT DO UPDATE` exercised on SQLite only.
- **The weekly-lane integration** — by design NOT wired (the lane is paused); the engine is callable
  but no production caller invokes it yet.
- **No repo lint gate** exists for the new Python (py_compile + the test suites only).

## Known risks

- **A real `run` on this host would mutate `~/.agent-browser/config.json`.** Entry #1's checks fail
  (file absent, env link absent), so `run` applies the declared `json_key_write` — creating the file
  with `idleTimeout=7200000` — and then records `failed` on the env link. Read the plan first; `run`
  requires `--confirm`.
- **`daemon-env` needs an explicit selector on a multi-daemon host** unless the running tree is an
  install (then install-root + tree-root resolves it). The refusal is loud and actionable, never a
  false pass. Single-daemon hosts resolve by scan.
- **The mutating CLI commands request `create_tables=True`**, and the sibling factory runs
  `SQLModel.metadata.create_all(engine)` — every table in the metadata, not just the ledger (a no-op
  on a live DB where they exist; broad on a fresh one). Disclosed, bounded, accepted (finding 9).
- **Retention is operator-enforced** (finding 8): no auto-prune; the table grows one check-config row
  per task per monthly window until an operator runs `prune`.
- **The catalog loader does NOT inject `expected_present=True`** — an absent key stays verbatim and
  the engine applies the documented default.
- **`engine.prune()` has a flexible signature** (`*args` + keywords) so both call shapes work;
  `tasks` is accepted and ignored (the repo owns retention).
- **A zero-check task records `failed`** and counts toward the 3-attempt bound (fail-closed) — a
  direct API caller sees a different row than before round 1.
- **Dry-run outcomes use status `unverified`/`failed` with reason `dry-run`** (never `done`) — read
  `reason`, do not expect a literal "dry-run" status.
- **The ledger's prune spares rows whose `updated_at` is newer than `now_iso`** — a backward clock
  jump stalls pruning until recovery (logged at WARNING).
- **The exact-set skill pin now reads 14** — a 15th skill must edit that pin (by design).
- **The weekly maintenance lane `central-maintenance-weekly-v2` remains PAUSED**; nothing here
  resumes or depends on it. Its 14-day GC deadline (2026-12-19) is a separate decision.
- **Process:** two coder instances stalled in the daemon's dispatch queue (no turn, no writes for
  >1 h) in round 1 and were terminated and replaced; no work was lost. Anomalies `18673c98`
  (queue/revive stall) and `9a973cb1` (explore timeout).

## How to verify

On the MERGED tree (a venv with the project installed; the house scrubbed runner scrubs `POSTGRES_*`
per variable — never the glob form):

```bash
cd <task-worktree>

# 1. the full module suite — expected: 173 passed
ENSEMBLE_SELF_ENV=dev bash scripts/run_tests_scrubbed.sh \
  tests/unit/services/test_maintenance_task_catalog.py \
  tests/unit/services/test_maintenance_task_engine.py \
  tests/unit/services/test_maintenance_task_verifiers.py \
  tests/unit/repositories/test_maintenance_task_ledger_repository.py \
  tests/unit/test_maintenance_task_ledger_cli.py \
  tests/unit/test_maintenance_task_ledger_skill_pin.py \
  tests/unit/test_maintenancer_skill_versions_consistent.py -q

# 2. the acceptance pack — expected: RESULT: PASS (15 legs)
timeout 300 env ENSEMBLE_SELF_ENV=dev bash test/packs/maintenance_task_ledger_unit_test.sh

# 3. read-only CLI smoke — ONE directory variable feeds BOTH arguments (the fence
#    compares the resolved database NAME, so two mktemp calls would refuse — finding 4)
SCRATCH="$(mktemp -d)"
python3 scripts/maintenance/one_time_tasks.py catalog
python3 scripts/maintenance/one_time_tasks.py plan \
  --db-url "sqlite:///$SCRATCH/ledger.db" --allow-db "$SCRATCH/ledger.db" --json
#    ^ plan must exit 0, report "ledger_table_present": false, and create NOTHING
rm -rf "$SCRATCH"

# 4. the daemon-env resolver on a multi-daemon host (finding 1)
python3 - <<'PY'
from daemon.services.maintenance_task_verifiers import _resolve_daemon_pid as r
print("live", r(install_root="/home/nea/agents-ensemble")[:2])
print("demo", r(install_root="/home/nea/agents-ensemble-demo")[:2])
print("none", r()[:2])   # must be (None, 'unresolvable') with all candidates named
PY
```

**Measured on the ROUND-2 integration tip `fdd1b44f5`** (2026-12-06): suite **173 passed / 0 failed**;
pack **RESULT: PASS, exit 0** — L0 scrub pair, sibling imports, L1a, L1b, L1c ×4, the structural
no-run/no-seed/no-prune/no-apply proof, row-hash no-mutation, file-hash no-mutation, control 1 (a
done task is never re-selected), LEG A + LEG B (a failed task is recorded `failed` with `ok=false`
evidence). Both negative controls re-ran explicitly: **14 passed**. The resolver one-liner prints
live → pid 3217783, demo → pid 3061628, none → `unresolvable` naming all four.

*(For the record: the sonic-tester's round-1 PASS was measured on `97b103270` = v0.32.33, the
pre-fix tree. The numbers above are the post-fix tree.)*

## Bash-raises used

**None.** No command exceeded the 600 s default and no raise was requested or consumed. The
acceptance pack ran under an outer `timeout 300` inside a ≤ 400 s bash call. Long release-cycle steps
(PyInstaller build, frontend build, npm ci) ran under `proc` (background) — the proc rule, not a
raise.

## Complexity self-assessment

**medium** — the verdict reached at §2.5 after the explore + plan, BEFORE any dispatch, and unchanged
by the fix round. Four modules with disjoint file sets; an additive, reversible schema change with a
clear house precedent; the load-bearing logic (never-re-apply, verify-first, failed ≠ done,
plan-mutates-nothing) testable in isolation; no live contact; no dependency on the paused weekly
lane. No handover was raised and no override occurred.

**Correction to the round-1 record (finding 6):** round 1's self-assessment said "Integration found
four defects, ALL in test fixtures or the pack script … none in the product code". That was WRONG.
Three product-code defects were found and fixed by their owners across both rounds —
`f09b46412` (engine: dry-run mutated the filesystem; a zero-check task could be recorded done),
`abdc5475e` (CLI: a read-only command created the ledger table), and `5364b9848` (verifiers: the
daemon-env resolver could never resolve on a multi-daemon host). The fixture/pack defects (a
self-repairing "failed" control plus a vacuous escape hatch, a literal `\n` in a fixture, a deleted
`done_tokens`, a merge scar) were additional. None were hand-edited by the integrator.
