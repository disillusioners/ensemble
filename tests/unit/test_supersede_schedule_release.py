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
        """The S0-OFF LEGACY /new flow: the chat-bound supersede releases
        the bound schedules (normal released, system-owned skipped) and
        proceeds to terminate — the PRE-FENCE ordering (release BEFORE
        the mapping delete + terminate) that closes the fire window when
        no supersession fence exists.

        The DEFAULT (Shape-A) path releases through the act's R5/R13
        handles instead — covered by
        ``test_shape_a_default_path_skips_system_owned_and_settles``
        below; the two paths keep DIFFERENT deliberate orders (see the
        SCHEDULE RELEASE note in ``daemon/sources/registry.py``).
        """
        from unittest.mock import patch

        import sqlite3
        import tempfile
        import os

        # S0 OFF — pin the LEGACY branch explicitly: this test exercises
        # the pre-fence release ordering, which only exists there.
        monkeypatch.setattr(
            "daemon.sources.registry.supersession_enabled",
            lambda settings_service=None, overrides=None: False,
        )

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

    @pytest.mark.asyncio
    async def test_shape_a_default_path_skips_system_owned_and_settles(
        self, monkeypatch
    ) -> None:
        """THE MERGE COMPOSITION (2026-12-15): on the DEFAULT path
        (S0 ON → Shape-A), a chat ``/new`` supersession releases the
        predecessor's NON-system bound schedule through the act's R5
        handle and SKIPS a SYSTEM-OWNED row with a
        ``not_released_skipped_protected`` receipt — the tombstone
        SETTLES ``committed``; no unclassified
        ``SystemOwnedScheduleError``, no tombstone wedge.

        Real engine + real repos + the REAL ``run_supersession_act``
        with its DEFAULT release resolver: this is the exact release
        machinery the default path runs at S6. The arms carry an EMPTY
        config so the standing-duty liveness proxy reads "no re-fire
        carrier" and the RELEASE branch runs (an ARMED+LIVE arm would
        take the §2.7 SKIP branch and never reach the release at all).
        The teardown callable is stubbed — it is Phase-4a-tested
        elsewhere (``tests/unit/test_supersession_fence.py``); the act,
        the repos and the release set stay real.
        """
        from unittest.mock import patch

        from sqlmodel import Session

        import daemon.services.scheduling_service as scheduling_service
        import daemon.services.supersession_teardown as teardown_module
        from tests.unit._supersession_testkit import (
            make_engine,
            make_manager,
            seed_instance,
            supersession_row,
        )
        from daemon.repositories.source.models import (
            InstanceMapping,
            SourceConfig,
            SourceStatus,
        )
        from daemon.repositories.source.repository import (
            SQLModelSourceRepository,
        )
        from daemon.services.supersession import STATUS_COMMITTED
        from daemon.services.supersession_release import (
            RECEIPT_SKIPPED_PROTECTED,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")

        with Session(engine) as session:
            # The PROTECTED row — system-owned, armed, bound to P via the
            # C1 self-alarm binding shape (sid, sid). The config carries a
            # live deferral episode so R13's carrier RESET has something
            # to (correctly) refuse: the protected row's pending-delivery
            # markers must survive the supersede untouched.
            session.add(
                SourceConfig(
                    source_id="backstop-1",
                    name="disk-watchdog-backstop",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    system_owned=True,
                    config={
                        "_defer_message_id": "m-defer-1",
                        "_defer_since": "2026-12-15T00:00:00+00:00",
                        "_defer_count": 2,
                    },
                )
            )
            # The NORMAL bound arm — non-system, armed.
            session.add(
                SourceConfig(
                    source_id="alarm-1",
                    name="user-alarm",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    system_owned=False,
                    config={},
                )
            )
            for sid in ("backstop-1", "alarm-1"):
                session.add(
                    InstanceMapping(
                        mapping_id=f"map-{sid}",
                        source_id=sid,
                        external_user_id=sid,
                        agent_instance_id=predecessor,
                        agent_id="leader",
                        agent_dir="/tmp/leader",
                        mapping_metadata={
                            "bound_to_caller": True,
                            "caller_instance_id": predecessor,
                        },
                    )
                )
            # The CHAT binding the /new supersedes.
            session.add(
                InstanceMapping(
                    mapping_id="map-chat",
                    source_id="discord",
                    external_user_id="user-7",
                    agent_instance_id=predecessor,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                )
            )
            session.commit()

        real_repo = SQLModelSourceRepository(engine)
        # Wire the scheduling service so the REAL cancel can run (the
        # registry stub's get() returns None ⇒ the adapter-evict no-ops).
        monkeypatch.setattr(scheduling_service._deps, "source_repo", real_repo)
        monkeypatch.setattr(
            scheduling_service._deps,
            "source_registry",
            SimpleNamespace(get=lambda source_id: None),
        )

        def _noop_teardown(manager, predecessor_id, engine=None) -> None:
            # p_scoped_teardown is SYNC (the registry wraps it in
            # asyncio.to_thread) — the stub keeps that shape.
            return None

        monkeypatch.setattr(teardown_module, "p_scoped_teardown", _noop_teardown)

        # The manager double: REAL engine + REAL instance repository (the
        # act's advisory status snapshot must read a REAL row so the
        # metadata stamp stays JSON-serializable).
        manager = make_manager(engine)
        manager.config = SimpleNamespace(
            agents=SimpleNamespace(directory="/default/agents")
        )

        from daemon.sources.base import IncomingMessage
        from daemon.sources.registry import SourceRegistry

        registry = SourceRegistry(real_repo, manager)
        msg = IncomingMessage(
            external_user_id="user-7",
            content="/new",
            source_id="discord",
            metadata={
                "message_id": "msg-shape-a-1",
                "command": "/new",
                "force_new_instance": True,
            },
        )

        with patch("daemon.sources.registry.InstanceMapper") as MockMapper:
            mapper_instance = MagicMock()
            mapper_instance.spawn_unbound_instance = AsyncMock(
                return_value=successor
            )
            MockMapper.return_value = mapper_instance

            await registry._handle_message("discord", msg)

        # 1. The tombstone SETTLED — no wedge.
        record = supersession_row(engine, predecessor)
        assert record is not None, "the act must have written the tombstone"
        assert record.status == STATUS_COMMITTED, (
            f"the tombstone must settle committed, got {record.status!r}"
        )
        assert not record.released_handles or all(
            entry.get("status") != "failed"
            for entry in (record.released_handles or [])
        ), "no receipt entry may be failed (the anti-wedge pin)"

        # 2. The receipt: the system-owned arm SKIPPED with the
        # skipped_protected receipt; the normal arm RELEASED.
        statuses = [entry.get("status") for entry in record.released_handles or []]
        assert RECEIPT_SKIPPED_PROTECTED in statuses, (
            f"the system-owned arm must be recorded "
            f"{RECEIPT_SKIPPED_PROTECTED!r} (statuses={statuses})"
        )
        protected_entries = [
            entry
            for entry in record.released_handles or []
            if entry.get("status") == RECEIPT_SKIPPED_PROTECTED
        ]
        assert any(
            "backstop-1" in (entry.get("note") or "")
            for entry in protected_entries
        ), "the skip receipt must name the protected arm"
        released_entries = [
            entry
            for entry in record.released_handles or []
            if entry.get("status") == "released" and (entry.get("count") or 0) > 0
        ]
        assert released_entries, (
            f"the normal bound arm must be RELEASED (statuses={statuses})"
        )

        # 3. The protected row stays ARMED — untouched by the supersede.
        with Session(engine) as session:
            backstop = session.get(SourceConfig, "backstop-1")
            alarm = session.get(SourceConfig, "alarm-1")
        assert backstop.system_owned is True
        assert backstop.status == SourceStatus.RUNNING.value, (
            f"the system-owned row must stay armed, got {backstop.status!r}"
        )
        assert backstop.enabled is True
        # 3b. The protected row's deferral carriers survive R13's reset —
        # the row is left exactly as the system wrote it.
        assert backstop.config.get("_defer_message_id") == "m-defer-1", (
            "the system-owned row's deferral markers must NOT be reset by "
            f"R13 (config={backstop.config!r})"
        )
        assert backstop.config.get("_defer_count") == 2
        # 4. The normal arm was cancelled by the real cancel path.
        assert alarm.status == SourceStatus.CANCELLED.value, (
            f"the normal bound arm must be cancelled, got {alarm.status!r}"
        )
        # 5. The chat binding moved to the successor by the CAS re-point
        # (NO mapping delete on the Shape-A path).
        chat = real_repo.get_instance_mapping("discord", "user-7")
        assert chat is not None and chat.agent_instance_id == successor, (
            "the binding must be re-pointed to the successor"
        )
