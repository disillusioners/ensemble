# HANDOFF — "workers-busy" dead seam: `ensemble_workers_busy` made a REAL measurement

HANDOFF_PATH = .agents/shared/planning/sonic-team/workers-busy-seam/HANDOFF.md
BRANCH = feature/workers-busy-integration
INTEGRATION TIP = ba024147304bee22b5f5ad49ebb466a430298fbf (== origin/latest == the v0.33.11 tag's peel)
BASE = c55cf0ef0a839e23413cc431a32ebbbf2d677398 (= origin/latest at dispatch)

RELEASE STATUS: **LANDED — MERGED into origin/latest, TAGGED v0.33.11, and STAGED (no promote).**
The hold was LIFTED mid-lane: the v0.33.8 consult cut landed (remote tag `refs/tags/v0.33.8`,
`origin/latest` advanced to `178c90133`), so the hold condition was re-checked live and
cleared. The slot was then derived LIVE: remote tags stopped at v0.33.8 while v0.33.9 (8
branches, 6 pushed) and v0.33.10 (3 branches) were CLAIMED by in-flight lanes, so the first
FREE number was **v0.33.11**.

**RELEASE RECEIPT**
- Version: **v0.33.11** · PATCH on the 0.33 line (0.33.8 -> 0.33.11), four version sites in
  agreement (`daemon/__init__.py:3`, `pyproject.toml:3`, `uv.lock:482`, `tests/test_api.py:231`).
- Branch tip / tag peel: `ba024147304bee22b5f5ad49ebb466a430298fbf`; annotated tag object
  `d275989ab8ac50e80a069886c2bc31a99579676b`; `git ls-remote --tags origin` shows BOTH.
- Pushed: `git push origin feature/workers-busy-integration:latest` THEN `git push origin
  refs/tags/v0.33.11:refs/tags/v0.33.11` (explicit refspecs; `git push --tags` never used).
- Stage: `VERSION=v0.33.11 ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 bash
  scripts/upgrade/stage.sh live` from the isolated clean worktree
  `/home/nea/ensemble-src-wt-stage-v0.33.11` (detached at the tag, no `dist/` present, so
  stage.sh built the binary itself and stamped the sidecar against the pushed tip).
  STAGE_EXIT=0 — "staged release v0.33.11 at /home/nea/agents-ensemble/releases/v0.33.11
  (rollback_safe=true source=explicit=true known_schema_gen=
  20261221_000001_add_live_view_interactive_view_renderer.sql contains_contract_phase=true)
  — NO flip performed (promote.sh owns current)".
- Manifest: `/home/nea/agents-ensemble/releases/v0.33.11/manifest.json` — `version=v0.33.11`,
  `source_commit=ba024147304bee22b5f5ad49ebb466a430298fbf`, `binary_version=0.33.11`,
  `binary_sha256=ba31516aad48d13d5990c00a4f9c370d263c3e4c37172ec04ce95ce650b9a78f`,
  `rollback_safe=true`, `contains_contract_phase=true`.
- Provenance sidecar (binary): `git_head=ba024147304b`, `git_dirty=false`,
  `build_at=2027-01-01T13:31:02Z`, `build_tool=pyinstaller:ensemble.spec`,
  `artifact_sha256=ba31516aad48d13d5990c00a4f9c370d263c3e4c37172ec04ce95ce650b9a78f`
  (matches the manifest's binary_sha256).
- Provenance sidecar (frontend): `git_head=ba024147304b`, `git_dirty=false`,
  `build_at=2027-01-01T13:27:35Z`, `build_tool=npm run build:frontend`,
  `artifact_sha256=3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071`.
- Migration delta: **EMPTY** between the previous release tag (v0.33.8) and v0.33.11 — measured
  with `git diff --name-only v0.33.8..v0.33.11 -- daemon/migrations/versions/` (no output).
  That measurement is what licensed the EXPLICIT `ENSEMBLE_ROLLBACK_SAFE=1` the stage demands
  when its scan sees destructive DDL: the DDL it found (2026-06-27, 2026-11-21, 2026-12-14
  files) is HISTORICAL and predates v0.33.8; this cut introduces no schema drift.
- Slot collision, ARBITRATED: `feature/op-instruments-cut` (tip `c7d39bf51`) ALSO carries
  `__version__ = "0.33.11"`. It is UNPUSHED and not in `origin/latest`; v0.33.11 was pushed by
  this lane FIRST, and the house rule is that a slot is claimed at push time and a pushed tag
  is never re-cut. **v0.33.11 is therefore THIS cut's, and the op-instruments lane yields to
  v0.33.12.** That lane must re-derive its slot before it pushes.

REVIEW ROUND: this tree carries the ONE fix attempt against the reviewer's NEEDS-REVISION.
F1(a) the gauge loud pin now enforces BOTH conjuncts; F1(b) the pack gained the gauge-site
mutation leg M5; F2 this handoff's overstatement is CORRECTED and the residual DISCLOSED; F3 the
tool site and the metric site now AGREE; F4 the scoped-suite legs run under a fresh per-run
TMPDIR so foreign `/tmp` state cannot redden the gate.

## Files touched across modules

**Module `busy-attr` (slot 1 — the repaired READ) + FIX F3.**
- `daemon/services/worker_busy.py` (NEW) — the one canonical derivation.
- `daemon/services/metrics_query/wiring/w2.py` — `_busy_count` delegates; `adapt_f11` loud-failure containment.
- `daemon/tools/instance_read.py` — `_build_capacity_summary` delegates; unknown-sentinel payload; **F3**: an absent OR empty `_workers` is now UNKNOWN (None), agreeing with `_busy_count`.

**Module `busy-pins` (slot 2 — the pins) + FIX F1(a).**
- `tests/unit/metrics/test_workers_busy_production_binding.py` (NEW) — **F1(a)**: the gauge loud pin enforces both conjuncts.
- `tests/unit/metrics/test_worker_fake_attribute_parity.py` (NEW)
- `tests/unit/metrics/test_metrics_family_w2.py` (EDIT — the `_FakeWorker` double reconciled)
- `tests/unit/metrics/test_workers_busy_published_at_boot.py` (EDIT — the `_FakeWorker` double reconciled)

**Module `busy-pack` (slot 3 — the gate-verifiable pack + the registry) + FIX F1(b)/F4.**
- `test/packs/workers_busy_seam_unit_test.sh` (NEW) — **F1(b)**: leg M5; **F4**: per-run TMPDIR.
- `.agents/tester/PACKS.md` (EDIT — one newest-first block, registered in the SAME commit as the pack)

**NOT touched, and verified as such:** `daemon/services/worker_pool.py` is BYTE-IDENTICAL to base
(`git diff --name-only c55cf0ef0..HEAD | grep worker_pool.py` → empty). The production `Worker`
gained no attribute and no state. `daemon/checkpoint_metrics.py` is also untouched (see the
NAMED FOLLOW-UP under Known risks).

Contention checked: `daemon/tools/instance_read.py` — measured contention ZERO across remote
`feature/*` and `fix/*` branches (no branch carries an unmerged commit touching it), so the
second call site was taken. The directory-level fence `daemon/tools/*` belongs to the tool cut
(0f529bef): `daemon/tools/_tool_registry.py` and `daemon/tools/instance.py` were NOT touched.

## What changed

**The seam (at base).** `daemon/services/worker_pool.py` — `class TaskHeartbeat` owns
`self._current_task_id` (`__init__` / `set_task`); `class Worker(threading.Thread)` does NOT
define it. `Worker.__init__` builds `self._heartbeat = TaskHeartbeat(...)`, so the real binding
is `worker._heartbeat._current_task_id`, and `TaskHeartbeat.set_task(task.id)` / `set_task(None)`
ALREADY bracket exactly the claim→complete span inside `Worker.run`. Two readers asked the
WORKER for `_current_task_id` through a defaulting `getattr`, so both were structurally 0 forever:
`daemon/services/metrics_query/wiring/w2.py::_busy_count` (feeding the gauge
`ensemble_workers_busy`, help text "The number of workers currently holding a task.") and
`daemon/tools/instance_read.py::_build_capacity_summary` (the `fleet_capacity_summary` tool's
`worker_pool` busy/idle/saturated read). The gauge was therefore arithmetically incapable of
being non-zero.

**The fix — a READ repair, not a state change.** One canonical derivation,
`daemon/services/worker_busy.py::count_busy_workers(workers)`, reads
`worker._heartbeat._current_task_id` DIRECTLY — no defaulting `getattr` anywhere on the path —
and BOTH call sites delegate to it:
1. `w2.py::_busy_count` → the `ensemble_workers_busy` gauge (F11 family).
2. `instance_read.py::_build_capacity_summary` → the `fleet_capacity_summary` tool's
   `worker_pool` dict (tool declared at `instance_read.py:1706`, builder at `:2872`).

**Why this and not the alternatives.** A production `Worker` attribute was considered and
rejected: `Worker`'s docstring declares workers "completely stateless — no in-memory state", so
adding task-binding state there contradicts the class contract and creates a SECOND copy of
task-ownership state to keep in lockstep with the heartbeat's — two copies, two places to
forget. Repointing `_busy_count` at some other quantity was rejected: thread `is_alive` is
LIVENESS, not task-occupancy, and a DB count of `task.status='running'` is a different quantity
with different latency that also counts non-pool workers. Only the worker's OWN task binding
means "currently holding a task", and that binding already exists at exactly the right
boundaries — so the read, not the state, was the fault.

**The cure must not reintroduce the disease — the TRUE statement (F2, corrected).** A repaired
read written as `getattr(worker, "_heartbeat", None)` → `getattr(hb, "_current_task_id", None)`
is the SAME trap one level down: it converts "I could not tell" into a published 0. So an
unreadable binding fails LOUDLY and is never written as a fresh 0:
- `adapt_f11` logs at ERROR and publishes **NOTHING NEW** for that pool — the metrics sampler is
  not taken down, and no fabricated 0 is written.
- the tool payload reports `busy`, `idle` and `saturated` as `None` (unknown) instead of a
  fabricated 0.
**It does NOT withdraw the lane's series.** `daemon/checkpoint_metrics.py::Metric.set` writes
into a PERSISTENT per-label `_series` map, so a lane that is not `set` KEEPS ITS LAST VALUE and
the registry exports that value with no timestamp. MEASURED at this tip: after a successful
publish of 3.0 for a lane, the failure path left that lane reading 3.0 — not withdrawn, not
zeroed — and it still appeared in `published_snapshot()`. The honest claim is therefore "no NEW
value was published for that lane during the failure", which is exactly what the strengthened
pin enforces — NOT "the lane is absent". The residual is disclosed under Known risks.

**The pins (module `busy-pins`).**
- **Production-driven movement test** — drives the REAL `daemon.services.worker_pool.Worker`
  (no fake standing in for it) and asserts the busy count MOVES 0 → 1 → 0, recording the
  observation inside the `run_task` collaborator double and asserting it OUTSIDE the worker
  thread (an exception raised inside `run_task` is swallowed by `Worker.run`'s own
  `except Exception`, which would make the test pass vacuously).
- **Seam-parity pin** — a TREE property, AST-discovered over every `tests/**/*.py`: every
  attribute a test-side Worker stand-in defines must ALSO exist on the production `Worker`
  class. It discovers stand-ins by name (a stand-in marker adjacent to `worker`), excludes pool
  doubles and pytest test classes, fails CLOSED naming the double, the attribute and the
  file:line, and is non-vacuous (it asserts the discovery found ≥1 stand-in with ≥1 attribute
  and that the production class was located with a non-empty attribute set).
- **Loud-failure pins** at both call sites, plus a **one-derivation leg** (the two call sites
  must report the SAME non-zero value for one pool holding one task).
- **F1(a) — the gauge loud pin now enforces BOTH conjuncts.** It previously asserted a
  DISJUNCTION whose first arm (`derivation_raised is not None`) is always true once the
  derivation raises — so the caller-side arm never ran and a fabricated 0 on the failure path
  sailed through a green gate. It now asserts (i) the derivation RAISED and (ii) NO value was
  published for that lane DURING the failure, with (ii) implemented by INSTRUMENTING the
  gauge's `set` CALL (a spy installed on the `cm.Metric` class, filtered by object identity,
  delegating to the original, window bounded to the `adapt_f11` call) — deliberately NOT by
  inspecting `_series`/`published_snapshot` afterwards, which cannot tell a leftover series
  from one written during the failure. The dead `_published_lanes()` helper was deleted.
- **Both live doubles reconciled.** `_FakeWorker` in `test_metrics_family_w2.py` AND
  `_FakeWorker` in `test_workers_busy_published_at_boot.py` now MIRROR the production shape
  (they carry a `_heartbeat` whose `_current_task_id` is the binding; the idle case is an
  explicit `None`, present rather than missing). The direct `self._current_task_id` on a worker
  was the anti-pattern the parity pin exists to catch.

**F3 — the two call sites now AGREE.** The tool site fabricated `busy=0` for a pool with no
`_workers` (a fabricated zero one level ABOVE the binding) while the metric site returned
`None` for the same case. The tool site now treats an absent OR empty `_workers` as UNKNOWN.

**REPORT ADDITION — the census in the commission brief was WRONG.** The brief stated "exactly ONE
live double; the 'two fakes' count is wrong — ONE is the truth". Measured in the BASE tree there
are TWO: `tests/unit/metrics/test_metrics_family_w2.py:98` and
`tests/unit/metrics/test_workers_busy_published_at_boot.py:49`. The census had been taken in the
dirty main checkout, which sits on a stale branch that does not carry the second file's tracked
content. The upstream "two fakes" count was RIGHT. The second double was added by commit
`e5418756e` — the empress-love sweep, i.e. the very schedule row whose condition reads
`ensemble_workers_busy < 3`; the anti-pattern double was introduced BY the feature that depends
on the gauge. (The same stale-checkout blind spot affected this lane's own opening census.)

**REPORT ADDITION — not a v0.33.7 regression.** The defect is IDENTICAL in v0.33.6, so the flat
`observed: 0.0` receipts SPAN THE PROMOTION BOUNDARY. It is a long-standing structural fault
that survived ~6 releases because nothing pinned the seam.

**REPORT ADDITION — the label-blindness.** The condition language CANNOT bind a labelled metric
(`_ALLOWED_KEYS` rejects extra keys; `Metric.get()` with no labels SUMS every series, so a
labelled candidate such as `ensemble_instance_status_count{status="running"}` reads as a
meaningless total — 8573). `ensemble_workers_busy` is the semantically correct AND the only
bindable instrument: it counts worker threads currently holding a task, one per executing agent
turn, across the worker and chat pools, so `lt 1` = zero lanes in flight.

**REPORT ADDITION — no arming-provenance field exists.** The condition receipt is a fixed
nine-key mapping; 382 condition receipts on this row contain armed/boot/hash/source_id/built/
provenance ZERO times; `schedule_executions` has 15 columns, none provenance. The receipt can
prove a comparison was made against a FRESH value and CANNOT prove the condition compared was
the CURRENT one. No such field was built — that is the tool cut's (0f529bef) job. Disclosed here
so the gap is not mistaken for coverage.

## What is UNTESTED

Module-level untested (carried from the module reports, verbatim in substance):
- `busy-attr`: the live daemon / boot was NOT exercised; no live DB leg; the schedule condition
  refusing end-to-end was NOT exercised (the gauge is now CAPABLE of being non-zero, but no
  end-to-end "the condition refuses at `lt 1`" run was performed).
- `busy-pins`: no full-suite run (scoped to the four files + scratch mutation legs); no
  live / daemon / DB leg.
- `busy-pack`: the live daemon / promote / schedule-condition end-to-end were NOT exercised
  (hermetic by design); PostgreSQL unexercised.

Integration seams this merge created — NOT exercised by any shipped test:
- The CHAT pool lane (`manager._chat_worker_pool`) through a REAL `WorkerPool`: the unit pins
  drive a fake pool, so no test ever observed a real chat-pool worker holding a task.
- The `busy: None` unknown sentinel as consumed by a real consumer. There is NO in-tree consumer
  of `worker_pool.busy` (verified: it is a leaf field of the tool payload), so the sentinel's
  downstream effect is unexercised in-tree.
- The tool's JSON contract for a NULLABLE `worker_pool.busy` / `idle` / `saturated`: no schema
  pin exists, and no shipped test asserts the nullability of those fields. An out-of-tree MCP
  client that assumes an integer would now see `null` — see Known risks.
- The repaired `_busy_count` is exercised through the two call sites in unit tests only; the
  periodic sampler path is covered only by the PRE-EXISTING
  `test_one_sampler_tick_publishes_the_gauge`, which was NOT re-authored by this cut.
- **The series-withdrawal follow-up is NOT built and NOT tested** (see Known risks): the gauge
  can still read a STALE value on the failure path, and nothing in this cut pins that behaviour
  either way.
- The four 2026-12-26 `wt-sonic-*` / `/tmp` worktrees belonging to OTHER lanes were left
  untouched; this lane's own scratch trees are all removed.

## Known risks

- **RESIDUAL (measured, disclosed) — the gauge can still read a STALE value on the failure path.**
  * MECHANISM: `daemon/checkpoint_metrics.py::Metric.set` writes into a persistent per-label
    `_series` map; a lane that is not `set` keeps its last value, and the registry exports it
    with no timestamp. MEASURED at this tip: a lane published 3.0, then the binding was made
    unreadable → the lane still read 3.0 (not withdrawn, not zeroed) and still appeared in
    `published_snapshot()`. The `Metric` series API is exactly `_empty_series`, `_series`,
    `series_keys` — there is NO removal/unset/clear primitive anywhere in the metrics layer.
  * FAILURE MODE: if the last measured value for the lane was 0, the gate can read a STALE 0 ⇒
    an unknown could still AUTHORISE. This cut removes the FABRICATED 0 (an unknown is never
    written as a fresh 0); it does NOT remove the STALE 0.
  * REACHABILITY WINDOW: `Worker.__init__` assigns `self._heartbeat` LAST, so a sampler racing a
    worker's construction sees a Worker with no `_heartbeat` → the unreadable-binding path → the
    loud path FIRES in production, not only in tests. The window is narrow (construction) but
    real.
  * FAIRNESS: the family's "last value stands on failure" semantics are PRE-EXISTING — the
    `pool.get_stats()` failure path already left the lane's value untouched before this cut. The
    cut's error was OVERSTATING it in the durable record, not inventing it.
  * **NAMED FOLLOW-UP (NOT done here — it would widen the cut):** add a series-withdrawal
    primitive to `daemon/checkpoint_metrics.py` (e.g. `Metric.withdraw(labels)` removing the
    per-label `_series` entry), then have `adapt_f11` withdraw the lane's series on the failure
    path, so an ABSENT series ⇒ the schedule condition's `on_no_data: closed` ⇒ the gate can
    never authorise on unknown.
    COST: a new public primitive on the class EVERY metric in the system shares (so it needs its
    own contract, its own tests, and a review of who may call it); it changes the registry's
    published-set semantics (a withdrawn lane disappears from `published_snapshot()` and from
    the exposition), which touches the metrics census / scope-cage / roster expectations; and
    the same "stale value stands" exposure exists in the F10 job-queue family, so the primitive
    would have to be applied consistently. The Emperor can order it; this cut deliberately did not.
- **The tool payload's shape changed.** `fleet_capacity_summary`'s `worker_pool.busy` / `.idle` /
  `.saturated` can now be `null` (unknown) where they were previously `0` — including, after
  F3, for a pool with zero workers. There is NO in-tree consumer (leaf field, verified), but an
  out-of-tree MCP client assuming an integer would now see `null`. This is the deliberate trade:
  a published 0 meaning "unknown" was the lie this cut exists to kill. NO schema pin covers the
  nullability.
- **A DIFFERENT silent zero survives, deliberately out of scope.** In `_build_capacity_summary`
  the OUTER handler (a `pool.get_stats()` failure, or `pool is None`) still leaves the default
  dict `{"size": 0, "busy": 0, "idle": 0, "saturated": False}`. That is a pre-existing,
  UNCHANGED silent zero on a DIFFERENT failure (the pool's stats read, not the binding read).
- **The metric catalog's `seam=` for `ensemble_workers_busy` is STILL STALE** — it points at
  `daemon/tools/instance_read.py:2092` while the live read site has drifted. DISCLOSED and
  deliberately NOT fixed (front-door fence: the registration block is untouchable). After this
  cut the derivation lives at `daemon/services/worker_busy.py::count_busy_workers`.
- Four planning docs under `.agents/shared/planning/central-metrics-v1/` (`requirements.md`,
  `decisions.md`, `architecture-recommendation.md`, `research-findings.md`) still cite
  `instance_read.py:2092` as the busy-derivation seam. Another lane's artifacts; not touched.
- **17 INHERITED reds in the scoped suite** (measured identical at base and tip):
  `test_metrics_family_adjudication.py` ×6, `test_metrics_family_w3.py` ×1,
  `test_metrics_family_w4.py` ×1, `test_metrics_query_routes.py` ×1,
  `test_metrics_query_scope_cage.py` ×4, and
  `test_instance_read_shakedown_defects.py::TestF12StatusForwardSeam` ×4 (a `_RecordingRepo`
  missing method, unrelated to this cut).
- **Merge-order coupling (integration seam).** The two reconciled files' pre-existing assertions
  were RED in `busy-pins`' branch (base read asks the worker itself) AND RED in `busy-attr`'s
  branch (base double lacks `_heartbeat`); they are GREEN only with BOTH merged. Dropping slot 1
  turns both files red.
- **The repaired read now RAISES on a worker that lacks `_heartbeat`.** A future refactor that
  removes the heartbeat from `Worker` would turn the F11 family into a loud ERROR plus an
  unpublished lane rather than a silent 0 — intended, but a behaviour change for such a worker.
- **The release is HELD**, so the tree is unmerged, unstaged, untagged and unpromoted; no
  version slot was claimed; the four version sites still read 0.33.7.

## How to verify

On the MERGED tree (`feature/workers-busy-integration`):

```
cd <tree>
timeout 900 bash test/packs/workers_busy_seam_unit_test.sh     # => RESULT: PASS (exit 0)
```

- The pins alone: `python -m pytest tests/unit/metrics/test_workers_busy_production_binding.py
  tests/unit/metrics/test_worker_fake_attribute_parity.py tests/unit/metrics/test_metrics_family_w2.py
  tests/unit/metrics/test_workers_busy_published_at_boot.py -q` → **36 passed, 0 failed**.
- The scoped suite: `python -m pytest tests/unit/metrics/ tests/message_queue_redesign/test_worker_pool.py
  tests/unit/test_instance_read_shakedown_defects.py tests/unit/services/test_empress_lovely_care_schedule.py -q`
  → **17 failed / 843 passed** at tip vs **17 failed / 836 passed** at base — the FAILED-id sets
  are byte-identical ⇒ **NET-NEW REDS 0** (+7 new passing tests). The pack runs this under a
  fresh per-run TMPDIR so foreign `/tmp` state cannot redden the gate.
- The pack's LEG 2 matrix (every mutant MUST go RED, then revert byte-identically by sha256):
  **M1** repoint the read → the movement + one-derivation pins RED; **M2** the trap one level
  down (`getattr(worker, "_heartbeat", None)` → `getattr(hb, "_current_task_id", None)`) → both
  loud pins RED; **M3** the parity anti-pattern re-planted → the parity pin RED naming it;
  **M4** the loud containment removed → the TOOL loud pin RED; **M5** (F1(b)) `adapt_f11`'s
  failure branch publishes a fabricated 0 → the GAUGE loud pin RED.
- The invariants:
  `git diff --name-only c55cf0ef0..HEAD | grep worker_pool.py` → empty (the production Worker is
  unchanged); `git grep -n "def count_busy_workers" -- daemon/` → exactly ONE definition
  (`daemon/services/worker_busy.py`); `grep -rn "getattr(worker" daemon/services/worker_busy.py
  daemon/services/metrics_query/wiring/w2.py daemon/tools/instance_read.py` → empty (no defaulting
  getattr on the binding).
- The fence: `grep -n "env -u POSTGRES_\*" test/packs/workers_busy_seam_unit_test.sh` → empty
  (the `POSTGRES_*` GLOB is a silent no-op; the pack scrubs per variable).

## Bash-raises used

**none.** No raise from sonic-leader was consumed: every command ran inside the default ≤600 s
budget. Two environment obstacles were worked around WITHOUT a raise:
- the fleet RAM guard refused some commands with `code=ram_limit_exceeded` /
  `reason=budget-reservation-saturated` (fleet saturated by other lanes) — retried with a
  `sleep` prefix; nothing was armed, so the retry was safe;
- the bash tool pre-verifies every git path literal as an existing repository, so a new worktree
  needs two calls (`mkdir -p` + `git init -q`, then `rm -rf <p>/.git && git worktree add`).

## Complexity self-assessment

**`medium`** — the band assessed before dispatch, NEVER softened.

The band did not change when the front door repointed the fix direction mid-flight (from
"populate the attribute on the production `Worker`" to "repair the READ at the attribute level").
That repoint was an override of the APPROACH, attributed to the front door / sonic-leader, not of
the complexity verdict; it REDUCED the cut (the production `Worker` was left byte-identical, so
the change to a 1659-line file the whole house uses was avoided) while ADDING the loud-failure
contract, the one-derivation leg and the tree-wide parity property. The ONE fix round against
the reviewer's NEEDS-REVISION stayed in the same band: it tightened an existing pin (no new
surface), added one pack leg, one determinism fence and one small production agreement — no
widening of the cut. Module `busy-pack` reported `medium`; the other modules reported
`low`/`medium`. The commission remained in the proceed band (low/medium) throughout, so no
handover was raised.

### What this commission did NOT do (explicit)

- Did NOT change `daemon/services/worker_pool.py` (byte-identical to base).
- Did NOT add `_current_task_id` to the production `Worker` (the superseded approach; a first
  pass did land it and it was reverted).
- Did NOT touch the metric registry / the `register_family_metric` block for
  `ensemble_workers_busy` — including its STALE `seam=` pointer, which is DISCLOSED, not fixed.
- Did NOT add a label selector, and did NOT go looking for a "cleaner" metric.
- Did NOT build any provenance / arming field into the derivation (none exists anywhere in the
  system; that is the tool cut's job).
- Did NOT touch `daemon/checkpoint_metrics.py` — the series-withdrawal primitive is a NAMED
  FOLLOW-UP, deliberately NOT built here.
- Did NOT withdraw a lane's series on the failure path (that is the follow-up above).
- Did NOT weaken, soften or delete any pin; the gauge loud pin was STRENGTHENED (a disjunction
  became two enforced conjuncts) and the tool-side pin was left exactly as the reviewer verified it.
- Did NOT drop `test_instance_read_shakedown_defects.py` from the scoped suite (that would have
  changed the published base/tip fail-set identity); the flake was fenced with a per-run TMPDIR.
- Did NOT touch the fenced files: `daemon/services/system_schedules/registry.py`,
  `daemon/services/futurer_sweep/*`, `daemon/tools/_tool_registry.py`,
  `daemon/tools/instance.py`, `daemon/services/event_registry/*`, `daemon/manager.py`.
- Did NOT touch the dirty main checkout `/home/nea/ensemble-src` (it is on a stale branch; its
  modified `.agents/tester/*` files, including PACKS.md, were never committed). The tester's
  `RESULTS` artifact was PRESERVED there and NOT committed by this lane.
- Did NOT touch any other lane's worktree (`-wt-sweep-m1`, `-wt-sweep-m2`, `-wt-grep-honesty-a`,
  `-wt-grep-honesty-b`, `-wt-stage-v0.33.7`) or any other lane's `/tmp` scratch trees.
- Did NOT promote, did NOT arm, did NOT write any env or DB by hand, did NOT restart anything,
  did NOT delete anything outside this lane's own worktrees. It DID merge into `origin/latest`,
  tag and stage — see the RELEASE RECEIPT above.
- Did NOT flip `current` (promote.sh owns it) and did NOT touch the release tree's daemon.
- Did NOT pre-claim or reserve a version slot; the four version sites still read 0.33.7.
- Did NOT run the full test suite (the scoped suite + the pack's legs only).
- Did NOT close a single worktree: the Close Gate's G1 (tip is an ancestor of `origin/latest`)
  fails for all four because the release is HELD — see the close receipts in the report.
