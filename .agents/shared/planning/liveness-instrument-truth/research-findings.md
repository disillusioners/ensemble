# Research Findings — Liveness Instrument Truth

**Ledger of verified citations.** Every entry below was re-verified by the plan author at
`HEAD = 3b71dd0c31916850358e20497b10436b45dbb2ea` (`origin/latest`; the plan's original base was
`5cc5912f7`), worktree `/home/nea/ensemble-src-wt-liveness-truth`,
branch `fix/liveness-instrument-truth` (porcelain clean at plan time — the planning dir is the only
untracked artifact).

**Authority rule for this lane:** this file is the ONE authoritative copy of the citation ledger.
The phase files CITE it (`research-findings.md §<module>`) and never restate a line range inline
for the same fact. Every invariant that spans phases resolves to exactly one authoritative copy
here; siblings cite, never restate.

**Method.** Re-verification was performed with `sed -n 'A,Bp'`, `grep -n`, `git show <sha>:<path>`
and `git log --all -S<token> -- <path>` against the worktree at the frozen HEAD. Dossier lines that
were re-read are marked `VERIFIED`; dossier lines accepted on the explorers' four-way verification
without re-read are marked `CITED`. **Scope correction (N10):** the header's blanket "Every entry
below was re-verified" is narrowed — only `VERIFIED` rows were re-read in this pass; `CITED` rows
were carried forward from the explorers' four-way verification WITHOUT a fresh re-read. Nothing in
this ledger is inferred from prose.

---

## 1. Corrections to the caller's citations

The caller's dossier carried nine corrections it asked to be recorded. All nine are **confirmed**
by direct re-read. Three further corrections and four ADDITIONS were found by the plan author and
are recorded below (marked **AUTHOR CORRECTION** / **AUTHOR ADDITION**) — each one changes a design
decision, so they are carried into the plan body, never dropped.

### 1.1 Confirmed caller corrections

| # | Caller's correction | Verification | Result |
|---|---|---|---|
| C1 | `reconcile_turn_mirror`'s drift flag is `:3386-3389`, not `:3303-3326` | `grep -n "instance_running_without_inflight_task" daemon/repositories/task/repository.py` → **3386** (the `drift_flags[...] = {` assignment). The DEBUG log call is at **:3402-3407** (`logger.debug("Turn mirror drift: instance %s is running without in-flight tasks ...")` at **3403**). | CONFIRMED |
| C2 | `message_queue` has `enqueued_at`, not `created_at` | `daemon/repositories/message_queue/models.py` — `enqueued_at` :83, `processing_started_at` :86, `last_activity_at` :87, `processing_task_id` :92, `instance_id` :61, `MessageStatus` :44-49. | CONFIRMED |
| C3 | The watchdog reads NO `last_activity_at` | Full-file read of `daemon/services/waiting_children_watchdog.py` (2939 lines) — no `last_activity_at` reference in the watchdog. Its W-B gate reads `child_has_recent_heartbeat` (`:1745`), whose SQL has **no task-status filter**. | CONFIRMED |
| C4 | Wedge stats: `notices_enqueued` :2180 is **hang-pass only**; the wedge counter `:2739` is **unsurfaced** | `:2180` `stats["notices_enqueued"] += 1` sits inside the hang-notice loop. `:2739` `self._wedge_notices_enqueued_total += 1` sits inside the wedge-notice block; the field is never read by the loop-log gate at `:2913`. | CONFIRMED |
| C5 | The watchdog has **no park-reason awareness** | No read of any park-reason / gate-driven-vs-watchdog-driven discriminator exists in the file. A gate-driven park and a watchdog-driven park are indistinguishable to the watchdog. | CONFIRMED |
| C6 | `SESSION_IDLE_BY_DESIGN` is a **classification code**, not a config flag | `grep -rn "SESSION_IDLE_BY_DESIGN" --include=*.py --include=*.md --include=*.yaml` over the whole tree → **0 hits**. No env var, no settings key, no constant. | CONFIRMED |
| C7 | `instances` has **no** `internal_report` table, **no** `completed_at`, **no** `error` column | `daemon/repositories/instance/models.py` — `InstanceStatus` :20-31 (IDLE, RUNNING, WAITING, PAUSED, COMPLETED, ERROR, TERMINATED, QUEUED, WAITING_CHILDREN, FAILED). The "internal report" is a `message_queue.source` **prefix** (`daemon/services/child_reports.py:5606-5616`); the durable row lands in `report_injections` (`daemon/repositories/report_injection/models.py:124`, `state` :109-121). | CONFIRMED |
| C8 | Canonical `TERMINAL_INSTANCE_STATUSES` exists at `daemon/constants.py:1061` | `daemon/constants.py:1061-1066` — `frozenset({"completed", "terminated", "error", "failed"})`. Six private copies exist (incl. `daemon/services/job_feedback_observer.py:111-117`); the canonical one is the import target. | CONFIRMED |
| C9 | Watchdog config knobs at `:2619` / `:2629` / `:2643` | `daemon/config.py` — `waiting_children_watchdog_enabled` (default `True`) at **:2619**; `waiting_children_watchdog_interval_seconds` (default `3600`) at **:2629**; `waiting_children_watchdog_hang_threshold_seconds` (default `3600`) at **:2643**. | CONFIRMED |

### 1.2 Author corrections (found by re-read; each changes a design decision)

**AC-1 — the A1 removal commit is `5f28bd29b`, and it was a bulk "retire proven-dead" pass.**
`git log --all -S'list_live_delivery_tasks_for_instance' -- daemon/repositories/task/repository.py`
returns exactly two commits: `93da27b29` (the ADD, 2026-11-22 17:38:50, "fix(wc-watchdog): suppress
false wedge notices via a tri-state wake-source gate") and **`5f28bd29b`** (the REMOVE, 2026-11-23
20:42:14, "fix: surface-first doctrine (retire proven-dead by default, surface rest)"). `5f28bd29b`
rewrote `daemon/repositories/task/repository.py` by +292/−? lines together with
`daemon/services/auto_continue_boot_pass.py` and `tests/unit/services/test_boot_orphan_sweep.py`.
*Design impact:* the watchdog's Leg-1 duck-type was written against a method that a **later**
commit retired as "proven dead". The duck-type was never updated, so the removal silently converted
"probe failed" into "no evidence" (`False`). The restoration in P1 is therefore a **restore of the
exact `93da27b29` semantics**, not a fresh implementation — see §3.1.

**AC-2 — `_has_live_carrier_task` has THREE different fallbacks, not one.**
The caller's dossier described the carrier probe as "PROCESS_REPORT-only" but did not record its
fallback behaviour, which is load-bearing for D3:
- `daemon/services/waiting_children_watchdog.py:1143-1148` — repo present but **lacking**
  `list_live_process_report_carriers_for_instance` → returns **`True`** (the "silent no-op" comment
  says the opposite of what the code does; the code returns `True`).
- Same function, `:1130-1135` — **no repo at all** (neither `self._task_repository` nor
  `self._manager._task_repo`) → returns **`True`** (**NOT `False`**). The **docstring** (`:1120-1124`,
  the "``False`` … or no usable repo wired" clause) still claims `False` on this arm — the docstring
  is STALE and is the trap: the earlier reading of this AC trusted it.
- The probe **raises** (`:1153-1161`) → returns **`None`** (UNKNOWN) with a WARNING log.

*Design impact:* both "unwired" arms return `True` = "there IS a live carrier" ⇒
`_wedge_code_still_holds`'s `NO_LIVE_CARRIER` branch does **not** hold ⇒ the wedge backstop is
**SUPPRESSED**. At base the failure direction is therefore a **false NEGATIVE** (a wedged parent is
**NOT** noticed) — **not** "the notice may fire"; the fail-OPEN reading is the one the stale
docstring invited. D3 must normalize all three arms to UNKNOWN, and the **F2-F** base-RED leg is
re-derived from this truth: base "unwired ⇒ `True` ⇒ the backstop does **not** fire", head
"UNKNOWN ⇒ **no notice**" — the head-GREEN leg is unchanged, the base leg's *reason* is corrected.

