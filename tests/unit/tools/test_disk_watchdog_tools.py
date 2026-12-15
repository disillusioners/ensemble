"""The disk-watchdog agent tools — unit tests with FAKE services.

``daemon/tools/disk_watchdog.py`` is tested against a FAKE
``daemon.services.disk_watchdog`` module injected into ``sys.modules``
(the real module is owned by the core-service lane and MUST NOT be a
dependency of these tests — the lazy import inside each tool body
resolves whatever sits in ``sys.modules`` at CALL time). Pinned:

* the three tools exist with the right names and never raise;
* the not-armed envelope — a ``None`` service OR an import failure at
  call time returns the JSON error dict (``{"armed": False, ...}``),
  never a crash;
* the pass-through contract — ``watch`` → ``set_watch(instance_id,
  active)``, ``run_now`` → ``run_now(reason=..., requester_instance_id=...,
  requester_agent_id=...)``, ``status`` → ``status()``;
* the ari-only runtime gate on ``disk_watchdog_run_now`` (notify-user
  layer-3 precedent) — a non-ari caller gets a loud REFUSED dict and
  the service is NEVER called;
* the AUTHORISER RULE (Emperor ruling addendum, K4(a)): the tool text
  states that the daemon evaluator is the ONLY authoriser of a reclaim
  dispatch and that the CLI detector is SUPPRESS-ONLY.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from daemon.tools.disk_watchdog import (
    DISK_WATCHDOG_RUN_NOW_AGENTS,
    create_disk_watchdog_tools,
)

CALLER_INSTANCE = "inst-watcher-1"


class _FakeService:
    """The fake DiskWatchdogService — the SAME shape as the contract."""

    def __init__(self) -> None:
        self.set_watch = MagicMock(
            return_value={"watching": True, "instance_id": CALLER_INSTANCE}
        )
        self.run_now = AsyncMock(return_value={"requested": True, "verdict": "evaluator"})
        self.status = MagicMock(return_value={"verdict": "green", "samples": 3})

    def assert_run_now_kwargs(
        self, reason: str, requester_instance_id: str, requester_agent_id: str
    ) -> None:
        self.run_now.assert_awaited_once_with(
            reason=reason,
            requester_instance_id=requester_instance_id,
            requester_agent_id=requester_agent_id,
        )


@pytest.fixture
def tools():
    return {t.name: t for t in create_disk_watchdog_tools(
        current_instance_id=CALLER_INSTANCE,
        agent_id="ari",
    )}


@pytest.fixture
def fake_module(monkeypatch):
    """A fake ``daemon.services.disk_watchdog`` module in sys.modules —
    the tools' lazy import resolves THIS, never a real module."""
    service = _FakeService()
    module = types.ModuleType("daemon.services.disk_watchdog")
    module.get_disk_watchdog = MagicMock(return_value=service)
    monkeypatch.setitem(sys.modules, "daemon.services.disk_watchdog", module)
    return module, service


# ---------------------------------------------------------------------------
# presence + names
# ---------------------------------------------------------------------------


class TestToolPresence:
    def test_three_tools_with_the_pinned_names(self, tools) -> None:
        assert set(tools) == {
            "disk_watchdog_status",
            "disk_watchdog_watch",
            "disk_watchdog_run_now",
        }

    def test_run_now_gate_population(self) -> None:
        assert DISK_WATCHDOG_RUN_NOW_AGENTS == frozenset({"ari"})


# ---------------------------------------------------------------------------
# not-armed envelope (None service / import failure)
# ---------------------------------------------------------------------------


class TestNotArmedEnvelope:
    @pytest.mark.asyncio
    async def test_none_service_is_not_armed_dict_for_every_tool(
        self, tools, monkeypatch
    ) -> None:
        module = types.ModuleType("daemon.services.disk_watchdog")
        module.get_disk_watchdog = MagicMock(return_value=None)
        monkeypatch.setitem(sys.modules, "daemon.services.disk_watchdog", module)
        for name in (
            "disk_watchdog_status",
            "disk_watchdog_watch",
            "disk_watchdog_run_now",
        ):
            kwargs = {"reason": "r"} if name == "disk_watchdog_run_now" else {}
            result = await tools[name].coroutine(**kwargs)
            assert isinstance(result, dict), f"{name}: {result!r}"
            assert result["armed"] is False
            assert "error" in result
            assert "not armed" in result["error"]

    @pytest.mark.asyncio
    async def test_import_failure_is_not_armed_never_crash(
        self, tools, monkeypatch
    ) -> None:
        module = types.ModuleType("daemon.services.disk_watchdog")

        def _boom():
            raise ImportError("no such module (core-service lane absent)")

        module.get_disk_watchdog = _boom
        monkeypatch.setitem(sys.modules, "daemon.services.disk_watchdog", module)
        result = await tools["disk_watchdog_status"].coroutine()
        assert isinstance(result, dict)
        assert result["armed"] is False
        assert "error" in result

    @pytest.mark.asyncio
    async def test_absent_module_is_not_armed_never_crash(self, tools, monkeypatch) -> None:
        """NO module in sys.modules at all (the real one not yet landed)
        — the lazy import raises and the tool MUST contain it."""
        monkeypatch.setitem(
            sys.modules, "daemon.services.disk_watchdog", None
        )  # None in sys.modules = a known-absent module → ImportError
        result = await tools["disk_watchdog_status"].coroutine()
        assert isinstance(result, dict)
        assert result["armed"] is False


