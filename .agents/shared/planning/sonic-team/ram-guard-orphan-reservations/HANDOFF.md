HANDOFF_PATH = .agents/shared/planning/sonic-team/ram-guard-orphan-reservations/HANDOFF.md
TASK = ram-guard-orphan-reservations (sonic-team speed lane)
BRANCH = fix/ram-guard-orphan-reservations @ d61fa39ac (merge --no-ff of module sonic/ram-guard-orphan-retire @ 207751e45; base origin/latest f7149382f = v0.32.82)
STATE = merged locally; NOT pushed to latest, NOT staged, NOT bumped, NOT promoted (leader gate + FF-land on go)

## Files touched across modules

Module 1/1 — `ram-guard-orphan-retire` (merged 207751e45 → lane d61fa39ac):
- `daemon/services/ram_guard/guard.py` (+303): new module constants `RAM_GUARD_PROVEN_GONE_TICKS = 2`, `RAM_GUARD_ORPHAN_TTL_TICKS = 50`; `register()` stamps `record.registered_tick = int(self._ticks)` under the lock in BOTH registration branches; `_tick_once` calls `self._retire_proven_gone_units()` after `_retire_vanished_units()` and before the sweep; new `_retire_proven_gone_units`, `_proven_gone_evidence`, `_unit_state_vanished_shape`; `_liveness_sweep` gains Phase 1b (TTL candidates), Phase 2b (TTL liveness probe, outside the lock), Phase 3a (TTL retire, BEFORE and overriding the F7 skip), Phase 3b = the pre-existing sweep candidates unchanged; new `_tick_age`, `_ttl_liveness_clear`.
- `daemon/services/ram_guard/verdict.py` (+13): `SpawnRecord.proven_gone_ticks: int = 0`, `SpawnRecord.registered_tick: int = 0` (operational, never published — envelope/snapshot builders are explicit-key, no `fields()`/`asdict()` iteration).
- `tests/unit/services/test_ram_guard_orphan_retire.py` (NEW, 12 nodes).
- `tests/unit/services/test_ram_guard_reservation_leaks.py` (+118/−8): the fence-OFF deferral pin re-pinned (proven-gone shape now retires; five other shapes keep the deferral — unit-state UNKNOWN/read-failure, dir present, stamped process alive, claimed, kill-failed); the two F7 pins kept green.
UNTOUCHED (verified by diffstat on the module commit — empty): `daemon/services/ram_guard/errors.py`, `budget.py`, `platform/`, `daemon/tools/`, `scripts/`.

## What changed