**AC-3 — the watchdog Leg-5 tree scan is TREE-scoped and ADVISORY-INCLUSIVE; the gate is
ANCHOR-scoped and ADVISORY-EXCLUSIVE.**
Re-read of `daemon/services/waiting_children_watchdog.py:1588-1620` confirms the loop iterates
`self._repo.get_tree_ids_permanent(parent_id)` and calls
`repo.find_outstanding_commission_for_worker(worker_id)` per member.
`daemon/repositories/mission_record/repository.py:137-166` confirms that method filters
`worker_instance_id == X AND state == 'outstanding'` with **NO `advisory_backfill` filter**
(its own docstring :149-154 says "ROUTING must NOT use this method").
`daemon/repositories/mission_record/repository.py:401-452` confirms
`count_outstanding_commissions_for_anchor` filters `anchor_instance_id == X AND
state == 'outstanding' AND advisory_backfill IS FALSE` and spans **ALL epochs**.
*Design impact:* this is the concrete A2 divergence. The gate's reader is anchor-scoped,
non-advisory, cross-epoch; the watchdog's is tree-scoped, advisory-inclusive, and
commission-row-scoped. Converging them is a **semantic narrowing on two axes** (advisory exclusion,
epoch scope) and a **widening on one** (tree → anchor). §5.2 pins the coverage delta.

**AC-4 — `manager.count_outstanding_commissions` is MODE-AWARE; the raw facade is not.**
`daemon/manager.py:14553-14592` — the facade short-circuits on
`if not mission_records_enforce_enabled(): return 0` before delegating to
`_read_outstanding_commissions(self._engine, instance_id)`.
`daemon/services/mission_record_reads.py:239-290` — `count_outstanding_commissions(engine, …)`
has **no** mode check; it returns `MISSION_READ_UNKNOWN` (`-1`) on a read fault.
*Design impact:* the D2 shared predicate MUST be mode-aware or the root-completion gate's
behaviour changes in `dry`/`off` mode (the gate would start holding on commissions the mode ladder
has deliberately disarmed). The mode gate lives at
`daemon/services/mission_record_service.py:243` (`mission_records_enforce_enabled`) and is
**already imported** by `daemon/services/mission_record_reads.py:83` — so the shared predicate can be
mode-aware with **no manager dependency and no import cycle**.

### 1.3 Author additions (new facts the caller's dossier did not carry)

**AA-1 — `read_mission_anchor_instance_id` CANNOT resolve an instance → its anchor.**
`daemon/services/mission_record_reads.py:142-172` — the signature is
`read_mission_anchor_instance_id(engine, mission_id) -> str | None`; it takes a **MISSION ID**, not
an instance id. The instance-keyed reader is `read_open_mission(engine, anchor_instance_id)`
(`:100-122`), which is itself **anchor-keyed** (`find_open_epoch_by_anchor`). There is therefore
**no existing instance → anchor resolver** in the module.
*Design impact:* D2's "anchor-scoped" predicate needs an explicit, named anchor-resolution rule.
The plan finalizes it as: **identity first** (`instance_id` IS the anchor — the shape both existing
readers assume), and a documented tree-anchor fallback for the watchdog leg (§5.2, Risk R-4).

**AA-2 — the instance repository exposes its engine as `.engine` (NOT `._engine`).**
`daemon/repositories/instance/repository.py:397-399` — `def __init__(self, engine: Engine):
self.engine = engine`.
*Design impact:* `evaluate_mission_live` receives ONLY `instance_repository`
(`daemon/services/mission_live_guard.py:327-336`), and it has **twelve** production call sites across
seven files that this lane does **not** own (`child_reports.py:3606`,
`daemon/services/job_queue_service.py:668/907/1038/1269`,
`daemon/services/job_recovery_service.py:2809/3113/5209`,
`daemon/services/mission_strand_healer.py:1169`,
`daemon/services/stale_running_sweep.py:667`,
`daemon/services/waiting_children_watchdog.py:1304`,
`daemon/services/work_notifier.py:719`). The count is **twelve, per `phase3-plan.md` §10.4**
(the dossier's "eight" was a stale count). The witness-anchored recency for D4 must therefore be
derived **inside** `mission_live_guard` from `instance_repository.engine` — no caller signature
change, no unowned file touched. See §7 (P3).

**AA-3 — `evaluate_mission_live` has NO task/witness parameter today.**
`daemon/services/mission_live_guard.py:327-336` — the signature is
`(*, instance_repository, instance_id, bus_pending_count=None, timeout_seconds=…, skip_root=False, discount_instance_id=None)`.
The module docstring at `:113` and the helper docstring at `:584` describe a **historical** cycle-3
`task_engine` opt-in that is **not** in the current signature.
*Design impact:* adding a required parameter would break the **twelve** unowned call sites (AA-2).
Adding an **optional** one that defaults to the internally derived witness reader satisfies D4 with
zero unowned edits (§7, P3 task 3.2).

**AA-4 — `SANCTIONED_LANE_MARKERS` currently holds NINE tokens.**
`tests/unit/repositories/test_source_gc_repository.py:939` — the tuple's current members are
`"decision"`, `"memoir"`, `"group chat"`, `"compact-note"`, `"self-service-promote"`,
`"checkpoint-retention-lane"`, `"boot-recovery"`, `"tool-usage"`, `"central maintenance"`
(AST-counted per `phase3-plan.md` §10.5; the caller's dossier listed only a subset, and the earlier
"eight" was a stale count). The lane's new token must be **disjoint** from all of these (the
precedent comment at the `"checkpoint-retention-lane"` entry records the disjointness rule).

**AA-5 — the `test_source_gc_repository.py` PACKS row is an "EXTENDED registered file" row.**
`.agents/tester/PACKS.md` — the row's Scope cell reads "(EXTENDED registered file — the 4 two-way
pins A–D ride the EXISTING registration; house rule: extending a registered file owes NO new
script/row)". *Design impact:* P3's `SANCTIONED_LANE_MARKERS` tuple edit needs **no** new PACKS row.

**AA-6 — the P11 tree-level pin is an upstream-baseline RED (not lane-caused).**
`.agents/tester/PACKS.md` (the `test_source_gc_repository.py` row) — the status cell records
"⛔ 43/44 — 1 RED, BASE-ATTRIBUTED (pre-existing; NOT lane-caused)":
`TestP11BootNoBehaviorChange::test_the_frontend_ui_lane_drift_is_confined_to_the_allowlist_at_the_tree_level`
FAILS because the F-2 compensator diffs a FIXED base `858a85e31..HEAD` over `frontend/` and finds
58 offending hunks introduced upstream by `d3997ec3e` (`feat(fe): visibility gates on 6 ungated FE
pollers`) — already inside the lane's base range. *Design impact:* the P11 gate file's expected
result for this lane is **43 passed / 1 upstream-baseline failed**, and the plan must not treat that
one RED as a lane regression.

---

## 2. Module ledger — WATCHDOG

`daemon/services/waiting_children_watchdog.py` (2939 lines)

