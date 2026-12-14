"""PHASE 8 — the typed refusal transport + its caller dispositions (plan §3.4).

Assignment (§10.4): the typed exception at G1, the machine callers' branch
(drop-no-compensate / delete-row / don't-arm), the chat path's
TRANSLATE-not-swallow obligation, the audit-row BOUND, ``P-REFUSAL-TYPE``
and **P-LOG-BOUND** (2 lines per 60 s tumbling window).

Lane: in-memory SQLite; NO DB, NO NETWORK, NO DAEMON BOOT.
Base leg: every test imports its supersession symbol inside the test body →
RED (ImportError) on the base export.
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.unit._supersession_testkit import (
    count_rows,
    make_engine,
    make_manager,
    seed_instance,
    write_supersession_row,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _parse(relpath: str) -> ast.Module:
    return ast.parse((REPO_ROOT / relpath).read_text())


def _function(module: ast.Module, name: str):
    for node in ast.walk(module):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function {name!r} not found")


# ═════════════════════════════════════════════════════════════════════════
# P-REFUSAL-TYPE — the typed transport
# ═════════════════════════════════════════════════════════════════════════


class TestTheTypedTransport:
    def test_the_refusal_is_a_distinct_type_not_a_generic_runtime_error(self):
        from daemon.services.supersession import SupersededTargetRefused

        assert issubclass(SupersededTargetRefused, Exception)
        assert not issubclass(SupersededTargetRefused, RuntimeError)
        exc = SupersededTargetRefused(
            "text", token="superseded-target-refused", source_class="machine"
        )
        assert exc.token == "superseded-target-refused"
        assert exc.source_class == "machine"
        assert exc.superseded_by is None and exc.act_id is None

    def test_the_read_error_variant_uses_the_distinct_token(self):
        from daemon.services.supersession import (
            SUPERSEDED_TOKEN,
            SUPERSESSION_READ_FAILED_TOKEN,
        )

        assert SUPERSESSION_READ_FAILED_TOKEN == "supersession-read-failed"
        assert SUPERSESSION_READ_FAILED_TOKEN != SUPERSEDED_TOKEN

    @pytest.mark.parametrize(
        "relpath",
        [
            "daemon/services/work_notifier.py",
            "daemon/services/schedule_fire_watch.py",
            "daemon/services/task_processor.py",
        ],
    )
    def test_no_machine_caller_recovers_the_token_by_string_comparison(self, relpath):
        """The token rides the exception STRUCTURALLY; a caller that regex-
        or substring-matched it would break the moment the wording moved."""
        module = _parse(relpath)
        offenders = []
        for node in ast.walk(module):
            if isinstance(node, ast.Compare):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                        if "superseded-target-refused" in sub.value:
                            offenders.append(node.lineno)
        assert offenders == [], (
            f"{relpath} compares against the refusal token as a string "
            f"at lines {offenders}"
        )

    def test_the_notifier_branches_on_the_type(self):
        module = _parse("daemon/services/work_notifier.py")
        func = _function(module, "notify_work_watchers")
        text = ast.unparse(func)
        assert "isinstance(enq_err, SupersededTargetRefused)" in text


# ═════════════════════════════════════════════════════════════════════════
# The machine callers' three dispositions
# ═════════════════════════════════════════════════════════════════════════


class TestMachineCallerDispositions:
    def test_s13_drops_the_row_without_compensating(self):
        """work_notifier: superseded + machine ⇒ DROP (no compensation
        UPSERT); every other error class still compensates."""
        module = _parse("daemon/services/work_notifier.py")
        func = _function(module, "notify_work_watchers")
        typed_branches = [
            node
            for node in ast.walk(func)
            if isinstance(node, ast.If)
            and "SupersededTargetRefused" in ast.unparse(node.test)
        ]
        assert typed_branches, "the S13 typed branch must exist"
        for branch in typed_branches:
            body = ast.unparse(ast.Module(body=branch.body, type_ignores=[]))
            assert "continue" in body, "the typed branch must DROP the row"
            assert "failed_claimed.append" not in body, (
                "the typed branch must NOT compensate"
            )
        # the generic arm still compensates (at-least-once preserved)
        assert "failed_claimed.append(watcher)" in ast.unparse(func)

    def test_b30_deletes_the_watch_rows_on_a_typed_machine_refusal(self):
        module = _parse("daemon/services/work_notifier.py")
        func = _function(module, "_enqueue_for_watchers")
        text = ast.unparse(func)
        assert "isinstance(enq_err, SupersededTargetRefused)" in text
        assert "remove_watch" in text, "the B30 lane must delete the row"
        # the typed branch deletes; the generic arm leaves the row untouched
        typed = [
            node
            for node in ast.walk(func)
            if isinstance(node, ast.If)
            and "SupersededTargetRefused" in ast.unparse(node.test)
        ]
        assert typed
        assert "remove_watch" in ast.unparse(
            ast.Module(body=typed[0].body, type_ignores=[])
        )

    async def test_b29_does_not_arm_a_watch_for_a_superseded_creator(self):
        from daemon.services.schedule_fire_watch import arm_creator_watch

        engine = make_engine()
        creator = seed_instance(engine, status="running")
        recipient = seed_instance(engine, status="idle")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine,
            predecessor_instance_id=creator,
            successor_instance_id=successor,
        )

        armed_rows: list[tuple] = []

        class _WatcherRepo:
            def count_watches_for_instance(self, instance_id: str) -> int:
                return 0

            def add_watch(self, job_id, instance_id, events):
                armed_rows.append((job_id, instance_id, tuple(events)))

        manager = make_manager(engine, _watcher_repo=_WatcherRepo())

        result = await arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": creator},
            recipient_instance_id=recipient,
        )
        assert result.armed is False
        assert result.reason == "superseded_creator"
        assert armed_rows == [], "a superseded creator must get NO new watch row"

        # the control: a non-superseded creator still arms
        other = seed_instance(engine, status="running")
        control = await arm_creator_watch(
            manager,
            schedule_config={"creator_instance_id": other},
            recipient_instance_id=recipient,
        )
        assert control.armed is True
        assert len(armed_rows) == 1


class TestTheChatPathTranslatesNeverSwallows:
    def test_the_typed_arm_precedes_the_generic_except(self):
        module = _parse("daemon/sources/registry.py")
        func = _function(module, "_handle_message")
        handlers = []
        for node in ast.walk(func):
            if isinstance(node, ast.Try):
                for handler in node.handlers:
                    label = (
                        ast.unparse(handler.type) if handler.type is not None else "BARE"
                    )
                    handlers.append(label)
        assert "SupersededBindingRefusal" in handlers
        assert "Exception" in handlers
        assert handlers.index("SupersededBindingRefusal") < handlers.index("Exception")

    async def test_the_translation_sends_the_verbatim_product_string(self):
        from daemon.services.supersession import SUPERSEDED_SESSION_PRODUCT_STRING
        from daemon.sources.mapper import SupersededBindingRefusal
        from daemon.sources.registry import SourceRegistry

        sent: list[object] = []
        marked: list[tuple] = []

        class _Adapter:
            source_type = "discord"

            async def send(self, message):
                sent.append(message)

        class _SourceRepo:
            def mark_enqueued(self, source_id, external_message_id, instance_id=None):
                marked.append((source_id, external_message_id, instance_id))

        registry = SourceRegistry.__new__(SourceRegistry)
        registry._source_repo = _SourceRepo()
        registry.get = lambda source_id: _Adapter()

        refusal = SupersededBindingRefusal(
            "superseded binding's successor row is gone",
            token="superseded-target-refused",
            source_id="src-1",
            external_user_id="user-1",
            predecessor_instance_id="pred-1",
        )
        await registry._translate_superseded_refusal(
            "src-1", "user-1", "ext-msg-1", refusal
        )

        assert len(sent) == 1, "the user must SEE the refusal — never silence"
        assert sent[0].content == SUPERSEDED_SESSION_PRODUCT_STRING
        assert marked == [("src-1", "ext-msg-1", "")]

    def test_the_product_string_is_the_verbatim_2_10_b_wording(self):
        from daemon.services.supersession import SUPERSEDED_SESSION_PRODUCT_STRING

        assert SUPERSEDED_SESSION_PRODUCT_STRING == (
            "⚠ This session has been superseded — its instance was stopped and "
            "replaced, so your message was not delivered. Please send it again; "
            "it will reach the current session. If the problem persists, start a "
            "new session with `/new`."
        )


# ═════════════════════════════════════════════════════════════════════════
# The audit-row BOUND (§3.4 item 5)
# ═════════════════════════════════════════════════════════════════════════


class TestTheAuditRowBound:
    def test_tool_refusals_are_not_coalesced_but_internal_fanout_writes_none(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        for _ in range(5):
            with pytest.raises(SupersededTargetRefused):
                refuse_if_superseded(
                    instance_id=predecessor,
                    site="instance_nudge",
                    surface="B2",
                    engine=engine,
                    source="instance_ops:caller",
                    label="INSTANCE_NUDGE",
                    audit=True,
                    audit_action="instance_nudge_refusal",
                )
        assert count_rows(engine, "instance_ops_audit") == 5, (
            "the LEDGER is not rate-limited — only the LOG is"
        )

        for _ in range(5):
            with pytest.raises(SupersededTargetRefused):
                refuse_if_superseded(
                    instance_id=predecessor,
                    site="G1:_prepare_enqueued_message",
                    surface="G1",
                    engine=engine,
                    source="discord:user-1",
                    label="message enqueue",
                )
        assert count_rows(engine, "instance_ops_audit") == 5, (
            "internal fan-out must add NO row"
        )

    def test_an_audit_write_failure_never_masks_the_refusal(self):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )

        class _BrokenAuditRepo:
            def __init__(self, _engine):
                pass

            def write_refusal(self, **kwargs):
                raise RuntimeError("audit ledger unavailable (test double)")

        import daemon.repositories.instance_ops.repository as ops_repo_module

        original = ops_repo_module.InstanceOpsAuditRepository
        ops_repo_module.InstanceOpsAuditRepository = _BrokenAuditRepo
        try:
            with pytest.raises(SupersededTargetRefused):
                refuse_if_superseded(
                    instance_id=predecessor,
                    site="post_message",
                    surface="B10",
                    engine=engine,
                    source="api",
                    label="POST_MESSAGE",
                    audit=True,
                )
        finally:
            ops_repo_module.InstanceOpsAuditRepository = original


# ═════════════════════════════════════════════════════════════════════════
# P-LOG-BOUND — at most 2 lines per (instance, surface) per 60 s window
# ═════════════════════════════════════════════════════════════════════════


class TestPLogBound:
    def _refuse(self, module, instance_id: str, surface: str, clock):
        from daemon.services.supersession import (
            SupersededTargetRefused,
            refuse_if_superseded,
        )

        with pytest.raises(SupersededTargetRefused):
            refuse_if_superseded(
                instance_id=instance_id,
                site="log-bound",
                surface=surface,
                engine=module["engine"],
                source="discord:user-1",
                label="probe",
                clock=clock,
            )

    def test_ten_refusals_in_one_window_emit_at_most_two_lines(self, caplog):
        import daemon.services.supersession as sup

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        sup._refusal_log_windows.clear()

        now = [1000.0]
        with caplog.at_level(logging.WARNING, logger="daemon.services.supersession"):
            for _ in range(10):
                self._refuse(
                    {"engine": engine}, predecessor, "G1", lambda: now[0]
                )
            in_window = [r for r in caplog.records if r.levelno >= logging.WARNING]

        assert len(in_window) <= 2, [r.getMessage() for r in in_window]
        assert len(in_window) >= 1, "the FIRST refusal must always log"

        # the next refusal after expiry closes the window (one summary line)
        # and opens the next one (one first-refusal line)
        now[0] += sup.REFUSAL_LOG_WINDOW_SECONDS + 1
        with caplog.at_level(logging.WARNING, logger="daemon.services.supersession"):
            self._refuse({"engine": engine}, predecessor, "G1", lambda: now[0])
            after = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(after) <= 4
        assert any("refusal window closed" in r.getMessage() for r in after)
        sup._refusal_log_windows.clear()

    def test_the_counter_increments_on_every_refusal(self, monkeypatch):
        import daemon.services.supersession as sup

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        sup._refusal_log_windows.clear()

        emits: list[tuple] = []
        monkeypatch.setattr(
            sup,
            "_emit_counter",
            lambda name, value=1, **labels: emits.append((name, value, labels)),
        )
        for _ in range(4):
            self._refuse({"engine": engine}, predecessor, "G2", lambda: 5000.0)
        assert len(emits) == 4
        assert {e[0] for e in emits} == {sup.M3_METRIC_NAME}
        assert all(e[2] == {"surface": "G2"} for e in emits)
        sup._refusal_log_windows.clear()

    def test_the_log_store_is_never_the_fences_source_of_truth(self):
        import daemon.services.supersession as sup

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        write_supersession_row(
            engine, predecessor_instance_id=predecessor, successor_instance_id=successor
        )
        sup._refusal_log_windows.clear()
        # with the rate-limit store wiped, the fence still refuses
        self._refuse({"engine": engine}, predecessor, "G1", lambda: 9000.0)
        assert sup._refusal_log_windows, "the store is only a log rate-limiter"


# ═════════════════════════════════════════════════════════════════════════
# A4 (code-review fix pass) — the G1 ``SupersededTargetRefused`` CHAT arm:
# ZERO silently dropped user messages. The preferred path re-resolves the
# binding's CURRENT instance and delivers there; the fallback translates
# LOUDLY (the verbatim product string) — never a 500, never silence.
# ═════════════════════════════════════════════════════════════════════════

_SID = "telegram"
_EUID = "u-1"


class _SpoolAndMappingRepo:
    """Spool overrides + the REAL mapping/CAS reads (the auto-heal needs
    ``repoint_instance_mapping``, so everything but the spool delegates)."""

    def __init__(self, engine):
        from daemon.repositories.source.repository import SQLModelSourceRepository

        self._real = SQLModelSourceRepository(engine)
        self.marked: list[tuple] = []
        self.lost: list[tuple] = []

    def __getattr__(self, name):
        return getattr(self._real, name)

    def spool_inbound(
        self, source_id, external_message_id, *, payload=None, edit_token=None
    ):
        return "new"

    def mark_enqueued(self, source_id, external_message_id, *, instance_id=None):
        self.marked.append((source_id, external_message_id, instance_id))

    def mark_lost(
        self,
        source_id,
        external_message_id,
        *,
        instance_id=None,
        error_class=None,
    ):
        self.lost.append((source_id, external_message_id, instance_id, error_class))


def _seed_binding(engine, *, predecessor, binding_source=_SID, binding_user=_EUID):
    from daemon.repositories.source.models import InstanceMapping
    from sqlmodel import Session

    with Session(engine) as session:
        session.add(
            InstanceMapping(
                mapping_id="map-chat-1",
                source_id=_SID,
                external_user_id=_EUID,
                agent_instance_id=predecessor,
                agent_id="leader",
                agent_dir="/tmp/leader",
                mapping_metadata={},
            )
        )
        session.commit()


def _chat_registry(engine, monkeypatch, *, predecessor, successor):
    from types import SimpleNamespace as _NS

    import daemon.sources.registry as registry_module
    from daemon.services.supersession import SupersededTargetRefused
    from daemon.sources.mapper import InstanceMapper
    from daemon.sources.registry import SourceRegistry

    sent: list[object] = []
    enqueue_calls: list[dict] = []

    async def _send(message):
        sent.append(message)

    adapter = _NS(source_type="telegram", send=_send)

    async def enqueue_message_job(**kwargs):
        enqueue_calls.append(kwargs)
        if kwargs.get("instance_id") == predecessor:
            raise SupersededTargetRefused(
                "G1 refusal (test double)",
                token="superseded-target-refused",
                source_class="chat",
                superseded_by=successor,
            )
        return _NS(message_id="mq-1")

    manager = make_manager(
        engine,
        config=_NS(agents=_NS(directory="/agents")),
        mission_record_service=None,
        get_instance_info=lambda _iid: {"status": "idle"},
        has_live_graph_task=lambda _iid: False,
        set_injection=lambda *a, **k: None,
        enqueue_message_job=enqueue_message_job,
    )
    repo = _SpoolAndMappingRepo(engine)
    registry = SourceRegistry.__new__(SourceRegistry)
    registry._source_repo = repo
    registry._manager = manager
    registry.get = lambda _sid: adapter

    # the mapper must resolve to the predecessor (simulating the mapper
    # record read FAIL-OPENING while G1's own read succeeds — the exact
    # P-17 edge the A4 arm exists for).
    from unittest.mock import AsyncMock

    monkeypatch.setattr(
        InstanceMapper,
        "get_or_create_instance",
        AsyncMock(return_value=predecessor),
    )
    monkeypatch.setattr(
        registry_module, "resolve_or_mint_fail_open", lambda *a, **k: None
    )
    monkeypatch.setattr(
        registry_module, "attach_founding_message_fail_open", lambda *a, **k: None
    )
    monkeypatch.setattr(
        registry_module, "record_intake_loss", lambda **kwargs: None
    )

    def _msg():
        from daemon.sources.base import IncomingMessage

        return IncomingMessage(
            external_user_id=_EUID,
            content="hello",
            source_id=_SID,
            metadata={"telegram": {"message_id": "ext-1"}},
        )

    return registry, repo, enqueue_calls, sent, _msg


class TestA4TheG1ChatArm:
    def test_the_g1_typed_arm_also_precedes_the_generic_except(self):
        """Both typed refusals sit BEFORE the generic ``except Exception``
        arm — the G1 refusal must never be swallowed as a generic error."""
        module = _parse("daemon/sources/registry.py")
        func = _function(module, "_handle_message")
        handlers = []
        for node in ast.walk(func):
            if isinstance(node, ast.Try):
                for handler in node.handlers:
                    handlers.append(
                        ast.unparse(handler.type)
                        if handler.type is not None
                        else "BARE"
                    )
        assert "SupersededBindingRefusal" in handlers, (
            "the binding-refusal arm must be present BY TYPE in the handler "
            f"cascade (handlers={handlers})"
        )
        assert "SupersededTargetRefused" in handlers, (
            "the G1-refusal chat arm is missing — a chat message would be "
            "silently dropped by the generic arm"
        )
        assert handlers.index("SupersededTargetRefused") < handlers.index("Exception"), (
            "the typed G1 arm must sit BEFORE the generic ``except Exception`` "
            f"(handlers={handlers})"
        )

    async def test_a_g1_refused_chat_message_is_delivered_to_the_successor(
        self, monkeypatch
    ):
        """A4 — the zero-drop path: the binding's CURRENT instance is
        re-resolved (the mapper's §3.7 auto-heal completes the CAS re-point)
        and the message is re-delivered THERE — never dropped."""
        from daemon.repositories.source.repository import SQLModelSourceRepository

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, predecessor=predecessor)
        write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
            binding_source_id=_SID,
            binding_external_user_id=_EUID,
        )
        registry, repo, enqueue_calls, sent, make_msg = _chat_registry(
            engine, monkeypatch, predecessor=predecessor, successor=successor
        )

        await registry._handle_message(_SID, make_msg())

        targets = [call.get("instance_id") for call in enqueue_calls]
        assert targets == [predecessor, successor], (
            "the first enqueue is refused at G1; the re-route must deliver "
            f"to the successor (targets={targets})"
        )
        assert repo.marked == [(_SID, "ext-1", successor)], (
            "the spool row must be marked against the SUCCESSOR delivery"
        )
        assert sent == [], "the zero-drop path needs no product-string fallback"
        # the auto-heal completed the in-place CAS re-point
        assert (
            SQLModelSourceRepository(engine)
            .get_instance_mapping(_SID, _EUID)
            .agent_instance_id
            == successor
        )

    async def test_a_g1_refusal_with_no_live_target_is_translated_loudly(
        self, monkeypatch
    ):
        """A4 fallback: when no DIFFERENT live target can be resolved (here
        the record names a DIFFERENT binding key — the mapper's binding-key
        guard refuses the auto-heal), the chat arm sends the verbatim
        product string — never a 500, never silence."""
        from daemon.services.supersession import SUPERSEDED_SESSION_PRODUCT_STRING

        engine = make_engine()
        predecessor = seed_instance(engine, status="terminated")
        successor = seed_instance(engine, status="idle")
        _seed_binding(engine, predecessor=predecessor)
        write_supersession_row(
            engine,
            predecessor_instance_id=predecessor,
            successor_instance_id=successor,
            # a DIFFERENT binding key ⇒ the auto-heal must NOT re-point
            binding_source_id="some-other-src",
            binding_external_user_id="someone-else",
        )
        registry, repo, enqueue_calls, sent, make_msg = _chat_registry(
            engine, monkeypatch, predecessor=predecessor, successor=successor
        )

        await registry._handle_message(_SID, make_msg())

        assert [call.get("instance_id") for call in enqueue_calls] == [predecessor], (
            "with no DIFFERENT live target the message must NOT be re-routed "
            f"(targets={[call.get('instance_id') for call in enqueue_calls]})"
        )
        assert len(sent) == 1, "the user must SEE the refusal — never silence"
        assert sent[0].content == SUPERSEDED_SESSION_PRODUCT_STRING, (
            "the fallback must carry the VERBATIM product string "
            f"(got={sent[0].content!r})"
        )
        assert repo.lost, "the intake failure is still recorded (observability)"
