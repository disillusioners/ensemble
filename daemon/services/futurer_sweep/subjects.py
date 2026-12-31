"""SUBJECT SELECTION — daemon-side, read-only, bounded, prioritised (plan §5.2).

The sweep's job is to SELECT; the futurer's job is to ADVISE.  This module
owns the selection half, and it is deliberately daemon-side: the futurer
cannot read the board (the board is ari-only at the tool layer), the
missions or the anomalies, so a prompt-level selection would either widen
a grant or re-implement this inside an LLM's head.

THE FOUR NAMED SOURCES — AND ONLY THESE FOUR
---------------------------------------------

===================  =====  ====================================================
kind                 code   daemon-side source (read-only)
===================  =====  ====================================================
``board-item``       ``bi``  ``board_items`` — status ∈ todo|in_progress|blocked
``mission``          ``mi``  ``job_queue_items`` + ``task`` rows
``anomaly``          ``an``  ``anomaly_reports`` + ``anomaly_clusters``
``lane``             ``ln``  the shared-meta-KV live-lane registry (``wt.active.*``)
===================  =====  ====================================================

``open-question`` is DEFERRED — it has no CONFIRMED daemon-side source, so
a subject of that kind would be INVENTED.  It is not in ``SOURCE_KINDS``
and no reader produces one.

THE DIGEST
----------

``digest = sha256(canonical_json(subject_open_state_facts))`` — the FULL
64-hex, computed over the FACTS ONLY.  The subject KIND is not in the
digest's scope (it lives inside the dedupe KEY, plan §5.1 D3 — the four
kinds live in different namespaces and can collide).

The facts are CANONICAL: sorted keys, sorted lists, and NO volatile fields
(``updated_at``, run ids, timestamps, absolute host paths).  A volatile
field would re-digest every tick and the sweep would re-raise forever.

THE BOUNDS (fixed by the plan — not invented here)
---------------------------------------------------

* ``N = 12`` subjects per batch — the top 12 by priority, ties broken by
  ``kind`` then ``id`` for determinism;
* ``M = 1200`` characters per subject — the canonical form of the subject's
  facts map.  A subject over ``M`` is TRUNCATED to its highest-priority
  facts and the truncation is recorded in the facts as ``truncated: true``.
  The digest is computed on the TRUNCATED facts, so it stays stable.

THE VALUE-BLOCK SEMANTICS (plan §5.2)
--------------------------------------

* ``value`` — the counted quantity;
* ``method`` — a FIXED string from the closed vocabulary
  (:data:`METHODS`);
* ``coverage`` — selected ÷ eligible, rounded to 2 decimals, carried as a
  STRING;
* ``timestamp`` — the batch timestamp.

WHEN THE DENOMINATOR IS UNKNOWN — a capped scan, an unreadable source —
the coverage is NOT GUESSED.  The named unknown
:data:`DISPOSITION_UNREADABLE` is emitted instead, and "no change" is never
minted.  The board list caps at 200 with no offset
(``daemon/services/board_service.py:107`` ``MAX_LIMIT = 200``, clamp at
``:551-552``), so a capped board scan IS an incomplete scan.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Protocol, Sequence

__all__ = [
    "BOARD_SCOPE_EMPTY",
    "DISPOSITION_NO_SOURCES",
    "DISPOSITION_UNREADABLE",
    "FACT_PRIORITY",
    "KIND_CODES",
    "MAX_FACTS_CHARS_PER_SUBJECT",
    "MAX_SUBJECTS_PER_BATCH",
    "METHODS",
    "SOURCE_KINDS",
    "AnomalySource",
    "BoardItemSource",
    "LaneSource",
    "MissionSource",
    "SelectionResult",
    "SourceRead",
    "Subject",
    "SubjectSource",
    "canonical_facts",
    "canonical_json",
    "compute_digest",
    "coverage_string",
    "select_subjects",
    "truncate_facts",
]


#: The four subject kinds — and ONLY these four.
SOURCE_KINDS: tuple[str, ...] = ("board-item", "mission", "anomaly", "lane")

#: The short kind codes used in the stable POK slug (plan §5.1 R9).
KIND_CODES: dict[str, str] = {
    "board-item": "bi",
    "mission": "mi",
    "anomaly": "an",
    "lane": "ln",
}

#: The CLOSED vocabulary of counting methods (plan §5.2).  A value without
#: a named read site is not a value.
METHODS: tuple[str, ...] = (
    "board_list_non_terminal",
    "job_queue_open_missions",
    "anomaly_open_reports",
    "shared_meta_active_lanes",
    "selected_subjects_over_eligible",
    "consults_enqueued_in_batch",
    "consults_landed_in_batch",
    "provider_failures_in_batch",
)

#: The named unknown emitted when the denominator is UNKNOWN (a capped
#: scan, an unreadable source).  NEVER replaced by "no change".
DISPOSITION_UNREADABLE = "DISPOSITION_UNREADABLE(joins_or_overflow)"

#: The named unknown emitted when a BOUND scope holds NO row of ANY
#: status.  A scope that cannot hold a row cannot hold an OPEN row, so
#: its zero is NOT a quiet hour — the denominator is UNKNOWN, never 0.
BOARD_SCOPE_EMPTY = "board scope holds no rows of any status"

#: The named unknown emitted when the selection read NOTHING at all (no
#: source was offered).  "nothing was read" is not "there was nothing to
#: do".
DISPOSITION_NO_SOURCES = "DISPOSITION_NO_SOURCES(no_reading_instrument)"

#: The per-batch subject bound (N).
MAX_SUBJECTS_PER_BATCH = 12

#: The per-subject facts budget in characters (M).
MAX_FACTS_CHARS_PER_SUBJECT = 1200

#: The facts that survive truncation, per kind — MOST important first.
#: Truncation drops from the tail.
FACT_PRIORITY: dict[str, tuple[str, ...]] = {
    "board-item": ("status", "priority", "title", "tags"),
    "mission": ("admission_state", "job_type", "agent_id", "task_status", "task_type"),
    "anomaly": ("category", "severity", "max_severity", "report_count", "outcome", "agent_id"),
    "lane": ("state", "slug", "task_id"),
}

#: The board's NON-TERMINAL statuses (the eligible set).
BOARD_OPEN_STATUSES: tuple[str, ...] = ("todo", "in_progress", "blocked")

#: The board list cap — ``MAX_LIMIT = 200`` at
#: ``daemon/services/board_service.py:107``, clamped at ``:551-552``.
BOARD_LIST_CAP = 200

#: The shared-meta-KV key prefix of the live-lane registry.
LANE_KEY_PREFIX = "wt.active."


# ── the canonical form + the digest ────────────────────────────────────────


def canonical_facts(value: Any) -> Any:
    """Return the CANONICAL form of a facts value.

    Mapping keys are sorted; lists are sorted (they are fact SETS, not
    sequences — an unordered set must not re-digest on a reorder); scalars
    are returned unchanged.
    """
    if isinstance(value, dict):
        return {key: canonical_facts(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        canonical = [canonical_facts(item) for item in value]
        try:
            return sorted(canonical, key=lambda item: json.dumps(item, sort_keys=True))
        except TypeError:  # pragma: no cover — defensive
            return canonical
    return value


def canonical_json(value: Any) -> str:
    """The canonical JSON text of a facts value."""
    return json.dumps(
        canonical_facts(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def compute_digest(facts: Any) -> str:
    """The FULL 64-hex sha256 of the canonical JSON of ``facts``."""
    return hashlib.sha256(canonical_json(facts).encode("utf-8")).hexdigest()


def coverage_string(selected: int, eligible: int | None) -> str | None:
    """The coverage string — ``selected ÷ eligible`` to 2dp, as a STRING.

    ``None`` when the denominator is UNKNOWN (a capped scan, an unreadable
    source).  A guess is never returned: the caller emits the named
    unknown instead.
    """
    if eligible is None or eligible <= 0:
        return None
    return "%.2f" % (float(selected) / float(eligible))


# ── the subject + the source protocol ──────────────────────────────────────


@dataclass(frozen=True)
class Subject:
    """One selected subject — the sweep's unit of work."""

    kind: str
    id: str
    title: str
    facts: dict[str, Any]
    digest: str
    priority: int
    readers: tuple[str, ...] = ()

    def key(self) -> str:
        """The dedupe KEY — kind lives INSIDE the key, not in the digest."""
        return "%s|%s" % (self.kind, self.id)


