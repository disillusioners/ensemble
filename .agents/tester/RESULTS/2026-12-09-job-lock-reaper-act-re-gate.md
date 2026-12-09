# Re-Gate — seam `job-lock-reaper-act` (delta re-gate + PG parity)

**Date:** 2026-12-09 (UTC) · **Gate tier:** 2 (diff touches `daemon/api.py`) · **Tester:** Test Leader instance `71824392`
**Commissioned tip:** `bf532b3d08af675b023ec763a8537028ecde7445` (branch `feature/job-lock-reaper-act`), tree verified CLEAN at gate start
**Worktree:** `/home/nea/ensemble-src-wt-job-lock-reaper-act`
**Base (dual-side):** `e0f840878ad6dad4179b8d47ef5d0301a4bb88cc`

> ⚠️ **THE BRANCH MOVED UNDER THIS GATE.** While the gate was running, `giter` committed
> `3a0a68258` (10:14:37Z, "refactor: tidiness pass — doc anchors, dead imports, annotations, size
> rationale") and `371b94990` (10:49:54Z, "docs: fix stale api.py anchor (F17)") to the same
> branch. `3a0a68258` touches **five production files** including `daemon/services/job_lock_reclaim.py`
> (+43) and two of the gated pack's test files.
>
> **Coverage disclaimer:** §1–§7 were measured at `bf532b3d0` + `5cb7319c3`. The node-level detail in
> them is *not* automatically valid for `371b94990`. What **is** re-proven at `371b94990` is recorded in
> §8: the same 235 nodes (census byte-identical: 74/36/68/18/21/6/12) all pass, and the same 4 PG nodes
> pass on real PG 16.16 with the deferred triggers demonstrably firing. Deep hunk classification and the
> census (§9) remain pending.

---

## VERDICT: **PASS-WITH-DISCLOSURES**

- At the **commissioned tip** `bf532b3d0` + `5cb7319c3`: full evidence (§1–§7).
- At the **true current tip** `371b94990` (the branch moved under the gate): **re-proven** — registered pack **235/235** (§8a), PG parity **4/4** with the deferred triggers demonstrably firing (§8b), intervening commits classified **cosmetic-equivalent** with zero token / log-literal / signature / assertion changes (§8c).
- Census: **NET-NEW = 0**, non-vacuity proven, 16 pre-existing reds byte-identical on both sides (§9).

> The word "PASS" here does **not** cover the items in §7 and §10. In particular: behaviour 5 has no negative control on either dialect; behaviour 7 does **not** mean "never touches another queue" (production is unscoped and *does* reclaim a dead holder's lock in another queue); three F-clauses are true by code reading only; and the gated branch was **not frozen** — `giter` committed twice mid-gate and a third party ran job-lock tests inside the worktree.

---

## 1. PG parity — the lane never previously proven — **PASS 4/4, and PROVEN DISCRIMINATING**

`tests/postgres/test_joblock_holder_derived_reclaim_pg.py` · real **PostgreSQL 16.16** · disposable isolated cluster on port 55432 (`initdb -A trust -U ensemble`, `createdb ensemble_test`), system cluster on 5432 untouched.

| Node | Result |
|---|---|
| `test_leg2_dead_holder_reclaim_commits_under_prod_triggers_pg` | PASSED |
| `test_leg1_terminal_job_reclaim_pg` | PASSED |
| `test_alive_holder_is_never_reclaimed_pg` | PASSED |
| `test_rearm_after_leg2_reclaim_is_rejected_by_the_active_lock_guard_pg` | PASSED |

4 collected / 4 passed / 0 failed / 0 skipped · 6.77 s · teardown proven (`dropdb` rc=0, `pg_ctl stop` rc=0, PGDATA removed, `pg_isready` rc=2 "no response", no listener on 55432, 5432 still listening).

**Anti-vacuity (the reason this PASS is worth anything):** a green reclaim only proves the criterion if the §10 STATUS-FREE FRESHNESS GUARD was **engaged and satisfied**, not bypassed.

| Check | Finding |
|---|---|
| Holder stamp | **Explicitly backdated** — `_STALE_HOLDER_STAMP = "2026-12-07T00:00:00+00:00"` (`:209`), assigned `updated_at=` at `:224`. **Not** the ORM default (NOW). ~2 days old, far outside the bound. |
| Evaluator | `JobLockReclaimEvaluator(trigger_engine, reclaim_enabled=True)` (`:469`, also `:502/:562/:624`). No `sweep_interval_seconds` ⇒ default 90 ⇒ bound `max(120, 90) = 120`. |
| Guard on the executed path | Gate `if self._reclaim_enabled:` at `job_lock_reclaim.py:1168` is **OPEN** (armed); comparison `if age_seconds < self._freshness_bound_seconds:` at `:1429` is reached; stale stamp ⇒ age ≫ 120 ⇒ `None` ⇒ proceeds. |
| Would a refusal have gone RED? | **YES** — `assert report.reclaimed == 1` (`:474`) would fail (plus `set_b == [lock_id]` `:472` and `lock_id not in _lock_ids(trigger_engine)` `:476`). **The PASS is discriminating.** |
| Direct PG guard assertion | **None** — no node asserts `REFUSAL_HOLDER_ROW_FRESH` on PG. Guard *decisions* are unit-suite territory (and are covered there). Honest limit, not a defect: PG proves the commit under prod-shape triggers; the unit suite proves the guard's logic. |

**Sanctioned deviation from the commission's wording:** the instruction "export the dev DSN yourself" was NOT followed, correctly. `tests/postgres/conftest.py` `FORBIDDEN_DB_NAMES` refuses `ensemble_dev`/`ensemble_prod`, and its session-scoped engine fixture runs `drop_all → create_all → drop_all` **on its target**. Following the instruction literally would have destroyed the dev database. Isolated cluster used instead.

---

## 2. Behaviour evidence — 7 behaviours, each with its negative case

Source: `tests/unit/job_queue/test_joblock_holder_derived_reclaim.py` **18/18 PASS** (28.82 s), `..._refusals.py` **21/21 PASS** (30.20 s), `..._reaper_gate_behaviours.py` **6/6 PASS** (8.92 s), `..._residual_revived_before_enumeration.py` **12/12 PASS** (18.08 s). Total **57/57**, 0 failed, 0 skipped.

| # | Behaviour | Verdict | Load-bearing evidence |
|---|---|---|---|
| 1 | ALIVE holder NOT reaped — both legs | **PROVEN** | LEG1 `:465-473`: `set_a==[]`, `set_b==[]`, token `holder_has_live_work`, `reclaimed==0`, **row survives**; LEG2 `:500-503` same; mission-live `:536-538` token `holder_mission_live` |
| 2 | LEG 1 terminal JobItem ⇒ reclaimed | **PROVEN** | `:553-566`: `set_a==1`, `leg=="terminal_job"`, `reclaimed==1`, `slots_verified==1`, row GONE |
| 2-neg | report-only negative arm (both sets) | **PROVEN** | SET B `:707-713` (`mode==report_only`, enumerated, `reclaimed==0`, row survives); SET A `gate_behaviours.py:117` |
| 3 | LEG 2 dead holder + JobItem `active` ⇒ reclaimed | **PROVEN** | `:597-601`; crux `:600` `assert _admission_state(...) == ACTIVE` — JobItem **left active** (DELETE-only on `job_locks`); death from a **real** `evaluate_mission_live` walk (`$evaluate_mission_live is mission_live_guard.evaluate_mission_live` → True; never monkeypatched in this file) |
| 4 | Idempotent — second pass frees nothing | **PROVEN** | `gate_behaviours.py:202-207` re-drives real `reclaim_locks(targets)`: `reclaimed==0` **and** `slots_verified==0`; line-trace: `lock_repository.py:482` (`rowcount==0`) HIT, `:485` `continue` HIT, `:486` append MISS, `:507` slots_verified MISS |
| 5 | Slot release visible to REAL admission check | **PROVEN** | real `start_job_atomic_with_lock` (`repository.py:3746`, unstubbed): `:663 acquired is False` → `:689 acquired_after is True`, `:692 admission_state==ACTIVE` |
| 6 | report-only frees nothing, logs SET A + SET B | **PROVEN** | SET A log `:215` (`mode=report_only`, `set_a=1`, `leg=terminal_job`, `lock_id`, `holder`, `reclaimed=0`); SET B log `:716` + `:503` (`holder_status=running`); tri-layer default `False` (config Field / evaluator kwarg / manager kwarg) `gate_behaviours.py:268` |
| 7 | Never frees an ALIVE holder's lock, any queue | **PROVEN** | scoped `:784-789` (`population==1`, q2 survives); unscoped `:822-826` (`population==2`, q2 survives) |

### Behaviour 7 — a correction to the commission's own wording

The commission stated behaviour 7 as *"touches NO lock in another queue's population (scoped + unscoped)"*. That is **not** what the code does, and the difference was measured rather than assumed:

```
SCOPED   (queue_id='q1'): q1 dead -> FREED ; q2 dead -> KEPT
UNSCOPED (queue_id=None, PRODUCTION): q1 dead -> FREED ; q2 dead -> FREED
```

Production ships **unscoped** (`job_lock_manager.py:112-116` constructs the evaluator with no `queue_id`). Both suite nodes protect q2 with an **ALIVE** holder — i.e. they prove the *liveness* criterion, not *queue isolation*. The correct contract, consistent with the design and with prior gate disclosure D4, is **"never free an ALIVE holder's lock in ANY queue"** — which IS proven. **"Never touches another queue" is FALSE in the shipped mode** and is reported as such, not smoothed over.

Also corrected: the pointer `daemon/manager.py:102-105` (in the commission and in the prior gate) is an **import block**, not the wiring. Live wiring is `daemon/api.py:1346` + `daemon/services/job_lock_manager.py:112`.

---

## 3. The always-on terminality sweep — byte-identical and ungated

| Check | Evidence |
|---|---|
| 8 `TestClearStaleJobLocks` nodes | **8 selected / 28 deselected / 8 PASSED** (0.58 s) |
| Test file untouched by the lane | `git diff e0f840878..HEAD -- tests/job_queue/test_lock_repository.py` → **EMPTY** |
| Production method byte-identical | `clear_stale_job_locks`: len 1557, sha256 `4ec9a53ea6c2cd77…` **base == HEAD**; `_ACTIVE_JOB_IDS_SUBQUERY`: len 168, sha256 `d980f11ba80204ef…` **base == HEAD**; `JobLockManager.cleanup_terminal_job_locks`: len 5060, sha256 `66d5c68c22d74845…` **base == HEAD** |
| Only 2 deletions in that file | exactly `-from typing import List` and `-from .models import JobLock, active_admission_states_sql` (both widened imports) |
| Ungated | `daemon/api.py:2281-2285` constructs `JobLockSweepService(...)` and calls `.start()` with **no `if`**, no flag gate; the terminality lane runs first and unconditionally inside every tick (`job_lock_sweep.py:305-306`) |

Stronger than the prior gate's evidence: **sha256 equality of the method bodies**, not merely an empty diff.

---

## 4. Registered pack — PASS 235/235, registration re-verified

`test/packs/claim_guard_locks_unit_test.sh` → **235 collected / 235 passed / 0 failed / 0 skipped / 0 deselected**, 107.50 s pytest / 115 s wall.

| File | Nodes |
|---|---|
| `tests/message_queue_redesign/test_task_repository.py` | 74 |
| `tests/job_queue/test_lock_repository.py` | 36 |
| `tests/job_queue/test_seam_invariants.py` | 68 |
| `tests/unit/job_queue/test_joblock_holder_derived_reclaim.py` | 18 |
| `tests/unit/job_queue/test_joblock_holder_derived_reclaim_refusals.py` | 21 |
| `tests/unit/job_queue/test_joblock_reaper_gate_behaviours.py` | 6 |
| `tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py` | **12** |
| **SUM (measured)** | **235** |

- **Registration is an EXPLICIT 7-path list** (`:95-101`), **NOT a dir-glob.** A glob would silently pick up unregistered files; it does not. Executed-node count (235) == census of exactly those 7 paths (235) ⇒ no unregistered contribution.
- **ZERO skips**, and the rc-0 trap is structurally inapplicable here: this pack invokes `.venv/bin/pytest` **directly** (`:94`), never `scripts/run_tests_scrubbed.sh`, and all `POSTGRES_*` / `PG_TEST_*` / `PG*` names were probed **unset**.
- **The +2 drift is ATTRIBUTED, not merely noted:** commit `485952229` added `test_freshness_guard_bound_is_derived_from_the_sweep_interval` and `test_freshness_guard_keeps_the_120s_floor_with_a_fast_interval` (per-commit `def test_` count 10 → 12 at that commit) and the count was never propagated to either surface (pack header `:82` and `PACKS.md:4557`).

---

## 5. F-pins and coupling

| Item | Verdict | Evidence |
|---|---|---|
| F1 cadence: report-only every N (N=3) | PROVEN | `gate_behaviours.py:291` — 7 ticks ⇒ `len(calls)==3` (ticks 1,4,7), real `original()` executed |
| F1 cadence: armed every tick | PROVEN | `:334` — 4 ticks ⇒ `len(calls)==4` |
| F1 third clause: manager without `reclaim_enabled` reads ARMED | **OPEN RISK — code-true, unpinned** | `job_lock_sweep.py:350` `getattr(self._job_lock_manager, "reclaim_enabled", True)`; no node passes such a manager |
| F2 `REFUSAL_BACKING_TASK_UNREADABLE` | PROVEN | `refusals.py:427` / assert `:801`; token `"backing_task_unreadable"` (`job_lock_reclaim.py:413`); exact per-element equality on a `list[str]`, plus lock attribution |
| F3 `REFUSAL_JOB_OWNER_MISSING` | PROVEN | `refusals.py:834` / assert `:870`; token `"job_owner_missing"` (`:404`); plus distinctness assert vs `..._MISMATCH` |
| F4(a) negative age ⇒ FRESH ⇒ refuse | **OPEN RISK — code-true, unpinned** | `:1429` `age_seconds < bound` refuses any negative age; no node seeds a future stamp |
| F4(b) unparseable ⇒ `holder_row_timestamp_unreadable` | PROVEN (unparseable) / **NULL arm now DEAD CODE at the current tip** | `residual.py:940` / assert `:968`; token `:359-360`. Unparseable arm proven. The NULL arm is schema-unreachable anyway (`instances.updated_at` NOT NULL) **and** commit `3a0a68258` removed the explicit `if snapshot is None:` early-return from `_holder_row_freshness_refusal`. Verified as **dead-code deletion, not a criterion change**: `_evaluate_holder` returns `VERDICT_INDETERMINATE` whenever `snapshot is None` (`:853`), and every `VERDICT_PROVEN_DEAD` construction passes `snapshot=snapshot`; the guard runs only after the ALIVE/INDETERMINATE early-returns and only on a PROVEN_DEAD liveness ⇒ it can never receive `None`. (At `bf532b3d0` the branch existed at `:1416`; at `371b94990` it does not. Behaviour equivalent, structure narrower.) |
| F4(c) ARMED-ONLY (inert while report-only) | PROVEN | `residual.py:754`; gating `:1168` |
| F4(d) TIMESTAMP-ONLY — never reads `Instance.status` | **PROVEN by code reading** | the guard body (`:1381-1441`) reads only `snapshot.updated_at`; every `.status` hit on the path is (i) snapshot population `:751` or (ii) candidate reporting `:1194-1197`/`:1314-1317`, both outside the guard |
| Coupling: interval 300 ⇒ bound 300 | PROVEN | `residual.py:987` `assert evaluator.freshness_bound_seconds == 300` |
| Coupling: interval 30 ⇒ floor 120 | PROVEN | `residual.py:1065` `assert ... == 120` |
| Derived expression | CONFIRMED | `job_lock_reclaim.py:652-655` `max(HOLDER_ROW_FRESHNESS_GUARD_SECONDS, self._sweep_interval_seconds)`; constant `= 120` at `:326` |
| Floor cannot be lowered by any knob | CONFIRMED | constant is module-level, not a config field or constructor param; `job_lock_sweep_interval_seconds` has `ge=1` ⇒ interval 1 ⇒ `max(120,1)=120`. Not pinned by a node (code-true) |

---

## 6. Task 3 — the strengthened pin (the gate's only write-authorised change)

Commit **`5cb7319c3`** — `test(job-locks): make the no-disable-surface pin behavioural, not name-based`. Node count **unchanged (12)**, so the pack total stays **235**; post-edit run 12/12 PASS.

- The pre-existing `inspect.signature` name-scan is kept **byte-identical**; four behavioural blocks were added inside the same node.
- **Interval sweep** `{1,30,90,119,120,121,300,3600}` + the `None` default: every bound `>= HOLDER_ROW_FRESHNESS_GUARD_SECONDS`; `min == floor`; the floor arm is asserted **against the imported constant**, not a hardcoded 120 (hardcoding would have re-created the same defect class).
- **Behavioural bite:** interval 30 + a holder aged ~60 s (older than the interval, younger than the floor) ⇒ `REFUSAL_HOLDER_ROW_FRESH`, `reclaimed==0`, lock survives. A narrowed guard would have **reclaimed** it.
- **Counter-mutation, ARM 1 (logical):** the old name-scan reports `old_admits=True` for a signature containing `allow_stale_holders` (name contains neither "fresh" nor "guard") — the pin's NAME claimed more than its MECHANISM delivered.
- **Counter-mutation, ARM 2 (real mutation in a throwaway detached worktree, reverted):** a genuine narrowing parameter `allow_stale_holders: bool = True` (bound → 0, early `return None`) made the **new** pin go RED — `AssertionError: §10: a DEFAULT-CONSTRUCTED armed evaluator must apply the freshness guard; got tokens=[]` — while the **old** scan called that same signature **CLEAN**. Restore claimed `PRE_SHA256 == POST_SHA256 = c8d47df4…`.

**Disclosure:** ARM 2 was confirmed RED only on the first assertion block; the worker reasoned (correctly) that the bound→0 mutation would also fail the sweep and the behavioural-refusal block, but did not execute those. The pin demonstrably bites; the additional arms were not separately observed.

---

## 7. Open risks and gaps (NOT passes)

1. **Behaviour 5 negative control ABSENT — both dialects.** No node probes the admission check against a lock the reclaim **KEPT**. Only a *pre*-reclaim occupancy probe exists (`:663`). The commission asserted the PG file had a post-reclaim still-held control; it does **not** — its two `try_acquire_slot` calls both target the slot that gets freed. Severity is narrow (the reclaim is DELETE-only and scoped to `(lock_id, job_id)`), but the invariant is unpinned.
2. **F1 third clause** — manager lacking `reclaim_enabled` ⇒ ARMED. Code-true (`job_lock_sweep.py:350`), no node.
3. **F4(a) negative age** ⇒ refuse. Code-true (`:1429`), no node seeds a future stamp.
4. **Coupling interval=1 ⇒ bound 120** — not pinned (code-true, `ge=1`).
5. **F4(d) is not test-pinned** — the status-free property rests on code structure + docstring; no grep-based or structural assertion guards against a future `.status` read entering the decision.
6. **B3 "real walk" was proven statically** (exhaustive grep + function identity), not by runtime instrumentation. A module-level import-time patch elsewhere would evade that evidence.
7. **SET B summary-line fields** (`set_b=`, `reclaimed=0`) are not asserted on the *sweep summary* log line; SET B coverage is per-row (`holder_status=running`) plus evaluator-level `reclaimed==0`.
8. **Doc drift found, not fixed by this gate:** `test_joblock_holder_derived_reclaim.py` docstring still says "this file grew to 37 nodes" — the measured split is 18 here + 21 sibling = **39**; two nodes were added after the split and the docstring never moved.
9. **`RESULT: FAIL` is UNREACHABLE in `claim_guard_locks_unit_test.sh`** — `set -euo pipefail` (`:85`) + an unguarded `EXIT_CODE=$?` (`:104`) means a red run exits at the pytest line and prints **no RESULT line at all**. Verified by pure-shell negative control (no test re-run). Latent today (green), but a future red would print nothing a gate can parse. Same defect class as POK `pack-result-line-unreachable-concurrency`; generalised to `pack-script-01-rc-capture-red`.
10. **Dual-layer timeout is degenerate in this pack** — the outer wrapper is `timeout 300` and the pack's own internal timer is also 300. If the pack ever approaches the cap, the outer guard kills it *before* it prints `RESULT: TIMEOUT`, making outer rc 124 indistinguishable from internal rc 124. This defeats the purpose of having two layers.
11. **`--override-ini="addopts="` clears the repo's default marker filter** in this pack, so any future `integration`/`postgres`/`slow`-marked test added to these 7 files would execute silently. Currently none.
12. **Latent fail-open shape from the refactor (current tip only).** `_holder_row_freshness_refusal` no longer has its `if snapshot is None:` branch, but its annotation still reads `snapshot: HolderSnapshot | None`. A *future* direct caller passing `None` now gets `AttributeError` on `snapshot.updated_at` rather than the named `REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE` refusal. Zero current callers ⇒ no live defect, but it is a fail-open trap waiting for a new caller.
13. **Recurring PROSE/COUNT DRIFT in this lane — three independent instances, which is a pattern, not three accidents:**
    - `PACKS.md:4557` said `PACK TOTAL 233` / residual `10` (actual 235 / 12). *Fixed by this gate.*
    - `test_joblock_holder_derived_reclaim.py` docstring still says "this file grew to 37 nodes" (actual split: 18 + 21 = **39**; two nodes added after the split).
    - The **new** FILE-SIZE block added by `3a0a68258` already carries stale spans at the commit that shipped it: claims vocabulary `273-461`, dataclasses `462-598`, evaluator `599-1655`; actual are `295-481`, `482-619`, `623-1670` (file is 1670 lines). The block self-disclaims ("Spans were measured at tip bf532b3d0; they drift") — which is honest, but it means the block was born wrong.
    Common root: a number asserted in prose with no mechanism that recomputes or verifies it. The `PACKS.md` census and the pack's `RESULT` line are both mechanically checkable; these three were not.
14. **Commit message imprecision:** `371b94990` says "config docstring" but the change is a `#` comment block above the field (`cat -A` shows every line begins `# `); the field's `description=` is untouched. Cosmetic, but it is the kind of label drift that makes later archaeology unreliable.

---

## 8. Re-gate at the TRUE tip `371b94990`

### Leg (a) — registered pack re-run — **PASS 235/235**
`claim_guard_locks_unit_test` at `371b949905e7a90afbeb305049240da7c204b482` (sha verified by the worker), `git status` before/after identical.

```
235 passed, 322 warnings in 131.93s (0:02:11)
RESULT: PASS
```
collected 235 / passed 235 / failed 0 / skipped 0 / deselected 0 · wrapper wall 140.44 s.

Not an rc-0 artifact: the worker counted progress characters — `{'.': 235}`, **zero `s`, zero `F`, zero `E`** — and the AST `def test_` census per file reconciles exactly: `74/36/68/18/21/6/12 = 235`, identical to the earlier tip ⇒ **`3a0a68258` did not move the node population** (the `−23` in its diffstat is line count, not nodes). Runtime +23 s vs the idle baseline is host contention (a full-suite `pytest tests/ -n 4` running in the main checkout, pid 582054), matching the documented 143.35 s contended figure — not a regression signal.

### Leg (b) — PG parity re-run — **PASS 4/4**
Real **PostgreSQL 16.16**, isolated throwaway cluster `127.0.0.1:55432`, `ensemble_dev`/`ensemble_prod` never named to the fence.

| Node | Verdict |
|---|---|
| `test_leg2_dead_holder_reclaim_commits_under_prod_triggers_pg` | PASSED (3.188 s) |
| `test_leg1_terminal_job_reclaim_pg` | PASSED (1.140 s) |
| `test_alive_holder_is_never_reclaimed_pg` | PASSED (1.098 s) |
| `test_rearm_after_leg2_reclaim_is_rejected_by_the_active_lock_guard_pg` | PASSED (1.446 s) |

4 collected / 4 passed / 0 failed / 0 skipped · 7.27 s · per-node verdicts taken from **JUnit XML** (`<testsuite errors="0" failures="0" skipped="0" tests="4">`, no `<failure>`/`<error>`/`<skipped>` children) because this repo's `pytest -v` suppresses per-node PASSED lines — a grep for them returns nothing and would read misleadingly as "zero tests ran".

Teardown proven: `dropdb` rc=0, `pg_ctl stop` rc=0, PGDATA gone (`ls -d` rc=2), `pg_isready` rc=2, no listener on 55432, **5432 still listening and accepting connections**, no postgres process with `etimes < 3600` ⇒ the system cluster was never restarted.

**Anti-vacuity — stronger than the first run.** Preconditions intact after the refactor: `_STALE_HOLDER_STAMP = "2026-12-07T00:00:00+00:00"` (`:209`, applied `:224`), `reclaim_enabled=True` ×4 (`:469/:502/:562/:624`), default interval 90 ⇒ bound 120, gate `:1168` open, stamp ~2.4 days ≫ 120 s ⇒ guard satisfied, not bypassed; a wrongful refusal would red `assert report.reclaimed == 1`. **Additionally, node 4 asserts `pytest.raises(DBAPIError)` on a re-arm write — an assertion that CANNOT pass unless both `DEFERRABLE INITIALLY DEFERRED` triggers are genuinely installed and firing ⇒ 4/4 is positive proof the PROD-shape deferred triggers were live, not merely proof that no exception surfaced.**

### Leg (c) — deep classification of the two intervening commits — **COSMETIC-EQUIVALENT**

| Item | Result |
|---|---|
| Refusal tokens | **ZERO changed.** All 33 `NAME: str = "value"` constants parsed at `5cb7319c3` vs `371b94990`: removed `[]`, added `[]`, changed `{}`. `__all__` 48 → 48, unchanged. **F2/F3 evidence stands.** |
| Log literals | **ZERO changed.** `git diff … \| grep -E "^[-+].*(logger\|mode=\|set_a=\|leg=\|reclaimed=)"` → **empty**. All four B6 literals resolve identically (`:1588`, `:396-398`, `:410`, `:1605`). |
| `__init__` signature | **UNCHANGED at both revs**, confirmed at runtime: `['self','engine','reclaim_enabled','project_id','queue_id','instance_repository','sweep_interval_seconds']`. **The Task-3 `inspect.signature` pin is unaffected.** |
| `HOLDER_ROW_FRESHNESS_GUARD_SECONDS` | **120** (`:350`) |
| Derived bound | **unchanged form** (`:676-679`) |
| Guard comparison | **unchanged, timestamp-only** (`:1432` `snapshot.updated_at`, `:1443-1444` `age_seconds < bound`); no `Instance.status` in the guard body |
| Test assertions | **NO coverage regression.** `test_joblock_holder_derived_reclaim.py`: 18 `def test` / **98 asserts** at BOTH revs. `..._residual_revived_before_enumeration.py`: 12 `def test` / **96 asserts** at BOTH. The 21 deletions in test1 are **imports only** (20 `job_lock_reclaim` names + `MissionLiveVerdict`), proved unused in the body with the import block elided. |
| Strengthened pin intact | `test_freshness_guard_is_default_on_and_has_no_disable_surface` still at `:806` with the full behavioural sweep, the `None`-floor pin, the `max(120,1)` pin and the 60 s/30 s behavioural bite |

**The three non-literal hunks are provably behaviour-neutral:**
1. `int(x)` → `max(1, int(x))` (twice: manager + evaluator). Bound table verified identical for **every** input: `−30/0/0.5/90 → 120`; `300 → 300`. Only delta is the read-only property `sweep_interval_seconds` for `int(x) < 1` (0→1), and repo-wide `grep` finds **zero consumers**; `<1` is unreachable in production (`config.py:2810 Field(default=90, ge=1)`).
2. `except ValueError` → `except Exception` — both return `None` ⇒ `REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE` ⇒ KEEP. Widening converts a would-be lane-abort into a named refusal: strictly safer, fail-closed.
3. Removed `if snapshot is None:` early-return — **unreachable by construction**: single call site `:1405`, reached only on `PROVEN_DEAD`, which is constructed at exactly one place (`:957-967`) always carrying `snapshot=snapshot`; a `None` read returns `INDETERMINATE` at `:854-861` first. Tests never reach it (`_force_proven_dead()` is patched **after** `evaluate()` and before `reclaim()`; verified ordering in all 3).

`allow_stale_holders` — **absent from all production and test code** at the current tip (rc=1 in both job-lock files). The only hit repo-wide is this RESULTS file itself, documenting the reverted counter-mutation.

⚠️ **Latent trap left behind by the refactor (report, not fix):** the annotation still reads `snapshot: HolderSnapshot | None`, but with the `None` branch gone a *future* direct caller passing `None` gets `AttributeError` on `snapshot.updated_at` instead of the named `REFUSAL_HOLDER_ROW_TIMESTAMP_UNREADABLE` refusal. **Zero current callers**, so no live defect — but it is a fail-open shape waiting for a new caller.

**Status: legs (a), (b), (c) ALL DONE ⇒ the current tip `371b94990` is fully re-proven.** Only the census (§9) remains.

---

## 9. Census — scoped dual-side FAILED-set diff

**Population:** `tests/job_queue/` + `tests/unit/job_queue/` (the scoped job-lock population, **not** the whole tree). Re-scoped after two worker wedges on the original dual-worktree/two-venv architecture.

### Legs

| Leg | Summary (verbatim) | Collected / passed / failed / skipped / desel | rc | Reds | Red-set sha256 |
|---|---|---|---|---|---|
| HEAD `371b94990` | `16 failed, 2548 passed, 38 skipped, 3 deselected … in 1056.49s (0:17:36)` | 2605 / 2548 / 16 / 38 / 3 | 1 | **16** | `93c1e3c3bd8a9ebd…` |
| BASE `e0f840878` | `16 failed, 2491 passed, 38 skipped, 3 deselected … in 837.28s (0:13:57)` | 2548 / 2491 / 16 / 38 / 3 | 1 | **16** | `93c1e3c3bd8a9ebd…` |

**NON-VACUITY: PASS** — both red-set hashes are `93c1e3c3…`, **not** the empty digest `e3b0c442…`. Neither leg was vacuous. Arithmetic closes on both: HEAD 16+2548+38 = 2602 (+3 desel = 2605) ✓; BASE 16+2491+38 = 2545 (+3 = 2548) ✓.

### Set diff — **NET-NEW = 0**

| Direction | Count | sha256 |
|---|---|---|
| head-only (`comm -13`) | **0** | `e3b0c442…` (empty) |
| base-only (`comm -23`) | **0** | `e3b0c442…` (empty) |

The two red sets are **byte-identical** (`cmp` rc=0, `diff` rc=0) — and identical at **message granularity** too (`sha256 d9d2bddd2b1ae6d6…` on both full `FAILED` lines). So "byte-identical on base and HEAD" holds at id *and* message level.

The 3× ladder was correctly **not run**: head-only = 0 means there are no candidates.

**Method guards honoured:** `grep '^FAILED'` only (the ERROR set reported separately — 4 `^ERROR ` lines per leg, byte-identical, all *captured application log lines* from `job_feedback_observer`; **zero** pytest `ERRORS` summary sections, zero collection errors, nothing added to the red set); bare node id on both legs; ` - <message>` suffix stripped; `LC_ALL=C` on both `sort` and `comm`.

### The 16 pre-existing reds (none in the pack's file list)

All 16 are in `tests/job_queue/`, **zero** in `tests/unit/job_queue/`: `test_event_driven_completion` ×3, `test_jober_watch_integration` ×3, `test_in_progress_guard` ×2, `test_terminal_write_census` ×2, `test_watcher_repository_concurrent` ×2, and one each from `test_instance_lifecycle_events`, `test_job_answer_tool`, `test_job_feedback_observer`, `test_n8_hot_path_pin`. **None** is among the pack's 7 registered files.

### The "17 pre-existing failures" claim — **SUBSTANCE CONFIRMED, NUMBER REFUTED**

- **"byte-identical on base and HEAD"** = **CONFIRMED** (id-level and message-level).
- **"17"** = **REFUTED. Measured: 16.** Off by one.
- The commission's *"base red set was ∅"* is correct in the sense that matters — **base-only = ∅** (nothing exists at base that is absent at HEAD). The *absolute* base red count is **16**, identical to HEAD's 16. Reporting both, because "∅" and "16 identical" are different claims and only the second is what was measured.

### Population delta — explained, not assumed

HEAD collects **2605** vs BASE **2548** = **+57**, with **zero node loss** (base-only nodes = 0). All 57 new ids are the four new lane files: `..._refusals.py` (21), `..._holder_derived_reclaim.py` (18), `..._residual_revived_before_enumeration.py` (12), `..._reaper_gate_behaviours.py` (6). **All 57 are GREEN** (new-nodes ∩ red-set = ∅), which is exactly why `passed` rose 2491 → 2548 while `failed` stayed at 16.

### Coverage finding — the census closes a gap the pack leaves open

`tests/unit/job_queue/` contains **seven job-lock test files that are NOT in the pack's 7-file registration**, including `test_joblock_sweep_lifecycle.py` (which exercises `daemon/services/job_lock_sweep.py` — a file **changed** by `3a0a68258`), `test_joblock_leak_fixes.py`, `test_joblock_release_scope_w1.py`, `test_joblock_release_scope_w1_observer.py` (and, in the PG suite, `test_joblock_release_scope_w1_pg.py`).

**All of them are green in this census** (0 reds in `tests/unit/job_queue/`). So the changed `job_lock_sweep.py` *is* covered — by the census, not by the pack. That is worth knowing: the registered pack's explicit 7-file list is not the whole job-lock test surface, and a future `job_lock_sweep.py` change could regress without the pack noticing.

### Disclosures

- The census worker's first `daemon.__file__` probe was **misleading** — its shell cwd was `/home/nea/ensemble-src` (a third checkout), and `python -c` puts cwd first on `sys.path`, so both venvs appeared to resolve to the main checkout. It caught this, re-ran each probe **with the worktree as cwd**, and additionally proved no cross-contamination (zero base paths in the HEAD log, zero gated paths in the BASE log). A census run under the wrong resolution would have been silently meaningless — this is the single most valuable catch of the gate.
- Its first `comm` used `timeout 30 LC_ALL=C comm …`, which fails rc=127 (`timeout` cannot exec an inline assignment), leaving empty files that would have read as a genuine "0 head-only". Caught, re-run with `env LC_ALL=C comm`, and independently re-verified with `cmp`/`diff`.
- A fourth `.pytest-scratch` session (`…T112526-…`, mtime 11:25:27Z) was **not** the census worker's; it matches a concurrent run (`pid 714426/714427`) executing `tests/job_queue/test_seam_invariants.py` + `tests/unit/job_queue/test_joblock_leak_fixes.py` with the **main checkout's** venv. Gitignored, touched no tracked file — but it is a third party running job-lock tests inside the gated worktree while the gate was in progress.

**RESULT: NET-NEW = 0, non-vacuity proven, 16 pre-existing reds byte-identical on both sides (not 17).**

---

## 10. Process findings

1. **The branch moved under a running gate.** `3a0a68258` (five production files) landed 81 s after a verification worker started, silently invalidating its premise. A lane under active gate needs freezing, or every verdict has a shelf life of minutes.
2. **Two worker wedges, both caused by MY dispatch wording** — (a) an "export the dev DSN yourself" instruction that led into DB/cluster territory; (b) an unbounded `grep -rn … /tmp` recursive scan. Mitigations adopted for the remainder of the gate: **no dispatch may name a command that can block without an explicit `timeout` prefix**, and **no recursive scan outside explicitly named paths**.
3. **A third worker wedged ~54 minutes inside a single bash call** with no per-call nudge (each shard under the 15 m threshold) — the nudge system's blind spot. Detected by inspecting last-activity timestamps, not by the advisory.
4. **Self-induced concurrency, disclosed:** the pack worker filed `report_anomaly 1fb2372d` about four `.pytest-scratch/session-…T1111{43,224,244},T1113{05}` dirs minted **after** its run ended. Those belong to **my own PG re-gate leg**, which ran in the same worktree in the 11:11–11:13Z window. No temporal overlap with the pack run, so the 235/0F result is unaffected — but the anomaly is explained as my own scheduling, not an unknown actor. Lesson: parallel legs must be assigned disjoint worktrees, or run strictly serially, even when their node sets do not overlap.
5. **`pytest -v` does not emit per-node PASSED lines in this repo** (a terminal plugin collapses them). A `grep -E "PASSED|FAILED"` therefore returns nothing and reads exactly like "zero tests ran". Per-node verdicts must come from `--junitxml`, or from the summary line plus a progress-character census. This is a false-negative trap for any future gate that greps for PASSED.

## 11. Worker instances

`54ce3d8c` recon · `0833656d` PG run (**4/4**; wedged on follow-up, terminated) · `424343c2` PG anti-vacuity read · `d56c62cb` registered pack (**235/235**) · `28710582` behaviours 1–3 · `087bbe9c` behaviours 4/5/7 + terminality · `a648137a` behaviour 6 + F-pins (**57/57**) · `b1c29782` Task 3 (**commit 5cb7319c3**) · `f4aee02c` census (wedged, terminated) · `489160bc` + `b4701f60` restore-verification (wedged / superseded by the branch move) · re-gate: `11ba8c9d`, `19bf204e`, `9f1db6cb`.

## 12. Code changes made by this gate

- `5cb7319c3` — `tests/unit/job_queue/test_joblock_reaper_residual_revived_before_enumeration.py` (+87) — behavioural no-disable-surface pin. **Test-only; node count unchanged (12).**
- `.agents/tester/PACKS.md:4557` — corrected by measurement: `PACK TOTAL 233 → 235`, residual file `10 → 12`, census `74/36/68/18/21/6/10 = 233 → 74/36/68/18/21/6/12 = 235`, plus an attributed gate note. **Docs only.**
- This RESULTS file.
- **Zero production-code lines changed by this gate.**