| Fact | Location | Verified |
|---|---|---|
| W-B gate doctrine docstring (tri-state; `None`=UNKNOWN ⇒ notice NOT emitted; "UNWIRED leg repository is NOT unknown — simply 'no evidence' (False)") | `:160-188` | VERIFIED |
| `WEDGE_REASON_PENDING_WATCHERS` / `NO_LIVE_CARRIER` / `QUEUED_REPORT` / `NON_TERMINAL_CHILDREN` | `:266-269` | VERIFIED |
| `WEDGE_SOURCE = "system:watchdog:wedge"` | `:229` | VERIFIED (`daemon/services/waiting_children_watchdog.py:229`) |
| Re-arm "cooldown 1800 s" — **NO such constant exists** in the watchdog (verified: `grep 1800` → 0 hits). Episode dedupe is **NO-TTL** (`:2626-2627`); re-arm happens by fingerprint change (`:2633-2636`), NOT on a timer and NOT on WC membership. The 1800 s claim is a hallucination. | `:194` | CITED — CORRECTED (N2) |
| `_wedge_notified` init | `:742` | CITED |
| `_wedge_notices_enqueued_total` init (the wedge counter P2-5 surfaces) | `:752` | VERIFIED |
| `_wedge_code_still_holds` — TRI-STATE; `None` ⇒ episode untouched | `:1009-1050` (the function ends at `:1050`, NOT `:1046`) | VERIFIED (N6 correction) |
| NO_LIVE_CARRIER branch: `_carrier = self._has_live_carrier_task(parent_id); if _carrier is None: return None; return not _carrier` | `:1035-1039` | VERIFIED |
| PENDING_WATCHERS branch returns `None` on `subjects_read_failed` | `:1029-1032` | VERIFIED |
| NON_TERMINAL_CHILDREN branch — never UNKNOWN (fail-closed children gate) | `:1045-1049` (the branch body; NO_LIVE_CARRIER branch `:1035-1039`; sole call site `:2814` exact) | VERIFIED (N6 correction) |
| ONLY call site of `_wedge_code_still_holds` | `:2814` (post-loop episode reconciliation `:2767-2856`) | CITED |
| `_has_live_carrier_task` — PROCESS_REPORT-only scope | `:1089-1170` | VERIFIED |
| ↳ repo lacks the method ⇒ **returns True** (AC-2) | `:1143-1148` | VERIFIED |
| ↳ no repo at all ⇒ **returns True** (AC-2) — the DOCSTRING (`:1120-1124`) claims `False`; the code (`:1130-1135`) returns `True` | `:1130-1135` | VERIFIED (the docstring is STALE) |
| ↳ probe raises ⇒ **returns None** + WARNING log | `:1153-1161` | VERIFIED |
| `_probe(probe, *args) -> (usable, value)` — closes coroutines, `usable=False` for a coroutine or `None` | `:1210-1230` | VERIFIED |
| `_has_legitimate_wake_source(parent_id, *, bus_pending_count=0) -> tuple[bool|None, str|None]` — 5 legs | `:1234-1353` | VERIFIED |
| Leg 1 `_leg_live_delivery_task` — duck-type `getattr(repo, "list_live_delivery_tasks_for_instance", None)`; **absent ⇒ returns False** | `:1357-1381` (duck-type `:1370-1374`) | VERIFIED |
| Leg 4 — `evaluate_mission_live(..., skip_root=True)` | `:1304` | VERIFIED |
| Leg 5 `_leg_unsettled_mission_commission` — tree scan + `find_outstanding_commission_for_worker` (AC-3) | `:1588-1620` | VERIFIED |
| `_has_recent_heartbeat` → single witness `child_has_recent_heartbeat` via `getattr`; **never** `has_live_graph_task` | `:1624-1775` (getattr `:1745`) | VERIFIED |
| Caller of the W-B gate (truthy ⇒ child live ⇒ suppress hang notice) | `:2001-2007` | CITED |
| `_hang_threshold_seconds` | `:2004` | CITED |
| `stats["notices_enqueued"] += 1` — **hang pass only** | `:2180` | VERIFIED |
| Loop-log gate | `:2913` | CITED |
| Wedge codes set (NO_LIVE_CARRIER **always** added) | `:2601-2624` | CITED |
| Wedge fingerprint dedup (suppression is invisible today) | `:2633-2636` | CITED |
| Wedge episode end | `:2625-2632` | CITED |
| Kill-switch **emission-only** (`WEDGE_NOTICE_EMISSION_KEY`) | `:2643-2644`; constant at `:264` region | VERIFIED |
| Wedge notice build / `enqueue_message` (source=`WEDGE_SOURCE`, priority=0, metadata `wedge_notice`/`wedge_reason`) / direct-notify backup | `:2650-2682` / `:2683-2694` | CITED |
| `self._wedge_notified[parent_id] = _fingerprint` | `:2738` | VERIFIED |
| `self._wedge_notices_enqueued_total += 1` — **read-only property `wedge_notices_enqueued` at `:821-830` (docstring `:1791-1793`); NOT surfaced in the tick-stats dict / loop log `:2913` before P2-5** | `:2739` | VERIFIED (N1 correction: the counter exists as a property; it just never reaches the tick stats / loop log — P2-5 surfaces it) |
| `WEDGE_NOTICE_EMISSION_KEY` docstring ("EMISSION ONLY … never detection, classification …") | `:264-269` region | VERIFIED |
| `list_waiting_children_parents` (enumeration) | `daemon/repositories/instance/repository.py:3863-3876` | CITED |
| **Engine self-health atomics** (the engine has **no** instance-liveness concept — `daemon/services/engine/engine.py`, a DIFFERENT file from `daemon/routers/engine.py`): `self._last_tick_monotonic` / `self._tick_count` inits | `daemon/services/engine/engine.py:85-86` | VERIFIED — **the cite `engine.py:80` in `architecture-recommendation.md` is STALE (that file is READ-ONLY for this lane)** |
| ↳ the same atomics as read by the health dict / stamped by the tick loop | `daemon/services/engine/engine.py:117-118` / `:140` | VERIFIED — **the cite `engine.py:109-124` in `architecture-recommendation.md` is STALE** |

---

## 3. Module ledger — TASK REPOSITORY

`daemon/repositories/task/repository.py`

| Fact | Location | Verified |
|---|---|---|
| `list_live_process_report_carriers_for_instance` — `task_type == PROCESS_REPORT AND status IN (PENDING, RUNNING)`; only production caller is the watchdog | `:2842-2882` | VERIFIED (def at 2842) |
| `child_has_recent_heartbeat` — SQL `EXISTS task WHERE instance_id=:id AND last_heartbeat_at IS NOT NULL AND last_heartbeat_at > :threshold` — **NO status filter** (COMPLETED/FAILED rows count) | `:2884-2980` (SQL `:2972-2978`) | VERIFIED |
| `child_has_recent_heartbeat` threshold is computed in Python (`now_utc_naive() - timedelta`) and bound as a parameter — SQL-dialect-portable | `:2967-2970` | VERIFIED |
| `reconcile_turn_mirror(work_id, connection=None) -> dict` | `:2919-2921` | VERIFIED |
| ↳ in-flight set = PENDING/RUNNING/PAUSED | `:2998-3002` | CITED |
| ↳ `FOR UPDATE` snapshot guards | `:3015-3016` | CITED |
| ↳ drift flag assignment `drift_flags["instance_running_without_inflight_task"]` | **`:3386-3389`** | VERIFIED |
| ↳ DEBUG log "Turn mirror drift: instance %s is running without in-flight tasks" | `:3402-3407` (call at **3403**) | VERIFIED |
| ↳ the DEBUG-not-WARNING rationale (pause→resume transient window) | `:3390-3401` | VERIFIED |
| ↳ **never** UPDATEs `instances` | whole method | VERIFIED |
| `list_live_delivery_tasks_for_instance` — **ABSENT at HEAD** | — | VERIFIED (0 hits in the module) |
| ↳ the exact semantics to restore (from `93da27b29:daemon/repositories/task/repository.py:2011-2057`) | see §3.1 | VERIFIED |
| `last_heartbeat_at` writers — claim (`:3683`), `update_heartbeat` (`:4322`, write `:4350`), `daemon/services/worker_pool.py:152` | — | CITED |
| `MessageQueue` is already imported in this module (cross-table witness read is possible) | `:56` | VERIFIED |

### 3.1 The `93da27b29` body to restore (verbatim contract)

`git show 93da27b29:daemon/repositories/task/repository.py` — method at **:2011-2057**:

```
def list_live_delivery_tasks_for_instance(self, instance_id: str) -> list[Task]:
    """Return every live Task row for ``instance_id`` — ANY kind. …"""
    with SQLModelSession(self.engine) as db_session:
        stmt = (
            select(Task)
            .where(Task.instance_id == instance_id)
            .where(Task.status.in_([TaskStatus.PENDING.value, TaskStatus.RUNNING.value]))
            .order_by(col(Task.created_at).desc())
        )
        return list(db_session.exec(stmt))
```

Restoration contract (binding): **status IN ('pending','running')**, **ANY `task_type`**,
ordered by `created_at` DESC, `SQLModelSession(self.engine)`. PAUSED is explicitly NOT live
("a paused task row cannot deliver on its own"). The `93da27b29` docstring names anomaly
`a370b036` (four false wedge notices on root `77ddcb9f`, 2026-11-21→22) as the motivating class —
that citation MUST survive into the restored docstring so the regression class stays named.

---

## 4. Module ledger — CHILD_REPORTS / MISSION_RECORD / MISSION_RECORD_READS