@dataclass
class SourceRead:
    """What ONE source read — the rows, the denominator, and completeness."""

    method: str
    kind: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    eligible: int | None = None
    complete: bool = True
    error: str | None = None

    @property
    def unreadable(self) -> bool:
        """True when the denominator is unknown — a capped or failed read."""
        return self.error is not None or not self.complete or self.eligible is None


class SubjectSource(Protocol):
    """One read-only subject source."""

    kind: str
    method: str

    def read(self) -> SourceRead:  # pragma: no cover — protocol
        ...


# ── truncation to the M budget ──────────────────────────────────────────────


def truncate_facts(
    facts: dict[str, Any], kind: str, budget: int = MAX_FACTS_CHARS_PER_SUBJECT
) -> dict[str, Any]:
    """Truncate ``facts`` to ``budget`` characters of canonical form.

    The subject's facts are dropped from the LEAST important end (the
    per-kind :data:`FACT_PRIORITY` order) until the canonical form fits.
    A truncated subject carries ``truncated: True`` in its facts, and the
    digest is computed on the TRUNCATED facts so it stays stable.
    """
    canonical = canonical_facts(dict(facts))
    if len(canonical_json(canonical)) <= budget:
        return canonical

    order = list(FACT_PRIORITY.get(kind, ())) + sorted(
        key for key in canonical if key not in FACT_PRIORITY.get(kind, ())
    )
    kept: dict[str, Any] = {}
    for key in order:
        if key not in canonical:
            continue
        candidate = dict(kept)
        candidate[key] = canonical[key]
        if len(canonical_json(candidate)) > budget:
            break
        kept = candidate
    kept["truncated"] = True
    # The truncation marker itself is the LAST fact kept: when not even
    # ONE fact fits the budget, the subject's fact set is the marker
    # alone (``{"truncated": True}``) and its digest is computed over
    # THAT.  The subject is KEPT — dropping it here would make the
    # census's denominator (the eligible count) disagree with the
    # selection's numerator, which is a silent inconsistency rather than
    # a named unknown.  A subject with no facts is not silently lost; it
    # is marked.
    return kept


