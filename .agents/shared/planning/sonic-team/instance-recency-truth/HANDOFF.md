MIGRATION: none — no schema change, no new column, no migration file, no `_ensure_postgres_columns` edit. The recency fix deliberately does NOT add a column and does NOT bump `instances.last_activity_at` (the reasoning is in `## What changed` and `## Complexity self-assessment`).

## Files touched across modules

- **module `instance-recency`** (branch `sonic/mod-instance-recency`; commits `c747c682c` repository, `99c247604` tool):
  - `daemon/repositories/instance/repository.py` — `order` validation + the flat path honours `order`; the one `activity` ordering definition; `max_live_heartbeat_by_instance`
  - `daemon/tools/instance_read.py` — the `order` param, the typed refusal, `filters_applied["order"]`, the fail-open page-heartbeat probe, the census row's effective recency, the docs
  - `daemon/services/instance_lifecycle.py` — docstring only (the `order` arg)
  - `daemon/manager.py` — docstring only (the `list_instances` `order` arg)
  - `tests/unit/test_instance_list_order_repository.py` — 3 pins re-pinned to the new tree reality
  - `tests/unit/test_instance_list_recency_truth.py` — NEW, 16 nodes
  - `test/packs/instance_recency_truth_unit_test.sh` — NEW (registered in PACKS.md)
- **module `ram-guard-truth`** (branch `sonic/mod-ram-guard-truth`; commits `f360e371c` envelope truth, `ac2fb47d6` B1-fc1 latch+counter+pins, `cd271bbe1` the M/F wording):
  - `daemon/services/ram_guard/guard.py` — the spawn line's truth keys; the fence's latch + counter; the counter key
  - `daemon/services/ram_guard/budget.py` — the admitted path's truthful `budget_kind`; the `budget_kind` docstring; the M/F wording
  - `daemon/services/ram_guard/errors.py` — the public `epoch_to_iso` / `budget_int` / `budget_kind_of` helpers; the refusal builder's budget-reason gate
  - `tests/unit/services/test_ram_guard_spawn_truth.py` — NEW, 10 nodes
  - `tests/unit/services/test_ram_guard_reconcile_fence.py` — NEW, 10 nodes
  - `tests/unit/routers/test_resources_ram_guard.py` — the exact ordered B5 pin
  - `tests/unit/services/test_ram_guard_guard.py` — the exact ordered B5 pin
  - `tests/unit/services/test_ram_guard_kill_ordering.py` — the exact tail pin + `len(COUNTER_KEYS)`
  - `docs/runbooks/ram-guard-and-unit-bounds.md` — the counter census (22 keys), the latch section, the M/F wording
  - `test/packs/ram_guard_truth_unit_test.sh` — NEW (registered in PACKS.md)
