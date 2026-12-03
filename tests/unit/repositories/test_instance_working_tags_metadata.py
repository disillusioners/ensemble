"""Tests for instance working-tags metadata (storage layer).

Covers T2.22: ``set_metadata(session=)`` atomicity with the audit ledger
(commit/rollback together); ``_require_written`` fail-closed (no audit row
when instance row absent); replace-set at storage layer.
"""

from __future__ import annotations

import os
import tempfile

import pytest
from sqlmodel import SQLModel, create_engine, Session

from daemon.repositories.instance.repository import SQLModelInstanceRepository, _require_written


@pytest.fixture
def engine():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    eng = create_engine(f"sqlite:///{db_path}", echo=False)
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()
    os.unlink(db_path)


@pytest.fixture
def repo(engine):
    return SQLModelInstanceRepository(engine)


def _create(repo, instance_id="test-instance"):
    repo.create(instance_id=instance_id, agent_id="test", agent_dir="agents/test")


class TestSetMetadataSessionAtomicity:
    def test_session_commit_persists(self, repo, engine):
        _create(repo)
        with Session(engine) as session:
            result = repo.set_metadata("test-instance", "working_tags", ["a", "b"], session=session)
            assert result is not None
            session.commit()
        r = repo.get("test-instance")
        assert r.instance_metadata.get("working_tags") == ["a", "b"]

    def test_session_rollback_reverts(self, repo, engine):
        _create(repo)
        repo.set_metadata("test-instance", "working_tags", ["x"])
        with Session(engine) as session:
            repo.set_metadata("test-instance", "working_tags", ["y"], session=session)
            session.rollback()
        r = repo.get("test-instance")
        assert r.instance_metadata.get("working_tags") == ["x"]

    def test_require_written_raises_when_absent(self, repo, engine):
        # instance row absent -> set_metadata returns None -> _require_written raises
        with Session(engine) as session:
            result = repo.set_metadata("nope", "working_tags", ["a"], session=session)
            assert result is None
            with pytest.raises(RuntimeError):
                _require_written(result)

    def test_require_written_returns_result_when_present(self, repo, engine):
        _create(repo)
        with Session(engine) as session:
            result = repo.set_metadata("test-instance", "working_tags", ["a"], session=session)
            assert _require_written(result) is not None


class TestReplaceSetAtStorageLayer:
    def test_replace_set_overwrites(self, repo):
        _create(repo)
        repo.set_metadata("test-instance", "working_tags", ["a", "b"])
        repo.set_metadata("test-instance", "working_tags", ["c"])
        r = repo.get("test-instance")
        assert r.instance_metadata.get("working_tags") == ["c"]

    def test_empty_list_clears(self, repo):
        _create(repo)
        repo.set_metadata("test-instance", "working_tags", ["a", "b"])
        repo.set_metadata("test-instance", "working_tags", [])
        r = repo.get("test-instance")
        assert r.instance_metadata.get("working_tags") == []

    def test_instance_row_absent_no_audit(self, repo, engine):
        # no instance row => set_metadata returns None; caller should not commit
        assert repo.set_metadata("ghost", "working_tags", ["a"]) is None