# ── the selection ──────────────────────────────────────────────────────────


@dataclass
class SelectionResult:
    """The outcome of one selection pass."""

    subjects: list[Subject] = field(default_factory=list)
    census: list[SourceRead] = field(default_factory=list)
    disposition: str | None = None

    @property
    def unreadable(self) -> bool:
        """True when ANY source's denominator is unknown."""
        return self.disposition is not None

    def subjects_by_kind(self) -> dict[str, list[Subject]]:
        """The selected subjects grouped by kind."""
        grouped: dict[str, list[Subject]] = {}
        for subject in self.subjects:
            grouped.setdefault(subject.kind, []).append(subject)
        return grouped


def _subject_from_row(
    row: dict[str, Any],
    *,
    kind: str,
    readers: Sequence[str] = (),
) -> Subject:
    """Build one Subject from a source row.

    The row carries ``id``, ``title``, ``priority``, ``readers`` and
    ``facts``; the facts are truncated to the M budget and the digest is
    computed on the TRUNCATED facts.
    """
    facts = truncate_facts(dict(row.get("facts") or {}), kind)
    digest = compute_digest(facts)
    priority = row.get("priority")
    if not isinstance(priority, int) or isinstance(priority, bool):
        priority = 0
    return Subject(
        kind=kind,
        id=str(row.get("id") or ""),
        title=str(row.get("title") or ""),
        facts=facts,
        digest=digest,
        priority=priority,
        readers=tuple(readers),
    )


