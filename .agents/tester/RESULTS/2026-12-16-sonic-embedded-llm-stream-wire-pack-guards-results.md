# Sonic Tester Results — embedded-LLM-stream wire pack guards

- **Task**: sonic/els-wire-pack-guards (follow-up to e4181aaf/cab18736)
- **Worktree**: /home/nea/ensemble-src-wt-sonic-tester-els-wire (detached @ d0630167a)
- **Base**: a9e694be2 = origin/latest = peeled tag v0.32.79
- **Tip**: d0630167af8fe10cb6dafe5917dbaa33d10bae2e
- **Diff**: 1 file changed (test/packs/sonic_embedded_llm_stream_wire_unit_test.sh, +313/-15); production untouched (helper blob 7fa204640695fc26f5ea66afe4acfc1e43a16fee identical at base and tip)
- **Helper sha256 (constant across all legs)**: 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5
- **Pack sha256**: 2814e3496c04b783b28aa61de554cd3948fe6e87d0c08592b5b2d7aebf46556a
- **Post-state**: git status --short clean; no stray .sonic-els-mutant; no leftover throwaway copies; no /tmp/sonic-els-* leftovers

## Verdict

TEST: PASS

Net-new reds vs base = 0. All coder claims reproduced.

## Leg table

| Leg | Status | Evidence |
|-----|--------|----------|
| L1 fixed pack at TIP | PASS | rc=0, wall=86s; RESULT: PASS |
| L2 sibling pack at TIP | PASS | 28 passed, rc=0, wall=28s; RESULT: PASS (28 passed, rc=0) |
| L3 migrated suites (13 files) | PASS | 503 passed / 0 failed, rc=0, wall=185s |
| L4 net-new reds | N/A | 0 reds at TIP → no base run needed |
| L5 m1 sensitivity | PASS | mutant RED ("a 0-byte backup WAS restored"); restored GREEN |
| L5 m2 sensitivity | PASS | mutant RED ("SCRUB-PROBE: FAIL (the harness child saw SONIC_ELS_SCRUB_PROBE='1')"); restored GREEN |
| L6 positive control | PASS | quoted below |
| L7-A old shape, NEW guard | PASS | helper sha identical before/after; "RESTORE REFUSED" printed |
| L7-B old shape, OLD guard | PASS (demonstrated) | helper truncated to 0 bytes (e3b0c442…); restored from byte snapshot (0d8e9801cf56…) |
| L8 ambient FAST_GREEN=1 | OBSERVATION | pack does NOT pass (rc=1); m4 becomes vacuous |

## L1 verbatim evidence

NEGATIVE CONTROL line:
```
[self-test] NEGATIVE CONTROL: PASS (the sentinel sha256 is unchanged: b7cdd2e4b3061014e8cc269d05a06d6db9ba0b5f31b6d28c31663159cb5ebb6c)
```

POSITIVE CONTROL line:
```
[self-test] POSITIVE CONTROL: PASS (the sentinel carries the backup's content)
```

SCRUB PROBE lines (three, one per python entrypoint):
```
SCRUB PROBE: PASS (the import guard child saw NO SONIC_ELS_SCRUB_PROBE)
SCRUB PROBE: PASS (the harness child saw NO SONIC_ELS_SCRUB_PROBE)
SCRUB PROBE: PASS (the plant child saw NO SONIC_ELS_SCRUB_PROBE)
```

Mutation lines m1..m4 (RED + restored GREEN):
```
[self-test] mutation m1: RED as required — RESULT: FAIL (self-test: a 0-byte backup WAS restored — the restore guard is vacuous)
[self-test] mutation m1: restored — the copy is GREEN again (fast-green mode, rc=0)
[self-test] mutation m2: RED as required — SCRUB-PROBE: FAIL (the harness child saw SONIC_ELS_SCRUB_PROBE='1')
[self-test] mutation m2: restored — the copy is GREEN again (fast-green mode, rc=0)
[self-test] mutation m3: RED as required — SCRUB-PROBE: FAIL (the import guard child saw SONIC_ELS_SCRUB_PROBE='1')
[self-test] mutation m3: restored — the copy is GREEN again (fast-green mode, rc=0)
[self-test] mutation m4: RED as required — SCRUB-PROBE: FAIL (the plant child saw SONIC_ELS_SCRUB_PROBE='1')
[self-test] mutation m4: restored — the copy is GREEN again (fast-green mode, rc=0)
```

Phase-2 (header + streaming drop):
```
[pack] mutated run rc=1
[pack] the mutated helper went RED as required
[pack] restored daemon/services/embedded_llm_stream.py from /tmp/sonic-els-helper-5MHlLr.py
[pack] restored sha=0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5
--- leg restored exit=0 ---
RESULT: PASS
```

Helper sha256 BEFORE run = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5
Helper sha256 AFTER  run = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5 (identical)
Pack sha256 BEFORE/AFTER = 2814e3496c04b783b28aa61de554cd3948fe6e87d0c08592b5b2d7aebf46556a (identical)

## L2 verbatim evidence

