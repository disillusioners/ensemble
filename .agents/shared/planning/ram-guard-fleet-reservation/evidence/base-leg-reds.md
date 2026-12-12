# BASE LEG — Linux red set at `56de0a81` (ram-guard fleet-reservation gate)

**Date:** 2026-12-12
**Base SHA:** `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99` (= `origin/latest` at lane claim)
**Base worktree (mine, pristine):** `/home/nea/ensemble-src-wt-ram-guard-base` — detached at the base sha, `git status` clean, `git diff --stat` empty at the end of the leg.
**Lane worktree (touched ONLY for my two files):** `/home/nea/ensemble-src-wt-ram-guard-fleet-reservation`, branch `fix/ram-guard-fleet-reservation`.
**Host:** `ensemble-vm`, Linux 6.8.0-149-generic x86_64, Ubuntu. 11.98 GiB RAM.
**Nature:** MEASUREMENT leg. No production code changed. No daemon action. No release cut. No DB write. Live daemon verified untouched at the end (`ensemble-main.service` ActiveState=active, **NRestarts=0**, ExecMainStartTimestamp 2026-12-12 10:53:16 UTC, uptime 5h23m, `ensemble-prod` pid 461969 alive).
**Method precedent:** `.agents/tester/RESULTS/2026-12-11-ram-gate-darwin-redset-at-fc1a077fc.md` (darwin, at `fc1a077fcf`). Its §11 explicitly says *"No Linux run was performed, so 'these are green on Linux' is not proven here."* — this artifact is that missing Linux run, at a NEWER base.

---

## 0. VERDICT

| Question | Answer |
|---|---|
| Is the Linux base red set CLEAN? | **NO.** It carries **22 reds** (21 content, 1 environmental). |
| Is it the darwin 48? | **NO.** 16 of the darwin 48 reproduce; 32 are absent; **6 are NEW on Linux**. |
| Pack union | **3 reds** (only `ram_guard_fix_cycle_unit_test` fails; the other three packs are fully green). |
| Tier-1 red-set sha256 | `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` (n=22) |
| Pack-union sha256 | `20bcfd418151cb6cc7cb1f616ed14a56c7e6a11633f378a8dae827991a6826a0` (n=3) |
| Is the base usable for a net-new-reds gate? | **YES**, with two mandatory caveats: (a) the tip leg MUST use the per-file protocol in §2 and the identical deselect; (b) `tests/unit/services/test_ram_guard_platform_gate.py` (25 nodes) is UNMEASURED on this host and is a known non-completable file — it must be reported as such on both legs, not silently dropped. |
| **PART 2 (overlay ruling)** | The approved boot-sweep overlay has been applied and **all 23 previously-unmeasured `platform_gate` nodes are now measured — and they are ALL GREEN** (§12). The overlay ALSO unblocks the one deselected `events` node. **The frozen scope now has ZERO blind spots: 867/867 nodes measured.** The tier-1 red set and digest are **UNCHANGED** (`486ac154…`, 22 reds) — the instrument added coverage, **not** reds. |

---

## 1. THE FROZEN SCOPE LIST + RECONCILIATION vs D2=34 / D1+2=36

**Frozen list:** `evidence/tier1-scope.txt` (41 files, with the derivation header and the frozen measurement protocol). The tip leg uses this file **as-is**; it is never re-derived per leg.

### 1.1 The derivation rule — validated against the darwin artifact BEFORE use

The darwin artifact states its rule only in prose: *"D2 = 34 files (ram_guard glob + diff-modified test files + tools/router files referencing ram_guard, present at both revs)"*. Its scope list was **local-only and never committed**, so it is not directly recoverable. I reconstructed the rule and **validated it against the darwin's own node signature**:

```
rule := (all tests/**/*.py referencing "ram_guard" at the rev, EXCLUDING tests/packs/)
        ∪ (branch-diff-modified test files present at both revs)
        MINUS (zero-node helper modules)
```

Applied at the darwin base `c113e00cd` this yields **35 grep files + `tests/test_api.py` = 36 files**, of which **3 are zero-node helpers** → **33 node-bearing files → 767 collected** — which is the darwin artifact's BASE D2 node count **EXACTLY**. Verified by per-file census (`--collect-only`), each file's node count summing to 767.

> **Reconciliation at the FILE level is approximate; at the NODE level it is EXACT.**
> The darwin's "34 files" = my 33 node-bearing + exactly **1** of the 3 zero-node helpers. Which zero-node member was dropped is **unrecoverable** (the list was never committed), but it is inert — 0 collected nodes — so it cannot change the red set, the node count, or any digest. The darwin scope also carries an **unstated** member: `tests/unit/services/event_registry/test_bridges.py` (22 nodes, 0 reds), which the prose rule does not explain.

### 1.2 The scope at OUR base, and the 34 → 41 delta

At `56de0a81` the same rule yields **40 grep files + `tests/test_api.py` = 41 files** (38 node-bearing, **867 collected**).

| Component | n | Notes |
|---|---|---|
| (a) PACKS.md scope rows at `56de0a81` (read from the BASE worktree) | 33 | union of the scope columns of the 14 `ram_guard_*` pack rows: substrate, runtime, config_router, bash_real, proc_real, fairness_real, budget, scope_real, platform_gate, breachless_refusal, fix_cycle, kill_ordering, reservation, truth |
| (b) darwin-alignment members present at our base | 4 | `tests/test_api.py`, `tests/unit/metrics/test_metrics_family_adjudication.py`, `tests/unit/services/test_engine_diff_audit.py`, `tests/unit/services/event_registry/test_bridges.py` |
| (c) ram_guard helper modules (0 collected nodes) | 3 | `tests/helpers/ram_guard_harness.py`, `tests/helpers/ram_guard_lane_doubles.py`, `tests/unit/services/ram_guard_fixtures.py` |
| (d) new at our base, ram_guard-referencing | 1 | `tests/unit/tools/test_git_refusal_envelope.py` |
| **TOTAL** | **41** | 38 node-bearing · 867 collected |

**Delta arithmetic (darwin 34 → ours 41 = +7):**
- **+5** ram_guard-referencing files that did not exist at the darwin revs: `test_ram_guard_reconcile_fence.py`, `test_ram_guard_spawn_truth.py` (the `ram_guard_truth_unit_test` pack row, registered 2026-12-11 — **absent from the darwin-era PACKS.md**), `test_ram_guard_reservation_leaks.py`, `test_ram_guard_reservation_ledger.py` (the reservation pair — **absent at the darwin BASE**, present at ours), `tests/unit/tools/test_git_refusal_envelope.py`.
- **+2** zero-node helper members (the darwin dropped 2 of the 3; the frozen scope keeps all 3).
- **+0** change to `tests/test_api.py` (in both).

**The D1/D2 split does not exist at our base.** The darwin's "D1 = the two new reservation files" existed only because they were **absent at `c113e00cd`**. At `56de0a81` both exist and are ordinary scope members, so the frozen list is one flat 41-file scope. **The tip leg must not reintroduce a D1/D2 split.**

**Scope decision:** the darwin scope was *narrower* than ours by construction (a 3-week-older tree). The frozen scope is a strict **superset** of both the PACKS.md-derived set and the darwin-alignment set, so **no red can hide outside it** — the deliberate choice, since "a vacuous base set is worse than a noisy one because it hides everything".

---

## 2. TIER-1 MEASUREMENT — PROTOCOL (differs from darwin; MUST be matched by the tip leg)

