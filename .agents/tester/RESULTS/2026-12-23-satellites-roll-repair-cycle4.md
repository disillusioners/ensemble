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


---

## ADDENDUM (2026-12-23, post-certification) — the two gate-coverage gaps closed

**Tree: `6cff6a9f7e833036e4813561cf77d7f415094e87`** (clean) on top of `3a5465e66` (the certified tree).
**No product change** — the two gaps were coverage, not behaviour.

### 🔴 Gap 1 — the await-collapse class had NO committed mutant

The tester proved the defect ad hoc (`assert 'exhausted' in ['stand-down' × 6]`): the lane stands down
forever and never exhausts. **Root cause:** `monitor.py:1545`'s main-up wrapper is
`return bool(await _maybe_await(self._main_up_fn()))`. Collapse the await →
`bool(self._main_up_fn())` → `bool(<coroutine>)` is ALWAYS True → guard 1 never fires, the stand-down
streak never advances, the `main-not-up` exhaustion is UNREACHABLE.

**Why no committed mutant covered it:** the existing pins override `_main_up` **above** the wrapper, so
they never exercise the await; the mutation set had only M8 (guard removal — a different class).

**The leg** (`tests/unit/satellites/test_monitor_mutation.py`, plain pytest — **2 → 3 tests**): the
mutant collapses the wrapper's await; the drive injects an **ASYNC `main_up_fn` returning False through
the wrapper** and asserts **both sides**:
* the SHIPPED wrapper: `TICK_STAND_DOWN` first, `TICK_EXHAUSTED` in the results, and an alarm whose
  detail names `main-not-up` (the streak is loud);
* the COLLAPSED wrapper: **no** `main-not-up` alarm — the exhaustion is unreachable.
A collapse therefore turns the shipped-side assertions RED ✓.

**Two mechanisms found while landing it (both recorded in the leg):**
* the leg is **sync** (`def`, not `async def`) — `asyncio.run` inside pytest-asyncio's running loop
  raises and leaves the coroutine never awaited (the (e) leg is sync for the same reason);
* the mutant's leftover coroutine raises a `RuntimeWarning` — that warning IS the defect being
  demonstrated (pytest reports `3 passed, 1 warning`).

### 🟡 Gap 2 — the proc-root seam gate was unpinned

The property holds at runtime (both branches proven; the S5 helper resolves `/proc`; no second
unwarned seam), but no pin turned red if the TESTMODE gate were removed. **Two new cases in the
hand-back pack** (its wall is 50 s — room):
* **caseR6** — `ENSEMBLE_PROC_ROOT` points at the fake tree and the marker is **NOT** 1 ⇒ the seam is
  ignored: the fake tree **cannot influence the verdict** (`release=v0.32.131` absent, `satellite
  rolled: ok` absent, the verdict is `UNDETERMINED release-unresolved … proc_root=/proc`), and the
  ignore is announced **LOUDLY** (`IGNORED — the proc-root seam is TEST-ONLY … reading /proc`).
* **caseR7** — the marker **IS** 1 ⇒ the seam is honoured: the fake tree's release IS read
  (`satellite rolled: ok … release=v0.32.131`) and the redirect is announced
  (`TEST MODE — the release read is redirected to ENSEMBLE_PROC_ROOT=…`).

**Where the announces are asserted — and why:** the release read runs in a subshell whose stderr the
check swallows (`2>/dev/null` on the release-of-pid call — the pre-existing, **DEFERRED** gap), so the
announces never reach the check's stdout. They DO reach the narrative log (`_warn` →
`ENSEMBLE_UPGRADE_LOG_FILE`), so the cases assert them there. Corollary: with a log file set, `_log`
writes to the **file only** (the verdict leaves stdout) — so R7's verdict assertions read the log, and
R6's absence checks read the **combined** output+log (an absence checked against stdout alone would be
vacuous).

### The pack header arithmetic (monitor-pins)

`M5-M19 (15) + M23, M24, M25-OUTER, M26, M27, M31, M32 (7) = 22` RED-producing legs; the **23**
`expect_green` call sites are the BASELINE plus those 22 legs — a separate count, not a 23rd leg. The
pack's behaviour is untouched (comment only).

### The executed receipt (tree `6cff6a9f7`, working tree clean)

```
=== MUTATION MODULE (plain pytest) ===  3 passed, 1 warning in 0.59s   (the warning IS the defect)
=== UNIT DIR ===                         511 passed, 1 warning in 11.20s
=== SYNTAX + COMPILE ===                 SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh  rc=0  RESULT: PASS  [count] OK: exactly 110 assertions
                                            wall 53 s
        [caseR6] OK: 'IGNORED — the proc-root seam is TEST-ONLY' · 'reading /proc'
                    absent 'release=v0.32.131' · absent 'satellite rolled: ok'
                    journal: satellite rolled: UNDETERMINED release-unresolved … proc_root=/proc
        [caseR7] OK: 'satellite rolled: ok (…)' · 'release=v0.32.131'
                    'TEST MODE — the release read is redirected to ENSEMBLE_PROC_ROOT='
```
The hand-back pack's asserted count rose **99 → 110** (the two new cases' eleven assertions), and the
`[count]` check keeps it honest: a silently skipped or lost case lowers it and the pack FAILS.

### For the tester / approver
* The two touched legs: the new await-collapse mutant (plain pytest, 3 passed) and the hand-back
  pack's caseR6/caseR7 (110 assertions, PASS).
* The monitor-pins pack is **behaviour-untouched** (a comment) — no re-run needed for the arithmetic.
* Still open from earlier cycles: the `promote.sh` mutation leg (the hand-back placement/order pin has
  no mutation coverage — it needs overlay plumbing in the mutation pack), S6 (the (g) sha against a
  recorded arm row), and the deferred `2>/dev/null` stderr gap (now characterised: the seam's warns
  reach the log, not the check's stdout).
* The lane tip is 52 commits behind `origin/latest` (`0.32.139`): the giter re-syncs at the cut and the
  tester re-verifies the ten diverged files that hold the repair.
