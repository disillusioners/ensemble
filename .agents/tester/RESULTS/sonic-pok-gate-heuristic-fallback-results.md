# Sonic Tester Results — pok-gate-heuristic-fallback

## Verdict
TEST: PASS

## Packs run
- tests/unit/services/test_pok_gate_unit.py (TestJudgeQuickGroupShape): 17 passed
- tests/unit/tools/test_pok_gate_tool_unit.py: 55 passed
- tests/unit/tools/test_pok_tools_unit.py (included in combined): combined 206 passed
- Combined: tests/unit/services/test_pok_gate_unit.py + tests/unit/tools/test_pok_gate_tool_unit.py + tests/unit/tools/test_pok_tools_unit.py: 206 passed
- Full POK sweep merged tip (tests/unit -k pok): 694 passed, 2 failed (pre-existing)
- Full POK sweep base 01d271f81: 653 passed, 2 failed (same two)
- New pack: test/packs/pok_gate_heuristic_fallback_sonic_test.sh: PASS

## Proof (i) — verdict in reasoning_content accepted
TestJudgeQuickGroupShape (17 nodes), all PASSED:
- test_a_verdict_in_reasoning_content_is_parsed_at_the_parse_level
- test_a_verdict_in_reasoning_content_is_accepted_through_the_house_factory
- test_a_parseable_content_field_wins_over_a_garbage_reasoning_field
- test_a_parseable_reasoning_field_is_used_when_the_content_field_is_garbage
- test_a_complete_verdict_with_finish_reason_length_is_accepted_through_the_factory
- test_truncated_is_classified_when_the_parse_failed_and_the_shape_is_length
- test_garbage_with_finish_reason_stop_stays_unparsable
- test_an_answer_with_both_fields_empty_is_truncated
- test_a_truncated_attempt_escalates_once_with_a_larger_cap_and_the_json_only_clause
- test_at_the_default_cap_the_escalation_adds_the_clause_but_cannot_grow_the_cap
- test_the_escalated_retry_can_recover_with_a_valid_verdict
- test_a_truncated_cycle_makes_exactly_two_calls_and_never_a_third
- test_an_unparsable_retry_stays_a_plain_retry_without_the_escalation_clause
- test_the_shape_log_carries_the_response_model_id_and_usage
- test_the_shape_sink_carries_the_response_model_id_and_usage
- test_the_shape_path_is_absent_safe_when_the_response_carries_none_of_them
- test_the_four_unavailable_reasons_keep_their_meaning
Inverse holds: test_truncated_is_classified_when_the_parse_failed_and_the_shape_is_length PASSED (partial/invalid JSON + finish_reason=length + no reasoning verdict => truncated, not unparsable, not acceptance).

## Proof (ii) — LLM failure & timeout produce code-logic fallback + commit
test_pok_gate_tool_unit.py (55 passed). Key nodes:
- test_an_unavailable_judge_admits_by_code_in_enforce_mode (timeout) PASSED
- test_in_shadow_an_unavailable_judge_admits_an_advisory_heuristic_verdict PASSED
- test_an_unavailable_judge_admits_the_write_by_code[timeout] PASSED
- test_an_unavailable_judge_admits_the_write_by_code[truncated] PASSED
- test_an_unavailable_judge_admits_the_write_by_code[unparsable] PASSED
- test_an_unavailable_judge_admits_the_write_by_code[llm_error] PASSED
Each asserts action=="created", active row present, admission=="heuristic-fallback", unavailable_reason==reason, BOTH ledger rows carry marker, counter moved. TIMEOUT produces same deterministic fallback (no hang) — verified by the parametrized timeout case.

