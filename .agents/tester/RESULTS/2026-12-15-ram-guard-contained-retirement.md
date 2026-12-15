# 2026-12-15 — RAM-guard contained-execution retirement — independent verification

**Verdict: PASS** — 0 blockers. 1 finding-free in the fixed scope; notes recorded in §8.

| | |
|---|---|
| Branch | `fix/ram-guard-contained-exec-retire` |
| Worktree | `/home/nea/ensemble-src-wt-ram-guard-fix-20261215` |
| Pinned tip | `b3b567253acc7aaf28214e85250264969b036cfc` (verified 3×: pre/post every leg) |
| Base | `d7d6224d7` |
| Delta | 13 commits, 22 files, +2148 / −72 |
| Legs run by | 10 worker instances (dispatch: tester leader). No test executed by the leader. |
| Legs failed | 0 |
| Mutations | 10 sub-mutations, 10/10 RED, 10/10 restored GREEN, every sha256 POST == PRE |

---

## 1. Environment statement

- Interpreter: `/home/nea/ensemble-src/.venv/bin/python` — CPython **3.13.15** (absolute path; the worktree has **no venv** by design).
- Third-party deps: `/home/nea/ensemble-src/.venv/lib/python3.13/site-packages` — **the SOURCE TREE's venv, the same one the previous reviewer used**. No dependency drift: the 22-file diff changes no `pyproject.toml` / `uv.lock`.
- `PYTHONPATH=<worktree>`; `daemon.__file__` = `/home/nea/ensemble-src-wt-ram-guard-fix-20261215/daemon/__init__.py` → **resolves INSIDE the worktree** (verified on every leg).
- Env fence: per-variable scrub (`-u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES`); **never** the `env -u POSTGRES_*` glob; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly (never `env -u`); `PYTHONDONTWRITEBYTECODE=1`; `-p no:cacheprovider`; no `uv run`; nothing installed; no env VALUE printed anywhere.
- Pinned tree never modified: `git status --short` empty before and after every leg; HEAD unchanged.
- ⚠️ Live host RAM guard refused bash **9×** during the preflight/scope legs (`ram_limit_exceeded`, `reason: budget-reservation-saturated`, `containment: none`, `killed_at: null`) — e.g. `fleet_limit_bytes 5,840,373,350` vs `fleet_reserved_bytes 5,905,580,032`, `fleet_remaining_bytes −65,206,682`. This is the starvation class the branch repairs, reproduced live during verification; nothing was armed and nothing was killed.

---

## 2. Section D — scope verification (PASS)

`git diff --stat d7d6224d7..HEAD` → 22 files:

```
 daemon/services/ram_guard/__init__.py              |  15 +-
 daemon/services/ram_guard/budget.py                |  12 +
 daemon/services/ram_guard/errors.py                |  23 +-
 daemon/services/ram_guard/guard.py                 | 474 +++++++++++++-
 daemon/services/ram_guard/platform/base.py         |   8 +-
 daemon/services/ram_guard/platform/linux_cgroup.py | 178 +++++-
 daemon/services/ram_guard/platform/linux_tracked.py|  11 +-
 daemon/services/ram_guard/spawn.py                 |  34 +-
 daemon/services/ram_guard/verdict.py               |  11 +
 daemon/tools/bash.py                               |  56 +-
 daemon/tools/proc_tools.py                         |  54 +-
 docs/guidelines/README.md                          |   2 +-
 docs/guidelines/guideline-ram-guard-contained-retirement.md | 59 ++
 docs/runbooks/ram-guard-and-unit-bounds.md         |  30 +-
 tests/helpers/ram_guard_lane_doubles.py            |   8 +-
 tests/tools/test_bash_ram_guard.py                 | 191 +++++-
 tests/tools/test_proc_ram_guard.py                 | 129 +++-
 tests/unit/services/test_ram_guard_errors.py       |  15 +-
 tests/unit/services/test_ram_guard_fix_cluster_g.py| 213 +++++++
 tests/unit/services/test_ram_guard_fix_cycle_a.py  |   6 +-
 tests/unit/services/test_ram_guard_reservation_leaks.py | 685 ++++++++++++++++++++-
 tests/unit/services/test_ram_guard_spawn_truth.py  |   6 +-
 22 files changed, 2148 insertions(+), 72 deletions(-)
```

