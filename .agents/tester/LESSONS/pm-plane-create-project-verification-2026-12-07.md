# Lessons — PM `plane_create_project` grant, independent verification (2026-12-07)

Lane `feature/pm-plane-create-project` @ `2928dbb4f` (parent `1308f8c5f`). Full report: `RESULTS/2026-12-07-pm-plane-create-project-independent-verification.md`.

## 1. A loose dir-glob pack grew 3.3× under a stale registration — and nothing noticed until it was run

`regression_unit_loose_m_r` was registered 2026-09-07 at 1,890 nodes / 66 s. On 2026-12-07 it collects **6,283 nodes** and its own `timeout 280s` fires at 281 s on two identical runs — no `-rf` summary, no node ids, **zero evidence** from ~9.5 minutes of wall clock. The registration row had not been re-measured in three months. Lesson: a pack row's node count is a measurement with a shelf life; a "FAIL-by-baseline" row that nobody re-runs quietly becomes a TIMEOUT row. Fix obligation (test code only): split per letter (or `test_p[a-l]*` / `test_p[m-z]*`), re-measure, re-register.

## 2. TTQA on a timed-out dir-glob pack: narrow to the band that contains the lane's files

The lane's 4 files all live in `tests/unit/test_p*.py`. Re-running that band with the pack's own flags (`-n auto`, per-test `timeout=30` from the ini) on both legs completed in 179 s / 113 s and produced a clean dual-side digest (net-new 0). This converted "pack TIMEOUT, no verdict" into "lane-relevant band ≡ parent" without raising any cap. Pattern: when a glob pack times out, do not re-run the glob — run the smallest glob slice that still covers the declared blast radius, dual-side.

## 3. `uv run` picks the worktree-local `.venv`, not the canonical venv — know which interpreter the pack uses

The pack's `uv run pytest` resolved to `<worktree>/.venv` (Python **3.14.7**), while the PACKS.md invocation rows use `/home/nea/ensemble-src/.venv` (Python **3.13.15**). The first static-lane worker did not find the worktree-local venv and reported the canonical one. Comparison validity is preserved as long as both legs share an interpreter, but parity with the developer's run needs the lane's own venv: run the lane-relevant set once on `<worktree>/.venv/bin/python`. Also set `UV_OFFLINE=1` when a pack uses `uv run` in a no-network lane (uv would otherwise try to sync).

## 4. Import-origin probes: use `os.environ`, never `sys.environ`

The runner template's import fence (`os.path.realpath(daemon.__file__)` under `PYTHONPATH`) read `PYTHONPATH` from `sys.environ` and raised `AttributeError: module 'sys' has no attribute 'environ'` on two independent workers; both corrected it to `os.environ` (same assertion) and the fence then printed the origin on every leg. Root cause of the missing attribute is recorded in the RESULTS addendum; the operational rule does not depend on it: `os.environ` is the portable form, and an import-fence probe that crashes is not a fence.

## 5. `PYTHONDONTWRITEBYTECODE=1` must cover probes, not only test runs

An ad-hoc provenance probe run with cwd = the lane tree wrote three gitignored `cpython-313.pyc` files into a worktree promised read-only (tracked tree stayed clean; the files were removed exactly afterwards). Lesson: put the variable in the shell's default prefix for the lane (`export PYTHONDONTWRITEBYTECODE=1`), not only in the pytest runner.

## 6. A read-only git command against the main checkout is still a fence breach

One worker ran `git ls-tree -r --name-only HEAD -- daemon` inside `/home/nea/ensemble-src` to compare module sets. It read only committed objects and wrote nothing — but the fence said "do not read or touch the main checkout", and the worker had to disclose it as CRITICAL. Lesson for dispatch wording: enumerate the forbidden form explicitly ("no `git` command against the main checkout, read-only ones included; derive any comparison from `git ls-tree <sha>` run inside the lane worktree, which sees the same object database").

## 7. Verify tracked paths before dispatching a file list

Three paths in the commission did not exist as written (`tests/packs/…` → `test/packs/…`; `tests/unit/tools/test_plane_catalog_artifact_integrity.py` → `tests/unit/test_plane_catalog_artifact_integrity.py`; `tests/unit/test_frozen_tool_name_discovery.py` → `tests/unit/tools/…`). One of them would have turned a single-invocation dual-side run into a pytest usage error. Pattern: the first step of every test dispatch is `for f in …; do [ -f "$f" ] || echo MISSING "$f"; done`, with `git ls-files | grep -F "$(basename "$f")"` as the fallback.

## 8. Count pin vs set pin — make the division of labour explicit and prove it by mutation

The lane's new pin counts `plane_create_project` ×1 and `plane_*` == 29. Mutation matrix: REMOVE → count pin RED + census RED; DUPLICATE → count pin RED only (the census compares sets, a duplicate collapses — GREEN 15/15); SWAP (count unchanged) → census RED + `test_all_allow_entries_resolve` RED, count pin GREEN by design. Lesson: a set-based census is blind to duplicates and a count-based pin is blind to swaps; a grant needs both, and the only proof is the sibling-arm matrix (each mutant against every vehicle), not the cited arm alone.

## 9. Naive `grep -c` on a verb that is a prefix of another verb

`grep -c plane_create_work_item` is 2 at baseline because `plane_create_work_item_comment` exists — it can never reach 0 after a swap. Quote the token (`'"plane_create_work_item"'`) or count at the JSON level.

## 10. Pack runs write logs into the tree unless `DAEMON_LOG_DIR` is pointed outside

The first owning-pack run created a gitignored `data/logs/ensemble.log` (1.19 MB) in the worktree — not a pytest cache, so a "remove pytest caches" cleanup rule did not cover it. Point `DAEMON_LOG_DIR` at the scratch root for pack runs, and diff `git status --porcelain --ignored` before/after every run.

## 11. Adjudicate garbled worker output as interim, not as a report

One completion message arrived as free text with leaked tool-call markup and no results. It was treated as interim and the worker was revived once with "deliver ONE structured plain-text report"; the second delivery was complete. Never aggregate from a message that carries no rc, counts or artefacts.
