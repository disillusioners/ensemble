"""W-4 (2026-12-19) — the Step-2 one-active-head refusal maps onto
HTTP 409 with the CONFLICTING ROW IDS, not a flat 400.

THE CONTRACT.

``SkillRepository`` refuses a write that would leave two serving heads
(``status='active'`` + ``is_active=True``) for one ``(name, project_id)``
family, raising :class:`ActiveSkillConflictError`. The error carries a
STRUCTURED ``conflicts`` list (id / version / generation / status) so a
REST caller can answer with the identity triple of the row that already
holds the head.

The skills router maps that refusal onto **409 Conflict** (the request is
well-formed — it simply collides with the existing head) and returns the
conflicting ids. The generic ``except ValueError`` arm would otherwise
flatten it into a 400 with no ids, leaving the caller unable to tell
WHICH row to retire.

The refusal is raised by the repository, so the router test drives it
through a store double that raises the REAL error class.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.repositories.skill.repository import ActiveSkillConflictError


class _Row:
    def __init__(self, data: dict) -> None:
        self._data = dict(data)

    def to_dict(self) -> dict:
        return dict(self._data)


class _RaisingStore:
    """A store double whose update raises the REAL repository refusal."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def update_skill(self, skill_id: str, **fields):
        raise self.error

    async def get_skill(self, skill_id: str):
        return None


def _app_with(store) -> TestClient:
    from daemon.routers import skills as skills_module

    app = FastAPI()
    app.state.manager = MagicMock(is_write_paused=False)
    app.include_router(skills_module.router, prefix="/api")
    app.dependency_overrides[skills_module.get_store] = lambda: store
    return TestClient(app, raise_server_exceptions=False)


def _conflict() -> ActiveSkillConflictError:
    return ActiveSkillConflictError(
        "Active skill conflict for name='s' project_id='p': updating to "
        "active would leave two serving heads. Conflicting rows: "
        "id=head-1 version=1.0.0 gen=0",
        conflicts=[
            {
                "id": "head-1",
                "version": "1.0.0",
                "generation": 0,
                "status": "active",
                "name": "s",
                "project_id": "p",
            }
        ],
    )


def _resolve_conflict() -> ActiveSkillConflictError:
    """The RESOLVE-path refusal shape: incumbent(s) + the winner promoted.

    Mirrors ``SkillABTestRepository.resolve_atomic``: the message names
    BOTH sides with the identity triple and ``conflicts`` carries both,
    each entry tagged with a ``role``.
    """
    return ActiveSkillConflictError(
        "Active skill conflict for name='s' project_id='p': resolving to "
        "active would leave two serving heads. Conflicting rows: "
        "id=head-1 version=1.0.0 gen=0. Winner being promoted: "
        "id=winner-1 version=3.0.0 gen=2",
        conflicts=[
            {
                "id": "head-1",
                "version": "1.0.0",
                "generation": 0,
                "status": "active",
                "name": "s",
                "project_id": "p",
                "role": "incumbent",
            },
            {
                "id": "winner-1",
                "version": "3.0.0",
                "generation": 2,
                "status": "ab_testing",
                "name": "s",
                "project_id": "p",
                "role": "winner",
            },
        ],
    )


class TestTheConflictIsA409:
    def test_the_update_route_answers_409_with_the_conflict_ids(self) -> None:
        client = _app_with(_RaisingStore(_conflict()))
        response = client.put(
            "/api/skills/skill-abc", json={"is_active": True}
        )
        assert response.status_code == 409, response.text
        detail = response.json()["detail"]
        assert detail["conflict_ids"] == ["head-1"]
        assert detail["conflicts"][0]["version"] == "1.0.0"
        assert detail["conflicts"][0]["generation"] == 0
        # The refusal message is carried verbatim (it names the rows).
        assert "two serving heads" in detail["error"]
        assert "head-1" in detail["error"]

    def test_a_plain_value_error_is_still_a_400(self) -> None:
        client = _app_with(_RaisingStore(ValueError("name is required")))
        response = client.put(
            "/api/skills/skill-abc", json={"is_active": True}
        )
        assert response.status_code == 400, response.text
        assert response.json()["detail"]["error"] == "name is required"