- **Allowlist** (`ram_guard/`, `platform/`, `bash.py`, `proc_tools.py`, `tests/`, `docs/`): complement filter
  `git diff --name-only d7d6224d7..HEAD | grep -vE '^(daemon/services/ram_guard/|daemon/tools/(bash|proc_tools)\.py|docs/|tests/)'` → **exit 1, empty** ⇒ **zero out-of-scope files**.
- **Forbidden-identifier greps (production diff = `daemon/` only, `--unified=0` to discriminate `+`/`-` from context):**

| Identifier | Prod hits | ± lines | Verdict |
|---|---|---|---|
| `fleet_limit` | 1 (context) | 0 | untouched |
| `fleet_budget_bytes` | 0 | 0 | untouched |
| `_paper_of` | 0 | 0 | untouched |
| lane cap (`lane_budget_bytes`/`lane_limit`/`lane_fraction`) | 0 | 0 | untouched |
| `floor_bytes` | 2 (context) | 0 | untouched |
| `RAM_GUARD_SWEEP_EVERY_TICKS` | 1 (context) | 0 | **still 25** (guard.py:147) |
| `_exec_deny_unit_spawn` | 0 anywhere in diff | 0 | **still False** (guard.py:359 ctor default; config.py:1885 default False; `config.py` not in changed-file set) |
| `setsid` / `setuid` / `start_new_session` / `KillMode` / `--uid` / `--gid` | 0 | 0 | zero in the full 2921-line diff |

- **Frontend: ZERO files changed.** `git diff --name-only … | grep -c frontend` → 0; `git diff --stat … -- frontend` → empty. All 22 paths under `daemon/`, `docs/`, `tests/`. ⇒ **FE web-automation leg is N/A** for this daemon-internal change.
- **Scope: PASS.**

## 3. Section E — doc-only check on `2bfb42b6f` (PASS)

`git show 2bfb42b6f` — 6 files, 115+/9−; its `.py` numstat = `1/1` (errors.py) + `24/0` (guard.py) + `5/2` (linux_cgroup.py) = 33 changed `.py` lines. Read line by line (not the commit message):

| Hunk | Enclosing construct | Verdict |
|---|---|---|
| errors.py `−433/+433` (`36-key` → `38-key`) | docstring of `build_refusal_envelope` | docstring ✓ |
| guard.py `+1120..+1129` (10 lines) | docstring of `RamGuard._holders_view` (closes `"""` at 1132; executable at 1133) | docstring ✓ |
| guard.py `+2532..+2538` (7 lines) | docstring of the sweep method (closes 2539; `with self._lock:` at 2541) | docstring ✓ |
| guard.py `+2661..+2667` (7 lines) | docstring of `_unit_dir_present` (closes 2668; executable at 2669) | docstring ✓ |
| linux_cgroup.py `−497,−498/+497..+501` | `#:` comment block above `NO_CONTROLGROUP_LATCH_MAX = 512` (constant not in hunk) | `#:` comment ✓ |

**Zero executable `.py` lines.** **Doc-only: PASS.**

---

## 4. Section A — test runs (all PASS, zero failures, zero timeouts)

Every invocation wrapped `timeout 300`; one file / one pack per invocation; no `-x`; no pack script ran a second pack.

