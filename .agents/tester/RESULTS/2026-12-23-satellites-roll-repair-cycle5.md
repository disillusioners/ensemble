# Satellites roll-repair — cycle 5 (post-certification: B1 + B2 + the notes) — RECEIPT

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**Verdict addressed:** 🔴 0 critical · **2 must-fix** (B1 the seam's false production verdict; B2 the
unpinned production constructor) · 13 notes (9 required, 4 deferred).
**Unpushed** — the giter cuts; the tip is 52 commits behind `origin/latest` (0.32.139) and the
re-certification on the merged tree is owed.

## 🔴 B1 — the test seam wrote an UNMARKED FALSE SUCCESS into the production journal

**All three parts landed:**

1. **The seam can never arm in a live promote.** The gate is read from the **target's own unit
   name** — the managed deployment's env token rides `…@<env>.service`:
   * a **live** token ⇒ the seam is OFF (a loud `DISABLED — the proc-root seam can never arm in a
     LIVE promote` warn);
   * an **unresolved** token ⇒ the seam **fails CLOSED** (the same warn, "the target's env could not
     be resolved");
   * a dev/sandbox token ⇒ the seam is honoured **only** with
     `ENSEMBLE_SATELLITES_HANDBACK_TESTMODE=1` (the pack's dev-fenced rig ⇒ the pack's R6/R7 cases
     keep working in the dev fence, exactly as the reviewer required); without the marker it is
     IGNORED with a loud warn.
   The decision now lives in the CALLER (`_satellite_handback_check_target`, which knows the unit)
   and is passed to the release read (`_satellite_handback_release_of_pid <pid> <seam>`) — the read
   itself no longer decides, and it no longer swallows the announce in a `2>/dev/null` subshell.
2. **The journal row carries the disclosure.** Every `satellite_rolled` row this target produces
   carries **`testmode=1`** when the seam was used (all six row sites in the check). Measured in the
   pack: R1's row reads `… release=v0.32.131 elapsed=0s) testmode=1` and R7's likewise; R6's (the
   seam NOT used) carries none — both pinned by the pack.
3. **The false statements are corrected.** The code comment that claimed "never a production verdict"
   and BOTH runbook passages (`promote-handback-serving-green-closer.md` §11.0 and
   `satellites-cutover.md`) now state what is true: the seam is dev/sandbox-only, it can never arm
   in a live promote, an unresolved env fails closed, and the rows it produces are MARKED.

