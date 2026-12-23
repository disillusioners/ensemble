# SONIC HANDOFF v2 — suite-hardening-retire-chart

- Commission: SUITE-HARDENING (TEST-ONLY) on agents-ensemble — harden two flaky suites, production byte-identical.
- Integration branch: `feature/suite-hardening-retire-chart` (pushed to `origin/latest` with an explicit refspec).
- Base: `2e45d516bdc88265c8db96a4d95e6b4f8572abf5` (= `origin/latest` at plan-open = peeled tag `v0.32.139`).
- Base of the Tier-2 comparison: `2e3c59f7222c84b94bba15c42453fbe10c00c507` (peeled tag `v0.32.131`).
- Measured tip: `be636fec9` (both cures merged). The pushed tip adds exactly ONE docs-only commit (this file);
  the two test files are byte-identical between `be636fec9` and the pushed tip.
- Merge order: slot 1 = Module A (`526d2c313`), slot 2 = Module B (`be636fec9`). The two modules touch disjoint
  files and disjoint mechanisms — no cross-module conflict, and the merge order is not load-bearing.
- Scope fence honoured: NOTHING outside `tests/` changed. No release cut, no tag, no stage, no promote,
  no daemon restart, no `.env`/secret write, no `systemctl`, `releases/current` untouched.

## Files touched across modules

- Module A — branch `sonic/suite-hardening-retire`, commit `4352aa50f`, base `2e45d516`:
  - `tests/unit/test_worktree_retire.py` (+612 / -24)
- Module B — branch `sonic/suite-hardening-chart`, commit `b4c737fdc`, base `2e45d516`:
  - `tests/test_chart_tools_reuse_integration.py` (+392 / -32)
- Integration — merge commits `526d2c313` (slot 1) and `be636fec9` (slot 2); this HANDOFF commit.
- Whole-lane diff vs base `2e45d516`, exactly two files:
  `git diff --name-only 2e45d516 HEAD` → `tests/test_chart_tools_reuse_integration.py`, `tests/unit/test_worktree_retire.py`
- Production paths byte-identical (verified at the integration tip):
  - `git diff --stat 2e45d516 HEAD -- daemon/ scripts/ agents/ config* pyproject.toml test/ tests/unit/agents/` → EMPTY
  - `scripts/maintenance/worktree_retire.py` sha256 `20b74c483e91973cf7798b48372adf10686ffe0c3164c5af507655c4b0e23063` (base == tip)
  - `daemon/tools/chart_tools.py` sha256 `ee95bd3b2f3e1747077231b0252bc0e98d3553b2dc540923a8cb0db50dcbf48a` (base == tip)
  - `daemon/services/completion_registry.py` sha256 `577951acdfca4fe3a08437759fae38d5d450e022c5cbc164900a8cf9499bb28e` (base == tip)
  - `daemon/repositories/instance/repository.py` sha256 `4abf8289d952cc58d524680d77d1b45dd50ffc9d55dc3fd662d77fb93c08ab19` (base == tip)

## What changed

### Module A — retire-control flake (test-side cure, instrument untouched)
Root cause: the df positive control in the PRODUCTION instrument (`scripts/maintenance/worktree_retire.py`,
`measurement_positive_control` :1882-1925) writes 64 MiB into the receipt dir and requires the FILESYSTEM's
`df` USED counter to rise by >= 32 MiB (`CONTROL_DF_RISE_BYTES` :123) and to return to baseline afterwards.
The control is FAIL-CLOSED: `run_positive_controls` (:1929-1960) + the exit path (:2603/:2650) return
`EXIT_CONTROL` (rc=2). Under `pytest -p xdist -n 2` both workers used the SAME tmpfs (`_non_tmp_base` -> /dev/shm),
so the sibling's identical 64 MiB write+delete cycle masked the rise — and the rc=2 cascade then failed
WHICHEVER tests on that worker asserted `run.rc == 0`. That is why the failing node id moved every run
(10 / 3 / 4 / 6 / 7 / 2 failures across 6 runs; measured `rise_bytes` 7 540 736 - 29 368 320 vs the 32 MiB threshold).
Cure (both halves, test file only):
1. PER-WORKER FILESYSTEM ASSIGNMENT — the scratch base is now DISCOVERED at runtime from `/proc/self/mounts`
   (tmpfs only, `/tmp`-rooted mounts dropped, writable, >= 256 MiB free, one entry per device id, ordered by
   path so every process derives the same order) and picked by the worker's index (`PYTEST_XDIST_WORKER`).
   On this host: gw0 -> `/dev/shm` (dev 28), gw1 -> `/run/user/1000` (dev 46).