| Leg | Invocation (unit) | Quoted summary line | Result |
|---|---|---|---|
| A1 | `tests/unit/services/test_ram_guard_reservation_leaks.py` | `60 passed in 4.32s` | PASS |
| A2 | `tests/unit/services/test_ram_guard_fix_cluster_g.py` | `21 passed in 0.99s` | PASS |
| A3 | `tests/unit/services/test_ram_guard_guard.py` | `48 passed in 0.85s` | PASS |
| A3 | `tests/unit/services/test_ram_guard_spawn_truth.py` | `10 passed in 0.53s` | PASS |
| A3 | `tests/unit/services/test_ram_guard_errors.py` | `23 passed in 0.71s` | PASS |
| A3 | `tests/unit/services/test_ram_guard_verdict.py` | `20 passed in 0.53s` | PASS |
| A4 | `tests/tools/test_bash_ram_guard.py` | `89 passed, 1 warning in 16.40s` | PASS |
| A5 | `tests/tools/test_proc_ram_guard.py` | `65 passed in 8.28s` | PASS |
| A5 | `tests/tools/test_ram_guard_fairness.py` | `6 passed in 7.96s` | PASS |
| A6 | pack `ram_guard_fix_cycle_unit_test.sh` | `179 passed in 7.83s` / `RESULT: PASS` | PASS |
| A6 | pack `ram_guard_reservation_unit_test.sh` | `75 passed in 4.77s` / `RESULT: PASS` | PASS |
| A6 | pack `ram_guard_fleet_harness_unit_test.sh` | `63 passed, 1 warning in 5.91s` / `RESULT: PASS` | PASS |
| A6 | pack `ram_guard_truth_unit_test.sh` | `20 passed in 2.47s` / `RESULT: PASS` | PASS |
| A7 | pack `ram_guard_budget_unit_test.sh` | `13 passed in 3.52s` / `RESULT: PASS` | PASS |
| A7 | pack `ram_guard_kill_ordering_unit_test.sh` | `12 passed in 0.67s` / `RESULT: PASS` | PASS |
| A7 | pack `ram_guard_platform_gate_unit_test.sh` | `26 passed in 5.30s` / `RESULT: PASS` | PASS |
| A7 | pack `ram_guard_breachless_refusal_unit_test.sh` | `4 passed in 0.84s` / `RESULT: PASS` | PASS |

**Totals: 760 nodes, 0 failed, 0 skipped, 0 timeout.**
- Named nodes all green: T1 (+ both negatives), T2 (+ sweep companion), T3, T5 (+ companion), slow-start, F7 pins A & B, NF-2 (both fake-runner + stop-argv), T4 latch, NF-1 sub-tick forward + mismatch negative (bash & proc), NF-3 top-N & cap, envelope-holders.
- Known flake `tests/tools/test_bash_ram_guard.py::TestRealBallooningTree::test_the_whole_tree_is_killed_and_the_envelope_is_returned` **PASSED in the main run**; isolated ×3 re-run not needed (special handling applies only on failure).
- Node-count **drift vs PACKS.md row stamps** (report-only, all measured HIGHER): fix_cycle 179 (row 173), reservation 75 (row 60), budget 13 (row 12), platform_gate 26 (row 25); kill_ordering 12, truth 20, fleet_harness 63, breachless 4 = rows. Rows stamped at earlier tips.

---

## 5. Section B — mutation proofs (10/10 RED, 10/10 restored GREEN, sha256 PRE == POST)

All mutation work was done on **off-tree copies** (`git worktree add --detach <tmp> b3b567253…` under `/home/nea`), never in the pinned worktree. Copies were removed and `git worktree list` confirmed them absent. Pinned worktree HEAD and clean status re-verified after.