class TestTheConflictCarriesNoIdsWhenTheRowsAreUnknown:
    def test_the_payload_shape_survives_an_empty_conflict_list(self) -> None:
        error = ActiveSkillConflictError("conflict without rows")
        client = _app_with(_RaisingStore(error))
        response = client.put(
            "/api/skills/skill-abc", json={"is_active": True}
        )
        assert response.status_code == 409, response.text
        detail = response.json()["detail"]
        assert detail["conflict_ids"] == []
        assert detail["conflicts"] == []


if __name__ == "__main__":  # pragma: no cover
    pytest.main([__file__])


class _CreateRaisingStore:
    """A store double whose create_skill raises the REAL repository refusal."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def create_skill(self, **fields):
        raise self.error

    async def get_skill(self, skill_id: str):
        return None

    async def update_skill(self, skill_id: str, **fields):
        return None


class TestCreateRouteAnswers409:
    def test_the_create_route_answers_409_with_the_conflict_ids(self) -> None:
        from daemon.routers import skills as skills_module

        error = _conflict()
        store = _CreateRaisingStore(error)
        app = FastAPI()
        app.state.manager = MagicMock(is_write_paused=False)
        app.include_router(skills_module.router, prefix="/api")
        app.dependency_overrides[skills_module.get_store] = lambda: store
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/api/skills", json={"name": "s", "description": "d", "content": "c"}
        )
        assert response.status_code == 409, response.text
        detail = response.json()["detail"]
        assert detail["conflict_ids"] == ["head-1"]


class _ResolveRaisingEvolution:
    """An evolution double whose check_ab_test_resolution raises the REAL refusal."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def get_skill_metrics(self, skill_id: str):
        return {
            "found": True,
            "ab_test": {"ab_test_group": "group-1"},
        }

    async def check_ab_test_resolution(self, group, winner_id=None):
        raise self.error


def _app_with_resolve(evolution) -> TestClient:
    from daemon.routers import skills as skills_module

    app = FastAPI()
    app.state.manager = MagicMock(is_write_paused=False)
    app.include_router(skills_module.router, prefix="/api")
    app.dependency_overrides[skills_module.get_evolution] = lambda: evolution
    # metrics_service is also a dependency; provide a dummy.
    app.dependency_overrides[skills_module.get_metrics] = lambda: MagicMock()
    return TestClient(app, raise_server_exceptions=False)


class TestResolveRouteAnswers409:
    def test_the_resolve_route_answers_409_with_the_conflict_ids(self) -> None:
        error = _conflict()
        evolution = _ResolveRaisingEvolution(error)
        client = _app_with_resolve(evolution)
        response = client.post("/api/skills/skill-abc/ab-test/resolve")
        assert response.status_code == 409, response.text
        detail = response.json()["detail"]
        assert detail["conflict_ids"] == ["head-1"]

    def test_the_resolve_route_payload_carries_both_sides(self) -> None:
        """The resolve refusal names the incumbent(s) AND the winner being
        promoted, and the 409 payload carries BOTH in ``conflicts`` /
        ``conflict_ids`` (role-tagged, existing keys intact)."""
        evolution = _ResolveRaisingEvolution(_resolve_conflict())
        client = _app_with_resolve(evolution)
        response = client.post("/api/skills/skill-abc/ab-test/resolve")
        assert response.status_code == 409, response.text
        detail = response.json()["detail"]
        # The message names both sides with the identity triple.
        assert "head-1 version=1.0.0 gen=0" in detail["error"]
        assert "winner-1 version=3.0.0 gen=2" in detail["error"]
        assert "Winner being promoted" in detail["error"]
        # The winner id is included in conflict_ids (intended by this
        # adjudication), and each entry keeps the existing keys + role.
        assert detail["conflict_ids"] == ["head-1", "winner-1"]
        by_id = {row["id"]: row for row in detail["conflicts"]}
        assert by_id["head-1"]["role"] == "incumbent"
        assert by_id["winner-1"]["role"] == "winner"
        assert by_id["winner-1"]["version"] == "3.0.0"
        assert by_id["winner-1"]["generation"] == 2
        assert by_id["head-1"]["status"] == "active"
