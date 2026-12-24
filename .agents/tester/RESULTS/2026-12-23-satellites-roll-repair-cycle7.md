# Satellites roll-repair — cycle 7 (the approver's folded notes) — RECEIPT

**Lane:** `feature/satellites-roll-repair` in `/home/nea/ensemble-src-wt-satellites-roll-repair`
**On top of:** `9a84c6aaf` (iteration 002 APPROVED, stage-only). **This commit changes `lib.sh` and
the hand-back pack ⇒ the certification carry bound to `9a84c6aaf` is VOIDED** — the tester re-proves
the hand-back pack and the mutation pack's static non-interference, and the merged-tree
re-certification re-runs everything anyway.

## The six folded notes

| Note | Landed |
|---|---|
| **N5** — the live-token match was CASE-SENSITIVE (`@LIVE`/`@Live` fell to the dev/sandbox branch) | the token is now lower-cased for the comparison (`env_token_lc`), so a case variant lands in the **LIVE** branch ⇒ the seam **OFF** ⇒ fail closed. **caseR9** pins it: an `@LIVE.service` target ⇒ the loud "the proc-root seam can never arm in a LIVE promote" warn, the fake tree **cannot** influence the verdict (`UNDETERMINED release-unresolved`), and the row carries **no** `testmode=1` disclosure. |
| **N2** — the bare "never a production verdict" survived in a runtime `_warn` | the runtime string now carries the corrected form: "a fake tree — every row it produces carries the `testmode=1` disclosure, so a redirected read can never be mistaken for a production verdict" (the code comment and both runbooks already did). |
| **N1** — the hand-back runbook over-applied the skip | corrected: the **skip** applies to the no-`@` variant only — a name that carries `@` (even `x@.service`, whose token is empty) is accepted by the parser and checked normally against `/proc`; only the **seam** fails closed for it. (`satellites-cutover.md` already stated it correctly.) |
| **N6** — an empty `ENSEMBLE_SATELLITES_HANDBACK_TARGETS` is not "no targets" | documented: the `:-` default falls back to the **live** row (fail-safe — the hand-back still judges the live satellite); "no targets" needs an explicitly empty list (e.g. `;;`). |
| **N7** — the token derivation | documented: the token is taken after the **first** `@` and cut at the **first** `.` (`a@b@dev.service` ⇒ `b@dev` ⇒ the dev/sandbox branch, the explicit test marker still required). |
| **N3** — the registry drift | `PACKS.md:78` (cited as `:69` when this receipt was written — the row moved) now states the **satellites dir** collects **514** (514 passed / 0 failed / 0 skipped) while the PACK's authoritative command collects **549** (514 + the pack's own 35 nodes) — **measured**, not quoted: `SATELLITES_TEST_COLLECT_ONLY=1 … satellites_unit_test.sh` → `549 tests collected`. |

## The executed receipt

```
=== SYNTAX + COMPILE ===                SHELL_SYNTAX_ALL_OK / COMPILE_OK
=== the pack's authoritative collect === 549 tests collected in 5.29s
pack=satellites_promote_handback_test.sh  rc=0  RESULT: PASS  [count] exactly 125   wall 56 s
        caseR9: '@LIVE' ⇒ the seam OFF · the fake tree cannot influence · no disclosure
        R8:    a malformed spec ⇒ skipped (no verdict row) · the seam fails closed
        R2/R3/R4/R7 rows carry testmode=1 · R6 carries none
```
The hand-back-mutation and monitor-pins packs were not re-run (per the instruction: the tester
re-proves the hand-back pack and the mutation pack's static non-interference); the edits touch
`lib.sh`'s seam token comparison, one runtime warn string, the pack's assertions, two runbooks and
the registry line — **no mutation anchor** (M-A/M-B/M-C/M-D/M-E) was moved.

## Recorded, not folded (the approver's ruling)
* **N4** — the version bump is the giter's job at the cut.
* **N8** — `seam_mark` is set whenever the seam was *honoured*, so a target that armed it but never
  reached the release read still carries `testmode=1` — over-disclosure, safe.
* The U-items (U1–U14) — filed as a follow-up ledger.