2. EXCLUSIVE MEASUREMENT WINDOW — `fcntl.flock(LOCK_EX)` held around every control-bearing instrument
   invocation (the single choke point `run_retire()`), released in `finally`, on a lock file that lives ON
   the measured filesystem and is keyed by its device id. Same fs => serialise; different fs => no contention.
Non-vacuity is shipped, not asserted: a positive leg (real receipt: `measurement=pass`, `write_ok`, `delete_ok`,
`rise_bytes 67 108 864 >= 33 554 432`), a NEGATIVE leg (in-memory-only threshold raise -> the control returns
`(False, detail)`, `write_ok False`; no file touched), a MASKING HAZARD leg (a concurrent write+delete cycle
collapses the rise to 0 — the exact RED the old code suffered) and an EXCLUSION leg (a lock-taking writer
cannot overlap the shipped window). Counterfactual: `-n 4` with the window disabled -> 2 failing nodes; with it
-> green. No existing assertion was changed, weakened, skipped or xfailed.

### Module B — chart-walk flake (test-side cure, production untouched)
Root cause: the charter-reuse walk's side task `_complete_charter_after_enqueue` used a FIXED 10 ms sleep and
then flipped the charter row to terminal through a thread hop, racing the harness's own terminal->RUNNING revive
commit. When the side task's terminal commit landed first, the later `running` commit won, the row was left
`running`, and the NEXT call's status pre-check (`daemon/tools/chart_tools.py:460`) read `running` ->
`mode=busy-reject prior_status=running`, so the reuse path was never entered (`_inflight_reuse` never fired).
The read itself is NOT stale: `SQLModelInstanceRepository.get()` opens a fresh session and the engine is
file-backed SQLite with WAL + NullPool, so every read sees the latest COMMITTED data — the defect is COMMIT ORDER.
Cure: the fixed sleep is GONE. The side task now waits on a two-phase STATE BARRIER — (1) the harness's
terminal->RUNNING flip is durable (the flip ledger grows only after `session.commit()` returned) AND
(2) the `running` status is OBSERVABLE through a fresh WAL/NullPool session read — then publishes the completion,
flips the row back to terminal, AWAITS that commit, and verifies the terminal status is observable. The terminal
commit is therefore strictly later in SQLite's commit order than the `running` commit. `delay_seconds` was removed;
all 16 call sites updated. New legs: `TestT8BusyRejectReachability` (a genuinely `running` charter is STILL
busy-rejected — the guard was not turned into a no-op) and `TestT9BarrierFailsLoudly` (bounded, loud failure).
The production-side option (busy-check WAITING for a terminal status instead of returning BUSY immediately) was
NOT implemented — it is a real behaviour change under load and belongs to the front door's separate submission.

### Measured before/after (same harness everywhere: `pytest -p xdist -n 2 <file>`)
- retire-control, BASE `2e3c59f72` (3 runs): 10 / 3 / 4 failing nodes (64 / 71 / 70 passed), 66.5-67.0 s each.
- retire-control, HEAD `2e45d516` (3 runs): 6 / 7 / 2 failing nodes (68 / 67 / 72 passed), 66.6-71.1 s each.
  => 6/6 runs failed before the cure; aggregate 32 failing node-executions, 412 passed.
- retire-control, INTEGRATION `be636fec9` (3 runs): 0 failing nodes (78 passed / 1 skipped each),
  72.41 / 70.76 / 70.97 s; serial `-p no:xdist` 1/1 PASS (133 s); `-n 4` forced contention 2/2 PASS (70.11 / 66.04 s).
