"""THE WRITER — idempotency, the stable slug, the fold, the anchor.

WHAT IS PROVEN HERE
-------------------

* **IDEMPOTENCY** — the same ``(subject, digest)`` twice ⇒ NO second note
  (and no POK write);
* **THE STABLE SLUG** — a changed digest SUPERSEDES the SAME slug; no new
  slug is minted and no orphan accumulates;
* **THE CARRIES REQUIREMENT** — a supersede without a non-empty
  ``carries`` list is REFUSED by the store with
  ``pok_fold_carries_required``; the writer always supplies one, computed
  FROM THE PRIOR BODY;
* **THE ANCHOR** — created ONCE, idempotent create-or-reuse;
* **THE ORDER** — the BOARD note is written FIRST, the POK pointer second
  (the split-brain rule: the board wins);
* **NO STATUS CHANGE** — the sweep never acts on the subject's item.
"""
from __future__ import annotations

from typing import Any

import pytest

from daemon.services.futurer_sweep.subjects import Subject
from daemon.services.futurer_sweep.writer import (
    ANCHOR_TAG,
    POK_FOLD_REFUSED,
    POK_WRITE_FAILED,
    Advice,
    DaemonSweepWriter,
    build_advice_body,
    build_pok_slug,
    parse_advice,
    serialize_advice,
)

PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"
BATCH_ID = "batch-1"
TIMESTAMP = "2026-12-24T00:00:00+00:00"

ADVICE = Advice(
    near_future="ship the provider dormant",
    far_future="the spine's report phase lands",
    quick_win="stage the evidence bundle",
    urgent="the room cap",
    can_delay="the reader duty",
    advantages_and_tradeoffs="board first, pointer second",
    pick="act",
    confidence="0.72",
)


def _board_subject(item_id: str, digest: str = "a" * 64) -> Subject:
    return Subject(
        kind="board-item",
        id=item_id,
        title="the reconciliation",
        facts={"status": "todo"},
        digest=digest,
        priority=3,
        readers=("board_list",),
    )


def _mission_subject(digest: str = "b" * 64) -> Subject:
    return Subject(
        kind="mission",
        id="job-0001",
        title="a mission",
        facts={"admission_state": "queued"},
        digest=digest,
        priority=1,
    )


def _notes(board_service: Any, item_id: str) -> list[dict[str, Any]]:
    return list(board_service.get_item(item_id=item_id).get("notes") or [])


def _anchor_count(board_service: Any) -> int:
    payload = board_service.list_items(tag=ANCHOR_TAG, limit=50)
    return len(payload.get("items") or [])


# ── the slug ───────────────────────────────────────────────────────────────


def test_the_slug_is_stable_and_carries_no_digest() -> None:
    """``futurer-bi-wi-edee77a7`` — no digest in the slug, ever."""
    slug = build_pok_slug("board-item", "wi-edee77a7")
    assert slug == "futurer-bi-wi-edee77a7"
    assert "a" * 64 not in slug
    assert len(slug) <= 44
    # A subject id that is not slug-safe falls back to a STABLE id digest.
    lane = build_pok_slug("lane", "wt.active.feature/x.wi-1")
    assert lane == build_pok_slug("lane", "wt.active.feature/x.wi-1")
    assert len(lane) <= 44
    assert "/" not in lane


# ── the idempotency ────────────────────────────────────────────────────────


