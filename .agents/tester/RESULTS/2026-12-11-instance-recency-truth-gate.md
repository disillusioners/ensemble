# Instance-recency truth — the v0.32.54 dual-side gate artifact (base `fc1a077fcf` vs tip `c5cb3b44b`)

**Date:** 2026-12-11 · **Host:** ensemble-vm — macOS **darwin** arm64 · Python **3.13.3** (the canonical venv, `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python`) · pytest 9.0.2 · pytest-timeout 2.4.0
**BASE (shipped v0.32.49):** `fc1a077fcfca937db9f96cf3cba80337c3953254`
**TIP (measured):** `c5cb3b44b820228d45dba96afcdabd04d3572979` — carries all three modules (evidence-rescue, instance-recency, ram-guard-truth) + the ledger fix + the release-hygiene note + the ledger pointer + the two pack registrations + the release-claim rewrite to 0.32.54 + the instance-recency revision (`f85eeb633` + merge `d7d1796a5`) + the cherry-picked v0.32.49 artifact file (`0c59c231c`) (the tip carried the 0.32.50 bump at measurement time; the release number was later fixed at 0.32.54).
**This artifact's own commit is the SUCCESSOR of the measured tip and is DOCS-ONLY** — it rewrites this single RESULTS file and changes nothing else. Its parent (`6c583d268`, the release-hygiene commit) sits on `c5cb3b44b`, so the measurement still describes the tree it describes.
The measured tip is `c5cb3b44b`; the commits that follow it on the branch are (i) the release-claim rewrite to 0.32.54 and (ii) the trunk merge rehearsal — the release-claim rewrite touches the three version pins and the provenance comments ONLY (no behaviour), and the trunk merge brings the TRUNK's own releases along; neither changes the measured red sets, which are re-verified at the final tip by the planning layer.
Anti-stale hazards honoured on the re-run: stale `.pyc` cleared in BOTH trees before the runs (the version-literal hazard) and the interpreter pinned to the canonical venv 3.13.3 on every leg.
**Why this artifact exists.** The previous artifact (same file, previous bounce) measured tip `20ab98e74` — a tree that did NOT contain the instance-recency revision (`f85eeb633`) or the cherry-picked v0.32.49 artifact. This re-measurement supersedes it: the measured tip is now `c5cb3b44b`, which carries everything (including the re-run that confirmed byte-identical red sets).

## Verdict

> **ZERO branch-caused reds** — on BOTH digest constructions (see §2), the red set is **BYTE-IDENTICAL** base → tip, and the **MECHANISM** behind every one of the 92 common reds is **UNCHANGED** (§3). The verdict transfers to the tip.
>
> **Both NEW packs are GREEN and REGISTERED** in `.agents/tester/PACKS.md`: `instance_recency_truth_unit_test` (16 nodes, `RESULT: PASS`, rc=0) and `ram_guard_truth_unit_test` (20 nodes, `RESULT: PASS`, rc=0).
>
> **All reds are PRE-EXISTING, base-identical families** (§4) — none is branch-caused.
>
> **Standing caveat:** this gate ran on **darwin**. Linux-only legs (cgroup/systemd containment, real kill ordering, breach detection) are NOT verified here and rest on the developer's Linux stamps in PACKS.md. No live daemon was run (no deploy/promote/restart permitted or attempted).

---

## 1. The measurement — exact commands

### 1.1 The runner and the diff

```
bash /tmp/sonic-gate/gate.sh <base|tip> <worktree> <outdir>
bash /tmp/sonic-gate/redset_diff.sh <base-outdir> <tip-outdir>
```

`gate.sh` materialises each leg as its own tree (BASE at `fc1a077fcf`, TIP at `c5cb3b44b`), runs every pack against that tree, and writes the per-pack red sets (BY NODE ID) into `<outdir>`. `redset_diff.sh` unions them per leg, sorts the node ids, and `comm`-compares the two legs.

### 1.2 The FENCE PREFIX (in full — part of every invocation)

The DB/credential environment is scrubbed **PER VARIABLE**. **NEVER the `env -u POSTGRES_*` glob** — bash does not glob env names, so a "fenced" run could still see an ambient `POSTGRES_DB=ensemble_prod` and hit prod:

```
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST \
    -u POSTGRES_PORT -u POSTGRES_URL \
    -u DATABASE_URL -u DATABASE_URL_POSTGRES \
    -u ENSEMBLE_DB_DSN \
    -u PG_TEST_DB -u PG_TEST_HOST -u PG_TEST_MAINT_DB -u PG_TEST_PASSWORD \
    -u PG_TEST_PORT -u PG_TEST_URL -u PG_TEST_USER -u PG_TEST_ALLOWED_DBS \
    -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD \
    -u PGPASSFILE -u PGSSLMODE -u PGSERVICE -u PGSERVICEFILE \
    -u ENSEMBLE_CONFIG \
    -u ENSEMBLE_AUTH_SECRET -u ENSEMBLE_AUTH_TOKEN -u ENSEMBLE_AUTH_PASSWORD \
    -u ENSEMBLE_AUTH_USER -u ENSEMBLE_AUTH_USERNAME -u ENSEMBLE_AUTH_API_KEY \
    -u ENSEMBLE_AUTH_JWT_SECRET -u ENSEMBLE_AUTH_ENABLED \
    -u PLANE_API_KEY -u PLANE_BASE_URL -u PLANE_MCP_API_KEY -u PLANE_MCP_URL \
    -u PLANE_MCP_WORKSPACE_SLUG \
    -u ENSEMBLE_BASH_TRACKING_ID
```

plus, on the same command line:

| variable | value | why |
|---|---|---|
| `ENSEMBLE_SELF_ENV` | `dev` | the host's ambient value is `live` — a scrubbed run must not read itself as the live daemon |
| `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES` | `0` — pinned EXPLICITLY, **never `env -u` on it** | `env -u` strips the ambient guard; the boot sweep then kills LIVE processes |
| `PYTHONDONTWRITEBYTECODE` | `1` | a probe must not write `.pyc` into a tree promised read-only |
| `PYTHONPATH` | `<worktree>:<plugins>` | the tree under test comes first |
| `WT_EXPECT_ROOT` | `<worktree>` | the origin fence's expected root |
| pytest plugin | `-p wt_origin_fence` | **LOAD-BEARING**: the canonical venv carries an editable `.pth` pointing at the MAIN checkout, so a bare `import daemon` can silently resolve the WRONG tree. The fence **hard-fails rc=99** if `daemon` or any `daemon.*` module resolves outside the worktree |
| pytest plugin | `-p no:cacheprovider` | no `.pytest_cache` written into the tree |
| pytest flag | `-rfE` | the reds print **BY NODE ID** — the red set is `comm`-comparable |
| pytest flag | `--basetemp=<repo>/.pytest-scratch/<pack>` | a **non-volatile** basetemp inside the tree |

**Interpreter:** the canonical venv's python (**3.13.3**) for EVERY leg. **Each run PROVED its tree** through the origin fence above (rc=99 ⇒ wrong tree, never a silent import from the main checkout).

### 1.3 The per-pack invocations

**Script-based packs** (their fences are carried IN-SCRIPT as well — a bare `bash test/packs/<pack>.sh` is already fenced):

```
cd $WT && PYTHON_BIN=${PYTHON_BIN:-$WT/.venv/bin/python} timeout 300 bash test/packs/<pack>.sh
```

**Direct (pytest) packs** — the canonical venv python, the same flags, the same fence prefix:

```
<canonical-venv>/bin/python -m pytest <files> -q -p no:randomly --tb=short \
    --timeout=60 --basetemp=<repo>/.pytest-scratch/<pack>
```

---

## 2. The red-set digests — BOTH constructions

The red set is the sorted node-id list of the union of every pack's reds (the file is `comm`-comparable; the digest below is its sha256).

### Construction (i) — the Tier-1 D2-only digest (built EXACTLY as giter built it)

The same 34-file D2 set, giter's node-id recipe `grep -E '^(FAILED|ERROR) [^ ]+' | sed -E 's/^(FAILED|ERROR) //; s/ - .*$//' | sort -u`, then `LC_ALL=C sort -u` + `shasum -a 256`:

| leg | tree | red node ids | sha256 |
|---|---|---|---|
| base | `fc1a077fcfca937db9f96cf3cba80337c3953254` | 48 | `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660` |
| tip | `c5cb3b44b820228d45dba96afcdabd04d3572979` | 48 | `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660` |

```
comm -13 <base-node-ids> <tip-node-ids>   ⇒  EMPTY
comm -23 <base-node-ids> <tip-node-ids>   ⇒  EMPTY
```

The digest is the **SAME string giter recorded** (`27b95d20…`), so the two artifacts are directly comparable.

### Construction (ii) — the union of EVERY pack's reds

| leg | tree | red node ids | sha256 |
|---|---|---|---|
| base | `fc1a077fcfca937db9f96cf3cba80337c3953254` | 92 | `532a00d19bffe895bcb87c1907fb132a6e2267fb731d0caedf7e760d719d62f9` |
| tip | `c5cb3b44b820228d45dba96afcdabd04d3572979` | 92 | `532a00d19bffe895bcb87c1907fb132a6e2267fb731d0caedf7e760d719d62f9` |

```
comm -13 <base-node-ids> <tip-node-ids>   ⇒  EMPTY
comm -23 <base-node-ids> <tip-node-ids>   ⇒  EMPTY
```

**The red set is BYTE-IDENTICAL base → tip on BOTH constructions, so the verdict transfers.** Zero growth, zero shrinkage.

---

## 3. The MECHANISM result (the sharpest point)

A node-id digest proves **WHICH** nodes failed, not **WHY**. The planning layer compared the **first assertion message** of every one of the 92 common reds, leg against leg:

> **ZERO mechanism deltas.**

The **only** textual differences are:

1. the **tree path** (the two legs ran in different directories),
2. **memory addresses**,
3. the **NEW counter key `ram_budget_reconcile_failures`** appearing in the one snapshot dict an assertion prints (my intended change — the latch/count fix),
4. a **`duration_seconds` field** inside a repr (`0.015 s` vs `0.030 s`).

The refusal-reason families are **IDENTICAL per leg**. Quote them:

- `test_a_register_overwrite_returns_the_overwritten_grant`, `test_the_ledger_drains_to_zero_across_a_full_lifecycle`, `test_a_failed_kill_keeps_the_reservation` and `test_k5_off_touches_no_guard_registry_or_repository` fail with **`reason=budget-reservation-saturated`** at BASE **and** at TIP — the refusal reason did NOT move.
- The volatile-path family (`test_the_publisher_still_refuses_a_volatile_path`, `test_a_volatile_path_is_refused`) fails **identically** on both legs.

Stated plainly: a **byte-identical red set AND an unchanged failure mechanism**. The change did not move a single failure reason.

---

## 4. The known BASE-IDENTICAL families (PRE-EXISTING, not branch-caused)

Named so the next lane does not re-litigate them.

### 4.1 The darwin volatile-path family

`tests/unit/services/test_ram_guard_budget.py::TestDurablePublisher::test_a_volatile_path_is_refused`, plus the fix_cycle / channel / cluster volatile-path nodes, plus `test_the_capability_line_renders_the_platform_not_a_host_path` ("Darwin").

**Measured reason:** on darwin the publisher resolves `/tmp` → `/private/tmp`, but the `tmp_roots` stay unresolved — the path is therefore NOT refused. Pre-existing; both legs identical.

### 4.2 The `budget-reservation-saturated` family (ENVIRONMENTAL)

`test_a_register_overwrite_returns_the_overwritten_grant`, `test_the_lane_pop_returns_the_grant`, `test_the_ledger_drains_to_zero_across_a_full_lifecycle`, `test_a_failed_kill_keeps_the_reservation`, `test_k5_off_touches_no_guard_registry_or_repository`.

**Measured reason:** on this host the **fleet budget is 0** — the daemon's own anon footprint is UNKNOWN — so **every** admission is refused (`budget-reservation-saturated`). The same reason makes the kill-ordering durable-event family (`neither the append nor the kill ran`) red. Environmental, identical on both legs.