def select_subjects(
    sources: Iterable[SubjectSource],
    *,
    limit: int = MAX_SUBJECTS_PER_BATCH,
) -> SelectionResult:
    """Select the batch's subjects from the named sources.

    The selection is BOUNDED (``N`` subjects) and PRIORITISED (highest
    priority first; ties broken by ``kind`` then ``id`` so the order is
    deterministic).

    A source that raises, or whose scan was capped, contributes NO
    subjects and forces the named unknown
    (:data:`DISPOSITION_UNREADABLE`) — a partial scan is never reported as
    a complete one.

    A selection that read NOTHING at all (no source was offered) carries
    the named unknown :data:`DISPOSITION_NO_SOURCES` — "nothing was read"
    is not "there was nothing to do".
    """
    source_list = list(sources)
    if not source_list:
        return SelectionResult(
            subjects=[], census=[], disposition=DISPOSITION_NO_SOURCES
        )

    census: list[SourceRead] = []
    candidates: list[Subject] = []
    for source in source_list:
        try:
            read = source.read()
        except Exception as exc:  # noqa: BLE001 — a failed read is DATA
            read = SourceRead(
                method=getattr(source, "method", "unknown"),
                kind=getattr(source, "kind", "unknown"),
                rows=[],
                eligible=None,
                complete=False,
                error="%s: %s" % (type(exc).__name__, exc),
            )
        census.append(read)
        if read.unreadable:
            continue
        for row in read.rows:
            candidates.append(
                _subject_from_row(
                    row,
                    kind=read.kind,
                    readers=row.get("readers") or (),
                )
            )

    candidates.sort(key=lambda subject: (-subject.priority, subject.kind, subject.id))
    selected = candidates[: max(0, int(limit))]

    disposition = None
    if any(read.unreadable for read in census):
        disposition = DISPOSITION_UNREADABLE

    return SelectionResult(subjects=selected, census=census, disposition=disposition)


# ── the concrete sources ───────────────────────────────────────────────────


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class BoardItemSource:
    """The board's non-terminal items — via :class:`BoardService`.

    The board list caps at 200 with NO offset (``board_service.py:107``,
    clamp ``:551-552``), so a page that reports ``has_more`` is an
    INCOMPLETE scan ⇒ the denominator is unknown ⇒
    :data:`DISPOSITION_UNREADABLE`.
    """

    kind = "board-item"
    method = "board_list_non_terminal"

    def __init__(
        self,
        board_service: Any,
        *,
        project_id: str | None = None,
        readers: Sequence[str] = ("board_list", "board_get"),
    ) -> None:
        self._board_service = board_service
        self._project_id = project_id
        self._readers = tuple(readers)

    def read(self) -> SourceRead:
        payload = self._board_service.list_items(
            status="open",
            project_id=self._project_id,
            limit=BOARD_LIST_CAP,
        )
        items = list(payload.get("items") or [])
        has_more = bool(payload.get("has_more"))
        rows: list[dict[str, Any]] = []
        for item in items:
            status = str(item.get("status") or "")
            if status not in BOARD_OPEN_STATUSES:
                continue
            rows.append(
                {
                    "id": item.get("id"),
                    "title": item.get("title"),
                    "priority": item.get("priority") or 0,
                    "readers": list(self._readers),
                    "facts": {
                        "status": status,
                        "priority": item.get("priority"),
                        "title": str(item.get("title") or ""),
                        "tags": sorted(str(tag) for tag in (item.get("tags") or [])),
                    },
                }
            )
        if not has_more and self._project_id:
            # The SCOPE-CAPABILITY PROBE — a BOUND scope only.
            #
            # A scope that holds NO row of ANY status cannot hold an OPEN
            # row either, so its zero is NOT a quiet hour: the
            # denominator is UNKNOWN, never 0.  The discriminator is rows
            # of ANY status — a scope that holds a ``done`` item but no
            # open one is GENUINELY quiet.  An UNBOUND read (no
            # ``project_id``) skips the probe: the whole board is the
            # scope, and the whole board can hold a row.
            probe_error = self._probe_scope_capability()
            if probe_error is not None:
                return SourceRead(
                    method=self.method,
                    kind=self.kind,
                    rows=rows,
                    eligible=None,
                    complete=False,
                    error=probe_error,
                )
        return SourceRead(
            method=self.method,
            kind=self.kind,
            rows=rows,
            eligible=len(rows) if not has_more else None,
            complete=not has_more,
            error=None if not has_more else "board list capped at %d" % BOARD_LIST_CAP,
        )

    def _probe_scope_capability(self) -> str | None:
        """Probe whether this BOUND scope can hold a row of ANY status.

        ONE cheap query: ``status=None`` means NO status filter, so the
        page holds rows of any status.  Returns ``None`` when the scope
        CAN hold a row (a genuinely quiet scope is NOT a named unknown),
        :data:`BOARD_SCOPE_EMPTY` when the scope holds NO row at all, and
        a typed probe error when the probe itself failed.
        """
        try:
            probe = self._board_service.list_items(
                status=None,
                project_id=self._project_id,
                limit=1,
            )
        except Exception as exc:  # noqa: BLE001 — a failed probe is DATA
            return "board scope probe failed: %s: %s" % (type(exc).__name__, exc)
        probe_items = list(probe.get("items") or []) if isinstance(probe, dict) else []
        if not probe_items:
            return BOARD_SCOPE_EMPTY
        return None


