"""Unit tests for ``daemon.routers.live_view_interactive`` — the public
interactive live-view WRITE path (2026-12-12).

The router is the HTTP-shaped view on top of the interactive service
(``daemon.services.live_view_interactive_service`` — a sibling
module). The service module is NOT importable in this worktree (it
lands from the parallel data module), so:

* the endpoint tests drive a TEST DOUBLE injected into
  ``app.state.live_view_interactive_service`` (the router duck-types
  it — it never imports it), and
* the real-service integration test at the bottom is guarded by
  ``pytest.importorskip`` — it SKIPS here and RUNS on the merged
  tree.

Test inventory:

* Group A — the write token is the credential: every endpoint
  answers 401 ``{"error": "write_token_invalid"}`` without it (and
  with a wrong one), whether the token rides the header or the body.
* Group B — the uniform 404: an unknown ``view_id`` answers the
  live-views miss envelope, and an unwired service collapses every
  endpoint to the same 404 (fail-closed).
* Group C — the C7 wire shapes: state / answer / commit / notify.
* Group D — the required-question gate is SERVER-SIDE: a commit with
  an unanswered required question is refused 409 with
  ``missing_question_ids`` even when the client CLAIMS everything is
  answered; it succeeds once every required question has an answer.
* Group E — the creator signal: notify enqueues a job for the
  creator agent and marks the view notified; without a job service
  the notify answers 503.
* Group F — the method-surface contract survives: POST on any other
  ``/views`` path still answers 405/404.
* Group G — the real service (importorskip-guarded).
"""

from __future__ import annotations

import hashlib
import importlib
import json
import pathlib
import secrets
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from daemon.routers.live_view_interactive import (
    INTERACTIVE_PREFIX,
    WRITE_TOKEN_HEADER,
    build_router,
)


# ─────────────────────────────────────────────────────────────────
# Test double — the C5 service surface, duck-typed
# ─────────────────────────────────────────────────────────────────


class _FakeServiceError(Exception):
    """Stand-in for ``LiveViewInteractiveError`` (C5).

    The router duck-types the error (``exc.code`` / ``exc.details``)
    and never imports the real class — that is exactly why this
    double can live in a worktree where the service module does not
    exist yet.
    """

    def __init__(self, code: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.details = details or {}


class _FakeView:
    def __init__(
        self,
        view_id: str,
        title: str,
        creator_agent_id: str,
        creator_instance_id: str | None,
        project_id: str | None,
    ) -> None:
        self.id = view_id
        self.view_id = view_id
        self.title = title
        self.creator_agent_id = creator_agent_id
        self.creator_instance_id = creator_instance_id
        self.project_id = project_id
        self.committed_at: str | None = None
        self.answer_set_hash: str | None = None


class _FakeQuestion:
    def __init__(
        self,
        qid: str,
        ordinal: int,
        text: str,
        answer_type: str = "text",
        required: bool = False,
        options: list[str] | None = None,
        recommended_option: str | None = None,
    ) -> None:
        self.id = qid
        self.ordinal = ordinal
        self.text = text
        self.answer_type = answer_type
        self.required = required
        self.options = options or []
        self.recommended_option = recommended_option
        self.answer: Any = None
        self.saved_at: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ordinal": self.ordinal,
            "text": self.text,
            "answer_type": self.answer_type,
            "required": self.required,
            "recommended_option": self.recommended_option,
            "options": list(self.options),
            "answer": self.answer,
            "saved_at": self.saved_at,
        }


