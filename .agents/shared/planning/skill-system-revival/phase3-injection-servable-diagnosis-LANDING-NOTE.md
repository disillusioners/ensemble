# Landing note - phase-3 injection-servable-diagnosis.md

**Landed:** 2026-12-24T04:21:39Z - **Diagnosis commit:** `6b78ad399ef0d30fc98fe3d6bbba21f2d85d6dc5` on `feature/skill-injection-servable-diagnosis` - **Diagnosis base:** `e1c673d8c7bef80288977cb9ae61fcab14a6de02` (origin/latest, 2026-12-01) - **Reviewer pass rendered at:** `4cff953effb9d8d7b840fe2e56b468882ae2258a` (origin/latest, 2026-12-23T18:42Z) - **Landing tip (origin/latest at push):** `be79a1200ec03423ccd3cdb8fe53dd1bf369a28e` (+2 commits / 33 files vs the reviewer tip, the satellites roll-repair vehicle v0.32.141; none of the 14 anchor-bearing files changed, so every anchor and verdict below transfers unchanged) - **Diagnosis blob:** `5443b6a70359d982a3d20dba3c46bb04cb8c1fd4`, landed byte-identical, NOT edited.

This note sits BESIDE the diagnosis, never in place of it. The diagnosis is a record of what was measured on 2026-12-01; everything below is what changed between that measurement and the landing, so a reader at the trunk tip is not misled.

## Owner and provenance
- Author lane: daily skill-system watch #22 - read-only diagnosis lane (2026-12-01 ~22:14Z to 2026-12-02 01:39Z), leader instance `55767ef5`; committed by `giter <giter@ensemble.local>` (reflog: branch created from origin/latest 2026-12-01 22:44:55Z -> `8200158a8` -> amended to `6b78ad399` 2026-12-02 01:39:17Z).
- Linked items cited inside the doc: PM `ENSEMBLE-27` (L508, L635), board `wi-942c1844` (L647), job `2b1717e4` (L426).
- Branch state at landing: the local tip had drifted to `5e4ef58de` - a FOREIGN non-docs commit (`fix(tests): promptver teardown ...`) committed into this branch's worktree by the promptver-teardown lane on 2026-12-04; patch-id-identical to `31baef832`, already in origin/latest via `3a913ccec`. It was NOT landed (anomaly `86101752`). The local branch was left untouched; the branch has no remote ref.
- Consumer: the delivery lane (job `e54a653a`) cites `6b78ad399` by sha; this landing makes that sha an ancestor of origin/latest.

## Verification at the trunk tip (independent reviewer: LAND-READY-WITH-NOTES)
| Claim in the doc | Verdict at `4cff953effb9d8d7b840fe2e56b468882ae2258a` (identical at the landing tip) | Tip anchor |
|---|---|---|
| `skill_injection_service.py:808` = `inject_explicit_skill`, the carrier, no `is_active` guard | Anchor HOLDS; semantics SUPERSEDED - the body now gates at `:953` -> `_gate_explicit_servability` (`:1010`) | `skill_injection_service.py:808`, `:953`, `:1010` |
| `instance_messaging.py:5059-5062` call site, no guard | MOVED -> `:5563`; still no guard at the call site (the guard now lives inside the carrier) | `instance_messaging.py:5563` |
| `_filter_stale_candidates:569` | HOLDS - sole call `:500` (auto-search belt); routes servability via `_is_servable_skill` `:635` | `skill_injection_service.py:569`, `:500` |
| `_is_servable_skill:649` | Anchor HOLDS; predicate REPLACED - delegates to `repository.py:263 is_servable_skill` (`NOT is_active-falsy AND status in SERVING_STATUSES`, `:255`) | `skill_injection_service.py:649`, `repository.py:255/:263` |
| `skill_lineage_head.py` `resolve_lineage_head:366`, `resolve_head_for_name:417`, `check_injected_skill_staleness:478` | HOLDS (exact). The module post-dates the doc; the doc cites it zero times | `skill_lineage_head.py:366/:417/:478` |