**A whole-scope single session is IMPOSSIBLE on this host.** Three attempts were aborted. The agent exec lane is a systemd transient unit (`ensemble-exec-<id>.service`, `MemoryMax` 3.7–4.4 GiB, `OOMPolicy=stop`) enforced by the live RAM guard; the lane is OOM-killed mid-session and the tool returns **no output and no summary line**. Proven by a controlled experiment (5 GiB `bytearray` → the guard's typed envelope, reproduced verbatim in §9.2).

⇒ **PROTOCOL: PER-FILE ISOLATION.** One pytest invocation per file, same fence and flags, red set = union of per-file red sets. This is also strictly more robust than a single session (no cross-file collection pollution).

```
cd <scratch> && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
  -u POSTGRES_HOST -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
  -u ENSEMBLE_SELF_ENV -u DAEMON_PORT -u ENSEMBLE_BASH_TRACKING_ID \
  -u ENSEMBLE_PROC_TRACKING_ID -u ENSEMBLE_TRACKING_ID -u PG_TEST_USER \
  -u PG_TEST_PASSWORD \
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
  PYTHON_BIN=<venv>/bin/python ENS_MEASURE_SCRATCH=<scratch> \
  PYTHONPATH="<scratch>:/tmp" PYTEST_PLUGINS=ens_import_proof_base \
  timeout --signal=KILL --kill-after=2 45 \
  <venv>/bin/python -m pytest <ONE FILE> -v --tb=short --timeout=60 \
  -p no:cacheprovider \
  --deselect tests/unit/services/test_ram_guard_events.py::TestLifespanWiring::test_driven_the_on_boot_starts_both_threads_and_wires_the_facade
```

**The env scrub is per-variable, never globbed** (`env -u POSTGRES_*` is a documented silent no-op). The **tracking-id scrub is load-bearing** (QUARANTINE row 2026-11-21): it was applied to every invocation, so `test_bash_ram_guard.py::TestNoFalseAttribution::test_the_ram_arm_adds_no_child_env_stamp` is GREEN here, not a 33/33 environmental red.

**Import proof (HARD GATE), verified LIVE and non-vacuous:**
- plugin `/tmp/ens_import_proof_base.py`, attached via `PYTEST_PLUGINS` (the packs invoke `python -m pytest` themselves, so a `-p` flag on the dispatcher's command line never reaches them);
- **negative control**: proof pointed at `/tmp/ens-darwin-recon` while running in the base tree → `exit 3`, `INTERNALERROR> RuntimeError: IMPORT-PROOF FAIL: daemon resolved to /home/nea/ensemble-src-wt-ram-guard-base/daemon/__init__.py, not inside /tmp/ens-darwin-recon`;
- **positive control**: `12 tests collected in 0.72s`, rc=0;
- during every measured leg: zero spurious `IMPORT-PROOF` occurrences; every run's header carried `IMPORT-PROOF OK: daemon=/home/nea/ensemble-src-wt-ram-guard-base/daemon/__init__.py scratch=/home/nea/ensemble-src-wt-ram-guard-base python=… (3.13.15)`.

**Collection (`--collect-only`, 3.13.15):** **867 collected** across 38 node-bearing files.

### 2.1 Tier-1 summary line

```
867 collected | 22 failed | 819 passed | 2 skipped | 1 deselected | 23 UNMEASURED
```
(`23 UNMEASURED` = `tests/unit/services/test_ram_guard_platform_gate.py`, §9.1.)

**Red set:** n = **22** · sha256 = **`486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b`**

Extraction used `grep -E "^FAILED "` ONLY (never `grep -E '^(FAILED|ERROR)'`, which invents phantom reds from the repeated `--tb=short` traceback line). **Every per-file `N failed` summary cross-checks exactly against the count of `^FAILED` lines** — 11/11, 1/1, 5/5, 1/1, 2/2, 1/1, 1/1. No phantom, no missed red.

### 2.2 Per-file node census (base `56de0a81`, 3.13.15)

| file | collected | F | P | S | note |
|---|---|---|---|---|---|
| tests/test_api.py | 47 | **11** | 36 | | |
| tests/tools/test_bash_ram_guard.py | 83 | **1** | 82 | | |
| tests/tools/test_proc_ram_guard.py | 60 | 0 | 60 | | |
| tests/tools/test_ram_guard_fairness.py | 6 | 0 | 6 | | |
| tests/unit/metrics/test_metrics_family_adjudication.py | 48 | **5** | 43 | | |
| tests/unit/routers/test_resources_ram_guard.py | 7 | 0 | 7 | | |
| tests/unit/services/event_registry/test_bridges.py | 22 | 0 | 22 | | |
| tests/unit/services/test_engine_diff_audit.py | 2 | **1** | 1 | | |
| tests/unit/services/test_ram_guard_breachless_refusal.py | 4 | 0 | 4 | | |
| tests/unit/services/test_ram_guard_budget.py | 12 | 0 | 12 | | |
| tests/unit/services/test_ram_guard_ceiling.py | 13 | 0 | 13 | | |
| tests/unit/services/test_ram_guard_channel_4e.py | 7 | 0 | 7 | | |
| tests/unit/services/test_ram_guard_d_baseline.py | 10 | 0 | 10 | | |
| tests/unit/services/test_ram_guard_errors.py | 23 | 0 | 23 | | |
| tests/unit/services/test_ram_guard_events.py | 27 | 0 | 26 | | **1 deselected (hang, §9.1)** |
| tests/unit/services/test_ram_guard_fix_cluster_g.py | 15 | 0 | 15 | | |
| tests/unit/services/test_ram_guard_fix_cycle_a.py | 19 | **2** | 17 | | |
| tests/unit/services/test_ram_guard_fix_cycle_b.py | 34 | 0 | 34 | | |
| tests/unit/services/test_ram_guard_fix_cycle_c1.py | 24 | 0 | 24 | | |
| tests/unit/services/test_ram_guard_fix_cycle_c2.py | 15 | 0 | 15 | | |
| tests/unit/services/test_ram_guard_fix_cycle_d.py | 3 | **1** | 2 | | |
| tests/unit/services/test_ram_guard_fix_cycle_e.py | 20 | 0 | 20 | | |
| tests/unit/services/test_ram_guard_fix_cycle_f1.py | 26 | 0 | 26 | | |
| tests/unit/services/test_ram_guard_guard.py | 48 | 0 | 48 | | |
| tests/unit/services/test_ram_guard_interactions.py | 5 | 0 | 5 | | |
| tests/unit/services/test_ram_guard_kill_ordering.py | 12 | 0 | 12 | | |
| tests/unit/services/test_ram_guard_ladder.py | 44 | 0 | 44 | | |
| tests/unit/services/test_ram_guard_phase6.py | 19 | 0 | 19 | | |
| **tests/unit/services/test_ram_guard_platform_gate.py** | **25** | ? | 2 | | **23 UNMEASURED (§9.1)** |
| tests/unit/services/test_ram_guard_reconcile_fence.py | 10 | 0 | 10 | | new at our base |
| tests/unit/services/test_ram_guard_reservation_leaks.py | 28 | 0 | 28 | | D1 at darwin |
| tests/unit/services/test_ram_guard_reservation_ledger.py | 15 | 0 | 15 | | D1 at darwin |
| tests/unit/services/test_ram_guard_scope_real.py | 2 | 0 | 0 | 2 | both SKIPPED (clean skip) |
| tests/unit/services/test_ram_guard_spawn_truth.py | 10 | 0 | 10 | | new at our base |
| tests/unit/services/test_ram_guard_tree_reader.py | 17 | 0 | 17 | | |
| tests/unit/services/test_ram_guard_verdict.py | 20 | 0 | 20 | | |
| tests/unit/test_ram_guard_config.py | 77 | 0 | 77 | | |
| tests/unit/tools/test_git_refusal_envelope.py | 8 | **1** | 7 | | new at our base |
| tests/helpers/ram_guard_harness.py | 0 | – | – | | 0 nodes (helper) |
| tests/helpers/ram_guard_lane_doubles.py | 0 | – | – | | 0 nodes (helper) |
| tests/unit/services/ram_guard_fixtures.py | 0 | – | – | | 0 nodes (helper) |
| **TOTAL** | **867** | **22** | **819** | **2** | +1 deselected, +23 unmeasured |

---

## 3. PACK LEGS

Each pack run exactly as registered: `cd $WT && PYTHON_BIN=… timeout 300 bash test/packs/<pack>.sh`, from the base worktree root, with the full outer env fence. Script-internal guards left enabled and not extended (budget 120 s, fix_cycle 180 s, kill_ordering 120 s, reservation 120 s; all `--timeout=60`). **No pack timed out (no rc=124).**

| pack | rc | wall | summary (verbatim) | collected | P/F/S | reds | red-set sha256 |
|---|---|---|---|---|---|---|---|
| `ram_guard_budget_unit_test` | **0** | 12 s | `12 passed in 3.67s` — `RESULT: PASS` | 12 | 12/0/0 | **0** | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `ram_guard_fix_cycle_unit_test` | **1** | 18 s | `3 failed, 170 passed in 8.35s` — `RESULT: FAIL (pytest exit=1)` | 173 | 170/3/0 | **3** | `20bcfd418151cb6cc7cb1f616ed14a56c7e6a11633f378a8dae827991a6826a0` |
| `ram_guard_kill_ordering_unit_test` | **0** | 7 s | `12 passed in 1.05s` — `RESULT: PASS` | 12 | 12/0/0 | **0** | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `ram_guard_reservation_unit_test` | **0** | 9 s | `43 passed in 2.67s` — `RESULT: PASS` | 43 | 43/0/0 | **0** | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| **PACK UNION** | — | — | — | — | — | **3** | **`20bcfd418151cb6cc7cb1f616ed14a56c7e6a11633f378a8dae827991a6826a0`** |

**The pack-union digest equals the fix_cycle digest** — NOT a copy error: the other three packs contribute **zero** reds, so the union is exactly the fix_cycle set. Stated explicitly because the darwin artifact's own report was faulted for labelling a single pack's set as the "union".

**The 3 pack reds (all in `fix_cycle`):**
```
tests/unit/services/test_ram_guard_fix_cycle_a.py::test_a_register_overwrite_returns_the_overwritten_grant
tests/unit/services/test_ram_guard_fix_cycle_a.py::test_the_lane_pop_returns_the_grant
tests/unit/services/test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation
```

---

## 4. EVERY BASE RED, INDIVIDUALLY (22 / 22)

Class key: **CONTENT** = real behavioural failure or stale pin, independent of platform. **ENVIRONMENTAL** = platform/host/tooling dependent (a real Linux-only path that darwin structurally could not exercise).

| # | node id | one-line reason | CLASS | darwin counterpart |
|---|---|---|---|---|
| 1 | `tests/test_api.py::test_create_instance_success` | `AssertionError: expected call not found. Expected: spawn_instance_with_mcp(agent_id='coder', instance_id='550e8400-e29b-41d4-a716-446655440000', project_id=None, version_tag=None)` | CONTENT (stale mock vs current production API) | darwin class E/F — **REPRODUCES** |
| 2 | `tests/test_api.py::test_get_instance_not_found` | same | CONTENT | **REPRODUCES** |
| 3 | `tests/test_api.py::test_get_instance_success` | same | CONTENT | **REPRODUCES** |
| 4 | `tests/test_api.py::test_global_exception_handler` | same | CONTENT | **REPRODUCES** |
| 5 | `tests/test_api.py::test_list_instances_filter_by_nonexistent_project_id` | same | CONTENT | **REPRODUCES** |
| 6 | `tests/test_api.py::test_list_instances_filter_by_project_id` | same | CONTENT | **REPRODUCES** |
| 7 | `tests/test_api.py::test_list_instances_no_project_id_filter` | same | CONTENT | **REPRODUCES** |
| 8 | `tests/test_api.py::test_list_instances_project_id_with_status_filter` | same | CONTENT | **REPRODUCES** |
| 9 | `tests/test_api.py::test_project_id_roundtrip` | same | CONTENT | **REPRODUCES** |
| 10 | `tests/test_api.py::test_send_message_instance_not_found` | same | CONTENT | **REPRODUCES** |
| 11 | `tests/test_api.py::test_send_message_success` | same | CONTENT | **REPRODUCES** |
| 12 | `tests/tools/test_bash_ram_guard.py::TestStagedGrowerStrictUnderReport::test_the_under_report_bound_is_strictly_positive_on_a_staged_grower` | `json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)` — the staged-grower under-report path emitted a non-JSON / empty payload | **ENVIRONMENTAL** (Linux-only real-containment path; darwin had it GREEN) | **NEW ON LINUX** |
| 13 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files` | `AssertionError: ['daemon/__main__.py', 'daemon/_env_flag.py', 'daemon/_special_token_fingerprint.py', …]` — the daemon-diff offender list no longer matches the pinned allow-list | CONTENT (stale-anchor pin) | darwin class D — **REPRODUCES** |
| 14 | `…::TestTheBudget::test_the_vocabulary_version_moved_only_for_the_tool_category_axis` | same daemon-diff offender list | CONTENT | **NEW ON LINUX** |
| 15 | `…::TestTheF24Family::test_the_f24_band_is_134_plus_26_headroom` | same | CONTENT | **NEW ON LINUX** |
| 16 | `…::TestTheF24Family::test_the_f24_metric_declares_the_closed_label_space` | same | CONTENT | **NEW ON LINUX** |
| 17 | `…::TestTheF24Family::test_the_measured_total_is_646_under_the_cap` | same | CONTENT | **NEW ON LINUX** |
| 18 | `tests/unit/services/test_engine_diff_audit.py::TestEngineDiffAudit::test_daemon_diff_is_confined_to_ownership_map` | `AssertionError: Leg E RED — daemon/ paths outside the phase1 §0.3 ownership map: daemon/_env_flag.py [owner: UNKNOWN — no ownership-map row; consult phase1 §0.3]` | CONTENT (stale-anchor pin) | darwin class D — **REPRODUCES** |
| 19 | `tests/unit/services/test_ram_guard_fix_cycle_a.py::test_a_register_overwrite_returns_the_overwritten_grant` | `assert 524288 == 268435456` — the lane grant returned the **256 MiB admission floor**, the test expects the 512 KiB lane paper | CONTENT (admission-floor vs lane-paper expectation) | darwin class H — **REPRODUCES** |
| 20 | `tests/unit/services/test_ram_guard_fix_cycle_a.py::test_the_lane_pop_returns_the_grant` | same | CONTENT | darwin class H — **REPRODUCES** |
| 21 | `tests/unit/services/test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation` | `a FAILED kill returned the reservation — the survivors still hold their memory  assert 524288 == 268435456` | CONTENT | darwin class H — **REPRODUCES** |
| 22 | `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged` | `the RAM-GUARD refusal envelope drifted (byte-for-byte pin)  assert '{"ok": false...nt=cgroup)."}' == '{"ok": false...nt=cgroup)."}'` | CONTENT (byte-for-byte pin drift) | **NEW ON LINUX** (file absent from the darwin scope) |

**CLASS COUNTS: ENVIRONMENTAL = 1 · CONTENT = 21 · TOTAL = 22.**
Every red is individually explained. **No red is unexplained**, so the set can support a net-new-reds verdict.

---

## 5. LINUX vs DARWIN — the comparison the darwin artifact could not make

Darwin BASE (at `c113e00cd`) = **48** reds, digest `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660`.
Linux BASE (at `56de0a81`) = **22** reds, digest `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b`.

**16 reproduce (identical node ids), 32 are absent, 6 are NEW.**

| darwin class | n | on Linux | note |
|---|---|---|---|
| **A** — darwin has no memory enforcer | 16 | **0** | bash_ram_guard (10) + proc_ram_guard (5) + phase6 (1) → all GREEN on Linux (real containment works) |
| **B** — darwin `/tmp` vs `/private/tmp` volatile-path refusal | 4 | **0** | budget, channel_4e, fix_cluster_g, fix_cycle_c2 → all GREEN on Linux |
| **C** — capability line hardcoded to `Linux`, host is `Darwin` | 1 | **0** | fix_cycle_c2 → GREEN on Linux |
| **D** — git-diff-audit needs a committed `HEAD` baseline | 2 | **2 reproduce** | metrics_family_adjudication + engine_diff_audit — same family, still red on Linux |
| **E** — asyncio event-loop mismatch | 9 | **0** | test_api (8) + ram_guard_events (1) → the 8 test_api reds are present but for the **stale-mock** reason (class F), not the asyncio reason; ram_guard_events is GREEN |
| **F** — stale `dispatch_intent` mock | 3 | **11** | the 11 `test_api.py` reds reproduce with the stale-mock reason |
| **G** — no linux containment ⇒ no breach ⇒ no kill | 7 | **0** | kill_ordering → **fully GREEN on Linux** |
| **H** — fleet budget 0 ⇒ reservation never taken | 4 | **3** | fix_cycle_a ×3 + fix_cycle_d ×1 → 3 reproduce (the floor-vs-paper reason), 1 absent (`test_the_ledger_drains_to_zero_across_a_full_lifecycle`) |
| **I** — linux-only containment modules | 2 | **0** | fix_cycle_c1 → GREEN on Linux |
| *(not in the darwin classes)* | 0 | **6 NEW** | 1 × bash_ram_guard staged-grower (ENVIRONMENTAL); 4 × metrics_family_adjudication (stale-anchor pins); 1 × git_refusal_envelope (byte-pin drift) |

**The darwin 32 absent reds are all platform-conditional** (classes A, B, C, E-asyncio, G, I) plus one class-H node. They are exactly the reds the darwin artifact predicted would not carry over ("*Most are DARWIN-specific and should NOT appear on Linux*") — **that prediction is confirmed.**

**THE 6 NEW LINUX REDS ARE THE HEADLINE FACT.** The darwin host *structurally could not have shown them*: 4 are stale-anchor pins in a file that grew since the darwin revs, 1 is a byte-pin in a file that did not exist at the darwin revs, and 1 is a Linux-only real-containment failure. **A tip-leg comparison against the darwin's 48 would have produced 6 false "net-new reds" on Linux.** The tip leg must diff against **this** set, not the darwin's.

**Darwin pack-18 → Linux pack-3:** 3 of 18 reproduce (the two `fix_cycle_a` lane-paper nodes and `fix_cycle_d`). The other 15 are absent. `ram_guard_budget_unit_test`, `ram_guard_kill_ordering_unit_test` and `ram_guard_reservation_unit_test` are **fully GREEN on Linux** where darwin had 1 + 7 reds.

---

## 6. THE KNOWN OSCILLATOR

`tests/unit/services/test_ram_guard_kill_ordering.py::test_the_failure_counter_is_in_the_counter_set`

**GREEN on Linux — 3/3 solo repetitions PASS** (`1 passed in 0.98s`, `1 passed in 1.07s`, `1 passed in 0.67s`), plus green in its file run and in the `ram_guard_kill_ordering_unit_test` pack. **Not an oscillator in this measurement; no red-set membership risk.** (Darwin: also green in every leg.)

---

## 7. PACK-ROW DISCREPANCIES vs PACKS.md @ `56de0a81`

| # | target | PACKS.md row says | measured | status |
|---|---|---|---|---|
| 1 | `ram_guard_reservation_unit_test` row | **41 nodes** | **43** | ❌ **DISCREPANCY — still present at our base** (the darwin artifact flagged the same 41-vs-43 at `fc1a077fcf`; the 2026-12-11 Phase-3 fix pass re-annotated the row but landed on 41 again) |
| 2 | `ram_guard_budget_unit_test` row | 12 nodes | 12 | ✅ agrees |
| 3 | `ram_guard_fix_cycle_unit_test` row | 173 nodes | 173 | ✅ agrees (but 3 of the 173 are RED on Linux — the row still says `🟢 GREEN — 173/173 nodes PASS`, which is a **darwin-era** claim and is **false on Linux**) |
| 4 | `ram_guard_kill_ordering_unit_test` row | 12 nodes | 12 | ✅ agrees (but the row's `🟢 GREEN` is likewise false on Linux at the darwin revs, true now) |
| 5 | `ram_guard_kill_ordering_unit_test` registered command | literal `PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python` | path exists here, but it is **3.13.15** while the live daemon is **3.14.7**; the pack script's own default is `${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}` with a `command -v python3` fallback | ❌ **darwin correction #4 STILL OWED** (the registered literal and the script's own default disagree) |
| 6 | `test/packs/ram_guard_fix_cycle_unit_test.sh` | header: `# Internal watchdog (Layer 2): 120s` | script runs `timeout 180` | ❌ **darwin correction #2 STILL OWED** (header → 180 s) |
| 7 | in-script fence carriage | budget `fence_lines=0`, fix_cycle `fence_lines=0` | measured: budget `unset POSTGRES`=0, boot-sweep pin=0, `PYTHONDONTWRITEBYTECODE`=0 → **0 fence lines**; fix_cycle the same → **0 fence lines** (it does carry `--basetemp`) | ❌ **darwin correction #3 STILL OWED** (carry the fence in-script). By contrast `kill_ordering` and `reservation` **do** carry it (unset POSTGRES ×1, boot-sweep pin ×2, `PYTHONDONTWRITEBYTECODE` ×2, basetemp present) |
| 8 | `ram_guard_truth_unit_test` row | 20 nodes | 20 collected (spawn_truth 10 + reconcile_fence 10) | ✅ agrees; **absent from the darwin-era PACKS.md** (hence the +2 scope delta) |

---

## 8. INTERPRETER(S)

| | path | version | role |
|---|---|---|---|
| **PRIMARY** | `/home/nea/ensemble-src/.venv/bin/python` | **CPython 3.13.15** | The literal `PYTHON_BIN` registered in the PACKS.md `ram_guard_kill_ordering_unit_test` row. **Every number in §2, §3, §4 is from this interpreter.** |
| **SECONDARY** | `/home/nea/ensemble-src-wt-stage-v0.32.66/.venv/bin/python` | **CPython 3.14.7** | The live daemon's version (cn b63fe822). Used for the like-for-like reference. |
| **FALLBACK (live trap)** | `/usr/bin/python3` | **3.12.3** | What `command -v python3` resolves to. **A pack run with `PYTHON_BIN` unset, from a worktree with no `.venv`, silently uses 3.12.3.** The tip leg MUST set `PYTHON_BIN` explicitly. |

Both venvs: `pytest 9.0.2`, `pytest-asyncio`, `pytest-timeout`, `pytest-mock`, app deps present; **neither has `pytest-xdist`** (so `-n auto` is unavailable — consistent with the house "no `-n auto`" rule). Neither has `pytest-randomly` (harmless: `-p no:randomly` on an absent plugin is a no-op).

**Does the stale-3.13 vs live-3.14 difference change anything? NO — measured, not assumed.** Files measured under **both** interpreters:

| file | 3.13.15 | 3.14.7 | delta |
|---|---|---|---|
| tests/test_api.py | 11 failed, 36 passed | **11 failed, 36 passed** | none |
| tests/unit/services/test_ram_guard_fix_cycle_d.py | 1 failed, 2 passed | **1 failed, 2 passed** | none |
| test_ram_guard_fix_cycle_{c1,c2,e,f1}.py | 0 F | **0 F** | none |
| test_ram_guard_{guard,interactions,kill_ordering,ladder,phase6}.py | 0 F | **0 F** | none |

**The stale 3.13 interpreter produced NO extra reds and no missing reds.** The interpreter is not a red-set variable. ⇒ **The tip leg may use either; it must RECORD which one it used, and it should use the same one as this leg (3.13.15) for a like-for-like digest comparison.** Import resolution is identical under both: `daemon.__file__` resolves to `/home/nea/ensemble-src-wt-ram-guard-base/daemon/__init__.py` under each, and the import-proof fires correctly under both.

---

## 9. WHAT I COULD NOT MEASURE — explicitly, with the exact reason

### 9.1 `tests/unit/services/test_ram_guard_platform_gate.py` — **RESOLVED IN PART 2 (overlay)**

**Status: MEASURED under the approved boot-sweep overlay — 25 collected, 25 PASSED, 0 failed.** See §12. The analysis below is retained because it is the root cause of the hang and the basis of the overlay's minimality.

**Exact reason (root-caused, not guessed).** The file's boot path invokes the **real host-level boot sweep**:

```
tests/unit/services/test_ram_guard_platform_gate.py::test_boot_inert_on_darwin   ← hangs (full-file run)
daemon/api.py:5759  _ram_boot_sweep()
daemon/services/ram_guard/platform/linux_cgroup.py:753  boot_sweep()
daemon/services/ram_guard/platform/linux_cgroup.py:780  cleanup_unit(unit, runner=None)
daemon/services/ram_guard/platform/linux_cgroup.py:721  stop_unit(unit, runner=None)
daemon/services/ram_guard/platform/linux_cgroup.py:715  runner(["systemctl","stop",unit], timeout=20.0)
daemon/services/ram_guard/platform/linux_cgroup.py:799  run()  → subprocess.run(..., timeout=20.0)  ← BLOCKS
```

`systemctl stop <unit>` against a lingering `ensemble-exec-*.service` unit **does not return within the nominal 20 s timeout** (the `systemctl` client is not reaped), so `subprocess.run` blocks. On darwin `systemctl` is absent → `rc=127` → instant return, so the darwin host could never see this.

**Deselecting the hanging node does not fix the file** — the next boot-path node (`test_boot_registers_on_linux`) hangs the same way. Confirmed by two runs (full file, cap 120 s; deselected, cap 90 s).

**This is a LIVE-IMPACT hazard, not just a test problem:** the boot sweep attempts to **stop other lanes' `ensemble-exec-*.service` units**. During this leg the host had a live `ensemble-exec-proc-5d1a9520.service` (another lane's browser fixture). The sweep's own safety gate is `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, which **was pinned to 0 in every one of my invocations** — and the sweep still ran, because the test's own config forces `ram_guard_derived_switch` on. **The tip leg must report this file as UNMEASURED on both legs rather than silently dropping it.**

The same boot-sweep path is what makes `tests/unit/services/test_ram_guard_events.py::TestLifespanWiring::test_driven_the_on_boot_starts_both_threads_and_wires_the_facade` hang. **That node is the one deselect in the frozen protocol.** The other **26** nodes of that file are GREEN (26 passed, rc=0, 7.12 s).

**Determinism / provenance of the hang:** reproduced **three** times on our base, and **also reproduced at the darwin-era tree `c113e00cd` run on Linux** (22 nodes passed, then the same hang) ⇒ **the hang PREDATES our base**; it is not introduced between `c113e00cd` and `56de0a81`. Stubbing `boot_sweep` to `(0, [])` makes the test pass in 0.178 s, confirming the sweep as the sole blocker.

**Not applied (no code changes in this leg):** the minimal test-only fix is to `monkeypatch.setattr("daemon.services.ram_guard.platform.linux_cgroup.boot_sweep", lambda *a, **k: (0, []))` in the boot-path test(s). That is the **tester's** to land, and it is a prerequisite for measuring `test_ram_guard_platform_gate.py` on Linux at all.

### 9.2 The 3.14.7 leg is PARTIAL

3.14.7 was run over **12 of the 41 files** (the ones carrying reds plus 9 companions), not the full scope — the fleet budget refused lanes mid-leg (§9.3). **Every file measured under both interpreters agreed exactly** (§8), so the 3.13.15 set stands as the base set; but **a full-scope 3.14.7 confirmation does not exist.** If the tip leg elects to use 3.14.7, it should run the full 41-file scope under it.

### 9.3 Lanes were REFUSED — verbatim reason string

Twice during this leg the exec surface refused to start a command. **Verbatim, from the guard's own typed envelope:**

```json
{"ok": false, "code": "ram_limit_exceeded", "surface": "bash.exec",
 "reason": "budget-reservation-saturated", "limit_bytes": 0,
 "ceiling_source": "fleet-budget",
 "budget": {"fleet_limit_bytes": 6036723302, "fleet_reserved_bytes": 5943922688,
            "fleet_remaining_bytes": 92800614, "lane_limit_bytes": 4527542476,
            "lane_reserved_bytes": 805306368, "execution_ceiling_bytes": 0,
            "fleet_measured_bytes": 38342656, "fleet_unmeasured_bytes": 0,
            "admission_floor_bytes": 268435456, "budget_kind": "projection"},
 "message": "The execution was REFUSED before it started (reason budget-reservation-saturated). Nothing was armed (containment=none)."}
```

**This is the defect under repair, observed live.** `fleet_reserved_bytes` = **5.54 GiB** against `fleet_limit_bytes` = **5.62 GiB**, leaving **88 MiB < the 256 MiB admission floor**, while the **actually measured** live usage is only **36 MiB** (`fleet_measured_bytes`) and `fleet_unmeasured_bytes` = 0. The reservation ledger holds ~150× the live footprint and is not being reclaimed. Per the commission: **reported verbatim, no retry-loop, no widened fan-out** — the remaining work was completed in later, smaller admissions.

### 9.4 Not done
- **No Tier-2 whole-tree leg** (out of commissioned scope; the darwin artifact spent ≈2 h 32 min on its equivalent).
- **No `ensemble-vm` SSH** — this IS the ensemble-vm host.
- **No `ram_guard_scope_real_test` real leg** — it is the only registered pack NOT run; it is OPT-IN and needs a quiet window. **It IS in the tier-1 scope**, where its 2 nodes **skipped cleanly** (rc=0) — a clean skip, not a green (cn 78c5102c: rc 0 is not proof a file ran; here the collected count is 2 and both are reported as skipped).
- **`test_ram_guard_phase6_mutation_matrix.py`** — deliberately excluded from the scope (it MUTATES SOURCE).

---

## 10. JUDGEMENT ON THE GATE'S BASE

**The Linux base red set is NOT clean. It carries 22 reds that the tip leg MUST be diffed against.**

| | count |
|---|---|
| Tier-1 reds (41-file frozen scope, 867 collected) | **22** |
| … environmental | **1** |
| … content | **21** |
| Pack-union reds (4 registered ram_guard packs) | **3** |
| Red-set sha256 (tier-1) | `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` |
| Red-set sha256 (pack union) | `20bcfd418151cb6cc7cb1f616ed14a56c7e6a11633f378a8dae827991a6826a0` |
| Quarantined | 0 (QUARANTINE.md was not consulted for skips; none of the 22 is a known quarantine row) |
| Unmeasured (not red, not green) | 23 nodes in `test_ram_guard_platform_gate.py` |

**The gate's base is USABLE and the tip leg has a solid reference** — with three conditions that are NOT optional:

1. **The tip leg must use the per-file protocol and the identical deselect** in `evidence/tier1-scope.txt`. A single whole-scope session is impossible on this host (the lane is OOM-killed); the tip leg that tries one will produce a truncated, digest-less artifact and an invalid comparison.
2. **The tip leg must diff against the 22-id set with digest `486ac154…`, not against the darwin's 48.** Six of the 22 are Linux-only and would otherwise be miscounted as net-new.
3. **`test_ram_guard_platform_gate.py` must be reported as UNMEASURED on both legs.** It is a 23-node blind spot on Linux, and its hang is a live hazard (the boot sweep tries to stop other lanes' exec units).

**And the base itself is already a useful signal:** of the darwin's 48 reds, **32 are absent on Linux** and the 3 that remain are all in `fix_cycle` — meaning **the Linux base is far closer to green than the darwin base**, and the fleet-reservation tip leg is being compared against a base whose ram-guard surface is essentially green except for 3 lane-paper assertions, 7 stale pins/mocks, and 1 Linux-only real-containment failure. **A net-new-reds count of 0 at tip is a meaningful verdict here** — but only if measured with this protocol, against this digest.

---

## 11. EVIDENCE INDEX

| artifact | path |
|---|---|
| Frozen scope + protocol (tip leg MUST use as-is) | `.agents/shared/planning/ram-guard-fleet-reservation/evidence/tier1-scope.txt` |
| This artifact | `.agents/shared/planning/ram-guard-fleet-reservation/evidence/base-leg-reds.md` |
| Base worktree (pristine, `56de0a81`) | `/home/nea/ensemble-src-wt-ram-guard-base` |
| Raw per-file pytest outputs (3.13.15) | `/tmp/ens-ramguard-baseleg-20261212/pf{ A_313, A2_313, B2_313, D_313 }/` |
| Raw pack outputs | `/tmp/ens-ramguard-baseleg-20261212/pack_{budget,fix_cycle,kill_ordering,reservation}.out` |
| Tier-1 red id list + sorted + digest | `/tmp/ens-ramguard-baseleg-20261212/tier1_313.failed.ids.txt` · `.failed.sorted.txt` |
| Pack-union sorted + digest | `/tmp/ens-ramguard-baseleg-20261212/packunion.sorted.txt` |
| Per-file runner (frozen protocol) | `/tmp/ens-ramguard-baseleg-20261212/per_file_run2.sh` |
| Import-proof plugin | `/tmp/ens_import_proof_base.py` |
| Darwin-era tree (scope-rule validation) | `/tmp/ens-darwin-recon` (git archive of `c113e00cd`) |
| Darwin precedent artifact | `.agents/tester/RESULTS/2026-12-11-ram-gate-darwin-redset-at-fc1a077fc.md` |
| Committed reservation artifact | `.agents/tester/RESULTS/2026-12-10-ram-gate-reservation-verification.md` |
| Root-cause worker (hang analysis) | instance `59eb464e-12c4-4af3-ba45-3ecf094d7ad0` |

**Provenance.** Every number above was re-derived by the tester from the raw pytest outputs (not from any worker report string) — the red ids, the per-file census, the digests and the cross-checks against each file's `N failed` summary were all recomputed from the files on disk.

**Nothing was mutated:** no production code changed; the base worktree is a throwaway scratch (its `git diff --stat` against `56de0a81` is EMPTY and `git status --porcelain --untracked-files=all` is clean); the lane worktree's only change is the two files this leg owns (`tier1-scope.txt`, `base-leg-reds.md`) — no tracked file modified, no `git commit` run (the lane's git owner commits); the live daemon was never restarted, signalled or reconfigured (`NRestarts=0` before and after); no process on any port was killed; no DB write; no POK / critical-note / project-metadata row was written.

---

## 12. OVERLAY MEASUREMENT (part 2) — the approved boot-sweep isolation instrument

**Ruling applied:** the `boot_sweep` isolation is a **MEASUREMENT INSTRUMENT**, applied identically to both legs, **never blended into the pristine digest**.

### 12.1 The instrument — exact form (reproducible by any lane)

| field | value |
|---|---|
| location | `/tmp/ens_boot_sweep_overlay.py` — **outside the repo**; the measured tree is untouched |
| loading | `PYTEST_PLUGINS="ens_import_proof_base,ens_boot_sweep_overlay"` (comma-separated — pytest does **not** accept a space-separated list; it tries to import the whole string as one module name. Observed and corrected.) |
| monkeypatch target | `daemon.services.ram_guard.platform.linux_cgroup.run` — the module-global, resolved at call time by `stop_unit` (`runner = runner or run`), so one patch covers the whole chain |
| original signature | `run(argv: Sequence[str], *, timeout: float = 15.0) -> CommandResult` (`CommandResult.returncode / .stdout / .stderr`) |
| replacement | `def _overlay_run(argv, *args, **kwargs)` — passes everything through to the original **except** `["systemctl","stop",<unit>]` where `<unit>` starts with `ensemble-exec-`, which returns a synthetic `CommandResult(returncode=0, stdout="", stderr="")` |
| applied at | `pytest_configure` (before collection ⇒ before any test calls the sweep) |
| degradation | if the module or `run` is absent → the plugin is a **NO-OP** and prints `BOOT_SWEEP_OVERLAY: INACTIVE (…)` |
| liveness proof | the plugin prints `BOOT_SWEEP_OVERLAY: active` and, at session end, `BOOT_SWEEP_OVERLAY: intercepted N systemctl stop calls`. **Both markers are in the captured output.** |

### 12.1b The canonical instrument — FULL SOURCE (reproducible even if /tmp is wiped)

`/tmp/ens_boot_sweep_overlay.py` · sha256 `bb1061da4124614d696b018c242f6b964b8ef96fbd3990bcf97b7a8f0a8f4901`

```python
"""Pytest overlay: isolate the RAM-guard boot sweep's host interaction.

This plugin is EXTERNAL to the repository. It neutralises only the
``systemctl stop ensemble-exec-*.service`` calls that ``boot_sweep()``
issues against lingering (or just-probed) transient units, so the
platform-gate assertions can run without touching other lanes' units.

It does NOT patch any other ``run()`` call (list-units, reset-failed,
systemd-run, systemctl kill, ...).  It is a no-op when the expected
attributes are absent.
"""

from __future__ import annotations

import sys

_MODULE = "daemon.services.ram_guard.platform.linux_cgroup"

_INTERCEPTED = 0
_ORIGINAL_RUN = None


def _is_target_stop(argv) -> bool:
    try:
        args = list(argv)
    except Exception:  # noqa: BLE001 - defensive, never raise from the overlay
        return False
    if len(args) < 3:
        return False
    if args[0] != "systemctl" or args[1] != "stop":
        return False
    unit = args[2]
    return isinstance(unit, str) and unit.startswith("ensemble-exec-")


def _overlay_run(argv, *, timeout: float = 15.0):
    global _INTERCEPTED
    if _is_target_stop(argv):
        _INTERCEPTED += 1
        mod = sys.modules.get(_MODULE)
        CommandResult = getattr(mod, "CommandResult", None) if mod is not None else None
        if CommandResult is not None:
            return CommandResult(returncode=0, stdout="", stderr="")
        # Defensive fallback: never invent a different shape.
        return None
    if _ORIGINAL_RUN is None:
        raise RuntimeError("boot-sweep overlay: original run() was not captured")
    return _ORIGINAL_RUN(argv, timeout=timeout)


def pytest_configure(config):
    global _ORIGINAL_RUN
    try:
        mod = sys.modules.get(_MODULE)
        if mod is None:
            mod = __import__(_MODULE, fromlist=["*"])
    except Exception:  # noqa: BLE001 - degrade safely
        return
    if not hasattr(mod, "run") or not hasattr(mod, "CommandResult"):
        return
    _ORIGINAL_RUN = mod.run
    mod.run = _overlay_run
    print("BOOT_SWEEP_OVERLAY: active", flush=True)


def pytest_sessionfinish(session, exitstatus):
    print(
        "BOOT_SWEEP_OVERLAY: intercepted %d systemctl stop calls" % _INTERCEPTED,
        flush=True,
    )
```

**Two independent implementations, one result.** This canonical source was written by a second agent (instance `59eb464e`) and independently reviewed the patch point, the full `systemctl` inventory and the assertions claim. It produced **identical results** to my first implementation (which is preserved in `/tmp/ens-ramguard-baseleg-20261212/` run outputs): platform_gate **25 passed / 0 failed**, events **27 passed / 0 failed**, both red sets empty (`e3b0c442…`).

**Note on the interception count:** it varies between runs (**7** and **11** observed on the same file) because the number of lingering `ensemble-exec-*` units on the host tracks other lanes' activity. It is **host state, not a measurement constant** — the *results* are identical across runs.

### 12.1c Independent corroboration (second agent, same tree)

| claim | corroboration |
|---|---|
| the patch point is reached | `daemon/api.py:5755-5761` does a **fresh** `from daemon.services.ram_guard.platform.linux_cgroup import boot_sweep as _ram_boot_sweep` binding **inside** `_boot_ram_guard` — but the imported function's global namespace is still `linux_cgroup.__dict__`, so patching `linux_cgroup.run` **is** reached |
| the `systemctl` inventory is complete | reachable from `boot_sweep()`: `systemctl list-units` (`:732`, passes through), `systemctl stop <unit>` (`:714`, intercepted), `systemctl reset-failed <unit>` (`:723`, passes through). **No `systemctl kill`, no `daemon-reload`, no other destructive call is reachable** — the overlay is minimal AND complete |
| the exact def lines | `stop_unit` `:712` · `cleanup_unit` `:719` · `boot_sweep` `:753` · `class CommandResult` `:791` · `run` `:799` |
| the assertions claim | **no named assertion in `test_ram_guard_platform_gate.py` is disabled** — the file contains **no** assertion on `systemctl` output, stopped counts or host units. Only `test_boot_inert_on_darwin` (`:40`) and `test_boot_registers_on_linux` (`:59`) exercise the boot sweep, and their assertions still execute |
| the events node | **YES** — the node's only host-side blocker is `boot_sweep()` → `systemctl stop` of an `ensemble-exec-*` unit, which is intercepted. The probe path in `_boot_ram_guard` also calls `systemctl stop ensemble-exec-probe-...` (name starts with `ensemble-exec-`) → also intercepted, which is the 7th interception observed. `reset-failed` passes through but is short, and the teardown join is already bounded at `timeout=3.0` (`test_ram_guard_events.py:487`) |

**Minimum-ness, stated as required:** the overlay patches **exactly one** function and intercepts **exactly one** argv shape. Passed through **unchanged**: `systemctl list-units` (the sweep's own enumeration), `systemctl reset-failed <unit>` (the non-destructive cleanup half), and every non-systemctl call.

### 12.2 WHICH ASSERTIONS THE OVERLAY DISABLES — **NONE**

This is the precise statement the ruling asks for. The overlay changes only the **host side effect** (units are no longer actually stopped); it changes **no observable value that any assertion reads**:

- `stop_unit(unit)` returns `completed.returncode == 0`. The overlay makes that `True` — i.e. it reports the stop as having succeeded, which is the value a successful stop produces.
- `cleanup_unit(unit)` calls `stop_unit(...)` and **discards its boolean**; it returns the result of `systemctl reset-failed` (passed through unpatched).
- `boot_sweep()` counts `stopped += 1` per unit **regardless of the stop's return code** (it only appends to `errors` on an exception). **So the overlay does not change `boot_sweep`'s returned `(stopped_count, errors)` — neither the shape nor the values.**

Therefore the assertions of the two boot-path files are **fully live under the overlay**:

| file | test | assertions that remain fully live |
|---|---|---|
| `test_ram_guard_platform_gate.py:40` | `test_boot_inert_on_darwin` | `guard is None`; `app.state.ram_guard is None`; exactly one `"[RamGuard] OFF"` line; facade cleared (`get_ram_guard() is None`) |
| `test_ram_guard_platform_gate.py:59` | `test_boot_registers_on_linux` | `guard is not None`; `app.state.ram_guard is guard`; `get_ram_guard() is guard`; teardown `stop()` + `join(timeout=3.0)` |
| `test_ram_guard_events.py:466` | `test_driven_the_on_boot_starts_both_threads_and_wires_the_facade` | the guard's monitor/lane threads start, the app state and facade are wired (thread_alive / lane_alive) |

The remaining 22 nodes of `test_ram_guard_platform_gate.py` (platform support, the registration belt-and-braces, the classification seam, the portable-core AST pins, the unimplemented-platform refusals, the containment-mode default, the missing-capability refusal, the `systemd-run` tripwire, the vanished-unit attribution, the proven-cgroup-OOM attribution, the DEC-7 union enumeration, the per-PID kill, the cgroup-targeted kill, the unit creation with the reservation + pinned ids, and the env-echo guard) **never reach the boot sweep** and are unaffected in any case.

**Why the overlay is acceptable here:** the thing the overlay neutralises is the boot sweep's *destructive host action* — the boarded defect `wi-2b97aa97`, **not this lane's subject**. The fleet-reservation fix's blast radius does **not** include the boot sweep's `systemctl stop` behaviour; it includes `linux_cgroup.py`'s tri-state read, service containment and retire-on-vanish, which the overlay does **not** touch (it patches `run()`, not the read path, not the containment modes, not the attribution logic).

### 12.3 The live hazard — CONCRETELY PROVEN AND NEUTRALISED

The overlay intercepted **7** `systemctl stop` calls during the first `platform_gate` run and **11** during the re-verification run (§12.4). **Several of them were OTHER LANES' units, including a LIVE one** (run 1, verbatim):

```
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-031df2622dcd40c88e8d4ddfc8cd0949.service
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-804f7814977b4b049499775bc9870125.service
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-proc-5d1a9520.service   <-- ANOTHER LANE'S LIVE BROWSER FIXTURE
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-031df2622dcd40c88e8d4ddfc8cd0949.service
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-804f7814977b4b049499775bc9870125.service
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-proc-5d1a9520.service
BOOT_SWEEP_OVERLAY:   intercepted: systemctl stop ensemble-exec-probe-911935
```

`ensemble-exec-proc-5d1a9520.service` was a **live, 1 h+ old** unit belonging to another lane (`ensemble-src-wt-iqa-harness`, a browser fixture). **Un-isolated, this leg would have stopped another lane's running work — and this lane's own.** The overlay makes that structurally impossible while leaving every assertion live. **Treat the file as ARMED: never run it un-isolated again.**

### 12.4 Results under the overlay

**Run 1** — my first implementation (`BOOT_SWEEP_OVERLAY: active — linux_cgroup.run patched; …`).
**Run 2** — the canonical worker-reviewed instrument (§12.1b), re-run to confirm the on-disk source produces the same result.

| file | instrument | collected | passed | failed | skipped | rc | wall | intercepted | red-set sha256 |
|---|---|---|---|---|---|---|---|---|---|
| `test_ram_guard_platform_gate.py` | run 1 | **25** | **25** | **0** | 0 | 0 | 7.04 s | 7 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty) |
| `test_ram_guard_platform_gate.py` | **run 2 (canonical)** | **25** | **25** | **0** | 0 | 0 | 7.66 s | **11** | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty) |
| `test_ram_guard_events.py` | run 1 | **27** | **27** | **0** | 0 | 0 | 7.27 s | 7 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty) |
| `test_ram_guard_events.py` | **run 2 (canonical)** | **27** | **27** | **0** | 0 | 0 | 5.44 s | **7** | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty) |

