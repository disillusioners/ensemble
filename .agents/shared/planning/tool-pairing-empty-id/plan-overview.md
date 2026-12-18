# tool-pairing-empty-id — Plan Overview — **v6 (REVISED IN PLACE)**

**Lane:** `feature/tool-pairing-empty-id` · **Worktree:** `/home/nea/ensemble-src-wt-tool-pairing-empty-id`
**Base / HEAD:** `f7149382f813725f63fcd339fa36940b70b636d9` (= `origin/latest`, "chore(release): bump version 0.32.81 -> 0.32.82")
**Base version:** `0.32.82` (`pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482`)
**Planning dir:** `.agents/shared/planning/tool-pairing-empty-id/` (this directory only — no other path is written by this lane)
**Plan date:** 2026-12-17 · **v6 revision:** 2026-12-17 (in place) · **Status:** **v6 — approver iteration-002 REJECTED fixes applied: B5 (M14/M27 SW-domain split; §5.3 per-leg verdicts) + B6 (fails-at-base now carries all three shapes; §1.1 lead-in 'The three shapes:') + anchor corrections (boot INFO :11579-11585, tool_node :977/:1204) + one-liner hygiene (AC4.4 lists M35, SC4 WIRE-converges, T6.12/T6.13 order, T6.13 cites §3.9 items 1–8). Design unchanged.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B5** — M14 now asserts (1)–(4) only (SW2 ambient); (5) remains M27's; the Mutation column reworded to the code-level gate-break; §5.3 `:340` reworded to per-leg verdicts | `test-plan.md` §2 row M14 · `test-plan.md` §2 row M27 · `test-plan.md` §5.3 | **B5** |
| 2 | **B6** — SC4 clause 3 → **'WIRE-converges'** on the next dispatch (the post-compaction pre-heal path `:11243` has no hop — U9 — so channel convergence is not claimed) | §8 SC4 | **B6** |
| 3 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD) across the 6 rows that cited it | §6 F8/F30 · §6.1 F8/F30 · Changelog v5 row 7 | anchor |
| 4 | **Anchor: tool_node mint sites** — added `:977`/`:1204` (the `tool_call_id=` lines) to the changelog-v5 row-9 citation | Changelog v5 row 9 | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a BODY line in this file (or in the file it names). A row that could not be grep-verified is absent. B1–B5 of the approver verdict are closed here or in the files named per row; the design is NOT altered.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B1** — AC1.6(iii)/M20(iii) **split by phantom position** (the old single "second report is empty" clause was unsatisfiable under cross-pass move-not-mint): (a) mid-history persisted ⇒ move-only (moved-ids entry present, `rewritten_messages` empty, `synthesized` empty, one stub, wire 1:1); (b) tail-adjacent persisted ⇒ probe CLEAN, no heal, no stub; (c) non-persisted ⇒ `rewritten_messages` non-empty, same S — consistent with §8 SC4 and §6 F12 | `phase1-plan.md` AC1.6 · `test-plan.md` M20 | **B1** |
| 2 | **B2** — the SW2 OFF story is now IDENTICAL across T3.2, D21, §3b, T3.3, §6.1 F28+F29, SC8 and T-14/T5.13: SW2 gates the **family/pairing check only**; the never-raising extraction ladder and the F29 harvest WARN stay **UNCONDITIONAL**; "today's terminal re-raise" is qualified (the re-raise is unchanged; the WARN is the one additive diagnostic) | §6.1 F28+F29 row (OFF column names the always-on ladder) · `phase3-plan.md` T3.2 · `decisions.md` D21 | **B2** |
| 3 | **B3** — the M35 stale mirrors are corrected: `test_reid_branch_tool_message_persists_via_c2_upsert` is created by **exactly one task** (`phase4-plan.md` T4.4) into **exactly one file** (`tests/integration/test_tool_pairing_reid_persistence.py`); the stale P2 mirror rows in `phase1-plan.md` §5, `phase2-plan.md` §5/T2.14, `test-plan.md` §2/§3 are fixed | `phase2-plan.md` T2.14 · `test-plan.md` §2 M35 / §3 M35 | **B3** |
| 4 | **B4** — the creating-task traceability gaps closed: **M45** added to `phase1-plan.md` T1.8 + `test-plan.md` §3; **M16b** added to `phase2-plan.md` T2.14 + §5 and `test-plan.md` §3 | `phase1-plan.md` T1.8 · `phase2-plan.md` T2.14 · `test-plan.md` §3 | **B4** |
| 5 | **B5** — the B8 pin (M29) lives in the NEW `tests/integration/test_tool_pairing_reid_persistence.py`; `phase2-plan.md` T2.16's vehicle is corrected; **NO plan row edits any of the 9 T-16 corpus files** (`tests/integration/test_tool_pairing_original_symptom.py` is corpus and stays byte-identical) | `phase2-plan.md` T2.16 + the "Does NOT touch" line | **B5** |
| 6 | **Attribute names (W2 note 3)** — the report-dataclass fields are NAMED alongside `dropped_stray_ids`: **`reid_branch_tool_messages: list[ToolMessage]`** (the (i)-branch re-id'd/moved real TMs — D44's sibling field) and **`moved_ids: list[str]`** (a move-only heal's moved answer ids — the F12/M16b predicate term `not moved_ids`) | §6 F1 row | W2 note 3 |
| 7 | **Insertion-point template + boot-INFO single owner (W2 note 1 + N11)** — the `daemon/config.py` getter ranges `:9525-9540`/`:9541-9560` are **INSERTION-POINT templates** (the symptom-repair getters at HEAD — insert, never overwrite); the shared boot INFO line `:11579-11585` is **owned by F8 (P1)** and names BOTH switches — F30 asserts it and does not edit it | §6 F8/F30 rows · §6.1 F8/F30 rows | W2 note 1, N11 |
| 8 | **`should_continue` anchor corrected (W2 note 2)** — the load-bearing read is **`graph.py:5033`** (`if getattr(last_message, 'tool_calls', None):`); `:5027` is a docstring line | §3 (the "why" paragraph) | W2 note 2 |
| 9 | **ToolMessage mint anchors corrected (W1 note 2)** — `langgraph/prebuilt/tool_node.py:268` is a DOCSTRING line; the real mint sites are **`:974-979` and `:1201-1206`** | Changelog v4 row 7 · `phase1-plan.md` T1.4a | W1 note 2 |
| 10 | **Arm (a) filter mechanism (W2 note 4)** — the message-id filter derives the surviving-AIMessage message-id set from the arm-(a) region `graph.py:11741-11752` (`_repair_channel` / `_channel_ai_tc_ids` / `_kept_pairing`) | §6 F13a row · `phase2-plan.md` T2.10/D14 | W2 note 4 |
| 11 | **T2.15 case (c) re-id site (W2 note 7)** — the post-compaction convergence relies on the I4 re-heal at `:11290` → the `:11293-11301` arm (has the hop), NOT the log-only pre-heal `:11243-11256` | `phase2-plan.md` T2.15 | W2 note 7 |
| 12 | **T-16 corpus coupling note (W1 note 4)** — `test_compaction.py:5523` imports `validate_and_heal_messages` (oracle `:5504-5507`); fine for the differential, recorded in the T-16 spec | `gate-and-release.md` T-16 · `phase5-plan.md` T5.14 · `test-plan.md` §4.9 | W1 note 4 |
| 13 | **Canary retry bound (W1 note 3)** — INCONCLUSIVE retried **max 3**; after 3 ⇒ STOP, reported to the leader as **BLOCKED** (neither REFUSED nor ACCEPTED) | `phase0-plan.md` T0.0/AC0.0 · `test-plan.md` §4.7 · `gate-and-release.md` §4.7 | W1 note 3 |
| 14 | **AC0.2 expected set (W1 note 7)** — `git status --short` tolerates the planning dir AND the approver-lane artifacts (the exact expected set stated) | `phase0-plan.md` AC0.2 · T0.2 | W1 note 7 |
| 15 | **Count + ledger repairs (W3 notes N2/N3/N4/N9)** — "43 live rows" → **49**; the §2.1 truncated fragment removed (L1b + M45 mappings folded in); M41–M44 rows added to `phase1-plan.md` §5; the T-10 re-run lists made identical | `test-plan.md` status/§2.1/execution-home · `phase4-plan.md` status/T4.6 · `phase1-plan.md` §5 | W3 notes |
| 16 | **D16 parenthetical aligned to the v4 ladder (W3 note N8)** + D40–D42 reordered into numeric position | `decisions.md` D16 · §1 order | W3 note N8 |
| 17 | **semantics-decision :95 v2 paragraph marked SUPERSEDED (W1 note 10)** + the (x)-MOVE placement sentence + the AC1.4 (i)-branch same-object pin | `semantics-decision.md` (the Candidate-(c) replay paragraph) · `phase1-plan.md` T1.4/AC1.4 | W1 notes 1/9/10 |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a BODY line in this file. A row that could not be grep-verified is absent. B7 and F1–F19 are NOT regressed.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **BLK-1** — the stray-TM rule (x)/(y) is made REACHABLE: the probe gains leg **L1b "stray falsy TM"** (any `ToolMessage` with a falsy `tool_call_id`), because the pre-step only runs when the probe flags (`graph.py:689-690`) and the ToolMessage branch (`tool_pairing_history.py:846-848`) SKIPS a falsy TM ⇒ without L1b, Case D (`[AI(M, call_abc) + TM(call_abc), TM("")]`) is probe-CLEAN and the stray ships every dispatch. **SC3 is NOT narrowed.** | §6 F6 row · `phase1-plan.md` T1.5b/AC1.8b · `test-plan.md` M41/M42 | BLK-1 |
| 2 | **BLK-1b** — M41 (revert (x)), M42 (revert (y)), M43 (drop the D3 marker WRITE), M44 (pre-salt id) + their sweep entries | `test-plan.md` §2 · §2.1 · `gate-and-release.md` T-15 · `phase5-plan.md` T5.10 | BLK-1b |
| 3 | **BLK-2** — T-16 is redefined over an **import-tolerant PRE-EXISTING corpus** with a **non-vacuity guard** (collected counts EQUAL and > 0) and a **byte-identical precondition**; the lane's additions for F15/F21 move to NEW files (option i) | `gate-and-release.md` T-16 · `phase5-plan.md` T5.14/AC5.14 · `test-plan.md` §4.9 · §6 F15/F21 | BLK-2 |
| 4 | **W1** — the (y) drop is recorded in the NEW payload-only **`dropped_stray_ids`** field; `removed_message_ids` is untouched (it threads PERSISTED `RemoveMessage` sentinels and would trip the B8 absent-id `ValueError`) | §6 F1 row · `phase1-plan.md` T1.4 · `semantics-decision.md` persistence contract · `decisions.md` | W1 |
| 5 | **W2** — F8/F30 now own **disjoint** `daemon/config.py` insertion points (SW1 `:9525-9540`, SW2 `:9541-9560`); the boot INFO line `:11579-11585` is shared and NAMES both switches | §6 F8/F30 rows · §6.1 F8/F30 rows | W2 |
| 6 | **W3** — the (i)-hop decision is **D44** (D43 stays the classifier's extraction ladder, `phase3-plan.md:47`) | `decisions.md` §1 · `phase1-plan.md` §2 | W3 |
| 7 | **S1** — a carried TM with `.id is None` gets a **uuid4** (the tools node mints TMs with no id — real mint sites `langgraph/prebuilt/tool_node.py:974-979`/`:1201-1206` — `:977`/`:1204` are the `tool_call_id=` lines inside those blocks; `:268` is a docstring line ⇒ `add_messages` APPENDS ⇒ 1 declared / 2 answered) | `phase1-plan.md` T1.4a · `test-plan.md` M45 | S1 |
| 8 | **S2** — T1.4a's anchor is the per-id loop **`:548`** (comprehension `:542-545`, `if missing:` `:546`) | `phase1-plan.md` T1.4a | S2 |
| 9 | **S3** — §6.1 rows F9–F13 name the sibling (i)-branch TM field | §6.1 F9/F10/F11 · F13a/F13b/F13c | S3 |
| 10 | **S4** — M16 states the FULL predicate condition and M16b mutates each new term separately | `test-plan.md` M16 / M16b | S4 |
| 11 | **Residues (a)/(b)/(c)** from the v4 audit: (a) §6 rows F15/F21 now name the NEW files (`test_reid_empty_id.py`, `test_tool_pairing_reid_persistence.py`) and state the two old files are UNTOUCHED and in the T-16 corpus; (b) the phase4 B8-pin decision is renumbered **D45** (D26 stays phase2's/ledger's B8 decision); (c) `decisions.md` §6 now says `M1..M45` | §6 F15/F21 rows · `phase4-plan.md` D45 · `decisions.md` §6 | Audit residues |
| 12 | **Ledger closure** — the council's I/K/O/E labels are dispositioned in `decisions.md` §2b | `decisions.md` §2b | Ledger |

**Every row below is carried by a BODY line in this file (or in the file it names) — regenerated from the verified body state, not from the previous worker's claims. A row that could not be grep-verified is absent.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B7 FIXED (option (a))** — move-not-mint applies **ACROSS ALL PASSES** to every synthetic id the pre-step has EVER minted for M, read from the D3 forensic marker `additional_kwargs["tool_pairing_reid"]` (re-id-provenance ids ONLY); the (i)-branch re-id'd real `ToolMessage` gets **its own persistence hop** through all six hops; a move-only heal records a **moved-ids entry** so the F12 predicate stays honest; a stray TM with `tool_call_id ""/None` is re-id'd-and-moved or dropped | §2 scope, §2 out-of-scope, §3 decision summary, §6 F1, §6 F4, §6 F9/F10/F11, §6 F12, §6 F13a/b/c | **B7** |
| 2 | **F1** — the MOVE happens during the Phase-1 rebuild: `n` (`:460`) and `next_non_tool_after` (`:464`) are computed on the **ORIGINAL** list; the moved source TM is suppressed at its original position; **no two TMs for one id** pinned | §6 F4 row · `phase1-plan.md` T1.4a · `test-plan.md` M40 | F1 |
| 3 | **F2** — the F28 provider-message extraction is a **never-raising ladder** (`Mapping.get("message")` → `body["error"]["message"]` → `str(e)`) | §6 F28+F29 row · `phase3-plan.md` T3.2 + D43 · `test-plan.md` M39 | F2 |
| 4 | **F3** — family R1–R4 runs on the **bare-`APIError` channel ONLY**; `:1003` and the four pinned literals stay **byte-unchanged**; the F14/F28 call sites are **named**; a 400-channel body carrying a NEW literal stays terminal (disclosed) | §6 F14 row · §6.1 F14 row · §6.1 F28+F29 row · §10 U24 · `decisions.md` D16 · `phase3-plan.md` T3.1/T3.2/T3.4/AC3.4 | F3 |
| 5 | **F4** — the F29 harvest WARN fires on the **bare-`APIError` branch only**; the 400-channel limitation is recorded | §6 F28+F29 row · `phase3-plan.md` T3.3/T3.9 · `decisions.md` kill-switch table + §3b | F4 |
| 6 | **F5** — SC8 and the §6.1 closing paragraph are qualified as "**byte-identical control flow and payload**" with the **ungated F29 harvest WARN** named as the ONE intentional additive diagnostic; **F29 is NOT gated** | §6.1 closing paragraph · §8 SC8 | F5 |
| 7 | **F6** — **SW1 wraps the WHOLE F31 expression**; with SW1 OFF the gate expression is literally today's | §2 switch list · §6 F31 row · §6.1 F31 row · `phase2-plan.md` T2.5 · `test-plan.md` M23 | F6 |
| 8 | **F7** — the OFF leg is widened to **all five OFF behaviours** + the **harvest-WARN presence/absence**; it is **lane-suite scoped** (no whole-tree OFF identity claimed); the **base-differential OFF leg is REQUIRED** | §6.1 closing paragraph · §8 SC8 · `phase5-plan.md` T5.13/T5.14/AC5.13/AC5.14 · `gate-and-release.md` T-14/T-16 · `test-plan.md` §4.8/§4.9/M14 | F7 |
| 9 | **F8** — the switch-flip **mechanism** is specified (subprocess with the env set at process start, or monkeypatch the cached getter) with a **non-vacuity assertion** (RED under mutation AND GREEN when genuinely on) | `test-plan.md` §5.3 + M14/M27 · `phase1-plan.md` T1.6 | F8 |
| 10 | **F9** — **T1.4b is DELETED**; the uuid4 confinement is folded into T1.4's falsy-entry branch; **M20/AC1.6 re-scoped** to the three assertions; the persistence clause is appended to `semantics-decision.md` | §6 F4 row · `phase1-plan.md` T1.4/AC1.6/§5 · `test-plan.md` M20 · `semantics-decision.md` persistence contract clause (5) · `decisions.md` A-M5 row | F9 |
| 11 | **F10** — **eleven new mutation rows M30–M40** for the previously unguarded guards, each with a phase home | `test-plan.md` §2 rows M30–M40 + §2.1 guard sweep · `phase1-plan.md` §5 · `phase2-plan.md` §5 · `phase3-plan.md` §5 · `phase4-plan.md` T4.7 | F10 |
| 12 | **F11** — the Shape-A claim is **reworded** ("empty id in `tool_calls` only" and Shape B are also produced) and the **W4 same-field write-back** is pinned | `test-plan.md` §1.1 + M37 · `phase2-plan.md` T2.4/AC2.4 | F11 |
| 13 | **F12** — **L1 flags falsy ids in BOTH** `tool_calls` and `invalid_tool_calls`, with its mutation row | §2 scope · `phase1-plan.md` T1.5/AC1.8 · `test-plan.md` M38 | F12 |
| 14 | **F13** — the whole-tree env scrub is raised to the **canonical fence** (PG* family, DATABASE_URL, ENSEMBLE_SELF_ENV, ENSEMBLE_UPGRADE_*, the whole ENSEMBLE_AUTH_* family, PORT, PYTHONDONTWRITEBYTECODE=1, the LLM overrides) — **one line, no `#` inside it** | `test-plan.md` §4.2 raw form + gate command · `test-plan.md` §5.1 | F13 |
| 15 | **F14** — the sweep loop is **`:947`** everywhere (`:918` is inside the W4 docstring); §0.9/§0.14 gain "expected hits must be present; additional hits are not drift" | §5.2 hunk graph · §6 F7(c) row · the two re-verification paragraphs · `test-plan.md` §0.8/§0.9/§0.14/M4B · `phase2-plan.md` T2.4 | F14 |
| 16 | **F15** — the canary declares a minimal **`tools` array** whose function name matches the tool_call, and the verdict taxonomy is **ACCEPTED (2xx) / REFUSED (400 whose body matches the pairing family) / INCONCLUSIVE (anything else ⇒ retry, NEVER stop)** | `phase0-plan.md` T0.0/AC0.0 · `test-plan.md` §4.7 · `gate-and-release.md` §4.7 | F15 |
| 17 | **F16** — the `semantics-decision.md` v1 residue is marked **SUPERSEDED** (the "three new signatures" block and the "All three: substring match at `:1003` / re-ids within-message duplicates (L2)" heal-action sentence) so no implementer can implement the dropped H3/L2/L3 or a 400-channel family | `semantics-decision.md` C5 row · `semantics-decision.md` "Three new signatures" block · `semantics-decision.md` "Heal action each maps to" | F16 |
| 18 | **F17** — "**falsy** = `''`/`None`" (whitespace-only ids are truthy, out of scope) is stated in SC1 and T1.4; the `ValueError` 200-body channel is recorded as **known non-covered**; T1.4c names the exact hashed string and defines "**free**"; M18's evidence record (RED is the empty-id assertion, per-file RED text) is written; §6.1 gains the **F8** row; **F28/F29 are ONE merged row** with disjoint statements; the row-count minors are corrected | §8 SC1 · §10 U23/U24 · §6.1 F8 row · §6 F28+F29 row · `phase1-plan.md` T1.4/T1.4c · `test-plan.md` §1.4 | F17 |
| 19 | **F18** — the **SC1(iii) partial disclosure** (within-message uniqueness / duplicate-TM blocks are NOT enforced on the persisted history; H3 dropped; family R1 makes it loud) is disclosed in the release notes | §8 SC1 · `phase6-plan.md` T6.13(g)/AC6.13 · `gate-and-release.md` §3.9 (7) · `decisions.md` §3b | F18 |
| 20 | **F19** — once the canary is **ACCEPTED**, **P2 and P3 MAY run during P0's base measurement**; the base leg itself never runs concurrently with an implementation | §4 phases table + the F19 paragraph · `phase0-plan.md` F19 paragraph · `phase5-plan.md` F19 paragraph | F19 |

## Changelog v2

(see the v2 block above — retained for history; v3 is the live revision)

**Inputs (read in full, cited, not re-derived):** `semantics-decision.md` (v2 — THE DECISION, binding; v3 amendments applied below) · `architecture-recommendation.md` (the independent verdict; B1–B8 + A-M1..A-M11 folded in) · `research/seams-at-head.md` · `research/langchain-semantics.md` · `research/gates-release-conventions.md` · **`research/council-review-v2.md`** (NEW — the council's detailed findings persisted verbatim from `shared_meta_kv` keys `council.report.remainder.1 … .6b`; the B7 restatement and F1–F19 below derive from it)

**Independently re-verified at HEAD by the plan writer** (grep/sed, worktree only; `/home/nea/ensemble-src` @ `bf4bfde6e720` NOT read): `daemon/graph.py` 16,138 lines, `daemon/tool_pairing_history.py` 994 lines; the six `_ensure_full_history_pairing` positions (def `:591`, **heal call `:696`**, sites `:3919 :10789 :10835 :11243 :11290`); the five `current_llm.invoke` sites (`:3930 :10807 :10865 :11276 :11305`) plus the escaped send `llm.invoke` at `:13701`; arms `:10792-10800`, `:10838-10844`, `:11293-11301`; predicate `:10845-10860`; the W4 call-site gate **`:11736`**; assembly arms `:11766-11774` / `:11776-11781` / `:11783-11796` with arm (c)'s guard at **`:11784-11789`** (no re-id list) and arm (a)'s `_repair_channel` at `:11741` (sentinel-first, `:2992-2993`); W4 early return **`:939-941`**, sweep **`:947`** (`:918` is inside the W4 docstring); identity-based removal `:719-727`, rebuild substitute `:476`, in-place mutation `:729-731`; classifier matcher **`:1003` inside `except openai.BadRequestError` `:990`**, bare branch `except openai.APIError` **`:1035`**, usage-limit `:1052`, transient `:1055-1058`, terminal `:1059-1060`; `_matches_usage_limit` def `:272`; `scripts/upgrade/stage.sh:249`; `daemon/compaction.py` W6 id re-assign `:3686-3689`, sentinel-first docstring `:350-361`; `tests/test_api.py:227`; `frontend/package.json:3` (`"0.0.0"`).

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **§5.1 relabelled**: the five-site census is the **AGENT-LOOP invoke census**; the Watchover evaluator send (`daemon/graph.py:13701`) is recorded as the **escaped send path** | The five-site census was true for `current_llm.` but was presented as a *send* census. The Watchover path ships real typed history with no choke point; its failure mode is bounded (fail-closed verdicts, not a brick) | D-D, A-M7 |
| 2 | **§6 gains five hunks**: `graph.py:11736` (P2), the W4 early-return/sweep extensions (inside F7), the classifier **channel** hunk (P3, new F28), the **harvest WARN** (P3, new F29), the **second kill-switch** (P3, new F30), and the arm (a)/(c) placement/guard hunks (F13a/F13c split out) | B1, B2, M3, M4 — four of the eight blockers had no owning hunk | B1, B2, M3, M4 |
| 3 | **F5 (H3 dup-TM keep-first) REMOVED from the lane**; L3 removed with it | H3 alters turns HEAD calls CLEAN and its keep-first premise is unproven for persisted synths | D-A, B6 |
| 4 | **§6.1 NEW TABLE — Hunk → kill-switch gate** | Four hunk families were ungated, which made SC8 ("byte-for-byte") false as a whole-lane statement | A-M1, SC8 |
| 5 | **SC1 restated truthfully** (enforced-where matrix); **SC4 restated as CONDITIONAL**; **SC8 rewritten** to match the gate table | The v1 invariant claimed uniqueness/arity enforcement that the design does not provide, and the persistence story was mechanistically false on two paths | B3, B5 |
| 6 | **R2 corrected** (widened, not inherited) and **move-not-mint promoted to a correctness requirement**; new **R13** for the pre-existing stale-sentinel `ValueError` | B7, B8 | |
| 7 | **D3 amended**: provider-shaped `call_`+24hex deterministic id; no uuid4 for tool_call ids; collision loop excludes own-derived ids; message-id uuid4 confined to the falsy-entry branch | U1 under-weighted; A-M2, A-M5, A-M6 | |
| 8 | **New phase-3 scope**: the classifier lands the **channel** fix (bare `APIError`), the **normalized family R1–R4**, the **harvest WARN**, and its own kill-switch — with PROVISIONAL labels and a verified-live transition | B2, A-M8 | |
| 9 | **Persistence hop count corrected to 6 hop sites / 2 no-hop sites**; U9 names both no-hop sites | v1 claimed five hops and one no-hop site, and wrongly assumed `:10789` survives into the CLE handler | A-M10 |
| 10 | **§10 gains the architect's §9 seams-not-verified** (gateway validation order, live `OPENAI_STREAMING`, B8 live occurrence, runtime reducer behaviour, H3's premise) | An honest seam ledger is cheaper than a manufactured conclusion | Honest seam ledger |

**Inputs (read in full, cited, not re-derived):** `semantics-decision.md` (v2 — THE DECISION, binding) · `architecture-recommendation.md` (the independent verdict; B1–B8 + A-M1..A-M11 folded in) · `research/seams-at-head.md` · `research/langchain-semantics.md` · `research/gates-release-conventions.md`

**Independently re-verified at HEAD by the plan writer** (grep/sed, worktree only; `/home/nea/ensemble-src` @ `bf4bfde6e720` NOT read): `daemon/graph.py` 16,138 lines, `daemon/tool_pairing_history.py` 994 lines; the six `_ensure_full_history_pairing` positions (def `:591`, **heal call `:696`**, sites `:3919 :10789 :10835 :11243 :11290`); the five `current_llm.invoke` sites (`:3930 :10807 :10865 :11276 :11305`) plus the escaped send `llm.invoke` at `:13701`; arms `:10792-10800`, `:10838-10844`, `:11293-11301`; predicate `:10845-10860`; the W4 call-site gate **`:11736`**; assembly arms `:11766-11774` / `:11776-11781` / `:11783-11796` with arm (c)'s guard at **`:11784-11789`** (no re-id list) and arm (a)'s `_repair_channel` at `:11741` (sentinel-first, `:2992-2993`); W4 early return **`:939-941`**, sweep **`:947`** (`:918` is inside the W4 docstring); identity-based removal `:719-727`, rebuild substitute `:476`, in-place mutation `:729-731`; classifier matcher **`:1003` inside `except openai.BadRequestError` `:990`**, bare branch `except openai.APIError` **`:1035`**, usage-limit `:1052`, transient `:1055-1058`, terminal `:1059-1060`; `_matches_usage_limit` def `:272`; `scripts/upgrade/stage.sh:249`; `daemon/compaction.py` W6 id re-assign `:3686-3689`, sentinel-first docstring `:350-361`; `tests/test_api.py:227`; `frontend/package.json:3` (`"0.0.0"`).

---

## 1. Objective

Close the fleet-critical "empty `tool_call` id" hole: a declared tool call whose id is `""`/`None` is invisible to all twelve pairing consumers in `daemon/tool_pairing_history.py` (every truthiness guard drops it), so it ships on the wire **without an answer** and the gateway rejects the turn (MiniMax 400 / code 2013 family). This plan gives every falsy-id declaration a **deterministic provider-shaped** identity, answers it with the existing partner-synth machinery **without ever producing two results for one id**, persists the repair through every reachable hop, and makes the pairing-error matcher **reachable on the channel the live 2013 actually arrives on** — all behind two boot-time kill-switches that restore today's behaviour.

## 2. Scope

**In scope** — the **empty-id core**, the **classifier channel fix**, and the amendments that are required for correctness or for the healthy-turn no-op guarantee:

- `daemon/tool_pairing_history.py` — probe leg **L1 only** (falsy ids in **BOTH** `tool_calls` and `invalid_tool_calls`), the S1 heal pre-step (re-id + pair-or-stub + **cross-pass move-not-mint** keyed on the D3 marker `additional_kwargs["tool_pairing_reid"]`), the `rewritten_messages` report field **+ the sibling (i)-branch `ToolMessage` field**, **gated** H2 union dedupe, **gated** W4 kept-id hole, **gated** W4 `invalid_tool_calls` sweep + early-return relaxation.
- `daemon/graph.py` — the W4 call-site gate (`:11736`), the three heal accumulator arms, the W2 no-healable predicate, the three C2 assembly arms (with arm (c)'s guard and arm (a)'s placement/filter).
- `daemon/llm_error_classifier.py` — the four pinned literals unchanged + the normalized family R1–R4 **on the bare-`openai.APIError` channel ONLY** (the 400 channel at `:1003` stays byte-unchanged — F3), the **bare-`APIError` channel hunk** (with the never-raising message-extraction ladder), the harvest WARN.
- `daemon/config.py` — **two** boot-time kill-switches (`ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`, `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY`).
- Tests, the house gate (Tier 2 whole-tree dual-side), PACKS registration, evidence docs, and the **staged** release.

**Out of scope (explicit)**

- **The proxy repo / Go code** — a parallel lane owns the response-path corruption ORIGIN.
- **Live promote** — `scripts/upgrade/promote.sh` is named ONLY as the thing NOT to run.
- **H3 (duplicate-`ToolMessage` keep-first removal)** — dropped by leader ruling D-A; deferred follow-up with the evidence it would need (`decisions.md`).
- **L2 (within-message duplicate non-empty ids) and L3 (block duplicate TMs) probe legs** — no persisted-path heal action exists for either (B5); T2.3 handles the fresh path at the commit boundary as a producer-side guard with no probe leg.
- **Shape-B declaration de-duplication** (the same non-empty id in both fields staying declared twice) — nothing in this lane de-duplicates a *declaration*; caught reactively by family R1 and terminating loudly. Deferred follow-up.
- **The pre-existing non-empty-phantom double-answer (R2-proper)** — move-not-mint in this lane covers **re-id-provenance ids ONLY**: the ids the pre-step minted, read from the D3 forensic marker `additional_kwargs["tool_pairing_reid"]` (across ALL passes, not "any declared id answered anywhere"); cross-message id reuse stays legitimate per W1(c) (`graph.py:608-614` / `tool_pairing_history.py:420-429`). The pre-existing non-empty-phantom case is out of fence.
- **The pre-existing stale-sentinel `ValueError` (B8)** — pinned, not fixed, unless the pin shows THIS lane triggers it.
- **Watchover send (`graph.py:13701`)** — document-and-defer (D-D); no probe added.
- **Third re-id-provenance stub text (A-M9)** — follow-up: not wire-correctness; carries a dishonest-cause caveat.
- **`F9–F13` removal on redundancy grounds (A-M11)** — hypothesis only; kept, verified by the round-trip pin.
- A staged-binary boot smoke (not added by this lane).

## 3. Decision summary (binding — folded, not annotated)

**Adopt candidate (c) RE-ID + ANSWER** (`semantics-decision.md` v2 §Decision, `:27-33`), with v2's amendments: **S1** pre-send heal pre-step inside `validate_and_heal_messages` (`tool_pairing_history.py:385-744`) re-ids falsy-id entries in place, pairs an adjacent real TM carrying a falsy `tool_call_id`, and otherwise **moves** an existing answer into the block (B7 — **across all passes**, keyed on the D3 marker `additional_kwargs["tool_pairing_reid"]`) or lets the existing missing-computation mint one; **S2** the commit-boundary `dedupe_incoming_tool_call_ids` (`:885-995`, called at `graph.py:11736`) re-ids falsy ids in the fresh response and, gated, closes the kept-id hole and sweeps `invalid_tool_calls`.

**Why (one paragraph, carried from the binding decision).** An empty id is a real wire-declared tool call — `langchain_openai` emits `invalid_tool_calls` alongside `tool_calls` and passes ids through verbatim. The live 400 is the *pairing* flavour, so the gateway reaches its pairing check and complains about the **missing answer**; the fix supplies that answer with machinery already proven for non-empty ids, normalizes the one malformed field, and changes nothing else about what executes. Candidate (c) composes with the existing heal, separates the duplicate-empty-id sibling by construction (two entrances ⇒ two distinct ids), preserves model intent, and introduces **zero new execution behaviour** (mid-history re-id'd calls can never route — `should_continue` reads only `messages[-1]`, the load-bearing read `if getattr(last_message, 'tool_calls', None):` at `graph.py:5033`; the tools node reads only the latest AI message).

**v2's three corrections to that argument (each binding):**
1. **The id shape is provider-shaped, not namespaced** (D3 amended / D-B): `call_` + 24 hex from `sha256(msg.id|ordinal)`. No synthetic `tool_call_id` has ever shipped from this fleet — every stub reuses the provider's own id (`tool_pairing_history.py:344`, `graph.py:569`, `instance_messaging.py:554`) — so a provider-shaped id retires the entire id-format class of U1 at zero cost. Forensics move to `additional_kwargs`.
2. **Move-not-mint is correctness, not polish** (B7): naive minting converts a loud 2013 (1 declared / 0 answered) into a silent double-answer (1 declared / 2 answered) on every mid-history phantom. The wire invariant is **exactly one result per declared id**.
3. **The matcher must be reached** (B2): the live 2013 arrives as a **bare `openai.APIError`**, and the matcher sits inside `except openai.BadRequestError` (`:990`/`:1003`) — so signatures alone would be dead code on the fleet. The channel hunk is in-lane (D-C).

**The W2 predicate detail (binding, unchanged from v1):** the "reactive heal found no healable violation" predicate exists **only** on the primary W2 path (`:10845-10860`); the post-compaction W2 path (`:11278-11305`) heals and retries unconditionally. Under (c) a heal can be **re-id-ONLY**, so the predicate must also consider `rewritten_messages`. Exactly ONE home: `:10845-10860`.

## 4. Phases

| # | Name | File | Objective | Depends on |
|---|------|------|-----------|------------|
| 0 | Pre-flight | `phase0-plan.md` | **U1 acceptance canary FIRST**; re-verify every seam; MEASURE the base red-set (Tier 2 whole-tree) + `(form, sha)`; record "U2 capture: NOT OBTAINED" | — |
| 1 | Pairing guard, id-agnostic | `phase1-plan.md` | S1 pre-step (provider-shaped id, same-object reassign, **cross-pass** move-not-mint keyed on the D3 marker, pair-or-stub) + L1 probe leg + **gated** H2 + `rewritten_messages` **+ the sibling (i)-branch TM field** + kill-switch #1 | 0 |
| 2 | Fresh path + persistence | `phase2-plan.md` | `:11736` gate (SW1 wraps the whole expression) + W4 (falsy re-id, kept-id hole, invalid sweep, early return) + 3 accumulator arms + W2 predicate + 3 assembly arms (arm (c) guard, arm (a) placement/filter) + the (i)-branch TM hop | 1 |
| 3 | Classifier: family **+ channel** | `phase3-plan.md` | 4 pinned literals unchanged + normalized R1–R4 **on the bare-`APIError` channel ONLY** + the channel hunk + harvest WARN + kill-switch #2 | 1 |
| 4 | Tests | `phase4-plan.md` | Fails-at-base + wire assertion ("exactly one result per declared id") + full mutation matrix + M12/M13 + U5/R5 + **B8 pin** | 1, 2, 3 |
| 5 | House gate | `phase5-plan.md` | Reviewer gate + Tier 2 whole-tree dual-side + **both switches ON and a scoped OFF leg** + **the base-differential OFF leg** + PACKS + evidence | 4 |
| 6 | Staged release | `phase6-plan.md` | Bump + annotated tag + detached stage (NO promote); release notes carry PROVISIONAL labels + canary result | 5 |

Producer-before-consumer holds: P0 produces the canary verdict and the base measurement (P1..P6 are **gated** on the canary); P4 consumes P1-P3's symbols; P5 consumes P4's artifacts; P6 consumes P5's verdict.

**F19 — scheduling freedom inside the canary gate (v3).** Once the canary verdict is **ACCEPTED**, P2 (the W4 hunks) and P3 (the classifier hunks) **MAY be implemented and unit-tested during P0's base measurement** (T0.5, up to ~90 min) — those hunks are id-shape-independent and do not depend on the base measurement's result. The **base leg itself must not run concurrently with any implementation** (D28: base first, never concurrent), and **P1, P4, P5, P6 stay gated on the canary + the base measurement**. On a **REFUSED** verdict the lane STOPS at P0 and nothing else starts.

## 5. Coupling Map

### 5.1 The AGENT-LOOP invoke census (five sites) + the escaped send path

| Site | Invoke | Heal before invoke | W2 catch | Protection under (c) |
|---|---|---|---|---|
| I5 pre-terminal repair | `daemon/graph.py:3930` | `:3919` | **none** (generic `except Exception` `:3932`) | S1 via the choke point — I5's ONLY protection |
| I1 primary dispatch | `:10807` | `:10789` | `:10809` → heal `:10835` → re-invoke `:10865` | S1 pre-send + S2 at commit + W2 |
| I2 primary W2 retry | `:10865` | `:10835` | second failure `:10867` | S1 re-heal |
| I3 post-compaction | `:11276` | `:11243` | `:11278` → heal `:11290` → re-invoke `:11305` | S1 via the choke point |
| I4 post-compaction W2 retry | `:11305` | `:11290` | second failure `:11307` | S1 re-heal |

`daemon/graph.py:591-691` (`_ensure_full_history_pairing`) is the **single** choke point — probe short-circuit `:689-690`, heal call **`:696`**. All five sites call it immediately before their invoke, and nothing mutates the payload in between (verified for all five gaps, not just `:10789→:10807`). This is why S1 lives inside the shared helpers.

**ESCAPED SEND PATH (v2) — Watchover evaluator, `daemon/graph.py:13701`.** `llm.invoke(...)` on a delta-built history with **no choke point**; it preserves original message types (`:13622-13624`) and mints `ToolMessage(tool_call_id=tc.get("id", ""))` at `:14300` — an empty `tool_call_id` HEAD's heal keeps. **Document-and-defer (D-D):** a 400 here becomes a fail-closed "mistake" verdict (`:13757-13777`), **not a brick**; no probe is added in this lane. Recorded in `decisions.md` and in §10.

### 5.2 File/hunk dependency graph

```
daemon/tool_pairing_history.py             daemon/graph.py                      daemon/llm_error_classifier.py
├─ :162-206 report field rewrite (P1)      ├─ :9973-9980 + :10792-10800 W1 arm (P2)   ├─ :473-478 literals + family (P3)
├─ NEW helper after :227 (P1)              ├─ :10838-10844 W2 primary arm (P2)        └─ NEW channel hunk after :1058 (P3)
├─ :230-285 H2 dedupe [GATED] (P1)         ├─ :11293-11301 W2 compact arm (P2)
├─ :385-744 S1 pre-step [GATED] (P1)       ├─ :10845-10860 W2 predicate (P2)      daemon/config.py
├─ :747-862 probe L1 [GATED] (P1)          ├─ :11736 W4 call-site gate [GATED] (P2)  ├─ switch #1 (P1)
└─ :885-995 W4 [GATED] (P2)                ├─ :11766-11774 arm (a) (P2)              └─ switch #2 (P3)
    ├ falsy re-id (:949-954)               ├─ :11776-11781 arm (b) (P2)
    ├ kept-id hole (:955-957)              └─ :11783-11796 arm (c) incl. guard :11784-11789 (P2)
    ├ invalid sweep (:947)
    └ early return (:939-941)
```

**Direction of coupling.** `tool_pairing_history.py` → `graph.py` (the graph reads the report). `graph.py` → `llm_error_classifier.py` one-way (the graph catches the exception; the classifier never imports the graph). `config.py` → both (two getters). **Module-import graph (A2 / D47):** `config.py:44-47` imports `llm_error_classifier` at module level, so the classifier MUST NOT import `config` at module level (hard cycle — both import orders fail); it reads SW2 via a function-local import inside the F28 block or a push-install from `load_config`. The data-flow graph has no cycle. The `rewritten_messages` field is created in P1, consumed in P2. The classifier's family/channel hunks are independent of the re-id switch's consumers.

### 5.3 Guards that are INTENTIONALLY UNCHANGED — and why

| Guard | Location @ HEAD | Why unchanged | Covered by |
|---|---|---|---|
| Tail guard `_ensure_tool_result_pairing` | `graph.py:465-584` (falsy skip `:552-554`) | Runs at injection/drain sites BEFORE the W1 heal; extending it needs a second persistence mechanism | W1 at the next invoke re-ids + answers |
| Enqueue-seam guard `_heal_poisoned_checkpoint_tail` | `instance_messaging.py:412-575` (falsy skip `:542`) | Runs before `graph.astream`; defers persistence to the in-graph chain | W1 at the first in-stream invoke (`:10789`) |
| Compaction W3 emergency snap | `compaction.py:1893-1914` (validator call `:1897-1898`) | Calls `validate_and_heal_messages` directly ⇒ inherits S1 with no edit | P1's heal change; persistence rides channel replacement (`:1916`→`:3691-3696`→`graph.py:11095-11102`) |
| `_tc_id_from_entry` | `tool_pairing_history.py:209-227` (body `:223-227`) | Its contract is "the pairing key to answer with"; a sentinel would make guarded consumers act with a WRONG key | Visibility via the NEW helper; pinned by **M15** |
| `_extract_invalid_only_ids` | `:288-312` | Operates post-re-id ⇒ `PARTNER_SYNTH_INVALID_TEXT` selection (`:563-567`) works unchanged | — |
| `_make_synth_tool_message` | `:315-345` | Called with non-empty provider-shaped ids ⇒ stub id `partner-synth-call_<24hex>`, still recognised by `_is_partner_synth` (`:348-361`) | — |
| `collect_existing_tool_call_ids` | `:865-882` | Partner-synth exclusion (`:878`) keeps stubs out of the collision set | — |
| Block-ownership rule (probe `:843-855` / heal `:639-648`) | unchanged | v2 adds **no** duplicate-TM rule (H3 dropped) | — |
| **`graph.py:11243` post-compaction PRE-heal** | `:11243-11256` | **No hop exists** (log-only). v2 does NOT add a fourth arm (beyond the binding decision) | Recorded as **U9**; P2 asserts persisted-exactly-once |
| **`graph.py:3919` I5 pre-heal** | `:3919-3928` | **No hop exists** (log-only) — the second no-hop site | **U9 (v2)**; same assertion |
| The `:1217` pin | `test_full_history_heal.py:1217` | The extractor's falsy-id contract is unchanged; H2's dedupe is a NEW separately-pinned behaviour | Must stay GREEN |
| `removed_duplicate_indices` | `tool_pairing_history.py:181/:204` | Stays UNUSED (H3 dropped). Two existing `== []` pins stay GREEN | Deferred follow-up |

## 6. Files-to-change (single-ownership — every hunk claimed by exactly ONE phase)

**Ownership rule (REJECT-grade).** Ownership is at **HUNK granularity**: each row owns a disjoint line range in one file. Two rows may name the same file only when their ranges are disjoint — assert the RELATION (`no two rows claim an overlapping range`), never eyeball it. A hunk with no owner is a defect; a hunk with two owners is a defect.

| # | File | Hunk(s) @ HEAD | Change (in words) | Gate | Owning phase |
|---|---|---|---|---|---|
| F1 | `tool_pairing_history.py` | `:162-206` | Add `rewritten_messages: list[AIMessage]` (default empty) + docstring **and THREE sibling fields, all NAMED (v5): `reid_branch_tool_messages: list[ToolMessage]`** — the (i)-branch re-id'd / moved real `ToolMessage` objects (the (i)-branch hop — see F4's "(i)-branch persistence hop", D44 and phase1 T1.4a) — **`moved_ids: list[str]`** — a move-only heal's moved answer ids (the F12 predicate term `not moved_ids`; M16b mutates it) — **and `dropped_stray_ids: list[str]` (payload-only, the (y) drop's record — NEVER threaded into `removed_message_ids` / persisted `RemoveMessage` sentinels)** | n/a (pure data) | **P1** |
| F2 | `tool_pairing_history.py` | NEW helper after `:227`, before `:230` | `_iter_falsy_id_entries(msg)` → `(entry, field, ordinal)` for falsy-id entries; dict + object shapes | n/a (only when called) | **P1** |
| F3 | `tool_pairing_history.py` | `:230-285` | **H2 (GATED)**: order-preserving union dedupe; the falsy-id skip REMAINS (the `:1217` pin survives) | **switch #1** | **P1** |
| F4 | `tool_pairing_history.py` | `:385-744`, NEW pre-step before Phase 1 (`:479`) | **S1 (GATED)**: per falsy-id entry mint `call_`+24hex from `sha256(msg.id\|ordinal)`; reassign `.tool_calls`/`.invalid_tool_calls` with NEW lists of NEW dicts on the **SAME AIMessage object** (never `model_copy`); **(i)** adjacent real TM with falsy `tool_call_id` ⇒ re-id it to the synthetic — **this re-id'd real TM gets its own persistence hop** (sibling report field, threaded through all six hops — F9/F10/F11 + F13a/F13b/F13c); **(ii)** else an existing TM anywhere with the same `tool_call_id` ⇒ **MOVE** it into the block (B7) — **move-not-mint applies ACROSS ALL PASSES** to every synthetic id the pre-step has EVER minted for M, read from the D3 forensic marker `additional_kwargs["tool_pairing_reid"]` (re-id-provenance ids ONLY — NOT "any declared id answered anywhere"; cross-message reuse stays legitimate per W1(c)); **(iii)** else leave to the existing missing-computation. **The marker records the FINAL minted ids** (the collision salt may bump them). **Stray-TM rule:** a stray TM with `tool_call_id ""/None` anywhere in the payload is (x) re-id'd to the unanswered re-id-provenance S and moved adjacent (persisted via the new hop) when such an S exists, else (y) dropped from the payload (payload-only, perpetual re-heal, recorded in the NEW report field `dropped_stray_ids` (payload-only; `removed_message_ids` is untouched — W1), **no** persisted `RemoveMessage` in this lane). Record in `rewritten_messages`; message-id uuid4 ONLY inside the falsy-entry branch (and it MUST persist via `rewritten_messages`); collision loop excludes ids derived from this message | **switch #1** | **P1** |
| F5 | — | — | **REMOVED in v2** — H3 (duplicate-TM keep-first) dropped by leader ruling D-A | — | — |
| F6 | `tool_pairing_history.py` | `:747-862` | **Probe legs L1 + L1b (GATED)**: **L1** — any declared entry with a falsy id ⇒ violation (both fields); **L1b** (v4, BLK-1) — any `ToolMessage` whose `tool_call_id` is `''`/`None` anywhere in the payload ⇒ violation, ordered AFTER L1, its heal action being the (x)/(y) stray-TM rule (F4). **L2/L3 dropped.** Every remaining leg has a heal action in the same pass; healthy payload ⇒ L1b never flags (no-op); probe-perf pins stay GREEN | **switch #1** | **P1** |
| F8 | `daemon/config.py` | SW1 getter inserted at `:9525-9540` (**an INSERTION-POINT template: those ranges are the symptom-repair getters at HEAD — `get_symptom_repair_ladder_enabled` starts at `:9525`; no `ENSEMBLE_TOOL_PAIRING_*` env exists at HEAD — insert, NEVER overwrite**); the boot INFO `:11579-11585` is **OWNED BY F8 (single owner, v5)** — ONE edit writing a line that NAMES BOTH switches (F30 asserts it, it does not edit it) | **Kill-switch #1** `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS` (default ON; unrecognized non-empty ⇒ raise, fail loud; cached getter; boot-time) | — (is the gate) | **P1** |
| F7 | `tool_pairing_history.py` | `:885-995` — four sub-changes | **(a)** falsy branch `:949-954` → deterministic re-id, same scheme [GATED]; **(b)** kept ids added to `existing_ids` `:955-957` [GATED]; **(c)** sweep extended to `invalid_tool_calls` (`:947`) [GATED]; **(d)** early return `:939-941` relaxed to admit a response whose only calls are in `invalid_tool_calls` [GATED] | **switch #1** | **P2** |
| F31 | `daemon/graph.py` | `:11736` | **B1**: relax the call-site gate — whose FULL line at HEAD is `if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):` — from `getattr(response, "tool_calls", None)` to `tool_calls or invalid_tool_calls` (the `isinstance` guard is part of the line and is NOT relaxed) — without this, F7(c)/(d) are dead code for the shapes langchain-openai actually produces (a malformed-args Shape-A response, **and** a well-formed empty-id entry that parses into `tool_calls`) | **switch #1** — **SW1 wraps the WHOLE F31 expression** — with SW1 OFF the gate expression is literally today's full line (`if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):`), so OFF restores today's behaviour exactly | **P2** |
| F9 | `daemon/graph.py` | `:9973-9980` + `:10792-10800` | Declare the re-id accumulator; thread `_pairing_heal_report.rewritten_messages` **and the sibling (i)-branch TM field** | indirectly (empty unless a gated producer ran) | **P2** |
| F10 | `daemon/graph.py` | `:10838-10844` | Thread `_w2_report.rewritten_messages` **and the sibling (i)-branch TM field** | indirectly | **P2** |
| F11 | `daemon/graph.py` | `:11293-11301` | Thread `_w2_compact_report.rewritten_messages` (v2-corrected range) **and the sibling (i)-branch TM field** | indirectly | **P2** |
| F12 | `daemon/graph.py` | `:10845-10860` | Predicate also requires an empty `rewritten_messages` **and an empty moved-ids entry** — a move-only heal (no re-id) records a **moved-ids entry** so the predicate stays honest (a moved answer IS a heal) | n/a (error-path-only log) | **P2** |
| F13a | `daemon/graph.py` | `:11766-11774` (arm (a)) | Re-id list **and the sibling (i)-branch TM list** placed **AFTER** `_repair_channel` (it starts with `RemoveMessage(REMOVE_ALL_MESSAGES)` `:11741`/`:2992-2993`, and the reducer truncates `right`); **A1 (D46) SPLIT PREDICATE:** the re-id'd **AIMessage** list keeps entries whose message `.id` is in the surviving-message-id set derived from `_repair_channel` (`graph.py:11741-11754`; all surviving message types), so surgery-removed AIMessages are not resurrected; the **(i)-branch `ToolMessage` list** keeps entries whose **`tool_call_id` ∈ `_channel_ai_tc_ids`** (a ToolMessage's own `.id` is another id space; the single message-id predicate dropped every (i)-branch TM on the surgery path) | indirectly | **P2** |
| F13b | `daemon/graph.py` | `:11776-11781` (arm (b)) | Re-id list **and the sibling (i)-branch TM list** join the precall-prefix arm | indirectly | **P2** |
| F13c | `daemon/graph.py` | `:11783-11796` (arm (c)) | **A-M3**: extend the guard `:11784-11789` with the re-id list **and the sibling (i)-branch TM list** (a re-id-ONLY return through the plain — most common — arm is otherwise silently dropped); join the list construction | indirectly | **P2** |
| F14 | `daemon/llm_error_classifier.py` | `:473-478` | Keep the FOUR pinned literals **byte-identical at positions 1-4**; append the normalized family R1–R4 as a separate matcher applied to the normalized extracted provider message. **Call sites named (F3):** the family is invoked from the **bare-`openai.APIError` channel ONLY** — the F28 block at `:1052`-`:1060` (matcher region `:473-478`); the existing 400-channel call at `:1003` stays **byte-unchanged** (the four pinned literals only) and is NOT extended with the family | **switch #2** | **P3** |
| F28+F29 | `daemon/llm_error_classifier.py` | **ONE** block inserted after `:1055-1058`, before `:1059` — F28 owns the `if match:` arm, F29 owns the `else:` arm of the SAME block (**one merged row; the two statements are disjoint**, so the single-ownership relation holds literally) | **B2/D-C — the CHANNEL + the HARVEST**: pairing check on the **bare `openai.APIError`** branch (`except` at `:1035`), AFTER usage-limit (`:1052`) and transient (`:1055-1058`); match the **extracted provider message** via a **never-raising ladder** — `Mapping.get("message")` → `body["error"]["message"]` → `str(e)` (never raises on a missing / `None` / non-mapping body); on a match log the pairing-invalid WARNING and `raise ToolPairingInvalidError(e, sig)` so W2 fires; **else** (unmatched AND matching `tool[ _-]?call\|tool[ _-]?result`) emit ONE harvest WARN — provider message ≤**300** chars, `type(e).__name__`, `e.code`, sha256 prefix; no args; secret-shaped tokens redacted. **The family runs on this channel ONLY** (F3) — the 400 channel at `:1003` keeps the four pinned literals byte-unchanged. **The harvest WARN is UNGATED** (gating it would blind the only instrument that closes U2/U14) | **switch #2** for the pairing arm; the harvest arm is **ungated** | **P3** | **A2 (D47): the SW2 access path is a function-local import inside the F28 block or a push-install from `load_config` — NEVER a module-level classifier→config import (hard cycle, `config.py:44-47`)**
| F30 | `daemon/config.py` | SW2 getter inserted at `:9541-9560` (SECOND, disjoint insertion point — after SW1's `:9525-9540`; both are INSERTION-POINT templates over the symptom-repair getters at HEAD — insert, never overwrite); the SAME boot INFO line `:11579-11585` (it names both switches) is **owned by F8** — F30 ASSERTS it names `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` and does NOT edit it | **Kill-switch #2** `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` (default ON; boot-time) | — (is the gate) | **P3** |
| F15 | `tests/unit/tool_pairing_history/test_reid_empty_id.py` | NEW file (P1's class relocated here) | P1 tests (see `test-plan.md` §2). **`tests/unit/tool_pairing_history/test_full_history_heal.py` is UNTOUCHED by this lane** — it stays byte-identical and in the T-16 corpus | — | **P1** |
| F16 | `tests/unit/tool_pairing_history/test_w4_reid_fresh_path.py` | NEW | P2 W4 tests | — | **P2** |
| F17 | `tests/integration/test_tool_pairing_w2_reid_predicate.py` | NEW | P2 predicate + compact-arm + arm-guard tests | — | **P2** |
| F18 | `tests/unit/tool_pairing_history/test_pairing_classifier_signatures.py` | NEW | P3 family + precedence tests | — | **P3** |
| F19 | `tests/integration/test_tool_pairing_new_signature_e2e.py` | NEW | P3 **channel** replay on bare `APIError` + heal-once | — | **P3** |
| F20 | `tests/unit/tool_pairing_history/test_reid_fails_at_base.py` | NEW | P4 fails-at-base + wire-shape ("exactly one result per declared id") | — | **P4** |
| F21 | `tests/integration/test_tool_pairing_reid_persistence.py` | NEW file (M12D/M13/M29/M35 relocated here) | P4 M12d (C2 upsert) + M13 (I5) + **M29 (B8 pin)** + M35 (the (i)-branch TM hop). **`tests/integration/test_tool_pairing_original_symptom.py` is UNTOUCHED by this lane** — it stays byte-identical and in the T-16 corpus | — | **P4** |
| F22 | `tests/unit/tool_pairing_history/test_reid_persistence_roundtrip.py` | NEW | P4 U5 + R5 pins (and A-M11's verification) | — | **P4** |
| F23-F25 | `.agents/tester/PACKS.md`; `.agents/tester/RESULTS/<lane>-gate.md`; `.agents/reviewer/RESULTS/<lane>-review.md` | NEW rows / NEW files | P5 registration + evidence + verdict | — | **P5** |
| F26 | `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482`, `tests/test_api.py:227`, `CHANGELOG.md` | version set | P6 bump — **five files, one commit** | — | **P6** |
| F27 | `release-evidence.md` | NEW | P6 evidence | — | **P6** |

**Not changed (asserted, not claimed):** `frontend/package.json`/`package-lock.json` (at HEAD `frontend/package.json:3` = `"0.0.0"` — FE files do not carry the project version; assert byte-identical to `latest`); `daemon/migrations/versions/*.sql` (no migration ⇒ `ENSEMBLE_ROLLBACK_SAFE=1` is legitimate); `daemon/services/instance_messaging.py`; `daemon/compaction.py` (except the inherited behaviour, no edit).

### 6.1 Hunk → kill-switch gate (NEW in v2)

Two boot-time switches (resolved once at config-resolution; **a U1 refusal needs a restart, not a flag flip**):

- **SW1** `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS` (default ON) — **SW1 wraps the WHOLE F31 expression**: with SW1 OFF the gate expression at `graph.py:11736` is literally today's FULL line (`if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):`), so OFF restores today's behaviour exactly
- **SW2** `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` (default ON)

| Hunk | Behaviour changed | Gate | What OFF restores |
|---|---|---|---|
| F1 `rewritten_messages` field | dataclass shape only (keyword-only construction; no `asdict`/eq/repr use) | n/a — pure data | unchanged |
| F2 `_iter_falsy_id_entries` | nothing unless called | n/a — pure helper | unchanged |
| F3 H2 union dedupe | **Shape-B stub count 2→1** | **SW1** | today's double-stub cascade |
| F4 S1 pre-step (re-id + pair-or-stub + move-not-mint + forensic marker) | **all empty-id healing on persisted history** | **SW1** | today's blindness: probe clean on a phantom-only history, no synthetic minted, no TM moved |
| F6 L1 probe leg | probe flags a phantom | **SW1** | probe reports CLEAN on a phantom-only history |
| F6 L1b stray-falsy-TM leg | probe flags a stray `ToolMessage` with a falsy `tool_call_id` ⇒ the (x)/(y) heal runs | **SW1** | the stray is probe-INVISIBLE (today) and ships on every dispatch |
| F7(a) W4 falsy re-id | fresh response's falsy id renamed | **SW1** | `""` passes through unchanged |
| F7(b) W4 kept-id hole | **within-message duplicate NON-empty id → `__dup1`** | **SW1** | second same-id entry passes unchanged (W1(c)-accepted today) |
| F7(c) W4 invalid sweep | **invalid-field ids join the collision check** | **SW1** | invalid-field entries untouched |
| F7(d) W4 early-return relaxation | new responses reach the body | **SW1** | early return on empty `tool_calls` |
| F8 SW1 kill-switch (`daemon/config.py` getter inserted at `:9525-9540` — an INSERTION-POINT template over the symptom-repair getters; the boot INFO `:11579-11585` is F8-OWNED and names both switches) | nothing (it IS the gate) | — (is the gate) | — |
| F31 `:11736` call-site gate | W4 runs on `invalid_tool_calls`-only responses | **switch #1** — **SW1 wraps the WHOLE F31 expression** — with SW1 OFF the gate expression is literally today's FULL line (`if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):`), so OFF restores today's behaviour exactly | today's gate |
| F9/F10/F11 accumulator arms | re-id persistence hops | **indirect (SW1)** — the lists (`rewritten_messages` **and the sibling (i)-branch TM list**) are empty unless a gated producer ran | empty ⇒ arms are no-ops |
| F12 W2 predicate | an extra log condition on the error path | n/a — error-path-only log | unchanged (the branch still logs; the condition is only more accurate) |
| F13a arm (a) placement + message-id filter | re-id persistence through the surgery arm | **indirect (SW1)** | empty (`rewritten_messages` **and the sibling (i)-branch TM list**) ⇒ arm unchanged |
| F13b arm (b) | re-id persistence through the precall arm | **indirect (SW1)** | empty (`rewritten_messages` **and the sibling (i)-branch TM list**) ⇒ arm unchanged |
| F13c arm (c) guard extension | re-id-only returns are not dropped | **indirect (SW1)** | empty (`rewritten_messages` **and the sibling (i)-branch TM list**) ⇒ guard behaves as today |
| F14 pinned literals (positions 1-4) | **nothing** (byte-identical) | n/a — unchanged data | n/a |
| F14 normalized family R1–R4 | a **bare-`APIError`** body that previously fell through now matches (the **400 channel at `:1003` is byte-unchanged and does NOT gain the family**) | **SW2** | today's four-literal match only |
| F28+F29 bare-`APIError` channel hunk + harvest WARN | a live-class 400 now raises `ToolPairingInvalidError` (W2 heal-once); an unmatched tool-ish body emits one bounded harvest WARN | **SW2** for the pairing arm; the **harvest arm is UNGATED** (a pure diagnostic — ≤300 chars, redacted, no args); gating it would blind U2/U14. **The OFF-state detail (v5): with SW2=0 the never-raising extraction ladder (D43) is STILL evaluated** — it feeds the always-on harvest WARN — so OFF is: today's terminal re-raise (no reactive heal) + the ONE intentional additive diagnostic (the WARN) still firing on unmatched tool-ish bodies | today's terminal re-raise (no reactive heal); the ungated harvest WARN still fires — the ONE intentional additive diagnostic named in SC8 |
| F30 switch #2 (`daemon/config.py` getter inserted at `:9541-9560` — disjoint INSERTION-POINT template; the boot INFO `:11579-11585` is F8-owned and F30 only asserts it) | nothing (it IS the gate) | — (is the gate) | — |
| F26 version bump / F23-F25 / F27 | release metadata only | n/a | n/a |

**SC8 (v3 wording).** With **SW1=0 and SW2=0**, the lane's observable behaviour on every turn — healthy, phantom-carrying, and gateway-rejecting — is **byte-identical control flow and payload to HEAD**: no re-id, no synthetic id, no TM movement, the probe reports CLEAN on a phantom-only history, W4's gated branches are inert, and the classifier falls through to the terminal re-raise exactly as today. Disclosed as the OFF-state diff list is COMPLETE (Y2, v2): payload (1) arm-(b) pairing-stub collapse [bug fix] + (2) arm-(a) `_kept_pairing` keeping an `invalid_tool_calls`-sourced stub via the both-fields `_channel_ai_tc_ids` (`graph.py:12097`) [benign bug fix]; log (3) the ungated F29 harvest WARN [diagnostic] + (4) its redaction body (`llm_error_classifier.py:643`) [diagnostic]; boot (5) the INFO line printing the resolved bool (`config.py:11754-11759`) [diagnostic]; plus N4's fail-loud on a MALFORMED SW2 value (boot-resolved — a booted daemon never reaches it). In T-16 any base-vs-HEAD(SW=0) diff attributable SOLELY to one of these five is reported per node as the disclosed exception; ANY OTHER diff is a regression. Nothing else differs (no re-id, no synthetic id, no TM movement, no signature change, no exception-class change). (v1's "restores today's blindness" was false for the ungated H2/H3/T2.3/T2.4 families; those are now gated or dropped, which is what makes this statement true.)

## 7. Risks

| ID | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| R1 | Gateway rejects the synthetic id shape (U1) | high | low (**v2: reduced** — provider-shaped id) | **P0's canary is the gate**: one minimal `call_`+24hex pair through the dev proxy config; if refused ⇒ **STOP and report**, P1–P6 do not start, and the leader rules on the strip-mode fallback (never pre-built). SW1 restores legacy semantics if a refusal appears after landing |
| R2 | Mid-history phantom answered twice (**v2: WIDENED by (c)**) | high | certain without the fix | **Move-not-mint is a correctness requirement** (B7): reuse/move an existing answer; wire invariant "exactly one result per declared id" asserted in the fails-at-base test and the canary. Pre-existing non-empty-phantom case untouched (out of fence) |
| R3 | Un-repairable malformed entries cannot be re-id'd | medium | medium | Probe re-flags ⇒ bounded O(n) perpetual re-heal; the heal must NOT mint a falsy-`tool_call_id` stub for them |
| R4 | Fresh-response re-id changes the attribution identity of a real executed result | low | — | No functional change (the call executes either way) — cosmetic |
| R5 | `.id` instability breaks determinism | high | low | `.id` stable across round-trips; M3 pins determinism; U5 + R5 round-trip pins |
| R6 | Gateways MORE lenient than MiniMax | low | — | Re-id is harmless |
| R7 | Probe cost (+1 leg on an existing O(n) pass) | low | — | Probe-perf pins stay GREEN |
| R8 | W2 no-healable predicate mislabels a re-id-only heal | medium | medium | F12 + M16 |
| R9 | Re-id applied but never persisted | high | medium | Six hop sites enumerated; each has a mutation row; SC4 restated **CONDITIONALLY**; two no-hop sites disclosed |
| R10 | Version bump breaks `tests/test_api.py:227` | medium | high if forgotten | Five files, one commit; scoped `tests/test_api.py` run |
| R11 | Staged release cut on a burned/wrong slot | medium | low | Slot derived LIVE; never re-cut a pushed tag |
| R12 | 12 GiB stage disk gate refuses the stage | medium | medium | Gate already ships; exit 78 is a documented HOLD; **the bypass is NOT pre-authorized** |
| **R13** | **Pre-existing stale-sentinel `ValueError` on the CLE→C2 path (B8)** | high | unknown (no live evidence) | **Pin it (M29)** exercising CLE → compaction → C2 under the lane's hops. If the pin shows THIS lane triggers it ⇒ fix in-lane; otherwise record as a separate pre-existing defect. **No change to the pre-existing CLE/C2 code in this lane** (D-E) |
| **R14** | Classifier family over-matches and burns one full provider call per unhealable body | low | medium | R3 deliberately excludes args/schema bodies; the heal-once contract bounds it to one retry then a loud reraise; SW2 disables the family |
| **R15** | Harvest WARN leaks tool arguments or secrets into logs | medium | medium | ≤300 chars, **no args**, secret-shaped tokens redacted, sha256 prefix only; pinned by M28 |
| **R16** | **The W5 belt's `ValueError` escapes unclassified** at the three invoke sites outside the classified wrapper (`graph.py:11167`, `:11579`, `:11622`) | low | low (unreachable by design — W5 removed the only known emptying path) | Accepted by design (G3): the belt is a loud tripwire, not a recovery path — a new emptying path fails loudly instead of shipping `invoke([])` to the provider |

## 8. Success criteria

- **SC1 (v3 — TRUTHFUL invariant, enforced-where).** **Terminology: "falsy" = `''` or `None` only — a whitespace-only id (e.g. `" "`) is TRUTHY and therefore out of this lane's scope.** (i) **Persisted history:** every declared id in the LLM-bound payload is non-empty, and for ids the pre-step minted, exactly one `ToolMessage` answers it in the adjacent block — enforced at the choke point, gated by SW1. (ii) **Fresh response:** falsy ids are re-id'd and within-message duplicates are separated at the commit boundary (`:11736` admits both fields) — enforced by W4, gated by SW1. (iii) **Deliberately NOT enforced:** within-message unique declarations on persisted history (Shape B keeps declaring an id twice) and duplicate-TMs-in-one-block (H3 dropped). The invariant statement is exactly this matrix — no more. **(iii) is a PARTIAL disclosure, not a clean bill: within-message uniqueness and duplicate-TM blocks are NOT enforced on the persisted history, H3 was dropped, and the classifier family R1 makes the Shape-B shape loud — but it does not fix it.**
- **SC2 (fails-at-base).** The P4 test is RED at base `f7149382f` for the exact reason "an empty declared id reached the outgoing payload" and GREEN at the tip.
- **SC3 (no wire poison).** A wire-shape assertion over the healed payload (`langchain_openai`'s `_convert_message_to_dict`) shows **zero** empty ids in the declared `tool_calls` array and **zero** empty `tool_call_id`s on `tool` messages — **and exactly one result per declared id** (B7).
- **SC4 (persistence — v2 CONDITIONAL).** *When compaction preserves the phantom's message id*, one dispatch fixes the persisted declaration in place (upsert by `.id`, position preserved) and the second heal's report is empty. *When compaction summarized the phantom away*, the C2 upsert **appends** the healed original at the channel tail — explicitly permitted, and the wire stays clean. *When compaction introduces a new falsy entry*, it **WIRE-converges** on the next dispatch (the post-compaction pre-heal path at `:11243` has no hop — U9 — so channel convergence is NOT claimed; only the wire stays clean). For **mid-history** phantoms the second heal's report is **never empty today** (the persisted stub is non-adjacent at the channel end, so the probe re-flags) — B7's move-not-mint keeps the wire clean in that steady state; convergence of the *channel* is NOT claimed. Two heal sites have **no** hop at all (I5 `:3919`, post-compaction pre-heal `:11243`) and are not claimed to persist by their own arms.
- **SC5 (mutation-proof).** Every guard in the matrix has a row; every row's mutation produces RED for the exact stated reason; restore verified byte-identically (sha256 printed and compared; abort on mismatch).
- **SC6 (gate).** Tier 2 whole-tree dual-side: net-new FAILED/ERROR set **EMPTY** (`comm -13` = ∅), fixed set reported, both digests with `(form, sha)` — run with **both switches ON**, plus a scoped **OFF leg** proving §6.1's "what OFF restores".
- **SC7 (release).** Staged release at `releases/<VERSION>/`, 4-way sha equal, `rollback_safe=true source=explicit=true` with an EMPTY tag-to-tag migration delta, **no promote**.
- **SC8 (v3 wording, D50-qualified).** Exactly as stated in §6.1's closing paragraph — with both switches OFF the control flow and the payload are byte-identical to HEAD, the disclosed OFF-state diff list being COMPLETE (Y2, v2 — five items + N4, each labelled bug-fix or diagnostic, none of them gated): payload (1) arm-(b) pairing-stub collapse [bug fix] and (2) arm-(a) `_kept_pairing` keeping an `invalid_tool_calls`-sourced stub via the both-fields `_channel_ai_tc_ids` (`graph.py:12097`) [benign bug fix]; log (3) the ungated F29 harvest WARN (an intentional additive diagnostic on the gateway-reject path; its never-raising extraction ladder runs UNCONDITIONALLY to feed it — the SW2 OFF story is identical across T3.2, D21, §3b, T3.3, §6.1 F28+F29 and T-14/T5.13) [diagnostic] and (4) its redaction body (`llm_error_classifier.py:643`) [diagnostic]; boot (5) the INFO line printing the resolved bool (`config.py:11754-11759`) [diagnostic]; plus N4's fail-loud on a MALFORMED SW2 value (boot-resolved — a booted daemon never reaches it). Any other diff is a regression.
        — **the OFF-state diff list is COMPLETE per `decisions.md` §11 (Y2: five observable diffs — payload ×2, log ×2, boot ×1 — plus N4's fail-loud,
        each labelled bug-fix or diagnostic, none gated)**.
- **SC9 (no collateral).** The `:1217` pin, the two `removed_duplicate_indices == []` pins, the non-transient pin (`test_tool_pairing_original_symptom.py:574-577`), the four canonical-literal pins, the probe-perf pins, and the compaction ↔ validator pin (`test_compaction.py:5523`) all stay GREEN.
- **SC10 (classifier reachability).** A replay on the **observed exception class** (bare `openai.APIError` with `body={"error":{…}}`) raises `ToolPairingInvalidError`, fires W2 heal-once, re-invokes exactly once, and re-raises on a second failure.

## 9. CONSTRAINTS — verbatim (implementer and tester inherit these)

- Core daemon code that EVERY agent turn depends on — a wrong fix breaks the whole fleet.
- Do NOT touch the proxy repo / Go code (parallel lane owns the response-path corruption ORIGIN; this lane owns the replay / 400 compounding).
- Do not run a bare `env`; never print credential values (name + sha256 prefix only). Beware: a `#` comment inside a backslash-continued command splits it.
- Test scripts must never resolve live-shaped (HOME-derived install) paths — mktemp FAKE_HOME + escape guard.
- Frozen-binary boot smokes from daemon-child shells MUST pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly.
- Staged release only (bump + tag + stage per project convention — read POK/history for the exact procedure and the 12 GiB disk headroom gate); NO live promote; the Emperor's ceremony owns the flip.
- Report anything you could not verify rather than manufacturing a conclusion.

**POK / critical-note quotes carried verbatim** (`research/gates-release-conventions.md` §6): the boot-sweep pin ("`env -u` on it strips the ambient guard and the sweep KILLS LIVE processes. PIN =0 EXPLICITLY."); "⛔ `env -u POSTGRES_*` silently unsets NOTHING (bash does not glob env names) — scrub env vars one-by-one"; "⛔ A `#` comment inside a backslash-continued command SPLITS it — … bare `env` prints the WHOLE ENVIRONMENT"; "⛔ Test scripts must NEVER resolve live-shaped paths (HOME-derived install dirs) — fence via mktemp FAKE_HOME + escape guard"; credential printing ("Grep only ENSEMBLE_SELF_ENV, POSTGRES_DB, POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER; report secrets as a sha256 prefix"); ref contention (claim the ref on the BOARD, ONE lander, re-read and ASSERT the tip immediately before the tag); "Never re-cut a pushed tag. A brief's version slot is NOT a reservation … a burned slot is cured by a NEW slot."; "origin/latest f7149382f already ships _stage_disk_headroom_gate (12 GiB, exit 78, ENSEMBLE_STAGE_ALLOW_LOW_DISK) in stage.sh+lib.sh; … do not add a second stage disk gate."

## 10. Seams NOT confirmed (v2 — including the architect's §9)

**Carried from `semantics-decision.md` (U1–U8):** **U1** gateway acceptance of a synthetic non-empty id → **P0's canary, FIRST task**; **U2** exact provider literals → **"NOT OBTAINED"** recorded in P0 (zero hits across six daemon log files, Dec 15–16 window), strings ship **PROVISIONAL**; **U3** live incident shape A vs B; **U4** streaming aggregation path (the live `OPENAI_STREAMING` value was NOT read — `.env` constraint; the bare-`APIError` log line is the indirect proof streaming is on); **U5** `add_messages` replace-preserves-position → pinned (F22); **U6** ToolNode zero-call behaviour (moot under (c)); **U7** `""`⇄`""` pairing (moot); **U8** `additional_kwargs` wire-inertness for the forensic marker → pinned if the marker ships.

**v2 plan-anchored (from the architect's §9 + this revision's reads):**
- **U9 (v2, corrected)** — **TWO** heal sites have no persistence hop: I5 `graph.py:3919-3928` **and** the post-compaction pre-heal `:11243-11256` (both log-only). v1 named only the latter and wrongly claimed `:10789` "same channel objects" survives into the CLE handler — `:10789` is in the try body and `:11243` in the `except ContextLengthExceededError` handler (`:10930`), and the handler rebuilds its payload from `aget_state` (`:10945-10946`, `:11151-11152`) as **fresh copies**.
- **U15** — the gateway's **validation order** (pairing vs id-format) is not determinable from a four-body corpus.
- **U16** — whether the fleet's live `OPENAI_STREAMING` is `true` (the log line is the indirect proof; `.env` was not read).
- **U17** — the live occurrence of the **stale-sentinel `ValueError`** (B8): mechanism verified in code + pinned venv, no runtime evidence.
- **U18** — **runtime reducer behaviour** for in-place-mutated messages (A-M11's redundancy hypothesis): nothing executed under the read-only mandate; verified by the F22 round-trip pin, never assumed.
- **U19** — whether a persisted partner-synth can precede a real TM with the same `tool_call_id` in one block (H3's keep-first premise): **unproven**, which is part of why H3 is out of the lane.
- **U20** — whether the surgery's hoisted messages carry fresh ids (the exact predicate for arm (a)'s message-id filter).
- **U21** — B8's second variant: whether the CLE path's seam write can drop a heal-removed id from the summarised span.
- **U22** — the checkpoint-blob id-padding routine mentioned in the brief: **no such routine located** in this worktree.
- **U23 (v3 — known non-covered channel)** — the **`ValueError` 200-body channel** (`daemon/llm_error_classifier.py:1087-1106`): a proxy error dict or a zero-chunk SSE stream parses into a `ValueError`, which is pattern-matched into a retryable shape. This lane adds **no** pairing check there: the channel is **KNOWN NON-COVERED** by the family and by the harvest — a pairing body arriving on it stays unpaired. Out of this lane's fence; recorded here so no implementer assumes the family covers every error channel.
- **U24 (v3 — known limitation, disclosed)** — the **400 channel** (`llm_error_classifier.py:1003`, inside `except openai.BadRequestError` `:990`) keeps the four pinned literals **byte-unchanged** and does **NOT** gain the normalized family (F3): a 400-channel body carrying one of the three NEW literals stays **terminal** (no `ToolPairingInvalidError`, no W2 heal-once). Disclosed in the release notes (phase6 T6.13 + gate-and-release §3.9) and deferred as a follow-up.

## 11. Plan-contract compliance (self-check)

| Rule | How this plan satisfies it |
|---|---|
| Single-ownership | §6 asserts hunk granularity; arms (a)/(b)/(c) are split into F13a/F13b/F13c so no row overlaps another |
| Symbol-creation ordering | P1 creates `rewritten_messages`, the helper, SW1; P2 consumes them and creates the W4/arm work; P3 creates the family/channel/ SW2; P4 consumes P1-P3; P5 consumes P4; P6 consumes P5 |
| Body authoritative, ledgers mirror character-identically | `decisions.md` and `test-plan.md` rows mirror this body; where they differ, the BODY wins |
| Closure on pasteable grep evidence | Every phase's exit criteria are commands, not prose |
| Assert the RELATION, not the number | Ownership = a range-overlap relation; the gate verdict = a SET comparison (`comm -13` ∅); determinism = "same input ⇒ same id", never a pinned literal |
| Producer-before-consumer | P0's canary + base measurement gate P1..P6; P5's gate consumes P4's artifacts |
| Every test id and pin id has a phase home | `test-plan.md` §2/§3 carry the owner per row; zero hits is an orphan |
| No "the architect says X" | The ruling is **folded** into the hunks, gates and ACs; provenance appears only in `decisions.md` |
