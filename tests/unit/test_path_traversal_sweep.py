"""Regression: HTTP-reachable path traversal sweep (the SPA catch-all class).

The 2026-12-22 path-traversal sweep (module ``path-traversal-sweep``)
hunted the SPA catch-all defect class across the daemon: a
``<root> / <attacker-controlled>`` join feeding ``exists()`` / ``open()``
/ ``FileResponse`` / ``read_bytes()`` WITHOUT a containment check.

Two instances were found OUTSIDE ``daemon/api.py`` (Module 1 owns that
file) and are pinned here:

* ``daemon/routers/agents.py`` — ``DELETE /api/agents/{agent_id}``. The
  id came straight off the URL and was joined onto ``agents/`` with no
  guard at all, so ``agent_id=".."`` escaped the root and the ``_trash``
  move relocated an ARBITRARY directory into ``agents/_trash/``.
* ``daemon/tools/agent_mother.py`` — ``agent_read`` / ``agent_modify`` /
  ``agent_delete``. The same shape. The ``mother`` tool category is held
  by the privileged ``_mother`` agent, which has NO filesystem/bash
  tool, so the traversal was a real confinement gap for that lane.

The ASGI helper below reproduces the PRODUCTION condition exactly:
uvicorn percent-decodes the raw request path BEFORE routing, so
``%2e%2e`` reaches the route as ``..``. httpx (and therefore starlette's
``TestClient``) normalises dot segments while building the URL, so these
tests drive the ASGI app directly with the already-decoded path.
"""

from __future__ import annotations

import inspect
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

import pytest
from fastapi import FastAPI

import daemon.routers.agents as agents_router_module
import daemon.tools.agent_mother as mother_module
from daemon.tools.agent_mother import create_mother_tools


# ── the raw ASGI driver (uvicorn-shaped scope) ────────────────────────────


async def _asgi_request(app, method: str, raw_target: str) -> tuple[int, bytes]:
    """Drive ``app`` with a RAW ASGI scope — no URL normalisation.

    ``raw_target`` is the RAW request target as it arrives on the wire
    (e.g. ``/agents/%2e%2e``). It is percent-decoded HERE, exactly as
    uvicorn does before routing, so ``%2e%2e`` reaches the route as
    ``..`` — the production condition.
    """
    raw_bytes = raw_target.encode("utf-8")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": unquote(raw_target),
        "raw_path": raw_bytes,
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    status = 500
    chunks: list[bytes] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await app(scope, receive, send)
    return status, b"".join(chunks)


# ── fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def agents_tree(tmp_path):
    """A temp ``agents/`` tree: one live agent + the template.

    ``tmp_path`` plays the role of the install root, so ``tmp_path /
    "agents" / ".."`` is the install root itself — the directory the
    traversal used to relocate into ``agents/_trash/``.
    """
    agents_root = tmp_path / "agents"
    agents_root.mkdir()

    (agents_root / "_baby_template").mkdir()
    (agents_root / "_baby_template" / "soul.md").write_text("# template soul\n")

    live = agents_root / "sacrificial"
    live.mkdir()
    (live / "soul.md").write_text("# live soul\n")
    (live / "meta.json").write_text('{"id": "sacrificial"}\n')

    # A sibling of ``agents/`` — the directory a traversal would reach.
    (tmp_path / "precious").mkdir()
    (tmp_path / "precious" / "keep.txt").write_text("do not move me\n")

    with mock.patch.object(mother_module, "BASE_DIR", tmp_path), \
         mock.patch.object(agents_router_module, "BASE_DIR", tmp_path):
        yield {"root": agents_root, "live": live, "install_root": tmp_path}


@pytest.fixture
def router_app():
    """A bare app carrying ONLY the agents router (no auth surface)."""
    app = FastAPI()
    app.include_router(agents_router_module.router)
    return app


@pytest.fixture
def mother_tools():
    return create_mother_tools(manager=None, current_instance_id="inst-sweep")


# ── 1. the HTTP route: DELETE /api/agents/{agent_id} ─────────────────────


class TestDeleteAgentPathContainment:
    """``daemon/routers/agents.py`` — the id must stay INSIDE ``agents/``."""

    @pytest.mark.asyncio
    async def test_dotdot_agent_id_is_refused(self, router_app, agents_tree):
        """``agent_id=".."`` MUST NOT relocate the agents root's parent."""
        status, body = await _asgi_request(
            router_app, "DELETE", "/agents/.."
        )

        assert status == 400, body
        # The install root AND its siblings are untouched.
        assert agents_tree["install_root"].is_dir()
        assert (agents_tree["install_root"] / "precious" / "keep.txt").is_file()
        # Nothing was moved into the trash.
        trash = agents_tree["root"] / "_trash"
        assert not trash.exists() or list(trash.iterdir()) == []

    @pytest.mark.asyncio
    async def test_percent_encoded_dotdot_agent_id_is_refused(
        self, router_app, agents_tree
    ):
        """``%2e%2e`` is what the wire actually carries for ``..``."""
        status, body = await _asgi_request(
            router_app, "DELETE", "/agents/%2e%2e"
        )

        assert status == 400, body
        assert agents_tree["install_root"].is_dir()
        assert (agents_tree["install_root"] / "precious" / "keep.txt").is_file()

    @pytest.mark.asyncio
    async def test_dot_agent_id_is_refused(self, router_app, agents_tree):
        """``agent_id="."`` names the agents root itself — never deletable."""
        status, body = await _asgi_request(router_app, "DELETE", "/agents/.")

        assert status == 400, body
        assert agents_tree["root"].is_dir()
        assert agents_tree["live"].is_dir()

    @pytest.mark.asyncio
    async def test_legitimate_delete_still_works(self, router_app, agents_tree):
        """The guard is behaviour-preserving: a real agent still moves."""
        status, body = await _asgi_request(
            router_app, "DELETE", "/agents/sacrificial"
        )

        assert status == 200, body
        assert not agents_tree["live"].exists()
        trash = agents_tree["root"] / "_trash"
        assert trash.is_dir()
        trashed = list(trash.iterdir())
        assert len(trashed) == 1
        assert trashed[0].name.startswith("sacrificial_")

    @pytest.mark.asyncio
    async def test_missing_agent_still_404s(self, router_app, agents_tree):
        """The pre-existing not-found verdict is unchanged."""
        status, body = await _asgi_request(
            router_app, "DELETE", "/agents/ghost_agent"
        )

        assert status == 404, body

    @pytest.mark.asyncio
    async def test_internal_agent_still_400s(self, router_app, agents_tree):
        """The pre-existing internal-agent refusal is unchanged."""
        status, body = await _asgi_request(
            router_app, "DELETE", "/agents/_baby_template"
        )

        assert status == 400, body
        assert (agents_tree["root"] / "_baby_template").is_dir()


