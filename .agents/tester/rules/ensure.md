# Quality Requirements

## How to use this file
- **Pack-mapped**: requirements reference packs in PACKS.md (or static checks), NOT bare `pytest` commands. Resolve each requirement to its pack before validating.
- **Scoped by blast radius**: validate only requirements relevant to the change set. Never run the full list unless blast-radius determines the change is big/critical/architecture (then also run the Release Gate).
- **Run as packs**: every validation executes as a pack (or ad-hoc pack) with the dual-layer 5-min timeout — NEVER as a bare, unbounded `pytest` command. Even the release-gate full suite runs via packs (parallel, each ≤ 5 min), not `pytest tests/`.
- **Quarantine-aware**: tests in `.agents/tester/QUARANTINE.md` are skipped and do not fail a requirement. Pre-existing failures must be quarantined, not left to permanently red the gate.
- **No `-x`**: never use pytest `-x` (stop-on-first-failure) for suite runs — it hides the full picture. Use `--tb=short -q` and review all failures.
- **Gate tiers**: any dual-side regression leg runs per the **Gate Tiers** section below — tier chosen BEFORE the run; recipes loaded from `.agents/tester/skills/` (deterministic path, never `skill_search` discovery).

## Gate Tiers (tiered gate doctrine — user-approved 2026-10-26/31)

Every regression gate picks its tier BEFORE running. Escalation Tier 1→2 via the core-seam list is MECHANICAL, never a judgment call; the promote-blocking (release-gate) arm inherits the Release Gate's pre-existing judgment trigger. This section is the contract; execution detail lives in the recipe skill bodies under `.agents/tester/skills/` — those dirs are THE gate recipes.

- **Tier 0 — no regression leg.** Docs-only / `.agents/` / test-only diffs. Changed-pack PASS covers the gate.
- **Tier 1 — DEFAULT for feature lanes.** Blast-radius leg: scoped dual-side FAILED-list diff over the declared blast radius.
  - Budget: **≤ 30 min HARD, fail-loud** — abort + report + ONE auto re-scope attempt; never silent grinding.
  - Recipe: `.agents/tester/skills/blast-radius-leg/` — READ the skill body before executing.
- **Tier 2 — whole-tree dual-side.** Trigger: the diff touches a **core seam** — mechanical path-prefix list: `daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`, `daemon/services/job_queue_service.py` (list grows only by amendment here) — OR the gate is promote-blocking (release gate).
  - Budget: ≤ 90 min advisory; fail-loud reporting still applies.
  - Recipes: `.agents/tester/skills/whole-tree-base-proven-diff/` or `.agents/tester/skills/regression-ab-partition-run/` — fast execution is baked into the bodies (xdist `-n auto` within a leg, or mrpr-style measured-rate shard sizing); consumers must NOT hand-roll slow runners.

