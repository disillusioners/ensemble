# HANDOFF-v2 — the ADAPTIVE dev team, the POLICY-ONLY retirement of the expert team, and the loop's recorded terminal state

- lane: sonic-developer (adaptive-team commission; this is the FUNDED FIX PASS after `REVIEW: NEEDS-REVISION` (verdict 59aafe46, tree 0bc36c480)).
- commission base: `f9552a29c5d8300e8818a69663c2f7e68883867b`; the branch also carries this lane's previous tip `0bc36c480` and the tester's wave-evidence commit `32c6d4167` (anchored from a DETACHED HEAD — see the receipt note below).
- integration branch: `sonic/adaptive-fix`; the pushed tip is the commit that carries this HANDOFF (exact sha in the report to sonic-leader).
- commits (oldest first): `32c6d4167` wave evidence (anchored) → `9a01818ef` B1 loop contract + guard + pins → `d79622744` B1 bounce (legal ESCALATED accepted) → `e6c5e3c18` C artifact hygiene + RED-LISTS → `81d026f77` D composed prompt set (B2) + N2/N3 + dispatcher map → `f4d767023` + `5cbf9c06c` F/F2 row-position re-pins → `822e64583` A mechanical-gate withdrawal → `8b80e6d37` D bounce (grant ordering) → `689e615aa` E real loop re-run evidence → `b62366811` G blueprint-scope count re-pin → `1166c4b3a` H guard bridge + registered leg → `5ac87a274` C RED-LISTS refresh → this HANDOFF.
- nothing was tagged, staged, promoted or restarted; no live install was touched; no `.env`/credential was read or written.

## Files touched across modules

- **WAVE EVIDENCE (anchored, `32c6d4167`)** — the tester's commit, recovered from a DETACHED HEAD in the shared tree before any edit: `.agents/tester/RESULTS/sonic-adaptive-team-results.md`. It records the leg as it existed at tip `0bc36c480` and is SUPERSEDED by the Emperor's retraction; it is retained as the dated record of that leg.
- **A — mechanical-gate withdrawal (`822e64583`)**: the withdrawn gate module under `daemon/services/` (DELETED), `daemon/tools/instance.py`, `daemon/tools/job_queue.py`, `daemon/services/settings_service.py` (all three restored BYTE-IDENTICAL to base `f9552a29c`), `tests/test_settings_resolution.py` (managed-key census back to 45), the withdrawn gate's pin suite under `tests/unit/` (DELETED).
- **B1 — loop contract, guard, pins (`9a01818ef`, bounce `d79622744`)**: `agents/adaptive-leader/{rule.md,workflow.md}`, `agents/adaptive-planner/rule.md`, `agents/adaptive-reviewer/rule.md`, `daemon/services/adaptive_loop_guard.py` (NEW), `tests/unit/test_adaptive_loop_guard.py` (NEW), `tests/unit/agents/test_adaptive_team.py`, `agents/.prompt-artifacts.sha256`, `.agents/tester/PACKS.md`, `loop-terminal-state-{dispositioned,escalated,illegal-proceed}.json` + `loop-terminal-state-fixtures.md`.
- **C — artifact hygiene + red lists (`e6c5e3c18`, refresh `5ac87a274`)**: `plan-v1.md`, `plan-v2.md`, `verdict-cycle1.md`, `verdict-cycle2.md`, `RED-LISTS.md` (NEW), `.agents/tester/RESULTS/sonic-adaptive-team-results.md` (banner only).
- **D — composed prompt set, B2 (`81d026f77`, bounce `8b80e6d37`)**: `agents/ari/{soul.md,user.md,tools_note.md,workflow.md}`, `agents/jober/{rule.md,workflow.md}`, `agents/project-manager/{soul.md,rule.md,workflow.md,tools_note.md,meta.json}`, `agents/adaptive-{leader,planner,reviewer}/meta.json`, `agents/.prompt-artifacts.sha256`, `tests/test_chart_image_delivery_e2e.py`, `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/test_anomaly_report_grant_pins.py`, `tests/unit/test_project_manager_agent.py`, `DISPATCHER-MAP.md` (NEW).
- **E — real loop re-run evidence (`689e615aa`)**: `loop-terminal-state-recorded.json`, `loop-rerun.md`.
- **F/F2 — row-position re-pins (`f4d767023`, `5cbf9c06c`)**: `tests/unit/test_ari_tools_note_budget.py`, `tests/unit/test_stage_tree_lifecycle_docs.py`.
- **G — receiver-count re-pin (`b62366811`)**: `tests/unit/test_blueprint_scope.py`.
- **H — guard bridge + registered leg (`1166c4b3a`)**: `daemon/services/adaptive_loop_guard.py`, `tests/unit/test_adaptive_loop_guard.py`, `agents/adaptive-leader/{rule.md,workflow.md}`, `agents/.prompt-artifacts.sha256`, `.agents/tester/PACKS.md` (that block only), `test/packs/adaptive_loop_guard_bridge_test.sh` (NEW).
- **DEVELOPER**: this HANDOFF.