- **module `evidence-rescue`** (branch `sonic/mod-evidence-rescue`; commits `489c0ea5e` the rescue, `deff4ede0` the four reconstructed rows, `8062d81ab` the ledger's completeness + header fix, `d35eb21b4` the two pack registrations, `4e080df92` the 0.32.50 bump):
  - `.agents/shared/planning/ram-gate-reservation/architecture-recommendation.md`
  - `.agents/shared/planning/ram-gate-reservation/architecture-recommendation-v2.md`
  - `.agents/shared/planning/ram-gate-reservation/architecture-recommendation-v3.md`
  - `.agents/shared/planning/ram-gate-reservation/approach-comparison.md`
  - `.agents/shared/planning/ram-gate-reservation/followups.md`
  - `.agents/tester/RESULTS/2026-12-10-ram-gate-reservation-verification.md` — the 29-line EOF-append, rescued
  - `.agents/tester/PACKS.md` — the two new pack registrations
  - `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `CHANGELOG.md` — the 0.32.50 bump
- **planning layer** (this lane): `.agents/shared/planning/sonic-team/instance-recency-truth/HANDOFF.md` (this file) and `.agents/tester/RESULTS/2026-12-11-instance-recency-truth-gate.md` (the committed dual-side gate artifact)

## What changed

1. **The census can ASK for recency.** `instance_list` gains `order` (`"activity"` default, `"pinned"` selectable; an unknown value is REFUSED with the typed `reason=unknown-order-value`, never a silent fallback). The repository's FLAT path — the path the tool always takes — now HONOURS `order`; it previously hardcoded the pinned ordering, so forwarding `order` alone would have been a SILENT NO-OP. The repository's own default stays `"pinned"` (the internal flat callers depend on it) and an unknown value raises `ValueError` (fail closed).
2. **ONE definition of `activity`, on both paths.** Live (non-terminal) rows first; then EFFECTIVE RECENCY DESC = `COALESCE( MAX(task.last_heartbeat_at) over the instance's LIVE (pending/running) tasks , instances.last_activity_at )`; then `updated_at` DESC, `created_at` DESC, `instance_id` ASC. The implementation is a grouped subquery + a row-preserving LEFT JOIN (not a correlated subquery per row); the `pinned` statements gain NO join and stay byte-identical.
3. **The census ROW follows the same truth.** The page's live heartbeats are fetched in ONE grouped query (fail-open) and `_census_row`'s `idle_seconds`/`stale` derive from the effective recency; the R4 lineage MAX for `waiting_children` rows is unchanged.
4. **The decision (planning layer; the commission offered (i) "bump `last_activity_at`" or (ii) "add a column" — neither was taken).** `instances.last_activity_at` is NOT bumped and NO column was added, because the tree ALREADY rules that column frozen-by-design and routes true liveness elsewhere: `daemon/repositories/task/repository.py:3476-3479` ("Witness columns are: task.created_at, task.started_at, task.last_heartbeat_at, message_queue.enqueued_at — NEVER instances.last_activity_at"), `daemon/services/waiting_children_watchdog.py:1834` and `:2216` (the W-B liveness gate moved to the task heartbeat), `daemon/services/mission_strand_healer.py:130`, `daemon/repositories/job_queue/repository.py:4999`, `daemon/config.py:3179` and `:3663`; the worker's heartbeat thread already refreshes `task.last_heartbeat_at` every `task_heartbeat_interval_seconds` (30 s). Option (i) would have flipped at least five of those documented invariants and silently changed the hung-children watchdog (`daemon/repositories/instance/repository.py:3860`); option (ii) would have added a SECOND intra-turn instrument on top of the one the house already rules authoritative, plus a migration. **Stated plainly: NO instance-row column moves — the TRUTH moves.** `instances.updated_at` is ALSO frozen mid-turn for non-watchover instances (the only intra-turn Instance-row writes are the watchover metadata writes at `daemon/graph.py:14049` and `:14388`), so the existing API `activity` order did not already solve this.
5. **Envelope truth (item C).** The SPAWN LOG LINE — the REAL emission path, `daemon/services/ram_guard/guard.py::_log_spawn` — now carries the truth keys at TOP LEVEL: `ts_iso` (the ISO form of the SAME `ts`, never a second clock read), `reservation_bytes`, `measured_bytes`, `admission_floor_bytes`, `budget_kind` (clamped to the closed vocabulary). The ADMITTED path's `budget_kind` is now `projection` — the paper behind a fresh grant is `min(F, ceiling)` with `samples == 0`, the ledger's own definition of a projection — and `""` now has exactly ONE meaning: no budget term was involved in the decision (the gate-OFF admission, or a refusal produced by a non-budget reason). The refusal builder takes a kind ONLY for a budget refusal, so a non-budget refusal never claims a budget term. `ENVELOPE_KEYS` (36 keys) is untouched — same set, same order — and no logging level changed.
6. **B1-fc1 is FIXED in this release, not deferred.** The reconcile fence's WARNING is LATCHED (one warning per fault signature; a CHANGED signature re-warns once; a success does NOT re-arm — the latch re-arms only after BOTH ≥10 consecutive successes AND ≥60 s, then one INFO recovery line names the episode's failure count) and COUNTED (`ram_budget_reconcile_failures`, APPENDED to `COUNTER_KEYS` so all 21 prior keys keep their positions, bumped on EVERY failure). The heartbeat carries it. **The fix AND its three exact pins are in ONE commit (`ac2fb47d6`)**; the runbook's counter census follows the constant (22 keys).
7. **The reservation model's knobs are named.** The runbook and the `budget.py` docstrings now state that `M` (the MARGIN, `RAM_GUARD_RESERVE_MARGIN_BYTES`, budget.py) is the ADDITIVE term and `F` (the FLOOR, `RAM_GUARD_CEILING_FLOOR_BYTES`, ceiling.py) is the admission floor and the clamp's lower bound — TWO DISTINCT knobs that merely default to the same 256 MiB, in two different files. "A 256 MiB floor" alone is gone (`cd271bbe1`).
8. **The lane's uncommitted evidence is rescued and the ledger is honest.** The shipped lane's 5 planning documents and the 29-line EOF-append to its verification record are committed here (pure copies, byte-verified against the source). The follow-ups ledger carries the four late reviewer findings on `fc1a077fc` as RECONSTRUCTIONS (the leader's verbatim report was never relayed to this lane; each row carries its provenance marker), the new row for the spawn-line defect, per-row `FIXED in v0.32.50 — <sha>` / `PARTIALLY CLOSED` markers, and a header that states the split with row-level granularity (33 rows: 3 FIXED · 1 PARTIALLY CLOSED · 29 DEFERRED) instead of a blanket prohibition that contradicts its own rows.
9. **Version 0.32.50** (`pyproject.toml`, `daemon/__init__.py`, the `tests/test_api.py` version pin, `CHANGELOG.md`).

## What is UNTESTED

- **The API-level pin for item B4 was NOT added.** `tests/test_instance_list_order_api.py` carries 4 BASE reds in its own `TestOrderActivity` class (the db_offload loop), so a new class there would land in a red file; the behaviour is pinned at the repository level (B3 — the root path) and the route's `order` forwarding is pre-existing and pinned by the route's own pattern.
- `max_live_heartbeat_by_instance`'s chunked IN-list path is not directly unit-tested (the single-chunk path is).
- The witness-anchored recency over a real manager with `_lineage_max_activity` is not deeply exercised.
- The fence's latch was proven by 1000 synthetic cycles, NOT by a live hour-long persistent fault; the re-arm's 60 s wall-clock leg was exercised with a controlled clock, not wall time.
- **Linux-only runtime is NOT exercised** (this host is darwin): the kill lane, real `/proc`, the cgroup enforcer.
- **No live daemon run.** No deploy, promote, restart or plist edit was permitted, and none was attempted; the spawn line, the endpoint body and the census were exercised in-harness only.
- The version bump's CHANGELOG wording and the runbook's M/F wording are prose — no executable assertion covers them.
- The gate artifact is a measurement record, not a test.
- The base-leg red families were ADJUDICATED by red-set diff, not fixed: 74 node ids, byte-identical at both legs. The `test_ram_guard_events.py::TestScheduleFailureClosesCoro::test_a_closed_loop_schedules_nothing_and_closes_the_coro` node is GC-timing-flaky and unquarantined (it flapped once in a module's own verification: 19 vs 20 failures).

## Known risks

- **The `errors.py:289` HALF of ledger row L6 REMAINS OPEN.** The kill envelope still hardcodes `budget_kind=BUDGET_KIND_MEASURED` regardless of the record's own budget block. Item C's delivery is NOT full envelope truth — two-thirds of it, honestly labelled. It was never in item C's ask (the ask was the spawn log line, the real emission path); a follow-up row is its right home, and the ledger says so in its header.
- **The admitted-path kind change is a BEHAVIOUR change**: any consumer reading `budget["budget_kind"]` and treating `""` as "admitted" now reads `"projection"`. A grep of `daemon/` found no other consumer; the observer snapshot carries no `budget_kind` and its schema version stays 1. Out-of-tree consumers of the admission outcome's budget block are outside this lane's grep.
- A non-budget refusal now publishes `""` instead of the block's kind — deliberate (a non-budget refusal must not claim a budget term).
- The new counter is monotonic and unbounded (an int): a long-lived fault grows it without bound.
- The census's effective recency depends on the task heartbeat. An instance whose turn is alive but whose heartbeat thread is dead (or whose work is not in the worker pool) falls back to the frozen turn-boundary stamp — the same view as before this release, never worse.
- The `activity` ordering adds a LEFT JOIN to a grouped subquery over LIVE tasks on both paths, evaluated over the filtered set before LIMIT. The `pinned` statements gain NO join and stay byte-identical.
- **The API route's `order=activity` semantics CHANGED** (its primary key is now the effective recency, not `updated_at`): a caller that relied on `updated_at DESC` sees a different — more truthful — order. The route's DEFAULT stays `pinned`.
- **MULTI-COPY LANDING**: `.agents/tester/RESULTS/…` and `.agents/tester/PACKS.md` are tracked multi-copy files; the tester may also have modified the main checkout's copies, so the merge into `latest` can refuse on them. House recipe: verify the main copy is an EOF-append DISJOINT from this branch's append, `cp`+`shasum` backup, `git stash push -- <path>` (KEEP the stash entry), `merge --no-ff`, re-append, leave the main copy UNSTAGED dirty.
- **The ledger's four late findings are RECONSTRUCTIONS**, not the leader's verbatim text. The code was re-verified against `fc1a077fc` by the module that wrote them and against the leader's brief; one reconstruction's direction attribution was CORRECTED (B2-fc1's "over-applied decrement" cause is unreachable in the current mechanics — `release_grant` returns `False` once the entry is absent, so the only reachable drifts are a skipped decrement, which OVER-reports, and a record's growing paper between ticks, which LAGS BELOW the next tick's derivation).
- **POK**: this lane minted ONE row in a NEW family — `ram-truth-01-counter-set-append-pins` — for a subject that already had a home (`ram-gate-01-measured-ledger-and-darwin-reds`). No write was refused, so there is no refusal to quote; the row was NOT archived, rewritten or moved by this lane (the curator owns that). Do NOT rewrite `ram-gate-01-…`; the admission-model fact's surviving home is there. The one POK write this lane made, verbatim: `{"action": "created", "slug": "ram-truth-01-counter-set-append-pins", "domain": "verify", "audience": "both", "source_tier": "agent", "status": "active", "created_by_agent": "sonic-coder"}`.
- The plan-open knowledge read (`explore`) TIMED OUT at 300 s (anomaly `99d5e038`): no stored experience rode into the briefs — every brief carried source-verified facts instead.
- The FIRST tip run's `core_unit_test` leg ABORTED on a per-test timeout (the nested `tests/test_manager.py` subprocess) while the coders' suites were running concurrently on the host. That aborted leg was DISCARDED, not counted, and the leg was re-run UNCONTENDED at BOTH legs with the same command and the same larger cap (14 failed / 740 passed / 30 skipped at base, the same at tip, byte-identical red sets).

## How to verify

The gate runner lives OUTSIDE every repo (it never dirties a tree):

```
bash /tmp/sonic-gate/gate.sh <base|tip> <worktree> <outdir>     # runs every pack, writes <name>.log/.rc/.reds
bash /tmp/sonic-gate/redset_diff.sh <base-outdir> <tip-outdir>  # the node-id diff
```

- **BASE**: `fc1a077fcfca937db9f96cf3cba80337c3953254` (the shipped v0.32.49). **TIP measured**: `20ab98e741d6091fe290eb2a5e4ac45e45c3c63d`.
- **Red set**: 74 node ids at BOTH legs; `sha256` of the sorted node-id list = `ef62e29c16d08b43d7f3839c4a39b45cf126623b5c90f8a724735f769f008026` on BOTH legs; `comm -13 base tip` ⇒ EMPTY and `comm -23 base tip` ⇒ EMPTY ⇒ **zero branch-caused reds, the verdict transfers**.
- Per pack (base rc / tip rc / base reds / tip reds): `ram_guard_reservation_unit_test` 0/0/0/0 · `ram_guard_budget_unit_test` 1/1/1/1 · `ram_guard_kill_ordering_unit_test` 1/1/7/7 · `ram_guard_platform_gate_unit_test` 0/0/0/0 · `ram_guard_fix_cycle_unit_test` 1/1/10/10 · `ram_guard_config_router_unit` 0/0/0/0 · `ram_guard_runtime_unit` 1/1/1/1 · `ram_guard_substrate_unit` 0/0/0/0 · `core_unit_test` 1/1/14/14 · `instance_messaging_regression_test` 0/0/0/0 · `instance_tools_unit_test` 1/1/2/2 · `instances_activity_unit_test` 1/1/28/28 · `b4c_services_unit_core_pins_unit_test` 1/1/2/2 · the instance blast-radius ad-hoc leg 1/1/13/13 · `instance_recency_truth_unit_test` (NEW) —/0/—/0 `RESULT: PASS` · `ram_guard_truth_unit_test` (NEW) —/0/—/0 `RESULT: PASS`.
- The fence prefix every run carried: per-variable `env -u` of POSTGRES_DB/USER/PASSWORD/HOST/PORT/URL, DATABASE_URL, DATABASE_URL_POSTGRES, ENSEMBLE_DB_DSN, PG_TEST_DB/HOST/MAINT_DB/PASSWORD/PORT/URL/USER/ALLOWED_DBS, PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD/PGPASSFILE/PGSSLMODE/PGSERVICE/PGSERVICEFILE, ENSEMBLE_CONFIG, the ENSEMBLE_AUTH_* family, PLANE_API_KEY/PLANE_BASE_URL/PLANE_MCP_API_KEY/PLANE_MCP_URL/PLANE_MCP_WORKSPACE_SLUG and ENSEMBLE_BASH_TRACKING_ID (NEVER the `env -u POSTGRES_*` glob — bash does not glob env names); `ENSEMBLE_SELF_ENV=dev` (the host's ambient value is `live`); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned EXPLICITLY; `PYTHONDONTWRITEBYTECODE=1`; `PYTHONPATH=<worktree>:<plugins>`; `WT_EXPECT_ROOT=<worktree>`; `-p wt_origin_fence` (rc=99 on a wrong-tree import); `-p no:cacheprovider`; `-rfE`; non-volatile `--basetemp` under `<repo>/.pytest-scratch/`. Interpreter: the canonical venv (3.13.3).
- The new pins alone: `PYTHON_BIN=<canonical>/.venv/bin/python bash test/packs/instance_recency_truth_unit_test.sh` ⇒ `16 passed`, `RESULT: PASS`; the same for `ram_guard_truth_unit_test.sh` ⇒ `20 passed`, `RESULT: PASS`.
- The ledger's truth: `sed -n '1,40p' .agents/shared/planning/ram-gate-reservation/followups.md` — the header states the FIXED / PARTIALLY CLOSED / DEFERRED split and the open `errors.py:289` half; `grep -c RECONSTRUCTION` on the file returns the provenance markers.
- The version: `grep '^version' pyproject.toml` ⇒ `0.32.50`; `grep __version__ daemon/__init__.py` ⇒ `0.32.50`.
- The committed artifact: `.agents/tester/RESULTS/2026-12-11-instance-recency-truth-gate.md`.

## Bash-raises used

- **none.** Every command ran under the 600 s default; the long legs ran as BACKGROUND processes (`proc`), not as blocking calls. Two caps were raised WITHOUT a raise request, and both were applied IDENTICALLY to the base and the tip legs so the comparison stays sound: the `core_unit_test` re-run used a 400 s command cap (the registered pack's own internal cap is 120 s, and the leg had aborted on a per-test timeout), and the `b4c` leg keeps the house's registered 600 s cap exception. No command exceeded 1800 s.

## Complexity self-assessment

- **`medium`** — the planning layer's verdict, assessed BEFORE any dispatch and unchanged by what the modules found. The three modules were small, file-disjoint and source-verified; the heavy part was design adjudication, not code volume.
- **One deliberate overrule of the commission, stated rather than buried:** item B was commissioned as a choice between (i) a throttled bump of `instances.last_activity_at` and (ii) a new `last_progress_at` column (MIGRATION REQUIRED). The planning layer took NEITHER and shipped a third option — witness-anchored effective recency (`COALESCE(live-task heartbeat, last_activity_at)`) — because the tree already rules `last_activity_at` frozen-by-design in at least five consumers and already owns a live intra-turn instrument (`task.last_heartbeat_at`, refreshed every 30 s by the worker pool's heartbeat thread). The consequences are stated in `## What changed`: **MIGRATION: none**, and **no instance-row column moves** — the census's ORDER and the census row's `idle_seconds`/`stale` carry the truth instead. If the release wants a column instead, this is an additive follow-up (a column, a writer, and re-pointing the one `COALESCE`), not a rewrite.
- The tool's default ordering (`activity`) is the commissioner's ruling, confirmed by the planning layer; the repository's own default stays `pinned` for the internal flat callers, and the census tool is the ONE flat-path caller whose order changes by design.
