# Fix Plan: satellites promote-time ROLL silent-exit + DEFAULT-ON re-ensure monitor

**Commission:** FIX — stage only, NO promote, NO live acts. **Date:** 2026-12-20
**Base:** `672022fce` (= v0.32.114) · **Branch / Worktree:** `feature/satellites-roll-silent-exit` @ `/home/nea/ensemble-src-wt-satellites-roll-silent-exit`
**Status:** PLAN-FOR-REVIEW — written BEFORE coding (commission deliverable). Binding rulings: `decisions.md` §0b + D13.
**Evidence base:** Dev Report 2026-12-20 (coder trace + independent `code-review` pass, all C1–C13 CONFIRMED) and the tester's deterministic repro `.agents/tester/RESULTS/2026-12-20-satellites-roll-silent-exit-repro.md` (rig `/tmp/satellites-roll-repro-csdPj5/`).

## 0. Root cause (confirmed — two silent paths, not one)

- **(A) Ghost collision → "benign lost race".** Roll: `kill-pending` → `killed` → START leg `systemd-run --user --unit=<same name>` hits the still-registered dying transient unit (`already-exists`; tester S4-FULL = lingering cgroup member, `Transient=true` rule 1; live incident = collected ghost, `fragment_path=null/transient=false` rule 2). G3 reads collider state AFTER the collision → `started:lost-race` → END with **no log, no alarm, no replacement** (`ensure.py` @672022fc :1527-1546). The boot task is fire-and-forget (`api.py:1308-1325`, no done-callback).
- **(B) Occupancy unresolvable.** Listener pid cannot be resolved (non-dumpable / unreadable fd dir) → `refused-version-unestablished` / `listener-pid-unresolvable` → no kill, **no alarm, no log** (tester S1).
- `port_holder` fd-dir warnings (`(permission)` hard-coded for any OSError) are incidental scan noise — defect, not cause.

## 1. Goals (binding — from the commission; HOW is the lane's)

| # | Goal |
|---|---|
| G1 | Every exit of the ensure emits an outcome **log line + audit row** (lost-race both subcases, raising `query_state_fn`, start-refused, occupancy-unresolvable, generic passthrough). No silent END in `ensure.py`. |
| G2 | Occupancy-unresolvable ⇒ named loud refusal (log + alarm + audit), feeds the monitor. `port_holder` noise aggregated with port context. |
| G3 | Replacement **verified before the roll is called done**: unit ACTIVE + live MainPID + listener + `/views/livez`. `started:lost-race` ONLY when the existing unit is genuinely healthy-serving (a real lost race to a peer). |
| G4 | **In-roll bounded retry** for the ghost-window collision (wait for old-unit unload / retry `systemd-run` under bounded backoff). Pre-collision collider state captured; failed `systemd-run` stderr persisted in the outcome detail. |
| G5 | Write-ahead **`start-pending`** row before the start attempt, linked to the `kill-pending` row (roll generation). |
| G6 | **Done-callback** on the `satellite-ensure` task: terminal `EnsureResult` → log + audit; exception → alarm (pattern `_bash_reconcile_task`). |
| G7 | **Promote-time roll verifiable**: post-commit / hand-back check asserts each managed satellite active + ONE listener + edge answering; writes `satellite rolled: ok` or the named failure into the promote journal. |
| G8 | **Re-ensure monitor — DEFAULT ON**: unit inactive while main up, OR a roll did not end in a verified satellite ⇒ re-run ensure with bounded backoff; cap attempts; log + audit EVERY attempt; never thrash; never touch a healthy satellite or one mid-roll; LOUD terminal (alarm + audit) at the cap. asyncio loop at the post-initialize site, cancelled at shutdown; config knob default ON + kill switch. |
| G9 | Runbooks: "verify satellites after commit" in `docs/runbooks/satellites-cutover.md` AND the promote hand-back runbook. |

## 2. Design decisions (DD — binding for the coders)

