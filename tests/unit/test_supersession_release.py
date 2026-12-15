"""PHASE 8 — the release set (plan §4, §10.2 P-15 / P-17 / P-18 / P-ROSTER-INVISIBLE).

Assignment (§10.4): the release set per handle kind, idempotency (P-4, D11),
the park tombstone clear (P-15), **P-17** (silently dropped == 0 + the
S5b-pre forward), **P-ROSTER-INVISIBLE**, and **P-18** (the re-bind
survival, B1).

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlmodel import Session, select

from tests.unit._supersession_testkit import (
    count_rows,
    instance_metadata,
    make_engine,
    make_manager,
    seed_instance,
    write_supersession_row,
)

NOW = datetime(2026, 12, 13, 12, 0, 0, tzinfo=timezone.utc)


def _queue_row(engine, *, instance_id: str, message_id: str, source: str, content: str = "hi"):
    from daemon.repositories.message_queue.models import MessageQueue, MessageStatus

    with Session(engine) as session:
        session.add(
            MessageQueue(
                message_id=message_id,
                instance_id=instance_id,
                content=content,
                source=source,
                type="human",
                status=MessageStatus.READY.value,
                priority=0,
            )
        )
        session.commit()


class TestTheReleaseRegistry:
    def test_the_order_is_a_permutation_of_the_registry(self):
        from daemon.services.supersession import RELEASE_ORDER, RELEASE_REGISTRY

        assert set(RELEASE_ORDER) == set(RELEASE_REGISTRY)
        assert len(RELEASE_ORDER) == len(RELEASE_REGISTRY) == 17
        # the corrected §4.2 order — DISARM first, then the deferral carrier,
        # then the durable delivery rows
        assert RELEASE_ORDER[0] == "schedule_configs"
        assert RELEASE_ORDER[1] == "schedule_executions"
        assert RELEASE_ORDER[2] == "message_queue"
        assert RELEASE_ORDER[3] == "task"

    async def test_an_unknown_handle_fails_loudly(self):
        from daemon.services.supersession_release import release_handle

        engine = make_engine()
        with pytest.raises(KeyError):
            await release_handle("not-a-handle", "inst-1", engine)

    async def test_every_handle_returns_a_receipt_from_the_closed_vocabulary(self):
        from daemon.services.supersession import RELEASE_ORDER
        from daemon.services.supersession_release import (
            RECEIPT_ALREADY_ABSENT,
            RECEIPT_CLASSIFICATION_UNKNOWN,
            RECEIPT_FAILED,
            RECEIPT_REBOUND,
            RECEIPT_RELEASED,
            RECEIPT_SKIPPED_PROTECTED,
            RECEIPT_SUPPRESSED,
            release_handle,
        )

        vocabulary = {
            RECEIPT_RELEASED,
            RECEIPT_ALREADY_ABSENT,
            RECEIPT_CLASSIFICATION_UNKNOWN,
            RECEIPT_REBOUND,
            RECEIPT_FAILED,
            RECEIPT_SUPPRESSED,
            # ADDITIVE (the disk-watchdog merge composition, 2026-12-15):
            # the system-owned DECIDED non-release — documented in the
            # module next to the other additive token.
            RECEIPT_SKIPPED_PROTECTED,
        }
        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        for handle in RELEASE_ORDER:
            outcomes = await release_handle(handle, predecessor, engine)
            assert outcomes, f"{handle} produced no receipt entry"
            for outcome in outcomes:
                assert outcome.status in vocabulary, (handle, outcome.status)


class TestIdempotency:
    async def test_a_second_release_pass_touches_nothing(self):
        from daemon.services.supersession import _make_default_release_resolver

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        _queue_row(engine, instance_id=predecessor, message_id="m1", source="scheduler")

        resolver = _make_default_release_resolver(engine, successor_instance_id=successor)
        first = await resolver(predecessor)
        second = await resolver(predecessor)

        assert first, "the first pass must produce a receipt"
        # nothing is released twice — the second pass reports absence
        released_again = [
            entry
            for entry in second
            if entry["status"] == "released" and entry["count"] > 0
        ]
        assert released_again == [], released_again
        # the machine row is gone after the first pass and stays gone
        assert count_rows(engine, "message_queue", "instance_id = :i", {"i": predecessor}) == 0


class TestP15TheParkTombstone:
    async def test_the_tombstone_is_cleared_never_released(self):
        from daemon.repositories.instance.repository import SQLModelInstanceRepository
        from daemon.services.question_pause_set import (
            QUESTION_PAUSED_MARKER_METADATA_KEY,
        )
        from daemon.services.supersession_release import release_handle

        engine = make_engine()
        predecessor = seed_instance(
            engine,
            status="terminated",
            metadata={
                QUESTION_PAUSED_MARKER_METADATA_KEY: {
                    "deliberate": True,
                    "question_id": "q-1",
                }
            },
        )

        outcomes = await release_handle("instance_metadata", predecessor, engine)
        assert outcomes[0].status == "released"
        assert "CLEARED" in outcomes[0].note
        assert QUESTION_PAUSED_MARKER_METADATA_KEY not in instance_metadata(
            engine, predecessor
        )

        # idempotent: a second pass finds nothing to clear
        again = await release_handle("instance_metadata", predecessor, engine)
        assert again[0].status == "already_absent"

    def test_the_release_never_calls_the_wake_enqueuing_release_path(self):
        import ast
        from pathlib import Path

        source = Path("daemon/services/supersession_release.py").read_text()
        module = ast.parse(source)
        called = {
            getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            for node in ast.walk(module)
            if isinstance(node, ast.Call)
        }
        assert "release_question_paused_set" not in called
        assert "unpause_instance_after_question_pause" not in called
        assert "clear_question_pause_marker" in called

    async def test_the_clear_is_wake_free(self):
        """The clear path must not enqueue anything."""
        from daemon.services.supersession_release import _release_park_tombstone

        engine = make_engine()
        predecessor = seed_instance(
            engine,
            status="terminated",
            metadata={"question_paused": {"deliberate": True}},
        )
        await _release_park_tombstone(predecessor, engine)
        assert count_rows(engine, "message_queue") == 0
        assert count_rows(engine, "task") == 0


class TestP17NoSilentDrop:
    def test_the_forward_moves_chat_rows_and_keeps_their_order(self):
        from daemon.repositories.message_queue.models import MessageQueue
        from daemon.services.supersession_teardown import forward_pre_t_chat_rows

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        for index, message_id in enumerate(["m1", "m2", "m3"]):
            _queue_row(
                engine,
                instance_id=predecessor,
                message_id=message_id,
                source=f"discord:user-{index}",
            )

        forwarded = forward_pre_t_chat_rows(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
        )
        assert forwarded == 3

        with Session(engine) as session:
            rows = list(
                session.exec(
                    select(MessageQueue).order_by(MessageQueue.message_id)
                ).all()
            )
        assert [row.instance_id for row in rows] == [successor] * 3
        for row in rows:
            assert row.message_metadata["forwarded_from_predecessor"] == predecessor
            assert row.message_metadata["forwarded_at"]

    def test_supersession_forward_source_class_by_origin(self):
        """The plan's NAMED test: a scheduler-stamped ``role=user`` row is
        DROPPED while a real chat row is FORWARDED — source class is by
        TRUE ORIGIN, never by ``role``."""
        from daemon.repositories.message_queue.models import MessageQueue
        from daemon.services.supersession_teardown import (
            BAND_MESSAGE_QUEUE,
            classify_queue_source,
            forward_pre_t_chat_rows,
            release_band_effect,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        _queue_row(engine, instance_id=predecessor, message_id="chat-1", source="discord:u1")
        _queue_row(engine, instance_id=predecessor, message_id="sched-1", source="scheduler")
        _queue_row(engine, instance_id=predecessor, message_id="unknown-1", source="weird")

        assert classify_queue_source("discord:u1") == "chat"
        assert classify_queue_source("scheduler") == "machine"
        assert classify_queue_source("weird") == "unclassified"

        forwarded = forward_pre_t_chat_rows(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
        )
        assert forwarded == 1, "only the POSITIVE chat row travels"

        deleted = release_band_effect(engine, predecessor, BAND_MESSAGE_QUEUE)
        assert deleted == 2, "machine + unclassified rows are DROPPED"

        with Session(engine) as session:
            surviving = list(session.exec(select(MessageQueue)).all())
        assert [row.message_id for row in surviving] == ["chat-1"]
        assert surviving[0].instance_id == successor

    def test_a_second_supersede_travels_a_forwarded_row_once(self):
        from daemon.services.supersession_teardown import forward_pre_t_chat_rows

        engine = make_engine()
        p = seed_instance(engine, status="terminated")
        s = seed_instance(engine, status="idle")
        t = seed_instance(engine, status="idle")
        _queue_row(engine, instance_id=p, message_id="m1", source="discord:u1")

        assert forward_pre_t_chat_rows(
            engine, predecessor_instance_id=p, successor_instance_id=s
        ) == 1
        # the row now lives on S; S's own supersede forwards it again — ONE
        # row, never duplicated
        assert forward_pre_t_chat_rows(
            engine, predecessor_instance_id=s, successor_instance_id=t
        ) == 1
        assert count_rows(engine, "message_queue") == 1

    async def test_the_mapper_auto_heals_a_message_in_the_two_phase_window(self):
        from daemon.repositories.source.models import InstanceMapping
        from daemon.repositories.source.repository import SQLModelSourceRepository
        from daemon.sources.mapper import InstanceMapper

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
            binding_source_id="src-1",
            binding_external_user_id="user-1",
        )
        with Session(engine) as session:
            session.add(
                InstanceMapping(
                    mapping_id="map-1",
                    source_id="src-1",
                    external_user_id="user-1",
                    agent_instance_id=predecessor,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={},
                )
            )
            session.commit()

        source_repo = SQLModelSourceRepository(engine)
        mapper = InstanceMapper(source_repo, make_manager(engine))
        resolved = await mapper._resolve_superseded_binding(
            {"agent_instance_id": predecessor}, "src-1", "user-1"
        )

        assert resolved == successor, "the chat message must REACH the successor"
        assert source_repo.get_instance_mapping("src-1", "user-1").agent_instance_id == successor

    async def test_a_vanished_successor_raises_the_loud_refusal_never_silence(self):
        from daemon.repositories.source.models import InstanceMapping
        from daemon.repositories.source.repository import SQLModelSourceRepository
        from daemon.sources.mapper import InstanceMapper, SupersededBindingRefusal

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
            binding_source_id="src-1",
            binding_external_user_id="user-1",
        )
        with Session(engine) as session:
            session.add(
                InstanceMapping(
                    mapping_id="map-1",
                    source_id="src-1",
                    external_user_id="user-1",
                    agent_instance_id=predecessor,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={},
                )
            )
            session.commit()
        # the successor's row is HARD-DELETED (S16)
        from daemon.repositories.instance.models import Instance

        with Session(engine) as session:
            row = session.get(Instance, successor)
            session.delete(row)
            session.commit()

        mapper = InstanceMapper(SQLModelSourceRepository(engine), make_manager(engine))
        with pytest.raises(SupersededBindingRefusal) as excinfo:
            await mapper._resolve_superseded_binding(
                {"agent_instance_id": predecessor}, "src-1", "user-1"
            )
        assert excinfo.value.token == "superseded-target-refused"
        # NEVER a mapping delete
        assert SQLModelSourceRepository(engine).get_instance_mapping(
            "src-1", "user-1"
        ) is not None


class TestPRosterInvisible:
    def _seed_room(self, engine, *, room_id="room-1", owner="owner-1", members=()):
        from daemon.repositories.room.models import (
            ChatRoom,
            ChatRoomMember,
            RoomMemberState,
        )

        with Session(engine) as session:
            session.add(
                ChatRoom(
                    room_id=room_id,
                    name="test-room",
                    owner_instance_id=owner,
                    tree_root_id=owner,
                    state="active",
                    created_at=NOW.isoformat(),
                    updated_at=NOW.isoformat(),
                )
            )
            for instance_id in members:
                session.add(
                    ChatRoomMember(
                        room_id=room_id,
                        instance_id=instance_id,
                        agent_id="leader",
                        member_name=instance_id,
                        role=("owner" if instance_id == owner else "member"),
                        state=RoomMemberState.ACTIVE.value,
                        joined_at=NOW.isoformat(),
                    )
                )
            session.commit()

    async def test_a_superseded_instance_renders_in_no_roster(self):
        from daemon.repositories.room.repository import RoomRepository
        from daemon.services.room_delivery import expand_tag_tokens
        from daemon.services.supersession_release import release_room_presence

        engine = make_engine()
        predecessor = seed_instance(
            engine, status="terminated", metadata={"working_tags": ["alpha"]}
        )
        successor = seed_instance(engine, status="running")
        self._seed_room(engine, owner=successor, members=(predecessor, successor))

        result = await release_room_presence(predecessor, engine)
        assert result["left"] == 1
        assert result["tags_cleared"] is True

        repo = RoomRepository(engine)
        roster = repo.list_members(
            "room-1",
            caller_instance_id=successor,
            active_only=True,
            include_working_tags=True,
        )
        assert all(entry["instance_id"] != predecessor for entry in roster)

        resolved, warnings = expand_tag_tokens(
            roster, ["tag:alpha"], kind="mention", author_instance_id=successor
        )
        assert resolved == []
        assert warnings and warnings[0]["reason"] == "unknown-tag"

    async def test_the_owner_membership_retires_with_the_room(self):
        from daemon.services.supersession_release import release_room_presence

        engine = make_engine()
        owner = seed_instance(engine, status="terminated")
        self._seed_room(engine, owner=owner, members=(owner,))

        result = await release_room_presence(owner, engine)
        assert result["owner_kept"] == 1
        assert result["left"] == 0


class TestP18RebindSurvival:
    async def test_an_arm_rebound_to_another_live_instance_survives(self, monkeypatch):
        import daemon.repositories.source.repository as source_repo_module
        from daemon.repositories.source.models import (
            InstanceMapping,
            SourceConfig,
            SourceStatus,
        )
        from daemon.services.supersession_release import release_handle

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        other_live = seed_instance(engine, status="running")
        with Session(engine) as session:
            session.add(
                SourceConfig(
                    source_id="arm-1",
                    name="arm",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    config={"chain": {"next": "arm-2"}},
                )
            )
            session.add(
                InstanceMapping(
                    mapping_id="map-arm-1",
                    source_id="arm-1",
                    external_user_id="arm-1",
                    agent_instance_id=predecessor,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={
                        "bound_to_caller": True,
                        "caller_instance_id": predecessor,
                    },
                )
            )
            session.commit()

        class _ReboundRepo(source_repo_module.SQLModelSourceRepository):
            """The TOCTOU: between the LIST and the CANCEL the arm was
            re-bound to another LIVE instance Q."""

            def get_instance_mapping(self, source_id, external_user_id):
                row = super().get_instance_mapping(source_id, external_user_id)
                if row is None or source_id != "arm-1":
                    return row
                return InstanceMapping(
                    mapping_id=row.mapping_id,
                    source_id=source_id,
                    external_user_id=external_user_id,
                    agent_instance_id=other_live,
                    agent_id=row.agent_id,
                    agent_dir=row.agent_dir,
                    mapping_metadata=dict(row.mapping_metadata or {}),
                )

        monkeypatch.setattr(
            source_repo_module, "SQLModelSourceRepository", _ReboundRepo
        )

        outcomes = await release_handle("schedule_configs", predecessor, engine)
        statuses = {outcome.status for outcome in outcomes}
        assert "not_released_rebound_to_other" in statuses, (
            "a scan-time re-bound arm must be recorded as a DECIDED "
            f"non-release (statuses={sorted(statuses)})"
        )
        # the arm is NOT cancelled — Q's standing duty is intact
        with Session(engine) as session:
            row = session.get(SourceConfig, "arm-1")
        assert row.status == SourceStatus.RUNNING.value, (
            f"the re-bound arm must survive UN-cancelled (status={row.status})"
        )
        assert row.enabled is True, (
            "the re-bound arm must stay ENABLED — Q's standing duty is intact"
        )

    async def test_an_arm_rebound_between_the_scan_and_its_cancel_survives(
        self, monkeypatch
    ):
        """A2 (code-review fix pass) — the TOCTOU is BETWEEN the scan and
        the CANCEL, not only at scan time.

        ``_rescan_arms`` sees the arm still bound to P (call #1); a
        ``_reuse_alarm`` re-bind to another LIVE instance Q lands between
        that snapshot and the per-cancel re-resolve (call #2). The arm
        must be SKIPPED (never cancelled), the skip RECORDED as
        ``not_released_rebound_to_other`` (receipt + counter), and Q's
        standing duty left intact. Mutation P-REBIND-SKIP removes the
        per-cancel re-read ⇒ ``cancel_schedule`` fires ⇒ RED.
        """
        import daemon.repositories.source.repository as source_repo_module
        import daemon.services.scheduling_service as scheduling_service_module
        import daemon.services.supersession as supersession_module
        from daemon.repositories.source.models import (
            InstanceMapping,
            SourceConfig,
            SourceStatus,
        )
        from daemon.services.supersession_release import (
            SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN,
            release_handle,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        other_live = seed_instance(engine, status="running")
        with Session(engine) as session:
            session.add(
                SourceConfig(
                    source_id="arm-1",
                    name="arm",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    config={"chain": {"next": "arm-2"}},
                )
            )
            session.add(
                InstanceMapping(
                    mapping_id="map-arm-1",
                    source_id="arm-1",
                    external_user_id="arm-1",
                    agent_instance_id=predecessor,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={
                        "bound_to_caller": True,
                        "caller_instance_id": predecessor,
                    },
                )
            )
            session.commit()

        class _RebindBetweenScanAndCancelRepo(
            source_repo_module.SQLModelSourceRepository
        ):
            """Call #1 (the scan) → still P-bound; call #2 (the per-cancel
            re-read) → re-bound to the other LIVE instance Q."""

            def __init__(self, eng):
                super().__init__(eng)
                self.mapping_reads = 0

            def get_instance_mapping(self, source_id, external_user_id):
                row = super().get_instance_mapping(source_id, external_user_id)
                if row is None or source_id != "arm-1":
                    return row
                self.mapping_reads += 1
                if self.mapping_reads == 1:
                    return row
                return InstanceMapping(
                    mapping_id=row.mapping_id,
                    source_id=source_id,
                    external_user_id=external_user_id,
                    agent_instance_id=other_live,
                    agent_id=row.agent_id,
                    agent_dir=row.agent_dir,
                    mapping_metadata=dict(row.mapping_metadata or {}),
                )

        monkeypatch.setattr(
            source_repo_module,
            "SQLModelSourceRepository",
            _RebindBetweenScanAndCancelRepo,
        )

        cancelled: list[str] = []

        async def _fake_cancel(source_id):
            cancelled.append(source_id)

        monkeypatch.setattr(
            scheduling_service_module, "cancel_schedule", _fake_cancel
        )
        emitted: list[tuple[str, str]] = []
        monkeypatch.setattr(
            supersession_module,
            "emit_not_released",
            lambda handle, reason: emitted.append((handle, reason)),
        )

        outcomes = await release_handle("schedule_configs", predecessor, engine)

        assert "not_released_rebound_to_other" in {
            outcome.status for outcome in outcomes
        }, "the per-cancel re-resolve must record the decided non-release"
        assert cancelled == [], "the live arm (now Q's) must NOT be cancelled"
        assert emitted == [("schedule_configs", SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN)], (
            f"the rebound counter must be emitted for the skipped arm: {emitted}"
        )
        # Q's standing duty is intact: the arm is still armed.
        with Session(engine) as session:
            row = session.get(SourceConfig, "arm-1")
        assert row.status == SourceStatus.RUNNING.value
        assert row.enabled is True


class TestR13CarrierRebind:
    async def test_a_carrier_rebound_between_the_scan_and_its_reset_survives(
        self, monkeypatch
    ):
        """R13 (fix round 2) — the carrier reset is BINDING-CHECKED, not
        handle-only.

        ``_release_schedule_executions`` snapshots the bound arms with
        ``_rescan_arms`` (call #1: still P-bound), then — IMMEDIATELY
        before each ``apply_scheduler_defer_state`` reset — must re-read
        the arm's C1 mapping (call #2). A ``_reuse_alarm`` re-bind to the
        other LIVE instance Q lands between the snapshot and the reset:
        Q's deferral carrier (``_defer_message_id``/``_defer_since``/
        ``_defer_count``) must SURVIVE (never reset), the skip recorded as
        ``not_released_rebound_to_other`` (receipt + counter), and
        ``carriers_cleared`` must EXCLUDE it.

        Non-vacuous: TWO sequenced mapping reads (scan-time = P,
        per-reset = Q) — a single mock cannot express the window. Mutation
        P-R13-CARRIER-REBIND removes the per-reset re-read ⇒ Q's carrier
        is reset ⇒ RED.
        """
        import daemon.repositories.source.repository as source_repo_module
        import daemon.services.supersession as supersession_module
        from daemon.repositories.source.models import (
            InstanceMapping,
            SourceConfig,
            SourceStatus,
        )
        from daemon.services.supersession_release import (
            SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN,
            release_handle,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        other_live = seed_instance(engine, status="running")
        with Session(engine) as session:
            session.add(
                SourceConfig(
                    source_id="arm-1",
                    name="arm",
                    source_type="scheduler",
                    enabled=True,
                    status=SourceStatus.RUNNING.value,
                    config={
                        "_defer_message_id": "m-deferred",
                        "_defer_since": "2026-12-13T11:00:00+00:00",
                        "_defer_count": 3,
                    },
                )
            )
            session.add(
                InstanceMapping(
                    mapping_id="map-arm-1",
                    source_id="arm-1",
                    external_user_id="arm-1",
                    agent_instance_id=predecessor,
                    agent_id="leader",
                    agent_dir="/tmp/leader",
                    mapping_metadata={
                        "bound_to_caller": True,
                        "caller_instance_id": predecessor,
                    },
                )
            )
            session.commit()

        class _RebindBetweenScanAndResetRepo(
            source_repo_module.SQLModelSourceRepository
        ):
            """Call #1 (the scan) → still P-bound; call #2 (the per-reset
            re-read) → re-bound to the other LIVE instance Q. Every reset
            write is recorded so the test proves it was SKIPPED."""

            def __init__(self, eng):
                super().__init__(eng)
                self.mapping_reads = 0
                self.reset_calls: list[str] = []

            def get_instance_mapping(self, source_id, external_user_id):
                row = super().get_instance_mapping(source_id, external_user_id)
                if row is None or source_id != "arm-1":
                    return row
                self.mapping_reads += 1
                if self.mapping_reads == 1:
                    return row
                return InstanceMapping(
                    mapping_id=row.mapping_id,
                    source_id=source_id,
                    external_user_id=external_user_id,
                    agent_instance_id=other_live,
                    agent_id=row.agent_id,
                    agent_dir=row.agent_dir,
                    mapping_metadata=dict(row.mapping_metadata or {}),
                )

            def apply_scheduler_defer_state(self, source_id, **kwargs):
                self.reset_calls.append(source_id)
                return super().apply_scheduler_defer_state(source_id, **kwargs)

        instantiated: list[_RebindBetweenScanAndResetRepo] = []

        def _make_repo(eng):
            repo = _RebindBetweenScanAndResetRepo(eng)
            instantiated.append(repo)
            return repo

        monkeypatch.setattr(
            source_repo_module, "SQLModelSourceRepository", _make_repo
        )
        emitted: list[tuple[str, str]] = []
        monkeypatch.setattr(
            supersession_module,
            "emit_not_released",
            lambda handle, reason: emitted.append((handle, reason)),
        )

        outcomes = await release_handle("schedule_executions", predecessor, engine)

        # the skip is recorded, and carriers_cleared EXCLUDES it
        statuses = {outcome.status for outcome in outcomes}
        assert "not_released_rebound_to_other" in statuses, (
            "the per-reset re-resolve must record the decided non-release: "
            f"{[o.status for o in outcomes]}"
        )
        summary = outcomes[0]
        assert "carriers_cleared=0" in summary.note, summary.note
        assert "rebound=1" in summary.note, summary.note
        assert summary.count == 0, summary.count
        assert emitted == [
            ("schedule_executions", SUPERSEDE_NOT_RELEASED_REBOUND_TOKEN)
        ], f"the rebound counter must be emitted for the skipped carrier: {emitted}"
        # the carrier reset was SKIPPED entirely (never reached the write)
        assert instantiated, "the repository double was never constructed"
        assert instantiated[0].reset_calls == [], (
            f"Q's carrier must NOT be reset: {instantiated[0].reset_calls}"
        )
        # Q's deferral carrier survives verbatim
        with Session(engine) as session:
            row = session.get(SourceConfig, "arm-1")
            config = dict(row.config or {})
        assert config.get("_defer_message_id") == "m-deferred", config
        assert config.get("_defer_since") == "2026-12-13T11:00:00+00:00", config
        assert config.get("_defer_count") == 3, config


# ═════════════════════════════════════════════════════════════════════════
# P-S5BPRE-ORDER (§2.3's B6 ruling — code-review D2)
# The act-level CALL-ORDER pin: tombstone (S5a) → forward (S5b-pre) →
# teardown's message_queue DELETE (S5b). The forward is strictly before
# the delete, so a queued chat row can never be destroyed before it is
# forwarded. Mutation P-S5BPRE-ORDER swaps the two ⇒ RED.
#
# NOTE (dispatcher parenthetical vs plan): the brief's aside said
# "forwarded BEFORE the tombstone is written"; §2.3's normative order is
# S5a tombstone → S5b-pre forward → S5b delete. THIS pin asserts the
# PLAN's order (tombstone first), which is what the implementation does.
# ═════════════════════════════════════════════════════════════════════════


async def _no_releases(_predecessor_instance_id: str):
    return []


class TestPS5bpPreOrder:
    async def test_the_forward_precedes_the_teardowns_message_queue_delete(self):
        from daemon.repositories.message_queue.models import MessageQueue
        from daemon.services.supersession import run_supersession_act
        from daemon.services.supersession_teardown import (
            BAND_MESSAGE_QUEUE,
            forward_pre_t_chat_rows,
            release_band_effect,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="running")
        successor = seed_instance(engine, status="idle")
        _queue_row(engine, instance_id=predecessor, message_id="chat-1", source="discord:u1")
        _queue_row(engine, instance_id=predecessor, message_id="sched-1", source="scheduler")

        order: list[str] = []
        rows_at_teardown_entry: set[str] = set()

        async def _forward():
            order.append("forward")
            # S5a precedes S5b-pre: the tombstone is already committed.
            from tests.unit._supersession_testkit import supersession_row

            assert supersession_row(engine, predecessor) is not None, (
                "the tombstone (S5a) must be committed BEFORE the forward (S5b-pre)"
            )
            return forward_pre_t_chat_rows(
                engine,
                predecessor_instance_id=predecessor,
                successor_instance_id=successor,
            )

        async def _teardown(_instance_id: str):
            order.append("teardown")
            # Capture the queue state AT TEARDOWN ENTRY — before its DELETE.
            with Session(engine) as session:
                rows = session.exec(
                    select(MessageQueue).where(MessageQueue.instance_id == predecessor)
                ).all()
            rows_at_teardown_entry.update(row.message_id for row in rows)
            release_band_effect(engine, predecessor, BAND_MESSAGE_QUEUE)

        await run_supersession_act(
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
            binding_source_id="src-1",
            binding_external_user_id="user-1",
            engine=engine,
            terminate_fn=_teardown,
            forward_fn=_forward,
            release_resolver=_no_releases,
        )

        assert order == ["forward", "teardown"], (
            "P-S5BPRE-ORDER: the S5b-pre forward MUST run before the "
            f"teardown's message_queue DELETE (observed order={order})"
        )
        assert "chat-1" not in rows_at_teardown_entry, (
            "the queued chat row must have ALREADY left the predecessor "
            "when the teardown's queue delete runs"
        )
        with Session(engine) as session:
            surviving = {row.message_id: row for row in session.exec(select(MessageQueue)).all()}
        assert surviving["chat-1"].instance_id == successor, (
            "the forwarded chat row must live on the successor"
        )
        assert "sched-1" not in surviving, (
            "the machine-origin row is dropped by the teardown's delete"
        )
