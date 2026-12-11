# Instance-recency truth — the v0.32.50 dual-side gate artifact (base `fc1a077fcf` vs tip `20ab98e74`)

**Date:** 2026-12-11 · **Host:** ensemble-vm — macOS **darwin** arm64 · Python **3.13.3** (the canonical venv) · pytest 9.0.2 · pytest-timeout 2.4.0 · `timeout` = GNU coreutils
**BASE (shipped v0.32.49):** `fc1a077fcfca937db9f96cf3cba80337c3953254`
**TIP (measured):** `20ab98e741d6091fe290eb2a5e4ac45e45c3c63d` — the integration tip of `fix/instance-recency-truth`; it carries ALL THREE modules (evidence-rescue, instance-recency, ram-guard-truth) + the ledger fix + the two new pack registrations + the 0.32.50 release bump.
**This artifact's own commit is the SUCCESSOR of the measured tip and is DOCS-ONLY** — it adds exactly ONE new file (this RESULTS artifact) and changes nothing else. Its parent (`4e080df92`, the second parent of the merge `20ab98e74`) has a tree BYTE-IDENTICAL to the measured tip's tree (`git diff --stat 20ab98e74 4e080df92` ⇒ EMPTY — the merge added no tree change), so the measurement still describes the tree it describes.
**Why this artifact exists.** No committed artifact measured the darwin red-set at `fc1a077fcf` — the tip `ensemble-vm` runs. The 18/48 figures were attested only in COMMIT MESSAGES, and the committed artifact (the RAM-gate reservation verification record) measured `a2b91363b`, TWO COMMITS EARLIER. This artifact supersedes that gap going forward: the measurement is now COMMITTED, at THIS tip.

## Verdict

> **ZERO branch-caused reds.** The red set is **BYTE-IDENTICAL** base → tip: **74 node ids** at both legs, sha256 `ef62e29c16d08b43d7f3839c4a39b45cf126623b5c90f8a724735f769f008026` on BOTH legs, `comm -13 base tip` ⇒ EMPTY (zero growth) and `comm -23 base tip` ⇒ EMPTY (zero shrinkage). The verdict transfers to the tip.
>
> **Both NEW packs are GREEN and REGISTERED** in `.agents/tester/PACKS.md`: `instance_recency_truth_unit_test` (16 nodes, `RESULT: PASS`, rc=0) and `ram_guard_truth_unit_test` (20 nodes, `RESULT: PASS`, rc=0).
>
> **All 74 reds are PRE-EXISTING, base-identical families** (the darwin volatile-path family, the `budget-reservation-saturated` / fleet-budget-zero family, the witness-anchored-recency documented reds, the F12 seam family, and the stale-census / DetachedInstanceError / cache-invalidation families) — none is branch-caused.
>
> **Standing caveat:** this gate ran on **darwin**. The Linux-only legs (cgroup/systemd containment, real kill ordering, breach detection) are NOT verified here and rest on the developer's Linux stamps in PACKS.md. No live daemon was run (no deploy/promote/restart was permitted or attempted).

---

## 1. The measurement — exact commands

### 1.1 The runner and the diff

```
bash /tmp/sonic-gate/gate.sh <base|tip> <worktree> <outdir>
bash /tmp/sonic-gate/redset_diff.sh <base-outdir> <tip-outdir>
```

`gate.sh` materialises each leg as a tree of its own (the BASE leg at `fc1a077fcf`, the TIP leg at `20ab98e74`), runs every pack in the list below against that tree, and writes the per-pack red sets (BY NODE ID) into `<outdir>`. `redset_diff.sh` unions them per leg, sorts the node ids, and `comm`-compares the two legs.

### 1.2 The FENCE PREFIX (in full — it is part of every invocation)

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

## 2. The red-set digests — the core of this artifact

The red set is the **sorted node-id list** of the union of every pack's reds (the file is `comm`-comparable; the digest below is its sha256).

| leg | tree | red node ids | sha256 of the sorted node-id list |
|---|---|---|---|
| base | `fc1a077fcfca937db9f96cf3cba80337c3953254` | **74** | `ef62e29c16d08b43d7f3839c4a39b45cf126623b5c90f8a724735f769f008026` |
| tip | `20ab98e741d6091fe290eb2a5e4ac45e45c3c63d` | **74** | `ef62e29c16d08b43d7f3839c4a39b45cf126623b5c90f8a724735f769f008026` |

```
comm -13 <base-node-ids> <tip-node-ids>   ⇒  EMPTY   (zero GROWTH ⇒ zero branch-caused reds)
comm -23 <base-node-ids> <tip-node-ids>   ⇒  EMPTY   (zero SHRINKAGE)
```