| Fact | Location | Verified |
|---|---|---|
| `_root_completion_gate` signature → `(allowed, block_reason, declared_wait_outstanding)` | `:3437-3441` / `:3479-3485` | CITED |
| ↳ **mission count leg** — the call site (`:3555-3559`, **byte-identical after this lane**); the **D2 swap site** is INSIDE the helper `_count_outstanding_mission_commissions` at `:3395-3435` (the `getattr(self._manager, "count_outstanding_commissions", None)` delegation block — a second fail-open duck-type of the A1 class). The helper has exactly one caller (`:3555`), so the swap leaves no dead code. | `:3555-3559` (call site) · `:3395-3435` (swap site) | VERIFIED |
| ↳ sole production caller in `_process_child_completion_and_notify_parent` (def `:3725`) | `:6708-6710` | CITED |
| ↳ fail-open wrap | `:6711-6729` | CITED |
| ↳ downgrade COMPLETED→WAITING_CHILDREN (+SSE) | `:6740-6759`, `:6768-6773` | CITED |
| `_count_outstanding_mission_commissions` — the delegation block `getattr(self._manager, "count_outstanding_commissions", None)` → manager facade `count_outstanding_commissions` → `mission_record_reads.py:278` → repo `:401`; `MISSION_READ_UNKNOWN = -1` ⇒ proceed (fail-open). **This block is the D2 swap site** (O-6 ruling). | `:3395-3435` (helper + delegation block) | VERIFIED |
| `MISSION_READ_UNKNOWN = -1` | `daemon/services/mission_record_reads.py:93` | VERIFIED |
| `count_outstanding_commissions(engine, anchor_instance_id)` — mode-agnostic; returns `-1` on read fault | `daemon/services/mission_record_reads.py:239-290` | VERIFIED |
| `mission_records_enforce_enabled()` — the mode ladder's single gate | `daemon/services/mission_record_service.py:243` | VERIFIED |
| ↳ **already imported** by `mission_record_reads.py` | `daemon/services/mission_record_reads.py:83` | VERIFIED (AC-4) |
| `read_open_mission(engine, anchor_instance_id)` — anchor-keyed open-epoch reader | `daemon/services/mission_record_reads.py:100-122` | VERIFIED (AA-1) |
| `read_mission_anchor_instance_id(engine, mission_id)` — takes a MISSION id | `daemon/services/mission_record_reads.py:142-172` | VERIFIED (AA-1) |
| `count_outstanding_commissions_for_anchor(anchor_instance_id, *, include_advisory=False, session=None)` — anchor-scoped, cross-epoch, `advisory_backfill IS FALSE` unless asked | `daemon/repositories/mission_record/repository.py:401-452` | VERIFIED |
| `find_outstanding_commission_for_worker(worker_instance_id, *, session=None)` — **no advisory filter**; docstring says routing must NOT use it | `daemon/repositories/mission_record/repository.py:137-166` | VERIFIED (AC-3) |
| `find_routing_commission_for_worker` (advisory excluded) — the routing reader | `daemon/repositories/mission_record/repository.py:168` | CITED |
| `find_outstanding_commissions` (census) — RDRS lane 7 caller | `:204+` | CITED |
| `transition_commission_state(commission_id, to_state, *, abandon_reason=None, session=None) -> bool` — only from `outstanding`; `True` iff rowcount == 1; stamps `resolved_at` | `:724-771` | CITED |
| `CommissionState` / `worker_instance_id` / `advisory_backfill` / `lane` | `daemon/repositories/mission_record/models.py:165-168 / 449-452 / 477 / 140-145` | CITED |
| Mission-record migration (read-only helpers need NO migration) | `daemon/migrations/versions/20261025_122631_*.sql` | CITED |
| B1 revive-wedge owned sites — prefix guard / CAS / mint | `:5250-5303` / `:5517-5536` / `:5932-6003` | CITED |
| the **six gate legs** of `_root_completion_gate` — bus `:3502-3504` · mission `:3555-3559` · tree-liveness `:3603-3618` · pending_count `:3632-3640` · **obligations (the gate's "LEG 6", subtree-scoped, FAIL-CLOSED) `:3646-3712`** (comment entry at `:3646`, count read `:3684-3688`, RETURN block `:3707-3712`) · freshness `:3714-3720` (DEADLOCK-GUARD comment `:3714-3719` + `return await self._gate_wedge_resolver(session, instance_id)` at `:3720`) | `daemon/services/child_reports.py` | VERIFIED (Architect **P-1** — the prior D2-12 parity map covered **5 of 6** legs and mis-mapped one; the **Round-2 corrected ranges** are re-verified in §10.1) |
| the watchdog's **Leg 3** is **parent-only** — `_leg_open_report_obligation(parent_id)` → `has_open_obligation_for_parent` (⇒ **no** counterpart for the gate's obligations leg ⇒ residual **R-14**) | `daemon/services/waiting_children_watchdog.py:1568-1584` | VERIFIED (Architect Appendix A) |
| `internal_report` = `message_queue.source` prefix; durable row = `report_injections` | `daemon/services/child_reports.py:5606-5616`; `daemon/repositories/report_injection/models.py:124`, `:109-121` | CITED (C7) |
| Revive enqueue stamp `instance.last_activity_at = now_utc_naive()` | `daemon/services/instance_messaging.py:3090-3093` | VERIFIED |

---

## 5. Module ledger — MISSION_LIVE_GUARD / STALE_RUNNING_SWEEP / REPORT_DELIVERY_RECOVERY / MANAGER / INSTANCE

