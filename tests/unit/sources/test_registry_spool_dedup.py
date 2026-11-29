"""Seam A3 — registry dedupes only delivered rows.

Drives the REAL ``SourceRegistry._handle_message`` with a fake spool and
a fake durable substrate. The substrate's genuine dedup hit calls the
REAL ``compensate_dedup_hit`` (fake task/queue repos), so "exactly ONE
Task survives" is measured on the real compensation path.

AC-A3.1/2/3/4/5/7 are here; AC-A3.6's byte-identity pins live in
``test_intake_spool.py`` (one home, A2 commit).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from daemon.services.instance_messaging import compensate_dedup_hit

SID = "tg-1"
EID = "m-1"
KEY = f"inbound:{SID}:{EID}"


class _Result:
    def __init__(self, job_id, idempotency_key):
        self.job_id = job_id
        self.message_id = f"mq-{job_id}"
        self.idempotency_key = idempotency_key


class _FakeTaskRepo:
    def __init__(self, substrate):
        self.substrate = substrate
        self.cancel_calls = []

    def cancel_task(self, task_id, reason):
        self.cancel_calls.append(task_id)
        for task in self.substrate.tasks:
            if task["id"] == task_id:
                task["status"] = "cancelled"


class _FakeQueueRepo:
    def __init__(self, substrate):
        self.substrate = substrate
        self.delete_calls = []

    def delete(self, message_id):
        self.delete_calls.append(message_id)
        self.substrate.mq = [m for m in self.substrate.mq if m != message_id]


class _FakeSpool:
    def __init__(self):
        self.state = {}
        self.calls = []
        self.fail_mark = False

    def spool_inbound(self, source_id, external_message_id, *, payload, edit_token=None):
        self.calls.append(("spool_inbound", source_id, external_message_id, payload))
        state = self.state.get(external_message_id)
        if state is None:
            self.state[external_message_id] = "marked"
            return "new"
        return "dedup" if state == "enqueued" else "redrive"

    def mark_enqueued(self, source_id, external_message_id, *, instance_id=None):
        self.calls.append(("mark_enqueued", source_id, external_message_id, instance_id))
        if self.fail_mark:
            raise RuntimeError("mark_enqueued crash")
        self.state[external_message_id] = "enqueued"

    def check_and_mark_processed(self, *a, **k):
        raise AssertionError("CG-2: the bool contract must NOT be called by the registry")

    def get_instance_mapping(self, *a, **k):
        return None


class _Substrate:
    """Fake durable enqueue with the REAL compensation on a genuine hit."""

    def __init__(self):
        self.jobs = {}
        self.tasks = []
        self.mq = []
        self.enqueue_calls = []
        self.last_returned = None
        self.compensations = []
        self.cancel_job_calls = []
        self.fail_next = None  # "before" | "after" | None
        self.task_repo = _FakeTaskRepo(self)
        self.queue_repo = _FakeQueueRepo(self)
        self.config = SimpleNamespace(agents=SimpleNamespace(directory="/agents"))
        self.mission_record_service = None

    def get_instance_info(self, _iid):
        return {"status": "idle"}

    async def enqueue_message_job(self, **kwargs):
        self.enqueue_calls.append(kwargs)
        if self.fail_next == "before":
            self.fail_next = None
            raise RuntimeError("crash BEFORE enqueue commit")
        key = kwargs.get("idempotency_key")
        task_id = len(self.tasks) + 1
        job_id = f"job-{task_id}"
        msg_id = f"mq-{task_id}"
        self.tasks.append({"id": task_id, "status": "pending", "key": key})
        self.mq.append(msg_id)
        result = None
        if key in self.jobs:
            prior = self.jobs[key]
            if prior["status"] == "done":
                # Terminal/TTL fallback REWRITES the key ⇒ masquerade.
                # Non-scheduler keys: masquerade DISABLED ⇒ NO compensation.
                rewritten = f"{key}#synthetic"
                self.jobs[rewritten] = {"job_id": job_id, "status": "queued"}
                result = _Result(job_id, rewritten)
            else:
                comp = await compensate_dedup_hit(
                    task_repo=self.task_repo,
                    queue_repository=self.queue_repo,
                    phantom_task_id=task_id,
                    phantom_message_id=msg_id,
                    real_job_id=prior["job_id"],
                    local_job_id=job_id,
                    cancel_job_fn=None,
                    masquerade=False,
                )
                self.compensations.append(comp)
                result = _Result(prior["job_id"], key)
        else:
            self.jobs[key] = {"job_id": job_id, "status": "queued"}
            result = _Result(job_id, key)
        if self.fail_next == "after":
            self.fail_next = None
            raise RuntimeError("crash AFTER enqueue commit")
        self.last_returned = result
        return result

    def live_tasks(self):
        return [t for t in self.tasks if t["status"] == "pending"]


def _registry(monkeypatch, spool, substrate):
    from unittest.mock import AsyncMock

    from daemon.sources.mapper import InstanceMapper
    from daemon.sources.registry import SourceRegistry

    monkeypatch.setattr(
        "daemon.sources.registry.resolve_or_mint_fail_open",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "daemon.sources.registry.attach_founding_message_fail_open",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        InstanceMapper,
        "get_or_create_instance",
        AsyncMock(return_value="inst-1"),
    )
    registry = SourceRegistry(spool, substrate)
    registry.get = lambda _sid: None  # source_type=None ⇒ durable path
    return registry


def _msg():
    from daemon.sources.base import IncomingMessage

    return IncomingMessage(
        external_user_id="u-1",
        content="hello world",
        source_id=SID,
        metadata={"message_id": EID},
    )


# ── AC-A3.4 — the key is opt-in; every other caller is unchanged ───────


def test_a3_4_messaging_service_has_zero_hunks_and_default_none_key():
    import subprocess

    root = Path(__file__).resolve().parents[3]
    subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", "daemon/services/instance_messaging.py"],
        cwd=root,
        check=True,
    )
    src = (root / "daemon" / "services" / "instance_messaging.py").read_text(
        encoding="utf-8"
    )
    # The kwarg stays OPTIONAL with default None — callers that pass no
    # key are byte-identical in behavior (D4 scheduler lane is the only
    # pre-existing key source).
    assert "idempotency_key: str | None = None," in src


# ── AC-A3.5 — the CG-2 blackout control (M-A3-c) ───────────────────────


@pytest.mark.asyncio
async def test_a3_5_new_is_processed_enqueued_redelivery_is_not(monkeypatch):
    spool, sub = _FakeSpool(), _Substrate()
    reg = _registry(monkeypatch, spool, sub)
    await reg._handle_message(SID, _msg())
    assert len(sub.enqueue_calls) == 1  # first delivery REACHES the handler
    assert sub.enqueue_calls[0]["idempotency_key"] == KEY
    spool.state[EID] = "enqueued"
    before = len(sub.enqueue_calls)
    await reg._handle_message(SID, _msg())
    assert len(sub.enqueue_calls) == before  # healthy redelivery is SKIPPED


# ── AC-A3.3 — the DEBUG dedup line carries both ids ────────────────────


@pytest.mark.asyncio
async def test_a3_3_dedup_line_carries_source_and_external_id(monkeypatch, caplog):
    spool, sub = _FakeSpool(), _Substrate()
    spool.state[EID] = "enqueued"
    reg = _registry(monkeypatch, spool, sub)
    with caplog.at_level("DEBUG"):
        await reg._handle_message(SID, _msg())
    lines = [r.getMessage() for r in caplog.records if r.levelname == "DEBUG"]
    assert any(SID in line and EID in line for line in lines)
    assert sub.enqueue_calls == []


# ── AC-A3.2 — crash BEFORE the enqueue commit (the original defect) ────


@pytest.mark.asyncio
async def test_a3_2_crash_before_enqueue_redrives_and_enqueues(monkeypatch):
    spool, sub = _FakeSpool(), _Substrate()
    reg = _registry(monkeypatch, spool, sub)
    sub.fail_next = "before"
    await reg._handle_message(SID, _msg())  # logs + returns (no delivery)
    assert spool.state[EID] == "marked"
    assert spool.spool_inbound(SID, EID, payload={}) == "redrive"
    await reg._handle_message(SID, _msg())
    assert len(sub.live_tasks()) == 1
    assert spool.state[EID] == "enqueued"


# ── AC-A3.1 — crash AFTER the commit ⇒ genuine dedup hit ⇒ ONE Task ────


@pytest.mark.asyncio
async def test_a3_1_crash_after_commit_compensates_to_one_task(monkeypatch):
    """M-A3-a (mark-before-delivery) and M-A3-b (drop the key) must RED."""
    spool, sub = _FakeSpool(), _Substrate()
    reg = _registry(monkeypatch, spool, sub)
    sub.fail_next = "after"
    await reg._handle_message(SID, _msg())
    assert spool.state[EID] == "marked"  # crash before mark_enqueued
    assert len(sub.live_tasks()) == 1  # the original delivery survives

    await reg._handle_message(SID, _msg())  # redrive
    assert sub.enqueue_calls[-1]["idempotency_key"] == KEY
    assert len(sub.compensations) == 1  # compensate_dedup_hit actually ran
    assert sub.task_repo.cancel_calls  # phantom Task-B cancelled
    assert len(sub.live_tasks()) == 1  # exactly ONE Task survives
    assert spool.state[EID] == "enqueued"


# ── AC-A3.7 — redrive against a TERMINAL JobItem (accepted edge) ───────


@pytest.mark.asyncio
async def test_a3_7_terminal_original_is_a_visible_second_delivery(monkeypatch):
    spool, sub = _FakeSpool(), _Substrate()
    reg = _registry(monkeypatch, spool, sub)
    sub.fail_next = "after"  # original committed but mark never ran
    await reg._handle_message(SID, _msg())
    sub.jobs[KEY]["status"] = "done"  # the original JobItem reached done

    await reg._handle_message(SID, _msg())
    assert sub.enqueue_calls[-1]["idempotency_key"] == KEY  # (a) same key
    assert sub.last_returned.idempotency_key != KEY  # (b) substrate REWROTE it
    assert KEY + "#synthetic" in sub.jobs  # the masquerade row exists
    assert sub.compensations == []  # (c) compensate_dedup_hit NEVER called
    assert len(sub.live_tasks()) == 2  # (d) SECOND delivery is observable
    assert len(sub.mq) == 2
    assert spool.state[EID] == "enqueued"  # (e) payload cleared


# ── F1 — id-less, non-/new inbound mints a stamp with key is None ──────


@pytest.mark.asyncio
async def test_f1_id_less_inbound_mints_none_key_stamp(monkeypatch):
    from daemon.sources.base import IncomingMessage
    from daemon.sources.mapper import InstanceMapper

    spool = _FakeSpool()
    sub = _Substrate()
    reg = _registry(monkeypatch, spool, sub)

    msg = IncomingMessage(
        external_user_id="u-1",
        content="hello world",
        source_id=SID,
        metadata={},  # no message_id -> id-less inbound
    )

    await reg._handle_message(SID, msg)

    # The minted stamp must reach the mapper with key=None, never the
    # degenerate "inbound:{sid}:None" string.
    call = InstanceMapper.get_or_create_instance.call_args
    stamp = call.kwargs.get("dispatch_intent") or call.args[-1] if call.args else None
    # find dispatch_intent in kwargs
    stamp = call.kwargs["dispatch_intent"]
    assert stamp["key"] is None
    assert stamp["key"] != f"inbound:{SID}:None"