```
28 passed in 5.10s
[collect] tests/unit/test_embedded_llm_stream.py: 24 node(s)
[collect] tests/unit/test_skill_embedded_stream_migration.py: 4 node(s)
RESULT: PASS (28 passed, rc=0)
```

## L3 verbatim evidence

```
503 passed in 176.11s (0:02:56)
=== PYTEST RC=0 wall=185s ===
```
0 failed, 0 errors, 0 deselected. Helper sha256 after = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5 (identical).

## L4 — net-new reds

0 reds at TIP across L1/L2/L3. No base run needed. Net-new reds = 0.

## L5 — independent sensitivity (throwaway copies in MY worktree)

m1 (restore guard `[ ! -s ]` → `[ ! -f ]`):
```
[mutate] m1 applied to line 159: if [ ! -f "${backup}" ]; then
m1 mutant rc=1
m1 RED marker lines:
RESULT: FAIL (self-test: a 0-byte backup WAS restored — the restore guard is vacuous)
m1 restored copy rc=0
RESULT: PASS (fast green — phases 0 / 1 / 1b verified, phase 2 skipped)
L5 m1: OK (RED for the right reason, restored GREEN)
```

m2 (delete ` env "${SCRUB[@]}"` from the phase-1 harness run only):
```
[mutate] m2 applied to line 432: REPO_ROOT="${REPO_ROOT}" timeout 120 "${PY}" "${HARNESS}" 2>&1
m2 mutant rc=1
m2 RED marker lines:
SCRUB-PROBE: FAIL (the harness child saw SONIC_ELS_SCRUB_PROBE='1')
m2 restored copy rc=0
RESULT: PASS (fast green — phases 0 / 1 / 1b verified, phase 2 skipped)
L5 m2: OK (RED for the right reason, restored GREEN)
```

Real pack sha256 before/after L5 = 2814e3496c04b783b28aa61de554cd3948fe6e87d0c08592b5b2d7aebf46556a (identical). Helper sha256 = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5 (identical). Throwaway copies removed; git status clean.

## L6 — positive control (quote)

```
[pack] restored /tmp/sonic-els-sentinel-2gZViS.txt from /tmp/sonic-els-popbk-r6amR9.bin
[self-test] POSITIVE CONTROL: PASS (the sentinel carries the backup's content)
```
A populated backup DOES restore and the sentinel carries the backup's content byte-for-byte (cmp verified in-script). This distinguishes a working guard from a broken one.

## L7 — the old footgun shape now does nothing

L7-A (old shape: creation-time populate_backup neutralised so BACKUP stays 0-byte; phase 1 replaced with `false` so the EXIT trap fires before phase 2; NEW guard retained):
```
helper sha256 BEFORE = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5  size=19811
L7-A rc=1
helper sha256 AFTER  = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5  size=19811
[pack] RESTORE REFUSED: the backup is absent or empty (/tmp/sonic-els-helper-Pe8cty.py) — daemon/services/embedded_llm_stream.py is left untouched
L7-A: PASS — the helper is byte-identical (the 0-byte backup was NOT restored)
L7-A: the 'RESTORE REFUSED' line IS present
```

L7-B (historical contrast: same old shape WITH the OLD guard `[ ! -f ]`):
```
helper sha256 BEFORE L7-B = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5  size=19811
helper sha256 AFTER  L7-B = e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  size=0
L7-B: the OLD defect is DEMONSTRATED — the helper was truncated to 0 bytes
```
Then restored from the byte snapshot (never git checkout):
```
helper sha256 RESTORED = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5  size=19811
L7-B: the helper is restored byte-identically (sha256 + cmp)
```

Post-state: pack sha256 = 2814e3496c04b783b28aa61de554cd3948fe6e87d0c08592b5b2d7aebf46556a (identical); helper sha256 = 0d8e9801cf56f8dee5d6fd672a7cecc98b942af1035720db467c0102dd5a89e5 (identical); git status clean; no throwaway copies.

## L8 — ambient-vacuity observation (report, do not adjudicate)

With SONIC_ELS_FAST_GREEN=1 exported ambiently (without SONIC_ELS_SKIP_MUTATION_LEGS=1), the pack does NOT pass. The m4 mutation leg becomes vacuous: the throwaway copy inherits FAST_GREEN=1 and skips phase 2, so the phase-2 scrub drop has no observable effect, and the mutant goes GREEN.

Observed RESULT line:
```
RESULT: FAIL (phase 1b: the mutant m4 went GREEN — the guard is VACUOUS)
```
The pack exits rc=1. This is the ambient-vacuity hazard: exporting FAST_GREEN=1 ambiently (rather than explicitly per restored-copy verification) makes the m4 guard untestable. Not adjudicated; reported as observed.

## L4 classification

0 reds at TIP. No base run performed. Net-new reds = 0.

## NOT-VERIFIABLES

- None. All legs executed and verified. (The L8 ambient-vacuity observation is a reported observation, not a non-verification.)

## Worktrees

- wt-stray: /home/nea/ensemble-src-wt-sonic-tester-els-wire (left in place with this RESULTS file; integrator carries RESULTS into the tip and closes the tree)
- wt-close: base worktree was never created (no base run needed — 0 reds at TIP)
