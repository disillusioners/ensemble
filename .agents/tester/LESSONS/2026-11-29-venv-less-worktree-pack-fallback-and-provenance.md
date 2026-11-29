# 2026-11-29 — `.venv`-less worktrees: pack-script exit 127 + the script-vs-pytest provenance trap

Lane: `feature/token-cost-opt-phase0` verification (worktree `/home/nea/ensemble-src-wt-token-cost-opt-phase0`).

## Symptom 1 — registered pack scripts exit 127 in a worktree without `.venv`

`test/packs/blueprint_injection_unit_test.sh`, `test/packs/instance_tools_unit_test.sh` and
`test/packs/concurrency_atomic_unit_test.sh` all hardcode `timeout <N>s .venv/bin/pytest …`
(relative path, no `${PYTEST:-…}` override). In a worktree that has no `.venv` the wrapper
dies instantly with `timeout: failed to run command '.venv/bin/pytest': No such file or directory`
(exit 127) — before any test runs and without a `RESULT:` line.

## Fix pattern used (sanctioned fallback — no worktree mutation)

1. Do NOT create a `.venv` symlink in someone else's worktree.
2. Read the script (`sed -n '1,80p'`), extract its exact pytest invocation (file list, flags, internal timeout).
3. Re-run that invocation verbatim with the canonical binary `/home/nea/ensemble-src/.venv/bin/pytest`
   substituted, keeping BOTH timeout layers (outer `timeout 300`, inner script timeout) and the per-variable
   env scrubs. Report both the intended and the executed command.
4. **Provenance proof is mandatory**: the canonical venv carries a `.pth` pinning `/home/nea/ensemble-src`.
   From a worktree CWD, pytest's rootdir insertion wins, so `cd <WT> && /home/nea/ensemble-src/.venv/bin/python -c "import daemon; print(daemon.__file__)"`
   must print the WORKTREE path before any result is trusted.

Observed 3× in this lane (P4, P5, P8); every fallback run reproduced the registered scope exactly.

## Symptom 2 — the same trap bites SCRIPTS differently (harness / probes)

For a plain `python tests/benchmarks/measure_tokens.py`, `sys.path[0]` is the SCRIPT's directory, not the CWD —
so `import daemon` silently resolves through the canonical `.pth` to the WRONG (pre-change) tree and the
measurement is bogus. Cure: run with `PYTHONPATH=<worktree>` AND print `daemon.__file__` (+ the specific
submodules under test) before trusting numbers. The Phase-0 harness and the 18 kill-switch probes both ran
under this guard; zero canonical-tree leaks.

## Recommendation (pack-script authors)

Adopt `PYTEST="${PYTEST:-.venv/bin/pytest}"` in pack wrappers so a `.venv`-less worktree can point the pack at a
provenance-verified interpreter without hand-extracting the invocation.

## Also noted

- `tests/benchmarks/__pycache__/` receives a `__init__.cpython-313.pyc` on first import of the `tests` package even
  with `PYTHONDONTWRITEBYTECODE=1` on the pytest side (the probe subprocess imported `tests.benchmarks` directly).
  Gitignored, harmless — but a "byte-untouched worktree" claim must exclude `__pycache__` by mtime attribution.
- The canonical tool shell is `dash`: `set -o pipefail` fails (`Illegal option`). Wrap in `bash -c` or capture
  exit codes via redirect-not-pipe.
