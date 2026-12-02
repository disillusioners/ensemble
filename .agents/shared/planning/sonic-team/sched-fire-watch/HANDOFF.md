# HANDOFF — sched-fire-watch

**Commission:** scheduled-task fires must be WATCHED by the creator instance — the same
lifecycle as `job_create(agent_id, message, watch=True)`, only deferred in time.
**Base:** `origin/latest@471d1c078` · **Release 1 (v0.32.2):** `b8189cd790e91aa69022a4557effb4ac23c583b9`
· **Revision-bounce fix merge:** `49476f16a081a27841ac9354684f68d548ea9176` (module `9b7ea0c44`;
fix diff range `b8189cd79..49476f16a`, code-only +848/−32 over 8 files)
· **Bump commit:** `5093d6e722904e3e67661d1a7786afea3c678e08` (`! New version 0.32.3`) — the tag sits on
this file's final commit (the gate-evidence amend), directly above it
**Branch:** `feature/sched-fire-watch` · **Release 2 slot:** `v0.32.3` (annotated tag; the slot is
derived LIVE from the remote tags at push time — `v0.32.2` stands as-is and is never re-cut)
**Complexity self-assessment:** `medium` (last section)
**Plan set:** `.agents/shared/planning/sched-fire-watch/` — investigation.md, decisions.md
(D1–D9; D9 row 5 amended by the revision bounce), history-check.md, plan-overview.md.
**Verdicts this refresh answers:** `REVIEW: NEEDS-REVISION` (F1 code · F2 coverage · F3/F4
handoff accuracy) and `TEST: PASS` on the v0.32.2 surface. F1/F2 are the module `sfw-fix-f1-f2`;
F3/F4/e are corrected in this file.

**Where this file lives (the earlier deviation, resolved):** the v0.32.2 HANDOFF rode the
FEATURE-BRANCH ref only (one docs-only commit `06ea33c33` ahead of `origin/latest`), so
`origin/latest` did not contain it. This refreshed HANDOFF is committed to the feature branch
BEFORE the v0.32.3 bump/tag and is pushed with it — it rides `origin/latest`.

**Staged artifact (v0.32.3): PENDING at the time this file is committed.** By choreography this
file is committed before the bump/tag/stage, so it cannot truthfully assert the stage. The stage
evidence (release dir, sidecar `git_head`/`artifact_sha256`, the `staged` journal line) is
reported by sonic-developer to sonic-leader after the stage. `v0.32.2` remains staged as-is at
`/home/nea/agents-ensemble/releases/v0.32.2` (sidecar git_head `b8189cd790e9…`, journal
`staged` 2026-12-01T19:58:53Z, rollback_safe=true source=explicit=true) and is superseded —
never modified — by the v0.32.3 stage. The live version is untouched (promote is the ceremony).

---

## Files touched across modules

Per-module grouping preserved. The four feature modules had **disjoint** file sets (the parallel
merges were conflict-free by construction); the revision bounce was a single module, so no
partition was needed.

**module `watch-id-passthrough`** (merge slot 1) — `daemon/services/instance_messaging.py`,
`daemon/manager.py`

**module `fire-watch-core`** (merge slot 2) — `daemon/services/schedule_fire_watch.py` (NEW)

**module `fire-watch-call-site`** (merge slot 3) — `daemon/sources/adapters/scheduler.py`

**module `pins`** (merge slot 4) — `tests/unit/services/test_schedule_fire_watch.py` (NEW),
`tests/packs/sched_fire_watch_acceptance.sh` (NEW), `.agents/tester/PACKS.md`

**release-prep v0.32.2** (post-merge, last commit before the v0.32.2 tag) — `pyproject.toml`,
`daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`

**module `sfw-fix-f1-f2`** (merge slot 5 — the revision bounce; `9b7ea0c44`, merged `--no-ff`
at `49476f16a`) — `daemon/services/schedule_fire_watch.py` (+139: the shared
`settle_creator_watch`), `daemon/sources/adapters/scheduler.py` (+99/−: BOTH lanes settle via
the helper; the deferred lane arms), `daemon/services/instance_messaging.py` (+50: the
masquerade-arm notify suppression + the two result kwargs), `daemon/services/messaging_types.py`
(+15: two additive result fields), `daemon/services/job_queue_service.py` (+35: `cancel_job`
keyword-only `notify_watchers=True`), `tests/unit/services/test_schedule_fire_watch.py` (+537:
8 new pins), `tests/packs/sched_fire_watch_acceptance.sh` (header node count only),
`.agents/shared/planning/sched-fire-watch/decisions.md` (D9 row 5 only).