All tiers — non-negotiable:
- **Mandatory recipe load:** before executing any gate leg, READ the recipe skill body for that tier. Gate-critical recipes must not depend on probabilistic `skill_search` discovery.
- **Node-cap + measured-rate projection guard:** before legs, project wall-clock from measured collection/test rate; projected OR actual breach → STOP + report + one re-scope.
- **Pre-exclusion registry** (REGRESSION legs only — the Release Gate's live-daemon E2E items below are the sanctioned exception). Excluded by default, WITH named compensating pins: `tests/performance/test_message_api_cost.py` (>300s solo, rc=124 at every bisection level; pin: `regression_performance` pack); e2e cells requiring a live `:8079` daemon (pin: `e2e_workflows_ensure_test`, Release Gate); `tests/packs/g7` sys.exit(0) collection trap (pin: packs run via their registered scripts, never via collection).
- **Proof form (unchanged):** mechanical derivation → declared set → `--collect-only` slicing proof (executed == declared, counts recorded) → identical commands both legs → red-at-base ≠ net-new → 3× flaky isolation on diff nodes only. FAILED-digest comparison per `.agents/tester/skills/failed-digest-equality-gate/`.
- **Budget tension resolved:** the 5-min cap stays for individual test PACKS; gate-level budgets are the Tier budgets above (30/90 min). A gate leg composes packs/shards — each shard still runs under its own explicit timeout.

## Core (always-on, fast, pack-mapped)
Validated on every test request, scoped to the change set's packs.

### Critical
- [ ] No regressions in changed packs — every pack in the blast-radius change set returns PASS
  - Validation: run the scoped packs (see PACKS.md); all PASS
- [ ] Deadlock / concurrency integrity — pack `concurrency_atomic_unit_test` PASS (includes `test_deadlock_fix.py`, cascade races, observer race, instance/project atomic locks)
  - Validation: `timeout 300 bash <concurrency pack>` or equivalent pack run
- [ ] No sync DB calls on the asyncio event loop — covered by `concurrency_atomic_unit_test` (thread-identity tests verify `asyncio.to_thread` wrapping for all DB helpers)
  - Validation: pack PASS
- [ ] `dev.sh` includes `--timeout-graceful-shutdown 10`
  - Validation: static file check (grep `dev.sh`) — fast, no pytest

### Important
- [ ] All callers of converted async functions properly await (`_get_system_prompt_tokens`, `_compute_context_usage`, `get_queue_stats`)
  - Validation: grep / static check
- [ ] Original deadlock scenario (parent→child→complete) works without blocking
  - Validation: covered by `concurrency_atomic_unit_test`

### Nice-to-have
- [ ] No dead code from the fix (deleted code was truly unused)
  - Validation: import check / grep

## Satellites — roll + re-ensure

Scoped to the satellite ensure/roll change set (`daemon/satellites/**`,
`daemon/services/port_holder.py`, `daemon/repositories/satellites/**`, the
satellite hook in `daemon/api.py`, `daemon/config.py` roll + re-ensure knobs).
Contract: `roll-silent-exit-fix-plan.md` DD1–DD9 + `decisions.md` §0b
rulings 1–9 / D13.

- [ ] **No silent END (G1/DD1)** — every ensure exit emits one `daemon.satellites`
  outcome log line + one terminal audit row
  - Validation: pack `satellites_roll_mutation_test` (M1: silent lost-race return restored ⇒ RED); unit emitter/dedupe pins in `satellites_unit_test`
- [ ] **Lost-race only for a verified peer (G3/DD2)** — `started:lost-race` requires
  unit ACTIVE + live MainPID + listener + `/views/livez` (`peer_verified=true`)
  - Validation: `satellites_unit_test` (peer verified vs deactivating vs ghost vs raising query); `satellites_roll_rehearsal_test` S4-FULL is never `started:lost-race`
- [ ] **In-roll bounded retry (G4/DD3)** — ghost collision retries under the caps;
  exhausted ⇒ `start-failed:unit-busy` + alarm with every failed `systemd-run`
  rc/stderr in the detail
  - Validation: `satellites_unit_test` (retry succeeds; exhausted shape); `satellites_roll_mutation_test` (M4: attempt cap ignored ⇒ RED); `satellites_roll_rehearsal_test` S4-FULL
- [ ] **Occupancy-unresolvable is loud (G2/DD4)** — refusal row keeps its name AND
  raises an alarm; `port_holder` emits ONE summary WARNING per scan with
  `port=`, `unresolved_fd_dirs=`, `inode_resolved=`, accurate reason labels
  (per-pid at DEBUG)
  - Validation: `satellites_unit_test` (port_holder aggregation); `satellites_roll_rehearsal_test` S1 (alarm present)
- [ ] **`start-pending` write-ahead + roll generation (G5/DD5)** — `kill-pending →
  killed → start-pending(roll_generation=K) → terminal(roll_generation=K)`
  - Validation: `satellites_unit_test` (ordering + linkage); `satellites_roll_rehearsal_test` linkage assert
- [ ] **Verified before done (G3/DD6)** — `started:ok` only with
  `replacement_verified=true`; an unverified post-start path lands on
  `started:unhealthy-after-bound` + alarm
  - Validation: `satellites_unit_test`; `satellites_roll_rehearsal_test` S2-FULL/S3-FULL `started:ok` + `replacement_verified=true`
- [ ] **Done-callback (G6/DD7)** — the `satellite-ensure` task's callback logs the
  terminal result, alarms + writes `ensure:exception` on a raised task, WARNs on
  cancellation, never raises
  - Validation: `satellites_unit_test` (done-callback normal/exception/cancelled); `satellites_roll_mutation_test` (M3: registration removed ⇒ RED)
- [ ] **Rig rehearse + controls (G3/G4)** — ghost shape ends LOUD (or verified ok);
  bare-Popen roll `kill-pending → killed → started:ok`; port-free START
  `started:ok` + livez
  - Validation: pack `satellites_roll_rehearsal_test` (S4-FULL, S2-FULL, S3-FULL, S1)
- [ ] The promote verifies the satellite after commit and is NON-FATAL — `satellite_handback_check` (scripts/upgrade/lib.sh, wired `promote.sh:1259` after the readyz-green commit) journals `satellite rolled: ok` / `satellite rolled: FAILED <reason>` (unit-inactive | no-mainpid | listener-count=<n> | livez=<code> | timeout) / `satellite handback: skipped (…)` per managed deployment (default the armed live row), every verdict returns 0, and the promote's exit code is unchanged by a FAILED verdict
  - Validation: pack `satellites_promote_handback_test` PASS (seven verdict shapes + both skip rows + the non-fatal exit-code contract + the .env secret-hygiene fence + the systemctl-stub tripwire)
- [ ] **Re-ensure monitor — DEFAULT ON (G8/DD9)** — a monitor loop runs BESIDE
  the boot ensure (the SAME deps + manifest + audit repo) and re-runs the
  ensure when a managed satellite is not serving while the kingdom-node is up.
  It stands down while the boot ensure task is in flight / the main is not up
  (boot epoch unset or readiness not green) / a mid-roll row
  (`kill-pending|killed|start-pending`) is younger than `3 × post_start_wait_s`
  / the satellite is HEALTHY (unit ACTIVE + live MainPID + a listener on the
  declared port + livez **200** — a 503-stale satellite is NOT healthy). Every
  attempt is audited (`reensure:attempt` → `reensure:recovered` on a verified
  `started:ok`/`left-alone`); the bounded cap ends LOUD
  (`reensure:exhausted` + alarm) and a cooldown precedes a FRESH cycle — never
  a permanent blind spot, never a thrash. The alarm leg speaks the PRODUCTION
  house shape (`make_default_alarm` ⇒ `alarm(outcome, detail_dict)`, ONE dict
  — never unpacked kwargs, or the nest-anomaly record never lands), and the
  newest-row read only accepts a row ATTRIBUTABLE to this deployment
  (`deployment_name` AND `env_name` must both match — a NULL identity is not
  attributable and never shadows the newest attributable row)
  - Validation: pack `satellites_monitor_pins_test` PASS ((a) a DROPPED satellite ⇒ EXACTLY N bounded attempts then the loud terminal; (b) a HEALTHY satellite ⇒ never re-ensured; (c)/(d)/(e)/(f)/(g)/(h)/(i)/(j) the stand-down, recovery, kill-switch, loop-resilience, S1-shape, production-alarm and row-attribution pins; mutation-proven M5–M9)
- [ ] **Monitor wiring + shutdown + knobs (G8/DD9)** — the monitor is built in
  the ensure-scheduling block (right after the ensure task + its done-callback)
  and cancelled (bounded cancel-await) in the shutdown block next to the ensure
  task; the knobs are `services.satellites_reensure_*` (env
  `ENSEMBLE_SATELLITES_REENSURE_*`; defaults: enabled **true**, initial delay
  45 s, interval 30 s, base backoff 2 s, max backoff 120 s, max attempts 5,
  cooldown 600 s). The kill switch `ENSEMBLE_SATELLITES_REENSURE` (house false
  tokens `0`/`false`/`no`/`off`) ⇒ the loop NEVER starts (one INFO log at
  boot, no audit rows)
  - Validation: `satellites_unit_test` (the monitor pins + the real-`satellite_ensure` leg); `satellites_monitor_pins_test` mutation leg (M8 main-up guard dropped ⇒ RED)

- [ ] **The monitor never retries a deterministic refusal (amendment C3)** — `skipped-gate`
  and `refused-predicate:*` ⇒ stand down with NO attempt consumed and NO exhausted alarm;
  `ENSEMBLE_SATELLITES_ENSURE=0` stops the monitor at `start()`; a gate reporting
  `armed=False` ⇒ stand down
  - Validation: pack `satellites_monitor_pins_test` (M12 skipped-gate stand-down disabled ⇒ RED; M13 refused-predicate stand-down disabled ⇒ RED; M14 the `ENSEMBLE_SATELLITES_ENSURE=0` kill switch disabled ⇒ RED)
- [ ] **"Cannot see the unit" is not "unit is gone" (amendment W1)** — a unit state carrying
  `error` ⇒ UNKNOWN ⇒ stand down, ZERO ensure calls
  - Validation: pack `satellites_monitor_pins_test` (M15: the error-shape guard disabled ⇒ RED)
- [ ] **The monitor may never die silently (amendment W3)** — both sleeps inside the `try`;
  a monitor done-callback logs ERROR + alarms on unexpected termination; a clean cancel is silent
  - Validation: pack `satellites_monitor_pins_test` (M16: the initial sleep moved outside the try ⇒ RED; M19: the done-callback alarm dropped ⇒ RED)
- [ ] **The monitor's audit I/O is bounded and off the event loop (amendment W2)** — the audit
  write is timeout-bounded; the audit read goes through the injected `to_thread`
  - Validation: pack `satellites_monitor_pins_test` (M18: the failed-`reensure:*`-row alarm dropped ⇒ RED)
- [ ] **The mid-roll guard keys on the roll-generation linkage (amendment W7)** — an OPEN roll
  (a roll-progress row with no newer terminal row of the same generation) stands down
  regardless of age; the age window is a backstop only
  - Validation: pack `satellites_monitor_pins_test` (M17: the linkage ignored ⇒ RED)
- [ ] **The monitor's own rows are mutation-proven (amendment)** — `reensure:attempt` and
  `reensure:recovered` each have a mutant
  - Validation: pack `satellites_monitor_pins_test` (M10: the attempt row dropped ⇒ RED; M11: the recovered row mislabelled ⇒ RED)
- [ ] **DD6 conformance on the roll path (amendment W6)** — `started:ok` requires unit ACTIVE +
  live MainPID + listener + `/views/livez` (+ the `_verify_new_release` verdict on the E13
  roll path); an ABSENT `replacement_verified` key is NOT a proof; a path that cannot prove
  the tuple lands `started:unhealthy-after-bound` + alarm
  - Validation: pack `satellites_roll_mutation_test` (M21: the DD6 unit half dropped ⇒ RED; M22: the absent-key proof ⇒ RED); `satellites_roll_rehearsal_test` S2-FULL still lands `started:ok`
- [ ] **The G1 LOG half is pinned (amendment)** — every terminal outcome emits the
  `daemon.satellites` outcome LOG LINE, not only the audit row
  - Validation: pack `satellites_roll_mutation_test` (M20: the emitter's log call dropped ⇒ RED)
- [ ] **Occupancy reads are bounded (reviewer item #13)** — every occupancy `to_thread` read
  is timeout-bounded; a timeout surfaces as an unreadable occupancy (loud refusal), never a
  silent success
  - Validation: `satellites_unit_test` (the bounded occupancy read pins)

## Release Gate (slow — big/critical/architecture changes ONLY)
Run ONLY when blast-radius determines the change is big/critical (cross-module, architecture refactor, release). Each item must still run under a `timeout` wrapper; prefer converting each to a mock-test pack (daemon mocked) so it runs under the 5-min cap without `./dev.sh`.

### Prerequisites
- Daemon running: `./dev.sh` (health at `<host>:<port>`)
- SSL certs clean: `unset SSL_CERT_FILE SSL_CERT_DIR` before each run
- Timeout override: `PYTEST_TIMEOUT=280` + `--override-ini="timeout=280"` (pyproject default `timeout=30` kills E2E prematurely)
- **Queue cleanup before each test**: check `GET /api/jobs?status=pending` for leftover jobs. If any exist, clean them up (cancel/delete) before running — leftover pending jobs from previous runs block defer queue admission and cause false failures.
- Run tests **one by one** (each makes real LLM calls; combined exceeds 5-min cap)

### Critical (release-gate)
- [ ] Full non-integration suite green (excluding QUARANTINE.md)
  - Validation: run ALL non-integration packs (see PACKS.md) in parallel, each with the 5-min cap; quarantined tests skipped. NOT a bare `pytest tests/` — run via the packs.
- [ ] E2E: Normal parent→child workflow completes (happy path)
  - Validation: `timeout 300 bash test/packs/e2e_workflows_ensure_test.sh` or `PYTEST_TIMEOUT=280 timeout 300 .venv/bin/pytest tests/e2e/test_e2e_workflows.py --override-ini="addopts=" --override-ini="timeout=280" -m integration -k "test_parent_child_workflow_happy_path" --tb=short -q`
- [ ] E2E: Pause after spawn, then resume works correctly
  - Validation: same pattern, `-k "test_pause_after_spawn_then_resume"`
- [ ] E2E: Terminate after spawn, then revive documented
  - Validation: same pattern, `-k "test_terminate_after_spawn_then_revive"`
- [ ] E2E: 3-level cascade (leader→tester→staggered workers): reports delivered, no premature completion, no stuck completion, state switching
  - Validation: `timeout 300 bash test/packs/e2e_workflows_ensure_test.sh` or `PYTEST_TIMEOUT=280 timeout 320 .venv/bin/pytest tests/e2e/test_e2e_workflows.py --override-ini="addopts=" --override-ini="timeout=280" -m integration -k "test_three_level_cascade_reports" --tb=short -q`
