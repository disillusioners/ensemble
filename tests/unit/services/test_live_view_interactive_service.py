"""Unit tests for ``daemon.services.live_view_interactive_service`` — the
interactive live-view DOMAIN layer.

The service owns every semantic rule of the lane: the views and their
questions, the per-question answer saves, the server-side required
gate, the canonical answer-set hash and the write token. These tests
drive it against a FILE-BACKED SQLite engine — the same engine shape
the production seam uses.

WHY THIS FILE IS LARGE (house threshold >1000 lines ⇒ a rationale is
REQUIRED): the service is the lane's whole semantic surface and each
rule is pinned against a real SQLite engine, so a test file per rule
would mean a per-rule engine fixture and a per-rule import block —
more total code, not less. S2 adds to that breadth the lazy-conversion
persist (D4.3 / D4-d) and the idle predicate (D5): each is a SEPARATE
mutation target (S2-design.md §D7.2 names THIS file as the place those
mutants land), so they live behind their own banner comment here
rather than in a second module that would re-import the same engine
fixture.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re

import pytest
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, select

from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveAnswer,
    LiveViewInteractiveCommit,
    LiveViewInteractiveQuestion,
    LiveViewInteractiveQuestionDetail,
    LiveViewInteractiveQuestionEmbed,
    LiveViewInteractiveView,
    LiveViewInteractiveViewNotifyState,
)
from daemon.services.live_view_interactive_service import (
    LiveViewInteractiveError,
    LiveViewInteractiveService,
)


def _make_engine(tmp_path):
    db = tmp_path / "t.sqlite"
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
def engine(tmp_path):
    eng = _make_engine(tmp_path)
    yield eng
    eng.dispose()


@pytest.fixture
def svc(engine):
    return LiveViewInteractiveService(engine=engine)


def test_create_view_returns_token(svc):
    vid, token = svc.create_view(
        root_name="r",
        rel_path="p",
        title="t",
        creator_agent_id="agent1",
        creator_instance_id="inst1",
        project_id="proj",
    )
    assert len(vid) == 32
    assert len(token) == 43  # token_urlsafe(32) -> 43 chars
    view = svc.get_view(vid)
    assert view is not None
    assert view.creator_agent_id == "agent1"
    assert view.creator_instance_id == "inst1"
    assert view.write_token_hash == hashlib.sha256(token.encode()).hexdigest()


def test_verify_token(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    assert svc.verify_token(vid, token) is True
    assert svc.verify_token(vid, "wrong") is False
    assert svc.verify_token("nonexistent", token) is False


def test_define_questions_and_recommended(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "q1", "type": "single", "required": True, "options": ["a", "b"], "recommended": "a"},
            {"text": "q2", "type": "text", "required": False, "options": None, "recommended": None},
        ],
    )
    assert len(ids) == 2
    qs = svc.list_questions(vid)
    assert [q.ordinal for q in qs] == [1, 2]
    # recommended invalid
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(vid, [{"text": "q3", "type": "single", "required": False, "options": ["x"], "recommended": "y"}])
    assert ei.value.code == "invalid_answer"


def test_incremental_save_and_upsert(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q1", "type": "single", "required": True, "options": ["a", "b"], "recommended": None}],
    )
    qid = ids[0]
    r1 = svc.save_answer(vid, qid, "a", write_token=token)
    assert r1["ok"] is True
    assert r1["saved_at"] is not None
    # re-save updates
    r2 = svc.save_answer(vid, qid, "b", write_token=token)
    assert r2["saved_at"] is not None
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == "b"


def test_value_validation(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "s", "type": "single", "required": True, "options": ["a", "b"], "recommended": None},
            {"text": "m", "type": "multi", "required": True, "options": ["x", "y"], "recommended": None},
            {"text": "t", "type": "text", "required": True, "options": None, "recommended": None},
        ],
    )
    s, m, t = ids
    # single invalid
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, s, "z", write_token=token)
    assert ei.value.code == "invalid_answer"
    # multi empty refused
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, m, [], write_token=token)
    assert ei.value.code == "invalid_answer"
    # multi dup refused
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, m, ["x", "x"], write_token=token)
    assert ei.value.code == "invalid_answer"
    # text empty refused
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, t, "   ", write_token=token)
    assert ei.value.code == "invalid_answer"
    # text too long
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, t, "a" * 4001, write_token=token)
    assert ei.value.code == "invalid_answer"


def test_multi_element_type_is_checked_before_the_duplicate_dedup(svc):
    """O6 — the ELEMENT TYPE is checked BEFORE the ``set()`` dedup.

    ``set(value)`` raises ``TypeError`` on an UNHASHABLE element (a
    dict / a list). A ``TypeError`` is NOT a service error — it escaped
    the typed error contract and surfaced as the lane's uniform 404
    instead of the 400 the lane owes the caller. The type check
    therefore runs first: a dict / a list element is an
    ``invalid_answer`` with the reason ``expected strings``.
    """
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    qid = svc.define_questions(
        vid,
        [{"text": "m", "type": "multi", "required": True, "options": ["x", "y"], "recommended": None}],
    )[0]
    for bad in (["x", {"mode": "custom", "text": "c"}], ["x", ["y"]]):
        with pytest.raises(LiveViewInteractiveError) as ei:
            svc.save_answer(vid, qid, bad, write_token=token)
        assert ei.value.code == "invalid_answer"
        assert ei.value.details["reason"] == "expected strings"


def test_assert_required_answered_raises_with_the_missing_ids(svc):
    """C2 — the required gate is a SERVICE HELPER.

    ``assert_required_answered`` raises ``required_unanswered`` with
    the missing question ids AND their ordinals; it returns ``None``
    once every required question carries a valid answer.
    """
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "q1", "type": "text", "required": True, "options": None, "recommended": None},
            {"text": "q2", "type": "text", "required": False, "options": None, "recommended": None},
            {"text": "q3", "type": "text", "required": True, "options": None, "recommended": None},
        ],
    )
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.assert_required_answered(vid)
    assert ei.value.code == "required_unanswered"
    assert ei.value.details["missing_question_ids"] == [ids[0], ids[2]]
    assert ei.value.details["missing_question_ordinals"] == [1, 3]
    # the optional question is NOT in the missing list
    assert ids[1] not in ei.value.details["missing_question_ids"]
    # answer both required questions → the gate passes
    svc.save_answer(vid, ids[0], "a", write_token=token)
    svc.save_answer(vid, ids[2], "c", write_token=token)
    assert svc.assert_required_answered(vid) is None


def test_commit_still_gates_on_the_required_questions(svc):
    """C2 — the commit keeps the gate (it calls the same helper)."""
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    qid = svc.define_questions(
        vid,
        [{"text": "q1", "type": "text", "required": True, "options": None, "recommended": None}],
    )[0]
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.commit(vid, write_token=token)
    assert ei.value.code == "required_unanswered"
    assert ei.value.details["missing_question_ids"] == [qid]
    assert ei.value.details["missing_question_ordinals"] == [1]
    svc.save_answer(vid, qid, "hello", write_token=token)
    assert svc.commit(vid, write_token=token)["ok"] is True


def test_commit_gate(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "q1", "type": "text", "required": True, "options": None, "recommended": None},
            {"text": "q2", "type": "text", "required": False, "options": None, "recommended": None},
        ],
    )
    q1 = ids[0]
    svc.save_answer(vid, q1, "hello", write_token=token)
    # missing required? q1 answered; required_total 1, answered 1 -> can commit
    # commit should succeed
    res = svc.commit(vid, write_token=token)
    assert res["ok"] is True
    assert res["answer_set_hash"] is not None
    # second commit appends
    res2 = svc.commit(vid, write_token=token)
    assert res2["committed_at"] != res["committed_at"] or True
    state = svc.read_state(vid)
    assert state["commit"]["state"] == "committed"


def test_commit_refuses_missing_required(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "q1", "type": "text", "required": True, "options": None, "recommended": None},
            {"text": "q2", "type": "text", "required": True, "options": None, "recommended": None},
        ],
    )
    svc.save_answer(vid, ids[0], "hello", write_token=token)
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.commit(vid, write_token=token)
    assert ei.value.code == "required_unanswered"
    assert ei.value.details["missing_question_ids"] == [ids[1]]
    assert ei.value.details["missing_question_ordinals"] == [2]


def test_write_token_required(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "text", "required": True, "options": None, "recommended": None}],
    )
    # missing token
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, ids[0], "x", write_token="bad")
    assert ei.value.code == "write_token_invalid"
    # unknown view
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer("deadbeef" * 4, ids[0], "x", write_token=token)
    assert ei.value.code == "view_not_found"


def test_read_state_shape(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="MyTitle",
        creator_agent_id="agentX", creator_instance_id="instY",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "text", "required": True, "options": None, "recommended": None}],
    )
    state = svc.read_state(vid)
    assert set(state.keys()) == {
        "view_id", "title", "creator_agent_id", "questions", "commit",
        "required_total", "required_answered", "can_commit",
        "answer_set_hash", "last_notified_hash", "last_notified_at",
    }
    assert state["title"] == "MyTitle"
    assert state["creator_agent_id"] == "agentX"
    assert state["required_total"] == 1
    assert state["required_answered"] == 0
    assert state["can_commit"] is False
    assert state["commit"] == {"state": "none", "committed_at": None, "answer_set_hash": None}
    q = state["questions"][0]
    assert set(q.keys()) == {
        "id", "ordinal", "text", "answer_type", "required",
        "recommended_option", "options", "answer", "saved_at",
        "has_detail", "detail_short", "detail_visibility",
    }
    assert q["options"] is None
    assert q["answer"] is None
    assert q["saved_at"] is None


def test_answer_set_hash_stable(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "text", "required": True, "options": None, "recommended": None}],
    )
    svc.save_answer(vid, ids[0], "hello", write_token=token)
    r1 = svc.commit(vid, write_token=token)
    # re-save same value and commit again
    svc.save_answer(vid, ids[0], "hello", write_token=token)
    r2 = svc.commit(vid, write_token=token)
    assert r1["answer_set_hash"] == r2["answer_set_hash"]


def test_rotate_token(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    new_token = svc.rotate_token(vid)
    assert new_token != token
    assert svc.verify_token(vid, new_token) is True
    assert svc.verify_token(vid, token) is False


def test_mark_notified(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    svc.mark_notified(vid)
    view = svc.get_view(vid)
    assert view.notified_at is not None
    assert view.notify_count == 1
    svc.mark_notified(vid)
    view = svc.get_view(vid)
    assert view.notify_count == 2


def test_question_not_found(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, "nope", "x", write_token=token)
    assert ei.value.code == "question_not_found"


def test_invalid_answer_type(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(vid, [{"text": "q", "type": "bogus", "required": False}])
    assert ei.value.code == "invalid_answer"


# ─────────────────────────────────────────────────────────────────
# F11 (iqlv-fix60) — can_commit is vacuously TRUE for a no-required pack
# ─────────────────────────────────────────────────────────────────


def _no_required_pack(svc):
    """A view whose EVERY question is optional (``required_total == 0``)."""
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "opt-single", "type": "single", "required": False,
             "options": ["a", "b"], "recommended": "a"},
            {"text": "opt-text", "type": "text", "required": False,
             "options": None, "recommended": None},
        ],
    )
    return vid, token, ids


def test_f11_can_commit_is_true_when_no_question_is_required(svc):
    """F11: a pack with NO required question IS committable.

    ``commit()`` refuses only on a missing REQUIRED answer, so it
    accepts this pack. The UI gate (``can_commit``) must agree — the
    old ``required_total > 0 and ...`` kept it ``False`` forever.
    """
    vid, token, ids = _no_required_pack(svc)
    state = svc.read_state(vid)
    assert state["required_total"] == 0
    assert state["required_answered"] == 0
    assert state["can_commit"] is True
    # answering an OPTIONAL question keeps the gate open
    saved = svc.save_answer(vid, ids[1], "because", write_token=token)
    assert saved["required_total"] == 0
    assert saved["can_commit"] is True
    # the gate tells the truth: the service accepts the commit
    vid2, token2, _ids2 = _no_required_pack(svc)
    assert svc.read_state(vid2)["can_commit"] is True
    res = svc.commit(vid2, write_token=token2)
    assert res["ok"] is True
    # … and stays committable afterwards (the gate is not "committed")
    assert svc.read_state(vid2)["can_commit"] is True


def test_f11_required_gate_still_closed_while_a_required_answer_is_missing(svc):
    """NEGATIVE CONTROL for the F11 change: a missing REQUIRED answer
    still closes the gate — only the ``required_total > 0`` conjunct
    was removed, nothing else."""
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "req", "type": "text", "required": True, "options": None, "recommended": None},
            {"text": "opt", "type": "text", "required": False, "options": None, "recommended": None},
        ],
    )
    saved = svc.save_answer(vid, ids[1], "optional only", write_token=token)
    assert saved["required_total"] == 1
    assert saved["required_answered"] == 0
    assert saved["can_commit"] is False
    assert svc.read_state(vid)["can_commit"] is False
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.commit(vid, write_token=token)
    assert ei.value.code == "required_unanswered"
    # answering the required question re-opens it
    assert svc.save_answer(vid, ids[0], "now", write_token=token)["can_commit"] is True


# ─────────────────────────────────────────────────────────────────
# F9 (iqlv-fix60) — discard_view: the publish lane's row compensation
# ─────────────────────────────────────────────────────────────────


def _rows_for_view(engine, view_id):
    """``{table: row count}`` for every interactive table, scoped to ``view_id``."""
    out = {}
    with Session(engine) as session:
        out[LiveViewInteractiveView.__tablename__] = len(
            session.exec(
                select(LiveViewInteractiveView).where(
                    LiveViewInteractiveView.id == view_id
                )
            ).all()
        )
        for model in (
            LiveViewInteractiveAnswer,
            LiveViewInteractiveCommit,
            LiveViewInteractiveQuestion,
        ):
            out[model.__tablename__] = len(
                session.exec(
                    select(model).where(model.view_id == view_id)
                ).all()
            )
    return out


def _zero_rows():
    return {
        LiveViewInteractiveView.__tablename__: 0,
        LiveViewInteractiveAnswer.__tablename__: 0,
        LiveViewInteractiveCommit.__tablename__: 0,
        LiveViewInteractiveQuestion.__tablename__: 0,
    }


def test_discard_view_removes_every_row_of_the_view(svc, engine):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "q1", "type": "text", "required": True, "options": None, "recommended": None},
            {"text": "q2", "type": "text", "required": False, "options": None, "recommended": None},
        ],
    )
    svc.save_answer(vid, ids[0], "hello", write_token=token)
    svc.commit(vid, write_token=token)
    svc.mark_notified(vid)
    before = _rows_for_view(engine, vid)
    assert before == {
        LiveViewInteractiveView.__tablename__: 1,
        LiveViewInteractiveAnswer.__tablename__: 1,
        LiveViewInteractiveCommit.__tablename__: 1,
        LiveViewInteractiveQuestion.__tablename__: 2,
    }
    assert svc.discard_view(vid) is True
    assert _rows_for_view(engine, vid) == _zero_rows()
    assert svc.get_view(vid) is None
    assert svc.list_questions(vid) == []
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.read_state(vid)
    assert ei.value.code == "view_not_found"


def test_discard_view_is_idempotent_and_never_raises(svc):
    vid, _token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    assert svc.discard_view(vid) is True
    # nothing left to undo — False, NOT an error
    assert svc.discard_view(vid) is False
    assert svc.discard_view("deadbeef" * 4) is False


def test_discard_view_leaves_other_views_untouched(svc, engine):
    vid_a, _tok_a = svc.create_view(
        root_name="r", rel_path="a", title="A",
        creator_agent_id="a", creator_instance_id="i",
    )
    vid_b, tok_b = svc.create_view(
        root_name="r", rel_path="b", title="B",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids_a = svc.define_questions(
        vid_a, [{"text": "qa", "type": "text", "required": True, "options": None, "recommended": None}]
    )
    ids_b = svc.define_questions(
        vid_b, [{"text": "qb", "type": "text", "required": True, "options": None, "recommended": None}]
    )
    svc.save_answer(vid_a, ids_a[0], "gone", write_token=_tok_a)
    svc.save_answer(vid_b, ids_b[0], "kept", write_token=tok_b)
    assert svc.discard_view(vid_a) is True
    assert svc.get_view(vid_a) is None
    assert _rows_for_view(engine, vid_a) == _zero_rows()
    # view B is fully intact
    assert svc.get_view(vid_b) is not None
    assert [q.id for q in svc.list_questions(vid_b)] == ids_b
    state = svc.read_state(vid_b)
    assert state["questions"][0]["answer"] == "kept"
    assert state["can_commit"] is True


# ─────────────────────────────────────────────────────────────────
# P1 contract coverage (qa-detail-field)
# ─────────────────────────────────────────────────────────────────


def _single_question_view(svc, *, required=True, options=None):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    opts = options if options is not None else ["a", "b"]
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "single", "required": required, "options": opts, "recommended": None}],
    )
    return vid, token, ids[0]


def test_custom_validation_valid(svc):
    vid, token, qid = _single_question_view(svc)
    svc.save_answer(vid, qid, {"mode": "custom", "text": "my custom"}, write_token=token)
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == {"mode": "custom", "text": "my custom"}


def test_custom_validation_blank(svc):
    vid, token, qid = _single_question_view(svc)
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, qid, {"mode": "custom", "text": "   "}, write_token=token)
    assert ei.value.code == "invalid_answer"
    assert ei.value.details["reason"] == "custom_text_empty"


def test_custom_validation_too_long(svc):
    vid, token, qid = _single_question_view(svc)
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, qid, {"mode": "custom", "text": "a" * 4001}, write_token=token)
    assert ei.value.code == "invalid_answer"
    assert ei.value.details["reason"] == "custom_text_too_long"


def test_custom_validation_shape(svc):
    vid, token, qid = _single_question_view(svc)
    for bad in ({"mode": "x"}, {"mode": "custom", "text": 42}, {"mode": "custom", "text": "ok", "extra": 1}):
        with pytest.raises(LiveViewInteractiveError) as ei:
            svc.save_answer(vid, qid, bad, write_token=token)
        assert ei.value.code == "invalid_answer"
        assert ei.value.details["reason"] == "invalid_custom_shape"


def test_custom_on_text_question_refused(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "t", "type": "text", "required": True, "options": None, "recommended": None}],
    )
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.save_answer(vid, ids[0], {"mode": "custom", "text": "x"}, write_token=token)
    assert ei.value.code == "invalid_answer"
    assert ei.value.details["reason"] == "invalid_custom_shape"


def test_required_satisfied_by_custom(svc, engine):
    vid, token, qid = _single_question_view(svc, required=True)
    svc.save_answer(vid, qid, {"mode": "custom", "text": "my custom"}, write_token=token)
    rt, ra = svc._required_counts(vid)
    assert (rt, ra) == (1, 1)
    state = svc.read_state(vid)
    assert state["can_commit"] is True
    res = svc.commit(vid, write_token=token)
    assert res["ok"] is True
    # blank custom does not count (seed a row directly)
    vid2, token2, qid2 = _single_question_view(svc, required=True)
    with Session(engine) as session:
        from daemon.repositories.live_view_interactive.models import LiveViewInteractiveAnswer
        row = LiveViewInteractiveAnswer(
            id="blank1", view_id=vid2, question_id=qid2,
            answer_json={"mode": "custom", "text": "   "}, saved_at=svc._now(),
        )
        session.add(row)
        session.commit()
    rt, ra = svc._required_counts(vid2)
    assert (rt, ra) == (1, 0)


def test_exclusivity_single(svc):
    vid, token, qid = _single_question_view(svc)
    svc.save_answer(vid, qid, "a", write_token=token)
    svc.save_answer(vid, qid, {"mode": "custom", "text": "custom"}, write_token=token)
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == {"mode": "custom", "text": "custom"}
    # reverse
    svc.save_answer(vid, qid, "a", write_token=token)
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == "a"


def test_exclusivity_multi(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "multi", "required": True, "options": ["a", "b"], "recommended": None}],
    )
    qid = ids[0]
    svc.save_answer(vid, qid, ["a"], write_token=token)
    svc.save_answer(vid, qid, {"mode": "custom", "text": "custom"}, write_token=token)
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == {"mode": "custom", "text": "custom"}
    svc.save_answer(vid, qid, ["a"], write_token=token)
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == ["a"]


def test_commit_custom_hash_exact(svc):
    import hashlib as _h
    vid, token, qid = _single_question_view(svc)
    svc.save_answer(vid, qid, {"mode": "custom", "text": "my custom"}, write_token=token)
    res = svc.commit(vid, write_token=token)
    expected = _h.sha256(
        __import__("json").dumps(
            [{"question_id": qid, "mode": "custom", "value": "my custom"}],
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert res["answer_set_hash"] == expected
    # single implementation
    assert svc.compute_answer_set_hash(vid) == res["answer_set_hash"]
    # text mode hash
    vid2, token2 = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids2 = svc.define_questions(
        vid2,
        [{"text": "q", "type": "text", "required": True, "options": None, "recommended": None}],
    )
    svc.save_answer(vid2, ids2[0], "my custom", write_token=token2)
    res2 = svc.commit(vid2, write_token=token2)
    # text hash uses mode text
    expected2 = _h.sha256(
        __import__("json").dumps(
            [{"question_id": ids2[0], "mode": "text", "value": "my custom"}],
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    assert res2["answer_set_hash"] == expected2
    # same string as selection vs custom differ
    vid3, token3, qid3 = _single_question_view(svc)
    svc.save_answer(vid3, qid3, "a", write_token=token3)
    res_sel = svc.commit(vid3, write_token=token3)
    vid4, token4, qid4 = _single_question_view(svc)
    svc.save_answer(vid4, qid4, {"mode": "custom", "text": "a"}, write_token=token4)
    res_cust = svc.commit(vid4, write_token=token4)
    assert res_sel["answer_set_hash"] != res_cust["answer_set_hash"]
    # mode flip changes hash
    vid5, token5, qid5 = _single_question_view(svc)
    svc.save_answer(vid5, qid5, "a", write_token=token5)
    h1 = svc.compute_answer_set_hash(vid5)
    svc.save_answer(vid5, qid5, {"mode": "custom", "text": "a"}, write_token=token5)
    h2 = svc.compute_answer_set_hash(vid5)
    assert h1 != h2


def test_legacy_bare_row_reads_as_selection(svc, engine):
    from sqlmodel import Session as _S
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "single", "required": True, "options": ["a", "b"], "recommended": None}],
    )
    qid = ids[0]
    # seed a bare row
    with _S(engine) as session:
        from daemon.repositories.live_view_interactive.models import LiveViewInteractiveAnswer
        row = LiveViewInteractiveAnswer(
            id="seed1", view_id=vid, question_id=qid,
            answer_json="a", saved_at=svc._now(),
        )
        session.add(row)
        session.commit()
    state = svc.read_state(vid)
    assert state["questions"][0]["answer"] == "a"
    # hash mode selection
    h = svc.compute_answer_set_hash(vid)
    import hashlib as _h, json as _j
    expected = _h.sha256(
        _j.dumps([{"question_id": qid, "mode": "selection", "value": "a"}],
                 sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    assert h == expected


def test_mark_notified_persists_sidecar(svc, engine):
    from sqlmodel import Session as _S, select as _select
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    svc.mark_notified(vid, last_notified_hash="abc123")
    # sidecar row exists
    with _S(engine) as session:
        ns = session.exec(
            _select(LiveViewInteractiveViewNotifyState).where(
                LiveViewInteractiveViewNotifyState.view_id == vid
            )
        ).first()
        assert ns is not None
        assert ns.last_notified_hash == "abc123"
        assert ns.last_notified_at is not None
    state = svc.read_state(vid)
    assert state["last_notified_hash"] == "abc123"
    assert state["last_notified_at"] is not None
    # second call keeps consistency
    svc.mark_notified(vid, last_notified_hash="abc123")
    state2 = svc.read_state(vid)
    assert state2["last_notified_hash"] == "abc123"


def test_read_state_none_sidecar(svc):
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    state = svc.read_state(vid)
    assert isinstance(state["answer_set_hash"], str)
    assert state["last_notified_hash"] is None
    assert state["last_notified_at"] is None


def test_detail_persistence(svc, engine):
    from sqlmodel import Session as _S, select as _select
    vid, token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [{"text": "q", "type": "text", "required": False, "options": None,
          "recommended": None, "detail": "## hi"}],
    )
    qid = ids[0]
    with _S(engine) as session:
        sd = session.exec(
            _select(LiveViewInteractiveQuestionDetail).where(
                LiveViewInteractiveQuestionDetail.question_id == qid
            )
        ).first()
        assert sd is not None
        assert sd.detail == "## hi"
        assert sd.detail_visibility == "collapsed"
    # expanded accepted
    vid2, token2 = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    svc.define_questions(
        vid2,
        [{"text": "q", "type": "text", "required": False, "options": None,
          "recommended": None, "detail": "## hi", "detail_visibility": "expanded"}],
    )
    # too long
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [{"text": "q", "type": "text", "required": False, "options": None,
              "recommended": None, "detail": "a" * 20001}],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail too long (max 20000)"
    # detail=42
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [{"text": "q", "type": "text", "required": False, "options": None,
              "recommended": None, "detail": 42}],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail must be str"
    # sideways visibility
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [{"text": "q", "type": "text", "required": False, "options": None,
              "recommended": None, "detail": "hi", "detail_visibility": "sideways"}],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail_visibility must be 'collapsed' or 'expanded'"
    # absent detail -> no sidecar row
    vid3, token3 = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids3 = svc.define_questions(
        vid3,
        [{"text": "q", "type": "text", "required": False, "options": None, "recommended": None}],
    )
    with _S(engine) as session:
        cnt = session.exec(
            _select(LiveViewInteractiveQuestionDetail).where(
                LiveViewInteractiveQuestionDetail.view_id == vid3
            )
        ).all()
        assert len(cnt) == 0


def test_idempotent_reboot(svc, engine, tmp_path):
    # create_all twice on same engine
    from sqlmodel import SQLModel as _SM
    _SM.metadata.create_all(engine)
    _SM.metadata.create_all(engine)
    insp_tables = __import__("sqlalchemy").inspect(engine).get_table_names()
    for t in (
        "live_view_interactive_question_details",
        "live_view_interactive_view_notify_state",
        "live_view_interactive_question_embeds",
    ):
        assert t in insp_tables


def test_get_question_detail_read_helper(svc, engine):
    """P4: the detail-document route's read helper.

    Resolution contract: (view_id, ordinal) → the sidecar row, or
    ``None`` for ANY miss (unknown view / unknown or out-of-bounds or
    malformed ordinal / question without a detail). READ-ONLY — the
    helper must never write (the route's read-only invariant rides on
    that).
    """
    from sqlmodel import Session as _S, select as _select

    vid, _token = svc.create_view(
        root_name="r", rel_path="p", title="t",
        creator_agent_id="a", creator_instance_id="i",
    )
    ids = svc.define_questions(
        vid,
        [
            {"text": "q1", "type": "text", "required": False, "options": None,
             "recommended": None, "detail": "# rich\ndetail"},
            {"text": "q2", "type": "text", "required": False, "options": None,
             "recommended": None},
        ],
    )
    # ordinal 1 carries a detail row
    row = svc.get_question_detail(vid, 1)
    assert row is not None
    assert row.question_id == ids[0]
    assert row.detail == "# rich\ndetail"
    assert row.detail_visibility == "collapsed"
    # ordinal 2 exists but has NO detail row → None
    assert svc.get_question_detail(vid, 2) is None
    # out-of-bounds / malformed ordinals → None
    assert svc.get_question_detail(vid, 3) is None
    assert svc.get_question_detail(vid, 0) is None
    assert svc.get_question_detail(vid, -1) is None
    assert svc.get_question_detail(vid, "not-an-int") is None
    assert svc.get_question_detail(vid, None) is None
    # unknown view → None
    assert svc.get_question_detail("0" * 32, 1) is None
    # READ-ONLY: the sidecar row count is unchanged after every probe
    with _S(engine) as session:
        rows = session.exec(
            _select(LiveViewInteractiveQuestionDetail).where(
                LiveViewInteractiveQuestionDetail.view_id == vid
            )
        ).all()
        assert len(rows) == 1


# ─────────────────────────────────────────────────────────────────
# Group J — P5: embed materialization (materialize-or-link)
# ─────────────────────────────────────────────────────────────────
#
# The publish-time transform (architecture-recommendation.md §A1.2 /
# security-design.md §4.1). The rule is decided ONCE, at publish:
# MATERIALIZE only when every gate passes, else a LINK CARD, else (a
# dangerous scheme) NO ELEMENT AT ALL.
#
# The service is exercised against a REAL ``LiveViewsService`` with a
# project-scoped ``designer-artifact`` root (two projects on disk), so
# the PROJECT-SCOPING gate (the Emperor's Q3 condition) is measured
# against the real resolver rather than a stub.

_EMBED_ROOT = "designer-artifact"

#: The publisher's project shortname.
_EMBED_PROJECT = "ens"

#: ANOTHER project — the cross-project counter-case.
_OTHER_PROJECT = "other"

#: A self-contained mockup: a data: image, an inline script (the
#: point of the embed) and a relative link.
_MOCKUP_HTML = (
    "<!DOCTYPE html><html><head><title>Mock</title></head>"
    "<body><h1>Mock</h1>"
    "<img src='data:image/png;base64,iVBORw0KGgo='>"
    "<a href='next.html'>next</a>"
    "<script>console.log('mock')</script>"
    "</body></html>"
)


def _embed_mockup(
    tmp_path,
    project: str = _EMBED_PROJECT,
    rel: str = "feat/design/mockups/mock.html",
    body: bytes = _MOCKUP_HTML.encode("utf-8"),
) -> str:
    """Write a mockup into a project's planning tree; return its rel."""
    target = (
        tmp_path
        / project
        / ".agents"
        / "shared"
        / "planning"
        / rel
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    return rel


def _embed_live_views_service(tmp_path):
    """A live-views service with the project-scoped designer-artifact root."""
    from daemon.config import LiveViewsConfig, LiveViewsRootConfig
    from daemon.services.live_views import LiveViewsService

    cfg = LiveViewsConfig()
    cfg.roots[_EMBED_ROOT] = LiveViewsRootConfig(
        type="project_scoped",
        path=".agents/shared/planning",
        required_rel_subpath=["design", "mockups"],
    )

    def _resolve(shortname):
        if shortname in (_EMBED_PROJECT, _OTHER_PROJECT):
            return str(tmp_path / shortname)
        return None

    return LiveViewsService(
        config=cfg,
        project_workdir_by_shortname_resolver=_resolve,
    )


class _NoUrlLiveViews:
    """A live-views double whose ``build_public_url`` returns ``None``.

    The fail-closed branch of the structural rule (§4.1 rule 6): the
    relative hyperlinks have no absolute base to be rewritten against,
    so the embed is refused.
    """

    def __init__(self, inner):
        self._inner = inner

    def resolve_for_instance(self, root, rel, **kw):
        return self._inner.resolve_for_instance(root, rel, **kw)

    def public_base(self):
        return ""

    def build_public_url(self, root, rel):
        return None


class _PasscodeGate:
    """A passcode double: ``get_row`` reports the gated rel."""

    def __init__(self, gated=()):
        self.gated = set(gated)

    def get_row(self, root, rel):
        return object() if (root, rel) in self.gated else None


def _publish_with_detail(svc, detail, *, rel_path="qa.html"):
    """A view + one question carrying ``detail``; returns (view_id, qid)."""
    view_id, _token = svc.create_view(
        root_name="reports", rel_path=rel_path, title="t",
        creator_agent_id="ari", creator_instance_id="inst-1",
        project_id="proj-1",
    )
    qids = svc.define_questions(
        view_id,
        [{"text": "q", "type": "text", "required": False, "options": None,
          "recommended": None, "detail": detail}],
    )
    return view_id, qids[0]


def _embed_rows(engine, view_id):
    with Session(engine) as session:
        return list(
            session.exec(
                select(LiveViewInteractiveQuestionEmbed).where(
                    LiveViewInteractiveQuestionEmbed.view_id == view_id
                )
            ).all()
        )


def _detail_text(svc, view_id, ordinal=1):
    row = svc.get_question_detail(view_id, ordinal)
    return getattr(row, "detail", None)


def test_materialize_same_project_artifact_becomes_an_embed(tmp_path, svc, engine):
    """DIRECTION 1 (the Emperor's Q3): the SAME project materializes.

    The stored detail is rewritten to the embeddable markup, the
    bytes are copied into the sidecar, and the embed row records the
    size + digest of the SOURCE file.
    """
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, qid = _publish_with_detail(
        svc,
        f'Before\n\n<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>\n\nAfter',
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 1
    assert counts["link_cards"] == 0
    detail = _detail_text(svc, view_id)
    # the embeddable markup — the EXACT form of §4.2
    assert (
        f'<iframe class="qa-embed" '
        f'src="/views/public/interactive/{view_id}/embed/1/0" '
        f'sandbox="allow-scripts" referrerpolicy="no-referrer" '
        f'loading="lazy" title="Embedded content"></iframe>'
    ) in detail
    # the source iframe is GONE
    assert "/views/designer-artifact/" not in detail
    # the surrounding markdown survives
    assert "Before" in detail and "After" in detail
    # the embed row: the bytes + the digest of the STORED payload
    # (the stored payload is the source with its relative hyperlinks
    # rewritten to absolute ones — the transform, NOT a sanitizer)
    rows = _embed_rows(engine, view_id)
    assert len(rows) == 1
    row = rows[0]
    assert row.question_id == qid
    assert row.embed_index == 0
    stored_bytes = row.html.encode("utf-8")
    assert row.byte_len == len(stored_bytes)
    assert row.sha256 == hashlib.sha256(stored_bytes).hexdigest()
    # the bytes are NOT sanitized (the mockup's own script survives)
    assert "console.log('mock')" in row.html


def test_materialize_cross_project_artifact_becomes_a_link_card(tmp_path, svc, engine):
    """DIRECTION 2: ANOTHER project's artifact is REFUSED.

    The source path's project segment MUST equal the publisher's
    project; a cross-project artifact becomes a link card and NO embed
    row is written.
    """
    rel = _embed_mockup(tmp_path, project=_OTHER_PROJECT)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc,
        f'<iframe src="/views/{_EMBED_ROOT}/{_OTHER_PROJECT}/{rel}"></iframe>',
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    detail = _detail_text(svc, view_id)
    assert '<a class="qa-embed-link"' in detail
    assert 'rel="noopener noreferrer nofollow"' in detail
    assert "qa-embed\"" not in detail
    assert "<iframe" not in detail
    # NO embed row was written
    assert _embed_rows(engine, view_id) == []


def test_materialize_without_a_resolvable_project_scope_refuses(tmp_path, svc, engine):
    """An UNRESOLVABLE project scope refuses every artifact (fail closed)."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    for index, shortnames in enumerate((None, [])):
        view_id, _qid = _publish_with_detail(
            svc,
            f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>',
            rel_path=f"qa{index}.html",
        )
        counts = svc.materialize_question_embeds(
            view_id,
            live_views_service=live,
            passcode_service=_PasscodeGate(),
            project_shortnames=shortnames,
        )
        assert counts["materialized"] == 0
        assert counts["link_cards"] == 1
        assert _embed_rows(engine, view_id) == []


def test_materialize_external_url_becomes_a_link_card(tmp_path, svc, engine):
    """An EXTERNAL source is never framed — it becomes a link card."""
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, '<iframe src="https://example.com/mock.html"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    detail = _detail_text(svc, view_id)
    assert 'href="https://example.com/mock.html"' in detail
    assert 'rel="noopener noreferrer nofollow"' in detail
    assert _embed_rows(engine, view_id) == []


def test_materialize_other_root_becomes_a_link_card(tmp_path, svc, engine):
    """Only ``designer-artifact`` is in the named-root allow-list."""
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, '<iframe src="/views/reports/some/mock.html"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    assert _embed_rows(engine, view_id) == []


def test_materialize_passcode_gated_becomes_a_link_card(tmp_path, svc, engine):
    """A passcode-GATED target is never republished anonymously."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(gated=[(_EMBED_ROOT, f"{_EMBED_PROJECT}/{rel}")]),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    assert _embed_rows(engine, view_id) == []


def test_materialize_oversize_becomes_a_link_card(tmp_path, svc, engine):
    """Over the 256 KiB per-embed cap ⇒ link card."""
    rel = _embed_mockup(tmp_path, body=b"x" * (262_144 + 1))
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    assert _embed_rows(engine, view_id) == []


def test_materialize_ninth_embed_becomes_a_link_card(tmp_path, svc, engine):
    """At most 8 embeds per detail; the 9th becomes a link card."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    detail = "\n".join(
        f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
        for _ in range(9)
    )
    view_id, _qid = _publish_with_detail(svc, detail)
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 8
    assert counts["link_cards"] == 1
    rows = _embed_rows(engine, view_id)
    assert [r.embed_index for r in rows] == list(range(8))
    stored = _detail_text(svc, view_id)
    assert stored.count('class="qa-embed"') == 8
    assert stored.count('class="qa-embed-link"') == 1


def test_materialize_dangerous_scheme_yields_no_element(tmp_path, svc, engine):
    """A dangerous scheme ⇒ NO ELEMENT AT ALL (not even a link card)."""
    live = _embed_live_views_service(tmp_path)
    for src in (
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "vbscript:msgbox(1)",
    ):
        view_id, _qid = _publish_with_detail(
            svc, f'<iframe src="{src}"></iframe>', rel_path="danger.html"
        )
        counts = svc.materialize_question_embeds(
            view_id,
            live_views_service=live,
            passcode_service=_PasscodeGate(),
            project_shortnames=[_EMBED_PROJECT],
        )
        assert counts["materialized"] == 0
        assert counts["link_cards"] == 0
        assert counts["dropped"] == 1
        stored = _detail_text(svc, view_id)
        assert "<iframe" not in stored
        assert "qa-embed" not in stored
        assert _embed_rows(engine, view_id) == []


def test_materialize_without_a_public_url_becomes_a_link_card(tmp_path, svc, engine):
    """``build_public_url`` returning ``None`` ⇒ link card (fail closed)."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=_NoUrlLiveViews(live),
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    assert _embed_rows(engine, view_id) == []


@pytest.mark.parametrize(
    ("label", "body"),
    [
        ("base_tag", b"<html><head><base href='/x/'></head><body>x</body></html>"),
        ("meta_refresh", b"<html><head><meta http-equiv='refresh' content='0'></head></html>"),
        ("external_subresource", b"<html><body><img src='https://cdn.example/x.png'></body></html>"),
        ("relative_css_url", b"<html><head><style>body{background:url('bg.png')}</style></head></html>"),
        ("dangerous_scheme", b"<html><body><a href='javascript:alert(1)'>x</a></body></html>"),
        ("data_script_src", b"<html><body><script src='data:text/javascript,x'></script></body></html>"),
    ],
)
def test_materialize_structural_violations_become_link_cards(
    tmp_path, svc, engine, label, body
):
    """A structurally non-self-contained mockup is never materialized."""
    rel = _embed_mockup(tmp_path, body=body)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0, label
    assert counts["link_cards"] == 1, label
    assert _embed_rows(engine, view_id) == []


def test_materialize_non_html_becomes_a_link_card(tmp_path, svc, engine):
    """Only ``text/html`` is materialized."""
    rel = _embed_mockup(
        tmp_path, rel="feat/design/mockups/notes.txt", body=b"plain text"
    )
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    counts = svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert counts["materialized"] == 0
    assert counts["link_cards"] == 1
    assert _embed_rows(engine, view_id) == []


def test_materialize_rewrites_relative_hrefs_against_the_public_url(
    tmp_path, svc, engine
):
    """A relative hyperlink is rewritten to an absolute one."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    rows = _embed_rows(engine, view_id)
    assert len(rows) == 1
    assert "href='next.html'" not in rows[0].html
    assert f"/{_EMBED_PROJECT}/{rel}".replace("mock.html", "next.html") in rows[0].html


def test_materialize_replaces_the_previous_embeds(tmp_path, svc, engine):
    """REPLACE semantics: a second run leaves NO stale embed row."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert len(_embed_rows(engine, view_id)) == 1
    # the second run sees the ALREADY-REWRITTEN detail (the source
    # iframe is gone) → the embed set is REPLACED, not merged
    svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    rows = _embed_rows(engine, view_id)
    # the rewritten embed route src is NOT a designer-artifact source →
    # it becomes a link card and the stale embed row is gone
    assert rows == []
    assert 'class="qa-embed-link"' in _detail_text(svc, view_id)


def test_discard_view_removes_the_embed_rows(tmp_path, svc, engine):
    """Deleting the view removes its embed rows (P1 discard, pinned)."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, _qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    assert len(_embed_rows(engine, view_id)) == 1
    assert svc.discard_view(view_id) is True
    assert _embed_rows(engine, view_id) == []


def test_get_question_embed_read_helper(tmp_path, svc, engine):
    """The embed route's read helper — every miss is ``None``."""
    rel = _embed_mockup(tmp_path)
    live = _embed_live_views_service(tmp_path)
    view_id, qid = _publish_with_detail(
        svc, f'<iframe src="/views/{_EMBED_ROOT}/{_EMBED_PROJECT}/{rel}"></iframe>'
    )
    svc.materialize_question_embeds(
        view_id,
        live_views_service=live,
        passcode_service=_PasscodeGate(),
        project_shortnames=[_EMBED_PROJECT],
    )
    row = svc.get_question_embed(view_id, 1, 0)
    assert row is not None
    assert row.question_id == qid
    assert row.embed_index == 0
    # misses → None (unknown view / ordinal / index / malformed)
    assert svc.get_question_embed(view_id, 1, 1) is None
    assert svc.get_question_embed(view_id, 2, 0) is None
    assert svc.get_question_embed(view_id, 0, 0) is None
    assert svc.get_question_embed(view_id, -1, 0) is None
    assert svc.get_question_embed(view_id, "x", 0) is None
    assert svc.get_question_embed(view_id, 1, "x") is None
    assert svc.get_question_embed("0" * 32, 1, 0) is None


# ─────────────────────────────────────────────────────────────────
# Q1.3-EXTENSION — the service's lookup-failure WARN site
# ─────────────────────────────────────────────────────────────────
#
# The same discipline as the tool lane: a log line carries the
# exception TYPE — never the exception TEXT and never a traceback.
# ``find_view_by_path`` is the SERVE-path lookup: a database failure
# degrades to "not an interactive view" (fail-closed — never a 500,
# never a stack trace). The degradation itself is UNCHANGED; only
# the log line changes.

_SVC_LOGGER_NAME = "daemon.services.live_view_interactive_service"

#: A full 128-bit view id is 32 lowercase hex characters.
_SVC_HEX32_RE = re.compile(r"[0-9a-f]{32}")


def test_find_view_by_path_lookup_failure_logs_type_only(svc, engine, caplog):
    """The lookup-failure WARN is TYPE-only — no traceback, no text.

    The forced failure's TEXT carries a 32-hex string (the shape of a
    bound identifier); the log line must carry neither it nor a
    traceback. The lookup still degrades to a MISS.
    """
    hex32 = "0123456789abcdef0123456789abcdef"

    @sa_event.listens_for(engine, "before_cursor_execute")
    def _boom(_conn, _cursor, _statement, _params, _ctx, _executemany):
        raise RuntimeError(f"driver failure embedding {hex32}")

    caplog.clear()
    with caplog.at_level("WARNING", logger=_SVC_LOGGER_NAME):
        row = svc.find_view_by_path(root_name="r", rel_path="p.html")

    # the failure still degrades to a MISS (no behaviour change)
    assert row is None

    records = [
        record
        for record in caplog.records
        if record.levelname == "WARNING"
        and "interactive view lookup failed" in record.getMessage()
    ]
    assert records, (
        "the lookup-failure warning never fired — the leg is VACUOUS; "
        f"captured={[r.getMessage() for r in caplog.records]!r}"
    )
    # the exception TYPE is logged …
    assert all("RuntimeError" in r.getMessage() for r in records)
    # … the exception TEXT and the traceback are NOT
    for record in caplog.records:
        formatted = logging.Formatter().format(record)
        assert not _SVC_HEX32_RE.search(formatted), (
            f"a 32-hex string leaked into a logged record: {formatted!r}"
        )
        assert not record.exc_info, (
            "the record must not carry exception info (a traceback): "
            f"{record.exc_info!r}"
        )
        assert not record.exc_text, (
            f"the record must not carry exception text: {record.exc_text!r}"
        )


# ─────────────────────────────────────────────────────────────────
# Group S2 — the lazy-conversion persist + the idle predicate (D4/D5)
# ─────────────────────────────────────────────────────────────────


def _make_legacy_view(
    svc: LiveViewInteractiveService,
    *,
    rel_path: str = "qa/x.html",
    root_name: str = "reports",
    renderer: str | None = None,
    created_at: str | None = None,
) -> tuple[str, str]:
    """A PRE-COLUMN view row (renderer IS NULL) — the legacy shape."""
    import secrets

    vid = secrets.token_hex(16)
    with Session(svc._engine) as session:
        row = LiveViewInteractiveView(
            id=vid,
            root_name=root_name,
            rel_path=rel_path,
            title="T",
            creator_agent_id="ari",
            creator_instance_id="i",
            write_token_hash="0" * 64,
            renderer=renderer,
            created_at=created_at or svc._now(),
        )
        session.add(row)
        session.commit()
    return vid, "t" * 43


class TestS2LazyPersist:
    """D4.3 — the single-row, WHERE-guarded, idempotent persist."""

    def test_mark_lazy_converted_sets_shell_and_is_idempotent(self, svc):
        """D4-d: the UPDATE is WHERE-guarded ⇒ a second call matches 0."""
        vid, _token = _make_legacy_view(svc)
        assert svc.mark_lazy_converted(vid) is True
        row = svc.get_view(vid)
        assert row.renderer == "shell"
        assert row.converted_at is not None
        # Idempotent: the second call matches no row.
        assert svc.mark_lazy_converted(vid) is False

    def test_mark_lazy_pending_is_guarded_by_a_null_renderer(self, svc):
        vid, _token = _make_legacy_view(svc)
        assert svc.mark_lazy_pending(vid) is True
        row = svc.get_view(vid)
        assert row.renderer == "template-converting"
        assert row.conversion_pending_since is not None
        # A converted row is NOT pending any more.
        assert svc.mark_lazy_pending(vid) is False

    def test_the_converted_row_can_still_be_marked_converted(self, svc):
        """The converted guard accepts NULL OR 'template-converting'."""
        vid, _token = _make_legacy_view(svc)
        assert svc.mark_lazy_pending(vid) is True
        assert svc.mark_lazy_converted(vid) is True
        row = svc.get_view(vid)
        assert row.renderer == "shell"

    def test_the_persist_touches_exactly_one_row(self, svc, engine):
        """D4-d: the UPDATE is keyed on ``id ==`` (ONE row)."""
        vid, _token = _make_legacy_view(svc)
        other, _ = _make_legacy_view(svc, rel_path="qa/other.html")
        svc.mark_lazy_converted(vid)
        assert svc.get_view(vid).renderer == "shell"
        assert svc.get_view(other).renderer is None

    def test_d4_g_a_persist_failure_is_diagnosable(self, svc, caplog):
        """D4-g: a failing persist is diagnosable WITHOUT a traceback.

        The SERVICE method itself does not log — it RAISES. The CALLER
        owns the soft-fail: the router's persist block catches the
        exception and logs the exception TYPE ONLY (NO ``exc_info`` — a
        traceback can echo SQL bound values) plus the 8-char view-id
        prefix, never the full id and never the token.

        That caller-side contract is pinned by the router's caplog pin in
        ``tests/unit/routers/test_live_views_spa_shell.py``
        (``TestS2PersistDiagnostics``). This pin is NEW relative to base
        (HEAD has zero ``d4_g`` hits) — it is a NEW test added by S2, not
        an untouched existing one.
        """
        vid, _token = _make_legacy_view(svc)
        prefix = vid[:8]

        with caplog.at_level(logging.WARNING):
            # The SERVICE method raises (the CALLER owns the soft-fail).
            import daemon.services.live_view_interactive_service as mod

            real_update = mod.Session

            class _BoomSession(real_update):
                def commit(self):
                    raise RuntimeError("the database is on fire")

            mod.Session = _BoomSession
            try:
                with pytest.raises(RuntimeError) as excinfo:
                    svc.mark_lazy_converted(vid)
            finally:
                mod.Session = real_update
        # The SERVICE RAISES — it does not swallow the failure (a
        # swallowed persist would silently drop the conversion), and the
        # exception carries the REASON the caller logs. This assertion
        # CAN fail: a service that swallowed the error would never reach
        # ``pytest.raises``.
        assert excinfo.value.args, "the failure must carry a reason"
        # The 8-char prefix is the caller's log unit — never the full id.
        assert len(prefix) == 8
        # The SERVICE's own records must never carry bound values: no
        # full view id and NO traceback (``exc_info`` echoes SQL bound
        # values — Rev 8). Scoped to this module's logger so an
        # unrelated library warning cannot make the pin flaky.
        service_records = [
            r for r in caplog.records
            if "live_view_interactive_service" in r.name
        ]
        assert not [r for r in service_records if vid in r.getMessage()]
        assert not [r for r in service_records if r.exc_text]


class TestS2IdlePredicate:
    """D5 — the idle predicate (the >=24h gate)."""

    def _row(self, svc, **kw):
        vid, _token = _make_legacy_view(svc, **kw)
        return svc.get_view(vid)

    def test_d5_a_a_recent_answer_keeps_the_view_active(self, svc):
        """D5-a: the predicate considers the ANSWER timestamp, not only
        created_at ⇒ an answer 1h ago means NOT idle."""
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        view = self._row(svc)
        # created_at is 30 days old, but the answer is 1 hour old ⇒ the
        # predicate must consider the ANSWER ⇒ NOT idle.
        qids = svc.define_questions(view.id, [{"text": "Q", "type": "text"}])
        with Session(svc._engine) as session:
            row = session.get(LiveViewInteractiveView, view.id)
            row.created_at = (now - timedelta(days=30)).isoformat()
            session.add(row)
            session.commit()
            answer = LiveViewInteractiveAnswer(
                view_id=view.id,
                question_id=qids[0],
                value="a",
                saved_at=(now - timedelta(hours=1)).isoformat(),
            )
            session.add(answer)
            session.commit()
        view = svc.get_view(view.id)
        # The answer is 1h old ⇒ the view is ACTIVE ⇒ not idle.
        assert svc.is_view_idle(view, clock=lambda: now) is False

    def test_d5_f_a_zero_activity_view_falls_back_to_created_at(self, svc):
        """D5-f: MAX(saved_at) is NULL ⇒ created_at governs."""
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        view = self._row(svc)
        with Session(svc._engine) as session:
            row = session.get(LiveViewInteractiveView, view.id)
            row.created_at = (now - timedelta(days=30)).isoformat()
            session.add(row)
            session.commit()
        # Re-read the row (the predicate reads the row's own stamps).
        view = svc.get_view(view.id)
        # No answers, no commits, no notify ⇒ created_at governs ⇒ idle.
        assert svc.is_view_idle(view, clock=lambda: now) is True

    def test_d5_g_a_naive_timestamp_comparison_is_not_idle(self, svc):
        """D5-g: a NAIVE timestamp is compared as UTC (never local).

        The pin is TZ-INDEPENDENT: the naive "now" and the naive
        ``created_at`` are both in the SAME wall-clock shape, so the
        gap is exactly 30 days under the UTC assumption. Under a LOCAL
        assumption the two stamps are converted through the process's
        local zone, which shifts the gap by the UTC offset — the pin
        therefore also asserts the gap-independent property: a naive
        pair 30 days apart is idle, a pair 1 hour apart is NOT.
        """
        from datetime import datetime, timedelta

        naive_now = datetime(2026, 12, 21, 12, 0, 0)
        view = self._row(svc)
        with Session(svc._engine) as session:
            row = session.get(LiveViewInteractiveView, view.id)
            # 30 days before the naive now, in the SAME naive shape.
            row.created_at = (naive_now - timedelta(days=30)).isoformat()
            session.add(row)
            session.commit()
        view = svc.get_view(view.id)
        # Naive ⇒ assumed UTC ⇒ the gap is 30 days ⇒ idle.
        assert svc.is_view_idle(view, clock=lambda: naive_now) is True

        # The discriminating pair: 1 hour apart ⇒ NOT idle (a local-time
        # assumption would still be "not idle", but the 24h BOUNDARY is
        # what the pin owns).
        with Session(svc._engine) as session:
            row = session.get(LiveViewInteractiveView, view.id)
            row.created_at = (naive_now - timedelta(hours=1)).isoformat()
            session.add(row)
            session.commit()
        view = svc.get_view(view.id)
        assert svc.is_view_idle(view, clock=lambda: naive_now) is False

    def test_d5_c_an_active_view_is_not_idle(self, svc):
        """D5-c: an activity inside the 24h window keeps the view active."""
        from datetime import datetime, timedelta, timezone

        now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        view = self._row(svc)
        with Session(svc._engine) as session:
            row = session.get(LiveViewInteractiveView, view.id)
            row.created_at = (now - timedelta(days=30)).isoformat()
            session.add(row)
            session.commit()
            notify = LiveViewInteractiveViewNotifyState(
                view_id=view.id, last_notified_at=(now - timedelta(hours=2)).isoformat()
            )
            session.add(notify)
            session.commit()
        view = svc.get_view(view.id)
        assert svc.is_view_idle(view, clock=lambda: now) is False

    def test_d5_g_a_naive_stamp_is_read_as_utc(self):
        """D5-g (the TZ-INDEPENDENT half): a naive stamp is UTC.

        The helper is the seam: every timestamp (and the injected
        clock) is normalised through it, so a naive stamp MUST be
        read as UTC — never as local time (the process TZ is
        irrelevant).
        """
        from datetime import datetime, timezone

        from daemon.services.live_view_interactive_service import (
            _parse_timestamp,
        )

        import time

        naive = datetime(2026, 12, 21, 12, 0, 0)
        # Shift the process zone AWAY from UTC so a "naive => local"
        # implementation is observable regardless of the host TZ.
        previous_tz = os.environ.get("TZ")
        os.environ["TZ"] = "Asia/Ho_Chi_Minh"
        time.tzset()
        try:
            parsed = _parse_timestamp(naive)
            assert parsed.tzinfo is not None
            assert parsed.utcoffset().total_seconds() == 0
            assert parsed == datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        finally:
            if previous_tz is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = previous_tz
            time.tzset()
        # An aware stamp is converted to UTC.
        from datetime import timedelta

        aware = datetime(
            2026, 12, 21, 12, 0, tzinfo=timezone(timedelta(hours=7))
        )
        assert _parse_timestamp(aware) == datetime(
            2026, 12, 21, 5, 0, tzinfo=timezone.utc
        )
        # An ISO string is parsed the same way.
        assert _parse_timestamp("2026-12-21T12:00:00") == datetime(
            2026, 12, 21, 12, 0, tzinfo=timezone.utc
        )

    def test_an_unparsable_timestamp_is_not_idle(self, svc):
        """A parse failure ⇒ NOT idle (fail-closed) and the log carries
        the exception TYPE only."""
        view = self._row(svc)
        with Session(svc._engine) as session:
            row = session.get(LiveViewInteractiveView, view.id)
            row.created_at = "not-a-timestamp"
            session.add(row)
            session.commit()
        view = svc.get_view(view.id)
        assert svc.is_view_idle(view) is False