**release-prep v0.32.3** (the bump commit, directly after this HANDOFF commit) — the same five
version files as v0.32.2.

**plan set** (authored by the integrator) — `.agents/shared/planning/sched-fire-watch/`
`investigation.md`, `decisions.md`, `history-check.md`, `plan-overview.md`; this HANDOFF.

**Lane total (`471d1c078..49476f16a`):** 19 files, +3497 / −16 — 13 code/test/pack files
(+2490 / −16) plus the plan set and this handoff.

---

## What changed

**The behaviour.** When a schedule fires, the schedule's **creator instance** is subscribed to
the **terminal event of the job that fire created**. The creator receives the same `[JOB_EVENT]`
a `job_create(..., watch=True)` caller receives — including when the creator is idle or terminal
at fire time (a COMPLETED creator is revived to RUNNING by the existing, unmodified delivery
path). Since the revision bounce this holds on **both dispatch lanes**: the direct
`_route_via_job_queue` lane AND the deferred `_defer_delivery` lane (F2).

**The mechanism (three seams + the shared post-enqueue settle).**
1. `daemon/services/schedule_fire_watch.py` — `arm_creator_watch` is the single decision point
   that arms the row. Decision order: creator from the schedule's config key
   `creator_instance_id` → the **identity gate** `creator != recipient` → watcher repo present →
   soft cap (50; SKIP + WARNING + counter, never a fire failure) → mint a fresh uuid4 and write
   ONE `job_watchers` row with the **terminal event set only** (`completed, settled, failed,
   cancelled, dead_letter`). Every exit is guarded; a missing repo, a full watch list or any
   exception degrades to "not armed" with a machine-readable reason. **The fire is never failed
   by a watch.** `settle_creator_watch` (NEW) is the ONE post-enqueue repair BOTH lanes run:
   `noop` (nothing armed) · `repointed` (genuine dedup — the armed id is a zombie; the watch
   moves onto the AUTHORITATIVE id) · `dropped` (masquerade — F1 below) · `kept` (the armed id
   IS the live delivery). It decides on the substrate's REPORTED `dedup_arm`, never on `queued`.
   Never raises; an internal failure degrades to `kept`.
2. `daemon/services/instance_messaging.py` + `daemon/manager.py` — an additive, keyword-only
   `work_id` parameter on `enqueue_message_job` (both signatures). The caller pre-generates the
   uuid4, so the SAME id lands on BOTH `Task.work_id` and `JobItem.job_id`. Default `None` ⇒
   byte-identical behaviour for every existing caller. **F1:** `AsyncMessageResult`
   (`daemon/services/messaging_types.py`) gained two additive fields with defaults —
   `dedup_arm` (`"genuine"` | `"masquerade"`, set ONLY when the dedup compensation actually
   ran, i.e. after the deferred-path reset) and `dedup_job_cancelled` — populated at the
   `enqueue_message_job` return only.
3. `daemon/sources/adapters/scheduler.py` — TWO call sites with the same shape **arm →
   enqueue(work_id=) → settle**: the direct lane (`arm :3518 < enqueue :3532 < settle :3558`
   at `49476f16a`) and the deferred lane (`arm :2582 < enqueue :2598 < settle :2617`). The arm
   precedes the enqueue because the dispatch-bus notification fires INSIDE `enqueue` (D7); the
   settle runs right after the enqueue returns, in its own never-raise try/except.

**F1 — the masquerade arm (leader adjudication, MEDIUM).** The substrate's idempotency dedup has
TWO arms (`classify_dedup_outcome`, `instance_messaging.py`):
- **genuine dedup** — the returned row is the pre-existing winner (`result.job_id != armed id`).
  The watch is **re-pointed** onto the authoritative id (the repair `job_create` performs). The
  compensation cancels only the phantom *Task/MQ* prelude — no JobItem is cancelled, so NO
  `cancelled` notify fires on this arm; the notify suppression is not involved.
