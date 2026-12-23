# Satellites roll-repair — cycle 4 (final) — RECEIPT

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**CODE TREE: `dd09d012f3c342b9e2adb4ec77ae2844089f7fc1`** (the receipt commit sits on top of it; docs-only)
**Base chain:** cycle 3 `a132c364f`…`206b5d05a`/`edfc0f0dc` → cycle 4 **`dd09d012f`**. Unpushed — the giter cuts.
**Verdict addressed:** 🔴 0 critical · 2 must-fix (P1, P2 — both in the certification harness's time-budget layer) · 13 notes.

## P1 — the silently-rejected poll knob (must-fix) — LANDED, both halves

**The defect (mine):** `test/packs/satellites_promote_handback_test.sh` set `ENSEMBLE_SATELLITES_HANDBACK_POLL_S=0.2`,
but `_numeric_knob` (`lib.sh:122-136`) accepts decimal INTEGERS only ⇒ rejected ⇒ `poll_s` silently
became the **2 s default**; the ERROR line went to stderr, was swallowed by the case's `2>&1`
into `$OUT`, matched no assertion ⇒ invisible in a green run. The delivered window was
`T_census < 2.0 s` on a 4 s budget — the race the case was meant to remove.

**Half (a) — integer knobs sized to the real census read:**
`WAIT_S=8 POLL_S=1` ⇒ poll 2 lands at `T_census + 1 s` against an 8 s deadline ⇒ the verdict
holds iff **`T_census < 7 s`**. **Measured on this host (load 6.23, 2026-12-23):** `ss -H -ltn`
19–30 ms (8 samples: 30/20/21/20/20/19/19/19); the pack's own census helper
`_satellite_handback_listener_count` ~40 ms (3 samples: 40/42/42). The pack's fence tolerates a
4 s read; 7 s covers it with margin. The case costs 8 s (the loop runs to its deadline).

**Half (b) — the EFFECTIVE knobs are asserted:** `lib.sh`'s `satellite_handback_check` now states
`satellite handback: budget wait_s=<n>s poll_s=<n>s (the VALIDATED values — a rejected knob falls
back to the documented default)` in its own output right after the `_numeric_knob` parses; the pack
asserts it — case1 (the shared budget) `wait_s=2s poll_s=1s`, caseP7 `wait_s=8s poll_s=1s`. A
rejected knob can no longer hide inside a green run (it would print the default `90 / 2`).

The comment at the case states the DELIVERED numbers and the measurement (not the intended ones).

## P2 — the three cap tiers (must-fix) — LANDED, derived from the measurement

**The defect (mine):** Layer-2 was raised to 420 s while `.agents/tester/PACKS.md:71` documented
the outer as `timeout 300` ⇒ under the documented invocation the pack was killed by the OUTER wall
before its own Layer-2 fired ⇒ the `RESULT: TIMEOUT` mapping was dead code and the "exactly one
RESULT: line" contract broke; the cycle-3 green (302 s) was already 2 s over the documented cap.

**Re-measured at the FINAL configuration (P1's honest budget included):**
* hand-back pack alone: **wall 50 s** (was 43 s; caseP7's 8 s budget is the +7 s).
* hand-back-mutation pack (plain invocation, no env overrides): **wall 313 s**, **6 of 6 legs**,
  `RESULT: PASS`; the slowest leg M-B ≈ 63 s (313 − 5 × 50).

**The tiers, derived:** inner cap **120 s** (the pack's default `SATHM_RUN_TIMEOUT`, its own
documented measured configuration; ≥ the slowest leg 63 s + margin) ≤ Layer-2 **420 s** (= the
measured wall × 1.34, a 107 s margin) ≤ the documented outer **`timeout 450`** (PACKS.md raised
from 300; its stale "wall 204 s / 280 s" note refreshed). The derivation is recorded in the pack's
header; the two stale `timeout 280` mentions (`:6`, `:106`) are fixed. The per-leg hang rail is
unchanged: an inner run is cut at 120 s ⇒ INCONCLUSIVE, never RED.

## The notes with teeth — landed

| Note | Landed |
|---|---|
| `mut:216-226` signal-killed mutant ⇒ RED | **Only rc 1 (the pack's own FAIL) can prove a RED**; any other exit (137 SIGKILL, 143 SIGTERM, abnormal) ⇒ `INCONCLUSIVE`, never RED |
| `pack:935` count printed, not asserted | **`EXPECTED_ASSERTIONS=99` asserted** (`[count] OK: exactly 99`); 99 = cycle 3's 97 + the two effective-knob assertions; the check adds nothing to the count |
| `lib.sh:15568` `tr -d` deletes, not trims | a **real trim** (leading/trailing only, POSIX `${var#…}`/`${var%…}`); smoke: `'v0.32.131 '`⇒`v0.32.131`, `'  v0.32.131'`⇒kept, **`'v0. 32.131'`⇒ survives the trim ⇒ REJECTED by the ERE**, `'v0.32.131-rc1'`⇒rejected |
| `mut` no `promote.sh` leg | **NOT added — not cheap, said so:** the mutation pack overlays `lib.sh` only (via `SATELLITES_HANDBACK_LIB`); a `promote.sh` leg needs new overlay plumbing (a second copy path, the pack's S2 case reading an env-overridable path) AND changes the leg-count contract (6→7). The S2 text pin (the check precedes `lock_release`) stands as the only coverage of the placement. Recorded here as a follow-up. |
| `pack` R-legs after the tripwire | the **tripwire + syntax legs run LAST** (after S1–S3 and R1–R5), so a TRIPWIRE line from any late leg is seen |
| `mut:6`/`:106` `timeout 280` | fixed to 420 |
| `pack:14` receipt → `cycle2.md` | → **`cycle4.md`** (this doc); the `test_probe_listener.py` docstring pointer too |
| `cycle2.md:31,:44,:135` inverted premise | **corrected in place** (3 spots): caseP7's premise is a prior `listener-count=0` observation (NO listener up) — "do not re-introduce a listener" |
| `upgrade_tools.py:85-86` duplicate `import hashlib` | one removed (the pre-existing line kept). **ruff is not installed in the canonical venv** (`No module named ruff`) — F811 verified by inspection + `py_compile` |

**Deferred (per the ruling, not now):** `lib.sh:15425`'s `2>/dev/null` swallowing `_warn`'s stderr
(pre-existing) · the deliberate strict-ERE vs loose-glob asymmetry at `:15563` (documented) · the
`ss` census-read duration on the certification host — **now MEASURED here** (19–30 ms raw, ~40 ms
via the helper, load 6.2): P1 was a **latent** flake on this host at this load (40 ms ≪ 1 s), and
the 7 s window makes it inert up to a ~175× slowdown.

## The executed receipt (code tree `dd09d012f`, working tree clean)

```
=== ss census read (load 6.23) ===   ss -H -ltn 19–30 ms · helper ~40 ms
=== TRIM SMOKE ===                    'v0.32.131 '⇒kept · '  v0.32.131'⇒kept · 'v0. 32.131'⇒REJECTED · 'v0.32.131-rc1'⇒REJECTED
=== UNIT DIR ===                      510 passed in 11.00s   (0 failed / 0 skipped)
=== MUTATION MODULE (plain pytest) ===  2 passed in 0.46s
=== SYNTAX + COMPILE ===              SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh           rc=0  RESULT: PASS  [count] OK: exactly 99   wall 50 s
pack=satellites_promote_handback_mutation_test.sh  rc=0  RESULT: PASS  6 of 6 legs           wall 313 s
        control GREEN · M-A RED · M-B RED · M-C RED · M-D RED · M-E RED
        effective knobs asserted: case1 wait_s=2s poll_s=1s · caseP7 wait_s=8s poll_s=1s
```
(The hand-back and mutation packs were run on the working tree whose content is byte-identical to
the committed `dd09d012f` — the commit followed the runs with no further edits; the unit dir, the
mutation module and syntax/compile were re-run after staging, immediately before the commit.)

**Tier order holds:** 120 (inner) ≤ 420 (Layer-2) ≤ 450 (documented outer, PACKS.md) and the
measured wall 313 s < 420.

## For the front door
* A **`promote.sh` mutation leg** (the hand-back placement/order pin) is a real coverage gap —
  follow-up, needs overlay plumbing in the mutation pack (see the note above).
* S6 (the (g) sha `cb2c4b12…`) — still the tester's to confirm against a recorded arm row.
* The cut slot re-derives to ≥ `.136`.
