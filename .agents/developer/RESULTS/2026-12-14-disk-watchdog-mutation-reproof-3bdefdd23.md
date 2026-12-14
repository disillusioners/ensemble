# Disk-watchdog — mutation re-proof receipts (corrected at the Phase K tip)

Lane: `feature/system-disk-metric-alert`, worktree `/home/nea/ensemble-src-wt-disk-watchdog`.
Env: `.venv/bin/python` (3.14.7), pytest 9.0.2, `PYTHONDONTWRITEBYTECODE=1 -p no:cacheprovider`.

Recipe per leg: copy the target file aside → apply ONE mutant → run the owning pin set →
**RED required** → restore the copy → sha256 equals the pre-mutant sha → re-run GREEN.
A leg whose mutant stays GREEN is a claim, not a guard.

**CORRECTION (Phase K5)**: the earlier version of this artifact claimed the restore blobs
were "unchanged since 1d487a83f". FALSE for two of three files: at `3bdefdd23` the blobs were
`actuation.py a15443eb…` and `service.py ec092b28…` (only `fences.py b1c6c122…` carried over).
The table below records BOTH the `3bdefdd23` blob and the ACTUAL re-run restore blob at the
current (Phase K) tip. M12's true site is `service.py:1272` (`if existing is _SCAN_UNREADABLE:`),
not the earlier "service.py:1000".

## Part 1 — the five guards: re-run at the Phase K tip (all five RED, restores byte-identical)

Baseline before each leg: `tests/unit/services/disk_watchdog/` green. After each leg: the
listed restore blob, green re-run.

Line numbers below are from the K tip; since Phase L shifted `service.py`, the SNIPPET
(`if existing is _SCAN_UNREADABLE:` etc.) is the authoritative site locator.

| # | Guard | Mutation site (snippet; line at the K tip) | Mutant | RED pin(s) | Restore blob |
|---|---|---|---|---|---|
| 1 | rule-6 24 h bar | `fences.py:225` `if (now - dispatched).total_seconds() < LANE_WINDOW_S:` | `< 0` | `test_fences.py::test_second_lane_inside_24h_refused` (+ 5 downstream) | `fences.py 19fedbc0ed5d2169addf39ad0327692367022979ed3d7a0d9fc7d7346af71986` |
| 2 | census UNKNOWN silence | `fences.py:407` `if census_view.get("census") == "unknown":` | `and False` | `test_fences.py::test_pre_dispatch_refuses_unknown_census_end_to_end` | `fences.py 19fedbc0…71986` |
| 3 | D1 cancelled-after-entry | `actuation.py` `if not settlement_delegated:` (BOTH except arms) | `if True:` (compensate a landed lane) | `test_b1_cancellation_dispatch.py::test_cancelled_dispatch_after_entry_is_unknown_and_reserved`, `test_c_nd2_settle.py::test_nd2_cancelled_settle_keeps_the_real_lane`, `test_d1_settle_by_future.py::test_d1a_cancel_after_commit_stamps_the_landed_lane`, `::test_d1c_cancelled_after_entry_is_unknown_and_reserved` | `actuation.py a15443eb15c89ab6f8bb75b187ce4e8082f4c1c6dd7371aecc0271ce2daeb8d0` |
| 4 | M12 scan-unreadable | `service.py:1272` `if existing is _SCAN_UNREADABLE:` | `and False` (mint anyway) | `test_d2_tidier.py::test_m12_unreadable_identity_scan_refuses_to_mint` | `service.py 1e258571c924cbad26f5d38854d5eef00a6bd288439fffb04ba0a2653b664664` |
| 5 | M13 None reservation | `actuation.py` `if reserved_anchor_id is None:` | `and False` | `test_d2_tidier.py::test_m13_none_reservation_refuses_the_dispatch` | `actuation.py a15443eb…eb8d0` |

