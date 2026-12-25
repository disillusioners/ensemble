"""Pins for the mechanical "expert team is manual-only" fence.

THE CONTRACT
------------
Dispatching the expert root (agent id ``leader``) requires a LIVE
user-origin window on the CALLING instance. A dispatch without one is
REFUSED, and the refusal carries the literal token
``expert-team-user-only``.

The refusal is produced by the ACTION's OWN implementation path
(``spawn_instance`` / ``send_message`` in ``daemon/tools/instance.py``,
``job_create`` / ``job_continue`` in ``daemon/tools/job_queue.py``) —
never by a prompt and never by an outer wrapper.

THE PINS (the brief's nine)
---------------------------
1. non-user ``spawn_instance("leader")`` → refusal carrying the token
2. a live DIRECT user-origin window → allowed
3. a live INHERITED user-origin window → allowed
4. ``job_create("leader")`` → refusal with no window, allowed with one
5. ``job_continue`` onto a leader job → refusal with no window
6. ``send_message`` to a leader instance → refusal with no window
7. the override OFF → a non-user dispatch is allowed again
8. NEGATIVE: a non-user dispatch of ``developer`` / ``sonic-coder`` is
   NOT refused (the fence touches the expert root only)
9. the refusal comes from the ACTION path itself (the raw tool
   coroutine returns it; the fence predicate is consulted from inside
   the action body; the token appears in NO prompt artifact)

Run:
    PYTHONPATH=$PWD python -m pytest tests/unit/test_expert_team_fence.py -v
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from daemon.services.expert_team_fence import (
    EXPERT_TEAM_AGENT_ID,
    EXPERT_TEAM_FENCE_ENV_VAR,
    EXPERT_TEAM_FENCE_KEY,
    EXPERT_TEAM_REFUSAL_TOKEN,
    ExpertTeamFenceRefusal,
    canonical_expert_agent_id,
    evaluate_expert_team_dispatch,
    expert_team_fence_enabled,
)


# ─────────────────────────────────────────────────────────────────────────────
# Constants / helpers
# ─────────────────────────────────────────────────────────────────────────────

CALLER_INSTANCE_ID = "caller-instance-001"
CALLER_AGENT_ID = "developer"
LEADER_INSTANCE_ID = "leader-instance-001"

REPO_ROOT = Path(__file__).resolve().parents[2]
INSTANCE_PY = REPO_ROOT / "daemon" / "tools" / "instance.py"
JOB_QUEUE_PY = REPO_ROOT / "daemon" / "tools" / "job_queue.py"
FENCE_PY = REPO_ROOT / "daemon" / "services" / "expert_team_fence.py"


def _iso(dt: datetime) -> str:
    """The house ISO spelling (``parse_iso_utc``'s format)."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _direct_windows(instance_id: str) -> dict:
    """A LIVE DIRECT user-origin window (minted on this instance)."""
    now = datetime.now(tz=timezone.utc)
    return {
        instance_id: {
            "source": "api",
            "message_id": "msg-direct-1",
            "stamped_at": _iso(now),
            "expires_at": _iso(now + timedelta(minutes=30)),
        }
    }


def _inherited_windows(instance_id: str) -> dict:
    """A LIVE INHERITED user-origin window (the house delegation lane)."""
    now = datetime.now(tz=timezone.utc)
    return {
        instance_id: {
            "root_source": "api",
            "root_message_id": "msg-root-1",
            "root_stamped_at": _iso(now),
            "depth": 1,
            "expires_at": _iso(now + timedelta(minutes=30)),
        }
    }


def _expired_windows(instance_id: str) -> dict:
    """An EXPIRED direct window — fail-closed, so it must NOT authorize."""
    now = datetime.now(tz=timezone.utc)
    return {
        instance_id: {
            "source": "api",
            "message_id": "msg-expired-1",
            "stamped_at": _iso(now - timedelta(hours=2)),
            "expires_at": _iso(now - timedelta(hours=1)),
        }
    }


def _make_manager(
    *,
    direct: bool = False,
    inherited: bool = False,
    expired: bool = False,
    fence_enabled: bool | None = None,
) -> MagicMock:
    """The manager double the fence reads.

    * ``direct`` / ``inherited`` / ``expired`` shape the provenance
      stores (the house SSOT reads exactly these two dicts).
    * ``fence_enabled`` seeds the managed override (the DB tier). When
      it is ``None`` there is NO override row and the fence is ARMED by
      its default.
    """
    manager = MagicMock()
    manager._user_origin_windows = (
        _direct_windows(CALLER_INSTANCE_ID)
        if direct
        else (_expired_windows(CALLER_INSTANCE_ID) if expired else {})
    )
    manager._inherited_provenance_windows = (
        _inherited_windows(CALLER_INSTANCE_ID) if inherited else {}
    )
    # No settings service by default → the override read falls through to
    # the env tier and then to the registry default (ARMED).
    manager._settings_service = None
    if fence_enabled is not None:
        svc = MagicMock()
        svc.get_overrides.return_value = {EXPERT_TEAM_FENCE_KEY: fence_enabled}
        manager._settings_service = svc
    return manager


@pytest.fixture(autouse=True)
def _clean_fence_env(monkeypatch):
    """The env tier must not leak into the pins."""
    monkeypatch.delenv(EXPERT_TEAM_FENCE_ENV_VAR, raising=False)


def _fake_registry() -> MagicMock:
    """A registry stub whose ``resolve_pure_id`` maps a name to itself."""
    fake = MagicMock()
    fake.get_version.return_value = MagicMock()
    fake.resolve_to_id.side_effect = lambda x: x
    fake.resolve_pure_id.side_effect = lambda x: x
    return fake


def _get_instance_tool(
    manager: MagicMock, name: str, *, caller_instance_id: str = CALLER_INSTANCE_ID
):
    """Build the instance tools and return the named one."""
    from daemon.tools.instance import create_instance_tools
    from tests.helpers.send_message_fixtures import patch_heavy_helpers

    patches = patch_heavy_helpers()
    for p in patches:
        p.start()
    try:
        tools = create_instance_tools(
            manager, caller_instance_id, agent_id=CALLER_AGENT_ID
        )
    finally:
        for p in reversed(patches):
            p.stop()

    for t in tools:
        if getattr(t, "name", None) == name:
            return t
    raise RuntimeError(
        f"{name} tool not found in create_instance_tools output; got "
        f"{[getattr(t, 'name', None) for t in tools]}"
    )


def _spawn_manager() -> MagicMock:
    """The spawn-side manager double (the shared house fixture).

    The fixture's DEFAULT allow-list is used — it carries ``vision``,
    which the ``compare_images`` facade hard-requires.
    """
    from tests.helpers.send_message_fixtures import make_spawn_manager

    return make_spawn_manager()


def _send_manager(*, target_agent_id: str = EXPERT_TEAM_AGENT_ID) -> MagicMock:
    """The send-side manager double — the target's agent id is what the
    fence keys on (the target instance's ``agent_id``)."""
    from tests.helpers.send_message_fixtures import make_send_message_manager

    manager = make_send_message_manager(status="terminated")
    manager.get_instance_info = MagicMock(
        return_value={"status": "terminated", "agent_id": target_agent_id}
    )
    return manager


# ─────────────────────────────────────────────────────────────────────────────
# The fence module's own surface
# ─────────────────────────────────────────────────────────────────────────────


class TestFenceModuleSurface:
    """The constants + the canonicalization are part of the contract."""

    def test_token_is_the_literal_the_brief_names(self):
        assert EXPERT_TEAM_REFUSAL_TOKEN == "expert-team-user-only"
        assert EXPERT_TEAM_AGENT_ID == "leader"
        assert EXPERT_TEAM_FENCE_KEY == "expert_team_fence_enabled"
        assert EXPERT_TEAM_FENCE_ENV_VAR == "EXPERT_TEAM_FENCE_ENABLED"

    def test_canonicalization_fences_the_expert_root_only(self):
        assert canonical_expert_agent_id("leader") == "leader"
        assert canonical_expert_team_id_or_none("developer") is None
        assert canonical_expert_team_id_or_none("sonic-coder") is None
        assert canonical_expert_team_id_or_none("") is None
        assert canonical_expert_team_id_or_none(None) is None

    def test_default_is_armed(self):
        """The ABSENCE of the key means the fence is ARMED."""
        manager = _make_manager()
        assert expert_team_fence_enabled(manager) is True

    def test_read_failure_fails_closed_to_armed(self):
        """A broken settings read must never re-open the expert team."""
        manager = _make_manager()
        svc = MagicMock()
        svc.get_overrides.side_effect = RuntimeError("db down")
        manager._settings_service = svc
        assert expert_team_fence_enabled(manager) is True

    def test_env_tier_disarms(self):
        """The env tier is the fallback when there is no DB row."""
        manager = _make_manager()
        import os

        os.environ[EXPERT_TEAM_FENCE_ENV_VAR] = "false"
        try:
            assert expert_team_fence_enabled(manager) is False
        finally:
            del os.environ[EXPERT_TEAM_FENCE_ENV_VAR]

    def test_db_row_wins_over_env(self):
        manager = _make_manager(fence_enabled=True)
        import os

        os.environ[EXPERT_TEAM_FENCE_ENV_VAR] = "false"
        try:
            assert expert_team_fence_enabled(manager) is True
        finally:
            del os.environ[EXPERT_TEAM_FENCE_ENV_VAR]

    def test_empty_caller_instance_refuses(self):
        """A missing/empty caller instance ⇒ no window ⇒ REFUSE."""
        manager = _make_manager(direct=True)
        refusal = evaluate_expert_team_dispatch(
            manager,
            target_agent_id="leader",
            caller_agent_id=CALLER_AGENT_ID,
            caller_instance_id="",
            action="unit",
        )
        assert refusal is not None
        assert refusal.token == EXPERT_TEAM_REFUSAL_TOKEN
        assert refusal.provenance_class == "none"

    def test_expired_window_refuses(self):
        """An EXPIRED window is not a live window (fail-closed)."""
        manager = _make_manager(expired=True)
        refusal = evaluate_expert_team_dispatch(
            manager,
            target_agent_id="leader",
            caller_agent_id=CALLER_AGENT_ID,
            caller_instance_id=CALLER_INSTANCE_ID,
            action="unit",
        )
        assert refusal is not None

    def test_non_expert_target_is_never_refused(self):
        """The NEGATIVE lane — the fence does not touch other agents."""
        manager = _make_manager()
        for target in ("developer", "sonic-coder", "project-manager", "worker"):
            assert (
                evaluate_expert_team_dispatch(
                    manager,
                    target_agent_id=target,
                    caller_agent_id=CALLER_AGENT_ID,
                    caller_instance_id=CALLER_INSTANCE_ID,
                    action="unit",
                )
                is None
            )


def canonical_expert_team_id_or_none(agent_id):
    """Thin wrapper — keeps the assertions above readable."""
    return canonical_expert_agent_id(agent_id)


# ─────────────────────────────────────────────────────────────────────────────
# Pin 1 / 2 / 3 — spawn_instance
# ─────────────────────────────────────────────────────────────────────────────


class TestSpawnInstanceFence:
    """Seam 1 — ``spawn_instance`` (``daemon/tools/instance.py``)."""

    @pytest.mark.asyncio
    async def test_pin1_non_user_spawn_of_leader_is_refused(self):
        """Pin 1: a non-user ``spawn_instance("leader")`` returns a refusal
        carrying the literal token."""
        manager = _spawn_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        spawn_tool = _get_instance_tool(manager, "spawn_instance")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            with patch("daemon.registry.get_registry", return_value=_fake_registry()):
                result = await spawn_tool.coroutine(agent_id="leader")

        assert isinstance(result, str), f"expected a string refusal, got {result!r}"
        assert EXPERT_TEAM_REFUSAL_TOKEN in result, (
            f"the refusal must carry the literal token; got: {result!r}"
        )
        # The spawn itself never happened.
        manager.spawn_instance.assert_not_called()

    @pytest.mark.asyncio
    async def test_pin2_live_direct_window_allows_the_spawn(self):
        """Pin 2: a live DIRECT user-origin window authorizes the spawn."""
        manager = _spawn_manager()
        manager._user_origin_windows = _direct_windows(CALLER_INSTANCE_ID)
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        spawn_tool = _get_instance_tool(manager, "spawn_instance")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            with patch("daemon.registry.get_registry", return_value=_fake_registry()):
                result = await spawn_tool.coroutine(agent_id="leader")

        assert EXPERT_TEAM_REFUSAL_TOKEN not in str(result), (
            f"a live DIRECT window must allow the spawn; got: {result!r}"
        )
        assert manager.spawn_instance.called, (
            "the spawn must have reached the facade under a live DIRECT window"
        )

    @pytest.mark.asyncio
    async def test_pin3_live_inherited_window_allows_the_spawn(self):
        """Pin 3: a live INHERITED user-origin window (the house
        delegation lane) authorizes the spawn."""
        manager = _spawn_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = _inherited_windows(CALLER_INSTANCE_ID)
        manager._settings_service = None
        spawn_tool = _get_instance_tool(manager, "spawn_instance")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            with patch("daemon.registry.get_registry", return_value=_fake_registry()):
                result = await spawn_tool.coroutine(agent_id="leader")

        assert EXPERT_TEAM_REFUSAL_TOKEN not in str(result), (
            f"a live INHERITED window must allow the spawn; got: {result!r}"
        )
        assert manager.spawn_instance.called, (
            "the spawn must have reached the facade under a live INHERITED window"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Pin 4 — job_create
# ─────────────────────────────────────────────────────────────────────────────


def _job_tools(manager: MagicMock, *, record: object | None = None):
    """Build the job tools with just enough plumbing for the fence."""
    from daemon.tools.job_queue import create_job_tools

    job_service = MagicMock()
    job_service.enqueue = AsyncMock(
        return_value=SimpleNamespace(
            job_id="job-1",
            instance_id=None,
            to_dict=lambda: {"job_id": "job-1"},
        )
    )
    job_service.get_work = AsyncMock(return_value=record)
    job_service.get_job = AsyncMock(
        return_value=SimpleNamespace(deleted_at=None, job_type="task")
    )

    tools = create_job_tools(
        job_service=job_service,
        queue_mgmt_service=MagicMock(),
        dead_letter_service=MagicMock(),
        current_instance_id=CALLER_INSTANCE_ID,
        agent_id=CALLER_AGENT_ID,
        manager=manager,
    )
    return {t.name: t for t in tools}, job_service


class TestJobCreateFence:
    """Seam 3 — ``job_create`` (``daemon/tools/job_queue.py``)."""

    @pytest.mark.asyncio
    async def test_pin4_no_window_refuses(self):
        """Pin 4a: ``job_create("leader")`` with NO window is refused."""
        manager = _make_manager()
        tools, job_service = _job_tools(manager)

        result = await tools["job_create"].coroutine(
            agent_id="leader", message="do the thing"
        )

        assert isinstance(result, dict), f"expected a dict refusal, got {result!r}"
        assert result.get("reason") == EXPERT_TEAM_REFUSAL_TOKEN, (
            f"the refusal must carry the literal token as ``reason``; got: {result!r}"
        )
        assert EXPERT_TEAM_REFUSAL_TOKEN in str(result.get("error", ""))
        job_service.enqueue.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_pin4_window_allows(self):
        """Pin 4b: ``job_create("leader")`` with a LIVE window is allowed."""
        manager = _make_manager(direct=True)
        tools, job_service = _job_tools(manager)

        result = await tools["job_create"].coroutine(
            agent_id="leader", message="do the thing"
        )

        assert not (
            isinstance(result, dict) and result.get("reason") == EXPERT_TEAM_REFUSAL_TOKEN
        ), f"a live window must allow the job_create; got: {result!r}"
        job_service.enqueue.assert_awaited()

    @pytest.mark.asyncio
    async def test_pin8_non_expert_job_create_is_not_refused(self):
        """Pin 8 (NEGATIVE): a non-user ``job_create("developer")`` is NOT
        refused — the fence keys on the expert root only."""
        manager = _make_manager()
        tools, job_service = _job_tools(manager)

        result = await tools["job_create"].coroutine(
            agent_id="developer", message="do the thing"
        )

        assert not (
            isinstance(result, dict) and result.get("reason") == EXPERT_TEAM_REFUSAL_TOKEN
        ), f"a non-expert dispatch must never be refused; got: {result!r}"
        job_service.enqueue.assert_awaited()


# ─────────────────────────────────────────────────────────────────────────────
# Pin 5 — job_continue
# ─────────────────────────────────────────────────────────────────────────────


class TestJobContinueFence:
    """Seam 4 — ``job_continue`` (``daemon/tools/job_queue.py``)."""

    @staticmethod
    def _leader_record():
        return SimpleNamespace(
            kind="job",
            status="completed",
            job_type="task",
            work_id="work-1",
            instance_id=LEADER_INSTANCE_ID,
        )

    @pytest.mark.asyncio
    async def test_pin5_continue_onto_a_leader_job_is_refused(self):
        """Pin 5: continuing a job whose instance is the expert root is
        refused without a live user-origin window."""
        manager = _make_manager()
        manager._instance_repository = MagicMock()
        manager._instance_repository.get.return_value = SimpleNamespace(
            agent_id=EXPERT_TEAM_AGENT_ID,
            status="completed",
        )
        tools, job_service = _job_tools(
            manager, record=self._leader_record()
        )

        result = await tools["job_continue"].coroutine(
            old_job_id="work-1", message="keep going"
        )

        assert isinstance(result, dict), f"expected a dict refusal, got {result!r}"
        assert result.get("reason") == EXPERT_TEAM_REFUSAL_TOKEN, (
            f"the refusal must carry the literal token as ``reason``; got: {result!r}"
        )
        assert EXPERT_TEAM_REFUSAL_TOKEN in str(result.get("error", ""))

    @pytest.mark.asyncio
    async def test_pin5_continue_onto_a_non_expert_job_is_not_refused(self):
        """Pin 8 (NEGATIVE): continuing a NON-expert job is untouched."""
        manager = _make_manager()
        manager._instance_repository = MagicMock()
        manager._instance_repository.get.return_value = SimpleNamespace(
            agent_id="developer",
            status="completed",
        )
        record = self._leader_record()
        record.instance_id = "developer-instance-001"
        tools, _job_service = _job_tools(manager, record=record)

        result = await tools["job_continue"].coroutine(
            old_job_id="work-1", message="keep going"
        )

        assert not (
            isinstance(result, dict) and result.get("reason") == EXPERT_TEAM_REFUSAL_TOKEN
        ), f"a non-expert continue must never be refused; got: {result!r}"


# ─────────────────────────────────────────────────────────────────────────────
# Pin 6 — send_message
# ─────────────────────────────────────────────────────────────────────────────


class TestSendMessageFence:
    """Seam 2 — ``send_message`` (``daemon/tools/instance.py``)."""

    @pytest.mark.asyncio
    async def test_pin6_send_to_a_leader_instance_is_refused(self):
        """Pin 6: a ``send_message`` to a leader instance with NO window is
        refused (the revive path included — the fence covers the whole
        action)."""
        manager = _send_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        send_tool = _get_instance_tool(manager, "send_message")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            result = await send_tool.coroutine(LEADER_INSTANCE_ID, "hello")

        assert isinstance(result, str), f"expected a string refusal, got {result!r}"
        assert EXPERT_TEAM_REFUSAL_TOKEN in result, (
            f"the refusal must carry the literal token; got: {result!r}"
        )
        manager.enqueue_message.assert_not_awaited()
        manager.set_injection.assert_not_called()

    @pytest.mark.asyncio
    async def test_pin6_send_with_a_live_window_is_allowed(self):
        """A live user-origin window allows the send."""
        manager = _send_manager()
        manager._user_origin_windows = _direct_windows(CALLER_INSTANCE_ID)
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        send_tool = _get_instance_tool(manager, "send_message")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            result = await send_tool.coroutine(LEADER_INSTANCE_ID, "hello")

        assert EXPERT_TEAM_REFUSAL_TOKEN not in str(result), (
            f"a live window must allow the send; got: {result!r}"
        )

    @pytest.mark.asyncio
    async def test_pin8_send_to_a_non_expert_is_not_refused(self):
        """Pin 8 (NEGATIVE): a send to a non-expert instance is untouched."""
        manager = _send_manager(target_agent_id="developer")
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        send_tool = _get_instance_tool(manager, "send_message")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            result = await send_tool.coroutine("developer-instance-001", "hello")

        assert EXPERT_TEAM_REFUSAL_TOKEN not in str(result), (
            f"a non-expert send must never be refused; got: {result!r}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Pin 7 — the override
# ─────────────────────────────────────────────────────────────────────────────


class TestOverride:
    """The managed override — the Emperor's re-open."""

    @pytest.mark.asyncio
    async def test_pin7_override_off_allows_a_non_user_dispatch(self):
        """Pin 7: with the override OFF, a non-user dispatch of the
        expert root is allowed again."""
        manager = _spawn_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        svc = MagicMock()
        svc.get_overrides.return_value = {EXPERT_TEAM_FENCE_KEY: False}
        manager._settings_service = svc
        spawn_tool = _get_instance_tool(manager, "spawn_instance")

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            with patch("daemon.registry.get_registry", return_value=_fake_registry()):
                result = await spawn_tool.coroutine(agent_id="leader")

        assert EXPERT_TEAM_REFUSAL_TOKEN not in str(result), (
            f"the override must re-open the dispatch; got: {result!r}"
        )
        assert manager.spawn_instance.called

    @pytest.mark.asyncio
    async def test_pin7_override_allow_is_audited(self, caplog):
        """The override-driven ALLOW is logged (never silent)."""
        manager = _spawn_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        svc = MagicMock()
        svc.get_overrides.return_value = {EXPERT_TEAM_FENCE_KEY: False}
        manager._settings_service = svc
        spawn_tool = _get_instance_tool(manager, "spawn_instance")

        with caplog.at_level(
            logging.WARNING, logger="daemon.services.expert_team_fence"
        ):
            with patch(
                "daemon.tools.instance._check_team_membership",
                return_value=None,
            ):
                with patch(
                    "daemon.registry.get_registry", return_value=_fake_registry()
                ):
                    await spawn_tool.coroutine(agent_id="leader")

        lines = [rec.getMessage() for rec in caplog.records]
        assert any("ALLOWED BY OVERRIDE" in line for line in lines), (
            f"the override-driven allow must be audited; logs: {lines!r}"
        )
        allow_line = next(line for line in lines if "ALLOWED BY OVERRIDE" in line)
        assert EXPERT_TEAM_REFUSAL_TOKEN in allow_line
        assert CALLER_AGENT_ID in allow_line
        assert CALLER_INSTANCE_ID in allow_line
        assert EXPERT_TEAM_AGENT_ID in allow_line
        assert "provenance=none" in allow_line

    @pytest.mark.asyncio
    async def test_refusal_is_audited_with_the_token_and_the_verdict(
        self, caplog
    ):
        """Every refusal logs a WARNING naming the token, the caller, the
        target and the provenance verdict."""
        manager = _make_manager()
        tools, _job_service = _job_tools(manager)

        with caplog.at_level(
            logging.WARNING, logger="daemon.services.expert_team_fence"
        ):
            await tools["job_create"].coroutine(
                agent_id="leader", message="do the thing"
            )

        lines = [rec.getMessage() for rec in caplog.records]
        assert any("REFUSED" in line for line in lines), (
            f"the refusal must be audited; logs: {lines!r}"
        )
        refusal_line = next(line for line in lines if "REFUSED" in line)
        assert EXPERT_TEAM_REFUSAL_TOKEN in refusal_line
        assert CALLER_AGENT_ID in refusal_line
        assert CALLER_INSTANCE_ID in refusal_line
        assert EXPERT_TEAM_AGENT_ID in refusal_line
        assert "provenance=none" in refusal_line


# ─────────────────────────────────────────────────────────────────────────────
# Pin 9 — the refusal comes from the ACTION path itself
# ─────────────────────────────────────────────────────────────────────────────


class TestRefusalOrigin:
    """Pin 9 — the enforcement lives INSIDE the action implementation."""

    @pytest.mark.asyncio
    async def test_the_fence_predicate_is_consulted_from_inside_the_action(self):
        """The tool's OWN body consults the fence predicate — there is no
        outer wrapper doing the refusing."""
        manager = _spawn_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        spawn_tool = _get_instance_tool(manager, "spawn_instance")

        real = evaluate_expert_team_dispatch
        seen: list[dict] = []

        def _spy(*args, **kwargs):
            seen.append(dict(kwargs))
            return real(*args, **kwargs)

        with patch(
            "daemon.services.expert_team_fence.evaluate_expert_team_dispatch",
            side_effect=_spy,
        ):
            with patch(
                "daemon.tools.instance._check_team_membership",
                return_value=None,
            ):
                with patch(
                    "daemon.registry.get_registry", return_value=_fake_registry()
                ):
                    result = await spawn_tool.coroutine(agent_id="leader")

        assert EXPERT_TEAM_REFUSAL_TOKEN in str(result)
        assert seen, "the fence predicate was never consulted by the action"
        assert seen[0].get("action") == "spawn_instance", (
            f"the fence must be consulted by the action itself; saw {seen!r}"
        )
        assert seen[0].get("caller_instance_id") == CALLER_INSTANCE_ID

    def test_the_fence_is_wired_into_the_action_implementation_files(self):
        """The refusal lives in the action's OWN implementation path — the
        fence call site is in ``daemon/tools/instance.py`` and
        ``daemon/tools/job_queue.py`` (never in a prompt)."""
        instance_src = INSTANCE_PY.read_text(encoding="utf-8")
        job_queue_src = JOB_QUEUE_PY.read_text(encoding="utf-8")

        assert "evaluate_expert_team_dispatch" in instance_src, (
            "spawn_instance / send_message must consult the fence in their own "
            "implementation path"
        )
        assert "evaluate_expert_team_dispatch" in job_queue_src, (
            "job_create / job_continue must consult the fence in their own "
            "implementation path"
        )
        # The four seams are named in the audit action labels.
        for action in ("spawn_instance", "send_message", "job_create", "job_continue"):
            assert f'action="{action}"' in (
                instance_src + job_queue_src
            ), f"the {action} seam is not wired"

    def test_the_token_appears_in_no_prompt_artifact(self):
        """The refusal is NEVER a prompt instruction — no agent artifact
        mentions the token."""
        agents_dir = REPO_ROOT / "agents"
        offenders: list[str] = []
        for path in agents_dir.rglob("*.md"):
            try:
                text = path.read_text(encoding="utf-8")
            except Exception:  # noqa: BLE001 — unreadable artifact is not a hit
                continue
            if EXPERT_TEAM_REFUSAL_TOKEN in text:
                offenders.append(str(path.relative_to(REPO_ROOT)))
        assert not offenders, (
            f"the fence token must not live in a prompt artifact: {offenders!r}"
        )

    def test_the_fence_module_is_the_single_home(self):
        """The predicate lives in ONE module — a second implementation
        would be a silent-divergence risk."""
        fence_src = FENCE_PY.read_text(encoding="utf-8")
        assert "def evaluate_expert_team_dispatch" in fence_src
        assert "restart_provenance" in fence_src, (
            "the fence must read the house provenance SSOT, not re-implement it"
        )
        # No other module re-implements the predicate.
        for path in (INSTANCE_PY, JOB_QUEUE_PY):
            src = path.read_text(encoding="utf-8")
            assert "def evaluate_expert_team_dispatch" not in src, (
                f"{path} must not carry a second copy of the fence predicate"
            )


# ─────────────────────────────────────────────────────────────────────────────
# The F11 job-dispatch chain — the DEVELOPER'S ADDENDUM
#
#   user -> ari (live DIRECT window)
#        -> job_create(agent_id="project-manager")   [the tool mints the chain]
#        -> PM instance (the job-dispatched instance)
#        -> PM spawn_instance(agent_id="leader")
#
# The choice is (b): THE FENCE CONSUMES THE HOUSE'S OWN INHERITED
# PROVENANCE WINDOW (the F11 job-dispatch chain claim). No exempt-by-name
# (no caller-agent carve-out), no new trust source, no new inheritance
# mechanism: the claim is minted by the house funnel
# (``InstanceManager._inherit_provenance_window``) and the fence only
# READS it through the house SSOT (``restart_provenance``).
#
# The pins below drive the REAL house mint (not a hand-rolled stand-in)
# so the chain is verified mechanically.
# ─────────────────────────────────────────────────────────────────────────────

ARI_INSTANCE_ID = "ari-instance-001"
PM_INSTANCE_ID = "pm-instance-001"


def _mint_f11_claim(
    manager: MagicMock,
    *,
    delegating_instance_id: str,
    target_instance_id: str,
    source: str = "agent:ari",
    chain: dict | None = None,
) -> None:
    """Run the REAL house F11 mint.

    ``InstanceManager._inherit_provenance_window`` is the house's own
    mint — it reads the delegating instance's LIVE window at claim time
    and writes the INHERITED window on the target instance. It is
    invoked unbound (it touches only the two window stores), so the
    pin exercises the production code path verbatim.
    """
    from daemon.manager import InstanceManager

    InstanceManager._inherit_provenance_window(
        manager,
        target_instance_id,
        source,
        chain,
    )


class TestF11JobDispatchChain:
    """The chain the developer's addendum asks to verify."""

    @staticmethod
    def _manager_with_ari_window() -> MagicMock:
        """The spawn-capable manager whose DELEGATING instance (ari)
        holds the LIVE DIRECT window (the user's turn)."""
        manager = _spawn_manager()
        manager._user_origin_windows = _direct_windows(ARI_INSTANCE_ID)
        manager._inherited_provenance_windows = {}
        manager._settings_service = None
        return manager

    def test_the_f11_chain_mints_the_inherited_window_on_the_job_dispatched_instance(
        self,
    ):
        """The job-dispatched PM instance DOES acquire an INHERITED window
        when the job carries the daemon-minted chain and the delegating
        instance holds a live window."""
        manager = self._manager_with_ari_window()

        _mint_f11_claim(
            manager,
            delegating_instance_id=ARI_INSTANCE_ID,
            target_instance_id=PM_INSTANCE_ID,
            chain={"caller_instance_id": ARI_INSTANCE_ID},
        )

        window = manager._inherited_provenance_windows.get(PM_INSTANCE_ID)
        assert window is not None, (
            "the F11 chain must mint an inherited window on the "
            "job-dispatched instance"
        )
        assert window["root_source"] == "api"
        assert window["depth"] == 1

    def test_the_fence_reads_that_claim_as_the_authorization(self):
        """The fence sees the claim through the house SSOT — the PM
        instance's inherited window authorizes the expert dispatch."""
        manager = self._manager_with_ari_window()
        _mint_f11_claim(
            manager,
            delegating_instance_id=ARI_INSTANCE_ID,
            target_instance_id=PM_INSTANCE_ID,
            chain={"caller_instance_id": ARI_INSTANCE_ID},
        )

        refusal = evaluate_expert_team_dispatch(
            manager,
            target_agent_id=EXPERT_TEAM_AGENT_ID,
            caller_agent_id="project-manager",
            caller_instance_id=PM_INSTANCE_ID,
            action="spawn_instance",
        )
        assert refusal is None, (
            f"the F11 chain claim must authorize the expert dispatch; got {refusal!r}"
        )

    @pytest.mark.asyncio
    async def test_pm_spawn_of_leader_is_allowed_under_the_f11_chain(self):
        """THE CHAIN, end to end through the action: the PM instance (job
        dispatched under the chain) spawns the leader — ALLOWED."""
        manager = self._manager_with_ari_window()
        _mint_f11_claim(
            manager,
            delegating_instance_id=ARI_INSTANCE_ID,
            target_instance_id=PM_INSTANCE_ID,
            chain={"caller_instance_id": ARI_INSTANCE_ID},
        )
        spawn_tool = _get_instance_tool(
            manager, "spawn_instance", caller_instance_id=PM_INSTANCE_ID
        )

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            with patch("daemon.registry.get_registry", return_value=_fake_registry()):
                result = await spawn_tool.coroutine(agent_id="leader")

        assert EXPERT_TEAM_REFUSAL_TOKEN not in str(result), (
            f"the F11 chain must authorize the PM -> leader dispatch; got {result!r}"
        )
        assert manager.spawn_instance.called

    @pytest.mark.asyncio
    async def test_pm_spawn_of_leader_is_refused_without_the_chain(self):
        """THE SAME FLOW, the legacy lane: a job row WITHOUT the chain
        mints nothing, so the PM instance has NO window and the dispatch
        is REFUSED (fail-closed for every other non-user caller)."""
        manager = self._manager_with_ari_window()
        # No chain (the legacy job row) — the mint CLEARS.
        _mint_f11_claim(
            manager,
            delegating_instance_id=ARI_INSTANCE_ID,
            target_instance_id=PM_INSTANCE_ID,
            chain=None,
        )
        assert PM_INSTANCE_ID not in manager._inherited_provenance_windows

        spawn_tool = _get_instance_tool(
            manager, "spawn_instance", caller_instance_id=PM_INSTANCE_ID
        )

        with patch(
            "daemon.tools.instance._check_team_membership",
            return_value=None,
        ):
            with patch("daemon.registry.get_registry", return_value=_fake_registry()):
                result = await spawn_tool.coroutine(agent_id="leader")

        assert EXPERT_TEAM_REFUSAL_TOKEN in str(result), (
            f"without the chain the expert dispatch must be refused; got {result!r}"
        )
        manager.spawn_instance.assert_not_called()

    def test_the_chain_claim_is_not_a_new_trust_source(self):
        """The claim re-reads the DELEGATING instance's live window: a
        chain naming an instance with NO live window buys nothing."""
        manager = _make_manager()
        manager._user_origin_windows = {}
        manager._inherited_provenance_windows = {}
        manager._settings_service = None

        _mint_f11_claim(
            manager,
            delegating_instance_id=ARI_INSTANCE_ID,  # no live window
            target_instance_id=PM_INSTANCE_ID,
            chain={"caller_instance_id": ARI_INSTANCE_ID},
        )

        assert PM_INSTANCE_ID not in manager._inherited_provenance_windows, (
            "a chain must never mint a window without a live delegating window"
        )
        refusal = evaluate_expert_team_dispatch(
            manager,
            target_agent_id=EXPERT_TEAM_AGENT_ID,
            caller_agent_id="project-manager",
            caller_instance_id=PM_INSTANCE_ID,
            action="spawn_instance",
        )
        assert refusal is not None


# ─────────────────────────────────────────────────────────────────────────────
# The typed refusal shape
# ─────────────────────────────────────────────────────────────────────────────


class TestTypedRefusal:
    def test_refusal_carries_the_token_and_the_audit_fields(self):
        refusal = ExpertTeamFenceRefusal(
            token=EXPERT_TEAM_REFUSAL_TOKEN,
            action="spawn_instance",
            target_agent_id=EXPERT_TEAM_AGENT_ID,
            caller_agent_id=CALLER_AGENT_ID,
            caller_instance_id=CALLER_INSTANCE_ID,
            provenance_class="none",
            detail="no live user-origin provenance on this turn",
        )
        assert refusal.token == EXPERT_TEAM_REFUSAL_TOKEN
        assert EXPERT_TEAM_REFUSAL_TOKEN in refusal.message
        assert "spawn_instance" in refusal.message
        assert CALLER_AGENT_ID in refusal.message
        assert CALLER_INSTANCE_ID in refusal.message
        assert "provenance=none" in refusal.message
