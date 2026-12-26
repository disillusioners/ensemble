# HANDOFF-v2 — the ADAPTIVE dev team + the expert team retired to manual-only

- lane: sonic-developer (commission from sonic-leader, STANDARD path), commission "build the new ADAPTIVE dev team and retire the expert team to manual-only", 2026-12-25/26.
- lane base sha: `f9552a29c5d8300e8818a69663c2f7e68883867b` (origin/latest at dispatch).
- integration branch: `sonic/adaptive-team`; merged tip before this HANDOFF commit: `6d89e2898` (this file is its child and is the pushed tip).
- origin/latest at finalize: `4678d228b` — ALREADY contained in the branch (merged, never force-pushed). No tag, no stage, no promote, no restart (the commission's explicit override of the default release cycle).
- module branches + tips: fence `sonic/adaptive-fence` @ `f1862362` · agents `sonic/adaptive-agents` @ `ad6c884d5` · sweep `sonic/adaptive-sweep` @ `3c47a374a` · ari `sonic/adaptive-ari` @ `d090aef1a` + `a6eefffbd` · reconcile `sonic/adaptive-reconcile` @ `9f3819621` · packsfix `sonic/adaptive-packsfix` @ `284dfa126` · proof `sonic/adaptive-proof` @ `89ee3691`.
- merge order (all `--no-ff` except the packsfix fast-forward): fence `801cfbd26` → agents `c0dcb30dc` → sweep `b09d3d2f7` → ari `d8ddfa75c` → reconcile `0ffea5a2e` → packsfix `284dfa126` (merge of `origin/latest`, two parents) → proof `6d89e2898` → this HANDOFF.

## Files touched across modules

Union across the seven modules (46 files are the lane's delta against `origin/latest` @ `4678d228b`; the 7 `scripts/protection/*` + install-snapshot pack/RESULT files inside the branch came from `origin/latest` via the packsfix merge and are NOT this lane's work).

- MODULE FENCE (`sonic/adaptive-fence` @ `f1862362`): `daemon/services/expert_team_fence.py` (NEW), `daemon/tools/instance.py`, `daemon/tools/job_queue.py`, `daemon/services/settings_service.py`, `tests/unit/test_expert_team_fence.py` (NEW), `tests/test_settings_resolution.py`.
- MODULE AGENTS (`sonic/adaptive-agents` @ `ad6c884d5`): `agents/adaptive-leader/{meta.json,rule.md,soul.md,workflow.md,tools_note.md}`, `agents/adaptive-planner/{same 5}`, `agents/adaptive-reviewer/{same 5}`, `tests/unit/agents/test_adaptive_team.py` (NEW), `agents/.prompt-artifacts.sha256` (regenerated), `.agents/tester/PACKS.md` (new census block), `tests/unit/test_anomaly_report_duty_prompts.py` (duty count + baseline count), `tests/unit/test_anomaly_report_grant_pins.py`, `tests/unit/test_pok_grant_pins.py`, `tests/unit/agents/test_ba_agent.py`, `tests/unit/agents/test_futurer_agent.py` (baseline row-count pins).
- MODULE SWEEP (`sonic/adaptive-sweep` @ `3c47a374a`): `agents/sonic-leader/{soul.md,rule.md,workflow.md,tools_note.md}`, `agents/sonic-developer/{rule.md,tools_note.md}`, `.agents/shared/planning/sonic-team/decisions.md` (one dated superseding note), `agents/.prompt-artifacts.sha256` (regenerated), `test/packs/sonic_agent_defs_checks.py` (the handover-report VALUE pin + its counter-mutation mirror).
- MODULE ARI (`sonic/adaptive-ari` @ `d090aef1a` + `a6eefffbd`): `agents/ari/rule.md`, `agents/ari/workflow.md`, `agents/.prompt-artifacts.sha256` (regenerated), `test/packs/sonic_agent_defs_checks.py` (heading + anchors + the good-fixture mirror), `tests/test_chart_image_delivery_e2e.py` (seal row re-pin).
- MODULE RECONCILE (`sonic/adaptive-reconcile` @ `9f3819621`): `tests/unit/agents/test_aegis_security_family.py` (baseline row-count pin 225 → 237), `test/packs/sonic_agent_defs_checks.py` (`EXPECTED_BASELINE_ROWS` 225 → 237; A9 expected set now admits the derived `ADAPTIVE_TEAM_PATHS`).
- MODULE PACKSFIX (`sonic/adaptive-packsfix` @ `284dfa126`): `.agents/tester/PACKS.md` — the ONE conflict resolution (both 2026-12-26 blocks kept verbatim; origin/latest's block first, the adaptive block second).
- MODULE PROOF (`sonic/adaptive-proof` @ `89ee3691`): `.agents/shared/planning/sonic-team/adaptive-team/{PROOF-PLAN-REVIEW-LOOP.md,plan-v1.md,plan-v2.md,verdict-cycle1.md,verdict-cycle2.md}`.
- THIS HANDOFF: `.agents/shared/planning/sonic-team/adaptive-team/HANDOFF.md`.

## What changed

1. **A new team exists and is registered** — `adaptive-leader` (root), `adaptive-planner`, `adaptive-reviewer` — as real agents under `agents/`, each with an explicit non-empty `tools.allow`, a byte-identical `## Reporting Anomalies` duty block as the last top-level section of its canonical home, and a regenerated prompt-artifact baseline (237 entries).
   - `adaptive-leader` (llm_model `agentic`): triage at the door (small + clear → short path, no gold-plating); full path = planner writes the plan → reviewer reviews → loop until approved with a **hard cap of 2 review cycles** (then the leader decides and proceeds); **at most one governor/council round per plan** and only for the plan's critical parts (security, auth, credentials, data loss, schema, release/upgrade pipeline, cross-cutting behaviour); implementation through the EXISTING sonic implementers; one code-review cycle plus a delta pass; targeted test packs (whole-tree only when risk warrants); it accepts sonic handover reports warm — the handover target is `adaptive-leader`, never the expert `leader`.
   - `adaptive-planner` (llm_model `coding`): writes the plan only; marks the critical parts as "needs council"; holds **no** write, exec or spawn surface (`edit_file`, `write_file`, `bash`, `proc` absent from the RESOLVED surface).
   - `adaptive-reviewer` (llm_model `agentic`): reviews the plan, verdict `APPROVE` / `REVISE` / `REJECT`; may convene **one** governor council round for the critical parts only; holds no write tools; never implements.
   - **Reuse, not duplication**: the implementers are the existing sonic agents, joined to the adaptive team by multi-team membership (the `agents/ba` precedent) — `adaptive-leader`'s team is `adaptive-planner, adaptive-reviewer, sonic-developer, sonic-coder, sonic-tester, sonic-reviewer, giter`. `adaptive-leader` deliberately holds no `knowledge`/`image`/`chart`/`design` category, so its **RESOLVED** team set (explicit ∪ implicit, per `daemon/tools/_auth.py`) equals exactly those seven members.
2. **The expert team is mechanical-manual-only.** Dispatching the expert root `leader` now requires a live user-origin turn on the CALLER; otherwise the action's own implementation path refuses with the typed token **`expert-team-user-only`**. The predicate is the house SSOT (`daemon/tools/provenance.py::restart_provenance`): a live DIRECT window or a live INHERITED window (the house's own `internal_agent:` lane and the F11 job-dispatch chain claim — no second definition, no new trust source). The caller identity is the factory-closed `current_instance_id`, never a caller-supplied id; a missing caller means no window, so it refuses. The four enforcement sites are inside the actions: `spawn_instance` and the `send_message` revive path (`daemon/tools/instance.py`), `job_create` and `job_continue` (`daemon/tools/job_queue.py`); the decision itself lives in one place (`daemon/services/expert_team_fence.py`).
3. **A managed override exists and is auditable.** `expert_team_fence_enabled` (DB/ENV-ONLY managed key, env `EXPERT_TEAM_FENCE_ENABLED`, `config_path=None`, `requires_restart=False`, **default True = ARMED**, read per dispatch through the settings surface, read failure fails CLOSED to armed). Setting it to False re-opens non-user dispatch of the expert team without a restart. Every refusal and every override-driven allow logs a WARNING naming the token, the caller agent + instance, the target and the provenance verdict (direct / inherited / none).
4. **The front door routes to the new team.** `agents/ari/rule.md` + `agents/ari/workflow.md`: routine → `sonic-leader`, big/complicated → `adaptive-leader`, expert team `leader` only when the Emperor explicitly names it (one example kept and annotated as manual-only). The sonic HANDOVER REPORT target is `adaptive-leader`. The section heading was retitled so the heading matches the body.
5. **Every sonic handover surface points at the adaptive team.** `agents/sonic-leader/{soul,rule,workflow,tools_note}.md` and `agents/sonic-developer/{rule,tools_note}.md`: the complexity handover now hands over to the ADAPTIVE team; the expert team is stated MANUAL-ONLY; the protocol shape is unchanged. The 21 dated planning records were NOT rewritten — one dated superseding note went into the living `.agents/shared/planning/sonic-team/decisions.md`.
6. **Pins moved deliberately, never loosened.** Prompt-baseline row count 225 → 237 in all four places; duty-agent count 57 → 60; grant pins 55 → 58 and 54 → 57; the pack's A9 fence now admits the new team's own 15 paths (derived, not hand-listed) while `AGENTS_FENCE_BASE` stays at `3f45cd6dd` and the expert-team dirs stay protected (the coder's own mutation leg proves an `agents/leader/rule.md` edit still goes RED).
7. **The real-run proof exists** (evidence, not code): a dev daemon booted from the worktree on a scratch SQLite DB (port 9801) with the real model; `adaptive-planner` (`5ed39f3b`) → `adaptive-reviewer` (`dfb83bc2`) with a real governor council round (`a27cd952` + 2 councilors); two review cycles stopping at the 2-cycle cap; teardown evidence (uvicorn PID 1029769 SIGTERM'd directly, child reaped, port free, scratch deleted).

## What is UNTESTED

- **The real-run proof reviewed a STALE tree.** The proof worktree was cut at `801cfbd26` (fence+agents+sweep) — BEFORE the ari and reconcile merges landed — so the reviewer's three load-bearing findings were computed against pre-reconciliation bytes. Verified by me against the FINAL tree: `agents/ari/rule.md` now routes the handover to `adaptive-leader` and states the expert team MANUAL-ONLY (the "forbidden" bytes the reviewer quoted no longer exist); `EXPECTED_BASELINE_ROWS` is 237 in both places (the reviewer saw 225). **The loop therefore never reached `APPROVE` against the shipped tree** — the cap forced the leader's decision, exactly as the design specifies. A re-run against the final tip is the open item.
- **The council seam is not user-origin-fenced.** `convene_council` / `spawn_councilor` carry no fence call. The expert root is nonetheless unreachable through them: `leader` is NOT in the governor's `team_members`, and both council tools enforce the councilor against the governor's membership (a structural guard, not a user-origin one). The commission named four seams (spawn/send/job_create/job_continue) and all four are covered; a user-origin fence on the council seam would be a NEW mechanism, not implemented.
- **The durable-audit story is narrower than "audited" suggests.** The fence's audit is WARNING log lines. The DB tier's arm/disarm row is written by the existing `settings:write` surface, but `clear_override` takes no actor and its only caller passes none, and `set_override.updated_by` is `None` when auth is off — so the row carries no actor identity in the common case. The ENV tier bypasses `set_override` entirely, so an ENV-tier disarm writes NO settings row at all; the only durable observation is the per-dispatch override-allow log line (tier=ENV). No house code was changed to close this.
- **REST ingress is deliberately NOT fenced.** `daemon/routers/jobs_crud.py` can create a job with `agent_id="leader"`; the house classifies source `"api"` as user origin (`upgrade_journal.classify_user_origin`), so that path is treated as a user turn. Known residual: critical note `257488dc` (REST-ingress source class, open, pre-existing).
- **Standing non-user dispatchers of `leader`**: none found in `daemon/services` or the migration seeds. `task_schedule` accepts any `agent_id` and fires as a non-user dispatch → it is refused by the fence (by design). Live DB schedule rows were not inspected (no DB access in this lane).
- **Per-module gaps carried forward**: the AGENTS module did not run `measure_injected_context.py` (the developer ran it afterwards — see below) nor the full repo suite; the SWEEP module did not run the registered wrapper `test/packs/sonic_agent_defs_unit_test.sh` (it runs `uv run`; its three layers were run directly instead); the ARI module ran no end-to-end Ari behaviour smoke; the FENCE module did not exercise the REST ingress path; the PROOF module ran no unit tests (evidence lane) and did not re-run the plan's own verification commands.
- **No live exercise of the new team.** The daemon that runs in production cannot see `agents/adaptive-*` until a release is cut and promoted — that is why the proof leg booted its own daemon from the worktree. The new agents' behaviour in the live daemon is untested by construction.

## Known risks

- **A verdict that was REVISE, not APPROVE** (see UNTESTED). The reviewer's cycle-2 assessment: "the plan's spine … is accurate and implementable … the remaining work is small, local, and no longer architectural"; items 1–3 (a self-contradiction in the PLAN's own invariant list, an under-specified edit list, one inert literal-substring pin) were load-bearing against the STALE tree and are addressed by the merged ari/reconcile commits; items 4–6 are fidelity corrections to the plan artifact and to the audit-path statements above, and are carried in this handoff rather than silently dropped.
- **The plan artifact keeps its defects.** `plan-v2.md` still contains the contradictory invariant pair and the inert pin; the evidence record is verbatim reviewer output and was NOT rewritten. A reader of `plan-v2.md` alone will see the contradiction — read it together with this section.
- **Ordering hazard**: the three modules that regenerated `agents/.prompt-artifacts.sha256` (agents, sweep, ari) each regenerated it from their own tree. The merge unioned them without a conflict and `--check` is green at 237 on the merged tree — but any future module that edits a DEPTH-2 `.md` must regenerate again in its own commit.
- **Shared-file hazard**: `.agents/tester/PACKS.md` is now touched by three lanes (this one, the install-snapshot lane, and the sonic-dwr lane). The resolution kept both 2026-12-26 blocks verbatim; the next appender must keep the NEWEST-FIRST convention.
- **Pre-existing reds remain red** and are NOT this lane's: 26 failures in the agent/pin/spawn test set at base `f9552a29c` (21-23 `spawn_team_members` environment reds, 3 pok-grant pins, 1 report-integrity pin, 1 prompt-artifact-guard) and the pack's FAIL set `{A9, A12, A25, A26, A27}`. Net-new reds against base: **0** (measured by the developer: base 26 F → merged 26 F, failure lists identical).
- **The override is armed by default**, so the first non-user dispatch of `leader` after a promote will be refused. That is the intent, but any standing flow the reviewer of this handoff knows of must be named here (the dispatcher map found none in-repo).
- **Disk**: the lane ran with ~1 GB of margin to the 90 % cap; module worktrees were reclaimed as each leg finished and the proof scratch was deleted at teardown.

## How to verify

Run from a tree at the pushed tip (`git fetch origin latest && git checkout latest`):

```
# 1. the new team is registered and its prompts are sealed
python3 scripts/protection/generate_prompt_artifact_baseline.py --check     # -> PROMPT-BASELINE: OK — 237 versioned artifact(s)
pytest -q tests/unit/agents/test_adaptive_team.py                          # 10 passed: metas, duty block, RESOLVED surfaces, team topology, loop caps
pytest -q tests/unit/test_anomaly_report_duty_prompts.py                    # duty count 60 + seal rows match the real bytes
pytest -q tests/unit/test_expert_team_fence.py                              # 33 passed: the four seams, direct+inherited windows, the override, the negative pin

# 2. the pack gate
PYTHONPATH=$PWD python3 test/packs/sonic_agent_defs_checks.py --static      # A8 green; FAIL set == {A9,A12,A25,A26,A27} (pre-existing base reds)
pytest -q tests/unit/test_phase0_fc9_baseline.py                            # FC9 green

# 3. the fence's own RED -> GREEN behaviour (manual, in a dev daemon)
#    non-user dispatch of "leader"  -> refusal carrying the token expert-team-user-only
#    same dispatch under a live user-origin window -> allowed
#    with the override off (expert_team_fence_enabled=False, or EXPERT_TEAM_FENCE_ENABLED=0) -> allowed again

# 4. token cost of the new agents
PYTHONPATH=$PWD python3 tests/benchmarks/measure_injected_context.py --agents adaptive-leader,adaptive-planner,adaptive-reviewer,sonic-leader --label current

# 5. the real-run proof artifacts (committed)
less .agents/shared/planning/sonic-team/adaptive-team/PROOF-PLAN-REVIEW-LOOP.md
```

Measured on the merged tree (developer, after the merges):

- Prompt size per new agent (`measure_injected_context.py`, cl100k): `adaptive-planner` system 926 / tools 5 152 / per-call **12 734** · `adaptive-reviewer` system 982 / tools 8 678 / per-call **16 316** · `adaptive-leader` system 1 542 / tools 7 768 / per-call **15 966** · for comparison `sonic-leader` system 12 221 / tools 10 128 / per-call **29 005**. The new team's system prompts cost 926–1 542 tokens against sonic-leader's 12 221 (**~87 % less**), and their per-call totals are ~45 % of sonic-leader's.
- Prompt bytes per new agent (authored): `adaptive-leader` 4 232 · `adaptive-planner` 1 558 · `adaptive-reviewer` 1 810 (total; the sonic-leader scale is ~46 KB across four files).
- FC9 (per role, `measure_tokens.py --current`): PASS — the schema-token growth is unchanged by this lane (prompt-text only), and the new agents are outside the measured 8-role set.

## Bash-raises used

none — no command in this lane exceeded the 600 s default budget. The FC9/token measurement ran as a background `proc` job (not a raise); the base-vs-merged pytest comparison ran twice at ~95–106 s each.

## Complexity self-assessment

**Verdict: HIGH** — five coupled surfaces (a daemon dispatch gate on four action paths + a managed kill-switch; three new agents with prompt/seal/census pins; two sealed front-door prompt files with a retitled heading; a shared append-only registry with a three-lane conflict; a real-run proof leg needing its own daemon boot), each with its own pin family, plus a base-vs-merged red-diff that only the integration layer can run.

**Override**: sonic-leader's commission text (2026-12-25) states that a complexity handover suggestion on THIS commission will be REJECTED and orders decomposition instead of a pause ("If it is heavy, decompose narrower and proceed — do not pause for a handover"), because the Emperor has retired the expert team to manual-only and this commission IS the replacement. The lane therefore decomposed the commission into seven small, file-disjoint modules dispatched in ONE parallel wave, kept the original HIGH verdict visible, and proceeded under that override (attribution: sonic-leader, 2026-12-25). No handover was raised; no gate was weakened.
