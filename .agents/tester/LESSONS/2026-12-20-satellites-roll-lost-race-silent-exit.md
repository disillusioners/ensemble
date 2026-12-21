# Lesson: satellites ROLL silent exit = `started:lost-race` on a mid-teardown transient unit (2026-12-20)

- Lane: `feature/satellites-roll-silent-exit` @ 672022fc (v0.32.114). Report: `RESULTS/2026-12-20-satellites-roll-silent-exit-repro.md`.
- Incident: promote r-20261220-200341-094a — views satellite down 20:10:15Z → 20:22:56Z; NO `daemon.satellites.*` line, no ERROR, no ALARM.

## Root cause (reproduced: rig S4-FULL, verdict REPRODUCED-FULL-CHAIN)
1. Roll (version mismatch): `kill-pending` row → SIGTERM to the holder pid → old satellite exits gracefully (Result=success), port freed.
2. The old satellite's user-bus transient unit (`ensemble-satellite-views@<token>.service`) is STILL REGISTERED (deactivating / transient fragment present — a cgroup member is still alive) when the ensure's START leg runs `systemd-run --user --unit=<same name>`.
3. systemd refuses `already exists` → `classify_start_failure` → `already-exists` → **G3 rule 1** (`Transient=yes`) → treated as a benign lost race → row `started:lost-race` → **END, no alarm, no `daemon.satellites.*` line, no new satellite**.
- Audit rows observed: `kill-pending` (reason version-mismatch-replace) → `killed` → `started:lost-race` (refused_reason already-exists, transient=true, linger=yes).
- Necessary condition (rig): unit still registered at the start instant — a lingering cgroup member (SIGTERM-ignoring child). S4c 0/3 and S4d 0/4 (delayed socket close ≤1500 ms) did NOT reproduce.

## Gotchas
- `port-holder: fd dir for pid N unreadable — inode unresolved to pid (permission)` is INCIDENTAL noise: `find_listener_holders` walks ALL /proc pids, catches OSError broadly, and the "(permission)" label is hard-coded (`daemon/services/port_holder.py:193-204`). The incident's pid 1700963 was NOT the satellite (MainPID 1701887; its fd dir was readable). Do not chase that warning.
- `refused-version-unestablished` / `listener-pid-unresolvable` (living-branch pre-roll gate, ensure.py:1116-1140) is ALSO log-silent and ALARM-FREE but does NOT kill — occupant survives. A separate silent shape (rig S1), not the incident's.
- Boot sweeps are NOT the killer: stale-subprocess sweep requires exact cgroup equality with the main (satellite is in the user-manager transient cgroup) and runs pre-bind; RamGuard sweep only selects `ensemble-exec-*` units; neither uses port_holder.
- The satellite has no self-exit path (parity mismatch → 503, process stays alive).
- Rig planting gotcha: a real `satellite_exec` satellite on the worktree needs the gitignored `<WT>/data/ensemble.json` `{}` (NC12 precedent) or it boot-refuses at the rogue-containment DB gate (manifest.py:84-104) → that produces a LOUD `started:exited:0` + alarm, not the defect.

## Repro rig (scratch)
`/tmp/satellites-roll-repro-csdPj5/rig_roll_repro.py --scenario {S1|S2-FULL|S3-FULL|S4-FULL|S4c|S4d} --rig-dir <dir>` (also `--release-a/--release-b --port --unit --env-token --main-port --db --runs`); `drop_satellite.py` helper for re-ensure legs; flock `/tmp/satellites_proof_rig.lock`; port 19872; both sweep pins; fake HOME; `CLEANUP: CLEAN`.

## Fix direction (for the fix lane; no fix applied here)
- The lost-race predicate must not treat an existing Transient=yes unit as benign when it is deactivating/inactive/not-serving — verify the replacement is ACTIVE with a live MainPID + listener before `started:lost-race`, else emit a loud outcome (and/or retry under the re-ensure monitor).
- Optional: after `killed`, wait for the old unit to unload (or reset-failed/stop the stale transient unit) before `systemd-run`; re-verify post-start.
