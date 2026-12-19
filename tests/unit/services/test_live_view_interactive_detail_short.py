"""Focused service-layer tests for the ``detail_short`` contract.

Pins ``define_questions`` persistence + refusals and ``read_state``
effective-short / has_detail / visibility behaviour.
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
from daemon.services.live_view_qa_render import _flatten_detail_excerpt


def _make_engine(tmp_path):
    db = tmp_path / "ds.sqlite"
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


def _new_view(svc):
    vid, _token = svc.create_view(
        root_name="r",
        rel_path="p",
        title="t",
        creator_agent_id="a",
        creator_instance_id="i",
    )
    return vid


def _stored_detail(engine, qid):
    with Session(engine) as session:
        return session.exec(
            select(LiveViewInteractiveQuestionDetail).where(
                LiveViewInteractiveQuestionDetail.question_id == qid
            )
        ).first()


def test_define_persists_detail_short(svc):
    vid = _new_view(svc)
    qid = svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": "## hi",
                "detail_short": "  a short summary  ",
            }
        ],
    )[0]
    row = _stored_detail(svc._engine, qid)
    assert row is not None
    assert row.detail_short == "  a short summary  "


def test_define_no_detail_creates_no_sidecar_row(svc):
    vid = _new_view(svc)
    qid = svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
            }
        ],
    )[0]
    assert _stored_detail(svc._engine, qid) is None


def test_define_detail_short_refusals_parity(svc):
    vid = _new_view(svc)
    # non-str
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [
                {
                    "text": "q",
                    "type": "text",
                    "required": False,
                    "options": None,
                    "recommended": None,
                    "detail": "hi",
                    "detail_short": 42,
                }
            ],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail_short must be str"

    # too long
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [
                {
                    "text": "q",
                    "type": "text",
                    "required": False,
                    "options": None,
                    "recommended": None,
                    "detail": "hi",
                    "detail_short": "a" * 281,
                }
            ],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail_short too long (max 280)"

    # requires non-blank detail (absent)
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [
                {
                    "text": "q",
                    "type": "text",
                    "required": False,
                    "options": None,
                    "recommended": None,
                    "detail_short": "short",
                }
            ],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail_short requires a non-blank detail"

    # blank detail
    with pytest.raises(LiveViewInteractiveError) as ei:
        svc.define_questions(
            vid,
            [
                {
                    "text": "q",
                    "type": "text",
                    "required": False,
                    "options": None,
                    "recommended": None,
                    "detail": "   ",
                    "detail_short": "short",
                }
            ],
        )
    assert ei.value.code == "invalid_question"
    assert ei.value.details["reason"] == "detail_short requires a non-blank detail"


def test_define_explicit_null_detail_short_accepted(svc):
    vid = _new_view(svc)
    qid = svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": "hi",
                "detail_short": None,
            }
        ],
    )[0]
    row = _stored_detail(svc._engine, qid)
    assert row is not None
    assert row.detail_short is None


def test_read_state_has_detail_and_short(svc):
    vid = _new_view(svc)
    svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": "## hello world",
                "detail_short": "  publisher short  ",
                "detail_visibility": "expanded",
            }
        ],
    )
    state = svc.read_state(vid)
    q = state["questions"][0]
    assert q["has_detail"] is True
    assert q["detail_short"] == "publisher short"
    assert q["detail_visibility"] == "expanded"


def test_read_state_short_fallback_excerpt(svc):
    vid = _new_view(svc)
    svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": "## hello world\n\nsome body",
            }
        ],
    )
    state = svc.read_state(vid)
    q = state["questions"][0]
    assert q["has_detail"] is True
    assert q["detail_short"] == _flatten_detail_excerpt("## hello world\n\nsome body")
    assert q["detail_visibility"] == "collapsed"


def test_read_state_blank_detail_row_has_detail_false(svc):
    vid = _new_view(svc)
    qid = svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": "   ",
            }
        ],
    )[0]
    # a blank-string detail still creates a sidecar row
    row = _stored_detail(svc._engine, qid)
    assert row is not None
    state = svc.read_state(vid)
    q = state["questions"][0]
    assert q["has_detail"] is False
    assert q["detail_short"] is None
    assert q["detail_visibility"] is None


def test_read_state_no_detail(svc):
    vid = _new_view(svc)
    svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
            }
        ],
    )
    state = svc.read_state(vid)
    q = state["questions"][0]
    assert q["has_detail"] is False
    assert q["detail_short"] is None
    assert q["detail_visibility"] is None


def test_read_state_raw_detail_not_in_state(svc):
    vid = _new_view(svc)
    marker = "SECRETMARKDOWNDETAIL123"
    svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": f"# {marker}\n\nbody",
                "detail_short": "short",
            }
        ],
    )
    state = svc.read_state(vid)
    serialized = repr(state)
    assert marker not in serialized


def test_publisher_blank_short_falls_back_to_excerpt(svc):
    vid = _new_view(svc)
    svc.define_questions(
        vid,
        [
            {
                "text": "q",
                "type": "text",
                "required": False,
                "options": None,
                "recommended": None,
                "detail": "## hello",
                "detail_short": "   ",
            }
        ],
    )
    state = svc.read_state(vid)
    q = state["questions"][0]
    assert q["detail_short"] == _flatten_detail_excerpt("## hello")

# ─────────────────────────────────────────────────────────────────
# migration coverage for detail_short (qa-daemon-tests)
# ─────────────────────────────────────────────────────────────────


def test_detail_short_migration_file_shape():
    import re
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[3]
    versions = repo_root / "daemon" / "migrations" / "versions"
    mig = versions / "20261219_000001_add_live_view_interactive_question_detail_short.sql"
    assert mig.exists(), f"missing migration file {mig}"
    content = mig.read_text(encoding="utf-8")
    assert "-- Migration:" in content
    assert "-- UP" in content
    assert "-- DOWN" in content

    # parse UP/DOWN sections
    up_match = re.search(r"--\s*UP\s*\n(.*?)(?=--\s*DOWN|$)", content, re.DOTALL)
    down_match = re.search(r"--\s*DOWN\s*\n(.*)$", content, re.DOTALL)
    assert up_match and down_match
    up = up_match.group(1)
    down = down_match.group(1)
    assert "ADD COLUMN" in up.upper()
    assert "detail_short" in up
    # additive: no DROP of a pre-existing object in UP
    assert "DROP" not in up.upper()
    # DOWN drops only that column
    assert "DROP COLUMN" in down.upper()
    assert "detail_short" in down

    # prefix unique across the whole versions dir
    def _prefix(p):
        m = re.match(r"^(\d{8}_\d{6})", p.stem)
        assert m, f"{p.name} carries no runner-parseable prefix"
        return m.group(1)

    all_prefixes = [_prefix(p) for p in versions.glob("*.sql")]
    assert len(all_prefixes) == len(set(all_prefixes)), "duplicate migration prefixes"