# ---------------------------------------------------------------------------
# pass-through contract (fake service)
# ---------------------------------------------------------------------------


class TestPassThrough:
    @pytest.mark.asyncio
    async def test_watch_subscribes_this_instance(self, tools, fake_module) -> None:
        _module, service = fake_module
        result = await tools["disk_watchdog_watch"].coroutine(active=True)
        service.set_watch.assert_called_once_with(CALLER_INSTANCE, True)
        assert result == {"watching": True, "instance_id": CALLER_INSTANCE}

    @pytest.mark.asyncio
    async def test_watch_unsubscribes(self, tools, fake_module) -> None:
        _module, service = fake_module
        await tools["disk_watchdog_watch"].coroutine(active=False)
        service.set_watch.assert_called_once_with(CALLER_INSTANCE, False)

    @pytest.mark.asyncio
    async def test_run_now_delegates_with_caller_identity(
        self, tools, fake_module
    ) -> None:
        _module, service = fake_module
        result = await tools["disk_watchdog_run_now"].coroutine(reason="smoke check")
        service.assert_run_now_kwargs(
            reason="smoke check",
            requester_instance_id=CALLER_INSTANCE,
            requester_agent_id="ari",
        )
        assert result == {"requested": True, "verdict": "evaluator"}

    @pytest.mark.asyncio
    async def test_status_is_read_only_passthrough(self, tools, fake_module) -> None:
        _module, service = fake_module
        result = await tools["disk_watchdog_status"].coroutine()
        service.status.assert_called_once_with()
        assert result == {"verdict": "green", "samples": 3}
        service.run_now.assert_not_awaited()
        service.set_watch.assert_not_called()


# ---------------------------------------------------------------------------
# the ari-only runtime gate on run_now
# ---------------------------------------------------------------------------


class TestRunNowAriGate:
    @pytest.mark.asyncio
    async def test_non_ari_caller_is_refused_and_service_untouched(
        self, fake_module
    ) -> None:
        worker_tools = {
            t.name: t
            for t in create_disk_watchdog_tools(
                current_instance_id="inst-worker-9", agent_id="worker"
            )
        }
        _module, service = fake_module
        result = await worker_tools["disk_watchdog_run_now"].coroutine(reason="r")
        assert isinstance(result, dict)
        assert result.get("error", "").startswith("REFUSED")
        assert "ari-only" in result["error"]
        # The service was NEVER reached by the refused caller.
        service.run_now.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_empty_agent_id_is_refused(self, fake_module) -> None:
        anon_tools = {
            t.name: t
            for t in create_disk_watchdog_tools(current_instance_id="inst-x", agent_id="")
        }
        _module, service = fake_module
        result = await anon_tools["disk_watchdog_run_now"].coroutine(reason="r")
        assert isinstance(result, dict)
        assert result.get("error", "").startswith("REFUSED")
        service.run_now.assert_not_awaited()


# ---------------------------------------------------------------------------
# the authoriser rule is STATED (Emperor ruling addendum, K4(a))
# ---------------------------------------------------------------------------


class TestAuthoriserRulePinned:
    def _module_source(self) -> str:
        import inspect

        import daemon.tools.disk_watchdog as mod

        return inspect.getsource(mod)

    def test_module_states_the_daemon_evaluator_is_the_only_authoriser(self) -> None:
        src = self._module_source()
        assert "ONLY AUTHORISER" in src
        assert "daemon evaluator" in src
        assert "SUPPRESS-ONLY" in src
        assert "disk_inflight_detector" in src, (
            "the module must NAME the CLI detector it must never invoke"
        )

    def test_run_now_docstring_states_the_rule(self) -> None:
        tools = {t.name: t for t in create_disk_watchdog_tools(agent_id="ari")}
        doc = tools["disk_watchdog_run_now"].description or ""
        assert "daemon evaluator" in doc
        assert "only authoriser" in doc
        assert "suppress-only" in doc

    def test_no_subprocess_surface_in_the_module(self) -> None:
        """The authoriser rule is STRUCTURAL: the tools module carries
        NO executable surface — no subprocess import, no Popen /
        os.system / run call (the docstring may NAME the prohibition;
        the AST must not carry the capability)."""
        import ast
        import inspect

        import daemon.tools.disk_watchdog as mod

        tree = ast.parse(inspect.getsource(mod))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "subprocess", (
                        "the tools module must never import subprocess"
                    )
            elif isinstance(node, ast.ImportFrom):
                if (node.module or "") == "subprocess":
                    pytest.fail("the tools module must never import subprocess")
            elif isinstance(node, ast.Call):
                fn = node.func
                name = getattr(fn, "attr", getattr(fn, "id", ""))
                assert name not in {"Popen", "system", "run"}, (
                    f"the tools module must never call {name!r} — the CLI "
                    "detector is suppress-only and must not appear in any "
                    "authorisation path"
                )
