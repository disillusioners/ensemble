from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveAnswer,
    LiveViewInteractiveCommit,
    LiveViewInteractiveQuestion,
    LiveViewInteractiveView,
)


def test_tables_registered():
    # importing above registers them
    assert "live_view_interactive_views" in SQLModel.metadata.tables
    assert "live_view_interactive_questions" in SQLModel.metadata.tables
    assert "live_view_interactive_answers" in SQLModel.metadata.tables
    assert "live_view_interactive_commits" in SQLModel.metadata.tables


def test_create_all_sqlite(tmp_path):
    eng = create_engine(f"sqlite:///{tmp_path}/t.sqlite", poolclass=NullPool)
    SQLModel.metadata.create_all(eng)
    insp = inspect(eng)
    for t in (
        "live_view_interactive_views",
        "live_view_interactive_questions",
        "live_view_interactive_answers",
        "live_view_interactive_commits",
    ):
        assert t in insp.get_table_names()
    # unique constraint on answers
    uniques = insp.get_unique_constraints("live_view_interactive_answers")
    names = {u.get("name") for u in uniques}
    assert "uq_live_view_interactive_answers_view_question" in names
    eng.dispose()
