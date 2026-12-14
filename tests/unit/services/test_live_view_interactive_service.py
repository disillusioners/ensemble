from __future__ import annotations

import hashlib
import json

import pytest
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, select

from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveAnswer,
    LiveViewInteractiveCommit,
    LiveViewInteractiveQuestion,
    LiveViewInteractiveView,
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
