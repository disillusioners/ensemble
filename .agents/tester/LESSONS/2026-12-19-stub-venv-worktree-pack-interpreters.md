# Lesson — giter worktrees carry a uv STUB `.venv`: hardcoded `.venv/bin/pytest` packs and `run_tests_scrubbed.sh` are unusable there (2026-12-19)

**Lane:** `feature/satellites-build` @ `/home/nea/ensemble-src-wt-satellites-build` (SATELLITES Phase-1 proof gate).
**Observed by:** tester gate workers (prep, `boot_probes_unit_test`, `systemctl_intent_guard_unit`, `concurrency_atomic_unit_test`).

## What happened
- The worktree's `.venv/` contains only `bin/python`→uv cpython + activate scripts; `site-packages` holds only `_virtualenv.pth`/`_virtualenv.py`. `python -m pytest` → `No module named pytest`; there is NO `.venv/bin/pytest`.
- `scripts/run_tests_scrubbed.sh` ends with a hardcoded `exec .venv/bin/pytest "$@"` (no interpreter override) ⇒ the house scrubbed runner cannot run in such a worktree.
- `test/packs/boot_probes_unit_test.sh` (hardcoded `timeout 120s .venv/bin/pytest`) and `test/packs/concurrency_atomic_unit_test.sh` (hardcoded `timeout 280s .venv/bin/pytest`) both fail here with rc 127 — the first prints `RESULT: FAIL (exit=127)`; the second exits 127 with NO `RESULT:` line (its documented `set -euo pipefail` + unguarded `EXIT_CODE=$?` defect).
- The rig script `test/packs/satellites_phase1_rig.sh` already pins `SANCTIONED_INTERPRETER=/home/nea/ensemble-src/.venv/bin/python` for the same reason.

## What works (house form for stub-venv worktrees)
- Deps interpreter: `/home/nea/ensemble-src/.venv/bin/python` (pytest 9.0.2, xdist 3.8.0, pytest-timeout 2.4.0; `pytest-randomly` ABSENT so `-p no:randomly` is a harmless no-op). Use READ-ONLY; never mutate the canonical checkout.
- From the worktree cwd, `import daemon` resolves to the WORKTREE's package (cwd precedence) — every pack must ASSERT it: `cd $WT && $PY -c 'import daemon, os; print(os.path.realpath(daemon.__file__))'` starts with `$WT/`.
- Scrub: replicate the runner's unset list by LITERAL names (`grep -E '^\s*unset ' scripts/run_tests_scrubbed.sh`), never a glob (`env -u POSTGRES_*` is a silent no-op), and assert in-child that no `POSTGRES_*` survived.
- New packs should resolve the interpreter like `test/packs/satellites_unit_test.sh` does: `SATELLITES_TEST_PYTHON` → worktree `.venv` only if `import pytest` succeeds → `/home/nea/ensemble-src/.venv/bin/python` → assert `daemon.__file__` under the repo root.

## Fix applied in this lane (test-infra only)
- Created `test/packs/satellites_unit_test.sh` with the resolution + assertion + self-scrub above (registered in PACKS.md).
- No edits to the two hardcoded registered scripts or to the runner (shared across lanes; reported as an improvement item instead).

## Follow-up (not done here — shared files)
- `scripts/run_tests_scrubbed.sh`, `test/packs/boot_probes_unit_test.sh`, `test/packages/concurrency_atomic_unit_test.sh`: add an interpreter override (`ENSEMBLE_TEST_PYTHON`, default `.venv/bin/pytest`) with the `daemon.__file__` assertion; fix the `concurrency_atomic_unit_test.sh` RESULT-line defect (`set -e` + unguarded `EXIT_CODE`). Until then, in stub-venv worktrees run the equivalent direct invocations recorded in PACKS.md (satellites-phase1 block) and treat a missing `RESULT:` line as FAIL.
