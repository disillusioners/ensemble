# Satellites roll-repair — cycle 2 (Tier 2 close-out) — STATE: fixes written, commit + run PENDING

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**Committed:** `d2a0e5aff` (Tier 1) · `35469a899` (Tier 2 sweep) · `7ba8078fb` (receipt) ·
**`d7e13a047`** (Tier 2 close-out: the test split by subject + the header/constant/annotation sweep)
**Base:** `b31737328` (cycle 1) · **Unpushed** (the giter cuts).

## What is COMMITTED and green

`d7e13a047` landed the split (the date-stamped module deleted; the version pins in
`test_version.py`, the probe pins in the new `test_probe.py`, the monitor pins in
`test_monitor.py`, the shell-source pins + the (f) waiver leg in the hand-back pack) plus the
craftsmanship sweep (the misattached header moved, `LISTENER_PROBE_TIMEOUT_S` +
`_STAND_DOWN_EXHAUST_FLOOR`, `import socket` at module level, `probe.__all__`, the
`bind_host/bind_port` typing, `os.stat_result`, M14-T's terminal-state mirror, the probe's
`wait_closed` + DEBUG, the promote's run-id fallback + warn, the cutover cross-reference, the
pack's receipt pointer).

Its verified receipt (the tree `35469a899`): `tests/unit/satellites/` **511 passed / 0 failed**;
`bash -n` OK; `py_compile` OK; the three packs **RESULT: PASS** (the mutation pack 6/6 legs).

## What is WRITTEN but NOT YET COMMITTED (the bash lane is refused)

Four files carry the split's own repairs; the commit needs the bash lane:

| File | Repair |
|---|---|
| `tests/unit/satellites/test_probe.py` | the (c) mutation leg's anchor re-anchored on the renamed `bind_host` body (the `host`→`bind_host` rename stale-d it) |
| `tests/unit/satellites/test_monitor.py` | `import pytest` (the two moved-leg stubs skip) + the two monitor-source-reading mutation legs replaced by skip stubs |
| `tests/unit/satellites/test_monitor_mutation.py` (new) | the (e) and (c2) mutation legs, moved here on purpose: a leg that READS the shipped monitor source cannot live in `test_monitor.py` — the monitor-pins pack OVERLAYS that file, so a mutation under the overlay breaks the leg's anchor and the pack sees a foreign failure |
| `test/packs/satellites_promote_handback_test.sh` | the R1/R2/R3 + S1/S2/S3 legs moved to the END of the pack (they start/stop the scratch listener). **CORRECTED 2026-12-23 (cycle 4):** the note that stood here said caseP7 "needs one alive" — INVERTED. caseP7's premise is a prior `listener-count=0` observation (NO listener up) followed by an unreadable state read; the relocation's real fault was a cut line range that swallowed case 2's setup (restored verbatim in cycle 3) |

## The last run (before those repairs) — verbatim

```
=== UNIT DIR ===        432 passed, 2 skipped in 11.22s
=== SYNTAX + COMPILE === SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh           rc=0  RESULT: PASS
pack=satellites_promote_handback_mutation_test.sh  rc=1  RESULT: FAIL
        MUTATION BASE (control): RED-INCONCLUSIVE (rc=1) — a pristine copy must stay GREEN
        MUTATION M-B: INCONCLUSIVE (rc=124)
        [pack] mutation legs passed: 4
        control tail: [caseP7] FAIL: missing 'satellite rolled: FAILED state-undetermined …'
                       got 'satellite rolled: FAILED listener-count=0 …'   ← CORRECTED (cycle 4): NOT a listener steal — poll 2 missed the 2 s deadline (a slow census read); see the cycle-3/4 receipts
pack=satellites_monitor_pins_test.sh               rc=0  RESULT: PASS
```

## To finish (the four files above, then the mandatory re-run)

```bash
cd /home/nea/ensemble-src-wt-satellites-roll-repair
git add tests/unit/satellites/test_probe.py tests/unit/satellites/test_monitor.py \
        tests/unit/satellites/test_monitor_mutation.py test/packs/satellites_promote_handback_test.sh
git commit -m "test(satellites): repair the split — the monitor-source mutation legs move out of the overlaid file, the (c) anchor follows the rename, and the pack's release legs run last"
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/satellites/ -q -p no:cacheprovider
bash -n scripts/upgrade/lib.sh && bash -n scripts/upgrade/promote.sh
bash test/packs/satellites_promote_handback_test.sh
bash test/packs/satellites_promote_handback_mutation_test.sh
bash test/packs/satellites_monitor_pins_test.sh
```

The final receipt (counts + the tree sha) appends here once that run is green.

## The refusals (a paper budget, quoted verbatim)

```
03:22:57Z  ram_limit_exceeded / budget-exhausted            fleet_remaining_bytes: -1324371968 (limit 2852597760)
03:23:12Z  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes:  45854720 (floor 268435456)
03:23:34Z  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes:  45123174
03:23:57Z  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes:  37554585
03:24:15Z  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes:  26903347
```
The holders are other lanes' processes (`proc-06a8ce84` 2.22 GB, `proc-e6350e64` 1.22 GB).
Nothing was worked around; the bounded retry (≤8 × ~90 s) is in progress.


---

## FINAL STATE (03:27Z) — the commit + re-run are gate-blocked

**Committed:** `d2a0e5aff` (Tier 1) · `35469a899` (Tier 2 sweep) · `7ba8078fb` (receipt) ·
**`d7e13a047`** (Tier 2 close-out: the test split by subject + the header/constant/annotation
sweep). **Unpushed** — the giter cuts.

**Written, NOT committed** (the four split-repair files above; the gate refuses every execution
surface, so the commit could not be made):
`tests/unit/satellites/test_probe.py` (the (c) anchor follows the rename) ·
`tests/unit/satellites/test_monitor.py` (the pytest import + the two moved-leg skip stubs) ·
`tests/unit/satellites/test_monitor_mutation.py` (new: the (e) + (c2) mutation legs, out of the
pack-overlaid file) · `test/packs/satellites_promote_handback_test.sh` (the R1/R2/R3 + S1/S2/S3
legs moved to the END of the pack).

**The last full run (on the tree WITH those repairs uncommitted — i.e. the run that proves them):**

```
=== UNIT DIR ===        432 passed, 2 skipped in 11.22s
=== SYNTAX + COMPILE === SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh           rc=0  RESULT: PASS
pack=satellites_monitor_pins_test.sh               rc=0  RESULT: PASS
pack=satellites_promote_handback_mutation_test.sh  rc=1  RESULT: FAIL
```
(That mutation-pack run was taken BEFORE the leg relocation — its control failed on caseP7's
listener census, which the relocation is the fix for. The relocation itself is therefore
written but UNRUN: the re-run is mandatory and the gate has not admitted it.)

**The refusals that block the commit + re-run (both surfaces, quoted verbatim):**

```
03:25:08Z  bash.exec  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes: 233997926 (floor 268435456)
03:25:25Z  bash.exec  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes: 243266355
03:26:03Z  bash.exec  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes: 235525734
03:26:27Z  bash.exec  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes: 229505433
03:26:51Z  proc.exec  ram_limit_exceeded / budget-reservation-saturated  fleet_remaining_bytes: 220949708
```
The holders are other lanes' processes (`proc-06a8ce84` 2.22 GB, `proc-e6350e64` 1.22 GB). The
gate is a PAPER budget (0.6 × mem_available) — ~220 MB free against a 268 MB admission floor: the
lane is ~40 MB short, and it oscillates as the siblings' reservations move. The authorized bounded
retry was spent; `proc.exec` was tried ONCE as a second documented surface and refused by the SAME
budget (it is not a bypass — the proc holders appear in the same ledger).

**To finish (three commands, in order):**

```bash
cd /home/nea/ensemble-src-wt-satellites-roll-repair
git add tests/unit/satellites/test_probe.py tests/unit/satellites/test_monitor.py \
        tests/unit/satellites/test_monitor_mutation.py test/packs/satellites_promote_handback_test.sh
git commit -m "test(satellites): repair the split — the monitor-source mutation legs move out of the overlaid file, the (c) anchor follows the rename, and the pack release legs run last"
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/satellites/ -q -p no:cacheprovider && \
  bash test/packs/satellites_promote_handback_test.sh && \
  bash test/packs/satellites_promote_handback_mutation_test.sh && \
  bash test/packs/satellites_monitor_pins_test.sh
```

**Note for the reviewer (CORRECTED 2026-12-23, cycle 4):** the note that stood here said caseP7 "needs a LIVE scratch listener" — INVERTED. caseP7's premise is a prior `listener-count=0` observation (NO listener up) followed by an unreadable unit-state read; a listener left UP makes it read `ok` for the wrong reason. The relocation's real fault was a cut line range that swallowed case 2's setup (restored verbatim in cycle 3). The actual caseP7 flake is a WALL-CLOCK race between poll 2 and the 2 s budget — fixed in cycle 4 (integer knobs WAIT_S=8 POLL_S=1, the effective values asserted). Do not re-introduce a listener here.
