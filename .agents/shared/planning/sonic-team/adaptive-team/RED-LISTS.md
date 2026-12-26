# RED-LISTS — base vs tip failure comparison (adaptive-fix/C)

> Added by adaptive-fix/C (2026-12-25). Verifies the 'no net-new reds' claim with a committed artifact.
> REFRESHED with FINAL numbers (post fence-withdrawal + B2 + loop-guard legs). The earlier e6c5e3c18 figures were measured mid-flight and are superseded.
>
> **CORRECTED 2026-12-26 (adaptive-fix/CLOSE-RECORD) — the base side was RE-MEASURED with a GIT-ENABLED base tree.** The earlier base side was produced from a `.git`-LESS `git archive` export, which made ONE base failure EXPORT-INDUCED: `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched` shells `git diff`, which cannot run without a `.git` directory. Hence the TRUE base failure count is **28** (not 29) and the GENUINE fixed set is **TWO** (not three). The tip side is unchanged: **26** failures. Net-new reds: **EMPTY (0)**. The claim that survives: **the tip's failure list is a SUBSET of the base's GENUINE failure list.**

## Method

- BASE tree: **the fresh tester's GIT-ENABLED detached scratch worktree** — `git -C /home/nea/ensemble-src worktree add --detach /home/nea/.ens-scratch/adaptive-gitbase/base-wt f9552a29c` (452 MB; created under the house scratch root `/home/nea/.ens-scratch/`, DELETED after the run — `git worktree remove`, worktree admin entry removed, no prune/gc).
  - The earlier (SUPERSEDED) base side was produced from a `.git`-LESS `git archive` export into a house-scratch directory. That export cannot satisfy git-shelling tests, which inflated the base count by EXACTLY ONE node — see "Export-induced node" below.
- TIP tree: the worktree at the final tip (`/home/nea/ensemble-src-wt-adaptive-verify` @ `26415a7e9`) — a real worktree, so the tip side was ALWAYS git-enabled; both sides are therefore directly comparable.
- Both runs use the COMMON SET (identical at both tips): `tests/unit/agents/` + `tests/unit/test_anomaly_report_duty_prompts.py` + `tests/unit/test_anomaly_report_grant_pins.py` + `tests/unit/test_pok_grant_pins.py` + `tests/unit/test_report_integrity_prompts.py` + `tests/unit/test_ari_tools_note_budget.py` + `tests/unit/test_ari_pm_terminology_pins.py` + `tests/unit/test_blueprint_scope.py` + `tests/unit/test_project_manager_agent.py` + `tests/test_spawn_team_members.py` + `tests/test_registry.py` + `tests/test_prompt_artifact_guards.py` + `tests/test_settings_resolution.py` + `tests/test_daemon_settings_api.py` + `tests/test_chart_image_delivery_e2e.py`.
- Both runs use: `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH` pointing at the respective tree, `ENSEMBLE_PYTEST_SCRATCH_ROOT` under `/home/nea/.ens-scratch/`, `/home/nea/ensemble-src/.venv/bin/python`, flags `-q -p no:cacheprovider --tb=no -rf`.
- BASE result (git-enabled): **28 failed, 1258 passed, 31 skipped, 4 deselected** (base leg **112.7 s**).
- TIP result: **26 failed, 1277 passed, 32 skipped, 4 deselected** (tip leg **99.8 s**).
- The earlier archive-base leg measured 29 failed / 1257 passed / 31 skipped / 4 deselected. The archive-base and git-enabled-base lists differ by EXACTLY one node — `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched` — which is EXPORT-INDUCED, not a genuine base red.
- **The archive-era caveat is CORRECTED.** The earlier text in this file said "no base failure looks export-induced (all 29 are prompt/spawn/pok-grant reds, not git-metadata reds)". That statement was **FALSE**: `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched` IS export-induced — it is a git-metadata-dependent node, and it is the sole difference between the 29-node archive-base list and the 28-node git-enabled-base list.
- No second worktree beyond the probe's own, no `git stash`, no gc/prune was used.

## Command shape — BASE (git-enabled scratch worktree)

```
git -C /home/nea/ensemble-src worktree add --detach /home/nea/.ens-scratch/adaptive-gitbase/base-wt f9552a29c
SCRATCH=$(mktemp -d /home/nea/.ens-scratch/pytest-redlist-base-XXXX)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" PYTHONPATH=/home/nea/.ens-scratch/adaptive-gitbase/base-wt /home/nea/ensemble-src/.venv/bin/python -m pytest <COMMON SET> -q -p no:cacheprovider --tb=no -rf
git -C /home/nea/ensemble-src worktree remove /home/nea/.ens-scratch/adaptive-gitbase/base-wt
```

(The superseded archive-base shape was `git archive f9552a29c | tar -x -C <scratch>` — `.git`-LESS, which is what produced the export-induced node.)

## Command shape — TIP

```
SCRATCH=$(mktemp -d /home/nea/.ens-scratch/pytest-redlist-tip-XXXX)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" PYTHONPATH=/home/nea/ensemble-src-wt-adaptive-verify /home/nea/ensemble-src/.venv/bin/python -m pytest <COMMON SET> -q -p no:cacheprovider --tb=no -rf
```

## Counts

- BASE failures (git-enabled base tree): **28**
- TIP failures: **26**
- Net-new in tip (not in base): **0  (EMPTY)**
- Fixed in tip (in base, not in tip): **2**

## BASE failure list (28 — genuine, git-enabled base)