**The interception COUNT varies with host state** (7 vs 11 on the same file) because the number of lingering `ensemble-exec-*` units tracks other lanes' activity. **The RESULTS are identical across both instruments and both runs.**

**The previously-hanging node `test_ram_guard_events.py::TestLifespanWiring::test_driven_the_on_boot_starts_both_threads_and_wires_the_facade` COMPLETES under the overlay** (27 passed, vs `26 passed, 1 deselected` on the pristine instrument). The overlay therefore also removes the **deselect** — the frozen scope no longer needs it for a *complete* measurement, though the **pristine** reference still records it (the deselect is what the pristine instrument required).

**Classification of every red under the overlay: there are NONE.** Both files are fully green — **0 reds, 0 environmental, 0 content.** No classification is required because the set is empty.

### 12.5 What the overlay did NOT change (the pristine base stands)

| | pristine instrument | overlay instrument |
|---|---|---|
| tier-1 reds | **22** | **22** (identical node ids) |
| tier-1 red-set sha256 | `486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b` | **`486ac154270e198adfb97630d3373bdd0ad39ed63842ee3c5aa9d6e3e2311c2b`** (unchanged) |
| pack-union reds / sha256 | 3 / `20bcfd41…` | unchanged (the packs do not reach the boot sweep) |
| nodes measured | 867 collected → 22 F / 819 P / 2 S / **1 deselected / 23 unmeasured** | 867 collected → **22 F / 843 P / 2 S / 0 deselected / 0 unmeasured** |

