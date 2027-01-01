"""The ``futurer-bundle`` category — the consult's OWN evidence bundle.

ONE read-only tool: ``futurer_bundle_read``.

WHAT THIS READS, AND WHY THIS SURFACE
-------------------------------------
The v0.33.8 cut ("the futurer consult dispatch is dead by design") moved
the consult's evidence bundle OFF the staged file and ONTO the consult's
OWN job row: the canonical facts of the batch's subjects ride
``job_queue_items.metadata`` under the ``"bundle"`` key — the SAME
``{kind, id, title, digest, priority, facts}`` shape the old staged file
carried — and the consult reads them back here.

The row is found by the EXISTING idempotency key
``futurer-sweep-consult:{project_id}:{batch_id}``
(``daemon/services/futurer_sweep/consult.py``:
``consult_idempotency_key``; ``find_by_idempotency_key`` at
``daemon/repositories/job_queue/repository.py``).  The tool reads EXACTLY
ONE row — the batch the caller names — and returns ONLY that row's
canonical facts.  It can never return another batch's facts: the key is
per-batch, and the row's own metadata is re-checked (``trigger`` and
``batch_id``) before anything is returned.

WHY NO FILESYSTEM GRANT
-----------------------
The old design staged a file whose RELATIVE path rode the message — but
the consult profile has NO file-read tool and its workdir is None, so the
staged file had no reader and no resolvable address (plan §0: three
independent kills).  This tool is the WHOLE read channel: a tagged,
id-addressed, bounded read of the caller's own batch.  No path, no
workspace-guard boundary, no grant widening — and the digest<->facts
binding survives, because the facts come from the row the digests were
frozen into.

THE GATES
---------
* **READ ONLY.** There is no write path, no curation, no deletion and no
  pin/unpin anywhere in this module — the only repository call is
  ``find_by_idempotency_key`` (a SELECT).
* **NOT a new privileged category.** The category key ``futurer-bundle``
  is NOT in ``PRIVILEGED_TOOL_CATEGORIES`` — no new privileged category
  is added on this path.
* **Reachable ONLY by an explicit literal allow entry.** The factory
  builds the tool ONLY for the futurer's ``consult`` profile
  (``agent_id == "futurer"`` and ``agent_tag == "consult"``), so the
  tool is not even present in any other agent's tool list: no agent's
  resolved surface gains it, and no default (empty-allow) universe
  inherits it. The grant reaches it by naming the literal tool name.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any

from pydantic import BaseModel, Field

from ._schema_registry import tool
from ._tool_registry import register_tool_category

logger = logging.getLogger(__name__)

#: The category key — NON-privileged, and never named by any agent's
#: ``tools.allow``; the profile names the literal tool name instead.
CATEGORY_KEY = "futurer-bundle"

#: The agent id whose OWN evidence bundle this tool reads.
BUNDLE_AGENT_ID = "futurer"

#: The version tag the read is bound to — the ``futurer[consult]``
#: profile. The base ``futurer`` grant carries no bundle tool at all.
BUNDLE_AGENT_TAG = "consult"

#: The metadata marker a consult row carries (consult.py: CONSULT_TRIGGER).
CONSULT_TRIGGER = "futurer-sweep-consult"

#: The idempotency key's FIRST segment — the literal prefix
#: ``consult_idempotency_key`` builds (``futurer-sweep-consult:
#: {project_id}:{batch_id}``).
CONSULT_KEY_PREFIX = "futurer-sweep-consult"


class FuturerBundleReadInput(BaseModel):
    """Input schema for ``futurer_bundle_read``.

    BOTH arguments are optional so the tool NEVER raises on a bare
    invocation — a missing ``batch_id`` is a typed refusal, not an
    exception.
    """

    batch_id: Annotated[
        str | None,
        Field(
            default=None,
            description="The consult batch id (e.g. 2027-01-01T03) — the "
            "consult message names it; the bundle read is per-batch",
        ),
    ]
    project_id: Annotated[
        str | None,
        Field(
            default=None,
            description="The project the consult ran under — defaults to "
            "the project captured when this instance was built",
        ),
    ]


def _error(msg: str) -> str:
    """House error envelope — tools never raise."""
    return f"ERROR: {msg}"


def _bundle_key(project_id: str, batch_id: str) -> str:
    """The consult row's idempotency key (consult.py:consult_idempotency_key)."""
    return "%s:%s:%s" % (CONSULT_KEY_PREFIX, project_id, batch_id)


def _extract_bundle(row: Any, *, batch_id: str) -> dict[str, Any] | None:
    """The row's OWN bundle — ``None`` when the row is not this batch's.

    Defense-in-depth beyond the idempotency key: the row's metadata must
    carry the consult trigger AND the batch id the caller named, so a
    colliding key can never leak another batch's facts.
    """
    metadata = dict(getattr(row, "job_metadata", None) or {})
    if metadata.get("trigger") != CONSULT_TRIGGER:
        return None
    if str(metadata.get("batch_id") or "") != str(batch_id):
        return None
    bundle = metadata.get("bundle")
    if not isinstance(bundle, dict):
        return None
    subjects = bundle.get("subjects")
    if not isinstance(subjects, list):
        return None
    return bundle