- chart-walk, BASE `2e3c59f72` (3 runs, developer): 1 run failed (2 nodes) / 2 clean.
- chart-walk, HEAD `2e45d516` (3 runs, developer): 0/3 failed.
- chart-walk, BASE `2e45d516` unfixed file (12 runs, Module B coder): 9/12 PASS, 3/12 FAIL —
  run 4 `test_third_call_revives_revived_charter_unchanged`, run 6 + run 8
  `test_second_call_revives_same_charter_via_real_enqueue`; the two named nodes alone 11/12 PASS.
- chart-walk, INTEGRATION `be636fec9`: full file 10/10 PASS (13 passed each, 14-21 s); the three named nodes
  (the two named ones + `test_same_caller_charter_continuity_across_caller_revival`) 10/10 PASS (3 passed each).
=> 24 runs at the integration tip, 0 failures.
Host quietness: the host was NOT quiet — loadavg 1.98-7.03 across the measurement windows (other lanes live
on this host throughout; one ran the PRE-cure suite on /dev/shm concurrently). Windows and per-window loadavg
before/after are recorded in the developer's report.

## What is UNTESTED

- NO whole-tree / whole-suite regression pass (fence: targeted runs only) — no other test file in the repo was
  executed against this tip. The two changed files are green; everything else is UNVERIFIED at this tip.
- Module A: the no-tmpfs fallback tier (shared ext4) never ran on this host (two tmpfs are available) — the path
  where the lock is the ONLY defence is untested.
- Module A: flock behaviour when a holder is SIGKILLed (the kernel releases it) is not explicitly exercised.
- Module A: the `/proc/self/mounts` discovery is Linux-specific; the non-Linux path is untested.
- Module A: the lock binds only processes that TAKE it — a non-cooperating writer is outside the proof (see risks).
- Module B: the production busy-reject path under REAL concurrent load is not exercised by this file; the
  in-flight `_inflight_reuse` guard is covered by the sibling unit file `tests/test_chart_tools.py`
  (Module B coder ran it: 43/43 PASS — that run was in the module worktree, not at the integration tip).
- Module B: the barrier's 0.5 s bound on a pathological host (SQLite commit > 0.5 s) is a designed loud failure
  that was not exercised on a slow host.
- The AFTER numbers were measured at `be636fec9`; the pushed tip differs by ONE docs-only commit (this file).
- The plan-open `explore()` timed out twice (ONE logical call under the retry gate) and the `pok_query` fallback
  returned a single related row — so the briefs carried the developer's own file-level analysis, not stored
  experience. That gap is carried here rather than papered over.

## Known risks

- Module A (residual interference): the exclusive window binds only lock-taking processes. A non-cooperating
  writer moving ~64 MiB on the SAME filesystem during a window can still collapse the rise — observed live: another
  lane ran the PRE-cure version of this suite on `/dev/shm` concurrently. The class closes only once every lane
  adopts the lock. gw1's anchor (`/run/user/1000`) is quieter than gw0's.
- Module A (single-filesystem hosts): if the host exposes one tmpfs only, all workers share it — the lock
  serialises them (correct) but wall time approaches the serial time for control-bearing invocations, and the
  shared counter also carries non-cooperating host drift against the 64 MiB return tolerance.
- Module A (lock file): a 0-byte mode-644 lock file is left in the mount point by design — unlinking it would
  break the "same path => same lock" contract.
- Module A (anchor race): free space is read at discovery time; if `/run/user/1000` dips below 256 MiB between two
  workers' startups, one worker may see 2 anchors and the other 1, so they may share a filesystem — the lock still
  covers it (correctness holds; distinctness does not).
- Module A (window scope): the window wraps the WHOLE instrument invocation, not only the df leg, so the
  serialised section under real contention is larger than the measurement itself.
- Module B (coupling to the harness): the barrier depends on the harness's `_do_revive` appending to `revive_flips`
  AFTER `session.commit()`. A refactor that moves the append makes the barrier time out LOUDLY (T9 prevents silent
  proceeding) rather than silently pass.