## What changed

1. **The mechanical expert-team dispatch gate is WITHDRAWN — completely.** The Emperor ruled on 2026-12-25: *"You don't have to ensure the user turn to allow call expert team. This feature just made system more complicated. Write the policy in your prompt file is good enough."* The gate module, its four enforcement sites, its managed key and its pin suite are gone; `instance.py`, `job_queue.py` and `settings_service.py` are byte-identical to base again; the managed-key census is back to 45. The retirement of the expert team is now **POLICY ONLY**.
2. **The policy is now carried by the COMPOSED prompt set, and the composed set agrees with itself.** Ari's `rule.md` was already correct; `soul.md` (loaded first, and the file that used to say "project work always goes to Leader" and hand out `job_create(agent_id="leader")`), `user.md`, `tools_note.md` and `workflow.md` (the un-annotated `job_create(leader, watch=True)` diagrams and `Agent: leader` blocks) were rewritten to: routine project work → `sonic-leader`; big/complicated → `adaptive-leader`; the expert team → MANUAL-ONLY, invoked only when the Emperor explicitly names it (the one annotated expert example is kept). A sonic HANDOVER REPORT targets `adaptive-leader`. Ari's terminology principle is intact (the word "Plane" stays in exactly one place).
3. **Every other prompt-level dispatcher was re-pointed or narrowed.** jober's unspecified-agent default → `adaptive-leader`, with the reason recorded in the prompt (the adaptive leader triages at the door instead of the jober guessing a lane). PM's Cardinal #2 became "PM does NOT dispatch implementation work" per the Emperor's ruling that PM becomes purely manage-plane/ticket and spawns no leader variant (sonic, adaptive or expert); PM's `team_members` dropped `leader` and admits nothing, keeping `worker` for operational plane sync; the `pm_leader_instances` registry key was left in place for its live rows with only the prose adjusted. The full map is committed as `DISPATCHER-MAP.md`.
4. **The loop can no longer end as "unapproved plan, proceeded anyway".** The leader's contract now has three recorded terminal states — `APPROVED` (approved, no open objections) / `DISPOSITIONED` (every objection dispositioned one by one — folded / accepted-as-is / rejected-with-a-reason — with the open-objection count recorded) / `ESCALATED` (the cap reached with ≥1 objection still OPEN: escalate to the Emperor/front door and DO NOT ship). The 2-cycle cap is a CONVERGENCE RULE, not a licence to ship; `REJECT` opens a cycle while cycles remain and is ESCALATED at the cap. The leader's report must carry `loop-terminal-state: <STATE>` and `open-objections: N`.
5. **The guard is mechanical, wired and cross-checking.** `daemon/services/adaptive_loop_guard.py` parses a recorded terminal state, counts open objections, refuses a proceed/ship claim when one is open, and (new) `evaluate_report_against_state` reads the leader's report lines and cross-checks them against the recorded artifact, failing closed on a missing line, a state disagreement, an open-count disagreement, an approved-with-open state, or a proceed claim with an open objection. It has no kill-switch and no feature flag — removable only by edit, and the pin suite goes RED if it is. The registered `adaptive_loop_guard` leg (with the hermetic pack `test/packs/adaptive_loop_guard_bridge_test.sh`) now runs the guard decisions AND the report/artifact cross-check.
6. **The loop was re-run for real on the shipped tree, with the real leader driving.** A dev daemon booted from the worktree (scratch SQLite DB, port 9802, real model, import path proven inside the worktree) ran `adaptive-leader`, which spawned `adaptive-planner` and `adaptive-reviewer` itself (the operator did not dispatch them). Cycle 1: REVISE with 9 objections → all dispositioned → plan v2 → cycle 2: REVISE with 1 objection → dispositioned. **Recorded terminal state: `DISPOSITIONED`, 0 open objections**; the leader's report carried both required lines; the guard accepts the recorded state as well-formed (`may_proceed=true`, nothing claimed). The leader itself raised 15 design findings, dispositioned every one, and reported a mid-run anomaly (the three adaptive `meta.json` files changed bytes under it — the D bounce landing mid-run, identical semantics) through `report_anomaly`.
7. **Pins moved deliberately, never loosened.** Baseline rows 225→237 (×5), duty count 57→60 / 55→58, grant pins 55→58 and 54→57, managed keys 45 (restored), the ari tools_note manifest ROW 32→44 (two pins), the blueprint-scope receiver population 53→56, `EXPECTED_BASELINE_ROWS` 237 in both places, `GRANT_POST_TAIL` back to its original eight, the ari/PM seal rows re-pinned with the house comment. Three net-new reds that this pass introduced were found BY MEASUREMENT and fixed before the push: the grant ordering (the three new metas now carry `pok` immediately before `nest-report`, `nest-report` last), the two row-position pins, and the receiver count.

