# Lesson — Tier-2 whole-tree BASE leg: what the first COMPLETE run taught (2026-12-17)

Lane `tool-pairing-empty-id` @ base `f7149382f`. Report: `RESULTS/2026-12-17-tool-pairing-empty-id-base-leg.md`. Evidence: `RESULTS/evidence/tool-pairing-empty-id/base-leg/`.

## 1. `-n 4` whole-tree legs cost ≈3.0 GB RSS, not 500 MB
- Observed: peak 3064.5 MB (driver's descendant tree; 4 xdist workers + controller each import `daemon`). The earlier in-lane figure "≈500 MB at -n 4" measured the controller only. `-n 8` OOM-died against the ~2.7 GiB bash-exec ceiling; `-n 4` via `proc_run` runs under the proc-unit cgroup (`memory.max` 4 GiB, `memory.peak` 3.68 GB) — admitted, 0 refusals.
- Rule: budget ≈0.75 GB per xdist worker for daemon-importing shards; run long legs through `proc_run` (POK `proc-lane-01-admission-independent`); `-n 4` is the ceiling on this host, `-n 2` leaves ~1.5 GB headroom if the fleet is loaded.

## 2. Per-shard `--basetemp` accumulates ≈677 MB/shard — a janitor is mandatory on a 96%-full root volume
- Observed: pytest's per-worker `popen-gwN` scratch under `--basetemp=$RUN/pytest-tmp/pytest-$SHARD` reached ≈681 MB after shard_000; 16 shards ≈ 10.8 GB against ≈9.2 GB free → ENOSPC around shard 12–13, i.e. NO digest after 80 minutes.
- Fix applied mid-run: delete the shard's basetemp dir right after its `progress.tsv` row is written (janitor). Design rule: either reuse ONE basetemp for sequential shards (pytest clears it at session start) or janitor per shard — build this into the driver from the start; do not rely on `proc_stop` to retrofit (the PID-marker guard refused both graceful and forced stops of the worker's own driver).

## 3. The canon digest forms carry daemon LOG lines — compare in NODE-ID-ONLY form
- Observed: 857 GREP-FULL lines = 832 node ids + 25 daemon LOG lines that start with `ERROR   ` (captured by `^(FAILED|ERROR)`), 5 of them with per-run random UUIDs (`instance_id=<uuid>`). The `failed-digest-equality-gate.md` §4 BARE-ID pipeline (`grep | sort | sed`) keeps them → the §4 byte digests are NOT reproducible run-to-run and would manufacture false net-new entries on the fix leg.
- Rule: the DECIDING cross-leg comparison uses `grep '::' <grepfull> | sed -E 's/^(FAILED|ERROR) //; s/ - .*$//' | LC_ALL=C sort -u` (exactly the `bareid` set `sweep_digest_verdict.sh` derives); record the §4 forms for provenance only, with the pipeline ORDER stated (grep→sed→sort ≠ grep→sort→sed in bytes). This leg: NODE-ID-ONLY n=832 sha `c664bba5…`.

## 4. "Pristine export" cannot be checked with `find -newer` when cwd must be the export
- Observed: 1213 newer files after the leg — 1212 test-created (`.hypothesis` 715, `__pycache__` 482 despite `PYTHONDONTWRITEBYTECODE=1` because subprocess-spawned interpreters do not inherit the setting, `.pytest_cache`, `.pytest-scratch`, `data/instances.db`, `ensemble.json`, root `README.md`/`.gitignore`), 1 touched-but-identical tracked file.
- Rule: the substantive invariant is CONTENT IDENTITY of the base files (`git hash-object` batch vs `git ls-tree` shas: 0/18,726 differ) — prove that; enumerate the new files in an offenders list so a later pristine leg (T-16) can delete exactly those, or re-export fresh and point `PYTHONPATH` at it.

## 5. `progress.tsv` emptiness was a driver defect, not a runner defect
- The two prior attempts produced an EMPTY `progress.tsv` because the shard runner never wrote it (POK `tier2-closure-03-progress-tsv-ledger`). The driver must append one row per shard itself (`shard|nodes|status|passed|failed|errors|skipped|xfailed|xpassed|dur_s|peak_rss_mb|npar|rc`, no header, format in a sidecar) and be resumable from it. 16 rows this run.

## 6. Watchdog "hang" notices can be false — check the transcript, not `last_activity_at`
- `[system:watchdog] … stuck for 1h24m` fired while the worker was polling every 4–5 min; `get_instance_info.last_activity_at` was stale at the dispatch time. `subtree_messages` showed continuous tool calls. Adjudicate on the transcript before any revive/replace (a replace would have duplicated an 80-minute leg).

## Worked vs wasted
- Worked: `proc_run` for the long leg + 60 s polls; descendant-scoped RSS sampler; per-shard janitor; `comm`-based node-list comparison against the developer's list (0/0).
- Wasted: the worker's `proc_stop` attempts on its own driver (two refusals, ~2 min) — the janitor solved the disk problem anyway.
- Wasted: the pre-flight combined call refused by the `git_path_unexpanded` guard (df/free "before" had to be transcribed from the earlier capture) — write df/free to files in a git-free command.
