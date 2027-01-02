# SONIC TESTER — RESULTS — the v0.33.20 census-liveness REVISION cut (verification leg)

- **Commission**: verify the MERGED release tree of the v0.33.20 cut (the disk-watchdog rule-3 in-flight census's OWNER leg re-aligned with the house's APPROVED rule 3).
- **Tester**: sonic tester (FRESH instance).
- **Surface commit**: `ed72aea4bcd51cfee631e48b882ca71348f6d0c8` (= `v0.33.20^{commit}` = the vehicle commit).
- **Revision range**: `4a85305d..ed72aea4` (7 commits). **Full release range**: `1e24a5f8..ed72aea4` (v0.33.17 → v0.33.20).
- **Content merge** (the merge that INTRODUCED the content): `227b3792d623456148a0a6adc0e688a6f3584168` (= `git rev-parse v0.33.20^{commit}^1`).
- **Pristine base used for red attribution**: `4a85305dfc5591cd417aa8cf934d4c9de39ff019` (the revision's base = the `v0.33.19` peel).
- **Verdict**: `TEST: PASS`.

## 0. THE SETUP (as mandated)

| item | value |
|---|---|
| worktree under test | `/tmp/wt-verify-v03320` (detached at `ed72aea4b`) |
| pristine-base worktree | `/tmp/wt-verify-v03320-base` (detached at `4a85305df`) |
| python | `/home/nea/ensemble-src/.venv/bin/python` (3.13.15) — the shared venv |
| PYTHONPATH pin | `PYTHONPATH=/tmp/wt-verify-v03320` — the shared venv's editable install points at the STALE tree `/home/nea/ensemble-src-wt-empress-lovely-care-merge`; the pin makes the tree under test win |
| import guard (measured) | `daemon -> /tmp/wt-verify-v03320/daemon/__init__.py`, `daemon.__version__ = 0.33.20`, `daemon.services.disk_watchdog.storage -> /tmp/wt-verify-v03320/daemon/services/disk_watchdog/storage.py` |
| POSTGRES_* scrub | per-VARIABLE: `env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT` (never the `env -u POSTGRES_*` GLOB idiom — bash does not glob env names; it is a SILENT NO-OP) |
| protected stage trees | NOT touched (`/home/nea/ensemble-src-wt-stage-v0.33.*` untouched) |
| main checkout | NOT used as the tree under test (`maint/reattach-20261222T064816Z` untouched) |
| fences honoured | no promote, no arm, no nonce, no env write, no daemon restart, no disk-watchdog trigger, no DB write, no deletion of anyone else's tree, no touch of `/home/nea/agents-ensemble/releases/` |

## 1. THE BLOAST RADIUS (derived from the FULL MERGED DIFF, not from a module report)

`git diff --stat 4a85305d..ed72aea4` (the revision range — 10 files):

```
 .agents/shared/planning/sonic-team/board-quick-ref-ids/HANDOFF.md      | 161 ++++++++++
 CHANGELOG.md                                       |  15 +
 daemon/__init__.py                                 |   2 +-
 daemon/services/disk_watchdog/storage.py           | 199 +++++++++---
 daemon/tools/upgrade_tools.py                      |   2 +-
 pyproject.toml                                     |   2 +-
 scripts/upgrade/lib.sh                             |   2 +-
 tests/unit/services/disk_watchdog/test_census_carriers.py | 357 +++++++++++++++++++++
 uv.lock                                            |   2 +-
```

- **The product change**: `daemon/services/disk_watchdog/storage.py` — the census's OWNER leg. The v0.33.18 shape derived the owner set from `daemon.services.work_status._STATUS_CANONICAL_MAP` (the canonical `"processing"` keys) and carried **NO freshness bound**. The v0.33.20 shape MIRRORS the house's approved leg (`scripts/maintenance/disk_inflight_detector.py`): ENGAGED owner set `{running, waiting_children, idle, paused}`, the house's 6 h idle grace, and the rule **a TERMINAL receipt counts IFF the owner is `paused` (house A1) OR the owner is ENGAGED and FRESH**.
- **The release vehicle**: the four version sites (`daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py`), the floor pair (`daemon/tools/upgrade_tools.py` + `scripts/upgrade/lib.sh`), the CHANGELOG entry, one docs handoff.
- **NOT in the revision**: `daemon/services/disk_watchdog/fences.py` (that rode in with the v0.33.18 content merge) — but it IS in the full release range, and the scoped pack covers the whole `tests/unit/services/disk_watchdog/` directory, so it is covered anyway.
- **Full release range extra** (`1e24a5f8..ed72aea4`): the board-quick-ref content (already released inside v0.33.18) + ONE migration.

## 2. THE PACKS RUN

| # | pack / command | tree | result |
|---|---|---|---|
| P1 | `pytest tests/unit/services/disk_watchdog/test_census_carriers.py -q -p no:cacheprovider` | head `ed72aea4b` | **60 passed**, 0 failed (3.90 s) — MATCHES the expected 60 |
| P2 | `pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider` | head `ed72aea4b` | **822 passed, 3 failed**, 2 warnings (90.20 s) — MATCHES the expected 822/3 |
| P2b | the SAME command | **base `4a85305df`** (pristine) | **809 passed, 3 failed** (92.63 s) |
| P3 | `pytest tests/test_api.py::test_health_check -q -p no:cacheprovider` | head `ed72aea4b` | **1 passed** (5.05 s) |
| P4 | `bash tests/test_pipeline_scripts_floor_stamp.sh` (the two-sided floor-pair pin) | head `ed72aea4b` | **PASS=48 FAIL=0**, exit 0 |
| P5 | `pytest tests/unit/tools/test_upgrade_tools.py -q -p no:cacheprovider` | head `ed72aea4b` | **279 passed, 1 failed** |
| P5b | the SAME command | base `4a85305df` | **279 passed, 1 failed** — IDENTICAL |
| P6 | the adjacent host-facts/sweep suites (6 files) | head `ed72aea4b` | **469 passed, 4 failed** |
| P6b | the SAME selection | base `4a85305df` | **469 passed, 4 failed** — IDENTICAL fail-set |
| P7 | `test/packs/sonic_census_owner_leg_mutation_sensitivity_unit_test.sh` (the pack this leg authored) | head `ed72aea4b` | **RESULT: PASS** — PASS=9 FAIL=0, exit 0 |

### 2.1 THE 3 REDS IN P2 — PRE-EXISTING, PROVEN (not taken on trust)

The SAME three node ids fail on the head AND on the pristine base, with the SAME assertion:

1. `tests/unit/services/disk_watchdog/test_measurement_age_chain.py::test_pin_c_the_operator_override_mint_carries_the_samples_stamp`
2. `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py::test_pin7a_the_operator_override_mint_carries_the_samples_reading`
3. `tests/unit/services/disk_watchdog/test_service_no_fake_zero.py::test_pin7b_the_work_due_mint_carries_the_samples_reading`

(failing assertion, identical on both trees: `assert svc.evaluator.live_token_count() >= 1` → `assert 0 >= 1`)

**The delta arithmetic is exact**: base 809 + **13** = head 822. The 13 are exactly the census file's new nodes (the census file is 47 nodes on the base, 60 on the head: +1 parity pin, +3 fresh-engaged, +2 non-engaged, +2 paused, +3 stale-engaged, +1 null-stamp, +1 count-instrument). **NET-NEW reds: 0.**

**Why the three reds are outside this cut's blast radius**: `Evaluator.live_token_count()` (`daemon/services/disk_watchdog/evaluator.py:235`) counts the evaluator's OWN `_live_tokens` registry — it does not read the census carriers. The census is a separate concept in that module (the `census_error` / "the one-lane census still binds" fence). The revision touched only the census's owner-leg SQL predicate in `storage.py`.

### 2.2 THE OTHER TWO RED FAMILIES — ALSO PROVEN PRE-EXISTING

- P5/P5b: `tests/unit/tools/test_upgrade_tools.py::TestArmPreflightDbPreflight::test_promote_shell_change_is_confined_to_the_two_sanctioned_hunks` — **identical on head and base** (1 failed / 279 passed on both). The revision did NOT touch `scripts/upgrade/promote.sh` (only `lib.sh`), so this is a pre-existing trunk property.
- P6/P6b: the adjacent host-facts/sweep selection — **the SAME 4 node ids** on head and base:
  `test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity`, `::test_m9b_default_roots_are_actually_used`, `::test_r6_fence4_c_find_failure_is_hit`, `test_disk_watchdog_fences_host_facts.py::test_resolved_host_never_reclaimable_from_facts`.

## 3. THE RELEASE INVARIANTS (all measured on the head tree)

| invariant | measured | verdict |
|---|---|---|
| `daemon/__init__.py:3` `__version__` | `0.33.20` | ✅ |
| `pyproject.toml:3` `version` | `0.33.20` | ✅ |
| `tests/test_api.py:231` (the health-check version gate) | `0.33.20` | ✅ |
| `uv.lock:482` (the `name = "ensemble"` block) | `0.33.20` | ✅ |
| `daemon/tools/upgrade_tools.py:5600` `PIPELINE_SCRIPTS_FLOOR_COMMIT` | `227b3792d623456148a0a6adc0e688a6f3584168` | ✅ |
| `scripts/upgrade/lib.sh:108` `PIPELINE_SCRIPTS_REV` | `227b3792d623456148a0a6adc0e688a6f3584168` | ✅ |
| the floor pair is EQUAL | floor == stamp == `227b3792d…` | ✅ |
| `git rev-parse v0.33.20^{commit}^1` | `227b3792d623456148a0a6adc0e688a6f3584168` | ✅ (the CHANGELOG's recipe is literally true) |
| ancestor check (`git merge-base --is-ancestor 227b3792d… ed72aea4`) | ancestor = **yes** | ✅ |
| `git rev-parse v0.33.20^{commit}` | `ed72aea4bcd51cfee631e48b882ca71348f6d0c8` | ✅ |
| the tag object | `a7f74f727b1943c0032ab312a40b4651302b6cf2`, type `tag` (annotated), peels to `ed72aea4b` | ✅ |
| migration count in `1e24a5f8..ed72aea4` | **1** — `daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql` | ✅ |
| the migration's own shape | two `ALTER TABLE board_items ADD COLUMN … TEXT` (nullable, no default, no constraint, no FK, no index) + a DOWN block that DROPs them (never on the apply path) | ✅ matches the CHANGELOG's disclosure |
| CHANGELOG heading sequence | parent1's `v0.33.x` heading sequence (18 headings) survives as an EXACT suffix; the head adds exactly ONE new heading (`## [v0.33.20]`) | ✅ |
| the floor-pair pin (P4) | `PASS=48 FAIL=0`, exit 0 | ✅ |

## 4. SENSITIVITY + POSITIVE CONTROL

### 4.1 POSITIVE CONTROL

The unmutated tree is GREEN: `tests/unit/services/disk_watchdog/test_census_carriers.py` → **60 passed** (measured on the head tree under test AND in the scratch copy used for the mutants). Every mutant below is attributable only because this leg is green.

### 4.2 NEGATIVE CONTROLS — three mutants, each MUST go RED

Every mutant was planted in a **SCRATCH COPY** outside the tree under test (the tree was never mutated); each mutant was reverted **byte-identically** (sha256 `40fb485eeda1d520f393207f89f3f192a1248a589f7035768ed3a5cdbd9aa11e` before and after) and the file was re-run **GREEN** (60 passed) after each revert.

| mutant | what it neutralises | RED nodes | reverting |
|---|---|---|---|
| **A — drop the age predicate** (`Instance.last_activity_at >= owner_cutoff` removed) | the house's 6 h idle grace (the "unbounded in time" half of the v0.33.18 defect) | **4 failed / 56 passed** — `test_census_stale_engaged_owner_never_counts[running]`, `[waiting_children]`, `[idle]`, **and `test_census_count_equals_the_handoff_count_instrument`** (the count inequality `assert 4 == 3`) | sha256 identical → **60 passed** |
| **B — widen the owner set with waiting/queued** | the house's KNOWN NON-ENGAGED exclusion (the v0.33.18 defect in full) | **4 failed / 56 passed** — `test_census_owner_constants_match_the_house_leg`, `test_census_non_engaged_owner_never_counts[waiting]`, `[queued]`, **and the count-instrument acceptance test** (`assert 5 == 3`) | sha256 identical → **60 passed** |
| **C — drop `paused` from the ENGAGED set** | the house's A1 branch ("a paused owner holds the claim whatever its stamp says") | **4 failed / 56 passed** — `test_census_owner_constants_match_the_house_leg`, `test_census_paused_owner_counts_whatever_the_stamp[fresh]`, `[stale]`, **and the count-instrument acceptance test** (`assert 1 == 3`) | sha256 identical → **60 passed** |

### 4.3 PRE-FIX RED — the BASE's `storage.py` under the HEAD's pins

The base's (v0.33.18-shape) `storage.py` was dropped into a scratch copy carrying the HEAD's test file: **10 failed / 50 passed** —

```
test_census_owner_constants_match_the_house_leg
test_census_non_engaged_owner_never_counts[waiting]
test_census_non_engaged_owner_never_counts[queued]
test_census_paused_owner_counts_whatever_the_stamp[fresh]
test_census_paused_owner_counts_whatever_the_stamp[stale]
test_census_stale_engaged_owner_never_counts[running]
test_census_stale_engaged_owner_never_counts[waiting_children]
test_census_stale_engaged_owner_never_counts[idle]
test_census_null_last_activity_owner_never_counts
test_census_count_equals_the_handoff_count_instrument
```

(the 3 `test_census_fresh_engaged_owner_counts` nodes pass on BOTH trees — correctly: a fresh engaged owner counts under the old shape too, so they are not discriminating). **The new pins really pin the fix; they are not vacuous.**

## 5. THE ACCEPTANCE TEST REALLY RE-DERIVES THE CENSUS COUNT (READ, NOT ASSUMED)

`tests/unit/services/disk_watchdog/test_census_carriers.py::test_census_count_equals_the_handoff_count_instrument` — read in full:

1. It seeds a MIXED population of TERMINAL job receipts, each with its own owner instance: `fresh-running`, `stale-running`, `paused-fresh`, `paused-stale`, `waiting`, `queued` (the stamps are RELATIVE to the real now — fresh = now − 1 min, stale = now − 7 h — so the census's own now-based cutoff and the test's cutoff agree; the clock is never frozen).
2. It calls the census itself: `storage.census_live_kind_rows(engine)` → the **carriers**.
3. It runs the census lane's **own count SQL** (`CENSUS_COUNT_INSTRUMENT_SQL`) over the **SAME seeded rows**, with the cutoff bound as a TYPED timestamp parameter (the test engine is SQLite, so NOT `now() - interval`).
4. It asserts **`len(carriers) == instrument_count`** — the census's COUNT equals the count the instrument returns — plus **`instrument_count > 0`** (the equality must not hold vacuously at zero).
5. It asserts the bound's COMPOSITION through the same instrument: `owner=fresh-running` IN, `owner=stale-running` OUT, `owner=paused-fresh` IN, `owner=paused-stale` IN, `owner=waiting` OUT, `owner=queued` OUT.

**The instrument's status lists and grace are written OUT INDEPENDENTLY of the production constants** (the file says so verbatim: *"an instrument that READ `storage`'s mirrored constants would agree with a broken census and would prove NOTHING"*), so the instrument is a real oracle.

**And the mutation proof confirms the oracle is load-bearing**: under ALL THREE mutants the acceptance node goes RED **on a COUNT inequality** (`assert 4 == 3`, `assert 5 == 3`, `assert 1 == 3`) — i.e. the acceptance test fails precisely because the census's count and the instrument's count DISAGREE. It is not a proxy.

**THE MIRROR IS SEMANTICALLY FAITHFUL TO THE HOUSE** (read at `scripts/maintenance/disk_inflight_detector.py`): `_owner_liveness` returns `OWNER_LIVE` for `paused` (A1 — "holds the claim by design") and for an engaged owner whose `age(last_activity_at) <= idle_grace_s` (A2/A3), `OWNER_DEAD` for a terminal / waiting / queued / stale-running owner, and `OWNER_UNKNOWN` for an engaged owner with no stamp (and for a stale idle/waiting_children). On the TERMINAL leg (`evaluate_liveness`, leg A) `OWNER_UNKNOWN` → **does NOT count** ("an unreadable owner does NOT resurrect the row"), so UNKNOWN and DEAD collapse to the same verdict — exactly the census's rule. The house's constants (`ENGAGED_INSTANCE_STATES`, `INSTANCE_STATUS_PAUSED`, `KNOWN_NON_ENGAGED_INSTANCE_STATES`, `DEFAULT_IDLE_GRACE_S`) are byte-equal to the daemon's mirrored `CENSUS_*` constants, and the parity pin loads the house script via `importlib` and compares them.

**THE RESIDUAL THE CHANGELOG DISCLOSES IS REAL AND CORRECT**: the parity pin pins the CONSTANTS, not the two code paths — the CLI's scope filter and its Python-side probe are not shared code with the daemon's SQL predicate.

## 6. THE PACK THIS LEG AUTHORED

`test/packs/sonic_census_owner_leg_mutation_sensitivity_unit_test.sh` (NEW, sonic) — LEG 1 positive control + import guard; LEG 2 the three-mutant counter-mutation matrix (each RED, each reverted byte-identically, each GREEN after the revert); LEG 3 the pre-fix red. It never mutates the tree under test (every mutant lives in a scratch copy with NO `.git`), carries the house fences (per-variable env scrub, `ENSEMBLE_SELF_ENV=dev`, both sweep guards pinned, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH="$WT"`, the import guard, the pytest scratch root OUTSIDE the tree, `-p no:cacheprovider`), and prints `RESULT: PASS|FAIL|TIMEOUT` (exit 0/1/124). Measured on `ed72aea4b`: **`RESULT: PASS` — PASS=9 FAIL=0**.

## 7. THE ARTIFACTS AND HOW THEY LAND

The tree under test is a DETACHED MEASUREMENT tree at a cut tag, and this tester's git use is read-only, so the three artefacts were authored in the tree and PRESERVED outside it (see §8). The registry row is appended **surgically (+3/-0)** at the END of `.agents/tester/PACKS.md` — the house precedent of `b095937e7` ("the registry row is appended SURGICALLY (+3/-0) so the concurrent lane's PACKS.md rewrite is not landed") — because the canonical checkout `/home/nea/ensemble-src` currently carries a concurrent lane's dirty `PACKS.md` rewrite (256 dirty files) that must NOT be landed by this leg.

## 8. THE TEARDOWN

Both worktrees were closed with a PLAIN `git worktree remove` (no `--force`, no `rm -rf`); paths and freed bytes are reported in the tester's report. The tree under test was verified CLEAN (`git status --porcelain` empty) before the removal.

## 9. THE VERDICT

**TEST: PASS.** The v0.33.20 revision cut is verified on the merged release tree: the scoped census pins are green (60/60), the whole disk-watchdog package is green except for THREE reds that are PROVEN pre-existing (identical node ids and assertion on the pristine base `4a85305df`), the release invariants all hold, and the three owner-leg seams are mutation-proven RED and byte-identically reverted.
