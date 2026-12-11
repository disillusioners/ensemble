# Darwin red-set at `fc1a077fcf` — MEASURED (tag `v0.32.49`; was `origin/latest` at measurement time)

**Date:** 2026-12-11
**Subject:** the darwin red-set at `fc1a077fcfca937db9f96cf3cba80337c3953254` (== tag `v0.32.49`; was `origin/latest` at measurement time) vs base `c113e00cd14cbf69139633d2778f3ee3b7949b9f`
**Scope:** the measured commit `fc1a077fcf` (tag `v0.32.49`) was `origin/latest` at measurement time (2026-12-11); `origin/latest` has since advanced — every ref and SHA below is a measurement-time resolution, and no value here describes the current tip of main.
**Nature:** MEASUREMENT job. No code changed, no daemon touched, no release cut, no SSH, no `make install/uninstall/deploy-*`.
**Question:** is the darwin red set at `fc1a077fcf` byte-identical to base `c113e00cd`?

## 0. Verdict

**YES — byte-identical.** Every red-set comparison, in both directions, is empty:

| # | Comparison | `comm -23` (left-only) | `comm -13` (right-only) | Result |
|---|---|---|---|---|
| 1 | BASE pack-18 vs TIP pack-18 | ∅ | ∅ | **identical** |
| 2 | BASE tier-1 (D2, 767 nodes) vs TIP tier-1 (D2-only, 796 nodes) | ∅ | ∅ | **identical** |
| 3 | BASE tier-1 (D2, 767 nodes) vs TIP tier-1 (D1+D2, 839 nodes) | ∅ | ∅ | **identical** |
| 4 | BASE pack-18 vs the committed artifact's §8 18 (measured at `831f746b6`) | ∅ | ∅ | **identical** |

All four legs carry the same red digest `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660`, which is also byte-for-byte the digest recorded by the committed artifact for its BASE leg and for `sha256(base.nodes-C.txt)`.

**Zero branch-caused reds at `fc1a077fcf`.** The 48 tier-1 reds and the 18 pack reds are all pre-existing relative to the branch: every one is red at base with the same node id. Where the failure *mechanism* changed between the legs, membership never changed — and the mechanism change is established at file level, not per node (see §9.1).

**This closes the gap the commission named.** The only committed artifact (`.agents/tester/RESULTS/2026-12-10-ram-gate-reservation-verification.md`) measured the tree at `a2b91363b` and the pack reds at `831f746b6` — NOT at `fc1a077fcf`. Two production commits sit above the artifact's tip and were unmeasured by it (`777f42d1e` Phase-3 consolidated fix M1/M2/M4/M5/M6/M7/M8/F10/F3; `fc1a077fc` convergence H1+H2). `fc1a077fcf` is what ensemble-vm is running. It is now measured, not attested.

---

## 1. Resolved SHAs

| Ref | SHA | `git cat-file -t` |
|---|---|---|
| TIP | `fc1a077fcfca937db9f96cf3cba80337c3953254` | commit |
| BASE | `c113e00cd14cbf69139633d2778f3ee3b7949b9f` | commit |
| tag `v0.32.49^{commit}` | `fc1a077fcfca937db9f96cf3cba80337c3953254` | — |
| `origin/latest` | `fc1a077fcfca937db9f96cf3cba80337c3953254` | — |
| main checkout (NOT used for measurement) | `2076699d60320e84df2510d074ffe567907ce0a3` (branch `latest`) | — |

The main checkout was **never** used to measure: it does not contain `daemon/services/ram_guard/budget.py` and `fc1a077fcf` is not an ancestor of it (merge-base `28ec14338`). It supplied only the shared `.venv`.

---

## 2. Method

### 2.1 Scratch clones (not worktrees, not the frozen tag/branch)

```
git archive fc1a077fcfca937db9f96cf3cba80337c3953254 | tar -x -C /tmp/ensemble-src-wt-tipmeasure
git archive c113e00cd14cbf69139633d2778f3ee3b7949b9f | tar -x -C /tmp/ensemble-src-wt-basemeasure
# then: git init inside each
```

Scratch dir names (MUST satisfy the `plugin_registry` assert `^ensemble-src(-wt-[a-z0-9-]+)?$` — `tests/unit/plugin_subsystem/test_plugin_registry.py:209`; both verified to match):
- `/tmp/ensemble-src-wt-tipmeasure`
- `/tmp/ensemble-src-wt-basemeasure`