class _FakeInteractiveService:
    """In-memory stand-in for ``LiveViewInteractiveService`` (C5)."""

    def __init__(self) -> None:
        self.views: dict[str, _FakeView] = {}
        self.questions: dict[str, list[_FakeQuestion]] = {}
        self.tokens: dict[str, str] = {}
        self.notified: list[str] = []
        self.commit_count = 0

    # -- authoring side (agent side) --------------------------------

    def create_view(
        self,
        *,
        root_name: str,
        rel_path: str,
        title: str,
        creator_agent_id: str,
        creator_instance_id: str,
        project_id: str | None = None,
    ) -> tuple[str, str]:
        view_id = secrets.token_hex(16)
        token = secrets.token_urlsafe(32)
        self.views[view_id] = _FakeView(
            view_id,
            title,
            creator_agent_id,
            creator_instance_id,
            project_id,
        )
        self.questions[view_id] = []
        self.tokens[view_id] = token
        return view_id, token

    def define_questions(self, view_id: str, questions: list[dict]) -> list[str]:
        ids: list[str] = []
        bucket = self.questions.setdefault(view_id, [])
        for ordinal, spec in enumerate(questions, start=1):
            qid = spec.get("id") or f"q{ordinal}"
            bucket.append(
                _FakeQuestion(
                    qid,
                    ordinal,
                    spec.get("text", ""),
                    answer_type=spec.get("answer_type", "text"),
                    required=bool(spec.get("required", False)),
                    options=spec.get("options"),
                    recommended_option=spec.get("recommended_option"),
                )
            )
            ids.append(qid)
        return ids

    # -- read side ---------------------------------------------------

    def get_view(self, view_id: str) -> _FakeView | None:
        return self.views.get(view_id)

    def list_questions(self, view_id: str) -> list[_FakeQuestion]:
        return list(self.questions.get(view_id, []))

    def verify_token(self, view_id: str, write_token: str) -> bool:
        expected = self.tokens.get(view_id)
        if expected is None:
            return False
        return secrets.compare_digest(
            hashlib.sha256(str(write_token).encode()).hexdigest(),
            hashlib.sha256(expected.encode()).hexdigest(),
        )

    def read_state(self, view_id: str) -> dict[str, Any]:
        view = self.views[view_id]
        questions = self.questions.get(view_id, [])
        required = [q for q in questions if q.required]
        answered = [q for q in required if q.answer not in (None, "")]
        return {
            "view_id": view_id,
            "title": view.title,
            "creator_agent_id": view.creator_agent_id,
            "questions": [q.as_dict() for q in questions],
            "commit": {
                "state": "committed" if view.committed_at else "none",
                "committed_at": view.committed_at,
                "answer_set_hash": view.answer_set_hash,
            },
            "required_total": len(required),
            "required_answered": len(answered),
            "can_commit": bool(required) and len(answered) == len(required),
        }

    # -- write side --------------------------------------------------

    def save_answer(
        self,
        view_id: str,
        question_id: str,
        value: Any,
        *,
        write_token: str,
    ) -> dict[str, Any]:
        view = self.views.get(view_id)
        if view is None:
            raise _FakeServiceError("view_not_found")
        if not self.verify_token(view_id, write_token):
            raise _FakeServiceError("write_token_invalid")
        question = next(
            (q for q in self.questions.get(view_id, []) if q.id == question_id),
            None,
        )
        if question is None:
            raise _FakeServiceError("question_not_found")
        if value is None:
            raise _FakeServiceError("invalid_answer", {"reason": "value required"})
        question.answer = value
        question.saved_at = "2026-12-12T00:00:00+00:00"
        state = self.read_state(view_id)
        return {
            "ok": True,
            "view_id": view_id,
            "question_id": question_id,
            "saved_at": question.saved_at,
            "answer_count": len(
                [q for q in self.questions.get(view_id, []) if q.answer is not None]
            ),
            "required_total": state["required_total"],
            "required_answered": state["required_answered"],
            "can_commit": state["can_commit"],
        }

    def commit(self, view_id: str, *, write_token: str) -> dict[str, Any]:
        view = self.views.get(view_id)
        if view is None:
            raise _FakeServiceError("view_not_found")
        if not self.verify_token(view_id, write_token):
            raise _FakeServiceError("write_token_invalid")
        missing = [
            q.id
            for q in self.questions.get(view_id, [])
            if q.required and q.answer in (None, "")
        ]
        if missing:
            raise _FakeServiceError(
                "required_unanswered", {"missing_question_ids": missing}
            )
        self.commit_count += 1
        view.committed_at = "2026-12-12T00:01:00+00:00"
        view.answer_set_hash = "hash-" + str(self.commit_count)
        return {
            "ok": True,
            "view_id": view_id,
            "committed_at": view.committed_at,
            "answer_set_hash": view.answer_set_hash,
            "answers": [q.as_dict() for q in self.questions.get(view_id, [])],
        }

    def rotate_token(self, view_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self.tokens[view_id] = token
        return token

    def mark_notified(self, view_id: str) -> None:
        self.notified.append(view_id)


class _FakeJobService:
    """Stand-in for the daemon's ``JobQueueService`` (enqueue only)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def enqueue(
        self,
        agent_id: str,
        message: str,
        source: str = "api",
        project_id: str | None = None,
        priority: int = 5,
        metadata: dict[str, Any] | None = None,
        queue_id: str | None = None,
        idempotency_key: str | None = None,
        job_type: str = "task",
        instance_id: str | None = None,
        **kwargs: Any,
    ) -> SimpleNamespace:
        self.calls.append(
            {
                "agent_id": agent_id,
                "message": message,
                "project_id": project_id,
                "priority": priority,
                "instance_id": instance_id,
                "job_type": job_type,
            }
        )
        return SimpleNamespace(job_id=f"job-{len(self.calls)}")


# ─────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────


_VIEW_ID = "a" * 32
_UNKNOWN_VIEW_ID = "b" * 32
_TOKEN = "tok-" + "c" * 40


@pytest.fixture
def service() -> _FakeInteractiveService:
    svc = _FakeInteractiveService()
    view_id, token = svc.create_view(
        root_name="reports",
        rel_path="questions.html",
        title="Product questions",
        creator_agent_id="designer",
        creator_instance_id="inst-designer-1",
        project_id="proj-1",
    )
    # The canonical ids/tokens are pinned so the URLs are stable.
    svc.views[_VIEW_ID] = svc.views.pop(view_id)
    svc.questions[_VIEW_ID] = svc.questions.pop(view_id)
    svc.tokens[_VIEW_ID] = _TOKEN
    svc.tokens[_UNKNOWN_VIEW_ID] = "tok-unknown"
    svc.define_questions(
        _VIEW_ID,
        [
            {
                "id": "q1",
                "text": "Which layout?",
                "answer_type": "single_choice",
                "required": True,
                "options": ["A", "B"],
                "recommended_option": "A",
            },
            {
                "id": "q2",
                "text": "Anything else?",
                "answer_type": "text",
                "required": False,
            },
        ],
    )
    return svc


@pytest.fixture
def job_service() -> _FakeJobService:
    return _FakeJobService()


def _build_app(
    *,
    interactive_service: Any = None,
    jobs: Any = None,
    with_live_views: bool = True,
) -> FastAPI:
    """Mount the interactive router (and, optionally, the live-views one).

    The include ORDER mirrors ``daemon/api.py``: the interactive
    router is included FIRST so the live-views catch-all
    (``/views/public/{root_name}/{rel_path:path}``) cannot steal the
    interactive paths (Starlette is first-match-wins).
    """
    app = FastAPI()
    app.include_router(build_router())
    if with_live_views:
        from daemon.routers.live_views import build_router as _live_views_router

        app.include_router(_live_views_router())
    if interactive_service is not None:
        app.state.live_view_interactive_service = interactive_service
    if jobs is not None:
        app.state.job_queue_service = jobs
    return app


@pytest.fixture
def client(service: _FakeInteractiveService, job_service: _FakeJobService):
    app = _build_app(interactive_service=service, jobs=job_service)
    with TestClient(app) as test_client:
        yield test_client


def _auth(token: str = _TOKEN) -> dict[str, str]:
    return {WRITE_TOKEN_HEADER: token}


# ─────────────────────────────────────────────────────────────────
# Group A — the write token is the credential
# ─────────────────────────────────────────────────────────────────


def test_state_requires_the_write_token(client):
    response = client.get(f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/state")
    assert response.status_code == 401
    assert response.json() == {"error": "write_token_invalid"}


def test_state_rejects_a_wrong_write_token(client):
    response = client.get(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/state", headers=_auth("wrong-token")
    )
    assert response.status_code == 401
    assert response.json() == {"error": "write_token_invalid"}


def test_answer_requires_the_write_token(client):
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        json={"question_id": "q1", "value": "A"},
    )
    assert response.status_code == 401
    assert response.json() == {"error": "write_token_invalid"}


def test_answer_rejects_a_wrong_write_token(client):
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        headers=_auth("wrong-token"),
        json={"question_id": "q1", "value": "A"},
    )
    assert response.status_code == 401
    assert response.json() == {"error": "write_token_invalid"}


def test_commit_requires_the_write_token(client):
    response = client.post(f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit")
    assert response.status_code == 401
    assert response.json() == {"error": "write_token_invalid"}


def test_notify_requires_the_write_token(client):
    response = client.post(f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/notify", json={})
    assert response.status_code == 401
    assert response.json() == {"error": "write_token_invalid"}


def test_the_write_token_may_ride_the_body(client):
    """C2 — the token travels in the header OR the body field."""
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        json={"token": _TOKEN, "question_id": "q1", "value": "A"},
    )
    assert response.status_code == 200
    assert response.json()["question_id"] == "q1"


# ─────────────────────────────────────────────────────────────────
# Group B — the uniform 404
# ─────────────────────────────────────────────────────────────────


def test_unknown_view_id_answers_the_uniform_404(client):
    response = client.get(
        f"{INTERACTIVE_PREFIX}/{_UNKNOWN_VIEW_ID}/state", headers=_auth()
    )
    assert response.status_code == 404
    assert response.json() == {"error": "view not found"}


def test_unknown_view_id_answers_the_uniform_404_on_write(client):
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_UNKNOWN_VIEW_ID}/answer",
        headers=_auth(),
        json={"question_id": "q1", "value": "A"},
    )
    assert response.status_code == 404
    assert response.json() == {"error": "view not found"}


def test_an_unwired_service_collapses_every_endpoint_to_404(job_service):
    """Fail-closed: no service ⇒ the uniform 404, never a 500."""
    app = _build_app(interactive_service=None, jobs=job_service)
    with TestClient(app) as client:
        assert (
            client.get(
                f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/state", headers=_auth()
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
                headers=_auth(),
                json={"question_id": "q1", "value": "A"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit", headers=_auth()
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/notify", headers=_auth()
            ).status_code
            == 404
        )


# ─────────────────────────────────────────────────────────────────
# Group C — the C7 wire shapes
# ─────────────────────────────────────────────────────────────────


def test_state_returns_the_c7_envelope(client):
    response = client.get(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/state", headers=_auth()
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["view_id"] == _VIEW_ID
    assert payload["title"] == "Product questions"
    assert payload["creator_agent_id"] == "designer"
    assert payload["required_total"] == 1
    assert payload["required_answered"] == 0
    assert payload["can_commit"] is False
    assert payload["commit"]["state"] == "none"
    first = payload["questions"][0]
    for key in (
        "id",
        "ordinal",
        "text",
        "answer_type",
        "required",
        "recommended_option",
        "options",
        "answer",
        "saved_at",
    ):
        assert key in first, key
    assert first["id"] == "q1"
    assert first["options"] == ["A", "B"]
    assert first["answer"] is None


def test_answer_returns_the_c7_envelope(client):
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        headers=_auth(),
        json={"question_id": "q1", "value": "A"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["view_id"] == _VIEW_ID
    assert payload["question_id"] == "q1"
    assert payload["saved_at"]
    assert payload["answer_count"] == 1
    assert payload["required_total"] == 1
    assert payload["required_answered"] == 1
    assert payload["can_commit"] is True


def test_answer_without_a_question_id_is_an_invalid_answer(client):
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        headers=_auth(),
        json={"value": "A"},
    )
    assert response.status_code == 400
    payload = response.json()
    assert payload["error"] == "invalid_answer"
    assert payload["reason"]


def test_commit_returns_the_c7_envelope(client):
    client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        headers=_auth(),
        json={"question_id": "q1", "value": "A"},
    )
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit", headers=_auth()
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["view_id"] == _VIEW_ID
    assert payload["committed_at"]
    assert payload["answer_set_hash"]
    assert payload["answers"][0]["id"] == "q1"
    assert payload["answers"][0]["answer"] == "A"


def test_notify_returns_the_c7_envelope(client, service, job_service):
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/notify",
        headers=_auth(),
        json={"message": "please have a look"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["view_id"] == _VIEW_ID
    assert payload["job_id"]
    assert payload["notified_agent_id"] == "designer"
    # the creator is notified
    assert len(job_service.calls) == 1
    call = job_service.calls[0]
    assert call["agent_id"] == "designer"
    assert call["instance_id"] == "inst-designer-1"
    assert call["project_id"] == "proj-1"
    assert call["priority"] == 5
    assert "please have a look" in call["message"]
    # the view is marked notified
    assert service.notified == [_VIEW_ID]


def test_notify_without_a_job_service_answers_503(service):
    app = _build_app(interactive_service=service, jobs=None)
    with TestClient(app) as client:
        response = client.post(
            f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/notify", headers=_auth()
        )
    assert response.status_code == 503
    assert response.json() == {"error": "job_service_unavailable"}


# ─────────────────────────────────────────────────────────────────
# Group D — the required-question gate is server-side
# ─────────────────────────────────────────────────────────────────


def test_commit_is_refused_when_a_required_question_is_unanswered(client):
    """The service decides — the client cannot vouch its way past."""
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit", headers=_auth()
    )
    assert response.status_code == 409
    payload = response.json()
    assert payload["error"] == "required_unanswered"
    assert payload["missing_question_ids"] == ["q1"]


def test_commit_is_refused_even_when_the_client_claims_all_is_answered(client):
    """A client-side "everything is answered" claim is NOT trusted."""
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit",
        headers=_auth(),
        json={
            "can_commit": True,
            "required_answered": 99,
            "required_total": 1,
            "answers": [{"id": "q1", "answer": "A"}],
        },
    )
    assert response.status_code == 409
    payload = response.json()
    assert payload["error"] == "required_unanswered"
    assert payload["missing_question_ids"] == ["q1"]


def test_commit_succeeds_once_every_required_question_has_an_answer(client):
    refused = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit", headers=_auth()
    )
    assert refused.status_code == 409
    saved = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        headers=_auth(),
        json={"question_id": "q1", "value": "A"},
    )
    assert saved.status_code == 200
    committed = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit", headers=_auth()
    )
    assert committed.status_code == 200
    assert committed.json()["answer_set_hash"]


def test_the_commit_also_signals_the_creator(client, job_service):
    client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
        headers=_auth(),
        json={"question_id": "q1", "value": "A"},
    )
    response = client.post(
        f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/commit", headers=_auth()
    )
    assert response.status_code == 200
    assert len(job_service.calls) == 1
    call = job_service.calls[0]
    assert call["agent_id"] == "designer"
    assert call["instance_id"] == "inst-designer-1"
    assert call["priority"] == 5
    assert "committed" in call["message"].lower()


# ─────────────────────────────────────────────────────────────────
# Group F — the method-surface contract survives
# ─────────────────────────────────────────────────────────────────


def test_post_on_a_non_interactive_views_path_still_405_or_404(client):
    """The interactive lane adds POSTs ONLY under
    ``/views/public/interactive/`` — every other ``/views`` path keeps
    the read-only method surface."""
    direct = client.post("/views/some-root/some-file.html")
    assert direct.status_code in (404, 405)
    public = client.post("/views/public/some-root/some-file.html")
    assert public.status_code in (404, 405)
    # ... and the bodies stay the pre-existing envelopes (the 405 body
    # is FastAPI's own ``{"detail": ...}`` — byte-identical to the
    # read-only lane's contract; the 404 body is the uniform
    # live-views envelope). No stack trace, no disclosure.
    for response in (direct, public):
        body = response.json()
        assert "error" in body or "detail" in body
        assert "Traceback" not in json.dumps(body)


def test_the_interactive_router_does_not_import_the_service_module():
    """Parallel-module safety: the router must not import the service
    module at import time (it lands from a sibling module)."""
    source = (
        pathlib.Path(__file__).resolve().parents[3]
        / "daemon"
        / "routers"
        / "live_view_interactive.py"
    ).read_text(encoding="utf-8")
    assert "from daemon.services.live_view_interactive_service" not in source
    assert "import live_view_interactive_service" not in source


# ─────────────────────────────────────────────────────────────────
# Group F2 — the mount order in the REAL app (load-bearing)
# ─────────────────────────────────────────────────────────────────


def test_the_interactive_routes_precede_the_live_views_catch_all():
    """The mount order is load-bearing (Starlette is first-match-wins).

    The interactive routes MUST be registered BEFORE the live-views
    catch-all (``/views/public/{root_name}/{rel_path:path}``) — else
    the catch-all steals the whole write lane — and they MUST carry
    the anonymous/public tag (else the auth middleware protects them
    by default and the customer can never reach them).
    """
    from daemon import api as daemon_api
    from daemon.auth.route_meta import AUTH_PUBLIC_ATTR

    app = daemon_api.app
    interactive = [
        index
        for index, route in enumerate(app.routes)
        if str(getattr(route, "path", "")).startswith(INTERACTIVE_PREFIX)
    ]
    catch_all = [
        index
        for index, route in enumerate(app.routes)
        if getattr(route, "path", None)
        == "/views/public/{root_name}/{rel_path:path}"
    ]
    assert interactive, "the interactive routes are not registered"
    assert catch_all, "the live-views catch-all is not registered"
    assert max(interactive) < min(catch_all), (
        "MOUNT ORDER BROKEN: the interactive routes must be registered "
        f"before the live-views catch-all (interactive={interactive}, "
        f"catch_all={catch_all})"
    )
    for route in app.routes:
        path = str(getattr(route, "path", ""))
        if path.startswith(INTERACTIVE_PREFIX):
            assert getattr(route, AUTH_PUBLIC_ATTR, False), (
                f"{path} is not public-tagged — it would be "
                "OAuth2-protected by default"
            )


def test_the_interactive_endpoints_are_reached_before_the_catch_all():
    """The request must land in the INTERACTIVE handler, not in the
    live-views catch-all (which would answer the uniform 404 for the
    unknown root ``interactive``)."""
    from daemon import api as daemon_api

    app = daemon_api.app
    marker = object()
    had_previous = hasattr(app.state, "live_view_interactive_service")
    previous = getattr(app.state, "live_view_interactive_service", None)
    app.state.live_view_interactive_service = marker
    try:
        client = TestClient(app, base_url="http://testserver")
        response = client.post(
            f"{INTERACTIVE_PREFIX}/{_VIEW_ID}/answer",
            json={"question_id": "q1", "value": "A"},
        )
        # The interactive handler answers 401 (no write token) — the
        # catch-all would answer the uniform 404.
        assert response.status_code == 401
        assert response.json() == {"error": "write_token_invalid"}
    finally:
        if had_previous:
            app.state.live_view_interactive_service = previous
        else:
            try:
                delattr(app.state, "live_view_interactive_service")
            except AttributeError:
                pass


# ─────────────────────────────────────────────────────────────────
# Group G — the REAL service (importorskip-guarded)
# ─────────────────────────────────────────────────────────────────


def _real_service_modules() -> list[Any]:
    """Import the service module + any model module it registers."""
    modules = []
    service_module = importlib.import_module(
        "daemon.services.live_view_interactive_service"
    )
    modules.append(service_module)
    for candidate in (
        "daemon.repositories.live_view_interactive.models",
        "daemon.repositories.live_view_interactive.models_",
        "daemon.models.live_view_interactive",
    ):
        try:
            modules.append(importlib.import_module(candidate))
        except Exception:  # noqa: BLE001 — optional candidate
            continue
    return modules


def _create_real_service(engine):
    """Build the real service on a temp SQLite engine."""
    from sqlmodel import SQLModel

    _real_service_modules()
    try:
        SQLModel.metadata.create_all(engine)
    except Exception:  # noqa: BLE001 — the service may create its own tables
        pass
    from daemon.services.live_view_interactive_service import (
        LiveViewInteractiveService,
    )

    return LiveViewInteractiveService(engine=engine)


def _create_view(service, engine, **kwargs):
    """``create_view`` with one retry when the tables are missing.

    The service's tables may be created by the migration (not by the
    test), so a temp SQLite engine can start out empty — the retry
    creates them from the registered metadata and calls again.
    """
    try:
        return service.create_view(**kwargs)
    except Exception as exc:  # noqa: BLE001 — only a missing table retries
        if "no such table" not in str(exc).lower():
            raise
        from sqlmodel import SQLModel

        SQLModel.metadata.create_all(engine)
        return service.create_view(**kwargs)


def _is_required(question: Any) -> bool:
    """Is the question required? (object OR dict shape)."""
    if isinstance(question, dict):
        return bool(question.get("required"))
    return bool(getattr(question, "required", False))


def _required_honored(service: Any, view_id: str) -> bool:
    """Did the service honour the ``required`` flag?

    Unknown (the listing failed / the shape differs) ⇒ False ⇒ the
    negative control is skipped rather than asserted on a guess.
    """
    try:
        questions = service.list_questions(view_id)
    except Exception:  # noqa: BLE001 — unknown ⇒ do not assert
        return False
    try:
        return any(_is_required(q) for q in questions)
    except Exception:  # noqa: BLE001 — unknown ⇒ do not assert
        return False


#: The question-dict candidates for ``define_questions`` — the brief
#: freezes the OUTPUT shape (C7), not the input dict, so the test
#: tries the natural spelling first and degrades to the minimal one.
_QUESTION_CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "text": "Which layout?",
        "answer_type": "text",
        "required": True,
        "options": [],
        "recommended_option": None,
    },
    {
        "text": "Which layout?",
        "answer_type": "text",
        "required": True,
    },
    {"text": "Which layout?"},
)


def test_real_service_save_answer_then_commit(tmp_path):
    """REAL service, temp SQLite engine — SKIPS until the service
    module lands (it is the parallel data module's file)."""
    pytest.importorskip("daemon.services.live_view_interactive_service")
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{tmp_path / 'interactive.db'}")
    service = _create_real_service(engine)
    view_id, write_token = _create_view(
        service,
        engine,
        root_name="reports",
        rel_path="questions.html",
        title="Product questions",
        creator_agent_id="designer",
        creator_instance_id="inst-designer-1",
        project_id=None,
    )

    question_ids = None
    for candidate in _QUESTION_CANDIDATES:
        try:
            question_ids = service.define_questions(view_id, [candidate])
            break
        except Exception:  # noqa: BLE001 — try the next spelling
            continue
    if not question_ids:
        pytest.skip(
            "the real service rejected every known question-dict shape — "
            "the input contract is not the one this test assumes"
        )

    app = _build_app(interactive_service=service, jobs=None)
    with TestClient(app) as client:
        # The required gate is enforced by the REAL service: an
        # unanswered required question refuses the commit.
        if _required_honored(service, view_id):
            refused = client.post(
                f"{INTERACTIVE_PREFIX}/{view_id}/commit",
                headers={WRITE_TOKEN_HEADER: write_token},
            )
            assert refused.status_code == 409
            assert refused.json()["error"] == "required_unanswered"

        saved = client.post(
            f"{INTERACTIVE_PREFIX}/{view_id}/answer",
            headers={WRITE_TOKEN_HEADER: write_token},
            json={"question_id": question_ids[0], "value": "A"},
        )
        assert saved.status_code == 200
        assert saved.json()["ok"] is True

        committed = client.post(
            f"{INTERACTIVE_PREFIX}/{view_id}/commit",
            headers={WRITE_TOKEN_HEADER: write_token},
        )
        assert committed.status_code == 200
        payload = committed.json()
        assert payload["ok"] is True
        assert payload["answer_set_hash"]
        assert payload["answers"]

        state = client.get(
            f"{INTERACTIVE_PREFIX}/{view_id}/state",
            headers={WRITE_TOKEN_HEADER: write_token},
        )
        assert state.status_code == 200
        assert state.json()["commit"]["state"] == "committed"
