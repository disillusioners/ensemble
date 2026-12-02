"""Leaf types for the instance messaging subsystem.

This module deliberately has NO heavyweight imports so it can be safely
imported from anywhere in the codebase without pulling in the
``daemon.manager`` import chain (which transitively depends on the
optional ``langchain_mcp_adapters`` package).

The single type declared here, :class:`AsyncMessageResult`, is the
return value of ``enqueue_message`` and is re-exported from
``daemon.manager`` for backward compatibility with consumers that
import it via ``from daemon.manager import AsyncMessageResult``.
"""

import logging
from dataclasses import dataclass


@dataclass
class AsyncMessageResult:
    """Result of async message enqueue.

    The ``job_id`` field carries the cross-system linkage handle
    (``Task.work_id`` == ``JobItem.job_id``) on the POC path; ``None``
    for callers that don't go through ``enqueue_message_job``.

    This dataclass is the canonical definition. Earlier code paths
    kept fallback copies at module level; those were removed because
    they broke type identity (different ``AsyncMessageResult`` classes
    compared unequal even when fields matched). All call sites and
    tests now resolve to this single class via the
    ``daemon.services.messaging_types`` import.
    """

    message_id: str
    instance_id: str
    status: str = "queued"
    job_id: str | None = None  # job_id of the enqueued MESSAGE job (None for non-JQ paths)
    # ── PER-LANE ``queued`` POLARITY (W2, 2026-10-24) ──────────────────
    #
    # ``queued`` means DIFFERENT things on different lanes. Read this
    # before touching a call site:
    #
    # * messaging-service lanes (``InstanceMessagingService.enqueue_message``
    #   / ``enqueue_message_job``) — ``True`` means "the PROCESS_MESSAGE
    #   dispatch Task row was created, so the target WILL be woken";
    #   ``False`` means "no dispatch Task was confirmed".
    # * HTTP lane (``POST /messages`` → ``MessageResponse.queued``) —
    #   ``True`` means "enqueued as a first-class turn" (the same
    #   meaning, surfaced on the wire).
    # * job-tool lane (``job_inject``'s WC branch) — ``True`` is a
    #   LITERAL "enqueued as a first-class turn" (the LOCKED C1-D3
    #   decision); it is NOT the ``AsyncMessageResult.queued`` field.
    #
    # ``queued`` is NEVER "blocked at capacity" — that reading was a
    # doc drift, corrected here (the field used to fall through to the
    # dataclass default ``False`` on EVERY plain enqueue, which made it
    # unreadable; D4(iv) made it mirror the Task creation).
    queued: bool = False
    # W1 (2026-10-24) — WHY ``queued`` is ``False`` (``None`` when the
    # message WAS queued).
    #
    # * ``"deferred_pause_marker"`` — the deferred-pause marker guard
    #   skipped the dispatch Task. The message row survives as an audit
    #   record and the target was NOT woken by it.
    # * ``"task_id_refresh_failed"`` — the dispatch Task row EXISTS but
    #   its id could not be read back (the commit succeeded; only the
    #   ``session.refresh`` failed). The target WILL be woken.
    #
    # The two cases must NOT be conflated: the marker case means "not
    # woken", the refresh case means "woken". Before this split the
    # tool prose asserted "the target was NOT woken" for BOTH — a
    # false marker in the refresh-fail case.
    not_queued_reason: str | None = None
    # sched-fire-watch F1 (leader adjudication 2026-12-01 @ 06ea33c33) —
    # WHICH dedup arm the substrate's compensation took for THIS call:
    # ``"genuine"`` | ``"masquerade"``. Set ONLY when
    # ``compensate_dedup_hit`` actually RAN — i.e. AFTER the
    # deferred-path reset (the deferred lane's deliberate terminal-bypass,
    # DEC-18, is NOT compensated ⇒ ``None`` ⇒ the caller KEEPS its row).
    # This is the ARM signal (the watch-settle lane DROPS the creator's
    # watch on ``"masquerade"``) — it is deliberately NOT derived from
    # ``queued`` (a dispatch-confirmation axis, never a dedup signal).
    dedup_arm: str | None = None
    # sched-fire-watch F1 — ``_comp["job_cancelled"]``: True iff the
    # masquerade compensation actually cancelled the orphan fallback
    # JobItem. The drop decision keys on the ARM above, NEVER on this
    # flag (an uncancellable fallback row is still a phantom).
    dedup_job_cancelled: bool = False