### 4.3 The witness-anchored-recency documented reds

`tests/unit/services/test_witness_anchored_recency_pins.py` — 5 nodes, **documented base reds in that file's own provenance header** (W1 / W2 / W3 / W5b / W7 RED behaviourally at base). Pre-existing and declared.

### 4.4 The F12 seam family

`tests/unit/test_instance_list_order_api.py::TestOrderActivity::*` (4) + `tests/unit/test_instance_read_shakedown_defects.py::TestF12StatusForwardSeam::*` (4) + `tests/unit/test_hide_kb_instances.py` (10).

**Measured reason:** the test's fake repo lacks `list_child_ids_for_parents`, plus a stale registry census (`assert 53 == 1`).

### 4.5 The stale-census / DetachedInstanceError / cache-invalidation families

`tests/test_api.py` (14), `tests/test_memory_system.py` (7), `tests/test_agents_api.py` (2), `tests/test_instance_title.py` (2), `tests/test_models.py` (1), `tests/test_migration_api_comprehensive.py` (2), `tests/unit/tools/test_instance_tools.py` (2), `tests/unit/test_port_holder_identity.py` (2).

**Measured reasons:** a stale error-code census (`assert 27 == 18`), DetachedInstanceError, cache-invalidation asserts, nested-subprocess API/manager meta-tests, and a path assertion.

---

## 5. The per-pack legs (rc / ids / digest)

| pack | rc (base/tip) | ids (base/tip) | digest (base/tip) |
|---|---|---|---|
| `ram_guard_reservation_unit_test` | 0 / 0 | 0 / 0 | `e3b0c442…` |
| `ram_guard_budget_unit_test` | 1 / 1 | 1 / 1 | `6f4ec446…` |
| `ram_guard_kill_ordering_unit_test` | 1 / 1 | 7 / 7 | `a06618ea…` |
| `ram_guard_platform_gate_unit_test` | 0 / 0 | 0 / 0 | `e3b0c442…` |
| `ram_guard_fix_cycle_unit_test` | 1 / 1 | 10 / 10 | `94462198…` |
| `ram_guard_config_router_unit` | 0 / 0 | 0 / 0 | `e3b0c442…` |
| `ram_guard_runtime_unit` | 1 / 1 | 1 / 1 | `cb74780c…` |
| `ram_guard_substrate_unit` | 0 / 0 | 0 / 0 | `e3b0c442…` |
| `core_unit_test` | 1 / 1 | 14 / 14 | `c385d6c5…` |
| `instance_messaging_regression_test` | 0 / 0 | 0 / 0 | `e3b0c442…` |
| `instance_tools_unit_test` | 1 / 1 | 2 / 2 | `5ee18bd5…` |
| `instances_activity_unit_test` | 1 / 1 | 28 / 28 | `…` |
| `b4c_services_unit_core_pins_unit_test` | 1 / 1 | 2 / 2 | `76c2f363…` |
| `adhoc_instance_blast_radius` (the instance blast-radius leg) | 1 / 1 | 13 / 13 | `f5983c15…` |
| `instance_recency_truth_unit_test` (NEW, tip-only) | — / 0 | — / 0 | `e3b0c442…` — `RESULT: PASS` |
| `ram_guard_truth_unit_test` (NEW, tip-only) | — / 0 | — / 0 | `e3b0c442…` — `RESULT: PASS` |
| `tier1_d2_only` | 1 / 1 | 48 / 48 | `27b95d20…` |

Every pack's base reds EQUAL its tip reds. **The per-pack digests are IDENTICAL on both legs** (state that). The per-pack digests are the planning layer's measurement, recorded truncated with `…` as given.

---

## 6. The hazard answers (what was actually done)