class MissionSource:
    """The open missions — ``job_queue_items`` + ``task`` rows.

    The rows are read through ``reader`` — a callable returning the open
    mission rows.  The default reader is the daemon's own read-only SELECT
    over the job-queue and task tables; injecting a reader keeps the
    selection logic testable without a database.
    """

    kind = "mission"
    method = "job_queue_open_missions"

    def __init__(
        self,
        reader: Callable[[], list[dict[str, Any]]],
        *,
        readers: Sequence[str] = ("job_queue_read",),
    ) -> None:
        self._reader = reader
        self._readers = tuple(readers)

    def read(self) -> SourceRead:
        raw = list(self._reader() or [])
        rows: list[dict[str, Any]] = []
        for entry in raw:
            facts: dict[str, Any] = {
                "admission_state": str(entry.get("admission_state") or ""),
                "job_type": str(entry.get("job_type") or ""),
                "agent_id": str(entry.get("agent_id") or ""),
            }
            if entry.get("task_status"):
                facts["task_status"] = str(entry.get("task_status"))
            if entry.get("task_type"):
                facts["task_type"] = str(entry.get("task_type"))
            rows.append(
                {
                    "id": entry.get("id"),
                    "title": entry.get("title") or "",
                    "priority": entry.get("priority") or 0,
                    "readers": list(self._readers),
                    "facts": facts,
                }
            )
        return SourceRead(
            method=self.method,
            kind=self.kind,
            rows=rows,
            eligible=len(rows),
            complete=True,
        )


class AnomalySource:
    """The open anomalies — ``anomaly_reports`` + ``anomaly_clusters``.

    A cluster reads as OPEN while ``last_report_at >= now - resolve_window``
    (``daemon/config.py:4961`` ``resolve_window_seconds``, default 3600 —
    there is no status column and no reopen race).
    """

    kind = "anomaly"
    method = "anomaly_open_reports"

    def __init__(
        self,
        reader: Callable[[], list[dict[str, Any]]],
        *,
        readers: Sequence[str] = ("nest_report_read",),
    ) -> None:
        self._reader = reader
        self._readers = tuple(readers)

    def read(self) -> SourceRead:
        raw = list(self._reader() or [])
        rows: list[dict[str, Any]] = []
        for entry in raw:
            severity = str(entry.get("severity") or "")
            facts: dict[str, Any] = {
                "category": str(entry.get("category") or ""),
                "severity": severity,
                "max_severity": str(entry.get("max_severity") or severity),
                "report_count": entry.get("report_count"),
                "outcome": str(entry.get("outcome") or ""),
                "agent_id": str(entry.get("agent_id") or ""),
            }
            rows.append(
                {
                    "id": entry.get("id"),
                    "title": entry.get("title") or "",
                    "priority": entry.get("priority") or 0,
                    "readers": list(self._readers),
                    "facts": facts,
                }
            )
        return SourceRead(
            method=self.method,
            kind=self.kind,
            rows=rows,
            eligible=len(rows),
            complete=True,
        )