# ── 2. the mother tools: agent_read / agent_modify / agent_delete ─────────


class TestMotherToolsPathContainment:
    """``daemon/tools/agent_mother.py`` — same class, same fix."""

    @staticmethod
    async def _invoke(tool, payload):
        if getattr(tool, "coroutine", None) is not None:
            return await tool.ainvoke(payload)
        result = tool.invoke(payload)
        if inspect.isawaitable(result):
            result = await result
        return result

    @pytest.mark.asyncio
    async def test_agent_read_refuses_traversal(self, mother_tools, agents_tree):
        read = next(t for t in mother_tools if t.name == "agent_read")

        result = await self._invoke(read, {"agent_name": "..", "file": "soul.md"})

        assert result["success"] is False
        assert "Invalid agent name" in result["error"]
        # Nothing outside the agents root was read.
        assert not (agents_tree["install_root"] / "soul.md").exists()

    @pytest.mark.asyncio
    async def test_agent_modify_refuses_traversal(self, mother_tools, agents_tree):
        modify = next(t for t in mother_tools if t.name == "agent_modify")

        result = await self._invoke(
            modify,
            {"agent_name": "..", "file": "soul.md", "content": "pwned\n"},
        )

        assert result["success"] is False
        assert "Invalid agent name" in result["error"]
        assert not (agents_tree["install_root"] / "soul.md").exists()

    @pytest.mark.asyncio
    async def test_agent_delete_refuses_traversal(self, mother_tools, agents_tree):
        delete = next(t for t in mother_tools if t.name == "agent_delete")

        result = await self._invoke(
            delete, {"agent_name": "..", "confirm": True}
        )

        assert result["success"] is False
        assert "Invalid agent name" in result["error"]
        # The install root and its siblings are untouched.
        assert agents_tree["install_root"].is_dir()
        assert (agents_tree["install_root"] / "precious" / "keep.txt").is_file()

    @pytest.mark.asyncio
    async def test_agent_read_still_reads_a_real_agent(
        self, mother_tools, agents_tree
    ):
        """The guard is behaviour-preserving for a legitimate agent."""
        read = next(t for t in mother_tools if t.name == "agent_read")

        result = await self._invoke(
            read, {"agent_name": "sacrificial", "file": "soul.md"}
        )

        assert result["success"] is True, result
        assert result["content"] == "# live soul\n"

    @pytest.mark.asyncio
    async def test_agent_delete_still_moves_a_real_agent(
        self, mother_tools, agents_tree
    ):
        """The guard is behaviour-preserving for a legitimate agent."""
        delete = next(t for t in mother_tools if t.name == "agent_delete")

        result = await self._invoke(
            delete, {"agent_name": "sacrificial", "confirm": True}
        )

        assert result["success"] is True, result
        assert not agents_tree["live"].exists()
        assert (agents_tree["root"] / "_trash").is_dir()


# ── 3. the guard helpers themselves ──────────────────────────────────────


class TestGuardHelpers:
    """The shape filter + containment check, exercised directly."""

    @pytest.mark.parametrize(
        "agent_id",
        ["..", ".", "", "a/b", "a\\b", "../x", "x/..", "a\x00b", "a\nb"],
    )
    def test_unsafe_ids_are_rejected(self, agent_id):
        assert agents_router_module._agent_id_is_safe(agent_id) is False
        assert mother_module._agent_name_is_safe(agent_id) is False

    @pytest.mark.parametrize(
        "agent_id",
        ["developer", "sonic-coder", "_mother", "approver[v2]", "a..b", "a.b"],
    )
    def test_ordinary_ids_are_accepted(self, agent_id):
        assert agents_router_module._agent_id_is_safe(agent_id) is True
        assert mother_module._agent_name_is_safe(agent_id) is True

    def test_resolve_agent_dir_rejects_the_parent(self, agents_tree):
        resolved, err = mother_module._resolve_agent_dir("..")
        assert resolved is None
        assert err is not None

    def test_resolve_agent_dir_returns_a_child(self, agents_tree):
        resolved, err = mother_module._resolve_agent_dir("sacrificial")
        assert err is None
        assert resolved == agents_tree["root"] / "sacrificial"

    def test_resolve_agent_dir_rejects_a_symlinked_escape(self, agents_tree, tmp_path):
        """A symlink INSIDE the root cannot be used to escape it either."""
        outside = tmp_path / "outside"
        outside.mkdir()
        (agents_tree["root"] / "escape").symlink_to(outside, target_is_directory=True)

        resolved, err = mother_module._resolve_agent_dir("escape")
        assert resolved is None
        assert err is not None
