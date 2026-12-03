# venv editable-install + cwd trap for worktree testing (2026-12-03)

**Found during:** learning-engine Phase 1 direct pytest runs.

**Facts (verified live):**
- The canonical venv is the **MAIN checkout's** `.venv` — the worktree has none. Derive it without hard-coding a host path:
  `MAIN=$(dirname "$(git -C "$WT" rev-parse --git-common-dir)")` · `ENSEMBLE_PYTEST_BIN="$MAIN/.venv/bin/python"`.
  (In an install-dir deployment the equivalent is `Path.home()/"agents-ensemble"/".venv"/"bin"/"python"`.)
  `$WT` = the worktree under test — derive it with `git worktree list` (branch `feature/learning-engine`).
- That venv's `_editable_impl_ensemble.pth` is a **bare path line to the MAIN checkout**. The bash tool's default cwd resolves `''` first on `sys.path`, so **without cwd=WT, pytest imports the MAIN checkout's `daemon` even with `PYTHONPATH=$WT`** — first attempt: `ModuleNotFoundError: daemon.services.learning_engine` (the subpackage exists only in WT).
- Working protocol: `cd "$WT" && PYTHONPATH="$WT" "$MAIN/.venv/bin/python" -m pytest …`, then **print** `daemon.__file__` and the package `__file__` and assert both are under WT. A green pass is itself corroborating proof when the module cannot resolve from the MAIN checkout.
- The MAIN checkout is **detached at an older commit** and yields false contradictions — it is never a cross-check source (house POK `source-01-never-read-the-checkout`).
- Pack `learning_engine_registry_unit_test.sh` selects `ENSEMBLE_PYTEST_BIN` > `$PROJECT_DIR/.venv` > **FATAL exit 2** (no python3 fallback). A bare invocation therefore aborts with one remedy line and zero legs — by design.
- A `git archive <sha> | tar -x` base export has **no `.git`**; tests that shell `git diff`/`git grep` fail there with a different signature (`rc=128`, `Could not access '<sha>'`) — compare FAILED digests with that artifact class in mind, and prove git-derived pins by byte-identity of their inputs instead.
- The shared KV's `wt.claim.<lane>.venv = absent` is authoritative — read it before dispatching.

**Rule for dispatch prompts:** always include `cd "$WT"`, `PYTHONPATH="$WT"`, and a required `__file__` proof line in the report; tell the worker how to derive `$WT` and `$MAIN`; state that the MAIN checkout is never a cross-check source.
