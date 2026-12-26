# RED-LISTS — base vs tip failure comparison (adaptive-fix/C)

> Added by adaptive-fix/C (2026-12-25). Verifies the 'no net-new reds' claim with a committed artifact.
> REFRESHED with FINAL numbers (post fence-withdrawal + B2 + loop-guard legs). The earlier e6c5e3c18 figures were measured mid-flight and are superseded.

## Method

- BASE tree: exported from commit `f9552a29c` via `git archive f9552a29c | tar -x -C <scratch>` into a house-scratch directory (no `.git`, no worktree; the export has no `.git` — if that changes any result, it is noted below).
- TIP tree: the worktree at the final tip.
- Both runs use the COMMON SET (identical at both tips): `tests/unit/agents/` + `tests/unit/test_anomaly_report_duty_prompts.py` + `tests/unit/test_anomaly_report_grant_pins.py` + `tests/unit/test_pok_grant_pins.py` + `tests/unit/test_report_integrity_prompts.py` + `tests/unit/test_ari_tools_note_budget.py` + `tests/unit/test_ari_pm_terminology_pins.py` + `tests/unit/test_blueprint_scope.py` + `tests/unit/test_project_manager_agent.py` + `tests/test_spawn_team_members.py` + `tests/test_registry.py` + `tests/test_prompt_artifact_guards.py` + `tests/test_settings_resolution.py` + `tests/test_daemon_settings_api.py` + `tests/test_chart_image_delivery_e2e.py`.
- Both runs use: `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH` pointing at the respective tree, `ENSEMBLE_PYTEST_SCRATCH_ROOT` under `/home/nea/.ens-scratch/`, `/home/nea/ensemble-src/.venv/bin/python`, flags `-q -p no:cacheprovider --tb=no -rf`.
- BASE result: 29 failed, 1257 passed, 31 skipped, 4 deselected (105.99 s).
- TIP result: 26 failed, 1277 passed, 32 skipped, 4 deselected (98.17 s).
- The export has no `.git`, which can matter for git-dependent legs; no base failure looks export-induced (all 29 are prompt/spawn/pok-grant reds, not git-metadata reds).
- No second worktree, no `git stash`, no gc/prune was used.

## Command shape — BASE

```
mkdir -p /home/nea/.ens-scratch/redlist-base-XXXX && git archive f9552a29c | tar -x -C /home/nea/.ens-scratch/redlist-base-XXXX
SCRATCH=$(mktemp -d /home/nea/.ens-scratch/pytest-redlist-base-XXXX)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" PYTHONPATH=/home/nea/.ens-scratch/redlist-base-XXXX /home/nea/ensemble-src/.venv/bin/python -m pytest <COMMON SET> -q -p no:cacheprovider --tb=no -rf
```

## Command shape — TIP

```
SCRATCH=$(mktemp -d /home/nea/.ens-scratch/pytest-redlist-tip-XXXX)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" PYTHONPATH=/home/nea/ensemble-src-wt-adaptive-verify /home/nea/ensemble-src/.venv/bin/python -m pytest <COMMON SET> -q -p no:cacheprovider --tb=no -rf
```

## Counts

- BASE failures: 29
- TIP failures: 26
- Net-new in tip (not in base): 0  (EMPTY)
- Fixed in tip (in base, not in tip): 3

## BASE failure list (29)

- `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`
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

## Diff — failures in TIP but NOT in BASE (net-new)

(none — net-new reds = 0)

## Diff — failures in BASE but NOT in TIP (fixed by this pass)

- `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`
- `test_project_manager_agent.py::TestPromptComposition::test_soul_cites_rule_for_severity_framing`
- `test_project_manager_agent.py::TestPromptComposition::test_workflow_cites_soul_and_rule`

## Tip-only files (absent at base — reported separately, NOT folded into the comparison)

- `tests/unit/test_adaptive_loop_guard.py` — 19 pins (loop-guard leg, adaptive-fix/H): all passing.
- `tests/unit/agents/test_adaptive_team.py` — 15 pins: all passing.
- Combined: 34 passed.

## Interpretation (FINAL)

Net-new reds = 0 (lists identical in the net-new direction). The 3 pre-existing reds that the tip FIXES are:
- `test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`
- `test_project_manager_agent.py::TestPromptComposition::test_soul_cites_rule_for_severity_framing`
- `test_project_manager_agent.py::TestPromptComposition::test_workflow_cites_soul_and_rule`
The 26 reds that remain are the house's known base reds, unchanged in identity (pok_grant_pins 3, spawn_team_members 21, prompt_artifact_guards 1, report_integrity 1). No regression attributable to this documentation lane: the lane edits documentation only.

## Cleanup

The base scratch export was deleted after the run. Reclaimed space: ~453 MB (prior export) + this run's scratch. The house scratch root no longer holds a copied tree.