**The instrument added coverage, not reds.** The two boot-path files contribute **zero** reds under either instrument, so the red set and both digests are bit-identical. **The gate's base reference is unchanged** — the overlay only removed the blind spot.

**⇒ THE FROZEN SCOPE NOW HAS ZERO BLIND SPOTS: 867 / 867 nodes measured, on Linux, at `56de0a81`.**

---

## 13. THE 22 TIER-1 REDS, NAMED WITH CLASSES AND FLAGGED AGAINST THE FIX'S BLAST RADIUS

**Blast radius of the fix under repair (as supplied):**
`daemon/services/ram_guard/{guard.py,budget.py,ceiling.py,verdict.py}` · `daemon/services/ram_guard/platform/{linux_cgroup.py,ladder.py}` · `tests/unit/services/test_ram_guard_reservation_{ledger,leaks}.py` · `tests/unit/services/test_ram_guard_{budget,ceiling,fix_cycle_*,kill_ordering,reconcile_fence,guard}.py` · `tests/packs/ram_guard_phase6_mutation_matrix.py`

| # | node id | CLASS | in blast radius? |
|---|---|---|---|
| 1 | `tests/test_api.py::test_create_instance_success` | CONTENT | — |
| 2 | `tests/test_api.py::test_get_instance_not_found` | CONTENT | — |
| 3 | `tests/test_api.py::test_get_instance_success` | CONTENT | — |
| 4 | `tests/test_api.py::test_global_exception_handler` | CONTENT | — |
| 5 | `tests/test_api.py::test_list_instances_filter_by_nonexistent_project_id` | CONTENT | — |
| 6 | `tests/test_api.py::test_list_instances_filter_by_project_id` | CONTENT | — |
| 7 | `tests/test_api.py::test_list_instances_no_project_id_filter` | CONTENT | — |
| 8 | `tests/test_api.py::test_list_instances_project_id_with_status_filter` | CONTENT | — |
| 9 | `tests/test_api.py::test_project_id_roundtrip` | CONTENT | — |
| 10 | `tests/test_api.py::test_send_message_instance_not_found` | CONTENT | — |
| 11 | `tests/test_api.py::test_send_message_success` | CONTENT | — |
| 12 | `tests/tools/test_bash_ram_guard.py::TestStagedGrowerStrictUnderReport::test_the_under_report_bound_is_strictly_positive_on_a_staged_grower` | **ENVIRONMENTAL** | — |
| 13 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestNoProducerInstrumentation::test_the_daemon_diff_is_confined_to_the_allowed_files` | CONTENT | — |
| 14 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheBudget::test_the_vocabulary_version_moved_only_for_the_tool_category_axis` | CONTENT | — |
| 15 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_band_is_134_plus_26_headroom` | CONTENT | — |
| 16 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_metric_declares_the_closed_label_space` | CONTENT | — |
| 17 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_measured_total_is_646_under_the_cap` | CONTENT | — |
| 18 | `tests/unit/services/test_engine_diff_audit.py::TestEngineDiffAudit::test_daemon_diff_is_confined_to_ownership_map` | CONTENT | — |
| 19 | `tests/unit/services/test_ram_guard_fix_cycle_a.py::test_a_register_overwrite_returns_the_overwritten_grant` | CONTENT | 🔴 **INSIDE** (`fix_cycle_*`) |
| 20 | `tests/unit/services/test_ram_guard_fix_cycle_a.py::test_the_lane_pop_returns_the_grant` | CONTENT | 🔴 **INSIDE** (`fix_cycle_*`) |
| 21 | `tests/unit/services/test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation` | CONTENT | 🔴 **INSIDE** (`fix_cycle_*`) |
| 22 | `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged` | CONTENT | — |

**CLASS TOTALS: ENVIRONMENTAL 1 · CONTENT 21 · TOTAL 22.**
**BLAST RADIUS: 3 of 22 INSIDE (all three in `test_ram_guard_fix_cycle_a.py` / `_d.py`), 19 of 22 OUTSIDE.**

### 13.1 The three inside-blast-radius reds — what the tip leg must do with them

All three are **CONTENT** reds and all three **reproduce from the darwin 48** (darwin class H) — they are **pre-existing, not new**:

| node | base reason | darwin |
|---|---|---|
| `test_ram_guard_fix_cycle_a.py::test_a_register_overwrite_returns_the_overwritten_grant` | `assert 524288 == 268435456` — the lane grant returned the **256 MiB admission floor**, the test expects the 512 KiB lane paper | class H, reproduces |
| `test_ram_guard_fix_cycle_a.py::test_the_lane_pop_returns_the_grant` | same | class H, reproduces |
| `test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation` | `a FAILED kill returned the reservation — the survivors still hold their memory  assert 524288 == 268435456` | class H, reproduces |

**Per the ruling, these must be adjudicated explicitly, not celebrated:**
- **Stays red at tip** → fine; the base red is carried in the diff.
- **Goes GREEN at tip** → **a behaviour change that must be explained, not celebrated.** Specifically: these three assert that a lane's *paper* is 512 KiB while the *admission floor* is 256 MiB. The fleet-reservation fix changes exactly that arithmetic. A tip leg that turns these green has changed the reservation semantics — **that is the subject of the commission and must be argued, not counted as a win.**

### 13.2 The blast-radius files that are GREEN at base — the harder half of the gate

Every other blast-radius file is **fully green at base**, so **ANY red at tip in them is net-new with no base red to hide behind**:

| blast-radius file | base status (Linux, `56de0a81`) |
|---|---|
| `tests/unit/services/test_ram_guard_reservation_ledger.py` | **15/15 GREEN** |
| `tests/unit/services/test_ram_guard_reservation_leaks.py` | **28/28 GREEN** |
| `tests/unit/services/test_ram_guard_budget.py` | **12/12 GREEN** |
| `tests/unit/services/test_ram_guard_ceiling.py` | **13/13 GREEN** |
| `tests/unit/services/test_ram_guard_kill_ordering.py` | **12/12 GREEN** |
| `tests/unit/services/test_ram_guard_reconcile_fence.py` | **10/10 GREEN** |
| `tests/unit/services/test_ram_guard_guard.py` | **48/48 GREEN** |
| `tests/unit/services/test_ram_guard_fix_cycle_{b,c1,c2,e,f1}.py` | **34 + 24 + 15 + 20 + 26 = 119/119 GREEN** |
| `tests/unit/services/test_ram_guard_fix_cycle_{a,d}.py` | 2 F / 17 P and 1 F / 2 P — the 3 reds above |

**And the blast radius's production side:** `daemon/services/ram_guard/platform/linux_cgroup.py` is **IN** the blast radius, and its test surface `tests/unit/services/test_ram_guard_platform_gate.py` (25 nodes) is **now fully measured and ALL GREEN under the overlay** (§12.4). **The tip leg MUST run that file under the identical overlay** — otherwise the tip leg's platform_gate number is not comparable with the base's, and the gate goes blind on the exact production module the fix edits.

### 13.3 The six Linux-only reds — named, and none is in the blast radius

| # | node id | CLASS | in blast radius? |
|---|---|---|---|
| L1 | `tests/tools/test_bash_ram_guard.py::TestStagedGrowerStrictUnderReport::test_the_under_report_bound_is_strictly_positive_on_a_staged_grower` | **ENVIRONMENTAL** | — **OUTSIDE** (`tests/tools/` is not in the blast radius) |
| L2 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheBudget::test_the_vocabulary_version_moved_only_for_the_tool_category_axis` | CONTENT | — **OUTSIDE** |
| L3 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_band_is_134_plus_26_headroom` | CONTENT | — **OUTSIDE** |
| L4 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_f24_metric_declares_the_closed_label_space` | CONTENT | — **OUTSIDE** |
| L5 | `tests/unit/metrics/test_metrics_family_adjudication.py::TestTheF24Family::test_the_measured_total_is_646_under_the_cap` | CONTENT | — **OUTSIDE** |
| L6 | `tests/unit/tools/test_git_refusal_envelope.py::test_l4_the_ram_guard_refusal_envelope_is_byte_unchanged` | CONTENT | — **OUTSIDE** |

**⇒ 0 of the 6 Linux-only reds are inside the fix's blast radius.** All six sit in files the fix does not edit. **Practical consequence for the gate: a tip leg that turns any of these six red is a change in a file the fix did not touch** — which is exactly the signature of collateral damage (or of an unrelated branch), and it must be argued rather than counted. Conversely, their presence at base means the darwin's 48 would have produced **6 false "net-new reds"** on Linux — which is why the diff must be against the 22, never the 48.

### 13.4 The one ENVIRONMENTAL red, called out for the tip leg

`tests/tools/test_bash_ram_guard.py::TestStagedGrowerStrictUnderReport::test_the_under_report_bound_is_strictly_positive_on_a_staged_grower` — `json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)`. It is the **only** environmental red in the set: the staged-grower's under-report path yields a non-JSON payload **only on Linux**, where the containment is real. It is **outside** the blast radius, so if it turns green at tip, the tip leg must say why a file the fix does not edit changed behaviour. If it stays red, it is carried.