Tree digests (`find . -path ./.git -prune -o -type f -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256`):

| scratch | source-only digest (no `.pytest-scratch` / `.pytest_cache` / `data/logs`) | files |
|---|---|---|
| BASE | `cb1d8d67fe3e64cbb7915651c8c200d8dcedf28ad7006bac59b2a0daf211b602` | 18 686 |
| TIP | `626e85b23265dd637cc1d67b15b9807f73a9bed26014e8b5133c91de441bd9d1` | 18 690 |

Pre-measurement digests (post-controls, pre-`__pycache__` rm): BASE `a67c5a6de66666e6e5ae20110ce571918af918486192615a550e6fac301eb6df` (18 699 files), TIP `cd060d5dce9e59ca727a12b729ee80011793e3b7c37bd3ec6e2ae9548beddfdc` (20 236 files). Post-`__pycache__`-rm: BASE `d8ebdba5feeaf166ac6df2459b9b024425b46e1594dbc6031342b76c957ae7fd` (18 689), TIP `972b4e4e99d74f91b61886075cb8d7827e372dbad6a1249ef81d2ff84a596b67` (20 226).
**Quote the source-only digest.** A digest taken after a measurement run is polluted by the measurement (`.pytest-scratch/`, `.pytest_cache/`, `data/logs/ensemble.log` are written into the scratch).

### 2.2 One interpreter for both legs (env-parity)

```
/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python
Python 3.13.3 · pytest 9.0.2
```
One venv, used for every leg at both revs. No second venv was created.

### 2.3 `PYTHON_BIN` override (load-bearing)

All four packs contain the identical line:
```bash
PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"
if [ ! -x "${PYTHON_BIN}" ]; then PYTHON_BIN="$(command -v python3)"; fi
```
A `git archive` scratch has **no `.venv`**, so the fallback fires and resolves `python3` → `/opt/homebrew/bin/python3` = **Python 3.14.6**, while the committed artifact's host was **3.13.3**. A wrong-interpreter import error masquerades as a red. Every pack invocation therefore carried:
```
PYTHON_BIN=/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python
```
All four packs honoured it (verified by reading each script).

### 2.4 Import-proof HARD GATE (and its non-vacuity control)

The pack scripts invoke `python -m pytest` **themselves**, so a `-p <plugin>` flag on the dispatcher's command line never reaches them. The proof is attached via the `PYTEST_PLUGINS` env var instead. Two plugins were written (`/tmp/ens_import_proof_tip.py`, `/tmp/ens_import_proof_base.py`); each raises in `pytest_configure` if `daemon.__file__` resolves outside `$ENS_MEASURE_SCRATCH`.

**Negative control (proof is live, not vacuous)** — BASE cwd, proof pointed at the TIP scratch:
```
exit 3 (pytest INTERNALERROR)
INTERNALERROR> RuntimeError: IMPORT-PROOF FAIL: daemon resolved to
/private/tmp/ensemble-src-wt-basemeasure/daemon/__init__.py, not inside
/private/tmp/ensemble-src-wt-tipmeasure
```
**Positive controls:** BASE exit 0, `12 tests collected in 0.52s`; TIP exit 0, `12 tests collected in 0.51s`.
**During the measured legs:** zero `IMPORT-PROOF` occurrences in any of the 5 TIP outputs and the BASE outputs — the proof never fired spuriously, and `daemon.__file__` resolved to `/private/tmp/ensemble-src-wt-<leg>/daemon/__init__.py` in every run.

### 2.5 Env scrub (mandatory, per-variable — never globbed)

`env -u POSTGRES_*` is a documented **silent no-op** (glob does not expand to `NAME=value` pairs); every name was enumerated and unset individually.

Ambient names found (names only, never values): `ENSEMBLE_BASH_TRACKING_ID`, `ENSEMBLE_SELF_ENV`. No `POSTGRES_*`, `PG_*`, `PG_TEST_*`, `DATABASE_URL*`, `ENSEMBLE_AUTH_*`, `DAEMON_PORT`, `ENSEMBLE_PROC_TRACKING_ID`, `ENSEMBLE_TRACKING_ID` present. Identical at both legs.