| # | Mutation | Target node | RED quote | GREEN after restore | sha PRE == POST |
|---|---|---|---|---|---|
| 1 | `guard.py` ← base `d7d6224d7` | reservation_leaks::TestTheContainedExecRetirement::test_a_finished_contained_exec_is_retired_at_lane_exit | `TypeError: RamGuard.release() got an unexpected keyword argument 'unit_stopped'` at reservation_leaks.py:1853 | `1 passed in 2.66s` | `22b0554e…ea20eab` |
| 2i | `RAM_GUARD_UNIT_EMPTY_TICKS` 2→3 (guard.py:154) | …::test_an_empty_cgroup_is_retired_by_the_tick_path | `AssertionError: the tick path did NOT retire the proven-empty unit` at :2002 | `1 passed in 3.21s` | equal |
| 2ii | tick-path retire gate neutered (guard.py:1943, `if False and empty_retire and …`) | …::test_an_empty_cgroup_is_retired_by_the_tick_path | same assertion at :2002 (the intended assertion) | `1 passed in 2.39s` | equal |
| 3 | `linux_cgroup.py` ← base | fix_cluster_g::test_a_lingering_unit_warns_about_no_controlgroup_once | `assert 5 == 1` at fix_cluster_g:355 (5 WARNING lines for one unit) | `1 passed in 0.65s` | `0fbcc757…21ce483` |
| 4a | `bash.py` + `proc_tools.py` ← `2afc737fa` | test_bash_ram_guard::TestTheContainedExecFastPath::test_a_subtick_contained_exec_is_retired_on_the_stop_confirmation | `AssertionError: []` at :2202 (`release_calls == []`) | `1 passed in 1.75s` | `d310ebc5…` / `03d0e0b0…` |
| 4b | same | test_proc_ram_guard::TestTheContainedExecFastPath::test_a_subtick_contained_exec_is_retired_on_the_stop_confirmation | `AssertionError: []` at :1704 | `1 passed in 2.08s` | equal |
| 5a | remove 1024-char cap (`_render_holders`) | TestTheHoldersViewBounds::test_the_holders_line_is_capped | `assert 1487 <= 1024` | `1 passed` | equal |
| 5b | remove top-8 cut (`rows[:limit]` → `rows`) | TestTheHoldersViewBounds::test_the_holders_view_is_cut_to_the_top_n | `assert 10 == 8` | `1 passed` | equal |
| 6a | remove `_sweep_skip_persistent_unit` block + continue | TestTheContainedExecRetirement::test_a_never_exec_d_unit_with_a_present_dir_survives_the_sweep (PIN A) | `the sweep retired a contained unit that never ran` | `1 passed` | equal |
| 6b | over-broad gate (`if False and not dir_present`) | …::test_a_dir_gone_orphan_is_still_sweep_reachable (PIN B) | `a dir-gone orphan was NOT reclaimed by the sweep` | `1 passed` | equal |
| 7 | remove `unit_seen_non_empty` requirement (`_empty_unit_retire_ready`) | …::test_a_slow_start_payload_keeps_its_reservation | `the leg retired a unit that never ran (the slow-start hazard)` | `1 passed` | equal |

No mutation failed to turn its node RED. **Mutation proofs: PASS.**

---

## 6. Section C — mock fidelity (2 NOTEs, 0 BLOCKERs)

| Q | Answer | Evidence |
|---|---|---|
| Q1 — do T1/T2 cgroup.procs probes exercise the real enforcer? | **Layered, not vacuous.** Guard's own `_unit_cgroup_empty` (guard.py:2154) DOES execute (called from `_sample_record` at guard.py:1866), incl. its containment/enforcer/checker/unit guards and exception-swallow; only the platform beneath is scripted. `fix_cluster_g:397` uses the **real** `LinuxCgroupEnforcer.unit_cgroup_empty` (linux_cgroup.py:1220) reading a real `cgroup.procs` file via `_cgroup_procs_empty` (1363-1375). | guard.py:2154-2187; reservation_leaks.py:1095-1125, 1933/1979/1985/1991; fix_cluster_g.py:397-415 |
| Q2 — NF-2 fake-runner: injected runner vs module `run` | **Consistent, no defect.** Tests 1&2 assert on module `run` (production `release_armed`→`release`→`cleanup_unit` uses module `run`); test 3 asserts on the INJECTED runner (production `cleanup_unit` does `runner = runner or run`). | bash_ram_guard.py:455-476, 466-467, 502-509; linux_cgroup.py:913-932, 1345 |
| Q3 — NF-1 lane test: guard reached? | **PROVEN.** `assert fake_guard.release_calls == ["tracking-1"]` (:2202) can only pass if production called `guard.release(...)`; negative counterpart asserts `release_calls == []` (:2231). | bash_ram_guard.py:2175-2205, 284; proc_ram_guard.py:1682-1709 |
| Q4 — live-shaped (HOME-derived) paths? | **None — all tmp_path-fenced.** The only fixed non-tmp literal (`/tmp/ram-guard-fallback-probe`) is a volatility probe asserting no write (returns False). | fix_cluster_g.py:206-208 |