- `test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant`
- `test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok`
- `test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven`
- `test_project_manager_agent.py::TestPromptComposition::test_soul_cites_rule_for_severity_framing`
- `test_project_manager_agent.py::TestPromptComposition::test_workflow_cites_soul_and_rule`
- `test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused`
- `test_report_integrity_prompts.py::test_every_parent_agent_carries_scrutiny_guidance[sonic-developer]`
- `test_spawn_team_members.py::TestCheckTeamMembershipUnit::test_returns_error_when_requested_not_in_restricted_team`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_allows_pm_to_leader`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_leader_to_pm`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_pm_to_developer`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_denied_message_does_not_pollute_queue`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_target_without_agent_id_fails_closed`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_empty_agent_id_request_rejected`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_developer_cannot_spawn_non_team_targets`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_leader_cannot_spawn_leader`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_missing_caller_agent_id_rejected`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_restricted_team_members_rejects_non_team_spawns`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_caller_has_empty_team_members`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_rejected_by_leader_team_members`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_caller_agent_is_denied`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_requested_agent_is_denied`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_developer`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_each_team_member`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_explorer`
- `test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_developer_team_members_has_explorer`
- `test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_leader_team_members_parsed`
- `test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_planner_team_members_has_explorer`

## TIP failure list (26)

- `test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant`
- `test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok`
- `test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven`
- `test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused`
- `test_report_integrity_prompts.py::test_every_parent_agent_carries_scrutiny_guidance[sonic-developer]`
- `test_spawn_team_members.py::TestCheckTeamMembershipUnit::test_returns_error_when_requested_not_in_restricted_team`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_allows_pm_to_leader`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_leader_to_pm`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_pm_to_developer`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_denied_message_does_not_pollute_queue`
- `test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_target_without_agent_id_fails_closed`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_empty_agent_id_request_rejected`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_developer_cannot_spawn_non_team_targets`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_leader_cannot_spawn_leader`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_missing_caller_agent_id_rejected`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_restricted_team_members_rejects_non_team_spawns`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_caller_has_empty_team_members`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_rejected_by_leader_team_members`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_caller_agent_is_denied`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_requested_agent_is_denied`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_developer`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_each_team_member`
- `test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_explorer`
- `test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_developer_team_members_has_explorer`
- `test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_leader_team_members_parsed`
- `test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_planner_team_members_has_explorer`

## Export-induced node (NOT a genuine base red) — named explicitly with its evidence

`test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`

This node appeared ONLY in the superseded `.git`-LESS archive-base list (29). It is EXPORT-INDUCED — the failure exists only because the export had no `.git` directory:

- **(a) It is GIT-SHELLING.** `tests/unit/agents/test_aegis_security_family.py:789-796` runs
  `subprocess.run(["git", "diff", LANE_BASE_COMMIT, "--", "agents/worker/rule.md"], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)`
  and asserts `result.returncode == 0`. Without a `.git` directory that command cannot run, so the assertion fails for a reason that does not exist in a real base tree.
- **(b) It PASSES on the git-enabled base.** The node has **0 hits in the 28-node base failure list** above — with a real worktree the assertion succeeds.
- **(c) CONTENT CANNOT EXPLAIN IT.** `git diff --stat f9552a29c..26415a7e9 -- agents/worker/` is **EMPTY** — `agents/worker/` (including `agents/worker/rule.md`) is byte-identical across the whole range. The git-enabled base and the tip therefore produce the SAME `git diff 1f6898ae2 -- agents/worker/rule.md` output, so no content difference between base and tip can account for a base-only red on this node.

The archive-base and git-enabled-base lists differ by EXACTLY this one node.

## Diff — failures in TIP but NOT in BASE (net-new)

(none — net-new reds = 0)

## Diff — failures in BASE but NOT in TIP (fixed by this pass) — TWO

- `test_project_manager_agent.py::TestPromptComposition::test_soul_cites_rule_for_severity_framing`
- `test_project_manager_agent.py::TestPromptComposition::test_workflow_cites_soul_and_rule`

(Both are GENUINE base reds, genuinely fixed by the tip's project-manager prompt-composition rewrites. The superseded 3-node fixed set additionally listed the export-induced worker node — it is not a real fix.)

## Tip-only files (absent at base — reported separately, NOT folded into the comparison)

- `tests/unit/test_adaptive_loop_guard.py` — 19 pins (loop-guard leg, adaptive-fix/H): all passing.
- `tests/unit/agents/test_adaptive_team.py` — 15 pins: all passing.
- Combined: 34 passed.

## Interpretation (CORRECTED 2026-12-26 — git-enabled base)

**The tip's failure list is a SUBSET of the base's GENUINE failure list. Net-new reds = 0 (EMPTY).** Concretely: 26 ⊂ 28; the two extra base nodes are the genuine fixes.

The **2** GENUINE base reds that the tip FIXES are:
- `test_project_manager_agent.py::TestPromptComposition::test_soul_cites_rule_for_severity_framing`
- `test_project_manager_agent.py::TestPromptComposition::test_workflow_cites_soul_and_rule`

(The superseded claim of "3 fixed" counted the export-induced `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched` node — that node is not a base red at all, so the true fixed set is TWO.)

The 26 reds that remain are the house's known base reds, unchanged in identity (21 spawn_team_members, 3 pok_grant, 1 prompt_artifact_guard, 1 report_integrity) — house pre-existing, attributed, unchanged. No regression is attributable to this documentation lane: the lane edits documentation only.

## Cleanup

- The probe's git-enabled scratch base worktree (`/home/nea/.ens-scratch/adaptive-gitbase/base-wt`, **452 MB**) was DELETED after the run — `git worktree remove`, the worktree admin entry removed, no prune/gc. Reclaimed: **452 MB**.
- The superseded archive-base export was deleted after its own run (as recorded earlier: ~453 MB reclaimed).
- The house scratch root holds no copied tree from this measurement.
