# HANDOFF — one-time-task-ledger (sonic-team, FROZEN [sonic-handoff-v2])

**Commission:** a one-time / config-check task list for the weekly maintenance run — the catalog
says WHAT the tasks are, the ledger says WHAT HAS RUN, and a task is done only because it was
VERIFIED. **STAGE ONLY — no promote, no nonce, no live contact.**

## Provenance

| Fact | Value |
|---|---|
| Integration base (`origin/latest` at worktree creation) | `5609f62dbe0be3f77dc20067cb990d4a5c410409` (v0.32.31) |
| Integration branch | `feature/one-time-task-ledger` |
| Integration tip (pre-bump) | `33e1d24dff3af605287328ff0e0787cab2bf6117` |
| Module tips | catalog `eb704736d` · ledger `83daf7aab` · engine `f09b46412` · delivery `1ccf47425` |
| Merge commits | `97c04c819` (catalog) · `4529a4f9d` (ledger) · `98188c494`+`c7cfc6c74` (engine) · `311697c70`+`7175da9e5`+`06c742f61`+`33e1d24df` (delivery) |
| Plan-open explore | **TIMED OUT at 300 s and returned nothing.** The one-explore bound is hard, so it was not re-called; the module briefs carried source-derived house findings instead. No stored experience was consumed by this commission. |
| Release slot | **v0.32.33** — re-derived: origin carries v0.32.0…v0.32.32 contiguously, and `releases/v0.32.32` is already staged. The brief's "next free v0.32.32" was stale. |

## Files touched across modules