Fence prefix used for **every** invocation, identical at both legs:
```
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
    -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_SELF_ENV -u DAEMON_PORT \
    -u ENSEMBLE_BASH_TRACKING_ID -u ENSEMBLE_PROC_TRACKING_ID -u ENSEMBLE_TRACKING_ID \
    -u PG_TEST_USER -u PG_TEST_PASSWORD \
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 \
    PYTHON_BIN=/Users/.../agents-ensemble/.venv/bin/python \
    ENS_MEASURE_SCRATCH=/tmp/ensemble-src-wt-<leg> \
    PYTHONPATH="/tmp/ensemble-src-wt-<leg>:/tmp" PYTEST_PLUGINS=ens_import_proof_<leg>
```
plus `rm -rf daemon/services/ram_guard/__pycache__` in each scratch before its first run (stale-pyc handoff).

**Why the tracking-id scrub is load-bearing:** `.agents/tester/QUARANTINE.md` (row 2026-11-21) records that a parent env carrying a tracking id makes `tests/tools/test_bash_ram_guard.py::TestNoFalseAttribution::test_the_ram_arm_adds_no_child_env_stamp` fail **33/33** — an ENVIRONMENTAL red, not content drift. That file is in the D2 scope.

### 2.6 Timeouts (dual layer)

Command-level: `timeout 300 bash test/packs/<pack>.sh` — rc 0 = PASS, 1 = FAIL, **124 = timeout**. Script-internal guards were left enabled and not extended (budget `timeout 120`, fix_cycle `timeout 180`, kill_ordering `timeout 120`, reservation `timeout 120`, all with `--timeout=60` per-test). **No pack or leg timed out (no rc=124 anywhere).** Packs were run one at a time, sequentially (house rule: "one ballooning pack at a time", OOM box), and the TIP leg was run entirely before the BASE leg — concurrent legs would load-compose differently and manufacture a red-set delta that does not exist.

### 2.7 Failing-node-id extraction (house convention)

```
grep -E '^(FAILED|ERROR) [^ ]+' <out> | sed -E 's/^(FAILED|ERROR) //; s/ - .*$//' | sort -u
```
`grep -E '^FAIL'` was avoided (it matches pytest summary headers → phantom ids). Every extracted count was cross-checked against the summary's `N failed` / `N errors` — **no mismatch anywhere**.

---

## 3. Corrections to the commissioned premises

Three premises in the commission were false and are corrected here. Each changes the method, so each was corrected rather than followed.

| Commission said | Measured reality | Consequence |
|---|---|---|
| `ram_guard_kill_ordering_unit_test.sh` hardcodes `PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python` | **False.** All four packs use `PYTHON_BIN="${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}"` with a `command -v python3` fallback. The `/home/nea` hardcode lives in 18 *other* packs (`sonic_*`, `credential_literal_scan_*`, `pok_gate_*`), none of them ram-gate packs. | The override is still **mandatory** — but for a different reason: the fallback resolves to Python **3.14.6** against the artifact's **3.13.3**. |
| BASE contains all four packs | **False.** `test/packs/ram_guard_reservation_unit_test.sh` **and** both its target files (`test_ram_guard_reservation_ledger.py`, `test_ram_guard_reservation_leaks.py`) are **absent** at `c113e00cd`. | The BASE leg runs **3** packs. The reservation pack is *absent* at BASE — categorically different from green or red — and is never pooled into a digest. |
| Port 8088 is the ensemble self-system | **False on this host.** 8088 = `./bin/iot-server serve` (pid 65260). Ensemble prod = **9797/9798** (pid 1200, v0.31.68); demo = **7979/7980** (pid 1197). | Nothing on any port was killed. Both daemons were confirmed alive and untouched. |

Two further corrections of my own reporting (recorded for honesty): the TIP leg's report carried a **truncated** `kill_ordering` digest string (59 hex chars; the file holds the correct 64) and labelled the Tier-1 48-node set as the pack "union". Both were recomputed from the raw id files; the artifact below carries the file-derived values.

---

## 4. Pack results — both legs

### 4.1 TIP `fc1a077fcf`