def test_the_same_digest_twice_writes_no_second_note(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """The same ``(subject, digest)`` twice ⇒ NO second note."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)

    first = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert first.wrote_note is True
    assert first.pok_outcome == "created"
    assert len(_notes(board_service, item_id)) == 1

    second = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert second.wrote_note is False
    assert second.pok_outcome == "noop"
    assert second.status == "SUPPRESSED"
    assert len(_notes(board_service, item_id)) == 1, "a second note was written"


def test_a_changed_digest_supersedes_the_same_slug(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """A changed digest ⇒ the SAME slug is superseded — no new slug."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id, digest="a" * 64)

    writer.write_advisory(
        subject, ADVICE, digest="a" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    changed = _board_subject(item_id, digest="c" * 64)
    receipt = writer.write_advisory(
        changed, ADVICE, digest="c" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert receipt.pok_slug == "futurer-bi-%s" % item_id
    assert receipt.pok_outcome == "superseded"
    assert receipt.superseded is True


def test_the_pointer_rows_stay_one_per_subject(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """ONE pointer row per ``(kind, subject)`` — ever."""
    from sqlmodel import Session, select

    from daemon.repositories.pok.models import ProjectOperatingKnowledge

    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)
    writer.write_advisory(
        subject, ADVICE, digest="a" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    changed = _board_subject(item_id, digest="c" * 64)
    writer.write_advisory(
        changed, ADVICE, digest="c" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    with Session(pok_service._repo._engine) as session:
        rows = session.exec(
            select(ProjectOperatingKnowledge).where(
                ProjectOperatingKnowledge.project_id == PROJECT_ID
            )
        ).all()
    slugs = {row.slug for row in rows}
    assert slugs == {"futurer-bi-%s" % item_id}, "a new slug was minted"
    active = [row for row in rows if row.status == "active"]
    assert len(active) == 1, "the pointer must be ONE active row"


# ── the closure (plan §5.1) ─────────────────────────────────────────────────


def test_a_closed_subject_is_never_suppressed(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """⚠️ CLOSURE IS NOT THE SUPPRESS CASE (plan §5.1).

    A CLOSED subject whose digest is UNCHANGED must still take the
    closure path: the closure note is written AND the SAME stable slug
    is superseded to a ``closed`` body.  The old code ran the
    idempotency read FIRST and returned "SUPPRESSED" — the pointer was
    never superseded and the subject's pointer dangled on a subject that
    was over.

    Mutation-meaningful: restore the unconditional idempotency read and
    this test goes RED (no second note, no superseded pointer).
    """
    from sqlmodel import Session, select

    from daemon.repositories.pok.models import ProjectOperatingKnowledge

    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)

    first = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert first.status == "SUPPRESSED" or first.wrote_note is True

    closed = writer.write_advisory(
        subject,
        ADVICE,
        digest=subject.digest,
        batch_id=BATCH_ID,
        timestamp=TIMESTAMP,
        closed=True,
    )
    assert closed.status != "SUPPRESSED", "a closure must never be suppressed"
    assert closed.wrote_note is True, "the closure note was not written"
    notes = _notes(board_service, item_id)
    assert len(notes) == 2, "the closure note was suppressed"
    assert any("status: closed" in str(note.get("text") or "") for note in notes)

    with Session(pok_service._repo._engine) as session:
        rows = session.exec(
            select(ProjectOperatingKnowledge).where(
                ProjectOperatingKnowledge.project_id == PROJECT_ID
            )
        ).all()
    active = [row for row in rows if row.status == "active"]
    assert len(active) == 1, "the pointer must be ONE active row"
    assert "advice=closed" in active[0].body, (
        "the pointer was not superseded to a closed body: %s" % active[0].body
    )
    assert "pick=reject" in active[0].body, active[0].body


def test_an_open_subject_with_an_unchanged_digest_is_still_suppressed(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """The suppress case stays scoped to an OPEN subject."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)
    writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    again = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert again.status == "SUPPRESSED"
    assert again.wrote_note is False
    assert len(_notes(board_service, item_id)) == 1


# ── the fold ───────────────────────────────────────────────────────────────


def test_the_store_refuses_a_supersede_without_carries(pok_service: Any) -> None:
    """A supersede without ``carries`` ⇒ ``pok_fold_carries_required``."""
    from daemon.services.pok_service import POKError

    pok_service.upsert(
        project_id=PROJECT_ID,
        slug="futurer-bi-fold-probe",
        body="kind=board-item subject=wi-fold digest=%s" % ("d" * 64),
        reason="the fold probe",
        gate_fn=None,
        agent_id="daemon:futurer-sweep",
    )
    with pytest.raises(POKError) as excinfo:
        pok_service.upsert(
            project_id=PROJECT_ID,
            slug="futurer-bi-fold-probe",
            body="kind=board-item subject=wi-fold digest=%s" % ("e" * 64),
            reason="the fold probe",
            gate_fn=None,
            agent_id="daemon:futurer-sweep",
            intentional_supersede=True,
        )
    assert excinfo.value.code == "pok_fold_carries_required"


def test_the_writer_supplies_the_carries_computed_from_the_prior_body(
    board_service: Any, pok_service: Any
) -> None:
    """The carried clauses come FROM THE PRIOR BODY."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    prior_body = "kind=board-item subject=wi-edee77a7 digest=%s batch=b at=t pick=act advice=x" % (
        "f" * 64
    )
    new_body = "kind=board-item subject=wi-edee77a7 digest=%s batch=b at=t pick=act advice=y" % (
        "0" * 64
    )
    carries = writer._carries_from(prior_body, new_body)
    assert carries == ["kind=board-item", "subject=wi-edee77a7"]
    # A clause the NEW body would drop is a refusal, not a guess.
    with pytest.raises(ValueError):
        writer._carries_from(prior_body, "subject=wi-edee77a7 digest=%s" % ("0" * 64))


def test_a_refused_fold_records_the_typed_status(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """A refused fold ⇒ ``POK_FOLD_REFUSED`` on the board, NO blind retry."""

    class _RefusingPok:
        """A POK service that refuses every supersede."""

        def __init__(self) -> None:
            self.attempts = 0

        def upsert(self, **kwargs: Any) -> Any:
            self.attempts += 1
            from daemon.services.pok_service import POKError

            raise POKError("pok_fold_carries_required", "no carries")

        @property
        def _repo(self) -> Any:
            return None

    refusing = _RefusingPok()
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=refusing, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)

    receipt = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert receipt.status == POK_FOLD_REFUSED
    assert receipt.pok_outcome == "refused"
    assert receipt.wrote_pok is False
    assert refusing.attempts == 1, "the writer must NOT retry blindly"

    notes = _notes(board_service, item_id)
    assert any(POK_FOLD_REFUSED in str(note.get("text") or "") for note in notes)


def test_an_infrastructure_failure_is_not_a_fold_refusal(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """⚠️ AN OUTAGE IS NOT A FOLD REFUSAL (plan §4.3.1).

    ``POK_FOLD_REFUSED`` means the FOLD was refused (the store's
    ``pok_fold_*`` codes).  A DB outage, a timeout, a network error is an
    INFRASTRUCTURE failure and records its OWN typed status.  The old
    code turned EVERY exception into ``POK_FOLD_REFUSED`` — an outage
    was dressed as a policy refusal and hid behind it.

    Mutation-meaningful: restore the blanket ``except`` → ``refused``
    branch and this test goes RED (the status is POK_FOLD_REFUSED and
    the board records the fold refusal instead of the write failure).
    """

    class _BrokenPok:
        """A POK service whose write fails for a NON-fold reason."""

        def __init__(self) -> None:
            self.attempts = 0

        def upsert(self, **kwargs: Any) -> Any:
            self.attempts += 1
            raise RuntimeError("the database is down")

        @property
        def _repo(self) -> Any:
            return None

    broken = _BrokenPok()
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=broken, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)

    receipt = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert receipt.status == POK_WRITE_FAILED, receipt.status
    assert receipt.status != POK_FOLD_REFUSED
    assert receipt.pok_outcome == "failed"
    assert receipt.wrote_pok is False
    assert broken.attempts == 1, "the writer must NOT retry blindly"

    notes = _notes(board_service, item_id)
    assert any(POK_WRITE_FAILED in str(note.get("text") or "") for note in notes)
    assert not any(POK_FOLD_REFUSED in str(note.get("text") or "") for note in notes)
    # THE BOARD NOTE STILL HOLDS THE ADVICE — the split-brain rule.
    assert any(
        "futurer-advice-v1" in str(note.get("text") or "") for note in notes
    ), "the advice note was lost"


def test_a_fold_refusal_still_records_the_fold_status(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """A typed ``pok_fold_*`` refusal keeps ``POK_FOLD_REFUSED``.

    Mutation-meaningful: classify by the exception TYPE instead of the
    fold code and this test goes RED (a ``POKError`` would be recorded
    as an infrastructure failure).
    """

    class _RefusingPok:
        """A POK service that refuses every supersede."""

        def __init__(self) -> None:
            self.attempts = 0

        def upsert(self, **kwargs: Any) -> Any:
            self.attempts += 1
            from daemon.services.pok_service import POKError

            raise POKError("pok_fold_carry_not_in_target", "the carry is not there")

        @property
        def _repo(self) -> Any:
            return None

    refusing = _RefusingPok()
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=refusing, project_id=PROJECT_ID
    )
    item_id = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )["id"]
    subject = _board_subject(item_id)

    receipt = writer.write_advisory(
        subject, ADVICE, digest=subject.digest, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert receipt.status == POK_FOLD_REFUSED
    assert receipt.pok_outcome == "refused"
    notes = _notes(board_service, item_id)
    assert any(POK_FOLD_REFUSED in str(note.get("text") or "") for note in notes)


# ── the anchor ─────────────────────────────────────────────────────────────


def test_the_anchor_item_is_created_once(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """The anchor is created ONCE — an idempotent create-or-reuse."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    writer.write_advisory(
        _mission_subject(), ADVICE, digest="b" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    writer.write_advisory(
        _mission_subject(digest="9" * 64),
        ADVICE,
        digest="9" * 64,
        batch_id=BATCH_ID,
        timestamp=TIMESTAMP,
    )
    assert _anchor_count(board_service) == 1


def test_a_board_subject_never_creates_an_anchor(
    board_service: Any, pok_service: Any
) -> None:
    """A subject with its own board item carries its advice THERE."""
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    created = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )
    subject = Subject(
        kind="board-item",
        id=created["id"],
        title="the reconciliation",
        facts={"status": "todo"},
        digest="a" * 64,
        priority=3,
    )
    writer.write_advisory(
        subject, ADVICE, digest="a" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert _anchor_count(board_service) == 0
    assert len(_notes(board_service, created["id"])) == 1


# ── the order + the no-status-change ──────────────────────────────────────


def test_the_board_note_is_written_first(board_service: Any) -> None:
    """BOARD FIRST, POK SECOND — the split-brain rule."""
    created = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )
    observed: dict[str, Any] = {}

    class _ObservingPok:
        def __init__(self) -> None:
            self._repo = None

        def upsert(self, **kwargs: Any) -> Any:
            # At the moment of the POK write the board note MUST already
            # be there — that is what "the board wins" means.
            observed["notes_at_pok_write"] = len(
                _notes(board_service, created["id"])
            )
            observed["slug"] = kwargs.get("slug")

            class _Outcome:
                action = "created"
                entry = None

            return _Outcome()

    writer = DaemonSweepWriter(
        board_service=board_service,
        pok_service=_ObservingPok(),
        project_id=PROJECT_ID,
    )
    subject = Subject(
        kind="board-item",
        id=created["id"],
        title="the reconciliation",
        facts={"status": "todo"},
        digest="a" * 64,
        priority=3,
    )
    writer.write_advisory(
        subject, ADVICE, digest="a" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert observed["notes_at_pok_write"] == 1, "the POK write happened BEFORE the board note"
    assert observed["slug"] == "futurer-bi-%s" % created["id"]


def test_the_sweep_never_changes_a_status(board_service: Any, pok_service: Any) -> None:
    """A note WITHOUT a status change — the sweep does not act."""
    created = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    subject = Subject(
        kind="board-item",
        id=created["id"],
        title="the reconciliation",
        facts={"status": "todo"},
        digest="a" * 64,
        priority=3,
    )
    writer.write_advisory(
        subject, ADVICE, digest="a" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    item = board_service.get_item(item_id=created["id"])
    assert item["status"] == "todo", "the sweep changed a status"


# ── the serialization ──────────────────────────────────────────────────────


def test_the_advice_serialization_round_trips() -> None:
    """The advice block parses back to exactly what was written."""
    text = serialize_advice(
        kind="board-item",
        subject_id="wi-edee77a7",
        digest="a" * 64,
        batch_id=BATCH_ID,
        timestamp=TIMESTAMP,
        advice=ADVICE,
    )
    parsed = parse_advice(text)
    assert parsed is not None
    assert parsed["kind"] == "board-item"
    assert parsed["subject"] == "wi-edee77a7"
    assert parsed["digest"] == "a" * 64
    assert parsed["batch"] == BATCH_ID
    assert parsed["at"] == TIMESTAMP
    assert parsed["pick"] == "act"
    assert parsed["confidence"] == "0.72"
    assert parsed["near_future"] == ADVICE.near_future
    assert parsed["advantages_and_tradeoffs"] == ADVICE.advantages_and_tradeoffs


def test_the_body_carries_the_full_digest_and_fits_the_budget() -> None:
    """The POK body carries the FULL 64-hex digest — and fits 240 chars."""
    body = build_advice_body(
        kind="board-item",
        subject_id="wi-edee77a7",
        digest="a" * 64,
        batch_id=BATCH_ID,
        timestamp=TIMESTAMP,
        pick="act",
        condensation=ADVICE.quick_win,
    )
    assert "digest=%s" % ("a" * 64) in body
    assert len(body) <= 240
    assert body.startswith("kind=board-item subject=wi-edee77a7")


# ── the live delivery route (the advice is STILL persisted) ────────────────


def test_a_delivery_failure_never_loses_the_advice(
    board_service: Any, pok_service: Any, sweep_project: str
) -> None:
    """A delivery failure ⇒ the advice is PERSISTED and a TYPED STATUS lands.

    The room post is the LIVE delivery route; the board note + POK pointer
    is the DURABLE FALLBACK AND HOME OF RECORD.  A failed post (no live
    recipient, a cap, a bounce, no seat) must never lose the advice and
    must never be a silent drop.
    """
    from daemon.services.futurer_sweep.delivery import (
        DELIVERY_NO_LIVE_RECIPIENT,
        deliver_to_room_sync,
    )

    created = board_service.create_item(
        title="the reconciliation", created_by_instance="daemon:futurer-sweep"
    )
    subject = Subject(
        kind="board-item",
        id=created["id"],
        title="the reconciliation",
        facts={"status": "todo"},
        digest="a" * 64,
        priority=3,
    )
    writer = DaemonSweepWriter(
        board_service=board_service, pok_service=pok_service, project_id=PROJECT_ID
    )
    receipt = writer.write_advisory(
        subject, ADVICE, digest="a" * 64, batch_id=BATCH_ID, timestamp=TIMESTAMP
    )
    assert receipt.wrote_note is True, "the advice must be persisted FIRST"

    # No ari instance exists in the in-memory engine ⇒ no live recipient.
    outcome = deliver_to_room_sync(
        room_service=object(),
        engine=board_service._engine,
        text="futurer-sweep · advice",
        author_instance_id="daemon:futurer-sweep",
    )
    assert outcome.delivered is False
    assert outcome.status == DELIVERY_NO_LIVE_RECIPIENT
    assert outcome.failed is True

    # The advice is still on the board — the home of record.
    assert len(_notes(board_service, created["id"])) == 1


def test_the_delivery_recipient_is_resolved_by_liveness_not_membership(
    sweep_engine: Any,
) -> None:
    """LIVENESS, NEVER ROSTER MEMBERSHIP."""
    from datetime import datetime, timedelta, timezone

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.services.futurer_sweep.delivery import resolve_live_ari

    now = datetime.now(timezone.utc)
    with Session(sweep_engine) as session:
        session.add(
            Instance(
                instance_id="ari-stale",
                agent_id="ari",
                agent_dir="agents/ari",
                status="completed",
                last_activity_at=now - timedelta(seconds=10),
            )
        )
        session.add(
            Instance(
                instance_id="ari-live",
                agent_id="ari",
                agent_dir="agents/ari",
                status="running",
                last_activity_at=now - timedelta(seconds=5),
            )
        )
        session.add(
            Instance(
                instance_id="ari-never",
                agent_id="ari",
                agent_dir="agents/ari",
                status="running",
                last_activity_at=None,
            )
        )
        session.commit()

    assert resolve_live_ari(sweep_engine, now=now) == "ari-live"