class LaneSource:
    """The live-lane registry — the shared-meta-KV ``wt.active.*`` records.

    A lane record is eligible when its ``state`` is ``active``.  The
    records' volatile fields (the branch tip, the evidence blob, the owner
    status, the instance list) are NOT facts — only the lane's own stable
    identity is, and NEVER the absolute host path (the secret-free rule).
    """

    kind = "lane"
    method = "shared_meta_active_lanes"

    def __init__(
        self,
        reader: Callable[[], dict[str, Any]],
        *,
        readers: Sequence[str] = ("shared_meta_kv_read",),
    ) -> None:
        self._reader = reader
        self._readers = tuple(readers)

    def read(self) -> SourceRead:
        records = self._reader() or {}
        rows: list[dict[str, Any]] = []
        for key in sorted(records):
            if not key.startswith(LANE_KEY_PREFIX):
                continue
            record = records[key]
            if not isinstance(record, dict):
                continue
            if str(record.get("state") or "") != "active":
                continue
            rows.append(
                {
                    "id": key,
                    "title": str(record.get("slug") or key),
                    "priority": 0,
                    "readers": list(self._readers),
                    "facts": {
                        "state": "active",
                        "slug": str(record.get("slug") or ""),
                        "task_id": str(record.get("task_id") or ""),
                    },
                }
            )
        return SourceRead(
            method=self.method,
            kind=self.kind,
            rows=rows,
            eligible=len(rows),
            complete=True,
        )


# ── the default DB-backed readers ──────────────────────────────────────────


def default_mission_reader(engine: Any) -> Callable[[], list[dict[str, Any]]]:
    """A read-only reader over the open missions (``job_queue_items``)."""

    def _read() -> list[dict[str, Any]]:
        from sqlmodel import Session, select  # noqa: PLC0415

        from daemon.repositories.job_queue.models import (  # noqa: PLC0415
            AdmissionState,
            JobItem,
        )

        with Session(engine) as session:
            rows = session.exec(
                select(JobItem).where(
                    JobItem.admission_state.in_(
                        (AdmissionState.QUEUED.value, AdmissionState.ACTIVE.value)
                    )
                )
            ).all()
            return [
                {
                    "id": row.job_id,
                    "title": row.agent_id or "",
                    "agent_id": row.agent_id or "",
                    "job_type": row.job_type or "",
                    "admission_state": row.admission_state or "",
                    "priority": row.priority or 0,
                }
                for row in rows
            ]

    return _read


def default_anomaly_reader(
    engine: Any, resolve_window_seconds: int = 3600
) -> Callable[[], list[dict[str, Any]]]:
    """A read-only reader over the OPEN anomaly clusters.

    ``resolve_window_seconds`` mirrors ``daemon/config.py:4961``
    (``NestReportConfig.resolve_window_seconds``, default 3600).
    """

    def _read() -> list[dict[str, Any]]:
        from sqlmodel import Session, select  # noqa: PLC0415

        from daemon.repositories.anomaly.models import (  # noqa: PLC0415
            OUTCOME_ACCEPTED,
            AnomalyCluster,
            AnomalyReport,
        )

        cutoff = (
            datetime.now(timezone.utc) - timedelta(seconds=int(resolve_window_seconds))
        ).isoformat()
        with Session(engine) as session:
            clusters = session.exec(
                select(AnomalyCluster).where(AnomalyCluster.last_report_at >= cutoff)
            ).all()
            out: list[dict[str, Any]] = []
            for cluster in clusters:
                reports = session.exec(
                    select(AnomalyReport).where(
                        AnomalyReport.cluster_id == cluster.id,
                        AnomalyReport.outcome == OUTCOME_ACCEPTED,
                    )
                ).all()
                latest = reports[-1] if reports else None
                severity = str(getattr(latest, "severity", "") or cluster.max_severity)
                out.append(
                    {
                        "id": cluster.id,
                        "title": str(getattr(latest, "category", "") or cluster.category),
                        "category": str(getattr(latest, "category", "") or cluster.category),
                        "severity": severity,
                        "max_severity": str(cluster.max_severity or severity),
                        "report_count": int(cluster.report_count or 0),
                        "outcome": str(getattr(latest, "outcome", "") or OUTCOME_ACCEPTED),
                        "agent_id": str(getattr(latest, "agent_id", "") or ""),
                        "priority": 0,
                    }
                )
            return out

    return _read


def default_lane_reader(
    engine: Any, context_key: str
) -> Callable[[], dict[str, Any]]:
    """A read-only reader over the shared-meta-KV live-lane registry."""

    def _read() -> dict[str, Any]:
        from daemon.repositories.shared_meta_kv.repository import (  # noqa: PLC0415
            SharedMetaKVRepository,
        )

        return SharedMetaKVRepository(engine).get_all_as_dict(context_key)

    return _read