- **masquerade** — the substrate re-inserted a fresh fallback JobItem carrying OUR mint and
  rewrote the key; `result.job_id == armed id` by construction, so the old re-point guard was
  false and the watch stayed keyed on the row the compensation then CANCELS. `cancel_job`
  **awaits** `notify_watchers(job_id, "cancelled")` inside the compensation — before the
  scheduler gets `result` back — so a post-enqueue drop alone could not stop the spurious
  `[JOB_EVENT]` that revived a COMPLETED creator for a phantom fire. Fix, two legs:
  (a) `JobQueueService.cancel_job(job_id, *, notify_watchers=True)` gates BOTH terminal notify
  sites on the flag (default byte-identical for every existing caller); the masquerade
  compensation passes `notify_watchers=False` — **the masquerade arm is the ONLY arm that
  suppresses the notify** — and only when the callable's signature accepts it (test doubles keep
  working); (b) the substrate reports `dedup_arm="masquerade"` and `settle_creator_watch` DROPS
  the row (keyed on the ARM, not on `dedup_job_cancelled` — an uncancellable fallback is still a
  phantom). The drop remains required after (a): the 300 s reconcile backstop would otherwise
  fire the zombie row. Disclosed under Known risks.

**F2 — the deferred lane (leader adjudication, MEDIUM).** `_defer_delivery` is reached exactly
when the creator's instance is busy and the mapping is a reuse lane (`_resolve_deferrable_target`
is reuse-only). D2 / D9 row 3 rule that a `reuse_instance` mapping RE-ARMED onto a different
instance IS watched, yet the deferral lane never armed — the watch was lost precisely when the
creator was busy. Fix (the leader's preferred option; no fence conflict found):
`_defer_delivery` now arms under the SAME identity gate, placed AFTER the audit row and the
scrub refusal point and IMMEDIATELY BEFORE the enqueue, passes `work_id=arming.job_id`, and
settles through the shared helper BEFORE the durable-evidence lookup. **Binding fences held:**
branch (B) coalescing is byte-unchanged — a fire with a live marker still returns before the
arm ⇒ no enqueue ⇒ NO arm, NO row (one watch per minted deferred JobItem); key generation,
metadata, audit-row-first ordering, scrub gate, durable-evidence/taskless guards are untouched.
A self-alarm via the deferral lane (creator == recipient) arms nothing (negative pin). D9 row 5
is amended accordingly (its earlier "creator == recipient" premise was false for re-armed
mappings — reviewer (b)).

**What is deliberately NOT watched** (stated, not silently decided):
- a schedule with **no creator** (API/REST-created — the REST sentinel is suppressed at
  capture) ⇒ nothing is armed, never a dangling watch;
- a **`reuse_instance` self-alarm** ⇒ nothing is armed, because the recipient IS the creator
  (the creator is the actor; a terminal event fired back into its own acting turn is a
  self-echo) — on BOTH lanes. The gate is the IDENTITY rule, not the mode — a `reuse_instance`
  schedule whose mapping was re-armed onto a different instance IS watched, on both lanes.

**The notice lane is unchanged.** `schedule_fire_notify` already delivers a fire notice carrying
`job_id=`/`message_id=` to a LIVE creator — so (1) of the commission was partly satisfied already
and was NOT rebuilt. What it never did was give the creator the OUTCOME. It still DROPS the
notice for a terminal/absent creator (DEC-1) — unchanged; the watch lane covers the outcome, the
notice lane does not resurrect a dead creator on every fire.

**Unchanged by this commission:** the firing path's wake timing, the deferral/coalescing lane's
WHEN, the wake-the-caller binding, the `schedule_executions` receipts, the `scheduler` metadata
contract, and every prompt artifact.

---

## What is UNTESTED

**Carried from v0.32.2 (still true):**
- **The PostgreSQL dialect of the `add_watch` upsert** — SQLite only.
- **No runtime wiring was exercised inside the original modules' own worktrees** — resolved by
  the merged-tree runs (tester: pins 15/15, pack PASS, neighbourhood 168, e2e 8).
- **The pins were GREEN only on the merged tree** (12F/3P on the bare pins branch by
  construction; base-discrimination pack FAIL 12F/3P exactly as predicted).
- **`uv.lock` consistency under a real `uv sync`** — fenced off (network); the `ensemble` entry
  is hand-edited, one line, verified to touch only that entry (both bumps).
- **`tests/test_api.py` (full file, run at the v0.32.3 gate):** 11 failed / 36 passed on the tip.
  The 11 are node-for-node IDENTICAL on the base tree `471d1c078` (12 there — the 12th is
  `test_health_check`, the version-literal red the bump clears; GREEN on the tip). 0 lane-caused;
  the 11 are a pre-existing client-fixture family (Known risks). Not investigated by this lane.

**Revision-bounce updates:**
- **The genuine/masquerade dedup interaction with a caller-supplied `work_id`:** F1-b now
  exercises the REAL `compensate_dedup_hit(masquerade=True)` → REAL `JobQueueService.cancel_job`
  → the real `notify_work_watchers` claim path over SQLite, and proves NO `[JOB_EVENT]` reaches
  the creator (then the settle removes the row). The genuine re-point is exercised against a
  real repository and by the call-site pins. **Still NOT run: the real substrate's
  terminal-fallback INSERT itself** — the masquerade is injected at the compensation boundary,
  not produced by a real idempotency collision inside `enqueue_message_job`; the end-to-end
  scheduler dedup arm on a running daemon remains unobserved.
- **Verdict-order assumption (integration seam).** `settle_creator_watch` evaluates the repoint
  leg (`dedup_arm == "genuine" or result.job_id != armed_id`) BEFORE the masquerade leg. Correct
  at this tree: the masquerade compensation rebinds the result's `job_id` onto the caller's own
  mint (`result.job_id == armed id`), so a masquerade never takes the ids-differ leg. A future
  substrate change breaking that disjointness would re-point onto a cancelled phantom; F1-a
  would still pass — the helper docstring is the only guard. No pin constructs a masquerade
  with a differing job_id.
- **Drop-failure path.** If `remove_watch` raises on the masquerade arm (the helper counts
  `drop_failed`, logs, returns "dropped" without raising), the row survives; the inline notify
  is suppressed but the 300 s reconcile backstop (`reconcile_held_watches_for_instance` fires
  any watch whose resolved work is terminal) may still deliver the phantom's `cancelled` event
  to the creator. Narrow (a just-written row's removal failing), best-effort, UNTESTED.
- **ACTIVE-branch notify gate unpinned.** `cancel_job`'s ACTIVE-with-alive-instance branch
  (`terminate_instance` → `notify_watchers`) honours `notify_watchers=False`, but only the
  default-True path is regression-covered; no dedicated False-side pin exists on that branch.
- **M-B isolation interplay (coder-disclosed; did not reproduce on the integration tree).** The
  coder saw the new F-pins go RED under the work_id-ignored mutation only in full-file runs. On
  the integration tree's full-file run exactly ONE pin was RED — the named
  `test_pin_work_id_lands_verbatim_on_task_and_jobitem` (1 failed / 22 passed). The named pin is
  the criterion; the interplay is recorded, not hidden.
- **Deferred-lane arm-vs-enqueue residual.** An exception from `enqueue_message_job` after the
  deferred arm leaves a watch row whose work never existed — the same D7 residual as the direct
  lane; the 300 s reconcile sweep retires it. Code-read only.

**Integration seams — what was actually exercised (merged tree `49476f16a`):**
- **arm-before-enqueue ordering on BOTH lanes** — line-ordered (`:2582 < :2598 < :2617`;
  `:3518 < :3532 < :3558`); the deferred-lane pins F2-a/b/c/d drive the real `_defer_delivery`.
- **the id-identity chain** (armed id ⇒ `Task.work_id` AND `JobItem.job_id`) — EXERCISED by an
  integrator probe and the pins (passthrough + default-mint pins).
- **the D1/D2 negatives against a real repository** — EXERCISED (no creator; creator == recipient;
  two fires ⇒ two rows) — now for both lanes.
- **the terminal-event delivery that REVIVES the creator** — EXERCISED by behavioural pin (d)
  (real CAS claim → real `notify_work_watchers` → real `enqueue_message` → COMPLETED→RUNNING).
- **the masquerade cancel no longer notifies** — EXERCISED by F1-b over the real chain (see the
  boundary caveat above).
- **NOT exercised: the live daemon path** (no live DB write, no `schedule_executions` write, no
  promote); **the 300 s reconcile-sweep backstop** (code-read only); **the arm-failure paths
  inside a real fire** (missing watcher repo, cap reached, FK refusal — covered by mock/real-DB
  matrices and the pins, never inside a real scheduler fire).

---

## Known risks

**Module-reported risks (aggregated, both releases):**
- `job_watchers.instance_id` keeps its FK to `instances` — a creator whose instance row is GONE
  (hard delete) yields `armed=False` / `exception:IntegrityError`; the fire is unaffected, but
  that creator is silently not watched. Instance deletion is soft by default; narrow.
- The arm-vs-enqueue ordering depends on the scheduler call sites — now TWO of them; the core
  module cannot enforce it. Merge order is load-bearing: slot 3 before slot 1 makes the `work_id`
  splat raise into the fire path; before slot 2 it makes the import fail.
- The core module's counters are module-local (no metrics sink) — now also `settle_*`,
  `drop_failed`, `drop_no_watcher_repo`; the WARNING is the observable signal for a cap hit.
- The PG dialect of the upsert is unexercised.
- The pins' pin (d) builds a real `InstanceManager` (context7 MCP warmup noise, a journal write
  inside the FAKE_HOME, a UNIQUE-constraint WARNING from the bootstrap re-seed). Noise only.

**Integration risks:**
- **The `reuse_instance` self-alarm lane is deliberately NOT watched** (D2 self-echo) — on both
  lanes. The single most important disclosure here: the Emperor's "same logic as a job" is
  honoured by the IDENTITY rule, not by watching the creator's own turn.
- **The watch is TERMINAL-ONLY** — narrower than `job_create(watch=True)`'s default (which also
  carries `in_progress` + four mid-flight QA events). The creator learns the outcome, not progress.