| Pack | rc | wall | summary (verbatim) | collected | P/F/S/E | reds | red digest |
|---|---|---|---|---|---|---|---|
| `ram_guard_budget_unit_test` | 1 | 3 s | `1 failed, 11 passed in 0.67s` | 12 | 11/1/0/0 | 1 | `6f4ec4468fc19b683e62f276d3501b9d4b2914a5450ea3a4d45e58d09c84ea7f` |
| `ram_guard_fix_cycle_unit_test` | 1 | 7 s | `10 failed, 163 passed in 4.04s` | 173 | 163/10/0/0 | 10 | `94462198b188c4ad782c3d795ecf11c8c18a33ce2fb6a4d493268d0b38d9fd81` |
| `ram_guard_kill_ordering_unit_test` | 1 | 3 s | `7 failed, 5 passed in 0.42s` | 12 | 5/7/0/0 | 7 | `a06618ea8196ca867c76ff850e182b0f5d09440a0f9440e5a3827f9ab646d3ae92` |
| `ram_guard_reservation_unit_test` | **0** | 6 s | `43 passed in 2.36s` | 43 | 43/0/0/0 | **0** | `e3b0c442…b7852b855` (empty set) |

`RESULT:` lines: `FAIL (pytest exit=1)` ×3, `PASS` for reservation.

### 4.2 BASE `c113e00cd`

| Pack | rc | wall | summary (verbatim) | collected | P/F/S/E | reds | red digest |
|---|---|---|---|---|---|---|---|
| `ram_guard_budget_unit_test` | 1 | 9.71 s | `1 failed, 11 passed in 2.13s` | 12 | 11/1/0/0 | 1 | `6f4ec446…c84ea7f` **= TIP** |
| `ram_guard_fix_cycle_unit_test` | 1 | 21.96 s | `10 failed, 163 passed in 11.84s` | 173 | 163/10/0/0 | 10 | `94462198…38d9fd81` **= TIP** |
| `ram_guard_kill_ordering_unit_test` | 1 | 12.33 s | `7 failed, 5 passed in 3.02s` | 12 | 5/7/0/0 | 7 | `a06618ea…646d3ae92` **= TIP** |
| `ram_guard_reservation_unit_test` | — | — | **PACK ABSENT AT BASE** (proved below) | — | — | — | — |

BASE wall times are ~3× the TIP wall times (host load at the time of the BASE leg, not a tree difference — see §10).

**Absence proof for the reservation pack at BASE** (never run, never pooled):
```
git cat-file -e c113e00cd…:test/packs/ram_guard_reservation_unit_test.sh          → rc=128
git cat-file -e c113e00cd…:tests/unit/services/test_ram_guard_reservation_ledger.py → rc=128
git cat-file -e c113e00cd…:tests/unit/services/test_ram_guard_reservation_leaks.py  → rc=128
ls /tmp/ensemble-src-wt-basemeasure/test/packs/ram_guard_reservation_unit_test.sh   → rc=1 (No such file)
# control at TIP:
git cat-file -e fc1a077fcf…:test/packs/ram_guard_reservation_unit_test.sh          → rc=0
```
Introduced by `831f746b6` (BASE..TIP = 7 commits).

### 4.3 The 18 pack reds (identical at both legs)

`ram_guard_budget_unit_test` — 1:
```
tests/unit/services/test_ram_guard_budget.py::TestDurablePublisher::test_a_volatile_path_is_refused
```
`ram_guard_fix_cycle_unit_test` — 10:
```
tests/unit/services/test_ram_guard_channel_4e.py::test_the_publisher_still_refuses_a_volatile_path
tests/unit/services/test_ram_guard_fix_cluster_g.py::test_the_fallback_refuses_a_volatile_path
tests/unit/services/test_ram_guard_fix_cycle_a.py::test_a_register_overwrite_returns_the_overwritten_grant
tests/unit/services/test_ram_guard_fix_cycle_a.py::test_the_lane_pop_returns_the_grant
tests/unit/services/test_ram_guard_fix_cycle_a.py::test_the_ledger_drains_to_zero_across_a_full_lifecycle
tests/unit/services/test_ram_guard_fix_cycle_c1.py::test_under_service_containment_the_kill_reaches_the_enforcer
tests/unit/services/test_ram_guard_fix_cycle_c1.py::test_under_tracked_containment_the_ladder_still_runs
tests/unit/services/test_ram_guard_fix_cycle_c2.py::test_a_symlink_into_tmp_is_refused
tests/unit/services/test_ram_guard_fix_cycle_c2.py::test_the_capability_line_renders_the_platform_not_a_host_path
tests/unit/services/test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation
```
`ram_guard_kill_ordering_unit_test` — 7:
```
tests/unit/services/test_ram_guard_kill_ordering.py::test_a_killed_execution_leaves_a_readable_event
tests/unit/services/test_ram_guard_kill_ordering.py::test_a_successful_append_does_not_bump_the_failure_counter
tests/unit/services/test_ram_guard_kill_ordering.py::test_the_durable_record_is_written_and_fsynced_before_the_kill
tests/unit/services/test_ram_guard_kill_ordering.py::test_the_kill_still_happens_when_the_write_fails[no-appender]
tests/unit/services/test_ram_guard_kill_ordering.py::test_the_kill_still_happens_when_the_write_fails[raises]
tests/unit/services/test_ram_guard_kill_ordering.py::test_the_kill_still_happens_when_the_write_fails[returns-false]
tests/unit/services/test_ram_guard_kill_ordering.py::test_the_record_is_metadata_only
```
Pack-union-18 digest (both legs): `ec073d98524189cfc49fb46f0169d8d4bfdd457760a57b6d6f3958f59932d02f`.