Integrated behavior: a contained bash exec that runs and EXITS BETWEEN two ticks no longer strands its 256 MiB / 0-measured paper for a 25-tick sweep period. Two new reclaim legs, both through the ONE retire path `_retire_record` (pop → mark_released → _remember_released → `_release_reservation_once`, exactly-once via `reservation_returned` under the lock; the 256-entry `_released` cache keeps the verdict readable):
(A) PROVEN-GONE tick-rate leg, FENCE-INDEPENDENT (never calls `_escape_excluded()`): a service-contained, unclaimed, non-KILL_FAILED record is retired when, for `RAM_GUARD_PROVEN_GONE_TICKS` (2) CONSECUTIVE ticks (any failed observation resets the counter), all four sources agree — (1) the unit-state read SUCCEEDED and reports the vanished shape (empty ControlGroup AND (LoadState=not-found OR ActiveState in inactive/failed)); (2) `_unit_alive(record) is False` (cgroup DIR gone); (3) no env-stamped process (the tick's own stamp index); (4) `group_member_count <= 0`. Claim/KILL_FAILED are re-checked inside the lock before the retire.
(B) ORPHAN TTL BACKSTOP in `_liveness_sweep`: a record that is 0-measured (ledger's own `item_measured_bytes`), unclaimed, non-KILL_FAILED, tick-age ≥ `RAM_GUARD_ORPHAN_TTL_TICKS` (50 = two sweep periods) and has NO evidence of a live payload process (no stamp, `members` empty, and — service-contained — `_unit_alive is False` OR `_unit_cgroup_empty is True`; a None/UNKNOWN probe keeps the paper, fail-safe; tracked — samples>0 + group empty + scan complete) is reclaimed REGARDLESS of creation shape and OVERRIDES the F7 skip. Tick-age = `self._ticks - registered_tick` so a record whose sampling is blocked still ages.
ADMISSION UNCHANGED: floor (256 MiB), fail-closed `budget-reservation-saturated` refusal + envelope, containment — `errors.py`/`budget.py` untouched; the scoped suite includes `test_the_admission_floor_and_the_refusal_are_unchanged`.
DIAGNOSIS (read-only, developer; tip f7149382f): leaking path — `daemon/tools/bash.py:1283-1289` leaves a `samples<=0` record alone unless `unit_stopped=True`, and `release_armed → cleanup_unit → stop_unit` (`platform/linux_cgroup.py:906-910,929-931`) returns rc≠0 for an already-GC'd transient unit; `guard.py:1956` + `_empty_unit_retire_ready` (`guard.py:2131-2165`) requires `unit_seen_non_empty` (slow-start guard) so a unit that ran and exited between ticks never triggers it; `guard.py:2331-2346` `_retire_vanished_units` is INERT in production (`exec_deny_unit_spawn` default False); `guard.py:1816-1817` + `_liveness_sweep` (`guard.py:2527-2605`) is the ONLY production reclaim (25 ticks); `budget.py:137` `INFLIGHT_TTL_S=5.0` covers never-registered entries only. The holders line's last field is AGE IN SECONDS (`_render_holders` `guard.py:1171-1197`), not ticks. Live evidence: 353 service-contained spawns in 35 min (~1/6 s); refusal holders ledgers show 6–8 orphan rows `<tracking>:bash:ensemble-exec-<tracking>.service:268435456:0:<age_s>` aged 24–68 s (sets ROTATE ⇒ latency leak, not permanent); journal for 81907b44938b4659b0d2c7085f34abcc: spawn 01:40:09.183 → systemd "Started … /bin/sh -c …" + "Deactivated successfully" same second → first guard probe 01:40:12 "reports NO ControlGroup … (the unit may have vanished)" → still held 01:40:49 (age 40 s). 2afc737fa (fix/ram-guard-contained-exec-retire, ancestor, live) adds only the F7 SKIP: it does NOT cover this shape (cgroup dir gone ⇒ skip inapplicable; still sweep-reachable at the next 25-tick pass) and makes the dir-lingering subset worse.
DELIBERATE SUPERSESSIONS (commission requirement #2): (a) the fence-OFF deferral yields for the PROVEN-GONE shape only; (b) F7's "no third outcome" yields after 50 ticks. Both pins updated with citations in `test_ram_guard_reservation_leaks.py`.

## What is UNTESTED

- Live-daemon end-to-end of both legs: NOT run (fence: live daemon v0.32.82 NOT poked/restarted). The legs take effect only after deploy+promote; today the live guard still reclaims via the 25-tick sweep.
- The TTL backstop's TRACKED (cmd &) branch: implemented (`samples>0 + group_member_count<=0 + scan_complete`) but no new test node exercises a tracked record; the 12 new nodes are contained shapes.
- Tick-stretch: TTL is in TICKS; a measured tick is 1–2 s ⇒ 50 ticks ≈ 50–100 s wall-clock, not measured against the live cadence under load.
- The lane-finally / tick-leg / sweep race is covered at UNIT level (scripted enforcer, `test_the_paper_is_returned_exactly_once_when_the_lane_races_the_leg`), NOT against a real systemd-run unit.
- Pre-existing red `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged`: adjudicated pre-existing by diff-inspection (module diffstat empty on `errors.py`; failure content = `budget_kind "hard"→""` closed-vocabulary + missing `holders_total`/`holders` C2 keys). NO base-tree run (ONE-worktree fence) — the tester's base leg should confirm.
- The broad `tests/unit/services/ + tests/unit/routers/` sweep was ABORTED per the front-door disk steer; the module's report of its partial failures as pre-existing/unrelated was NOT verified by the developer and is NOT claimed.
- Module report claims verified by the developer: diffstat, untouched-file set, `SpawnRecord(` constructors (only the two stamped register branches), explicit-key envelope builders, 12 test node names, 159 passed in 5.42 s re-run (module: 159 in 5.24 s).

## Known risks

- Two ratified designs superseded (see above): the fence-OFF deferral and F7's no-third-outcome. Residual escape class: a payload that mints a sibling unit via systemd-run escapes the stamp (no env inheritance); the proven-gone leg accepts that at 2 ticks where the sweep already accepted it at 25 — the unit's MemoryMax remains the kernel backstop for the unit's own cgroup.
- `registered_tick` defaults to 0: a SpawnRecord constructed OUTSIDE `register()` would read as "ancient" to the TTL. No production constructor exists (only guard.py:1430/1482, both stamped); future tests constructing records directly must set it.
- One extra `_read_unit_state` per service-contained record per tick (cached, same tick read ⇒ no extra fork); the probe's read counter rises by one per record per tick (diagnostic only).
- A dir-present unit whose `cgroup.procs` read answers None/UNKNOWN is never TTL-reclaimed (fail-safe) — a narrow residual where paper is kept.
- Lane verdict-read race: the tick leg can retire within 2 ticks of exit; the lane reads the verdict right after the `--wait` client returns (ms) — almost always first; released verdicts stay readable via `read_verdict`'s 256-entry cache.
- Merge: clean, no conflicts; merged tree == module tree (`git diff --stat 207751e45 d61fa39ac` empty).

## How to verify

```
cd /home/nea/ensemble-src-wt-sonic-ram-guard-orphan   # branch fix/ram-guard-orphan-reservations @ d61fa39ac
git diff --stat 207751e45 HEAD   # expect: empty (merged tree == module tree)
./scripts/run_tests_scrubbed.sh tests/unit/services/test_ram_guard_orphan_retire.py tests/unit/services/test_ram_guard_reservation_leaks.py tests/unit/services/test_ram_guard_reservation_ledger.py tests/unit/services/test_ram_guard_fix_cycle_c1.py tests/unit/services/test_ram_guard_guard.py -q -p no:cacheprovider
# expected: 159 passed  (developer re-run on 207751e45: 159 passed in 5.42s; module: 159 in 5.24s)
# pin adjudication (1 node, expect the pre-existing failure on budget_kind + holders keys):
./scripts/run_tests_scrubbed.sh tests/unit/tools/test_git_refusal_envelope.py -q -p no:cacheprovider -k test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged
rm -rf .pytest-scratch/session-*   # AFTER the wave (scratch hygiene; front-door disk steer)
df -B1 --output=avail /            # must stay >= 12884901888
```
Post-promote live check (NOT in this lane): `journalctl -u ensemble-main.service | grep -E 'ram-guard'` — `budget-reservation-saturated` refusal holders rows `…:268435456:0:<age_s>` older than ~5 s should stop accumulating; DEBUG lines "the PROVEN-GONE leg retired an orphan" / "the orphan TTL backstop reclaimed a 0-measured reservation" appear at debug level.

## Bash-raises used

none (no command exceeded the 600 s default; all long work ran under `proc`).
Guard refusals during the lane (the guard working, backed off and retried, never looped): 6 × `budget-reservation-saturated` on developer execs (01:40:49, 01:42:08, 01:43:05, 02:01:09, 03:43:19; coder 02:07) — holders ledgers with 6–8 orphan rows aged 24–68 s captured in the module + leader reports; 1 × `unit-spawn-refused` (developer systemd-run probe); 1 × rogue-containment overlay refusal (developer `systemctl stop` probe).

## Complexity self-assessment

medium — single subsystem (ram_guard), one module, no admission/threshold/schema change, heavy existing harness; kill-path-adjacent predicates kept conservative (four evidence sources × 2 ticks; TTL only on 0-measured + no live-process evidence). No handover raised; no override.

## Footprint & scoped tests (front-door disk steer)

- Worktree `/home/nea/ensemble-src-wt-sonic-ram-guard-orphan`: 3,893,555,200 B (03:37Z) → 466 MiB after prune (coder pruned the 3,093 MiB stale `.pytest-scratch/session-…T022754` at wave end; developer removed its own two 18 MiB session dirs by explicit path after its wave ended). `.pytest-scratch`: 3,363 MiB → 1 MiB. Host free: 16,066,895,872 B (03:40Z) → 19,525,468,160 B (03:52Z; not all of the gain is this lane's). Never below the 12,884,901,888 B floor.
- Scoped tests statement: ONLY the five touched/admission-unchanged ram_guard files (159 passed) + the single-node pin adjudication (1 failed, pre-existing). No whole-directory or whole-tree suite was run by the developer; the module's broad sweep was aborted per the steer and is not claimed. No `go clean -cache`; nothing touched outside the worktree; one worktree total.
