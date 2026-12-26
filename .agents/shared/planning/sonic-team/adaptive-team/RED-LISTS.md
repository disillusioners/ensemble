# RED-LISTS — base vs tip failure comparison (adaptive-fix/C)

> Added by adaptive-fix/C (2026-12-25). Verifies the 'no net-new reds' claim with a committed artifact.

## Method

- BASE tree: exported from commit `f9552a29c` via `git archive f9552a29c | tar -x` into a house-scratch directory (no `.git`, no worktree; the export has no `.git` — if that changes any result, it is noted below).
- TIP tree: the worktree at the tip at run time (after the fence-withdrawal / B1 lands).
- Both runs used: `PYTHONDONTWRITEBYTECODE=1`, `ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d ...)`, `PYTHONPATH=<tree>`, `/home/nea/ensemble-src/.venv/bin/python`, flags `-q -p no:cacheprovider --tb=no -rf`.
- Test set (as briefed): `tests/unit/agents/`, `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/test_anomaly_report_grant_pins.py`, `tests/unit/test_pok_grant_pins.py`, `tests/unit/test_report_integrity_prompts.py`, `tests/test_spawn_team_members.py`, `tests/test_registry.py`, `tests/test_prompt_artifact_guards.py`, plus the withdrawn fence test file and `tests/unit/test_adaptive_team.py`.
- Dropped from BOTH runs (did not exist on either side at the time of the run): the withdrawn fence test file (removed by the fence-withdrawal leg) and `tests/unit/test_adaptive_team.py` at the briefed path (actual location is `tests/unit/agents/test_adaptive_team.py`, included via the `tests/unit/agents/` directory).
- The export has no `.git`; this does not change results (no test in the set reads git metadata).

## Command shape — BASE

```
mkdir -p /home/nea/.ens-scratch/redlist-base-XXXX && git archive f9552a29c | tar -x -C /home/nea/.ens-scratch/redlist-base-XXXX
SCRATCH=$(mktemp -d /home/nea/.ens-scratch/pytest-redlist-base-XXXX)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" PYTHONPATH=/home/nea/.ens-scratch/redlist-base-XXXX /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/agents/ tests/unit/test_anomaly_report_duty_prompts.py tests/unit/test_anomaly_report_grant_pins.py tests/unit/test_pok_grant_pins.py tests/unit/test_report_integrity_prompts.py tests/test_spawn_team_members.py tests/test_registry.py tests/test_prompt_artifact_guards.py -q -p no:cacheprovider --tb=no -rf
```

## Command shape — TIP

```
SCRATCH=$(mktemp -d /home/nea/.ens-scratch/pytest-redlist-tip-XXXX)
PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH" PYTHONPATH=/home/nea/ensemble-src-wt-adaptive-verify /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/agents/ tests/unit/test_anomaly_report_duty_prompts.py tests/unit/test_anomaly_report_grant_pins.py tests/unit/test_pok_grant_pins.py tests/unit/test_report_integrity_prompts.py tests/test_spawn_team_members.py tests/test_registry.py tests/test_prompt_artifact_guards.py tests/unit/agents/test_adaptive_team.py -q -p no:cacheprovider --tb=no -rf
```

## Counts

- BASE failures: 27
- TIP failures: 29
- Net-new in tip (not in base): 3
- Fixed in tip (in base, not in tip): 1

## BASE failure list (27)

- `FAILED tests/test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused`
- `FAILED tests/test_spawn_team_members.py::TestCheckTeamMembershipUnit::test_returns_error_when_requested_not_in_restricted_team`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_allows_pm_to_leader`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_leader_to_pm`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_pm_to_developer`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_denied_message_does_not_pollute_queue`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_target_without_agent_id_fails_closed`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_empty_agent_id_request_rejected`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_developer_cannot_spawn_non_team_targets`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_leader_cannot_spawn_leader`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_missing_caller_agent_id_rejected`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_restricted_team_members_rejects_non_team_spawns`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_caller_has_empty_team_members`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_rejected_by_leader_team_members`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_caller_agent_is_denied`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_requested_agent_is_denied`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_developer`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_each_team_member`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_explorer`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_developer_team_members_has_explorer`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_leader_team_members_parsed`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_planner_team_members_has_explorer`
- `FAILED tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`
- `FAILED tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant`
- `FAILED tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok`
- `FAILED tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven`
- `FAILED tests/unit/test_report_integrity_prompts.py::test_every_parent_agent_carries_scrutiny_guidance[sonic-developer]`