**Central mechanism.** The doc's headline - the explicit `<meta>` load_skill path is belt-less and serves a deactivated row - was TRUE at the base (zero activeness checks in `:639-823`; belt predicate `is_active is False`-only at `:595`; one belt call site). It is CLOSED at the tip: `cb4464c0c` (2026-12-02 09:48Z) introduced the shared predicate and `_gate_explicit_servability`; `b7f7c95ef` (09:52Z) made the A/B routable set `SERVING_STATUSES`-aware; `891e00cc8` (14:21Z) closed the auto-load bypass (`context_messages.py:2206`, `skill_clone_service.py:474`). The diagnosis is a faithful PRE-FIX capture. Superseding write-up: `.agents/shared/planning/sonic-team/skill-delivery-truth/HANDOFF.md` (`:56` "S1 is closed at every injection serving path"; `:149` same population).

## Line-reference drift (doc base -> tip)
`skill_injection_service.py` carrier body `:639-823` -> `:808-1009` - `_filter_stale_candidates` `:513` -> `:569`, call `:444` -> `:500` - `_is_servable_skill` `:579` -> `:649`, predicate `:595` replaced - `instance_messaging.py` call site `:5059-5062` -> `:5563` - `skill_job_dispatcher.py` F3 template `:1007-1012` -> `:1158-1163` (wording verbatim) - `routers/skills.py:537-540` -> `:558-560` - `project_skill_source/model.py:67` -> `:60` - `repository.py` `get_by_name` `:251-278` -> `:634-666` (still no `is_active`, still `generation=0`) - `context_messages.py` auto-load `:1917-1921` -> `:2071` (call) / `:2206` (new guard) - `_refresh_from_template_sync` -> `:531` - A/B router -> `:1383, :1388-1399, :1412-1421, :1426` - `update_feedback` -> `:2053` - `select_canonical_variant` -> `skill_lineage_head.py:110-136` (byte-identical). Unchanged: `skill_store_service.py:408`, `skill_tools.py:988`, `skill_metrics_service.py:1317/:1321`, `skill_capture_observability.py:754`. Not re-derived: `instance_messaging.py:4338-4346`, `skill_clone_service.py:180-184/:201-212`.

## Reading cautions (doc defects, recorded here - not fixed in place)
- **W1** Headline superseded at tip (`:16, :17, :38, :55, :75, :602`) - read as the 2026-12-01 state; see "Central mechanism".
- **W2** The section A1 "proof of absence" receipt (`:17`, `:38`) is UNFALSIFIABLE as written: its grep pattern matches neither `is_active` nor `_is_servable`, so it cannot see `_gate_explicit_servability`. Do NOT re-run it as a tip check - it reproduces a misleading answer.
- **W3** `:32` says "five body-entry paths" but `:36-42` lists seven rows.
- **W4** `:586` section H "auto-load does not filter - REFUTED at this tip" is itself refuted at the trunk tip (closed by `891e00cc8`).
- **W5** All code anchors are base-relative (disclosed at `:6` / `:655`); use the drift table above.
- **W7** The DB census (section D2-D4, section H window) is a 2026-12-01 snapshot - not re-measured for this landing; read as dated figures.

## Still-open residue worth preserving (not closed by the fix wave)
G3 (`servable_head` = 0 hits at tip) - G5 (`skill_list` `limit=100`) - G7 (`search_bm25` corpus has no `is_active` filter) - I.11 (hard-coded anomaly attribution, untested) - I.4 (A/B unchecked returns) - a doc-defect the doc missed: `skill_tools.py:974` also claims `status="active"`. New asymmetry observed at tip: `skill_job_dispatcher.py` imports the shared predicate 0 times - F3 still admits `is_active=TRUE, status='inactive'` rows that every serving path now refuses (follow-up, outside this landing).

## Gate applied
House docs-only gate `doc-only-commit-lane-proof-bundle` (a)-(h) + `landing-gate-tip-moved-divergence-report`: one doc file per commit, `git diff --name-only <parent>..HEAD -- daemon/ scripts/ tests/ test/` EMPTY, blob pinned, no tag/release; the clean-lane leg was satisfied by a throwaway clone (no worktree, per commission). Tester leg not required (docs-only, no registered pack; `post-merge-verification-gate` not binding). No CHANGELOG entry (docs-only). Reviewer: light pass, independent claim verification (20/20 probe anchors confirmed). Tip moved between review and landing (4cff953e -> be79a1200); divergence recorded per `landing-gate-tip-moved-divergence-report`: non-material, no anchor-bearing file changed (git diff --name-only empty for all 14 cited files).
