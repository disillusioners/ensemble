"""Unit tests for the Q&A question DETAIL schema (O4 — test-plan §2).

The schema lives in ``daemon/tools/live_view_qa.py``:
``_validate_questions`` is the TOOL-layer gate (what the publishing
agent may put in a question dict), and the SERVICE's
``define_questions`` is the persistence gate (what the sidecar row
stores).

This file covers the planned cases from ``test-plan.md`` §2 — the ones
that had no test file of their own:

* ``detail`` — optional string, ≤20000 chars, refused otherwise;
* ``detail_visibility`` — default ``collapsed``, ``expanded`` accepted,
  anything else refused with the EXACT message;
* ``allow_custom`` — the key is INSPECTED, not silently ignored:
  ``false`` is refused, ``true`` is accepted (and echoed), any other
  value (including an explicit ``None``) is refused;
* ``test_type_validation_unchanged`` — the pre-existing type-validation
  message is byte-identical (the detail work must not have moved it).

NOTE on the return slot: ``_validate_questions`` returns ``None`` for
"accepted", a REFUSAL string for "rejected", and the ECHO NOTE string
(``note: allow_custom ignored — custom answers are always available``)
for "accepted with a note". The assertions below read that slot
accordingly — the note is NOT a refusal.

The service-backed visibility cases use a file-backed SQLite engine
(``SQLModel.metadata.create_all``) — the same pattern as
``tests/unit/services/test_live_view_interactive_service.py``.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel, Session, select

from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveQuestionDetail,
)
from daemon.services.live_view_interactive_service import (
    LiveViewInteractiveError,
    LiveViewInteractiveService,
)
from daemon.tools.live_view_qa import _validate_questions


# ─────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────


def _q(**overrides) -> dict:
    """One minimal VALID question dict (text type, no options)."""
    base = {
        "text": "Which layout?",
        "type": "text",
        "required": False,
        "options": None,
        "recommended": None,
    }
    base.update(overrides)
    return base


def _make_engine(tmp_path):
    db = tmp_path / "schema.sqlite"
    eng = create_engine(
        f"sqlite:///{db}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )

    @sa_event.listens_for(eng, "connect")
    def _pragma(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture
def svc(tmp_path):
    eng = _make_engine(tmp_path)
    try:
        yield LiveViewInteractiveService(engine=eng)
    finally:
        eng.dispose()


def _stored_detail(engine, question_id):
    with Session(engine) as session:
        return session.exec(
            select(LiveViewInteractiveQuestionDetail).where(
                LiveViewInteractiveQuestionDetail.question_id == question_id
            )
        ).first()


def _new_view(svc):
    vid, _token = svc.create_view(
        root_name="r",
        rel_path="p",
        title="t",
        creator_agent_id="a",
        creator_instance_id="i",
    )
    return vid


# ─────────────────────────────────────────────────────────────────
# detail — optional string, bounded
# ─────────────────────────────────────────────────────────────────


def test_detail_optional_string_accepted():
    """A question MAY carry a ``detail`` markdown string."""
    assert _validate_questions([_q(detail="## hi")]) is None


def test_detail_absent_is_accepted():
    """``detail`` is OPTIONAL — its absence is not a refusal."""
    assert _validate_questions([_q()]) is None


def test_detail_max_length_refused():
    """20001 chars is over the bound; the message names the bound."""
    refusal = _validate_questions([_q(detail="a" * 20001)])
    assert refusal is not None
    assert "detail too long (max 20000)" in refusal


def test_detail_at_the_bound_is_accepted():
    """Exactly 20000 chars is IN."""
    assert _validate_questions([_q(detail="a" * 20000)]) is None


def test_detail_non_string_refused():
    """A non-string ``detail`` is refused with the type message."""
    refusal = _validate_questions([_q(detail=42)])
    assert refusal is not None
    assert "detail must be str" in refusal


# ─────────────────────────────────────────────────────────────────
# detail_visibility — default collapsed, expanded accepted
# ─────────────────────────────────────────────────────────────────


def test_detail_visibility_default_collapsed(svc):
    """No visibility key ⇒ the stored visibility is ``collapsed``."""
    vid = _new_view(svc)
    qid = svc.define_questions(vid, [_q(detail="## hi")])[0]
    row = _stored_detail(svc._engine, qid)
    assert row is not None
    assert row.detail_visibility == "collapsed"


def test_detail_visibility_expanded_accepted(svc):
    """``expanded`` is stored verbatim."""
    vid = _new_view(svc)
    qid = svc.define_questions(
        vid, [_q(detail="## hi", detail_visibility="expanded")]
    )[0]
    row = _stored_detail(svc._engine, qid)
    assert row is not None
    assert row.detail_visibility == "expanded"


def test_detail_visibility_invalid_refused():
    """Anything but collapsed/expanded is refused — with the EXACT
    message (tool layer)."""
    refusal = _validate_questions(
        [_q(detail="hi", detail_visibility="sideways")]
    )
    assert refusal is not None
    assert "detail_visibility must be 'collapsed' or 'expanded'" in refusal


def test_detail_visibility_invalid_refused_by_the_service(svc):
    """The SERVICE gate refuses the same value with the same reason."""
    vid = _new_view(svc)
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid, [_q(detail="hi", detail_visibility="sideways")]
        )
    assert ei.value.code == "invalid_question"
    assert (
        ei.value.details["reason"]
        == "detail_visibility must be 'collapsed' or 'expanded'"
    )


# ─────────────────────────────────────────────────────────────────
# allow_custom — the key is INSPECTED, not ignored
# ─────────────────────────────────────────────────────────────────


def test_allow_custom_false_refused():
    """``allow_custom=false`` is refused (custom answers are always on)."""
    refusal = _validate_questions([_q(allow_custom=False)])
    assert refusal is not None
    assert "allow_custom=false is not supported" in refusal


def test_allow_custom_true_accepted_echoed():
    """``allow_custom=true`` is accepted — the validator returns the
    ECHO NOTE (not a refusal), and the note carries the 'custom answers
    are always available' wording."""
    result = _validate_questions([_q(allow_custom=True)])
    assert result is not None
    assert "allow_custom=false is not supported" not in result
    assert "custom answers are always available" in result


def test_allow_custom_other_refused():
    """A non-boolean ``allow_custom`` is refused."""
    refusal = _validate_questions([_q(allow_custom="yes")])
    assert refusal is not None
    assert "allow_custom must be a boolean" in refusal


def test_allow_custom_none_is_non_boolean_refused():
    """An explicit ``None`` is a NON-boolean, not an absence."""
    refusal = _validate_questions([_q(allow_custom=None)])
    assert refusal is not None
    assert "allow_custom must be a boolean" in refusal


def test_allow_custom_key_is_inspected_not_ignored():
    """The key is INSPECTED: a question dict carrying ``allow_custom``
    never passes SILENTLY — the validator always says something about
    it (a refusal, or the explicit 'always available' note)."""
    for value in (None, "maybe", 42, [], {}, 0.0):
        result = _validate_questions([_q(allow_custom=value)])
        assert result is not None, value
        assert "allow_custom" in result, result


# ─────────────────────────────────────────────────────────────────
# The pre-existing type validation is byte-identical
# ─────────────────────────────────────────────────────────────────


def test_type_validation_unchanged():
    """The detail work did not move the type-validation message."""
    refusal = _validate_questions([_q(type="foo")])
    assert refusal == "question 0 has invalid type 'foo'"
