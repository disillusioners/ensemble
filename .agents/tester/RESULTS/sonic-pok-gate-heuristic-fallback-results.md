# Sonic Tester Results — pok-gate-heuristic-fallback (FINAL — evidence complete)

TEST: PASS

## Scope
Worktree: /home/nea/ensemble-src-wt-pok-gate-fallback, branch sonic/pok-gate-heuristic-fallback
Verified at merged code tip **225c663b8** (the artifact/HANDOFF commit sits on top; it changes no code)
Base: 01d271f81 (origin/latest before the authorised landing)

## Packs run
- Combined suites: `pytest tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/tools/test_pok_tools_unit.py` → **216 passed**
- Registered pack `test/packs/pok_gate_heuristic_fallback_sonic_test.sh` → **RESULT: PASS** (216 passed)
- Full POK sweep final merged code tip: `pytest tests/unit -k pok` → **704 passed, 2 failed**
- Full POK sweep base tip (changed files restored to 01d271f81): **653 passed, 2 failed** — SAME two pre-existing failures

## Closure proofs (verified, not inherited)
1. Typed-taxonomy validation: an UNKNOWN `unavailable_reason` raises the typed `pok_gate_unavailable_reason_invalid` — NO verdict, NO admission, NO ledger row, counter UNMOVED — proved BOTH directly (builder + decision logger + increment helper) and through the TOOL path (2 automated nodes).
2. Verdict attribution (M2): `verdict_source` (content | reasoning_content) recorded in the shape sink and logged on the success path; NO new ledger column / GateVerdict field / schema change (2 proof tests).
3. Counter accuracy (M3): the counter increments AT COMMIT; a **post-gate** pinned refusal leaves it UNMOVED while the decision line still fires — node `test_a_post_gate_pinned_refusal_keeps_the_counter_unmoved_while_the_decision_line_fires`: unavailable judge (`timeout`) + a PINNED target + a non-curator writer → the fallback DECIDES ACCEPT (the `[pok_gate] heuristic-fallback decision:` line fires, carrying `unavailable_reason=timeout`) → the service's pinned guard refuses AFTER the gate slot (`pok_pinned_requires_curator`) → NO write (the pinned prior keeps its body), NO ledger row, counter UNMOVED. **(proof node, not a claim)**
4. Cap-clamp log (M4): the `cap at the clamp` INFO fires at the shipped default and is ABSENT when a lower operator cap lets the escalation grow (2 proof tests).
5. Coverage (previously noted gaps, now CLOSED by proof): near-duplicate admitted-and-FLAGGED; slug-shape and oversize-slug refusals through the TOOL path (3 proof tests).
6. Numeric re-runs: **216** combined (206 + 7 + 2 + 1), pack PASS, **704/2** merged, **653/2** base — SAME two pre-existing failures.
7. No-regression: the four reason tokens unchanged; `heuristic-fallback` only an admission marker; `daemon/services/pok_service.py` byte-identical to base; no migration/.sql/ledger/CHECK change.
8. Live store: no POK row written by this run (in-memory SQLite only); no `pok_upsert` against the live daemon; no daemon restart.

## Pre-existing failures (attributed, not caused)
- `tests/unit/test_pok_grant_pins.py::TestThePokGrantOrdering::test_ari_tail_is_preserved_after_the_grant`
- `tests/unit/tools/test_pok_explicit_scope_unit.py::test_audit_line_names_the_read_tool`

Both present at base (653/2) and final code tip (704/2) — identical set.

## Landing state
Pushed + merged to `latest` (owner-authorised). NOT performed: tag, release cut, stage, promote, daemon restart, settings/schedule rows — those remain the owner's ceremony. Exact shas are in the developer's final report.

## Result
TEST: PASS