---

## 5. Tier-1 scoped leg — all three variants

| Leg | rc | collected | summary (verbatim) | reds | red digest |
|---|---|---|---|---|---|
| **BASE** D2-only (34 files) | 1 | **767** | `48 failed, 705 passed, 14 skipped, 1 warning in 78.12s (0:01:18)` | 48 | `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660` |
| **TIP** D2-only (34 files) | 1 | **796** | `48 failed, 734 passed, 14 skipped, 1 warning in 33.17s` | 48 | `27b95d20…def7660` **same** |
| **TIP** D1+D2 (36 files) | 1 | **839** | `48 failed, 777 passed, 14 skipped, 1 warning in 36.24s` | 48 | `27b95d20…def7660` **same** |

**Reproduction of the committed artifact's BASE leg.** The artifact recorded `48 failed, 705 passed, 14 skipped, 1 warning in 31.52s` over **767** nodes with digest `27b95d20…`. My BASE D2-only leg reproduces **node count, every count, and the digest exactly**; only wall time differs (78.12 s on the measured run, 34.72 s on an independent re-run of the identical command with the identical 48 reds — host load, not tree).

**Why the TIP D2-only leg was run.** Several reds in this scope are asyncio-loop sensitive (the DUAL-SHAPE class: whole-file-fail vs solo-pass = ordering / import pollution). Removing the D1 files changes collection order. TIP-D2-only vs TIP-D1+D2: `comm -23` ∅ and `comm -13` ∅ — **no id differs in either direction**. The ordering/pollution artifact did **not** materialise, so the byte-identity verdict is stated unconditionally.

**BASE D1+D2 union attempt — absence, not red.** exit **4** (pytest usage error), **0 tests ran**, error text verbatim:
```
ERROR: file or directory not found: tests/unit/services/test_ram_guard_reservation_leaks.py
no tests ran in 0.15s
```
This is an **ABSENCE/ERROR**, never a red, and never enters a digest.

> **Why the committed artifact recorded a different BASE error** (`ImportError: cannot import name 'INFLIGHT_TTL_S' from 'daemon.services.ram_guard.budget'`): its §1 states the BASE scratch was built as *"git archive c113e00cd | tar -x + git init inside; **only** the two A-status test files overlaid from `831f746b6`"*. The D1 test files were therefore **overlaid onto** the BASE tree, so they existed and failed at import. My BASE scratch is **pure** `git archive c113e00cd` — the D1 files do not exist there at all. Both records are correct; they describe different scratches. Reconciles fully.

---

## 6. Digests — exact commands

```
LC_ALL=C sort -u <failed_ids_file> > <name>.failed.sorted.txt
shasum -a 256 <name>.failed.sorted.txt
```

| Set | n | sha256 |
|---|---|---|
| TIP budget | 1 | `6f4ec4468fc19b683e62f276d3501b9d4b2914a5450ea3a4d45e58d09c84ea7f` |
| BASE budget | 1 | `6f4ec446…c84ea7f` (identical) |
| TIP fix_cycle | 10 | `94462198b188c4ad782c3d795ecf11c8c18a33ce2fb6a4d493268d0b38d9fd81` |
| BASE fix_cycle | 10 | `94462198…38d9fd81` (identical) |
| TIP kill_ordering | 7 | `a06618ea8196ca867c76ff850e182b0f5d09440a0f9440e5a3827f9ab646d3ae92` |
| BASE kill_ordering | 7 | `a06618ea…646d3ae92` (identical) |
| TIP reservation | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty set) |
| pack-union-18 (both legs) | 18 | `ec073d98524189cfc49fb46f0169d8d4bfdd457760a57b6d6f3958f59932d02f` |
| BASE tier-1 D2 (48) | 48 | `27b95d20d6ecb55e4f22286cbd1059d84cc446189005e7360b189b24daef7660` |
| TIP tier-1 D2-only (48) | 48 | `27b95d20…def7660` (identical) |
| TIP tier-1 D1+D2 (48) | 48 | `27b95d20…def7660` (identical) |
| artifact BASE-48 (`base.nodes-C.txt`) | 48 | `27b95d20…def7660` (identical) |