def create_futurer_bundle_tools(
    job_queue_repository: Any,
    *,
    current_instance_id: str = "",
    agent_id: str = "",
    agent_tag: str | None = None,
    project_id: str = "",
) -> list:
    """Build the futurer consult's bundle read tool for one instance.

    THE FACTORY GATE — the tool is built ONLY for the futurer's
    ``consult`` profile. Every other caller (the base ``futurer``, any
    other agent) gets an EMPTY list, so the tool is not present in any
    other agent's tool list at all: no agent's resolved surface grows,
    and the empty-allow (default universe) inheritance cannot pick it
    up either — a tool that is not in the list cannot be filtered into
    it.

    Args:
        job_queue_repository: The seam the consult row is read through —
            anything answering ``find_by_idempotency_key(key)`` (the job
            repository itself, the job-queue service's ``repository``,
            or the manager's ``job_queue_repository`` mount).
        current_instance_id: The caller's instance id (unused by this
            read — the tool reads the caller's OWN batch, addressed by
            the ids the consult message names).
        agent_id: The caller's agent id, captured at factory time.
        agent_tag: The caller's version tag, captured at factory time.
        project_id: The DEFAULT project scope for the idempotency key —
            the project this instance runs under, when the caller's
            invocation omits one.

    Returns:
        A list with the single ``@tool``-decorated callable — or an
        EMPTY list when the caller is not the futurer's consult
        profile.
    """
    if agent_id != BUNDLE_AGENT_ID or agent_tag != BUNDLE_AGENT_TAG:
        return []
    default_project_id = str(project_id or "")

    @register_tool_category(CATEGORY_KEY)
    @tool(args_schema=FuturerBundleReadInput)
    def futurer_bundle_read(
        batch_id: str | None = None,
        project_id: str | None = None,
    ) -> dict | str:
        """Read THIS batch's evidence bundle — the facts my advice is keyed to. Use tool_help("futurer_bundle_read") for details."""
        if agent_id != BUNDLE_AGENT_ID or agent_tag != BUNDLE_AGENT_TAG:
            return _error("bundle read not permitted for this agent")

        batch = str(batch_id or "").strip()
        if not batch:
            # A bare invocation is TOLERATED (never raises) but NEVER
            # guessed: with no batch id there is no row to address, and a
            # guess could read another batch's facts.
            return _error(
                "batch_id is required — the consult message names the batch "
                "(futurer_bundle_read is per-batch, never a guess)"
            )
        proj = str(project_id or "").strip() or default_project_id
        if not proj:
            return _error(
                "project_id is required — the consult message names the "
                "project this batch ran under"
            )

        try:
            row = job_queue_repository.find_by_idempotency_key(
                _bundle_key(proj, batch)
            )
        except Exception:  # noqa: BLE001 — tool boundary swallows all
            logger.exception("futurer_bundle_read failed")
            return _error("CONSULT_QUEUE_UNREADABLE: the consult row could not be read")
        if row is None:
            # FAIL LOUDLY with a typed token when the row is absent — a
            # silent zero would read as "no evidence" when the truth is
            # "the row could not be found".
            return _error(
                "CONSULT_BUNDLE_MISSING: no consult row for batch %r in "
                "project %r (idempotency key %r)"
                % (batch, proj, _bundle_key(proj, batch))
            )

        bundle = _extract_bundle(row, batch_id=batch)
        if bundle is None:
            return _error(
                "CONSULT_BUNDLE_UNSTAGED: the consult row for batch %r "
                "carries no evidence bundle" % (batch,)
            )

        subjects = list(bundle.get("subjects") or [])
        return {
            "batch": batch,
            "project_id": proj,
            "count": len(subjects),
            "subjects": subjects,
        }

    futurer_bundle_read._full_doc_ = """Read MY OWN batch's evidence bundle — the frozen facts my advice is keyed to.

Read-only. The consult that dispatched me carried the batch's digest
list in its message; the FULL canonical facts (kind, id, title, digest,
priority, facts per subject) ride THIS consult job row's metadata, and
this tool reads back EXACTLY the row my batch names — found by the
batch's idempotency key, never guessed.

The facts are the snapshot the digests were computed over: advise on
THESE, and use ``board_get`` as the independent cross-check against
later board edits — never as the digest-bearing source.

Args:
    batch_id: The consult batch id (the dispatch message names it;
        e.g. "2027-01-01T03").
    project_id: The project the consult ran under (optional — defaults
        to the project captured when this instance was built).

Returns:
    dict — `{"batch": ..., "project_id": ..., "count": N,
    "subjects": [{kind, id, title, digest, priority, facts}, ...]}` —
    ONLY this batch's facts.

Errors (never an exception):
    "ERROR: batch_id is required ..." — a bare invocation.
    "ERROR: CONSULT_BUNDLE_MISSING: ..." — no row for the batch.
    "ERROR: CONSULT_BUNDLE_UNSTAGED: ..." — the row carries no bundle.

Examples:
    futurer_bundle_read(batch_id="2027-01-01T03")
    futurer_bundle_read(batch_id="2027-01-01T03", project_id="83da04de")
"""

    return [futurer_bundle_read]


__all__ = [
    "BUNDLE_AGENT_ID",
    "BUNDLE_AGENT_TAG",
    "CATEGORY_KEY",
    "CONSULT_KEY_PREFIX",
    "CONSULT_TRIGGER",
    "create_futurer_bundle_tools",
]