- **The soft cap (50) can stop arming** for a creator with a full watch list (fire unaffected);
  LOUD (WARNING + counter). Steady state is 1–3 rows (claimed+deleted at terminal).
- **A dedup hit re-points the watch on the GENUINE arm only; the MASQUERADE arm DROPS it (F1).**
  On the masquerade arm the fire itself fails non-consumingly (the scheduler's
  durable-evidence/taskless guards observe the cancelled Task; the schedule re-arms), so the
  creator gets NO event for that attempt — correct, since that attempt was a phantom.
- **The notify suppression is scoped by construction:** applied ONLY inside the masquerade
  compensation, which the substrate itself scopes to DIRECT slot keys
  (`is_scheduler_direct_slot_key`); every other `cancel_job` caller keeps the notify (default
  True; F1-c pins that the default path still notifies).
- **The deferred lane arms only when an enqueue happens** — coalesced fires (2+) arm nothing, so
  a creator whose fires all coalesce into a live delivery gets ONE event, for the minted
  JobItem (the leader's fence). A reader expecting one event per fire will see one per minted
  deferred JobItem.
- **The arm is fail-open:** a defect in the watch lane presents as "no `[JOB_EVENT]`", not as an
  error. Deliberate (the firing path must not change WHEN a wake is delivered).
- **Verdict-order assumption** (UNTESTED, above): repoint leg evaluated before the masquerade
  leg; correct at this tree, guarded only by the helper docstring.
- **Drop-failure → 300 s backstop may still deliver the phantom `cancelled`** (UNTESTED, above).
- **Release sequencing (resolved this time):** the v0.32.2 HANDOFF rode the feature ref only;
  this file is committed BEFORE the v0.32.3 bump/tag and rides `origin/latest`.
  `origin/latest` advanced `b8189cd79 → 49476f16a → (this HANDOFF) → (bump)` fast-forward.

**Pre-existing issues found and attributed (NOT lane-caused):**
- **20 pre-existing reds in `tests/job_queue/`** — proven base-caused: the SAME 20 node IDs fail
  on a clean `origin/latest@471d1c078` worktree (tester: 20 ≡ 20 node-for-node, in the documented
  standing quarantine families). The v0.32.2 handoff said 19 — corrected to 20 (identical on both
  trees); the identity is re-verified at the v0.32.3 gate.
- **`tests/test_api.py::test_health_check` was a base-red** (`'0.32.1' == '0.32.0'`) — cleared
  by the v0.32.2 bump and kept aligned by the v0.32.3 bump.
- **11 further `tests/test_api.py` base-reds** (instance create/get/list filters, project-id
  roundtrip, send-message success/not-found, global exception handler): identical on base
  `471d1c078` and tip with the auth fence (`ENSEMBLE_AUTH_ENABLED=false`) applied. Pre-existing;
  not investigated by this lane.
- **Three-way version drift at the base (reviewer (e)):** at `471d1c078` `pyproject.toml` and
  `uv.lock` read `0.32.0` while `daemon/__init__.py` read `0.32.1`; the v0.32.2 CHANGELOG
  credited the bump with only the `/health` assertion fix. The v0.32.2 bump aligned all four
  version sites (pyproject, `__init__`, uv.lock, the test literal); the v0.32.3 CHANGELOG entry
  carries this note.
- **POK `sched-new-instance-unscoped-fallthrough` is STALE** at this tree — the b3 PROJECT-HOLE
  FIX (`scheduler.py`) closed the unscoped fall-through. Needs superseding (POK curation is not
  mine).
- **The central polling/event core has no watch-arming primitive** — reported upward per the
  standing directive; the arming is two same-shaped named call sites, so the later core migration
  is a re-point, not a rewrite.
- **The v0.32.1 tag was cut LIGHTWEIGHT** (unlike v0.32.0/v0.31.68). v0.32.2 was cut annotated;
  v0.32.3 is cut annotated.


### Census addendum (2026-12-01, post-stage) — the release-payload ANTI-DRIFT CENSUS red this tree CARRIES

**(a) The red, and why it is NOT lane-caused.** v0.32.3's tree carries a RED in the release-payload
anti-drift census `tests/test_executor_family_payload.sh` (103 passed / 1 failed at this tip):

```
✗ no scripts/upgrade/ file is missing from the family list
  expected: (empty)
  actual:   scripts/upgrade/boot_smoke.sh scripts/upgrade/pointer-alias-repair.sh
```

Derived with the test's OWN function + loop: `FAMILY_PATHS` is materialised by
`executor_family_paths()` (the test's `:92` assignment) and the anti-drift assert at `:148-160`
walks `ls scripts/upgrade/` against it. At `7f165db8e` the family holds **17 entries, 12 of them
under `scripts/upgrade/`**, while the directory holds **14 files** ⇒ 2 unlisted:
`scripts/upgrade/boot_smoke.sh` (added `d3051ad89`, 2026-11-19) and
`scripts/upgrade/pointer-alias-repair.sh` (added `2e36aaa70`, 2026-11-23). The census's INPUTS —
the test file, `scripts/upgrade/` and `daemon/tools/upgrade_journal.py` — are **BYTE-IDENTICAL**
between base `471d1c078` and tip `7f165db8e` (0 diff lines), so the red is pre-existing and
base-identical, NOT lane-caused. Neither file SHIPS in the payload (the staged v0.32.3 carries
exactly the 12 family `upgrade/*` files; the manifest's `scripts_manifest` lists neither), and
this red is NOT part of the lane's 20≡20 `tests/job_queue/` base-red set — it is a shell test
outside those directories.

**(b) The ceremony does not run it.** `promote.sh`'s gates are HEALTH-ONLY: the health ladder
(`:21-24` — livez ≤180 s → readyz ≤120 s → version verify → adaptive soak), the live-target F2
gate (`:132-134`, `--f2-verified-closed`), and the arm-time scripts-dir provenance guard (the
executor-start stamp echo at `:208`; the daemon-side guard reads `<scripts_dir>/lib.sh` at ARM
time). `stage.sh`'s stamp-coverage gate (`stage.sh:1026` `executor_family_verify_stamp_coverage`
→ the refusal at `:1037`) checks the OPPOSITE direction — family ⊆ the scripts-pin commit, not
`scripts/upgrade/` ⊆ family. A non-comment grep across `promote.sh`, `stage.sh`, `lib.sh`,
`rollback.sh`, `restart.sh`, `adopt-unit.sh`, `status.sh`, `executor_family.sh`,
`_build_frontend.sh` and `scripts/stop-ensemble.sh` finds **ZERO** test invocations ⇒ the red
SHIPS PAST the ceremony; it does not fail closed.

**(c) Ownership — NAMED, NOT FIXED HERE.** A separate lane (`63dbdad1` — disk fence + detector)
is re-deriving the cause (stale expectation vs real drift). This lane changed no executor script,
no family list and no test; it only documents the red. (The sha `63dbdad1` does not resolve as an
object in this repository after a full `git fetch --all --prune` — the lane lives outside this
tree's refs.)

---

## How to verify

All commands run from the merged tree with the hermetic fence (per-variable env scrub — **never**
`env -u POSTGRES_*`, bash does not glob env names — a `mktemp` FAKE_HOME for TESTS ONLY, and
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned). The worktree has no `.venv`; the pack's
`daemon.__file__` guard proves the tree under test.

**Gate evidence at the bump commit `5093d6e72` (sonic-developer, 2026-12-01 21:10–21:24Z; from
the integration worktree unless stated; `daemon.__file__` verified under the tree under test):**

| Gate | Result |
|---|---|
| pins `tests/unit/services/test_schedule_fire_watch.py` | **23 passed** (15 original + 8 revision) |
| acceptance pack `sched_fire_watch_acceptance.sh` | **RESULT: PASS**, rc=0, 23 passed |
| scheduler neighbourhood (5 files) | **168 passed** |
| `tests/integration/test_scheduled_tasks_e2e.py` | **8 passed** |
| `tests/unit/test_scheduler_deferred_delivery_pin.py` SOLO | **31 passed** (195 s) |
| `tests/job_queue/` FULL dir, tip (detached gate worktree, under `proc`, 681 s) | 20 failed / 2287 passed / 38 skipped / 3 deselected |
| `tests/job_queue/` — the 10 failing files on BASE `471d1c078` | 20 failed — **node-for-node IDENTICAL to the tip's 20** ⇒ 0 lane-caused |
| `tests/test_api.py` full, tip vs base | 11 vs 12 — tip = base minus `test_health_check` ⇒ 0 lane-caused |
| mutations (each reverted with `git checkout -- <file>`; tree clean after each) | M-A arm→never: **12 RED** (F1-a/b/d, F2-a/d + arming pins) · M-B work_id ignored: **1 RED** (the named passthrough pin) · M-F1-drop: **2 RED** (F1-a, F1-b) · M-F1-notify: **1 RED** (F1-b) · M-F2 deferred arm removed: **3 RED** (F2-a, F2-d, F1-d) |

```bash
cd /home/nea/ensemble-src-wt-sched-fire-watch
V=/home/nea/ensemble-src/.venv/bin/python
FENCE="env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev ENSEMBLE_AUTH_ENABLED=false ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 HOME=$(mktemp -d) PYTHONPATH=$PWD"

# 1 — the pins (15 original + 8 revision-bounce = 23 nodes)
$FENCE timeout 600 $V -m pytest tests/unit/services/test_schedule_fire_watch.py -q --tb=short
#    EXPECTED: 23 passed

# 2 — the registered acceptance pack (.agents/tester/PACKS.md: sched_fire_watch_acceptance)
$FENCE PYTHON_BIN=$V timeout 600 bash tests/packs/sched_fire_watch_acceptance.sh
#    EXPECTED: "RESULT: PASS", rc=0, 23 passed

# 3 — the scheduler neighbourhood (wake-timing regression) + e2e + the deferred-pin file SOLO
$FENCE timeout 900 $V -m pytest tests/unit/services/test_schedule_fire_notify.py \
  tests/test_scheduler_adapter.py tests/test_scheduler_instance_mode.py \
  tests/unit/sources/test_scheduler_stamp_key.py tests/test_message_job_bridge.py -q --tb=short
#    EXPECTED: 168 passed
$FENCE timeout 600 $V -m pytest tests/integration/test_scheduled_tasks_e2e.py -q -m "integration or not integration"
#    EXPECTED: 8 passed
$FENCE timeout 600 $V -m pytest tests/unit/test_scheduler_deferred_delivery_pin.py -q --tb=short
#    EXPECTED: 31 passed — SINGLE FILE ONLY (standing quarantine in multi-file runs)

# 4 — the pre-existing base-red identity (20 job_queue reds are BASE-caused)
$FENCE timeout 1800 $V -m pytest tests/job_queue/ -q --tb=line -rf -p no:cacheprovider 2>&1 | grep -E "^FAILED" | sort > /tmp/sfw-tip-reds.txt
#    EXPECTED: 20 lines, node-for-node identical to the base list below (~11–12 min; run under proc)
cd /home/nea/ensemble-src-wt-sfw-base   # detached at 471d1c078 — do not move it
$FENCE PYTHONPATH=$PWD timeout 900 $V -m pytest tests/job_queue/test_event_driven_completion.py \
  tests/job_queue/test_f1_killswitch_tz_matrix.py tests/job_queue/test_in_progress_guard.py \
  tests/job_queue/test_instance_lifecycle_events.py tests/job_queue/test_job_answer_tool.py \
  tests/job_queue/test_job_feedback_observer.py tests/job_queue/test_jober_watch_integration.py \
  tests/job_queue/test_n8_hot_path_pin.py tests/job_queue/test_terminal_write_census.py \
  tests/job_queue/test_watcher_repository_concurrent.py -q --tb=line -rf -p no:cacheprovider 2>&1 | grep -E "^FAILED" | sort > /tmp/sfw-base-reds.txt
#    EXPECTED: 20 lines, IDENTICAL to /tmp/sfw-tip-reds.txt  ⇒ 0 lane-caused reds

# 5 — the release evidence (read the REMOTE — never rev-parse HEAD from a possibly-stale worktree)
git fetch origin latest
git rev-parse origin/latest
#    EXPECTED: this file's final commit (the gate-evidence amend); its parent is the
#              "! New version 0.32.3" bump commit 5093d6e72:
git log --oneline -4 origin/latest
#    EXPECTED: docs(handoff) amend · 5093d6e72 ! New version 0.32.3 · 2d259573b docs(handoff) refresh · 49476f16a merge(...)
git log -1 --format=%H origin/latest -- .agents/shared/planning/sonic-team/sched-fire-watch/HANDOFF.md
#    EXPECTED: == origin/latest (this file rides latest at the tip)
git ls-remote --tags origin refs/tags/v0.32.3 refs/tags/v0.32.3^{}
#    EXPECTED: BOTH an annotated object AND its peeled ref; the peeled ref == origin/latest
git ls-remote --tags origin refs/tags/v0.32.2 refs/tags/v0.32.2^{}
#    EXPECTED: UNCHANGED — bad493e81… (annotated) / b8189cd79… (peeled). Never re-cut.
#    Staged artifact: see sonic-developer's report (pending when this file was committed).

# 6 — mutation checks (each must turn its NAMED pin RED; revert with `git checkout -- <file>`,
#     NEVER `git stash`; `git status` must be clean before anything is tagged)
#   M-A  arm_creator_watch → always not-armed           ⇒ RED: F1-a, F1-b, F1-d, F2-a, F2-d + the arming pins
#   M-B  enqueue ignores work_id                        ⇒ RED: test_pin_work_id_lands_verbatim
#   M-F1-drop   remove the masquerade drop in settle    ⇒ RED: F1-a (+ F1-b's settle leg)
#   M-F1-notify force notify_watchers=True in the
#                masquerade compensation                 ⇒ RED: F1-b (the spurious 'cancelled' reached the creator)
#   M-F2 remove the deferred arm                        ⇒ RED: F2-a (+ F1-d, F2-d)
```

---

## Bash-raises used

**none.** No `bash` raise was consumed from sonic-leader for either release or the revision
bounce. Every command stayed inside the 600 s default budget; the legs that exceed a few
seconds — the `tests/job_queue/` identity run (~11–12 min), the FE build, the stage — run under
`proc` (background), never as a blocking bash call. (v0.32.2 half, verbatim: the longest single
foreground command was 229 s, the scheduler neighbourhood; ceilings above 600 s on three calls
were ceilings, not runtimes.)

---

## Complexity self-assessment

**`medium`** — the band assessed at plan-open, unchanged by the merges. No handover was raised;
no override applies.

The investigation was the heavy part and was completed before any dispatch: every decision
(D1–D9) is settled against named code at `origin/latest@471d1c078`, and the plan set records the
file:line receipts, the history check and the decision rationale.

The implementation delta is bounded — one NEW module plus three focused edits, a pin file, a
pack, and a 5-file version bump — with four disjoint file sets, so the parallel merges were
conflict-free by construction. The revision bounce (`sfw-fix-f1-f2`) stayed `low`–`medium`: every
change is additive (a keyword-only default-True flag, two defaulted result fields, one helper),
the two call sites share the one settle, and the heavy part — finding that the phantom cancel
AWAITS its watcher notify inside `enqueue_message_job` — was seam analysis done at brief time,
not implementation complexity. Its coder reported `medium` as briefed and flagged no concern.

It is not `low` because it touches hot shared services (`instance_messaging.py`,
`job_queue_service.py`), the fenced scheduler adapter, introduces a public API and a
`cancel_job` keyword, and because the delivery must survive a creator that is terminal, PAUSED,
absent, at-cap, and racing the arm on two lanes. It is not `high` because the contracts were
pinned up-front (I-1/I-2/I-3), the fences are precise and provably respected (every fenced
region verified byte-identical to base), and the seams were re-verified on the merged tree
rather than taken on the coder's word.

**Per-module complexity as reported:** `watch-id-passthrough` low · `fire-watch-core` low ·
`fire-watch-call-site` low · `pins` medium · `sfw-fix-f1-f2` medium · `release-prep` low. No
module flagged a complexity concern; no module was dropped.
