# Mutation evidence — completion cap: max_tokens kwarg removed (M2)

**Artifact for:** pok-gate-judge-cap Module M2 — proving the M1 completion-cap
pin is load-bearing via a REAL mutation leg.

**Status:** RED CONFIRMED (2026-12-03).

**Harness:** `scripts/pok_gate_prompt_mutations.py` (leg
`max-tokens-kwarg-removed`).

---

## The claim under test

`_house_llm_call` must forward `max_tokens=<get_gate_max_tokens()>` to the
provider's `chat.completions.create(...)`. Removing that kwarg must make the
completion-cap pin RED, because the pin asserts
`recorded[0]["max_tokens"] == get_gate_max_tokens()`.

## Procedure

- Base sha: `bdcae1bc457ac521bdce5e1b30742d4550d643e3` (M1 merge).
- Command run: `cd /home/nea/ensemble-src-wt-pok-gate-cap-mut && timeout 900 .venv/bin/python scripts/pok_gate_prompt_mutations.py`
- Target file: `daemon/services/pok_gate.py`
- Mutation: delete the kwarg line
  `            max_tokens=max_tokens,`
  (12 spaces of indent) from the `client.chat.completions.create(...)` call.
- Find anchor: `            max_tokens=max_tokens,\n`
- Replace: `` (empty — delete the kwarg).
- Test that went RED:
  `tests/unit/services/test_pok_gate_unit.py::TestJudgeCompletionCap::test_a_null_content_length_finish_is_truncated_not_unparsable`

## Result

- Pre-mutation sha256 of `daemon/services/pok_gate.py`:
  `9db71187333915a3de8022069dcff6d442b1d5a08c09341b50bb75b27b1db5c4`.
- Mutated (kwarg removed): RED (exit 1) —
  ```
  tests/unit/services/test_pok_gate_unit.py:1963: in test_a_null_content_length_finish_is_truncated_not_unparsable
      assert recorded[0]["max_tokens"] == get_gate_max_tokens()
             ^^^^^^^^^^^^^^^^^^^^^^^^^
  E   KeyError: 'max_tokens'
  ```
- Restore: sha256 before == after =
  `9db71187333915a3de8022069dcff6d442b1d5a08c09341b50bb75b27b1db5c4`
  (identical) — verified by sha256 equality, fail-closed backup check.
- Re-green after restore: GREEN (exit 0).
- Harness final line: `legs: 5 — failures: none`.

## Restore mechanism

`shutil.copy2` from the per-run scratch backup, verified by sha256 equality
(before == after). No `git stash`. `git status --short daemon/` is EMPTY after
the run.

## Why this leg is discriminating

Removing the kwarg leaves the `truncated` reason path intact (the shape check
`finish_reason == "length" or not content` still raises `POKGateUnavailable("truncated")`),
so only the `max_tokens` assertion reddens — that is what makes the completion-cap
pin, not the reason pin, load-bearing.
## Re-run on the merged tree (2026-12-03)

Merged tip: `b6b448818` (M1 shape-log revision landed). The M1 revision added
the per-attempt shape thread + the unparsable shape-log WARNING and one new unit
pin (`test_an_unparsable_answer_logs_the_shape_and_stays_unparsable`); it did NOT
move the mutation anchor.

- Command re-run: `cd /home/nea/ensemble-src-wt-pok-gate-cap-mut && timeout 900 .venv/bin/python scripts/pok_gate_prompt_mutations.py`
- Result: all 5 legs PASS (RED -> sha256-verified restore -> GREEN).
- Final harness line: `legs: 5 — failures: none`.
- Pre-run sha256 of `daemon/services/pok_gate.py`: `11bc4e25b5fdc9ca45f15ac1b5e18e8edb5600d29535e39ef94a680a12082144`.
- Post-run sha256 (identical): `11bc4e25b5fdc9ca45f15ac1b5e18e8edb5600d29535e39ef94a680a12082144`.
- Anchor `            max_tokens=max_tokens,` unchanged, so the `max-tokens-kwarg-removed` leg needs no edit.
- `git status --short daemon/` empty after the run.