---

## 7. `comm` output — both directions, verbatim

```
$ LC_ALL=C comm -23 base.pack18.sorted tip.pack18.sorted      # BASE-only
        (empty)
$ LC_ALL=C comm -13 base.pack18.sorted tip.pack18.sorted      # TIP-only
        (empty)

$ LC_ALL=C comm -23 base.tier1_d2.sorted tip_d2.tier1_d2.sorted   # BASE-only
        (empty)
$ LC_ALL=C comm -13 base.tier1_d2.sorted tip_d2.tier1_d2.sorted   # TIP-only
        (empty)

$ LC_ALL=C comm -23 base.tier1_d2.sorted tip.tier1_D1D2.sorted    # BASE-only
        (empty)
$ LC_ALL=C comm -13 base.tier1_d2.sorted tip.tier1_D1D2.sorted    # TIP-only
        (empty)

$ LC_ALL=C comm -23 base.pack18.sorted artifact_section8_18_ids.txt  # BASE-only
        (empty)
$ LC_ALL=C comm -13 base.pack18.sorted artifact_section8_18_ids.txt  # artifact-only
        (empty)
```

---

## 8. Comparison against the committed artifact's §8 18

The committed artifact `.agents/tester/RESULTS/2026-12-10-ram-gate-reservation-verification.md` (`sha256 efd0ff24d94106dfe299adae3d18162464af8aa885e2237d3a9ba210654df93e`, byte-identical between `fc1a077fcf` and the worktree copy) records 18 pack reds in its §8 "Red-set adjudication" table, measured at `831f746b6`.

- The 18 ids extracted from that table are a **strict subset** of the artifact's own 48-node BASE red list (`base.nodes-C.txt`, `sha256 = 27b95d20…`): 18/18 inside, 0 outside.
- **TIP pack-18 at `fc1a077fcf` vs artifact §8 18: `comm -23` ∅, `comm -13` ∅ → byte-identical. Drift: none.**

**Node-count drift against the artifact — fully reconciled.** The tier-1 scope grew between the artifact's tip and `fc1a077fcf`, and the growth is **entirely in D1**; D2 is unchanged at 796:

| Rev | D2 collected | D1 collected | D2+D2+D1 total | Source |
|---|---|---|---|---|
| `ba095978e` (artifact §8 tip) | 796 | 26 | 822 | committed artifact §8 |
| `777f42d1e` | 796 | 41 | 837 | POK `ramgate-p3-01-recon-837-delta-attributed` |
| `fc1a077fcf` (this artifact) | 796 | **43** | **839** | measured here |

The artifact's own §1 corroborates the 26: *"TIP control, same shape: `26 passed in 1.16s`, rc=0"*. The red set was `48` and the digest `27b95d20…` at **every one** of these three revs.

---

## 9. Environmental vs content classification of the 48 reds

**48 reds: 0 branch-caused.** Every one of the 48 is red at BASE with the same node id. Classification (class unchanged between BASE and TIP for every id):

| Class | n | Mechanism |
|---|---|---|
| A | 16 | darwin has no memory enforcer ⇒ the exec surface refuses (`bash_ram_guard` ×10, `proc_ram_guard` ×5, `phase6` ×1) |
| B | 4 | darwin `/tmp` vs `/private/tmp` volatile-path refusal (budget, channel_4e, fix_cluster_g, fix_cycle_c2 symlink) |
| C | 1 | capability line hardcoded to `Linux`, host is `Darwin` (fix_cycle_c2) |
| D | 2 | git-diff-audit pins need a committed `HEAD` baseline the scratch does not have (metrics_family_adjudication, engine_diff_audit) |
| E | 9 | asyncio event-loop mismatch (`test_api` ×8, ram_guard_events ×1) |
| F | 3 | stale test mock vs a new production kwarg (`dispatch_intent`) (`test_api` ×3) |
| G | 7 | no linux containment ⇒ no breach ⇒ no kill ⇒ no durable record (kill_ordering ×7) |
| H | 4 | fleet budget 0 ⇒ reservation never taken (fix_cycle_a ×3, fix_cycle_d ×1) |
| I | 2 | linux-only containment modules (fix_cycle_c1 ×2) |