**Why the gate is the managed env token (and not the daemon's self-env):** the reviewer pointed at
`lib.sh:15545` (the daemon's self-env), but the pack's fixture runs with `ENSEMBLE_SELF_ENV=live`
while its MANAGED deployment is the dev-fenced rig — so the self-env reading would disable the seam
in the pack and break R6/R7, contradicting "keep the pack's R6/R7 cases working (they run in the
dev fence)". The unit-name token is the same "is this a live promote?" question answered from the
target, and it satisfies the ruling's intent exactly (a live target ⇒ unreachable) while keeping
the pack's dev-fence cases green.

## 🔴 B2 — the PRODUCTION async-gate constructor is now pinned

`daemon/api.py`'s `_sat_main_up` closure is built inside the application's lifespan setup, so it
cannot be imported or called from a test ⇒ the property is pinned at the **source level** (the
technique the shell side already uses), in `tests/unit/satellites/test_monitor_mutation.py`:

* `test_the_production_main_up_gate_is_awaited_and_wired` — the closure is declared
  (`async def _sat_main_up()`), it **awaits** (`return await satellites_main_up(`), it is the fn
  handed to the monitor (`main_up_fn=_sat_main_up,`), and it is NOT a sync `lambda:`.
* `test_mutation_b2_the_await_of_the_production_gate_cannot_be_dropped` — a mutant that drops the
  await ⇒ the pin goes RED.
* `test_mutation_b2_the_production_gate_cannot_be_a_sync_lambda` — a mutant that swaps the injected
  gate for `lambda: True` ⇒ the pin goes RED.
* The mutants are **source mutations, never executed** (`_mutate_source`): api.py builds an entire
  application at import time.

## The notes (all landed)

| Note | Landed |
|---|---|
| the raising-gate pin passed VACUOUSLY | the pin now proves the gate was **CALLED** (`called` flag) — a stand-down without the gate proves nothing |
| the fixture injected a SYNC gate | the fixture's gate is now **async** (like production's closure) — a sync gate cannot reproduce `bool(<coroutine>)` being always True |
| the (g) `journal_splice.py_sha256=` was unasserted | new pin `tests/unit/tools/test_upgrade_provenance_sha.py`: the recorded sha == the file's actual sha256 (`cb2c4b12…` — the lane TIP's value ⇒ a deliberate TRIPWIRE to re-derive at the re-sync) |
| the monitor-pins pack asserted no count | **23 expect_green sites asserted** (the BASELINE + the 22 RED-producing legs) |
| three contradicting docstrings | the `main_up_fn` doc now states the **composite OR listener** rule and that the gate is awaited; the streak comment states its threshold is DERIVED from `max_attempts` while counting CONSECUTIVE stand-downs; `_stand_down_exhausted` names `max_attempts` as the CALLER's budget (not the attempt ladder's) |
| the shell ERE vs the resolver ("MUST agree") | the comment now states the truth: the resolver accepts any version segment, the shell's running parser accepts any v-prefixed segment, and only the PROMOTED side is strict (v<major>.<minor>.<patch>) ⇒ a suffixed operator value is NOT a release name ⇒ `release-unknown` (fail-closed) |
| `max_attempts` had two meanings | disambiguated by comment (the streak's threshold is DERIVED from it; the detail's `max_attempts` is the caller's budget) |
| the sync `main_listener_live` has no production caller | labelled **TEST-ONLY** in its docstring |
| stale registry numbers | PACKS.md's unit count (514 collected/passed), the hand-back row (112 asserted), the mutation row (wall 350 s, the tiers re-derived), the receipt's "510" |

**Deferred (per the ruling, filed not now):** the hand-back `ok` being release-NAME-aware rather
than payload-aware · the socket leg acting on a bound socket alone · no timeout owned at the wrapper
· the pure-deletion legs masked by `-x` · the commission's 4th declared gap (F1 lane's docs).

**Still open from earlier cycles:** the **`promote.sh` mutation leg** (the hand-back placement/order
pin has no mutation coverage — it needs overlay plumbing in the mutation pack).

## The executed receipt

```
=== (g) PIN ===                        1 passed
=== MUTATION MODULE (plain pytest) === 6 passed, 1 warning   (the warning IS the defect)
=== UNIT DIR ===                       514 passed, 1 warning  (0 failed / 0 skipped)
=== SYNTAX + COMPILE ===                SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh           rc=0  RESULT: PASS  [count] exactly 112   wall 51 s
pack=satellites_promote_handback_mutation_test.sh  rc=0  RESULT: PASS  6 of 6 legs          wall 350 s
pack=satellites_monitor_pins_test.sh               rc=0  RESULT: PASS  LEG COUNT OK (23)     wall 307 s
        caseR6: the seam IGNORED · the fake tree cannot influence · NO testmode disclosure
        caseR7: the seam HONOURED · the fake tree's release read · the row carries testmode=1
```
**The cap tiers, re-derived from the final configuration:** the six-run wall is **350 s** (P1's
honest 8 s caseP7 budget adds ~4 s to every inner run) ⇒ **inner 120 ≤ Layer-2 420 (the wall × 1.2)
≤ the documented outer 450** — the order holds and the measured wall sits 70 s under the Layer-2.

## For the tester / approver
* The touched legs: the hand-back pack's R6/R7 (the seam gate + the disclosure), the B2 pins (the
  production constructor), the raising-gate pin (now discriminating), the async fixture, the (g) sha
  pin, the monitor-pins leg count.
* The (g) sha pin is a **tripwire**: it must be re-derived when the giter re-syncs the tip.
* The `pyproject` measures 0.32.134 — the bump obligation stands.
