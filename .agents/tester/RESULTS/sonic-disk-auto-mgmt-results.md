# SONIC TESTER RESULTS — commission `disk-auto-mgmt`

**Verdict: TEST: FAIL** — one NEW red inside the declared blast radius
(`tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary`),
caused by the commission's OWN release staging landing after the developer's last
measurement. Every other leg is green. Two further reds are PRE-EXISTING and
were proven pre-existing by an executed BASE leg.

- **Commission:** `disk-auto-mgmt` (automatic disk management), release `v0.32.26`
- **Merged tip under test:** `772d1e8cb` (= `origin/latest`) · **Base:** `5a4fc688b`
- **Tester worktree:** `/home/nea/ensemble-src-wt-sonic-tester-disk` (detached @ `772d1e8cb`)
- **Base leg worktree:** `/tmp/base-wt-disk` (detached @ `5a4fc688b`)
- **Mutation sandbox:** `/tmp/mut-wt-disk` (detached @ `772d1e8cb`; restored clean after every mutation)
- **Interpreter:** `/home/nea/ensemble-src/.venv/bin/python` (CPython 3.13.15)
- **Promotion:** NOT performed. `current` NOT flipped. No release artifact touched.

---

## 1. The reds (all of them, attributed)

| # | Node | Leg | Attribution |
|---|---|---|---|
| R1 | `tests/unit/test_retire_stage_trees.py::test_real_inventory_partition_canary` | NEW red inside the blast radius (the commission's own registered pack `retire_stage_trees`) | The canary hard-codes `len(candidates) == 15`; the host now has **16**. The 16th is `/home/nea/ensemble-src-wt-stage-v0.32.26` — the stage tree of THIS commission's own release, created `13:16:33Z` with its build-provenance sidecar `13:19:08Z`, i.e. **before** the handoff commit (`772d1e8cb`, `13:21:54Z`). The developer's headline run therefore describes an EARLIER host state, not the merged tree. NOT a logic defect: every SUBSTANTIVE assertion in the canary still holds (KEEP 2 by role, `unpushed=1` on v0.32.16, `dirty=2` on v0.32.11/12/13/v3214, RETIRE on v0.32.17/18/19-dec5/20/21/22/24) — only the hard-coded COUNT pin is stale. |
| R2 | `tests/unit/services/test_context_module_split.py::test_context_messages_is_under_three_thousand_lines` | PRE-EXISTING (proven) | RED identically at BASE: `3269 lines` at `5a4fc688b`, `3322 lines` at `772d1e8cb` (ceiling 3000). The change grew the pre-existing violation by **+53 lines** (M1's stale-injection guard) without flipping a red that was already red. |
| R3 | `tests/unit/test_instance_read_shakedown_defects.py::TestF12StatusForwardSeam` ×4 (`test_status_reaches_the_repository`, `test_status_defaults_to_none`, `test_omitted_status_is_present_as_a_key`, `test_neighbour_kwargs_are_not_disturbed`) | PRE-EXISTING (proven) | BASE leg: `4 failed, 82 passed`; merged leg: `4 failed, 83 passed` — node-for-node identical (`AttributeError` in `daemon/services/instance_lifecycle.py`, a mock missing `list_child_ids_for_parents`). |

---

## 2. The developer's claims, re-measured (my own numbers)

| Claim | Measured | Verdict |
|---|---|---|
| 510 passed / 1 skipped across the commission suites + four release gates | **509 passed, 1 FAILED, 1 skipped** (511 collected, same 15 files) | **DISPUTED** — R1 |
| census 122 / 0 | `bash tests/test_executor_family_payload.sh` → **122 passed, 0 failed** | ✅ VERIFIED |
| both drift tripwires RUN (not skipped) | `pytest -q -rs tests/unit/test_disk_class_budget.py tests/unit/test_resource_threshold_response_revision.py` → **48 passed, 0 skipped**; mutation of the policy's byte budget → tripwire **RED** | ✅ VERIFIED (and proven load-bearing) |
| the flake is dead (6/6) | 6 × `test_identical_json_modulo_transport_with_pinned_now` → **6 × 1 passed** | ✅ VERIFIED |
| the leak is frozen at 925 dirs across a full run | `/tmp/shakedown-fleet-*`: **925 → 925** across a full run of `test_instance_read_shakedown_defects.py` | ✅ VERIFIED |
| retire dry-run: KEEP 2 / REFUSE 6 / RETIRE 7, nothing removed | **KEEP 2 / REFUSE 6 / RETIRE 8**, 16 candidates, worktree list **59 → 59** | **DISPUTED** (count) — the 8th RETIRE is the pending release's own stage tree `…-stage-v0.32.26`; "nothing removed" ✅ |

---

## 3. The eight executable regression fixtures — exists? asserts the trap? mutation-proven?

| # | Fixture | Executable test | Mutation (flip the guard) | Result |
|---|---|---|---|---|
| 1 | single-sample runway → REFUSED; ≥N samples over a stated window; BAND never a point | `test_disk_velocity.py::test_fix1_one_interval_yields_no_rate_at_all`, `test_fix1_three_samples_are_still_below_the_floor` | MUT-1: `min_samples`/`min_sustained_intervals` floors relaxed | **RED** (3 failed) |
| 2 | a vanished PID is not a dead run (process table AND artifact write times AND progress file) | `test_disk_reclaim_regressions.py::TestFixture2VanishedPidIsNotADeadRun` (10 nodes) | MUT-2: the process-table leg alone decides | **RED** (2 failed) |
| 3 | clean + pushed ≠ reclaimable (LIVE LANE OWNERSHIP) | `TestFixture3CleanAndPushedIsNotReclaimable` (9 nodes) | MUT-3: the live-lane veto removed | **RED** (4 failed) |
| 4 | repo-global unpushed count is an artifact; per-tree truth is `origin/latest..HEAD` | `TestFixture4RepoGlobalUnpushedCountIsNotPerTreeTruth` (7 nodes) | MUT-4: the global count used as the verdict | **RED** (6 failed) |
| 5 | path names RESOLVED, never guessed by prefix | `TestFixture5PathsMustBeResolvedNotGuessed` (9 nodes) | MUT-5: exact basename → prefix match | **RED** (2 failed) |
| 6 | the percentage is a CEILING; the action selects on BYTES | `test_disk_reclaim_eligibility.py::TestCeilingBudget`, `::TestSelection` | MUT-6a: the ceiling no longer bounds the selection · MUT-6b: the displayed Use% quoted as the true ratio | **RED** (2 failed) · **RED** (1 failed) |
| 7 | "swept" vs "commit" — read the TERMINAL event, not the last | `test_promote_outcome_terminal_event.py` (6 nodes) | MUT-7: the last event overrides the terminal event | **RED** (4 failed) |
| 8 | the df sawtooth / delete-lag gap — every rate claim states WINDOW + SAMPLE COUNT | `test_disk_velocity.py::test_fix8_*` (6 nodes) | MUT-8: the band drops its window and sample count | **RED** (2 failed) |

All eight fixtures have an executable test in the selection I ran, each asserts the
trap is refused, and each was mutation-proven. **15 mutations applied, 14 turned
the target RED; the one that stayed green is explained and closed below.**

---

## 4. The two gaps, answered by execution

### GAP 1 — is there a first-class D4 verdict in `disk_reclaim_eligibility.py`?

**The core: NO — CONFIRMED.** `grep -c 'D4\|d4' scripts/maintenance/disk_reclaim_eligibility.py` → **0**.
No D4 constant in `__all__`; `decide_reclaim_eligibility(candidate, registration, liveness,
ownership, unpushed, clean, protected)` — there is **no D4 leg**; the core's only
per-tree commit predicate is the unpushed count (`UnpushedDecision` fields: `verdict`,
`unpushed_commits`, `source`, `global_count`, `global_count_rejected`, `reason`).
The only `--not --remotes` occurrences are in docstrings (FIXTURE 4's explanation),
never a code predicate.

**The executor: the D4 gate IS implemented — the claim "the gate is not implemented" is REFUTED.**
`scripts/maintenance/retire_stage_trees.sh` AXIS 4 runs
`git rev-list --count <head> --not --branches --tags --remotes` per candidate and
refuses with `D4-protect(commits-nowhere-else:N)`.

**Independent execution** (my own synthetic repo, built from scratch — the
commission's pytest fixture is NOT reused; pack `disk_auto_mgmt_seam_probes`, node N1):
```
REFUSE …/wt-d4      tag=- head=9c6a6b2bd778 dirty=0 unpushed=1 held=no d4=nowhere-else reasons=D4-protect(commits-nowhere-else:1),unpushed=1
RETIRE …/wt-control tag=v1.0.0 head=b9e5de491ede dirty=0 unpushed=0 held=no d4=elsewhere reasons=-
```
The orphan commit is provably covered by no branch, no tag and no remote
(`branch --contains` = ∅, `tag --contains` = ∅, `branch -r --contains` = ∅).

**Is the UNPUSHED leg a superset of D4?** YES, provably: D4 ⟹ the commit is not
reachable from `origin/latest` ⟹ `origin/latest..HEAD ≥ 1` ⟹ `UNPUSHED_COMMITS_PRESENT`.
So D4 is a strictly **stronger reason label** on a set the unpushed leg already
refuses — safe-but-unexpressive, exactly as suspected. Execution shows the D4
refusal always carries `unpushed=1` alongside it.

### GAP 2 — is there an `executability` field on `BudgetEntry`?

**CONFIRMED: NO.** `BudgetEntry` fields are exactly
`class_key, measured_bytes, byte_budget, measured_label, guard, needs, provenance, measured`.
`has executability: False`. A repo-wide grep for `executab` in `scripts/`, `daemon/`,
`agents/`, `tests/` returns **zero** hits in the disk lane (only unrelated prose in
`CHANGELOG.md`/legacy files). The classes are therefore ranked by TABLE ORDER, not
by executability, and **no test asserts an executability ordering** (nothing to assert).
The class table as it stands:
`journald-vacuum-keep-1GiB · orphaned-run-dir-scratch · shakedown-fleet-tmp ·
superseded-release-stage-trees · pytest-scratch-residue · user-caches ·
xdg-state-share · ephemeral-dir · tmp-test-clones · leak-detection`.

---

## 5. The leak fix — real, and quantified against the base

| Leg | Before | After | Delta |
|---|---|---|---|
| BASE `5a4fc688b` (`/tmp/base-wt-disk`) | 925 | **969** | **+44 leaked dirs per run** |
| MERGED `772d1e8cb` | 925 | **925** | **0 leaked** |

The merged teardown is `try: yield engine / finally: dispose (guarded) / shutil.rmtree(tmpdir)` —
**no `ignore_errors`** (0 occurrences in the merged tree; it existed only in two
intermediate branch commits, `546c07329` and `1a2d8c7b0`, and was removed by
`d43032b1e` before the merge; the BASE had **no teardown at all**).

**The suite cannot pass with a broken teardown — proven:**
- MUT-9 (the `rmtree` removed) → **RED**: `LEAK: fleet_db left /tmp/shakedown-fleet-… behind`.
- MUT-9c (the forbidden silent shape: `chmod 0o500` + `rmtree(ignore_errors=True)`) → **RED**: the same `LEAK:` assertion.
- MUT-9b (`rmtree(ignore_errors=True)` with a SUCCESSFUL removal) stayed green — that is a
  property of the mutation (nothing failed to remove), **not** a hole in the guard: MUT-9c
  proves the guard catches the silent teardown whenever the removal actually fails.

---

## 6. The retire path — safe by construction (exercised)

- **Dry-run is the default:** `apply=False`, no `removing:` line, worktree list byte-identical (59 → 59).
- **Removal is `git worktree remove` ONLY:** the apply output carries `removing: git worktree remove <path>`;
  no `--force`, no `rm -rf`, no `prune` (pack node N6 + the commission's own `test_apply_retires_only_the_clean_pushed_superseded_tree`).
- **A D4-protected, unpushed or dirty tree is NEVER removed** (pack node N6: all three survive the apply; the RETIRE tree is removed).
- **Exact tally on the live host:** `current=v0.32.25 rollback=v0.32.23 apply=False candidates=16 keep=2 refuse=6 retire=8`.

## 7. The ownership gate

- CORE: a live-lane worktree is REFUSED for reclaim regardless of class match —
  `TestFixture3…::test_the_ownership_gate_refuses_every_tree`,
  `TestFixture3…::test_the_combined_decision_refuses_every_tree`,
  `TestLaneOwnership::test_a_live_lane_owning_the_candidate_blocks_it` — 6 focused nodes, all pass; MUT-3 proves the veto is load-bearing.
- CLASS-BUDGET SELECTOR: `test_disk_class_budget.py::test_selection_live_lane_never_selected`,
  `::test_selection_unknown_ownership_refuses`, `::test_selection_no_ownership_fails_closed` — pass; MUT-10 proves the gate is load-bearing (2 failed when removed).
- **THE SEAM (finding, not a red):** the retire EXECUTOR carries **zero** ownership/census awareness
  (`grep -cE 'wt\.claim|ownership|census' scripts/maintenance/retire_stage_trees.sh` → 0) and the
  DECISION CORE is not its caller. Consequence, observed on the live host: the pending
  release's own stage tree `/home/nea/ensemble-src-wt-stage-v0.32.26` — recorded in the shared
  meta KV as *"STAGED, left in place for the ceremony lane (G3-protected)"* — is classified **RETIRE**
  (`held=no`, `dirty=0`, `unpushed=0`, `d4=elsewhere` because the `v0.32.26` tag covers it).
  A `--apply` run before the ceremony would remove it. The `held` re-check is the only mitigation.
  The handoff DISCLOSES the keep-set divergence (policy wording "current + rollback + staged" vs the
  enforced "current + rollback") and the ceremony race; the mechanical consequence is not in the CHANGELOG.

## 8. The stale-injection guard

- LOUD on a stale injection: `TestTheGuardFires::test_stale_injected_version_fires_error_log_counter_and_marker` — pass; MUT-11 (the marker silenced) → **RED**.
- SILENT once the head is injected: `TestTheGuardIsSilent::test_injected_equal_to_head_is_silent` — pass.
- NEVER crashes message assembly: `TestTheGuardNeverRaises::test_an_exploding_read_degrades_to_warning_and_no_marker` — pass (the guard is wrapped in a `try/except` in `daemon/services/context_messages.py::_stale_skill_marker`).
- The marker + counter are in the tree: `daemon/services/skill_lineage_head.py:94` (`[STALE SKILL VERSION]`) and `:99` (`skill_injection_stale_version_served_total`).

## 9. Byte hygiene

- Every byte figure carries its own timestamp: `CandidateSize.measured_at` is the census row's own `ts_utc`; the class table's `measured_label` carries `(measured 2026-12-05)` on every measured row.
- No percentage is quoted as a ratio: `CeilingBudget` keeps `true_used_ratio` (`used/(used+available)`) and `displayed_use_pct` (`used/total`) as SEPARATE fields; MUT-6b (collapsing them) → **RED**.

---

## 10. The pack I registered

`test/packs/disk_auto_mgmt_seam_probes.sh` — **9/9 nodes GREEN** on the merged tree.
It is the independent EXECUTOR witness (the commission's packs assert the CORE in isolation):
N1 D4 refused + named · N2 control RETIRE · N3 per-tree unpushed named · N4 dirty named ·
N5 dry-run removes nothing · N6 `git worktree remove` only, the D4/unpushed/dirty trees survive ·
N7 the core rejects a disagreeing repo-global count · N8 the core carries 0 `D4` occurrences ·
N9 the executor carries 0 ownership/census references.
N8/N9 are **seam pins**: they fail loudly if either side of the core↔executor seam later moves.
Registered as ONE row in `.agents/tester/PACKS.md` (block `disk-auto-mgmt-seam-probe-sonic-tester-20261205`);
`tests/unit/test_packs_row_citations.py` re-run after the edit → 3 passed.

---

## 11. Seam sweep over the touched modules' consumers

`pytest tests/repositories/test_skill_repository.py tests/unit/services/test_context_messages_stable_id.py
tests/unit/services/test_context_module_split.py tests/services/test_skill_injection_budget.py
tests/services/test_skill_metrics_service.py tests/unit/services/test_skill_injection_*.py
tests/unit/tools/test_upgrade_journal.py tests/unit/tools/test_upgrade_tools.py
tests/unit/tools/test_upgrade_registration.py tests/integration/test_maintenancer_upgrade_gate_refuses.py
tests/unit/test_disk_sweep_fence.py` → **783 passed, 1 FAILED (R2, pre-existing), 1 skipped**.

## 12. Release plumbing spot-check

`PIPELINE_SCRIPTS_FLOOR_COMMIT` / `PIPELINE_SCRIPTS_REV` re-pinned to `615ebae25…`:
exists ✅ · descendant of the previous floor `b2cd4cb1…` ✅ · an ancestor of the merged tip ✅
(the live promote's arm-time scripts-dir provenance guard will accept it).
The five new `scripts/maintenance/` members are declared in the shell family list, the
daemon mirror (`daemon/tools/upgrade_journal.py::EXECUTOR_FAMILY_PATHS`) and the exec-bit list.

---

## 13. Findings that are NOT test reds (adjudication items)

**F1 — `CHANGELOG.md:22` states a GATE THAT DOES NOT EXIST.**
> "The stage-tree retire path is dry-run by default and `--apply` requires `--ceremony-closed`"

`scripts/maintenance/retire_stage_trees.sh:66` says the opposite:
`--ceremony-closed) shift ;;   # legacy no-op — NOT required to act`.
The runbook (`docs/runbooks/disk-stage-tree-retire.md:75`: "NO ceremony handshake is required to act")
and the HANDOFF both agree with the CODE. The CHANGELOG is the sole outlier — and the
CHANGELOG is what an operator reads first, on a DESTRUCTIVE path.

**F2 — `CHANGELOG.md:17` token figures are STALE against the merged tree.**
It says "`ARI_SKILL_TOKEN_CAP` is raised 1,200 → 6,750 … The commissioned body measures 6,648".
Measured with the house harness (`tests/benchmarks/measure_tokens.py::count_text_tokens_o200k`):
the body is **8,482 o200k tokens** (33,134 B) and the pinned cap is **8,600**
(`tests/unit/test_packs_row_citations.py::ARI_SKILL_TOKEN_CAP`), i.e. +1.39 % headroom — the
HANDOFF's figures, not the CHANGELOG's.

**F3 — `CHANGELOG.md:16` describes a "before" that is not the commission's base.**
It says the fixture's `shutil.rmtree(..., ignore_errors=True)` swallowed its own failure.
At the commission's BASE (`5a4fc688b`) the fixture had **no teardown at all** (`yield engine` +
`engine.dispose()`); `ignore_errors=True` existed only in two INTERMEDIATE branch commits
(`546c07329`, `1a2d8c7b0`) and was removed by `d43032b1e`. The fix is real and stronger than
the CHANGELOG says (base leaks 44 dirs/run, merged leaks 0); only the description of the
"before" is imprecise.

**F4 — the executor/core seam** (see §7): the ownership gate and the D4 gate live on OPPOSITE
SIDES of the seam and neither side is wired to the other. The D4 gate is executor-only; the
ownership gate is core-only. The pending release's own stage tree is a live RETIRE candidate.

**F5 — the canary's hard-coded count** (R1) is a brittle pin: the canary is documented as a
"live-truth canary", but it pins a COUNT (15) as well as the partition, so it reddens on any
host growth. The partition assertions themselves all still hold.

---

## 14. Commands run (exact)

```bash
# worktrees
git -C /home/nea/ensemble-src worktree add --detach /home/nea/ensemble-src-wt-sonic-tester-disk 772d1e8cb
git -C /home/nea/ensemble-src worktree add --detach /tmp/base-wt-disk 5a4fc688b
git -C /home/nea/ensemble-src worktree add --detach /tmp/mut-wt-disk  772d1e8cb

# LEG 1 — the commission's 15-file suite (the handoff's "How to verify" list)
cd /home/nea/ensemble-src-wt-sonic-tester-disk
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"
timeout 1500 /home/nea/ensemble-src/.venv/bin/python -m pytest -q -rs -p no:cacheprovider \
  --basetemp "$ENSEMBLE_PYTEST_SCRATCH_ROOT/base" \
  tests/unit/services/test_skill_lineage_head.py tests/unit/services/test_skill_stale_injection_guard.py \
  tests/unit/test_resource_threshold_response_revision.py tests/unit/test_disk_velocity.py \
  tests/unit/test_disk_reclaim_eligibility.py tests/unit/test_disk_reclaim_regressions.py \
  tests/unit/test_disk_class_budget.py tests/unit/test_retire_stage_trees.py \
  tests/unit/test_promote_outcome_terminal_event.py tests/unit/test_disk_inflight_detector.py \
  tests/unit/test_run_disk_inflight_detector_wrapper.py tests/unit/test_executor_family_declarations.py \
  tests/unit/test_disk_executor_family_declaration.py tests/unit/test_executor_family_retention_elements.py \
  tests/unit/test_packs_row_citations.py
# → 1 failed, 509 passed, 1 skipped  (R1)

# LEG 2 — the census
timeout 900 bash tests/test_executor_family_payload.sh
# → executor family payload tests: 122 passed, 0 failed

# LEG 3 — the drift tripwires (must RUN, not skip)
timeout 600 /home/nea/ensemble-src/.venv/bin/python -m pytest -q -rs -p no:cacheprovider \
  tests/unit/test_disk_class_budget.py tests/unit/test_resource_threshold_response_revision.py
# → 48 passed (0 skipped)

# LEG 4 — the flake, 6x
for i in 1 2 3 4 5 6; do timeout 200 /home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_disk_inflight_detector.py::test_identical_json_modulo_transport_with_pinned_now; done
# → 6 x "1 passed"

# LEG 5 — the leak (merged then base)
ls -d /tmp/shakedown-fleet-* | wc -l     # 925
timeout 600 … pytest -q tests/unit/test_instance_read_shakedown_defects.py
ls -d /tmp/shakedown-fleet-* | wc -l     # 925   (merged: no growth)
cd /tmp/base-wt-disk && … pytest -q tests/unit/test_instance_read_shakedown_defects.py
ls -d /tmp/shakedown-fleet-* | wc -l     # 969   (base: +44 per run)

# LEG 6 — the retire path (DRY-RUN only; --apply NEVER run against the real repo)
timeout 300 bash scripts/maintenance/retire_stage_trees.sh
# → current=v0.32.25 rollback=v0.32.23 apply=False candidates=16 keep=2 refuse=6 retire=8

# LEG 7 — my new pack
timeout 300 bash test/packs/disk_auto_mgmt_seam_probes.sh
# → 9 passed, 0 failed

# LEG 8 — the seam sweep (14 consumer files)
timeout 1500 … pytest -q -rf tests/repositories/test_skill_repository.py … tests/unit/test_disk_sweep_fence.py
# → 1 failed (R2, pre-existing), 783 passed, 1 skipped

# the mutations (15) — /tmp/mutate_disk_guards.py, /tmp/mutate_disk_guards2.py, /tmp/mutate_leak_silent.py
timeout 1700 /home/nea/ensemble-src/.venv/bin/python /tmp/mutate_disk_guards.py   # 12 applied, 11 RED, 1 explained-green
timeout 900  /home/nea/ensemble-src/.venv/bin/python /tmp/mutate_disk_guards2.py  # 3 applied, 3 RED
timeout 600  /home/nea/ensemble-src/.venv/bin/python /tmp/mutate_leak_silent.py   # 1 RED

# the independent D4 probe
timeout 300 bash /tmp/d4_probe.sh
```

---

## ADDENDUM — 2026-12-05, sonic-developer re-dispatch `disk-auto-mgmt-r1-m6`

> **This is an ADDENDUM, appended by the sonic-developer's re-dispatch — it is NOT
> part of the sonic-tester's original record.** Everything ABOVE this line is the
> tester's original file, left byte-for-byte intact: the tester's measurements
> were TRUE WHEN MEASURED (at `772d1e8cb`, before R1-M1 and R1-M2 landed), and
> none of them are edited, softened or removed here.

### A. What the re-dispatch changed, and why

Two of the pack's nine nodes pinned the PRE-FIX seam state. Both seams were
inverted by the re-dispatch's own modules, so both pins now assert the FIX:

| Node | The tester's original pin (true at `772d1e8cb`) | The post-fix truth | Re-pinned to |
|---|---|---|---|
| N8 | the CORE carries **0** `D4`/`d4` occurrences — the D4 verdict is executor-side | R1-M2 landed a first-class D4 leg IN THE CORE (`D4_ELSEWHERE` / `D4_NOWHERE_ELSE` / `D4_UNKNOWN` + `D4_REFUSAL_REASON`, reachable from `decide_reclaim_eligibility`, fail-closed when omitted) | the CORE **CARRIES** the D4 leg — the vocabulary is named, the leg evaluates, it is reachable from `decide_reclaim_eligibility`, it refuses when omitted, and its reason is distinct from the unpushed one |
| N9 | the EXECUTOR carries **0** ownership/census references — the ownership gate is core-side | R1-M1 landed census gating IN THE EXECUTOR (the canonical ownership vocabulary is imported from the core, a missing/empty census read is `OWNERSHIP_UNKNOWN`, an unreadable `/proc` entry is unknown-held) | the EXECUTOR **CARRIES** the ownership/census gate — the canonical import, a missing-census refusal and an unreadable-`/proc` refusal are asserted |

### B. A third inversion the re-dispatch did not anticipate: N2 and N6

The re-dispatch measured the merged tree as "8 passed / 1 failed". The state
measured at the integration tip `be039907f` was in fact **5 passed / 4 failed**
(`N2`, `N6`, `N8`, `N9`). R1-M1's new gates — the successor-promoted proof, the
ownership census and the process-census completeness gate — refuse the pack's
CONTROL tree as well, because the pack's synthetic fixture satisfied none of
them. Every tree was therefore refused by the same three GLOBAL reasons, and the
pack's axis pins were masked by a refusal that had nothing to do with their axis
(N2 wanted `RETIRE` and got `REFUSE`; N6 wanted one removal and got none).

The FIXTURE was completed — the pack's N1–N7 **assertions are unchanged**; only
the shared fixture and the two invocations grew. The pack now supplies, inside
its own `mktemp -d` sandbox: a synthetic release journal (a promoted successor),
a synthetic COMPLETE ownership census and a synthetic COMPLETE process census.
The pack is consequently HERMETIC: it no longer depends on how many of the host's
`/proc` entries are readable (the pre-fix pack inherited the host's partial
census — `unreadable=233/255` — and the host's real release journal at
`/home/nea/agents-ensemble`, whose `staged=v0.32.26` it printed).

### C. Measured after the re-pin

`bash test/packs/disk_auto_mgmt_seam_probes.sh` on `sonic/disk-auto-mgmt-r1-m6`
(core + executor at R1-M1 and R1-M2): **9 passed, 0 failed**.

### D. The re-pinned nodes are NOT tautologies

Each was proven to go RED against a SCRATCH COPY of the tree; the real files
were never mutated (`git diff -- scripts/maintenance/` was empty afterwards).

| RED proof | Mutation (scratch copy only) | Result |
|---|---|---|
| N8 | the D4 vocabulary removed from the core (the pre-fix core) | **N8 RED** — "the CORE side lost the D4 leg"; 8 passed / 1 failed |
| N8 | the D4 leg wired out of `decide_reclaim_eligibility` (vocabulary kept) | **N8 RED** — the D4 refusal reason is no longer among the blockers; 8 passed / 1 failed |
| N9 | the ownership-census refusal removed from the executor | **N9 RED** — the missing-census run RETIREs the tree instead of refusing it; 8 passed / 1 failed |
| N9 | the process-census completeness gate removed from the executor | **N9 RED** — the unreadable-`/proc` run RETIREs the tree instead of refusing it; 8 passed / 1 failed |
