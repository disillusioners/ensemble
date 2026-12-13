"""The supersede composition — chat-bound-instance supersede releases a
NORMAL schedule but NEVER a system-owned one (disk-watchdog commission,
2026-12-13; composes with the ENSEMBLE-55 supersede arc).

Two layers, matching the two seams the composition touches:

1. the RELEASE WRAPPER — ``release_schedules_for_supersede``
   (``daemon/services/scheduling_service.py``): keyed on the C1 binding
   carrier (``instance_mappings`` rows with ``bound_to_caller`` truthy +
   ``caller_instance_id == predecessor``), TOCTOU re-resolve,
   already-cancelled tolerance, and THE PROTECTION GATE: a
   ``system_owned`` row is skipped LOUDLY and left armed.
2. the SUPERSEDE HOOK — the ``/new`` force_new branch in
   ``daemon/sources/registry.py`` calls the release BEFORE the mapping
   delete + terminate, best-effort (never blocks the supersede).

SAFETY FENCE: pure unit tests — fakes/monkeypatches only, the daemon is
NEVER booted and no DB is ever touched.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

import daemon.services.scheduling_service as scheduling_service
from daemon.services.scheduling_service import release_schedules_for_supersede

PRED = "inst-predecessor-1"
OTHER = "inst-live-9"


def _row(source_id: str, *, system_owned: bool = False, status: str = "running",
         enabled: bool = True, name: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        source_id=source_id,
        name=name or source_id,
        source_type="scheduler",
        status=status,
        enabled=enabled,
        system_owned=system_owned,
        config={},
    )


def _mapping(source_id: str, *, caller: str, bound: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        source_id=source_id,
        external_user_id=source_id,
        mapping_id=f"map-{source_id}",
        mapping_metadata=(
            {"source": "self_alarm", "bound_to_caller": bound,
             "caller_instance_id": caller}
            if bound
            else {"source_id": source_id, "external_user_id": "user-1"}
        ),
    )


@pytest.fixture
def release_env(monkeypatch):
    """Fake repo wired into the service _deps + a mocked cancel seam."""
    fake_repo = MagicMock()
    monkeypatch.setattr(scheduling_service._deps, "source_repo", fake_repo)
    cancel_mock = AsyncMock(return_value=None)
    monkeypatch.setattr(scheduling_service, "cancel_schedule", cancel_mock)
    return fake_repo, cancel_mock


class TestReleaseSkipsSystemOwned:
    @pytest.mark.asyncio
    async def test_normal_released_system_owned_skipped(
        self, release_env
    ) -> None:
        """THE REGRESSION FIXTURE: superseding a chat-bound instance
        releases a NORMAL schedule but NOT a system-owned one."""
        fake_repo, cancel_mock = release_env
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[
                _mapping("normal-alarm", caller=PRED),
                _mapping("disk-watchdog-backstop", caller=PRED),
                _mapping("chat-row", caller=PRED, bound=False),
            ]
        )
        rows = {
            "normal-alarm": _row("normal-alarm"),
            "disk-watchdog-backstop": _row(
                "disk-watchdog-backstop", system_owned=True
            ),
        }
        fake_repo.get_source_config = MagicMock(side_effect=lambda sid: rows.get(sid))
        fake_repo.get_instance_mapping = MagicMock(
            side_effect=lambda sid, eid: _mapping(sid, caller=PRED)
        )

        receipt = await release_schedules_for_supersede(PRED)

        assert receipt["released_ids"] == ["normal-alarm"]
        assert receipt["skipped_protected"] == [
            {"source_id": "disk-watchdog-backstop",
             "label": "disk-watchdog-backstop"}
        ]
        # The protected row was NEVER cancelled.
        cancel_mock.assert_awaited_once_with("normal-alarm")
        # The chat mapping row (no bound_to_caller) was never a candidate.
        assert "chat-row" not in receipt["released_ids"]

    @pytest.mark.asyncio
    async def test_protected_row_stays_armed_after_release(
        self, release_env
    ) -> None:
        fake_repo, cancel_mock = release_env
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("disk-watchdog-backstop", caller=PRED)]
        )
        fake_repo.get_source_config = MagicMock(
            return_value=_row("disk-watchdog-backstop", system_owned=True)
        )
        fake_repo.get_instance_mapping = MagicMock(return_value=None)

        receipt = await release_schedules_for_supersede(PRED)

        assert receipt["released"] == []
        assert len(receipt["skipped_protected"]) == 1
        cancel_mock.assert_not_awaited()


class TestReleaseKeying:
    @pytest.mark.asyncio
    async def test_unbound_rows_are_not_candidates(self, release_env) -> None:
        fake_repo, cancel_mock = release_env
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("chat-row", caller=PRED, bound=False)]
        )
        fake_repo.get_source_config = MagicMock()
        fake_repo.get_instance_mapping = MagicMock()
        receipt = await release_schedules_for_supersede(PRED)
        assert receipt["released_ids"] == []
        cancel_mock.assert_not_awaited()
        fake_repo.get_source_config.assert_not_called()

    @pytest.mark.asyncio
    async def test_other_caller_rows_are_not_candidates(self, release_env) -> None:
        fake_repo, cancel_mock = release_env
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("someone-elses", caller=OTHER)]
        )
        fake_repo.get_source_config = MagicMock()
        receipt = await release_schedules_for_supersede(PRED)
        assert receipt["released_ids"] == []
        cancel_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_disarmed_rows_are_not_candidates(self, release_env) -> None:
        fake_repo, cancel_mock = release_env
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("fired-once", caller=PRED)]
        )
        fake_repo.get_source_config = MagicMock(
            return_value=_row("fired-once", status="stopped", enabled=False)
        )
        receipt = await release_schedules_for_supersede(PRED)
        assert receipt["released_ids"] == []
        cancel_mock.assert_not_awaited()


class TestReleaseTolerances:
    @pytest.mark.asyncio
    async def test_toctou_rebound_arm_is_skipped(self, release_env) -> None:
        fake_repo, cancel_mock = release_env
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("rebound-alarm", caller=PRED)]
        )
        fake_repo.get_source_config = MagicMock(
            return_value=_row("rebound-alarm")
        )
        # The arm's CURRENT binding now points at a LIVE other instance.
        fake_repo.get_instance_mapping = MagicMock(
            return_value=_mapping("rebound-alarm", caller=OTHER)
        )
        receipt = await release_schedules_for_supersede(PRED)
        assert receipt["released_ids"] == []
        assert receipt["not_released_rebound_to_other"] == [
            {"source_id": "rebound-alarm", "bound_to": OTHER}
        ]
        cancel_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_already_cancelled_valueerror_is_success(
        self, release_env, monkeypatch
    ) -> None:
        fake_repo, _cancel = release_env
        cancel_mock = AsyncMock(
            side_effect=ValueError("Schedule already cancelled: re-run-id")
        )
        monkeypatch.setattr(scheduling_service, "cancel_schedule", cancel_mock)
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("re-run-id", caller=PRED)]
        )
        fake_repo.get_source_config = MagicMock(return_value=_row("re-run-id"))
        fake_repo.get_instance_mapping = MagicMock(return_value=None)
        receipt = await release_schedules_for_supersede(PRED)
        assert receipt["already_cancelled"] == ["re-run-id"]
        assert receipt["errors"] == []

    @pytest.mark.asyncio
    async def test_per_row_error_is_contained(self, release_env, monkeypatch) -> None:
        fake_repo, _cancel = release_env
        cancel_mock = AsyncMock(side_effect=RuntimeError("lock blown"))
        monkeypatch.setattr(scheduling_service, "cancel_schedule", cancel_mock)
        fake_repo.list_instance_mappings_by_instance = MagicMock(
            return_value=[_mapping("err-row", caller=PRED)]
        )
        fake_repo.get_source_config = MagicMock(return_value=_row("err-row"))
        fake_repo.get_instance_mapping = MagicMock(return_value=None)
        receipt = await release_schedules_for_supersede(PRED)
        assert receipt["released_ids"] == []
        assert receipt["errors"] == [
            {"source_id": "err-row", "error_class": "RuntimeError"}
        ]

    @pytest.mark.asyncio
    async def test_unconfigured_service_raises_to_the_caller(self, monkeypatch) -> None:
        """The hook wraps the call — the helper itself may raise on an
        unconfigured repo (the /new path catches and proceeds)."""
        monkeypatch.setattr(scheduling_service._deps, "source_repo", None)
        with pytest.raises(RuntimeError, match="not configured"):
            await release_schedules_for_supersede(PRED)


class TestSupersedeHook:
    def test_registry_force_new_branch_calls_the_release(self) -> None:
        """Source-level pin: the /new force_new branch wires the release
        BEFORE the mapping delete + terminate, best-effort (never
        blocks)."""
        from pathlib import Path

        src = Path(scheduling_service.__file__ if False else
                   "daemon/sources/registry.py").read_text(encoding="utf-8")
        assert "release_schedules_for_supersede" in src, (
            "the /new supersede path must call the schedule release"
        )
        assert "SYSTEM-OWNED SCHEDULE RELEASE" in src
        # Ordering: the release precedes the mapping delete it guards.
        release_idx = src.index("release_schedules_for_supersede")
        delete_idx = src.index("Deleted existing mapping for /new")
        assert release_idx < delete_idx, (
            "the release (disarm) must run BEFORE the mapping delete / "
            "terminate so no later fire can resolve to the dying instance"
        )

    @pytest.mark.asyncio
    async def test_new_flow_releases_then_terminates(self, monkeypatch) -> None:
        """The REAL /new flow: a chat-bound supersede releases the bound
        schedules (normal released, system-owned skipped) and proceeds
        to terminate."""
        from unittest.mock import patch

        import sqlite3
        import tempfile
        import os

        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE IF NOT EXISTS instance_mappings ("
            " mapping_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,"
            " external_user_id TEXT NOT NULL, agent_instance_id TEXT NOT NULL,"
            " agent_dir TEXT NOT NULL, metadata JSON, last_message_at TIMESTAMP,"
            " created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
            " UNIQUE(source_id, external_user_id))"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS processed_external_messages ("
            " source_id TEXT, external_message_id TEXT,"
            " processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,"
            " PRIMARY KEY (source_id, external_message_id))"
        )
        conn.commit()

        manager = MagicMock()
        manager.config = MagicMock()
        manager.terminate_instance = AsyncMock(return_value=True)
        manager.spawn_instance_with_mcp = AsyncMock(return_value="new-instance")
        repo = MagicMock()
        repo.check_and_mark_processed = MagicMock(return_value=False)
        repo.spool_inbound = MagicMock(return_value="new")
        repo.mark_enqueued = MagicMock()
        repo.mark_lost = MagicMock()
        repo.get_instance_mapping = MagicMock(
            return_value=SimpleNamespace(
                mapping_id="map-1",
                source_id="test-source",
                external_user_id="user-7",
                agent_instance_id=PRED,
            )
        )
        repo.delete_instance_mapping = MagicMock()
        manager._source_repo = repo

        async def _release_receipt(instance_id):
            # ORDERING WITNESS: when the release runs, the terminate
            # must NOT have happened yet (disarm precedes the teardown).
            manager.terminate_instance.assert_not_awaited()
            return {
                "instance_id": PRED,
                "released": ["normal-alarm"],
                "released_ids": ["normal-alarm"],
                "skipped_protected": [
                    {"source_id": "disk-watchdog-backstop",
                     "label": "disk-watchdog-backstop"}
                ],
                "not_released_rebound_to_other": [],
                "already_cancelled": [],
                "errors": [],
            }

        release_mock = AsyncMock(side_effect=_release_receipt)
        monkeypatch.setattr(
            scheduling_service, "release_schedules_for_supersede", release_mock
        )

        from daemon.sources.base import IncomingMessage
        from daemon.sources.registry import SourceRegistry

        registry = SourceRegistry(repo, manager)
        msg = IncomingMessage(
            external_user_id="user-7",
            content="/new",
            source_id="test-source",
            metadata={
                "message_id": "msg-new-1",
                "command": "/new",
                "force_new_instance": True,
            },
        )
        with patch("daemon.sources.registry.InstanceMapper") as MockMapper, \
             patch("daemon.sources.mapper.get_registry") as mock_get_registry:
            agent_registry = MagicMock()
            agent_registry.resolve_to_id = MagicMock(return_value=None)
            agent = MagicMock()
            agent.path = "/default/agents"
            agent_registry.get = MagicMock(return_value=agent)
            mock_get_registry.return_value = agent_registry
            mapper_instance = MagicMock()
            mapper_instance.get_or_create_instance = AsyncMock(
                return_value="new-instance"
            )
            MockMapper.return_value = mapper_instance

            await registry._handle_message("test-source", msg)

        # THE COMPOSITION: the release ran for the PREDECESSOR, BEFORE
        # the terminate (the side-effect witness above asserts the
        # terminate had NOT yet been awaited when the release ran).
        release_mock.assert_awaited_once_with(PRED)
        manager.terminate_instance.assert_awaited_once_with(PRED)
        repo.delete_instance_mapping.assert_called_once()

        conn.close()
        os.unlink(path)