class LinkageContractError(RuntimeError):
    """Raised when the documented ``Task.work_id == JobItem.job_id``
    linkage contract is violated on a job-driven dispatch.

    Fix A (constitution Phase 0 + approach-comparison.md row A):
    on the job-driven path, ``work_id`` is required (it is the
    JobItem's ``job_id``) and the dispatch result's ``job_id`` MUST
    equal the driving JobItem's ``job_id`` (the dispatched Task's
    ``work_id`` must match the JobItem's handle so recovery lookups
    keyed by ``work_id`` hit the right row). Mismatches on the
    job-driven path now raise instead of silently warning — this
    closes the auto-mint fail-open handle (D4) that allowed the
    2026-08-31 f1-misfire incident to slip through.

    Internal paths (agent-to-agent send_message, cascade-resume,
    child reports — no JobItem) legitimately self-mint and the
    ``enforce=False`` default keeps those callers working unchanged.
    """

    def __init__(
        self,
        *,
        source: str,
        expected_job_id: str,
        actual_job_id: str,
        omission: bool = False,
    ) -> None:
        self.source = source
        self.expected_job_id = expected_job_id
        self.actual_job_id = actual_job_id
        if omission:
            # Omission path (M6): no driving JobItem id was supplied and
            # NO Task was minted — narrating the mismatch shape here
            # would forge a phantom mint. Say what was omitted and how
            # to fix it instead. Both id fields stay empty (honest
            # absence, not fabricated placeholders).
            super().__init__(
                f"{source}: LINKAGE CONTRACT VIOLATION (job-driven path, "
                f"enforce=True) — job-driven dispatch arrived with "
                f"work_id=None; auto-mint refused (fail-closed) — pass "
                f"work_id=job_id."
            )
        else:
            super().__init__(
                f"{source}: LINKAGE CONTRACT VIOLATION (job-driven path, "
                f"enforce=True) — driving JobItem {expected_job_id[:8]}... "
                f"but minted Task work_id {actual_job_id[:8]}... "
                f"(Task.work_id != JobItem.job_id). Recovery lookups keyed "
                f"by work_id will miss this Task; investigate the dispatch "
                f"path."
            )


def _assert_linkage_contract(
    result: AsyncMessageResult | None,
    job_id: str,
    *,
    source: str,
    logger: logging.Logger,
    enforce: bool = False,
) -> None:
    """Shared linkage-contract tripwire (f1-misfire batch, council W1).

    Every JobItem-driven ``enqueue_message`` dispatch MUST pass
    ``work_id=job_id`` so the driving Task links to its JobItem (the
    documented ``Task.work_id == JobItem.job_id`` contract). The
    dispatch result's ``job_id`` IS the minted Task's ``work_id`` — a
    mismatch against the driving JobItem means the mint re-keyed the
    Task and recovery surfaces (Pattern-f1 ``get_by_work_id``,
    the work resolver) will miss it.

    Two enforcement modes:

    * **WARN-only (default).** The legacy mode (pre-Fix-A). Mismatches
      log a WARNING and the dispatch proceeds. This mode is retained for
      legacy internal call sites outside the job-driven path, which do not
      use the Fix A omission enforcement.
    * **Enforce (``enforce=True``).** Fix A enforcement mode. All four
      JOB-DRIVEN dispatch sites pass ``work_id_required=True`` and call
      this function with ``enforce=True``; mismatches raise
      :class:`LinkageContractError` instead of warning. There are
      five ``work_id_required=True`` call sites in total: the four
      JOB-DRIVEN dispatch sites enforced here (the observer trigger +
      the JobProcessor main TASK dispatch + the crash-recovery and
      orphan-resume re-spawn sites) PLUS the ``enqueue_message_job``
      site, which is structurally safe — it mints the single shared
      linkage UUID itself and passes it straight through as ``work_id``,
      so it never enters the raise path by construction and needs no
      tripwire (setting ``work_id_required=True`` there is a
      structural guarantee that the ``work_id=job_id`` binding cannot
      be silently removed).

    Single home for the tripwire semantics shared by
    ``JobFeedbackObserver._trigger_next_job`` and
    ``JobProcessor._process_next_job`` (main TASK dispatch +
    the crash-recovery / orphan-resume re-spawn sites).
    """
    if result is None or not getattr(result, "job_id", None):
        return
    if result.job_id == job_id:
        return
    if enforce:
        raise LinkageContractError(
            source=source,
            expected_job_id=job_id,
            actual_job_id=result.job_id,
        )
    logger.warning(
        f"{source}: LINKAGE CONTRACT VIOLATION — task-job dispatch "
        f"for JobItem {job_id[:8]}... minted Task work_id "
        f"{result.job_id[:8]}... (Task.work_id != JobItem.job_id). "
        f"Recovery lookups keyed by work_id will miss this Task; "
        f"investigate the dispatch path."
    )


__all__ = ["AsyncMessageResult", "LinkageContractError", "_assert_linkage_contract"]
