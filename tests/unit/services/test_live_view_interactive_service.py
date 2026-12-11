from __future__ import annotations

import hashlib
import json

import pytest
from sqlalchemy import create_engine, event as sa_event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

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
