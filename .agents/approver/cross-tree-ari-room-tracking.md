# Approver Tracking — cross-tree-ari-room

Plan set: `.agents/shared/planning/cross-tree-ari-room/` (10 files, 9403 lines)
Worktree: `/home/nea/ensemble-src-wt-xtree-ari-room` @ `feature/cross-tree-ari-room` HEAD `0f63e145d` (plan dir untracked; HEAD == the plan's declared BASE)
Mode: Plan Approval — 4 section-parallel workers (`plan-gate-terminal-verification` each; large-plan exception), fan-in via todo_graph.
Requirement source: the commission text supplied by the front door (4 clauses + 7 constraints + release-deliverable scope).

---

## Iteration 001 — REJECTED (2026-12-04)

| Worker | Slice | Lines | Verdict | Blocking |
|---|---|---|---|---|
| w-design | plan-overview.md + decisions.md + technical-analysis.md + architecture-recommendation.md | 2314 | REJECTED | 2 |
| w-core | phase1-plan.md + phase2-plan.md + phase3-plan.md | 3055 | **APPROVED** | 0 (3 notes) |
| w-ergonomics | phase4-plan.md + phase5-plan.md | 1405 | REJECTED | 6 |
| w-ledger | component-checklist.md | 2629 | REJECTED | 3 |

**11 distinct blocking issues** (no overlap requiring merge; one note merged — w-design N1 == w-ergonomics N1).

Blocking:
- B1 (w-design) — plan set fails its OWN program-wide integrity gate G0.1 (`plan-overview.md` §10): fusion check non-empty on phase4-plan.md:472 / decisions.md:185 / component-checklist.md:2406,2407,2409,2410; check-1 uniqueness command prints 38 duplicated citation rows (can never be empty); D-XR/Q-XR/AMD-XR definition-file regex `^\| *D-XR-[0-9]+ *\|` never matches the bold form `| **D-XR-1** |` => VACUOUS gate.
- B2 (w-design) — `decisions.md` §1.2 heading says D1–D13, table defines D1–D18; D14–D18 absent from the `plan-overview.md` §3.1 mirror (heading still D1–D10); §10 census stale (40→44 risks, 13→18 rulings, 27→63 amendments, 74→98 ledger rows, 13→14 questions); §7 heading R-XR-1…R-XR-35; §13 omits Q-XR-14; §2.1/§5 Phase-5 gate range G5.1–G5.10 vs 13 defined; duplicate gate headings phase5-plan.md:663 and :709.
- B3 (w-ledger) — `component-checklist.md` §1 Ledger index lists 74 of 98 entries (XR-C-75…XR-C-98 live only in §8).
- B4 (w-ledger) — `component-checklist.md` §9.1 Revision 5 duplicated verbatim at lines 2508 and 2570.
- B5 (w-ledger) — `component-checklist.md` §5 first byte-identity proof unrunnable against BASE: `block(base_m, 'elif joiner_tree_root is None', …)` but base `membership.py:275` reads `if joiner_tree_root is None or …` => ValueError, proof never executes.
- B6 (w-ergonomics) — `phase4-plan.md:360-367` G4.2 / `:400-405` G4.4 VACUOUS for `RoomReadInput`: the segment test is satisfied by `tag: Annotated[str | None, Field(default=None, …)]` (room.py:455-460) — raw base run prints `RoomReadInput OPTIONAL: True` while `room_id` is still a required `str`.
- B7 (w-ergonomics) — `phase4-plan.md:176-215` resolver "EXACT code": (a) `SYSTEM_ROOM_KIND_ARI` not imported (0 hits in daemon/tools/room.py at base) => NameError; (b) §3.5a insertion point "immediately after the `_gate` check" leaves `room_service` unbound (bound only at room.py:661) => UnboundLocalError, and G4.3 still passes on that placement; (c) NO behavioural gate or test exercises the resolver — §5 obligations have no named test file.
- B8 (w-ergonomics) — `phase5-plan.md:711-718` G5.8 self-contradictory: §4 greps ELEVEN names, §7 (`:926`) says "exactly five".
- B9 (w-ergonomics) — `phase5-plan.md:663-670` G5.2 "expect 1" unsatisfiable: Phase 3 owns FOUR per-site tagged-terminal notice proofs (phase3-plan.md:684, :1169) but names none; count is 4 if they share the prefix, 0 if they differ.
- B10 (w-ergonomics) — `phase5-plan.md:689-698` / `:924` G5.6 requires the PROMOTE end-state (live prod .env; exactly 1 ACTIVE sentinel row + the index present) while live prod holds 4 conflicting per-tree rows and no index (decisions.md §0.2 E6/E7/E8) and the lane is stage-only => unsatisfiable inside the lane.
- B11 (w-ergonomics) — `phase5-plan.md:192` T5.3's last row dismisses "protected targets" on a FALSE premise ("no protected-target concept", two-file grep): the daemon HAS the concept in `daemon/tools/instance_ops.py` (`_protection_reasons`/`_is_protected_target` :377-411, `PROTECT_MARKER_KEY` :194, `GATE_TOKEN_CONFIRMATION_REQUIRED` :211).

Merged note: anchor drift `routers/rooms.py:514-517` => the owner-scope fallback is `:522-524` (w-design N1 == w-ergonomics N1).

Verdict: **REJECTED** — 11 blocking. No downgrade applied (every finding is a concrete, referenced defect with a stated required change); no new blocking issue introduced by the approver.

Substantive state (verified, no redesign required): the DESIGN was verified sound by all four workers — requirement coverage complete (every clause/constraint has an owning decision AND phase), no architect finding dropped, all 192 id references resolve, every quoted body string present verbatim, the security proofs are real behavioural proofs, cross-tree delivery claims accurate, retention confirmed and correctly bounded, root-identity claim holds, staged-vs-promoted boundary explicit, core mechanism (phases 1-3) APPROVED by w-core with all anchors verified at base.

Iteration cap: 1 of 3 used. Iteration 002 open.

### Non-blocking notes (carried verbatim — iteration 001)

w-design:
- N1 anchor drift `routers/rooms.py:514-517` => owner-scope fallback is `:522-524` (plan already carries the correct `:524` at plan-overview.md:514, decisions.md:440, phase5-plan.md:135). MERGED with w-ergonomics N1.
- N2 anchor drift `models.py:180-181` => read limits are at `:186-187` (`ROOM_READ_DEFAULT_LIMIT=50`, `ROOM_READ_MAX_LIMIT=200`); values correct, anchor off by 6.
- N3 stale wording `decisions.md:522` §5 row I still says "conditional" purge-immunity; §2.12 / D17 / AMD-XR-44 superseded it with STRUCTURAL.
- N4 `repository.py:884-887` => the active-member test is `:888-890`.
- N5 anchor ledger gives `_raise_typed_integrity` at `repository.py:600`; the def is `:599`.
- N6 the release cut has NO owning task (plan-overview.md:544 defers to "the release phase of whichever lane cuts it"); the lane owner must be told the cut ceremony is not in this plan set's five phases.
- N7 `manager.py:1156-1161` lands inside the memoir-lane explanatory comment; the fail-soft call is `:1164`.
- N8 §14 "second, independent check" is read-only path-existence and would PASS as written (three CREATED paths confirmed absent from base).
- N9 disclosed residual: the operator lane (an `instances:read` caller can read the global room's row/roster/messages) — D7/Q-XR-12 refuse to filter it because "no new auth surface" bars a new predicate; tension explicit, not absorbed.

w-core:
- 1 multi-phase file edits (joined_room_context.py, repository.py, models.py, service.py, tools/room.py) require strict phase ordering; regions are disjoint but not mechanically enforced.
- 2 guarded-creation SQLite savepoint caveat (pysqlite autocommit, R-W3) acknowledged but remains an implementation risk; P-17's "connection stays usable" assertion is the right guard.
- 3 `tests/unit/repositories/test_room_system_room_index_guard.py` and `test_room_system_room_global.py` are TO-BE-CREATED (absence expected, not a defect).

w-ergonomics:
- N1 anchor drift `routers/rooms.py:514-517` => `:522-524`. MERGED with w-design N1.
- N2 `joined_room_context.py:308-319` is the foreign-owned skip; the generic exception skip is `:370`/`:476`.
- N3 brittle window — G4.8's `grep -A 8` expects 2 but the two literals land at offsets +7/+8 of the def; align with G1.9's `-A 20` or assert by AST.
- N4 count mismatch — AC5.5 says "ten" delivery-verification claims; T5.3's table has NINE rows.
- N5 placement wording (same defect as B7(b)).
- N6 phase4-plan.md:28 says `agents/ari/rule.md` `:270-271`; the AFTER text reflows to three lines.
- N7 S7 sentinel sentence placement unspecified; if it contains "for the whole fleet" it breaks G5.9's exact-count expectation (tools_note expects exactly 2).
- N8 traceability — Phase 5's title promises "supersessions" but the body carries none; the table lives in decisions.md §3 (complete). Add a one-line cross-reference in Phase 5 §1.
- N9 release-notes producer unspecified (G5.11 takes an operator-supplied `$RELEASE_NOTES`); bump/tag/push/stage mechanics are outside the plan set.
- N10 spelling sensitivity — G4.1/G4.7 grep the literal `member_name='owner'`; a double-quoted spelling would pass. Use `member_name\s*=\s*['"]owner['"]`.
- N11 proof-6 covers `_room_readable` + the `elif` text; the "two callers can only narrow" half is asserted in Phase 2 — cross-reference it.

w-ledger:
- N1 XR-C-74 (corrected G1.3 gate) placed between §3 and §4 (:1694) instead of in §2. Cosmetic; index still references it.
- N2 §8 quoted strings (XR-C-75…XR-C-98) are mid-line fragments, not complete verbatim statements; they bind as substrings but violate the §0 "exact string" convention (e.g. XR-C-77 ends "The footp").
- N3 XR-C-03's command has no stated expected count.
- N4 XR-C-05 gates prose says "commented/inert DOWN" while the command expects an uncommented line; resolvable because the file is `-- MANUAL: TRUE` (runner skips it).
- N5 §9.1 header says "18 amendments appended" while the table has 22 rows (4 reference pre-existing AMD-XR-29/33 as context; 2 share AMD-XR-63/47).
- N6 XR-C-22 anchor lines (433, 465) point at the `room_id` field, not the class definitions (430, 462).
- N7 §9 gate-re-execution tallies (126 PASS / 30 FAIL) were computed against a substituted tree the worker could not reproduce; structure and classification coherent, counts not independently re-verifiable.


## Iteration 002 — REJECTED (2026-12-04)

| Worker | Slice | Lines | Verdict | Blocking |
|---|---|---|---|---|
| w-design | plan-overview.md + decisions.md + technical-analysis.md + architecture-recommendation.md | 2314 | REJECTED | 7 |
| w-core | phase1-plan.md + phase2-plan.md + phase3-plan.md | 3055 | REJECTED | 5 |
| w-ergonomics | phase4-plan.md + phase5-plan.md | 1405 | REJECTED | 3 |
| w-ledger | component-checklist.md | 2634 | REJECTED | 6 |

**21 raw blocking -> 20 distinct.** One merge: w-core B5 and w-ergonomics B-D are the SAME cross-phase test-ownership defect, found independently from the Phase-3 side and the Phase-5 side. Kept the most specific variant; both directions corroborate.

**CLASSIFICATION: 20 of 20 are TEXT/EVIDENCE defects. ZERO DESIGN defects.** All four workers independently re-verified the design sound: requirement coverage complete (every clause + constraint has an owning decision AND phase), no architect finding dropped (A/U/I/S/P all dispositioned), no blocking open question, core mechanism (phases 1-3) sound, security leg enumerated and proven, stage-only boundary explicit, retention confirmed. No redesign is required. The defects are entirely in the GATE/EVIDENCE layer — checks that are vacuous, unsatisfiable, self-contradicting, or anchored to the wrong line.

### Blocking issues (20)

**A. The plan set's OWN program-wide integrity gate G0.1 still cannot fail (3) — w-design**

- **B-1** `plan-overview.md:426-429` — check-1 defining-id uniqueness is VACUOUS for the `T<phase>.<n>` namespace: 47 task ids are defined as HEADINGS, but the harvest reads only table rows, so it collects **0 of 47** and cannot detect a duplicate task id (the invariant it exists to prove). *Required:* add the `^#+ (T[1-5]\.[0-9]+[a-z]?)` heading form to the harvest; restate expected counts.
- **B-2** `plan-overview.md:433` — KEYED-CITATION check uses the NON-bold pattern `^\| *D-XR-[0-9]+ *\|` and matches **0 rows in all six files** (measured). Same defect class as iteration-001 B1-iii, moved one line down. *Required:* bold-tolerate the pattern AND extend the exemption to the `plan-overview.md` §3 navigation mirror, with a positive control so the check can never silently die.
- **B-3** `plan-overview.md:431` — the definition-file set check's stated expectation ("expect: decisions.md only") is VIOLATED by its own output: the bold-tolerant form also matches 19 mirror rows in `plan-overview.md` §3. The two adjacent commands (:431, :433) are mutually inconsistent. *Required:* state the expectation truthfully ("decisions.md only, PLUS the plan-overview.md §3 navigation mirror") and make the KEYED-CITATION rule cover the mirror.

**B. Stale / duplicated text in plan-overview.md (4) — w-design**

- **B-4** `plan-overview.md:561` and `:562` — Q-XR-14 is listed TWICE (15 bullets for 14 questions); `:562` is a malformed fused bullet carrying the decision-record table cells inline (`pipes=3`, `len=1202`). §10's fusion check misses it because it only scans lines starting with `|`. *Required:* delete `:562`, or convert it to a proper 5-cell table row.
- **B-5** `plan-overview.md:226` — states Phase-3 acceptance criteria as **AC3.1-AC3.19**; actual is **AC3.1-AC3.23**. AC3.20 (W1) / AC3.21 (W5) / AC3.22 (W10) / AC3.23 (C2) exist at `phase3-plan.md:1216-1219` and are cited NOWHERE outside phase3-plan.md. *Required:* correct the range and cite the four ids in decisions.md §7 or the ledger.
- **B-6** `plan-overview.md:7` (Authority paragraph) — three stale ranges: **D1-D10** (actual D1-D18), **Q-XR-1..Q-XR-12** (actual Q-XR-14), **AMD-XR-1..AMD-XR-21** (actual AMD-XR-63). *Required:* correct all three.
- **B-7** `plan-overview.md:690-697` — records a stale §14.1 re-run output showing "phase5-plan.md -> 13 gates"; the fresh run yields **14** and the ledger's own copy (`component-checklist.md:2620`) already says 14. *Required:* replace the recorded block with current output; state the census as 56 gates (+G0.1).

**C. Phase 1 gate layer (2) — w-core**

- **B-8** `phase1-plan.md:765` (G1.10c) — the check literal `'except DBAPIError:' in seg` is NOT a substring of the plan's own helper text `except DBAPIError as exc:` (`:364`, `:432`), so the conjunct is permanently **False**. The plan set's own ledger recorded `RETURNS, NEVER RAISES: False` (`component-checklist.md:2299`) and still marked the gate PASS (`:2232`). *Required:* use `'except DBAPIError as exc:'` (already present one line below at `:766`); re-run and confirm all five prints are True.
- **B-9** `phase1-plan.md:733-744` (G1.9) — the gate asserts helper CALL SITES in `membership.py` / `tools/room.py` / `room_delivery.py`, none of which are in Phase 1's footprint (Phase 2's T2.1/T2.11 and Phase 3's T3.8a create them). Measured on a faithful Phase-1 tree: every per-file count False, `TOTAL HELPER CALL SITES >= 5: False`. *Required:* split G1.9 — keep only what Phase 1 produces in Phase 1; move the call-count conjuncts to G2.4/G2.12 and G3.10, or declare G1.9 program-final.

**D. Phase 2 gate layer (1) — w-core**

- **B-10** `phase2-plan.md:907` (G2.8) — `git diff 0f63e145d -- daemon/manager.py | grep -c '^[-+]'  # expect 0 in this phase (manager.py is Phase 1's file)`. Phase 1 MODIFIES `manager.py` and Phase 2 strictly follows Phase 1, so the diff against base can never be 0: measured **86** on a correct tree. The command's own comment names the contradiction. *Required:* drop the `manager.py` conjunct (it is not a Phase-2 file), or re-base it to the Phase-1 commit.

**E. Phase 3 <-> Phase 5 test-ownership inversion (2) — w-core, corroborated by w-ergonomics**

- **B-11** `phase3-plan.md:986` and `:1133` (G3.6, G3.11) — both gates run `pytest tests/unit/repositories/test_room_system_room_global.py`, a file Phase 5 CREATEs (`phase5-plan.md:27`) and describes as holding "the ten named proofs + the cross-tree wake test + the reconcile disclosure assertions". At the Phase-3 boundary the path does not exist (pytest exits 4), so neither gate can pass where it is enforced. *Required:* (a) add the file to Phase 3's footprint as CREATE and downgrade Phase 5's row to MODIFY, (b) re-point G3.6/G3.11 at a Phase-3-owned test file, or (c) declare G3.6/G3.11 as Phase-5 gates in Phase 3's §7.
- **B-12** `phase3-plan.md:688-693` / `phase5-plan.md:666-675` (G5.2) — MERGED finding (w-core B5 + w-ergonomics B-D, found from opposite ends). Phase 3 owns exactly FOUR `test_tagged_terminal_notice_at_*` proofs sharing G5.2's grep prefix, and the COUNT 4 is now correct on both sides (iteration-001 B9 fixed). But Phase 3's §2 footprint declares NO test file at all and its grep target is an ellipsis, while G5.2 collects from `tests/unit/services/test_room_delivery.py` specifically. On the most likely implementation G5.2's second command returns **0** and fails. *Required:* name `tests/unit/services/test_room_delivery.py` as the home of the four proofs in Phase 3's §2 footprint and T3.6-7/AC3.23 (and mark Phase 5's row ADD-only), OR widen G5.2's collect to the union of both files. The count must remain 4.

**F. Phase 4 gate layer (2) — w-ergonomics**

- **B-13** `phase4-plan.md:378-391` (G4.3) — the gate is VACUOUS: `seg = src.split(f"async def {fn}(",1)[1]` takes EVERYTHING after the verb, so `seg.index(...)` can match a LATER verb's resolver/service use. Measured against deliberately broken trees: it prints `True/True/True` when the resolver is placed BEFORE `room_service` is bound (the plan's own stated NameError case), when the resolver is REMOVED, and when it is placed AFTER the first service touch. §7's pass condition ("prints True for all three verbs") therefore passes on a broken tree. *Required (verified working fix supplied by the worker):* bound the window to the verb's own body (regex for the next same-indent def/decorator) and compare against the FIRST `room_service.` touch in that body; update AC4.5 (`:466`) and the G4.3 row (`:483`) to name the new predicate.
- **B-14** `phase4-plan.md:235` — the insertion-point anchor is WRONG and the plan explicitly rejects the correct one: it states the bind site is `room.py:577` with the guard at `:578` and says "NOT `:661` (the brief's `:661` is a SECOND verb's bind site, `:661`/`:662`)". Independently measured at BASE: `:577/:578` is **room_create's** bind site (def `:540`); **room_post's** is `:661/:662` (def `:649`); room_read's is `:950/:951` (def `:938`); room_set_working_tags' is `:1090/:1091` (def `:1076`). *Required:* replace `:235` with the three per-verb bind sites and delete the false "NOT `:661`" clause. The RULE (after the `room_service is None` guard, before the first `room_service.` touch, in each verb body) is correct and must be kept.

**G. component-checklist ledger (6) — w-ledger**

- **B-15** `component-checklist.md:1828` — §5's second byte-identity proof assigns `pat2 = r'def _room_readable\(.*?(?=` on a single-quoted raw string spanning a LITERAL newline => `SyntaxError: unterminated string literal`. Python compiles the module first, so NEITHER proof in §5 executes and the file's expected `REFUSAL MESSAGE BYTE-IDENTICAL: True` is never reached. With the newline escaped, both proofs hold (measured True/True). This is iteration-001 B5's CLASS, still open: the anchor was repaired, the script still never runs. This proof is the sole mechanical backing for "no other room's predicate moved". *Required:* escape the newline (e.g. `(?=\ndef |\nclass )`) or use a triple-quoted raw string; re-run and paste the real output.
- **B-16** `component-checklist.md:35` and `:162` (XR-C-03) — the row states `grep -F '    text,' daemon/repositories/room/models.py` -> **0** (exit 0), but the row's OWN quoted block contains `    text,` (`:173`), and XR-C-06 (`:205`/`:213`) requires `sqlite_where=text(...)` in that same file, while `phase1-plan.md:125-134` has T1.2 add the `text` import (R-XR-20: missing import => ImportError). The count after implementation is **1**, not 0, so the gate FAILS a correct implementation. The "(exit 0)" annotation is also wrong for a zero-count `grep -F` (it exits 1). *Required:* expected count 1; drop the exit-code claim from the zero-count conjunct; keep it on the `python3 -c "import ..."` conjunct; re-word the Gates text ("`text` is absent from the base import block" -> present after T1.2).
- **B-17** `component-checklist.md:1688-1696` and index `:104` (XR-C-72) — the row contradicts itself and the body: index says "SEVENTEEN", the §2 heading says "thirteen", the Gates bullet says "authoritative ... thirteen lines", the anchor carries the pre-widening 13-line list, and the quoted block is truncated mid-row (9 of 17 lines). The row that calls itself authoritative omits 4 of the 17 lines G5.9b actually checks (`:4`, `:83`, `:171`, `:210`). `XR-C-83` carries the correct 17-line list, so the ledger contradicts itself row-to-row. *Required:* re-copy heading/Gates/Anchor to the body's authoritative 17-line list (`:4,:11,:37,:52,:64,:78,:80,:81,:83,:169,:171,:172,:205,:210,:214,:229,:231`) and re-quote the whole §2.3 row, OR retire XR-C-72 as superseded by XR-C-83. Index and body must agree character-for-character. (Plan-body-ledger-agreement hazard.)
- **B-18** `component-checklist.md:2185` — §9's totals line says the 156 commands are "attributed to **55** ids" (the stale revision-4 number); §8.2's coverage line (`:2227`) says **56/56**. *Required:* change 55 -> 56. (One token.)
- **B-19** `component-checklist.md:2509-2511` — §8.5.1's recorded output is not reproducible: the recorded block shows only `SWEEP COMPLETE`, but running the ledger's own script emits `CONFLICT ('G5.7', 'instance_id') ['200', '404']` first. The worker identifies the conflict as a FALSE POSITIVE of the sweep's crude keying (`:1766` is P-12's two request shapes, not two expectations for one command) — but the recorded output is false as written. *Required:* paste the actual output and add the adjudication, or tighten the sweep's keying.
- **B-20** `component-checklist.md:1776-1787` (§4.3) — §4.3's title promises "Phase 5's G5.8a **and G5.8b**" but the contract table under it carries only the five G5.8a names (D4-a/b/c, D7-a/b). G5.8b's six named proofs (`test_foreign_tree_root_refused_on_foreign_proposal`, `test_non_ari_tree_root_refused_not_a_member`, and the four C1 fail-closed edge cases) have NO row in §4, which is titled "The named proofs (the contract)". *Required:* add the six G5.8b rows (name + assertion), or retitle §4.3 to "G5.8a" and add a §4.4 for G5.8b.

### Iteration-001 dispositions — independently re-verified (not ratified)

| Prior | Claimed | Result this iteration |
|---|---|---|
| B1 — G0.1 self-integrity gate fails | fixed | **NOT FIXED**: the fusion check and the D-XR definition regex were repaired, but 3 sub-checks remain vacuous / self-contradicting -> new B-1, B-2, B-3 |
| B2 — D1-D13 vs D1-D18; D14-D18 absent from mirror; census stale; Q-XR-14 missing; duplicate phase-5 headings | fixed | **FIXED** (re-verified: D1-D18, §3.1 mirror 18 rows, census 44/18/63/98/14, §7 R-XR-1..44, Q-XR-14 present, no duplicate headings). New stale text elsewhere -> B-4..B-7 |
| B3 — §1 index lists 74 of 98 | fixed | **FIXED** (index 98 / body 98 / sets equal, no dupes) |
| B4 — §9.1 duplicated at :2508/:2570 | fixed | **FIXED** (exactly one `## 9.1 Revision 5`; only a deliberate code cross-quote duplicates) |
| B5 — §5 byte-identity proof unrunnable against BASE | fixed | **NOT FIXED** — the defect moved from the anchor to a SyntaxError; the proof still never executes -> B-15 |
| B6 — G4.2/G4.4 VACUOUS for RoomReadInput | fixed | **FIXED** (field-level predicate; prints False at BASE for all three classes; discriminates) |
| B7 — resolver unrunnable (import / unbound / no behavioural gate) | fixed | **PARTIALLY FIXED**: (a) resolved via a function-local import; (c) a named behavioural test exists (`tests/unit/tools/test_room_default_system_room.py`, G4.6, 8 obligations); (b) the RULE was fixed but the gate policing it is still vacuous and the new anchor is wrong -> B-13, B-14 |
| B8 — G5.8 self-contradictory (5 vs 11 names) | fixed | **FIXED** (G5.8a 5 names, G5.8b 6 names, disjoint, union 11, 32 unique collect names, no double-count) |
| B9 — G5.2 "expect 1" unsatisfiable | fixed | **PARTIALLY FIXED** — count is now 4 and the four names exist; the HOST FILE is still unassigned -> B-12 |
| B10 — G5.6 requires the PROMOTE end-state in a stage-only lane | fixed | **FIXED at the gate level** (`phase5-plan.md:699-702`, `:718`, `:951`); residual AC5.8 (note) |
| B11 — T5.3 dismisses "protected targets" on a false premise | fixed | **FIXED** (`phase5-plan.md:193` states the true answer: PROTECT_MARKER_KEY `:194`, GATE_TOKEN_CONFIRMATION_REQUIRED `:211`, _protection_reasons `:357`, _is_protected_target `:397`; `grep -c protect` = 106; room-surface grep = 0) |

### Non-blocking notes (carried)

w-design: N-1 the `R<phase>.<n>` namespace is declared but empty (both regex branches inert); N-2 §10 check 4 is a manual review aid dominated by section numbers (labelled as such); N-3 §14.1 says the script is in §9.1 but it is at §8.1; N-4 §10's fusion check only scans lines beginning with `|` (B-4 escapes it); N-5 decisions.md:529's prose enumeration skips Q-XR-7; N-6 technical-analysis.md still carries the pre-D2/D4/D5 footprint (disclosed superseded) — a reader following it alone would build the bricking variant; N-7 technical-analysis.md §11 item 2 still carries the withdrawn U-5 statement; N-8 anchor spot-checks all resolved correctly, no drift in this slice.

w-core: N-1 phase3-plan.md:678 heading says "the four proofs" over a seven-item list; N-2 AC3.2 says "four extensions of AC3.13" but AC3.13 lists six; N-3 phase2-plan.md:913-914 repeats the same grep twice; N-4 phase1-plan.md:618/669 second conjunct satisfied by 13 pre-existing base statements; N-5 phase1-plan.md:701 `grep -A 20` window is offset-fragile; N-6 anchor-label drift at 8 sites (the quoted TEXT matches the base file in every case — drift is in the line label, not the claim); N-7 phase2-plan.md:28 footprint row omits the room_payload system_kind addition (the declared-path count is unaffected); N-8 Phase 1's A-7 invariant is asserted only at Phase 1's boundary although Phase 4 later edits the same test file's fixtures — worth a Phase-4 re-check; N-9 `python` is not on PATH (only `python3`); N-10 phase1-plan.md:769-771 G1.10(d) has no executable check and the required sentence's casing differs between the gate text and AC1.14; N-11 phase5-plan.md:669 G5.2 prints lines rather than counting them (want `grep -cE`); N-12 the ledger's substituted-tree outputs should be read as GATE VERDICTS, not neutral logs.

w-ergonomics: N-A phase4-plan.md:394-397 makes a false claim about the ledger's XR-C-27 `-F` form (the authoritative command is right; the explanation is wrong); N-B phase5-plan.md:927 AC5.8 still demands the live end-state (scope it to post-promote / front door); N-C phase4-plan.md:338 lists `:329` as a fixture builder but it is a comment (correct the list to `:151` and `:400`); N-D phase5-plan.md:895 G5.11's `src.count('system_kind') == 1` is brittle (count AST `If` nodes instead); N-E G5.2's second command uses `grep -E` with a prose "expect 4"; N-F phase5 §7 row order puts G5.11 before G5.10 (cosmetic); N-G component-checklist.md:2416 still records G5.2 with the stale needle `test_tagged_terminal_notice_targets_the_membe` (ledger-side re-sync); N-H G5.6's SQL carries the literal placeholder `tree_root_id='<sentinel>'`; N-I phase5 §4's G5.6 block is front-door-owned but sits inside the lane's verification section — mark it clearly.

w-ledger: N-1 23 of 98 quoted blocks are mid-line fragments (worst: XR-C-72 `pre='e' post=','`, XR-C-73 `pre='T' post='9'`) against the file's own "quoted VERBATIM" convention; N-2 ledger revision labels are inconsistent (2/3/4/5/6a/7b, no Revision 1); N-3 §9.1's header says "22 amendments appended (4 reference pre-existing ...)" but only 2 do and the new-amendment count is 18; N-4 §8.2's G5.11 OBSERVED cell still carries the pre-split "1/4 commands pass"; N-5 §5 invokes `python` and the worktree has no `.venv`; N-6 XR-C-74 remains between §3 and §4 (self-disclosed); N-7 8 anchors point at TO-BE-CREATED files (absence expected, not a defect); N-8 plan-overview.md:514 still carries the PRE-WIDENING 13-line guideline list while phase5-plan.md:32 and §5b carry 17 — the BODY half of B-17; fixing only the ledger would leave the two halves disagreeing.

### Verdict

**REJECTED — 20 distinct blocking, ALL TEXT/EVIDENCE, ZERO DESIGN.** No downgrade applied (every finding is a concrete, referenced defect with a stated required change and a runnable reproduction); no new blocking issue introduced by the approver. The DESIGN is re-verified sound by all four workers and requires no redesign — the implementation may proceed once the 20 gate/evidence defects are corrected. Re-review should be a short delta over the same four slices.

Iteration cap: 2 of 3 used. Iteration 003 open.

## Iteration 003 — REJECTED → ESCALATED (2026-12-04) — FINAL

| Worker (instance) | Slice | Verdict | Blocking |
|---|---|---|---|
| w-design (`65b69fdb`) | plan-overview + decisions + technical-analysis + architecture-recommendation | REJECTED | 1 |
| w-core (`57be7ca7`) | phase1 + phase2 + phase3 (+ anchored source) | REJECTED | 2 |
| w-ergonomics (`1d817058`) | phase4 + phase5 (+ anchored source) | REJECTED | 2 (one merged) |
| w-ledger (`00aa950c`) | component-checklist + §14 census + cross-checks | REJECTED | 1 (= w-design's, + 2 derivative symptoms) |

**5 raw blocking → 4 distinct.** Merges: (i) w-design B1 == w-ergonomics B1 == w-ledger B1 — the SAME declared-footprint omission, found independently from three slices; w-ledger's two derivative symptoms (stale §8.2/§8.3 G4.6 command record; recorded `UNION MINUS DECLARED: []` not reproducible) fold into it. Two independent union derivations agree (29 non-README union vs 28 declared; ledger counts 30 footprint paths incl. the disclosed README exclusion).

**CLASSIFICATION: 4 of 4 distinct blockers are TEXT/EVIDENCE (declared-set / recorded-evidence / test-ownership). ZERO DESIGN-core defects.** All four workers independently re-verified the design core sound: carve-out exactly sentinel-scoped and Ari-gated; `_room_readable` byte-identical; SYSTEM ownership voids the ancestry conjunct; global materialization scope-keyed/guarded/race-safe; retire→ensure→carry under one lock; exactly five hook sites; four cross-tree notice sites re-pointed; root identity / default room / retention correct; constraints honoured; release deliverable correctly OUTSIDE the five phases and NOT promoted. No redesign required.

### Blocking issues (4 distinct)

- **B-1 (w-design B1 + w-ergonomics B1 + w-ledger B1; corroborated 3×)** — `tests/unit/tools/test_room_default_system_room.py` is declared CREATE in `phase4-plan.md:32` (B7c) and run by Phase 4's own G4.6 (`phase4-plan.md:491`), but is ABSENT from all three copies of the containment declared set: `phase5-plan.md:451-480` (§3.5 `declared_paths.txt`, 28 entries), `plan-overview.md` §2.3 (`:72-76`, `:108-146`, `:147-152`; CREATED 3 / total 28 / test files 12), and `component-checklist.md` XR-C-30 (`:591+` extracted quote block). Consequences: (a) on a CORRECT implementation `git diff --name-status 0f63e145d` shows the file as `A` → G5.5's `comm -23` prints it as an undeclared LEAK and AC5.7 fails; G5.5 and G4.6 are mutually unsatisfiable; (b) the recorded §14.2 verification `UNION MINUS DECLARED: [] / DECLARED MINUS UNION: []` is FALSE against the current files and does not reproduce (independent re-run yields `UNION MINUS DECLARED = [tests/unit/tools/test_room_default_system_room.py]`); (c) §8.2/§8.3's recorded G4.6 command is the stale 2-file pytest while the body's G4.6 is 3-file.
  *Required:* add the path to all four places (phase5 §3.5 list; plan-overview §2.3 tables + verbatim block; ledger XR-C-30 quote block) keeping them byte-identical; update counts (CREATED 3→4, paths 28→29, test files 12→13); re-run/re-record §9.1/§14.2; update §8.2/§8.3 G4.6 rows to the 3-file command (re-executed or explicitly annotated operator/unexecuted).
- **B-2 (w-core B1)** — `phase1-plan.md:294` T1.11 row 2 (drives AC1.12, G1.8) prescribes creating the marker `closed` for `test_foreign_owned_marker_skip` (`tests/unit/tools/test_instance_auto_join.py:280-303`). The test creates exactly ONE ACTIVE `ari_room` row (partial unique index never fires → no re-pin needed), and both `get_system_room` and `find_system_room_any_owner` filter `state == 'active'` (`repository.py:704-735`), so a closed marker is invisible to both, PATH-1 materializes a NEW room, and the asserted string `auto-join: skipped (foreign-owned-system-room)` is never produced. AC1.12's "exactly the seven listed sites" makes G1.8 RED on a correct Phase-1 tree.
  *Required:* drop the `:294` row from T1.11 and AC1.12 (six sites); note `:280` stays green at the Phase-1 boundary and is superseded at Phase 2 (see B-3). Also (w-core N5) the "seven" premise over-counts: `:259`/`:385` are vacuous no-ops; genuinely affected sites are `:319/:321` and `test_room_repository.py:1238/:1244`.
- **B-3 (w-core B2)** — three tests are forced red by the plan's own Phase-2/3 behaviour yet listed "green unmodified", and no phase owns the supersession `technical-analysis.md:558` itself prescribes: (a) `test_reclaim_terminal_member` `:243` — Phase-3 reconcile retires the seeded legacy room and carries the live Aris, but retire touches only `chatrooms.state/closed_at/updated_at` and skipped members are never LEFT, so `repo.get_member(rid,"dead-1")` still returns an ACTIVE row → assertion fails, contradicting Phase 3 §5 / Phase 5 AC5.10; (b) `test_foreign_owned_marker_skip` `:280` — Phase 2 T2.9 deletes the probe/flag/skip reason (AC2.6), so the asserted string is unproducible; Phase 4's T4.7 supersession list omits it; (c) `test_duplicate_markers_newest_wins` `:306` — asserts `len(active)==2`, broken by Phase 1's own re-pin (close r2), and on the final tree the join goes to the global room, so newest-wins fails regardless; `technical-analysis.md:558` says ":306 → adapt to the kind-based lookup" but no phase carries it.
  Consequence: G1.8, G4.9's first conjunct, and AC5.10 cannot be satisfied by the plan's own test-edit inventory.
  *Required:* assign ownership explicitly — extend Phase 4's T4.7 (or Phase 2's footprint) with the named supersessions; re-scope `:243` to the global room / Phase-3 reconcile proofs; amend the three "must stay green unmodified" lists to match.
- **B-4 (w-ergonomics B2)** — `phase4-plan.md:346` (T4.7, drives AC4.10 `:554`, G4.6 `:491`) gives a verbatim re-pin `assert result == f"room join: room={rid} member_name={expected_short_id}", result` — no quotes, no naming suffix. The unchanged producer `joined_room_context.py:463` (untouched by every phase) emits `room join: room={rid} member_name='{name}' (naming: tier 1 parent-provided)`, which is what existing pins `test_instance_auto_join.py:155/:354/:403` and `phase2-plan.md:812/:831` assert. Copied as written (the plan's "EXACT code" discipline), it goes RED on a correct tree → AC4.10/G4.6 unsatisfiable.
  *Required:* rewrite the pin to the `:463` format verbatim, keeping the exactly-one-row / `role=="child"` assertions.

### Non-blocking notes (iteration 003, carried)

w-design:
- Three `decisions.md` cells still assert E1 as live truth (`:554` §6 Q-XR-7; `:156` D-XR-14; `:146` D-XR-5 rejected-alternative) and D-XR-13's row carries the pre-widening 2-line guideline list; the amendment chain (AMD-XR-22/27/39/55) resolves them and the operative gates are unaffected — re-spell to E6/E7 or mark withdrawn.
- `plan-overview.md` stale B2 attribution/ranges at `:48`, `:84`, `:221`, `:223`, `:245` (deletion is T2.12, not Phase-4/T4.1; T2.1–T2.11 → T2.1–T2.12; G4.1–G4.8 → G4.1–G4.9); no gate depends on it; contradicts the overview's own `:550`.

w-core:
- N1 T1.9 prose ("`async def initialize` at `:4649` belongs to a different class") is false — it is `InstanceManager`; conclusion correct.
- N2 phase2 §2 footprint lists the three machinery APIs as Phase-2-owned while T2.8 assigns them to Phase 1's T1.8 — mark Phase-1-owned.
- N3 T3.8b site 2: normalize `(room or {}).get("owner_instance_id") or ""` to match base's type.
- N4 `test_cap_held_after_reclaim_skip` `:506` stays green only coincidentally (cap now fires against the GLOBAL room) — keep it off "unchanged semantics" claims.

w-ergonomics:
- B2-block anchor drift (`:374-409` vs actual `:370/:375/:409`) — harmless (content greps).
- Release cut (bump/tag/push/stage) is OUTSIDE the five phases by design; NO version-bump script / stage freshness guard / tag refspec rule is anchored anywhere in the set — the ceremony lane must supply and verify those independently and must not treat plan-set gates as covering them.
- G5.5 calibration (protect=106, instance_ops unchanged-path) and G4.4 windows verified exact at base.

w-ledger:
- AC5.17 row appears after AC5.19 (`phase5-plan.md:963-966`); id unique, no orphan — reorder.
- §8.2 intro `:2303` enumerates "14" not-executed gates, omitting G4.9 (authoritative §8.4 + the table carry 15).
- Freeze fingerprint `404eb815…` (`plan-overview.md:766`, `:791`) matches neither the current `component-checklist.md` sha256 (`52c399f8…`) nor its git blob (`6c91b89d`); ledger edited 13:56Z after the 13:23Z revision-8c pass that declared the freeze; §14.4's directed XR-C-78 re-copy was not executed by that pass (staleness itself correctly disclosed).
- §10 check 1 states G5=10 / total 53 while §8/§14.2 census is 57; the harvest regex `^G<ph>\.[0-9]+$` cannot see letter-suffixed sub-gates (G5.8a/8b/9b/9c) → the uniqueness check is blind to duplicate sub-gate ids; state the exclusion in §10.

### Iteration-002 disposition re-verification (spot check, not ratified)

w-ledger independently re-derived: 98 ledger entries continuous/no gaps; §8's 160 command rows re-derive to 125 PASS + 32 FAIL + 3 OPERATOR-RUN; gate verdicts 34 PASS / 9 FAIL / 14 OPERATOR-RUN; census 10/12/12/9/14 = 57 matches the documented 57; all five recorded scripts reproduce verbatim (§8.1, §8.7, §8.5.1 sweep, §8.10.1, §8.10.2); G0.1's 1b / definition-file-set / keyed-citation (19 matched + non-zero control) / cross-file resolution / fusion check all pass; BASE-observed values reproduce against `git show 0f63e145d:`; technical-analysis tail-from-heading sha256 = `2b1e8a23…` byte-exact. Iteration-002's class A (G0.1) and most of class G (ledger scripts) are verified FIXED; the G1.10 FAIL is disclosed and re-marked. The iteration-003 blockers are NEW, introduced at revision 8c (the phase-4 B7c test-file addition; the Phase-1 T1.11 re-pin table) and not propagated across the declared set / recorded evidence / test-ownership inventory.

### Cap and escalation

Iteration cap 3 of 3 used → **ESCALATED**. `active.md` set to `Status: ESCALATED`. Leader must present this history to the user/front door. None of the 4 blockers requires redesign; all are mechanical fixes in the plan's own declared-set / test-inventory / recorded-evidence layer.