**NOTEs (not blockers, no action required):**
1. `test_ram_guard_reservation_leaks.py:1095-1125` `_ScriptedUnitState.unit_cgroup_empty` — scripted platform double; the double **does** drive real sequences incl. non-empty→empty×2 (`:1979`, `:2054`).
2. `test_ram_guard_fix_cluster_g.py:402-404` `_cgroup_dir_for` monkeypatch — legitimate seam stub for a file-**content** claim; directory resolution covered separately by the M2/T4 tests.
3. Coverage gap: no T1/T2 case drives `cgroup_empty=None` (probe-failure path). Guard handles it (guard.py:2184-2187 → None → no flip, no non-empty observation); structurally supported by the double default but **unexercised**.

---

## 7. Coverage note — 5 of 9 claimed files are covered by NONE of the 8 packs

Pack→file coverage read from the scripts: `fix_cycle`→fix_cluster_g/fix_cycle_a..f1…; `reservation`→reservation_leaks/ledger; `fleet_harness`→errors/events/harness; `truth`→reconcile_fence/spawn_truth.

**Not referenced by any shell script in the repo (bare-invocation PACKS.md rows only):**
`tests/unit/services/test_ram_guard_guard.py` (row 6012), `test_ram_guard_verdict.py` (6011), `tests/tools/test_bash_ram_guard.py` (6014), `tests/tools/test_proc_ram_guard.py` (6015), `tests/tools/test_ram_guard_fairness.py` (6016).
⇒ **the NF-1 sub-tick nodes are evidenced only by the direct file runs (A4/A5), not by the 8-pack run.** All 8 packs exist and are registered in PACKS.md; no unregistered script, no missing script.

---

## 8. Observations / gaps recorded

- **Tree not quiescent:** a concurrent pytest actor ran in the pinned worktree during the preflight (session dirs at 03:07/03:09/03:10, PIDs not mine). Tracked content stayed clean and at the pin throughout (verified 4×). Its identity was not obtained — the preflight worker looped on a POK-write retry instead of answering the follow-up (anomaly 612b018a). No effect on results: every leg re-verified HEAD + clean status.
- **Self-inflicted red (not a defect):** on the first budget-pack run, my dispatch's `ENSEMBLE_PYTEST_SCRATCH_ROOT=$(mktemp -d)` carve-out produced 5 `TestDurablePublisher` failures (`BudgetPublisher` refuses volatile `/tmp` paths by design). Re-run in the registered in-tree-scratch form → 13/13 PASS. Applies to budget (publisher-sensitive) packs only.
- Pack `ram_guard_budget_unit_test.sh` leaves no basetemp dir ⇒ the developer's 8-pack claim stands as "7 corroborated + 1 unverifiable".
- `pytest` `lastfailed` cache held 1 phantom red (stale node id `[release_armed-None]` replaced by `[release_armed-False]`) — ignored; all node ids re-derived from the tree.
- Per instruction, PACKS.md was **not** edited (tracked file in the pinned worktree — read-only). Last-run columns unchanged.
- RESULTS doc is the one new untracked file created in the worktree.

---

## 9. Verdict

**PASS** — no blockers.

- Section A: 760/760 nodes PASS across 17 invocations (9 files + 8 packs); 0 failures, 0 timeouts.
- Section B: 10/10 mutation sub-proofs RED at the intended assertion; restore byte-exact (sha256 PRE == POST); GREEN restored; off-tree copies removed.
- Section C: mock fidelity — 0 blockers, 3 NOTEs.
- Section D: scope PASS (22/22 in allowlist; constants unchanged; FE N/A).
- Section E: doc-only PASS (33/33 `.py` lines docstring/`#:`).

**BLOCKERS: none.**
