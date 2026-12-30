"""Pydantic schemas for Router APIs."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_serializer, model_validator

from daemon.services.mission_resolver import mission_projection_to_dict


# ==================== Job Queue Schemas ====================


class JobCreateRequest(BaseModel):
    """Request body for creating a new job."""
    
    agent_id: str = Field(..., description="Agent ID (e.g., 'developer')")
    message: str = Field(..., description="Job message/content")
    project_id: str | None = Field(default=None, description="Optional project ID for job serialization")
    queue_id: str | None = Field(default=None, description="Optional queue ID to assign job to a specific queue")
    priority: int = Field(default=5, ge=1, le=10, description="Job priority (1-10, default 5)")
    source: str = Field(default="api", min_length=1, description="Source of the job. Empty string rejected by Pydantic (2026-08-30 Reviewer Warning #2 fix).")
    metadata: dict[str, Any] | None = Field(default=None, description="Optional metadata dictionary")
    idempotency_key: str | None = Field(default=None, max_length=255, description="Optional idempotency key for deduplication")
    
    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: int) -> int:
        if not 1 <= v <= 10:
            raise ValueError("Priority must be between 1 and 10")
        return v

    @field_validator("project_id", mode="before")
    @classmethod
    def normalize_project_id_field(cls, v):
        if v is None or (isinstance(v, str) and v.strip() == ""):
            from daemon.services.project_normalizer import normalize_project_id
            return normalize_project_id(v)
        return v

    model_config = {
        "json_schema_extra": {
            "example": {
                "agent_id": "developer",
                "message": "Fix the login bug in auth.py",
                "project_id": "optional-project-uuid",
                "priority": 7,
                "source": "api",
                "metadata": {"user_id": "user-123"}
            }
        }
    }


class JobResponse(BaseModel):
    """Response for a single job."""
    
    job_id: str = Field(..., description="Unique job identifier")
    status: str = Field(..., description="Job status (pending, processing, completed, settled, failed, cancelled, dead_letter)")
    admission_state: str = Field(default="queued", description="Admission state (queued, active, done, dead)")
    priority: int = Field(..., description="Job priority (1-10)")
    agent_id: str = Field(..., description="Agent ID (e.g., 'developer')")
    agent_dir: str = Field(..., description="Path to the agent directory")
    project_id: str | None = Field(default=None, description="Project ID if job is serialized")
    queue_id: str | None = Field(default=None, description="Queue ID this job is assigned to")
    instance_id: str | None = Field(default=None, description="Instance ID if job is processing/processed")
    created_at: str = Field(..., description="Job creation timestamp")
    started_at: str | None = Field(default=None, description="Job start timestamp")
    completed_at: str | None = Field(default=None, description="Job completion timestamp")
    result_summary: str | None = Field(default=None, description="Summary of job result")
    error_message: str | None = Field(default=None, description="Error message if job failed")
    position: int | None = Field(default=None, description="Queue position if job is pending")
    message: str | None = Field(default=None, description="Status message")
    source: str | None = Field(default=None, description="Source of the job (api, telegram, scheduler)")
    job_metadata: dict[str, Any] | None = Field(default=None, description="Job metadata dictionary")
    cancelled_at: str | None = Field(default=None, description="Timestamp when job was cancelled")
    idempotency_key: str | None = Field(default=None, description="Idempotency key for deduplication")
    # Dead Letter Queue fields (populated when status is dead_letter)
    dlq_reason: str | None = Field(default=None, description="Reason for moving to DLQ (MAX_RETRIES, MANUAL, etc.)")
    retry_count: int | None = Field(default=None, description="Number of retries attempted before moving to DLQ")
    moved_to_dlq_at: str | None = Field(default=None, description="Timestamp when job was moved to DLQ")
    deleted_at: str | None = Field(default=None, description="Timestamp when job was soft-deleted")
    # Phase 7c: terminal_reason discriminator. Records HOW the job
    # terminated when ``admission_state='done'`` — one of
    # ``"completed"`` / ``"failed"`` / ``"cancelled"`` / ``"aborted"``.
    # ``None`` for non-terminal jobs and for pre-7c rows where the
    # column was never populated (the resolver falls back to the lossy
    # legacy ``done → completed`` mapping for those rows). The
    # ``status`` field above carries the canonical work-surface
    # status; ``terminal_reason`` is the queue-side discriminator that
    # distinguishes ``cancelled`` from ``completed`` at the source.
    terminal_reason: str | None = Field(
        default=None,
        description=(
            "Phase 7c: how the job terminated (completed/failed/"
            "cancelled/aborted). None for non-terminal jobs and pre-7c "
            "rows."
        ),
    )
    # Fix C — read-model split (additive). Two new fields close the
    # "is the work done?" ambiguity by answering TWO questions per
    # row instead of one. The existing ``status`` value is preserved
    # bit-for-bit — consumers that branched on the previous single
    # answer are unaffected. The renderer (FE) should branch on
    # ``job_type`` to pick the right semantic:
    #
    # * ``"task"`` (mission) — ``status`` IS the lifecycle status of
    #   the spawned instance; ``mission_liveness`` is ``None`` (the
    #   two fields would be redundant for missions).
    # * ``"message"`` (mirror) — ``status`` is the receipt status
    #   (the message was handled at T0); ``mission_liveness`` is
    #   the canonical status of the linked instance (which may still
    #   be running long after the receipt completed — the
    #   28c6421b class). Both answers are needed to avoid the
    #   false-"everything finished" read.
    job_type: str | None = Field(
        default=None,
        description=(
            "Fix C: JobItem-side discriminator (task=mission / "
            "message=mirror). None when the WorkRecord is not "
            "JobItem-backed (Task/report rows)."
        ),
    )
    mission_liveness: str | None = Field(
        default=None,
        description=(
            "Fix C: canonical status of the linked instance for "
            "mirror (message-type) JobItems. None for mission "
            "(task-type) JobItems (where 'status' is the liveness "
            "signal) and when there is no linked instance or the "
            "instance lookup degraded (degradation-safe contract)."
        ),
    )
    # 7d4a3bd9 Fix 1 (2026-09-26, reviewer-flagged A4.3): the
    # jobs-API router surface (``daemon.routers.jobs_crud._job_to_response``)
    # threads the machine-readable escalation flag alongside the
    # surfaced ``status`` string ``completed (gate escalated —
    # unverified)``. True when the linked instance row carries
    # ``completion_gate_escalated=True`` (the attestation gate ended
    # the mission via ``terminal_after_bound`` — completion
    # UNVERIFIED). Default ``False`` for non-escalated jobs; the
    # field is additive vs the pre-amendment response schema. Mirrors
    # the ``MissionResponse.completion_gate_escalated`` flag (L1417)
    # so the FE narrowings can key off one boolean across both
    # surfaces (the surfaced string for the badge, the flag for
    # analytics / filters that should NOT match the canonical
    # completed vocabulary).
    completion_gate_escalated: bool = Field(
        default=False,
        description=(
            "7d4a3bd9 Fix 1 — True when the job's status was rewritten "
            "from ``completed`` to the distinct ``completed (gate "
            "escalated — unverified)`` string (the attestation gate "
            "ended the mission via ``terminal_after_bound`` — "
            "completion UNVERIFIED). Pairs with the surfaced "
            "``status`` string so the FE narrowings / analytics can "
            "key off the boolean without suffix-matching the "
            "surfaced status."
        ),
    )
    # F10 drift-reconciler receipt block (additive). Machine-readable
    # reconciliation discriminator derived from the linked Task row's
    # reserved ``_ensemble_reconciliation`` key. ``None`` for
    # naturally-completed tasks. Aliases for discoverability (the
    # three fields carry the SAME dict object).
    #
    # The NORMALISED block always carries every key in
    # ``daemon.constants.RECONCILIATION_BLOCK_KEYS``:
    #
    # * ``reconciled`` — always True on a reconciler-settled row.
    # * ``completed_by`` — the reconciler actor (``RECONCILER_ACTOR``).
    # * ``live_task_id`` — the task id that was live at reconciliation.
    # * ``live_task_status_at_reconciliation`` — the HISTORICAL claim:
    #   that task's status AT reconciliation time (not now).
    # * ``live_task_status_now`` — the READ-TIME re-derived status: a
    #   task status string, ``"gone"`` (the recorded task id no longer
    #   resolves) or ``"unknown"`` (the lookup failed).
    # * ``live_task_present_now`` — True / False / None (unknown).
    # * ``owner_job_id`` — the owning lane's job id (= task.work_id).
    # * ``owner_instance_id`` — the owning lane's instance id.
    # * ``owner_resolvable`` — read-time owner resolution outcome:
    #   "resolved" / "not_found" / "lookup_error".
    # * ``reason`` — the reconciler's human-readable reason.
    # * ``measurement_recovered`` — whether the lane's measurement is
    #   present on the ASSEMBLED receipt.
    # * ``measurement_recovered_at_reconciliation`` — whether it was
    #   present at reconciliation time (the two facts differ).
    # * ``measurement`` — the recovered measurement (or null).
    # * ``measurement_source`` — where the measurement came from:
    #   "preserved" (a pre-existing ``content`` SURVIVED the
    #   reconciler's write), "none" (no measurement existed), or
    #   "recovered_at_read" (the read-time enrichment seam recovered
    #   the lane's authoritative last-assistant-message).
    reconciliation: dict[str, Any] | None = Field(
        default=None,
        description=(
            "F10 drift-reconciler block: reconciled, completed_by, "
            "live_task_id, live_task_status_at_reconciliation, "
            "live_task_status_now, live_task_present_now, owner_job_id, "
            "owner_instance_id, owner_resolvable, reason, "
            "measurement_recovered, measurement_recovered_at_reconciliation, "
            "measurement, measurement_source. None for natural completions."
        ),
    )
    reconciliation_block: dict[str, Any] | None = Field(
        default=None,
        description="Alias of ``reconciliation`` (same dict object).",
    )
    drift_reconciliation: dict[str, Any] | None = Field(
        default=None,
        description="Alias of ``reconciliation`` (same dict object).",
    )
    # M1 (mission-class, 2026-09-02) — additive mission projection
    # fields. Always-on since WS3 (the
    # M1 mission-projection kill-switch was removed);
    # see ``daemon/services/mission_resolver.py``. They surface
    # identity (``mission_id`` == ``instance_id``), the current epoch
    # number, and the mission-side terminal discriminator
    # (``completed`` / ``failed`` / ``cancelled`` / ``dead_letter``).
    # W4-hazard path: a linked DEAD JobItem flips
    # ``mission_terminal_reason`` to ``dead_letter`` regardless of a
    # since-revived instance. Pure read-model — no writes, no JobItem
    # creation; census frozen (``daemon/job_state/constitution.py``:
    # ``KNOWN_ADMISSION_STATE_WRITERS``).
    mission_id: str | None = Field(
        default=None,
        description=(
            "M1: mission identity == instance_id (per mission-class "
            "spec §3 adjudicated under pressure-test). The instance "
            "id, or None when there is no linked instance."
        ),
    )
    mission_epoch: int | None = Field(
        default=None,
        description=(
            "M1: current mission epoch number (None only on a "
            "degraded lookup). Per-epoch timestamps are best-effort "
            "today — the M4(ii) mission_events log will refine this "
            "to a precise epoch_count + last_epoch_at."
        ),
    )
    mission_terminal_reason: str | None = Field(
        default=None,
        description=(
            "M1: mission-side terminal discriminator (one of "
            "completed / failed / cancelled / dead_letter). None for "
            "living missions. The W4-hazard path surfaces "
            "dead_letter here regardless of a since-revived instance "
            "— see agent-contract-draft.md §2 W4 rule."
        ),
    )
    # M2 (mission-class, 2026-09-02, ``feature/mission-class``) —
    # anti-trap guardrails (contract draft §3). Two new keys land on
    # every transport (job) payload, additive on top of the M1
    # mission_* trio:
    #
    # * ``mission_ref`` — the cross-reference payload that ties a job
    #   row to its linked mission. ``{mission_id, agent_id,
    #   liveness}`` — a single payload an agent can read to learn the
    #   mission's state without a separate ``get_mission`` call. Per
    #   draft §3.3 the cross-reference is MANDATORY on terminal job
    #   payloads (job_get / job_list / watch_job events); the field is
    #   also surfaced on non-terminal payloads for consistency (the
    #   shape stays uniform across the four Fix-C surfaces — §8.2).
    # * ``outcome`` — the asymmetric outcome token. ALWAYS ``null`` on
    #   transport payloads (per draft §3.2: ``outcome: null`` on
    #   transport = "NOT done" by construction); the SAME field on a
    #   mission payload carries the outcome value when terminal.
    #   The agent branches on a literal key: ``outcome is None`` ⇒
    #   "use ``get_mission`` / ``await_mission`` for the work
    #   question".
    #
    # Census note: both fields are derived from the same
    # ``MissionResolver`` + ``WorkResolverService`` the existing M1
    # fields source from — no new writers, no new admissions-state
    # mutations, no JobItem creation. Census stays frozen at 23.
    outcome: str | None = Field(
        default=None,
        description=(
            "M2: ALWAYS null on transport payloads. The asymmetric "
            "outcome token — ``outcome: null`` on a job means "
            "'NOT done' (the transport layer has nothing to say "
            "about the work). For the actual outcome, use the "
            "mission tools (``get_mission`` / ``await_mission``) "
            "which carry the value when terminal. A literal key "
            "the agent can branch on."
        ),
    )
    mission_ref: dict[str, Any] | None = Field(
        default=None,
        description=(
            "M2: cross-reference to the linked mission "
            "({mission_id, agent_id, liveness}). MANDATORY on "
            "terminal job payloads (contract draft §3.3). The "
            "shape is uniform across task and message rows — for "
            "task rows ``liveness`` is the row's own canonical "
            "status; for mirror rows ``liveness`` is the linked "
            "instance's canonical mission liveness. ``None`` when "
            "the resolver degraded (no linked instance)."
        ),
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "job_id": "job-uuid",
                "status": "completed",
                "priority": 7,
                "agent_id": "developer",
                "agent_dir": "/agents/developer",
                "project_id": "project-uuid",
                "instance_id": "session-uuid",
                "created_at": "2025-03-15T10:00:00Z",
                "started_at": "2025-03-15T10:00:01Z",
                "completed_at": "2025-03-15T10:05:00Z",
                "result_summary": "Fixed login bug - added token refresh logic",
                "error_message": None,
                "terminal_reason": "completed",
                "job_type": "task",
                "mission_liveness": None,
                "position": None,
                "message": "Job completed successfully",
                # M1 (mission-class, 2026-09-02) — additive mission
                # projection fields (always-on since WS3).
                "mission_id": None,
                "mission_epoch": None,
                "mission_terminal_reason": None,
            }
        }
    }

    @model_serializer
    def _serialize(self) -> dict[str, Any]:
        """Custom serializer: emit the M1 ``mission_*`` keys explicitly.

        M1 (mission-class, 2026-09-02) contract: the three
        ``mission_*`` keys surface verbatim from the model's state.
        Always-on since WS3 — the former
        the M1 mission-projection kill-switch OFF-omission gate was
        removed with the kill-switch, so the keys are present on
        every response serialized via this schema (additive vs the
        pre-M1 wire format; older clients ignore the extra keys).

        Without this serializer, Pydantic would emit its default
        field ordering; the explicit dict keeps the four Fix-C read
        surfaces (:meth:`WorkRecord.to_dict`,
        :meth:`_ResolvedWork.to_payload`,
        :meth:`_ResolvedWork.to_completed_payload`, and this
        serializer) in lock-step via the shared
        ``mission_projection_to_dict`` helper.

        Truth rationale (one line): the return value is filtered as a
        serialization helper because ``_is_serialization_dict`` short-
        circuits on ``isinstance(parent, ast.Return)`` — the
        constitution scanner never reaches the ``"admission_state"``
        key in this dict literal.
        """
        return {
            "job_id": self.job_id,
            "status": self.status,
            "admission_state": self.admission_state,
            "priority": self.priority,
            "agent_id": self.agent_id,
            "agent_dir": self.agent_dir,
            "project_id": self.project_id,
            "queue_id": self.queue_id,
            "instance_id": self.instance_id,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "result_summary": self.result_summary,
            "error_message": self.error_message,
            "position": self.position,
            "message": self.message,
            "source": self.source,
            "job_metadata": self.job_metadata,
            "cancelled_at": self.cancelled_at,
            "idempotency_key": self.idempotency_key,
            "dlq_reason": self.dlq_reason,
            "retry_count": self.retry_count,
            "moved_to_dlq_at": self.moved_to_dlq_at,
            "deleted_at": self.deleted_at,
            "terminal_reason": self.terminal_reason,
            "job_type": self.job_type,
            "mission_liveness": self.mission_liveness,
            # 7d4a3bd9 Fix 1 (2026-09-26) — machine-readable escalation
            # flag surfaces verbatim from the model state so the
            # FE narrowings can key off the boolean (paired with the
            # surfaced ``status`` string ``completed (gate escalated
            # — unverified)`` — see JobResponse.completion_gate_escalated
            # field docstring).
            "completion_gate_escalated": self.completion_gate_escalated,
            # F10 drift-reconciler receipt block (additive). The three
            # keys are ALWAYS present (the same always-on wire contract
            # as the ``mission_*`` keys) so a consumer can key off the
            # discriminator without a presence check; the value is
            # ``None`` for a naturally-completed task. The three alias
            # fields carry the SAME dict object (documented in
            # ``WorkRecord``) — broadcast through all three is
            # intentional.
            "reconciliation": self.reconciliation,
            "reconciliation_block": self.reconciliation_block,
            "drift_reconciliation": self.drift_reconciliation,
            **mission_projection_to_dict(
                mission_id=self.mission_id,
                mission_epoch=self.mission_epoch,
                mission_terminal_reason=self.mission_terminal_reason,
            ),
            # M2 (mission-class) — anti-trap guardrails. Both keys
            # surface verbatim from the model state — the caller
            # (``_job_to_response`` in ``daemon/routers/jobs_crud.py``)
            # populates ``mission_ref`` from the resolver-backed
            # :class:`WorkRecord` and leaves ``outcome`` ``None``
            # (the contract draft §3.2 asymmetric-outcome rule:
            # transport payloads ALWAYS carry ``outcome: null``).
            "outcome": self.outcome,
            "mission_ref": self.mission_ref,
        }


class JobListResponse(BaseModel):
    """Response for listing jobs."""
    
    jobs: list[JobResponse] = Field(default_factory=list, description="List of jobs")
    total: int = Field(..., description="Total number of jobs matching the query")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "jobs": [
                    {
                        "job_id": "job-uuid-1",
                        "status": "pending",
                        "priority": 8,
                        "agent_dir": "/agents/developer",
                        "project_id": "project-uuid",
                        "created_at": "2025-03-15T10:00:00Z",
                        "position": 1
                    }
                ],
                "total": 1
            }
        }
    }


class JobValidationError(BaseModel):
    """Validation error response."""
    
    error: str = Field(default="Validation Error", description="Error type")
    details: list[dict[str, str | int]] = Field(default_factory=list, description="Validation error details")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "error": "Validation Error",
                "details": [
                    {"field": "priority", "message": "Must be between 1 and 10"}
                ]
            }
        }
    }


class JobNotFoundResponse(BaseModel):
    """Not found error response."""
    
    error: str = Field(default="Job not found", description="Error type")
    job_id: str = Field(..., description="The job ID that was not found")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "error": "Job not found",
                "job_id": "invalid-uuid"
            }
        }
    }


class JobCleanupResponse(BaseModel):
    """Response for the ``POST /api/jobs/cleanup`` "system reset" endpoint.

    Counter breakdown:
      * ``cancelled_queued`` — number of PENDING (queued) jobs that
        were batch-updated to ``admission_state='done'`` /
        ``terminal_reason='cancelled'`` in a single SQL UPDATE.
      * ``cancelled_active`` — number of PROCESSING (active) jobs
        whose per-row ``cancel_job`` cascade returned ``True`` (lock
        released + instance terminated).
      * ``orphaned_reaped`` — number of *ghost* active jobs whose
        underlying instance is already terminal (or missing), so the
        cancel cascade above has nothing to terminate. These jobs
        slipped through the natural finalize path (e.g. observer
        feedback dropped because the worker process died mid-ack) and
        had to be force-finalized via the orphan reaper. Excluded from
        ``total_processed`` so the contract for the existing two
        counters is preserved.
      * ``reconciled_bad_state`` — number of bad-state Tasks (paused/
        pending whose linked JobItem is already terminal done/dead)
        that were batch-reconciled to CANCELLED by
        :meth:`TaskRepository.batch_reconcile_bad_state_tasks`. Like
        ``orphaned_reaped``, this is excluded from ``total_processed``
        because it reconciles Task rows, not JobItem rows.
      * ``terminated_instances`` — number of zombie instances
        (non-terminal ``instances.status`` with no live JobItem and
        no live Task) transitioned to ``TERMINATED`` by Bucket 5 of
        the cleanup pipeline via
        :meth:`SQLModelInstanceRepository.transition_status_if`.
        Excluded from ``total_processed`` because it operates on the
        ``instances`` table, not ``job_queue_items`` — same treatment
        as ``orphaned_reaped`` and ``reconciled_bad_state``.
      * ``total_processed`` — sum of ``cancelled_queued`` +
        ``cancelled_active``.
    """

    cancelled_queued: int = Field(
        ...,
        ge=0,
        description="Number of queued (PENDING) jobs that were cancelled",
    )
    cancelled_active: int = Field(
        ...,
        ge=0,
        description=(
            "Number of active (PROCESSING) jobs whose cancel cascade completed"
        ),
    )
    orphaned_reaped: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of orphan active jobs (instance terminal or missing) "
            "that were force-finalized to clear the ghost active counter"
        ),
    )
    reconciled_bad_state: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of bad-state Tasks (paused/pending whose linked "
            "JobItem is terminal) batch-reconciled to CANCELLED. "
            "Excluded from total_processed."
        ),
    )
    terminated_instances: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of zombie instances (non-terminal with no live work) "
            "that were terminated. Excluded from total_processed."
        ),
    )
    total_processed: int = Field(
        ...,
        ge=0,
        description="Sum of cancelled_queued + cancelled_active",
    )

    @model_validator(mode="after")
    def validate_total_processed(self) -> "JobCleanupResponse":
        """Enforce ``total_processed == cancelled_queued + cancelled_active``.

        The cleanup endpoint builds ``total_processed`` as the sum of the
        two per-bucket counts; pinning the invariant here means a future
        refactor of the service layer that drops a count (or double-
        counts a row) cannot silently produce a misleading
        ``total_processed`` in the response body.
        """
        if self.total_processed != self.cancelled_queued + self.cancelled_active:
            raise ValueError(
                f"total_processed ({self.total_processed}) must equal "
                f"cancelled_queued + cancelled_active "
                f"({self.cancelled_queued} + {self.cancelled_active} "
                f"= {self.cancelled_queued + self.cancelled_active})"
            )
        return self

    model_config = {
        "json_schema_extra": {
            "example": {
                "cancelled_queued": 12,
                "cancelled_active": 3,
                "orphaned_reaped": 1,
                "reconciled_bad_state": 2,
                "total_processed": 15,
            }
        }
    }


# Backward compatibility aliases
TaskCreateRequest = JobCreateRequest
TaskResponse = JobResponse
TaskListResponse = JobListResponse
TaskValidationError = JobValidationError
TaskNotFoundResponse = JobNotFoundResponse


# ==================== Job Queue Management Schemas ====================


class JobQueueResponse(BaseModel):
    """Response for a single job queue."""
    
    queue_id: str = Field(..., description="Unique queue identifier")
    project_id: str = Field(..., description="Project ID this queue belongs to")
    queue_name: str = Field(..., description="Queue name")
    queue_type: str = Field(..., description="Queue type: 'fifo' or 'parallel'")
    concurrency_limit: int = Field(..., description="Maximum concurrent jobs")
    is_system: bool = Field(..., description="Whether this is a system queue")
    is_paused: bool = Field(..., description="Whether the queue is paused")
    description: str | None = Field(default=None, description="Queue description")
    created_at: str = Field(..., description="Queue creation timestamp")
    updated_at: str = Field(..., description="Queue last update timestamp")
    active_jobs: int = Field(default=0, description="Number of currently active jobs")
    pending_jobs: int = Field(default=0, description="Number of pending jobs")
    bad_state_jobs: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of bad-state tasks (paused/pending) whose linked "
            "JobItem is terminal (done/dead)"
        ),
    )
    oldest_pending_age_seconds: int | None = Field(
        default=None,
        description="Age in seconds of the oldest pending (queued) job, or None if none",
    )
    held_for_peak_hours: bool = Field(
        default=False,
        description="Whether the queue is currently held for peak hours",
    )
    peak_hold_reason: str | None = Field(
        default=None,
        description="Reason the queue is held for peak hours (if held)",
    )
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "queue_id": "queue-uuid",
                "project_id": "project-uuid",
                "queue_name": "default",
                "queue_type": "fifo",
                "concurrency_limit": 1,
                "is_system": False,
                "is_paused": False,
                "description": "Default job queue",
                "created_at": "2025-03-15T10:00:00",
                "updated_at": "2025-03-15T10:00:00",
                "active_jobs": 0,
                "pending_jobs": 5,
                "bad_state_jobs": 0,
                "oldest_pending_age_seconds": None,
                "held_for_peak_hours": False,
                "peak_hold_reason": None
            }
        }
    }


class CleanupPreflightResponse(BaseModel):
    """Response for ``GET /api/jobs/cleanup/preflight``.

    Read-only system-wide counts used by the frontend to render the
    red-glow + tooltip on the System Cleanup button. The preflight is
    intentionally NOT guarded by ``is_write_paused`` (W1): it is a pure
    COUNT query and must surface stale rows even during a write pause,
    which is precisely when bad-state / zombie items accumulate most.

    WS4 mission lens (2026-09-06): ``zombie_instance_count`` counts the
    reap-eligible instances under the widened mission-lens predicate
    (own queued defer-lane rows no longer shield — the stalled-holder
    self-shield exemption).

    Unblock-round ITEM 11 (2026-09-06, ``fix/defer-self-witness-and-cleanup``):
    ``live_instance_count`` / ``live_instance_ids`` are the
    TRUTH-survivor set: non-terminal ∧ not-zombie ∧ no non-mirror
    ``active``/``queued`` JobItem. They enumerate the instances
    cleanup will NOT terminate. The round-2 shape (``non-terminal ∖
    zombie``) over-promised survival — a holder of a non-mirror ACTIVE
    mission JobItem is a non-zombie per the WS4 mission lens, so
    round-2 listed it as "will remain". But Bucket 2's per-row
    ``cancel_job`` cascade (cancel + ``terminate_instance``) takes
    exactly those holders. The unblock-round post-filter
    (``SQLModelInstanceRepository.has_real_active_or_queued_work``)
    narrows the list to instances Bucket 1 / Bucket 2 will NOT touch.

    ``defer_blocked_count`` surfaces the defer lane SEPARATELY
    (pending defer-lane jobs) — deliberately NOT folded into
    ``bad_state_count``: bad-state Tasks are reconciled by cleanup,
    deferred messages are NOT (the constitution-era mirror protection),
    so conflating the two would promise an action cleanup does not
    take.
    """

    bad_state_count: int = Field(
        default=0,
        ge=0,
        description=(
            "System-wide count of bad-state tasks (paused/pending) whose "
            "linked JobItem is terminal (done/dead)"
        ),
    )
    zombie_instance_count: int = Field(
        default=0,
        ge=0,
        description=(
            "System-wide count of reap-eligible (zombie) instances under "
            "the WS4 mission-lens predicate (own queued defer-lane rows "
            "no longer shield)"
        ),
    )
    live_instance_count: int = Field(
        default=0,
        ge=0,
        description=(
            "System-wide count of TRULY-retained (truth-survivor) "
            "instances: non-terminal ∧ not-zombie ∧ no non-mirror "
            "ACTIVE/queued JobItem (cleanup will NOT terminate these "
            "— live Tasks or non-terminal children only, no Bucket-1/2 "
            "cancellable work)"
        ),
    )
    live_instance_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Bounded (first 20) instance_ids of the truth-survivor "
            "instances that cleanup will NOT terminate, for the "
            "operator-facing listing. Round-2 erroneously listed "
            "non-mirror ACTIVE-jobitem holders here; the unblock-round "
            "post-filter excludes them."
        ),
    )
    defer_blocked_count: int = Field(
        default=0,
        ge=0,
        description=(
            "System-wide count of pending (queued) defer-lane jobs — "
            "surfaced separately from bad_state_count because cleanup "
            "does NOT cancel them (mirror protection); use the defer "
            "warning's holder actions instead"
        ),
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "bad_state_count": 2,
                "zombie_instance_count": 1,
                "live_instance_count": 3,
                "live_instance_ids": ["inst-a", "inst-b", "inst-c"],
                "defer_blocked_count": 1,
            }
        }
    }


class DeferHolderForceCompleteResponse(BaseModel):
    """Response for ``POST /api/jobs/defer-holders/{instance_id}/force-complete``.

    WS4 holder action — terminates a stalled (mirrors-only) defer-gate
    holder after re-deriving the mirrors-only state server-side.
    """

    instance_id: str = Field(..., description="The targeted holder instance")
    terminated: bool = Field(
        ...,
        description=(
            "True when the termination cascade ran; False when the "
            "safety guard refused (probe reports live non-defer work)"
        ),
    )
    probe_busy: bool = Field(
        ...,
        description=(
            "Result of the execution-time mirrors-only re-derivation "
            "(has_active_non_deferred_work with the holder as "
            "requester). False = mirrors-only confirmed."
        ),
    )
    message: str = Field(
        default="", description="Human-readable outcome for the FE snackbar"
    )


class DeferHolderResendResponse(BaseModel):
    """Response for ``POST /api/jobs/defer-holders/{instance_id}/resend-foreground``.

    WS4 holder action — cancels the holder's queued defer-lane jobs
    and re-enqueues their message content as NEW foreground message
    jobs (not mirror mutations).
    """

    instance_id: str = Field(..., description="The targeted holder instance")
    found_defer_jobs: int = Field(..., ge=0, description="Queued defer-lane jobs found on the holder's books")
    cancelled_defer_jobs: int = Field(..., ge=0, description="Jobs successfully cancelled")
    resend_results: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Per-row outcomes: cancelled_job_id plus the new foreground job_id/message_id, or an error/skipped note",
    )
    skipped_empty_content: int = Field(
        default=0, ge=0, description="Cancelled jobs with empty content (nothing to re-send)"
    )
    message: str = Field(
        default="", description="Human-readable outcome for the FE snackbar"
    )


class JobQueueListResponse(BaseModel):
    """Response for listing job queues."""
    
    queues: list[JobQueueResponse] = Field(default_factory=list, description="List of job queues")
    total: int = Field(..., description="Total number of queues")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "queues": [
                    {
                        "queue_id": "queue-uuid-1",
                        "project_id": "project-uuid",
                        "queue_name": "default",
                        "queue_type": "fifo",
                        "concurrency_limit": 1,
                        "is_system": False,
                        "is_paused": False,
                        "description": "Default job queue",
                        "created_at": "2025-03-15T10:00:00",
                        "updated_at": "2025-03-15T10:00:00",
                        "active_jobs": 0,
                        "pending_jobs": 3
                    }
                ],
                "total": 1
            }
        }
    }


class JobQueueCreateRequest(BaseModel):
    """Request body for creating a new job queue."""
    
    queue_name: str = Field(..., min_length=1, max_length=100, description="Queue name")
    queue_type: str = Field(default="fifo", description="Queue type: 'fifo', 'parallel', 'defer', or 'background'")
    concurrency_limit: int = Field(default=1, ge=1, le=20, description="Max concurrent jobs")
    description: str | None = Field(default=None, max_length=500, description="Queue description")
    
    @field_validator("queue_type")
    @classmethod
    def validate_queue_type(cls, v: str) -> str:
        if v not in ("fifo", "parallel", "defer", "background"):
            raise ValueError("queue_type must be 'fifo', 'parallel', 'defer', or 'background'")
        return v
    
    @field_validator("queue_name")
    @classmethod
    def validate_queue_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Queue name cannot be empty or whitespace-only")
        reserved = ("system_fifo_queue", "system_parallel_queue", "system_kb_fifo_queue", "system_defer_queue", "system_background_queue")
        if v.lower() in reserved:
            raise ValueError(f"'{v}' is a reserved queue name")
        return v
    
    @model_validator(mode="after")
    def validate_queue_concurrency(self) -> "JobQueueCreateRequest":
        if self.queue_type == "fifo" and self.concurrency_limit != 1:
            raise ValueError("FIFO queues must have concurrency_limit=1")
        if self.queue_type in ("defer", "background") and self.concurrency_limit != 1:
            raise ValueError("Defer/background queues must have concurrency_limit=1")
        return self
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "queue_name": "my-queue",
                "queue_type": "parallel",
                "concurrency_limit": 3,
                "description": "Custom parallel processing queue"
            }
        }
    }


class JobQueueUpdateRequest(BaseModel):
    """Request body for updating a job queue."""
    
    queue_name: str | None = Field(default=None, min_length=1, max_length=100, description="New queue name")
    queue_type: str | None = Field(default=None, description="Queue type: 'fifo', 'parallel', 'defer', or 'background'")
    concurrency_limit: int | None = Field(default=None, ge=1, le=20, description="New concurrency limit")
    is_paused: bool | None = Field(default=None, description="Pause/unpause the queue")
    description: str | None = Field(default=None, max_length=500, description="New description")
    
    @field_validator("queue_type")
    @classmethod
    def validate_queue_type(cls, v: str | None) -> str | None:
        if v is not None and v not in ("fifo", "parallel", "defer", "background"):
            raise ValueError("queue_type must be 'fifo', 'parallel', 'defer', or 'background'")
        return v
    
    @field_validator("queue_name")
    @classmethod
    def validate_queue_name(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip()
            if not v:
                raise ValueError("Queue name cannot be empty or whitespace-only")
            reserved = ("system_fifo_queue", "system_parallel_queue", "system_kb_fifo_queue", "system_defer_queue", "system_background_queue")
            if v.lower() in reserved:
                raise ValueError(f"'{v}' is a reserved queue name")
        return v
    
    @model_validator(mode="after")
    def validate_queue_concurrency(self) -> "JobQueueUpdateRequest":
        # Only validate when BOTH queue_type AND concurrency_limit are explicitly provided
        if self.queue_type is not None and self.concurrency_limit is not None:
            if self.queue_type == "fifo" and self.concurrency_limit != 1:
                raise ValueError("FIFO queues must have concurrency_limit=1")
            if self.queue_type in ("defer", "background") and self.concurrency_limit != 1:
                raise ValueError("Defer/background queues must have concurrency_limit=1")
        return self
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "queue_name": "updated-queue",
                "concurrency_limit": 5,
                "is_paused": False,
                "description": "Updated queue description"
            }
        }
    }


class JobQueueNotFoundResponse(BaseModel):
    """Not found error response for job queues."""
    
    error: str = Field(default="Job queue not found", description="Error type")
    queue_id: str = Field(..., description="The queue ID that was not found")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "error": "Job queue not found",
                "queue_id": "invalid-uuid"
            }
        }
    }


class EnsureSystemQueuesResponse(BaseModel):
    """Response for ensuring system queues exist."""
    
    project_id: str = Field(..., description="Project identifier")
    existing_queues: list[str] = Field(default_factory=list, description="Names of queues that already existed")
    created_queues: list[str] = Field(default_factory=list, description="Names of queues that were newly created")
    total_system_queues: int = Field(..., description="Total number of system queues (existing + created)")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "project_id": "project-uuid",
                "existing_queues": ["system_fifo_queue", "system_parallel_queue"],
                "created_queues": ["system_kb_fifo_queue", "system_defer_queue", "system_background_queue"],
                "total_system_queues": 5
            }
        }
    }


# ==================== Project Schemas ====================


class ProjectResponse(BaseModel):
    """Response for a single project."""
    
    project_id: str = Field(..., description="Unique project identifier")
    name: str = Field(..., description="Project name")
    project_type: str = Field(..., description="Project type")
    status: str = Field(..., description="Project status (active, paused, completed, archived)")
    main_directory: str | None = Field(default=None, description="Main directory path")
    related_directories: list[str] = Field(default_factory=list, description="Related directory paths")
    description: str | None = Field(default=None, description="Project description")
    job_queue_paused: bool = Field(default=False, description="Whether job queue is paused")
    tags: list[str] = Field(default_factory=list, description="Project tags")
    shortnames: list[str] = Field(default_factory=list, description="Project shortnames")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Project metadata")
    relationships: dict[str, list[str]] = Field(default_factory=dict, description="Project relationships")
    critical_notes: list[dict] | None = Field(default=None, description="Critical notes entries")
    recent_history: list[dict] | None = Field(default=None, description="Recent history entries")
    creator_instance_id: str | None = Field(default=None, description="Creator instance ID")
    creator_agent_id: str | None = Field(default=None, description="Creator agent ID")
    created_at: str = Field(..., description="Project creation timestamp")
    updated_at: str = Field(..., description="Project update timestamp")
    is_system: bool = Field(default=False, description="Whether this is a system-reserved project")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "project_id": "project-uuid",
                "name": "My Project",
                "project_type": "software",
                "status": "active",
                "main_directory": "/path/to/project",
                "related_directories": [],
                "description": "A sample project",
                "job_queue_paused": False,
                "tags": ["python", "web"],
                "shortnames": ["myproj"],
                "metadata": {},
                "relationships": {},
                "creator_instance_id": "session-uuid",
                "creator_agent_id": "developer",
                "created_at": "2025-03-15T10:00:00",
                "updated_at": "2025-03-15T10:00:00",
                "is_system": False
            }
        }
    }


class ProjectListResponse(BaseModel):
    """Response for listing projects."""
    
    projects: list[ProjectResponse] = Field(default_factory=list, description="List of projects")
    total: int = Field(..., description="Total number of projects")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "projects": [
                    {
                        "project_id": "project-uuid-1",
                        "name": "Project 1",
                        "project_type": "software",
                        "status": "active",
                        "job_queue_paused": False,
                        "tags": ["python"],
                        "created_at": "2025-03-15T10:00:00",
                        "updated_at": "2025-03-15T10:00:00",
                        "is_system": False
                    }
                ],
                "total": 1
            }
        }
    }


class ProjectNotFoundResponse(BaseModel):
    """Not found error response for projects."""
    
    error: str = Field(default="Project not found", description="Error type")
    project_id: str = Field(..., description="The project ID that was not found")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "error": "Project not found",
                "project_id": "invalid-uuid"
            }
        }
    }


class ProjectCreateRequest(BaseModel):
    """Request body for creating a new project."""
    
    name: str = Field(..., min_length=1, max_length=200, description="Project name (unique)")
    project_type: str = Field(default="general", description="Project type")
    main_directory: str | None = Field(default=None, description="Main directory path")
    description: str | None = Field(default=None, max_length=1000, description="Project description")
    tags: list[str] = Field(default_factory=list, description="Project tags")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "name": "My New Project",
                "project_type": "software",
                "main_directory": "/path/to/project",
                "description": "A sample project",
                "tags": ["python", "web"]
            }
        }
    }


# ==================== Project History Schemas ====================


class ProjectHistoryEntryResponse(BaseModel):
    """Response schema for a single project history entry."""
    id: str = Field(..., description="Unique entry ID")
    project_id: str = Field(..., description="Owning project ID")
    entry_type: str = Field(..., description="Type of history entry")
    summary: str = Field(..., description="Brief summary of the entry")
    details: str | None = Field(default=None, description="Detailed description")
    source_agent: str | None = Field(default=None, description="Agent that created the entry")
    source_instance_id: str | None = Field(default=None, description="Instance that created the entry")
    entry_metadata: dict[str, Any] | None = Field(default=None, description="Additional metadata")
    created_at: str | None = Field(default=None, description="Creation timestamp")

    model_config = {
        "json_schema_extra": {
            "example": {
                "id": "entry-uuid",
                "project_id": "project-uuid",
                "entry_type": "milestone",
                "summary": "Completed Phase 1 implementation",
                "details": "Data layer and repository implementation",
                "source_agent": "developer",
                "source_instance_id": "session-uuid",
                "entry_metadata": {"phase": 1},
                "created_at": "2025-03-15T10:00:00+00:00"
            }
        }
    }


class ProjectHistoryListResponse(BaseModel):
    """Paginated list of project history entries."""
    entries: list[ProjectHistoryEntryResponse] = Field(default_factory=list, description="History entries")
    total: int = Field(..., description="Total number of matching entries")
    limit: int = Field(..., description="Maximum entries per page")
    offset: int = Field(..., description="Number of entries skipped")

    model_config = {
        "json_schema_extra": {
            "example": {
                "entries": [
                    {
                        "id": "entry-uuid",
                        "project_id": "project-uuid",
                        "entry_type": "milestone",
                        "summary": "Completed Phase 1",
                        "created_at": "2025-03-15T10:00:00+00:00"
                    }
                ],
                "total": 1,
                "limit": 20,
                "offset": 0
            }
        }
    }


class ProjectHistoryAddRequest(BaseModel):
    """Request body for adding a project history entry."""
    entry_type: str = Field(..., description="Type of history entry")
    summary: str = Field(..., description="Brief summary of the entry")
    details: str | None = Field(default=None, description="Detailed description")
    entry_metadata: dict[str, Any] | None = Field(default=None, description="Additional metadata")

    model_config = {
        "json_schema_extra": {
            "example": {
                "entry_type": "milestone",
                "summary": "Completed Phase 1 implementation",
                "details": "Data layer and repository implementation",
                "entry_metadata": {"phase": 1}
            }
        }
    }


class ProjectHistorySearchResponse(BaseModel):
    """Search results for project history entries."""
    entries: list[ProjectHistoryEntryResponse] = Field(default_factory=list, description="Matching history entries")
    total: int = Field(..., description="Total number of matching entries")
    limit: int = Field(..., description="Maximum entries per page")
    offset: int = Field(..., description="Number of entries skipped")
    query: str = Field(..., description="The search query used")

    model_config = {
        "json_schema_extra": {
            "example": {
                "entries": [
                    {
                        "id": "entry-uuid",
                        "project_id": "project-uuid",
                        "entry_type": "note",
                        "summary": "TODO: Add tests",
                        "created_at": "2025-03-15T10:00:00+00:00"
                    }
                ],
                "total": 1,
                "limit": 20,
                "offset": 0,
                "query": "tests"
            }
        }
    }


class LanguagePreferenceResponse(BaseModel):
    """Response for the current language preference."""

    language: str = Field(..., description="Current language preference")


class LanguagePreferenceUpdate(BaseModel):
    """Request body for updating the language preference."""

    language: str = Field(
        ...,
        min_length=1,
        max_length=100,
        pattern=r'^[A-Za-z\u00C0-\u017F \-()]+$',
        description="Preferred language name — letters, spaces, hyphens, and parentheses only",
    )


class TimezonePreferenceResponse(BaseModel):
    """Response for the current user timezone preference.

    ``utc_offset`` is the zone's CURRENT offset (DST-correct at read time),
    e.g. ``"+07:00"`` — display-only, recomputed on every GET. Both fields
    are ``null`` when the preference is unset.
    """

    timezone: str | None = Field(
        default=None, description="Current IANA timezone preference, or null when unset"
    )
    utc_offset: str | None = Field(
        default=None,
        description="The zone's current UTC offset (e.g. '+07:00'); null when unset",
    )


class TimezonePreferenceUpdate(BaseModel):
    """Request body for updating the user timezone preference.

    ``null`` OR an empty string CLEARS the setting (falls back through the
    tz resolution chain). A non-empty value must be a valid IANA timezone
    name — validated by the router via ``daemon.util.tz._validate_iana``
    (a regex cannot express the IANA grammar; the tzdb is the authority).
    """

    timezone: str | None = Field(
        ...,
        max_length=100,
        description="IANA timezone name (e.g. 'Asia/Bangkok'); null or empty clears the preference",
    )


class TimezoneOptionsResponse(BaseModel):
    """Response for ``GET /api/settings/timezones`` — the canonical IANA
    picker list.

    Sourced from :func:`zoneinfo.available_timezones` so the picker can
    never drift from the validator. Every entry is a key that
    :class:`zoneinfo.ZoneInfo` resolves on the host (the backend
    validator uses the same ZoneInfo, so the invariant
    ``list ⊆ keys the validator accepts`` holds by construction)."""

    timezones: list[str] = Field(
        ...,
        description=(
            "Sorted IANA timezone keys (canonical + non-aliased) that "
            "resolve via ZoneInfo on this host — the picker's source of truth"
        ),
    )


# ==================== Editor Preference Schemas ====================


class VSCodeStatus(BaseModel):
    """Status block for the VS Code server returned by editor settings endpoints."""

    available: bool = Field(
        default=False,
        description="Whether the code-server binary is resolvable on PATH",
    )
    binary_path: str | None = Field(
        default=None,
        description="Resolved path to the code-server binary, or null if not found",
    )
    status: str = Field(
        default="stopped",
        description="VSCodeServerState.status: stopped|starting|running|crashed|stopping",
    )
    allow_remote: bool = Field(
        default=False,
        description="Whether the server is configured to allow remote access",
    )
    # Auto-restart contract (Phase: vscode-reliability-fixes): when the
    # watchdog flips state.status to ``crashed`` it also records the
    # exit code and a log-tail diagnostic on the manager's state. These
    # two fields expose that diagnostic to the frontend so operators can
    # see WHY the server crashed (e.g. last 50 lines of code-server's
    # stdout/stderr) without having to SSH into the host.
    last_error: str | None = Field(
        default=None,
        description=(
            "Last crash diagnostic from the watchdog — includes the "
            "exit code and the tail of the code-server log buffer. "
            "None when no crash has been recorded yet."
        ),
    )
    exit_code: int | None = Field(
        default=None,
        description=(
            "Last process exit code observed by the watchdog (None "
            "while the process is still alive)."
        ),
    )
    # C4: port and pid REMOVED — defeats proxy boundary


class EditorPreferenceResponse(BaseModel):
    """Response for GET/PUT /api/settings/editor."""

    editor: str = Field(
        ...,
        description="Current editor preference: 'builtin' or 'vscode'",
    )
    vscode: VSCodeStatus = Field(
        default_factory=VSCodeStatus,
        description="VS Code server status block",
    )


class EditorPreferenceUpdate(BaseModel):
    """Request body for PUT /api/settings/editor."""

    editor: str = Field(
        ...,
        min_length=1,
        max_length=32,
        description="Editor preference: 'builtin' or 'vscode'",
    )

    @field_validator("editor")
    @classmethod
    def _validate_editor(cls, v: str) -> str:
        # Lazy import to avoid a hard daemon import at schema-load time.
        from daemon import constants

        if v not in constants.EDITOR_OPTIONS:
            raise ValueError(
                f"editor must be one of {constants.EDITOR_OPTIONS}, got '{v}'"
            )
        return v


class VSCodeStatusResponse(BaseModel):
    """Lightweight response for GET /api/settings/vscode/status."""

    status: str = Field(
        default="stopped",
        description="VSCodeServerState.status: stopped|starting|running|crashed|stopping",
    )
    # C4: port and pid REMOVED — defeats proxy boundary


# ==================== Default Agent Versions Schemas ====================


class DefaultAgentVersionsResponse(BaseModel):
    """Response for GET /api/settings/default-agent-versions."""

    default_versions: dict[str, str | None] = Field(
        default_factory=dict,
        description="Map of agent_id → version_tag (null means use base version)",
    )


class DefaultAgentVersionUpdate(BaseModel):
    """Request body for PUT /api/settings/default-agent-versions."""

    agent_id: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Agent identifier (e.g., 'developer', 'tester')",
    )
    version_tag: str | None = Field(
        default=None,
        description="Default version tag for this agent (null to reset to base)",
    )

    @field_validator("agent_id")
    @classmethod
    def _validate_agent_id(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("agent_id must be a non-empty string")
        return cleaned

    @field_validator("version_tag")
    @classmethod
    def _validate_version_tag(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("version_tag must be a non-empty string or null")
        return cleaned


# ==================== Blueprint Peak Hours Schemas ====================


class BlueprintPeakHoursResponse(BaseModel):
    """Response for GET /api/settings/blueprint-peak-hours.

    The daemon-side daily blueprint scan skips itself when the local
    time falls inside the [start, end) hour window. The window is
    expressed in ``tz_offset`` (UTC offset in whole hours, e.g. 7 for
    GMT+7) so the operator can match their working-day timeline.

    PROVENANCE (``source``). The three window values are served from
    the operator's saved configuration when it exists and from the
    built-in defaults (12:00 - 20:00 GMT+7) when it does not. Without
    a provenance field the reader cannot tell the two apart, so a
    default is presented as if somebody had set it. ``source`` says
    WHICH of the two is on the wire:

    * ``"stored"`` — at least one ``blueprint_peak_hours_*`` metadata
      row exists. (A PARTIAL store is still ``"stored"``: the fields
      that have no row fall back to the default and say so through
      their value.)
    * ``"default"`` — no such row exists; every value below is the
      built-in default.

    The field is ADDITIVE — ``start`` / ``end`` / ``tz_offset`` keep
    their names, types and values, so an existing client keeps
    working unchanged.
    """

    start: int = Field(..., description="Inclusive start hour 0-23 (local time)")
    end: int = Field(..., description="Exclusive end hour 0-23 (local time)")
    tz_offset: int = Field(..., description="UTC offset in whole hours (e.g. 7 for GMT+7)")
    source: Literal["default", "stored"] = Field(
        ...,
        description=(
            "Provenance of the window: 'stored' = the operator saved "
            "peak-hours metadata (at least one of the three keys exists); "
            "'default' = nothing stored, so the values above are the "
            "built-in defaults (12:00 - 20:00 GMT+7)."
        ),
    )


class BlueprintPeakHoursUpdate(BaseModel):
    """Request body for PUT /api/settings/blueprint-peak-hours."""

    start: int = Field(..., ge=0, le=23, description="Inclusive start hour 0-23")
    end: int = Field(..., ge=0, le=23, description="Exclusive end hour 0-23")
    tz_offset: int = Field(
        ...,
        ge=-12,
        le=14,
        description="UTC offset in whole hours (-12 to 14, e.g. 7 for GMT+7)",
    )


# ==================== Plane Config Schemas ====================


class PlaneConfigResponse(BaseModel):
    """Response for GET /api/settings/plane.

    The frontend uses this to decide whether to show the "Plan" nav
    item and mount the Plane iframe. ``enabled`` is true only when the
    ``PLANE_BASE_URL`` environment variable is set to a non-empty value.
    """

    enabled: bool = Field(..., description="Whether Plane integration is enabled")
    url: str = Field(..., description="The Plane base URL (empty string if disabled)")


# ==================== Plane Project Sync Schemas (Phase 3) ====================
# Manual re-sync endpoint (POST /api/plane/sync/{project_id}). The response
# carries the resulting sync state + action + plane_project_id so the caller
# can reconcile downstream state without a second GET roundtrip.


class PlaneProjectSyncRequest(BaseModel):
    """Request body for POST /api/plane/sync/{project_id}.

    Currently no fields — the endpoint is a "force a re-sync of this
    project right now" trigger. Reserved for future flags (e.g. a
    "reset_attempt_count" knob) without breaking the wire shape.
    """

    model_config = {
        "json_schema_extra": {
            "example": {},
        }
    }


class PlaneProjectSyncResponse(BaseModel):
    """Response body for POST /api/plane/sync/{project_id}.

    Fields mirror :meth:`daemon.services.plane_sync_service.PlaneSyncService.sync_project`
    with the addition of ``project_id`` (the URL path param is echoed so
    the client can correlate the result with its request without parsing
    a separate ``Location`` header).

    The ``status`` field carries the canonical state after the attempt:
    ``"linked"`` / ``"drift"`` / ``"error"`` / ``"disabled"`` /
    ``"syncing"`` / ``"not_found"``.
    """

    project_id: str = Field(..., description="Echo of the URL path parameter")
    status: str = Field(..., description="Resulting sync state after the attempt")
    action: str | None = Field(
        default=None,
        description="CREATE/UPDATE/RECREATE outcome — None on error/disabled/syncing/not_found",
    )
    plane_project_id: str | None = Field(
        default=None,
        description="Plane's UUID for the project (when known)",
    )
    synced_at: str | None = Field(
        default=None,
        description="ISO8601 timestamp of the successful sync (None on failure)",
    )
    attempt: int | None = Field(
        default=None,
        description="Consecutive-failure count after this attempt (None on success)",
    )
    message: str | None = Field(
        default=None,
        description="Human-readable detail (errors, disabled reason, rate-limit notice)",
    )


class PlaneProjectSyncErrorResponse(BaseModel):
    """Error envelope for the sync endpoint (404 / 409 / 503).

    The endpoint returns this shape for every non-2xx status code so
    clients can switch on ``error`` without parsing ad-hoc strings.
    """

    error: str = Field(..., description="Stable error code (machine-readable)")
    project_id: str = Field(..., description="The project ID from the URL path")
    message: str = Field(..., description="Human-readable detail")


# ==================== Mission Schemas (M4-i pull-forward) ====================
# HTTP surface for the mission read-model projection (docs/job-task-system.md
# §8.4). Additive to the schema module — mirrors ``MissionRecord``
# (``daemon/services/mission_resolver.py``) field-for-field. Always-on
# since WS3 (the M1 mission-projection kill-switch
# was removed; the routes serve normally with no gating).


class MissionResponse(BaseModel):
    """Response for a single mission (identity == ``instance_id``).

    Mirrors :class:`daemon.services.mission_resolver.MissionRecord`.
    One mission per instance, permanent across terminate→revive (the
    ``instances.parent_id`` permanence inherits onto
    ``parent_mission_id``). ``epoch`` is constant 1 for every
    non-degraded projection until M4(ii) ships ``mission_events`` (§8.3);
    ``epoch``/``liveness``/``last_activity_at`` are ``None`` ONLY on a
    degraded lookup (§8.2 degradation contract — 200 with None-fields,
    never 500).
    """

    mission_id: str | None = Field(
        default=None,
        description="Mission identity == instance_id (§6.6 identity verdict)",
    )
    agent_id: str | None = Field(
        default=None,
        description="Agent this mission works on behalf of (Instance.agent_id)",
    )
    parent_mission_id: str | None = Field(
        default=None,
        description=(
            "Parent instance id (Instance.parent_id, permanent across "
            "revive); null for root missions. Tree-filter client-side "
            "on this field — that is the sanctioned pattern (§8.4)"
        ),
    )
    liveness: str | None = Field(
        default=None,
        description=(
            "Canonical mission liveness: pending/processing/paused/"
            "completed/failed/cancelled (§8.2 value space); null when "
            "degraded. 7d4a3bd9 Fix 1: when ``completion_gate_escalated`` "
            "is True AND liveness is ``completed``, this field carries "
            "the DISTINCT string ``completed (gate escalated — "
            "unverified)`` (canonical constant "
            "``daemon.constants.COMPLETION_GATE_ESCALATED_DISPLAY``) "
            "instead of plain ``completed`` so the unverified shape "
            "is loud at the HTTP router surface. The mission row's "
            "canonical liveness stays untouched in the resolver so "
            "filters / await / W4 dead-letter precedence match the "
            "canonical vocabulary."
        ),
    )
    # 7d4a3bd9 Fix 1 (2026-09-26, reviewer-flagged A4.1): the HTTP
    # router surface now carries the machine-readable escalation flag
    # alongside the surfaced string. True when the linked instance row
    # carries ``completion_gate_escalated=True`` (the attestation gate
    # ended the mission via ``terminal_after_bound`` — completion
    # UNVERIFIED). Default ``False`` for non-escalated missions; the
    # field is additive vs the pre-amendment response schema.
    completion_gate_escalated: bool = Field(
        default=False,
        description=(
            "7d4a3bd9 Fix 1 — True when the mission ended via the "
            "attestation gate's ``terminal_after_bound`` escalation "
            "(completion UNVERIFIED). Pairs with the surfaced "
            "``liveness`` string ``completed (gate escalated — "
            "unverified)`` so the FE can render verbatim and the "
            "filters / await logic keep matching the canonical "
            "liveness vocabulary."
        ),
    )
    terminal_reason: str | None = Field(
        default=None,
        description=(
            "Terminal cause for terminal missions: completed/failed/"
            "cancelled, or dead_letter when a linked JobItem is in "
            "admission_state='dead' (W4 hazard, §8.3); null for live "
            "missions and degraded lookups"
        ),
    )
    epoch: int | None = Field(
        default=None,
        description=(
            "Current epoch number — constant 1 for every non-degraded "
            "projection until M4(ii) mission_events (§8.3); null only "
            "on degraded lookups"
        ),
    )
    linked_jobs: list[str] = Field(
        default_factory=list,
        description=(
            "JobItem.job_id values linked to this mission (best-effort; "
            "empty on jobs-lookup degradation)"
        ),
    )
    started_at: str | None = Field(
        default=None,
        description=(
            "ISO-8601 last_activity_at of the instance (closest "
            "analogue to 'work began'); falls back to created_at; null "
            "when neither exists or degraded"
        ),
    )
    last_activity_at: str | None = Field(
        default=None,
        description="ISO-8601 pass-through of Instance.last_activity_at; null when unset or degraded",
    )
    # Mission tree panel (2026-09-07, ``feature/job-queue-mission-tree``)
    # — display-source fields. HONEST NULLS ONLY: ``null`` means the
    # instance_metadata key is absent (or the lookup degraded); the
    # server NEVER fabricates a fallback label — the FE owns fallback
    # rendering.
    title: str | None = Field(
        default=None,
        # S-3 (second-pass review fold, 2026-09-07): sane display bound
        # on the wire surface. NOTE — schemas.py has NO pre-existing
        # max_length convention to match (this is the first constrained
        # string field in this module); 500 is the reviewer-suggested
        # bound. Response-side validation: a stored title longer than
        # 500 chars fails response validation (500) rather than
        # silently shipping an over-long wire payload.
        max_length=500,
        description=(
            "Mission display title (instance_metadata['title']); null "
            "when unset, non-string, or whitespace-only — no "
            "server-side fallback label is fabricated. Bounded at 500 "
            "chars on the wire (max_length)."
        ),
    )
    initiative_preview: str | None = Field(
        default=None,
        description=(
            "First 140 chars of instance_metadata['initiative_message'] "
            "(INITIATIVE_PREVIEW_MAX_CHARS=140): the raw message is "
            "WHITESPACE-COLLAPSED first, THEN truncated to 140 chars "
            "by a plain slice (no ellipsis); null when unset, "
            "non-string, or whitespace-collapsed-to-empty — no "
            "server-side fallback label is fabricated"
        ),
    )


class MissionListResponse(BaseModel):
    """Envelope for GET /missions (list).

    Follows the repo pagination convention (``total`` / ``limit`` /
    ``offset`` / ``has_more``, cf. ``InstanceListResponse``) with two
    honesty-carrying deviations documented in §8.4: ``total`` and
    ``has_more`` are nullable (``null`` = "count unavailable" — the
    count SQL leg degraded; must NOT be rendered as 0/false), and
    ``degraded`` is an explicit whole-page-degrade marker (empty rows
    because the count/page SQL leg failed).
    """

    missions: list[MissionResponse] = Field(
        default_factory=list,
        description="Mission rows for this page, in SQL order",
    )
    total: int | None = Field(
        default=None,
        description=(
            "Total missions matching the filters; null when the count "
            "leg degraded (operator signal: count unavailable, not zero)"
        ),
    )
    limit: int = Field(..., description="Effective page size (clamped to [1, 100])")
    offset: int = Field(..., description="Effective page offset (>= 0)")
    has_more: bool | None = Field(
        default=None,
        description=(
            "(offset + limit) < total; null when total is unavailable "
            "(degraded count leg)"
        ),
    )
    degraded: bool = Field(
        default=False,
        description=(
            "True when the count/page SQL leg failed (§8.2 whole-page "
            "degrade): missions is empty and total/has_more are null. "
            "False when rows were served fully. The two distinct "
            "degrade shapes stay disambiguated here: (a) the count/"
            "page-leg failure above (whole-page degrade, "
            "degraded=True), and (b) the **jobs-leg** failure where "
            "rows ARE servable but each row's ``linked_jobs=[]`` and "
            "the W4 sub-check is unavailable — for that case "
            "degraded STAYS False (§8.2 indistinguishable-by-design: "
            "the liveness-derived terminal reason stands as the W4 "
            "answer, the warning is logged server-side, and the "
            "shape stays servable so the renderer does not invent a "
            "whole-page failure from a single-leg failure)."
        ),
    )


class DeferBlockHolderResponse(BaseModel):
    """One defer-gate busy-set witness (docs/job-task-system.md §8.5).

    Emitted by ``GET /api/queues/defer-blocked``. Witnesses are
    enumerated with the gate's OWN predicate composition (the shared
    builders in ``daemon/repositories/job_queue/_idle_predicate_sql.py``)
    — display truth == gate truth by construction.
    """

    instance_id: str = Field(
        description=(
            "Witness instance id; empty string for a legacy-clause "
            "witness whose JobItem has no instance row (the row is "
            "kept so holders-non-empty always mirrors gate-blocked)"
        ),
    )
    agent: str = Field(
        description=(
            "Instance.agent_id when an instance row exists, else the "
            "witness JobItem's own agent_id"
        ),
    )
    status: str = Field(
        description=(
            "Raw Instance.status of the witness (the gate's truthmaker, "
            "shown un-canonicalized); empty string when there is no "
            "instance row"
        ),
    )
    since: str | None = Field(
        default=None,
        description=(
            "Normalized ISO-8601 timestamp (naive → UTC, the "
            "_parse_job_created_at pattern). Source-column fallback "
            "chain varies by holder kind — paused holders report "
            "instances.paused_at falling back through "
            "instances.updated_at then instances.created_at; live "
            "instance-backed holders report instances.last_activity_at "
            "falling back through instances.updated_at then "
            "instances.created_at; instance-less holders report "
            "job_queue_items.created_at directly (no instance-side "
            "fallback chain). None when every source column in the "
            "applies chain is NULL — null-or-empty is possible on "
            "instance-less witnesses whose JobItem.created_at is also "
            "NULL (rare; surfaces un-canonicalized in the wire body)."
        ),
    )
    kind: str = Field(
        description=(
            "Holder kind — one of three values (docs §8.5, WS2): "
            "'paused' when the witness instance's Instance.status is "
            "'paused' (the W2 suspended-but-occupying case — AMBER "
            "severity in the FE render; paused always wins over "
            "stalled); 'stalled' for a non-paused witness whose "
            "gate-busy state is EXCLUSIVELY its OWN settled message "
            "mirrors (the WS1 requester-instance carve-out returns "
            "False when the holder's instance is the requester — the "
            "gate is held by mirrors pinning it against an instance "
            "with no live work; AMBER severity, actionable via "
            "force-complete, WS4 will ship the cleanup mechanic); "
            "'live' for every other witness (a non-paused instance "
            "with genuine non-mirror busy work, OR a legacy-clause "
            "witness with no instance row at all). Kind is purely "
            "descriptive — it is NOT a wire-property severity: the "
            "AMBER / INFO / RED severity conjunction is a client-side "
            "read of (kind, holders.len(), pending_count) per "
            "docs/job-task-system.md §8.5."
        ),
    )


class DeferBlockResponse(BaseModel):
    """Response for ``GET /api/queues/defer-blocked`` (docs §8.5).

    Read-only transparency surface for the defer gate: what it sees,
    enumerated. Zero DML on the path — census frozen at 23.
    """

    defer_blocked: bool = Field(
        description=(
            "The defer gate's busy predicate is currently satisfied — "
            "computed from the enumerated witnesses, which share the "
            "gate's predicate composition (gate-truth == display-truth)"
        ),
    )
    pending_count: int = Field(
        description=(
            "PENDING (admission_state='queued') non-deleted JobItems on "
            "defer-type queues (the system_defer_queue lane), system-wide"
        ),
    )
    holders: list[DeferBlockHolderResponse] = Field(
        default_factory=list,
        description=(
            "The busy-set witnesses, enumerated — paused holders first "
            "(AMBER), then live. Empty iff the gate is NOT blocked; "
            "pending_count > 0 AND holders empty is the RED anomaly "
            "shape (display-side severity conjunction)"
        ),
    )


# ==================== Agent Snapshot Settings Schemas ====================


class SnapshotCreatePreferenceResponse(BaseModel):
    """Response for ``GET /api/settings/snapshot-create``.

    Surfaced to the FE settings menu — the toggle is R15 (gates the
    ``snapshot_create`` WRITE side ONLY; ``snapshot_search`` and
    the warm-start consumption path inside ``spawn_instance`` are
    NEVER gated — consumption is per-agent ``snapshot_enabled``
    instead). When ``enabled=False``
    the operator has chosen opt-out (default, fail-closed); a
    snapshot_create tool call returns the canonical
    ``{"disabled": True, "error": "snapshot_create disabled by settings
    toggle"}`` shape (Wave 2b contract — see
    ``daemon/tools/snapshot_tools.py``).
    """

    enabled: bool = Field(
        ...,
        description=(
            "R15 settings toggle: ``true`` allows snapshot_create writes, "
            "``false`` disables them. Default false (unset → OFF, "
            "fail-closed opt-in rollout)."
        ),
    )


class SnapshotCreatePreferenceUpdate(BaseModel):
    """Request body for ``PUT /api/settings/snapshot-create``."""

    enabled: bool = Field(
        ...,
        description=(
            "Set the R15 settings toggle. ``true`` enables "
            "``snapshot_create`` writes; ``false`` disables them."
        ),
    )


# ==================== Agent Snapshot Monitoring Metrics Schemas ====================


class SnapshotUsageMetricsResponse(BaseModel):
    """Response for ``GET /api/settings/snapshot-usage-metrics`` (R16).

    Aggregated R16 counters — surfaced to the FE for ops visibility.
    MONITORING ONLY — explicitly NOT a ranking signal (R10 forbids
    usage-ranking in v1; the counters here never feed the search
    pipeline; see ``daemon/services/snapshot_metrics_service.py``).

    Shape:

    * ``capture_counts`` — map of ``agent_id -> { created: int }``.
      ``created`` increments on every ``snapshot_create`` invocation,
      REGARDLESS of the R9 verdict (REUSE + NEW + SUPERSEDE +
      CREATE-FRESH all count — cost forensics + adoption tracking).
    * ``spawn_counts_per_snapshot`` — list of
      ``{snapshot_id, count}`` for the snapshots that have warmed at
      least one instance. Cold spawns (`None` snapshot consumption) DO
      NOT count (R16 rider j). Only warmed snapshots surface; the FE
      joins against its own snapshot display for names.
    """

    capture_counts: dict[str, dict[str, int]] = Field(
        default_factory=dict,
        description=(
            "Map ``agent_id -> { created: int }``. Increments on every "
            "``snapshot_create`` invocation regardless of R9 verdict."
        ),
    )

    spawn_counts_per_snapshot: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "Per-snapshot spawn usage — list of ``{snapshot_id, "
            "count}`` for snapshots that warmed at least one instance. "
            "Cold / ``None``-snapshot consumptions are NOT counted "
            "(R16 rider j)."
        ),
    )


# ==================== Daemon Runtime Settings Schemas (db-backed-settings P2 t1 — FROZEN) ====================
# This JSON shape is the Phase 3 FE contract (coupling map: the only
# tight cross-track seam). Changes after Phase 3 starts require
# updating BOTH phases. Field-name/type mirror of the ONE shared
# resolver's output (daemon/services/settings_service.resolve),
# EXCEPT ``value`` — see DaemonSettingEntry.value.


class DaemonSettingEntry(BaseModel):
    """One managed daemon setting — GET ``/api/settings/daemon`` items
    AND the bare PUT/DELETE response body.

    FROZEN write shape (adopted note 4): PUT/DELETE return this model
    BARE — never wrapped in :class:`DaemonSettingsResponse`, never a
    top-level ``restart_required`` on writes; the entry's own
    ``requires_restart`` + ``db_override`` fields carry the restart
    semantics (ruling O3's per-key rule).

    Tier detail fields (``env_value`` / ``yaml_value`` /
    ``db_override``) are OMITTED when absent (``None``) — routes
    serialize with ``response_model_exclude_none=True``. For
    ``sensitive: true`` keys they are omitted ENTIRELY (masking
    applied at the router, architect security addendum 1 — omitted,
    not nulled). Each detail field carries its tier's PARSED,
    VALIDATED value; a present-but-invalid tier value never wins the
    ladder and never renders.

    Value typing is per the managed key's ``value_type`` — ``int``
    for v1's single key (``limits.llm_concurrency``); future typed
    keys widen these annotations per-key at the registry. The
    metrics-collection P0 knobs (``limits.metrics_enabled`` — bool,
    ``limits.metrics_textfile_dir`` — str) are the first non-int
    registry entries, so the value annotations are widened to the
    registry's four value types (``int | str | bool | float``).
    """

    key: str = Field(
        ...,
        description="Managed-key identifier (registry-gated), e.g. 'limits.llm_concurrency'.",
    )
    value: int | str | bool | float = Field(
        ...,
        description=(
            "The BOOT-APPLIED running truth (snapshot.applied_value — "
            "what the daemon actually constructed, e.g. the LLM "
            "semaphore bound at startup). NOT a fresh resolve: when a "
            "DB override was written AFTER boot, value deliberately "
            "lags the winning tier — the divergence between value and "
            "source IS the honest restart-required reporting."
        ),
    )
    source: Literal["db", "env", "yaml", "default"] = Field(
        ...,
        description=(
            "LIVE re-resolve of the winning tier via the ONE shared "
            "resolver: live DB row > live os.environ > boot-time yaml "
            "literal snapshot > registry default."
        ),
    )
    default: int | str | bool | float = Field(
        ...,
        description="Registry default (the ladder's tier 4).",
    )
    env_value: int | str | bool | float | None = Field(
        default=None,
        description=(
            "The env tier's parsed, validated value (os.environ "
            "LIMITS_LLM_CONCURRENCY) — omitted when the var is unset "
            "or holds an invalid value."
        ),
    )
    yaml_value: int | str | bool | float | None = Field(
        default=None,
        description=(
            "The yaml tier's parsed, validated literal — omitted when "
            "the key is not literally present in config.yaml."
        ),
    )
    db_override: int | str | bool | float | None = Field(
        default=None,
        description=(
            "The live DB override row's validated value — omitted "
            "when no (valid) override row exists."
        ),
    )
    requires_restart: bool = Field(
        ...,
        description=(
            "Per-key flag: changes take effect on the next daemon "
            "restart (v1 has no live-apply). The FE keys off THIS "
            "field, not any top-level flag."
        ),
    )
    sensitive: bool = Field(
        ...,
        description=(
            "When true, tier detail fields are omitted from every "
            "response (secret-bearing keys; v1 has none — "
            "limits.llm_concurrency is sensitive=False)."
        ),
    )
    description: str = Field(
        ...,
        description="Operator-facing description from the managed-key registry.",
    )
    #: SYSTEM-LOCK indicator (system-schedule-row-class A5/FIX-8): the key
    #: belongs to a daemon-owned system lane (the disk-watchdog thresholds)
    #: and can be neither set nor cleared through the settings interface.
    #: ``writable`` is always ``not locked``.
    locked: bool = Field(
        default=False,
        description=(
            "True when the key is SYSTEM-LOCKED (a daemon-owned system "
            "schedule's threshold) — settings writes are refused with "
            "SYSTEM_SETTING_READ_ONLY."
        ),
    )
    writable: bool = Field(
        default=True,
        description="False for a SYSTEM-LOCKED key (the inverse of locked).",
    )


class DaemonSettingsResponse(BaseModel):
    """Response for ``GET /api/settings/daemon``.

    ``restart_required`` is DERIVED (true when any key carries a live
    valid ``db_override``). It exists for API consumers/tooling and
    is documented as such; the FE keys off the PER-KEY
    ``requires_restart`` field (adopted ruling O3).

    Post-DELETE the aggregate deliberately stays False (ruling O3):
    the boot-applied value is still running while ``source`` re-reports
    the lower tier, so that value-vs-source divergence no longer
    implies a pending restart.
    """

    settings: list[DaemonSettingEntry] = Field(
        ...,
        description="One entry per registered managed key (registry order).",
    )
    restart_required: bool = Field(
        ...,
        description="Derived: any entry carries a live db_override.",
    )


class DaemonSettingUpdate(BaseModel):
    """Request body for ``PUT /api/settings/daemon/{key}``.

    ``value`` is typed per the managed key at v1 (int — the single
    registry entry's value_type). Non-integral bodies are rejected by
    pydantic (422); out-of-range ints by the registry validator
    (422, e.g. ge=1). The metrics-collection P0 knobs widened the
    registry's value types (bool / str), so the body annotation is
    widened to the registry's four value types; the REGISTRY validator
    remains the one truth for parsing + bounds.
    """

    value: int | str | bool | float = Field(
        ...,
        description=(
            "The override value to persist (validated against the "
            "registry constraint, e.g. ge=1)."
        ),
    )


# ==================== Maintenance Console — Section 1 (Checkpoint Cleanup) ====================
# AM-15 — FROZEN wire shapes (Contract v3, plan-overview §1–§5).
# Frozen surfaces: endpoint paths, payload shapes, error-code literals
# (e.g. 404 code ``not_found`` everywhere; 409 bodies nested under
# ``details`` everywhere), state enums, gate order (Origin FIRST →
# kill-switch → not_initialized → service). Schemas document the
# FROZEN shape via ``Field(..., description=...)`` + ``json_schema_extra``
# examples; OpenAPI consumers pin against these.


class CheckpointCleanupAvailabilityResponse(BaseModel):
    """Response for ``GET /api/maintenance/checkpoint-cleanup/availability``.

    FROZEN — AM-13 state enum: ``ready | backend_unsupported |
    subsystem_disabled | kill_switched``. ``eligible`` is DERIVED
    (``state === 'ready'``); FE branches on ``state`` only.
    """

    eligible: bool = Field(..., description="Derived: state === 'ready'")
    backend: str = Field(..., description="'postgres' | 'sqlite'")
    state: Literal[
        "ready", "backend_unsupported", "subsystem_disabled", "kill_switched"
    ] = Field(
        ...,
        description="ready | backend_unsupported | subsystem_disabled | kill_switched",
    )
    reason: str | None = Field(default=None, description="Diagnostic string; NOT for FE branching")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "eligible": True,
                    "backend": "postgres",
                    "state": "ready",
                    "reason": None,
                },
                {
                    "eligible": False,
                    "backend": "postgres",
                    "state": "kill_switched",
                    "reason": "MAINTENANCE_ENDPOINTS_ENABLED=0",
                },
            ]
        }
    }


class CheckpointCleanupConfigBlock(BaseModel):
    """The ``config`` block of ``/status`` — LIVE effective config at request time.

    ``blob_prune_destructive_default`` reflects the unconditional
    default of the reference-aware blob prune — destructive-on by
    construction since the dual-arm env-flag gate was retired
    (feature/blob-prune-default-on). There is no per-env override;
    operators can still opt out per-call only via the manual
    ``POST /api/maintenance/checkpoint-cleanup/dry-run`` path, which
    stays SELECT-only.
    """

    checkpoint_max_per_thread: int = Field(..., description="Persisted retention cap")
    checkpoint_max_per_thread_floor: int = Field(
        ..., description="Floor constant (CHECKPOINT_MAX_PER_THREAD_FLOOR)"
    )
    cleanup_interval_hours: float = Field(..., description="Auto-cycle interval (hours)")
    blob_prune_destructive_default: bool = Field(
        ..., description=(
            "Always true — destructive prune is the unconditional default "
            "since feature/blob-prune-default-on."
        )
    )


class CheckpointCleanupLastRunSummary(BaseModel):
    """``blobs`` block — dual-flavor keys per [AM-11, A-5 RATIFIED]."""

    scanned_pairs: int = Field(..., description="All (thread, ns) groups scanned")
    would_delete_count: int | None = Field(default=None, description="Dry-run flavor")
    would_free_bytes: int | None = Field(default=None, description="Dry-run flavor")
    would_delete: int | None = Field(default=None, description="Dry-run flavor symmetry")
    bytes: int | None = Field(default=None, description="Dry-run flavor symmetry")
    deleted: int | None = Field(default=None, description="Destructive flavor")
    bytes_freed: int | None = Field(default=None, description="Destructive flavor")
    destructive: bool = Field(..., description="True for destructive runs")
    skipped: list[dict[str, str]] = Field(
        default_factory=list, description="[{thread_id, checkpoint_ns, reason}] (capped at 1000)"
    )
    skipped_truncated: bool = Field(
        default=False, description="True when the 1000-entry cap fired"
    )


class CheckpointCleanupRunSummary(BaseModel):
    """The FROZEN wire shape of ``maintenance_runs.summary_json``.

    Same shape as ``/status`` ``last_run.summary`` (plan-overview §2
    example: exactly ``checkpoint_rows`` + ``writes`` + ``blobs`` +
    ``duration_ms``). Dual-flavor keys live ONLY inside ``blobs``
    (incl. ``blobs.skipped_truncated`` — AM-11); there is no
    top-level ``skipped_truncated`` on the §2 wire.
    """

    checkpoint_rows: dict[str, Any] = Field(
        ..., description="Op D counts: {scanned_pairs, deleted, excess_pairs}"
    )
    writes: dict[str, Any] = Field(..., description="Op D writes counts: {deleted}")
    blobs: CheckpointCleanupLastRunSummary = Field(..., description="Blob prune outcome (dual-flavor)")
    duration_ms: int = Field(..., description="Wall-clock duration (ms)")


class CheckpointCleanupLastRun(BaseModel):
    """``/status`` ``last_run`` — AM-9 semantics.

    Manual ``dry_run`` rows NEVER surface here; only the latest
    ``succeeded|failed`` row of ``kind ∈ {auto, manual_execute}``.
    """

    run_id: str = Field(..., description="ckpt-<...>-<hex8>")
    kind: str = Field(..., description="'auto' | 'manual_execute' (never 'manual_dry_run')")
    started_at: str = Field(..., description="TEXT ISO (+00:00)")
    completed_at: str | None = Field(default=None, description="TEXT ISO (+00:00) on terminal")
    status: str = Field(..., description="'succeeded' | 'failed'")
    summary: dict[str, Any] | None = Field(
        default=None, description="Cycle summary (CheckpointCleanupRunSummary shape)"
    )


class CheckpointCleanupInFlight(BaseModel):
    """``/status`` ``in_flight`` — any ``running`` row, any kind."""

    run_id: str = Field(..., description="ckpt-<...>-<hex8>")
    kind: str = Field(..., description="auto | manual_dry_run | manual_execute")
    started_at: str = Field(..., description="TEXT ISO (+00:00)")
    triggered_by: str = Field(..., description="'system' | 'user'")


class CheckpointCleanupStatusResponse(BaseModel):
    """Response for ``GET /api/maintenance/checkpoint-cleanup/status``.

    FROZEN — config block + last-run summary + in-flight state.
    """

    config: CheckpointCleanupConfigBlock = Field(..., description="Live effective env at request time")
    last_run: CheckpointCleanupLastRun | None = Field(
        default=None, description="Latest succeeded|failed of kind ∈ {auto, manual_execute}"
    )
    in_flight: CheckpointCleanupInFlight | None = Field(
        default=None, description="Any running row"
    )


class CheckpointCleanupDryRunResponse(BaseModel):
    """Response for ``POST /api/maintenance/checkpoint-cleanup/dry-run``.

    FROZEN — ``fresh_until = started_at + MAINTENANCE_DRY_RUN_FRESH_SECONDS``
    (default 300s). ``skipped`` is informational only; not part of
    the confirm echo (AM-3). ``skipped_truncated`` is True when the
    1000-entry cap fired.

    v3.2 projection-class fields (R-1):
      - ``bytes_reclaimable_now`` — EXACT alias of ``would_free_bytes``
        (shape-stability alias; the echo gate binds to
        ``would_free_bytes`` only — AM-3 / INV-13 unchanged).
      - ``bytes_reclaimable_after_row_prune`` — DELTA: blobs currently
        referenced but whose ONLY referencers are excess rows Op D
        will delete. Skipped pairs (R-4) contribute 0.
      - ``bytes_reclaimable_total`` — derived ``now + after``;
        informational; materializing it on a never-pruned DB takes
        the second (Op D) pass.

    All three are projection-class, NEVER gate-bound. Default 0 for
    legacy clients that ignore them; additive on the wire.
    """

    run_id: str = Field(..., description="ckpt-<...>-<hex8> — the audit row's primary key")
    would_delete: dict[str, int] = Field(
        ...,
        description="{checkpoint_rows, writes, blobs, bytes} — destructive-flavor symmetry keys",
    )
    would_delete_count: int = Field(
        ..., description="Canonical count (AM-11)"
    )
    would_free_bytes: int = Field(
        ..., description="Canonical bytes (AM-11)"
    )
    # v3.2 R-1 projection fields (additive; default 0; projection-class,
    # NEVER gate-bound). Field order matches the amendment's §3 example.
    bytes_reclaimable_now: int = Field(
        default=0,
        description=(
            "[v3.2 projection] EXACT alias of would_free_bytes — what this "
            "run (E→D) will free. Informational only; the echo gate binds "
            "to would_free_bytes."
        ),
    )
    bytes_reclaimable_after_row_prune: int = Field(
        default=0,
        description=(
            "[v3.2 projection] DELTA: blobs currently referenced whose "
            "ONLY referencers are excess rows Op D of THIS pass deletes. "
            "Skipped pairs (R-4) contribute 0. Informational only; "
            "requires two passes to materialize on a never-pruned DB."
        ),
    )
    bytes_reclaimable_total: int = Field(
        default=0,
        description=(
            "[v3.2 projection] Derived bytes_reclaimable_now + "
            "bytes_reclaimable_after_row_prune. Informational only."
        ),
    )
    scanned: dict[str, int] = Field(
        ..., description="{thread_ns_pairs} — all (thread, ns) groups"
    )
    skipped: list[dict[str, str]] = Field(
        default_factory=list, description="[{thread_id, checkpoint_ns, reason}] (capped at 1000)"
    )
    skipped_truncated: bool = Field(default=False, description="True when the 1000-entry cap fired")
    duration_ms: int = Field(..., description="Wall-clock (ms)")
    fresh_until: str = Field(
        ..., description="TEXT ISO; execute must reference a dry-run fresher than this"
    )


class CheckpointCleanupExecuteRequest(BaseModel):
    """Request for ``POST /api/maintenance/checkpoint-cleanup/execute``.

    FROZEN — explicit destructive payload. **NO ``idempotency_key``
    field — AM-17 DROPPED; 409-adoption replaces it** (the FE adopts
    ``details.run_id`` from a 409 and resumes polling
    ``GET /runs/{details.run_id}``). Fields are ``Optional`` so the
    router emits the frozen 400 codes, never FastAPI's bare 422.

    v1.1 — additive optional ``vacuum_full: bool | None`` for
    interactive escalation to VACUUM FULL after the destructive
    prune. Default ``None`` = no escalation; ``True`` = run VACUUM
    FULL on the three affected tables after the prune; ``False`` =
    explicitly skip (preserved for symmetry). The three existing
    fields are unchanged. The flag is EXECUTE-ONLY: the ``/dry-run``
    route takes no request body and never honors it (decisions.md
    §D-2/§D-7.2). The scheduled lane is structurally locked (AST
    pins) and never sees this field.
    """

    dry_run_run_id: str | None = Field(
        default=None,
        description="The manual dry-run row id (echoed)",
    )
    expected_bytes: int | None = Field(
        default=None,
        description="Echoed byte count from the dry-run response (AM-3 scope pin)",
    )
    confirm: bool = Field(
        default=False,
        description="Must be True; otherwise the server returns 400 confirm_required",
    )

    # v1.1 — additive optional escalation flag (interactive lane only;
    # the scheduled lane is structurally locked and never sees this field).
    vacuum_full: bool | None = Field(
        default=None,
        description=(
            "v1.1 additive: True = run VACUUM FULL on checkpoints, "
            "checkpoint_writes, checkpoint_blobs after the destructive "
            "prune. False = explicit no-escalation. None (default) = "
            "no escalation. Execute-only — the dry-run route takes no "
            "body and never honors this flag. The scheduled lane is "
            "structurally locked and never honors this flag."
        ),
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "dry_run_run_id": "ckpt-20260927_032000123456-2a18f3c9",
                "expected_bytes": 268435456,
                "confirm": True,
                "vacuum_full": True,
            }
        }
    }


class CheckpointCleanupExecuteResponse(BaseModel):
    """Response for ``POST /api/maintenance/checkpoint-cleanup/execute``.

    FROZEN — 202 shape (``{run_id, status, started_at, advisory,
    expected_duration_ms_hint}``). Both ``advisory`` and
    ``expected_duration_ms_hint`` are ALWAYS present (AM-12). Hint
    unit is milliseconds.

    v1.1 — ``expected_duration_ms_hint`` is the referenced dry-run's
    ``duration_ms``: the LOWER BOUND when ``vacuum_full: true`` (the
    dry-run does not project the FULL phase; watch the poll response's
    ``summary_json.vacuum_full`` block). A residual-ENOSPC failure of
    the FULL phase (SQLSTATE 53100) marks the run ``failed`` with
    ``error_json.code = 'vacuum_full_enospc'`` and ``retriable: true``
    — retriable after space is freed (free space, re-run the same
    dry-run → execute cycle; the headroom check then passes). The
    daemon does NOT auto-retry.
    """

    run_id: str = Field(..., description="ckpt-<...>-<hex8>")
    status: str = Field(..., description="'running'")
    started_at: str = Field(..., description="TEXT ISO (+00:00)")
    advisory: str | None = Field(
        default=None,
        description="'system_busy' when the system is not idle; never a refusal",
    )
    expected_duration_ms_hint: int = Field(
        ...,
        description="The referenced dry-run's duration_ms; unit: milliseconds (AM-12, R-5)",
    )


class CheckpointCleanupRunResponse(BaseModel):
    """Response for ``GET /api/maintenance/checkpoint-cleanup/runs/{run_id}``.

    FROZEN — ``running`` → ``{status, completed_at:null,
    summary:null, error:null}``; terminal → full body; unknown →
    404 ``not_found``.
    """

    run_id: str = Field(..., description="ckpt-<...>-<hex8>")
    kind: str = Field(..., description="auto | manual_dry_run | manual_execute")
    status: str = Field(..., description="running | succeeded | failed | interrupted")
    started_at: str = Field(..., description="TEXT ISO (+00:00)")
    completed_at: str | None = Field(default=None, description="TEXT ISO (+00:00) on terminal")
    summary: dict[str, Any] | None = Field(
        default=None,
        description="Cycle summary (CheckpointCleanupRunSummary shape); null while running",
    )
    error: dict[str, Any] | None = Field(
        default=None,
        description="{code, message} on terminal failure / interrupt; null while running",
    )


class CheckpointCleanupErrorResponse(BaseModel):
    """Error envelope — A-8 RATIFIED structured-dict shape.

    Stable codes for Section 1:
      * 404 ``not_found`` — code literal UNIFIED at every site (C-1)
      * 409 ``run_in_flight`` — ``details.run_id``/``started_at`` for 409-adoption
      * 400 ``confirm_required`` / ``dry_run_required`` / ``dry_run_stale`` /
        ``byte_count_mismatch``
      * 403 ``origin_not_trusted``
      * 503 ``not_initialized`` / ``backend_unsupported`` / ``maintenance_disabled``
    """

    error: str = Field(..., description="Stable error code (machine-readable)")
    message: str = Field(..., description="Human-readable detail")
    details: dict[str, Any] | None = Field(default=None, description="Per-code extras (e.g. run_id, age_seconds)")


# ==================== Ari Managing Empyrea Settings Schemas ====================


class EmpressLovelyCareStatus(BaseModel):
    """The Empress_Lovely_Care arming flag — the read surface of the managed key
    ``empress_lovely_care.enabled``.

    Additive and READ-ONLY: it reports the resolved flag and the tier it
    came from. It carries NO write route of its own.
    """

    enabled: bool = Field(
        ...,
        description=(
            "Whether Empress_Lovely_Care is armed. ``true`` only when the "
            "``empress_lovely_care.enabled`` managed key resolves to true (a DB "
            "override wins over the env tier ``Empress_Lovely_Care``); absent, "
            "false, or unreadable ⇒ ``false`` (default OFF, fail-closed)."
        ),
    )
    source: str = Field(
        ...,
        description=(
            "Which tier the resolved value came from: ``db`` (a DB "
            "override), ``env`` (the ``Empress_Lovely_Care`` env var), ``default`` "
            "(neither tier present — the registry default), or "
            "``unreadable`` (the state could not be resolved ⇒ off)."
        ),
    )


class AriManagingEmpyreaResponse(BaseModel):
    """Response for ``GET /api/settings/ari-managing-empyrea``.

    TWO members, TWO different truths — the docstrings below must not be
    merged into one claim:

    * ``enabled`` — the "Ari is managing Empyrea" capability gate: ENV-ONLY,
      read-only, re-read PER REQUEST. The server-side truth lives entirely
      in ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``
      (``daemon/services/ari_managing_empyrea.py``) — THAT flag has no
      managed key, no DB tier, no cache (a flip needs no daemon restart).
      DEFAULT OFF; absent = off; an invalid/garbage value fails CLOSED to
      off. GET-ONLY by design: there is NO put/post/delete for this path,
      and THAT flag is deliberately NOT a managed key (a managed key would
      carry a DB-override write path — an API-flippable switch, which is
      forbidden).
    * ``empress_lovely_care`` — the Empress_Lovely_Care arming flag: a MANAGED KEY
      (``empress_lovely_care.enabled``) WITH a DB tier AND an L5 cache, read per
      consult (never boot-cached — the cache is invalidated by the
      DB-override write path). DEFAULT OFF; absent or unreadable = off
      (fail-closed). OPERATOR-ONLY: the agent settings tools refuse the
      key, and with auth OFF the DB arm route is refused.
    """

    enabled: bool = Field(
        ...,
        description=(
            "Whether the Ari-managing-Empyrea surface is enabled. "
            "``true`` only when ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED`` is "
            "explicitly set to 1/true/yes (case-insensitive, whitespace-trimmed); "
            "absent, empty, or any other value ⇒ ``false`` (default OFF, fail-closed)."
        ),
    )
    empress_lovely_care: EmpressLovelyCareStatus = Field(
        ...,
        description=(
            "The Empress_Lovely_Care arming flag (the Emperor's switch) — the "
            "managed key ``empress_lovely_care.enabled`` (DB tier + env tier "
            "``Empress_Lovely_Care``), read per consult. Default OFF; absent or "
            "unreadable ⇒ off (fail-closed)."
        ),
    )