**DD1 — Terminal-outcome contract.** One emitter (`_Auditor.finish(outcome, detail, *, level, alarm)` or equivalent) is the ONLY way `satellite_ensure` / `_handle_living` / `_handle_not_living` / `_start_and_wait` return: it logs on `daemon.satellites` (INFO ok · WARNING refusals/left-alone · ERROR failures) and commits the row (dedupe: if the terminal row was already committed by the branch, the emitter only logs). A mechanical sweep routes every `return` through it. Task boundary (api.py done-callback): `CancelledError` → WARNING log; other exception → ERROR log + alarm + `ensure:exception` audit row (detail: exc type/str, traceback head); normal `EnsureResult` → log + audit (dedupe by outcome).

**DD2 — Lost-race reclassification.** On `already-exists`: the colliding unit counts as a *peer* only if `query_unit_state` ⇒ ACTIVE + live MainPID AND listener on the declared port AND `/views/livez` OK. Then `started:lost-race` (WARNING, `peer_verified=true`, no alarm). Anything else — `deactivating`, ghost (not-found / `fragment_path=null`), inactive/failed, or the state query RAISED — is NOT benign: go to DD3.

**DD3 — In-roll bounded retry.** Capture collider state BEFORE the start attempt (one `query_unit_state` per attempt, stored in detail as `collider_state_pre`). Loop: wait for unload (`query_unit_state` ⇒ not-found/inactive) under exponential backoff, then retry `systemd-run`. Defaults: `max_attempts=6`, `base_delay_s=0.5`, `factor=2.0`, `per_wait_cap_s=5.0`, `total_cap_s=20.0` (knobs §4). Each attempt: log INFO/Warning + audit `start:retry` row? — **No new row per retry** (avoid noise); retries are logged and summarized in the terminal row's detail (`attempts`, `delays`). Exhausted ⇒ `start-failed:unit-busy` (ERROR + alarm; detail: last `collider_state_pre`, every failed `systemd-run` `rc`/`stderr[:800]`, attempts). Success ⇒ continue to the existing bounded wait + DD6 verify.

**DD4 — Occupancy-unresolvable is loud.** The living-branch refusals `refused-version-unestablished` / `listener-pid-unresolvable` (and the sibling `listener-pid-unresolvable` shapes) get WARNING/ERROR log + alarm via DD1; the row already exists — keep its outcome name (monitor keys on it). `port_holder.find_listener_holders`: per-pid unreadable-dir → DEBUG; ONE summary WARNING per scan carrying `port=`, `unresolved_fd_dirs=N`, `inode_resolved=bool`, and an accurate reason (`PermissionError` / `FileNotFound` / `OSError:<errno>`), not a hard-coded `(permission)`.

**DD5 — `start-pending` write-ahead + roll generation.** New constant `OUTCOME_START_PENDING = "start-pending"` beside `models.py:109-135`; `SatelliteAuditRepository.commit_start_pending` mirroring `commit_kill_pending` (`repository.py:60-75`); committed in `_start_and_wait` immediately BEFORE `deps.start_fn` (today :1456) **via the primitive**. Contract asymmetry (decided 2026-12-21, review finding 1): unlike kill-pending (a destructive act is REFUSED without its row), a start-pending write failure is **loud but non-blocking** — the start proceeds (constructive act; never re-create the outage shape over an audit write), ERROR log + alarm fire, and `start_pending_committed=false` rides in the terminal row's detail. Detail carries `roll_generation` = the `kill-pending` row id when the start follows a kill (thread the id from `_handle_living` :1245-1261 → `_start_and_wait`), `null` for a cold START. Terminal rows (`started:ok`, `started:lost-race`, `start-failed:*`, `start-refused:*`, `started:exited:*`) carry the same `roll_generation`. `outcome` is a TEXT column — **no migration**.