**Classification disagreement between the two leg workers, and how it was resolved:** the TIP-leg worker labelled the 3 class-F `dispatch_intent` reds **CONTENT** (stale mock vs new production kwarg); the BASE-leg worker labelled the same 3 ids **ENVIRONMENTAL** (class F). Same observation, different label. They are **pre-existing relative to the branch** — identical ids, identical assertion, red at BASE too — so they are not branch-caused and do not affect the verdict.

### 9.1 The red MECHANISM changed — this is a content finding, not a red-set finding

Every red is red at both legs, but for the budget-refusal class the **reason** moved at TIP. The change is established at **file level** by the token counts below (these need no id↔block pairing and are airtight); **the per-node count is NOT established** — see the last paragraph of this section.

| token | BASE | TIP |
|---|---|---|
| `no memory enforcer` | 65 | **0** |
| `containment-unavailable` | 9 | **0** |
| `budget-reservation-saturated` | **0** | 97 |
| `ram_budget_inflight_reclaimed` | 0 | 3 |

Cleanly paired example (same file, same function, both legs):
```
BASE  tests/unit/services/test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation
      assert reserved > 0                     →  E assert 0 > 0
      (the admission SUCCEEDED with a 0-byte ceiling)

TIP   tests/unit/services/test_ram_guard_fix_cycle_d.py::test_a_failed_kill_keeps_the_reservation
      assert outcome.admitted is True, outcome.reason
                                          →  E AssertionError: budget-reservation-saturated
                                             E assert False is True
      (the admission is REFUSED)
```
**Reading:** on darwin the v0.32.49 measured-reservation change moves the refusal *earlier in the pipeline*. At BASE the guard reached the containment stage and refused with `containment-unavailable` ("no memory enforcer for Darwin"); at TIP the fleet-budget guard refuses first with `budget-reservation-saturated`. The **node-id red set is unchanged** (the same tests still fail) but the **reason** moved from "no enforcer on this platform" to "no budget on this host". That is the expected darwin signature of the measured-reservation change, and it is the substantive difference between BASE and TIP that the red-set digest cannot express.

**Per-node mechanism-difference count is NOT established.** A per-node count was attempted three ways; pytest's `--tb=short` emits 33 failure blocks for 48 ids, so only 33 could be reliably paired, of which **18 differ** (9 "TIP refuses earlier", 9 "the test file itself was edited between the legs — the assertion was rewritten"). The BASE-leg worker's "26 of 48" could not be reproduced and is recorded as **unverified**; the file-level token counts above are the defensible statement.

---

## 10. Known oscillator

`tests/unit/services/test_ram_guard_kill_ordering.py::test_the_failure_counter_is_in_the_counter_set` — the known darwin oscillator.
**PASSED in every leg**: TIP in-file PASS, BASE in-file PASS (not among the 7 reds), and 3 solo repetitions at BASE (`1 passed / 1 passed / 1 passed`) plus 3 at TIP (`1 passed / 1 passed / 1 passed`). **Not an oscillator in this measurement**; no red-set membership risk.

---

## 11. What I could not verify

