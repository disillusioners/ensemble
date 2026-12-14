"""The REGISTERED enumeration of turn-start / fence surfaces (plan §3.3, §3.6).

Why this module exists
----------------------
The chat-bound instance lifecycle introduces ONE shared fence predicate
(:mod:`daemon.services.supersession`) and needs "one predicate, many call
sites" enforced BY CONSTRUCTION. A hand-maintained list drifts; a test-only
list drifts from the implementation. So the enumeration lives in **CODE**:
this module is the single source of truth for every entry surface that can
start a turn on (or revive) an instance, one row per surface.

The rows below are the human-readable mirror of plan §3.3's B1–B41 table
rendered as data. Each row carries:

* ``surface_id`` — the ``B-n`` label from plan §3.3 (stable).
* ``file`` — the primary file that holds the surface.
* ``enclosing_symbol`` — the enclosing class / module symbol (or ``"-"``).
* ``method_name`` — the function / method name at the site.
* ``family`` — a coarse surface family (see :data:`FAMILIES`).
* ``fence_class`` — one of the CLOSED vocabulary :data:`FENCE_CLASSES`
  (``G1``/``G2``/``G3``/``SITE``/``STATUS``/``RECORD``).
* ``source_class`` — ``chat`` / ``machine`` / ``both`` (the refusal's
  true-origin class; never ``role``).
* ``reason`` — NON-EMPTY: what makes the surface safe (the exclusion / gate
  / record predicate that fences it). A row that cannot cite its exclusion
  is OPEN by definition.
* ``gate_ref`` — the gate or sibling surface that implements the fence.

``fence_class`` meaning (closed vocabulary)
-------------------------------------------
* ``G1``     — refused at the enqueue prelude (``instance_messaging``,
  before any durable row). The site INHERITS; no local guard.
* ``G2``     — refused at the turn funnel (before ``graph.astream``). The
  site INHERITS.
* ``G3``     — refused at the manager revive write (``_revive_terminal_instance``).
  The site INHERITS.
* ``SITE``   — the site carries its OWN fence call (a tool / HTTP / arming
  / injection gate that must branch on the typed refusal).
* ``STATUS`` — an ADDITIVE status/selection exclusion at the site (a
  selector that must ALSO exclude a fenced row, prior to any enqueue).
* ``RECORD`` — the surface is protected by the DURABLE RECORD predicate /
  the reconcile, not by a per-call guard (or is a non-fence vocabulary
  site).

Import discipline
-----------------
This module is PURE DATA + tiny helpers. It imports nothing from the
daemon at module scope, so the runtime (metric labels, refusal-shape map)
and the enumeration test can both read it without pulling any lifecycle /
manager module.

Known residual (stated honestly, plan §3.6): a call built by string
concatenation across modules can evade an AST census; the scope is
``daemon/`` + ``plugins/`` (``scripts/`` never starts a daemon turn).
"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__ = [
    "EXEMPTIONS",
    "FAMILIES",
    "FENCE_CLASSES",
    "SOURCE_CLASSES",
    "SURFACES",
    "Exemption",
    "SurfaceEntry",
    "get_surface",
    "surface_ids",
    "validate",
]


#: The closed ``fence_class`` vocabulary (plan §3.6).
FENCE_CLASSES: frozenset[str] = frozenset(
    {"G1", "G2", "G3", "SITE", "STATUS", "RECORD"}
)

#: ``source_class`` values (plan §3.1 clarification 2 — true origin, never ``role``).
SOURCE_CLASSES: frozenset[str] = frozenset({"chat", "machine", "both"})

#: The coarse surface families (documented, not closed — a future family is
#: additive and still fails the enumeration test until its rows are added).
FAMILIES: frozenset[str] = frozenset(
    {
        "agent-tool",
        "http",
        "internal-fanout",
        "revive",
        "scheduler",
        "healer",
        "boot",
        "injection",
        "manager",
        "retry",
        "deferral",
        "chat-ingress",
    }
)


@dataclass(frozen=True)
class SurfaceEntry:
    """One registered turn-start / fence surface (plan §3.3 row shape)."""

    surface_id: str
    file: str
    enclosing_symbol: str
    method_name: str
    family: str
    fence_class: str
    source_class: str
    reason: str
    gate_ref: str
    #: Extra files for grouped rows (e.g. the ~30 inheriting callers of B22).
    files: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Exemption:
    """A collected name/site that is NOT a fence surface, with its reason.

    The enumeration test (Phase 8) requires every collected call site to be
    either a registered :class:`SurfaceEntry` or an explicit exemption —
    "an exemption that is not tested is a silent hole" (plan §10.2 P-8).
    """

    name: str
    file: str
    reason: str


# ─────────────────────────────────────────────────────────────────────
# THE ROWS — plan §3.3 B1..B41 (one row per B-id; grouped rows list files)
# ─────────────────────────────────────────────────────────────────────

SURFACES: tuple[SurfaceEntry, ...] = (
    # ── B1–B22: the original turn-start surfaces ─────────────────────
    SurfaceEntry(
        surface_id="B1",
        file="daemon/services/work_notifier.py",
        enclosing_symbol="-",
        method_name="notify_work_watchers",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "job-event delivery: the JobWatcher row is CAS-DELETED, then "
            "enqueue_message raises the typed refusal at G1; the S13 "
            "except-arm DROPS the row on a superseded+machine refusal (no "
            "compensation UPSERT) and compensates every other error class "
            "(at-least-once preserved). NOT fenced at this site."
        ),
        gate_ref="G1 + S13 except-arm disposition",
    ),
    SurfaceEntry(
        surface_id="B2",
        file="daemon/tools/instance_ops.py",
        enclosing_symbol="-",
        method_name="instance_nudge",
        family="agent-tool",
        fence_class="SITE",
        source_class="machine",
        reason=(
            "agent nudge: an explicit fence call refuses BEFORE the live-graph "
            "discriminator (negative control B unchanged) and BEFORE the "
            "write-ahead act row; a tool refusal writes ONE instance_ops_audit "
            "refusal row (§3.4)."
        ),
        gate_ref="B2-fence (SITE)",
    ),
    SurfaceEntry(
        surface_id="B3",
        file="daemon/tools/instance_ops.py",
        enclosing_symbol="-",
        method_name="instance_reclaim",
        family="agent-tool",
        fence_class="SITE",
        source_class="machine",
        reason=(
            "reclaim revive: the terminal-only gate is AUGMENTED by the "
            "record fence (a superseded instance is TERMINATED, so terminal "
            "alone would revive it); refused with ONE audit row."
        ),
        gate_ref="B3-fence (SITE)",
    ),
    SurfaceEntry(
        surface_id="B4",
        file="daemon/services/report_delivery_recovery.py",
        enclosing_symbol="ReportDeliveryRecoveryService",
        method_name="_try_revive_terminal_parent",
        family="healer",
        fence_class="G3",
        source_class="machine",
        reason=(
            "deferred-report revive: the manager revive seam (G3) raises the "
            "typed refusal, which this site catches and converts to 'held "
            "DEFERRED' (no revive, no dead-letter)."
        ),
        gate_ref="G3 + B4 hold-DEFERRED catch",
    ),
    SurfaceEntry(
        surface_id="B5",
        file="daemon/services/child_reports.py",
        enclosing_symbol="-",
        method_name="_fire_terminal_child_and_deliver",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "child-completion delivery: the enqueue is refused at G1; the row "
            "stays FIRED/UNSTAMPED which the house already treats as DEFERRED; "
            "the Phase-5 report_injections release stops the recovery sweep."
        ),
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B6",
        file="daemon/routers/answer_helper.py",
        enclosing_symbol="-",
        method_name="_load_asker",
        family="http",
        fence_class="SITE",
        source_class="both",
        reason=(
            "question-answer delivery: the ERROR/FAILED revive carve-out is "
            "fenced so a superseded asker is NOT revived; the existing 410 "
            "ANSWER_TARGET_TERMINAL shape is returned (tool surface writes ONE "
            "audit row)."
        ),
        gate_ref="B6-fence (SITE, 410)",
    ),
    SurfaceEntry(
        surface_id="B7",
        file="daemon/manager.py",
        enclosing_symbol="InstanceManager",
        method_name="_process_pending_task_redrive / resume_processing_job",
        family="manager",
        fence_class="G3",
        source_class="machine",
        reason=(
            "F2 pending-redrive: refuses terminal already (a superseded row is "
            "TERMINATED) and the deferred-leg revive is G3-fenced. INHERIT."
        ),
        gate_ref="G3",
    ),
    SurfaceEntry(
        surface_id="B8",
        file="daemon/tools/job_queue.py",
        enclosing_symbol="-",
        method_name="job_continue",
        family="agent-tool",
        fence_class="SITE",
        source_class="machine",
        reason=(
            "job_continue: the COMPLETED-continue free revive and the "
            "crash-window RUNNING-but-fenced row are refused with the typed "
            "token + ONE audit row, before enqueue_message_job."
        ),
        gate_ref="B8-fence (SITE)",
    ),
    SurfaceEntry(
        surface_id="B9",
        file="daemon/tools/instance.py",
        enclosing_symbol="-",
        method_name="resume_instance",
        family="agent-tool",
        fence_class="G3",
        source_class="machine",
        reason=(
            "resume_instance: a superseded row is TERMINATED (not PAUSED) so "
            "the resume is mostly inert; an explicit fence refuses the "
            "crash-window row and the deferred-leg revive at B19 is G3-fenced."
        ),
        gate_ref="G3 + B9-fence (SITE)",
    ),
    SurfaceEntry(
        surface_id="B10",
        file="daemon/routers/messages.py",
        enclosing_symbol="-",
        method_name="post_message (POST /messages)",
        family="http",
        fence_class="SITE",
        source_class="both",
        reason=(
            "user API message: an explicit fence refuses a superseded target "
            "with HTTP 410 INSTANCE_TERMINATED + the house envelope BEFORE the "
            "injection/enqueue branch; one audit row."
        ),
        gate_ref="B10-fence (SITE, 410)",
    ),
    SurfaceEntry(
        surface_id="B11",
        file="daemon/tools/instance.py",
        enclosing_symbol="-",
        method_name="send_message (_route_send_message call site)",
        family="agent-tool",
        fence_class="SITE",
        source_class="machine",
        reason=(
            "agent-to-agent send: an explicit fence at the call site (after "
            "the pure status->route helper, before the injection/enqueue "
            "branches) refuses with the typed token + ONE audit row."
        ),
        gate_ref="B11-fence (SITE)",
    ),
    SurfaceEntry(
        surface_id="B12",
        file="daemon/services/auto_continue_boot_pass.py",
        enclosing_symbol="-",
        method_name="continue_running_instances_after_restart",
        family="boot",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "boot auto-continue / boot-consistency: an ADDITIVE superseded "
            "exclusion filters the candidate set in the CALLER(S) "
            "(auto_continue_boot_pass.py AND boot_consistency_reconciler.py; "
            "the repositories stay read-only); a crash-window "
            "RUNNING-but-fenced row is not re-driven."
        ),
        gate_ref="B12 status-exclusion (caller)",
        files=(
            "daemon/services/auto_continue_boot_pass.py",
            "daemon/services/boot_consistency_reconciler.py",
        ),
    ),
    SurfaceEntry(
        surface_id="B13",
        file="daemon/repositories/message_queue/repository.py",
        enclosing_symbol="MessageQueueRepository",
        method_name="find_retry_ready_messages",
        family="retry",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "retry re-drive: an ADDITIVE NOT EXISTS(instance_supersessions) "
            "exclusion keeps a retry-ready row for a fenced instance out of "
            "the ready set (the Phase-5 message_queue release also drops it)."
        ),
        gate_ref="B13 status-exclusion (repository)",
    ),
    SurfaceEntry(
        surface_id="B14",
        file="daemon/services/waiting_children_watchdog.py",
        enclosing_symbol="-",
        method_name="watchdog release notice",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "watchdog parent release notice: refused at G1; the watchdog's own "
            "one-shot guard set is unaffected. INHERIT."
        ),
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B15",
        file="daemon/services/report_delivery_recovery.py",
        enclosing_symbol="-",
        method_name="mission-settled wake",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "mission-settled wake: refused at G1, dropped + logged. INHERIT."
        ),
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B16",
        file="daemon/sources/adapters/scheduler.py",
        enclosing_symbol="ScheduledSourceAdapter",
        method_name="[_route_via_job_queue, deferred lane]",
        family="scheduler",
        fence_class="G1",
        source_class="machine",
        reason=(
            "scheduler fire -> bound instance: refused at G1; the durable stop "
            "is the Phase-5 schedule release (R5 DISARM via the schedule's own "
            "(source_id, source_id) row) plus B41's resolver fence + B28's "
            "reuse-resolution fence."
        ),
        gate_ref="G1 + B28/B41",
    ),
    SurfaceEntry(
        surface_id="B17",
        file="daemon/sources/registry.py",
        enclosing_symbol="SourceRegistry",
        method_name="_handle_message",
        family="chat-ingress",
        fence_class="SITE",
        source_class="chat",
        reason=(
            "chat ingress: auto-healed to the successor where one exists "
            "(mapper resolution return, §3.7) and otherwise TRANSLATED to the "
            "explicit user-visible refusal (typed SupersededBindingRefusal "
            "caught BEFORE the generic except arm). Never swallowed."
        ),
        gate_ref="B17 (§3.7 auto-heal + TRANSLATE)",
    ),
    SurfaceEntry(
        surface_id="B18",
        file="daemon/services/room_delivery.py",
        enclosing_symbol="-",
        method_name="room delivery lanes",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "agent group-chat delivery: the lane already refuses a terminal "
            "target (durable pending event, no enqueue) — the model for the "
            "refusal shape; superseded (TERMINATED) is covered. INHERIT."
        ),
        gate_ref="G1 + existing terminal refusal",
    ),
    SurfaceEntry(
        surface_id="B19",
        file="daemon/manager.py",
        enclosing_symbol="InstanceManager",
        method_name="resume_processing_job (deferred-report leg)",
        family="manager",
        fence_class="G3",
        source_class="machine",
        reason=(
            "deferred-leg revive: calls _revive_terminal_instance, which is "
            "G3-fenced; a superseded terminal parent is never flipped back."
        ),
        gate_ref="G3",
    ),
    SurfaceEntry(
        surface_id="B20",
        file="daemon/services/long_tool_nudge.py",
        enclosing_symbol="-",
        method_name="long-tool parent nudge",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "advisory nudge to a parent: already refuses terminal before "
            "enqueue ('never revive a terminal parent for an advisory'); a "
            "superseded row is TERMINATED. INHERIT."
        ),
        gate_ref="G1 + existing terminal pre-check",
    ),
    SurfaceEntry(
        surface_id="B21",
        file="daemon/routers/instances.py",
        enclosing_symbol="-",
        method_name="question-gate supersede route",
        family="http",
        fence_class="RECORD",
        source_class="machine",
        reason=(
            "QUESTION-gate supersession, NOT instance supersession — a "
            "vocabulary collision only; the new action token must not reuse "
            "the api_gate_supersede source/route. No turn-start fence here; "
            "pure vocabulary hygiene (a record-side REST route, not a fence)."
        ),
        gate_ref="vocabulary hygiene (no fence)",
    ),
    SurfaceEntry(
        surface_id="B22",
        file="daemon/services/error_reporting.py",
        enclosing_symbol="-",
        method_name="(grouped ~30 inheriting enqueue callers)",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason=(
            "the grouped further enqueue callers all INHERIT G1/G3; "
            "dispositioned ONCE (§3.4): no enqueue + dropped record + a "
            "P-LOG-BOUND log line (machine) or the TRANSLATE path (chat); "
            "never re-counted per caller. Grouped files listed in `files`."
        ),
        gate_ref="G1/G3",
        files=(
            "daemon/services/error_reporting.py",
            "daemon/services/job_feedback_observer.py",
            "daemon/services/job_processor.py",
            "daemon/services/job_queue_service.py",
            "daemon/services/memoir_keepserve.py",
            "daemon/services/message_processing_pipeline.py",
            "daemon/services/report_integrity_guard.py",
            "daemon/services/upgrade_journal_sweep.py",
            "daemon/services/watchover_service.py",
            "daemon/services/husk_recovery.py",
            "daemon/services/instance_lifecycle.py",
            "daemon/routers/answer_helper.py",
            "daemon/routers/messages.py",
            "daemon/routers/instances.py",
            "daemon/services/room_delivery.py",
            "daemon/services/work_notifier.py",
            "daemon/services/child_reports.py",
            "daemon/services/long_tool_nudge.py",
            "daemon/tools/instance_ops.py",
            "daemon/tools/instance.py",
            "daemon/sources/adapters/scheduler.py",
            "daemon/sources/registry.py",
            "daemon/services/waiting_children_watchdog.py",
        ),
    ),
    # ── B23–B26: forced by doc 04 (husk / supervisor / reaper) ──────
    SurfaceEntry(
        surface_id="B23",
        file="daemon/services/husk_recovery.py",
        enclosing_symbol="-",
        method_name="redispatch arm -> scheduler reuse resolution",
        family="healer",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "the husk lane names a schedule execution, not an instance; the "
            "fire lands via REUSE-mode resolution where a TERMINATED row is "
            "'reusable'. Fenced via the B28 STATUS exclusion at the "
            "reuse-resolution plus G1 at the enqueue, NOT at the husk lane."
        ),
        gate_ref="B28 + G1",
    ),
    SurfaceEntry(
        surface_id="B24",
        file="daemon/services/scheduled_fire_supervisor.py",
        enclosing_symbol="ScheduledFireSupervisor",
        method_name="_process_candidate",
        family="scheduler",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "dead-lineage veto: an ADDITIVE record check treats a fenced row "
            "as dead lineage (terminalize failed-to-dispatch, no resurrection); "
            "the settled TERMINATED row is already vetoed by "
            "_DEAD_INSTANCE_STATUSES, this closes the crash window."
        ),
        gate_ref="B24 status-exclusion",
    ),
    SurfaceEntry(
        surface_id="B25",
        file="daemon/services/job_queue_service.py",
        enclosing_symbol="-",
        method_name="cleanup_non_terminal_jobs (zombie reaper)",
        family="healer",
        fence_class="RECORD",
        source_class="machine",
        reason=(
            "zombie reaper: NOT a fence site (it terminates, never revives). "
            "An ADDITIVE caller-side exclusion drops fenced ids from the "
            "scan result before terminate; the Phase-6 reconcile's P-scoped "
            "teardown is the PRIMARY crash-window heal (row reaches "
            "TERMINATED). daemon/repositories/instance/** stays NO EDIT."
        ),
        gate_ref="B25 record-exclusion (caller) + Phase-6 reconcile",
    ),
    SurfaceEntry(
        surface_id="B26",
        file="daemon/services/husk_recovery.py",
        enclosing_symbol="-",
        method_name="terminalize gate",
        family="healer",
        fence_class="RECORD",
        source_class="machine",
        reason=(
            "husk terminalize gate's tuple contains 'terminated' (a superseded "
            "row is TERMINATED), so the terminalize branch is unreachable — it "
            "is RECORD-fenced by the durable record; INHERIT, and must change "
            "only if the design moves to a status value."
        ),
        gate_ref="existing terminalize gate",
    ),
    # ── B27–B40: added by the architecture review ───────────────────
    SurfaceEntry(
        surface_id="B27",
        file="daemon/api.py",
        enclosing_symbol="-",
        method_name="supervisor instance-bearing redrive leg",
        family="scheduler",
        fence_class="G3",
        source_class="machine",
        reason=(
            "the redrive leg routes to resume_processing_job -> the deferred/"
            "G3 revive seam; the F2 liveness gate refuses a TERMINATED row and "
            "the fence refuses the crash-window row. INHERIT + STATUS."
        ),
        gate_ref="F2/G3",
    ),
    SurfaceEntry(
        surface_id="B28",
        file="daemon/sources/adapters/scheduler.py",
        enclosing_symbol="ScheduledSourceAdapter",
        method_name="_is_instance_active + its two dispatch consumers",
        family="scheduler",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "reuse-mode resolution: a fenced target is NOT reusable; both "
            "dispatch consumers apply the STATUS exclusion and refuse it with "
            "FIRE_OUTCOME_REFUSED_PERMANENT (never None=RE-ARM) before "
            "_execute_run, so the fire never lands on the superseded row."
        ),
        gate_ref="B28 status-exclusion (REFUSED_PERMANENT)",
    ),
    SurfaceEntry(
        surface_id="B29",
        file="daemon/services/schedule_fire_watch.py",
        enclosing_symbol="-",
        method_name="arm_creator_watch",
        family="scheduler",
        fence_class="SITE",
        source_class="machine",
        reason=(
            "mints a fresh job_watchers row on the creator at every fire; the "
            "fence is consulted BETWEEN the cap check and add_watch so a "
            "superseded creator gets NO new watch row (armed=False, reason="
            "'superseded_creator'); the fire itself still proceeds."
        ),
        gate_ref="B29-fence (SITE)",
    ),
    SurfaceEntry(
        surface_id="B30",
        file="daemon/services/work_notifier.py",
        enclosing_symbol="-",
        method_name="_enqueue_for_watchers (mission-QA lane)",
        family="internal-fanout",
        fence_class="SITE",
        source_class="machine",
        reason=(
            "the non-claiming mission-QA lane does not compensate; on a typed "
            "superseded+machine refusal it DELETES the row so it is not "
            "re-attempted on every sweep."
        ),
        gate_ref="B30-fence (SITE, drop)",
    ),
    SurfaceEntry(
        surface_id="B31",
        file="daemon/services/task_processor.py",
        enclosing_symbol="TaskProcessor",
        method_name="claim_task (heartbeat_emit_stuck disjunct caller)",
        family="manager",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "the heartbeat_emit_stuck disjunct bypasses the PAUSED/TERMINATED "
            "exclusion; the fence is consulted in the CALLER so a superseded "
            "row's heartbeat task is completed as a silent no-op (no turn, no "
            "re-arm). task/repository.py stays NO EDIT."
        ),
        gate_ref="B31 status-exclusion (caller)",
    ),
    SurfaceEntry(
        surface_id="B32",
        file="daemon/services/question_pause_set.py",
        enclosing_symbol="-",
        method_name="unpause_instance_after_question_pause",
        family="healer",
        fence_class="RECORD",
        source_class="machine",
        reason=(
            "the park release can ENQUEUE A WAKE; a fenced instance is CLEARED "
            "(tombstone marker) and never RELEASED (no flip, no wake)."
        ),
        gate_ref="B32 record-clear (CLEAR not RELEASE)",
    ),
    SurfaceEntry(
        surface_id="B33",
        file="daemon/manager.py",
        enclosing_symbol="InstanceManager",
        method_name="_release_runtime_resume_candidates (promote-hold)",
        family="manager",
        fence_class="G2",
        source_class="machine",
        reason=(
            "the promote-hold release re-issues a resume through the turn "
            "funnel; G2 refuses it, so no turn on a fenced row. INHERIT."
        ),
        gate_ref="G2",
    ),
    SurfaceEntry(
        surface_id="B34",
        file="daemon/manager.py",
        enclosing_symbol="InstanceManager",
        method_name="set_injection (+ its call sites)",
        family="injection",
        fence_class="SITE",
        source_class="both",
        reason=(
            "the live-injection lane feeds a RUNNING-but-fenced predecessor "
            "(crash-before-cancel window); the injection gate consults the "
            "fence and returns a refusal (no append). Call sites: registry, "
            "routers/messages, tools/instance, tools/instance_ops, "
            "tools/job_queue, room_delivery, pok_ari_seam."
        ),
        gate_ref="B34-fence (SITE, injection gate)",
        files=(
            "daemon/sources/registry.py",
            "daemon/routers/messages.py",
            "daemon/tools/instance.py",
            "daemon/tools/instance_ops.py",
            "daemon/tools/job_queue.py",
            "daemon/services/room_delivery.py",
            "daemon/services/pok_ari_seam.py",
        ),
    ),
    SurfaceEntry(
        surface_id="B35",
        file="daemon/services/schedule_fire_notify.py",
        enclosing_symbol="-",
        method_name="indirect notify dispatch (getattr)",
        family="scheduler",
        fence_class="G1",
        source_class="machine",
        reason=(
            "an indirect dispatch (the enqueue name is resolved by getattr); "
            "reaches G1 like every other enqueue. INHERIT; the L2 "
            "indirect-dispatch census proves it."
        ),
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B36",
        file="daemon/services/watchover_service.py",
        enclosing_symbol="-",
        method_name="watchdog-driven enqueue",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason="watchdog-driven enqueue: refused at G1. INHERIT.",
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B37",
        file="daemon/tools/chart_tools.py",
        enclosing_symbol="-",
        method_name="chart tool enqueue",
        family="agent-tool",
        fence_class="G1",
        source_class="machine",
        reason="two tool-driven enqueues: refused at G1. INHERIT.",
        gate_ref="G1",
        files=("daemon/tools/chart_tools.py", "daemon/tools/compare_tools.py"),
    ),
    SurfaceEntry(
        surface_id="B38",
        file="daemon/tools/instance.py",
        enclosing_symbol="-",
        method_name="three agent-tool enqueue paths",
        family="agent-tool",
        fence_class="G1",
        source_class="machine",
        reason="three agent-tool enqueue paths: refused at G1. INHERIT.",
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B39",
        file="daemon/tools/job_queue.py",
        enclosing_symbol="-",
        method_name="two job-queue-tool enqueue paths",
        family="agent-tool",
        fence_class="G1",
        source_class="machine",
        reason="two job-queue-tool enqueue paths: refused at G1. INHERIT.",
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B40",
        file="daemon/utils.py",
        enclosing_symbol="-",
        method_name="shared-helper enqueue",
        family="internal-fanout",
        fence_class="G1",
        source_class="machine",
        reason="a shared-helper enqueue: refused at G1. INHERIT.",
        gate_ref="G1",
    ),
    SurfaceEntry(
        surface_id="B41",
        file="daemon/sources/adapters/scheduler.py",
        enclosing_symbol="ScheduledSourceAdapter",
        method_name="_resolve_deferrable_target",
        family="deferral",
        fence_class="STATUS",
        source_class="machine",
        reason=(
            "the deferral resolver is STATUS-BLIND; the resolved target is "
            "fenced in the consumers — a superseded target makes every "
            "dispatch consumer refuse with FIRE_OUTCOME_REFUSED_PERMANENT / a "
            "refused redrive, never None (None means RE-ARM). R5's DISARM "
            "release is the cure; B41 is the crash-window backstop."
        ),
        gate_ref="B41 status-exclusion (resolver + consumers)",
    ),
)


# ─────────────────────────────────────────────────────────────────────
# THE EXPLICIT EXEMPTIONS — non-fence mechanisms the census will collect
# ─────────────────────────────────────────────────────────────────────

EXEMPTIONS: tuple[Exemption, ...] = (
    Exemption(
        name="graph.astream",
        file="daemon/services/instance_messaging.py",
        reason=(
            "the ONE production graph.astream; reached only inside "
            "_process_message_with_tracking AFTER the G2 fence refuses a "
            "superseded target. Not an entry surface — the terminal mechanism."
        ),
    ),
    Exemption(
        name="_process_message_with_tracking",
        file="daemon/services/instance_messaging.py",
        reason="the G2 turn funnel itself (the gate, not an entry surface).",
    ),
    Exemption(
        name="_revive_terminal_instance",
        file="daemon/manager.py",
        reason="the G3 manager revive gate itself (the gate, not an entry surface).",
    ),
    Exemption(
        name="resume_processing_job",
        file="daemon/manager.py",
        reason=(
            "routes to the funnel (G2) and the deferred/G3 revive; every "
            "caller inherits G2/G3. A gate mechanism, not an entry surface."
        ),
    ),
    Exemption(
        name="_schedule_explicit_handle_resume",
        file="daemon/manager.py",
        reason="resume seam -> _resume_processing_background -> the G2 funnel.",
    ),
    Exemption(
        name="_resume_processing_background",
        file="daemon/manager.py",
        reason="the graph driver; the G2 funnel runs on the turn it drives.",
    ),
    Exemption(
        name="_mapping_instance_exists",
        file="daemon/sources/mapper.py",
        reason=(
            "EXISTENCE-ONLY bool probe, status-blind, fails open — it returns "
            "no routing target. Not a target-resolution function."
        ),
    ),
    Exemption(
        name="get_instance_mapping",
        file="daemon/repositories/source/repository.py",
        reason=(
            "the mapping READER (returns the stored mapping, not a turn "
            "target); the auto-heal lives at the mapper RESOLUTION RETURN "
            "(§3.7), not in this reader."
        ),
    ),
    Exemption(
        name="transition_status_if",
        file="daemon/repositories/instance/repository.py",
        reason=(
            "a guarded status write, not a turn start. A superseded row's "
            "teardown is record-driven; the fence is not a status writer."
        ),
    ),
    Exemption(
        name="update_status",
        file="daemon/repositories/instance/repository.py",
        reason="a status write, not a turn start (same rationale as transition_status_if).",
    ),
)


# ─────────────────────────────────────────────────────────────────────
# Tiny helpers (runtime + test read the SAME rows)
# ─────────────────────────────────────────────────────────────────────


def surface_ids() -> tuple[str, ...]:
    """Every registered ``surface_id`` (B1..B41), in table order."""
    return tuple(entry.surface_id for entry in SURFACES)


def get_surface(surface_id: str) -> SurfaceEntry | None:
    """The registered row for ``surface_id`` (or ``None``)."""
    for entry in SURFACES:
        if entry.surface_id == surface_id:
            return entry
    return None


def validate() -> list[str]:
    """Self-check the registry; return a list of problems (empty == OK).

    Checks: unique surface ids; ``fence_class`` in the closed vocabulary;
    ``source_class`` in its vocabulary; non-empty ``reason``; a non-empty
    ``file`` / ``method_name`` / ``gate_ref``; ``STATUS``/``RECORD`` rows
    cite a specific exclusion/release token in their reason (plan §3.6
    assertion 5).
    """
    problems: list[str] = []
    seen: set[str] = set()
    for entry in SURFACES:
        if entry.surface_id in seen:
            problems.append(f"duplicate surface_id: {entry.surface_id}")
        seen.add(entry.surface_id)
        if entry.fence_class not in FENCE_CLASSES:
            problems.append(
                f"{entry.surface_id}: fence_class {entry.fence_class!r} not in "
                f"{sorted(FENCE_CLASSES)}"
            )
        if entry.source_class not in SOURCE_CLASSES:
            problems.append(
                f"{entry.surface_id}: source_class {entry.source_class!r} not in "
                f"{sorted(SOURCE_CLASSES)}"
            )
        if not entry.reason.strip():
            problems.append(f"{entry.surface_id}: empty reason")
        if not entry.file.strip():
            problems.append(f"{entry.surface_id}: empty file")
        if not entry.method_name.strip():
            problems.append(f"{entry.surface_id}: empty method_name")
        if not entry.gate_ref.strip():
            problems.append(f"{entry.surface_id}: empty gate_ref")
        if entry.fence_class in {"STATUS", "RECORD"} and not any(
            token in entry.reason.lower()
            for token in ("exclusion", "release", "record", "not edit", "no edit")
        ):
            problems.append(
                f"{entry.surface_id}: {entry.fence_class} row must cite a "
                "specific exclusion/release token in its reason"
            )
    for exemption in EXEMPTIONS:
        if not exemption.reason.strip():
            problems.append(f"exemption {exemption.name!r}: empty reason")
    return problems