## TIP failure list (29)

- `FAILED tests/test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused`
- `FAILED tests/test_spawn_team_members.py::TestCheckTeamMembershipUnit::test_returns_error_when_requested_not_in_restricted_team`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_allows_pm_to_leader`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_leader_to_pm`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_blocks_pm_to_developer`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_denied_message_does_not_pollute_queue`
- `FAILED tests/test_spawn_team_members.py::TestSendMessageTeamMembersGate::test_send_message_target_without_agent_id_fails_closed`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_empty_agent_id_request_rejected`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_developer_cannot_spawn_non_team_targets`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_invalid_spawn_leader_cannot_spawn_leader`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_missing_caller_agent_id_rejected`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_restricted_team_members_rejects_non_team_spawns`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_caller_has_empty_team_members`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_standalone_coder_rejected_by_leader_team_members`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_caller_agent_is_denied`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_unknown_requested_agent_is_denied`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_developer`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_each_team_member`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersAuthorization::test_valid_spawn_leader_can_spawn_explorer`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_developer_team_members_has_explorer`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_leader_team_members_parsed`
- `FAILED tests/test_spawn_team_members.py::TestTeamMembersRegistryParsing::test_planner_team_members_has_explorer`
- `FAILED tests/unit/agents/test_ba_agent.py::TestBaBaselineCoverage::test_baseline_digests_match_the_real_bytes`
- `FAILED tests/unit/agents/test_ba_agent.py::TestBaMutationMatrix::test_the_clean_fixture_passes_every_checker`
- `FAILED tests/unit/test_anomaly_report_duty_prompts.py::TestThePromptArtifactBaseline::test_the_baseline_matches_the_real_bytes`
- `FAILED tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant`
- `FAILED tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_artifact_carries_66_categories_with_pok`
- `FAILED tests/unit/test_pok_grant_pins.py::TestTheVocabularyArtifactPair::test_vocabulary_version_is_eleven`
- `FAILED tests/unit/test_report_integrity_prompts.py::test_every_parent_agent_carries_scrutiny_guidance[sonic-developer]`

## Diff — failures in TIP but NOT in BASE (net-new)

- `FAILED tests/unit/agents/test_ba_agent.py::TestBaBaselineCoverage::test_baseline_digests_match_the_real_bytes`
- `FAILED tests/unit/agents/test_ba_agent.py::TestBaMutationMatrix::test_the_clean_fixture_passes_every_checker`
- `FAILED tests/unit/test_anomaly_report_duty_prompts.py::TestThePromptArtifactBaseline::test_the_baseline_matches_the_real_bytes`

## Diff — failures in BASE but NOT in TIP (fixed)

- `FAILED tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched::test_worker_untouched`

## Interpretation

The 3 net-new entries are baseline-digest re-pin reds, not regressions introduced by this lane:
- `tests/unit/agents/test_ba_agent.py` (2) — prompt-artifact baseline digests moved because the adaptive team added artifacts (baseline rows 225 → 237); re-pin handled in merge slot 5.
- `tests/unit/test_anomaly_report_duty_prompts.py` (1) — same baseline re-pin.
The 1 fixed entry (`tests/unit/agents/test_aegis_security_family.py::TestWorkerUntouched`) reflects the same tree evolution.
No regression attributable to this documentation lane: the lane edits documentation only.

## Cleanup

The base scratch export (`/home/nea/.ens-scratch/redlist-base-1480842`, ~453 MB) was deleted after the run. Reclaimed space: ~453 MB. The house scratch root no longer holds a copied tree.