- Module B (bound relaxed): the latency sanity bound was relaxed 100 ms -> 1000 ms with a documented rationale; the
  recorded `delta_ms` is now a harness artefact (reuse carries a real DB commit, spawn is a 10 ms stub).
- Integration seam: none identified — the modules are disjoint in files and mechanisms. The only shared surface is
  the host's tmpfs used-counter, which Module A's window now serialises; Module B's SQLite database lives under
  `tmp_path` and is per-test.
- Tool anomaly (Module A, reported by the coder as anomaly 67874d01): the filesystem `edit_file` ignored its
  `workdir` once and wrote the first edit into the MAIN worktree `/home/nea/ensemble-src`. It was reverted in the
  same session and the file verified byte-identical (sha256 `0e7cc791...` both sides); the developer independently
  re-verified the main worktree clean for all three touched paths.
- Host noise: every measurement in this lane ran on a shared, non-quiet host (loadavg 1.98-7.03).

## How to verify

Run in the integration tree (or any checkout at the pushed tip) with the venv python:

    cd <tree>
    PY=/home/nea/ensemble-src/.venv/bin/python

    # Module A — the Tier-2 gate's setting (expect 78 passed / 1 skipped, rc 0, every run)
    $PY -m pytest -p xdist -n 2 tests/unit/test_worktree_retire.py -q --no-header -r fE
    # Module A — serial (the cure does not depend on xdist)
    $PY -m pytest -p no:xdist tests/unit/test_worktree_retire.py -q --no-header -r fE
    # Module A — forced contention (4 workers over 2 anchors)
    $PY -m pytest -p xdist -n 4 tests/unit/test_worktree_retire.py -q --no-header -r fE
    # Module B — the charter-reuse walk
    $PY -m pytest -p xdist -n 2 tests/test_chart_tools_reuse_integration.py -q --no-header -r fE
    # Module B — the three nodes that used to trip
    $PY -m pytest -p xdist -n 2 \
      "tests/test_chart_tools_reuse_integration.py::TestT1RealDispatchReviveWalk::test_second_call_revives_same_charter_via_real_enqueue" \
      "tests/test_chart_tools_reuse_integration.py::TestT1RealDispatchReviveWalk::test_third_call_revives_revived_charter_unchanged" \
      "tests/test_chart_tools_reuse_integration.py::TestT5FanOutScoping::test_same_caller_charter_continuity_across_caller_revival" \
      -q --no-header -r fE

Expectation: rc 0 and zero failures on every run above (the developer's integration-tip campaign: 24/24 runs green,
plus 2/2 at `-n 4`). If the retire-control suite fails again, read `rise_bytes` in
`receipt["positive_control"]["detail"]["measurement"]` FIRST — a rise below 33 554 432 means the df control was
masked (an external writer), not that a test regressed. Confirm the production path stayed byte-identical:

    git diff --stat 2e45d516bdc88265c8db96a4d95e6b4f8572abf5 HEAD -- daemon/ scripts/ agents/ config* pyproject.toml   # EMPTY
    sha256sum scripts/maintenance/worktree_retire.py daemon/tools/chart_tools.py daemon/services/completion_registry.py

## Bash-raises used

none. Every command ran inside the default <= 600 s budget. The long measurement campaigns (6 BEFORE windows,
24 AFTER runs) were executed as BACKGROUND `proc` jobs (`/tmp/sh/before_all.sh`, `/tmp/sh/after_all.sh`), not as
blocking bash calls and not as raises.

## Complexity self-assessment

`medium` — the verdict assessed at plan-open (after the explore and the module split) and NOT softened.
Two disjoint single-file, TEST-ONLY changes, each with a diagnosed root cause and a bounded fix shape; no
production behaviour change, no cross-module coupling, no release/stage/promote in scope. The one judgement call
that could have pushed this higher — Module B's production-side option (busy-check waiting for a terminal status
instead of returning BUSY immediately) — was deliberately EXCLUDED and left to the front door's separate Emperor
submission, which kept this lane test-only and medium. No handover was raised; no complexity override occurred.
Residual complexity is recorded above (the single-filesystem-host path and the non-cooperating-writer path are
UNTESTED, not unknown-but-assumed).