**The red set is BYTE-IDENTICAL base → tip, so the verdict transfers.** The digests are equal on both legs, the set differences are empty in BOTH directions, and the 74 reds are all attributable to the known base-identical families of §4 — none is branch-caused.

---

## 3. Per-pack legs (base rc / tip rc / base reds / tip reds)

| pack | base rc | tip rc | base reds | tip reds |
|---|---|---|---|---|
| `ram_guard_reservation_unit_test` | 0 | 0 | 0 | 0 |
| `ram_guard_budget_unit_test` | 1 | 1 | 1 | 1 |
| `ram_guard_kill_ordering_unit_test` | 1 | 1 | 7 | 7 |
| `ram_guard_platform_gate_unit_test` | 0 | 0 | 0 | 0 |
| `ram_guard_fix_cycle_unit_test` | 1 | 1 | 10 | 10 |
| `ram_guard_config_router_unit` | 0 | 0 | 0 | 0 |
| `ram_guard_runtime_unit` | 1 | 1 | 1 | 1 |
| `ram_guard_substrate_unit` | 0 | 0 | 0 | 0 |
| `core_unit_test` | 1 | 1 | 14 | 14 |
| `instance_messaging_regression_test` | 0 | 0 | 0 | 0 |
| `instance_tools_unit_test` | 1 | 1 | 2 | 2 |
| `instances_activity_unit_test` | 1 | 1 | 28 | 28 |
| `b4c_services_unit_core_pins_unit_test` | 1 | 1 | 2 | 2 |
| `adhoc_instance_blast_radius` (the instance blast-radius leg) | 1 | 1 | 13 | 13 |
| `instance_recency_truth_unit_test` (NEW, 16 nodes) | — | 0 | — | 0 — `RESULT: PASS` |
| `ram_guard_truth_unit_test` (NEW, 20 nodes) | — | 0 | — | 0 — `RESULT: PASS` |

Every pack's base reds EQUAL its tip reds. **The per-pack counts overlap** — one node id failing under two packs is ONE id in the union — so the per-pack column sums above the 74 unique node ids of §2; 74 is the deduplicated union.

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

## 5. Measurement hygiene (recorded honestly)

- The **FIRST** tip run's `core_unit_test` leg **ABORTED on a per-test timeout** (the nested `tests/test_manager.py` subprocess) **while the coders' suites were running concurrently on the host**. That aborted leg was **DISCARDED — not counted** (an aborted leg is not a red set; counting it would manufacture a delta).
- It was then re-run **UNCONTENDED** at BOTH legs with the **SAME command** and the **SAME larger cap**:
  - **base: 14 failed / 740 passed / 30 skipped in 85.65 s**
  - **tip: 14 failed / 740 passed / 30 skipped in 73.70 s**
  - with **BYTE-IDENTICAL red sets** (the same 14 node ids).
- A standalone timing of the nested target showed it identical at both legs (**13 passed / 30 skipped in 6.54 s** at tip vs **7.31 s** at base) — so there is **no branch-caused slowdown**; the abort was host contention, not the change.

---

## 6. Known gaps (named, not implied)

1. **No live daemon run.** No deploy / promote / restart was permitted or attempted; the Release-Gate E2E leg is unexercised here.
2. **Linux-only runtime unexercised** — this host is **darwin** (cgroup/systemd containment, real kill ordering, breach detection rest on the developer's Linux stamps in PACKS.md).
3. **The plan-open knowledge read (`explore`) TIMED OUT at 300 s** (anomaly `99d5e038`), so **no stored experience rode into the briefs**.
4. **The POK row `ram-truth-01-counter-set-append-pins` was minted in a NEW family `ram-truth`** for a subject that already had a home (`ram-gate-01-measured-ledger-and-darwin-reds`). No write was refused; the row was **NOT** archived / rewritten / moved by this lane (the curator owns that), and the admission-model fact's surviving home is `ram-gate-01-...` — **DO NOT rewrite it**.

---

## 7. What this artifact supersedes

The committed RAM-gate reservation verification record measured **`a2b91363b`** — TWO COMMITS EARLIER than `fc1a077fcf` — and the 18/48 figures for THIS tip lived only in commit messages. From this commit forward, the darwin red-set at the v0.32.50 tip is **COMMITTED**: base `fc1a077fcf` vs tip `20ab98e74`, 74 red node ids, byte-identical digests `ef62e29c16d08b43d7f3839c4a39b45cf126623b5c90f8a724735f769f008026`, zero growth, zero shrinkage, and both new packs GREEN and REGISTERED.