**DD6 — Verified before done.** `started:ok` requires the FULL tuple on EVERY path: unit ACTIVE + a LIVE MainPID (the unit half, read on the same tick as the probe) + listener + `/views/livez` (the health half = the probe's own verdict) AND — on the E13 roll path — the `_verify_new_release` verdict (`replacement_verified: true`). An ABSENT `replacement_verified` key is NOT a proof: the row may never claim a verification that did not happen. A path that cannot prove the tuple lands `started:unhealthy-after-bound` + alarm — never `started:ok`. (Implemented 2026-12-21 in the amendment pass: the roll path previously trusted `extra.get("replacement_verified", True)` alone, so a missing key read as a proof; the default is now False and the unit half is ANDed in. The real S2 rehearsal roll still lands `started:ok` — the tuple holds in the rig, so the conformance costs no false `unhealthy`.)

**DD7 — Done-callback.** `api.py:1308-1325`: `task.add_done_callback(_on_satellite_ensure_done)`; callback per DD1 task-boundary rules; must not raise (swallow-and-log its own errors). Pattern: `_bash_reconcile_task.add_done_callback(...)` (`api.py:1616-1618`).

**DD8 — Shared bounded-backoff helper.** `daemon/satellites/backoff.py`: pure, asyncio-friendly (`await asyncio.sleep(delay)`), injectable clock/sleep for tests; consumed by DD3 and the monitor (DD9). No systemd/DB imports.

**DD9 — Re-ensure monitor (default ON).** `daemon/satellites/monitor.py`: `SatelliteReEnsureMonitor(deps, repo, config, *, ensure_fn, query_state_fn, probe_fn, occupants_fn, alarm, logger)` with `start()`, `stop()`, `await run_once() -> outcome`. Wired in `api.py` right after the ensure task is created (:1308-1345) and cancelled in the shutdown block (:5374-5386). Per tick, for each armed deployment (`manifest.resolve_armed_deployment`):
- *Stand down (no action, counter untouched):* main not up (boot epoch unset / readiness not green) · ensure task in flight (`app.state.satellite_ensure_task` not done) · recent `kill-pending|killed|start-pending` row (< `3 × post_start_wait_s`, the mid-roll window) · satellite healthy (unit ACTIVE + listener + livez) ⇒ reset attempts/backoff.
- *Act:* unit inactive/not-found while main up, OR newest row for this env/deployment is a non-verified terminal (`started:lost-race`, `start-failed:*`, `start-refused:*`, `refused-*`, `ensure:exception`, `started:unhealthy-after-bound`) with no later `started:ok` ⇒ log INFO + audit `reensure:attempt` (detail: trigger, attempt n/N, delay) ⇒ `await ensure_fn(...)` (the unchanged `satellite_ensure` via the same `SatelliteEnsureDeps`) ⇒ verified result ⇒ audit `reensure:recovered`, reset. Else backoff (DD8) ×2 capped; at `max_attempts` ⇒ audit `reensure:exhausted` + alarm (LOUD terminal), stop acting until state changes (a later healthy tick resets; a new boot resets).
- Knobs §4; kill switch `services.satellites_reensure_enabled` (env `ENSEMBLE_SATELLITES_REENSURE=0`, house false tokens) ⇒ loop never starts; one `reensure:disabled` audit row? — **no row**, a single INFO log at boot.

**DD10 — Promote hand-back.** `scripts/upgrade/lib.sh` + `promote.sh`: find the post-commit / GO-CHECKS journal mechanism and add `satellite_handback_check` — bounded wait (default 90s) for each managed deployment: unit ACTIVE + live MainPID (`systemctl --user show`), exactly ONE listener on the declared port, edge/`/views/livez` 200 ⇒ journal `satellite rolled: ok`; else `satellite rolled: FAILED <named reason>` (non-fatal for the main's promote — the monitor retries — but LOUD in the hand-back output). Must be testable with PATH-stubbed `systemctl`/listener tooling and a fenced port (pack). This lane NEVER runs it against the live unit.

**DD11 — Runbooks.** `docs/runbooks/satellites-cutover.md` + `docs/runbooks/promote-handback-serving-green-closer.md`: "Verify satellites after commit" — what the journal line means, how to read the audit tail (`satellite_audit_events` newest row per env), what the monitor does, when to escalate (`reensure:exhausted`).

## 3. Outcome vocabulary (`models.py` constants; TEXT column, additive)

| Outcome | New? | Level | Alarm | Meaning |
|---|---|---|---|---|
| `start-pending` | NEW | INFO | no | write-ahead before every start attempt (carries `roll_generation`) |
| `start-failed:unit-busy` | NEW | ERROR | **yes** | ghost collision survived DD3 retries |
| `ensure:exception` | NEW (M27: two producers, ONE row) | ERROR | **yes** | a generic ensure FAILURE — the body's catch-all commits it (and returns, so the done-callback does not double-write) OR the task-boundary done-callback when the task RAISED; `ensure:interrupted` reserved for cancellation |
| `reensure:attempt` / `reensure:recovered` / `reensure:exhausted` | NEW | INFO / INFO / **ERROR** | no / no / **yes** | monitor rows |
| `started:lost-race` | reclassified | WARNING | no | peer genuinely serving (DD2) |
| `started:ok` | unchanged + linkage | INFO | no | requires `replacement_verified=true` |
| `refused-version-unestablished`, `listener-pid-unresolvable` | unchanged name, now LOUD | WARNING/ERROR | **yes** | DD4 |
| `refused-predicate:unknown` | unchanged name; DECLARED (approver finding d) | WARNING | no | the refusal module answered `refused=True` with NO code — `UNCLASSIFIED_PREDICATE`, a member of the closed `PREDICATE_TAILS`; TRANSIENT for the monitor (fail toward action), now by declaration not by omission |
| `kill-pending`, `killed`, `start-refused:*`, `started:exited:*`, `started:unhealthy-after-bound`, `left-alone` | unchanged (+ linkage) | — | per class | — |

## 4. Config knobs (`daemon/config.py`, `services.*`, beside `stale_pause_sweep_enabled` :3243)

| Knob | Default | Env |
|---|---|---|
| `satellites_roll_retry_max_attempts` | 6 | `ENSEMBLE_SATELLITES_ROLL_RETRY_MAX_ATTEMPTS` |
| `satellites_roll_retry_base_delay_s` / `_factor` / `_per_wait_cap_s` / `_total_cap_s` | 0.5 / 2.0 / 5.0 / 20.0 | `ENSEMBLE_SATELLITES_ROLL_RETRY_*` |
| `satellites_reensure_enabled` | **true** | `ENSEMBLE_SATELLITES_REENSURE` (false tokens ⇒ off) |
| `satellites_reensure_initial_delay_s` / `_interval_s` / `_base_backoff_s` / `_max_backoff_s` / `_max_attempts` | 45 / 30 / 2 / 120 / 5 | `ENSEMBLE_SATELLITES_REENSURE_*` |

## 5. Phases, file ownership, dispatch

| Phase | Instance | Owns (ONLY these paths) |
|---|---|---|
| 1a | coder `dev-coder-roll-fix` | `daemon/satellites/{ensure,start_unit,port_ops,backoff}.py`, `daemon/services/port_holder.py`, `daemon/repositories/satellites/{models,repository}.py`, `daemon/api.py` (done-callback ONLY), `daemon/config.py` (roll-retry knobs ONLY), `tests/unit/satellites/`, `test/packs/satellites_roll_*` + vendored rig, `.agents/tester/rules/ensure.md` + `.agents/tester/PACKS.md` (satellites rows) |
| 1b | coder `dev-coder-promote-handback` | `scripts/upgrade/{lib,promote}.sh` (+ a new `satellite_handback.sh` if cleaner), `test/packs/satellites_promote_handback_test.sh`, `docs/runbooks/{satellites-cutover,promote-handback-serving-green-closer}.md`. Reports its PACKS.md/ensure.md row text (does not edit those two files). |
| — | worker `git-commit` ×1 | commits 1a and 1b as two conventional commits on the feature branch (no push, no merge) |
| 2 | coder `dev-coder-reensure-monitor` | `daemon/satellites/monitor.py`, `daemon/api.py` (monitor wiring + shutdown), `daemon/config.py` (reensure knobs), `daemon/satellites/models` constants for `reensure:*` (coordinate: additive only), `tests/unit/satellites/test_monitor*.py`, `test/packs/satellites_monitor_pins_test.sh`, ensure.md/PACKS.md rows (incl. 1b's) |
| — | worker `git-commit` ×1 | commits phase 2 |
| 3 | worker stage bump | version files + CHANGELOG + tag + pin per the prior satellites lane convention (re-derive slot ≥ v0.32.115) |
| review | worker `code-review` ×2 | after phase 1 and after phase 2 — diff pass over the change set |

Parallelism: 1a ∥ 1b (disjoint paths). Phase 2 is SEQUENTIAL after 1a lands (shares `api.py`, `config.py`, `models.py`, builds on DD1–DD8). Phase 3 sequential last.

## 6. Gates

- **Scoped unit/pack legs (coder-run, each pack ≤ 5 min, worktree-pinned interpreter):** `satellites_unit_test`, `satellites_e13_versioning_test`, `satellites_nc_lifecycle_test`, `satellites_nc_killpath_test`, `satellites_nc_gate_test` (existing, must stay GREEN) + NEW `satellites_roll_rehearsal_test` (old fake satellite on release A alive → ensure → replacement on B verified: unit active + listener + livez; tester rig shape; scratch user-bus transient units only), `satellites_roll_mutation_test` (recipe + RED/GREEN), `satellites_monitor_pins_test` ((a) dropped fake satellite ⇒ exactly N bounded retries then loud terminal; (b) healthy satellite ⇒ zero re-ensures; mutation-proven), `satellites_promote_handback_test`.
- **Mutation leg:** plant the swallowed-exception / early-return shape (silent lost-race return restored; raising `query_state_fn` with no emitter; done-callback removed) ⇒ pins RED; restore ⇒ GREEN. Mutation applied in an overlay copy under `/tmp` (PYTHONPATH-shadowed), never left in the tree. Ship the recipe in the pack.
- **Controls keep passing:** port-free START → `started:ok` + livez (S3); bare-Popen roll → `kill-pending → killed → started:ok` (S2); same-release → `left-alone` (V2).
- **Tier-2 whole-tree dual-side** (`daemon/api.py` is a core seam ⇒ mechanical Tier-2 trigger) — **TESTER gate, DEFERRED by the dev lane** (recorded in the Dev Report `### Remaining`).
- **Mapping:** `ensure.md` gets a "Satellites — roll + re-ensure" section with pack-mapped requirement rows; `PACKS.md` rows for every new pack.

## 7. Acceptance → proof

| Goal | Proof |
|---|---|
| G1 | mutation pack RED on each planted silent shape; `satellites_roll_rehearsal_test` asserts ≥1 log line + exactly one terminal row per exit (incl. ghost-visible, collected-ghost, raising query) |
| G2 | S1 shape (non-dumpable listener) ⇒ WARNING/ERROR log + alarm + row; `port_holder` unit test: one summary line per scan, accurate label |
| G3 | rehearsal asserts `replacement_verified=true` on `started:ok`; lost-race only with `peer_verified=true` |
| G4 | rehearsal ghost shape ⇒ `attempts≥1`, `stderr` present in detail, terminal `started:ok` or `start-failed:unit-busy` |
| G5 | audit chain `kill-pending → killed → start-pending(roll_generation=K) → terminal(roll_generation=K)` |
| G6 | api unit test: done-callback logs terminal result; exception ⇒ alarm + `ensure:exception` |
| G7 | handback pack: fake active+listener+200 ⇒ `satellite rolled: ok`; each failure mode ⇒ named FAILED line |
| G8 | monitor pins (a)/(b) GREEN, mutation RED; healthy ⇒ zero ensure calls |
| G9 | runbook diffs |

---

## 8. AMENDMENT PASS (2026-12-21) — plan addendum

Binding rulings: decisions.md **§0c** (C1–C3 / W1–W7 + the verified cutover fact + the slot record). The lane was re-synced onto `origin/latest` (merge `579d543ae`; one CHANGELOG conflict resolved by keeping both entries) and re-cut to **0.32.117** (bump `eff0c96b5`; ≥ .117 because .115/.116 are the token-cost lane's).

### 8.1 Amendment matrix — blocker/warning → implementation → pin → evidence

| # | Fix | Pin (mutation-proven) | Evidence dir |
|---|---|---|---|
| C1 | hand-back livez URL → deployment bind host (override → unit `Environment` → manifest default; full-URL field still wins) | P1 derived-host ⇒ `ok`; **P2 NEGATIVE** loopback URL vs specific-bind listener ⇒ `livez=000`; M-A/M-B/M-C (journal emit / wrong port / neutered listener count) | `.agents/tester/RESULTS/satellites-handback-amend-20261221/` |
| C2 | slot ≥ 0.32.117, re-derived at finalize | re-derivation evidence in the lane report | — |
| C3 | **Reason-based** (re-pass X2): ONLY `platform-unsupported` / `disabled-by-operator` / not-armed / `legacy-views-unit-present` / the `port-*` family are deterministic ⇒ stand down, NO attempt consumed, NO exhausted alarm; `gate-error`, `occupant-tables-unreadable`, `occupant-unresolvable` and unknown reasons are TRANSIENT ⇒ the monitor ACTS; `gate-error` alarms (X22); `ENSEMBLE_SATELLITES_ENSURE=0` stops the monitor at `start()`; `armed=False` ⇒ stand down | pins: gate-error ⇒ ACTS; occupant-tables-unreadable ⇒ ACTS; disabled-by-operator ⇒ STAND-DOWN; legacy-views ⇒ STAND-DOWN; unknown ⇒ ACTS; M12/M13/M14 + M23 (prefix form restored ⇒ RED) | `.agents/tester/RESULTS/satellites-monitor-amend-20261221/` |
| W1 | unit state with `error` ⇒ UNKNOWN ⇒ stand down | pin: `UnitState(found=False, error=…)` ⇒ TICK_STAND_DOWN, 0 ensure calls (production-shaped fixture) | idem |
| W2 | audit write `wait_for`-bounded; audit read via injected `to_thread`; `_newest_row` async | (covered by the C3/monitor mutant set) | idem |
| W3 | sleeps inside the `try`; monitor done-callback (ERROR + best-effort alarm); config-error stand-down logged | mutant: sleep outside the try ⇒ the monitor-death pin RED | idem |
| W4 | vocabulary single source of truth (models.py) | (doc-only; no behavioural pin) | — |
| W5 | hand-back target env-scoped ⇒ named SKIP row | P3 env-scope skip ⇒ skip row, no 90 s poll | handback dir |
| W6 | DD6 tuple ANDed into the roll `ok_extra` branch | unit pin: unverified roll ⇒ `started:unhealthy-after-bound` + alarm | ensure dir |
| W7 | mid-roll guard keyed on the roll-generation linkage (open roll = progress row with no later terminal row); age = backstop | mutant/pin for the open-roll guard | monitor dir |
| G1 log half | the outcome LOG LINE is asserted, not only the audit row | new mutant: drop the emitter's log call ⇒ RED | `.agents/tester/RESULTS/satellites-ensure-amend-20261221/` |
| #13 | occupancy `to_thread` reads `wait_for`-bounded | (or disclosed as a follow-up nit) | — |

### 8.2 Verification + gate verdict (front-door shape)

- Scoped packs re-run on the AMENDED tree: `satellites_unit_test` · `satellites_roll_rehearsal_test` · `satellites_roll_mutation_test` · `satellites_monitor_pins_test` · `satellites_promote_handback_test` · the new hand-back mutation pack. Each pack ≤ 5 min, worktree-pinned interpreter, per-variable POSTGRES scrub, both boot-sweep pins.
- **Gate verdict** = counts: packs PASS/FAIL · unit pins · mutants RED→GREEN · refusals (environment vs code, verbatim + timestamp).
- **Approver verdict** = the lane's independent `code-review` verdict over the amendment diff (the front door additionally orchestrates its reviewer re-pass + a fresh approver + the certifying gate run).
- **Tag + source sha** = the HANDOFF commit the tag points at (ADR-009: the tag exists before `stage.sh`; the leader orchestrates tag + stage).
- **Not-verifiables** = anything this lane may not touch: the live promote ceremony, the Tier-2 whole-tree regression leg, the rig-level monitor leg (S3-MONITOR), the G3 concurrent-start real-rig leg.

### 8.3 Environment discipline (2026-12-21)

Fleet RAM budget saturated (anomaly `a237c684`): `bash.exec` refusals (`budget-reservation-saturated` → `budget-exhausted`) are ENVIRONMENT refusals, never reds — re-run when the budget clears and report the refusal string + timestamp verbatim alongside the real results. Keep pack runs lean; never hold a long exec unit open while other lanes need the budget.