For the historical record, the blobs at `3bdefdd23`: `fences.py b1c6c122294e52efbb53880285a8853d2d6d080562df4be87862d1108983059a`,
`actuation.py a15443eb15c89ab6f8bb75b187ce4e8082f4c1c6dd7371aecc0271ce2daeb8d0`,
`service.py ec092b28d2f89a9acce28481379cbad970e2ee6d6c7543b1ee5e60d5454a9d1f`. (`3bdefdd23` = the Phase I
commit; the H commit `1d487a83f`'s `actuation.py` was `161ef314…` — the I/J phases touched actuation/service.)

H1 (first-boot backstop) at `1d487a83f`: `test_h1_backstop_starts_on_first_boot` — MUT-H1 (the
`manager.scheduling_service` seam touch removed) ⇒ RED; restored GREEN.

## Part 2 — Phase J (B1) mutants

| Leg | Mutant | RED pin(s) | Restore blob |
|---|---|---|---|
| MUT-B1 | the I2 predicate reverted to the imagined shape (`failed`/`dead_letter` states + `error_message`) | `test_i2_failed_lane_real_row_voids_anchor_with_real_error`, `test_i2_failed_at_lane_real_row_voids_anchor` | `service.py 3ae5b952…` (at `419f8a59e`) |
| MUT-I1h | permissive `getattr(project,"job_queue_paused",False)` restored | `test_i1_missing_flag_raises` | `service.py 3ae5b952…` |

## Part 3 — Phase K mutants (this tip)

`test_i_pins.py` baseline 24 passed.

| Leg | Mutant | RED pin(s) | Restore blob |
|---|---|---|---|
| MUT-K2a | backoff check removed from `Fences.pre_dispatch` | `test_k2_failed_void_sets_backoff_and_refuses_redispatch`, `test_k2_backoff_survives_restart` | `fences.py 19fedbc0…71986` |
| MUT-K2b | watcher never calls `storage.set_backoff` | `test_k2_failed_void_sets_backoff_and_refuses_redispatch` | `service.py 1e258571…664664` |
| MUT-K1 | the `Task.error` read skipped | `test_k1_task_error_is_the_primary_source` | `service.py 1e258571…664664` |
| MUT-K3 | `completed` treated as a failure | `test_k3_completed_with_stale_failed_at_keeps_anchor` | `service.py 1e258571…664664` |
| MUT-K4 | only `terminal_reason='failed'` is failure-class | `test_k4_non_completed_terminals_are_failure_class[cancelled|aborted|orphan_retired]` (3) | `service.py 1e258571…664664` |
| MUT-K5 | in-window anchor bound removed | `test_k5_historical_anchor_is_not_voided` | `service.py 1e258571…664664` |

## Part 4 — Phase L mutants (this tip)

Baseline `test_i_pins.py` 32 passed.

| Leg | Mutant | RED pin(s) | Restore blob |
|---|---|---|---|
| MUT-L1 | the TZ-naive age guard restored (`time.time() - fromisoformat(...).timestamp()`), run under `TZ=Asia/Ho_Chi_Minh` | `test_l1_naive_18h_anchor_is_examined_and_voided` (an 18 h-old in-window lane silently skipped) | `service.py 2c87dad7a5272be4dcbe0210fad6d1676f86e5c84aa9bac15f92cef2340e1ec6` |
| MUT-L2 | the `Task.work_id == job.job_id` read skipped (instance-newest only) | `test_l2_work_id_beats_instance_newest` | `service.py 2c87dad7…0e1ec6` |
| MUT-L3c | `terminal_reason` not case-normalized | `test_l3_uppercase_completed_keeps_anchor` | `service.py 2c87dad7…0e1ec6` |

MUT-L1 is only deterministically RED under a non-UTC TZ (the bug is a LOCAL-time assumption):
the leg is run with `TZ=Asia/Ho_Chi_Minh`; the fixed naive-to-naive guard is TZ-independent
and the pin passes in both TZs.

## The backoff window: 15 minutes (900 s) — why

`POST_VOID_BACKOFF_S = 15 * 60` (`fences.py`). The anchor row was the ONLY retry backoff;
voiding it on a failed lane (so the spurious 24 h rule-6 bar clears) would otherwise
re-dispatch every tick (~60 s) with a CRITICAL each cycle. 15 min: a chronically failing
lane (missing agent / queue down / team wiring) usually needs an operator fix; the tick is
~60 s and the sampler poll bounds the natural retry granularity — 15 min caps the alert
noise at ~4/hour per population while auto-retrying soon after a fix. Restart-durable: the
`disk_watchdog_backoff` row is a table (`20261214_070000_create_disk_watchdog_backoff.sql`).

## The exact sets run — each with its LITERAL count (no set is "55")

* `tests/unit/services/disk_watchdog/` — **201 passed** at the L tip (193 at the K tip).
* The 5-file sources/guard set — **48 passed**, over exactly:
  `tests/unit/routers/test_sources.py`,
  `tests/unit/routers/test_sources_system_owned_guard.py`,
  `tests/unit/test_system_owned_write_guard.py`,
  `tests/unit/test_sources_pagination_regression_pin.py`,
  `tests/unit/tools/test_scheduling_cancel_system_owned.py`.
* The migration-parity run — **55 passed**, over exactly `tests/unit/migrations/` +
  `tests/unit/test_critical_notes_migrations.py` (the literal output of that command; it is
  NOT a "sources" figure).
* The reviewer notes the canonical sources set is **68** — a larger, different set; it is
  not claimed or run here.
