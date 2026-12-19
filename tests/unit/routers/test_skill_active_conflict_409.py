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