| Fact | Location | Verified |
|---|---|---|
| `MissionLiveVerdict` — **FIVE** fields: `(live, reason, error=False, timed_out=False, member_task_hold=False)`; `member_task_hold` is consumed by `stale_running_sweep.py:1012/:1019` and `mission_strand_healer.py:1200` | `daemon/services/mission_live_guard.py:255-259` (the dossier's `:225-258`/four fields is off) | VERIFIED (per `phase3-plan.md` §10.1) |
| `MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS = 6*60*60` | `:221` | CITED |
| `evaluate_mission_live(*, instance_repository, instance_id, bus_pending_count=None, timeout_seconds=…, skip_root=False, discount_instance_id=None)` — **no task/witness param** | `:327-336` | VERIFIED (AA-3) |
| ↳ NEVER raises; tree-walk error ⇒ `live=False, error=True` (fail-open) | `:424-439` | CITED |
| ↳ member-alive probe error ⇒ HOLD (`live=True, error=True`) | docstring `:408-413` | CITED |
| ↳ decision tree `_evaluate_legs` — all-terminal ⇒ False; non-terminal + anchor stale ≥6h ⇒ False/timed_out; non-terminal + fresh anchor ⇒ True; no anchor ⇒ True | `:779-794` | CITED |
| ↳ **zombie anchor = MAX `instances.last_activity_at` over NON-ROOT members** — `freshest_activity` init `:884-885`; read `:932`; root fallback — the **code** is at `:945-949` (`:346-353` is the DOCSTRING describing it) | — | VERIFIED |
| ↳ tree via `get_tree_ids_permanent` | `:829-831` | CITED |
| ↳ member-alive leg uses `task.started_at` / `created_at`; **never** `last_heartbeat_at` | `:443 / :475 / :538 / :670-671 / :723 / :738-739` | CITED |
| ↳ callers — `child_reports.py:3606`, `job_queue_service.py:668/907/1038/1269`, `job_recovery_service.py:2809/3113/5209`, `mission_strand_healer.py:1169`, `stale_running_sweep.py:667`, `watchdog:1304`, `work_notifier.py:719` | — | CITED (AA-2) |
| stale-sweep legs (ALL must hold): running; no non-terminal task (`_count_non_terminal_tasks` `:539`); no non-proven-terminal message; no open report injection; no fulfillable bus watcher; mission-live **not** live (`skip_root=True` `:656-673`); no pending question in tree; positive completion evidence + age bound | `daemon/services/stale_running_sweep.py` | VERIFIED (defs at `:539`, `:672`) |
| ↳ completion evidence = `task.completed_at` / `message_queue.completed_at` | `:322-332`, `:392-396`, `:1079-1083` | CITED |
| ↳ `DEFAULT_AGE_BOUND_SECONDS = 7200`; interval 300 s; batch 25 | `:181`, `:174`, `:184` | VERIFIED (181, 672) |
| ↳ **reads NO `last_activity_at` and NO `last_heartbeat_at`** | whole module | CITED |
| ↳ action = drives `child_reports._process_child_completion_and_notify_parent` | — | CITED |
| ↳ `_candidate_selection_statement()` (PG dialect wrap) | `:278` | VERIFIED |
| RDRS lane 7 `_run_mission_reconciliation_lane` | `daemon/services/report_delivery_recovery.py:2618` | VERIFIED |
| ↳ candidates `find_outstanding_commissions` via `getattr` | `:2638` | VERIFIED |
| ↳ lane kill-switch `lane_mission_reconciliation` | `:768`, `:854`, `:1205` | VERIFIED |
| ↳ `_abandon_commission` → `service.abandon_commission` | `:3582-3670` (service `:3621-3639`) | VERIFIED (def at 3582) |
| ↳ `_satisfy_commission_on_evidence` | `:3672` | VERIFIED |
| ↳ frozen reasons / counters | `:496-499` / `:626-629` | CITED |
| ↳ **NO re-evaluation hook after a commission is retired**; only parent wake = the stuck-wake lane's `enqueue_message` (wake-only primitive; auto-resumes WC→RUNNING) | `:1528` (docstring `:1494-1504`) | CITED |
| ↳ reconcile/re-enter hand-offs / WC orphan detector (detection only) | `:1647 / :2461 / :2580` / `:1826` | CITED |
| `manager.enqueue_message` is a facade → `InstanceMessagingService.enqueue_message` (mints the `process_message` task) | `daemon/manager.py:12239-12308` | CITED |
| **DEAD WRITE** — `self._instance_repository.update_instance(instance_id, status=InstanceStatus.ERROR.value)` inside `try: … except Exception: pass` | `daemon/manager.py:17086-17094` (call `:17088`, swallow `:17093-17094`) | VERIFIED |
| ↳ `update_instance` **does not exist** on the instance repository; the real methods are `update_status` / `transition_status_if` | `daemon/repositories/instance/repository.py:1894-1896` / `:1898-1933` | VERIFIED |
| ↳ `update_status(instance_id, status)` writes status + `updated_at` only | `:1894-1896` | CITED |
| ↳ `transition_status_if(instance_id, new_status, allowed_from)` — the CAS alternative | `:1898-1933` | CITED |
| `has_live_graph_task(instance_id) -> bool` — **per-process** in-memory `_graph_tasks`; MUST NOT raise | `daemon/manager.py:7384` (body `:7425-7427`) | VERIFIED |
| `InstanceStatus` enum | `daemon/repositories/instance/models.py:20-31` | CITED |
| `TERMINAL_INSTANCE_STATUSES` (canonical) | `daemon/constants.py:1061-1066` | VERIFIED (C8) |
| `_liveness_for` → `_STATUS_CANONICAL_MAP` — **DO NOT TOUCH** | `daemon/tools/instance_read.py:293-303` (`:303` = the `return` line; `:304` is blank); `daemon/services/work_status.py:67` | CITED |
| `_is_user_facing_root(*, parent_id, source_type)` — fail-closed on both halves | `daemon/tools/instance.py:3483` (the `def`); the fail-closed membership test `isinstance(source_type, str) and source_type in CHAT_SOURCE_TYPES_FOR_ROOT` at `:3514` | VERIFIED |
| `CHAT_SOURCE_TYPES_FOR_ROOT` | **`daemon/tools/instance.py:3480`** — **NOT** `daemon/repositories/instance/repository.py:1355` (that line is `CHAT_SOURCE_TYPES`) | VERIFIED (re-read 2026-11-28; Architect **P-6** correction) |
| `source_type` is **NOT a column** — it is `instance_metadata["source_type"]` (the JSONB column `metadata`), read as `(row.instance_metadata or {})` | `daemon/repositories/instance/models.py:64-67`; the SQL read at `daemon/repositories/instance/repository.py:578-582` (`jsonb_extract_path_text(Instance.instance_metadata, "source_type")`) | VERIFIED (re-read 2026-11-28; Architect **P-5** correction) |
| `instance_repository.get` returns an **ORM `Instance`** — the row is `row.status`, **NOT** `row["status"]` | `daemon/repositories/instance/repository.py:650` (`def get(self, instance_id: str) -> Instance \| None`) | VERIFIED (re-read 2026-11-28; Architect **P-5** correction; N5 — `def` is at `:650`, the cite `:651` was off by one) |
| `transition_status_if(instance_id, new_status, allowed_from)` — atomic guarded transition; returns `None` if the row was **not found OR the precondition was not satisfied** ("no clobber of a concurrent terminal-state write") | `daemon/repositories/instance/repository.py:1898-1933` | VERIFIED (re-read 2026-11-28) |
| the central core's **dormancy truth table** — *"The shipped combination is `enabled=True` + `shadow_mode=True` + zero `USE_ENGINE` flags: **registered, observing, executing nothing**"* | `daemon/config.py:3431-3445` | VERIFIED (re-read 2026-11-28) |
| `last_activity_at` write sites | `manager.py:12692` (not `:12683`); `message_queue/repository.py:434,480,817,855,1066`; `child_reports.py:1952,4988,5036,5346,5533,6192` (base `:1510,4457,4505,4748,4914,5527` → NEW); `error_reporting.py:245`; `instance_messaging.py:3092`; `job_feedback_observer.py:3678,4556` | CITED (N7 — base→NEW re-derived; the overview's "stamped only at enqueue + turn end" claim is incomplete: there are 6 more writers in child_reports.py alone, plus manager.py and job_feedback_observer.py) |

---

## 6. Module ledger — NEVER-DISPATCHED (husk-owned, read-only here) & ERROR_REPORTING

| Fact | Location | Verified |
|---|---|---|
| `never_dispatched_evidence_expr() -> (no_messages, no_tasks)` — the SINGLE-HOMED (D-19) predicate; docstring names `filter_never_dispatched_ids` and `filter_without_any_evidence_ids` as its callers and names the twin in `child_reports._ghost_child_filter` as deliberately not re-pointed | `daemon/repositories/instance/repository.py:147-184` | VERIFIED |
| `filter_never_dispatched_ids(instance_ids) -> set[str]` — `idle ∧ version == 1 ∧ ¬∃msg ∧ ¬∃task`; bound by the lockstep pin `tests/unit/test_pause_never_dispatched_ghosts.py` | `daemon/repositories/instance/repository.py:1007-1107` | VERIFIED (def at 1007) |
| `_ghost_child_filter` (the twin copy) | `daemon/services/child_reports.py:3999` | CITED |
| Error-reporting **Seam E** — the ROOT skip: `parent_id = meta.parent_id` / `if not parent_id:` / `logger.debug("Instance %s has no parent, skipping error report")` | `daemon/services/error_reporting.py:505-508` | VERIFIED |
| Error-reporting parent `last_activity_at` write | `daemon/services/error_reporting.py:243-246` | CITED |

---

## 7. Sibling-lane fence inventory (symbols this lane MUST NOT fork)

### F-HUSK — `fix/never-dispatched-husk-recovery`
Worktree `/home/nea/ensemble-src-wt-husk-recovery`; **ZERO commits**; the plan set there is
uncommitted. Policy knob is the env var `ENSEMBLE_HUSK_RECOVERY_MODE` (default `observe`).

| Owned symbol | Location | This lane's obligation |
|---|---|---|
| `_ghost_child_filter` | `daemon/services/child_reports.py:3999` | do not fork, do not re-point |
| `filter_never_dispatched_ids` | `daemon/repositories/instance/repository.py:1007-1107` | **call** it, never re-implement the predicate |
| `never_dispatched_evidence_expr` (+ the NEW `never_dispatched_state_expr`) | `daemon/repositories/instance/repository.py:147-184` | **call** the factory, never fork the two `~exists` clauses |
| Gate 1 — the NEW read-only `TaskRepository.find_terminal_task_on_non_terminal_instances(limit)` + the lane-local class-4 classifier (FAILED-or-CANCELLED ⇒ terminalize-to-match; `completed` ⇒ observe-only) | `daemon/repositories/task/repository.py` (NEW method) + `daemon/services/husk_recovery.py` (lane-local classifier) | do not fork — `classify_stranded_running_instances` stays UNTOUCHED per the current husk plan |
| Seam E — the root skip | `daemon/services/error_reporting.py:505-508` | **DO NOT TOUCH** |
| D2.5 — `_liveness_for` vocabulary | `daemon/tools/instance_read.py:293-303` (`:303` = the `return` line; `:304` is blank) | **untouched** |
| D7.9 — `SESSION_IDLE_BY_DESIGN` classification code | (no code site — a classification code) | see below |

**D7.9 semantics as the fence states them, verbatim:**
> SESSION_IDLE_BY_DESIGN is a CLASSIFICATION CODE (COMPLETED-latest ROOT ⇒ exempt; CHILD ⇒ COMPLETED_NOT_LANDED_CHILD; act only on FAILED/CANCELLED latest; NEVER re-dispatch). NO config flag of that name exists — our classifier must NOT mint one; it emits `policy_exempt: bool` derived structurally (husk Gate-0 order: intent stamp decides if present; absent ⇒ `_is_user_facing_root` `daemon/tools/instance.py:3483`) and cites the husk code in comments.

Verified: no `SESSION_IDLE_BY_DESIGN` symbol, env key or settings key exists anywhere in the tree
(§1.1 C6). This lane therefore emits a **structural** `policy_exempt` flag and a **reason token**
`completed_not_landed_child`, never a config knob.

### F-REVIVE — `fix/revive-wedge-terminalization` — LANDED at `b5c80cf95` via `88f30ab86`
The pin `c3eded04a` is REFUTED as the head: `c3eded04a` predates `5cc5912f7`, real merge-base
`d7c15d45f` (`git merge-base --is-ancestor 5cc5912f7 c3eded04a` rc=1). F-REVIVE **landed** on
`origin/latest` via merge `88f30ab86` (v0.31.65) with branch tip `b5c80cf95`; this lane is rebased
onto `origin/latest` (`3b71dd0c3`). Touches `daemon/services/child_reports.py` (+748/−70) and
`daemon/tools/system_log_tools.py` (+86/−7) among shared files — NOT `instance_messaging.py`.

| Owned site | OLD @`5cc5912f7` → NEW @`3b71dd0c3` (all `daemon/services/child_reports.py` unless noted) |
|---|---|
| `_OBLIGATION_TRIPLE_COLUMNS` `:122`→`:553` + `_is_obligation_triple_integrity_error` (`:560`); `_mint_guard_suppress_predicate` def **`:120`** (NEW, landed via `e2eaf3386`), call sites `:1849`/`:5252` | `:119-146` → `:550-577` |
| — | `:1705-1717` → `:2147-2159` |
| — | `:4029-4089` → `:4546-4606` |
| — | `:5245-5305` → `:5910-5970` |
| — | `:5557-5600` → `:6222-6265` |
| `_count_actionable_pending_tasks` (signature now `*, apply_recency: bool \| None = None`; callers wrapped `with _recency_call_site(True/False):` at `:4489`/`:5474`) | `:3596` → `:4038` |
| root-ladder own-queue `pending_count = sum(...)` | ~`:4298` → `:4828` |
| seam outcomes | `:4199-4204` → `:4716-4721` / `:4548-4572` → `:5079-5103` |
| prefix guard | `:4677-4705` → `:5250-5303` |
| CAS (COMPLETED write `:5520-5536`, `if rowcount==0` `:5537`) | `:4898-4917` → `:5517-5536` |
| mint | `:5267-5338` → `:5932-6003` |
| ~~(revive instance state transition `instance_messaging.py:2942-2953`)~~ | NOT in the F-REVIVE delta — the delta touches only `child_reports.py` + `system_log_tools.py` (N3) |
| enqueue stamp | `daemon/services/instance_messaging.py:3090-3093` (unchanged) |

**Routed, NOT taken:** R-C1 (`plan.md:785`) HANDS this lane the W-B liveness gate +
`mission_live_guard` + the frozen `last_activity_at`. **R-C4** (60 s recency starved-but-live) and
**R-C5** (other-system wakes count at both sites) are **routed follow-ups — note, do not take.**
This lane's D4 changes the *recency anchor*; it must NOT introduce a 60 s starvation threshold and
must NOT count other-system wakes at the two sites.

**Reconciliation (RESOLVED — F-REVIVE already landed):** F-REVIVE is in the base tree via
`88f30ab86`; this lane is rebased onto `origin/latest` (`3b71dd0c3`) and re-derives its
`child_reports.py` anchors by content. There is no pending 'F-REVIVE rebases onto this lane'. This
lane's P2 hunk (the mission-leg reader swap inside `_count_outstanding_mission_commissions` at
`:3395-3435`) is mechanically disjoint from every landed F-REVIVE hunk (see overview §13.1); the
landed pins `:550-577` / `:5250-5303` / `:5517-5536` / `:5932-6003` are untouched.

### F-CORE — `wi-d44d10cf` (Emperor-gated)
Five-leg gate consolidation (`MissionCompletionAuthority`, declared per-leg polarity) is
**DESIGN-READY, GATE-BLOCKED, Emperor-gated**. This lane MUST NOT:
- alter any gate-leg polarity — bus fail-open; mission count fail-open via
  `MISSION_READ_UNKNOWN = -1`; tree-liveness member-probe-error ⇒ HOLD; `pending_count`;
  the freshness resolver;
- add a terminal writer;
- add an `instances` column or a migration.

Only `wi-d44d10cf` closes single-terminal-authority + display-vs-gate divergence.

### F-EMPEROR-DIRECTIVE (2026-11-28) — new services go under the NEW central polling/event core;
updating an old service = migrate it. This lane makes **surgical fixes to existing periodic
services** (watchdog, stale sweep, RDRS lane 7). Migration to the central core is **OUT OF SCOPE**
but is surfaced as an explicit boundary + an Architect question (plan-overview §13).
**RESOLVED by the Architect's ruling Q1(a) (2026-11-28): LAND NOW** — the P3-2b and P2 W-B edits are
**not** deferred to the migration: the core is dormant by design (`daemon/config.py:3431-3445` —
*"registered, observing, executing nothing"*) and has **no** instance-liveness concept, and both
edits are verified **single-call-site swaps** ⇒ the migration is a **re-point**. The library
carve-out (Q1(b)) keeps `liveness_truth.py` + `daemon/liveness_vocabulary.py` out of the directive's
scope entirely. The migration seam table and the upward-report list are in `plan-overview.md` §2.3.

---

## 8. Test-corpus conventions (binding for the phase plans)

| Convention | Detail |
|---|---|
| Watchdog tests use **MagicMock method-assignment duck-typing** | `tests/unit/services/test_waiting_children_watchdog.py` (51 nodes; `:1492-1493`, `:1607-1608`), `tests/unit/services/test_waiting_children_watchdog_wake_sources.py` (17; `:159-163`, `:280`, `:499`, `:600`, `:607`), `tests/unit/services/test_a5_wedge_notify_work.py` (`:149`, `:369`), `tests/unit/services/test_vgap_a5_b3_interaction.py` (`:465`, `:553`), `tests/unit/services/test_vgap_episode_hygiene.py` (`:227`) |
| ↳ **the wake-source file already wires `list_live_delivery_tasks_for_instance`** | `test_waiting_children_watchdog_wake_sources.py:161, 280, 499, 600, 607` — `t.list_live_delivery_tasks_for_instance = lambda iid: []` / `MagicMock(...)` |
| `test_child_reports.py` (2510 lines) uses a **real in-memory SQLite** + real repositories | — |
| Gate tests | `tests/job_queue/test_fp4_premature_terminal_pins.py:604`; `tests/job_queue/test_job_result_summary_and_gate.py:612/:743/:923/:961`; `tests/job_queue/test_round2_council_fixes.py:386-390`; `tests/job_queue/test_watcher_loss_terminal_strand.py:1269/:1315`; `tests/postgres/test_mission_reconciliation_sweep_pg.py:762/:770/:899/:912`; `tests/unit/test_mission_record_pr3_cross_epoch_hold.py:231/:237/:362` |
| Watchdog-unit PACKS row | `.agents/tester/PACKS.md:4222` — `waiting_children_watchdog_unit_test` |
| Mission-pins PACKS row | `.agents/tester/PACKS.md:3368` — `mission_pins_family_36be8aef` (ad-hoc row) |
| PACKS rows `:327-330` are **load-bearing** | the actual rows are `por_b_boot_consistency` (`:400`) / `por_b2_wedge_repro` (`:401`) / `por_b3_receipt_supervisor` (`:402`) / `por_b4_stale_running_sweep` (`:403`); `por_b4_pg_selection` is `:404`, `por_c_checkpoint_retention` is `:406` (verified by `grep -n` at HEAD). The old `por_b3`/`por_b4`/`por_b4_pg_selection`/`por_c` shorthand was stale (N4) — do not renumber or re-annotate these rows |
| `test_source_gc_repository.py` is an **EXTENDED registered file** | extending it owes NO new pack row (AA-5) |
| P11 tree-level pin | **1 upstream-baseline RED is expected** (AA-6) — the lane's own P11 pins must be GREEN |
| Mutation-proof discipline | `POK mutproof-01-head-throwaway-targeted-mutation` / `verify-01-red-receipt-overlay` / `review-01-remeasure-base-red-claims` |
| ↳ RED-confirm leg | in a **throwaway** copy **AT HEAD**, mutating ONLY the discriminating behavior |
| ↳ base leg | copy **ONLY the HEAD test file** onto base in a **REAL git worktree** |
| ↳ review leg | re-measure at review |
| Exemplar — hermetic, deterministic (**PATTERN reference — present at HEAD after F-REVIVE landed**) | `tests/unit/services/test_parent_completion_guard_pins.py` — absent at the original base `5cc5912f7`, ADDED by `14332ff30`, and **now present at HEAD `3b71dd0c3`** (F-REVIVE landed via `88f30ab86`; verified `git cat-file -e 3b71dd0c3:…` → exists). Cite it only as the **PATTERN** (hermetic in-memory SQLite `StaticPool`; deterministic time by **BACKDATING rows, never sleeping**; self-contained — the base leg copies only the test file). The **real HEAD exemplars** to copy the harness shape from: `tests/unit/services/test_stale_running_sweep_pins.py` (SQLite `:memory:` + `StaticPool`, real `SQLModelInstanceRepository` + real `ChildReportsService`, raw-SQL seed helpers, backdated stamps) and `tests/job_queue/test_mission_live_guard.py` (StaticPool, one engine + insertion scaffold). |
| Exemplar — lockstep | `tests/unit/test_pause_never_dispatched_ghosts.py` |
| Exemplar — dialect parity | `TestHungChildrenSqlDialectParity` — `tests/unit/services/test_waiting_children_watchdog.py:1395` |
| P11 marker discipline | every committed `daemon/manager.py` hunk needs a sanctioned marker comment; the token set is `SANCTIONED_LANE_MARKERS` at `tests/unit/repositories/test_source_gc_repository.py:939`; the guard is blind to uncommitted work |
| New pin files | a **NEW named registration block** + a mechanical `--collect-only` census at a frozen sha — **tester-owned hand-off** (this lane names the file + expected node count; it does not write the PACKS row) |
| **Base-leg import provenance (binding)** | a base-leg run in a scratch worktree must import the **BASE** tree, not the tip — pin `PYTHONPATH=<base>`; **never** `-P` / `PYTHONSAFEPATH` (they drop CWD and resolve to the tip tree; pytest prepend-mode puts the base repo root at `sys.path[0]`). The pin file **asserts the imported module path at collection time** (a `__file__` check) and the **receipt records that path**. POK: `verify-baseleg-01-pin-pythonpath`, `verify-baseleg-02-safepath-and-rootdir-pin` |

---

## 9. Could not verify / open items for the Architect

| # | Item | Why it matters | Disposition |
|---|---|---|---|
| U-1 | The exact identity of the "intent stamp" the husk's Gate-0 consults before `_is_user_facing_root` | D7.9's `policy_exempt` derivation depends on it | **RESOLVED by the Architect's ruling Q2 (2026-11-28): the dependency is SOFT.** One frozen, injected, tri-state `user_facing_root_probe` is specified in `plan-overview.md` §7.1 **before implementation**; the stamp is **read-if-present** and its **absence downgrades the derivation to the structural fallback** (`parent_id` empty ∧ `source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT`, `daemon/tools/instance.py:3480`) — an **evidence-only classification**, never a hard dependency on an unmerged lane's schema. The stamp bears **only** on `policy_exempt`'s root test (the `NEVER_DISPATCHED` class needs I1 + I6 only). The husk hand-off is a **one-line caller-side wiring** of an adapter the husk owns. Pin: **LTC-23**. |
| U-2 | The exact `park_reason` vocabulary a gate-driven park would carry | C5 — the watchdog cannot distinguish a gate-driven park from a watchdog-driven park | **RESOLVED by the Architect's ruling Q3 (2026-11-28): NO park-reason vocabulary is minted — on any surface.** The v1 mechanism is **wake-source convergence**: a gate-driven park is suppressed exactly while its blocking leg has a parity leg in the watchdog, and the notice fires again the moment the block releases — that re-notice **IS** the recovery wake. A marker used as a *suppressor* would convert a recoverable park into a **permanent strand**. The one residual the convergence does not close is the gate's `outstanding_report_obligations` leg (**LEG 6**, `:3646-3712` — the Round-2 corrected range, §10.1), which has no watchdog counterpart ⇒ recorded as the named residual **R-14** (a follow-up, **not** a schema request). The exact text is carried verbatim in `plan-overview.md` §14 Q3. |
| U-3 | Whether `report_delivery_recovery` has a safe post-retirement hook point that does not loop | D2's mission→instance re-evaluation | The plan specifies a **one-shot, idempotent, guarded** re-evaluation keyed on the retired commission's anchor, and requires a loop-prevention pin. → Plan Risk R-6 |
| U-5 | The reconciliation-pass **rulings** (OQ-1/OQ-2/OQ-3, the kill-switch lever, P3 OQ-1/OQ-2/OQ-3) | They are design rulings, not file:line facts | They are recorded in **`plan-overview.md` §14.1 (Rulings)** — this ledger cites them; it does not restate them. |
| U-4 | The `has_live_graph_task` cross-process blind spot under a multi-worker daemon | It damages the **NEGATIVE** direction only | The blind spot is that `False` may be a **lie of omission** (another process owns the task). The **POSITIVE** direction (`True`) is a strict improvement and is safe. The classifier therefore treats I8 as **positive-only corroboration** (it MAY conclude `ALIVE_EXECUTING` on `True`; it may **never** conclude a negative class on `False`), and the watchdog's W-B gate uses the **positive** direction (`True` ⇒ child live ⇒ suppress the hang notice). The `DELIVERY_CARRIER_ABSENT` conclusion rests on durable evidence (the former CLASS_2 name — mapping authoritative: `plan-overview.md` §1). → Plan §8.2 I8, §5.3 P2-3 |

---

## 10. Round-2 corrections (2026-11-28)

The Round-2 reviewer findings re-verified at HEAD `3b71dd0c3` (origin/latest; rebased from `5cc5912f7`; worktree `/home/nea/ensemble-src-wt-liveness-truth`, branch `fix/liveness-instrument-truth`). **This section is the authoritative copy of the NEW / corrected file:line facts introduced by Round 2** — the phase files CITE them and never restate them inline. Method: `sed -n 'A,Bp'` + `grep -n` at the frozen HEAD, exactly as in the header's Method note. **Scope correction (N10):** rows marked `CITED` in this ledger were carried forward from the explorers' four-way verification WITHOUT a fresh re-read by this pass; only rows marked `VERIFIED` were re-read here. The header's blanket 'Every entry below was re-verified' is therefore narrowed to 'every VERIFIED entry was re-read; CITED entries were carried'.

### 10.1 C-2 — the corrected `child_reports.py` ranges (LEG 6 obligations + freshness)

| Leg | Corrected range | Verbatim evidence at HEAD |
|---|---|---|
| **obligations** (the gate's "LEG 6", subtree-scoped, FAIL-CLOSED) | **`:3646-3712`** | `:3646` = `            # ── wi-1fbee2ec (2026-11-01) — LEG 6: outstanding` (the comment entry that OPENS the leg); `:3684-3706` = the obligation-count read (`:3684-3688`) and `_obligation_value` → `_obligation_count` conversion (`:3703-3706`, with D1 fail-closed catch/return at `:3689-3702`); `:3707` = `            if _obligation_count > 0:` — the RETURN block opens here; `:3707-3712` = the RETURN block itself (`return (False, f"outstanding_report_obligations={_obligation_count}", False)`) |
| **freshness** | **`:3714-3720`** | `:3714-3719` = the DEADLOCK-GUARD comment block ("route the freshness leg through the wedge resolver …"); `:3720` = `            return await self._gate_wedge_resolver(session, instance_id)` |

Supporting defs (unchanged): `_gate_wedge_resolver` def at `:2770`; `_assistant_message_fresh` def at `:2697`. Pin numbering STAYS: `PIN-F2C-05` = §4.1 row 5 = obligations = the gate's "LEG 6".

**BANNED in the five editable files** (plan-overview, phase1, phase2, phase3, this ledger): the LEGACY obligations range (the old "LEG 6" span) and the LEGACY freshness range — **neither legacy range may be written in any of the five files**; the corrected ranges are §10.1's.

**INHERITED ERROR (read-only — recorded AGAINST, not edited):** `architecture-recommendation.md:133`, `:132`, `:207-208`, `:274` carry the same legacy (wrong) obligations + freshness ranges. That file is NOT in this lane's edit scope; the correction stands here and in the five editable files.

### 10.2 C-3 — the repo methods the consumers must use, and the frozen probe shapes

| Method | Location | Verified content |
|---|---|---|
| `ReportInjectionRepository.find_delivered_for_pair(parent_instance_id, child_instance_id) -> list[ReportInjection]` | `daemon/repositories/report_injection/repository.py:879` | The **STATE FILTER (MAJ-1, binding)** at `:891-902`: "DELIVERED states ONLY — ``INJECTED`` + ``TASK_DELIVERED``". A `PENDING`/`DEFERRED` row is an UNFULFILLED obligation and a `FAILED` row is a DELIVERY FAILURE — **neither is delivery evidence** (the enum values: `report_injection/models.py:111-112`). ⇒ DELIVERED-ONLY. |
| `ReportInjectionRepository.has_open_obligation_for_parent(...)` | `daemon/repositories/report_injection/repository.py:1011` | The obligation-existence read (the I10 input's repo-side spelling). |
| `DependencyWatcherRepository.count_pending_for_target(target_instance_id) -> int` | `daemon/repositories/dependency_bus/repository.py:477` | "Return the PENDING watcher COUNT for a given parent instance id" — the bus DB is the authoritative source of pending-children truth. |

**Frozen probe shapes (plan-side names — they exist in NO file at HEAD; the names ARE the contract the pins assert):**

- `final_report_probe: Callable[[str, str], bool | None] | None`
- `bus_pending_probe: Callable[[str], int | None] | None`

They mirror the watchdog's `_probe` unwired-guard convention (`:1397` / `:1577` — a `None`/non-callable probe ⇒ `return False`, i.e. NO evidence): `None` = "not wired" ⇒ the consumer treats it as no evidence; the `bool | None` return distinguishes a probed `False` from an unknown `None`.

### 10.3 C-4 — the CAS's `allowed_from`: the repository method, the resume-path status reading, the frozen tuple

**The method.** `InstanceRepository.transition_status_if(instance_id: str, new_status: str, allowed_from: tuple[str, ...]) -> Instance | None` — `daemon/repositories/instance/repository.py:1898-1933`. The guarded UPDATE (`WHERE instance_id = :id AND status IN (allowed_from)`); `rowcount == 0` ⇒ `None` (row not found **OR** the precondition unmet); the docstring at `:1904-1911` states the purpose verbatim: "Use this for status transitions that must not overwrite a concurrent error/pause/terminate from another path."

**The dead write.** `daemon/manager.py:17088` (`self._instance_repository.update_instance(`) inside the resume-failure handler; the enclosing `except Exception as e:` at `:16971`; the swallowed `except Exception: pass` at `:17093-17094`.

**The resume path.** `_resume_processing_background` def `:16606` (the graph driver; `is_retry=True`); scheduled by `_schedule_explicit_handle_resume` (def `:16036`, the background scheduled at `:16586`); reached from `resume_processing_job` (def `:15407`).

**The status reading (what the row can carry when the handler runs) — the code reading that fixes the tuple's membership:**

1. The resume cascade flips **PAUSED → RUNNING** BEFORE the background dispatch: `daemon/services/instance_lifecycle.py:6558-6573` (`UPDATE instances SET status = :running_status, paused_at = NULL, updated_at = :now WHERE instance_id IN :tree_ids AND status = :paused_status`), inside `_resume_cascade_db_sync` (def `:6464`). ⇒ a paused instance is `running` when the graph turn runs.
2. The **WC-parent branch** of `resume_processing_job` is **`silent=True`-only**: `daemon/manager.py:15899-15927` — it enqueues a wake (`:15908-15927`, "WC→RUNNING flip via enqueue_message") and RETURNS ⇒ the resume background is **never scheduled** for that branch.
3. The **`silent=False`** route DOES schedule the resume background, and `_schedule_explicit_handle_resume` (`:16036-16605`) contains **NO instance-status write** ⇒ a `waiting_children` row **CAN** reach the handler.
4. ⇒ **`waiting_children` is EXCLUDED on purpose**: a WC row is a legitimately-parked parent, and an ERROR write there is exactly the "mini terminal writer" the CAS exists to prevent. **The exclusion IS the safety property** — not an accident of routing.
5. Recorded, not relied upon: the plain-resume endpoint schedules the background BEFORE the cascade flip (`daemon/routers/instances.py:1052` `resume_processing_job` → `:1084` `resume_instance_cascade`), so a still-`paused` row is possible in a narrow window; the CAS declines to clobber a row that is not `running` and the WARNING path reports it.

**THE FROZEN TUPLE:** `RESUME_FAILURE_ALLOWED_FROM = ("running",)` — a **module-level frozen tuple in the manager.py hunk**, passed **BY NAME** (`allowed_from=RESUME_FAILURE_ALLOWED_FROM`), never an inline literal and never an over-broad set; the pin asserts the EXACT tuple.

### 10.4 C-7 — the watchdog's unwired-probe guards are SILENT

`daemon/services/waiting_children_watchdog.py:1397` and `:1577` — each is `return False` immediately after `if probe is None or not callable(probe):` (the watcher-source probe at `:1397`; the report-injection obligation probe at `:1577`). **Neither span contains a logger call** (verified: 0 logger hits in `:1393-1399` and `:1573-1579`) ⇒ an unwired probe is **silent**: "no evidence" is indistinguishable from a probed "false".

### 10.5 C-5 — the mission-anchor read, the commission shape, and the missing engine

| Fact | Location | Verified content |
|---|---|---|
| `read_mission_anchor_instance_id(engine, mission_id) -> str \| None` | `daemon/services/mission_record_reads.py:142-145` | The ANCHOR INSTANCE of a mission row (`None` on a miss). It takes the **engine EXPLICITLY** ⇒ the reader is engine-bound, not self-bound. |
| `MissionCommission` | `daemon/repositories/mission_record/models.py:372` (class) / `:375-376+` (attributes) | `mission_id`, `commissioner_instance_id`, `worker_instance_id`, `work_id`, `lane`, `state`, `created_at` / `satisfied_at` / `abandon_reason` — **NO anchor column**: the commission names the WORKER, not the epoch owner. |
| the EPOCH's `anchor_instance_id` | same file: docstring `:231-232`, field `:321-324` (+ the partial unique index `ux_mission_records_anchor_open` `:305-312`) | The ANCHOR belongs to the **EPOCH** ("the instance that owns this epoch"), not to a commission. ⇒ a commission row carries no anchor of its own — the anchor must be read through the epoch. |
| `ReportDeliveryRecoveryService.__init__` | `daemon/services/report_delivery_recovery.py:749-777` | The constructor takes repositories + `manager_ref` and holds **NO `_engine`** (`grep -n "_engine" daemon/services/report_delivery_recovery.py` ⇒ **0 hits**) ⇒ the RDR cannot read the mission anchor by itself. |
| the manager's engine | `daemon/manager.py:853` / `:859` | `self._engine = create_postgres_engine(...)` / `self._engine = create_engine_from_config(db_config)` — the engine lives on the MANAGER. |

### 10.6 C-8 — the mission-record mode is DRY by default; the watchdog's Leg 5 is mode-blind

- `MISSION_RECORDS_MODE_ENV = "ENSEMBLE_MISSION_RECORDS"` — `daemon/services/mission_record_service.py:174`.
- `DRY = "dry"` — `daemon/services/mission_record_service.py:198`.
- The default resolution — `:230-232`: `raw = (os.environ.get(MISSION_RECORDS_MODE_ENV) or "").strip().lower()`; an empty value ⇒ `_MISSION_RECORDS_MODE = MissionRecordMode.DRY` ⇒ **the default is DRY** (an unset env ⇒ no mission-record writes).
- The watchdog's **Leg 5** `_leg_unsettled_mission_commission(parent_id)` — `daemon/services/waiting_children_watchdog.py:1588-1620` — is **MODE-BLIND**: it reads `self._manager._mission_record_service` and the commission repository directly and never consults `MISSION_RECORDS_MODE_ENV` / `MissionRecordMode` ⇒ the leg's verdict is identical whether the mission-record lane is DRY or LIVE.

### 10.7 W-G — the LANE-6 exception header (read-only fence)

`daemon/services/report_delivery_recovery.py:115-134` — the **LANE-6 EXCEPTION (G4-r4, 2026-10-05)** header: the seam-(a) blanket prohibition (no direct call into the four prohibited seams) is UNCHANGED for every other caller; the **ONE** explicit exception is `_run_stuck_wake_lane` (this module, dispatch site `:1041`), which calls `self._manager.enqueue_message(parent_id, message, source="system:wedge-resolve", priority=1)` DIRECTLY from the sweep thread via the sanctioned manager-loop bridge. ⇒ any consumer that needs a wake MUST route through that ONE sanctioned seam.

### 10.8 C-1 — the base-leg import provenance (POK names)

`verify-baseleg-01-pin-pythonpath` and `verify-baseleg-02-safepath-and-rootdir-pin` — the binding base-leg rule (RF §8's new row): a base-leg run must import the **BASE** tree — `PYTHONPATH=<base>`, **never** `-P` / `PYTHONSAFEPATH` — and the pin file asserts the imported module path **at collection time** (`__file__`) with the path recorded in the receipt.

### 10.9 Process notes (anonymized anomaly references)

- `58638f7e` — the base-RED repro candidate for the `STATUS_CLAIM_REFUTED` / `completed_latest` class (per the reconciled precedence: the work was DONE ⇒ the terminal witness exists ⇒ precedence 5 wins before precedence 6) (work done, instance non-terminal, report never delivered). The authoritative note lives in `plan-overview.md` §13.5(a); `phase3-plan.md` §5.2 CITES it (one line) and does not restate it.
- `816bb773` — the artifact-relay process note (`shared_meta_kv` rejected a manifest hand-off; the `send_message` `context` dict is capped at `_TASK_CONTEXT_MAX_CHARS = 4000`, `daemon/tools/instance.py:130`). The authoritative note lives in `plan-overview.md` §13.5(b) + §13.4 hand-off rule 8.

---

*End of ledger. Cited by `plan-overview.md` and `phase1-plan.md`; do not duplicate its contents there.*