**otl-catalog** (`eb704736d`)
- `agents/maintenancer/one-time-tasks.yaml` (NEW — the catalog; entry #1)
- `daemon/services/maintenance_task_catalog.py` (NEW — loader/validator/secret-lint)
- `tests/unit/services/test_maintenance_task_catalog.py` (NEW)

**otl-ledger** (`83daf7aab`)
- `daemon/repositories/maintenance_task_ledger/__init__.py` (NEW)
- `daemon/repositories/maintenance_task_ledger/models.py` (NEW)
- `daemon/repositories/maintenance_task_ledger/repository.py` (NEW)
- `daemon/migrations/versions/20261206_013000_create_maintenance_task_ledger.sql` (NEW)
- `daemon/repositories/__init__.py` (EDIT — model registered for `create_all`)
- `daemon/repositories/factory.py` (EDIT — `create_maintenance_task_ledger_repository`)
- `tests/unit/repositories/test_maintenance_task_ledger_repository.py` (NEW)

**otl-engine** (`f09b46412`)
- `daemon/services/maintenance_task_engine.py` (NEW — plan/run/seed/prune)
- `daemon/services/maintenance_task_verifiers.py` (NEW — json_key / env_var / json_key_write)
- `tests/unit/services/test_maintenance_task_engine.py` (NEW)
- `tests/unit/services/test_maintenance_task_verifiers.py` (NEW)

**otl-delivery** (`1ccf47425`)
- `scripts/maintenance/one_time_tasks.py` (NEW — plan/check/seed/run/prune/catalog CLI)
- `agents/maintenancer/skills-template/one-time-task-ledger.md` (NEW — skill v1.0.0)
- `agents/maintenancer/skill-set.yaml` (EDIT — the 14th skill entry)
- `tests/unit/test_maintenance_task_ledger_cli.py` (NEW)
- `tests/unit/test_maintenance_task_ledger_skill_pin.py` (NEW)
- `test/packs/maintenance_task_ledger_unit_test.sh` (NEW — the acceptance pack)
- `.agents/tester/PACKS.md` (EDIT — registration row, verdict placeholder)
- `docs/runbooks/maintenance-task-ledger.md` (NEW — the durable DESIGN doc)
- `tests/unit/test_maintenancer_skill_versions_consistent.py` (EDIT — exact-set pin 13 → 14)

**Total:** 23 files, +7703 / −1.

## What changed

A new maintenance capability ships, dormant by design (the weekly lane stays paused):

1. **The catalog is the WHAT.** `agents/maintenancer/one-time-tasks.yaml` is versioned in the
   repo, never generated at runtime, and ships in the release payload (`stage.sh` copies the whole
   `agents/` tree), so an installed tree reads it at
   `<install>/current/agents/maintenancer/one-time-tasks.yaml`. It carries **path + key name only —
   no secret value and not even a hash**; a lint rejects secret-shaped field names and secret-shaped
   values (including a bare sha256 digest). Entry #1 (`agent-browser-idle-timeout-2h`) is the worked
   example.
2. **The ledger is the WHAT-HAS-RUN.** New Postgres table `maintenance_task_ledger`
   (composite PK `task_id`+`window_key`; `status` ∈ pending | unverified | failed | done; TEXT ISO
   timestamps; `evidence_json` JSONB). It is the ONLY source of truth for done-ness — editing the
   catalog can never silently un-do work.
3. **Selection, per weekly run.** A `run-once` task is selected iff it has no verified `done` row;
   once verified it is NEVER re-selected or re-applied. A `check-config` task is re-verified when its
   last successful check is ≥ 30 days old, and it is READ-ONLY. Every task answers "why selected /
   why skipped".
4. **Done == verified.** `run()` verifies FIRST and applies nothing when the checks already hold
   (never clobber a working config); it applies a declared change only when a check fails, then
   re-verifies. A failed check never sets `completed_at`, so a broken config cannot silence itself
   for 30 days. Attempts are bounded at 3, then the task escalates to a human — visible, never
   retried forever, never marked done.
5. **Plan mode mutates nothing — provably.** `plan` (and `check`) open the ledger with
   `create_tables=False`, probe table presence read-only, and use a null ledger whose write methods
   RAISE. Proven end to end: no row change (count + content hash), no file change, and on a fresh
   database not even the SQLite file is created.
6. **Seeding is evidence-gated.** `seed` registers a task `done` ONLY if its chain verifies at seed
   time; otherwise it lands `unverified` — a first-class honest state carrying the measured gap.
7. **Retention bound at birth.** One row per run-once task plus one row per check-config task per
   monthly window, pruned to the newest 12 windows; run-once rows are never pruned and each task's
   newest successful check-config row is protected.
8. **Delivery.** The operator CLI (`plan`/`check` read-only; `seed`/`run`/`prune` mutating) is
   fenced fail-closed: the resolved database NAME must be named in `--allow-db`, and `run` refuses
   without `--confirm`. The maintenancer skill `one-time-task-ledger` v1.0.0 ships in
   `skills-template/` + `skill-set.yaml` (a skill that is not delivered is not a rule), its version
   pinned by a test; the exact-set skill pin moved 13 → 14. The durable design lives in
   `docs/runbooks/maintenance-task-ledger.md`.

**Entry #1 — measured state and the discrepancy (the brief's most important sentence).** The entry
is a REGISTRATION of an intended config, not a pending task, and the chain was re-measured
independently on this host on 2026-12-06 (read-only):

- `/home/nea/.agent-browser/` EXISTS, but **`config.json` is ABSENT** — the file the task references does not exist.
- `AGENT_BROWSER_IDLE_TIMEOUT_MS` is present in **NO** process environment (full `/proc/*/environ`
  scan), **NO** systemd unit `Environment=` (`ensemble-main.service`, `ensemble-demo.service`),
  **NO** unit file, **NO** `.env` file, and **NOWHERE** in the repository.
- Live daemon `/home/nea/agents-ensemble/current/ensemble-prod` (pid 3217783; the unit MainPID
  3217646 is the launcher shell); demo pid 3061628/3061633.

⇒ **The three-link chain is NOT reproducible on this host.** Entry #1 is therefore NOT seeded as
`done`: on this host a seed lands **`unverified`** with the measured gap recorded. The
never-re-apply guarantee applies to VERIFIED-done entries only.

## What is UNTESTED

Aggregate of every module report PLUS the integration seams this merge created:

- **Postgres-side `create_all` for the new table.** Only in-memory SQLite was exercised. On a real
  Postgres the table is created by `SQLModel.metadata.create_all()` at the next daemon boot after a
  promote — NOT exercised here (no live contact). The SQLite migration WAS round-tripped through the
  real `MigrationRunner` (apply → re-apply idempotent → rollback).
- **Entry #1's apply against the real `~/.agent-browser/config.json`** was never executed. On this
  host a real `run` would CREATE that file and then record `failed` on the env link (see risks).
- **The CLI against a real Postgres DSN** — only SQLite was exercised.
- **The engine's `daemon-env` resolver against a real `ensemble-prod` process** — only the
  self-scan and explicit-pid paths were exercised.
- **`check-config` monthly-window pruning end to end** — the repository prune is unit-tested and the
  engine's delegation is tested with fakes; no end-to-end monthly cycle was run.
- **The skill's effect on the live `skill_bank`** — the template ships and its pins are tested; the
  boot seed service was not run here.
- **Concurrency of two ledger writers** — `ON CONFLICT DO UPDATE` exercised on SQLite only.
- **The weekly-lane integration** — by design NOT wired (the lane is paused); the engine is callable
  but no production caller invokes it yet.
- **No repo lint gate exists** for the new Python (py_compile + the test suites only).

## Known risks

- **A real `run` on this host would mutate `~/.agent-browser/config.json`.** Entry #1's checks fail
  (file absent, env link unresolvable), so `run` applies the declared `json_key_write` — creating the
  file with `idleTimeout=7200000` — and then records `failed` on the env link. Read the plan first;
  `run` requires `--confirm`. This is the intended apply-once semantics, but it IS a write to the
  user's home directory on the first real run.
- **The mutating CLI commands request `create_tables=True`**, and the sibling factory runs
  `SQLModel.metadata.create_all(engine)` — which creates EVERY table in the metadata, not just the
  ledger. On a live DB those tables already exist (no-op); on a fresh DB it creates all of them.
  Bounded (the daemon's own boot `create_all` would create the same set) but broader than one table.
- **The catalog loader does NOT inject `expected_present=True`** — an absent key stays verbatim and
  the engine applies the documented default. A future caller must not assume the key exists.
- **`engine.prune()` has a flexible signature** (`*args` + keywords) so both the positional and the
  keyword-only call shapes work; `tasks` is accepted and ignored (the repo owns retention).
- **A zero-check task now records `failed`** and counts toward the 3-attempt bound (fail-closed,
  intended) — a direct API caller sees a different row than before this change.
- **Dry-run outcomes use status `unverified`/`failed` with reason `dry-run`** (never `done`) — a
  consumer must read `reason`, not expect a literal "dry-run" status.
- **The ledger's prune spares rows whose `updated_at` is newer than `now_iso`** — a backward clock
  jump stalls pruning until recovery (logged at WARNING).
- **The exact-set skill pin now reads 14** — a 15th skill must edit that pin (by design).
- **The weekly maintenance lane `central-maintenance-weekly-v2` remains PAUSED** and nothing here
  resumes or depends on it; its 14-day GC deadline (2026-12-19) is a separate decision. The shipped
  skill states that it stays dormant until an operator resumes the lane.
- **Process:** two coder instances stalled in the daemon's dispatch queue (no turn, no writes for
  >1 h) and were terminated and replaced; no work was lost. The §8 bounce loop was unusable against
  them — recorded as nest anomalies `18673c98` (queue/revive stall) and `9a973cb1` (explore timeout).

## How to verify

Run on the MERGED tree (a venv with the project installed; the commands below use the house
scrubbed runner, which scrubs `POSTGRES_*` per variable — never the glob form):

```bash
cd <task-worktree>

# 1. the full module suite — expected: 160 passed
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

# 3. read-only CLI smoke (no database needed for these two)
python3 scripts/maintenance/one_time_tasks.py catalog
python3 scripts/maintenance/one_time_tasks.py plan \
  --db-url "sqlite:///$(mktemp -d)/ledger.db" --allow-db "$(mktemp -d)/ledger.db" --json
#    ^ plan must exit 0, report "ledger_table_present": false, and create NOTHING
```

**Measured on the integration tip `33e1d24df`:** suite **160 passed / 0 failed**; pack
**RESULT: PASS, exit 0** — L0 scrub pair, sibling imports, L1a (27), L1b (15), L1c ×4 (19/51/21/9),
the structural no-run/no-seed/no-prune/no-apply proof, row-hash no-mutation, file-hash no-mutation,
control 1 (a done task is never re-selected), LEG A + LEG B (a failed task is recorded `failed`
with `ok=false` evidence). The module owner's integrated-extract run and the integrator's run agree.

## Bash-raises used

**None.** No command exceeded the 600 s default and no raise was requested or consumed. The
acceptance pack ran under an outer `timeout 300` inside a ≤ 400 s bash call. Long release-cycle
steps (PyInstaller build, frontend build) run under `proc` (background) per the bash discipline —
that is the proc rule, not a raise.

## Complexity self-assessment

**medium** — the verdict reached at §2.5 after the explore + plan, BEFORE any dispatch. Four modules
with disjoint file sets; an additive, reversible schema change with a clear house precedent; the
load-bearing logic (never-re-apply, verify-first, failed ≠ done, plan-mutates-nothing) testable in
isolation; no live contact; no dependency on the paused weekly lane. No handover was raised and no
override occurred. Integration found four defects, ALL in test fixtures or the pack script (a
read-only command that created the table; a self-repairing "failed" control plus a vacuous escape
hatch; a literal `\n` in a fixture; a deleted `done_tokens` definition) — none in the product code,
and each was returned to its owning coder rather than hand-edited.
