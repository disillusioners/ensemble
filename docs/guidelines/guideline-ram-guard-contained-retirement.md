# guideline-ram-guard-contained-retirement

**Status:** draft
**Feature:** the RAM guard's **contained-execution retirement** — the stop-confirmed fast path, the tick-path leg, and the sweep's persistent-unit skip (`daemon/services/ram_guard/`), v0.32.75 branch `fix/ram-guard-contained-exec-retire`.
**Audience:** operator / agent

## 1. Purpose & doctrine

A contained execution (a transient `systemd-run` unit with `MemoryMax`) holds a **reservation** against the fleet budget. Doctrine: **the reservation follows the PAYLOAD, not the directory.** systemd removes a unit's cgroup directory lazily, so a finished execution's unit can keep its directory for a long time — and a retirement rule that reads the DIRECTORY strands the reservation until the 25-tick sweep, which skipped the same record for the same reason. The fleet's reservation then sits at its limit while the running concurrency is under three (measured on live v0.32.72: 923 of 980 daily admissions refused `budget-reservation-saturated`; the 20:46Z envelope closed on 22 sampled records × (256 MiB + margin) = 5,906,137,088 B). Three paths retire a contained execution, and **the paper goes back exactly once** (`reservation_returned`, set under the guard lock):

- the **stop-confirmed fast path** — the lane stopped its own unit and says so;
- the **tick-path leg** — the unit was seen running and is now empty for two consecutive ticks;
- the **liveness sweep** — the record's group is empty and the unit's directory is gone.

## 2. States

- **Watched** — the record is in the guard's registry; the reservation is held.
- **Retired** — the record was popped (`_retire_record`) and the reservation returned; the verdict stays readable (`read_verdict`).
- **Skipped (the sweep only)** — a service-contained record that names a unit whose payload was **never observed** in its cgroup, while the unit's cgroup **directory is still present**. The sweep withholds the retire; the record and its paper are KEPT. The skip is a PURE SKIP — no `mark_released`, no paper return, no partial retire.
- **The dir-gone orphan** — a never-exec'd record whose unit directory VANISHED: still **sweep-reachable**. This is the leak-safety half of the skip and it is deliberate.

## 3. EXACT enablement steps

No knob, no env key, no restart requirement: the three retirement paths are the guard's own behaviour. The module constants that shape them (a change is a code change): `RAM_GUARD_SWEEP_EVERY_TICKS = 25` (the sweep's cadence — unchanged), `RAM_GUARD_UNIT_EMPTY_TICKS = 2` (the leg's two consecutive empty observations), `RAM_GUARD_HOLDERS_TOP_N = 8` and `RAM_GUARD_HOLDERS_LINE_MAX_CHARS = 1024` (the refusal's holder-view bounds), `NO_CONTROLGROUP_LATCH_MAX = 512` (the NO-ControlGroup warning latch's cap).

What NOT to do: do not add `ram_guard:` keys to `config.yaml` (the env tier is the contract); do not change the sweep's cadence to "fix" a leak — the leak-safety half is in the skip's dir-presence condition, not in the cadence; do not treat a refusal's `holders` as the fleet's whole paper (it is the registry view only — see §4).

## 4. The rules that bite

- **The unit-identity check is the CALLER's.** `guard.release(..., unit_stopped=True)` verifies only that the flag is set, that the record is service-contained, and that it names a unit — it **cannot** verify that the unit the caller stopped IS the record's own unit. The bash/proc lanes compare the stopped unit against `record.unit` before passing the confirmation on. A third caller that omits that cross-check bypasses the liveness gates for a record whose unit it never stopped. (Signals: none at the guard — the caller is the only place the identity is known.)
- **Emptiness alone is not "the execution is over".** A unit whose payload has not exec'd YET also has an empty `cgroup.procs`. The leg therefore requires the unit's cgroup to have been observed **NON-EMPTY at least once** — the evidence that the execution really ran there. A payload that execs after more than two ticks keeps its reservation.
- **The sweep's skip is a trade, and it fails OPEN towards the fleet.** A probe failure reads as "dir gone" ⇒ the record is sweep-reachable (leak-safe over fleet-safe) — the opposite of `_unit_alive`, whose failure reads as "alive". A stranded paper is a leak; a swept record whose payload is still starting is the lesser risk.
- **The refusal's holders UNDERCOUNT against the fleet.** `holders_total` / `holders` come from the registry view (a snapshot under the lock; the rows are derived outside it). They do **not** include the ledger's in-flight entries, so during an admit→register hand-off they can undercount against `fleet_reserved_bytes`. Read them as "the records that were holding paper", never as "the fleet's whole paper".
- **A refusal is a design outcome, not an error.** `budget-exhausted` / `budget-reservation-saturated` are the fleet doing its job; the refusal line names the two inputs of the formula (`mem_available_bytes`, `daemon_anon_bytes`) and the holders, so the refusal is actionable without a second query.
- **The sweep's dir-presence probe can FORK** (`systemctl show`). It runs only for candidates that could actually be skipped (the predicate's cheap conditions: service-contained, unit named, never observed non-empty) and OUTSIDE the guard lock — a fork must never happen under it.

