# 03 — Investigation: HEALERS · CONVENTIONS · OWNERSHIP

**Feature:** `chat-bound-instance-lifecycle` — a durable terminal semantic ("superseded") for chat-bound instances, so that after a `/new` in a chat channel nothing may start a turn on the predecessor, everything that could wake it is released, and a boot reconcile heals a crash between steps.
**Investigative mode:** DIAGNOSIS ONLY — no code changes, no commits, no git state changes.

---

## Header block

| Field | Value |
|---|---|
| Feature | `chat-bound-instance-lifecycle` |
| Worktree (read) | `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` |
| Branch | `feature/chat-bound-instance-lifecycle` |
| HEAD | `8990fffde3db0cda96302e9b3ea10e87de84b6c3` (= `origin/latest`; VERIFIED by Lane C `out/q8_refs.txt` and re-read by the assembler) |
| Date | 2026-12-12 (UTC) / 2026-12-13 (Asia/Ho_Chi_Minh) |
| Deliverable | `.agents/shared/planning/chat-bound-instance-lifecycle/03-investigation-healers-conventions-ownership.md` (this file) |
| Assembler | coder instance `55a70eb5-d619-4732-8aee-c8105016ab5d` (the dispatcher/developer) |
| Lane A — Q1 (healers/recovery), Q1.x (negative-control baseline), Q1.y (never-dispatched husk), Q9 (prior art) | instance `51c53e35-08a1-4a1e-a241-995751cd5aa7` · scratch `/tmp/a2-investigation/A/findings.md` (478 lines) · raw evidence `/tmp/a2-investigation/A/out/` |
| Lane B — Q2 (central polling/event core), Q3 (config/kill switch), Q5 (schema), Q10 (guideline debt) | instance `b60681da-16b8-4ca1-b974-26aea6fa9366` · scratch `/tmp/a2-investigation/B/findings.md` (372 lines) · raw evidence `/tmp/a2-investigation/B/out/` |
| Lane C — Q4 (metrics/observability), Q6 (tool registration + pin ceremony), Q7 (test conventions), Q8 (ownership re-measurement) | instance `8e96d694-0103-4d7d-bf1e-9552f6446f93` · scratch `/tmp/a2-investigation/C/findings.md` (496 lines) · raw evidence `/tmp/a2-investigation/C/out/` |

### Tool-path caveat (observed by all three lanes; recorded for honesty, not as a defect)

- **`bash` was refused** in every lane with `ram_limit_exceeded` / `budget-reservation-saturated` (fleet admission floor). Per the lane instructions this was **not** reported upstream and **not** retried in a loop. Lanes fell back to `read_file` (absolute paths into the worktree), `list_directory`, and `proc_run` (background shell); Lane B wrote grep output to a file under its `out/` and read it back; Lane C ran its sweep through `proc_run`.
- **`grep_files` / `glob_files` are bounded to the stale detached checkout `/home/nea/ensemble-src`** — the forbidden tree. They are unusable against this worktree unless `workdir=/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` is passed explicitly; the reliable path is a `/tmp` script (`proc_run`/`bash`) writing into an `out/` file, then `read_file`.
- **Lane A's `explore()` knowledge query timed out** once, after 300 s ("Agent timed out"), and was not retried. ⇒ **Q9 (related prior art) rests on the planning tree + code**, not on the RAG knowledge base.
- The assembler re-read the eight load-bearing sites listed in §0.1 with `read_file` on absolute worktree paths.

### Fences observed (all three lanes + the assembler)

- **Read-only** in the worktree: `git status`, `log`, `diff`, `show`, `branch` (list), `rev-parse`, `ls-files`, `ls-tree`, `grep` only. **No** `fetch`/`pull`/`push`/`checkout`/`switch`/`stash`/`reset`/`clean`/`gc`/`add`/`commit`/`merge`/`rebase`; **no `git worktree add`/`remove`** — **no worktree was created by any lane or by the assembler**.
- **No DB access**, no live daemon/API call, **no instance was touched**, no prod credentials read; no bare `env`/`printenv`/`cat .env`; no secret value echoed.
- Code in `/home/nea/ensemble-src` (detached, stale, dirty) was **never** read; `/tmp/tmp.YdAEIwlEMC` (HELD) was never touched.
- Writes were confined to `/tmp/a2-investigation/{A,B,C}/` (lanes) and `/tmp/a2-investigation/assemble/` (assembler, `umask 077`). **The only repo write is this file** (plus `mkdir -p` of its parent directory).
- The read-only target instance `797c93b3-cab3-47c4-b251-6f9dc0395d87` (never-dispatched husk) was **never** contacted — every statement about it in this document is derived from CODE plus the front-door description.

### Addendum (a)–(e) — where each item was folded in

| Addendum item | Where it is folded in | How it appears |
|---|---|---|
| **(a) DISK FENCE** (verbatim) | **Q7.6.0** — "Disk fence (verbatim, binding)" | The fence paragraph is quoted **word for word** in Q7.6.0, followed by Lane C's measured bytes (`26,247,884,800 B` at `2026-12-12T22:48:54Z`) and the assembler's re-measure. Q7.6 step 0 restates it as the binding first step of the A/B procedure. |
| **(b) NEGATIVE-CONTROL BASELINE** | **Q1.x** (whole section) + **Q1.3** | Q1.x.1 = per wake/revive/resume path (W1–W11): today's literal selection + action, change class, verdict. Q1.x.2 = per-site change-class census. Q1.x.3 = the row-shape × expected-action-today matrix (27 cells) with the deciding line per cell. Board item `wi-c888fc93` (lost-parent-wake class; closure datum = an enqueued nudge DID wake an idle root ≈1 min later) is cited as the negative-control rationale and appears as matrix cell 22. |
| **(c) THIRD CLASS — never-dispatched husk** | **Q1.y** (whole section) + **Q4.8** | Q1.y = how healers treat such a row TODAY (per-healer table), the zombie-scan application, the distinguishing-signal table, Lane A's UNDECIDED items + probes. Q4.8 = what a read surface must be able to tell apart: husk / superseded / standing duty / live. Instance `797c93b3-cab3-47c4-b251-6f9dc0395d87` — **READ-ONLY on it**. |
| **(d) RELEASE-LINE CONTEXT** (verbatim) | **Q3** (lead block, before §(1)) and **Q6.0** | The same sentence block is reproduced **verbatim** in both places, followed by its consequences (no slot is assumed, derived or planned around; the merge-order and ceremony-ordinal implications). |
| **Design refinement #2** (front door, 2026-12-12) | **Addendum A (§A.1–A.4)** | The five-class read surface (A.1), the explicit-audited-act tool shape (A.2), the disk update (A.3), the undecided list (A.4). |
| **Ruling update 23:10Z** (front door, binding — supersedes Addendum A's clauses (a), (b) and (d)) | **Addendum B (§B.1–B.5)** | The literal "armed" predicate (B.1), the five-class table + precedence (B.2), the three loudness channels (B.3), legacy zombie as ADVISORY (B.4), the undecided list (B.5). |
| **Design caution 00:15Z + pointer 00:25Z** (binding) | **Addendum C (§C.1–C.10)** | The second-actor visibility question (C.1), the existing audit surfaces (C.2), the three candidate surfaces (C.3), where the record lands + the tension (C.4), the typed-token convention (C.5), written at the moment of the act (C.6), user-origin provenance (C.7), the pin shape (C.8), the arm-ownership correction (C.9), the undecided list (C.10). |
| **(e) FULL instance UUIDs everywhere** (addendum (e)) | **whole document** | Every instance identifier in this document is a full 36-char UUID. No 8-character prefix appears (assembler self-check at the end of the Appendix). |

### §0.1 Load-bearing sites re-read by the assembler (before writing)

| # | Site | Verdict |
|---|---|---|
| 1 | `daemon/repositories/task/repository.py:4802-4824` (task claim gate) | **re-read by assembler: confirmed.** The `heartbeat_emit_stuck` disjunct IS a bypass of the whole status exclusion: `task.task_type = :heartbeat_emit_stuck` **OR** `instance_id NOT IN (SELECT instance_id FROM instances WHERE status IN (:status_paused, :status_terminated))` — only **two** statuses are excluded. |
| 2 | `daemon/repositories/instance/repository.py:2664-2692` (zombie-scan predicate) | **re-read by assembler: confirmed.** `WHERE i.status NOT IN ({terminal_csv})` + three `NOT EXISTS` anti-joins (job_queue_items with the defer-lane self-shield exemption at `:2677-2681`; task `IN ('pending','running','paused')`; non-terminal child). |
| 2b | `daemon/services/job_queue_service.py:2394` (cascade terminate) | **re-read by assembler: confirmed.** `await self._instance_manager.terminate_instance(zid)` — a full cascade terminate, inside a best-effort `except` that logs `zid[:8]`. |
| 3 | `daemon/services/work_notifier.py:1571-1575` | **re-read by assembler: confirmed.** `await instance_manager.enqueue_message(instance_id=watcher.instance_id, message=notification, source=_job_event_source(work_id, status))` — **no instance-status check at all**. |
| 4 | `daemon/manager.py:13205-13237` (`_revive_terminal_instance`) | **re-read by assembler: confirmed.** Two independent hardcoded 4-tuples: the "is it terminal?" test at `:13205-13212` and the write-guard re-check at `:13230-13235`; the row write is `inst_row.status = InstanceStatus.RUNNING.value` at `:13237` (+ `last_activity_at` at `:13240`, `version` bump at `:13241`). |
| 5 | `daemon/services/engine/registry.py:176` (`EngineRegistry.aregister`) | **re-read by assembler: confirmed.** `async def aregister(self, spec: JobSpec) -> int` — "Validation runs on the loop (cheap, pure); the DB upsert runs in a worker thread via `asyncio.to_thread`". |
| 5b | `daemon/api.py:4474-4516` (husk-recovery engine wiring) | **re-read by assembler: confirmed.** `build_husk_recovery_spec(config)` → `compose_boot_specs` → `_husk_registration_pass` → `await _engine_registry.aregister(_spec)` (`:4485`) → `run_boot_pass(..., "husk_recovery_registration")` (`:4487-4491`) → `_engine_svc.set_executor("husk-recovery", …)` (`:4498-4508`) → `set_dependencies` (`:4509-4512`); the whole block is wrapped in `except Exception` → "fail-soft (W-6)". |
| 6 | `daemon/services/settings_service.py:949-966` (`wedge_notice_emission_enabled`) | **re-read by assembler: confirmed.** `ManagedKeySpec(key=…, config_path=None  # DB/ENV-ONLY — no backing Config field (consumed per-tick via get_overrides()), env_var="WEDGE_NOTICE_EMISSION_ENABLED", value_type="bool", default=True, requires_restart=False, sensitive=False, …)`. |
| 7 | `daemon/constants.py:1061-1066` (canonical terminal set) | **re-read by assembler: confirmed.** `TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({"completed", "terminated", "error", "failed"})` — exactly four members. |
| 8 | `daemon/migrations/versions/20261123_190000_add_instance_boot_re_drive_at.sql` (additive-column precedent) | **re-read by assembler: confirmed.** 44 lines; `-- UP` = `ALTER TABLE instances ADD COLUMN boot_re_drive_at TIMESTAMP;` (`:41`); `-- DOWN` = "SQLite cannot DROP COLUMN easily; leave the column in place (additive-only)" (`:43-44`); DUAL-DRIVER NOTES at `:25-34` state the `.sql` runner is a **NO-OP on PG** and the column is carried by the `Instance` SQLModel. |

### §0.2 Cross-reference to the sibling investigation doc (do not duplicate)

`.agents/shared/planning/chat-bound-instance-lifecycle/01-investigation-turn-start-surfaces.md` (sibling lane A1's deliverable, present in the same directory at assembly time) **owns** the enumeration of turn-start surfaces, the lifecycle model, the park/tombstone vocabulary, the instance-ops predicate, the release-handle inventory and its audit/metrics patterns. Where this document would have re-told those, it **cross-references by filename and section** instead:

- turn-start surface table → `01-investigation-turn-start-surfaces.md` §Q2 (surface table) and §Q2.2 (sibling entry points);
- lifecycle model / revive carve-outs → `01-…` §Q3, §Q3.5 (A/B/C carve-outs), §Q3.11 (three classes);
- park / tombstone → `01-…` §Q4;
- instance-ops protected predicate + terminate teardown map → `01-…` §Q5;
- release-handle inventory (instance-keyed tables) → `01-…` §Q6;
- typed-refusal patterns to copy → `01-…` §Q7.1.

**Second sibling doc (present in the directory at final assembly time, written by another lane while this file was being assembled):** `02-investigation-chat-binding-and-wake-sources.md` (02 — chat binding and wake sources outside the core). It owns the **chat → instance routing** map (its §Q1), **`/new` today, step by step** (its §Q2 — the supersede-site walk that this document's Q1.4 only summarises), **`dispatch_intent`** (its §Q3), the **orphan idle rows / never-dispatched rows** census (its §Q4), the **scheduler side** (§Q5), **watches** (§Q6), the **Ari room** model and per-instance release (§Q7), the **question packs** and the never-waking asker (§Q8), the **message queue** model and the PENDING messages of a terminated/completed instance (§Q9), the read-only census (§Q10), and its own **zero-behaviour-change baseline** + **class taxonomy (CURRENT / SUPERSEDED / STANDING-DUTY / LEGACY ZOMBIE / HUSK)** sections. Where those areas touch this document's Q1.x (negative-control baseline), Q1.y (husk) and Q4.8 (four-class discrimination), **this document does not restate them**: it states the healer-side selection + action + change class, and points at `02-…` for the chat-binding and wake-source detail. The two documents' class taxonomies must be reconciled by the designer (they are independent derivations of the same four classes).

**This document owns** the healer census (Q1), the central polling/event core (Q2), the config/kill-switch pattern (Q3), metrics/observability (Q4), schema (Q5), tool registration + pin ceremony (Q6), test conventions (Q7), ownership re-measurement (Q8), prior art (Q9) and guideline debt (Q10). Where a wake path appears in Q1 it is presented as a **healer/wake path with its selection + action + change class** — not as a re-census of the surface list.

---
## Summary

**What the Emperor asked for:** after `/new` in a chat channel, the predecessor must TRULY stop — nothing may start a turn on it, everything that could wake it (watch / trigger / schedule) is released, and a boot reconcile heals a crash between steps. No healer may "repair" a superseded instance back to life, and boot recovery must not re-enqueue its queued messages. Any NEW periodic reconcile goes on the NEW central polling/event core, never the old architecture.

**The finding that drives everything (Q1.3):** the terminal-status vocabulary is copied, not shared. The canonical set is `daemon/constants.py:1061` (4 members); **≥17 local copies** exist, several deliberately divergent (`job_feedback_observer.py:111` adds PAUSED; `scheduled_fire_supervisor.py:86` omits `completed`; `child_reports.py:517` omits TERMINATED). **Adding `superseded` to the canonical set RELEASES the schedule/watch/child-report/MQ-boot paths for free — but it is NOT sufficient for safety**, because four local sets decide "may I wake this instance?" and none of them read the canonical set.

**The four load-bearing chokepoints (all re-read by the assembler):**
1. **The task claim gate** — `daemon/repositories/task/repository.py:4802-4824`: only `paused` and `terminated` are excluded, and the `heartbeat_emit_stuck` disjunct **bypasses the status exclusion entirely**. Until this is gated, any row property is decorative.
2. **The revive write** — `daemon/manager.py:13205-13237`: two hardcoded 4-tuples; `:13237` flips a terminal row to RUNNING. One set cannot express "terminal but never revivable".
3. **The enqueue path** — `instance_messaging.py:3253-3376` + Task mint `:3297-3321`: a `superseded` row is not flipped, **yet a PENDING Task is still minted** ⇒ the turn starts anyway.
4. **The auto-continue boot pass** — `task/repository.py:1949-1956` (a LOCAL 6-status list): a superseded instance's RUNNING task is a boot auto-continue candidate ⇒ the boot pass resumes it.

**Direct answers to the two hard obligations:** (i) no healer may revive a superseded row — the answer is a **durable status that is terminal by design** plus the four chokepoints above, with the release semantics (schedule drop `schedule_fire_notify.py:119`, watch park `dependency_bus.py:491`, child-report dead-letter `child_reports.py:1386`, MQ-boot skip `message_queue/repository.py:621`) coming free from canonical-set membership; (ii) boot must not re-enqueue — the MQ reset (H7) already skips terminal rows **if** `superseded` is in the canonical set, but the auto-continue pass (H8) and the claim gate (H18) are the two holes, and the claim gate is the one that decides "may a turn start".

**Where the reconcile must go (Q2.5):** engine-native, modelled on `husk-recovery` — a `JobSpec` from `build_<lane>_spec(config)` → `await _engine_registry.aregister(spec)` (`daemon/services/engine/registry.py:176`) → `EngineService.set_executor(job_id, fn)` + `set_dependencies(job_id, [DependencyRef(...)])`, wired in the P4 engine block `daemon/api.py:4417-4634` (the `husk-recovery` shape is at `:4483-4512`); the boot-time half is a sibling try/except-guarded lifespan block after the BootConsistencyReconciler (`:4290-4315`) and the stale-pause sweep (`:4316-4350`). **Off-limits:** a `SweepService` with its own `asyncio.create_task` loop (OLD A, `watch_reconcile_sweep.py:202-204`) or a `MaintenanceService.register(...)` job (OLD B, 15 call sites in `daemon/manager.py`).

**Kill switch without editing `daemon/config.py`: YES** — a new DB/ENV-ONLY `MANAGED_KEYS` row (`settings_service.py:315`, the `wedge_notice_emission_enabled` shape at `:949-966`, default-ON, live, audited) with the read placed **only inside the supersession branch**. Absent ⇒ ON, which is **not neutral** ⇒ it must be declared as a Clause-1 exception in `guideline-absent-config-neutral.md:17,:79-83`.

**Schema:** additive-only, one `daemon/migrations/versions/*.sql` file (runner is SQLite-only; PG comes from `SQLModel.metadata.create_all` + the `_ensure_postgres_columns` mirror). Precedent: `20261123_190000_add_instance_boot_re_drive_at.sql` — `ALTER TABLE instances ADD COLUMN … TIMESTAMP;`, DOWN leaves the column in place. JSON payload columns are `JSONBType` (JSONB on PG / JSON on SQLite), declared `TEXT` in the `.sql`.

**Metrics:** 1 counter via `daemon/checkpoint_metrics.py:1179` (or `register_family_metric` at `wiring/registry.py:74`) + 1 structured event as a new `KIND_*` in `daemon/services/observer_channel/writer.py:128-153` (+ `EVENT_FIELD_NAMES` if new fields). A new `InstanceStatus` member forces `INSTANCE_STATUS_VOCABULARY` (`:356`) + a `VOCABULARY_VERSION` bump (`:301`, 12 → 13) + the A1 cross-check re-pin (`tests/unit/persistence/test_checkpoint_metrics_vocabulary.py:45-53`).

**Third class (Q1.y):** `797c93b3-cab3-47c4-b251-6f9dc0395d87` is a never-dispatched husk — it MATCHES the zombie scan and is cascade-terminated by `job_queue_service.py:2394` unless a witnessing JobItem shields it; it is the target class of `husk_recovery` (which may redispatch it); and an Ari-room post WAKES it (room delivery's `idle` branch). It is separated from a superseded chat session only by the `dispatch_intent` stamp and the `instance_mappings` deletion (as amended by Addendum B — ruling 23:10Z) — **a superseded instance that never ran a turn is otherwise indistinguishable from a husk**.

**Ownership (Q8):** 64 of 167 unmerged refs touch the 19 pathspec entries. Worst: `.agents/tester/PACKS.md` **47** branches; `daemon/manager.py` 14; `daemon/api.py` 12; `daemon/config.py` 9; **`daemon/services/instance_messaging.py` 2 and `instance_lifecycle.py` 2** (`fix/boot-recovery-stranded-lanes` — touches BOTH lifecycle files this feature must edit — and the stale `origin/feature/langgraph-checkpoint-perf`). Zero on `child_reports.py`, `mapper.py`, `repositories/instance/**`, `dependency_bus/**`, `sources/adapters/*`.

**Two conflicts settled here:** (i) the terminal-vocabulary census — both counting rules stated, neither picked (≥17 local copies vs "5 shadow + 1 divergent + 1 hand-written"); (ii) the "held uncommitted" premise — **stale at HEAD** for `docs/guidelines/guideline-absent-config-neutral.md` and `tests/unit/test_guideline_absent_config_neutral_pins.py` (both TRACKED, committed, clean), while every other file the two holder lanes are said to own **remains OWNED** (and `daemon/config.py` must not be touched — hence the config.py-free kill switch).

## Q1 — HEALERS / RECOVERY

> Lane A (`51c53e35-08a1-4a1e-a241-995751cd5aa7`). Everything below carries Lane A's tag (VERIFIED / INFERRED / NOT FOUND) unless the assembler re-read the site (marked "re-read by assembler: confirmed").

### Q1.0 The primitive the whole design turns on: the instance-status vocabulary is DUPLICATED

There is one canonical set — `daemon/constants.py:1061-1066` (**re-read by assembler: confirmed**):

```python
TERMINAL_INSTANCE_STATUSES: frozenset[str] = frozenset({
    "completed",
    "terminated",
    "error",
    "failed",
})
```

…and at least **16 independent LOCAL copies** of the same 4-status vocabulary, several of which are *deliberate subsets*. A new `superseded` status must be classified in each one, or that site will read a superseded row as non-terminal (or terminal) and act wrongly.

**CONFLICT (i) — the two counting rules, stated side by side, NOT reconciled to one number.** The sibling A1 investigation and Lane A count *different populations*:

| Counting rule | Result | What it counts |
|---|---|---|
| **Lane A's rule** (Lane A §1.0, table of 24 rows) | **≥17 local copies** ("at least 16 independent LOCAL copies" in the prose; the table enumerates 24 numbered sites, of which #24 is an *alias* of the canonical set) | **every site in the tree that holds an instance-terminal / liveness status vocabulary** and must classify a new terminal status. |
| **The sibling A1 rule** (A1 notes) | **"5 shadow copies, 1 divergent (`job_feedback_observer.py:111` adds PAUSED), 1 hand-written"** | **the copies of the canonical set's *shape* that were found by looking at the canonical definition's own documentation** (i.e. the forks that a reader of `daemon/constants.py:1061` would find), plus one hand-written non-terminal set. |

Both counts are correct **under their own rule**; they are not comparable as "the number of sites to edit". The operationally relevant number is Lane A's, because the set of sites that must classify `superseded` is exactly the union of both rules' rows. **Assembler note (re-read):** the A1 "hand-written" row is `daemon/repositories/project/repository.py:1431-1436` — a **non-terminal** set (`RUNNING`, `PAUSED`, `QUEUED`, `WAITING_CHILDREN`), i.e. the *opposite polarity*; it omits `idle` and `waiting` (both non-terminal in the canonical 10-member enum), which is why it diverges. It is a liveness-vocabulary copy, not a terminal-set copy.

Lane A's full census (VERIFIED in this worktree):

| # | Local copy | path:line | What it excludes / includes | Risk if `superseded` is NOT added |
|---|---|---|---|---|
| 1 | `TERMINAL_INSTANCE_STATUSES` (tuple) | `daemon/repositories/instance/repository.py:48-53` | same 4 | docstring `:38-47` says the two MUST stay "member-equal" — a fork hazard |
| 2 | `_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN` | `daemon/repositories/instance/repository.py:2555-2560` | same 4 | zombie reaper treats a superseded instance as a **zombie** and terminates it (loses the semantic) |
| 3 | `_WAITING_CHILDREN_HUNG_TERMINAL_SET` | `daemon/repositories/instance/repository.py:3994-3999` | same 4 | WC watchdog counts a superseded child as "hung" → sends a **hang notice** to the parent |
| 4 | `terminal = [...]` list | `daemon/repositories/task/repository.py:3205-3210` | same 4 | task-repo reconcile mis-classifies |
| 5 | auto-continue candidate exclusion list | `daemon/repositories/task/repository.py:1949-1956` | `[PAUSED, TERMINATED, COMPLETED, ERROR, FAILED, WAITING_CHILDREN]` (6, **not** the canonical set) | **BOOT auto-continue re-drives a superseded instance's RUNNING task** |
| 6 | `_PARENT_TERMINAL_STATUSES` | `daemon/repositories/report_injection/repository.py:262-269` | same 4 | RDRS selects a superseded parent for report injection |
| 7 | `terminal_statuses` tuple | `daemon/repositories/report_injection/repository.py:2140-2145` | same 4 | same |
| 8 | `_TERMINAL_INSTANCE_STATUSES` | `daemon/services/job_recovery_service.py:88-93` | same 4 | drift reconciler |
| 9 | `_TERMINAL_INSTANCE_STATUSES` | `daemon/services/job_feedback_observer.py:111-117` | same 4 **+ PAUSED** | **the finalize path may OVERWRITE a superseded row's status** (it is a "skip finalize / idempotency guard") |
| 10 | `_TERMINAL_INSTANCE_STATUSES` | `daemon/services/stale_task_recovery.py:41-48` | same 4 | stale-task recovery treats a superseded instance as live |
| 11 | `TERMINAL_INSTANCE_STATUSES` | `daemon/services/snapshot_executor.py:126` | same 4 | snapshot capture liveness |
| 12 | `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` | `daemon/repositories/room/models.py:166-171` | same 4, **derived complement at `:226-230`** | **the enum-totality pin reddens**: `room/models.py:162-164` verbatim — "The enum-totality pin test asserts the two sets below partition the enum exactly (disjoint union == all 10 members) — **a future enum addition reddens until it is classified here**" |
| 13 | `_revive_terminal_instance` terminal tuple (×2 in one function) | `daemon/manager.py:13206-13211` and `daemon/manager.py:13230-13235` | same 4 | **THE revive path**: a superseded row in this set is flipped `→ RUNNING` |
| 14 | `is_terminal_revival` tuples (×2) | `daemon/services/instance_messaging.py:3253-3258` and `:3365-3370` | same 4 | enqueue path does not flip status — **but still mints the Task** (see Q1.3) |
| 15 | `_TERMINAL_REARM_STATUSES` | `daemon/services/child_reports.py:517-521` | `(COMPLETED, ERROR, FAILED)` — **TERMINATED deliberately excluded** | re-arm makes a superseded root claimable → resurrection (see Q1.3 P4) |
| 16 | `_DEAD_INSTANCE_STATUSES` | `daemon/services/scheduled_fire_supervisor.py:86` | `("terminated", "error", "failed")` — **'completed' deliberately absent** | the fire supervisor **re-drives a schedule against a superseded instance** |
| 17 | `COMPACT_REJECT_STATUSES` | `daemon/services/command_dispatcher.py:123-125` | `{"terminated","error","failed"}` — deliberate subset | `/compact` ack-time gate |
| 18 | `non_active_statuses` | `daemon/manager.py:9046-9052` | 4 + PAUSED | manager cleanup |
| 19 | `terminal_statuses` set | `daemon/manager.py:15332-15337` | same 4 | live-descendant BFS |
| 20 | `live_status in (...)` | `daemon/manager.py:16346-16351` | same 4 | RESUME pending-task redrive skip |
| 21 | `inst.status not in (...)` | `daemon/manager.py:3519-3524` | same 4 | "is alive" check |
| 22 | `_TERMINAL` set | `daemon/services/task_processor.py:1547-1553` | same 4 | asker-terminal gate |
| 23 | `non_terminal = TERMINAL ∪ ALIVE ∪ {waiting}` | `daemon/services/liveness_truth.py:89` | — | liveness computation |
| 24 | `INSTANCE_TERMINAL_SET = TERMINAL_INSTANCE_STATUSES` | `daemon/services/dependency_bus.py:455` | **aliases the canonical set** (good) | — |

**INFERRED (Lane A, from #12, #13, #15, #16, #5, #9):** the minimum viable change is NOT "add a status to `InstanceStatus`". It is "add a status and then classify it in ~17 sites, at least 6 of which are LOCAL COPIES that no import-graph change will reach."

### Q1.1 BOOT ORDER (VERIFIED)

The boot passes live in the FastAPI lifespan, `daemon/api.py:967-968` (`@asynccontextmanager async def lifespan`).

| Order | api.py:line | What runs |
|---|---|---|
| 1 | `daemon/api.py:1291` | `capture_boot_epoch(manager.engine)` |
| 2 | `daemon/api.py:1300-1302` | `recover_stuck_messages_on_startup(manager._queue_repository, get_boot_epoch())` — **MQ boot recovery**. Comment at `:1293-1299` places it "AFTER capture_boot_epoch … and BEFORE setup_worker_pool (no claimer may start against the stranded rows)" |
| 3 | `daemon/api.py:1331` | `manager.setup_worker_pool()` — **the worker pool begins claiming tasks** |
| 4 | `daemon/api.py:4231` | `continue_running_instances_after_restart(...)` (auto-continue boot pass) |
| 5 | `daemon/api.py:4236` | `sweep_orphaned_live_turns(...)` (task-less orphan sweep) |
| 6 | `daemon/api.py:4247` | `surface_stranded_running_instances(...)` |
| 7 | `daemon/api.py:4290` (comment) | boot-consistency reconciler — `daemon/services/boot_consistency_reconciler.py:116-119` verbatim: "Wired in ``daemon/api.py`` immediately AFTER ``sweep_orphaned_live_turns`` in the lifespan BODY block" |

**Consequence for "a boot reconcile heals a crash between steps":** the MQ reset at step 2 runs **before** the worker pool exists at step 3, and the auto-continue passes run **after** the pool is already claiming. So a message row reset to `ready` at step 2 can be claimed and turned into a live turn at step 3, before any of the auto-continue/orphan passes get a chance to reason about it.

### Q1.2 MASTER HEALER TABLE — one row per healer / reconciler / wake path

Columns: **Healer / path:function** · **register/run site** · **trigger & boot order** · **EXACT row selection (literal predicate)** · **action on selected rows** · **(a) can it bring a TERMINATED/COMPLETED instance back to a turn-starting state, or re-enqueue its queued messages?** · **(b) what makes a row look like a zombie / wedge / orphan to it** · **(c) the minimal property that makes it leave the row alone** · **idle + `last_activity_at` NULL treatment**.

---

**H1 — MissionStrandHealer, WAITING_CHILDREN strand**
`daemon/services/mission_strand_healer.py:356 start()` / `:374 _run()` / `:393 sweep_once()` / `:462 _find_wc_root_ids()`
· *trigger*: always-on periodic, default **300 s** (`:175 DEFAULT_MISSION_STRAND_HEAL_INTERVAL_SECONDS: int = 300`) — also **event-driven** on child completion (see Q9)
· *selection*: `:465-468` — `select(Instance.instance_id).where(Instance.status == InstanceStatus.WAITING_CHILDREN.value).where(Instance.parent_id.is_(None))`
· *action*: `:548` re-checks `if root.status != InstanceStatus.WAITING_CHILDREN.value` → skip; then terminalizes orphans via `InstanceLifecycleService.terminate_instance(orphan, terminal_reason="orphan_retired")` and drives the root through `ChildReportsService._process_child_completion_and_notify_parent`
· **(a)**: **NO.** Selection is exact status equality on `waiting_children`; a `superseded` row is not a candidate (INFERRED from `:465-468` + `:548`)
· **(b)**: status == `waiting_children` **and** zero pending bus watchers **and** zero READY/PROCESSING/RETRYING messages **and** zero PENDING tasks **and** zero PENDING/DEFERRED report injections **and** every non-root member matches the never-dispatched ghost signature with a TERMINAL direct parent older than `ORPHAN_MIN_AGE_SECONDS` (docstring `:26-40`)
· **(c)**: `status` literal equality + task/message/bus quiescence
· *idle+NULL*: **NOT APPLICABLE — the healer never reads `instances.last_activity_at`.** Docstring `:129-132` verbatim: "The age key is ``task.completed_at`` — NOT ``instances.last_activity_at``. The latter is FROZEN BY DESIGN for a running root". Docstring `:133-135`: "Roots with NO task row at all are NEVER swept — there is no completion proof". A never-ran idle instance has no task row → **never swept**.

---

**H2 — MissionStrandHealer, running-zombie strand**
`daemon/services/mission_strand_healer.py:454 sweep_running_zombies_once()` → `:889 _find_running_root_ids()`
· *trigger*: same 300 s tick (`:451-454` "Run in the SAME tick")
· *selection*: `:937-955` — `select(Instance.instance_id, Task.completed_at).join(Task, Task.id == latest_task_id).where(Instance.status == InstanceStatus.RUNNING.value).where(Instance.parent_id.is_(None)).where(Task.status == TaskStatus.COMPLETED.value).where(Task.completed_at.isnot(None)).order_by(Task.completed_at.asc()).limit(self._running_zombie_batch_cap)`; age ≥ `DEFAULT_RUNNING_ZOMBIE_AGE_BOUND_SECONDS = 7200` applied in Python at `:956-965`
· *action*: drives the root through the **production completion chain** (`ChildReportsService._process_child_completion_and_notify_parent`) — docstring `:108-118` "NEVER a raw status UPDATE and NEVER ``terminate_instance`` on the root"
· **(a)**: **NO.** Anchored on `status == running`. A superseded row is not a candidate.
· **(b)**: status == `running` **and** latest task row is terminal-COMPLETED with a stamp **and** no non-terminal task row **and** every descendant terminal **and** tree enumeration untruncated (≤ 256) **and** no pending question **and** bus/queue quiesced (docstring `:82-106`)
· **(c)**: `status == running` + `Task.status == COMPLETED` + `Task.completed_at` age
· *idle+NULL*: NOT APPLICABLE (keys on `task.completed_at`). A never-ran instance has no completed task → not a candidate.

---

**H3 — StaleRunningSweep**
`daemon/services/stale_running_sweep.py` (1740 lines); interval default 300 s, first tick immediate, kill-switch default ON (docstring `:99-104`)
· *selection*: docstring `:67-69` — "``status == 'running'`` (``waiting_children`` stays bus-owned … ``paused`` is operator domain — untouched; terminal rows are out by construction)"
· *action*: drives the production completion chain (docstring `:55-62` "NEVER a raw status UPDATE")
· **(a)**: **NO.** `status == 'running'` only
· **(b)**: 9 legs (docstring `:64-97`): running + no non-terminal task + no non-PROVEN-terminal message row + no open report injection + no fulfillable-pending bus watcher + mission-live guard says tree not live + no pending question + **positive completion evidence** + age bound
· **(c)**: `status == 'running'` + completion-evidence rows
· *idle+NULL*: Leg 8 requires positive completion evidence (a terminal-COMPLETED task row with a stamp, or a `completed` message row) — a never-ran instance has neither → **never a candidate**.

---

**H4 — MissionLiveGuard (read-side)**
`daemon/services/mission_live_guard.py:373 evaluate_mission_live()`; consumed by `child_reports.py:3606`, the watch-reconcile path, and the strand healer
· *selection*: `:998-1007` — `if status is not None and status not in TERMINAL_INSTANCE_STATUSES and not (skip_root and tree_id == instance_id) and not (discount_instance_id and tree_id == discount_instance_id): any_non_terminal = True`; strand exclusion at `:1023-1044` via `filter_never_dispatched_ids`
· *action*: **NONE — it is a READ-side verdict**, it HOLDS or RELEASES a completion gate; it never writes an instance row
· **(a)**: **NO direct revive.** But **INFERRED**: if `superseded` is **not** in the canonical terminal set, a superseded member counts as NON-TERMINAL → `any_non_terminal = True` → the tree reads as LIVE → the parent's completion is **held forever** (the mission never terminalizes). If `superseded` **is** in the set, the member is terminal and the tree can complete.
· **(b)**: 6 h orphan timeout `MISSION_LIVE_ORPHAN_TIMEOUT_SECONDS: int = 6 * 60 * 60` (`:267`); `ORPHAN_MIN_AGE_SECONDS: int = 60` (`:345`)
· **(c)**: `status not in TERMINAL_INSTANCE_STATUSES` (canonical) + witness rows
· *idle+NULL*: **The in-walk `last_activity_at` anchor was DELETED** — `:1008-1012` verbatim: "liveness-instrument-truth (P3-2): the in-walk activity anchor is DELETED. The zombie backstop is now anchored to witness rows". The guard **never reads `instances.last_activity_at`**.

---

**H5 — WatchReconcileSweep**
`daemon/services/watch_reconcile_sweep.py:186 start()` / `:233 sweep_once()` / `:260` → `JobQueueService.reconcile_held_watches_for_instance` at `daemon/services/job_queue_service.py:812`; interval default **300 s** (`watch_reconcile_sweep.py:88`)
· *selection*: `job_queue_service.py:880` — `self._watcher_repo.get_active_watches()` (ALL active `JobWatcher` rows), scoped by `watch.instance_id != instance_id` at `:898-899`
· *action*: CAS-claims + delivers held `mission_terminal` watchers through `notify_watchers`; **zombie-GC leg** retires rows whose `job_id` no longer resolves AND whose mission liveness is terminal/unresolvable
· **(a)**: **NO direct instance-row write.** INFERRED: delivery routes to "the per-watcher instance queue" → an enqueue into a superseded parent. And the zombie-GC leg uses `evaluate_mission_live` — a superseded mission reads as **non-terminal** if `superseded` ∉ the canonical set → the watcher row is **NOT retired** (it stays armed).
· **(b)**: a watcher row whose `job_id` no longer resolves AND whose mission liveness is terminal/unresolvable
· **(c)**: `JobWatcher` rows + mission liveness via `evaluate_mission_live`
· *idle+NULL*: NOT APPLICABLE (selects on watcher rows).

---

**H6 — WaitingChildrenWatchdog (wedge + hang notices)**
`daemon/services/waiting_children_watchdog.py:2000 run_once()`; `:3191 run_waiting_children_watchdog_loop()`
· *selection*: parents `daemon/repositories/instance/repository.py:4001-4014` — `select(Instance.instance_id).where(Instance.status == InstanceStatus.WAITING_CHILDREN.value)`; children `daemon/repositories/instance/repository.py:4159-4170` — `FROM instances WHERE parent_id = :parent_id AND status NOT IN ({terminal_csv}) AND status != 'paused' AND status != 'waiting_children' AND last_activity_at IS NOT NULL AND {age_expr} > :threshold_seconds`
· *action*: enqueues **hang / wedge / escalation / release NOTICES** as messages into the parent (no status flip of the parent)
· **(a)**: **NO revive.** INFERRED: if `superseded` ∉ `_WAITING_CHILDREN_HUNG_TERMINAL_SET` (`:3994-3999`) then a superseded CHILD is "hung" → the parent gets a **hang notice** (a spurious wake). If superseded ∈ that set → the child is excluded from the hung set → the parent is told it has a dead child.
· **(b)**: a child that is non-terminal, not paused, not waiting_children, and whose `last_activity_at` age > threshold
· **(c)**: `status` filters + `last_activity_at` age
· *idle+NULL*: **VERIFIED — NULL is EXCLUDED.** `repository.py:4167` `AND last_activity_at IS NOT NULL`; docstring `:4204-4209` verbatim: "``last_activity_at IS NULL`` rows are skipped by the SQL predicate (they evaluate NULL, never True, under ``>``). Such rows indicate an instance that was never heartbeated after creation — extremely rare in production but possible during the warm-up window. The watchdog will catch them on a later tick after ``last_activity_at`` is populated." → **a never-ran instance is invisible to the hang detector.**

---

**H7 — MessageQueueBootRecovery (BOOT step 2)**
`daemon/services/message_queue_boot_recovery.py:63 recover_stuck_messages_on_startup()` ← `daemon/api.py:1301-1302`
· *selection*: `daemon/repositories/message_queue/repository.py:577-597 find_stuck_messages_before(boot_epoch)` — `select(MessageQueue).where(MessageQueue.status == MessageStatus.PROCESSING.value, (MessageQueue.last_activity_at.is_(None)) | (MessageQueue.last_activity_at < boot_epoch))`
· *action*: `:599-624 reset_stuck_message_to_ready` — guarded CAS: `UPDATE message_queue SET status = 'ready', processing_started_at = NULL WHERE message_id = :mid AND status = 'processing' AND NOT EXISTS (SELECT 1 FROM instances i WHERE i.instance_id = message_queue.instance_id AND i.status IN (<TERMINAL_INSTANCE_STATUSES>)) AND NOT EXISTS (SELECT 1 FROM task t WHERE t.message_id = message_queue.message_id AND t.status IN ('running','paused'))`
· **(a)**: **CONDITIONAL — the single most important boot hazard.** The guard uses the CANONICAL set (`:621` → `daemon/constants.py:1061`). **IF `superseded` ∈ the canonical set → the row is skipped (VERIFIED). IF NOT → the row is reset to `ready` → the worker pool (started at `api.py:1331`, AFTER this pass) claims it → a turn starts on the superseded instance.**
· **(b)**: a message row in `processing` whose `last_activity_at` is NULL or older than the boot epoch
· **(c)**: message-row status + boot epoch + the canonical instance terminal set
· *idle+NULL*: The NULL branch **IS** selected here (`last_activity_at.is_(None)` is an explicit OR arm at `:596`) — but the row must still be `processing` and belong to the superseded instance.

---

**H8 — AutoContinue boot pass (BOOT steps 4–6)**
`daemon/services/auto_continue_boot_pass.py:461 continue_running_instances_after_restart()` ← `daemon/api.py:4231`; `:956 sweep_orphaned_live_turns()` ← `api.py:4236`; `:1285 surface_stranded_running_instances()` ← `api.py:4247`
· *selection*: `daemon/repositories/task/repository.py:1926-1962` — `select(Task).where(Task.status == TaskStatus.RUNNING.value).where(Task.task_type.in_([PROCESS_MESSAGE, PROCESS_REPORT])).where(Task.cancel_requested == False).where((Task.auto_continued_at.is_(None)) | (Task.auto_continued_at < boot_epoch)).where(col(Task.instance_id).not_in(select(Instance.instance_id).where(Instance.status.in_([PAUSED, TERMINATED, COMPLETED, ERROR, FAILED, WAITING_CHILDREN]))))`
· *action*: `:644` `manager._has_checkpoint(instance_id)` → `:692` schedules a **silent resume** (`_schedule_explicit_handle_resume`) → `:726` `task_repo.mark_task_auto_continued(task.id, boot_epoch)`
· **(a)**: **YES (indirect) — unless the local 6-status list is extended.** The exclusion list at `task/repository.py:1949-1956` is a LOCAL literal that does **not** include `superseded` → a superseded instance's RUNNING PROCESS_MESSAGE/PROCESS_REPORT task **is a boot auto-continue candidate** → the boot pass resumes the turn. **This is exactly the "boot recovery must not re-enqueue a superseded instance's queued messages" obligation.**
· **(b)**: a RUNNING PROCESS_MESSAGE/PROCESS_REPORT task whose instance is not in the 6-status list
· **(c)**: task status + `auto_continued_at` epoch CAS + a LOCAL instance-status exclusion list
· *idle+NULL*: NOT APPLICABLE — selection is task-anchored; an instance with no task row is not a candidate.

---

**H9 — BootConsistencyReconciler (BOOT step 7)**
`daemon/services/boot_consistency_reconciler.py:341 reconcile_boot_consistency()`; order note at `:114-119`
· *selection*: `daemon/repositories/task/repository.py:2500-2609 find_boot_consistency_candidates` — all three families gated `WHERE i.status = 'running'` (`:2579`, `:2602`, and the third family)
· *action*: Tier-1 re-mints Event content + schedules a resume; Tier-2 `terminate_instance(orphan_retired)`; non-root `completed_task` finalized to COMPLETED (`:455`)
· **(a)**: **NO.** `status = 'running'` only. Also `task/repository.py:2187-2218 classify_stranded_running_instances` selects `Instance.status == InstanceStatus.RUNNING.value` only.
· **(b)**: `status = 'running'` + a per-epoch CAS `boot_re_drive_at`
· **(c)**: `status = 'running'` + task/mq absence or blocking shapes
· *idle+NULL*: NOT APPLICABLE (status-anchored). `task/repository.py:2225-2229` falls back to `created_at` when `last_activity_at` is NULL, and classifies such a row `"3"` (ambiguous) at `:2243-2244` — but only for RUNNING rows.

---

**H10 — Zombie-instance reaper (periodic, job-queue cleanup pass)**
`daemon/services/job_queue_service.py:2369-2402` (`cleanup_non_terminal_jobs`) → `daemon/repositories/instance/repository.py:2695 find_zombie_instances()` (SQL builder `:2581-2690`)
· *selection* (**re-read by assembler: confirmed**): `repository.py:2664` `WHERE i.status NOT IN ({terminal_csv})` (CSV baked from `:2555-2560`) **AND** anti-joins for live JobItems (`:2665-2682`, with the defer-lane self-shield exemption at `:2677-2681`) / live Tasks (`:2683-2687`) / non-terminal children (`:2688-2692`)
· *action* (**re-read by assembler: confirmed**): `job_queue_service.py:2379` TOCTOU re-check (`if self._has_live_work(zid)` → skip) then **`:2394 await self._instance_manager.terminate_instance(zid)`** — a full cascade terminate
· **(a)**: **NO revive — but it TERMINATES.** INFERRED: because `_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN` is a LOCAL 4-tuple, a superseded instance with no live work **matches the zombie scan** and is terminated with the generic reason — the "superseded" semantic is erased from the audit trail. Adding `superseded` to that tuple makes the reaper leave it alone.
· **(b)**: status not in the zombie-scan terminal set **and** no live JobItem **and** no live Task **and** no non-terminal child
· **(c)**: status-set membership + three anti-joins
· *idle+NULL*: NOT APPLICABLE — the scan uses **anti-joins, not `last_activity_at`**. A never-ran **idle** instance with no job items, no tasks and no children **matches the zombie scan** (idle ∉ terminal set) and is terminated.

---

**H11 — JobRecoveryService (drift reconcile)**
`daemon/services/job_recovery_service.py`; `_is_instance_alive` at `:575`
· *selection*: `:575 return instance_status in ALIVE_INSTANCE_STATUSES` (canonical 5: idle, running, paused, queued, waiting_children — `daemon/constants.py:1119-1125`); `:588 return instance_status in _TERMINAL_INSTANCE_STATUSES` (LOCAL 4-set `:88-93`)
· *action*: cancels / re-drives **JobItems** (not instance rows)
· **(a)**: **NO.** A `superseded` instance is neither alive nor terminal-by-the-local-set → falls to the not-alive branch → its JobItem is cancelled, not revived. Good posture for us.
· **(b)**: an instance that is not in the 5-member alive set
· **(c)**: `ALIVE_INSTANCE_STATUSES` (canonical)
· *idle+NULL*: NOT APPLICABLE (status-set membership only).

---

**H12 — ChildReportsService (child-report delivery → wakes a parent)**
`daemon/services/child_reports.py:1385-1396 _fire_terminal_child_and_deliver`; `:1038-1072 _emit_terminal_via_bus`; `:861`
· *selection*: `:1385-1388` — `target_status = target_statuses.get(fu.target_instance_id)`; `if target_status is not None and target_status in TERMINAL_INSTANCE_STATUSES:` → **dead-letter skip**, "the enqueue is skipped"
· *action*: enqueues the completion report into the PARENT's queue (the wake)
· **(a)**: **INDIRECT.** If `superseded` ∈ canonical set → the fired watcher is **dead-lettered, no enqueue** (VERIFIED `:1389-1396`). If NOT → the superseded parent WOULD be enqueued → a turn starts. Separately `:5432 Instance.status.not_in(TERMINAL_INSTANCE_STATUSES)` (the active-children count) — a superseded CHILD not in the set ⇒ counted ACTIVE ⇒ the parent waits forever (wedge).
· **(b)**: the target parent's status (for the dead-letter), the child's status (for active-children)
· **(c)**: canonical `TERMINAL_INSTANCE_STATUSES`
· *idle+NULL*: NOT APPLICABLE (status-set membership only).

---

**H13 — ReportDeliveryRecoveryService (RDRS) — a DIRECT revive path**
`daemon/services/report_delivery_recovery.py:1795-1823` (revival seam)
· *selection*: `:1796 _root_terminal, _root_id = self._ancestor_root_is_terminal(parent_id)`; `:1797 if _root_terminal: return False` (suppress)
· *action*: `:1818-1823` — **`asyncio.run_coroutine_threadsafe(self._manager._revive_terminal_instance(parent_id), …).result(timeout=8.0)`**
· **(a)**: **YES — a DIRECT revive path.** If `superseded` is in the hardcoded 4-tuple at `manager.py:13206/13230`, `_revive_terminal_instance` flips it back to `RUNNING`. The lane's own docstring `:1774-1777`: "``manager._revive_terminal_instance`` itself are UNTOUCHED — real message flow keeps reviving terminal rows through its own seams".
· **(b)**: a DEFERRED/PENDING report-injection row whose recipient is a terminal instance whose tree root is NOT terminal
· **(c)**: the recipient + ancestor-walk root status
· *idle+NULL*: NOT APPLICABLE.

---

**H14 — InstanceMessagingService, TURN-START chokepoint**
`daemon/services/instance_messaging.py:4706-4719` (inside `_process_message_with_tracking`, defined `:4620`)
· *selection*: n/a — it is unconditional at the top of the funnel
· *action*: `:4706-4711` — `_reactivate = getattr(self._manager, "_revive_terminal_instance", None)`; `await _reactivate(instance_id)` — "Best-effort fail-open: a failed flip never blocks the turn"
· **(a)**: **YES — the widest revive funnel.** Every lane that bypasses enqueue (child-completion PROCESS_REPORT delivery, cascade-resume, `resume_processing_job`) converges here (docstring `:4690-4697`).
· **(b)**: any dispatched message/task targeting the row
· **(c)**: the instance's terminal status (hardcoded 4-tuple at `manager.py:13206`)
· *idle+NULL*: NOT APPLICABLE.

---

**H15 — InstanceMessagingService, `_prepare_enqueued_message`**
`daemon/services/instance_messaging.py:2931 _prepare_enqueued_message()`; revival blocks at `:3253-3258` and `:3365-3376`; Task creation `:3297-3321`
· *selection*: `:3365-3370` — `is_terminal_revival = previous_status in (COMPLETED, TERMINATED, ERROR, FAILED)`; `:3371-3376` — `if instance.status in (IDLE, WAITING_CHILDREN) or is_terminal_revival: instance.status = RUNNING`
· *action*: mints a `Task(status=PENDING)` row at `:3297-3321` **unconditionally** (except the `deferred_pause_marker_set` branch `:3284-3295`)
· **(a)**: **SUBTLE — and dangerous.** A `superseded` status is **not** flipped to RUNNING (it is neither IDLE/WAITING_CHILDREN nor in the hardcoded 4), **but the PENDING Task IS still minted** → the worker pool claims it → the turn starts → the turn-start chokepoint then calls `_revive_terminal_instance`. A superseded row can therefore be woken *without* any status flip.
· **(b)**: the target's status at enqueue time
· **(c)**: the hardcoded 4-tuple (local, not the canonical set)
· *idle+NULL*: NOT APPLICABLE.

---

**H16 — `manager._revive_terminal_instance` — the write**
`daemon/manager.py:13149-13258`
· *selection* (**re-read by assembler: confirmed**): `:13205-13212` — `terminal = (inst.status in (COMPLETED, TERMINATED, ERROR, FAILED))`; re-checked under the write guard at `:13230-13235`
· *action* (**re-read by assembler: confirmed**): `:13237 inst_row.status = InstanceStatus.RUNNING.value`; `:13240 inst_row.last_activity_at = now_utc_naive()`; `:13241 inst_row.version = (inst_row.version or 1) + 1`; `:13250 session.commit()`
· **(a)**: **YES — this is the write.** It is the *only* place a terminal row is flipped back to RUNNING.
· **(b)**: a row whose status is one of the hardcoded 4
· **(c)**: status membership in a LOCAL 4-tuple
· *idle+NULL*: NOT APPLICABLE.

---

**H17 — `tools/instance.py _route_send_message`**
`daemon/tools/instance.py:1634-1747`; `:1741-1742`
· *selection*: `:1741 if prior_status in TERMINAL_INSTANCE_STATUSES: return ("enqueue-revive", prior_status)` — uses the **CANONICAL** set (imported at `:40`)
· *action*: routes to `manager.enqueue_message(...)` which revives
· **(a)**: **INDIRECT — via the canonical set.** If `superseded` ∈ canonical set → route is `enqueue-revive` → the enqueue path mints a Task → turn starts. **So adding `superseded` to the canonical set actually WIDENS this path unless the enqueue path also refuses.**
· **(b)**: the target's status at routing time
· **(c)**: canonical `TERMINAL_INSTANCE_STATUSES`
· *idle+NULL*: NOT APPLICABLE.

---

**H18 — Task claim gate (`claim_pending_task`) — the gating chokepoint**
`daemon/repositories/task/repository.py:4217 claim_pending_task()`; predicate `:4802-4824`; binds `:5021-5022`
· *selection* (**re-read by assembler: confirmed**): `task.task_type = :heartbeat_emit_stuck` **OR** `instance_id NOT IN (SELECT instance_id FROM instances WHERE status IN (:status_paused, :status_terminated))` — **only two statuses are excluded**; `completed`/`error`/`failed` are all claimable
· *action*: claims the PENDING task → the turn runs
· **(a)**: **YES (the gating chokepoint).** A `superseded` instance's PENDING task **is claimable** unless `superseded` is added to this 2-status list — **and the `heartbeat_emit_stuck` disjunct bypasses the whole status exclusion, so a superseded instance's `heartbeat_emit_stuck` task stays claimable no matter what the status list says.**
· **(b)**: an instance whose status is not exactly `paused` and not exactly `terminated`
· **(c)**: a LOCAL 2-status list (+ a disjunct that must ALSO be gated)
· *idle+NULL*: NOT APPLICABLE.

---

**H19 — ScheduledFireSupervisor**
`daemon/services/scheduled_fire_supervisor.py` (kill-switch default ON; `ENSEMBLE_SCHEDULED_FIRE_SUPERVISOR` precedent cited at `stale_running_sweep.py:100-101`)
· *selection*: `:86 _DEAD_INSTANCE_STATUSES = ("terminated", "error", "failed")` — docstring `:79-82` verbatim: "'completed' is DELIBERATELY ABSENT: it is the REUSABLE between-turns status … so an instance sitting at 'completed' says NOTHING about whether its fire delivered"
· *action*: re-drives a stale fire against the instance (wakes it)
· **(a)**: **YES (indirect).** A `superseded` instance is NOT in `_DEAD_INSTANCE_STATUSES` → the supervisor **re-drives the fire against it** → it is woken. **No row property in the canonical terminal set suffices here — this local 3-tuple must change.**
· **(b)**: an instance whose status is not one of the 3 "genuinely dead" states
· **(c)**: a LOCAL 3-status tuple
· *idle+NULL*: NOT APPLICABLE.

---

**H20 — ScheduleFireNotify**
`daemon/services/schedule_fire_notify.py:78 _worker` / `:181 notify_schedule_fire`
· *selection*: `:119 if status_str in TERMINAL_INSTANCE_STATUSES:` → drop with `reason=f"creator_terminal:{status_str}"` (`:120-129`)
· *action*: `:154 await enqueue_fn(instance_id=creator_instance_id, …)` (the wake)
· **(a)**: **NO, IF `superseded` ∈ the canonical set** — the fire is dropped as `creator_terminal:superseded`. This is the clean "release the schedule" path.
· **(b)**: the creator instance's status
· **(c)**: canonical `TERMINAL_INSTANCE_STATUSES`
· *idle+NULL*: NOT APPLICABLE.

---

**H21 — DependencyBus watcher fulfilment (the "watch" release)**
`daemon/services/dependency_bus.py:470-491 watcher_row_is_fulfillable`; `:1330 rearm_watch_cache`; `:1292 pending_watchers`
· *selection*: `:455 INSTANCE_TERMINAL_SET: frozenset[str] = TERMINAL_INSTANCE_STATUSES` (aliases the canonical set); `:491 return status not in INSTANCE_TERMINAL_SET`
· *action*: the predicate decides whether a watcher row is FULFILLABLE (fires) or parked
· **(a)**: **NO, IF `superseded` ∈ the canonical set** — a watcher whose watched CHILD is superseded becomes UNFULFILLABLE → the park holds → the watcher never fires. This is the clean "release the watch" path.
· **(b)**: the watched child's instance status
· **(c)**: canonical `TERMINAL_INSTANCE_STATUSES` (aliased)
· *idle+NULL*: NOT APPLICABLE.

---

**H22 — StalePauseSweep (releaser only)**
`daemon/services/stale_pause_sweep.py:326 sweep_stale_pauses`; `:558 sweep_now`; selection `daemon/repositories/instance/repository.py:1232 find_stale_paused_instances`
· *selection*: `repository.py:1262` — "**The parked stratum** — ``instances.status = 'paused'``"; plus the `question_paused` metadata marker (`:1247-1255`) and the task-reason discriminator (`:1269-1276`)
· *action*: un-pauses a QUESTION-paused instance (`question_pause_set.unpause_instance_after_question_pause`)
· **(a)**: **NO.** A superseded instance is not `paused` → not a candidate. Module docstring `:43` — "sweeper NEVER finalizes an instance (never writes a terminal status)".
· **(b)**: status == `paused` + `question_paused` marker + a PAUSED task with a question-cascade reason
· **(c)**: status + metadata marker + task suspension_reason
· *idle+NULL*: NOT APPLICABLE.

---

**H23 — QuestionPauseSet (durable paused-set)**
`daemon/services/question_pause_set.py:111-125` (metadata keys), `:317-343` merge, `:378-393` drop
· *selection*: `instances.metadata["question_paused_set"]` / `["question_paused"]`
· *action*: records / clears the paused set
· **(a)**: **NO.**
· **(b)**: a `question_paused` marker
· **(c)**: metadata
· *idle+NULL*: NOT APPLICABLE.

---

**H24 — JobLockSweep** — `daemon/services/job_lock_sweep.py` · job lock rows, not instance rows · reclaims job locks · **(a) NO** (locks only) · **(b)** a stale job lock · **(c)** lock ownership/age · *idle+NULL* NOT APPLICABLE.

---

**H25 — CheckpointPrune** — `daemon/services/checkpoint_prune.py:164 prune_unreferenced_blobs` · prunes unreferenced BLOBS (not checkpoints) · **(a) NO** — it does not touch instance rows and does not delete checkpoints; the checkpoint rows (which a revive would resume from) survive · **(b)** an unreferenced blob · **(c)** reference counts · *idle+NULL* NOT APPLICABLE.

---

**H26 — JobFeedbackObserver (finalize / idempotency guard)**
`daemon/services/job_feedback_observer.py:111-117`; used at `:3216`, `:3812`, `:4676`
· *selection*: `_TERMINAL_INSTANCE_STATUSES` = 4 **+ PAUSED** (`:116` "question() tool — guard against PAUSED → COMPLETED overwrite")
· *action*: skips finalize / idempotency-guard on terminal rows
· **(a)**: **INDIRECT RISK — a superseded row could be OVERWRITTEN.** If `superseded` ∉ this local set, the finalize path does not treat the row as terminal → it may write a terminal status over it, erasing the "superseded" semantic.
· **(b)**: the instance's status
· **(c)**: a LOCAL 5-status set (4 + PAUSED)
· *idle+NULL*: NOT APPLICABLE.

---

**H27 — HuskRecovery / OrphanWatcherSweep / BootSubprocessSweep / BlueprintLeaseReaper / BashSpawnReaper**
`daemon/services/husk_recovery.py` (1841), `orphan_watcher_sweep.py` (580), `boot_subprocess_sweep.py`, `blueprint_lease_reaper.py`, `bash_spawn_reaper.py`
· *selection*: husk `:376 if instance_status == "running"` / `:383 if instance_status == "idle"`; `:902-964` uses canonical `TERMINAL_INSTANCE_STATUSES`; bash_spawn_reaper `:2364 if status in TERMINAL_INSTANCE_STATUSES`
· **(a)**: husk keys on `running`/`idle` — a superseded row is neither → not a candidate. bash_spawn_reaper treats a superseded row as terminal if it is in the canonical set → it SKIPS the spawn (good).
· **(b)**: status equality on `running`/`idle`; canonical set for the bash reaper
· **(c)**: status
· *idle+NULL*: NOT APPLICABLE.

---

### Q1.3 (c) — the MINIMAL property set a `superseded` row must have

Derived (INFERRED) from the per-healer "what it keys on" column above. The minimal set is **not one property**; it is a conjunction of four:

**P1 — `instances.status` must be a NEW value that is NOT equal to any of the live postures** (`running`, `waiting_children`, `idle`, `queued`, `paused`, `waiting`). This alone excludes the strand healer (`:466`, `:949`), the stale-running sweep (docstring `:67`), the boot-consistency reconciler (`task/repository.py:2579`, `:2602`), the zombie reaper (only if the local set is extended), the WC watchdog's parent list (`repository.py:4011`), and the husk classifier (`husk_recovery.py:376`/`:383`). — VERIFIED per site.

**P2 — `superseded` MUST be a member of the canonical `TERMINAL_INSTANCE_STATUSES`** (`daemon/constants.py:1061`), because the release semantics live there:
- the MQ boot reset skip (`message_queue/repository.py:621`)
- the child-report dead-letter (`child_reports.py:1386-1396`)
- the schedule-fire drop (`schedule_fire_notify.py:119`)
- the dependency-bus watch park (`dependency_bus.py:455`, `:491`)
- the queue-stats short-circuit (`instance_messaging.py:7076`)
- the active-children count (`child_reports.py:5432`)

**INFERRED:** P2 is necessary but **not sufficient** — see P3.

**P3 — `superseded` must be added to the LOCAL exclusion/claim lists that a canonical-set membership does NOT reach.** Concretely, at minimum:
- `daemon/repositories/task/repository.py:1949-1956` (auto-continue boot candidate exclusion — the 6-status list) — **otherwise the boot pass resumes a superseded instance**;
- `daemon/repositories/task/repository.py:4823` (the task claim gate's `status IN (:status_paused, :status_terminated)`) **and the `heartbeat_emit_stuck` disjunct at `:4802`** — **otherwise the PENDING task of a superseded instance is claimed and the turn runs**;
- `daemon/manager.py:13206-13211` and `:13230-13235` (`_revive_terminal_instance`'s hardcoded 4-tuple) — **otherwise the turn-start chokepoint flips the row back to RUNNING**;
- `daemon/services/scheduled_fire_supervisor.py:86` (`_DEAD_INSTANCE_STATUSES`) — **otherwise the supervisor re-drives a schedule against it**;
- `daemon/services/instance_messaging.py:3253-3258` and `:3365-3370` (`is_terminal_revival`) + the Task-mint at `:3297-3321`;
- `daemon/repositories/instance/repository.py:2555-2560` (`_TERMINAL_STATUSES_FOR_ZOMBIE_SCAN`) — otherwise the reaper terminates it and erases the semantic;
- `daemon/repositories/instance/repository.py:3994-3999` (`_WAITING_CHILDREN_HUNG_TERMINAL_SET`) — otherwise the parent gets a spurious hang notice;
- `daemon/services/child_reports.py:517-521` (`_TERMINAL_REARM_STATUSES`) — see the resurrection warning below;
- `daemon/services/job_feedback_observer.py:111-117` (finalize guard) — otherwise the finalize overwrites the status;
- `daemon/repositories/room/models.py:166-171` — **required or the enum-totality pin test REDDENS** (`room/models.py:162-164`).

**⚠ P4 — a resurrection trap specific to `_TERMINAL_REARM_STATUSES`:** `daemon/services/child_reports.py:510-516` verbatim — "Post-M-2 value: TERMINATED is EXCLUDED — a re-armed TERMINATED root would become claimable (**the claim gate excludes only PAUSED/TERMINATED for all task types**), a resurrection path that T1 (unreachable for terminated rows) would never trigger." **INFERRED:** adding `superseded` to `_TERMINAL_REARM_STATUSES` WITHOUT first adding it to the claim gate's 2-status list at `task/repository.py:4823` re-introduces exactly the resurrection the comment forbids. **Order matters: claim gate first.**

**P5 — the row must not be re-armed / re-woken by anything that keys on `instances.parent_id` + a live descendant.** The dependency-bus park (`dependency_bus.py:470-491`) and the active-children count (`child_reports.py:5432`) both use the canonical set, so P2 covers them.

**Healers for which NO row property suffices (the healer itself must change):**
1. `daemon/services/scheduled_fire_supervisor.py:86` — `_DEAD_INSTANCE_STATUSES` deliberately EXCLUDES `completed` for a documented reason; a `superseded` row is neither dead nor alive in its vocabulary → the supervisor re-drives. The healer must learn the new status (or be given an explicit "never re-drive a superseded instance" rule).
2. `daemon/repositories/task/repository.py:1949-1956` — the auto-continue boot pass: this is a **re-enqueue at boot**, which the brief names explicitly. It is a query change, not a row property.
3. `daemon/repositories/task/repository.py:4802-4824` — the task claim gate is the single chokepoint that decides "may a turn start"; adding a status to it is the load-bearing fix — **and the `heartbeat_emit_stuck` disjunct must be gated too** (re-read by the assembler).
4. `daemon/manager.py:13206-13235` — `_revive_terminal_instance` hardcodes its own 4-tuple; a new status must be either explicitly added (so it is revived) or explicitly excluded (so it is not) — **the default today is "not terminal → returns True, 'no revival needed', but the turn still runs"**.

### Q1.4 The Emperor's exact defect, located (cross-reference to the sibling doc)

`daemon/sources/mapper.py:410-418` — on `/new` (`force_new=True`) the mapper **deletes the mapping row and creates a new instance; the old instance is NOT terminated**:

```python
if force_new:
    logger.info(f"force_new=True: Deleting existing mapping: … old_agent_instance_id={mapping['agent_instance_id']}")
    self.source_repo.delete_instance_mapping(mapping["mapping_id"])
```

The old instance id is in hand at that moment (`mapping['agent_instance_id']`, `:416`) — i.e. **the supersede handle already exists at the `/new` site** and needs no new discovery. The `/new` branch itself is `daemon/sources/registry.py:1337-1378` (it returns without a durable enqueue). VERIFIED.
(Cross-reference: `01-investigation-turn-start-surfaces.md` §Q5.5 "The `/new` supersession path (the site that must change)" — the sibling doc owns that path's full walk; this document owns only the conclusion that the handle is already in hand.)

---

## Q1.x — NEGATIVE-CONTROL BASELINE (addendum (b))

**Why this section exists.** The house has an OPEN lost-parent-wake class (board item `wi-c888fc93`, given context — not read): a parent whose turn ended was not re-started when the thing it waited for arrived; its closure datum is that an enqueued nudge **DID** wake an idle root about a minute later. Every wake / revive / heal / resume path is therefore load-bearing in the **other** direction as well: this feature's fence must be **surgical — ZERO behaviour change for every NON-superseded instance**.

**Change-class vocabulary (as given):**
- **[ADD-A-MEMBER]** — pure widening of a status set with a value no existing row has → zero behaviour delta for existing rows.
- **[ADD-AN-EXCLUSION]** — pure additional conjunct such as `AND status != 'superseded'` → zero delta for existing rows.
- **[RESTRUCTURE]** — the predicate or the healer must be rewritten, or the healer has no row property to key on → behaviour-delta risk for other rows (named per site).

### Q1.x.1 — The wake paths (per path: today's literal selection + action + change class)

| # | Wake path | site | today's action | would a superseded row be refused? | change class |
|---|---|---|---|---|---|
| **W1** | **Agent-driven `instance_nudge`** — "inject a message into any instance" | `daemon/tools/instance_ops.py:1603 instance_nudge` | `:1698-1704` — if a live graph task exists → `manager.set_injection(target_id, message, source=f"instance_ops:{caller_instance_id}")` (RAM-FIFO injection); `:1706` else → `await manager.enqueue_message(target_id, message, source=...)` (durable enqueue) | **NO — there is no status-based refusal.** `:1653-1654` computes `terminal = {"completed","terminated","error","failed"}` / `would_revive = info.get("status") in terminal` **for the dry-run preview field only** (`:1674`); it does not gate the mutation. The only refusals are `self-surgery-refused` (`:1638-1649`) and `instance-not-found` (`:1651-1652`). **A superseded row would be enqueued and woken.** | **[ADD-AN-EXCLUSION]** needed at `:1698-1706` (zero delta — no existing row has that status). |
| **W2** | **`instance_reclaim`** — "revive a TERMINAL instance with a documented message" | `daemon/tools/instance_ops.py:1447`; predicate `:1470-1471 terminal = {"completed","terminated","error","failed"}` | `:1480-1500` REFUSES a non-terminal target with `target-not-terminal`; `:1539 await manager.enqueue_message(...)` for a terminal target | **NO CHANGE NEEDED — already safe by default.** A `superseded` row is NOT in the local 4-set ⇒ it hits the `target-not-terminal` refusal at `:1480`. ⚠ The failure direction flips if `superseded` is ADDED to that set: reclaim would then REVIVE it. **This local set must be left alone.** (House precedent for the refusal copy: `:1494-1498` names `instance_mark(marker='park')` and warns "Do NOT nudge an idle, evidence-free instance — a nudge DISPATCHES a context-free turn".) | **NO CHANGE — already safe** (do NOT add the status to this set). |
| **W3** | **Job-event notifier** (`[JOB_EVENT]` fan-out to armed watchers) | `daemon/services/work_notifier.py:1571-1575` (**re-read by assembler: confirmed** — no instance-status check) and the non-claiming lane `:1970-1974` | enqueues the event envelope into the watcher's instance queue | **NO — there is NO instance-status check at either enqueue site.** A superseded instance that still holds an armed `JobWatcher` row **would be woken by a job-event fire.** | **[ADD-AN-EXCLUSION]** at both enqueue sites, **or** the watcher row must be **released** at supersede time (the latter is the design's own "release the watch" obligation). |
| **W4** | **Child-report delivery** (a child's completion wakes its parent) | `daemon/services/child_reports.py:1385-1396` — `target_status in TERMINAL_INSTANCE_STATUSES` → dead-letter skip | enqueues the completion report into the parent's queue | **YES, IF `superseded` ∈ the canonical set** — the fired watcher is dead-lettered, no enqueue. Zero delta for existing rows. | **[ADD-A-MEMBER]** on `daemon/constants.py:1061`. |
| **W5** | **Room delivery** (a room post wakes a member) | `daemon/services/room_delivery.py:488` (status read) → `:498` terminal → parent-proposal; `:512` paused → park+audit; `:521` running → injection; **else (idle / queued / waiting) → the durable enqueue lane** | enqueues the post into the member's queue | **YES, IF `superseded` ∈ `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`** (`daemon/repositories/room/models.py:166-171`, the set consulted at `room_delivery.py:498` and `:737`). ⚠ This also **reddens the enum-totality pin** (`room/models.py:162-164`). | **[ADD-A-MEMBER]** on `daemon/repositories/room/models.py:166-171`. |
| **W6** | **Schedule fire** (a scheduled job wakes its creator) | `daemon/services/schedule_fire_notify.py:119` → `:154 await enqueue_fn(instance_id=creator_instance_id, ...)` | enqueues the fire into the creator's queue | **YES, IF `superseded` ∈ the canonical set** → the fire is dropped as `creator_terminal:superseded`. | **[ADD-A-MEMBER]** on `daemon/constants.py:1061`. |
| **W7** | **Dependency-bus watch** (a watched child's terminal fires the parent's follow-up) | `daemon/services/dependency_bus.py:455` + `:470-491` → `:491 return status not in INSTANCE_TERMINAL_SET` | the parked/unparked decision for a `dependency_watchers` row | **YES, IF `superseded` ∈ the canonical set** → the watcher becomes UNFULFILLABLE (parked) → never fires. | **[ADD-A-MEMBER]** on `daemon/constants.py:1061` (the alias at `:455` then follows). |
| **W8** | **`send_message` (agent-to-agent)** | `daemon/tools/instance.py:1741-1742` → `manager.enqueue_message(...)` | enqueues; the enqueue path may flip the row to RUNNING | **COUNTER-INTUITIVE: adding `superseded` to the canonical set WIDENS this path** (it moves the row from the `enqueue` branch to the `enqueue-revive` branch) — the refusal must come from the enqueue path itself, not from the routing. | **[RESTRUCTURE]** at the enqueue path (see Q1.3 P3). |
| **W9** | **Turn-start chokepoint** (every dispatched turn) | `daemon/services/instance_messaging.py:4706-4719` → `manager._revive_terminal_instance` (`daemon/manager.py:13149`) | flips a terminal row to RUNNING (`:13237`) | **NO** — the terminal set there is a LOCAL 4-tuple (`:13206-13211`, `:13230-13235`). | **[RESTRUCTURE]** — "is it terminal?" and "should I flip it?" must be separable; a superseded row is terminal AND never-revivable, which one set cannot express. |
| **W10** | **RDRS revival seam** | `daemon/services/report_delivery_recovery.py:1818-1823` → `self._manager._revive_terminal_instance(parent_id)` | revives a terminal recipient | **NO** (same seam as W9). | **[RESTRUCTURE]**, or it is closed automatically once W9 is closed. |
| **W11** | **HTTP `POST /messages`** | `daemon/routers/messages.py` (terminal rows take the enqueue branch; PAUSED cascade `:413-450`; RUNNING→RAM-FIFO injection `:582-621`) | enqueues into the target's queue | **VERIFIED (re-read by the assembler)** — `daemon/routers/messages.py:729-735` comments verbatim: *"# --- NORMAL PATH: IDLE / terminal → existing enqueue_message ---"* and *"# Phase 2 note: IDLE / WAITING / QUEUED / COMPLETED / ERROR / FAILED / TERMINATED all fall through to this branch as before … Anything that does not match an injection-eligible status continues to flow through ``enqueue_message_job``"* ⇒ **the branch has NO status whitelist**: an unknown status (e.g. a future `superseded`) also takes the enqueue branch. **Design consequence (KEPT): a superseded row must be refused EXPLICITLY on this path** — the HTTP route adds no protection of its own. | **[ADD-AN-EXCLUSION]** (refuse a superseded target on the enqueue branch) |

### Q1.x.2 — Per-site change-class census (healers AND wake paths)

Every site's "selection" is the predicate quoted in the §Q1.2 table; it is **not** re-quoted here. "Action today" is the short form.

| Site (path) | Selection ref | Action today | Change class | Delta risk for non-superseded rows |
|---|---|---|---|---|
| `daemon/constants.py:1061` canonical set | Q1.0 | membership used by ~10 consumers | **[ADD-A-MEMBER]** | none — no existing row has the value |
| `daemon/repositories/instance/repository.py:48-53` | Q1.0 #1 | SQL `IN` bind order | **[ADD-A-MEMBER]** (must stay member-equal with the canonical set — docstring `:38-47`) | none |
| `daemon/repositories/instance/repository.py:2555-2560` zombie-scan set | H10 | zombie reaper terminates a matching row | **[ADD-A-MEMBER]** | none — a superseded row stops matching; every other row's match is unchanged |
| `daemon/repositories/instance/repository.py:3994-3999` hung-terminal set | H6 | a superseded CHILD would be counted "hung" → spurious hang notice to the parent | **[ADD-A-MEMBER]** | none |
| `daemon/repositories/task/repository.py:3205-3210` | Q1.0 #4 | task-repo reconcile classification | **[ADD-A-MEMBER]** | none |
| `daemon/repositories/report_injection/repository.py:262-269` | Q1.0 #6 | RDRS parent selection | **[ADD-A-MEMBER]** | none |
| `daemon/repositories/report_injection/repository.py:2140-2145` | Q1.0 #7 | terminal-obligation notice | **[ADD-A-MEMBER]** | none |
| `daemon/services/job_recovery_service.py:88-93` | Q1.0 #8 | drift-reconcile terminal test | **[ADD-A-MEMBER]** | none |
| `daemon/services/stale_task_recovery.py:41-48` | Q1.0 #10 | stale-task terminal test | **[ADD-A-MEMBER]** | none |
| `daemon/services/snapshot_executor.py:126` | Q1.0 #11 | snapshot capture liveness | **[ADD-A-MEMBER]** | none |
| `daemon/repositories/room/models.py:166-171` (+ derived `:226-230`) | Q1.0 #12 | room delivery terminal branch + enum-totality pin | **[ADD-A-MEMBER]** | none — but the **pin test reddens** until classified (`:162-164`) |
| `daemon/services/child_reports.py:517-521` `_TERMINAL_REARM_STATUSES` | Q1.0 #15 | re-arms a held report-injection row for a terminal root | **[ADD-A-MEMBER] — CONDITIONAL on the claim gate below.** `child_reports.py:513-516` verbatim: "TERMINATED is EXCLUDED — a re-armed TERMINATED root would become claimable (**the claim gate excludes only PAUSED/TERMINATED for all task types**), a resurrection path" | **RESURRECTION RISK** if the claim gate is not extended in the SAME change |
| `daemon/services/job_feedback_observer.py:111-117` | Q1.0 #9 | the finalize path's terminal/idempotency guard — a superseded row could be **overwritten** | **[ADD-A-MEMBER]** | none |
| `daemon/manager.py:3519-3524` | Q1.0 #21 | "is alive" test | **[ADD-A-MEMBER]** | none |
| `daemon/manager.py:15332-15337` | Q1.0 #20 | live-descendant BFS terminal set | **[ADD-A-MEMBER]** | none |
| `daemon/services/task_processor.py:1547-1553` | Q1.0 #22 | asker-terminal gate | **[ADD-A-MEMBER]** | none |
| `daemon/services/scheduled_fire_supervisor.py:86` `_DEAD_INSTANCE_STATUSES` | Q1.0 #16 | the supervisor would **re-drive a schedule** against a superseded instance | **[ADD-A-MEMBER]** | none — 'completed' stays absent by design (`:79-82`) |
| `daemon/repositories/task/repository.py:1949-1956` auto-continue exclusion list | Q1.0 #5 | boot pass resumes a superseded instance's RUNNING task | **[ADD-A-MEMBER]** (6-list grows to 7) | none |
| `daemon/repositories/task/repository.py:4802-4824` + binds `:5021-5022` **task claim gate** | Q1.0 #22 | a superseded instance's PENDING task is claimed → the turn runs | **[RESTRUCTURE]** — *not* a simple member addition, because `:4802 task.task_type = :heartbeat_emit_stuck` is a **disjunct that bypasses the whole status exclusion**; a superseded instance's `heartbeat_emit_stuck` task stays claimable no matter what the status list says. The disjunct must ALSO be gated. | **Behaviour-delta risk if done naively**: narrowing the disjunct changes claimability for *every* instance's `heartbeat_emit_stuck` task. The safe shape is to add the exclusion INSIDE the disjunct arm only. |
| `daemon/manager.py:13205-13237` `_revive_terminal_instance` | Q1.0 #13 | flips a terminal row to RUNNING | **[RESTRUCTURE]** — one set currently answers both "is it terminal?" (`:13205-13212`) and "should I flip it?" (`:13230-13235`). A superseded row must be *terminal* for the release paths but *never revivable*. **One set cannot express that** — it needs a separate never-revivable set (or an explicit exclusion at `:13230-13235`). | **Behaviour-delta risk**: any widening of `:13206-13211` changes what `manager.py:16208` (RDRS deferred revival) does for every terminal row |
| `daemon/services/instance_messaging.py:3253-3258` + `:3365-3376` + Task mint `:3297-3321` | Q1.0 #14 | a superseded row is NOT flipped to RUNNING but a PENDING Task IS still minted → the turn runs anyway | **[RESTRUCTURE]** — the status-flip condition (`:3371-3374`) and the Task-mint condition (`:3297-3321`) are **different predicates**; the fix must make the Task-mint refuse a superseded row, not merely the status flip | Behaviour-delta risk if the Task-mint is narrowed too broadly (it is the **enqueue chokepoint for EVERY lane**) |
| `daemon/services/work_notifier.py:1571-1575` + `:1970-1974` | W3 | enqueues a `[JOB_EVENT]` into a watcher's instance with **no status check** | **[ADD-AN-EXCLUSION]** (refuse/skip when the watcher's instance is superseded) | none — no existing row has the value |
| `daemon/tools/instance_ops.py:1698-1706` `instance_nudge` | W1 | enqueues/injects into the target | **[ADD-AN-EXCLUSION]** (refuse a superseded target) | none |
| `daemon/tools/instance_ops.py:1470-1471` `instance_reclaim` | W2 | refuses a non-terminal target | **NO CHANGE — already safe** (a superseded row falls into the `target-not-terminal` refusal). ⚠ Do NOT add `superseded` to this set — that would flip it to a REVIVE | none (but the *direction* matters) |
| `daemon/sources/mapper.py:410-418` — the `/new` site | Q1.4 | deletes the mapping; leaves the old instance running | **[RESTRUCTURE]** — this is where the supersede ACTION must be minted (the handle `mapping['agent_instance_id']` is already in hand at `:416`) | This is the one site whose change is *intended* to alter behaviour — for the OLD instance only. Every other instance (no `/new`) is untouched by construction. |

**Census totals: 15 × [ADD-A-MEMBER] (1 of them conditional on the claim gate) + 5 × [ADD-AN-EXCLUSION] + 3 × [RESTRUCTURE] + 1 × no-change-required + 1 × UNDECIDED (W11, `daemon/routers/messages.py`).**

### Q1.x.3 — Testable negative-control matrix

**How to read this matrix.** Each cell is a row shape a test must feed BEFORE and AFTER the change, with the action taken TODAY, and the line that decides it. "Unchanged after" means the post-change behaviour must be byte-identical for that cell. A test harness must seed these shapes and assert identical outcomes pre/post, plus one `superseded` row asserting the new outcome.

| # | Row shape | Healer / path | Action TODAY | Deciding line | After the change |
|---|---|---|---|---|---|
| 1 | `status=idle`, `last_activity_at IS NULL`, no task, no live JobItem, no child | zombie-instance reaper | **TERMINATED** (cascade) | `daemon/repositories/instance/repository.py:2664` (`i.status NOT IN ('completed','error','terminated','failed')`) + the three anti-joins `:2665-2682` (job_queue_items), `:2683-2687` (task), `:2688-2692` (non-terminal child) → action `daemon/services/job_queue_service.py:2394 await self._instance_manager.terminate_instance(zid)` | **UNCHANGED** (an idle row still matches — the set only widens with a value no idle row has) |
| 2 | `status=idle`, `last_activity_at IS NULL` | WC watchdog (hung children) | **NOT a candidate** | `daemon/repositories/instance/repository.py:4167 AND last_activity_at IS NOT NULL` (docstring `:4204-4209`) | UNCHANGED |
| 3 | `status=idle`, recent `last_activity_at` | zombie reaper | **TERMINATED** — the scan has **no** age predicate | `daemon/repositories/instance/repository.py:2662-2693` (the full SQL text — no `last_activity_at` anywhere) | UNCHANGED |
| 4 | `status=running`, a live task (`pending`/`running`/`paused`) | zombie reaper | **SHIELDED** (not a zombie) | `daemon/repositories/instance/repository.py:2683-2687` (`NOT EXISTS … task.status IN ('pending','running','paused')`) | UNCHANGED |
| 5 | `status=running`, a dead task (COMPLETED/FAILED/CANCELLED) | zombie reaper | **TERMINATED** (cascade) | same as cell 1 — the task anti-join lists only the live statuses, so a dead task does not shield | UNCHANGED |
| 6 | `status=running`, a dead task, latest task COMPLETED with a stamp, all descendants terminal, aged ≥ 7200 s, root (`parent_id IS NULL`) | strand healer, running-zombie strand | **driven through the production completion chain** | `daemon/services/mission_strand_healer.py:949` + `:951` + `:952`; age applied in Python at `:956-965` | UNCHANGED |
| 7 | `status=running`, a dead task whose latest task is FAILED/CANCELLED (no COMPLETED) | strand healer, running-zombie strand | **NOT a candidate** — "there is no completion proof" | `daemon/services/mission_strand_healer.py:951` + docstring `:133-135` | UNCHANGED |
| 8 | `status=waiting_children`, root (`parent_id IS NULL`), no pending bus watchers / messages / tasks / report injections, tree members all ghost-signature | strand healer, WC strand | **healed** (orphans terminalized via `terminate_instance(terminal_reason="orphan_retired")`; the root driven through the completion chain) | `daemon/services/mission_strand_healer.py:465-468` + invariant docstring `:26-40` | UNCHANGED |
| 9 | `status=waiting_children` with a live (non-terminal) child | zombie reaper | **SHIELDED** (a non-terminal child) | `daemon/repositories/instance/repository.py:2688-2692` | UNCHANGED |
| 10 | `status=paused` | task claim gate | the task is **NOT claimable** | `daemon/repositories/task/repository.py:4823` (`WHERE status IN (:status_paused, :status_terminated)`), bind `:5021` | UNCHANGED |
| 11 | `status=paused` | zombie reaper | **TERMINATED** (paused ∉ the terminal set and is not shielded) | `daemon/repositories/instance/repository.py:2664` | UNCHANGED |
| 12 | `status=paused` | stale-pause sweep | candidate ONLY with the `question_paused` metadata marker + a question-cascade `suspension_reason`; otherwise untouched | `daemon/repositories/instance/repository.py:1262` + marker `:1247-1255` + reason discriminator `:1269-1276` | UNCHANGED |
| 13 | `status=completed` | zombie reaper | **NOT matched** | `daemon/repositories/instance/repository.py:2664` (completed ∈ the baked terminal CSV from `:2555-2560`) | UNCHANGED |
| 14 | `status=completed` | task claim gate | the task **IS claimable** (only paused/terminated are excluded) | `daemon/repositories/task/repository.py:4823` + binds `:5021-5022` | UNCHANGED |
| 15 | `status=completed` | turn-start chokepoint | **FLIPPED to RUNNING** | `daemon/manager.py:13206-13211` → `:13237 inst_row.status = InstanceStatus.RUNNING.value` | UNCHANGED — this is the "revive a completed instance" behaviour the design must NOT break for non-superseded rows |
| 16 | `status=terminated` | task claim gate | the task is **NOT claimable** | `daemon/repositories/task/repository.py:4823` + bind `:5022` | UNCHANGED |
| 17 | `status=terminated` | zombie reaper | **NOT matched** | `daemon/repositories/instance/repository.py:2664` | UNCHANGED |
| 18 | `status=error` | task claim gate | the task **IS claimable** | `daemon/repositories/task/repository.py:4823` | UNCHANGED |
| 19 | `status=failed` | task claim gate | the task **IS claimable** | `daemon/repositories/task/repository.py:4823` | UNCHANGED |
| 20 | `status=completed`, a parent with a PENDING/DEFERRED report injection | child-report delivery | the fired watcher is **dead-lettered** (no enqueue) | `daemon/services/child_reports.py:1385-1396` | UNCHANGED |
| 21 | `status=running`, a parent with a PENDING/DEFERRED report injection | child-report delivery | the report **is enqueued** (the parent is woken) | `daemon/services/child_reports.py:1385-1396` (the same predicate, negated) | UNCHANGED |
| 22 | `status=idle`, an armed `JobWatcher` row, a job reaches terminal | job-event notifier | the `[JOB_EVENT]` **IS enqueued** into the idle instance — **THIS IS THE `wi-c888fc93` CLOSURE DATUM** (an enqueued nudge DID wake an idle root ≈1 min later) | `daemon/services/work_notifier.py:1571-1575` — **no instance-status check at all** | UNCHANGED for idle; the superseded case gets the new refusal |
| 23 | `status=idle` | agent `instance_nudge` | **enqueued / injected** — the target is woken | `daemon/tools/instance_ops.py:1698-1706` (no status refusal; `:1653-1654` is preview-only) | UNCHANGED |
| 24 | `status=idle` | `instance_reclaim` | **REFUSED** `target-not-terminal` | `daemon/tools/instance_ops.py:1470-1471` + `:1480-1500` | UNCHANGED |
| 25 | `status=idle`, a member of a room roster | room delivery | the post **IS enqueued** into the member's queue (the idle branch) | `daemon/services/room_delivery.py:488` → `:498` / `:512` / `:521` → **else = enqueue** | UNCHANGED |
| 26 | `status=idle`, `last_activity_at IS NULL`, zero message_queue rows, zero task rows, `version == 1` | never-dispatched-husk lane (`husk_recovery`) | **A CANDIDATE** — after the age floor it is classified `RECOVERABLE_REDISPATCHABLE` (for `schedule-fire` with a schedule key) and REDISPATCHED | `daemon/services/husk_recovery.py:707-716`; the state expr is `daemon/repositories/instance/repository.py:199-204` (`status == IDLE ∧ version == 1 ∧ ¬∃msg ∧ ¬∃task`); the evidence expr `:173-181`; `ACTIONABLE_INTENTS` at `husk_recovery.py:189` (contains `"schedule-fire"`); the age floors `:681-685` (900 s for `inbound-message`, else 86400 s); the classification `husk_recovery.py:405-411`; the redispatch arm `:1591` | UNCHANGED — the husk class is **orthogonal** to `superseded` (see Q1.y) |
| 27 | `status=superseded` (PROPOSED), any of the above shapes | every site in Q1.x.2 | **NEW** — the new outcome | the class of change is the census in Q1.x.2 | NEW BEHAVIOUR (the only cell that changes) |

**Cell coverage check:** all 12 shapes required by the addendum are present — idle+NULL (cells 1, 2), idle+recent (3), running+live task (4), running+dead task (5, 6, 7), waiting_children (8, 9), paused (10, 11, 12), completed (13, 14, 15, 20), terminated (16, 17), error (18), failed (19), parent with a pending child report (20, 21).

**UNDECIDED cells / probes:**
- **W11 (HTTP `POST /messages`)** — **RESOLVED (VERIFIED, re-read by the assembler)**: `daemon/routers/messages.py:729-735` states *"NORMAL PATH: IDLE / terminal → existing enqueue_message"* and *"IDLE / WAITING / QUEUED / COMPLETED / ERROR / FAILED / TERMINATED all fall through to this branch as before"* ⇒ there is **no status whitelist** on that branch; a future `superseded` row would take the enqueue branch exactly like a terminal row does. The design consequence is unchanged: the route must **refuse a superseded target explicitly** (the HTTP path contributes no protection of its own).
- **Cell 26 sub-question — whether the husk lane's REDISPATCH of a `schedule-fire` husk would also reach a *superseded* instance** — UNDECIDED (out of scope: a superseded row is not `idle ∧ version==1`, so the husk lane's SQL excludes it; the redispatch target is chosen by the schedule key, and `husk_recovery.py:1591` was not traced to its enqueue target).
- **Cell 1 — whether a `queued` JobItem on a non-defer lane shields an idle row** — DECIDED by code: `daemon/repositories/instance/repository.py:2677-2681` — a `queued` row on a non-defer (or unknown) lane DOES witness against the row; a `queued` row on a `defer` lane does NOT (the WS4 self-shield exemption).

---

## Q1.y — NEVER-DISPATCHED HUSK (the third class) — addendum (c)

**Class definition (given context):** instance `797c93b3-cab3-47c4-b251-6f9dc0395d87` is a **never-dispatched husk**: agent `ari`, intent `schedule-fire`, **zero turns**, present in the **Ari-room roster**. It is **neither** a superseded chat session **nor** a standing duty. **READ-ONLY on it — not touched, no DB access.** All findings below are FROM CODE ONLY.

### Q1.y.1 — Would such a row have a task row at all? In which state?

**NO — by definition, ZERO task rows and ZERO `message_queue` rows.** VERIFIED: the never-dispatched signature is single-homed at `daemon/repositories/instance/repository.py:184-204`:

```python
def never_dispatched_state_expr() -> ColumnElement[bool]:
    """``idle ∧ version == 1 ∧ ¬∃msg ∧ ¬∃task`` …"""
    no_messages, no_tasks = never_dispatched_evidence_expr()
    return (
        (Instance.status == InstanceStatus.IDLE.value)
        & (Instance.version == 1)
        & no_messages
        & no_tasks
    )
```

with the evidence conjuncts at `daemon/repositories/instance/repository.py:147-181`:

```python
no_messages = ~exists(select(MessageQueue.message_id).where(MessageQueue.instance_id == Instance.instance_id))
no_tasks    = ~exists(select(Task.id).where(Task.instance_id == Instance.instance_id))
```

— the `~exists` arms are over **ALL** message_queue rows and **ALL** task rows (no status filter). So a husk has **no task row in any state**, not even a terminal one. VERIFIED.

**Consequence:** every healer that keys on a task row (the auto-continue boot pass, the boot-consistency reconciler, the stale-running sweep, the strand healer's running-zombie strand) is **structurally blind** to a husk.

### Q1.y.2 — The zombie scan, nailed down

**Scan:** `daemon/repositories/instance/repository.py:2581-2693 _build_zombie_scan_sql` → `daemon/repositories/instance/repository.py:2695 find_zombie_instances` → consumed at `daemon/services/job_queue_service.py:2370-2372`.

**Literal predicate** (`daemon/repositories/instance/repository.py:2662-2693`; **re-read by the assembler: confirmed**, quoted in Q1.2 H10):

```sql
SELECT i.instance_id FROM instances i
WHERE i.status NOT IN ('completed','error','terminated','failed')          -- :2664 (CSV baked from :2555-2560)
  AND NOT EXISTS (                                                          -- :2665-2682
    SELECT 1 FROM job_queue_items jqi
    LEFT JOIN job_queues jq ON jq.queue_id = jqi.queue_id
    WHERE jqi.instance_id = i.instance_id
      AND jqi.admission_state IN ('queued','active')
      AND jqi.deleted_at IS NULL
      AND ( jqi.admission_state = 'active' OR jq.queue_type IS NULL OR jq.queue_type != 'defer' )
  )
  AND NOT EXISTS (                                                          -- :2683-2687
    SELECT 1 FROM task t
    WHERE t.instance_id = i.instance_id AND t.status IN ('pending','running','paused')
  )
  AND NOT EXISTS (                                                          -- :2688-2692
    SELECT 1 FROM instances child
    WHERE child.parent_id = i.instance_id AND child.status NOT IN ('completed','error','terminated','failed')
  )
```

**What "no work" means here:** exactly the three anti-joins above —
1. no **witnessing** `job_queue_items` row (`admission_state ∈ {queued, active}`, `deleted_at IS NULL`, and NOT a self-shielded queued defer-lane row — the WS4 exemption at `:2677-2681`);
2. no `task` row in `pending`/`running`/`paused` (a COMPLETED/FAILED/CANCELLED task does **not** shield);
3. no **non-terminal child** row (`child.parent_id = i.instance_id`).

**Action:** `daemon/services/job_queue_service.py:2379` TOCTOU re-check (`if self._has_live_work(zid)` → skip) then **`:2394 await self._instance_manager.terminate_instance(zid)`** — a full cascade terminate.

**Does the husk match?** Apply the predicate to a husk (`status='idle'`, zero tasks, zero messages, version 1):
- `:2664` — `idle` ∉ the terminal CSV ⇒ **passes**;
- `:2665-2682` — no JobItem rows (never dispatched) ⇒ **passes**;
- `:2683-2687` — zero task rows ⇒ **passes**;
- `:2688-2692` — no children ⇒ **passes**.

⇒ **THE HUSK MATCHES THE ZOMBIE SCAN** and is terminated by `job_queue_service.py:2394`. **UNRESOLVED:** whether the husk's originating schedule left a `queued` JobItem row on a non-defer lane — if it did, `:2677-2681` would SHIELD it. UNDECIDED (no DB access; probe: a read-only count of `job_queue_items` rows with `instance_id = '797c93b3-cab3-47c4-b251-6f9dc0395d87'`, `deleted_at IS NULL`, `admission_state IN ('queued','active')`, joined to `job_queues.queue_type`).

**Does room-roster membership / `instance_mappings` / `parent_id` protect it?**
- **Ari-room roster membership — NO PROTECTION.** The roster table is `chatroom_members` (`daemon/repositories/room/models.py:341-353`, PK `(room_id, instance_id)`, index `idx_chatroom_members_instance_id` at `:365`). The zombie scan's SQL (`:2662-2693`) contains **no** join to `chatroom_members`. VERIFIED by reading the full SQL text.
- **`instance_mappings` — NO PROTECTION.** The scan's SQL contains no join to `instance_mappings` (the source→instance binding table, written by `daemon/sources/mapper.py:496-526`). VERIFIED.
- **`parent_id` — NO PROTECTION for the husk itself.** The third anti-join (`:2688-2692`) protects the **PARENT** of a live child, not a child. A husk's own `parent_id` is not read by the scan. VERIFIED.
- **`last_activity_at` — NO PROTECTION.** The scan has no age predicate at all. VERIFIED.

**BUT the roster DOES wake it.** `daemon/services/room_delivery.py:488` reads the member's status fresh; `:498` terminal → parent-proposal; `:512` paused → park+audit; `:521` running → injection; **an `idle` member falls through to the durable enqueue lane**. So a room post to the Ari room **enqueues into the husk's queue** → it gains its FIRST `message_queue` row and a Task → **it stops being "never-dispatched"** and becomes woken. VERIFIED (`:488-526`).

### Q1.y.3 — Does each healer / wake path touch or wake the husk TODAY?

| Healer / path | touches the husk? | wakes it? | Deciding line(s) |
|---|---|---|---|
| zombie-instance reaper | **YES** — terminated (unless a witnessing JobItem shields it) | no (it ends it) | `daemon/repositories/instance/repository.py:2664-2692` → `daemon/services/job_queue_service.py:2370-2394` |
| strand healer — WC strand | **NO** | no | `daemon/services/mission_strand_healer.py:465-468` (needs `status == waiting_children`) |
| strand healer — running-zombie strand | **NO** | no | `daemon/services/mission_strand_healer.py:949` (needs `status == running`) + `:951` (needs a COMPLETED task — a husk has none) |
| stale-running sweep | **NO** | no | `daemon/services/stale_running_sweep.py` docstring `:67-69` (needs `status == 'running'`) |
| mission-live guard | **NO** (it only *reads*) | no | `daemon/services/mission_live_guard.py:998-1007` — but note: the husk is **non-terminal** ⇒ it HOLDS the liveness of its tree (`any_non_terminal = True`) |
| WC watchdog (hang notices) | **NO** | no | `daemon/repositories/instance/repository.py:4001-4014` (parents: `status == waiting_children`); children `:4159-4170` |
| wedge guard (the WC watchdog's wedge pass) | **NO** | no | `daemon/services/waiting_children_watchdog.py:907 _fetch_wedge_subjects` — fed by the WAITING_CHILDREN parent list |
| stale-pause sweep | **NO** | no | `daemon/repositories/instance/repository.py:1262` (needs `status == 'paused'`) |
| scheduled-fire supervisor | **POSSIBLY — it may RE-DRIVE the schedule against it** (that is the standing-duty recovery the husk lane overlaps) | **YES, if the schedule's key still resolves** | `daemon/services/scheduled_fire_supervisor.py:86 _DEAD_INSTANCE_STATUSES` — an `idle` husk is not "dead" ⇒ not refused. UNDECIDED whether the husk's specific schedule row is still `stale`/redrive-eligible (the supervisor's candidate SQL was not read). |
| scheduled-fire NOTIFY | **NO** — but only because the creator is `idle`, not terminal | no | `daemon/services/schedule_fire_notify.py:119` — `idle` ∉ the canonical terminal set ⇒ the notify is **NOT** dropped ⇒ it would enqueue into the creator (`:154`). For a husk whose creator IS the husk, this **wakes** it. |
| dependency-bus watch | **NO** (a husk has no watched child) | no | `daemon/services/dependency_bus.py:470-491` |
| auto-continue boot pass | **NO** | no | `daemon/repositories/task/repository.py:1929` (needs a RUNNING task row) |
| boot-consistency reconciler | **NO** | no | `daemon/repositories/task/repository.py:2579`, `:2602` (need `status = 'running'`) |
| `surface_stranded_running_instances` | **NO** | no | `daemon/repositories/task/repository.py:2215` (`Instance.status == InstanceStatus.RUNNING.value`) |
| message-queue boot recovery | **NO** | no | `daemon/repositories/message_queue/repository.py:594-596` (needs a `processing` message row) |
| stale-task recovery | **NO** | no | `daemon/services/stale_task_recovery.py:41-48` + the task-anchored selection |
| job-recovery drift reconciler | **NO** (nothing to drift) | no | `daemon/services/job_recovery_service.py:575` (`instance_status in ALIVE_INSTANCE_STATUSES`) — the husk IS "alive" (idle ∈ the alive set) so its JobItems (if any) are protected from cancellation |
| room delivery (Ari room) | **YES** | **YES — it enqueues into the member's queue** | `daemon/services/room_delivery.py:488` → the `idle` fall-through |
| **never-dispatched-husk lane (`husk_recovery`)** | **YES — this is exactly its candidate class** | **YES — it may REDISPATCH** | `daemon/services/husk_recovery.py:707-716` (`never_dispatched_state_expr()` ∧ `created_at < age_bound` ∧ `kind ∈ ACTIONABLE_INTENTS`); `ACTIONABLE_INTENTS` at `:189` contains `"schedule-fire"`; age floor 900 s for `inbound-message` else 86400 s (`:681-685`); classification `RECOVERABLE_REDISPATCHABLE` for a `schedule-fire` with a schedule key (`:405-411`); the redispatch arm `:1591` |

**Verdict for Q1.y:** a never-dispatched husk is, TODAY, a row that (a) **matches the zombie scan** and is cascade-terminated by the reaper unless a witnessing JobItem shields it; (b) **is** the target class of the dedicated `husk_recovery` lane (which may redispatch it as a standing duty); and (c) **would be woken by an Ari-room post**, because room delivery's `idle` branch enqueues without a status check. It is **not** a superseded chat session and **not** a standing duty.

### Q1.y.4 — Distinguishing-signal table

Row-level facts available TODAY (columns / metadata), and whether each separates the four classes. Anything depending on a **proposed** column is INFERRED.

| Distinguishing signal | husk (`797c93b3-cab3-47c4-b251-6f9dc0395d87`) | superseded (PROPOSED) | standing duty | live | where it lives (path:line) |
|---|---|---|---|---|---|
| `instances.status` | `idle` | **`superseded`** (proposed new enum member) | `idle` / `running` | `running` / `waiting_children` / `idle` | `daemon/repositories/instance/models.py:20-31` (10-member enum) |
| `instances.version` | **`1`** (never dispatched) | > 1 (it ran turns) — **INFERRED** | ≥ 1 | ≥ 1 | `daemon/repositories/instance/repository.py:201` (`Instance.version == 1`) |
| `message_queue` row count | **0** | ≥ 1 (it had turns) | ≥ 1 | ≥ 1 | `daemon/repositories/instance/repository.py:173-177` (`¬exists`) |
| `task` row count | **0** | ≥ 1 | ≥ 1 (a live task) | ≥ 1 | `daemon/repositories/instance/repository.py:178-180` (`¬exists`) |
| `instances.last_activity_at` | **NULL** (never ran) | non-NULL (it ran) | non-NULL | non-NULL | `daemon/repositories/instance/models.py` (the column); NULL excluded by `daemon/repositories/instance/repository.py:4167` |
| `instances.metadata['dispatch_intent']['kind']` | **`"schedule-fire"`** | **absent** for a chat-created instance — INFERRED | `"schedule-fire"` / `"inbound-message"` / `"spawn-brief"` | one of the three | `daemon/services/husk_recovery.py:703`; `ACTIONABLE_INTENTS` at `:189` |
| a stamped **schedule key** / **identity key** | present for a schedule-fire husk (else `UNRECOVERABLE_IDENTITY_LOST`) | absent | present | present | `daemon/services/husk_recovery.py:405-411`, `:498-499`, `:758-759` |
| `instances.parent_id` | **NULL** (a top-level scheduled instance) | typically NULL for a chat session — INFERRED | may be NULL | may be set | `daemon/repositories/instance/models.py` (`parent_id`) |
| `chatroom_members` row (room roster) | **present** (Ari room) | a chat instance may or may not be a room member — INFERRED | may be | may be | `daemon/repositories/room/models.py:341-353` |
| `instance_mappings` row (source→instance binding) | present for a scheduled/sourced instance | **absent after `/new`** (the mapping is DELETED at `daemon/sources/mapper.py:418`) — the ONE fact that already marks the old chat instance | present | present | `daemon/sources/mapper.py:496-526`; `daemon/sources/mapper.py:418` |
| `instances.metadata['instance_ops.protect']` | absent | absent (a superseded row is released, not protected) | possibly present | possibly present | `daemon/tools/instance_ops.py:194`, `:391-393` |
| `instances.metadata['instance_ops.park']` (a `park` marker) | absent | **INFERRED absent** | possibly present | possibly present | `daemon/tools/instance_ops.py:198 VALID_MARKERS = ("park","protect","suspect")` |
| a **`superseded_by`** pointer to the successor | **absent** | **present** — INFERRED, depends on a PROPOSED column/metadata key | absent | absent | **PROPOSED** — no such column exists today (VERIFIED: no `superseded` column on `instances`; the only `superseded_by_id` in the repo is `daemon/manager.py:10917` on `critical_notes`) |
| a **`superseded_at`** stamp | absent | **present** — INFERRED, PROPOSED | absent | absent | **PROPOSED** |

**What separates the classes TODAY (VERIFIED):**
- **husk vs superseded**: the never-dispatched signature `idle ∧ version==1 ∧ ¬∃msg ∧ ¬∃task` (`daemon/repositories/instance/repository.py:199-204`) separates a husk from a superseded chat session **provided the superseded instance ran at least one turn**. **A superseded instance that NEVER ran a turn is INDISTINGUISHABLE from a husk on these facts** (both: `idle`, zero msg rows, zero task rows, `version==1`) — the only separator would be the `dispatch_intent` stamp (a chat-created instance has none) and the `instance_mappings` deletion (a `/new`-superseded instance's mapping is gone; a schedule-fire husk's mapping is present). **UNDECIDED in code:** whether a chat-created instance is ever minted with a `dispatch_intent` stamp — `daemon/sources/mapper.py:487-493` spawns the instance with `dispatch_intent=dispatch_intent` (a parameter that CAN be `None`), so a chat instance MAY carry one. Probe: read `daemon/sources/registry.py:1328` (`dispatch_intent=_mint_intent`) and the `_mint_intent` construction to see what kind a chat ingress stamps.
- **husk vs standing duty**: `dispatch_intent.kind` + the stamped schedule key (`husk_recovery.py:498-499`, `:758-759`) + the presence of task/message rows. A standing duty has run; a husk has not.
- **live vs everything else**: the presence of a live task row and a non-NULL `last_activity_at`.
- **superseded vs standing duty**: **NOT SEPARABLE TODAY** — both may be non-terminal, may hold schedules, may have `dispatch_intent.kind == "schedule-fire"`. The separator must be the **proposed** `superseded` status / `superseded_by` pointer.

**INFERRED summary:** the ONLY row-level facts that exist today and can cleanly separate a superseded chat session from a husk are (a) the `dispatch_intent.kind` stamp and (b) the `instance_mappings` deletion performed by `/new` (`daemon/sources/mapper.py:418`). Everything else about "superseded" requires a **proposed** column or status — which is exactly why a distinct `superseded` status (rather than a metadata marker alone) is the load-bearing design decision.

---
## Q2 — CENTRAL POLLING / EVENT CORE

> Lane B (`b60681da-16b8-4ca1-b974-26aea6fa9366`).

### Q2.1 The module + the registration API + the exact call shape

**The "NEW central polling/event core" IS the Engine Arc substrate** — `daemon/services/engine/` (package). The work-item ids `wi-942c1844` and `wi-5eff5f84` and the blueprint name `periodic-sweep-reconcile-engine` are **NOT FOUND** as strings in this tree (grepped the whole repo, excluding `.git`/`.venv`/`node_modules`, for `wi-942c1844`, `wi-5eff5f84`, `periodic-sweep-reconcile-engine`, `ab-regression-verification` → **0 hits each**). They are ledger-side identifiers, not in-tree names. The in-tree names are the ones below.

- Module: `daemon/services/engine/` — 16 modules: `__init__.py boot.py dispatch.py dualpath.py engine.py estate.py execution.py guardrails.py killswitch.py locks.py metrics.py projection.py registry.py spec.py state.py watchdog.py` (VERIFIED — directory listing).
- Module ownership map: `daemon/services/engine/__init__.py:1-18` — "`daemon.services.engine.registry` — P1 (registration half)", "`daemon.services.engine.execution` — P2 (tick loop)", "`daemon.services.engine.engine` — P2 (EngineService)", "`guardrails.py` / `killswitch.py` / `dualpath.py` — P3", "`boot.py` / `watchdog.py` — P4".
- Config surface: `daemon/config.py:4090-4127` `class EngineConfig(BaseSettings)` — "Configuration for the central polling/event engine (Engine Arc P1)". Env prefix `ENSEMBLE_ENGINE_` (`daemon/config.py:4129`). Dormancy truth table at `daemon/config.py:4100-4121`: `enabled` defaults **True** (`:4131-4139`), `shadow_mode` defaults **True** (`:4140-4148`), "`SERVICES_<MODULE>_USE_ENGINE` (a separate, later-phase family) — per-module execution ownership; OFF means the module's legacy loop keeps execution. **Zero flags are set in Phase 1.**" (`:4108-4110`) and "The shipped combination is `enabled=True` + `shadow_mode=True` + zero `USE_ENGINE` flags: **registered, observing, executing nothing**" (`:4112-4113`).

**Registration API (the "registration half"):**
- `daemon/services/engine/registry.py:131` `class EngineRegistry`; **`:176 async def aregister(self, spec: JobSpec) -> int`** (VERIFIED; **re-read by the assembler: confirmed** — "Validation runs on the loop (cheap, pure); the DB upsert runs in a worker thread via `asyncio.to_thread`"); `:191 def register(self, spec: JobSpec) -> int` — "THIN SYNC WRAPPER for pre-loop contexts … It raises if called from a running loop, naming `aregister` as the correct entry point" (`:29-34`); `:218 def _register_sync`.
- Loop discipline (the house off-loop rule, v0.27.14): `daemon/services/engine/registry.py:23-28` — "`EngineRegistry.aregister` is the NATIVE coroutine. It validates on the loop, then performs the DB write through `asyncio.to_thread` so a boot-time registration inside the lifespan never blocks the event loop. **This is the call site P2/P4 must use.**"
- The durable table is `engine_jobs`; the repository is the only writer (`daemon/services/engine/registry.py:36-38`).
- Spec contract: `daemon/services/engine/spec.py` — `ServiceMeta` / `IntervalTrigger` / `EventTrigger` / `JobSpec` / `validate_spec` / `EngineSpecError` (`spec.py:63-76`). "**There is no `execute_fn` field on `JobSpec`**" (`spec.py:42-47`) — the callable is attached to the engine, not the spec.
- Executor attach API: `daemon/services/engine/engine.py:275 def set_executor(self, job_id: str, fn: Callable) -> None`, `:278 set_executor_and_seed`, `:282 def set_dependencies(self, job_id: str, refs: list) -> None`, `:285 get_dependencies`.
- The continuity/roster table of the 12 in-scope `SERVICES_*` knobs: `daemon/services/engine/estate.py:67-169 CONTINUITY_JOBS`, e.g. the `watch-reconcile` row at `estate.py:68-75` (`services_attr="watch_reconcile_sweep_interval_seconds"`, `default_seconds=300`, `category="reconciler"`, `module_info="daemon.services.watch_reconcile_sweep"`).
- Observer-spec builder: `daemon/services/engine/boot.py:188-243 build_observer_specs(config)` — "One Interval spec per `CONTINUITY_JOBS` row … `JobSpec` has NO `execute_fn` field, so dispatch is structurally impossible regardless of shadow/flag state — registration-for-observation is NOT migration." (`:189-195`).

**EXACT copy-pasteable call shape (from the ENGINE-NATIVE lane — the model to copy: `husk-recovery`).**

Spec builder — `daemon/services/husk_recovery.py:272-315` (VERIFIED, quoted):

```python
def build_husk_recovery_spec(config: Any) -> list[Any]:
    from daemon.services.engine.spec import IntervalTrigger, JobSpec, ServiceMeta
    services_cfg = getattr(getattr(config, "services", None), "husk_recovery_interval_seconds", None)
    if services_cfg is None:
        try:
            services_cfg = config["services"]["husk_recovery_interval_seconds"]
        except Exception:
            services_cfg = 300
    seconds = int(services_cfg or 300)
    meta = ServiceMeta(
        service_tag="husk-recovery", category="recovery_sweep",
        service_name="husk-recovery", module_info="daemon.services.husk_recovery",
        description="Engine-native husk-recovery lane (detect/recover).",
        metadata={"observer": False, "engine_native": True, "legacy_owner": None, ...},
    )
    spec = JobSpec(
        id="husk-recovery", meta=meta,
        trigger=IntervalTrigger(seconds=seconds, jitter_seconds=30,
                                first_tick_kind="delayed", first_tick_offset_seconds=120),
        max_runtime_s=float(TICK_MAX_RUNTIME_S), timeout_policy="cancel",
        concurrency_class="DB_OFFLOAD", priority=6, retry_max=0,
        kill_switch_key="SERVICES_HUSK_RECOVERY_USE_ENGINE",
    )
    return [spec]
```

Boot wiring (the P4 block in the lifespan) — `daemon/api.py:4474-4516` (VERIFIED; **re-read by the assembler: confirmed**):

```python
from daemon.services.husk_recovery import (
    build_husk_recovery_spec, compose_boot_specs, build_husk_recovery_executor,
)
_native_specs = build_husk_recovery_spec(config)
_all_specs = compose_boot_specs(_observer_specs, _native_specs)

async def _husk_registration_pass():
    for _spec in _native_specs:
        await _engine_registry.aregister(_spec)

await run_boot_pass(_husk_registration_pass(),
                    float(_engine_cfg.boot_pass_deadline_seconds),
                    "husk_recovery_registration")

def _get_manager():
    return manager

_engine_svc.set_executor("husk-recovery",
    build_husk_recovery_executor(main_loop=asyncio.get_running_loop(),
                                 manager_getter=_get_manager))
_engine_svc.set_dependencies("husk-recovery",
    [DependencyRef(label="manager", getter=_get_manager)])
```

Supporting API: `compose_boot_specs` at `daemon/services/husk_recovery.py:265-269`; `run_boot_pass` at `daemon/services/engine/boot.py:52-85` ("An expired pass is abandoned (`asyncio.wait_for` cancels it), logged at an ERROR naming the pass, and boot CONTINUES" `:57-62`); `build_engine_executor` (orphan-watcher pilot) used at `daemon/api.py:4549-4552`; the engine constructed + switch resolver injected at `daemon/api.py:4449-4464`; the observer registration pass at `daemon/api.py:4524-4533`; the boot wiring assertion at `daemon/api.py:4570-4587`; `set_event_sink(_engine_svc.ingest_event)` at `daemon/api.py:4590`; `await _engine_svc.start()` at `daemon/api.py:4594`; watchdog at `:4595-4600`.

### Q2.2 The OLD pattern that is off-limits — named precisely, with the reviewer-recognizable tell

There are **two** old patterns in the tree; both are "self-managed periodic loop" shapes, and the house rule ("New services go on the NEW central polling/event core, never the old architecture") is a POK operating rule, not repo prose.

**OLD A — a dedicated sweep service that owns its own `asyncio.create_task` loop.**
- Canonical example: `daemon/services/watch_reconcile_sweep.py:186-209 WatchReconcileSweepService.start()` → `self._task = asyncio.create_task(self._run(), name="WatchReconcileSweepService")` (`:202-204`).
- Started from the LIFESPAN, not the engine: `daemon/api.py:2440-2452` (construct + `watch_reconcile_sweep.start()` + `app.state.watch_reconcile_sweep = watch_reconcile_sweep`), and stopped by hand in the shutdown path `daemon/api.py:5582-5592`.
- The same shape is repeated by `JobLockSweepService` / `EligiblePendingSweepService` / `OrphanWatcherSweepService` — the watch-reconcile docstring says so explicitly ("Mirrors the OrphanWatcherSweepService pattern", `watch_reconcile_sweep.py:148-149`).

**OLD B — `MaintenanceService` registration (idle-gated background service).**
- `daemon/services/maintenance.py:522-539` — `class MaintenanceService` … "Usage: `service.register("my_job", min_interval_hours=1.0, execute_fn=my_coro)`" (`:537`); its own loop task: `maintenance.py:549 self._task: asyncio.Task | None`.
- Call sites: `daemon/manager.py:5027, 5059, 5087, 5117, 5176, 5207, 5220, 5239, 5259, 5305, 5348, 5376, 5392, 5410, 5428` — 15 `self._maintenance_service.register(` calls.

**Reviewer-recognizable tell (old vs new):**

| | OLD (off-limits) | NEW (the central core) |
|---|---|---|
| Shape | a `SweepService` class with `start()` → `asyncio.create_task(self._run())`; or `MaintenanceService.register(name, min_interval_hours, execute_fn)` | a `JobSpec` built by a `build_<lane>_spec(config)` function + `await EngineRegistry.aregister(spec)` + `EngineService.set_executor(job_id, fn)` + `set_dependencies(job_id, [DependencyRef(...)])` |
| Where it is wired | the lifespan body (`daemon/api.py:2440-2452`) and a hand-written shutdown leg (`daemon/api.py:5582-5592`) | the P4 engine block in the same lifespan (`daemon/api.py:4417-4634`), one contiguous try/except-guarded block: "A failure logs WARNING and boot CONTINUES" (`api.py:4425`) |
| Cadence source | `ServicesConfig` knob read by the service itself | the `IntervalTrigger(seconds=…)` on the spec + the engine's single tick loop (`daemon/config.py:4149-4157`: "One engine task owns the loop and sleeps this long between due-set computations — never a per-job sleep loop (phase2 D2.1)") |
| Killing it | cancel the task / unset the knob | `kill_switch_key` resolved at TICK TIME (`daemon/services/engine/killswitch.py:98-110`) |

**Caveat a reviewer must be told (important):** `watch_reconcile_sweep` is **NOT** on the new core today. It exists in BOTH worlds: the legacy loop still owns execution (OLD A is live), and the engine carries an **observer** row for it (`estate.py:68-75`; the observer spec at `boot.py:227-242`). Only ONE module is a true engine pilot — `orphan-watcher` (dual-path metadata: `daemon/services/engine/boot.py:161-185`; legacy suppression at `daemon/api.py:4544-4568`; ownership conjunct "per-job USE_ENGINE flag AND engine enabled AND NOT shadow mode", `boot.py:180-182`). `husk-recovery` is the only **engine-native executing** lane (it has no legacy loop — "the lane has no legacy loop to suppress", `daemon/api.py:4493-4494`).

### Q2.3 Boot hook list / post-boot reconcile registry + boot order

There is **no separate "hook registry" data structure** for boot reconcile passes (NOT FOUND for such a registry: the boot passes are inline `try:` blocks in the lifespan body, not a list). The registry-like artifacts that DO exist:
- `daemon/services/engine/boot.py:31-44` — the four engine-internal boot classes: `BOOT_SWEEP` ("awaited before the lifespan yield, hard deadline"), `BOOT_PASS` ("awaited, best-effort, per-pass deadline"), `FIRST_TICK_IMMEDIATE`, `FIRST_TICK_DELAYED`.
- `daemon/services/engine/boot.py:88-100 run_boot_sweep(passes)` — "Run `(name, coro_factory, deadline_s)` passes sequentially"; `run_boot_pass` at `:52-85`.

**The boot order actually observed in the lifespan body** (`daemon/api.py`, VERIFIED by reading each block):
1. `daemon/api.py:1001-1013` — ephemeral-redirect boot-state capture ("the kill-switch is read ONCE at boot from the PROCESS env … Later env changes never take effect without a restart", `:1001-1006`).
2. `daemon/api.py:4161-4175` — agent-restart stale-arm closure.
3. `daemon/api.py:4180-4191` — `upgrade_journal_sweep.sweep_wake_records()` (wake boot sweep).
4. `daemon/api.py:4207-4234` — AutoContinue boot pass `continue_running_instances_after_restart(...)`; `:4236-4238 sweep_orphaned_live_turns(...)`; `:4243-4249 surface_stranded_running_instances(...)`.
5. `daemon/api.py:4290-4315` — **BootConsistencyReconciler**: `from daemon.services.boot_consistency_reconciler import reconcile_boot_consistency` → `await reconcile_boot_consistency(manager=manager, boot_epoch=get_boot_epoch())` (`:4305-4307`) — "Runs IMMEDIATELY AFTER the orphan sweep above … the lane has its own three-layer never-wedge isolation and NEVER raises — this third (lifespan) envelope is belt-and-suspenders" (`:4291-4297`).
6. `daemon/api.py:4316-4350` — stale-pause boot sweep (`sweep_stale_pauses(manager, age_bound_seconds=…, batch_cap=…)`).
7. `daemon/api.py:4417-4634` — **P4 central engine boot wiring** (registration pass → executor attach → wiring assertion → `set_event_sink` → `_engine_svc.start()` → `EngineWatchdog.start()`).

**The post-boot reconcile hook list = the lifespan sequence above.** A new boot-time reconcile joins it as a sibling `try:` block, and every existing block is wrapped in its own `try/except` that logs and CONTINUES (`:4309-4315` = "never wedge"; `:4345-4350` = "the periodic tick will retry"). INFERRED (from `:4290-4315` + `:4316-4350` adjacency): a "superseded-instance reconcile" boot pass belongs immediately after (5)/(6) and BEFORE the P4 engine block at `:4417`, because the engine block is explicitly "Off the readyz-green critical path (D4.3: after init_dependency_bus and the readiness refresher task creation)" (`api.py:4422-4423`).

### Q2.4 Where the portability rules are WRITTEN + enforcement mechanism

- The portability work item `wi-5eff5f84` ("no new Linux/systemd//proc assumptions in daemon logic") is **NOT FOUND** as a string in the repo. The in-tree artifact is the **portability seam map**: `.agents/shared/planning/portability-seam-map/seam-map.md` (2308 lines) + `inventories.md`, commissioned 2026-12-08 ("Our system later will need run on macos, linux(ubuntu) and maybe windows", `seam-map.md:4`).
- It is an **architecture inventory, not a rule file**: its own header says "**Mutations:** NONE except this file and `inventories.md`" (`:19`) and §3.1/§4 classify daemon code into "A. Portable core" / "B. Platform adapters" / "C. Platform-only tooling" / "D. Deployment-level closures" (`:187-196`, `:468`, `:609`, `:1374`, `:1499`).
- The closest thing to a **written NORMATIVE portability rule** in that map is §2.4 (`:376-379`): "> **A LANE DEATH MUST NEVER BE TURNED INTO A DAEMON EXIT.** That would crash-loop the nest and lose every *other* lane's work." and the platform-adapter framing at `seam-map.md:194` ("Seven need an adapter: B1, B2, B3, B4, B5, B7, B8").
- The **DB-dialect-is-not-an-OS-seam** statement (directly relevant to Q5): `seam-map.md:593` "### 3.4 The DB-dialect seam is **NOT** an OS seam".
- **Enforcement mechanism: NONE FOUND.** No test, lint, or gate enforces the portability rules — searched `tests/` for `portab` (10 files matched, all incidental/unrelated) and found no portability gate; `docs/guidelines/` contains **no** portability guideline (14 guideline files, none portability-named). **NOT FOUND**: a test/lint/gate enforcing "no new Linux/systemd//proc assumptions in daemon logic".
- Where the platform-specific call sites actually live (for the designer): `daemon/tools/service_spawner.py:246-296` (Linux `/proc/<pid>/stat` parse), `daemon/tools/bash.py:472-526` (`/proc/<pid>/stat`, `/proc/<pid>/status`), `daemon/mcp/stdio_wrapper.py:85-163` (`/proc/<pid>/cmdline`, `/proc/<pid>/stat`), `daemon/tools/_systemctl_guard.py` (systemctl vocabulary; "the guard's read-only/mutating tables (`:202-560`) are the port site", `seam-map.md:239-241`), `daemon/services/ram_guard/platform/` (per-OS adapters). The seam map names the coupling set: "ram_guard, bash_spawn_reaper, boot_subprocess_sweep, resource_monitor, `_systemctl_guard`, upgrade_journal, and the systemd unit/timer descriptors" (`seam-map.md:200-203`).
- House precedent for portable daemon logic: `daemon/services/engine/boot.py:1-16` — the engine-internal boot sweep "is NEVER wired into `daemon/services/boot_subprocess_sweep.py`, NEVER reads or writes `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES`" (`:7-13`).

### Q2.5 VERDICT — where a "superseded-instance reconcile" must be registered

**INFERRED** (reasoning: the POK rule "New services go on the NEW central polling/event core, never the old architecture" is binding; the engine's own contract requires registration via `EngineRegistry.aregister` and execution via `EngineService.set_executor`; `husk-recovery` is the one lane that already does engine-native execution and is therefore the copy model):

1. **Periodic reconcile (the tick):** build a `JobSpec` in a NEW module (e.g. `daemon/services/supersession_reconcile.py`) modelled on `daemon/services/husk_recovery.py:272-315` — `IntervalTrigger(seconds=…, jitter_seconds=30, first_tick_kind="delayed", first_tick_offset_seconds=120)`, `concurrency_class="DB_OFFLOAD"`, `max_runtime_s`, `kill_switch_key="SERVICES_<TAG>_USE_ENGINE"`.
2. **Registration site:** inside the P4 engine block `daemon/api.py:4417-4634` — i.e. `await _engine_registry.aregister(_spec)` in a registration pass exactly like `daemon/api.py:4483-4491` (`_husk_registration_pass`), and the executor attached via `_engine_svc.set_executor("<lane-id>", build_..._executor(...))` + `_engine_svc.set_dependencies(...)` exactly like `daemon/api.py:4498-4512`. **Model lane copied: `husk-recovery` (the only engine-native executing lane).**
3. **Boot-time reconcile (the crash-heal half):** a sibling `try/except`-guarded block in the lifespan sequence, immediately after the BootConsistencyReconciler block (`daemon/api.py:4290-4315`) and the stale-pause block (`daemon/api.py:4316-4350`), BEFORE the P4 engine block (`daemon/api.py:4417`) — modelled on `daemon/api.py:4300-4315`. **Model lane copied: `BootConsistencyReconciler` (`daemon/services/boot_consistency_reconciler.py`, invoked at `daemon/api.py:4305-4307`) — the house's existing "reconcile RUNNING instances left with no durable work at boot" pass and the closest structural analogue.**
4. **Kill switch:** the engine already has a per-job, tick-time, env-read kill switch family (`daemon/services/engine/killswitch.py:98-110` + `daemon/api.py:4452-4463`) — a supersession-specific lever is additive to that family; see Q3.
5. **What must NOT be done:** do not add a new `asyncio.create_task` sweep service (OLD A) and do not add a `MaintenanceService.register(...)` job (OLD B) — both are the old architecture.

> **Ordering caveat carried from Q1.1** (Lane A, VERIFIED): the MQ boot reset (`daemon/api.py:1300-1302`) runs **before** the worker pool (`daemon/api.py:1331`), and the auto-continue passes run **after** it (`daemon/api.py:4231`+). A boot-time supersession reconcile placed per Q2.5(3) therefore runs **after** the worker pool exists — it can fence a superseded row, but it cannot prevent the pool from claiming a task in the window between pool start (`:1331`) and the reconcile. The boot-reconcile position is a **design decision** (see Open questions #5).

---

## Q3 — CONFIG / KILL-SWITCH PATTERN

> Lane B (`b60681da-16b8-4ca1-b974-26aea6fa9366`).
>
> **RELEASE-LINE CONTEXT (binding, recorded VERBATIM from the front door):**
>
> > "live is v0.32.62; v0.32.68 is another lane's sole promote-safe slot; v0.32.69 and v0.32.70 are staged-uncertified. Our slot is derived live at stage time. The ceremony queue belongs to a sibling session — nothing we ship may alter, depend on or block it."
>
> (This is the binding context and it governs every implication in Q3.(6) below. **No slot is assumed, derived or planned around anywhere in this document.**)

### Q3.1 Taxonomy of flag mechanisms actually in use

| # | Mechanism | Declaration site | Read site | Notes |
|---|---|---|---|---|
| a | **pydantic-settings field** | `daemon/config.py` — e.g. `EngineConfig` (`daemon/config.py:4090-4139`), `NotifyUserConfig` (`daemon/config.py:4312-4333`) | `config.<section>.<field>` / pydantic env tier `ENSEMBLE_<PREFIX>_<FIELD>` | `model_config = SettingsConfigDict(env_prefix="ENSEMBLE_NOTIFY_USER_")` (`daemon/config.py:4325`); `NotifyUserConfig.enabled` default **True** (`:4327-4333`) |
| b | **module-level env helper (read-once per process)** | `daemon/config.py:86-184` — `EPHEMERAL_REDIRECT_ENV_VAR` (`:107`), `classify_ephemeral_redirect_value` (`:122-137`), `_EPHEMERAL_REDIRECT_BOOT_STATE` (`:162`), `ephemeral_redirect_boot_state()` (`:165-174`), `ephemeral_redirect_enabled()` (`:177-179`), `ephemeral_redirect_health()` (`:182-184`) | `daemon/api.py:1001-1013` (boot capture), `daemon/services/ephemeral_router.py:20`, `daemon/services/ephemeral_bash.py:30` | Semantics table in the file's own comment (`daemon/config.py:88-105`): "absent \| exactly \"1\" ⇒ all arms ON … exactly \"0\" ⇒ router OFF, reconciler OFF … EVERYTHING ELSE ⇒ garbage ⇒ all arms ON + startup ERROR" |
| c | **shared env-flag helper (read at CALL time)** | `daemon/_env_flag.py:57-106 env_flag_enabled(var, *, disable_values=DISABLE_VALUES, truthy_values=None, warn_unknown=False, default_value=DEFAULT_VALUE)`; `DISABLE_VALUES = {"0","false","no","off"}` (`:43`); `DEFAULT_VALUE = "1"` (`:54`) | `daemon/tools/_schema_registry.py:115`, `daemon/tools/proc_tools.py:229`, `daemon/tools/_tail_truncate.py:73`, `daemon/tools/_output_compactor.py:194`, `daemon/services/skill_identity_dedupe.py:368`, `daemon/services/context_messages.py:164,178,189`, `daemon/services/joined_room_context.py:886-897` | DEFAULT policy: "A switch is ON unless its value is one of `{"0","false","no","off"}` … an ABSENT or UNKNOWN value leaves the feature ON" (`daemon/_env_flag.py:10-15`, `:40-43`) |
| d | **engine per-job kill switch (tick-time, env)** | `daemon/services/engine/killswitch.py:70-133 EngineSwitchResolver` (pure over an injected `resolver(key)->value`); `normalize_switch_value` (`:42-67`) | `daemon/api.py:4452 _engine_switch = EngineSwitchResolver(resolver=os.environ.get)`; injected into the service `daemon/api.py:4463`; "The tick path consults it AT TICK TIME (D3.6) on every dispatch … It caches nothing and the tick never reads os.environ itself." (`daemon/api.py:4458-4462`) | Per-job `kill_switch_key` → `ENSEMBLE_ENGINE_ENABLED` → `ENSEMBLE_ENGINE_SHADOW_MODE` → spec ladder (`killswitch.py:10-14`); a garbage per-job value ⇒ KILLED (`:106-109`) |
| e | **dual-path family flag (no ServicesConfig edit)** | `daemon/services/engine/dualpath.py:28-38 use_engine_enabled(module_slug, environ=None)` — "Read `SERVICES_<MODULE>_USE_ENGINE`. Default OFF/unset (D3.8)." | `daemon/services/orphan_watcher_sweep.py:98-133 engine_owns_execution(environ=None, engine_config=None)`; `daemon/api.py:4544` | The module states the no-config-edit rule explicitly: "**No `ServicesConfig` edit (F-9)** — flags are read from the environment via `use_engine_enabled`." (`dualpath.py:8-9`) |
| f | **daemon-settings DB registry (the `settings:write` surface)** | `daemon/services/settings_service.py:315 MANAGED_KEYS: dict[str, ManagedKeySpec]`; `ManagedKeySpec` dataclass at `:201-231`; example rows: `wedge_notice_emission_enabled` (`:949-966`), `pok_gate.merge_policy` (`:929-948`), `limits.background_admission_bound` (`:981-…`) | `daemon/services/settings_service.py:1478-1483 get_overrides()`; `:1485-1514 set_override()`; `:1516-1530 clear_override()`; router `daemon/routers/settings.py:990-1041` (PUT, `dependencies=[scope_required("settings:write")]` at `:993`) and `:1044-1054` (DELETE, `:1047`) | Resolution ladder, verbatim: "DB override > os.environ[env_var] > yaml literal > registry default" (`settings_service.py:14`); env tier is BOOT SEED only so "a kill is never undone by a restart" (`daemon/services/decision/kill.py:25-27`) |
| g | **module constant** | `daemon/constants.py:MAINTENANCE_ENDPOINTS_ENABLED` (imported at `daemon/routers/maintenance.py:38`, gated at `:101-106`, `:158-166`; `daemon/api.py:1426-1428`) | same | import-time constant, read per request |
| h | **no feature-flag service** | — | — | NOT FOUND: a dedicated feature-flag service module. Grep for `SettingDefinition` → **0 hits** (the registry type is `ManagedKeySpec`). |

### Q3.2 TWO DEFAULT-ON flags with a kill switch

**FLAG 1 — `wedge_notice_emission_enabled` (DB-backed, default ON, live-toggleable).**
- Declaration: `daemon/services/settings_service.py:949-966` — **re-read by assembler: confirmed** — `ManagedKeySpec(key="wedge_notice_emission_enabled", config_path=None,  # DB/ENV-ONLY — no backing Config field (consumed per-tick via get_overrides()), env_var="WEDGE_NOTICE_EMISSION_ENABLED", value_type="bool", default=True, requires_restart=False, sensitive=False, …)`.
- Read: `daemon/services/waiting_children_watchdog.py:1117-1152 _wedge_notice_emission_enabled()` — "The kill-switch read — EMISSION ONLY, read PER TICK. The registry key alone is VOID: `self._enabled` is a BOOT-time read, so the switch is read from the settings service on every tick (the value is memoised per tick — ONE DB read per tick, not one per parent). Default: NOTICES ON (the absence of the key means ON)." (`:1118-1128`). The read is fail-OPEN on error: `except Exception: overrides = None` (`:1138-1139`).
- Semantics: **absent → ON**; `true` → ON; `false` → OFF; **garbage → the registry validator rejects it** (`parse_and_validate` at `settings_service.py:1092`, router maps to 422 — `daemon/routers/settings.py:1017-1027`); unknown key → 404 (`settings.py:1010-1014`).
- Live-toggleable: **YES** — "Takes effect on the next watchdog tick WITHOUT a restart (the watchdog reads it per tick — the registry key alone is void)" (`settings_service.py:962-964`).

**FLAG 2 — `ENSEMBLE_EPHEMERAL_REDIRECT` (env, read once per process, default ON).**
- Declaration: `daemon/config.py:86-110` (comment + `EPHEMERAL_REDIRECT_ENV_VAR`), `daemon/config.py:122-137 classify_ephemeral_redirect_value`, `daemon/config.py:162-174` read-once accessor.
- Read: `daemon/config.py:177-179 ephemeral_redirect_enabled()` → consumed by `daemon/services/ephemeral_router.py:20` (router arm) and `daemon/services/ephemeral_bash.py:30` (reconciler arm); the **leak gate is NOT** gated (the boot INFO line says "router+reconciler armed, leak gate enforcing", `daemon/config.py:156-157`).
- Semantics (verbatim, `daemon/config.py:88-103`): "absent \| exactly \"1\" ⇒ all arms ON, one INFO startup line / exactly \"0\" ⇒ router OFF, reconciler OFF, tripwire TRIGGER-ONLY (2b), gate STILL ENFORCING and LOUDER / EVERYTHING ELSE ⇒ garbage ⇒ all arms ON + startup ERROR naming the literal (never silently parsed)". The parsing table is at `:122-137` — exact-match, "no strip, no trim, no coercion, no prefix match, no truthiness, no numeric parsing" (`:91-93`); `" 0"` is NOT `"0"` (`:128`).
- Live-toggleable: **NO — restart-only.** "No runtime break-glass exists (leader L2): the value is read once per process at startup and no settings surface exposes it." (`daemon/config.py:104-105`); `daemon/api.py:1001-1006` repeats it.

### Q3.3 The wedge-notice kill switch — lever, registration, read (path:function:line each)

- **Lever:** the DB override row for the managed key `wedge_notice_emission_enabled` — written through the operator surface `PUT /api/settings/daemon/{key}` (`daemon/routers/settings.py:990-1041`, scope `settings:write` at `:993`), whose write path is `SettingsService.set_override` (`daemon/services/settings_service.py:1485-1514`).
- **Registration:** `MANAGED_KEYS` (`daemon/services/settings_service.py:315`) entry `wedge_notice_emission_enabled` at `:949-966` — registry-gated (`set_override` raises `UnknownManagedKeyError` for an unregistered key, `:1495-1497`; router 404 at `settings.py:1010-1014`).
- **Read:** `daemon/services/waiting_children_watchdog.py:1117-1152` (`_wedge_notice_emission_enabled`), key constant `WEDGE_NOTICE_EMISSION_KEY` at `daemon/services/waiting_children_watchdog.py:293`; the gate fires at `:2910` (`if not self._wedge_notice_emission_enabled():`).
- **Doctrine, verbatim:** "**The doctrine sentence:** the switch hides the SYMPTOM; it never touches the defect." (`docs/guidelines/guideline-wedge-notice-kill-switch.md:39-40`) — and the scope discipline it documents: "**What stays LIVE when the switch is OFF** … the watchdog's detection, the reason-code classification, the S1 terminal fire, the S2 self-nudge arm guard, the S3 qualified park predicate, the mission-strand healer's bus legs, and the report lane. A switch wired into any of those would silence the FIX, not the notice." (`guideline-wedge-notice-kill-switch.md:49-53`).
- **The Decision Module's kill channel (the same surface, with its three load-bearing properties)** — `daemon/services/decision/kill.py:3-19`: "The kill channel is the **daemon-settings surface** — a DB-backed, `settings:write`-scoped store — and NEVER the agent-callable per-instance tunable (`set_instance_tunable` writes `instance_metadata` and is allowed by ~22 agent metas…)" (`:3-8`); "1. **LIVE READ, PER CONSULT.** … 2. **FAIL-CLOSED POLARITY** … 3. **WRITE → READ-BACK → VERIFY.** A write is only believed after the stored value has been read back and compared." (`:10-19`).

### Q3.4 What `guideline-absent-config-neutral.md` REQUIRES (normative sentences, with line numbers)

The file exists in this worktree and is TRACKED at HEAD (see Q10 and the conflict note in Q8.4 — the "held uncommitted" premise is **stale at HEAD** for these two files).

- **Criterion of record (verbatim, `docs/guidelines/guideline-absent-config-neutral.md:15-21`):**
  > "EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED." (`:17`)
  ("This is the wording of record, not a paraphrase. The byte-for-byte presence of this string in THIS file is machine-checked by the pin suite" `:19-21`.)
- **Reworded standard, three clauses (`:32-43`):**
  > Clause 1 — "EVERY ABSENT CONFIGURATION RESOLVES TO NEUTRAL, EXCEPT WHERE FAILING CLOSED PREVENTS DESTRUCTIVE ACTION, AND EXCEPT WHERE A PROTECTIVE GUARD'S FAIL-CLOSED DIRECTION REFUSES TO LET THE HOUSE WORK — AND EACH SUCH EXCEPTION IS DOCUMENTED AND EXPOSED." (`:34`)
  > Clause 2 — "a configuration overridden by a higher precedence tier is REPORTED AS OVERRIDDEN." (`:36-38`)
  > Clause 3 — "A REPORTED VALUE MUST DESCRIBE THE SYSTEM'S BEHAVIOUR. If the flag reads `false` while the gauge is served anyway, the surface reporting the flag reports a value that does NOT describe the system's behaviour — an operator reading it concludes the gate is off and is wrong." (`:40-43`)
- **Branch taken:** "**Branch taken: CARVE-OUT-IN-PROSE.**" (`:45`) — "The carve-out is DOCUMENTATION AND TABLE ONLY, and the guard's BEHAVIOUR IS UNCHANGED … The behaviour change AWAITS the EMPEROR'S RULING on the admission rule" (`:55-57`).
- **Enforcement:** "every code site it cites is PINNED (§7) and machine-checked by `tests/unit/test_guideline_absent_config_neutral_pins.py` (registered as `guideline_absent_config_neutral_pins_unit_test` in `.agents/tester/PACKS.md`)" (`:6-9`).

**Consequence for this feature (INFERRED):** a default-ON supersession kill switch is NOT neutral-by-absent — but the carve-out family in this guideline is the *protective-guard* family (fail-closed that starves the house), which a supersession switch is NOT (supersession ON does not starve the system; it *retires* a predecessor). ⇒ A default-ON supersession switch is a **documented exception to Clause 1** and must be declared in the exception table ("each row carrying its direction", `:79-83`) — not silently shipped as "absent ⇒ ON" without an entry.

### Q3.5 THE CONSTRAINT ANSWER — can a default-ON kill switch for supersession be added WITHOUT editing `daemon/config.py`?

**YES — three config.py-free options exist, each with an in-tree precedent.** (The house rule that forbids the config.py edit is the engine's own: "**No `ServicesConfig` edit (F-9)** — flags are read from the environment via `use_engine_enabled`." `daemon/services/engine/dualpath.py:8-9`.)

**OPTION A — an env-only leaf helper module (new file), read at CALL time.**
- Precedent: `daemon/_env_flag.py:57-106 env_flag_enabled` (DEFAULT policy) — used by 8+ call sites; and `daemon/services/engine/dualpath.py:28-38 use_engine_enabled` (a **new-module** env reader that explicitly avoided `ServicesConfig`).
- Absent behaviour (negative control): `env_flag_enabled` returns **True** when the variable is ABSENT (`daemon/_env_flag.py:88` reads `os.environ.get(var, default_value)` with `default_value="1"`, `:54`, `:88`) ⇒ the supersession fence would be **ON** when the switch is absent — the *intended* default-ON posture but **NOT neutral** ⇒ it violates Clause 1 unless declared in the exception table.
- Minimal touch point: the supersession read site only (a new module) — **no currently-running path for non-superseded instances is touched**, PROVIDED the flag is read ONLY inside the supersession branch (i.e. `if superseded and not flag: skip`). Byte-identical behaviour for every non-superseded instance is then guaranteed structurally.
- Restart vs live: **live** (read at call time) — no restart, no promote ceremony, no pause.
- Auditability: env-only ⇒ **no operator audit trail** (no DB row, no router audit line) — weaker than Option B.
- Testability: excellent (inject `environ=` — the `use_engine_enabled(module_slug, environ=None)` precedent at `dualpath.py:28-31`).

**OPTION B — a new `MANAGED_KEYS` row in the daemon-settings DB registry (DB/ENV-ONLY).**
- Precedent: `daemon/services/settings_service.py:949-966` (`wedge_notice_emission_enabled`, `config_path=None` ⇒ "DB/ENV-ONLY — no backing Config field") and `:981-999` (`limits.background_admission_bound`, same shape) — **neither touches `daemon/config.py`**.
- Absent behaviour: **absent DB row ⇒ the registry default applies ⇒ `default=True` ⇒ ON** — i.e. **not neutral** either; but the *reported* value is honest because the registry reports source + value (Clause 3 satisfied — the surface reports what the system does). The registry's own fail-open posture per row is documented at `settings_service.py:1479-1481` ("Fail-open per-row posture mirrors the boot read").
- Minimal touch point: `MANAGED_KEYS` (one dict entry, `settings_service.py:315`) + the supersession read site. **No currently-running non-superseded path is touched** if the read is inside the supersession branch.
- Restart vs live: **live** — "takes effect without a daemon restart" (`settings_service.py:926` for the pok switch; the wedge row is read per tick `:962-964`).
- Auditability: **best** — the router writes an audit line `[Settings] db override set key=%s value=%r subject=%s` (`daemon/routers/settings.py:1035-1040`); the write is registry-gated + validated (404/422, `:1010-1027`).
- Testability: good (the watchdog's per-tick memoised read at `waiting_children_watchdog.py:1130-1152` is the model).

**OPTION C — reuse the engine's per-job `kill_switch_key` (env, tick-time) with NO new flag at all.**
- Precedent: `daemon/services/engine/killswitch.py:98-110 job_killed(kill_switch_key)`; the resolver is injected at `daemon/api.py:4452` as `os.environ.get` and consulted at TICK TIME with no caching (`daemon/api.py:4458-4462`).
- Absent behaviour: absent per-job key ⇒ **"not killed"** (`killswitch.py:103-105`) ⇒ the engine job keeps running ⇒ the supersession reconcile is ON. Note the polarity difference vs `use_engine_enabled` (absent ⇒ False, `dualpath.py:33-34`) — a supersession reconcile that is ENGINE-OWNED has no legacy loop, so the absence polarity must be stated explicitly in the spec.
- Minimal touch point: the `JobSpec`'s `kill_switch_key` string + the engine wiring — **no non-superseded path touched**.
- Restart vs live: **live** (tick-time).
- Auditability: env-only, no audit trail.
- Testability: excellent (pure resolver over an injected function — `killswitch.py:24-25`, `:112-125`).

**RECOMMENDED (INFERRED): Option B (a DB/ENV-ONLY `MANAGED_KEYS` row), with Option A's semantics carried inside the registry's `default=True`.**
Reasoning: (i) the house's own "one durable operator lever" precedent for a *notice/emission* surface is exactly this shape (`wedge_notice_emission_enabled`); (ii) the Decision Module's kill channel — the most recent ruling in this house — is explicitly "the daemon-settings surface — a DB-backed, `settings:write`-scoped store" (`daemon/services/decision/kill.py:3-8`), i.e. the house has already decided that a kill switch over an agent-visible behaviour belongs there, not in an agent tunable; (iii) it is the only option that yields an operator AUDIT trail; (iv) it satisfies Clause 3 and lets the Clause-1 exception be declared as a registry row rather than as prose. The kill switch should gate **ONLY the supersession action** (the retire/release), never the detection — mirroring the wedge doctrine "the switch hides the SYMPTOM; it never touches the defect" (`guideline-wedge-notice-kill-switch.md:39-40`).

### Q3.6 ADDENDUM (d) — release-line implications (INFERRED), and the negative-control baseline

**(d1) Merge-order hazard (no dependence on a slot; no `daemon/config.py` edit).**
- The recommended option (B) touches **only** `daemon/services/settings_service.py` (one `MANAGED_KEYS` entry) + a new supersession module + the supersession read site — **never `daemon/config.py`**. Therefore it is **immune** to lane `ce89f06a`'s uncommitted `daemon/config.py` change landing before or after us: a `config.py` change landing first cannot change our flag's declaration, and our landing first cannot conflict with theirs (different file). Options A and C are equally immune (new module / spec string). **Any option that added a `daemon/config.py` field would be exposed**: if `ce89f06a`'s config.py lands first, our config.py edit would need a rebase onto their tree (possible textual conflict, silent semantic drift if their change touches the same class); if ours landed first, their lane would have to rebase onto ours — a merge-order hazard we must not create.
- The kill-switch option must not depend on landing in or with a specific release slot: Option B's DB registry row is **live-toggleable without a restart** (`settings_service.py:962-964`), so the feature can ship in whatever slot the stage derives; Option A/C are live per call/tick. **None of the three requires a specific slot.** Nothing we ship alters, depends on or blocks the sibling ceremony queue (we touch no promote/stage artifact, no `scripts/upgrade/*`).
- **No pause/restart choreography outside the standard promote** is required by any option: all three are read at runtime (per call / per tick), so the auto-resume-across-restart requirement is untouched — the switch's state lives in the DB (Option B) or the env, both of which survive the restart as data, and no in-flight turn is paused by the switch.

**(d2) Ceremony-counted ordinals.**
- **Migration ordinal:** Option B adds a `MANAGED_KEYS` entry (not a migration) — but the FEATURE will likely add `instances` columns (superseded_by / superseded_at / binding), and THAT is a migration ordinal: `daemon/migrations/versions/` is an ordered, checksummed ledger (152 files today; `20261212_000004_create_live_view_interactive_answers.sql` is the newest — VERIFIED by listing) and a new `.sql` file is a **ceremony-visible** ordinal: the runner keys the ledger on the filename's `YYYYMMDD_HHMMSS` prefix (`daemon/migrations/runner.py:108-111`) and refuses a duplicate prefix with `DuplicateMigrationVersionError` ("Rename one file per pair to a unique version prefix", `daemon/migrations/runner.py:412-448`). ⇒ **the migration ordinal must be derived at stage time, not pre-assumed.**
- **Tool vocabulary / privileged-category count:** the `guidelines` category is privileged entry **#22** and the count is EXACTLY pinned (`tests/unit/tools/test_guidelines_registration.py:25-26`, `:93-120`, and `EXPECTED_PRIVILEGED_SET` with the exact set). A supersession feature that adds no agent-facing tool does not touch it. **But** if the feature adds a tool (e.g. a `superseded` inspection tool), that is a **ceremony-visible** count change. INFERRED: keep the feature tool-free, or the count pin must move in the same lane.
- **Prompt baseline / metrics VOCABULARY_VERSION:** the engine's metrics family vocabulary is the `CATEGORY_STARTER_VOCABULARY` in `daemon/services/engine/spec.py:102-111` ("a LABEL DISCIPLINE, not a gate: `category` is deliberately an OPEN string so the next service class the estate grows needs no code change and no migration", `:94-101`) — a new engine lane registering under a NEW category string is **allowed** and needs no vocabulary-version bump; registering under an EXISTING category (e.g. `"reconciler"` — the category the `watch-reconcile` row uses, `estate.py:72`) keeps the metrics label space unchanged. **Recommendation (INFERRED): use an existing category string.**
- **Tool/vocabulary pins:** `tests/unit/services/test_engine_jobspec_registration.py:939-952` pins the continuity table's recorded defaults against `ServicesConfig.model_fields` — a supersession lane that adds a `ServicesConfig` interval knob would have to appear in the estate table or that pin is unaffected (the pin iterates `CONTINUITY_JOBS`, not all knobs) — but the house rule plus the estate's own drift discipline argue for adding the row to `CONTINUITY_JOBS` (which WOULD change the pinned count `assert len(estate.CONTINUITY_JOBS) == 12` at `tests/unit/services/test_engine_jobspec_registration.py:929` — **ceremony-visible**: the count 12 is a pinned ordinal).

**(b) NEGATIVE-CONTROL BASELINE — absent-switch behaviour and the minimal touch point, per option.**

| Option | Switch ABSENT ⇒ behaviour | Touches a path that runs for NON-superseded instances? | Minimal touch point |
|---|---|---|---|
| A (env leaf module) | **ON** — `env_flag_enabled` returns True when absent (`daemon/_env_flag.py:88` + `:54`). ⇒ NOT neutral; must be declared as a Clause-1 exception (`guideline-absent-config-neutral.md:17`, `:79-83`) | **NO**, if the flag is read ONLY inside the supersession branch | new module + the supersession branch read site |
| B (DB registry row, `default=True`) | **ON** (registry default `default=True`, `settings_service.py:954`; absent row ⇒ default) ⇒ NOT neutral; the registry REPORTS the value + source, so Clause 3 holds | **NO**, same structural guarantee | `MANAGED_KEYS` entry (`settings_service.py:315`) + the supersession branch read site |
| C (engine `kill_switch_key`) | absent per-job key ⇒ **"not killed"** ⇒ the reconcile runs (ON) (`killswitch.py:103-105`) | **NO** | the `JobSpec.kill_switch_key` string + engine wiring |

⇒ **INFERRED conclusion for the negative control:** a default-ON supersession switch cannot be "absent ⇒ neutral" (that would make the feature OFF by default, contradicting the design intent). The surgical route is: the switch is consulted **only** on the supersession path, so for every non-superseded instance the code path is byte-identical to today; the *feature's* neutrality obligation is discharged by the exception table + the guideline, not by making the flag neutral. The one place where "absent" could still leak into non-superseded behaviour is if the flag were consulted to decide whether to *evaluate* supersession at all — that shape would violate the baseline and must be avoided.

---
## Q4 — METRICS / OBSERVABILITY

> Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`). (Cross-reference: the sibling doc `01-investigation-turn-start-surfaces.md` §Q7.2 covers the counter/structured-event registration path from the turn-start side; this section is the metrics-side contract.)

### Q4.1 The counter declaration mechanism

**VERIFIED** — the canonical registry is `daemon/checkpoint_metrics.py` (module docstring, `daemon/checkpoint_metrics.py:1`: *"Canonical metrics registry for v2 (metrics-collection P0, T4/T6) … every metric family in the catalog is registered here and rendered by `render_metrics()` in Prometheus classic text exposition format"*).

- Counter constructor: `daemon/checkpoint_metrics.py:1179 def register_counter(name, label_keys=(), allowed_values=None, help=None, *, family=None, source_idiom="registry", durability="process", cardinality_weight=1, chart_role=None) -> Metric`. Siblings: `register_gauge` at `:1213`, `register_histogram` at `:1245`.
- Serving surface: `GET /api/metrics` — `daemon/routers/metrics.py` (named in the module docstring `daemon/checkpoint_metrics.py:59-61`).
- The **onboarding registration helper** (the enforced path for a NEW family): `daemon/services/metrics_query/wiring/registry.py:74 register_family_metric(...)` — docstring `daemon/services/metrics_query/wiring/registry.py:16-25`: *"`register_family_metric` is the ONLY way this lane registers a metric"*; it makes **AM-2** structural (*"every label key MUST declare `allowed_values`"* — raises at `:104-110`) and **AM-3** structural (*"every registration carries its family metadata (`family` / `source_idiom` / `durability` / `cardinality_weight` / `chart_role`)"* — the first four have NO defaults). The family door's discovery surface is `FAMILY_SPECS: dict[str, FamilySpec]` at `daemon/services/metrics_query/wiring/registry.py:66`; adapters are registered via `register_pull_adapter` (imported at `daemon/services/metrics_query/wiring/w2.py:47`).
- The wave files that carry families: `daemon/services/metrics_query/wiring/{w1,w2,w3,w4,w5,w6,ws_a}.py`. **VERIFIED**: `w2.py:1-35` documents F7–F13 and states the gap that matters for this feature: *"F11's claim latency and **F13's wake-turn / lifecycle counters are NOT registered** — they would need a NEW increment at a producer site (AD3). Their absence is pinned by the adjudication pack."* F13 is *"the instance census (PARTIAL 19/29)"* (`w2.py:26-28`).

**The literal vocabulary list location** — two distinct vocabularies, both in `daemon/checkpoint_metrics.py`:
- `INSTANCE_STATUS_VOCABULARY` — `daemon/checkpoint_metrics.py:356` (10 values: idle, running, waiting, paused, completed, error, terminated, queued, waiting_children, failed), *frozen from* `daemon/repositories/instance/models.py` → `InstanceStatus`.
- `SWEEP_LANE_VOCABULARY` — `daemon/checkpoint_metrics.py:383` (15 lanes); `SWEEP_LANES` frozenset at `:402`.
- `MCP_ROSTER_VOCABULARY` — `daemon/checkpoint_metrics.py:409`; `CHECKPOINT_OP_VOCABULARY` — `:1340`.
- Label-value vocabularies for the query door live in `daemon/services/metrics_query/wiring/vocab.py` (e.g. `WEDGE_REASONS` `:67`, `ANOMALY_CATEGORIES` `:93`, `ANOMALY_SEVERITIES` `:113`). **VERIFIED** rule at `vocab.py:90-93`: *"Extending the vocabulary is a LATER lane (vocab.py edit + a VOCABULARY_VERSION bump), never an ad-hoc write."*

**What a "VOCABULARY bump" mechanically means** — `VOCABULARY_VERSION: int = 12` at `daemon/checkpoint_metrics.py:301`. The bump contract is spelled out in the comment block above it (`daemon/checkpoint_metrics.py:280-300`), verbatim for the most recent bump: *"**12** (interactive-qa-live-views, 2026-12-12) — the TOOL-CATEGORY vocabulary gained the `view-qa` PRIVILEGED category (entry #24, ari-only; four factory-built tools …), so the frozen label set changed and the bump contract requires the marker to move (11 -> 12). The derived artifact `.agents/shared/metrics/tool-categories.json` is REGENERATED from the registry by the artifact pack's own generator mode (`ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=<path>`) — never hand-edited. … The F7 checkpoint `op` enum is UNCHANGED by this bump."*

Mechanically, in this order (INFERRED from the above + the artifact test contract):
1. Edit the source of truth (the frozen set in `daemon/checkpoint_metrics.py`, or the tool-category registration sites).
2. Bump `VOCABULARY_VERSION` (`daemon/checkpoint_metrics.py:301`) **in the same change** — the artifact and the constant *"move in the SAME change"*.
3. Regenerate `.agents/shared/metrics/tool-categories.json` (only if the tool-category label set changed) via the generator mode.
4. Re-pin the cross-check test expectations (see Q4.3/Q4.4).

The version is surfaced by exactly ONE series — `ensemble_metrics_vocabulary_version` (VERIFIED: `daemon/checkpoint_metrics.py:1396 _vocabulary_version_gauge = register_gauge(...)`; policy string at `:428 VERSION_LABEL_POLICY = "current-release gauge only"`; envelope copies it at `daemon/services/metrics_query/envelope.py:78` `"vocabulary_version": VOCABULARY_VERSION`).

**The cross-check test (the pin that keeps the frozen sets honest)** — `tests/unit/persistence/test_checkpoint_metrics_vocabulary.py`:
- docstring `:1-23`: *"Catalog §8 rule **A1**: every closed vocabulary is DERIVED FROM CODE, never hand-listed … a drift in the source breaks the test (and requires a `VOCABULARY_VERSION` bump, the F0.4/A24 bump contract)."*
- `TestInstanceStatusVocabulary.test_matches_the_runtime_enum` `:45-49` — re-derives from `daemon/repositories/instance/models.py` → `InstanceStatus` and asserts set equality; `test_has_ten_values` `:51-53`.
- `test_bumping_the_version_is_a_deliberate_edit` `:165-168` — *"The version is an int (the bump contract's handle)."*

> **Decision-relevant (INFERRED):** if this feature adds a new `InstanceStatus` value (e.g. `superseded`), the A1 cross-check **fails** until `INSTANCE_STATUS_VOCABULARY` is updated AND `VOCABULARY_VERSION` is bumped. That is a two-file-plus-test minimum, and it is the single largest mechanical coupling of this feature to the metrics layer.

### Q4.2 The structured-log-event mechanism

The durable structured-event channel is **`daemon/services/observer_channel/`** (NOT the stdlib logger):
- Package docstring `daemon/services/observer_channel/__init__.py:1-40`: *"the durable, file-first observer channel"* at ONE fixed path `<install_root>/.agents/shared/state/`, with two members: `state.json` (the SNAPSHOT, atomically replaced) and `events.jsonl` (**the EVENTS — APPEND-ONLY, one JSON object per line**; never truncated, never rewritten; bounded by a cap of 10,000 lines, rotating to `events.jsonl.1`).
- **The literal event-name registry (the "kind vocabulary")** — `daemon/services/observer_channel/writer.py`:
  - `KIND_TURN_BUDGET_TRIP = "turn_budget_trip"` — `writer.py:128`
  - `KIND_LOOP_TERMINATION = "loop_termination"` — `writer.py:134`
  - `KIND_CONTAINMENT_KILL = "containment_kill"` — `writer.py:139`
  - `KIND_CONTAINMENT_KILL_UNSUCCEEDED = "containment_kill_unsuccessful"` — `writer.py:145`
  - `KNOWN_KINDS: tuple[str, ...]` — `writer.py:148-153` (the four above).
  - The kind grammar is underscored: `writer.py:143-145` — *"The slug is UNDERSCORED: the kind grammar (`_KIND_RE`) has no hyphen."*
- **The event SCHEMA (an allow-list, not a convention)** — `EVENT_FIELD_NAMES: tuple[str, ...]` at `writer.py:159`; docstring `writer.py:157-159`: *"The event record's field set — the SCHEMA FLOOR. The record is an ALLOW-LIST: a key that is not on this list is REFUSED, which is what makes 'never accept an env/command-line/payload field' structural rather than a convention."* Validation: `_validate_event_record` at `writer.py:666`.
- Write API: `append_record` `writer.py:1396`, `append_event` `writer.py:1480`; the emit line `writer.py:1471` *"observer_channel: event appended (kind=%s, event_id=%s)"*.
- The sibling writer that uses the same channel: `daemon/services/ram_guard_events.py` (the package docstring says the RAM guard's `state.json` is *"a MEMBER of this same directory"*).
- A caller-side seam pattern: `daemon/graph.py:2403 TURN_BUDGET_CHANNEL_FACTORY: Any | None = None` — *"The test seam for the durable channel — a factory returning a channel bound to a fake install tree. `None` ⇒ the production build resolves the install tree itself."*

> **Decision-relevant (INFERRED):** a "superseded" structured event fits the observer channel exactly: one new `KIND_*` constant + one entry in `KNOWN_KINDS` + (if new fields) an `EVENT_FIELD_NAMES` entry — and it rides the **durable** ledger, so it survives restart, which matters for the Emperor's "old instance hidden but still working" complaint. The channel is append-only + content-free-ish; the RAM-guard lane is the precedent for a *second* writer in the same channel.
- **NOT FOUND** (searched `daemon/` for `log_event`, `STRUCTURED_EVENT`, `structured_event`, `log_event=`): there is **no** `log_event()` helper and no separate "structured event name" registry besides `KNOWN_KINDS` + the stdlib `logger` calls. `daemon/logging_setup.py` is pure stdlib wiring (docstring `:1-4`: *"Canonical daemon logging wiring — dual-level handlers"*); `daemon/services/log_sumup.py` is a *windowed aggregator* (`record()` + `ensure_family()` + one sumup line per family per window — docstring `:1-6`), not an event registry.

### Q4.3 `tool-categories.json` — location, generation, committed-vs-derived

- **Location (VERIFIED)**: `.agents/shared/metrics/tool-categories.json` — declared as `TOOL_CATEGORY_ARTIFACT_RELPATH = ".agents/shared/metrics/tool-categories.json"` at `daemon/checkpoint_metrics.py:431` (resolver `tool_category_artifact_path` imported at `tests/unit/tools/test_tool_category_artifact.py:48`).
- **Content (VERIFIED)**: a JSON object with `"categories"` (a sorted list), `"count"`, `"reserved": "other"`, `"source"` — head read shows **67** categories incl. `view-qa`, `prompt-assent`, `instance_read`, `instance_ops`, `self-alarm`, `board-link`, `room`, `guidelines`, `memoir`, `wedge-capture`, `metrics-read`, `nest-report-read`.
- **Committed AND derived — both.** VERIFIED from `daemon/checkpoint_metrics.py:425-429`: *"The tool-category vocabulary is process-dependent and therefore NOT hand-listed: it is generated by `tests/unit/tools/test_tool_category_artifact.py` into the committed artifact below, and the same test re-runs the generator and FAILS when the on-disk artifact drifts (the drift check). The artifact is canonical; the prose number is not."*
- **The generator command (VERIFIED, quoted verbatim from `tests/unit/tools/test_tool_category_artifact.py:18-24`)**:
  ```
  ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=/tmp/tool-categories.json \
      uv run python -m pytest tests/unit/tools/test_tool_category_artifact.py -q
  cp /tmp/tool-categories.json .agents/shared/metrics/tool-categories.json
  ```
  and the same docstring pins the safety rule: *"The COMMITTED artifact … is never rewritten by a test run — the ambient regeneration env var alone cannot authorise it (F11: it used to make the drift check compare the file to itself)."* Env constant: `REGENERATE_ENV = "ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT"` (`test_tool_category_artifact.py:59`).
- **Derivation source**: the registry's own source of truth — *"the `CATEGORY_MODULES` map plus the `@register_tool_category("...")` call sites in `daemon/tools/`"* (`test_tool_category_artifact.py:33-38`); `_registered_category_keys()` at `:87` AST-scans `daemon/tools/*.py` for `register_tool_category` decorators (docstring `:89-95`: *"Factory-created tools never appear in `_tool_metadata` at import time, so the decorator call sites are the complete set."*). `get_tool_categories()` lives at `daemon/tools/_tool_registry.py:1598`.
- **Freeze rule**: *"changing it requires bumping `VOCABULARY_VERSION`"* (`test_tool_category_artifact.py:28-31`); at runtime an unknown category folds to the reserved `other` bucket, so cardinality is bounded by (derived count + 1).

### Q4.4 The "grep-derived pin files"

**VERIFIED — they are not separate pin *files*; they are PIN *SITES* inside test files, and the census is re-derived by grep at every ceremony.** The canonical census + the three greps live in the registry prose itself, `daemon/tools/_tool_registry.py:486-492`, verbatim:

> `# DERIVE THE PIN SET BY GREPPING THE TREE — do NOT trust this prose:`
> `  grep -rn "PRIVILEGED_TOOL_CATEGORIES == frozenset" tests/ test/ --include=*.py`
> `  grep -rn "PRIVILEGED_TOOL_CATEGORIES == EXPECTED_PRIVILEGED_SET" tests/ test/ --include=*.py`
> `  grep -rn "len(PRIVILEGED_TOOL_CATEGORIES)" tests/ test/ --include=*.py`
> `Silent additions and silent removals (fail-open regressions) both trip the pins.`

And the prose states the current expected shape at `daemon/tools/_tool_registry.py:479-485`: *"The exact-set pin surface is now THIRTEEN comparison sites (EIGHT `EXPECTED_PRIVILEGED_SET` definitions + FIVE inline `frozenset` literals) and the count-pin surface is FOURTEEN assertion sites. The site/file census is re-derived BY GREP at every lane ceremony … the numbers below are the 2026-12-12 interactive-qa-live-views derivation, never a frozen literal to copy forward."*

**Lane C's re-derivation by running exactly those three greps (VERIFIED — `out/q6_grep1.txt`, `out/q6_grep2.txt`, `out/q6_grep3.txt`):**
- grep 1 (inline `frozenset` exact-set pins) → **5** sites in 5 files.
- grep 2 (`== EXPECTED_PRIVILEGED_SET`) → **8** sites in 8 files.
- grep 3 (`len(PRIVILEGED_TOOL_CATEGORIES)`) → **28** hits across **14** files (15 are the literal `== 24` count assertions; the rest are the memoir registration file's *anti-staleness* assertions on sibling counts — e.g. `tests/unit/test_memoir_registration.py:402` `assert "assert len(PRIVILEGED_TOOL_CATEGORIES) == 24" in source, rel` — plus the mutation pack's derived find/replace pair `test/packs/metrics_read_mutation_matrix_test.py:101` `_COUNT_FIND = f"assert len(PRIVILEGED_TOOL_CATEGORIES) == {len(_PRIV_COUNT_NOW)}"`).
- **Distinct pin files = 20** (19 test files + 1 mutation pack), listed in Q6.1.

**The mutation-pack requirement** — `daemon/tools/_tool_registry.py:466-475`: *"the mutation-pack find/replace STRING pairs (`test/packs/metrics_read_mutation_matrix_test.py` MT-01 … and the guideline-read-tool lane's MT-G01 … the pack also needs every new category as a MUTATION TARGET — a category with no mutation target is not covered by the matrix)."* This matches the POK row `priv-category-rotates-mutation-matrix` (VERIFIED via `pok_query`: *"New privileged tool category ROTATES test/packs/metrics_read_mutation_matrix_test.py (find-string derives from `len(PRIVILEGED_TOOL_CATEGORIES)` at import; stale id => SKIPPED+FAIL). Editing it is lane-legitimate + REQUIRED."*).

### Q4.5 EXACT FILE LIST — "add N counters + 1 structured log event"

INFERRED (from the verified mechanisms above; each row states its trigger condition):

| # | File | What changes | Trigger |
|---|---|---|---|
| 1 | `daemon/checkpoint_metrics.py` | new `register_counter(...)` module-level constants (e.g. `ensemble_instance_superseded_total`) — **or**, for a query-door family, register via `daemon/services/metrics_query/wiring/registry.py:74` instead | always |
| 2 | `daemon/checkpoint_metrics.py:356` `INSTANCE_STATUS_VOCABULARY` | add the new status value **iff** a new `InstanceStatus` member is added | if status enum grows |
| 3 | `daemon/checkpoint_metrics.py:301` `VOCABULARY_VERSION` | bump 12 → 13 — **same commit** as (2) and (4) | if any frozen label set changes |
| 4 | `.agents/shared/metrics/tool-categories.json` | regenerate (never hand-edit) — only if a tool category was added/renamed | if categories change |
| 5 | `daemon/services/metrics_query/wiring/vocab.py` | new/extended label-value vocabulary + the `allowed_values` set it feeds | if new label values |
| 6 | `daemon/services/metrics_query/wiring/w2.py` (or a new wave file) | the F-family adapter + `register_family_metric(...)` call + `FAMILY_SPECS` row | if the counter is a query-door family |
| 7 | `daemon/services/observer_channel/writer.py:128-153` | new `KIND_*` constant + `KNOWN_KINDS` entry (+ `EVENT_FIELD_NAMES` if a new field) | always (the 1 event) |
| 8 | `tests/unit/persistence/test_checkpoint_metrics_vocabulary.py` | re-derive expectations (the A1 cross-check) | if (2)/(3) |
| 9 | `tests/unit/tools/test_tool_category_artifact.py` | re-run generator + re-pin the drift expectation | if (4) |
| 10 | `tests/unit/persistence/test_checkpoint_metrics_registry.py` | registration-surface expectations for the new counters | if (1) |
| 11 | producer call site(s) (e.g. `daemon/services/instance_messaging.py`, `daemon/services/instance_lifecycle.py`) | the actual `.inc()` / event append | always |
| 12 | `test/packs/metrics_read_mutation_matrix_test.py` | new mutation target for a new privileged category | if a category is added |

### Q4.6 Per-instance READ surfaces + what a binding field must ride on

**(a) API route — instance detail.** `daemon/routers/instances.py:724 @router.get("/{instance_id}", response_model=InstanceInfo, dependencies=[scope_required("instances:read")])` → `async def get_instance(...)` (`:725`). It builds the payload **field-by-field** at `daemon/routers/instances.py:748-772` — e.g. `watchover_enabled=bool(instance_meta.get("metadata", {}).get("watchover_enabled", False))` (`:760`). A new field therefore needs an **explicit line here** or it is silently dropped. The list sibling: `daemon/routers/instances.py:486 list_instances`.
The public DTO: `daemon/models/instance.py:36 class InstanceInfo(BaseModel)` — explicit `Field(...)` declarations (`:40-110`), e.g. `watchover_context: str | None = Field(default=None, description="The watchover context string …")`.

**(b) The front door's `list_missions` tool.** `daemon/tools/missions.py:841 async def list_missions(...)` under `@register_tool_category("mission")` + `@tool(args_schema=ListMissionsInput)`; returns `{"missions": [_mission_summary_dict(r) for r in rows], "limit": bounded_limit, "truncated": truncated}` (`:895-905`). **It NEVER writes** — *"These tools NEVER write — they are pure read-model projections of `Instance.status` (+ `JobItem.terminal_reason` for the W4 DEAD hazard)"* (`daemon/tools/missions.py:126-128`). The liveness vocabulary is a **single source of truth**: `daemon/services/work_status.py` → `_STATUS_CANONICAL_MAP`, imported at `daemon/services/mission_resolver.py:102`; the canonical instance→liveness mapping is documented at `daemon/services/mission_resolver.py:111-129` (e.g. `TERMINATED → "cancelled"`, `RUNNING/WAITING/WAITING_CHILDREN → "processing"`). The tool-side filter set is `_LIST_MISSIONS_LIVENESS_VALUES` at `daemon/tools/missions.py:156` — *"Keep aligned with `_STATUS_CANONICAL_MAP` minus `"dead_letter"`"* (`:150-156`).

**(c) The board.** `daemon/tools/board_tools.py:1-4` — *"Agent-facing board tools — the `board` category (4 tools)"* (`board_create` / `board_update` / `board_list` / `board_get`, `:38`); *"a thin closure layer over `daemon.services.board_service.BoardService` … They NEVER write to the DB directly"* (`:4-6`). The board is **PRIVILEGED (entry #9)** and double-gated: the category plus a per-body `_is_board_authorized` helper (`daemon/tools/board_tools.py:20-31`). The board is a **durable global work board**, not an instance registry (`daemon/tools/board_tools.py:36-38`: *"the board is durable, global, and shared by every Ari instance"*).

**(d) The instance READ tool category (the most direct surface).** `daemon/tools/instance_read.py:1-14` — *"Instance READ tools — the `instance_read` privileged category (5 tools)"*: `instance_list` (fleet census), `instance_get` (deep detail for ONE instance), `instance_health`, `fleet_capacity_summary`, `instance_fleet_summary`. Its field model is **orthogonal, D-19** (`daemon/tools/instance_read.py:22-38`): `status` (the instance's own 10-value domain, the ONLY server-side filter), `liveness` (derived from `_STATUS_CANONICAL_MAP`), `stale`/`idle_seconds` (the time axis), `pause_marker`. Access posture is double-gated (`:53-60`).

**What a `superseded_by` / `superseded_at` / binding field must ride on (VERIFIED facts → INFERRED conclusion):**
1. **Storage.** The `instances` table is `daemon/repositories/instance/models.py:47 class Instance(SQLModel, table=True)` with columns `instance_id, project_id, agent_id, agent_dir, agent_name, agent_tag, parent_id, status, instance_metadata (JSONB), version, last_activity_at, boot_re_drive_at, created_at, updated_at, paused_at` (`:51-88`). Two routes: (i) **new columns** on `instances` — then a migration file is required under `daemon/migrations/versions/` (see Q5); or (ii) **inside `instance_metadata` (JSONB)** — the precedent is `watchover_enabled` / `watchover_context`, read from `instance_meta["metadata"][...]` at `daemon/routers/instances.py:760-762` and documented at `daemon/models/instance.py:93-97`. (ii) needs no migration.
2. **Status.** If the terminal semantic is a new `InstanceStatus` member, it must be added to the enum (`daemon/repositories/instance/models.py:20-31`) AND to `INSTANCE_STATUS_VOCABULARY` (`daemon/checkpoint_metrics.py:356`) with a `VOCABULARY_VERSION` bump (`:301`) — else the A1 cross-check (`tests/unit/persistence/test_checkpoint_metrics_vocabulary.py:45-49`) goes red.
3. **Projection.** `manager.get_instance_info` (the dict the route reads) must carry the field.
4. **Route + DTO.** An explicit line in `daemon/routers/instances.py:748-772` + a `Field(...)` in `daemon/models/instance.py:36-110`; the list route `daemon/routers/instances.py:486` too (for the UI/board list).
5. **Liveness.** If a new status is added, `daemon/services/work_status.py _STATUS_CANONICAL_MAP` must map it (and `daemon/tools/missions.py:156 _LIST_MISSIONS_LIVENESS_VALUES` must stay aligned) — otherwise `list_missions` and `instance_read` will not show the new state.
6. **Tool surfaces.** `daemon/tools/instance_read.py` serializers (census + detail) and, if the board must show it, the board service row.
7. **Precedent to reuse (VERIFIED)**: the house already has a "superseded" terminal semantic for *commissions* — `daemon/services/mission_record_service.py:1065-1075 supersede_commission(...)` → `CommissionState.SUPERSEDED.value`, and `abandon_commission` validates a frozen reason set **at the writer** (`mission_record_service.py:1043-1057`: *"THE FROZEN VOCABULARY IS VALIDATED HERE — AT THE WRITER."*).

### Q4.7 What the house exposes per-instance today — summary

| Surface | Path | Selects / serializes |
|---|---|---|
| API instance detail | `daemon/routers/instances.py:724 get_instance` → `InstanceInfo` | explicit field map, `daemon/routers/instances.py:748-772` |
| API instance list | `daemon/routers/instances.py:486 list_instances` | list projection (shared with the UI tree) |
| `list_missions` tool (front door) | `daemon/tools/missions.py:841` | mission summaries, liveness derived from `Instance.status` |
| `instance_read` tools | `daemon/tools/instance_read.py` (`instance_list`, `instance_get`, …) | fleet census / deep detail; status + liveness + stale + pause_marker |
| board | `daemon/tools/board_tools.py` (`board_list`/`board_get`) | durable GLOBAL work items, NOT instances |

### Q4.8 FOUR-CLASS discrimination: husk / superseded / standing duty / live — addendum (c)

**Target instance (READ-ONLY, NOT TOUCHED):** `797c93b3-cab3-47c4-b251-6f9dc0395d87` — a NEVER-DISPATCHED HUSK (agent `ari`, intent kind `schedule-fire`, zero turns, sitting in the Ari-room roster). It is neither a superseded chat session nor a standing duty. No DB access, no instance call was made against it; the classification below is derived from CODE + the brief, not from reading its row.

**The signals that exist TODAY (VERIFIED), per class:**

| Class | Signals that exist today | Model + serializer citations |
|---|---|---|
| **husk** (never dispatched) | (1) the **dispatch-intent stamp** is present with an ACTIONABLE kind — `instances.metadata["dispatch_intent"]`, kinds `{inbound-message, schedule-fire, spawn-brief, none-by-design}`; a stamped actionable kind ⇒ Gate 0 **proceeds** (`none-by-design` ⇒ exempt) | stamp model `daemon/services/dispatch_intent.py:38` (`DISPATCH_INTENT_KEY = "dispatch_intent"`), kinds `:42-44`, reasons `:45-62`, stamp body `:81-89` (`v`,`kind`,`reason`,`by`,`key`,`expected_within_s`,`minted_at`); stamp written at spawn in the SAME commit as the instance row (`dispatch_intent.py:4-10`: *"one JSON key written by the spawn transaction … There is no `instances` column and no backfill — a pre-stamp row reads as `unknown` (observe-only), never as a husk."*); gate `daemon/tools/instance_read.py:1738 _husk_gate0` (returns `(intent, by_design)`; `:1763-1771`) |
| | (2) NO task, NO job item, NO message, NO child, NO pending question, NO pause marker, and NO activity beyond the SPAWN stamp (`last_activity_at` null, or inside `SPAWN_STAMP_WINDOW_SECONDS` of `created_at`) | detector contract `daemon/tools/instance_read.py:1284-1298`; constants `:157 DEFAULT_HUSK_MIN_AGE_SECONDS = 86_400` and `:218 SPAWN_STAMP_WINDOW_SECONDS = 60`; row-local candidate `_husk_row_local_candidate` `:1802`; evidence legs (job items / checkpoint / task) `:1551-1623` |
| | (3) the detector's own verdict row | detector list `:1284` (`never-dispatched-husk` is the SEVENTH detector); row shape `_flagged_row` `:1474-1488` — serializes `instance_id, agent_id, status, idle_seconds, pause_marker, detail`; the health payload `:1240-1258` (`detectors`, `total_flagged`, `scan_truncated`, `scan_stop_reason`, `evidence_legs`) |
| **by-design idle (exempt, NOT a husk)** | intent kind `none-by-design` ⇒ `by_design="stamped"` (exempt); OR the STRUCTURAL inference `_is_user_facing_root(parent_id, source_type)` ⇒ `by_design="inferred"` (a conversation root — this is how "a lost Discord inbound" is told apart from "`/new`") | `daemon/tools/instance_read.py:1738-1771` (Gate 0, ORDER IS LOAD-BEARING per R7); the exempt row `_by_design_row` `:1772-1799` (adds `intent`, `by_design`, `parent_id`, `source_type`, `structural_user_facing_root`); the split of the two buckets at `:2059-2060` (`by_design_stamped`, `by_design_inferred`) |
| **standing duty** (a schedule that REUSES the instance) | the schedule's `instance_mode` — `reuse_instance` vs `new_instance`; a reused instance is the one that ACCRUES work on each fire and is idle between fires (i.e. idle-but-expected) | `daemon/sources/adapters/scheduler.py:503` (`instance_mode` read from the scheduler config), `:526-531` (mode resolution), `:1490` and `:3040` (`if self._instance_mode != SchedulerInstanceMode.REUSE_INSTANCE:` ⇒ the non-reuse path spawns a FRESH instance per fire), `:1725` (`"instance_mode": self._instance_mode.value` in the emitted payload) |
| **live** | `status` ∈ {running, waiting, queued} + fresh `last_activity_at` + live job/task/message rows | instance row model `daemon/repositories/instance/models.py:47-88` (`status` `:62`, `instance_metadata` `:64`, `last_activity_at` `:72`, `created_at`/`updated_at` `:86-87`); status enum `:20-31`; the census/detail serializers `daemon/tools/instance_read.py`, the API route `daemon/routers/instances.py:724`, the mission projection `daemon/tools/missions.py:841` |
| **superseded** | **NOTHING EXISTS TODAY.** No `InstanceStatus` member (`:20-31` — the enum is exhaustive over 10 values), no column on `instances` (`:51-88`), no `instances.metadata` key, no observer-channel kind (`daemon/services/observer_channel/writer.py:148-153` `KNOWN_KINDS` has 4 kinds, none about supersession), no mission/commission projection for instances (the only `superseded` semantic in the house is the COMMISSION one — `daemon/services/mission_record_service.py:1065-1075 supersede_commission` → `CommissionState.SUPERSEDED`, which is the mission ledger, NOT the instance row), no board row | NOT FOUND by grep across `daemon/` for a supersession field on the instance path |

**What `superseded_by` / `superseded_at` / binding must ride on so the surface shows the superseded class DISTINCTLY from the husk class (INFERRED — reason: the husk detector's evidence legs are all ABSENCE-based, and absence cannot separate "never dispatched" from "dispatched then superseded"):**
1. **A durable, POSITIVE binding record on the instance row** — `superseded_by` (the instance that replaced it) + `superseded_at` (timestamp) + the binding key (chat source/thread), because the husk class is defined by ABSENCE (no task/job/message/child/question/marker) and a never-dispatched-but-already-superseded chat instance would otherwise be INDISTINGUISHABLE from a husk. Storage: either new columns on `instances` (then a `daemon/migrations/versions/*.sql` migration) or — zero-migration — inside `instance_metadata` (the precedent is `watchover_enabled`/`watchover_context`, read at `daemon/routers/instances.py:760-762` and documented at `daemon/models/instance.py:93-105`).
2. **A status member** (`superseded`) so the row is self-describing to every existing projection: `InstanceStatus` (`daemon/repositories/instance/models.py:20-31`) → `INSTANCE_STATUS_VOCABULARY` (`daemon/checkpoint_metrics.py:356`) → `VOCABULARY_VERSION` bump (`:301`) → `_STATUS_CANONICAL_MAP` (`daemon/services/work_status.py`, imported at `daemon/services/mission_resolver.py:102`) → `_LIST_MISSIONS_LIVENESS_VALUES` (`daemon/tools/missions.py:156`). **INFERRED**: without this, `list_missions` and `instance_read` cannot render the class at all (both derive liveness from `status` alone — `daemon/tools/missions.py:126-128`).
3. **The husk detector must EXCLUDE superseded rows** — the predicate's exclusion arm is at `daemon/tools/instance_read.py:1834-1835` (`if by_design != "none":` ⇒ excluded) and the candidate assembly at `:2245`, `:2260`, `:2362`. A superseded-but-never-dispatched row would otherwise be reported as a husk (a FALSE POSITIVE) and counted in `total_flagged` (`:1241`).
4. **The row shape must carry the class** — `_flagged_row` (`:1474-1488`) currently serializes only `instance_id, agent_id, status, idle_seconds, pause_marker, detail`; the class discriminator must be added there (and to the census/detail serializers) — the `detail` string is explicitly the mechanism-carrying field (*"The `detail` string names the mechanism, so a husk row is never mistaken for an activity-derived idle"*, `:1296-1298`), so the superseded class needs its own mechanism wording.
5. **The API route + DTO** — `daemon/routers/instances.py:748-772` (explicit field map; a new field is silently dropped otherwise) + `daemon/models/instance.py:36-110` (`InstanceInfo`).
6. **The board is NOT the surface for this class** (VERIFIED): `daemon/tools/board_tools.py:36-38` — *"the board is durable, global, and shared by every Ari instance"*; board rows are work items, not instances. A board row may CARRY A POINTER to a superseded instance, but the class itself belongs on the instance row.

---

**Refinement #2 and the 23:10Z ruling update: see Addendum A (§A.1, §A.3) and Addendum B (§B.1, §B.2, §B.3) at the end of this file — where they conflict with the above, the addenda win.**
**Design caution 00:15Z + pointer 00:25Z (second-actor visibility, three candidate surfaces, typed-token convention, user-origin provenance): see Addendum C.**

## Q5 — SCHEMA

> Lane B (`b60681da-16b8-4ca1-b974-26aea6fa9366`).

### Q5.1 The rule + its authoritative statement

- **The rule (as the house holds it):** every NEW SQLModel table gets its own `daemon/migrations/versions/*.sql` file; the `.sql` runner is the **SQLite** path; PostgreSQL gets its schema from `SQLModel.metadata.create_all()` (PG migrates at boot).
- **The authoritative "the runner is SQLite-only" statement, VERIFIED in code** — `daemon/manager.py:9476-9489 _ensure_postgres_columns` docstring: "`SQLModel.metadata.create_all` only creates tables that don't exist; it does not add columns to existing tables. **The migration runner (run_pending_migrations) skips non-SQLite engines.** So for production Postgres we explicitly add columns that newer code depends on. The `IF NOT EXISTS` clauses make this safe to re-run on every startup." **The most authoritative in-tree statement is the DUAL-DRIVER NOTES header of each migration file**, e.g. `daemon/migrations/versions/20261121_120000_create_engine_jobs.sql:42-56`:
  > "- SQLite (this file): runs via the .sql migration runner on every startup (idempotent CREATE TABLE IF NOT EXISTS). **This file is the persistent record for the brand-new table.**" (`:37-39`)
  > "- PostgreSQL: the schema comes from SQLModel.metadata.create_all with `daemon/repositories/engine/models.py` as the canonical source … **Brand-new table, so there is NO `_ensure_postgres_columns` mirror** (that hook is for COLUMN evolution on pre-existing tables). The PG-side runner is a NO-OP for this file." (`:40-46`)
  > "- EVERY STRING COLUMN IS TEXT (never VARCHAR) on either driver. The JSON payloads (`metadata`) are TEXT here so the file stays SQLite-valid; the model types them with the house dual-driver `JSONBType` (JSONB on PostgreSQL, JSON on SQLite)." (`:47-50`)
  And for a COLUMN addition: `daemon/migrations/versions/20261123_190000_add_instance_boot_re_drive_at.sql:25-34` — "PostgreSQL: the schema comes from SQLModel create_all (the Instance SQLModel in `daemon/repositories/instance/models.py` carries the field) plus the probe/idempotent ALTER in `daemon/manager.py::_ensure_postgres_columns`. The .sql runner is a NO-OP on PG." (`:28-32`).
- **Runner is SQLite-first but dual-driver aware** — `daemon/migrations/runner.py` (894 lines): version parsed from the filename `^(\d{8}_\d{6})` (`:108-111`); `-- UP` / `-- DOWN` sections parsed by regex (`:117-125`); `MANUAL: TRUE` marker ⇒ not auto-applied (`:127-133`); `PRECONDITION:` marker ⇒ driver floor, recorded on the ledger row and never failing boot (`:135-147`, `:592-593`).

### Q5.2 Naming convention + three real examples

- **Naming convention:** `{YYYYMMDD}_{HHMMSS}_{description}.sql` (`daemon/migrations/README.md:38-49`), description verbs in use: `create_<table>` (new table) and `add_<column/feature>` (additive column); `system_` prefix for a data migration (`20261210_000001_system_background_queue_to_fifo_peak_gated.sql`).
- **NEW-TABLE example (the fullest recent one):** `20261128_132500_create_husk_recovery_ledger.sql:1-52` — "ROW-SHAPE VOCABULARY (mirrored in BOTH this file AND `daemon/repositories/husk_recovery/models.py` … the DB CHECK constraints below make the vocabulary FAIL-CLOSED at the storage layer)" (`:19-22`).
- **NEW-TABLE example (minimal):** `20261212_000001_create_live_view_interactive_views.sql` — minimal shape: `id TEXT PRIMARY KEY, root_name TEXT NOT NULL, rel_path TEXT NOT NULL, title TEXT NOT NULL, creator_agent_id TEXT NOT NULL, creator_instance_id TEXT NOT NULL, project_id TEXT, write_token_hash TEXT NOT NULL, notified_at TEXT, notify_count INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL` + `CREATE TABLE IF NOT EXISTS` + `DROP TABLE IF EXISTS` (`:61-77`).
- **ENGINE-NEW-TABLE example:** `20261121_120000_create_engine_jobs.sql` — table `engine_jobs`, one row per registered job, `id` = stable ops slug, `version` bumped per re-registration, durable self-describing columns (`service_tag` UNIQUE, `service_name`, `category`, `module_info`, `description`, `metadata` JSON blob), no `action_by`/`acted_at` (fence F-3), 3-site index lockstep with the model + parity test (`:51-54`).
- **ADDITIVE-COLUMN example (the shape a `superseded_at` / `superseded_by` would take):** `20261123_190000_add_instance_boot_re_drive_at.sql` — **re-read by the assembler: confirmed**; 44 lines total. Header `:1-24` documents what the column is and the CAS shape; DUAL-DRIVER NOTES `:25-34`; ROLLBACK POSTURE `:36-37`; `-- UP` at `:41` = `ALTER TABLE instances ADD COLUMN boot_re_drive_at TIMESTAMP;`; `-- DOWN` at `:43-44` = "SQLite cannot DROP COLUMN easily; leave the column in place (additive-only)".

### Q5.3 Checksum + reversibility

- **Checksum:** computed as SHA-256 of the FILE CONTENT — `daemon/migrations/runner.py:86-90`:
  ```python
  @property
  def checksum(self) -> str:
      """Calculate SHA-256 checksum of the file content."""
      content = self.path.read_text(encoding="utf-8")
      return hashlib.sha256(content.encode()).hexdigest()
  ```
  stored on the ledger row at `runner.py:586` (`checksum=migration.checksum`). On mismatch the runner **warns** (README "Checksum Validation: Detects modified migration files", `daemon/migrations/README.md:17`; troubleshooting `README.md:476-478`) — it does NOT abort the boot.
- **Up/down reversibility:** both sections are parsed (`:118-125`); a file MAY omit `-- DOWN` (down_sql = "" when absent, `:125`); the house convention is **additive-only**: `20261123_190000_add_instance_boot_re_drive_at.sql:36-44` — "ROLLBACK POSTURE: additive only. DOWN leaves the column in place (SQLite cannot DROP COLUMN easily); the code ignores it when the lane is fenced off."; and `20261128_132500_create_husk_recovery_ledger.sql:49-52` — "ROLLBACK POSTURE: additive only. DOWN drops the indexes and then the table, in reverse order. **No semicolon in any TRAILING (inline) comment: the runner strips only full-line comments.**" SQLite `DROP COLUMN` caveats: `daemon/migrations/README.md:63-64`, `:247-259`.
- **Duplicate-prefix guard:** `daemon/migrations/runner.py:36-45 DuplicateMigrationVersionError` + the check at `:395-450` — "Rename one file per pair to a unique version prefix … No migration was applied: this check runs before the apply loop." (`:42-47`).

### Q5.4 Where `instances` lives + JSON/JSONB handling

- Model: `daemon/repositories/instance/models.py:47-126 class Instance(SQLModel, table=True)`, `__tablename__ = "instances"` (`:47-49`). Column list (VERIFIED by reading `:51-126`): `instance_id` (PK), `project_id`, `agent_id`, `agent_dir`, `agent_name`, `agent_tag`, `parent_id`, `status`, `instance_metadata` (→ column `metadata`, `JSONBType`), `version`, `last_activity_at`, `boot_re_drive_at`, `created_at`, `updated_at`, `paused_at`, `attestation_denied_count`, `completion_gate_escalated`. The class also holds `InstanceHierarchy` (`:38-44`).
- `status` is a plain TEXT column with an enum in the same file: `daemon/repositories/instance/models.py:20-34 class InstanceStatus(str, enum.Enum)` = `idle, running, waiting, paused, completed, error, terminated, queued, waiting_children, failed` — **there is no `superseded` member today** (VERIFIED). `InstanceStatus.is_valid` at `:16-18`.
- **JSON/JSONB:** `daemon/repositories/infra/types.py:35 class JSONBType(TypeDecorator)` — "`impl = JSON`", "`cache_ok = True`", `load_dialect_impl` returns `dialect.type_descriptor(JSONB())` for `dialect.name == "postgresql"` else `JSON()` (`daemon/repositories/infra/types.py:40-76`); `process_bind_param` is a deliberate no-op (`:78-86`). The rationale is written in the class docstring: "The decorator pattern is preferred over per-dialect table forks because it keeps a single `SQLModel` table definition portable across both backends" (`:50-55`).
- **Does a new nullable JSON column on `instances` need anything special per dialect?** INFERRED: **NO per-dialect fork is needed** if the column is declared with `sa_column=Column("metadata", JSONBType)` (the existing pattern, `daemon/repositories/instance/models.py:64-67`); in the `.sql` file the column is written as **TEXT** on SQLite and the model carries the JSONBType (the house rule, `20261121_120000_create_engine_jobs.sql:53-56`). A nullable JSON column needs no backfill (NULL ⇒ absent). If instead the supersession fields are **scalars** (a timestamp + an id), the house's precedent is the plain nullable column (`boot_re_drive_at`, `daemon/repositories/instance/models.py:74-84` + its `.sql` + the `_ensure_postgres_columns` mirror at `daemon/manager.py:9476`), NOT a JSON blob.
- **Portability seam note (Q2 §Q2.4):** the seam map states "### 3.4 The DB-dialect seam is **NOT** an OS seam" (`.agents/shared/planning/portability-seam-map/seam-map.md:593`) — a supersession column must therefore be written once, dual-driver, not forked.

---
## Q6 — TOOL REGISTRATION + PIN CEREMONY

> Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`).

### Q6.0 RELEASE-LINE CONTEXT (verbatim, binding) — addendum (d)

> "live is v0.32.62; v0.32.68 is another lane's sole promote-safe slot; v0.32.69 and v0.32.70 are staged-uncertified. Our slot is derived live at stage time. The ceremony queue belongs to a sibling session — nothing we ship may alter, depend on or block it."

**Implication (INFERRED) — every ceremony-visible ordinal this feature would bump, with the file:line where it is asserted:**

| Ordinal | Current value | Asserted at | Bumped by |
|---|---|---|---|
| Tool-category vocabulary count (frozen label set) | **67** (`.agents/shared/metrics/tool-categories.json` `"count": 67`) | artifact JSON `"count"` field; drift-checked by `tests/unit/tools/test_tool_category_artifact.py` (generator + drift check) | a NEW tool CATEGORY |
| Privileged-category count | **24** | 15 `== 24` assertions across 14 files (`out/q6_grep3.txt`; e.g. `tests/unit/tools/test_live_view_qa_registration.py:94`, `tests/unit/tools/test_prompt_assent_registration.py:218` and `:276`, `tests/unit/test_memoir_registration.py:153`); the prose census at `daemon/tools/_tool_registry.py:479-485` | a NEW privileged category |
| Exact-set pin surface | 13 comparison sites (8 `EXPECTED_PRIVILEGED_SET` + 5 inline `frozenset`) | `daemon/tools/_tool_registry.py:479-483`; re-derived by the 3 greps at `:486-492` | a new privileged category |
| Distinct pin files | **20** (19 test files + `test/packs/metrics_read_mutation_matrix_test.py`) | the same 3 greps | a new privileged category |
| `VOCABULARY_VERSION` | **12** | `daemon/checkpoint_metrics.py:301`; surfaced as `ensemble_metrics_vocabulary_version` (`:1396`), pinned at `tests/unit/persistence/test_checkpoint_metrics_vocabulary.py:145`, `:155` | any frozen label-set change |
| `INSTANCE_STATUS_VOCABULARY` size | **10** | `daemon/checkpoint_metrics.py:356`; re-derived at `tests/unit/persistence/test_checkpoint_metrics_vocabulary.py:45-53` | a new `InstanceStatus` member |
| Prompt-artifact baseline rows | 161 → 181 → 217 across history (CHANGELOG.md:1344, CHANGELOG.md:647); **current count NOT MEASURED** | `agents/.prompt-artifacts.sha256` (manifest rows) | a prompt-artifact edit |
| Seal rows | 35 sealed files (per the gate's own docstring, `tests/test_chart_image_delivery_e2e.py:1620-1634`: *"The actual sealed set: Phase A (8 files …), Phase B (7 daemon files), Phase C (20 agent canonical-homes …). Total 35."*) — dict `SEALED_SHA_BASELINES` at `:1425` | `tests/test_chart_image_delivery_e2e.py:1425-1616`; gate at `:1640-1665` | a sealed-file edit |
| Migration ordinal | `daemon/migrations/versions/` holds ordered checksummed `.sql` files (**count NOT MEASURED**) | the migrations directory | a new column/table |
| Observer-channel event kinds | **4** | `daemon/services/observer_channel/writer.py:148-153` `KNOWN_KINDS` | a new structured event kind |
| Husk age bound | `86400` | `daemon/tools/instance_read.py:157`; **ALIGNED EXACTLY** with `daemon/repositories/task/repository.py:104-118` (the task repo's proven-dead bound) | a change to the husk/dead threshold |

**Drift risk against v0.32.69 / v0.32.70 being staged-uncertified (INFERRED — reason: those two tags can land before our slot, so every count measured at HEAD 8990fffde can move):** the counts most likely to move are **the privileged-category count (24), the pin-file census (20), the tool-category count (67) and `VOCABULARY_VERSION` (12)** — all four are bumped by *other* lanes' new-category/new-tool work (the interactive-qa-live-views lane bumped them 2026-12-12). **Re-measure at stage time**, not at authoring time:
- the three canonical greps at `daemon/tools/_tool_registry.py:486-492` — recompute the pin-file census and the count from the OUTPUT, never from prose;
- `python -c "import json;print(json.load(open('.agents/shared/metrics/tool-categories.json'))['count'])"` + the artifact generator/drift check;
- `grep -n "VOCABULARY_VERSION" daemon/checkpoint_metrics.py` and `grep -c "" agents/.prompt-artifacts.sha256` for the baseline row count;
- `python -c "from daemon.checkpoint_metrics import VOCABULARY_VERSION; print(VOCABULARY_VERSION)"`;
- `grep -n "SEALED_SHA_BASELINES" tests/test_chart_image_delivery_e2e.py` + re-hash each sealed file (the `:1640` gate logic) — because the `agents/leader/rule.md` row is **ALREADY stale at HEAD** (see Defects #1).
**INFERRED**: nothing we ship may *block* the sibling ceremony — therefore the feature must not carry a hard-coded count in prose or in a test that asserts an ordinal which a sibling lane will move; prefer the grep-derived form the house already mandates.

### Q6.1 The registration anatomy (re-derived by grep, not copied from the POK row)

**The POK row (VERIFIED via `pok_query`, slug `prompt-assent-02-category-registration-seam`, source_tier agent, created_by coder):**
> "A new privileged tool category = 4 registry entries + ari meta.json tail + metrics VOCABULARY bump + regenerated tool-categories.json + 15 grep-derived pin files 20->21, all in ONE commit. Re-derive the registry census prose by grep."

**Re-derived by grep at HEAD 8990fffde — the "15 pin files" figure is STALE (VERIFIED):**
- `PRIVILEGED_TOOL_CATEGORIES` today has **24** members, not 21. VERIFIED: the set literal opens at `daemon/tools/_tool_registry.py:494` and closes at `:969` (`})`); members in file order: `system_upgrade, system-log, ens-db, ens-env, view-views, secrets, settings, board, self-alarm, view-write, board-link, view-qa, wedge-capture, instance_read, instance_ops, mcp_rpc, notify-user, metrics-read, nest-report-read, memoir, prompt-reload, prompt-assent, guidelines, room`. Every count pin asserts `== 24` (VERIFIED: 15 literal `== 24` assertions across 14 files — `out/q6_grep3.txt`).
- **Distinct pin files = 20** (19 test files + 1 mutation pack), NOT 15:
  1. `tests/integration/test_service_tool_flag_off_byte_identical.py:849` (inline frozenset)
  2. `tests/integration/test_maintenancer_spawn_resolves_tools.py:415` (inline frozenset)
  3. `tests/unit/tools/test_secrets_registration.py:229` (inline frozenset)
  4. `tests/unit/tools/test_upgrade_registration.py:152` (inline frozenset)
  5. `tests/unit/tools/test_attestation_registration.py:195` (inline frozenset)
  6. `tests/unit/test_board_registration.py:229` (+ count `:244`)
  7. `tests/unit/test_wedge_capture_registration.py:199` (+ `:202`)
  8. `tests/unit/test_self_alarm_registration.py:237` (+ `:240`)
  9. `tests/unit/test_notify_user_registration.py:202` (+ `:205`)
  10. `tests/unit/test_metrics_read_registration.py:241` (+ `:244`)
  11. `tests/unit/test_instance_ops_registration.py:228` (+ `:231`)
  12. `tests/unit/tools/test_room_registration.py:264` (+ `:271`)
  13. `tests/unit/tools/test_guidelines_registration.py:289` (+ `:292`)
  14. `tests/unit/test_memoir_registration.py:153` (+ anti-staleness asserts `:402-466`)
  15. `tests/unit/test_anomaly_report_tool_registration.py:384`
  16. `tests/unit/tools/test_prompt_reload_pins.py:71`
  17. `tests/unit/tools/test_live_view_qa_registration.py:94`
  18. `tests/unit/tools/test_nest_report_read_registration.py:175`
  19. `tests/unit/tools/test_prompt_assent_registration.py:218` (+ `:276`)
  20. `test/packs/metrics_read_mutation_matrix_test.py:101-103` (the derived find/replace pair — MT-01; MT-G01 is the same shape aimed at the guidelines pin)

  ⇒ **INFERRED**: the row's "15 … 20->21" is from the 2026-11-10/11 prompt-assent ceremony and is now **24 members / 20 pin files**; a new lane MUST re-derive (as the registry prose itself commands at `daemon/tools/_tool_registry.py:486-492`) rather than copy the row.

**The "4 registry entries" — re-derived (INFERRED, from the `view-qa` precedent, which is the newest such lane and documents the seam in its own test):**
`tests/unit/tools/test_live_view_qa_registration.py:1-21` (docstring) names the proven seam:
> "(a) `@register_tool_category("view-qa")` decorates exactly 4 `@tool` functions in `daemon/tools/live_view_qa.py` (AST); (b) the `CATEGORY_MODULES` entry resolves to `daemon.tools.live_view_qa`; (c) the 4 factory-built names are in `DYNAMIC_TOOL_NAMES` AND `KNOWN_TOOL_NAMES`; (d) the category is in the privileged set; (e) ari's `meta.json` carries it and NO other agent's does; (f) the construction `extend` is greppable in `daemon/tools/instance.py` (`create_live_view_qa_tools(` + `tools.extend(`); plus the SAME-PR count pin (23 -> 24)."

The four in-repo registry edit sites (INFERRED mapping of the POK row's "4 registry entries" onto the proven seam):
1. `daemon/tools/_tool_registry.py:494` `PRIVILEGED_TOOL_CATEGORIES` — the member.
2. `daemon/tools/_tool_registry.py:1350` `CATEGORY_MODULES: dict[str, str | list[str]]` — the module path entry (values MUST be `daemon.tools.*` paths; the AST scanner resolves them, and a `daemon.services.*` value is never discovered → *"the exact-equality drift pin fails at boot"*, `_tool_registry.py:1389-1394`).
3. `daemon/tools/_tool_registry.py:26` `DYNAMIC_TOOL_NAMES: frozenset[str]` and `:1783` `KNOWN_TOOL_NAMES: frozenset[str]` — the factory-built tool names.
4. `daemon/tools/instance.py` — the construction extend inside `create_instance_tools` (the third step of the seam; `daemon/tools/instance.py:3011-3013`: *"Decorator-only registration is SILENTLY INVISIBLE — the extend of this factory's return list inside `create_instance_tools` is the third step of the three-step registration seam (decorator + registry entry + construction)."*).

**The ari meta.json tail shape (VERIFIED)**: `agents/ari/meta.json` is 58 lines; `"tools": {` at `:10`, `"allow": [` at `:11` … closing `],` at `:55`, `"deny": ["edit_file", "write_file", "watch_job", "watch_jobs"]` at `:56`, `"default_queue": "system_parallel_queue"` at `:58`. The allow array's tail (`:50-54`): `"instance_read", "instance_ops", "room", "view-qa", "dynamic-skill"`. The array-ORDER discipline is separately pinned — `daemon/tools/_tool_registry.py:481-485`: *"ONE allow-array TRAILING-ENTRY pin (the ari `tools.allow` ARRAY-ORDER discipline, `tests/unit/test_board_registration.py`) keeps the per-agent grant arrays ordered; it pins ARRAY ORDER, not the set."*

**"ari-EXACTLY" — the auth layer (VERIFIED).** The category allow is resolved in `daemon/tools/instance.py:8067 _apply_tool_filter(tools, agent_id, mcp_tool_names=None, version_tag=None)`:
- `agent_meta.tools.allow` + `innate_skills` → `expand_allow_for_innate_skills(...)` → `resolve_tool_filter(allow=…, deny=…, all_tool_names=…)` (`daemon/tools/instance.py:8130-8136`).
- The **R-SR16 opt-in rule**: when the agent has no tools config, or `resolve_tool_filter` returns None, the privileged categories are STRIPPED — `daemon/tools/instance.py:8101-8103` and `:8138-8140` call `_strip_privileged_category_tools(tools)` (defined `daemon/tools/instance.py:8029`). Comment at `:8097-8100`: *"No tools config → all tools allowed (backward compatible) — except privileged categories (R-SR16): opt-in-only, never default-granted."*
- The category alone is NOT sufficient — `daemon/tools/instance.py:3004-3008` (prompt-assent factory docstring): *"The privileged category is NOT sufficient on its own — a literal tool name in an allow list bypasses the category gate — so the tool body ALSO carries its own `agent_id == \"ari\"` gate. Both gates are required."* Same shape at `daemon/tools/instance.py:3041-3045` (guidelines: `GUIDELINES_AUTHORIZED_AGENTS`).
- `_auth.py` is NOT the category gate: `daemon/tools/_auth.py:1-18` is the **spawn-backing** map (`TOOL_REQUIRED_AGENTS: dict[str, list[str]]` at `:38`, *"the SINGLE DECLARATION POINT for which categories require which backing agents"*; `SECRET_TYPED_ARGS` at `:87`). Only tier-B agent-backed categories add a row there.
- The ari-only grant is *proved* by test: `tests/unit/tools/test_live_view_qa_registration.py:96 test_view_qa_granted_only_to_ari` — ari's meta carries it and NO other agent's does.

### Q6.2 Case (a) — new tool in an EXISTING category (minimal diff)

INFERRED from the verified seam (reason: the category already exists in `PRIVILEGED_TOOL_CATEGORIES`, `CATEGORY_MODULES`, the allow array, and the pin census):
1. `daemon/tools/<module>.py` — add `@register_tool_category("<existing>")` + `@tool(...)` on the new function (or add to the factory-built set).
2. `daemon/tools/_tool_registry.py:26` / `:1783` — add the name to `DYNAMIC_TOOL_NAMES` / `KNOWN_TOOL_NAMES` **iff** it is factory-built (a decorator-only tool is discovered by the AST scan, so it needs no registry entry — the seam comment at `daemon/tools/instance.py:3011` says decorator-only registration is *invisible* only when the tool is FACTORY-built; a plain `@tool` in a `CATEGORY_MODULES` module is discovered statically).
3. `daemon/tools/instance.py` — extend the construction only for factory-built tools.
4. The count pin does NOT move (no new category) — VERIFIED precedent: `daemon/checkpoint_metrics.py:281-284` — *"`room_close` joined LATER, in P6, with NO vocabulary bump — a new VERB in an existing category adds no CATEGORY, so the category now carries FIVE verbs"*.
5. The tool-category artifact does NOT change (the category list is unchanged) — INFERRED from the derivation being the *distinct category list* (`test_tool_category_artifact.py:33-38`).
6. Any docstring/pin census that counts tools in the category (e.g. `test_view_qa_decorates_exactly_four_tools`) must be re-pinned.

**For this feature specifically:** a "show me what superseded this instance / is this instance superseded?" read tool fits case (a) inside the EXISTING privileged `instance_read` category (5 tools today, already granted to ari at `agents/ari/meta.json:50`) — case (a) cost, no new category, no privileged-count move, no tool-categories.json regeneration, no VOCABULARY bump.

### Q6.3 Case (b) — NEW privileged ari-only category (full diff)

INFERRED (reason: the `view-qa` lane, 2026-12-12, is the newest and is documented end-to-end by `tests/unit/tools/test_live_view_qa_registration.py` + the registry prose). **ONE commit** per the POK row.

1. **Tool module** `daemon/tools/<new>.py` — `@register_tool_category("<new>")` on each `@tool`; a factory-built set if the tools need per-instance state (manager, current_instance_id, agent_id) — the factory must ALWAYS construct and refuse cleanly.
2. **`daemon/tools/_tool_registry.py`**: (a) the member in `PRIVILEGED_TOOL_CATEGORIES` (`:494-969`); (b) the `CATEGORY_MODULES` entry (`:1350`); (c) the names in `DYNAMIC_TOOL_NAMES` (`:26`) and `KNOWN_TOOL_NAMES` (`:1783`); (d) the count pin in that file's prose (`:479-485`) re-derived by the three greps.
3. **`daemon/tools/instance.py`** — the factory + the `tools.extend(...)` inside `create_instance_tools` (third step of the seam).
4. **`agents/ari/meta.json:11-55`** — the allow-array entry (tail position per the array-order pin) — and NOTHING else in any other agent's meta.json (ari-EXACTLY).
5. **The tool body's own agent gate** (`agent_id == "ari"`), because *"a literal tool name in an allow list bypasses the category gate"* (`daemon/tools/instance.py:3004-3008`).
6. **Metrics**: `daemon/checkpoint_metrics.py:301` `VOCABULARY_VERSION` bump (12 → 13) + regenerate `.agents/shared/metrics/tool-categories.json` (Q4.3 command) — *"the artifact and this constant move in the SAME change"*.
7. **The pin census**: all 20 pin files re-pinned (exact-set 13 comparison sites + count sites) + the mutation pack's new mutation target (`test/packs/metrics_read_mutation_matrix_test.py`) — *"a category with no mutation target is not covered by the matrix"*.
8. **A new registration test** in the house shape (copy `tests/unit/tools/test_live_view_qa_registration.py`).
9. **PACKS.md** registration of the new test (append-only — Q7.5).

### Q6.4 The seal / pin rules for prompt artifacts

**Runtime writes are refused (VERIFIED).** `daemon/tools/prompt_artifacts.py:1-6`: *"Single-source immutability guard for versioned prompt artifacts … The set of artifacts that is runtime-immutable is a hardcoded frozenset (not a DB config table)."* The guard fires at exactly TWO sites (docstring `:11-16`): `daemon.tools.filesystem.write_file` (post-`_resolve_within_workdir`) and `daemon.tools.filesystem.edit_file` (pre-write). Failure posture: fail-closed `GUARD_ERROR` (`:47-49`); refusal shape is the literal prefix `ERROR: REFUSED —` (`:51-53`). The DB-versioned artifacts include `tools_note.md` (`daemon/repositories/prompt_version/repository.py:4501`).

**The DB versioning + HUMAN-SESSION-ONLY approval lane (VERIFIED).**
- `daemon/services/prompt_version_service.py:155` — creating a draft returns `(version=1, state='pending_approval')`.
- `daemon/services/prompt_version_service.py:191-210 class HumanLaneRequiredError(ValueError)`: *"only `auth_method == \"session\"` may approve or reject — even a bearer token holding `prompts:approve` is refused because the bearer lane is the machine lane and a machine cannot satisfy the human-only approval rule."*
- `daemon/services/prompt_version_service.py:695-726 approve(version_id, actor)` → `self._require_human_lane(version_id, actor)` then `self._repo.approve(...)`; the mirror is `reject` at `:734-760`. Docstring `:697-704`: *"**Human-only lane guard (D2 / F4 / A7).** `actor.auth_method` MUST be `\"session\"`; bearers, internal callers, and anything else raise `HumanLaneRequiredError`. Lane discriminator beats scope."* The HTTP layer maps it to `403 HUMAN_LANE_REQUIRED` (`prompt_version_service.py:210-212`).
- The chat-side alternative lane (the prompt-assent relay): `approve_assent` / `reject_assent` at `daemon/services/prompt_version_service.py:788+` — attestation validation → self-approval check (D-8) → token verification → consume hook → repo entrypoint. **NOT FOUND** a "stale seal row" list in `agents/leader/rule.md`: `grep -n "seal" agents/leader/rule.md` returned **nothing** (VERIFIED, zero hits).

**What a "seal row" IS (VERIFIED) — and the leader/rule.md row is STALE today.**
- The seal registry is `SEALED_SHA_BASELINES: dict[str, str]` in **`tests/test_chart_image_delivery_e2e.py:1425`** (dict closes at `:1616`), a map of *sealed file path → content-sha256*. Each row carries a re-pin note (attribution + authority). The gate: `tests/test_chart_image_delivery_e2e.py:1640-1665 test_phase_d_does_not_modify_sealed_artifacts` — it re-hashes each sealed file and `pytest.fail`s on any mismatch (*"Phase D modified sealed Phase A/B/C artifacts"*).
- **VERIFIED STALENESS**: `sha256sum agents/leader/rule.md` = `78eb31a64ad9df368a4504d02ca859046df8bac9d3306cdd8270881ef3dde35a`, but the seal row says `6a225b9f0becdb9b135efcc5b5e42661f48676aba1b65189e2314343ce5ea09d` (`tests/test_chart_image_delivery_e2e.py:1564`). The prompt-artifacts **manifest** row matches the CURRENT bytes (`agents/.prompt-artifacts.sha256` → `78eb31a6…`), so the manifest and the seal disagree **at HEAD** — the manifest was regenerated without the seal re-pin. ⇒ the `test_phase_d_does_not_modify_sealed_artifacts` gate is expected to be RED on `agents/leader/rule.md` today (the file has no `pytestmark`, so it is collected in the default lane — VERIFIED: `grep -n pytestmark tests/test_chart_image_delivery_e2e.py` → no hits; `pyproject.toml:105` addopts `-m 'not integration and not postgres and not slow and not conformance'` does not deselect it).
  By contrast the two ari rows are FRESH (VERIFIED): `agents/ari/rule.md` seal `4831aeae…` == bytes `4831aeae…`; `agents/ari/workflow.md` seal `d36bb90a…` == bytes `d36bb90a…`.
- **The together-or-HARD-RED rule (VERIFIED)** — `.agents/shared/planning/ephemeral-split/phase3-prompt-notes-handoff.md:152`: *"**Together-or-HARD-RED:** The manifest row (`agents/.prompt-artifacts.sha256`) and the seal row (`SEALED_SHA_BASELINES`) move TOGETHER in the SAME act — regenerating one without the other (or editing the file without both) leaves the 0-stale gate a **HARD RED** (house rule, design §7.7; t43: 'the manifest row and the seal row move TOGETHER, or the 0-stale gate is a HARD RED')."**
- The manifest itself: `agents/.prompt-artifacts.sha256` (a sha256-per-file list over the versioned artifact set; VERIFIED first rows `agents/_baby_template/{growth,rule,soul,tools_note,workflow}.md`). Its provenance: `daemon/tools/prompt_artifacts.py:57-60` — *"a committed baseline `agents/.prompt-artifacts.sha256` over the versioned set, re-hashed at stage time and at boot"*. Row-count history: 161 rows (2026-10-25), 181 rows (CHANGELOG.md:1344), 217 rows (CHANGELOG.md:647) — **NOT FOUND** the current row count (not counted).
- The "4 base-stale seal entries" risk class is documented at `.agents/shared/planning/canary-injection-defense/technical-analysis.md:633` and `:903` (*"any sealed-file touch drags in an unrelated seal lane"*).

**What must happen for (i) a tool-docstring-only change vs (ii) an Ari prompt change (INFERRED, from the verified facts):**

(i) **Tool-docstring-only** — a docstring is CODE (`daemon/tools/*.py`), not a prompt artifact. It is NOT in `VERSIONED_PROMPT_ARTIFACTS` and NOT in `agents/.prompt-artifacts.sha256` and NOT in `SEALED_SHA_BASELINES` ⇒ **no DB version, no approval ceremony, no seal refresh, no manifest row**. What it DOES require: the docstring is part of the tool's schema/doc surface consumed by `scan_tools_for_full_docs` and `_full_doc_` (`daemon/tools/_schema_registry.py`, `daemon/tools/_tail_truncate.py` — the token-cost lever), so a docstring edit changes the served tool description; the category-count/pin census tests still apply if the tool set changed. If the docstring describes a NEW TOOL, case (a) applies.

(ii) **An Ari prompt change** — `agents/ari/{rule,workflow,tools_note,soul}.md` are **DB-versioned**: the repo file is the template/manifest, the DB row is the live artifact. The lane must: (1) make the change through the prompt-version state machine (draft → `pending_approval` → human approves) — `daemon/services/prompt_version_service.py:678 submit_for_approval`, `:695 approve` (human-session-only); (2) if the file is on the SEAL list (ari/rule.md and ari/workflow.md ARE — `tests/test_chart_image_delivery_e2e.py` seal rows; leader/rule.md IS but its row is STALE), **re-pin that seal row AND regenerate the manifest row in the SAME commit** (together-or-HARD-RED, `ephemeral-split/phase3-prompt-notes-handoff.md:152`); (3) re-run the prompt-artifact baseline check (`--check`) — CHANGELOG.md:1344 records *"the two ari seal rows in `SEALED_SHA_BASELINES` are re-pinned and the prompt-artifact baseline regenerated (181 rows, `--check` OK)"*; (4) any whole-file occurrence gate for the touched prompt (e.g. `tests/unit/test_ari_pm_terminology_pins.py`, CHANGELOG.md:1344) must be re-pinned too. ⇒ **YES: a prompt change needs a human approval ceremony, a new DB version, a seal refresh (if sealed) and a manifest-row update.**

---

**Refinement #2 and the 23:10Z ruling update: see Addendum A (§A.2) and Addendum B (§B.3) at the end of this file — where they conflict with the above, the addenda win.**
**Design caution 00:15Z (the supersession record as the second-actor surface) and the typed-token convention to reuse: see Addendum C §C.4–C.7.**

## Q7 — TEST CONVENTIONS

> Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`).

### Q7.1 pytest layout (VERIFIED)

Directories present: `tests/unit`, `tests/integration`, `tests/postgres`, `tests/vfy_pg`, `tests/e2e`, `tests/conformance`, `tests/manager`, `tests/job_queue`, `tests/api`, `tests/tools`, `tests/helpers`, `tests/fixtures`, `tests/fakes`, `tests/benchmarks`, `tests/measurements`, `tests/message_queue_redesign`, `tests/migration`, `tests/browser`, `tests/lint`, `tests/manual`, `tests/vfy` (plus ~150 loose `tests/test_*.py` at the tests root).
Default marker policy: `pyproject.toml:105` `addopts = "-m 'not integration and not postgres and not slow and not conformance'"` ⇒ the default run excludes integration + postgres + slow + conformance.

Naming: `tests/unit/test_<area>_<subject>.py` (e.g. `tests/unit/test_instance_ops_registration.py`, `tests/unit/test_instance_read_shakedown_defects.py`, `tests/unit/test_attestation_marker_supersede_lca.py`) and root-level `tests/test_<subject>.py` (e.g. `tests/test_instance_cascade.py`, `tests/test_pause_terminate_matrix.py`, `tests/test_finalize_instance.py`). **VERIFIED** instance-lifecycle/messaging candidates: `tests/test_instance_cascade.py`, `tests/test_pause_terminate_matrix.py`, `tests/test_finalize_instance.py`, `tests/test_instance_hard_delete.py`, `tests/test_instance_metadata_atomic.py`, `tests/unit/test_instance_ops_*.py` (6 files), `tests/unit/services/test_child_reports.py`.

**`tests/conftest.py` fixtures an instance-lifecycle test would use (VERIFIED line numbers):**
`tests/conftest.py` (917 lines) — `create_mock_module` `:16`; `pytest_pycollect_makemodule` `:305`; `pytest_collection_modifyitems` `:330`; `sample_config_yaml` `:344`; `sample_config_with_env_vars` `:373`; `sample_instance_info_data` `:391`; `sample_message_response_data` `:406`; `sample_error_response_data` `:427`; `sample_health_response_data` `:437`; `sample_instance_create_data` `:447`; `sample_instance_create_with_instance_id` `:455`; `create_mock_config` `:466`; `mock_config` `:577`; `sample_message_create_data` `:589`; autouse `_ensure_app_state_manager` `:600`; autouse `clean_env` `:689`; autouse `reset_reasoning_echo_disabled_models` `:726`; autouse `_ensure_system_default_project_id` `:745`; `mock_on_message` `:779`; `mock_execution_callback` `:785`; `mock_source_repo` `:792`; `make_config` `:799`.
⚠️ **OWNERSHIP NOTE**: `tests/conftest.py` is HELD UNCOMMITTED by lane `aa313730` (per the lane brief) — the copy read here is the WORKTREE's version, which may differ from what that lane is about to commit.

### Q7.2 SQLite vs the PG lane

- **VERIFIED** `tests/postgres/conftest.py:3-5`: *"This conftest lives in `tests/postgres/` so its autouse TRUNCATE fixture … Tests under this directory are opt-in via `pytest -m postgres`"*.
- Invocation (`:41-46`, quoted): `pytest tests/postgres/ --override-ini="addopts=" -m postgres` (serial, recommended for postgres) / `pytest -n auto -m 'not postgres'` for the rest.
- Connection env (`:71-74`): `PG_TEST_HOST` (default localhost), `PG_TEST_PORT` (5432), `PG_TEST_DB` (`ensemble_test`), `PG_TEST_USER` (`ensemble`); `PG_TEST_PASSWORD` unset ⇒ lazy prompt (`:78`).
- The default lane is SQLite: the marker `-m 'not postgres'` in `pyproject.toml:105` deselects it; PACKS rows state *"In-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT"* (e.g. `.agents/tester/PACKS.md` bgqpg block).
- `tests/vfy_pg/` exists as a **verification** PG lane (VERIFIED: contains `test_stored_watches_pg_lane.py`).
- Documented in `.agents/tester/PACKS.md` (per-row "Run mode + marker selection" cells) and in `tests/postgres/conftest.py` itself. **NOT FOUND** a single top-level "how to run the PG lane" doc beyond those two.

### Q7.3 The mock-LLM / mock-queue fakes (VERIFIED)

- **Mock LLM server**: `tests/mock_llm_server.py` — *"Mock LLM Server - OpenAI-compatible API for testing. Listens on configurable port (default 4123), returns mock responses. Supports /v1/chat/completions endpoint."* (FastAPI app, `:1-30`).
- **In-process LLM fake**: `tests/integration/test_multi_turn_resume.py:57 class MockLLMWithTools:` — the house's in-process fake for a resume/messaging path. Other files with `FakeLLM|MockLLM|mock_llm|ScriptedLLM|stub_model`: `tests/integration/test_wc_wake_pure_hang.py`, `tests/integration/test_mock_provider_reasoning_content.py`, `tests/unit/test_watchover_decision.py`, `tests/unit/test_llm_failover_v2.py`, `tests/unit/test_watchover_phase5.py`, `tests/unit/test_dump_lane_staleness_probe.py`.
- **Mock queue**: `tests/mock_ensure_system_queues.py` (root-level helper), and `tests/mock_pause_resume.py` (root-level pause/resume harness).
- **"No turn was started" assertion**: **NOT FOUND** a canonical fixture name for this. The closest VERIFIED pattern is a *state* assertion on the queue/engine rather than a named fake (e.g. `tests/unit/test_has_instance_busy.py`, `tests/test_pause_terminate_matrix.py`). ⇒ **Open question for the designer** (below).

### Q7.4 Simulating a daemon restart / boot recovery (VERIFIED)

- **Boot-epoch semantics at the unit level**: `tests/unit/test_boot_discard_epoch_refusal.py` drives the repository directly with an explicit epoch: `repo.clear_all(preserve_in_flight=True, boot_epoch=EPOCH)` (`:123`, `:137`, `:147`, `:170`, `:181`), `repo.capture_doomed_ids_and_audit(preserve_in_flight=True, boot_epoch=EPOCH)` (`:201`), and asserts the refusal log lines: `"discard_refused:live_heartbeat_at_or_after_boot_epoch"` (`:130`, `:204`), `"discard_refused:boot_epoch_unavailable"` (`:163`), and `boot_epoch=None ⇒ refuses` (`:153-158`).
- **Restart / boot-recovery service**: `daemon/services/boot_epoch.py`, `daemon/services/message_queue_boot_recovery.py`, `daemon/services/readiness.py`, `daemon/services/upgrade_journal_sweep.py`.
- **Shell-level boot simulation**: `tests/test_boot_sweep_commit_and_continue.sh` (tests root) and the frozen-binary boot smokes in `test/packs/` (e.g. `test/packs/soak_gate_mcp_warmup_acceptance.sh`).
- **Test hooks convention** — `daemon/services/log_sumup.py:36-40` documents the house convention: *"Test hooks (mirroring the `reset_for_tests` convention of `daemon/checkpoint_metrics.py` / `daemon/services/metrics_gate.py`): `flush` / `flush_all_for_tests` force a flush … `reset_for_tests` stops the timer and clears the registry."* `daemon/checkpoint_metrics.py:1635 def reset_for_tests()` is the canonical reset seam.

### Q7.5 The registered-test-pack regime (VERIFIED)

- **PACKS.md**: `.agents/tester/PACKS.md`. Block shape (quoted from the file, head):
  - `<!-- ram-gate-v03250-truth-packs-20261211-begin -->` → a `## <title> (date; lane; tip)` heading → a blockquote `> **What this block registers.** …` → a second blockquote `> **Run mode.** SERIAL (no -n); the repo's default `addopts` ⇒ the node counts below are the FULL collected set (0 deselected / 0 skipped — non-vacuous).` → the table header `| Pack / leg | Invocation | Scope | Last run | Status |` with `|---|---|---|---|---|` → one row per pack → `<!-- ram-gate-v03250-truth-packs-20261211-end -->`.
  - **Two REAL rows quoted verbatim (head of the file)**:
    1. `| `instance_recency_truth_unit_test` (NEW 2026-12-11; lane `sonic/mod-instance-recency`) | `cd $WT && PYTHON_BIN=${PYTHON_BIN:-$WT/.venv/bin/python} timeout 300 bash test/packs/instance_recency_truth_unit_test.sh` — fences CARRIED IN-SCRIPT: per-variable DB unset, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `PYTHONDONTWRITEBYTECODE=1`, non-volatile `--basetemp` under `${REPO_ROOT}/.pytest-scratch/` | `tests/unit/test_instance_list_recency_truth.py` (29 nodes at the shipped tip …) | 2026-12-11 @ `d48ce5c1b` — `29 passed`, `RESULT: PASS`, rc=0 (independent tester run); @ `0af2d395b` — `16 passed` | 🟢 GREEN — 29/29 nodes PASS at the shipped tip (`RESULT: PASS`, rc=0; independent tester run …) |`
    2. `| `bgqpg_peak_gate_pack` (NEW 2026-12-11; commission `bgqpg-receipt-v03254`; lane `sonic/bgqpg-packs-v03254`) | `cd <worktree> && env -u POSTGRES_DB -u POSTGRES_HOST … ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/services/test_peak_hours.py … --tb=short -q -rfE -p no:cacheprovider --timeout=120` | `tests/unit/services/test_peak_hours.py` (18 nodes) · … — **55 nodes** total. | 2026-12-11 @ `d81e7bf9c` — Python 3.13.15 / pytest 9.0.2 — `55 passed, 46 warnings in 13.80s`, rc=0 | ✅ **PASS** 55/55 in 13.80 s, rc=0 (real worktree, read-only; porcelain EMPTY before/after) |`
  - **Ordering / append-only**: the file's blocks are **NEWEST-FIRST** and each block says *"NEWEST-FIRST — keep-both, supersedes NOTHING"* (verbatim in the 2026-12-07 block) — i.e. the *file* is prepend-newest, while the *lane* appends its own block; rows are never rewritten except by an explicit "re-stamp" note. VERIFIED example of an in-place re-stamp: `backup/pack-coverage-pre-rebase-20261126` commit `20abc45aa` *"docs(shell-continuation-lint): drop 5 stale KNOWN_PRE_EXISTING pins; re-stamp PACKS.md row"*. The revive-wedge plan says plainly: *"register in PACKS.md (append-only)"* (`.agents/shared/planning/revive-wedge-terminalization/plan.md:292`).
- **Which pack directory EXISTS**: **BOTH** — `test/packs/` (561 entries) and `tests/packs/` (86 entries). VERIFIED: `tests/packs/soak_gate_mcp_warmup_acceptance.sh` **exists** (`test/packs/soak_gate_mcp_warmup_acceptance.sh` does **NOT**). The **newest** registrations use `test/packs/<name>.sh` (all 2026-12-11 rows above); `tests/packs/` holds the older set.
- **The contract a pack script must meet** (VERIFIED from the PACKS blockquote "What this block registers" + the row Invocation cells): the fences are CARRIED IN-SCRIPT — per-variable DB/env scrub (*"never the `env -u POSTGRES_*` glob — bash does not glob env names"*), `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **pinned explicitly** (*"never `env -u` on it — that strips the ambient guard and the boot sweep then kills LIVE processes"*), `PYTHONDONTWRITEBYTECODE=1`, a NON-VOLATILE scratch root (either `${REPO_ROOT}/.pytest-scratch/` with `--basetemp`, or `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` OUTSIDE the repo — *"Do NOT add `--basetemp`"* when the outside-root form is used), `PYTHONPATH="$PWD"`, `PYTHON_BIN` overridable (falls back to the worktree-local `.venv/bin/python`, then `python3`), SERIAL run mode (no `-n`), and a printed `RESULT: PASS` + rc=0. The registration quote: *"a pack that is not registered is not gate-verifiable"* and *"a dir-glob is NOT a registration"*.
- **Mutation legs**: the pack rows carry a **"Mutation → test table"** (see the pm-plane row: *"PCP-M1 REMOVE `plane_create_project` ⇒ THIS file RED (2) + census RED (3) …"*). Mutation method (VERIFIED, same row): *"Mutation legs run on a THROWAWAY CLONE (`git clone --shared <worktree> "$(mktemp -d)"/repo`), line-level edits only, restored with `git checkout --` and proven by `git status --porcelain` EMPTY + `git hash-object` == `git rev-parse HEAD:agents/project-manager/meta.json`."*

### Q7.6 The A/B regression / mutation-evidence convention

#### Q7.6.0 DISK FENCE (verbatim, binding — the tester's A/B legs will need throwaway trees) — addendum (a)

> "The volume is near its 90% line. Before ANY `git worktree add` (including throwaway A/B trees) and again before staging, read `df --output=avail -B1 /home/nea`. If free < 12,884,901,888 B (12 GiB): STOP and report the bytes. Cut the minimum number of trees; close your own trees with plain `git worktree remove` — never --force, no rm -rf, no git clean. For yourself: create NO worktree at all in this investigation."

**MEASURED (read-only, VERIFIED):** `df --output=avail -B1 /home/nea` at **2026-12-12T22:48:54Z** (timestamp from `date -u` in the same invocation) returned

```
      Avail
26247884800
```

⇒ **26,247,884,800 bytes free ≈ 24.4 GiB — ABOVE the 12 GiB line (12,884,901,888 B) by 13,362,982,912 B.** This lane created **NO worktree** (as instructed); all git work in this lane was read-only in the shared worktree.

**Assembler re-measure (read-only, VERIFIED):** at assembly time (2026-12-12 ~23:1x UTC) the same command returned

```
      Avail
40084328448
```

⇒ **40,084,328,448 bytes free ≈ 37.3 GiB — still ABOVE the 12 GiB line by 27,199,426,560 B** (`df -h` reports `/` at 84 % used). The assembler likewise created **NO worktree**.

**DISK ATTRIBUTION (binding, from the front door — recorded VERBATIM):**

> "The disk recovery at 23:07Z was caused by that sanctioned retire run (14 superseded release-stage trees, df delta 14,801,694,720 B), NOT by owner closes — do not cite owner closes."

⇒ the recovery between the 22:48Z reading and the 23:07Z/23:27Z readings is **attributed to the sanctioned retire run** (14 superseded release-stage trees removed; df delta 14,801,694,720 B) — **NOT** to owner closes. The point readings stand as point readings: **26,381,893,632 B free at 22:06Z** (the front door's figure) and **40,083,140,608 B free at 2026-12-12T23:27:24Z** (84 % used; Lane C's measurement). ⇒ **the recovery is a consequence of a sanctioned reclaim** — i.e. an in-flight reclaim can hold trees the disk fence then depends on (the cautionary link to the 00:15Z design caution; **Addendum C** will carry it — not elaborated here).

**Step 0 of the A/B procedure (binding on the tester):** before ANY `git worktree add` (base tree or head tree), run `df --output=avail -B1 /home/nea` and compare to 12,884,901,888 B; below the line ⇒ STOP and report the bytes, cut the minimum number of trees, and close every tree you created with plain `git worktree remove` (never `--force`, no `rm -rf`, no `git clean`). Re-read it again before staging.

**Options for obtaining a base-commit tree, with their tree cost (INFERRED — reason: the fence forbids `git worktree add` below the line and forbids `--force`/`rm -rf`/`git clean`; the costs are estimates from the measured workspace scale, not measured):**

| Option | Tree cost | Notes |
|---|---|---|
| `git worktree add --detach <scratch>/base <base-sha>` (the canonical A/B shape) | **one extra worktree dir** — a full checkout of the tree (≈ the size of the working tree minus `.git`, plus a `.git` file + worktree metadata); plus, per the revive-wedge plan, a per-tree `uv sync` (a venv per tree — typically the largest single consumer) | The house's own L1 recipe says *"two detached temp worktrees, per-tree `uv sync`"* (`.agents/shared/planning/revive-wedge-terminalization/plan.md:406`). Cleanup: plain `git worktree remove <path>` + removing the temp venv. |
| `git clone --shared <worktree> <scratch>/repo` (the mutation-leg shape) | **one clone dir** — `--shared` keeps the object store by reference (cheap), the checkout still costs a working tree; no `.git` worktree metadata, no `uv sync` needed if you reuse the same interpreter | VERIFIED precedent in the PACKS.md pm-plane row: *"Mutation legs run on a THROWAWAY CLONE (`git clone --shared <worktree> "$(mktemp -d)"/repo`), line-level edits only, restored with `git checkout --`"* — and it uses the CANONICAL venv interpreter, so no second venv. |
| `git archive <base-sha> \| tar -x -C <scratch>/base` (no worktree metadata at all) | **one plain directory** (no `.git` file, no worktree registration ⇒ nothing to `git worktree remove`) | Cheapest in worktree bookkeeping; but it has NO git metadata ⇒ the mutation legs' `git checkout --` restore and `git status --porcelain` proof must be replaced by a byte-level proof (sha256 of the edited file before/after). |
| Reuse ONE worktree and move it with `git checkout`/`switch` between base and head | **no extra tree** | FORBIDDEN in this house: the shared worktree discipline (POK `git-01-shared-worktree-no-mutations`: *"Shared worktree: NEVER run mutating git (checkout/restore/reset/clean/stash/rm) — uncommitted sibling lanes die."*) and `/tmp/tmp.YdAEIwlEMC` is HELD. Use only in a DEDICATED throwaway tree. |

**Where documented (VERIFIED)**:
- `.agents/shared/planning/revive-wedge-terminalization/plan.md` — the canonical worked example. Its gate table (`:406-409`): **L1 = "genuine-red-at-base (the core gate)"** — *"two detached temp worktrees, per-tree `uv sync`, BASE-FIRST identical command, digest `cmp` + `comm -13`/`comm -23`, `--collect-only` attribution, 3× sequential re-runs, teardown"* → *"RED → GREEN, net-new empty"*; **L2a/L2b** = mutation legs — *"apply mutation → scrubbed pytest → RED → restore (sha256 byte-identical)"*.
- The RED/GREEN vocabulary per pin: `plan.md:166-167` — *"RED at base (no terminalization at base) and RED under mutation `L2c`"*; *"GREEN at base … GREEN at merge"*.
- The worked, executed instance: `.agents/tester/RESULTS/2026-12-07-pm-plane-create-project-independent-verification.md` (the only file matched by the `ab-regression-verification|red-at-base` grep among RESULTS) and `.agents/tester/RESULTS/2026-11-21-live-defects-p1-tester-gate.md:25,34,70` (the "12 grep-derived referencing files" A/B leg set).
- The blueprint reference `ab-regression-verification` was NOT FOUND as a literal string in `.agents/` (VERIFIED grep over `.agents/` for `ab-regression-verification|red-at-base` returned 6 files, all RESULTS/plan docs, none a blueprint file) ⇒ the convention lives in the plan+RESULTS layer, not as a machine-readable blueprint.

**The minimal PROCEDURE to prove "remove the fence ⇒ the pins redden" (describe only; NOT executed — read-only lane; NO worktree was created):**
0. **DISK FENCE (step 0, binding).** `df --output=avail -B1 /home/nea` → if free < 12,884,901,888 B (12 GiB): STOP, report the bytes, cut the minimum number of trees, and close every tree you created with plain `git worktree remove` (never `--force`, no `rm -rf`, no `git clean`). Re-read before staging. (Lane C measured at 2026-12-12T22:48:54Z: **26,247,884,800 B free — ABOVE the line**; the assembler re-measured **40,084,328,448 B**.)
1. Materialise TWO throwaway trees: BASE (the merge-base / pre-change commit) and HEAD (the lane tip) — e.g. `git worktree add --detach <scratch>/base <base-sha>` and `... <scratch>/head <head-sha>` in a scratch dir OUTSIDE the repo (never inside the shared worktree; never in `/tmp/tmp.YdAEIwlEMC`); or the cheaper `git clone --shared` / `git archive` shapes listed in Q7.6.0.
2. In each tree, `uv sync` (per-tree venv) and run the **IDENTICAL** command (same interpreter class, same flags, same env fence: per-variable `POSTGRES_*`/`DATABASE_URL*` scrub, `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `PYTHONDONTWRITEBYTECODE=1`, outside-repo scratch root) — BASE FIRST.
3. Collect with `--collect-only` for attribution; run the pin file(s) + the pack script(s) 3× sequentially (flake discrimination).
4. Diff the result digests: `cmp` / `comm -13` / `comm -23` ⇒ **net-new reds at head must be EMPTY** and the base reds must be the known pre-existing set (the house "transitive reds identical base" rule, visible in the history note *"transitive reds identical base 44 = A 44 = B 44 = C 44"*).
5. Mutation leg (the "remove the fence ⇒ reddens" proof): on a THROWAWAY CLONE (`git clone --shared`), apply a LINE-LEVEL mutation that removes the fence (e.g. delete the terminal-semantics check that makes an old instance non-revivable), run the scrubbed pytest ⇒ the pin file(s) MUST go RED with ASSERTION failures (not parse/collection errors); restore (`git checkout --`) and prove the restore byte-identically (`git status --porcelain` EMPTY + `git hash-object` == `git rev-parse HEAD:<file>`).
6. Capture as evidence: base digest, head digest, the `comm` delta, the mutation-leg RED output, the restore proof — then register the pack in `.agents/tester/PACKS.md` (append-only) and write the RESULT doc under `.agents/tester/RESULTS/`.

---
**Refinement #2 and the 23:10Z ruling update: see Addendum A (§A.3) at the end of this file — where they conflict with the above, the addenda win.**
**Pin shape for a token-shaped typed reason: see Addendum C §C.8.**

## Q8 — OWNERSHIP RE-MEASUREMENT (read-only git)

> Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`).

### Q8.0 Method + refs (VERIFIED)

- `git rev-parse origin/latest` = `git rev-parse HEAD` = `8990fffde3db0cda96302e9b3ea10e87de84b6c3` (`out/q8_refs.txt`).
- `git branch -a --no-merged origin/latest` → raw list in `out/q8_branches_raw.txt` (**167 refs**; reproduced in the Appendix).
- `git for-each-ref --no-merged origin/latest --format='%(refname:short)|%(objectname:short)|%(committerdate:iso8601)|%(subject)' refs/heads refs/remotes` → **167 unmerged refs** (`out/q8_refs_processed.txt`).
- `git worktree list` → `out/q8_worktrees.txt`.
- Per-ref: `git rev-list --left-right --count origin/latest...R` and `git diff --name-only origin/latest...R -- <19 pathspecs>` — **THREE-DOT** form (`origin/latest...R` = "changes the branch makes since its merge-base"), plus `git log --oneline origin/latest..R -- <file>` (≤5 commits) per intersecting file (`out/q8/diff_<n>.txt`; machine map `out/q8_branch_file_map.txt`).
- **No fetch was performed; no other worktree was entered; no mutating git was run.**

### Q8.1 (a) EVERY branch touching any of the 19 pathspec entries — the flagged-branch table

**64 of the 167 unmerged refs touch at least one pathspec entry** (assembler re-derived the branch→files map from Lane C's machine map `out/q8_branch_file_map.txt`; the row set below is complete, not a selection). Columns: branch · behind/ahead · files touched (of the 19) · note.

| Branch | behind/ahead | files touched | note |
|---|---|---|---|
| `fix/boot-recovery-stranded-lanes` | 638 / 11 | `daemon/config.py`, `daemon/manager.py`, `daemon/services/instance_lifecycle.py`, `daemon/services/instance_messaging.py` | **HIGHEST** — touches BOTH lifecycle files this feature must edit; live worktree `/home/nea/ensemble-src-wt-boot-recovery-stranded-lanes`; touching commits `919bd22db` (tri-state checkpoint probe, boot amnesty, class 1c/1u classification), `da3793bd8` (unreadable checkpoint as UNKNOWN in the orphan sweep; member-based reconciler branch), `f4da2570a` (merge of origin/latest into the branch) |
| `origin/feature/langgraph-checkpoint-perf` | 8543 / 15 | `daemon/manager.py`, `daemon/services/instance_lifecycle.py`, `daemon/services/instance_messaging.py` | STALE (8543 behind, Aug-2026); same-shape contention but effectively dead; commit `fa31a5208` |
| `origin/feature/done-marker` | 11679 / 2 | `daemon/tools/instance.py` | ANCIENT (Apr-2026) — effectively dead; commit `e5e5c4a80` |
| `feature/learning-engine` + `origin/feature/learning-engine` | 1396 / 19 | `daemon/api.py`, `daemon/config.py`, `daemon/manager.py`, `.agents/tester/PACKS.md` | MEDIUM; live worktree `/home/nea/ensemble-src-wt-learning-engine`; commits `921dad153`, `856e9944f`, `07ca3dc40`, `a6d80a8d6`, `5543b572c` |
| `feature/snapshot-repair-lane` | 1181 / 12 | `daemon/api.py`, `daemon/config.py`, `daemon/manager.py`, `.agents/tester/PACKS.md` | MEDIUM; live worktree `/home/nea/ensemble-src-wt-snapshot-repair-lane` |
| `fix/boot-purge-predicate-failclosed` + `origin/fix/boot-purge-predicate-failclosed` | 1797 / 3 (local) · 1797 / 2 (remote) | `daemon/api.py`, `daemon/manager.py` | LOW–MEDIUM; commits `518913da1`, `f78907d10`, `57cacc5a4` |
| `fix/nc-detector-window` / `fix/nc-packs-disclosure` / `fix/nc-sweep-announce` (+ their `origin/` twins) | 673 / 9–14 | `daemon/api.py`, `.agents/tester/PACKS.md` | MEDIUM on api.py; three live worktrees; commits `2f1fed45f`, `5812fd3e9`, `66333ec3e`, `7b05b0642` |
| `feature/never-claimed-sweep` / `feature/never-claimed-frozen-detector` (+ `origin/…`) | 673 / 1–17 | `daemon/api.py`, `.agents/tester/PACKS.md` | MEDIUM on api.py; commit `5812fd3e9` |
| `sonic/lcr-hook` | 673 / 2 | `daemon/api.py` | MEDIUM on api.py; live worktree `/home/nea/ensemble-src-wt-lcr-hook`; commit `49233ad1f` |
| `fix/never-started-detector-anomaly-truncation` (+ `origin/…`) | 1815 / 17 | `daemon/config.py`, `.agents/tester/PACKS.md` | LOW–MEDIUM; commits `a75d3a759`, `5009c4d33` |
| `origin/feature/llm-retry-resilience` | 11772 / 4 | `daemon/api.py`, `daemon/config.py` | ANCIENT — dead; commits `8f4a1af87`, `469257a21`, `9b8137dde` |
| `fix/blueprint-lease-release` + `origin/fix/blueprint-lease-release` + `tester/blueprint-lease-release-full-regression` + `origin/tester/…` | ~1797–1803 / 1–3 | `daemon/manager.py` | LOW (same commit across 4 refs); commit `fa2935f14` |
| `fix/sync-subagent-starvation-phase1` | 1797 / 30 | `daemon/manager.py` | LOW–MEDIUM; commits `f50b2b1ed`, `88ee664dd`, `942c77af6`, `410ac6152`, `b22a251fc` |
| `feature/self-restart-drill-fixes` | 8598 / 10 | `daemon/manager.py` | ANCIENT — dead |
| `feature/skill-capture-gates` | 8553 / 3 | `daemon/manager.py` | ANCIENT — dead |
| `fix/ram-guard-fleet-reservation` | 29 / 3 | `.agents/tester/PACKS.md` | **PACKS.md only** — but it is the MOST RECENT commit on the tree (2026-12-12 21:07:14Z); live worktree `/home/nea/ensemble-src-wt-ram-guard-fleet-reservation`; commit `1947717b1` |
| `sonic/kg1-tester-pack` | 161 / 1 | `.agents/tester/PACKS.md` | PACKS.md only; commit `59fbafd75` |
| `feature/live-views-standalone-public-surface` + `origin/feature/live-views-standalone-public-surface` | 29 / 8 | `daemon/config.py` (64 insertions) | **MEDIUM on `daemon/config.py`** — the ENSEMBLE-53 live-views lane, i.e. the very file Q3.5 argues must stay untouched; the LOCAL + `origin/` twins are two distinct refs under this doc's counting rule |
| `feature/never-claimed-diagnostic` | 673 / 1 | `.agents/tester/PACKS.md` | PACKS.md only |
| `feature/disk-floor-gate` | 716 / 22 | `.agents/tester/PACKS.md` | PACKS.md only |
| `feature/v0.32.36-option-b` | 712 / ? | `.agents/tester/PACKS.md` | PACKS.md only; ⚠ one of the two refs that produced a "multiple merge bases" warning |
| `feature/group-chat-release` + `origin/feature/group-chat-release` | 2962 / 2 | `.agents/tester/PACKS.md` | PACKS.md only (name is adjacent to this feature's domain — content is PACKS-only) |
| `feature/video-mock`, `feature/video-mock-data`, `feature/video-mock-room` | 2962–3181 / ? | `.agents/tester/PACKS.md` | PACKS.md only |
| `sonic/dfg-docs-r2`, `sonic/dfg-docs-r3`, `sonic/dfg-gate-r2`, `sonic/dfg-packs`, `sonic/compact-fresh-swap`, `sonic/culprit2-residual`, `sonic/preflight-hook-instrument`, `sonic/retention-grammar`, `sonic/retention-pack`, `sonic/retention-supersession-proof`, `sonic/tester-bash-refusal-typed-hint` | various | `.agents/tester/PACKS.md` | PACKS.md only |
| `tester/gate-46f62eac6-report`, `tester/packs-count-restamp-fgdh`, `tester/v0270-staged-verification`, `origin/tester/dbpool-functional-gate`, `origin/tester/packs-count-restamp-fgdh`, `origin/tester/v0270-staged-verification`, `origin/docs/tester-cpu-l1-pins`, `origin/feature/job-drawer-top-buttons`, `origin/feature/snapshot-guardrails`, `feature/snapshot-guardrails`, `origin/fix/instance-recency-truth`, `origin/test/test-pack-20260407015139`, `backup/pack-coverage-pre-rebase-20261126`, `chore/packs-f11-pin-registration`, `optb-compose`, `release/v0.32.37`, `sweep/tester-v0313-staged-verification` | various | `.agents/tester/PACKS.md` | PACKS.md only |

**PACKS.md is touched by 47 unmerged branches** (VERIFIED count from `out/q8_file_branch_counts.txt`: `.agents/tester/PACKS.md` 47; `daemon/manager.py` 14; `daemon/api.py` 12; `daemon/config.py` 9; `daemon/services/instance_messaging.py` 2; `daemon/services/instance_lifecycle.py` 2; `daemon/tools/instance.py` 1; **every other pathspec entry 0**).

### Q8.2 (b) Per-FILE collision matrix — 19 pathspec entries → branches touching it

| # | Pathspec entry | Unmerged branches touching it (committed) | Count | Notes |
|---|---|---|---|---|
| 1 | `daemon/services/instance_messaging.py` | `fix/boot-recovery-stranded-lanes`, `origin/feature/langgraph-checkpoint-perf` | **2** | the top collision for this feature |
| 2 | `daemon/services/child_reports.py` | — | **0** | file EXISTS (VERIFIED) |
| 3 | `daemon/services/instance_lifecycle.py` | `fix/boot-recovery-stranded-lanes`, `origin/feature/langgraph-checkpoint-perf` | **2** | |
| 4 | `daemon/services/message_queue_boot_recovery.py` | — | **0** | file EXISTS (VERIFIED) |
| 5 | `daemon/tools/instance.py` | `origin/feature/done-marker` | **1** | Apr-2026, dead |
| 6 | `daemon/tools/instance_ops*.py` | — | **0** | `daemon/tools/instance_ops.py` exists |
| 7 | `daemon/tools/self_alarm.py` | — | **0** | exists |
| 8 | `daemon/tools/scheduler*.py` | — | **0** | **no file matches** (VERIFIED: no `scheduler*` in `daemon/tools/`) |
| 9 | `daemon/sources/adapters/scheduler.py` | — | **0** | exists |
| 10 | `daemon/sources/adapters/discord/**` | — | **0** | `daemon/sources/adapters/discord/` exists |
| 11 | `daemon/sources/adapters/telegram/**` | — | **0** | `daemon/sources/adapters/telegram.py` is a FILE, not a dir ⇒ the glob `telegram/**` matches NOTHING (VERIFIED) — see Defects #4 |
| 12 | `daemon/sources/adapters/slack/**` | — | **0** | `daemon/sources/adapters/slack/` exists |
| 13 | `daemon/sources/mapper.py` | — | **0** | exists |
| 14 | `daemon/repositories/instance/**` | — | **0** | `models.py`, `repository.py` exist |
| 15 | `daemon/repositories/dependency_bus/**` | — | **0** | `models.py`, `repository.py` exist |
| 16 | `daemon/api.py` | `origin/feature/learning-engine`, `origin/feature/llm-retry-resilience`, `origin/fix/boot-purge-predicate-failclosed`, `feature/learning-engine`, `feature/never-claimed-frozen-detector`, `feature/never-claimed-sweep`, `feature/snapshot-repair-lane`, `fix/boot-purge-predicate-failclosed`, `fix/nc-detector-window`, `fix/nc-packs-disclosure`, `fix/nc-sweep-announce`, `sonic/lcr-hook` | **12** | high churn |
| 17 | `daemon/manager.py` | `tester/blueprint-lease-release-full-regression`, `origin/feature/langgraph-checkpoint-perf`, `origin/feature/learning-engine`, `origin/fix/blueprint-lease-release`, `origin/fix/boot-purge-predicate-failclosed`, `origin/tester/blueprint-lease-release-full-regression`, `feature/learning-engine`, `feature/self-restart-drill-fixes`, `feature/skill-capture-gates`, `feature/snapshot-repair-lane`, `fix/blueprint-lease-release`, `fix/boot-purge-predicate-failclosed`, `fix/boot-recovery-stranded-lanes`, `fix/sync-subagent-starvation-phase1` | **14** | high churn |
| 18 | `daemon/config.py` | `origin/feature/learning-engine`, `origin/feature/llm-retry-resilience`, `origin/fix/never-started-detector-anomaly-truncation`, `feature/learning-engine`, `feature/live-views-standalone-public-surface`, `feature/snapshot-repair-lane`, `fix/boot-recovery-stranded-lanes`, `fix/never-started-detector-anomaly-truncation`, `origin/feature/live-views-standalone-public-surface` | **9** | medium — **and the file Q3.5 argues must stay untouched**; the ENSEMBLE-53 live-views lane edits it (64 insertions) |
| 19 | `.agents/tester/PACKS.md` | 47 branches (full list in Q8.1) | **47** | the single most contended file in the set |

### Q8.3 (c) Appendix pointer

The raw unmerged-branch universe (**167** refs) is reproduced in the **Appendix** below; the machine-readable sources are `out/q8_branches.txt` (167), `out/q8_refs_processed.txt` (167 processed refs), `out/q8_branches_raw.txt` (raw `git branch -a --no-merged` output, 168 lines), and `out/q8_branch_file_map.txt` (per-branch file map).

### Q8.4 The known UNCOMMITTED holders — and the stale-premise reconciliation (CONFLICT (ii))

Per the lane brief (NOT re-verifiable by git — uncommitted files are invisible to `git diff`):
- **lane `ce89f06a`** holds UNCOMMITTED: `daemon/config.py`, `daemon/__main__.py`, `daemon/tools/{_systemctl_guard, board_link, upgrade_journal, live_views}.py`, `docs/guidelines/guideline-absent-config-neutral.md`, `scripts/upgrade/executor_family.sh`, `tests/unit/test_guideline_absent_config_neutral_pins.py`; and PLANS `daemon/api.py` + `daemon/manager.py`.
- **lane `aa313730`** holds UNCOMMITTED: `tests/conftest.py`, `.agents/tester/PACKS.md`.

⇒ **Both are OWNED.** The second collides directly with this feature's two most-contended targets: `daemon/config.py` (7 committed branches) and `.agents/tester/PACKS.md` (47 committed branches), plus `daemon/api.py`/`daemon/manager.py` (12/14 committed branches) for `ce89f06a`'s PLANS.
**INFERRED** (and stated as such — no other worktree's files were inspected): neither lane's branch could be identified by name from `git worktree list` (no branch name contains a lane id; the worktree map has ~150 entries and none is named `ce89f06a` or `aa313730`). The nearest live-worktree candidates are `/home/nea/ensemble-src-wt-ram-guard-fleet-reservation` (tip 2026-12-12 21:07Z, touches PACKS.md) for the PACKS.md holder and the `ce89f06a` holder's branch is unidentified.

**CONFLICT (ii) — the "held uncommitted" premise for the two guideline artefacts is STALE at HEAD.** Two independent checks (the dispatcher and Lane B) plus the assembler's own re-read agree:

| Artefact | Premise | Verified state at HEAD `8990fffde` |
|---|---|---|
| `docs/guidelines/guideline-absent-config-neutral.md` | "held UNCOMMITTED by lane `ce89f06a`" | **TRACKED and committed.** `git ls-files docs/guidelines/guideline-absent-config-neutral.md` → listed. Lane B: `git ls-tree HEAD tests/unit/ \| grep absent` → `100644 blob 3bd5ddbb93353db73a40f52d060cf0e1efabf7db tests/unit/test_guideline_absent_config_neutral_pins.py` — the blob IS in the HEAD tree; `git merge-base --is-ancestor a9b14d262 HEAD` → YES-ancestor; the last commits touching them: `a9b14d262` "pfl-guideline: fix F1 falsified unblock claim …", `8f242638b` "pfl-detector: N1 harden unblock-assertion detector …", `21f4786f5` "docs(guideline): the DURABLE fix — concurrently-edited line pins become TOKEN pins". |
| `tests/unit/test_guideline_absent_config_neutral_pins.py` | "held UNCOMMITTED by lane `ce89f06a`" | **TRACKED and committed** (same evidence; `git ls-files` lists both paths). |

**Reconciliation (assembler):**
1. For **these two files**, the "held uncommitted by lane `ce89f06a`" premise is **STALE at HEAD** — the content is in the tree, the worktree is clean (`git status --short` shows only the untracked planning directory, verified by the assembler), and a change to either file is an ordinary edit to a tracked file.
2. This is a **worktree-state fact only** — it says nothing about lane `ce89f06a`'s own checkout (which was not read).
3. For **every other file the two lanes are said to hold** — `daemon/config.py`, `daemon/__main__.py`, `daemon/tools/{_systemctl_guard, board_link, upgrade_journal, live_views}.py`, `scripts/upgrade/executor_family.sh`, `daemon/api.py`, `daemon/manager.py`, `tests/conftest.py`, `.agents/tester/PACKS.md` — the premise is **NOT re-verifiable** (uncommitted files are invisible to `git diff`) and those files **are treated as OWNED**. This is why Q3.5 recommends a kill switch that needs **no `daemon/config.py` edit**.
4. Lane C's Q8 known-holders note is therefore **half-stale**: the *ownership* conclusion stands for all listed files; only the two guideline artefacts' "uncommitted" status is stale.

### Q8.5 (d) LIMITATIONS (explicit)

- Remote-tracking refs (`origin/*`) reflect **the last fetch**; **no fetch was performed** (forbidden). A branch pushed but not yet fetched is invisible here.
- **Uncommitted files are invisible to `git diff`** — the two known holders (`ce89f06a`, `aa313730`) are treated as OWNED on the brief's word, not on git evidence; a third uncommitted holder would be invisible to this sweep entirely.
- Three-dot (`origin/latest...R`) semantics: the diff shows what the branch changed **since its merge-base** with `origin/latest` — NOT the branch's total delta vs the current tip, and NOT what a merge would produce (a merge may differ). Two refs emitted a `warning: … multiple merge bases` (git picked one) — `tester/gate-46f62eac6-report` and `feature/v0.32.36-option-b` (VERIFIED in `out/q8/diff_*.txt`).
- Branches whose merge-base is very old (e.g. 11 000+ commits behind) are effectively dead but still counted as "unmerged"; they are marked ANCIENT rather than dropped.
- `git branch -a --no-merged` counts local + remote refs; the same branch can appear twice (e.g. `feature/learning-engine` and `origin/feature/learning-engine`) — the per-file counts therefore **over-count DISTINCT work**.
- No other worktree's working tree was inspected (fence honoured).

---

## Q9 — RELATED PRIOR ART

> Lane A (`51c53e35-08a1-4a1e-a241-995751cd5aa7`). **Q9 rests on the planning tree + code, NOT on the RAG KB**: Lane A's single `explore()` query timed out after 300 s and was not retried.

### Q9.0 `explore()` availability

**PARTIAL / UNAVAILABLE.** One `explore(query="running zombie heal instance revive terminal status parked release")` returned **"Error: Agent timed out after 300.0s"**; it was not retried (the brief's anti-loop discipline).

### Q9.1 Prior-lane table

| Prior lane / doc path | decision or invariant (quoted / closely paraphrased, with path:line) | how it constrains a `superseded` terminal semantic (INFERRED) | status |
|---|---|---|---|
| `.agents/shared/planning/terminal-row-status-strand/design-decision.md` | `:32-38` — "Terminal → RUNNING reactivation at the TOP of the function … ``manager._revive_terminal_instance`` pattern … PAUSED-exempt (PAUSED is not in the terminal set), guarded row write … ROW WRITE, not a revive decision: no revive budget consumed"; `:135-136` — "`_revive_terminal_instance` is shared by two lanes; its docstring now documents both. **No signature change**; no revive-budget consumption." | The turn-start reactivation is a **deliberate, documented, shared** mechanism with two consumers. A `superseded` status must be excluded there — and the doc explicitly promises **no signature change**, so the exclusion must be a status-set change, not a new parameter. | shipped (design-decision recorded; code VERIFIED at `manager.py:13149`, `instance_messaging.py:4706`) |
| `.agents/shared/planning/revive-wedge-terminalization/decisions.md` | `:155` — "The real duplicate-freedom invariant (``P-DUPLICATE-FREEDOM``): at most **ONE** report row per child per episode … a second row appears only after an explicit revive."; `:120` — "``last_activity_at`` is frozen because it is written **only on lifecycle events, never on turn progress** … and **REVIVE restamps it**" | A superseded instance must not be revive-able at all, or the "one report per episode" invariant is broken by a `/new`-induced second episode. Also: **`last_activity_at` is NOT a liveness signal** — any healer that keys on it is wrong for a superseded row. | shipped / staged-release (`:60` "**No promote** — staged release only"; `:200` PLANNING-ONLY) |
| `.agents/shared/planning/revive-wedge-terminalization/decisions.md` | `:225` (D29) — "**THE ROOT GUARD ONLY** (`P-C-RECENCY-ROOT-ONLY`); the NOTICES-EXCLUDED conjunct applies at **BOTH** call sites … the NON-ROOT ladder is ``active_children`` + ``pending_tasks`` ONLY — no own-queue leg, no bus-pending leg"; `:232` (D32) — "the own-queue leg **EXCLUDES the watchdog family**" | The completion ladder has **multiple, differently-shaped legs**; a superseded child/parent must be excluded at **each** of them, not at one shared gate. | staged (leader-ruled 2026-11-26) |
| `.agents/shared/planning/missed-finalize-zombie-active/research-findings-core.md` | `:48` — "`mission_strand_healer.py` … WC strand + running-zombie strand, **ROOTS only** (`parent_id IS NULL`) … running-zombie strand requires latest task **terminal-COMPLETED**"; `:86` — "**Scope = ROOTS ONLY**" | Prior art CONFIRMS: the existing healers cannot match a new shape "by construction". A superseded instance (a non-root chat instance, or a root with no completion evidence) is **invisible** to them — the desired posture, but it also means **no healer will clean it up**. | shipped (research artifact; code VERIFIED at `mission_strand_healer.py:466`, `:949`) |
| `.agents/shared/planning/missed-finalize-zombie-active/technical-analysis.md` | `:69` — "RUNNING-stalled roots with FAILED/CANCELLED task or no COMPLETED task are **NEVER swept**"; `:512` — age bound `7200` "hours-wide by design — the leg is a last-resort backstop behind the f-arms' 300s cycles" | The house pattern is **anchored sweeps only** — a shape that no anchor matches is never swept. A `superseded` row is therefore safe from the healers by anchor alone — but it also means the **boot reconcile must not be the thing that revives it**. | shipped |
| `.agents/shared/planning/nest-ops-shakedown-defects/design-decision.md` | `:43` — "running-zombie lane \| never a candidate: the anchor join requires ``Instance.status == RUNNING`` + a ``COMPLETED`` ``Task`` with ``completed_at``"; `phase5-plan.md:13` — "C3 (a spawn-without-dispatch cleanup is NEEDED; **it does not exist** — ``filter_never_dispatched_ids`` is classifier-only)" | The **HUSK** class (a spawned-but-never-dispatched instance) has **no cleanup mechanism today**. A `/new` that supersedes an instance which never ran leaves exactly that shape. | shipped as a *classifier*; the cleanup is an open gap |
| `.agents/shared/planning/liveness-instrument-truth/phase3-plan.md` | `:48` (D3.3) — "The **zombie anchor swaps to witness rows** (P3-2): the anchor becomes ``max(freshest_witness_at(member_id) for member in NON-ROOT members)`` … the in-walk ``getattr(instance, 'last_activity_at', None)`` collection … are **DELETED**; the file ends with **ZERO ``last_activity_at``**"; `plan-overview.md:757` — "Recency / hang checks … **BUSY** — do not declare the instance idle, do not terminalize, do not emit a hang notice. POK `idle-gate-01-witness-recency-anchor`: **fail CLOSED (BUSY)**." | The binding liveness POK is **fail-CLOSED (BUSY)** on an unprovable recency probe: never terminalize, never emit a hang notice when the probe cannot prove its predicate. A `superseded` row is terminal **by design**, not by an age inference — so it must NOT be reached by an age/witness path at all. VERIFIED in code: `mission_live_guard.py:1008-1012` (anchor deleted) and `repository.py:4167` (`last_activity_at IS NOT NULL`). | shipped (P3-2 code VERIFIED) |
| `.agents/shared/planning/db-pool-idle-txn/wi-78967dba-verdict.md` | `:35` — "the shipped ``mission_strand_healer`` RUNNING-zombie strand **provably does not cover it**"; `:285` — "The strand healer's RUNNING-zombie candidate set is RUNNING **roots** only (``parent_id IS NULL``) — **PROVEN**" | A `superseded` row is likewise uncovered by construction — the lane must not rely on the healer to clean it up. The row's own status must be the authority. | shipped (verdict doc) |
| `.agents/shared/planning/central-polling-engine-study/census-periodic.md` | `:229` — "`daemon/services/mission_strand_healer.py:234` (class), `:372-390` (``_run``). 300s ``mission_strand_heal_interval_seconds`` … + immediate + **event-driven heal** via ``child_reports._schedule_strand_heal``" | **The healer is ALSO event-driven**, not only periodic — so a `superseded` row is exposed to it on child-completion events as well as on the 300 s tick. Any status-exclusion must cover the event-driven hook, not just the sweep. | shipped (census doc; code VERIFIED at `mission_strand_healer.py:454` and `child_reports.py:1937`, `:6614`, `:7452`) |
| `.agents/shared/planning/central-polling-engine-study/liveness-evidence.md` | `:54` — "MissionStrandHealer \| **EXECUTES** \| 05:27:46 + 05:32:34 (~300s): evaluated running-zombie 0fdc3ce0, **correct fail-closed skip** (completed_age=0s < 7200s)" | The fail-closed-skip posture is the house pattern for "not proven". A `superseded` row must be *skipped*, not *healed*. | shipped |
| `.agents/shared/planning/stop-instance-button/plan-overview.md` | `:38` — "`DELETE /instances/{id}` — full terminate (destroys instance, removes from memory, cascades to children)"; `:48` and `:64` — the light "stop" operation "does NOT destroy the instance, does NOT cascade to children, does NOT update DB status to ``terminated``. The instance remains alive and can receive new messages" | A third lifecycle verb already exists between "stop" (light) and "terminate" (full). **`superseded` is a FOURTH verb**: terminal but not destroyed, and — critically — **must not be re-woken**. The stop-button lane's distinction ("alive and can receive new messages") is exactly the property `superseded` must DENY. | planned/shipped (light stop); directly constrains the new verb's placement |
| `.agents/shared/planning/chat-source-worker-lane/architecture-recommendation.md` | `:16` — "Plan's wake-site list misses ≥9 sites — including ``instance_messaging.py:2086-2087``, **the notify path every chat row traverses**"; `:34` — "would require stamping at **~15 internal enqueue sites** (``job_queue.py:712-714/:1326``, ``instance.py`` ×7, scheduler dual shapes, API, ``system:*``, **watchdog re-enqueues**) vs ONE source-column read at claim time"; `:75` — "every chat message wakes only the default pool … Given this project's wake/notify defect history … this is exactly the class" | The house lesson: enumerate EVERY wake site; a plan that lists fewer than the real count silently degrades. The release path for a superseded instance must enumerate all enqueue/wake sites, not a subset. | shipped (architecture recommendation); chat lane code present (`daemon/constants.py:144 CHAT_SOURCE_PREFIXES`) |
| `daemon/constants.py` (code) | `:144 CHAT_SOURCE_PREFIXES: tuple[str, ...] = ("telegram:", "slack:", "discord:")`; `:1582-1620 is_chat_source()` (PREFIX match, case-sensitive, `webhook:`/`whatsapp:` deliberately excluded) | The definition of "chat-bound" already exists and is **prefix-based on the message source**, not on the instance. A binding predicate can reuse `is_chat_source()` — but note the asymmetry: `whatsapp:` is **not** a chat source today, so a chat-bound design must decide whether to extend the prefix set. | shipped (VERIFIED) |
| `daemon/constants.py` (code) | `:756-764` — "The FROZEN abandon-reason vocabulary … ``superseded`` is **RESERVED to the mint lanes (job_continue parent-supersede)** and is NEVER written by the sweep." | **NAMING COLLISION WARNING.** The token `superseded` is already reserved in `daemon/constants.py` for the `job_continue` parent-supersede lane, and `mission_records.status` already has a `'superseded'` value (`daemon/manager.py:10865 UPDATE mission_records SET status = 'superseded'`). `daemon/services/mission_record_service.py:1067-1076 supersede_commission()` is the existing `outstanding → superseded` guarded transition. Reusing the token for an **instance status** is consistent with house vocabulary, but the two are different tables and must not be conflated. | shipped (VERIFIED) |
| `daemon/services/child_reports.py` (code) | `:510-521` — "Post-M-2 value: TERMINATED is EXCLUDED — a re-armed TERMINATED root would become claimable (**the claim gate excludes only PAUSED/TERMINATED for all task types**), a resurrection path that T1 (unreachable for terminated rows) would never trigger." | **Direct precedent for the claim-gate-first ordering** (see Q1.3 P4). | shipped (VERIFIED) |
| `daemon/repositories/room/models.py` (code) | `:156-164` — "Derivation is FROM THE 10-MEMBER ``InstanceStatus`` ENUM … The enum-totality pin test asserts the two sets below partition the enum exactly (disjoint union == all 10 members) — **a future enum addition reddens until it is classified here**." | **A new enum member REDDENS an existing pin test.** The design MUST classify `superseded` in `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` (`:166-171`) in the same change, and the derived complement at `:226-230` then follows automatically. | shipped (VERIFIED) |
| `daemon/repositories/instance/repository.py` (code) | `:4366-4369` — "``paused`` is a separate status from the terminal set — built explicitly here so **a future addition to the terminal set (e.g., a new 'abandoned' status) does not silently widen the W-D filter unless the operator also updates this union**." | **Explicit house precedent for exactly this change**: a new terminal status is anticipated, and each local set must be updated deliberately, one at a time. | shipped (VERIFIED) |
| `daemon/services/command_dispatcher.py` (code) | `:104-125` — "LOCAL to the dispatcher, deliberately **NOT** derived from the canonical ``TERMINAL_INSTANCE_STATUSES`` … ``/compact`` is REFUSED on ``terminated`` / ``error`` / ``failed`` … but is COMPACT-ELIGIBLE on ``completed``"; `COMPACT_REJECT_STATUSES: frozenset[str] = frozenset({"terminated", "error", "failed"})` | The house pattern for a new terminal status: the canonical set grows; each local subset decides deliberately whether the new status joins it. `superseded` should be in `COMPACT_REJECT_STATUSES` (a superseded instance must not be compacted — it is dead). | shipped (VERIFIED) |
| `daemon/services/scheduled_fire_supervisor.py` (code) | `:79-86` — "**GENUINELY dead instance states** — a re-drive against one is wasted work. 'completed' is **DELIBERATELY ABSENT**: it is the REUSABLE between-turns status … so an instance sitting at 'completed' says NOTHING about whether its fire delivered." | The vocabulary of "dead for re-drive purposes" is deliberately NOT the canonical terminal set. `superseded` is genuinely dead-for-re-drive ⇒ it belongs in `_DEAD_INSTANCE_STATUSES`. | shipped (VERIFIED) |
| `.agents/shared/planning/prompt-assent/` and `langgraph-checkpoint-perf-v2/` | **NOT FOUND** as constraints on instance liveness/supersede — searched `.agents/shared/planning/` for `prompt-assent` and `langgraph-checkpoint-perf`; the hits are about the prompt-assent channel doctrine and checkpoint performance, not about terminal instance semantics. (The directories exist: `prompt-assent`, `prompt-assent-channels`, `langgraph-checkpoint-perf-v2`.) | — | n/a for this design (explicitly searched) |

### Q9.2 The TOP-5 constraints that MUST shape the design

1. **The claim gate is the chokepoint, and it currently knows only `paused` and `terminated`** (`daemon/repositories/task/repository.py:4802-4824`, binds `:5021-5022`; **re-read by assembler: confirmed** — plus the `heartbeat_emit_stuck` disjunct that bypasses the whole exclusion). Until `superseded` is added there, *any* row property is decorative — a superseded instance's PENDING task is claimable and its turn runs. This mirrors the house precedent at `daemon/services/child_reports.py:510-516`.
2. **Membership in the canonical `TERMINAL_INSTANCE_STATUSES` (`daemon/constants.py:1061`) is necessary for RELEASE but is not sufficient for SAFETY** — it releases the schedule (`schedule_fire_notify.py:119`), the watch (`dependency_bus.py:455`/`:491`), the child-report delivery (`child_reports.py:1386-1396`) and the MQ boot reset (`message_queue/repository.py:621`), but it simultaneously **widens** `tools/instance.py:1741` (routes a send to the `enqueue-revive` lane) and is **invisible to** `manager.py:13206-13235`, `task/repository.py:1949-1956`, `task/repository.py:4823`, `scheduled_fire_supervisor.py:86`, `instance_messaging.py:3253-3370`, `job_feedback_observer.py:111-117`, `instance/repository.py:2555-2560`, `instance/repository.py:3994-3999`, `child_reports.py:517-521`, `report_injection/repository.py:262-269` & `:2140-2145`, `room/models.py:166-171`.
3. **`last_activity_at` is NOT a liveness signal and must never be the basis of a supersede decision** — it is "written only on lifecycle events, never on turn progress" and is *restamped by revive* (`revive-wedge-terminalization/decisions.md:120`); the liveness POK `idle-gate-01-witness-recency-anchor` is **fail-CLOSED (BUSY)** (`liveness-instrument-truth/plan-overview.md:757`) and the guard's in-walk `last_activity_at` anchor was **DELETED** (`mission_live_guard.py:1008-1012`). The supersede decision must be **explicit and durable**, not age-inferred.
4. **A superseded row must be terminal BY DESIGN, never by inference — and it must be cleaned up by the NEW lane, not by the existing healers.** The existing healers are *anchored* sweeps (`mission_strand_healer.py:466`/`:949`, `stale_running_sweep.py` docstring `:67`, `task/repository.py:2579`) and therefore provably **cannot match a new shape "by construction"** (`nest-ops-shakedown-defects/design-decision.md:43`; `missed-finalize-zombie-active/research-findings-core.md:86`). The HUSK gap is explicit: a spawn-without-dispatch cleanup "**does not exist**" (`nest-ops-shakedown-defects/phase5-plan.md:13`).
5. **The `/new` site already holds the supersede handle, and the vocabulary `superseded` is already reserved** — `daemon/sources/mapper.py:416` has `mapping['agent_instance_id']` in hand at the moment the mapping is deleted (`:418`) and the old instance is left running (the Emperor's exact defect); and `daemon/constants.py:758-759` reserves the token `superseded` to the `job_continue` parent-supersede lane while `mission_records.status = 'superseded'` already exists (`daemon/manager.py:10865`, `mission_record_service.py:1067-1076`) — so the new instance status must be reconciled with those two existing uses rather than colliding with them.

---

## Q10 — GUIDELINE DEBT

> Lane B (`b60681da-16b8-4ca1-b974-26aea6fa9366`).

### Q10.1 What the README + TEMPLATE REQUIRE (normative lines, with line numbers)

`docs/guidelines/README.md` (159 lines, VERIFIED):
- "A **Guideline** is the knowledge document owed by any feature that ships in a state an operator or agent cannot see from the code alone" (`:11-12`) — and the four owed-for states: "**dormant**" (`:14-16`), "**config-armed**" (`:17-19`), "**ceremony-gated**" (`:20-22`), "**non-obvious operational rules** — the facts that bite silently: a kill-switch whose absence means ON, a refusal that is a design outcome and not an error, a budget that silently clamps instead of raising." (`:23-25`).
- "A Guideline is **not** a runbook and does not replace one. A runbook walks a procedure; a Guideline owns the standing *doctrine, knobs, boundaries, and verification contract* of a shipped feature, and POINTS at the runbook, critical note, and board item as its sources of truth." (`:27-30`).
- **The owed-checklist (§2, `:37-57`):** "Write a Guideline when ANY of these is true at release time: 1. The feature has a kill-switch, enable-flag, or budget knob whose absence or garbage value resolves NON-obviously (fail-open vs fail-closed, clamp-not-raise, unset-means-ON). 2. Arming/activating the feature requires an ordered human act … 3. The feature's refusal codes or envelopes carry CONTRACT meaning an agent or operator must not misread … 4. The feature interacts with a privileged tool category, an auth gate, or a proxy/deployment state … 5. The feature's operational rules are scattered across CHANGELOG + planning docs + runbook + critical notes with no single entry point. 6. A future operator (or a future Ari) could plausibly enable, tune, or debug the feature wrongly from the code alone." (`:39-54`) ⇒ **this feature hits at least items 1, 2 (ceremony-gated supersession + ordered release), 3 (a "superseded" terminal semantic an agent must not misread), 5 and 6** — INFERRED.
- **Placement (ADOPTED, Option (i)):** "`docs/guidelines/<feature-slug>.md` in the agents-ensemble repo" (`:97`), named `guideline-<feature-slug>.md` (`:101`), carrying "a **Status** line (draft / reviewed / canonical) and a **Source-of-truth pointers** section (runbook path, planning dir, critical note refs, board item id) so the ledger links TO the repo file, never duplicates it" (`:102-105`); "the lifecycle below is enforced by convention at review time, **not by machinery**" (`:106-107`).
- **Lifecycle (§4, `:113-146`):** `draft ──► reviewed ──► canonical ──► updated-when-the-feature-changes` (`:115-116`); "**Updated-when-the-feature-changes** is the hard rule: a feature change that lands without its guideline update re-opens the guideline to `draft` — a stale canonical guideline is worse than none, because it reads as truth." (`:139-142`).

`docs/guidelines/TEMPLATE.md` (90 lines, VERIFIED) — the ten sections the guideline must carry, IN ORDER, "A section with nothing to say says 'none' — it is never deleted" (`:3-6`): `1. Purpose & doctrine` (`:16-21`) · `2. States` (`:23-28`) · `3. EXACT enablement steps` (`:30-41`) — "every env key with its prefix, default, and the truth-table for absent / empty / garbage values (fail-open vs fail-closed, clamp vs raise)", "every command with its full form, and the ORDER that must not be reordered", "restart requirements (which knob is read at call time vs boot time)", "what NOT to do" (`:34-41`) · `4. The rules that bite` (`:43-49`) — "every entry should name (a) the wrong move, (b) the silent consequence, (c) the signal, if any … If an entry has no signal at all, say 'no signal — mitigation is loudness/prevention discipline', never leave it implied." (`:46-49`) · `5. Verification & probe` (`:51-57`) · `6. Evidence discipline` (`:59-65`) · `7. Rollback` (`:67-72`) · `8. First real use` (`:74-78`) · `9. Status` (`:80-83`) · `10. Source-of-truth pointers` (`:85-90`).

### Q10.2 The resulting section skeleton for THIS feature's guideline (INFERRED)

`docs/guidelines/guideline-chat-bound-instance-supersession.md`, template-shaped, with the house-specific content pre-assigned:
1. **Purpose & doctrine** — the Emperor's 2026-12-12 Discord ruling (channel-bound instance lifecycle; `/new` must TRULY stop the predecessor) + the doctrine sentence: *a superseded instance is TERMINAL and must never wake again* (statuses quoted verbatim).
2. **States** — the instance state model extended with `superseded` (vs `terminated`, which is **REVIVABLE** — VERIFIED: `daemon/services/instance_messaging.py:3235-3268` "Batch A — A1 revival carve-out (2026-09-11)": `is_terminal_revival = previous_instance_status in (InstanceStatus.COMPLETED.value, InstanceStatus.TERMINATED.value, InstanceStatus.ERROR.value, InstanceStatus.FAILED.value)` at `:3253-3258` — TERMINATED is in the revivable set, which is exactly the Emperor's "terminating old instance will not be enough, it can revived and work again when events come") and the bind state (bound vs unbound channel).
3. **EXACT enablement steps** — the kill-switch truth table (absent / `0` / `1` / garbage), the engine job id + interval, the `SERVICES_*_USE_ENGINE` flag semantics, the boot-reconcile position in the lifespan sequence, and "what NOT to do" (do not rely on `terminate` alone).
4. **The rules that bite** — the wake-path carriers released (watchers / triggers / schedules), the revive carve-out, the "hidden but still running" symptom, the cost symptom.
5. **Verification & probe** — the reconcile's log lines + the `engine_runs`/`supersession` ledger reads; "a skipped probe is an open risk, not a pass".
6. **Evidence discipline** — where the supersession decision is recorded (a ledger row; content-free provenance).
7. **Rollback** — additive-only schema (no down migration), and the cost of turning the switch off.
8. **First real use** — "has not happened yet" until it has.
9. **Status** — draft, with the UNVERIFIED marks.
10. **Source-of-truth pointers** — the plan dir, the runbook, the critical notes, the board item, the primary source files.

### Q10.3 Where guidelines are registered / the enumeration test

- **The registry is the DIRECTORY + the release payload** — there is **no index file and no manifest of guidelines** in the repo. `daemon/tools/guidelines.py:1-13` — "The release payload IS the source of truth: `releases/<v>/guidelines/` staged from `docs/guidelines/`. This module is a READ-ONLY window onto that payload — no DB copy, no cache, no write path." and "**Every feature shipping dormant / config-armed / ceremony-gated / with silently-biting rules OWES a guideline (see docs/guidelines/TEMPLATE.md).**" (`:9`).
- **The enumeration test — `tests/unit/tools/test_guidelines_registration.py` (829 lines)** — asserts the TOOL registration and the PARSER, and its guideline-count assertion is **DERIVED, not enumerated**: `tests/unit/tools/test_guidelines_registration.py:541-546`:
  > `REPO_DOCS_GUIDELINES = REPO_ROOT / "docs" / "guidelines"`
  > `#: The shipped-guideline count, DERIVED from the directory (never a copied literal — a new guideline file moves this automatically). The lane added docs/guidelines/guideline-prompt-reload-compact-note.md, which is why the old hardcoded 5 had to become a derivation.`
  > `EXPECTED_GUIDELINE_COUNT = len(tuple(REPO_DOCS_GUIDELINES.glob("*.md")))`
  and the assertion at `:557-565` (`assert len(entries) == EXPECTED_GUIDELINE_COUNT`), with `CANONICAL_SLUGS` (`:549-553`) pinning only the three original canonical slugs' status/title/purpose (`:567-572`). ⇒ **There is NO test that enumerates the shipped guideline set by name** (NOT FOUND — searched `tests/` for `docs/guidelines` (11 hits), `guideline-` file names, `EXPECTED_GUIDELINE*`, `shipped_set`, `GUIDELINE_FILES`).
- **The payload seam test** — `tests/test_guidelines_payload.sh` (420 lines) is the RELEASE-side registration mechanism: it pins that `stage.sh` copies `docs/guidelines/` into the staged payload as a FLAT `guidelines/` tree at the release root, that `manifest.json` gains `guidelines_tree_sha256` + a per-file `guidelines_manifest` map, and that a stage-local re-hash leg refuses a copy glitch (`:17-27`, `:29-53` legs D1–D7). ⇒ **A new guideline file is automatically shipped** by the payload seam; there is no manual registration step.
- **Per-guideline self-checking pin-register tests** (the house's per-file discipline): `tests/unit/test_guideline_absent_config_neutral_pins.py` (55,491 B) and `tests/unit/test_guideline_fail_closed_census_gate_pins.py` — each pins its own guideline's file:line/anchor/token set, RED when the guideline or a pin stops resolving, and is registered as a gate-verifiable pack in `.agents/tester/PACKS.md` (`:47-58` block `sonic-guideline-census-gate-20261206`, and the `sonic-guideline-absent-config-neutral-20261211` block; the absent-config-neutral block text at `:62`, `:66` names the two artifacts and the pack name `guideline_absent_config_neutral_pins_unit_test`).
- **Prose listing (not exhaustive):** `docs/guidelines/README.md:147-159` §5 "The seed set" — a 3-row table plus the "Later additions" paragraph (`:155`) listing 4 more; **it is explicitly NOT a complete list** (it stops at 2026-12-03 and does not mention `guideline-ephemeral-split.md`, `guideline-turn-step-budget-guard.md`, `guideline-tmp-unattended-sweep.md`, `guideline-wedge-notice-kill-switch.md`, `guideline-fail-closed-census-gate.md`).
- **Shipped set on disk (VERIFIED directory listing, 16 files):** `README.md`, `TEMPLATE.md`, `guideline-absent-config-neutral.md`, `guideline-air-gapped-audit-lane.md`, `guideline-ari-room.md`, `guideline-ephemeral-split.md`, `guideline-fail-closed-census-gate.md`, `guideline-live-views-passcode.md`, `guideline-memoir-reflection-lane.md`, `guideline-notify-user-bounds.md`, `guideline-pok-durable-vs-rolling-state.md`, `guideline-prompt-reload-compact-note.md`, `guideline-tmp-unattended-sweep.md`, `guideline-turn-step-budget-guard.md`, `guideline-wedge-notice-kill-switch.md`.

### Q10.4 The PARENTHETICAL ANSWER — is the enumeration/pin test file one of the files lane `ce89f06a` holds UNCOMMITTED?

**NO — the premise is STALE for this worktree.** Both files are **present, TRACKED, COMMITTED and CLEAN at HEAD `8990fffde3db0cda96302e9b3ea10e87de84b6c3`** (VERIFIED by Lane B, and independently re-verified by the assembler — see Q8.4 CONFLICT (ii)):
- `git ls-tree HEAD tests/unit/ | grep absent` → `100644 blob 3bd5ddbb93353db73a40f52d060cf0e1efabf7db tests/unit/test_guideline_absent_config_neutral_pins.py` (VERIFIED) — i.e. the blob is IN the HEAD tree.
- `git ls-files docs/guidelines/ tests/unit/ | grep absent-config` → BOTH paths listed (VERIFIED).
- `git status --porcelain` → **empty** except the untracked planning directory this very document lives in (VERIFIED by the assembler at assembly time).
- `git merge-base --is-ancestor a9b14d262 HEAD` → **YES-ancestor** (VERIFIED); the last commits touching them: `a9b14d262` "pfl-guideline: fix F1 falsified unblock claim …" (guideline), `8f242638b` "pfl-detector: N1 harden unblock-assertion detector …" (test), `21f4786f5` "docs(guideline): the DURABLE fix — concurrently-edited line pins become TOKEN pins".
⇒ **Report: the two artefacts are COMMITTED in this worktree at HEAD; they are NOT "held uncommitted by lane ce89f06a" any more.** (Per the instruction, no other worktree was read.) ⚠️ This is a *worktree-state* fact only — it says nothing about lane `ce89f06a`'s own checkout.

---
## Defects found en route (described, NOT fixed)

> Merged from Lane A (`51c53e35-08a1-4a1e-a241-995751cd5aa7`), Lane B (`b60681da-16b8-4ca1-b974-26aea6fa9366`), Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`) and the assembler's own re-reads. Duplicates are merged; each item names its source.

1. **The task claim gate's status exclusion is BYPASSED by a disjunct** (assembler, **re-read by assembler: confirmed** — `daemon/repositories/task/repository.py:4802`). The predicate is `task.task_type = :heartbeat_emit_stuck` **OR** `instance_id NOT IN (… status IN (:status_paused, :status_terminated))`. The `heartbeat_emit_stuck` arm bypasses the whole status exclusion, so **any** new terminal status added to that list would still leave a superseded instance's heartbeat task claimable. Any supersession design that lands on "add the status to the claim gate" must ALSO gate the disjunct arm — and doing so changes claimability for every instance's heartbeat task (a behaviour-delta risk that must be scoped to the disjunct arm only). — VERIFIED.
2. **Stale docstring vs code — `daemon/manager.py:13161-13167`.** `_revive_terminal_instance`'s docstring says "**2. TURN-START chokepoint (9f0ed4f5 incident family): the top of ``_process_message_with_tracking`` calls this for EVERY dispatched turn**". The actual call from the turn-start chokepoint is via `getattr(self._manager, "_revive_terminal_instance", None)` at `daemon/services/instance_messaging.py:4706-4711` (not a `manager.py` call site). `daemon/manager.py` contains exactly **one** call to `_revive_terminal_instance`, at `daemon/manager.py:16208` (the deferred-report-recovery path). The behaviour is correct; the docstring's "two production lanes" framing is stale. — VERIFIED (Lane A).
3. **Stale cross-reference — `instance_messaging.py:1486-1510` and `:2569`.** Multiple docstrings point the enqueue-revival block at `instance_messaging.py:1486-1510` / `:2569`, but the live code is at `:3253-3258` and `:3365-3376`. The `revive-wedge-terminalization` planning doc repeats the stale line numbers (e.g. `decisions.md:120` cites `instance_messaging.py:3090-3093`). Harmless but misleading when auditing a status change. — VERIFIED (Lane A). **The same stale block is cited inside `daemon/manager.py:13218-13223`** (the revive function's own comment) — re-read by the assembler.
4. **The codebase already documents the hazard we are about to walk into.** `daemon/services/instance_messaging.py:4690-4697` comments that "the claim gate excludes only PAUSED/TERMINATED so a COMPLETED root's report Task IS claimable" — correct today, and the same mechanism that would wake a superseded instance if `superseded` were added to the canonical terminal set without touching the claim gate. — VERIFIED (Lane A).
5. **Fork hazard, 6+ copies of the terminal set with NO cross-reference and NO membership pin.** `daemon/repositories/instance/repository.py:38-47` documents the member-equality requirement for ONE of them only. The others (`job_feedback_observer.py:111`, `job_recovery_service.py:88`, `stale_task_recovery.py:41`, `snapshot_executor.py:126`, `room/models.py:166`, `instance/repository.py:2555`, `instance/repository.py:3994`) have **no** cross-reference comment to the canonical set and no membership pin. A new terminal status added to only one of them will silently diverge. — VERIFIED (Lane A). (The absence of the pin is itself the finding.)
6. **Pause-only gates that a superseded row passes through.** `daemon/services/child_reports.py:4892` / `:4379` and `daemon/services/job_queue_service.py:5112` / `daemon/services/job_recovery_service.py:716` gate only on `InstanceStatus.PAUSED.value` — a superseded row is not paused, so those gates do not stop it. — VERIFIED (Lane A).
7. **Two stale line-number cross-references on the exact sets a supersede change would edit.** (a) `daemon/repositories/instance/repository.py:39` — "the ``TERMINAL_INSTANCE_STATUSES`` frozenset at ``daemon/constants.py:1022``" — the canonical set is actually at **`daemon/constants.py:1061-1066`** (re-read by the assembler: confirmed). (b) `daemon/constants.py:1090-1091` — "``daemon/services/job_recovery_service.py:52-58`` — local ``_ALIVE_INSTANCE_STATUSES`` set" — the actual local set is at **`daemon/services/job_recovery_service.py:88-93`** (`:52-58` is now the Pattern-(f2) `completed_at` age-floor comment). Both cross-refs point INTO the two sets a designer must edit. — VERIFIED (Lane A; re-read by the assembler).
8. **Stale line citation in the engine continuity table (cosmetic, self-documented).** `daemon/services/engine/estate.py:71` cites `config.py:2915 (Field(default=300))` for `watch_reconcile_sweep_interval_seconds`; in THIS tree that field is at `daemon/config.py:3585` (`default=300`), and `daemon/config.py:2915` is inside `report_delivery_recovery_retry_minutes` (`default=1`). The VALUE is still correct, so the drift pin stays green — the pin is value-based only (`tests/unit/services/test_engine_jobspec_registration.py:939-952` compares `row.default_seconds` to `fields[row.services_attr].default` and **never re-checks the cited line numbers**). ⇒ **citation drift is invisible to the drift test.** The estate module itself warns "Re-grep at use time — the estate drifts" (`daemon/services/engine/estate.py:26-28`). A lane copying the `watch-reconcile` row (as a supersession lane would) inherits the wrong citation. — VERIFIED (Lane B).
9. **`daemon/services/watch_reconcile_sweep.py:154-178` carries a hardcoded heartbeat constant (12 ticks) that does NOT scale with an overridden interval** (`SERVICES_WATCH_RECONCILE_SWEEP_INTERVAL_SECONDS`) — the file documents this as intentional (`:166-177`), so it is a *known* coupling, not a new defect; flagged because a supersession lane copying this sweep shape would inherit it. — VERIFIED (Lane B).
10. **No enforcement of the portability rules** (Q2.4) — the seam map is an inventory with "Mutations: NONE" (`seam-map.md:19`); there is no test/lint/gate forbidding new `/proc`/`systemctl`/`platform.system` assumptions in `daemon/`. The "no new Linux/systemd//proc assumptions in daemon logic" work item has **no machine check**, so compliance is convention-only. — VERIFIED (Lane B).
11. **No enumeration test for shipped guidelines** (Q10.3) — the count is derived from the directory (`tests/unit/tools/test_guidelines_registration.py:546`), the canonical-slug list covers only 3 of the 14 guideline files (`:549-553`), and `docs/guidelines/README.md:147-159` (§5) is explicitly a non-exhaustive prose list. A new guideline can be shipped with no registration at all and nothing REDs; only the payload seam (`tests/test_guidelines_payload.sh`) and the per-file pin tests notice. — VERIFIED (Lane B).
12. **`daemon/services/settings_service.py:1478-1483 get_overrides()` is a SYNC DB read on every call** ("Fail-open per-row posture mirrors the boot read"). The Decision Module's kill channel had to add an in-process cache invalidated by the write path for exactly this reason (`daemon/services/decision/kill.py:49-53`, "read per consult must NOT be a synchronous DB read per consult … a sync DB read per consult would put a DB round-trip on the hot path and violate the house event-loop rule"). ⇒ a supersession reconcile that consults a DB-backed switch on every tick must follow the same cache+invalidate pattern (the watchdog's per-tick memoisation, `waiting_children_watchdog.py:1130-1152`, is the precedent) — otherwise it puts a DB round-trip on the tick path. — VERIFIED (Lane B).
13. **A stale line reference in the project blueprint itself.** The blueprint's revive carve-out is cited as `instance_messaging.py:2432`, but `daemon/services/instance_messaging.py:2425-2445` is a compaction/snapshot comment block; the actual A1 revival carve-out is at `:3235-3268` (the four revivable terminal statuses at `:3253-3258`). A lane that follows the blueprint's line number lands on unrelated code. — VERIFIED (Lane B).
14. **STALE SEAL ROW for `agents/leader/rule.md` at HEAD.** `tests/test_chart_image_delivery_e2e.py:1564` pins `6a225b9f0becdb9b135efcc5b5e42661f48676aba1b65189e2314343ce5ea09d`; the file's actual content-sha256 is `78eb31a64ad9df368a4504d02ca859046df8bac9d3306cdd8270881ef3dde35a`. The prompt-artifacts manifest (`agents/.prompt-artifacts.sha256`) matches the CURRENT bytes, so the manifest and the seal disagree — a live violation of the house "Together-or-HARD-RED" rule (`ephemeral-split/phase3-prompt-notes-handoff.md:152`). The gate `test_phase_d_does_not_modify_sealed_artifacts` (`tests/test_chart_image_delivery_e2e.py:1640`) has no `pytestmark`, so the default run collects it ⇒ expected to be RED at HEAD on that one row. — VERIFIED (Lane C).
15. **Stale census prose in the registry.** `daemon/tools/_tool_registry.py:479-485` claims *"That is EIGHTEEN pin files"* and enumerates them — but the grep re-derivation yields **19 pin test files** (`tests/unit/tools/test_room_registration.py` is NOT in the prose enumeration, although it pins both the exact set `:264` and the count `:271`). The prose itself warns that prose goes stale ("the prose is the artifact that gets copied forward, so a stale prose is a real defect", `:453-455`). — VERIFIED (Lane C).
16. **The POK row `prompt-assent-02-category-registration-seam` is STALE.** It says "15 grep-derived pin files 20->21"; the live numbers are **20 pin files / 24 privileged categories**. The row's own instruction ("Re-derive the registry census prose by grep") is correct, but a reader who copies "15" will under-pin. — VERIFIED (Lane C).
17. **Pathspec blind spot in the brief's own list.** `':(glob)daemon/sources/adapters/telegram/**'` matches NOTHING because the adapter is the FILE `daemon/sources/adapters/telegram.py`, not a directory. Any branch touching the Telegram adapter would be invisible to that pathspec ⇒ a real (if narrow) collision-detection gap for a chat-bound feature. — VERIFIED (Lane C).
18. **The "held uncommitted by lane `ce89f06a`" premise is STALE at HEAD for the two guideline artefacts** (assembler + Lane B, Q8.4 CONFLICT (ii)). `docs/guidelines/guideline-absent-config-neutral.md` and `tests/unit/test_guideline_absent_config_neutral_pins.py` are TRACKED, committed and clean at HEAD `8990fffde3db0cda96302e9b3ea10e87de84b6c3`. The ownership of the OTHER files the two lanes are said to hold remains unverifiable and is honoured. — VERIFIED.
19. **Two different counts exist for "the terminal-status vocabulary census"** (CONFLICT (i), Q1.0): the sibling A1 investigation's counting rule yields "5 shadow copies, 1 divergent, 1 hand-written"; this lane's rule yields "≥17 local copies". Both are correct under their own rule, and the shared knowledge base carries only one of them without saying which rule it uses. The fix is not a number — it is a **stated counting rule** attached to any count. — VERIFIED (assembler, from both lanes' evidence).
20. **Lane C's own script bug (recorded for transparency, no repo impact).** The first Q8 sweep aborted with exit 128 because a summary line appended to `q8_branches.txt` was read as a ref row; the per-ref sweep had already processed all 167 real refs (`out/q8_refs_processed.txt` = 167 real refs, 1 intentionally-ignored `diff_168.txt`).

---

## Open questions for the designer

> Merged from Lane A, Lane B, Lane C and the assembler. Each is a decision the investigation surfaces and cannot settle on its own.

1. **Is `superseded` a member of the canonical `TERMINAL_INSTANCE_STATUSES`?** Everything splits on this. If YES: the schedule/watch/child-report/MQ-boot-release paths close for free, but `tools/instance.py:1741` routes a send into the `enqueue-revive` lane and `child_reports.py:517-521`'s `_TERMINAL_REARM_STATUSES` becomes a resurrection trap unless the claim gate is extended first. If NO: the release paths stay open and a superseded instance keeps consuming triggers. — **Recommendation (Lane A): YES, with the claim gate extended in the same change** (and the `heartbeat_emit_stuck` disjunct gated — Defect #1).
2. **A new `InstanceStatus` enum member, or a `terminal_reason`/metadata marker?** The codebase has **both** vocabularies: `instances.status` (10 members, `daemon/repositories/instance/models.py:20-31`) and `terminal_reason` on the JobItem (`daemon/services/instance_lifecycle.py:2687`, `:2997`). A `terminal_reason="superseded"` on `status=terminated` would avoid every enum-totality red, but it **cannot** be distinguished from an ordinary termination by the ~17 status-set consumers — and those consumers are exactly the ones that decide "may I wake this instance?". (Lane B's framing of the same decision: a new `status` value vs a separate `superseded_by`/`superseded_at` column that leaves `status` alone and makes supersession a *predicate* rather than a *state* — the second is additive and survives the revive carve-out as an explicit refusal; the first is more legible to an operator but far more invasive.) **Decision needed before Q5's migration is designed.**
3. **Should a superseded instance be TERMINATED at all, or only "released"?** `terminate_instance` (`daemon/services/instance_lifecycle.py:2684`) cascades to children, cancels tasks, releases locks and closes MCP connections. But `TERMINATED` is already in the claim gate's exclusion list (`task/repository.py:4823`), so **a plain `terminate_instance` would already satisfy "no turn may start"** — the gap is only that TERMINATED is *revivable* (the four hardcoded 4-tuples). Would the design rather (a) terminate + make the terminal set non-revivable for chat-bound instances, or (b) introduce a distinct `superseded` status that is terminal-and-never-revivable?
4. **What is the durable record of the supersede decision?** The house pattern for a durable per-instance decision is an `instances.metadata` marker (cf. `question_pause_set.py:112 QUESTION_PAUSED_SET_METADATA_KEY`, `daemon/repositories/instance/repository.py:1247-1255` `question_paused`), not a status. Is `superseded` a status, a metadata marker, or both (status = the outcome, metadata = the `superseded_by` pointer to the successor)? `daemon/manager.py:10910-10917` shows the house precedent for a soft self-reference (`critical_notes.superseded_by_id`). **Note the token collision** (Q9.1): `superseded` is already reserved for the `job_continue` parent-supersede lane and already exists as `mission_records.status = 'superseded'`.
5. **Which lane owns the boot reconcile, and where does it sit?** The brief says a boot reconcile must heal a crash between steps. The existing boot order (Q1.1) puts the MQ reset (step 2) *before* the worker pool (step 3) and the auto-continue passes *after* it (steps 4–6) — so the auto-continue pass would resume a superseded instance before any new reconcile could reason about it. Does the new reconcile run *before* the worker pool (like the MQ reset) or *before* the auto-continue passes (like the boot-consistency reconciler)? Lane B's placement recommendation is "immediately after the BootConsistencyReconciler block (`daemon/api.py:4290-4315`) and the stale-pause block (`:4316-4350`), before the P4 engine block (`:4417`)" — but that placement is **after** the pool start, so it cannot prevent a claim in the window.
6. **Does the supersede release the *child* instances too?** `daemon/services/instance_lifecycle.py:3340` shows the terminate cascade `*(self.terminate_instance(cid, terminal_reason="aborted") for cid in descendant_ids)`. A chat-bound instance may own a subtree (workers, watchers). "Everything that could wake it is released" arguably includes the subtree — but the Emperor's cost complaint is about the *chat* instance's own background work.
7. **Which wake carriers must the reconcile release?** "release watch, trigger, schedule" names three carriers; the tree has several candidate sets (`daemon/services/watching_children_watchdog.py`, `daemon/repositories/dependency_bus/`, `daemon/services/scheduling_service.py`, the engine's own `engine_jobs` rows). Is the reconcile's scope "every registered engine job + every dependency watcher + every schedule row for the superseded instance", or narrower? The scope decision changes whether the reconcile needs a `dependency_bus` dependency (`DependencyRef`) in its engine spec.
8. **Kill-switch polarity when the switch is ABSENT.** Options A/B/C all resolve absent ⇒ ON (the design intent), which is a **Clause-1 exception** under `guideline-absent-config-neutral.md:17` and must be declared in that guideline's exception table (`§3`, `:79-83`). Is the Emperor willing to ratify a NEW row in the absent-resolution exception table (a shipped change to an existing canonical guideline — "Updated-when-the-feature-changes" re-opens it to draft, `README.md:139-142`), or should the supersession guideline carry its own exception statement instead?
9. **Engine-native vs dual-path.** `husk-recovery` is engine-NATIVE (no legacy loop — `daemon/api.py:4493-4494`); `orphan-watcher` is dual-path (legacy loop + engine executor, `daemon/api.py:4544-4568`). For supersession the legacy pattern does not exist yet, so engine-native is the clean answer — but that means the new lane's `kill_switch_key` is the ONLY switch in its family (`killswitch.py:98-110` treats an absent per-job key as "not killed", i.e. ON). Confirm that a supersession lane should have **no** `SERVICES_*_USE_ENGINE` flag (pure engine-native), which also avoids touching the pinned `CONTINUITY_JOBS` count of 12 (`tests/unit/services/test_engine_jobspec_registration.py:929`).
10. **Guideline scope.** The feature will likely need TWO artefacts (a doctrine guideline + the absent-config-neutral exception row) or ONE combined. Given the house's "LINK, DON'T DUPLICATE" and the per-file pin-register discipline, does the supersession guideline get its own self-checking pin test (`tests/unit/test_guideline_<slug>_pins.py`, registered in `.agents/tester/PACKS.md`), or does it ride on the existing absent-config-neutral pin suite?
11. **New privileged ari-only tool category, or ride `instance_read`?** A new category costs the full case-(b) diff (4 registry entries + ari meta tail + VOCABULARY bump + regenerated artefact + **20** pin files + a new mutation target + a new registration test) in ONE commit; `instance_read` is already a privileged category granted to ari (`agents/ari/meta.json:50`) with 5 tools — adding a 6th read tool there is case (a) and moves **no** pinned count. Which does the Emperor's commission imply?
12. **How is "no turn was started" asserted in a test?** Lane C found **NOT FOUND** a canonical fixture/fake for that assertion (Q7.3). The closest VERIFIED pattern is a *state* assertion on the queue/engine rather than a named fake. The negative-control matrix (Q1.x.3) needs a named, reusable assertion for "the target was NOT woken" — this lane should either name the existing idiom to copy or the feature should introduce one.
13. **What is the BINDING KEY?** (carried from the sibling A1 investigation, conflict C4 there — the brief's `(source, channel, user)` triple from `metadata.original_source` vs the code's `(source_id, external_user_id)` at `daemon/sources/registry.py:1254`, where `external_user_id` is CHANNEL-SCOPED for Discord/Slack/Telegram). The binding key determines the durable record and the "release" scope — it must be settled before Q5's schema is designed. See `01-investigation-turn-start-surfaces.md` §Q8 for the full statement of the conflict; this document does NOT pick a side.
14. **Does the boot reconcile also have to heal the *crash between the supersede decision and the release*?** The Emperor's design intent says "a boot reconcile heals a crash between steps". Which steps? (a) decision → status write; (b) status write → release of watchers/schedules; (c) release → queue-drain. Each has a different heal (a: re-derive from the durable record; b: re-run the release idempotently; c: drain or tombstone the queued messages). The healer census (Q1.2) shows the MQ boot reset (H7) is the only site that can re-enqueue a superseded instance's messages, and it runs BEFORE the worker pool — so (c) is the sharp edge.

---

---

## Appendix — method, source map, UNDECIDED items

### A.1 Method (as executed by the three lanes + the assembler)

| Step | What | Where |
|---|---|---|
| 1 | Three read-only investigator lanes were dispatched in parallel against the worktree `feature/chat-bound-instance-lifecycle` @ `8990fffde3db0cda96302e9b3ea10e87de84b6c3`. | Lane A `51c53e35-08a1-4a1e-a241-995751cd5aa7`, Lane B `b60681da-16b8-4ca1-b974-26aea6fa9366`, Lane C `8e96d694-0103-4d7d-bf1e-9552f6446f93` |
| 2 | Each lane wrote ONE findings file under `/tmp/a2-investigation/<lane>/findings.md` plus raw evidence under `/tmp/a2-investigation/<lane>/out/`; no repo write. | Lane scratch paths in the header block |
| 3 | The assembler re-read the eight load-bearing sites (§0.1) with `read_file` on absolute worktree paths and marked each confirmed / CORRECTED. | §0.1 |
| 4 | The assembler re-derived Lane C's branch→files map from the machine map `out/q8_branch_file_map.txt` (62 flagged branches; per-file counts 47/14/12/7/2/2/1) — to make Q8.1 complete rather than a selection. | `/tmp/a2-investigation/assemble/out/q8_branch_files.tsv` |
| 5 | The assembler wrote section part-files under `/tmp/a2-investigation/assemble/parts/` and concatenated them once into this deliverable. | `/tmp/a2-investigation/assemble/parts/` |
| 6 | Self-check: `wc -l` + `git status --short` prove this file is the only repo change. | Reported to the dispatcher in the final message |

### A.2 Source map — where each section's evidence came from

| Section | Primary lane | Corroborating / cross-reference |
|---|---|---|
| Q1 (healers, census, minimal property, `/new` defect) | Lane A | assembler re-reads of the claim gate, zombie scan, cascade terminate, revive write, canonical set; sibling doc `01-…` §Q3 for the lifecycle model |
| Q1.x (negative control) | Lane A | addendum (b); sibling doc `01-…` §Q2 for the full surface census |
| Q1.y (husk) | Lane A | addendum (c); Lane C §Q4.8 for the read-surface view of the same row |
| Q2 (central polling/event core) | Lane B | assembler re-read of `daemon/services/engine/registry.py:176` and `daemon/api.py:4474-4516`; Lane A §Q1.1 for the boot order |
| Q3 (config / kill switch) | Lane B | assembler re-read of `daemon/services/settings_service.py:949-966`; addendum (d) |
| Q4 (metrics / observability) | Lane C | addendum (c) for §Q4.8; sibling doc `01-…` §Q7.1 for the typed-refusal patterns to copy |
| Q5 (schema) | Lane B | assembler re-read of the additive-column migration; Lane A §Q1.0 for the status vocabularies |
| Q6 (tool registration + pin ceremony) | Lane C | addendum (d) for §Q6.0 |
| Q7 (test conventions) | Lane C | addendum (a) for §Q7.6.0; Lane B §Q3.6(b) for the kill-switch negative-control baseline |
| Q8 (ownership) | Lane C | dispatcher verification of the two guideline artefacts' tracked state (Q8.4) |
| Q9 (prior art) | Lane A | planning tree only — `explore()` timed out (see the header caveat) |
| Q10 (guideline debt) | Lane B | Q8.4 (the parenthetical answer) |

### A.3 UNDECIDED items — with their probes

| # | Undecided | Probe required to settle it | Owner |
|---|---|---|---|
| U1 | **W11 — HTTP `POST /messages`** — **CLOSED (VERIFIED by the assembler's re-read):** `daemon/routers/messages.py:729-735` documents "NORMAL PATH: IDLE / terminal → existing enqueue_message" and that IDLE / WAITING / QUEUED / COMPLETED / ERROR / FAILED / TERMINATED all fall through to it — there is NO status whitelist, so a future `superseded` row also enqueues. **Kept as a design consequence:** the HTTP route must refuse a superseded target explicitly. | (closed — no probe outstanding) | — |
| U2 | **Cell 26 sub-question** — whether the husk lane's REDISPATCH of a `schedule-fire` husk could reach a *superseded* instance (Lane A §Q1.x.3). | Trace `daemon/services/husk_recovery.py:1591` (the redispatch arm) to its enqueue target; check whether a superseded row could ever satisfy the redispatch precondition. | Lane A |
| U3 | **Whether the husk `797c93b3-cab3-47c4-b251-6f9dc0395d87` is shielded from the zombie scan** by a witnessing `queued` JobItem on a non-defer lane (Lane A §Q1.y.2). | A read-only count of `job_queue_items` rows with `instance_id = '797c93b3-cab3-47c4-b251-6f9dc0395d87'`, `deleted_at IS NULL`, `admission_state IN ('queued','active')`, joined to `job_queues.queue_type` — **requires DB access, which this investigation did not have**; it stays a probe, not a fact. | Operator / designer (DB read only) |
| U4 | **Whether the scheduled-fire supervisor would re-drive a stale fire against a never-dispatched husk** (Lane A §Q1.y.3). | Read the supervisor's candidate SQL in `daemon/services/scheduled_fire_supervisor.py` and check whether the husk's schedule row is `stale`/redrive-eligible. | Lane A |
| U5 | **Whether a chat-created instance is ever minted with a `dispatch_intent` stamp** (Lane A §Q1.y.4 — this decides whether the dispatch-intent stamp can separate a chat instance from a husk). | Read `daemon/sources/registry.py:1328` (`dispatch_intent=_mint_intent`) and the `_mint_intent` construction to see what kind a chat ingress stamps. | Lane A |
| U6 | **The `daemon/routers/messages.py` / `daemon/repositories/project/repository.py:1431-1436` divergence** — the latter is a hand-written **non-terminal** set (RUNNING/PAUSED/QUEUED/WAITING_CHILDREN) that omits `idle` and `waiting`; whether a `superseded` row must be added to it (it is a liveness set, so probably NOT) is a designer call. | Decide the polarity of each local set before adding the new status; the assembler re-read the set at `daemon/repositories/project/repository.py:1431-1436` (VERIFIED). | Designer |
| U7 | **The terminal-vocabulary census count** (CONFLICT (i)) — the operationally relevant number depends on the counting rule. | Adopt ONE counting rule and state it next to the count; the union of both rules' rows is the set of sites that must classify `superseded`. | Designer |
| U8 | **The "held uncommitted" premise for the two guideline artefacts** (CONFLICT (ii)) — settled for THIS worktree (stale), but the other lanes' holdings remain unverifiable. | A read-only `git status --porcelain` in each holder's own worktree (NOT performed here — the fence forbids entering another worktree). | Holder lanes |
| U9 | **Prompt-artifact baseline row count, migration-file count, and the current prompt-artifact row count** — Lane C explicitly did NOT measure them ("NOT MEASURED by me"). | `grep -c "" agents/.prompt-artifacts.sha256` and a directory listing of `daemon/migrations/versions/` at stage time. | Stage-time re-measure |

### A.4 Raw unmerged-branch list — `git branch -a --no-merged origin/latest` (167 refs)

VERBATIM from Lane C's `out/q8_branches_raw.txt` (raw `git branch -a --no-merged` output; 168 lines including the trailing `origin/HEAD` pointer line). **No fetch was performed** — these refs reflect the last fetch only.

```
  artifacts/review-2026-12-02
  backup/pack-coverage-pre-rebase-20261126
  backup/scripts-pin-c1a179234
  chore/packs-f11-pin-registration
  docs/decision-module-usage-guide
  evidence/v0305-tester-results
  evidence/v0306-tester-delta
+ feature/ari-managing-empyrea
  feature/central-maintenance-system
+ feature/credential-guard
+ feature/credential-guard-curated
+ feature/credential-guard-raw
  feature/decision-module-brief
  feature/designer-agent-design
+ feature/disk-floor-gate
  feature/gate-addendum-c
  feature/gate-instruments
  feature/gate-integrity
  feature/gate-semantics
  feature/group-chat-release
+ feature/invoke-frame-guard
+ feature/invoke-frame-guard-ifg-guard
+ feature/invoke-frame-guard-ifg-guard-r2
  feature/journal-retention
+ feature/lane-completion-cleanup
  feature/launcher-portability
  feature/launcher-retention
+ feature/learning-engine
+ feature/live-views-standalone-public-surface
  feature/never-claimed-detector
  feature/never-claimed-diagnostic
+ feature/never-claimed-frozen-detector
  feature/never-claimed-sweep
  feature/option-b
  feature/pg-mem-8gb-reference-profile
+ feature/pointer-alias-remedy-path
  feature/seam-test
  feature/self-restart-drill-fixes
+ feature/sfw-pp1-rail-fix
  feature/skill-capture-gates
+ feature/skill-delivery-truth
+ feature/skill-injection-servable-diagnosis
  feature/snapshot-guardrails
+ feature/snapshot-repair-lane
  feature/soak-gate-mcp-warmup
+ feature/stage-gate-instruments
+ feature/v0.32.36-option-b
+ feature/v3236-item2-pok-gate
+ feature/v3236-item4-preflight
  feature/video-mock
  feature/video-mock-data
  feature/video-mock-docs
  feature/video-mock-prompts
  feature/video-mock-room
  fix/blueprint-lease-release
  fix/boot-purge-predicate-failclosed
+ fix/boot-recovery-stranded-lanes
+ fix/corrective-gen-max-plus-one
+ fix/interactive-qa-write-fence-fail-closed
  fix/launcher-crash-budget-reset
+ fix/nc-detector-window
+ fix/nc-packs-disclosure
+ fix/nc-sweep-announce
  fix/never-started-detector-anomaly-truncation
+ fix/pool-probe-alive-count
+ fix/ram-guard-fleet-reservation
+ fix/stall-empty-assistant-content
  fix/sync-subagent-starvation-phase1
  fix/test-harness-env-continuation-leak
  merge/v02817
+ mod/disk-levers-maintainer-disk-skill
+ mod/disk-levers-pytest-stale-lock
+ optb-compose
  plan/agent-snapshot
+ release/v0.32.11
+ release/v0.32.16
  release/v0.32.37
  safety/stall-empty-assistant-content
  sonic/compact-fresh-swap
  sonic/culprit2-resid/hoist-b
  sonic/culprit2-residual
+ sonic/dfg-detector
+ sonic/dfg-docs
+ sonic/dfg-docs-r2
+ sonic/dfg-docs-r3
+ sonic/dfg-gate
+ sonic/dfg-gate-r2
+ sonic/dfg-packs
+ sonic/disk-levers-stage
+ sonic/fix1-ens-db-returning
+ sonic/fix2-disk-cleanup-docs
  sonic/kg1-tester-pack
+ sonic/lcr-core
+ sonic/lcr-dryrun
+ sonic/lcr-hook
+ sonic/pbt-relbump
  sonic/pok-cap-1024
  sonic/pok-cap-rider
+ sonic/pok-gate-fallback-m1
+ sonic/pok-gate-fallback-m2
+ sonic/pok-gate-heuristic-fallback
+ sonic/pok-gate-judge-cap
+ sonic/pok-gate-judge-cap-m1
+ sonic/pok-gate-judge-cap-m2
+ sonic/preflight-hook-instrument
+ sonic/retention-core
+ sonic/retention-grammar
+ sonic/retention-pack
+ sonic/retention-supersession-proof
+ sonic/sched-metric-metrics
+ sonic/tester-bash-refusal-typed-hint
+ sonic/v1record-artifacts
+ sonic/v1record-leader
+ sonic/v1record-pack
+ sonic/v1record-records
+ sonic/v1record-remediation
+ sonic/v1record-spec
+ sonic/v1record-spec11
  sonic/wi-a5ec5b3e/script-hunt
  sweep/tester-v0313-staged-verification
  tester/blueprint-lease-release-full-regression
  tester/evidence-v0261-staged-verification
  tester/gate-46f62eac6-report
  tester/packs-count-restamp-fgdh
  tester/rogue-containment-rg2-evidence
  tester/v0270-staged-verification
  tester/v0283-staged-verification
  tester/wedge-capture-verification
  wip/stage-v0.32.11-credential-hygiene
  wip/stage-v0.32.12-credential-hygiene
  wip/stage-v0.32.13-credential-hygiene
  wip/stage-v0.32.14-credential-hygiene
  wip/stage-v0.32.15-credential-hygiene
  remotes/origin/artifacts/review-2026-12-02
  remotes/origin/docs/tester-cpu-l1-pins
  remotes/origin/feature/central-maintenance-system
  remotes/origin/feature/designer-agent-design
  remotes/origin/feature/done-marker
  remotes/origin/feature/group-chat-release
  remotes/origin/feature/job-drawer-top-buttons
  remotes/origin/feature/langgraph-checkpoint-perf
  remotes/origin/feature/learning-engine
  remotes/origin/feature/live-views-standalone-public-surface
  remotes/origin/feature/llm-retry-resilience
  remotes/origin/feature/pg-mem-8gb-reference-profile
  remotes/origin/feature/project-history
  remotes/origin/feature/resource-cost-control
  remotes/origin/feature/schedule-review-improve
  remotes/origin/feature/snapshot-guardrails
  remotes/origin/feature/soak-gate-mcp-warmup
  remotes/origin/fix/artifact-ram-gate-final-tip
  remotes/origin/fix/blueprint-lease-release
  remotes/origin/fix/boot-purge-predicate-failclosed
  remotes/origin/fix/instance-recency-truth
  remotes/origin/fix/launcher-crash-budget-reset
  remotes/origin/fix/never-started-detector-anomaly-truncation
  remotes/origin/plan/agent-snapshot
  remotes/origin/plan/maintenancer-agent
  remotes/origin/sonic/kg1-stage-record
  remotes/origin/sonic/v1record-remediation
  remotes/origin/test/test-pack-20260407015139
  remotes/origin/tester/blueprint-lease-release-full-regression
  remotes/origin/tester/dbpool-functional-gate
  remotes/origin/tester/packs-count-restamp-fgdh
  remotes/origin/tester/v0270-staged-verification
  remotes/origin/tester/v0283-staged-verification
  remotes/origin/tester/wedge-capture-verification
raw count: 167
```

**END OF RAW LIST.** Per-file branch counts at HEAD (Lane C, `out/q8_file_branch_counts.txt`): `.agents/tester/PACKS.md` 47 · `daemon/manager.py` 14 · `daemon/api.py` 12 · `daemon/config.py` 9 · `daemon/services/instance_messaging.py` 2 · `daemon/services/instance_lifecycle.py` 2 · `daemon/tools/instance.py` 1 · **every other pathspec entry 0**.

### A.5 Assembler self-check (run before delivery)

- Every heading `Q1 … Q10` is present, in order, followed by "Defects found en route", "Open questions for the designer", and this Appendix. — checked programmatically.
- No 8-character instance-id prefix appears: the file was grepped for the full UUIDs `797c93b3-cab3-47c4-b251-6f9dc0395d87`, `51c53e35-08a1-4a1e-a241-995751cd5aa7`, `b60681da-16b8-4ca1-b974-26aea6fa9366`, `8e96d694-0103-4d7d-bf1e-9552f6446f93`, `55a70eb5-d619-4732-8aee-c8105016ab5d` and for truncated forms of each. — checked programmatically.
- No citation points at `/home/nea/ensemble-src` (the stale checkout). — checked programmatically.
- Addendum items (a)–(e) each have a named home: (a) Q7.6.0 + Q7.6 step 0; (b) Q1.x; (c) Q1.y + Q4.8; (d) Q3 lead block + Q6.0; (e) throughout (A.5 grep).
- The only repo write is this file (`git status --short` → one untracked planning directory entry, which also holds the sibling lane's `01-investigation-turn-start-surfaces.md`).

---

## Addendum — Design Refinement #2 (binding)

> SUPERSEDED IN PART by the ruling update of 23:10Z — see "Addendum B" below: clauses (a), (b) and (d) no longer apply.

> **Provenance:** Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`), sub-investigation R2, appended by the assembler (`55a70eb5-d619-4732-8aee-c8105016ab5d`) as an ADDENDUM — the main body above is byte-unchanged (a verifier is reading it; line numbers must not shift). Worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, HEAD `8990fffde3db0cda96302e9b3ea10e87de84b6c3` (unchanged from the first pass). Tool path: bash primary (one `ram_limit_exceeded` refusal earlier, recovered) + `proc_run` fallback; `grep_files`/`glob_files` remain fenced to the stale main checkout. Writes: only `/tmp/a2-investigation/{C,assemble}/`. **NO worktree created; NO DB; NO instance touched — `797c93b3-cab3-47c4-b251-6f9dc0395d87` stayed READ-ONLY (referenced by UUID only, never queried).**

**Binding substance (verbatim, from the front door):**
> "`/new` supersedes exactly ONE instance — the binding's CURRENT instance, read from the binding's own mapping. A non-current chat-origin instance kept alive by recurring schedules is a STANDING-DUTY session that `/new` neither supersedes nor releases, shown in the read surface WITH its arms (label · cadence · next fire). Retiring one is an explicit, audited act on the protected-target path (dry-run by default). A non-current chat-origin instance with no recurring schedule is a LEGACY ZOMBIE (one-time dry-run cleanup census). A deferred schedule delivery pending on a superseded instance must be released together with its bookkeeping. The read surface therefore tells FIVE classes apart: current · superseded · standing-duty · legacy zombie · husk."

### A.1 — Q4 delta: the FIVE-class read surface

> CORRECTION (00:15Z): arm ownership cannot be read from the agent-facing schedule listing at all — see Addendum C §C.9.

#### A.1.1 Signals per class TODAY

**THE BINDING TABLE (the "binding's own mapping") — VERIFIED:**
`daemon/repositories/source/models.py:138 class InstanceMapping(SQLModel, table=True)` / `__tablename__ = "instance_mappings"`; the unique constraint at `:143-148` is `UniqueConstraint("source_id", "external_user_id", name="uq_instance_mappings_source_user")`. Columns (`:151-165`): `mapping_id`, `source_id` (FK `source_configs.source_id`, indexed), `external_user_id` (indexed), `agent_instance_id` (indexed), `agent_id`, `agent_dir`, `mapping_metadata` (JSONB), `last_message_at`, `created_at`; `to_dict()` at `:167-178` emits all of them under the key `"metadata"` for the JSONB blob.
- **Read site (the binding read)**: `daemon/sources/mapper.py:296 InstanceMapper.get_mapping(self, source_id, external_user_id)` → `self.source_repo.get_instance_mapping(source_id, external_user_id)` at `:310`; returns `external_user_id` (`:315`) and **`agent_instance_id` (`:316`)**.
- **The current-instance resolution**: `daemon/sources/mapper.py:360 async def get_or_create_instance(...)` — docstring `:373-375`: *"returns the existing agent_instance_id. If not found, spawns a new"*. The mapper's existence guard is `_mapping_instance_exists` (`:248`), reading `mapping.get("agent_instance_id")` at `:267`.
- ⇒ **"current" = the `instance_mappings` row for the binding whose `agent_instance_id` is this instance.** A `/new` that rewrites that row (or supersedes the instance it points at) is the supersede act. **INFERRED** (the supersede write itself is proposed; no such writer exists today — NOT FOUND).

**Class-by-class (VERIFIED unless marked):**

| Class | Signals that exist TODAY | Where |
|---|---|---|
| **current** | the binding mapping's `agent_instance_id` points at this instance (`instance_mappings.agent_instance_id`, indexed) | `daemon/repositories/source/models.py:153` (column), read `daemon/sources/mapper.py:296-317`; REST surface `daemon/routers/mappings.py:33 list_mappings` (emits `external_user_id` + `agent_instance_id` at `:55-56`), router included at `daemon/api.py:7773` (`mappings_router` → `/api/sources/{id}/mappings`) |
| **superseded** | **NOTHING.** No `InstanceStatus` member (`daemon/repositories/instance/models.py:20-31` — 10 values, exhaustive), no column on `instances` (`:51-88`), no `instances.metadata` key, no observer-channel kind (`daemon/services/observer_channel/writer.py:148-153` — 4 kinds), no mission/commission projection for instances (the only `superseded` semantic in the house is the COMMISSION one — `daemon/services/mission_record_service.py:1065-1075 supersede_commission` → `CommissionState.SUPERSEDED`), no board row | NOT FOUND across `daemon/` for a supersession field on the instance path |
| **standing-duty** (recurring arms) — **⚠ the signal is CORRECTED in A.1.1b: it must NOT read the row's `recurrence`; use "an ARMED arm bound to this instance" (S1–S3), not "recurrence=recurring"** | the SCHEDULE row is the arm record: `source_configs` (`daemon/repositories/source/models.py:99 class SourceConfig`) — `name` (**the LABEL**), `config` (JSONB: recurrence / cron_expression / local_time / timezone / creator_instance_id / deferral bookkeeping), `enabled`, `status`, `autostart`. The **PINNED INSTANCE** of a recurring arm = the `instance_mappings` row keyed by `(source_id, external_user_id == source_id)` — resolved READ-ONLY at `daemon/sources/adapters/scheduler.py:3031 _resolve_deferrable_target()` (`:3041` only under `SchedulerInstanceMode.REUSE_INSTANCE`; `:3046-3048 get_instance_mapping(self.source_id, self.source_id)`; `:3055 agent_instance_id`). The **CADENCE** + **NEXT FIRE** are projected by the scheduling service: `daemon/services/scheduling_service.py:218 class ScheduleDetail` — `label` `:220`, `recurrence` `:222` (`once \| daily \| weekly \| cron \| "weekly (windowed)"`; the vocabulary constants `_RECURRENCE_CRON` at `:121`), `local_time` `:223`, `timezone` `:224`, `weekday` `:225`, `cron_expression` `:226`, `instance_mode` `:227`, **`next_run_at_local` `:228` / `next_run_at_utc` `:229`**, `last_run_at` `:232`, `cancelled_at` `:233`, `enabled` `:254`, **`armed` `:257`** (*"Derived armed flag: `enabled` is True AND `status` not in {cancelled, stopped}. A disarmed row renders NO next-fire."*). The creator instance is persisted in the schedule's config JSONB: `daemon/services/scheduling_service.py:1180 config_json["creator_instance_id"] = caller_instance_id` (REST-created rows carry none — `:1178` B1). The `instance_mode` fork: `daemon/sources/adapters/scheduler.py:503` (read), `:526-531` (resolution), `:1490` and `:3040` (the non-reuse branch spawns a FRESH instance per fire) | as cited |
| **legacy zombie** (non-current + chat-origin + NO recurring schedule) | "chat-origin" TODAY is provable from three facts: (i) `instances.instance_metadata["source_type"]` (the platform tag; the chat-root predicate reads it — `daemon/tools/instance.py:3483 CHAT_SOURCE_TYPES_FOR_ROOT = frozenset(CHAT_SOURCE_TYPES)`, `:3486 _is_user_facing_root(*, parent_id, source_type)`, fail-closed on BOTH halves: *"a non-root (any non-empty `parent_id`) is never a user-facing root … a missing or unknown `source_type` is never a user-facing root"*, `:3503-3514`); (ii) `instances.instance_metadata["original_source"]` — the write-once chat-origin stamp (`daemon/services/instance_messaging.py:4846-4863`: the write is skipped when a value already exists — `:4846 current = instance_meta.instance_metadata.get("original_source")`, `:4855` *"original_source already set: instance=…, skipping source=…"*); (iii) the binding row in `instance_mappings` for a CHAT source_id (discord/telegram/slack) with an `external_user_id` that is the chat key. "No recurring schedule" = **NO `source_configs` row whose `config["creator_instance_id"] == this instance` AND whose `recurrence` is recurring** — the creator key is the instance→schedule link (`scheduling_service.py:1180`) | as cited |
| **husk** (never dispatched) | the dispatch-intent stamp `instances.metadata["dispatch_intent"]` (`daemon/services/dispatch_intent.py:38 DISPATCH_INTENT_KEY`; kinds `:42-44`; reasons `:45-62`; stamp body `:81-89`) + six ABSENCE legs (no task / job item / message / child / pending question / pause marker) + no activity beyond the spawn stamp (`last_activity_at` null or inside `SPAWN_STAMP_WINDOW_SECONDS`) + age > `DEFAULT_HUSK_MIN_AGE_SECONDS` | `daemon/tools/instance_read.py:157` (`86_400`), `:218` (`60`), detector contract `:1284-1298`, gate `:1738-1771`, row shape `:1474-1488`, evidence legs `:1551-1623` |

**The class-discriminator that does NOT exist and must be proposed (INFERRED — reason: the husk class is defined by ABSENCE (six missing things + a spawn-window activity stamp), so absence cannot separate "never dispatched" from "dispatched then superseded"; and a superseded instance that DID work is excluded from the husk class only incidentally, by its `last_activity_at` and its work rows):**
- a **durable positive binding record**: `superseded_by` + `superseded_at` + the binding key, on the instance row (new columns) or in `instances.metadata` (zero-migration; the precedent is `watchover_enabled`/`watchover_context` read at `daemon/routers/instances.py:760-762`).
- **INFERRED**: the husk predicate MUST gain an explicit supersede exclusion, or a superseded-but-never-dispatched row is reported as a husk (false positive) and counted in `total_flagged` (`daemon/tools/instance_read.py:1241`); the exclusion arm lives beside the by-design arm at `daemon/tools/instance_read.py:1834-1835` (`if by_design != "none":` ⇒ excluded) and the candidate assembly at `:2245`, `:2260`, `:2362`.

#### A.1.1b CORRECTION — the STANDING-DUTY signal must NOT read the row's `recurrence` (A1 cross-lane fact, VERIFIED in THIS worktree)

**A1's cross-lane fact (binding context, from the sibling A1 investigation):** *"hourly disk-watch arm is recurrence=once SELF-RE-ARMING one-shot — recurring cannot be read off the row's recurrence field, so standing-duty vs legacy-zombie cannot be inferred from recurrence alone"* (recorded by A1 as an OPEN designer decision). A1's scratch file `/tmp/a1-investigation/part5-refinement2.md` is **NOT PRESENT on this host** (VERIFIED by `ls` — no such file), so everything below is cited from THIS worktree; where the section leans on A1's note itself it is tagged INFERRED.

**The fact is VERIFIED IN THIS WORKTREE, at two independent code sites (VERIFIED; both re-read by the assembler: confirmed):**
1. `daemon/services/scheduling_service.py:578-585` — verbatim (**re-read by assembler: confirmed** — the comment block spans `:578-583` and the constant is `:584`):
   > "#: The EFFECTIVE recurrence label rendered for a chain-mode (windowed) row.  A chain row STORES ``recurrence="once"`` (its ``run_at`` is rewritten at each fire by the adapter's re-arm), so echoing the stored value told the operator "once" about a self-rescheduling weekly task.  The derivation is READ-SIDE ONLY — the stored value is never rewritten and no row is migrated."
   > `DERIVED_CHAIN_RECURRENCE = "weekly (windowed)"`
2. `daemon/services/scheduling_service.py:977-982` — verbatim (**re-read by assembler: confirmed**): *"The EFFECTIVE recurrence is DERIVED, never echoed raw: a chain-mode (windowed) row STORES ``recurrence="once"`` (its ``run_at`` is rewritten at each fire), so echoing the stored value told the operator "once" about a self-rescheduling weekly task.  The derivation is READ-SIDE ONLY — the stored value is never rewritten and no row is migrated."*
3. The re-arm itself is an ADAPTER method: `daemon/sources/adapters/scheduler.py:1143 async def _rearm_chain_row(self) -> str:` (**re-read by assembler: confirmed** — "Rewrite the chain row's ``run_at`` for the next week"; a READ-MODIFY-WRITE of the COMPLETE config), called at `:1109`, delegating to `daemon.repositories.source.maintenance_seed.refresh_chain_keys` (imported `:149`; the extraction note at `:108-111`: *"the chain re-arm is ONE method (`_rearm_chain_row`) plus its marker"*).
4. The engine's recurrence families: `daemon/services/scheduling_service.py:118-122 _RECURRENCE_ONCE = "once"`, `_RECURRENCES = (once, daily, weekly, cron)`; the self-alarm engine mirrors them at `daemon/services/self_alarm_service.py:82-83 FAMILY_ONCE = "once"` with `is_recurring` at `:154-156` and `:187-189` (`return self.recurrence != FAMILY_ONCE`). **There is NO interval recurrence**: `daemon/services/self_alarm_service.py:260` *"Rejected: `every 1h` (the engine has no interval recurrence) …"* and `:277` *"interval recurrence ('every ...') is not supported …"* ⇒ an "hourly" arm must be a `cron` row (or a `once`-family row that the adapter re-arms).

**⇒ REVISED STANDING-DUTY DEFINITION (the observable facts that CAN identify a standing duty TODAY — VERIFIED):**
A standing-duty session is a **non-current, chat-origin instance that has ≥1 LIVE ARM bound to it**, where an arm is identified by the facts below — **NOT by the arm's `recurrence` field**:
- **(S1) THE ARM EXISTS AND IS ARMED** — a `source_configs` row (`daemon/repositories/source/models.py:99-119`) with `enabled=True` and `status not in {cancelled, stopped}` ⇒ the projected `armed` flag (`daemon/services/scheduling_service.py:257` — *"Derived armed flag: `enabled` is True AND `status` not in {cancelled, stopped}. A disarmed row renders NO next-fire."*) — plus a **next fire** (`next_run_at_utc`/`next_run_at_local`, `:228-229`, computed by `row_next_run` at `:991-995`).
- **(S2) THE ARM IS BOUND TO THIS INSTANCE** — two independent carriers:
  - **(S2a) THE CLEANEST SIGNAL (VERIFIED): `instance_mappings.mapping_metadata["bound_to_caller"] == True`** — the self-alarm tool CREATES that mapping row when a schedule is armed: `daemon/tools/self_alarm.py:969-982` — `create_instance_mapping(source_id=source_id, external_user_id=source_id, agent_instance_id=caller_instance_id, …, metadata={"source": "self_alarm", "bound_to_caller": True, "caller_instance_id": caller_instance_id})` (**re-read by assembler: confirmed** — the metadata dict spans `:977-981` with `"bound_to_caller": True` at `:979`), with the comment at `:970-972`: *"The adapter looks the mapping up with external_user_id == source_id — the scheduler source uses its own id as the external user id."* The adapter's lookup is `daemon/sources/adapters/scheduler.py:3046-3048` (`get_instance_mapping(self.source_id, self.source_id)`) → `:3055 agent_instance_id`.
  - **(S2b) the creator key** — `source_configs.config["creator_instance_id"]` (written `daemon/services/scheduling_service.py:1180`; read by the notifier `daemon/services/schedule_fire_notify.py:81`, `:94`).
- **(S3) THE ARM RE-ARMS ITSELF (the chain marker)** — the config JSONB's `chain` block: `daemon/services/scheduling_service.py:593-601 _chain_block(config)` (returns the row's `chain` dict, `None` for a missing/empty/non-dict chain) and the adapter's twin at `daemon/sources/adapters/scheduler.py:801` (`chain = scheduler_config.get("chain")`). The window the chain carries: `daemon/services/scheduling_service.py:211-216` (`start`, `end`, `weekday`, `timezone` — the `ScheduleWindow`).

**WHAT CANNOT be inferred today (the gap, VERIFIED):**
- Whether a `once`-family arm is a **genuinely one-shot** (fire once, then done) or a **self-re-arming** arm. A `recurrence="once"` row WITHOUT a `chain` block is byte-identical in the recurrence field to a self-rescheduling one; the house's own fix for the windowed case is a **read-side derivation** (`DERIVED_CHAIN_RECURRENCE`, `daemon/services/scheduling_service.py:585`), not a stored truth — and that derivation is keyed on the `chain` block, which only the **windowed** family has. ⇒ **INFERRED: a self-re-arming arm WITHOUT a window (e.g. an hourly disk-watch expressed as a `once` row the adapter re-arms) is NOT distinguishable today from a true one-shot.** ⇒ **the standing-duty vs legacy-zombie distinction CANNOT be settled by the recurrence field.**
- **⇒ CONSEQUENCE FOR THE FIVE-CLASS TABLE (the correction applied):** the class derivation must be **arm-presence-based** ("is there ≥1 armed arm bound to this instance?"), with the cadence rendered from the DERIVED recurrence (`ScheduleDetail.recurrence`, `:222`) — never from the stored `recurrence` — and the legacy-zombie class defined as **"chat-origin ∧ not-current ∧ NO armed arm bound to this instance"** (arm-absence, not recurrence-absence). **INFERRED**: with this definition, a self-re-arming one-shot lands in STANDING-DUTY (it has an armed, bound arm) — the intent of the Emperor's "kept alive by recurring schedules" clause — while a true one-shot that already fired and is disarmed/cancelled lands in LEGACY-ZOMBIE (no armed arm).

**OPEN DESIGNER QUESTION (flagged, with anchors):** *"How does the read surface decide STANDING-DUTY vs LEGACY-ZOMBIE when an arm's `recurrence` field lies?"* — the anchors are `daemon/services/scheduling_service.py:578-585` (the stored-vs-derived divergence), `daemon/services/scheduling_service.py:593-601` + `daemon/sources/adapters/scheduler.py:801` (the chain marker — the only in-row self-re-arm evidence), `daemon/sources/adapters/scheduler.py:1143` (`_rearm_chain_row` — the re-arm write) and `daemon/services/self_alarm_service.py:260`/`:277` (no interval recurrence ⇒ "hourly" is a cron or a re-armed once). **INFERRED**: a robust answer needs the self-re-arm marker to become a FIRST-CLASS persisted fact (e.g. `config["_rearms"]` or an explicit `self_rearming` flag), because today it is only a behaviour of the adapter — A1's own open item, now anchored to code.

#### A.1.1c Sibling-doc cross-references (read-only; filenames only, nothing modified)

- `01-investigation-turn-start-surfaces.md` — the turn-start surface census (sibling A1).
- `02-investigation-chat-binding-and-wake-sources.md` — **owns "chat binding and wake sources"** (sibling A1). **The R2.1 "current" signal is NOT a duplicate: doc 02 owns WHERE the binding's CURRENT instance is read; the R2.1 requirement is WHAT the read surface must render.** Complementary code anchors (VERIFIED independently by Lane C): doc 02 cites the resolver `daemon/repositories/source/repository.py:get_instance_mapping:1282-1293` consumed at `daemon/sources/mapper.py:408`; Lane C cites the mapper-side accessor `daemon/sources/mapper.py:296 get_mapping(...)` → `:310 get_instance_mapping(source_id, external_user_id)` → `:316 agent_instance_id` (the same read, one layer up). Doc 02 also records the `/new` WRITE site — `daemon/sources/registry.py:1254-1258` (the branch deletes exactly that mapping row before re-pointing the key) — which Lane C had NOT found and which is the write half of the read-side signal.
- `03-investigation-healers-conventions-ownership.md` — the assembler doc (main body written; this R2 section is its addendum).
- **Scope discipline (VERIFIED)**: nothing in `.agents/shared/planning/chat-bound-instance-lifecycle/` was read into a write path or modified by Lane C; the directory listing was read once (`ls -la`).

#### A.1.2 WHERE the per-instance read surfaces actually live (and the daemon/api.py question)

**VERIFIED — every router is a MODULE under `daemon/routers/`, included into `api_router` inside `daemon/api.py` (there is NO route defined in `daemon/api.py` itself for these):**

| Surface | Router module | Include site in `daemon/api.py` | Serializer / projection |
|---|---|---|---|
| instance detail API | `daemon/routers/instances.py` — `:724 get_instance` (`@router.get("/{instance_id}", response_model=InstanceInfo, …)`), list at `:486` | `daemon/api.py:7770 api_router.include_router(instances_router)  # /api/instances` (**re-read by assembler: confirmed**) | the explicit field map `daemon/routers/instances.py:746-772` (`return InstanceInfo(` opens at `:746`; the per-field lines are `:747-771` — **re-read by assembler: confirmed**) → DTO `daemon/models/instance.py:36 class InstanceInfo(BaseModel)` |
| instance messages | `daemon/routers/messages.py` | `daemon/api.py:7771` | — |
| **bindings (the mapping REST)** | `daemon/routers/mappings.py` — `:33 list_mappings` (`GET /{source_id}/mappings`), `:67 create_mapping`, `:183 delete_mapping` | `daemon/api.py:7773 # /api/sources/{id}/mappings` (**re-read by assembler: confirmed**) | `:55-56` emits `external_user_id` + `agent_instance_id`; `:101 mapping_id = f"{source_id}:{external_user_id}"` |
| **schedules (the arms REST)** | `daemon/routers/schedules.py` | `daemon/api.py:7774 # /api/schedules` (**re-read by assembler: confirmed**) | `daemon/services/scheduling_service.py:218 ScheduleDetail` / `:266 ScheduleListItem` |
| missions | `daemon/routers/missions.py` — `:206 list_missions` (route), `:298` (second GET) | `daemon/api.py:7778 # /api/missions` (**re-read by assembler: confirmed**) | `daemon/tools/missions.py:841 list_missions` tool + `_mission_summary_dict`; liveness from `daemon/services/work_status.py _STATUS_CANONICAL_MAP` (imported `daemon/services/mission_resolver.py:102`) |
| **instance_read tool family** (census + deep detail + the husk classifier) | **NO router** — tool family only: `daemon/tools/instance_read.py` (`instance_list` `:754`, `instance_get` `:978`, plus `:1208` / `:1330` / `:1416`) | **NO api.py touch at all** — the tools are constructed in-process: factory `daemon/tools/instance_read.py:723 create_instance_read_tools(...)`, called from `daemon/tools/instance.py:7129` inside `create_instance_tools` | `instance_get` body `daemon/tools/instance_read.py:978-1030` (`info = row.to_dict()` at `:1007`, then children/descendants/ancestors); the husk detector payload `daemon/tools/instance_read.py:1240-1258` + row shape `_flagged_row` `:1474-1488` |
| board | `daemon/tools/board_tools.py` (4 tools) + `daemon/tools/board_link.py` | no router for the tools | `daemon/services/board_service.py BoardService` — durable GLOBAL work items, NOT an instance registry (`daemon/tools/board_tools.py:36-38`) |

**THE BINDING QUESTION — can the five classes ride WITHOUT touching `daemon/api.py`? ANSWER: YES (VERIFIED).**
- **Carrier A (RECOMMENDED, zero api.py): the `instance_read` tool family.** The five classes are a per-instance READ; `instance_read` already owns the census (`instance_list`), the deep detail (`instance_get`) and the husk classifier (`instance_health`). Adding a `class` (+ its fields) to those payloads touches **only** `daemon/tools/instance_read.py` — **no router, no DTO, no `daemon/api.py`**. The family is privileged (category `instance_read`) and held by `agents/ari/meta.json` + `agents/maintenancer/meta.json` (VERIFIED: exactly 2 holders).
- **Carrier B (zero api.py, one extra file): the API route.** The instances router is ALREADY included (`daemon/api.py:7770`); adding fields to `InstanceInfo` (`daemon/models/instance.py:36`) + the field map (`daemon/routers/instances.py:746-772`) touches **`daemon/routers/instances.py` + `daemon/models/instance.py` only — `daemon/api.py` needs NO edit** (a new field on an existing response model is not a router change).
- **Carrier C (the arms + binding, also zero api.py): the schedules/mappings REST surfaces** (`daemon/routers/schedules.py`, `daemon/routers/mappings.py`) — already included at `daemon/api.py:7774` / `:7773`.
- **⇒ EXACT `daemon/api.py` TOUCH: NONE** for the recommended design. `daemon/api.py` would be touched ONLY if a NEW ROUTE were added (a new `include_router` line) or a new dependency-injection setter were needed (the `set_*_repository` wiring block lives at `daemon/api.py:4945-5040`). **INFERRED**: since `daemon/api.py` is planned by another lane's phase B (per the brief), the recommended shape deliberately avoids it — no new route, no new setter, no change to the existing include block.
- **FLAG (INFERRED)**: the ONE unavoidable api.py-adjacent risk is the `instances_router` include ORDER (the house rule `views-public-01-include-before-catchall` — the mount order is the fence) — but since we add no router and no path, the order is untouched.

#### A.1.3 The field list the surface would carry per class (provenance-tagged)

| Field | Class(es) it distinguishes | Source TODAY | Tag |
|---|---|---|---|
| `class` (label: `current` \| `superseded` \| `standing_duty` \| `legacy_zombie` \| `husk`) | all five | proposed — a DERIVED label, not a stored column (the house's D-19 pattern: *"The FIELD MODEL IS ORTHOGONAL — NO NEW VOCABULARY"*, `daemon/tools/instance_read.py:22-38`) | **INFERRED (proposed)** |
| `superseded_by` (instance id of the replacement) | superseded | proposed — new column on `instances` (`daemon/repositories/instance/models.py:47-88`) OR `instances.metadata["superseded_by"]` | **INFERRED (proposed)** |
| `superseded_at` (timestamp) | superseded | proposed — same two carriers | **INFERRED (proposed)** |
| `binding` (the binding key: `source_id` + `external_user_id`; for chat, the channel/thread key) | current / superseded / legacy zombie | EXISTS: `instance_mappings.source_id` + `.external_user_id` (`daemon/repositories/source/models.py:152-154`), read `daemon/sources/mapper.py:296-317` | VERIFIED (existing) |
| `is_binding_current` (bool: is this the instance the binding points at?) | current vs superseded vs zombie | derived from the mapping read above | **INFERRED (derived)** |
| `chat_origin` (bool) | standing duty / legacy zombie | derived from `instances.instance_metadata["source_type"]` + `["original_source"]` (`daemon/services/instance_messaging.py:4846-4863`) + `parent_id` (the fail-closed root predicate `daemon/tools/instance.py:3486`) | VERIFIED (inputs exist) |
| `arms[]` — per recurring arm: `label` · `cadence` (`recurrence` + `cron_expression` + `local_time` + `timezone`) · `next_fire` (`next_run_at_utc`) · `armed` · `schedule_id` | standing duty | EXISTS: `source_configs` row (`daemon/repositories/source/models.py:99-119`; `name` = label; `config` JSONB) + `ScheduleDetail` fields (`daemon/services/scheduling_service.py:218-261`); the arm→instance link = `config["creator_instance_id"]` (`:1180`) and/or the reuse-mode mapping (`daemon/sources/adapters/scheduler.py:3046-3055`) | VERIFIED (existing) |
| `pending_deferral` (the deferred delivery pending on this instance + its bookkeeping) | superseded (must be released together with its bookkeeping) | EXISTS: `schedule_executions.status == "deferred"` (`daemon/repositories/source/models.py:55 ExecutionStatus.DEFERRED`, comment `:48-54`; **re-read by assembler: confirmed** — `DEFERRED = "deferred"` at `:55`, the "PURE PYTHON over the existing TEXT column … NO migration" comment at `:48-54`) + the scheduler's config-JSON bookkeeping keys `_defer_gen` · `_defer_message_id` · `_defer_count` · `_defer_since` (`daemon/sources/adapters/scheduler.py:1572-1576 _defer_state()`) + the projected `ScheduleDetail.deferred_count` (`daemon/services/scheduling_service.py:243`) and `.last_execution_status` (`:248`) | VERIFIED (existing) |
| `husk` (the husk verdict + its detail string) | husk | EXISTS: `daemon/tools/instance_read.py:1284-1298` (detector) + `:1474-1488` (`_flagged_row` shape) | VERIFIED (existing) |
| `status`, `liveness`, `stale`/`idle_seconds`, `pause_marker` | orthogonal axes (today's D-19 model) | EXISTS: `daemon/tools/instance_read.py:22-38` | VERIFIED (existing) |

#### A.1.4 The deferred schedule delivery (READ side)

**VERIFIED — the sibling lane's lead was HALF-STALE:** the enum lives in **`daemon/repositories/source/models.py:55`** (`ExecutionStatus.DEFERRED = "deferred"`), **NOT** `daemon/sources/models.py` (that file does not exist — VERIFIED by `sed` error). The same file's comment (`:48-54`) states the semantics verbatim (**re-read by assembler: confirmed**):
> "`deferred` — the scheduled fire produced a DURABLE PENDING delivery to the pinned caller instead of a direct dispatch (commission `scheduler-deferred-alarm-delivery`; decisions.md DEC-9 / DEC-12). PURE PYTHON over the existing TEXT column: `schedule_executions.status` is a String column, so the new member needs NO migration".

**Where a pending deferred delivery and its bookkeeping are visible TODAY:**
1. `schedule_executions` rows — `daemon/repositories/source/models.py:234 class ScheduleExecution` / `:236 __tablename__ = "schedule_executions"`; columns `:242-266`: `execution_id`, `schedule_id` (FK `source_configs.source_id`), `triggered_at`, **`instance_id`** (`:245`, indexed — the instance the fire targeted), `status` (`:246`), `error_message`, `completed_at`, `task_id`, `job_item_id`, `outcome`, `redriven_at`, `redrive_count`. A row with `status == "deferred"` IS the pending-delivery record.
2. The bookkeeping lives in the SCHEDULE row's config JSONB: `daemon/sources/adapters/scheduler.py:1572-1576 _defer_state()` — *"Keys (plan §(c) C0 / decisions.md DEC-12): `_defer_gen` · `_defer_message_id` · `_defer_count` · `_defer_since`"*; the in-memory twin `_defer_since_in_memory` at `:661`; the mutation path `apply_scheduler_defer_state` at `:1627`; the deferred id prefix `_DEFERRED_EXECUTION_ID_PREFIX = "deferred-"` at `:188`; the generation-scoped idempotency key `_deferred_idempotency_key` at `:238`.
3. The projected REST shape: `daemon/services/scheduling_service.py:243 deferred_count: int = 0` — with the authoritative rule at `:240-242`: *"The number of occurrences coalesced into the CURRENT deferral generation (`config['_defer_count']`) … so `deferred` + `deferred_count == 0` is the NORMAL post-delivery shape and must NOT be read as 'a deferral is pending' (**the authoritative pending-delivery indicator is the generation marker, not this field**)."* ⇒ the pending indicator is the GENERATION marker `_defer_gen`, not the count.
4. The deferral branch itself: `daemon/sources/adapters/scheduler.py:2815` (log *"scheduled fire DEFERRED to the pinned caller …"*), `:2927` (*"DEFER to the pinned caller (the identical mechanism as the busy …)"*), `:2954-2955` (*"Branch 1 — DEFER to the pinned caller"*), `:3031-3071` the pinned-caller resolution.

**What the read surface must show so a release is visible (INFERRED):** a per-instance `pending_deferral` block that names (a) the schedule/`source_id` + `label`, (b) the deferred execution id (the `deferred-`-prefixed mint, `scheduler.py:188`), (c) the generation marker `_defer_gen` + `_defer_message_id` + `_defer_count` + `_defer_since`, and (d) a **`released`/`released_at` marker** — the LAST one is PROPOSED (**no release record exists today: NOT FOUND**). ⇒ **INFERRED**: releasing "together with its bookkeeping" means the surface must show the deferral as RELEASED (or GONE), not merely absent — otherwise the operator cannot distinguish "never had a deferral" from "released" from "still pending". **INFERRED**: the release needs a durable record (a new status on the `schedule_executions` row — e.g. `status='released'` — and/or clearing the `_defer_*` generation keys), because `schedule_executions` rows are append-only history and the config JSONB is the live bookkeeping.

### A.2 — Q6 delta: the explicit-audited-act tool shape (retire a standing-duty session)

#### A.2.1 The protected-target path TODAY (literal quotes)

**The family**: `daemon/tools/instance_ops.py` — `CATEGORY_NAME = "Instance Ops"` (`:131`); the category is **`"instance_ops"`**, registered per tool by `@register_tool_category("instance_ops")` at `:1017` (terminate), `:1445` (reclaim), `:1601` (nudge), `:1840` (mark), `:2087` (answer), `:2226` (dismiss). The factory: `daemon/tools/instance_ops.py:992 create_instance_ops_tools(...)` — docstring `:1010`: *"A list of the six `@tool`-decorated callables."* Construction site: `daemon/tools/instance.py:7137` (inside `create_instance_tools`; the comment at `:7110` calls them *"the six audited acts (terminate, reclaim, …)"*).
**WHO HOLDS IT (VERIFIED): `instance_ops` is held by `agents/ari/meta.json` + `agents/maintenancer/meta.json` — TWO holders, NOT ari-only** (grep over `agents/*/meta.json`). The category is PRIVILEGED (entry in `PRIVILEGED_TOOL_CATEGORIES`).

**The body-level agent gate (VERIFIED)** — `daemon/tools/instance_ops.py:231 def _is_instance_ops_authorized(agent_id: str) -> bool:` (the `def` sits at `:231`; `:232` is the first line of its docstring — **re-read by assembler: confirmed, same function**):
```python
def _is_instance_ops_authorized(agent_id: str) -> bool:
    """Is this agent allowed to operate the act surface?
    ONE shared helper, called by ALL SIX tool bodies … Fail-closed: a blank or non-``str`` ``agent_id`` is NEVER authorized."""
    if not isinstance(agent_id, str) or not agent_id:
        return False
    return agent_id in INSTANCE_OPS_AUTHORIZED_AGENTS
```
with `daemon/tools/instance_ops.py:172 INSTANCE_OPS_AUTHORIZED_AGENTS: frozenset[str] = frozenset({"ari", "maintenancer"})` (**re-read by assembler: confirmed**, with the D-13 comment at `:169-171`: *"single-owner population amended to {ari, maintenancer}; the audit ledger, protected-target two-tier policy, provenance gates and the fleet terminate budget are UNCHANGED and bind every holder"*).

**The literal PROTECTED PREDICATE (VERIFIED — `daemon/tools/instance_ops.py:359 _protection_reasons`):**
> "Three layers, three CLOSED reason values (D-19 discipline — no open vocabulary): 1. `leader` — STATIC: the target is the leader's session. 2. `chat-root` — STATIC: a user-facing chat root (`_is_user_facing_root_target`, fail-closed on both legs). 3. `marker` — DYNAMIC: an `instance_ops.protect` marker in the target's metadata. The ORDER is the layer order … A protect marker can only ADD protection; nothing in this category can un-protect a statically protected target."

the three legs as code (`:380-396`): `if (info.get("agent_id") or "") == "leader": reasons.append("leader")`; `if _is_user_facing_root_target(parent_id=info.get("parent_id"), source_type=source_type): reasons.append("chat-root")`; `if isinstance(metadata, dict): marker = metadata.get(PROTECT_MARKER_KEY); if isinstance(marker, dict) and marker.get("protected") is True: reasons.append("marker")`. The OR-of-three is `_is_protected_target(manager, info)` at `:397`.

**The chat-root leg's predicate (VERIFIED — `daemon/tools/instance.py:3486`)**:
```python
def _is_user_facing_root(*, parent_id: str | None, source_type: str | None) -> bool:
    """True only for a user-facing root instance. Fail-closed on BOTH halves: a non-root (any non-empty ``parent_id``) is never a user-facing root, even if it carries a chat ``source_type``; a missing or unknown ``source_type`` is never a user-facing root."""
```
with `CHAT_SOURCE_TYPES_FOR_ROOT` at `daemon/tools/instance.py:3483`.

**The REFUSAL ENVELOPE + TOKENS (VERIFIED)** — `daemon/tools/instance_ops.py:259`:
```python
def _refusal(label: str, token: str, message: str) -> str:
    """The house refusal envelope (identical shape in both categories)."""
    return f"Error: {label} REFUSED — reason={token}: {message}"
```
Tokens (`:211-213`): `GATE_TOKEN_CONFIRMATION_REQUIRED = "protected-target-confirmation-required"`, `GATE_TOKEN_CONFIRMATION_MISMATCH = "confirmed-target-mismatch"`, `GATE_TOKEN_NO_USER_PROVENANCE = "no-user-provenance"`; `GATE_CONFIRMATION_TOKENS` frozenset at `:218-221`. **The token is returned STRUCTURALLY** (`:223-229`: *"The house refusal envelope's reason token is NO LONGER recovered by a regex. The gate returns its token STRUCTURALLY (see :func:`_protected_gate`), so the caller never parses a message body"*).
**The GATE LADDER (verbatim, `daemon/tools/instance_ops.py:43-49`)**:
> `reason-required → instance-not-found → self-surgery-refused → target-too-young → terminate-budget-exceeded → cascade-false-would-orphan-descendants → [protected: protected-target-confirmation-required → confirmed-target-mismatch → no-user-provenance [apply only — provenance]] → dry-run preview | apply.`

**The BUDGET RULE (literal constants + the fail-open reader)**:
- `daemon/tools/instance_ops.py:185-189`: *"# The terminate budget (D-16): N committed terminates per 24h,"* `TERMINATE_BUDGET_24H = 3`; *"# The PROTECTED-target terminate budget (D-16): N per 24h."* `PROTECTED_TERMINATE_BUDGET_24H = 1`.
- The rails run BEFORE the protected gate: `daemon/tools/instance_ops.py:60-61` — *"F6-iv (precedence inversion, disclosed): guards 8-9 (the budget and the cascade rails) now run BEFORE the protected gate, so an exhausted budget or a cascade=False refusal on a protected target yields THAT token instead of `protected-target-confirmation-required`."*; the budget state block at `:1087-1099` (`fleet_budget`, `protected_budget`, `remaining`).
- The READ side (read-then-act, **fails OPEN**): `daemon/repositories/instance_ops/repository.py:329 count_committed_terminates(hours=24)` — on a read failure it logs `"instance_ops_audit: terminate budget count failed: …"` and **returns 0** (`:343-349` — *"the rail fails OPEN"*); `:348 count_committed_protected_terminates(hours=24)` — the protected determination is carried in the row's `before_snapshot["protected"]` flag (`:353-358`), also fail-open (`:365-370`).
⇒ **INFERRED**: the budget is a READ-THEN-ACT rail — two concurrent acts can both pass the count (the count is read, then the act commits). Any new retire tool inherits that shape unless it re-reads under the same transaction.

**The AUDIT WRITE (VERIFIED)** — `daemon/repositories/instance_ops/repository.py:284 write_refusal(*, action, target, reason="", error_message, before=None, actor_instance_id=None, actor_agent_id=None, confirmed_target_id=None, provenance_class=None, provenance_depth=None, root_source=None, root_message_id=None)` — *"Write a refusal row (`outcome="refused"` + the refusal text)."* The table: `daemon/repositories/instance_ops/models.py InstanceOpsAudit` (the `instance_ops_audit` table); the write-ahead form `write_audit_ahead(...)` (used at `daemon/tools/instance_ops.py:1526-1530`) inserts with `outcome="pending"` and is settled after the act (Tier-2 contract, `daemon/tools/instance_ops.py:30-38`).
**The KILL SWITCH (VERIFIED)**: `daemon/tools/instance_ops.py:175 KILL_SWITCH_ENV = "ENSEMBLE_INSTANCE_OPS_ENABLED"` (default ON; resolver `:247-257`) and the byte-identical no-op `KILL_SWITCH_REFUSAL` at `:179-183` — *"No mutation happened."*

#### A.2.2 Existing dry-run / evidence-mode precedent

- **The family's own dry-run fork (VERIFIED, the model to copy; re-read by assembler: confirmed — the `if dry_run:` block spans `:1501-1526`)** — `daemon/tools/instance_ops.py:1501-1526` (instance_reclaim):
  ```python
  if dry_run:
      preview_row = None
      if audit is not None:
          preview_row = audit.write_preview(
              action="instance_reclaim",
              target=target_id,
              reason=reason,
              before={"status": info.get("status")},
              actor_instance_id=caller_instance_id,
              actor_agent_id=caller_agent_id,
          )
      return (
          json.dumps(
              {
                  "dry_run": True,
                  "action": "instance_reclaim",
                  "target": target_id,
                  "status": info.get("status"),
                  "message": message,
                  "audit_preview_row": preview_row,
                  "note": "NO mutation happened (dry-run)",
              },
              default=str,
          )
          + "\nNO mutation happened (dry-run)"
      )
  ```
  Every act tool defaults `dry_run=True` (`:1023`, `:1448`, `:1604`, …) and the docstring at `:1365` states *"dry_run defaults to TRUE: the default call is a preview that mutates"* (i.e. mutates nothing); `:1423-1426` gives the preview/apply split ("dry_run=True: the verdict block (target, cascade tree, protected …)"; "dry_run=False: the committed result").
- **The protected gate's dry-run SPLIT (VERIFIED)** — `daemon/tools/instance_ops.py:52-58`: *"the protected gate SPLITS at the dry-run fork. The CONFIRMATION conditions run on BOTH paths — a preview still names its target. ONLY the user-provenance condition is apply-only: a dry-run preview REPORTS what apply requires (`act_gate` / `act_gate_would_pass`) instead of demanding a live user-origin window the caller cannot self-satisfy."*
- **NOT FOUND**: an `evidence_mode` symbol anywhere in `daemon/` (grep `evidence_mode|evidence-mode` → 0 hits). The "husk evidence-mode" phrasing in a sibling lane's notes does NOT correspond to a code symbol here.

#### A.2.3 The tool shape RECOMMENDED (INFERRED, every element anchored)

**RECOMMENDATION: a NEW TOOL IN THE EXISTING `instance_ops` CATEGORY (case (a)), with an ari-only BODY gate — NOT a new category.** Rationale (INFERRED, from the verified facts): `instance_ops` is already the protected-target audited-act family with the ladder, the confirmation/provenance split, the dry-run fork, the audit rows and the budget rails; a new category would buy nothing except a narrower grant, at the cost of the full ceremony (A.2.4).

**Proposed tool name**: `instance_retire` (or `instance_standby_retire`) — the verb "retire" is the Emperor's word for a standing-duty session; it is NOT the same as `terminate` (which kills the instance).

**Parameters (INFERRED, mirroring the family)**:
| Param | Type | Default | Why (anchor) |
|---|---|---|---|
| `id` | str | — | the family's target param (`daemon/tools/instance_ops.py:1448 id: str, message: str = "", reason: str = "", dry_run: bool = True`) |
| `reason` | str | — | REQUIRED by the ladder's first gate `reason-required` (`:43`) and `_reason_missing` (`:268`) |
| `expected_binding` | str \| None | None | the confirmation-token analogue for the BINDING: the retire act must name the binding it believes it is retiring (the `superseded_by`-style "expected" pattern of `confirmed-target-mismatch`, `:212`) — **INFERRED (proposed)**, anchored on the confirmation-token precedent |
| `dry_run` | bool | **True** | the family's default (`:1448`, `:1501`); *"dry-run by default"* is the front-door requirement |
| `release_arms` | bool | True | whether the recurring arms are disarmed in the same act (**INFERRED (proposed)** — the front door's "released together with its bookkeeping") |
| `message` | str | "" | the family's optional note (`:1448`) |

**Refusal modes (INFERRED — reuse the family's tokens verbatim + two NEW closed tokens):**
existing: `reason-required`, `instance-not-found`, `self-surgery-refused`, `target-too-young`, `terminate-budget-exceeded`, `cascade-false-would-orphan-descendants`, `protected-target-confirmation-required`, `confirmed-target-mismatch`, `no-user-provenance`, `instance-ops-disabled` (kill switch, `:180-183`).
NEW (proposed, closed vocabulary per D-19): `not-a-standing-duty-session` (the target has no recurring arm / is the binding's CURRENT instance), `binding-mismatch` (the named `expected_binding` ≠ the live binding), `already-retired` (idempotence).
**On the protected path the confirmation tokens still gate BOTH the preview and the apply** (`:52-58`) — so a protected target's preview must ALSO name it.

**Audit row shape (INFERRED — reuse `instance_ops_audit`, the Tier-2 write-ahead model)**: one `InstanceOpsAudit` row with `action = "instance_retire"` (a NEW `ACTION_*` constant beside `ACTION_TERMINATE` — VERIFIED constant exists at `daemon/repositories/instance_ops/repository.py:334`), `target = <instance id>`, `reason`, `before = {"status": ..., "binding": ..., "arms": [...], "protected": <bool>}` (the `protected` flag in `before_snapshot` is the established carrier — VERIFIED `daemon/repositories/instance_ops/repository.py:353-358`), `actor_instance_id`, `actor_agent_id`, `confirmed_target_id = <expected_binding>`, and the provenance columns (`provenance_class`, `provenance_depth`, `root_source`, `root_message_id`). Tier-2 write-ahead: `outcome="pending"` row FIRST → act → settle (the family's Tier-2 contract, `daemon/tools/instance_ops.py:30-38`).
**Budget**: a new `RETIRE_BUDGET_24H` constant beside `TERMINATE_BUDGET_24H = 3` / `PROTECTED_TERMINATE_BUDGET_24H = 1` (`:187-189`), with a matching `count_committed_retires(hours=24)` reader shaped exactly like `count_committed_terminates` (`:329`) — **INFERRED (proposed)**; the read-then-act TOCTOU is inherited and should be disclosed, not silently copied.

**The release set the act must drive (INFERRED — anchored to the wiring facts)**:
1. **Disarm the recurring arms**: the schedule rows that pin the instance — the creator-key rows (`config["creator_instance_id"]`, `daemon/services/scheduling_service.py:1180`) and/or the reuse-mode mapping (`daemon/sources/adapters/scheduler.py:3046-3055`) → set `enabled=False` / `status='cancelled'` on the `source_configs` row (the disarmed row renders NO next-fire — VERIFIED `daemon/services/scheduling_service.py:257`).
2. **Release a pending deferred delivery + its bookkeeping**: the `schedule_executions` row with `status='deferred'` (`daemon/repositories/source/models.py:55`, `:245 instance_id`) + the config-JSON generation keys `_defer_gen` / `_defer_message_id` / `_defer_count` / `_defer_since` (`daemon/sources/adapters/scheduler.py:1572-1576`) — and the release must leave a VISIBLE "released" marker (INFERRED: a new `schedule_executions.status` value, e.g. `released`, plus a durable record — the current enum has no such member).
3. **Terminate the instance** through the EXISTING terminate path (so the ledger, the budget and the cascade rails all apply) — i.e. the retire act composes `instance_terminate` rather than re-implementing it (INFERRED).
4. **Release the remaining wake releasers** — the six wired releasers are enumerated in the sibling lane's part-3 audit (`daemon/services/instance_lifecycle.py _terminate_instance_db_sync`); the release set for the standing-duty case is: the scheduler arms (1), the deferred delivery (2), the instance row (3), and the instance_mappings binding row for the schedule (4) — the CHAT binding row must NOT be deleted by a retire (the chat binding is the Emperor's `/new` territory, and a standing-duty instance is non-current by definition).

**"One-time dry-run cleanup census" for LEGACY ZOMBIES (INFERRED — a census shape, not a tool shape):** the house precedent for a census is a READ-only detector in the `instance_read` family, not a new mutating tool: a new detector class beside `never-dispatched-husk` (`daemon/tools/instance_read.py:1284`) — e.g. `legacy-zombie` — whose predicate is: `chat_origin(source_type/original_source)` AND `not is_binding_current` AND `no recurring arm` AND `not husk` — reported as rows in the same `detectors` payload (`:1240-1258`) with the same `detail`-names-the-mechanism discipline (`:1296-1298`). **One-time** = the census runs once, and its OUTPUT (a list of candidate ids) is then fed into the retire tool's apply path — **INFERRED**: the census itself must NOT mutate.

#### A.2.4 The PIN-CEREMONY COST for that shape — two variants

**Variant (i) — the tool goes into an EXISTING category (`instance_ops`)**:
- Category: `instance_ops` (PRIVILEGED, entry in `PRIVILEGED_TOOL_CATEGORIES`); holders = `agents/ari/meta.json` + `agents/maintenancer/meta.json` (2).
- Edits: (a) the new tool in `daemon/tools/instance_ops.py` with `@register_tool_category("instance_ops")` + `@tool(args_schema=…)`; (b) the new `ACTION_RETIRE` constant + the new `RETIRE_BUDGET_24H` in the same module / `daemon/repositories/instance_ops/models.py`; (c) the audit-reader method in `daemon/repositories/instance_ops/repository.py`; (d) the body gate `_is_instance_ops_authorized` — **plus an ari-only body gate** if "ari-only" is required (see below); (e) a new registration/permission test in the house shape (`tests/unit/test_instance_ops_registration.py` exists — VERIFIED as a pin file); (f) a PACKS.md registration row (append-only).
- **NO** `VOCABULARY_VERSION` bump (a new VERB in an existing category adds no CATEGORY — VERIFIED precedent `daemon/checkpoint_metrics.py:281-284`); **NO** `tool-categories.json` regeneration (the category list is unchanged — VERIFIED derivation); **NO** re-pinning of the 20 privileged pin files (the set is unchanged — VERIFIED: the pin census keys on the CATEGORY SET, not on the tool count).
- ⇒ **Variant (i) cost: ~6 files, 0 ceremony ordinals moved.**

**Variant (ii) — the tool goes into a NEW privileged ari-only category**:
- 4 registry entries: `PRIVILEGED_TOOL_CATEGORIES` member (`daemon/tools/_tool_registry.py:494-969`, **24 → 25**); `CATEGORY_MODULES` entry (`:1350`); `DYNAMIC_TOOL_NAMES` (`:26`) + `KNOWN_TOOL_NAMES` (`:1783`); the construction extend in `daemon/tools/instance.py` (the factory call site pattern at `:7137`).
- `agents/ari/meta.json` tail entry (the `tools.allow` array, `:11-55`; the array-ORDER pin `tests/unit/test_board_registration.py` — VERIFIED `daemon/tools/_tool_registry.py:481-485`).
- `daemon/checkpoint_metrics.py:301` `VOCABULARY_VERSION` **12 → 13** (+ the artifact + the constant in the SAME change, `:280-300`).
- `.agents/shared/metrics/tool-categories.json` REGENERATED (**67 → 68**) via `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT=…` (VERIFIED command `tests/unit/tools/test_tool_category_artifact.py:18-24`).
- **20 pin files** re-pinned (19 test files + `test/packs/metrics_read_mutation_matrix_test.py` — the CURRENT count, re-derived by the three greps at `daemon/tools/_tool_registry.py:486-492`); the count assertions move **24 → 25** (15 sites across 14 files).
- A new mutation target in the matrix pack (*"a category with no mutation target is not covered by the matrix"*, `daemon/tools/_tool_registry.py:470-475`).
- A new registration test (copy `tests/unit/tools/test_live_view_qa_registration.py`).
- ⇒ **Variant (ii) cost: the full ceremony, ONE commit (per the POK row `prompt-assent-02-category-registration-seam`), 5 ceremony ordinals moved.**

**Does any variant yield an "ari-only pin set" WITHOUT a new category? — YES, via the BODY gate (VERIFIED mechanism):**
- **What "ari-only" means mechanically, two levels:**
  1. **CATEGORY-level**: the category is granted ONLY in `agents/ari/meta.json`. VERIFIED holder census (grep over `agents/*/meta.json`): the ari-EXACTLY categories are **`prompt-assent`, `view-qa`, `board`, `self-alarm`, `view-write`, `board-link`, `memoir`, `prompt-reload`, `notify-user`** (1 holder each = ari). `instance_ops` and `instance_read` have **2** holders (ari + maintenancer); `ens-db` is maintenancer-only; `system-log` is maintenancer+worker.
  2. **BODY-level**: the tool body checks the acting agent — the mechanism is `daemon/tools/instance_ops.py:231-243 _is_instance_ops_authorized` (the ONE shared helper called by ALL SIX bodies; fail-closed) and the module's stated posture (`daemon/tools/instance_ops.py:100-107`): *"The `instance_ops` category is PRIVILEGED, so it never joins the empty-allow default-grant universe. 2. A privileged category alone is NOT sufficient — a **literal tool name** in an allow list bypasses the category gate entirely. So every tool body ALSO calls the one shared module-level helper."* The same two-layer rule appears for `prompt-assent` (`daemon/tools/instance.py:3004-3008`: *"the tool body ALSO carries its own `agent_id == \"ari\"` gate. Both gates are required."*).
- ⇒ **INFERRED: the recommended shape achieves an "ari-only pin set" with ZERO ceremony ordinals moved** by keeping the category `instance_ops` (2 holders) and adding an **ari-only body gate** on the new tool (a second, narrower check beside `_is_instance_ops_authorized`, e.g. `agent_id == "ari"`), plus a **pin test** asserting exactly that (the pin is a test on the BODY gate + the category holder census, not on the privileged set). The alternative — putting the tool in an EXISTING ari-EXACTLY category — is semantically wrong for an instance act (the ari-only categories are `board` / `self-alarm` / `view-write` / `board-link` / `prompt-assent` / `memoir` / `prompt-reload` / `notify-user` / `view-qa`, none of which is an instance-lifecycle family) and would ALSO break the one-category-per-tool-module idiom (`CATEGORY_MODULES` maps a category to exactly one module; `daemon/tools/_tool_registry.py:1350`).

### A.3 — Q7 delta: DISK UPDATE (verbatim, binding)

**VERBATIM (from the front door):**
> "26,381,893,632 B free at 22:06Z (89.31% used), net −0.87 GiB/h, and no reclaim lane may run until 2026-12-13T12:27Z. New ordering for this lane: development trees are CLOSED before the stage tree is cut (merge → close → then stage), so the footprint at stage time is the stage tree + release dir only."
>
> Plus the fence: "read `df --output=avail -B1 /home/nea` before any worktree add and before staging; below 12,884,901,888 B = STOP and report the bytes; close trees with plain `git worktree remove` only (never --force, no rm -rf, no git clean)."

**Lane C's fresh reading (VERIFIED, one call):** `df --output=avail -B1 /home/nea` at **2026-12-12T23:27:24Z** →
```
      Avail
40083140608
```
with `df --output=pcent /home/nea` → **84% used**. ⇒ **40,083,140,608 B free — ABOVE the 12,884,901,888 B STOP line by 27,198,238,720 B**, and ~13.7 GB MORE free than the front door's 22:06Z reading (26,381,893,632 B) and ~13.8 GB more than Lane C's own 22:48:54Z reading (26,247,884,800 B) — i.e. the volume recovered between 22:48Z and 23:27Z (the net trend is not the front door's −0.87 GiB/h at this moment). **DISK ATTRIBUTION (binding, from the front door — recorded VERBATIM):** "The disk recovery at 23:07Z was caused by that sanctioned retire run (14 superseded release-stage trees, df delta 14,801,694,720 B), NOT by owner closes — do not cite owner closes." ⇒ the recovery is **attributed to the sanctioned retire run**, not to owner closes; the point readings stand (26,381,893,632 B free at 22:06Z; 40,083,140,608 B free at 2026-12-12T23:27:24Z, 84 % used) and the recovery is a consequence of a sanctioned reclaim — i.e. an in-flight reclaim can hold trees the disk fence then depends on (the cautionary link to the 00:15Z design caution; **Addendum C** will carry it — not elaborated here).

**Assembler's fresh reading (read-only, VERIFIED):** `df --output=avail -B1 /home/nea` at **2026-12-12T23:4xZ** (append time) returned **40,083,140,608 B** — identical to Lane C's 23:27:24Z reading to the byte at the time of the check (the volume is stable since 23:27Z); `df -h` reports `/` at **84% used**. Above the 12 GiB line by the same 27,198,238,720 B.

**What this means for the tester's A/B regression legs in practice (5 lines, from Lane C R2.3):**
1. **Do not create the trees yet** — the front door's own ordering is merge → CLOSE → then stage, and the A/B trees are throwaway; with the reclaim lane blocked until **2026-12-13T12:27Z**, an A/B pair (two trees + two `uv sync` venvs) is pure footprint at the worst time.
2. **Step 0 of every A/B leg is the fence**: `df --output=avail -B1 /home/nea` immediately before each `git worktree add` AND again before staging; below 12,884,901,888 B ⇒ STOP and report the bytes, cut the minimum number of trees, close them with plain `git worktree remove` (never `--force`, no `rm -rf`, no `git clean`).
3. **Measured headroom at 23:27Z is 40.08 GB** ⇒ the fence is NOT currently tripped; but the net rate the front door measured (−0.87 GiB/h) plus the blocked reclaim lane means the *usable* headroom is far smaller than 40 GB once the fleet's other lanes land — plan for ONE throwaway tree, not two.
4. **Cheapest compliant shape** (INFERRED, from the house's own mutation-leg precedent): use ONE `git clone --shared` throwaway (the PACKS.md pm-plane row's mutation shape) and switch BASE/HEAD by `git checkout` inside the clone — one working tree, one venv, and the "base" is a `git checkout <base-sha>` of the same clone (the house's L1 recipe says two trees, but the clone shape halves the footprint while preserving the identical-command requirement). **Note**: this shape must run on a DEDICATED throwaway clone, never on the shared worktree (POK `git-01-shared-worktree-no-mutations`).
5. **This lane created NO tree and will not**; the A/B trees are the tester's to cut, after the fence check, and they must be closed with plain `git worktree remove` before the stage tree is cut.

### A.4 — UNDECIDED + open designer questions from refinement #2

| # | Item | Anchors | Tag |
|---|---|---|---|
| U10 | **How does the read surface decide STANDING-DUTY vs LEGACY-ZOMBIE when an arm's `recurrence` field lies?** (a self-re-arming `once` WITHOUT a `chain` block is indistinguishable today from a true one-shot) | `daemon/services/scheduling_service.py:578-585` (stored-vs-derived divergence), `:593-601` + `daemon/sources/adapters/scheduler.py:801` (the chain marker — the only in-row self-re-arm evidence), `daemon/sources/adapters/scheduler.py:1143` (`_rearm_chain_row` — the re-arm write), `daemon/services/self_alarm_service.py:260`/`:277` (no interval recurrence ⇒ "hourly" is a cron or a re-armed once) | VERIFIED anchors; the ANSWER is **INFERRED**: persist the self-re-arm marker as a first-class fact (`config["_rearms"]` or a `self_rearming` flag) — today it is only adapter behaviour |
| U11 | **Where does the `class` label live — derived at read time or persisted?** The D-19 pattern ("the FIELD MODEL IS ORTHOGONAL — NO NEW VOCABULARY", `daemon/tools/instance_read.py:22-38`) argues for a DERIVED label; a persisted class would need a column/migration and would drift from the binding truth. | `daemon/tools/instance_read.py:22-38` vs the proposed `superseded_by`/`superseded_at` carriers (`daemon/repositories/instance/models.py:47-88` or `instances.metadata`) | INFERRED — decision needed |
| U12 | **Does the husk detector's exclusion arm take the supersede class, and does it precede or follow the by-design arm?** The exclusion arm is `daemon/tools/instance_read.py:1834-1835` (`if by_design != "none":` ⇒ excluded); the ORDER of Gate 0 is load-bearing (R7 in that module) — a superseded-but-never-dispatched row must be excluded BEFORE it reaches the evidence legs (`:1551-1623`) or it is a false positive in `total_flagged` (`:1241`). | `daemon/tools/instance_read.py:1834-1835`, `:1241`, `:1284`, `:1551-1623`, `:2245`, `:2260`, `:2362` | INFERRED — decision needed |
| U13 | **Does the release of a deferred delivery leave a durable `released` record, or only clear the `_defer_*` generation keys?** The current `ExecutionStatus` enum has no `released` member (`daemon/repositories/source/models.py:44-55`); `schedule_executions` rows are append-only history while the config JSONB is the live bookkeeping. The read surface needs to distinguish "never had a deferral" from "released" from "still pending" (the pending indicator is the GENERATION marker `_defer_gen`, NOT `deferred_count` — `daemon/services/scheduling_service.py:240-243`). | `daemon/repositories/source/models.py:44-55`, `:245`, `daemon/sources/adapters/scheduler.py:1572-1576`, `:1627`, `:188`, `:238`, `daemon/services/scheduling_service.py:240-243` | VERIFIED anchors; the answer is INFERRED (a new status value + a durable record) |
| U14 | **Does the retire act compose `instance_terminate` (inheriting its budget rails) or introduce its own `RETIRE_BUDGET_24H`?** Composing keeps one budget; a separate budget duplicates the read-then-act fail-OPEN reader (`daemon/repositories/instance_ops/repository.py:329`, `:343-349` — *"the rail fails OPEN"*). | `daemon/tools/instance_ops.py:185-189`, `:60-61`, `daemon/repositories/instance_ops/repository.py:329-370` | VERIFIED anchors; INFERRED — decision needed |
| U15 | **Which binding row does a retire delete — the SCHEDULE binding only?** The standing-duty case's binding row is the `(source_id, external_user_id == source_id)` self-alarm mapping (`daemon/tools/self_alarm.py:969-982`, `:979 bound_to_caller: True`); the CHAT binding row is `/new` territory and must NOT be deleted by a retire. | `daemon/tools/self_alarm.py:969-982`, `daemon/sources/adapters/scheduler.py:3046-3055`, `daemon/sources/registry.py:1254-1258` (the `/new` write half, per sibling doc 02) | INFERRED — decision needed |
| U16 | **Is the front door's "dry-run by default" satisfied by the family's existing default (`dry_run=True` on every act tool, `daemon/tools/instance_ops.py:1023`, `:1448`, `:1604`), or does the retire act need an additional `expected_binding` confirmation on the PREVIEW path too?** The protected gate's split (`:52-58`) already runs the CONFIRMATION conditions on both paths; `expected_binding` is a NEW condition and must be placed on the same side as `confirmed-target-mismatch`. | `daemon/tools/instance_ops.py:52-58`, `:211-213`, `:223-229`, `:1448` | INFERRED — decision needed |
| U17 | **Does the front door's five-class requirement need a NEW observer-channel event kind (e.g. `instance_superseded`), and does that force a `VOCABULARY_VERSION` bump?** The observer-channel kind list is `KNOWN_KINDS` (`daemon/services/observer_channel/writer.py:148-153`, 4 kinds) and is NOT the metrics vocabulary — a new `KIND_*` does NOT bump `VOCABULARY_VERSION` (which moves only with the frozen label sets, `daemon/checkpoint_metrics.py:280-300`). | `daemon/services/observer_channel/writer.py:128-153`, `daemon/checkpoint_metrics.py:280-300`, `:301` | VERIFIED anchors; INFERRED — decision needed |

**Addendum notes (assembler):** every claim above keeps its `path:function:line` + VERIFIED/INFERRED/NOT FOUND tag from Lane C's R2 findings; the re-read sites (Step 3 of the follow-up) are marked **"re-read by assembler: confirmed"** inline. Full instance UUIDs throughout. No citation points at the stale checkout.

---

## Addendum B — Ruling update 23:10Z (binding)

> **Provenance:** Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`), sub-investigation R3, appended by the assembler (`55a70eb5-d619-4732-8aee-c8105016ab5d`). Worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, HEAD `8990fffde3db0cda96302e9b3ea10e87de84b6c3`. **NO worktree; NO DB; NO query run; `797c93b3-cab3-47c4-b251-6f9dc0395d87` untouched (READ-ONLY, referenced by UUID only).**
>
> **This section supersedes Addendum A §A.1 (the standing-duty signal) and §A.2 (the retire tool's class predicate) where they conflict.** The arm-ownership wording of Addendum A §A.1 / §B.1 is deliberately LEFT AS-IS in this pass (a further correction lands in Addendum C).

**Ruling text (verbatim, binding):**
> (a') "`/new` re-routes the chat but NEVER supersedes a standing-duty (armed) session — whether or not it is current. That case keeps today's behaviour for that one instance AND MUST BE LOUD: an audit row, a counter `supersede_skipped_standing_duty`, and a line in the successor's opening context naming the predecessor and its arms."
>
> (b') "STANDING-DUTY (armed) = the instance has at least one schedule row that is `enabled` AND `armed` AND bound to it — ANY recurrence, including a rolling one-shot it re-arms. 'Recurring' is never inferred."
>
> (d') "LEGACY ZOMBIE = detached chat-origin instance with no armed schedule. Classification is ADVISORY until an explicit act runs."

**Classes (per the ruling):** current · superseded · standing-duty (armed) · legacy zombie · husk.

### B.1 — Q4: the literal "armed" predicate (b')

> CORRECTION (00:15Z): arm ownership cannot be read from the agent-facing schedule listing at all — see Addendum C §C.9.

#### B.1.1 Where `enabled`, `armed`, and "bound to it" live

**VERIFIED — the schedule row's facts:**
- `enabled`: a COLUMN — `daemon/repositories/source/models.py:113` `enabled: bool = Field(default=True)` on `SourceConfig` (`:99`).
- `status`: a COLUMN — `:115` `status: str = Field(default=SourceStatus.STOPPED.value)`; the enum `daemon/repositories/source/models.py:20-32` `class SourceStatus` — `STOPPED="stopped"`, `STARTING="starting"`, `RUNNING="running"`, `ERROR="error"`, plus the ADR-007 terminal `CANCELLED="cancelled"` (*"Added to BOTH this uppercase SQLModel enum AND the lowercase Pydantic/REST enum at `daemon/models/source.py`; `is_valid()` gates the write path at `repository.py:250`"*).
- `armed`: **NOT a column — a DERIVED flag**, single-sourced: `daemon/services/scheduling_service.py:680-691`:
  ```python
  def is_armed(enabled: Any, status: Any) -> bool:
      """ARMED = ``enabled`` is True AND ``status`` not in {cancelled, stopped}.
      The status is compared BY VALUE (``getattr(status, "value", status)``), never by ``str(status)`` … Comparing the VALUE closes it (MA-5) …"""
      return bool(enabled) and getattr(status, "value", status) not in {"cancelled", "stopped"}
  ```
  (**re-read by assembler: confirmed** — the `return` statement is at `daemon/services/scheduling_service.py:690` (the `def is_armed` opens at `:680`; the return is the last line of the function, `:690`).) Surfaced as `ScheduleDetail.armed` (`daemon/services/scheduling_service.py:258` — **re-read by assembler: confirmed**: `armed: bool = True` with the docstring comment at `:256-257` — "Derived armed flag: ``enabled`` is True AND ``status`` not in {cancelled, stopped}. A disarmed row renders NO next-fire."), built at `:1024` `armed=is_armed(getattr(row, "enabled", True), getattr(row, "status", None))` (**re-read by assembler: confirmed**); `ScheduleListItem.armed` at `:294`. A disarmed row renders NO next-fire: `row_next_run` gates on `is_armed` at `:708`.

**VERIFIED — "bound to it" is represented by TWO carriers (+ one non-binding marker):**
- **(S2a) the `instance_mappings` row keyed `(schedule_source_id, schedule_source_id)`** — created at arm time by the self-alarm tool: `daemon/tools/self_alarm.py:969-982` — `create_instance_mapping(source_id=source_id, external_user_id=source_id, agent_instance_id=caller_instance_id, agent_id=caller_agent_id, agent_dir=agent_dir, metadata={"source": "self_alarm", "bound_to_caller": True, "caller_instance_id": caller_instance_id})`, with the comment `:970-972`: *"The adapter looks the mapping up with external_user_id == source_id — the scheduler source uses its own id as the external user id."* (**re-read by assembler: confirmed** — `"bound_to_caller": True` at `daemon/tools/self_alarm.py:979`.) The adapter's read: `daemon/sources/adapters/scheduler.py:3046-3048` (`get_instance_mapping(self.source_id, self.source_id)`) → `:3055 agent_instance_id`.
- **(S2b) the creator key in the schedule's config JSONB** — `daemon/services/scheduling_service.py:1180` `config_json["creator_instance_id"] = caller_instance_id` (REST-created rows carry NONE — `:1178` B1) (**re-read by assembler: confirmed**); read by the notifier at `daemon/services/schedule_fire_notify.py:81`, `:94`.
- **(S3) the `chain` block** (`config["chain"]` — `daemon/services/scheduling_service.py:593-601` `_chain_block`; the adapter's twin `daemon/sources/adapters/scheduler.py:801`) is the **SELF-RE-ARM marker**, NOT a binding: it says the row's `run_at` is rewritten at each fire (`:578-585`), it does not say to WHOM the arm belongs.
- **RECONCILIATION with Addendum A §A.1.1b:** S1 (armed) + S2a/S2b (bound) together ARE the (b') predicate. The chain block is neither. `recurrence` is NOT part of the predicate under (b') — (b') says "ANY recurrence".

#### B.1.2 The read-only predicate for "instance X is standing-duty (armed)" — as evaluable TODAY

**SQL-ish shape (NOT executed — read-only lane):**
```sql
-- is_standing_duty(X) = EXISTS an armed schedule row bound to X
SELECT 1 WHERE EXISTS (
  SELECT 1 FROM source_configs S
  WHERE S.enabled = TRUE
    AND S.status NOT IN ('cancelled', 'stopped')            -- is_armed, scheduling_service.py:680  (def is_armed)
    AND ( S.config->>'creator_instance_id' = :X             -- S2b (scheduling_service.py:1180)
       OR EXISTS (SELECT 1 FROM instance_mappings M         -- S2a (self_alarm.py:969-982)
                  WHERE M.source_id = S.source_id
                    AND M.external_user_id = S.source_id
                    AND M.agent_instance_id = :X
                    AND M.mapping_metadata->>'bound_to_caller' = 'true') ) )
```
**Closest EXISTING repository functions (VERIFIED — the join is composed in the caller today; NO single function exists):**
- `daemon/repositories/source/repository.py:722` `list_source_configs(enabled=None, status=None, limit=100, offset=0)` — the arm enumeration; the docstring `:732-739` warns the default `limit=100` is *"NOT a completeness contract"* — callers *"page with a fixed page size (`SOURCE_CONFIG_PAGE_SIZE`) until a short page"* (wi-b97ec302).
- `daemon/repositories/source/repository.py:1295` `get_instance_mapping_by_instance(agent_instance_id)` — the REVERSE binding lookup (**re-read by assembler: confirmed** — the `def` is at `:1295-1298`, the `select(InstanceMapping).where(InstanceMapping.agent_instance_id == agent_instance_id)` at `:1301-1303`, and `return session.exec(stmt).first()` at `:1305`) — returns ONE row (the FIRST binding for the instance).
- `daemon/repositories/source/repository.py:1282` `get_instance_mapping(source_id, external_user_id)` — the forward read; `:1344` `list_instance_mappings`.
- The armed derivation itself is a PURE function: `daemon/services/scheduling_service.py:680` `is_armed` — reusable as-is by any read surface.
- **NOT FOUND**: a repository function joining schedules→instance in one query (searched `daemon/repositories/source/repository.py` for a creator/mapping join — none).

#### B.1.3 Does (b') close the Addendum A residual gap? — **YES, explicitly**

**(b') closes it.** Addendum A §A.1.1b's residual was: *"a self-re-arming arm WITHOUT a window (e.g. an hourly disk-watch expressed as a `once` row the adapter re-arms) is NOT distinguishable today from a true one-shot"* — because the discriminator Lane C could find was the `chain` block (windowed only). **(b') removes `recurrence` from the predicate entirely**: *"ANY recurrence, including a rolling one-shot it re-arms. 'Recurring' is never inferred."* ⇒ the standing-duty class keys on **armed + bound** (`is_armed` + S2a/S2b), both of which exist as stored facts independent of `recurrence` and independent of the `chain` block. A re-arming `once` that is armed and bound IS standing-duty under (b'); a `once` that already fired and is disarmed/cancelled is NOT (no armed arm) ⇒ legacy-zombie territory. **The ONLY residual is cosmetic, not classificatory**: the CADENCE LABEL of a re-arming non-windowed `once` still reads "once" on the wire (`ScheduleDetail.recurrence` is derived only for the windowed chain — `DERIVED_CHAIN_RECURRENCE`, `daemon/services/scheduling_service.py:585`) — the arms row would show `cadence="once"` for an hourly re-arming arm unless the designer adds a derived label for it. **INFERRED**: honest rendering needs either the chain marker generalized beyond the windowed family, or an explicit `self_rearming` fact — the same open item A1 flagged, now scoped to RENDERING only (not classification).

### B.2 — Q4: five-class table + precedence

#### B.2.1 The five-class table under the NEW definitions

| Class | Definition (verbatim clause) | Signals today (path:line) | Precedence: code decides vs designer decides |
|---|---|---|---|
| **standing-duty (armed)** | (b') *"the instance has at least one schedule row that is `enabled` AND `armed` AND bound to it — ANY recurrence, including a rolling one-shot it re-arms. 'Recurring' is never inferred."* | `is_armed` `daemon/services/scheduling_service.py:680` (`def is_armed`, return at `:690`); binding S2a `daemon/tools/self_alarm.py:979` / S2b `daemon/services/scheduling_service.py:1180`; arm enumeration `daemon/repositories/source/repository.py:722`; reverse binding `:1295` | **CODE decides** — the predicate is fully evaluable from existing tables (B.1.2) |
| **current** | *"`/new` re-routes the chat"* — the instance the binding's mapping points at | `instance_mappings.agent_instance_id` (`daemon/repositories/source/models.py:153`); forward read `daemon/repositories/source/repository.py:1282`; reverse `:1295`; the `/new` write site `daemon/sources/mapper.py:408-419` (the mapping delete at `:419`) + `daemon/sources/registry.py:1254-1258` (sibling doc 02's citation, re-verified by Lane C in R2.1.1c) | **CODE decides** |
| **superseded** | (a') *"NEVER supersedes a standing-duty (armed) session"* ⇒ the superseded class now applies ONLY to non-armed non-current chat sessions | NOTHING today (no enum member `daemon/repositories/instance/models.py:20-31`; no column `:51-88`; no channel kind `daemon/services/observer_channel/writer.py:148-153`) — **proposed, unchanged from Addendum A** | **DESIGNER decides** the write-path shape; the READ signal is proposed |
| **legacy zombie** | (d') *"detached chat-origin instance with no armed schedule. Classification is ADVISORY until an explicit act runs."* | chat-origin: `instances.instance_metadata["source_type"]` + `["original_source"]` (`daemon/services/instance_messaging.py:4846-4863`, write-once) + the root predicate `daemon/tools/instance.py:3486`; "no armed schedule" = the B.1.2 predicate is FALSE for every schedule row | **CODE decides** the fact base; **the CLASS LABEL is ADVISORY** per (d') — the surface must render it as advisory (see B.4) |
| **husk** | unchanged from Addendum A (the never-dispatched detector) | `daemon/tools/instance_read.py:1284-1298` + `:1738-1771` Gate 0 (intent) + the six absence legs `:1551-1623` | **CODE decides** the detector; **DESIGNER decides the husk-vs-standing-duty precedence** — see (ii) below |

**(i) A CURRENT armed instance — how does the surface show it?** Both facts are true simultaneously and are **orthogonal** (the house's D-19 field model — `daemon/tools/instance_read.py:22-38`: separate fields, never folded into one enum). VERIFIED: nothing in the code forces a single label. ⇒ **DESIGNER DECISION (with recommendation)**: carry BOTH booleans (`is_binding_current`, `is_standing_duty`) + a display `class` label whose precedence is: `standing-duty` WINS over `current` for the COST view (the Emperor's concern is visible cost; an armed session must be loud whether or not it is current), while the binding view keeps `current` for the re-route semantics. The ruling's own text supports this: (a') *"NEVER supersedes a standing-duty (armed) session — **whether or not it is current**"* ⇒ the two axes are independent by design.
**(ii) A HUSK whose originating fire was schedule-fire — can it carry an armed schedule row "bound to it"?** **DECIDED FROM CODE: NO, in the common case.** The arm binds to its CALLER/CREATOR, not to the instance it spawns: the mapping row is keyed `(schedule_source_id, schedule_source_id)` → `agent_instance_id = caller_instance_id` (`daemon/tools/self_alarm.py:969-982`), and a NEW_INSTANCE fire spawns a FRESH instance per fire (`daemon/sources/adapters/scheduler.py:1490`, `:3040` — the non-reuse branch) with NO bound mapping row. A husk has ZERO turns (`daemon/tools/instance_read.py:1284-1298`), so it never called the self-alarm tool, so it never created an S2a row; and S2b names the creator, not the spawn. ⇒ a schedule-fire husk is a HUSK, not standing-duty. **UNDECIDED EDGE (marked, with the probe)**: a REUSE-mode bound instance that has an armed arm AND zero delivered fires would satisfy BOTH the husk predicate (no work rows) and standing-duty (armed+bound) — the code's husk detector would flag it today (empty evidence legs); the precedence (husk wins vs standing-duty wins) is a **DESIGNER DECISION**; Lane C's recommendation: **standing-duty wins** (an armed arm is the louder cost signal), and the husk detector gains an explicit standing-duty exclusion beside its by-design exclusion arm (`daemon/tools/instance_read.py:1834-1835`). Probe: run the B.1.2 predicate over the husk detector's flagged rows.
**(iii) "detached chat-origin" vs "non-current" — which fact proves "detached" TODAY?** **`get_instance_mapping_by_instance(agent_instance_id)` returning NONE** (`daemon/repositories/source/repository.py:1295-1305`): the `/new` branch DELETES the mapping row (**re-read by assembler: confirmed** — `daemon/sources/mapper.py:408-419`: the `force_new` branch logs `old_agent_instance_id={mapping['agent_instance_id']}` at `:415-417` and calls `self.source_repo.delete_instance_mapping(mapping["mapping_id"])` at `:419`) plus the sibling doc 02's registry citation `daemon/sources/registry.py:1254-1258`), so a detached instance is the target of NO binding row. "Chat-origin" is proven by `source_type` + `original_source` (`daemon/services/instance_messaging.py:4846-4863`) — which SURVIVE the delete (they live on the instance row). ⇒ **detached = chat-origin facts present ∧ the reverse-binding lookup is empty**. Caveat (VERIFIED): `get_instance_mapping_by_instance` returns `.first()` — an instance bound to MULTIPLE arms (several schedules) returns one row; the standing-duty predicate (B.1.2) must enumerate ALL mappings for the instance, not just the first.

### B.3 — Q4 / (a'): the three loudness channels

#### B.3.1 AUDIT ROW — verdict: **`instance_ops_audit` FITS, no new table, no new outcome value**

**VERIFIED — the substrate and its vocabulary:**
- `InstanceOpsAudit` (`daemon/repositories/instance_ops/models.py:50`): columns `id`, `created_at`, `created_by_instance_id`, `created_by_agent_id`, `action`, `target`, `reason`, `dry_run`, `before_snapshot` (JSONB — *"pre-act state (status, marker, children …)"* `:71`), `after_snapshot` (JSONB `:73`), `outcome` (`:74`: *"One of 'previewed', 'pending' (Tier-2 …)"*), `confirmed_target_id`, `provenance_class`, `provenance_depth`, `root_source`, `root_message_id`, `error_message` (*"The refusal text when `outcome != \"committed\"`"* `:88`), `preview_run_id`.
- The OUTCOME vocabulary is CLOSED and already contains the value this row needs: `daemon/repositories/instance_ops/repository.py:60-64` — `OUTCOME_PREVIEWED="previewed"`, `OUTCOME_PENDING="pending"`, `OUTCOME_COMMITTED="committed"`, **`OUTCOME_REFUSED="refused"`**, `OUTCOME_ERROR="error"` (**re-read by assembler: confirmed** — `OUTCOME_REFUSED = "refused"` at `:63`). The refusal writer: `daemon/repositories/instance_ops/repository.py:284` `write_refusal(...)` → `outcome=OUTCOME_REFUSED` at `:308` (**re-read by assembler: confirmed** — the `def write_refusal(` is at `:284`).
- **`action` is a FREE STRING in the write path** (VERIFIED: the write path passes `action` through with no closed-set check — `daemon/repositories/instance_ops/repository.py:90-140`; `ACTION_TERMINATE = "instance_terminate"` at `:68` is a constant, not a validator). ⇒ a NEW `action` value (e.g. `ACTION_SUPERSEDE_SKIP = "supersede_skip_standing_duty"`) trips NO closed-vocabulary pin (the behaviour tests pin the refusal TOKENS, not the action set — `tests/unit/test_instance_ops_behaviour.py:293-316` drives tools, not action enums).
- The ALTERNATIVE substrates, compared: `notify_audit` has `OUTCOME_REFUSED = "refused"` too (`daemon/repositories/notify_audit/models.py:86`, vocabulary `:79-86`) — but it is the NOTIFY-delivery ledger (semantically wrong for a supersede skip). The upgrade-journal refusal variant (`db_preflight_refused` → `journal_history_append`) is upgrade-domain. The dispatch-intent layer has NO audit table (it is a write-once metadata stamp — `daemon/services/dispatch_intent.py:4-10`).
- **The one real caveat (INFERRED)**: the actor of a `/new` skip is the CHAT INGRESS (the mapper/registry), not an `instance_ops` tool body — so the write is a NEW CALLER of the audit repository. The repository is callable from any service (plain `Session(self._engine)`), and the Tier-2 write-ahead pattern (`write_audit_ahead`, `outcome="pending"`, settle-after) is available if the skip needs a two-phase record; for a pure refusal one `write_refusal`-style row suffices. `before_snapshot` carries the loud payload: `{"predecessor_instance_id": <uuid>, "binding": {source_id, external_user_id}, "arms": [{label, recurrence, next_run_at_utc, armed}], "reason": "standing_duty"}`.
- **If a NEW table were chosen instead**, the migration rule applies: every new SQLModel table ships its own `daemon/migrations/versions/*.sql` (the blueprint's schema-audit rule — 119 files, zero exceptions).

#### B.3.2 COUNTER — verdict: **REGISTRABLE-WITH-RENAME → `ensemble_supersede_skipped_standing_duty_total`**

**VERIFIED — the naming convention:**
- `daemon/checkpoint_metrics.py:110` `_NAME_RE = re.compile(r"^ensemble_[a-z0-9_]+$")`; `_validate_metric_name` at `:547` raises on non-match (`:552-554`) — called by every `register_*` (`:1192`, `:1224`, `:1257`, `:1296`) (**re-read by assembler: confirmed** — the `_NAME_RE` literal at `:110`; `def _validate_metric_name` at `:547` with the "metric name is not canonical" raise at `:552-554`). ⇒ the literal name `supersede_skipped_standing_duty` is **REFUSED** (no `ensemble_` prefix). The charset allows the rest of the name verbatim.
- The house counter convention appends `_total` — three real precedents: `ensemble_checkpoint_list_total` (`daemon/checkpoint_metrics.py:1322`), `ensemble_checkpoint_read_ops_total` (`:1452`), `ensemble_checkpoint_read_rows_total` (`:1464`) (also `:1477`, `:1491`, `:1514`).
- **The registration site**: `register_counter` (`daemon/checkpoint_metrics.py:1179`) for a bare registry metric; `register_family_metric` (`daemon/services/metrics_query/wiring/registry.py:74`) ONLY if the query door must serve it as a family. **Which is required today**: this is an instance-lifecycle counter — F13 is *"the instance census (PARTIAL 19/29)"* (`daemon/services/metrics_query/wiring/w2.py:26-28`), and the w2 docstring states the gap: *"F13's wake-turn / lifecycle counters are NOT registered — they would need a NEW increment at a producer site (AD3). Their absence is pinned by the adjudication pack"* (`w2.py:33-35`). The absence pin: `tests/unit/metrics/test_metrics_family_w2.py:484` `assert "ensemble_instance_lifecycle_total" not in names` — it names THAT metric specifically, so a differently-named counter does NOT trip it verbatim, but the F13 route still means joining `FAMILY_SPECS` + the adjudication census (`tests/unit/metrics/test_metrics_family_adjudication.py:560` `assert len(verdicts) == 30`; `:575` `len(full) == 14`; `:576` `len(partial) == 6`; `:577`/`:581` `REGISTERED_FAMILIES` equality; `:469` `missing == []`; `:510` `unrecorded == []`). **The bare-`register_counter` route (family=None) avoids the family packs entirely — the counter renders in the Prometheus body without joining FAMILY_SPECS.** INFERRED: either route is legitimate; the bare route is the minimal-diff one, and the producer increments it directly at the skip site.
- **AM-2 labels (VERIFIED)**: `daemon/services/metrics_query/wiring/registry.py:104-110` — the helper **raises** when *"a declared label key has no value set — a key without one is char-checked only and can reach the per-metric cap with raw values"* (**re-read by assembler: confirmed** — the AM-2 raise spans `:104-108`; the "char-checked only … per-metric cap with raw values" wording is at `:106-107`). The registry's own three-tier enforcement folds unknown VALUES to the reserved bucket and counts rejections (`daemon/checkpoint_metrics.py:29-40`, the cap `ensemble_metrics_cap_rejected_total` `:1365`). ⇒ **the counter may NOT carry a free-form label** (instance id / binding key / source id would be refused by AM-2 in the wiring helper, or cap-rejected at the registry). It carries NO labels, or closed ones only (e.g. `reason` ∈ an explicit `allowed_values` set).
- **VOCABULARY_VERSION (VERIFIED)**: the bump contract keys on *"the frozen label set changed"* (`daemon/checkpoint_metrics.py:280-300`) — a new counter NAME is not a label value ⇒ **NO bump** for the counter itself; a bump is required ONLY if a new LABEL VALUE joins a frozen set (e.g. a new `outcome` value in `INSTANCE_STATUS_VOCABULARY`).
- **The pins that would redden on ANY new counter (VERIFIED)**: the committed structural-identity baseline — `tests/unit/metrics/baselines/metrics_exposition_baseline.txt` + the digest pin `BASELINE_SHA256 = "ce7b24a65206ec98a941308fe926e60e40139b5a8064ee48aac9ea9d705c9040"` at `tests/unit/metrics/test_metrics_capture_lane_read.py:41`, asserted at `:122-127` (*"the committed exposition baseline artifact changed — a new family or a new rendered series must NOT be introduced by this read site"*); the masking allowlist is exactly FOUR carriers (`tests/helpers/metrics_exposition_baseline.py:8-25`) and a new series is NOT one of them ⇒ **re-baseline + digest re-pin is a REQUIRED, disclosed act for any registration route**. The registration-surface pack `tests/unit/persistence/test_checkpoint_metrics_registry.py` (docstring `:1-25`: *"render emits every registered family … the three-tier never-exported enforcement … the frozen vocabularies still match their runtime sources (A1)"*) re-runs over the new metric.
- **EXACT FILE LIST to register this ONE counter** (bare-registry route):
  1. `daemon/checkpoint_metrics.py` — `ensemble_supersede_skipped_standing_duty_total = register_counter("ensemble_supersede_skipped_standing_duty_total", help="…")` (no labels, or closed labels with `allowed_values`);
  2. the producer increment at the `/new` skip site (`daemon/sources/mapper.py:408-419` / `daemon/sources/registry.py:1254-1258`);
  3. `tests/unit/metrics/baselines/metrics_exposition_baseline.txt` — RE-CAPTURED (the body grows by the new series);
  4. `tests/unit/metrics/test_metrics_capture_lane_read.py:41` — `BASELINE_SHA256` re-pinned to the new digest;
  5. a registration pin test (the house shape — e.g. beside `tests/unit/metrics/`);
  6. `.agents/tester/PACKS.md` — the append-only registration row.
  (If the query door must serve it: + `daemon/services/metrics_query/wiring/registry.py` `register_family_metric` + a `FAMILY_SPECS` row — and then the adjudication census values above must be re-derived.)

#### B.3.3 CONTEXT-INJECTION SEAM — NAMED (not designed)

**The seam: the `context` dict on the successor's dispatch → `_format_task_context` → a `context_kind="task_context"` HumanMessage.**
- `daemon/tools/instance.py:130` `_TASK_CONTEXT_MAX_CHARS = 4000`; `:133` `def _format_task_context(context: dict[str, Any]) -> str:` — *"Size cap: output is truncated to `_TASK_CONTEXT_MAX_CHARS` chars"* (`:141`), truncation applied at `:176-182` (with the loud `[... truncated, N chars total]` marker) (**re-read by assembler: confirmed** — `_TASK_CONTEXT_MAX_CHARS = 4000` at `:130`, `def _format_task_context(context: dict[str, Any]) -> str:` at `:133`).
- The stamp: the injected HumanMessage's `additional_kwargs` carry `injected_message=True` and `context_kind="task_context"` — **re-read by assembler: CORRECTED to `daemon/services/instance_messaging.py:6044-6045`** (the two keys sit in the `additional_kwargs={…}` dict at `:6043-6046`; the previously cited `:5058` is a project-context comment block, not the stamp — the blueprint contract's constant family is verified in this worktree at `daemon/services/context_messages.py:150` — *"…and `context_kind`, never by index or title"* — the downstream consumers key on the STAMP).
- **Why zero LLM calls**: the line is ASSEMBLED into the successor's opening turn as a stamped HumanMessage — it is prompt text, never a separate model invocation.
- **Can it target the successor specifically? YES** — the context rides THAT dispatch (the successor's first turn after `/new` re-routes the chat).
- **What would have to write it at `/new` time**: the `/new` site `daemon/sources/mapper.py:408-419` — the `force_new` branch already holds the predecessor id in hand (**re-read by assembler: confirmed** — `old_agent_instance_id={mapping['agent_instance_id']}` is logged at `:415-417`, before `self.source_repo.delete_instance_mapping(mapping["mapping_id"])` at `:419`) ⇒ the predecessor UUID + its arms (`ScheduleDetail.label/recurrence/next_run_at_utc`, `daemon/services/scheduling_service.py:220-229`) must be threaded into the successor's spawn/dispatch context there (**INFERRED**: a producer-side addition at that one site; one line is far below the 4000-char cap).
- **Candidates compared (named only, per the brief)**:
  | Candidate | Where | What it can target | Constraint |
  |---|---|---|---|
  | **task-context dict (NAMED)** | `daemon/tools/instance.py:130/133`; stamp `daemon/services/instance_messaging.py:6044-6045` | THE successor's own dispatch | 4000-char cap; one HumanMessage |
  | graph context-injection middleware | `daemon/services/context_messages.py` (`_build_snapshot_digest_message` `:437`, `_maybe_memoir_briefing_message` `:540`; the `context_kind` stamping regime `:150`, `:200-244`) | any turn of any instance (assembled messages, zero LLM calls) | keyed on compaction/memoir/ambient triggers — NOT on a `/new` event; threading a one-off line needs a new trigger |
  | shared-context file seam (`list_context`/`read_context`) | the shared context dir keyed by the tree-root `CONTEXT_KEY` | the tree root's consumers | tree-scoped, not successor-specific; a file write at `/new` time |
  | project-blueprint injection | the blueprint matcher (per project) | every instance of the project | per-PROJECT, not per-instance |
  | `[SYSTEM CONTEXT: …]` family | the runtime's system-context blocks (project/POK/KV) | tree/project-scoped | same as above |

### B.4 — Q4 / (d'): legacy zombie is ADVISORY

**INFERRED (anchored to the cited precedents):** (1) The read surface must RENDER the legacy-zombie class as a label with no authority — the house's own shape for this is the husk detector's *"This NEVER repairs anything. It reports what looks sick so you can decide what to do; the acts are separate tools"* (`daemon/tools/instance_read.py:1278-1280`) — i.e. the census payload carries the class + the evidence, and the ACT is a separate, audited tool. (2) No automatic release, no automatic supersede: the Addendum A §A.2.3 census stays read-only (`instance_read`-family detector, new class beside `never-dispatched-husk` at `daemon/tools/instance_read.py:1284`), and the only writer remains the explicit retire act (Addendum A §A.2.3 — `instance_retire`, dry-run default True, `instance_ops` Tier-2 audit, `daemon/tools/instance_ops.py:1501-1526` precedent). (3) "Until an explicit act runs" also means the ADVISORY label must survive INTO the act's preview: the retire tool's dry-run preview reports the same classification it would act on (`act_gate`/`act_gate_would_pass` precedent, `daemon/tools/instance_ops.py:52-58`), so the operator confirms on evidence, not on the label's authority. (4) The audit row for any eventual act is already specified (B.3.1: `instance_ops_audit`, `outcome="refused"`/`"committed"`, `before_snapshot` carries the arms) — the advisory census and the audited act are two surfaces of the same facts.

### B.5 — UNDECIDED

| # | Item | Probe | Lane C's recommendation | Tag |
|---|---|---|---|---|
| U18 | **Husk-vs-standing-duty precedence for a REUSE-mode bound instance with an armed arm and ZERO delivered fires** (satisfies both predicates today) | Run the B.1.2 predicate over the husk detector's flagged rows (`daemon/tools/instance_read.py:1284-1298`, rows `:1474-1488`) | **standing-duty wins** (the armed arm is the louder cost signal) + the husk detector gains an explicit standing-duty exclusion beside its by-design exclusion arm (`:1834-1835`) | INFERRED (the edge case itself is INFERRED; the code facts are VERIFIED) |
| U19 | **The display `class` label's precedence when an instance is BOTH current and standing-duty** | — | carry BOTH booleans + a label where `standing-duty` wins for the COST view, while the binding view keeps `current` | INFERRED |
| U20 | **The `class` label: derived at read time or persisted?** D-19 argues for DERIVED; a persisted class needs a column/migration and can drift from the binding truth | — | derive at read time; persist only the positive facts (`superseded_by`/`superseded_at`) | INFERRED |
| U21 | **Does the audit row need a NEW `action` value, or does `action="supersede_skip_standing_duty"` suffice on the free-string column?** | — | use the free-string `action` (no closed-set pin trips; `daemon/repositories/instance_ops/repository.py:90-140`) — **the literal name `supersede_skipped_standing_duty` is the ruling's counter token; the registrable metric name is `ensemble_supersede_skipped_standing_duty_total`** | VERIFIED (free-string action) / INFERRED (the recommendation) |
| U22 | **Does the `/new` skip write the audit row as `outcome="refused"` (one write) or as a Tier-2 `pending`→`settle` pair?** | — | one `write_refusal`-style row suffices for a pure skip; the Tier-2 pair is needed only if the skip mutates something | VERIFIED (both mechanisms exist) / INFERRED (the recommendation) |
| U23 | **Does the counter take the bare-`register_counter` route (no family) or the F13 query-door family route?** | — | the bare route (minimal diff; avoids `FAMILY_SPECS` + the adjudication-census re-derivation) | VERIFIED (the two routes + the census values) / INFERRED (the recommendation) |
| U24 | **What exactly does the successor's context line say** (predecessor id · arms label · cadence · next fire)? | — | one line, assembled at `daemon/sources/mapper.py:408-419` and threaded through the `context` dict (≤ 4000 chars); the seam is NAMED, the wording is the designer's | INFERRED |

**Addendum B notes (assembler):** every claim keeps its `path:function:line` + VERIFIED/INFERRED/NOT FOUND tag from Lane C's R3 findings; the re-read sites are marked **"re-read by assembler: confirmed"** or **"CORRECTED to …"** inline. One citation was **CORRECTED** by the assembler: the `context_kind="task_context"` stamp is at `daemon/services/instance_messaging.py:6044-6045`, not `:5058`. Full instance UUIDs throughout. No citation points at the stale checkout.

---

## Addendum C — Design caution 00:15Z + pointer 00:25Z (binding)

> **Provenance:** Lane C (`8e96d694-0103-4d7d-bf1e-9552f6446f93`), sub-investigation R4, appended by the assembler (`55a70eb5-d619-4732-8aee-c8105016ab5d`). Date 2026-12-13 (UTC). Worktree `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle`, HEAD `8990fffde3db0cda96302e9b3ea10e87de84b6c3`. **NO worktree; NO DB; NO query run; no instance touched — `797c93b3-cab3-47c4-b251-6f9dc0395d87` untouched (READ-ONLY, referenced by UUID only).**

**Binding text — the caution (00:15Z), VERBATIM:**
> "Tonight a sanctioned retire run (`worktree_retire.py --execute`, 22:41:12Z) was executed IN-SEAT: it carried NO job row and NO typed `kind=` token, so the cross-project census read 'no reclaim lane in flight' WHILE a reclaim was live. The general property for everything this lane designs: EVERY lifecycle act — supersede, skip, release, retire — must be visible on the surface that exists to prevent a second actor. That means an auditable record with a typed reason written AT the moment of the act, never only in the actor's own transcript or context. The supersession record (the D6/D12 record of what was released) is that surface."

**Binding text — the pointer (00:25Z), three points, VERBATIM:**
> (1) "REUSE A TYPED-TOKEN CONVENTION; do not mint a third. The house already has one — the disk lane's typed token, carried as the FINAL NON-EMPTY LINE of a commission message and matched by type across projects. That convention came with a rule the plan inherits VERBATIM: a token that is indented, or that is not the final non-empty line, is invisible forever (the parser does no lstrip, and mid-string forms return None). If the supersede record carries a typed reason for a second actor to match, it must be token-shaped under a rule that actor can actually parse — and the rule must be stated where that actor reads it."
>
> (2) "The surfaces a second actor can read TODAY, so 'in flight' and 'done' can land in one of them rather than in a new place: the instance-ops audit ledger (Tier-1 same-transaction / Tier-2 write-ahead — it already carries acts, verdicts and provenance fields); the board (append-only notes — a successor session inherits them); and the mission/job row (what the disk census reads). The in-seat retire run wrote NONE of them, which is precisely why the census read 'nothing in flight' — so the supersede record must land in one of these three, and the plan must name which."
>
> (3) "The supersede's own provenance is USER-ORIGIN: `/new` is the Emperor's action in the chat. The audit row must carry that provenance (as the live-restart lane does), so a later reader can tell a user-authorised supersede from a system-initiated one."

### C.1 — The explicit question

**"Who else can see that a supersede is in flight, or has happened?"** — Today the answer for a `/new` is **nobody outside the actor**: the mapping row is deleted (`daemon/sources/mapper.py:408-419`) and nothing durable, typed, or cross-project-visible records the act (the same blind spot the incident exposed for the retire run, `scripts/maintenance/worktree_retire.py:536` — stdout prints and a local document only; **no journal append, no ledger row** — VERIFIED). The answer this addendum designs toward: the supersede record lands on a surface a second actor can READ (C.2/C.3/C.4), carries a typed reason in the house's existing token convention (C.5), is written AT the moment of the act in the write-ahead model (C.6), and carries user-origin provenance (C.7). The per-class read surface that shows the FIVE classes (Addendum A §A.1 / Addendum B §B.2) is the projection; the supersession record is the underlying act surface they both read.

### C.2 — Existing audit/log surfaces a second actor can read

| Surface | Table / rows | What it carries | Can it hold an IN-FLIGHT state (tombstone written, releases pending)? | Read route (path:function:line) |
|---|---|---|---|---|
| **instance_ops_audit** | `instance_ops_audit` (`daemon/repositories/instance_ops/models.py:93`; columns `:50-92`: id, created_at, created_by_instance_id, created_by_agent_id, action, target, reason, dry_run, before_snapshot JSONB, after_snapshot JSONB, outcome, confirmed_target_id, provenance_class, provenance_depth, root_source, root_message_id, error_message, preview_run_id) | acts + verdicts + provenance + JSONB snapshots | **YES — `outcome="pending"` IS the in-flight state** (Tier-2 write-ahead, `daemon/tools/instance_ops.py:31-38`) | writers: `write` (`daemon/repositories/instance_ops/repository.py:98`, outcome default `committed`), `write_audit_ahead` (`:186`, `outcome="pending"`), `write_preview` (`:267`, `outcome="previewed"`), `write_refusal` (`:284`, `outcome="refused"`); readers: `count_committed_terminates` (`daemon/repositories/instance_ops/repository.py:328` — **re-read by assembler: confirmed**, the `def` at `:328` and the D-16 budget docstring at `:329`), `count_committed_protected_terminates` (`:347`), `count_pending` (`daemon/repositories/instance_ops/repository.py:374` — **re-read by assembler: CORRECTED to :374**; Lane C's `:373` is the preceding line; the docstring *"Rows still sitting at ``outcome="pending"`` (W4)"* is at `:375`) |
| **notify_audit** | `notify_audit` (`daemon/repositories/notify_audit/models.py:134`); outcomes `:79-86` (`accepted`, `dispatched`, `delivery_failed`, `rate_limited`, `delivery_unknown`, `refused`) | the notify-delivery ledger | **NO** — no pending/in-flight outcome; and it is a NOTIFY-domain ledger (semantically wrong for a lifecycle act) | the notify ledger's own readers |
| **dispatch_intent stamp** | `instances.metadata["dispatch_intent"]` (`daemon/services/dispatch_intent.py:38` — **re-read by assembler: confirmed per Addendum-A correction**; kinds `:42-44`; stamp body `:81-89`) | a MINT-time, WRITE-ONCE birth fact (*"one JSON key written by the spawn transaction … a second merge with a DIFFERENT `kind` raises `DispatchIntentConflict` INSIDE that transaction"*, `dispatch_intent.py:4-10`) | **NO** — it describes a birth, never an act | `intent_kind(metadata)` (`daemon/services/dispatch_intent.py`, consumed by `daemon/tools/instance_read.py:1763-1771`) |
| **observer channel** | `events.jsonl` (append-only) + `state.json` (atomic snapshot) at `<install_root>/.agents/shared/state/` (`daemon/services/observer_channel/__init__.py:34-40`); kinds `KNOWN_KINDS` (`daemon/services/observer_channel/writer.py:148-153` — 4 values) | a durable append-only event trail | **PARTIAL** — an append-only SEQUENCE can carry "act started" then "act finished" (two kinds), but there is no in-flight FIELD and no queryable "is one in flight" predicate; the snapshot belongs to the RAM guard | `read_events` / `find_events` (`daemon/services/observer_channel/reader.py`); the RAM-guard lane is the other writer |
| **job_queue_items + AdmissionState** | the work queue; `AdmissionState` (`daemon/repositories/job_queue/models.py:21-40`: `QUEUED` / `ACTIVE` / `DONE` / `DEAD`) | work items | **YES** (`ACTIVE` = in-flight) — but it is a WORK queue, and the incident's gap was precisely the ABSENCE of a job row | the queue repositories |
| **report_injections** | the durable pending-delivery set; the state machine at `daemon/repositories/report_injection/models.py:37-62` (`[*] → PENDING`; `DEFERRED → PENDING` recovery claim; `PENDING → INJECTED`; `PENDING → TASK_DELIVERED`; forbidden transitions enforced by guarded `WHERE state='PENDING'` claims) | a durable pending delivery with a guarded recovery path | **YES** — `PENDING`/`DEFERRED` = in flight | the report-injection repository |
| **question_paused durable set** | the deliberate-pause tombstone set (`daemon/services/question_pause_set.py`) + the stale-pause selector in the instance repository | a tombstone + release + selector trio | **PARTIAL** — the tombstone is the in-flight-ish marker, the release settles it | `daemon/services/question_pause_set.py`; selector `daemon/repositories/instance/repository.py` (the stale-pause reader) |
| **upgrade journal** | `pending_op` — *"null \| D-FA1.1 record (ONE op at a time)"* (`daemon/tools/upgrade_journal.py:48`) + the history trail via `journal_history_append(install_dir, event, detail)` (`:1691`) | ONE armed-op record in a SHARED durable journal + a typed event trail | **YES — the closest precedent to "an act is in flight"**; the sweep disposes it | `clear_pending_op` (`:924`), `_pending_op_bound_to_txn` (`:747`), the `reconcile_pending_op` sweep (`:613`) |
| **husk_recovery_ledger** | `husk_recovery_ledger` (`daemon/repositories/husk_recovery/models.py:113`) — APPEND-ONLY event ledger: typed `kind` (CHECK-constrained, `:115-118` — **re-read by assembler: confirmed**), typed `classification` (CHECK, `:119-122`), `actor`, `boot_id`, `engine_job_id`, `idempotency_key` (unique where not null, `:128-133`), `instance_id` | a cross-project-visible ACT TRAIL, fail-closed at the storage layer | **YES — via a kind SEQUENCE** (an act-intent row + its terminal row); the in-flight predicate is *"an intent row exists without its terminal row"* | the husk-recovery repository |
| **the board** | durable GLOBAL work items (`daemon/tools/board_tools.py:36-38`) | work items a successor session inherits | **NO** — a work board, not an act ledger; no lifecycle-act vocabulary (no `__tablename__ = "board…"` table found — the board's storage is service-owned) | `daemon/tools/board_tools.py` (`board_list`/`board_get`); `daemon/services/board_service.py BoardService` |
| **the LIVE incident surface** | `scripts/maintenance/worktree_retire.py` (2,972 lines; docstring `:10-14`: *"DEFAULT IS DRY-RUN. `--execute` is the only mode that mutates the worktree"*) | stdout prints (`:536` — **re-read by assembler: confirmed** — `print(json.dumps({"error": …}))`; also `:555`, `:2604`) + a local census/receipt document (`:2202`, `:2737`) | **NO — THE GAP**: no journal append, no typed `kind=` token, no job row ⇒ a cross-project census reading the shared journal read *"no reclaim lane in flight"* while a reclaim was live (the front door's incident, confirmed against the script's own code) | the script's own stdout/document |

**⇒ BEST MODEL for the supersession record (the D6/D12 record of what was released): the `husk_recovery_ledger` SHAPE** (VERIFIED + INFERRED): it is the only surface that is simultaneously (a) an append-only ACT TRAIL, (b) typed at the STORAGE layer — the CHECK constraints make the vocabulary fail-closed (`daemon/repositories/husk_recovery/models.py:115-122`; the vocabulary is *"mirrored in BOTH this docstring AND `daemon/migrations/versions/20261128_132500_create_husk_recovery_ledger.sql`"*, `:12-14`), (c) crash-aware (`boot_id`) and dedupe-aware (`idempotency_key`), and (d) able to express "released WHAT" as one row per released releaser.
**⇒ Is an in-flight state representable there TODAY? YES, but ONLY as a KIND SEQUENCE (no dedicated field):** an act-intent row (kind = the act) followed by per-releaser rows (kind = the release) and a terminal row (kind = the outcome). The "is one in flight?" predicate is therefore *"an intent row exists with no terminal row for the same `idempotency_key`"* — the same shape as `instance_ops_audit`'s `outcome="pending"` rows (`daemon/repositories/instance_ops/repository.py:374`).

### C.3 — The three candidate surfaces named by the front door

| Surface | Typed kind + reason | User-origin provenance | In-flight vs done | Second-actor read route | SHAPE-SENSITIVE to the token rule? | What it needs to change |
|---|---|---|---|---|---|---|
| **(a) instance_ops_audit** | typed `outcome` (`daemon/repositories/instance_ops/repository.py:60-64`: previewed/pending/committed/refused/error); free-text `action` (`:68` `ACTION_TERMINATE`); `reason` (required free text); `before_snapshot`/`after_snapshot` JSONB (`daemon/repositories/instance_ops/models.py:71-73`) | **YES** — `provenance_class`/`provenance_depth`/`root_source`/`root_message_id`/`confirmed_target_id` (`daemon/repositories/instance_ops/models.py:76-86`) | **YES** — `outcome="pending"` (Tier-2, `daemon/tools/instance_ops.py:31-38`) | `count_pending` (`repository.py:374`), `count_committed_terminates` (`:328`), `write_refusal` (`:284`), `write_audit_ahead` (`:186`), `write_preview` (`:267`) | **NO** — structured columns; a record is matchable by SQL, not by token shape | **Nothing new** — a new `action` constant + a new `outcome` value only if desired (the existing `refused`/`pending`/`committed` suffice) |
| **(b) the board** | durable GLOBAL work items (`daemon/tools/board_tools.py:36-38`: *"the board is durable, global, and shared by every Ari instance"*) — `board_create`/`board_update`/`board_list`/`board_get`; the board is **PRIVILEGED** and double-gated (`board_tools.py:20-31`, `_is_board_authorized`) | the note text can SAY so, but there is no provenance column | **NO** — a work board, not an act ledger | `daemon/tools/board_tools.py` (`board_list`/`board_get`); `daemon/services/board_service.py BoardService` | **NO** — structured rows (title/body/status), not free-text dispatch instructions; no token anchoring | A new item kind (e.g. `supersede_record`) or a dedicated column; the board is the "successor session inherits them" surface (`board_tools.py:36-38`) |
| **(c) the mission/job row** | the durable pending-delivery surface is `report_injections` (`daemon/repositories/report_injection/models.py:37-62`: `PENDING`/`DEFERRED`/`INJECTED`/`TASK_DELIVERED`, with guarded `WHERE state='PENDING'` claims `:18,45`); plus `job_queue_items` `AdmissionState` (`daemon/repositories/job_queue/models.py:21-40`: `QUEUED`/`ACTIVE`/`DONE`/`DEAD`) | no provenance columns | **YES** — `PENDING`/`DEFERRED`/`ACTIVE` are in-flight states | `daemon/repositories/report_injection/repository.py` (claim methods); `daemon/services/mission_resolver.py` (the mission projection); the boot reconcile reads `job_queue_items` | **NO** — structured columns | A new status value or a new row kind; but the incident's gap was precisely the ABSENCE of a job row — requiring one is what failed |

### C.4 — Where the supersession record should land (OPEN designer question — the tension, not a silent pick)

**The front door constrains the record to ONE of the three surfaces above** (pointer point (2), verbatim: *"the supersede record must land in one of these three, and the plan must name which"*).

**Lane C's recommendation (INFERRED): the instance_ops_audit ledger, on the Tier-2 write-ahead model.** Reasons: (1) it is the only surface of the three that already carries an IN-FLIGHT state (`outcome="pending"`, `daemon/repositories/instance_ops/repository.py:61`); (2) it already carries user-origin provenance (`provenance_class`/`provenance_depth`/`root_source`/`root_message_id`/`confirmed_target_id`, `daemon/repositories/instance_ops/models.py:76-86`); (3) it already carries a typed `action` + `reason` + `before_snapshot`/`after_snapshot` JSONB; (4) the second actor reads it via `count_pending` (`:374`) and the per-target reconciliation read (`:395`) — **zero new migration, zero new table**.
**How the other two learn about it:** the board gets a pointer note (a `board_create` by the successor's opening context, gated by the board's double layer — `daemon/tools/board_tools.py:20-31`); the mission/job row gains **nothing new** (the supersede is NOT a job — the incident's lesson is that requiring a job row is what created the blind spot).

**THE TENSION (stated, not resolved):** R4.1 (C.2) named the **husk-ledger SHAPE** (typed `kind` CHECK-constrained, `actor`, `boot_id`, `idempotency_key`) as the best MODEL for the record — which would mean a **NEW table** with its own `daemon/migrations/versions/*.sql` (the house rule: every new SQLModel table ships its own `.sql`; the migration file set is the schema-audit trail). So the designer chooses between:
- **(a) reuse `instance_ops_audit`** — cost: a new `action` constant + the caller wiring at the `/new` site; benefit: zero migration, in-flight state, provenance, JSONB snapshots, a per-target read — **but** the ledger's `action` is free-text and its `outcome` vocabulary is generic, so the supersede-specific vocabulary lives in the `action` string and the snapshot JSON, not in a CHECK constraint.
- **(b) a NEW supersession ledger in the husk-ledger shape** — cost: one new `daemon/migrations/versions/*.sql` + a new SQLModel + a new repository + its own pins; benefit: storage-layer fail-closed typed `kind`/`classification`, `boot_id`/`idempotency_key` crash/dedupe awareness, one row per released releaser (the D6/D12 record verbatim).
**DESIGNER DECISION (UNDECIDED U24b):** (a) or (b). Lane C's recommendation is (a) for the FIRST ship (zero migration, everything the front door asked for already exists) with (b) as the documented end-state if the supersede vocabulary grows past what an `action` string + JSONB can carry honestly.

### C.5 — Typed-token convention to reuse (do not mint a third)

**The matcher (VERIFIED; re-read by assembler: confirmed):** `scripts/maintenance/disk_inflight_detector.py:748 extract_kind_token(text: str | None) -> str | None:` — body `:758-769`:
```python
lines = text.rstrip().splitlines()
while lines and not lines[-1].strip():
    lines.pop()
if not lines:
    return None
final = lines[-1].rstrip()
match = re.fullmatch(r"kind=([a-z][a-z-]*)", final)
if match:
    return match.group(1)
return None
```
**The token constants — re-read by assembler: CORRECTED to `:732-733` and `:736`** (`KIND_TOKEN_RECLAIM = "worktree-reclaim"` at `scripts/maintenance/disk_inflight_detector.py:732`; `KIND_TOKEN_DISK = "disk-cleanup"` at `:733`; `CLEANUP_KIND_TOKENS = frozenset({KIND_TOKEN_RECLAIM, KIND_TOKEN_DISK})` at `:736` — Lane C's `:734/:735` were the two comment lines above); the anchor comment at `:737-746`: *"The contract's anchor (FINAL non-empty line only): `^kind=([a-z][a-z-]*)$` … Nothing before it, nothing after it on that line. Trailing whitespace is accepted (the line is rstrip()-ed). A token on any line that is NOT the final non-empty line does NOT count."*

**THE RULE, VERBATIM (from `agents/giter/skills-template/worktree-reclaim.md` — re-read by assembler: CORRECTED to `:40` for the rule sentence and `:46` for the counter-examples; Lane C's `:41-44` pointed at the fenced example that FOLLOWS the rule):**
> "The in-flight detector recognises the typed token ONLY as the FINAL NON-EMPTY LINE of the commission text, matching `^kind=[a-z][a-z-]*$` exactly — nothing before it, nothing after it on that line, and **NO LEADING WHITESPACE** (the parser does `lines[-1].rstrip()` and NO `lstrip`, so an indented token is a miss)." (`agents/giter/skills-template/worktree-reclaim.md:40`)
>
> **The counter-examples (same doc, `:46`):** a mid-string form (`COMMISSION — kind=worktree-reclaim — …`) and an INDENTED form (four leading spaces) both return `None`; *"Trailing text after the token, the colon form (`kind: worktree-reclaim`), uppercase, underscores, or digits are all `None` too."* The doc also warns: an indented token is as invisible as a mid-string one — the row is **INVISIBLE FOREVER** if created after `2026-12-01T05:52:43.970991Z` (the legacy fallback is gated to earlier rows ONLY).

**Where the rule is documented (VERIFIED):** `agents/giter/skills-template/worktree-reclaim.md:40-46` — per the doc's own note at `:34-35` (re-read: `:34-35` = *"A known gap in that other lane … Until it is fixed there, this skill's fence is the only place the rule is written down in a reviewable form."*), it is **the only place the rule is written down in a reviewable form**; the maintenancer lane carries the same gap. **The rule must ALSO be stated where the SECOND ACTOR reads it** — i.e. in the supersession record's own docstring / the skill that authors it — otherwise the second actor cannot parse the token (pointer point (1), verbatim: *"the rule must be stated where that actor reads it"*).

**The pin test (VERIFIED; re-read by assembler: CORRECTED — `GRAMMAR = re.compile(r"kind=([a-z][a-z-]*)")` is at `tests/unit/test_skill_dispatch_grammar.py:58`, not `:35` (`:35` is inside the module docstring); the `DISPATCHING_SKILLS` map is at `:65`, not `:43-48` (that range is the docstring's registration-requirement sentence); `_rendered_kind_lines` at `:92`, `_indented_kind_lines` at `:102`, Part-1 test at `:122`, Part-2 (real-parser, `pytest.importorskip`) at `:156`, the any-skill-mentioning-kind registration test at `:233-248`)** — Part 1 always runs (non-vacuous); Part 2 is decisive on the merged tree.

**Existing token values (VERIFIED):** `worktree-reclaim`, `disk-cleanup` (`scripts/maintenance/disk_inflight_detector.py:732-733`).
**Proposed supersede tokens in the SAME shape (INFERRED):** `kind=supersede`, `kind=supersede-skip`, `kind=supersede-release` (lowercase letters and hyphens only, per `^kind=[a-z][a-z-]*$`). The supersede record's typed reason must be authored as the **FINAL non-empty line** of whatever text a second actor reads — an indented or mid-string token is invisible forever.

**TWO LAYERS OF ONE CONVENTION (explicit):** the commission-message token (`kind=…` as the final non-empty line, matched by `extract_kind_token`) is the layer for **actors that match messages across projects**; the **durable-record kind vocabulary** is the layer for the **stored record** — from R4.1.2: `supersede_intent` (the write-ahead intent row) → `superseded` (the terminal row), `supersede_skipped_standing_duty` (the skip), `released` (one row per released releaser — the D6/D12 record). **`supersede_skipped_standing_duty` is byte-identical to the counter name's suffix** (`ensemble_supersede_skipped_standing_duty_total`, Addendum B §B.3.2) — one vocabulary, two surfaces, by the front door's own naming. The two layers must be declared together wherever the supersession record's schema/skill is written.

### C.6 — Written at the moment of the act

**Both write models, verbatim (`daemon/tools/instance_ops.py:18-38`):**
> "A destructive act that cannot be audited DOES NOT HAPPEN.
> The audit boundary is a TWO-TIER property (D-15), stated per tool:
> * **Tier 1 — true same-transaction.** `instance_terminate` (via the additive `audit_sink` hook inside the lifecycle service's own `WriteGuardSession`) and `instance_mark(protect|suspect)` (via the optional `session=` on `repo.set_metadata`). The act and its audit row commit TOGETHER or NEITHER commits.
> * **Tier 2 — write-ahead.** `instance_nudge` / `instance_answer` / `instance_dismiss` / `instance_reclaim` / `instance_mark(park)` INSERT the audit row FIRST with `outcome="pending"`, run the act, then UPDATE the row. A crash mid-act leaves a durable `pending` row — the ledger always contains the intent, and the true outcome is read from INSTANCE STATE, not from the ledger."

**⇒ A supersede needs TIER-2 (write-ahead) (INFERRED):** the supersede's releases span subsystems (the arm rows, the deferred-delivery row + its config-JSON bookkeeping, the mapping row, the instance row) — they CANNOT be one transaction, so a same-transaction row (Tier-1) is impossible; **the write-ahead intent row IS the durable tombstone**, and the boot reconcile heals the pending act from INSTANCE STATE (the family's own rule: *"the true outcome is read from INSTANCE STATE, not from the ledger"*, `daemon/tools/instance_ops.py:35-36`). Healing precedents: `count_pending()` (`daemon/repositories/instance_ops/repository.py:374`), the family's per-target reconciliation read (`:395`), and the upgrade-journal's `reconcile_pending_op` sweep (`daemon/tools/upgrade_journal.py:613`) + `_pending_op_bound_to_txn` (`:747`).

### C.7 — User-origin provenance

**The live-restart lane's precedent (VERIFIED; re-read by assembler: confirmed):**
- `daemon/tools/upgrade_journal.py:8006` `_USER_ORIGIN_EXACT: frozenset[str] = frozenset({"api"})`.
- `daemon/tools/upgrade_journal.py:8010-8012` `USER_ORIGIN_CHAT_SOURCE_TYPES: frozenset[str] = frozenset({"telegram", "slack", "discord", "whatsapp"})`.
- `daemon/tools/upgrade_journal.py:8028-8080` `def classify_user_origin(source, registry_get) -> tuple[bool, str]` — *"THE single source of truth for user-origin classification (verdict §4)"* (`:8032`); the logic: exact full-string `"api"` ⇒ `exact:api`; reserved internal lanes (`is_reserved_source`) ⇒ refused FIRST; `segment = source.split(":", 1)[0]`; registry lookup; `st.source_type` must be in `USER_ORIGIN_CHAT_SOURCE_TYPES`; returns `registered-chat:{st_value}` or a bounded refusal token. Fail-closed on every failure mode (never raises).
- Stamp site: `daemon/manager.py:2357` (**re-read by assembler: confirmed** — the comment names `upgrade_journal.classify_user_origin` as "the single source of truth: exact \"api\" + registry-backed chat source_type — verdict §4"); also `daemon/manager.py:6796`/`:6823`, `:12991`; `daemon/tools/prompt_assent.py:183`, `:1077`, `:1085`.

**How the same shape attaches to a `/new`-initiated supersede row (VERIFIED identifiers + one LOAD-BEARING GAP):**
The `/new` site is `daemon/sources/mapper.py:408-419` (the `force_new` branch): `self.get_mapping(source_id, external_user_id)` at `:410`, then `self.source_repo.delete_instance_mapping(mapping["mapping_id"])` at `:419`; `mapping["agent_instance_id"]` (the predecessor UUID) is logged at `:415-417`.
- **AVAILABLE at that site (VERIFIED):** `source_id` and `external_user_id` (the binding-key components — params of `get_or_create_instance`), and the predecessor's `agent_instance_id` (`:415-417`).
- **NOT AVAILABLE (LOAD-BEARING GAP, INFERRED):** `root_source` / `root_message_id` — the audit row's provenance shape (`daemon/repositories/instance_ops/models.py:80-86`). Those live in the DISPATCH path's message context (`daemon/services/instance_messaging.py` — the `original_source` write-once at `:4846-4863`), NOT in the mapper; the mapper receives `source_id`/`external_user_id` but not the triggering message's source or message id.
- ⇒ **TWO OPTIONS (the choice is a DESIGNER DECISION — UNDECIDED U24c):** (a) the `/new` site receives the message's source/user identifiers from the registry's dispatch path (threading the chat provenance down to the mapper); or (b) the supersede audit row carries only `source_id`/`external_user_id` + a `provenance_class="direct"` stamp derived from the chat adapter's source_type **using `classify_user_origin` itself** (with the registry's `get` passed in), and `root_message_id` is left NULL — disclosed as a limit. Either way `provenance_class` (user-origin) vs `"inherited"`/`"system"` is what later lets a reader tell a **user-authorised supersede** from a **system-initiated one** — the front door's requirement (pointer point (3)), met by the column that already exists.

### C.8 — Q7: pin shape for a token-shaped typed reason (describe only; do not write the test)

**The convention to follow**: `tests/unit/test_skill_dispatch_grammar.py` — Part 1 ALWAYS RUNS (non-vacuous), Part 2 decisive on the merged tree via `pytest.importorskip` (loud reason naming the missing module). The assertion shape for a supersede/skip/release token:
1. **RAW extraction** (no stripping): a `_rendered_kind_lines`-style filter — `[line for line in text.splitlines() if GRAMMAR.fullmatch(line)]` where `GRAMMAR = re.compile(r"kind=([a-z][a-z-]*)")` (**re-read by assembler: CORRECTED to `:58`**).
2. **Bare, un-indented**: `assert GRAMMAR.fullmatch(line)` (the line's RAW content full-matches `^kind=[a-z][a-z-]*$`); `assert not _indented_kind_lines(text)` (`:102`).
3. **Matched by the REAL parser**: `extract_kind_token(raw_text) == expected_type` (`scripts/maintenance/disk_inflight_detector.py:748`), fed RAW as the FINAL non-empty line.
4. **Counter-examples return None**: `extract_kind_token(indented_text) is None`; `extract_kind_token(midstring_text) is None`; also the colon form, uppercase, underscores, digits, trailing text (`agents/giter/skills-template/worktree-reclaim.md:46`).
5. **Coverage pin**: every skill/template that authors a supersede/skip/release commission token must be registered in the `DISPATCHING_SKILLS`-style map (**re-read by assembler: CORRECTED to `tests/unit/test_skill_dispatch_grammar.py:65`**) plus the any-skill-mentioning-kind registration test (`:233-248`) — so a future skill cannot carry the token without the instruction.
**Non-vacuous under "remove the fence ⇒ the pins redden":** the A/B + mutation-leg procedure is Q7.6 (step 0 = the disk fence, `df --output=avail -B1 /home/nea` vs 12,884,901,888 B); the mutation is "delete the token line from the skill / make it indented" ⇒ Part 1 (raw-grammar) and Part 2 (real-parser) both go RED with assertion failures, restored byte-identically.

### C.9 — Arm-ownership correction (supersedes the front door's knowledge-store row)

**The correction, VERBATIM:**
> "the corrected fact is that arm ownership cannot be read from the agent-facing schedule listing at all."

**What the agent-facing listing returns (VERIFIED; re-read by assembler: confirmed):** `daemon/tools/scheduling.py:206` `@register_tool_category("scheduling")` → `:208 async def task_schedule_list(...)` → `scheduling_service.list_schedules(...)` → `{"schedules": [item.model_dump() for item in items], "count": len(items)}` (truncated by `truncate_dict_result`). Each item carries — per the tool's own `_full_doc_` (`:353-379`) — *"source_id, label, status, recurrence, local_time, timezone, next_run_at_local, next_run_at_utc, agent, project_id, last_run_at, last_execution_status and window"*.
**What it CANNOT show (VERIFIED by absence from that field list):** the owner instance (`creator_instance_id`), the bound instance (`agent_instance_id`), the `bound_to_caller` marker, any per-INSTANCE view of arms, and the arm's own `idempotency_key`/generation bookkeeping. It also HIDES cancelled rows by default (`include_cancelled=True` is needed to audit them) and filters by **AGENT**, not by instance ⇒ **arm ownership is not readable from that surface at all**.
**The owner facts (VERIFIED):** `instance_mappings.mapping_metadata["bound_to_caller"] == True` + `mapping_metadata["caller_instance_id"]` (written at arm time, `daemon/tools/self_alarm.py:979-981`; read by the adapter, `daemon/sources/adapters/scheduler.py:3046-3055`) and `source_configs.config["creator_instance_id"]` (written at schedule creation, `daemon/services/scheduling_service.py:1180`; REST-created rows carry none — `:1178`).
**`armed` and `next_run_at_*` are DERIVED, not stored (VERIFIED — Lane C's own earlier phrasing corrected here):** `armed` is NOT a column and NOT a config key — it is derived by `is_armed(enabled, status)` (`daemon/services/scheduling_service.py:680-691`) from the `enabled` COLUMN (`:113`) and the `status` COLUMN (`:115`); `next_run_at_*` is derived from the config by `row_next_run` (`:692-708`), never stored. **The stored row facts are:** `enabled` (column), `status` (column), `name` (the label, column), `config` (JSONB: recurrence / cron / local_time / timezone / instance_mode / creator_instance_id / chain / `_defer_*`).
**⇒ CONSEQUENCE (INFERRED):** the read surface must carry an **OWNER-LEVEL VIEW IT DOES NOT HAVE TODAY** — a per-instance "arms I own" projection built from `instance_mappings` (owner→arm) + `source_configs` (arm facts) + `config["creator_instance_id"]` (the second owner path). No existing agent-facing surface provides it: the listing is arm→facts with NO owner, and the mapping read is owner→binding with NO arm facts.

### C.10 — UNDECIDED + open designer questions from this addendum

| # | Item | Anchors | Lane C's recommendation | Tag |
|---|---|---|---|---|
| U24b | **Reuse `instance_ops_audit` (zero migration) or mint a NEW supersession ledger in the husk-ledger shape (own `daemon/migrations/versions/*.sql`)?** | `daemon/repositories/instance_ops/models.py:50-92`; `daemon/repositories/husk_recovery/models.py:113-133`; `daemon/migrations/README.md:38-49` | **(a) reuse `instance_ops_audit` for the first ship** (zero migration; in-flight + provenance + JSONB + per-target read already exist); document (b) as the end-state if the vocabulary outgrows `action`+JSONB | VERIFIED (both substrates) / INFERRED (the recommendation) |
| U25 | **Which surface carries the IN-FLIGHT tombstone for a `/new` supersede — the audit row (`outcome="pending"`) or a kind-sequence in a ledger?** | `daemon/repositories/instance_ops/repository.py:374` (`count_pending`); `daemon/repositories/husk_recovery/models.py:128-133` (the `idempotency_key` uniqueness) | the audit row's `outcome="pending"` IS the tombstone; a ledger needs the kind-sequence predicate | VERIFIED (both mechanisms) / INFERRED (the recommendation) |
| U26 | **The `/new` provenance gap: thread the chat provenance to the mapper, or stamp `provenance_class="direct"` with `root_message_id` NULL?** | `daemon/sources/mapper.py:408-419`; `daemon/repositories/instance_ops/models.py:80-86`; `daemon/services/instance_messaging.py:4846-4863` | option (b) — classify via `classify_user_origin` at the `/new` site with the registry's `get`, disclose the NULL `root_message_id` | VERIFIED (the gap) / INFERRED (the recommendation) |
| U27 | **Where the token rule is WRITTEN for the second actor** (the supersession record's docstring / a new skill / the board note template) | `agents/giter/skills-template/worktree-reclaim.md:34-35` (the "only place the rule is written down" note), `:40-46`; `tests/unit/test_skill_dispatch_grammar.py:65` (the `DISPATCHING_SKILLS` map) | in the skill that authors the commission AND in the record surface's own docstring; register both in the map | VERIFIED (the gap is real) / INFERRED (the placement) |
| U28 | **Do the proposed tokens (`kind=supersede`, `kind=supersede-skip`, `kind=supersede-release`) need registration as CLEANUP kinds in `CLEANUP_KIND_TOKENS`, or are they deliberately NON-cleanup tokens (excluded from the disk verdict)?** | `scripts/maintenance/disk_inflight_detector.py:732-736`, `:1702` (`if token is not None and token not in CLEANUP_KIND_TOKENS:` ⇒ excluded) | **deliberately NON-cleanup** — a supersede is not a disk-cleanup lane; the detector should still SEE the token (so a census can report it) but exclude it from the CLEANUP verdict, per the module's own comment (`:734-735`: "Any other token value is a typed NON-cleanup lane and is EXCLUDED from the verdict entirely") | VERIFIED (the mechanism) / INFERRED (the recommendation) |
| U29 | **Does the read surface's `arms[]` need the OWNER-SIDE projection now (C.9), and does it ride Carrier A (`instance_read`) or Carrier C (the schedules/mappings REST)?** | `daemon/tools/instance_read.py:22-38` (the D-19 field model); `daemon/tools/scheduling.py:206-229` (what the listing lacks) | ride Carrier A (zero api.py), built from the owner facts (`instance_mappings` + `config["creator_instance_id"]`), never from the agent-facing listing | VERIFIED (the gap) / INFERRED (the recommendation) |
| U30 | **The incident's own lesson for THIS lane's acts: does the retire act (`instance_retire`, Addendum A §A.2.3) also need the typed commission token, or is its Tier-2 audit row sufficient?** | `daemon/tools/instance_ops.py:1501-1526` (the dry-run/Tier-2 precedent); `scripts/maintenance/worktree_retire.py:536` (the gap) | the Tier-2 audit row is sufficient for a TOOL act (the tool IS the surface); the token is needed for acts performed OUTSIDE a tool body (scripts, `/new` ingress) — which is exactly the supersede/skip case | VERIFIED (the distinction) / INFERRED (the recommendation) |

**Addendum C notes (assembler):** every claim keeps its `path:function:line` + VERIFIED/INFERRED/NOT FOUND tag from Lane C's R4 findings; the re-read sites are marked **"re-read by assembler: confirmed"** or **"CORRECTED to …"** inline (four corrections: the token constants `:732-733`/`:736`; the token rule `worktree-reclaim.md:40` + counter-examples `:46`; `GRAMMAR` `:58` and `DISPATCHING_SKILLS` `:65`; `count_pending` `:374`). Full instance UUIDs throughout. No citation points at the stale checkout.
