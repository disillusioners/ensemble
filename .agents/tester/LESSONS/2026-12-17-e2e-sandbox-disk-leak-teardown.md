# LESSONS — real-boot E2E sandboxes leaked 7.7 GB in 95 min (disk backstop, 2026-12-17)

Lane `fix/sidecar-notify-message-lane` · gate RESULTS `../RESULTS/2026-12-17-sidecar-notify-message-lane-gate.md`.

## 1. What happened
The real-boot harness (`tests/e2e/live_view_notify_delivery_e2e.py`) created one `mkdtemp(prefix="notify-e2e-", dir="/tmp")` sandbox per wave (code export + FAKE_HOME + data dirs + logs, ~0.65 GB). The sandbox was removed only on the clean exit path; every run that died on the outer `timeout 300`, an abort, or a crash left it standing. The harness author iterated a wave every ~6 min → 12 sandboxes = 7.7 GB → host `/` at 95.9% / 9.4 GiB free; the disk front door paused the whole lineage. Teardown (manifest-first, holder-checked): 11 sandboxes deleted, +7.09 GB.

## 2. Bulk breakdown (one sandbox, 665 MB)
`code/` export **469 MB** (plugins 86 · tests 75 · daemon 48 · frontend 15 · docs 6 · test 5 · agents 4.5 · scripts 3), `home/` **193 MB** (`.npm` 114 · `.cache` 79 — written by the builtin MCP servers' npx/uvx into the FAKE_HOME), data/sidecar-data < 0.1 MB, logs < 1 MB. No `.venv` copy existed (the harness already reused the worktree venv via `PYTHONPATH`).

## 3. The fix (commits `370895b5b`, `3ba827152`; tests/e2e only)
- Teardown on EVERY exit path: `finally` + `atexit` + SIGTERM/SIGINT handlers that raise `SystemExit`; escape guard (anchored prefix + realpath + not-a-symlink) before every `rmtree`.
- Evidence leaves the sandbox FIRST (`/tmp/notify-e2e-evidence-<ts>-<pid>/`, logs tail-capped at 2 MB and gzipped: 125 KB → 23 KB).
- Stale sweep at runner start: `/tmp/notify-e2e-<8 chars>` older than 20 min with no live `/proc` cwd/fd/environ reference; fresh (<3 min) and live dirs never touched; evidence dirs never match the glob.
- One wave max: `flock` on `/tmp/notify-e2e-wave.lock` + holder pid; a second wave exits 2 (proven live during the validation smoke).
- Per-wave cost: SPARSE pristine export (128.7 MiB vs 410–448 MB — excludes `.agents`, `tests`, `docs`, `legacy`; re-adds the one runtime read `tool-categories.json`; full-archive fallback; `daemon.__file__` import proof kept); npm/uv caches moved OUT of the wave glob (`npm_config_cache`, `UV_CACHE_DIR`) so they are shared, not per-wave.
- Disk backstop in the runner: refuses to start under 8 GiB free; per-wave size + reclaimed bytes recorded in the evidence JSON.
- Baseline test `tests/e2e/test_live_view_notify_harness_hygiene.py` (7 tests, in-process, no boot): `::test_sandbox_count_returns_to_baseline_pass_path`, `::…_forced_failure_path`, atexit net, `--keep`, escape guard, sweep (stale removed / fresh+live kept), lock refusal.
- Validation smoke on the fixed runner: wave 338.5 MiB at teardown, gone-check OK, sandbox count 0 → 0, `df` flat.

## 4. Rules going forward (every real-boot gate)
1. A sandbox-creating runner MUST tear down on every exit path AND sweep stale dirs at start — a clean-path-only teardown is a leak by design.
2. `df -B1 /` before every run; STOP under 8 GiB; max ONE live sandbox (lock, not convention).
3. Iteration loops are the leak amplifier: a 6-min loop × 0.65 GB fills a volume in under two hours — measure the per-wave footprint before iterating.
4. Teardown discipline when the leak already happened: manifest OUTSIDE /tmp BEFORE any rm, holder check (`sudo -n lsof +D` + `/proc` cwd/fd/environ), worktree-registration check (`git worktree list --porcelain`), anchored glob + realpath + one-file-system, df before/after, per-sandbox actions recorded.
5. Never pipe a long-running fixture/sandbox process into `head`/`tee` — `serve_qa_fixture.py … | head -40` wedged a worker's bash call for 15+ min (the fixture kept running; the pipeline could never return). Start with `&` + log redirect, bounded health poll, exact-PID kill.
6. The `SCENARIOS` dict is the truth, not the docstring: the first harness commit advertised `delivery/scale/negatives` but implemented only `smoke` (gate pack refused to run, argparse rc=2). Verify `grep -n "SCENARIOS = " -A 12` before dispatching a pack.