## 5. Verification & probe

- **Fast path:** a contained record whose lane stopped its own unit is retired with no tick — `guard.release(tracking_id, unit_stopped=True)` returns `True` and `fleet_reserved_bytes()` drops in the SAME call. A CLAIMED record is still refused (the claim gate is not bypassed).
- **Leg:** the unit is observed running, then empty twice ⇒ the record is retired on the tick (the sweep is not what frees it) — and the retirement is idempotent: a later `release()` finds nothing and the reservation is unchanged.
- **Sweep skip:** a never-exec'd unit whose directory is present survives a sweep pass (record + paper kept); the same record becomes sweep-reachable once its directory is gone (paper returned).
- **Slow start:** three empty ticks on a unit that never held a process ⇒ the record is still registered and still holds its paper.
- The unit suites: `tests/unit/services/test_ram_guard_reservation_leaks.py`, `tests/unit/services/test_ram_guard_fix_cluster_g.py`; the lane mirrors: `tests/tools/test_bash_ram_guard.py`, `tests/tools/test_proc_ram_guard.py`. An unrun check means the path is UNVERIFIED at that release — the retirement paths are silent when they do not fire.

## 6. Evidence discipline

The guard's counters and the refusal line are the evidence surface: the refusal line carries `reason`, `fleet_limit`, `reserved`, `mem_available_bytes`, `daemon_anon_bytes`, `holders_total` and `holders` (the TOP holders by paper, descending, bounded); the refusal **envelope** carries the same holder view (`holders_total`, `holders` — the envelope's key set is 38). The NO-ControlGroup warning is LATCHED per unit (first occurrence: WARNING; later: DEBUG) and bounded by `NO_CONTROLGROUP_LATCH_MAX` — one line per unit, never one per second. Deliberately NOT recorded: argv, env values, secrets; the holders carry ids and byte counts only.

## 7. Rollback

No schema coupling (no migration, no table). Rolling back the code restores the pre-C1 retirement model — the reservation then waits for the sweep, and the fleet's reservation can sit at its limit again: fix-loss-only, no data is lost (the reservations are re-derived per tick, not stored durably). No operator act beyond re-deploying the old release.

## 8. First real use

Has not happened yet — the lane must not be relied upon until it does. The measurements that motivated it are on live v0.32.72 (the 980-refusal day, the 22-holder envelope); the branch's own verification is the unit/pack suite cited in §5.

## 9. Status

**Status: draft** (2026-12-15); written against the branch `fix/ram-guard-contained-exec-retire` (tip `2afc737fa` + the NF batch). Anchors: `daemon/services/ram_guard/guard.py` (`release`, `_contained_stop_confirmed`, `_empty_unit_retire_ready`, `_sweep_skip_persistent_unit`, `_unit_dir_present`), `daemon/services/ram_guard/platform/linux_cgroup.py` (`cleanup_unit`, `unit_alive`, `note_no_controlgroup`), `daemon/tools/bash.py` + `daemon/tools/proc_tools.py` (`_ram_lane_release`). Gaps: §8's first-production record is UNVERIFIED.
