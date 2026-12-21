# Mock Test Spec: satellites promote-time ROLL silent-exit — scratch repro rig

(Adapted mock-test template — NOTE: per task directive this spec/logs/evidence live
UNDER THE RIG DIR, not under .agents/tester/ — the tester owns that tree.)

## Metadata
- **Created**: 2026-12-20
- **Script**: /tmp/satellites-roll-repro-csdPj5/rig_roll_repro.py (+ drop_satellite.py)
- **Language**: Python (harness-reusing rig; systemctl/systemd-run/journalctl via Python subprocess argv lists only)
- **Status**: ACTIVE (REPRO ONLY — NO FIX)
- **Worktree under test**: /home/nea/ensemble-src-wt-satellites-roll-silent-exit (branch feature/satellites-roll-silent-exit, HEAD 672022fc)

## Configuration
- **Timeout**: 280 s internal deadline per scenario invocation; caller `timeout 300` (dual layer, test-pack rule)
- **Satellite Port**: 19872 (FIXED — fenced manifest row dev-fenced-rig = 127.0.0.1:19872, manifest.py:143-160; ensure CLI refuses any other)
- **Main-port placeholder**: 18080 (10000-19999 band only; NO main daemon is ever booted)
- **Unit (scratch)**: ensemble-satellite-views@dev-fenced-rig.service — the ensure CLI hard-codes the env token (ensure.py:1787); any other unit name is refused by the rig
- **FORBIDDEN (never touched)**: ports 9850/9851/9852 (live views), 8088 (ensemble self-system), 9797 (live daemon), 7979 (demo); unit ensemble-satellite-views@live.service; live daemon pids
- **Cleanup**: flock /tmp/satellites_proof_rig.lock held for the run; children carry ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 via explicit env dicts; fake HOME per child; scratch state only under the rig dir

## What It Tests
The promote-time ROLL (kill → restart) silent-exit defect: after the kill ladder frees the port, the START leg can end on a NO-ALARM END shape (started:lost-race / G3 fragment rules) when the old transient unit's teardown races the new systemd-run — leaving NO new satellite, NO log line, NO alarm (live incident v0.32.114, run r-20261220-200341-094a, views 503 ~12m41s).

## Mock/Scratch Services Required
- release A / release B "king" binaries: REAL copies of the harness interpreter under <rig>/king/releases/<ver>/ensemble-prod (+pyvenv.cfg+lib symlink) — the harness-proven shape
- S1 fake listener: scratch python HTTP listener answering GET /views/livez with the living body, prctl(PR_SET_DUMPABLE=0) after bind
- S4 scratch transient unit: systemd-run --user with EnvironmentFile (0600, from satellite_source_env()), WorkingDirectory=worktree, bash payload wrapping the REAL daemon.satellites.satellite_exec (release A), plus a SIGTERM-ignoring `sleep 900` sibling that keeps the unit cgroup non-empty after the main pid exits

## Test Scenarios (sequential under the flock; one sqlite audit DB per scenario)
1. **S1 — unresolvable fd (lead hypothesis; NOT the incident shape)**: non-dumpable fake listener → ensure(via=source, grace 5, verify 3). EXPECT refused-version-unestablished / listener-pid-unresolvable, NO kill, fake alive, no alarm; RECORD alarm presence (DISPUTED in analysis) + port_holder:202 warning naming the fake pid.
2. **S2 — clean-roll control (bare-Popen old satellite)**: ensure(king,v9.9.1) starts A as a unit; stop unit cleanly; plant A bare-Popen; ensure(king,v9.9.2). EXPECT rows [started:ok, kill-pending(version-mismatch-replace), killed, started:ok], new unit at B, livez ok — proves the roll works when no unit teardown races the start.
3. **S3 — port-free control**: all stopped, port free → ensure(king,v9.9.2). EXPECT started:ok + livez (the live control's 20:22:56Z path).
4. **S4 — INCIDENT SHAPE**: old satellite AS A TRANSIENT USER UNIT (exact ensure unit name) with a lingering SIGTERM-ignoring child → ensure(king,v9.9.2). HYPOTHESIS: kill-pending → killed → SILENT END (started:lost-race or fragment-rule outcome) with NO alarm, no new satellite, port free, unit deactivating. 200 ms unit-state poller during the ensure.
5. **S4b — production-fidelity variant (optional)**: same WITHOUT the lingering child, 3×, records how often the silent END reproduces (measures the real race window; never >3 loops).

## Success Criteria
- [ ] S4 (or S4b ≥1 run) reproduces the silent END with verbatim outcome/detail
- [ ] S2/S3 controls pass (roll + start work when no teardown race)
- [ ] S1 records the gate shape + ALARM presence + holder-warning naming
- [ ] No live-scope contact (ports/units/pids assert-guarded; triple-verified kills only)
- [ ] CLEANUP: CLEAN; rig dir + evidence retained

## Implementation Notes
- Rig reuses the Phase-1 harness members READ-ONLY (imported; mod.WT overridden before Rig construction — harness WT points at a stale worktree)
- ensure_full() replicates harness Rig.ensure argv EXACTLY (satellites_phase1_proof.py:900-914) but keeps FULL stderr (harness keeps 8-line tails; the incident evidence needs the port_holder warning lines verbatim)
- The satellite unit's own output goes to the JOURNAL (StandardOutput=journal) — read via journalctl --user _SYSTEMD_USER_UNIT=<scratch unit>
- The scratch unit legitimately inherits the user-manager env (production shape; disclosed) with HOME pinned to the rig fake home via the EnvironmentFile
- uv sync (worktree venv) completed; children use the harness-designed interpreter path (live venv READ-ONLY as INTERP; king binaries are REAL copies of it; daemon.__file__ asserted under the worktree)

## Last Run
- **Date**: 2026-12-20
- **Session**: mock-test worker (satellites-roll-silent-exit repro commission)
- **Result**: see results/scenario-evidence.jsonl + RESULTS-SUMMARY.md (written at the end)
- **Report**: /tmp/satellites-roll-repro-csdPj5/