1. **INTERPRETER.** Every leg ran the canonical venv `PYTHON_BIN=/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python` (Python **3.13.3**, pytest 9.0.2) — the `command -v python3` fallback (3.14.6) was **NEVER** used. The per-leg interpreter is printed in the artifact's run logs.
2. **IMPORT PROOF.** The pack scripts invoke `python -m pytest` themselves, so the proof rode the `PYTEST_PLUGINS=wt_origin_fence` env var (a plugin that hard-fails rc=99 if `daemon` or any `daemon.*` module resolves outside the measured tree). Recorded here, and **no leg fired it**.
3. **PACK SET RE-DERIVED PER LEG.** At base `fc1a077fcf` the reservation pack IS PRESENT (`fc1a077fcf` introduced it), so the BASE leg ran it — giter's base `c113e00cd` did NOT (his base leg ran 3 packs). **This is a DIFFERENT base**, and this artifact says so rather than carrying his absence proof forward. The BASE leg was a **scratch clone** (`git archive fc1a077fcf | tar -x` + `git init`, named `ensemble-src-wt-basemeasure` so the `plugin_registry` checkout-name assert is satisfied), **NOT a worktree**.
4. **Per-variable env scrub** (never the `POSTGRES_*` glob), `ENSEMBLE_SELF_ENV=dev` (the host's ambient value is `live`), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `PYTHONDONTWRITEBYTECODE=1`, non-volatile `--basetemp` under `<tree>/.pytest-scratch/`, `-p no:cacheprovider`, `-rfE`. Packs ran **ONE AT A TIME, sequentially**; the TIP leg ran **ENTIRELY BEFORE** the BASE leg; **no pack timed out** (no rc=124).
5. **Per-pack rc + digest table** — see §5. The per-pack digests are **IDENTICAL on both legs**.
6. **The base leg's `instances_activity_unit_test`** needed the pack's own drift guard satisfied (it compares `EXPECTED_BRANCH`/`EXPECTED_COMMIT` against the tree) — the BASE scratch carries a synthetic commit, so the expectation was set to that scratch's own branch/commit; the TIP leg used its real branch/commit. Recorded as a **harness note**, not a result.
7. **The KNOWN base-identical families and WHY** — see §4, so the next lane does not re-litigate them.

---

## 7. Migration impact

**MIGRATION: none for THIS diff** (no column, no schema change, no `_ensure_postgres_columns` edit). The TRUNK carries one migration of its own — `daemon/migrations/versions/20261210_000001_system_background_queue_to_fifo_peak_gated.sql` (system_background_queue → FIFO, peak-gated) — that is the TRUNK's, and it arrives with the trunk merge, not with this diff.

---

## 8. Known gaps (named, not implied)

1. **No live daemon run.** No deploy / promote / restart was permitted or attempted; the Release-Gate E2E leg is unexercised here.
2. **Linux-only runtime unexercised** — this host is **darwin** (cgroup/systemd containment, real kill ordering, breach detection rest on the developer's Linux stamps in PACKS.md).
3. **The plan-open knowledge read (`explore`) TIMED OUT at 300 s** (anomaly `99d5e038`), so **no stored experience rode into the briefs**.
4. **The POK row `ram-truth-01-counter-set-append-pins` was minted in a NEW family `ram-truth`** for a subject that already had a home (`ram-gate-01-measured-ledger-and-darwin-reds`). No write was refused; the row was **NOT** archived / rewritten / moved by this lane (the curator owns that), and the admission-model fact's surviving home is `ram-gate-01-...` — **DO NOT rewrite it**.

---

## 9. What this artifact supersedes

The committed RAM-gate reservation verification record measured **`a2b91363b`** — two commits earlier than `fc1a077fcf` — and the 18/48 figures for this tip lived only in commit messages. The previous artifact (this same file, previous bounce) measured tip `20ab98e74` (a tree that did not contain `f85eeb633` or the cherry-picked v0.32.49 artifact). From this commit forward, the dual-side gate at the v0.32.54 tip is **COMMITTED**: base `fc1a077fcf` vs tip `c5cb3b44b`, D2-only 48 ids digest `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660` and union 92 ids digest `532a00d19bffe895bcb87c1907fb132a6e2267fb731d0caedf7e760d719d62f9`, both byte-identical, zero growth, zero shrinkage, **mechanism delta zero**, and both new packs GREEN and REGISTERED in `.agents/tester/PACKS.md`.