## Proof (iii) — Fallback-case table
| Input | Deterministic decision | Reason | Test node |
|---|---|---|---|
| bad slug shape ("Not Kebab Case") | TYPED refusal (never admission) | pok_slug_invalid | test_the_fallback_never_admits_a_broken_write |
| oversize slug (45 chars) | TYPED refusal | pok_slug_oversize | test_the_fallback_never_admits_a_broken_write |
| R0 body fence violation ("two\nlines") | TYPED refusal | pok_body_structural_token | test_the_fallback_never_admits_a_broken_write + test_the_fallback_case_table[fence] |
| missing reason ("   ") | TYPED refusal | pok_reason_required | test_the_fallback_never_admits_a_broken_write + test_the_fallback_case_table[no_reason] |
| family bound (4th member) | TYPED refusal | pok_family_full | test_the_fallback_case_table[family_full] |
| active cap (2nd with cap=1) | TYPED refusal | pok_active_cap | test_the_fallback_case_table[active_cap] |
| exact duplicate | no-op (no second admission) | (none — short-circuit) | test_the_fallback_case_table[exact_dup] |
| supersede of existing row | admitted as supersede leg | heuristic-fallback | test_the_fallback_case_table[supersede] |
| R-RET mismatch (no rename proposal) | admitted, no rename | heuristic-fallback | test_the_fallback_case_table[rename_absent] |
| shadow mode | advisory (advisory=True) | heuristic-fallback | test_the_fallback_case_table[shadow] |
| unavailable reason=timeout | admitted by code | heuristic-fallback (unavailable_reason=timeout) | test_an_unavailable_judge_admits_the_write_by_code[timeout] |
| unavailable reason=truncated | admitted by code | heuristic-fallback (unavailable_reason=truncated) | test_an_unavailable_judge_admits_the_write_by_code[truncated] |
| unavailable reason=unparsable | admitted by code | heuristic-fallback (unavailable_reason=unparsable) | test_an_unavailable_judge_admits_the_write_by_code[unparsable] |
| unavailable reason=llm_error | admitted by code | heuristic-fallback (unavailable_reason=llm_error) | test_an_unavailable_judge_admits_the_write_by_code[llm_error] |

Coverage gap noted: "near-duplicate -> admitted but FLAGGED" has no dedicated test row; only the generic admission test covers it, and the FLAGGED marker is the ledger marker (confidence NULL + [heuristic-fallback] prefix). Also slug-shape/oversize are tested only at the builder level, not via the tool path.

## Proof (iv) — reason tokens unchanged
grep of daemon/services/pok_gate.py, daemon/services/pok_gate_timeout_resolver.py, daemon/tools/pok.py shows timeout/truncated/unparsable/llm_error keep their tokens and meaning; heuristic-fallback appears only as admission marker (POK_GATE_UNAVAILABLE_REASONS = (timeout, truncated, unparsable, llm_error); never renamed). Pre-existing suites green: test_pok_gate_unit.py 110 passed; test_pok_gate_tool_unit.py 55 passed.

## Base vs merged comparison
- Merged tip 825716365: 694 passed / 2 failed (tests/unit -k pok)
- Base 01d271f81: 653 passed / 2 failed (same two)
- The two failures are pre-existing: test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant (ari tools.allow gained dynamic-skill) and test_pok_explicit_scope_unit.py::test_audit_line_names_the_read_tool (order-dependent, passes in isolation).
- daemon/services/pok_service.py: git diff 01d271f81..825716365 empty (byte-unchanged). No migration/.sql/ledger schema changes.
- origin/latest: still 01d271f81 (git ls-remote).

## Base worktree (left in place)
/home/nea/ensemble-src-wt-pok-gate-base (HEAD 01d271f81, full checkout).

## Live store
No POK row written by test run. Read-only count before and after: project 83da04de-a410-4fb5-9e92-251a99d28a52 = 1582 rows; total = 2082 rows (unchanged). No daemon boot/restart, no pok_upsert against live store.

## Not verified (developer flags)
- live-LLM integration path (no OPENAI_BASE_URL/KEY in shell)
- escalation against the real quick-group alias
- 8192 default's live effect (resolver cached at first resolve; applies after next process start)
- end-to-end path (real judge -> real store -> real ledger rows) against live store/PG
- ENFORCE-mode live behaviour with degraded provider