## What is UNTESTED

- **The loop did not reach APPROVED.** It closed honestly at the cap as `DISPOSITIONED` with **0 open objections** — a legitimate recorded terminal state under the contract, but not approval. Two cycles did not converge to approval for this class of work (the reviewer's cycle-2 verdict was still REVISE). The bound stays at 2: it may only be raised on a SECOND shipped-tree data point, and a re-run is never a licence to ship unapproved.
- **The guard cannot block the leader's turn, because there is no daemon action to block.** The adaptive team's flow is prompt-driven; "proceed" is an LLM decision inside a turn. The enforcement point is therefore the RECORDED ARTIFACT plus the registered gate leg (the guard refuses a proceed/ship claim recorded against an open objection, and the bridge refuses a report that disagrees with the artifact). No daemon path invokes the guard at runtime — that is the honest residual of the withdrawn design, not a hidden gap.
- **The bridge's mutation coverage is partial**: the state-disagreement and open-count-disagreement branches were mutation-tested (each ⇒ RED ⇒ restored ⇒ green); not every fail-closed branch carries its own mutant.
- **No live exercise of the new team.** The production daemon cannot see `agents/adaptive-*` until a release is cut and promoted (no promote in this pass), so the team's behaviour in the live daemon is untested by construction.
- **Live DB rows were never read** (no DB access): whether any live schedule row depends on the retired team's prompt-level default is unverified. The in-repo standing-flow check (daemon/services, migration seeds, `agents/**`) found none.
- **The jober/PM narrowing is partial by design**: the Emperor's deletion of the jober agent and the full narrowing of PM's charter are a SEPARATE commission landing AFTER this tip and will supersede this tip's jober/PM edits.
- The previous HANDOFF's rows about the council seam, the REST ingress path and the durable-audit ledger are **VOID**: they described the withdrawn mechanical gate, which no longer exists. There is nothing left to enforce and therefore nothing to audit there.

## Known risks

- **The retirement is prompt-only — nothing enforces it.** The composed set is now coherent, but a model that ignores it can still dispatch the retired team. The Emperor accepted this trade explicitly ("write the policy in your prompt file is good enough"); the cost is real and is stated here rather than hidden behind a gate that was withdrawn.
- **PM's `team_members` edit is an EXPECTED TRANSIENT.** Dropping `leader` closes the last structural route by which another agent could reach the retired team, but the later jober/PM commission will rewrite PM's charter again. The files touched here: `agents/project-manager/{soul.md,rule.md,workflow.md,tools_note.md,meta.json}` and `agents/jober/{rule.md,workflow.md}`.
- **The dated historical records still name the withdrawn design** (`plan-v1.md`, `verdict-cycle1.md`, `verdict-cycle2.md`, the tester's RESULTS file) — each carries a dated banner saying it describes what existed at a past tip. The LIVING plan (`plan-v2.md`) has no such references and now states the shipped truth (Part 1 withdrawn with the Emperor's words quoted, the contradicted routing invariant deleted, the pre-reconciliation line relabelled, the loop described with its recorded terminal states).
- **26 pre-existing reds remain** (the house's base reds: 21 `spawn_team_members` environment reds, 3 pok-grant, 1 prompt-artifact-guard, 1 report-integrity) — unchanged in identity against base. This pass FIXES 3 base reds.
- **Prompt cost** (measured on the final tree, cl100k): `adaptive-planner` system 958 / tools 5 152 / per-call **12 766** · `adaptive-reviewer` 1 020 / 8 678 / **16 354** · `adaptive-leader` 2 225 / 7 768 / **16 649** · for comparison `sonic-leader` 12 221 / 10 128 / **29 005**. Model tiers and why: `adaptive-leader` = **agentic** (routing, triage and adjudication — the same tier as its sonic peers); `adaptive-planner` = **coding** (the house's code-reasoning tier — a quick/coding-lite tier cannot hold a multi-file architecture plan); `adaptive-reviewer` = **agentic** (judgement plus council convocation). The savings come from FEWER calls (2-cycle cap, one council round), never from a weaker tier.
- **FC9**: PASS — leader −7 313 (−29.7 %), developer −6 000 (−30.3 %), reviewer −7 211 (−32.7 %), tester −7 553 (−31.2 %) schema tokens versus the baseline snapshot; prompt-text work only.
- **The shared worktree is the front door's**, not this lane's creation; it was used, not closed.

## How to verify

```
# 1. the retirement is POLICY-ONLY — the mechanical gate is gone
ls daemon/services/expert_team_*.py                                      # must NOT exist
git diff f9552a29c -- daemon/tools/instance.py daemon/tools/job_queue.py daemon/services/settings_service.py   # must be EMPTY
grep -rniE "expert[-_]team[-_](fence|user)" -- daemon/ tests/ test/packs/ agents/ .agents/tester/   # must be EMPTY
grep -n "assert len(MANAGED_KEYS) ==" tests/test_settings_resolution.py    # 45

# 2. the composed prompt set agrees with the policy
grep -rn "adaptive-leader\|sonic-leader\|MANUAL-ONLY" agents/ari/{soul,user,tools_note,workflow,rule}.md | head -40
pytest -q tests/unit/test_ari_pm_terminology_pins.py tests/unit/test_pok_grant_pins.py tests/unit/agents/test_adaptive_team.py

# 3. the loop's terminal state + the mechanical guard (34 pins + the registered leg)
pytest -q tests/unit/test_adaptive_loop_guard.py tests/unit/agents/test_adaptive_team.py     # 34 passed
bash test/packs/adaptive_loop_guard_bridge_test.sh                                            # RESULT: PASS (+ shipped-evidence cross-check AGREE)
python3 daemon/services/adaptive_loop_guard.py --help 2>/dev/null || true                      # the CLI the pack drives

# 4. the recorded terminal state of the real run
cat .agents/shared/planning/sonic-team/adaptive-team/loop-terminal-state-recorded.json   # DISPOSITIONED, 0 open, proceeded=false
grep -n "loop-terminal-state:\|open-objections:" .agents/shared/planning/sonic-team/adaptive-team/loop-rerun.md

# 5. the base-vs-tip red lists (committed, not a claim)
cat .agents/shared/planning/sonic-team/adaptive-team/RED-LISTS.md                        # base 29 F / tip 26 F / net-new EMPTY

# 6. the baseline + seals + FC9
python3 scripts/protection/generate_prompt_artifact_baseline.py --check                     # OK — 237
pytest -q tests/unit/test_phase0_fc9_baseline.py
PYTHONPATH=$PWD python3 tests/benchmarks/measure_tokens.py --current                        # FC9: PASS
```

## Bash-raises used

none — no command in this lane exceeded the 600 s default budget. The FC9 and injected-context measurements ran as background `proc` jobs; the base-vs-tip pytest comparison ran twice (≈100 s per side) with the base side produced by a tree-free `git archive` export under the house scratch root (no second worktree, no stash, no gc/prune) and deleted afterwards (~453 MB reclaimed).

## Complexity self-assessment

**Verdict: HIGH (carried over from the commission), and this fix pass inherits it.** Six coupled surfaces had to change coherently in one tree: a mechanical gate withdrawn to byte-identical base; a six-file prompt rewrite across three agents plus the front door's composed set; a new guard module with a bridge, 34 pins and a registered pack; a real daemon re-run; a pin census moving in seven places; and a dated-record hygiene sweep. **Override**: sonic-leader's commission text (2026-12-25) forbids a handover on this commission — the Emperor has retired the expert team and this commission IS the replacement ("If it is heavy, decompose narrower and proceed — do not pause for a handover") — and the later scope extension (the review verdict's B1/B2 plus N1/N2/N3) was an explicit, funded extension of the SAME pass, not a second attempt. The original HIGH verdict is kept visible rather than softened; no gate was weakened and no pin was loosened to go green.
