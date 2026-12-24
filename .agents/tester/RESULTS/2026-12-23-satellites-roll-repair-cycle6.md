# Satellites roll-repair — cycle 6 (iteration-002 residuals) — RECEIPT

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**On top of:** `e9051d443` (the tester's re-run: ALL legs PASS — B1(i)/(iii) and B2 CLOSED; the
unit-name-token judgement call ACCEPTED as a sound substitute for the self-env).
**Four residuals, one commit.** Unpushed — the giter cuts.

## 1. 🟡 B1(ii) — every emission site is now pinned (was 2 of 6)

All six `satellite_rolled` emission sites in `_satellite_handback_check_target` carry `$seam_mark`;
the pack now asserts each one:

| Site | Verdict | Pinned by | Form |
|---|---|---|---|
| 1 | `UNDETERMINED host-unresolved` (fail-fast, before the loop) | **caseP4** | present — `testmode=1` |
| 2 | `UNDETERMINED release-unknown` | **caseR3** | present |
| 3 | `UNDETERMINED release-unresolved` | **caseR2** (present) + **caseR6** (absent — the seam not used) | both |
| 4 | `FAILED stale-release` | **caseR1** | present (the explicit assertion the reviewer asked for) |
| 5 | `satellite rolled: ok` | **caseR7** | present |
| 6 | the deadline verdict (`FAILED <reason>`) | **case4** (`listener-count=2`) | present |

Site 1 was never exercised before — caseP4 (the unresolved bind host) produces it, and its row
reads `… testmode=1` like every seam-armed target. The class that started this lane was an unpinned
production seam; no emission site is left unpinned.

## 2. 🟡 A malformed unit spec now FAILS CLOSED

A unit name with **no `@`** used to yield the whole unit name as the env token and land in the
dev/sandbox branch (only an *empty* segment failed closed). Two lines of defence now:

* the **token derivation** treats a missing `@` as UNRESOLVED (`env_token=""` unless the name
  matches `*@*`) ⇒ the seam fails CLOSED;
* the **spec parser** skips a name without the `@<env>.service` token with a NAMED skip row —
  "the unit name carries no @<env>.service token, so the env is unresolved (the proc-root seam
  fails CLOSED); target skipped" — so a malformed spec produces **no verdict row at all**.

**caseR8** pins it: the loud unresolved warn in the narrative log, the skip row EXISTS in the
journal, NO `satellite_rolled` row (a fresh journal), rc 0. (The skip row is written first and the
loop then journals its own `skipped (no targets)` row, so the pack asserts the skip row's
**existence** rather than its being last.)

## 3. 🟡 The runbooks name the real source of the gate

Both passages (`promote-handback-serving-green-closer.md` §11.0 and `satellites-cutover.md`) said
the gate reads the "self-env"; they now say it reads the **`@<env>.service` token in the target's
unit name** (the target's own identity), with the live/unresolved behaviour stated truthfully.

## 4. 🟢 The cycle-5 receipt quotes what was measured

`elapsed=1s` → `elapsed=0s` (the measured rows). The assertion itself is presence-based, so nothing
was broken — a receipt must quote what was measured.

## The executed receipt

```
=== (g) PIN ===                        1 passed
=== MUTATION MODULE (plain pytest) === 6 passed, 1 warning   (the warning IS the defect)
=== UNIT DIR ===                       514 passed, 1 warning  (0 failed / 0 skipped — the new pins are pack-side)
=== SYNTAX + COMPILE ===                SHELL_SYNTAX_ALL_OK / COMPILE_OK
pack=satellites_promote_handback_test.sh  rc=0  RESULT: PASS  [count] exactly 121   wall 54 s
        R2/R3/R4/R7 rows: … testmode=1   ·   R6: absent   ·   R8: the malformed-spec skip row exists, no verdict row
```
The hand-back-mutation and monitor-pins packs were **not** re-run in this pass (per the instruction:
the tester re-runs the hand-back pack only); none of their mutation anchors were touched — the
edits are the seam's token derivation, the spec parser's new skip, pack assertions, runbook text
and a receipt quote.

## For the tester / the fresh approver (iteration 002)
* Touched: `scripts/upgrade/lib.sh` (the token derivation + the spec-parser skip), the hand-back
  pack (5 site pins + caseR8 + `EXPECTED_ASSERTIONS=121`), both runbooks, the cycle-5 receipt.
* Still filed, not in this pass: the declined `promote.sh` mutation leg · the registry gap (the
  pytest-only mutation legs) · the repo-wide `timeout 280` hits · currency (the 52-commit re-sync is
  the giter's; the re-verification is the tester's) · the live symptom masking.
* `pyproject` measures 0.32.134 — the bump obligation stands.