1. **Linux.** Every red here is classified ENVIRONMENTAL *by inference* from the darwin platform having no linux-style containment/PSS path. No Linux run was performed, so "these are green on Linux" is **not proven** here. The packs declare themselves hermetic (no daemon/DB/network), so their darwin redness is a platform gap in the guard, not a fixture problem.
2. **Per-node mechanism-difference count.** Only 33 of 48 failure blocks could be attributed (see §9.1). The "26 of 48" figure is unverified.
3. **The committed artifact's BASE D1+D2 `ImportError`** was not reproduced — explained and reconciled in §5 (that scratch overlaid the D1 files; mine did not). The artifact's own BASE §8 leg *was* reproduced exactly (767 nodes / 48 / 705 / 14 / `27b95d20…`).
4. **Wall time for the BASE D2 leg**: 78.12 s on the measured run, 34.72 s on an independent re-run with the identical 48 reds, against the artifact's recorded 31.52 s. Host load. The red set is unaffected; the artifact quotes both numbers.
5. **Whole-tree Tier-2 gate: NOT run.** Out of the commissioned scope (the committed artifact spent ≈2 h 32 min on it). Only the 3–4 ram-gate packs and the D1/D2 tier-1 scope were measured.
6. **`ensemble-vm` was not contacted** (no SSH). This is a darwin-host measurement only; it says nothing about the Linux host's red set.
7. **`test_ram_guard_fairness.py`** is inside D2 but is the target of **no** pack. It contributed **0** reds here, so it appears in the tier-1 leg only.
8. **Pack internal-guard mismatch not fixed** (no code changes): `ram_guard_fix_cycle_unit_test.sh`'s header says *"Internal watchdog (Layer 2): 120s"* while the script runs `timeout 180` and reports `RESULT: TIMEOUT (internal 180s cap exceeded)`. Pre-existing doc/script drift (the committed artifact's finding O6).
9. **`.pytest-scratch/` leftovers.** The BASE D2 leg ran after the three packs in the same scratch, so the packs' session dirs were present. The pack legs are a strict subset of the D2 red set, so no contamination reached the digest.

---

## 12. Corrections owed (not applied — no code changes in this job)

| # | Target | Correction |
|---|---|---|
| 1 | `.agents/tester/PACKS.md` row `ram_guard_reservation_unit_test` | Row says **41 nodes**; measured **43** at `fc1a077fcf` (41 was correct at `777f42d1e`). The 2026-12-11 Phase-3 fix pass re-annotated this row but landed on the 41 figure. |
| 2 | `test/packs/ram_guard_fix_cycle_unit_test.sh` | Header says internal watchdog 120 s; script runs `timeout 180`. Header → 180 s. |
| 3 | `.agents/tester/PACKS.md` rows `ram_guard_budget_unit_test` / `ram_guard_fix_cycle_unit_test` | Both still carry `fence_lines=0` — no in-script env fence. The explicit outer scrub was load-bearing here (ambient `POSTGRES_*` would reach them). Carriage is owed. |
| 4 | `.agents/tester/PACKS.md` row `ram_guard_kill_ordering_unit_test` | Its registered command still shows the literal `PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python`, which does not exist on this host and does not match the script's own `${PYTHON_BIN:-${REPO_ROOT}/.venv/bin/python}` default. |
| 5 | The committed artifact's §1 | Its BASE D1+D2 `ImportError` describes an **overlaid** BASE scratch. Worth a parenthetical so the next reader does not look for that ImportError at a pure `c113e00cd` tree (where the files do not exist at all). |

---

## 13. Evidence index

| Artifact | Path |
|---|---|
| TIP leg outputs, failed-id files, digests, tree digest | `/tmp/ens-measure/tip-leg/` |
| BASE leg outputs, failed-id files, digests, consolidated evidence | `/tmp/ens-measure/base-leg/` (`EVIDENCE.md`, 202 lines) |
| TIP D2-only leg outputs | `/tmp/ens-measure/tip-d2/` |
| Committed artifact @ `fc1a077fcf` | `/tmp/ens-measure/committed_artifact_tip.md` |
| Artifact §8 18 ids (extracted) | `/tmp/ens-measure/artifact_section8_18_ids.txt`, `artifact_section8_by_pack.txt` |
| Pack scripts @ TIP and @ BASE | `/tmp/ens-measure/pack_scripts_tip.txt`, `pack_scripts_base.txt` |
| Tier-1 scope lists (local-only, not committed) | `/tmp/ens-ramgate-gate-20261210/suite/d2_files.txt` (34), `d1_added.txt` (2) |
| Import-proof plugins | `/tmp/ens_import_proof_tip.py`, `/tmp/ens_import_proof_base.py` |

**Provenance of this artifact.** Every number above was re-derived by the tester from the raw id files and raw pytest output (not from worker report strings) — which is how the truncated digest and the mislabelled "union" were caught. The four `comm` comparisons in §7 were executed against the recorded `.failed.sorted.txt` files.

**Nothing was mutated**: no source file changed, no git command that writes was run in any repo or worktree, the local daemons (prod v0.31.68 / demo v0.30.10) were not stopped, restarted or signalled, and no process on any port was killed.
