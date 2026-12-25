"""NONBLOCKING — owner-tap event-loop starvation proof (anomaly 730b2f9b).

These tests prove that the owner tap does NOT block the event loop while a
DB/filesystem read is gated: a ``threading.Event`` gate holds the blocked
double, the tap is launched as a task, and a 5×10 ms heartbeat MUST
complete within 1 s while the gate is held. Each parametrised case blocks
EXACTLY ONE blocking site (the DB boundary double, never the to_thread
mock), records the thread id at the double's entry, and asserts that the
recorded id differs from the event-loop thread's id.

On the BASE tree (pre-change) every case is RED: the blocking call runs
inline on the event loop, so ``asyncio.wait_for(heartbeat, 1.0)`` raises
``TimeoutError`` — the sensitivity proof. After the sibling's offload
lands, every case is GREEN.

The doubles call through to the original after the gate is released so the
tap still produces the findings the fixture implies. A 2.0 s safety timer
releases the gate if the test body never does (no hung worker thread).
"""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import owner_tap, storage
from daemon.services.disk_watchdog.owner_tap import NOTICE_KIND

# Import at module scope so SQLModel.metadata carries these tables when the
# conftest `engine` fixture calls create_all — the "real engine" leg needs
# the bash-spawn tables (the notice table is imported by the conftest).
from daemon.repositories.bash_spawn.models import (  # noqa: F401
    BashSpawnPathHint,
    BashSpawnRecord,
)
from .conftest import watchdog_config


# ── local fakes (modelled on test_owner_tap.py) ─────────────────────────


class FakeInstanceRepository:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def get(self, instance_id):
        for row in self.rows:
            if getattr(row, "instance_id", "") == instance_id:
                return row
        return None

    def list(self, **kwargs):
        return (list(self.rows), len(self.rows), False)


class FakeBashSpawnRepository:
    def __init__(self, rows=(), hints=()):
        self.rows = list(rows)
        self.hints = list(hints)

    def list_all(self):
        return list(self.rows)

    def list_recent_hints(self, limit=None):
        return list(self.hints)


class FakeBoard:
    def __init__(self):
        self.items = []

    def list_items(self, **kwargs):
        tag = kwargs.get("tag")
        items = [
            item
            for item in self.items
            if tag is None or tag in item.get("tags", [])
        ]
        return {"items": items, "count": len(items)}

    def update_item(self, **kwargs):
        item_id = kwargs.get("item_id")
        for item in self.items:
            if item.get("id") == item_id:
                if kwargs.get("body_md") is not None:
                    item["body_md"] = kwargs["body_md"]
                return dict(item)
        raise KeyError(item_id)

    def create_item(self, **kwargs):
        item = {
            "id": f"board-{len(self.items) + 1}",
            "title": kwargs.get("title", ""),
            "body_md": kwargs.get("body_md", ""),
            "tags": list(kwargs.get("tags") or []),
            "status": "todo",
            "created_by_instance": kwargs.get("created_by_instance", ""),
        }
        self.items.append(item)
        return item


class FakeManager:
    def __init__(self, *, instances=(), spawn_rows=(), hints=(), engine=None, board=True):
        self.engine = engine
        self._instance_repository = FakeInstanceRepository(instances)
        self._bash_spawn_repository = FakeBashSpawnRepository(spawn_rows, hints)
        self._board_service = FakeBoard() if board else None
        self.delivered = []

    @property
    def board_service(self):
        return self._board_service

    async def enqueue_message_job(self, instance_id, message, **kwargs):
        self.delivered.append(
            {"instance_id": instance_id, "message": message, **kwargs}
        )
        return {"status": "queued"}


class FakeFences:
    def __init__(self, population="host:/"):
        self._population = population

    def population(self):
        return self._population


class FakeService:
    def __init__(self, *, engine, manager, config=None):
        self.engine = engine
        self.manager = manager
        self.config = config or watchdog_config(
            owner_notice_enabled=True, owner_size_floor_bytes=10
        )
        self.fences = FakeFences()


def _spawn_row(*, tracking_id="track-abc123", instance_id="inst-owner-1"):
    return SimpleNamespace(
        tracking_id=tracking_id,
        instance_id=instance_id,
        command_sanitized="bash -lc /bin/true",
        created_at="2026-12-22T18:00:00+00:00",
    )


def _live_instance(instance_id="inst-owner-1", status="idle"):
    """A live (non-terminal) owner instance.

    The DEFAULT status is ``idle``: under the D8 instance-status guard a
    notice to an owner whose status is ``running`` / ``waiting_children``
    is DEFERRED (outcome ``deferred-instance-busy``), never dropped. The
    delivery fixtures below therefore model an IDLE owner — the busy-owner
    deferral itself is pinned by test_owner_tap_instance_busy.py.
    """
    return SimpleNamespace(instance_id=instance_id, instance_metadata={}, status=status)


def _make_entry(tmp_path, *, name="entry.bin", size=4096):
    root = tmp_path / "tmp"
    root.mkdir(exist_ok=True)
    entry = root / name
    entry.write_bytes(b"x" * size)
    stamp = time.time() - 60
    import os

    os.utime(entry, (stamp, stamp))
    return entry, root


def _make_holder(tmp_path, entry_path, *, tracking_id="track-abc123", pid="1234"):
    import os

    proc_root = tmp_path / "proc"
    pid_dir = proc_root / pid
    pid_dir.mkdir(parents=True, exist_ok=True)
    (pid_dir / "cgroup").write_text(
        f"0::/system.slice/ensemble-exec-{tracking_id}.service\n",
        encoding="utf-8",
    )
    os.symlink(str(entry_path), str(pid_dir / "cwd"))
    return proc_root


class _Gate:
    """The gate + the recording double factory."""

    def __init__(self):
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.records = []
        self.safety = threading.Timer(2.0, self.gate.set)
        self.safety.daemon = True

    def double(self, name, real):
        def _d(*args, **kwargs):
            self.records.append((name, threading.get_ident()))
            self.entered.set()
            self.gate.wait(5)
            return real(*args, **kwargs)

        return _d

    def start_safety(self):
        self.safety.start()

    def cancel_safety(self):
        self.safety.cancel()

    def release(self):
        self.gate.set()


def _make_os_proxy(proc_root, gate):
    """An os proxy whose listdir blocks ONLY for ``proc_root``."""
    real_os = owner_tap.os

    class _Proxy:
        def __getattr__(self, name):
            return getattr(real_os, name)

        def listdir(self, path):
            if str(path) == str(proc_root):
                gate.records.append(("owner_tap.os.listdir(proc_root)", threading.get_ident()))
                gate.entered.set()
                gate.gate.wait(5)
            return real_os.listdir(path)

    return _Proxy()


async def _heartbeat():
    for _ in range(5):
        await asyncio.sleep(0.01)
    return True


async def _wait_entered(entered):
    return await asyncio.to_thread(entered.wait, 5.0)


def _seed_rate_limit(engine, subject="inst-owner-1", hours_ago=1):
    """One prior owner_tap notice row -> the owner is inside the 6 h window."""
    from datetime import datetime, timedelta, timezone

    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogNotice

    notified_at = (
        datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        - timedelta(hours=hours_ago)
    ).isoformat()
    with Session(engine) as session:
        session.add(
            DiskWatchdogNotice(
                kind=NOTICE_KIND,
                population="host:/",
                subject=subject,
                path="",
                size_bytes=0,
                notified_at=notified_at,
                outcome="sent",
                payload={},
            )
        )
        session.commit()


def _assert_findings(site, result, manager, engine):
    """The findings the fixture implies once the gate is released."""
    if site.startswith("deleted_open_"):
        # notify_deleted_open_holders returns the SENT list.
        if site == "deleted_open_rate_limited":
            assert result == [], site
        elif site == "deleted_open_insert_notice":
            assert len(result) == 1 and result[0]["instance_id"] == "inst-owner-1", site
            row = storage.latest_notice(
                engine, kind=NOTICE_KIND, subject="inst-owner-1"
            )
            assert row is not None and row.outcome == "sent", site
        else:  # deleted_open_owner_is_dead
            assert len(result) == 1 and result[0]["instance_id"] == "inst-owner-1", site
        return

    # The /tmp tap returns the result dict.
    assert isinstance(result, dict), site
    if site in ("spawn_rows_manager", "spawn_rows_engine", "hint_rows"):
        # The blocked double withholds the ledger rows -> the entry stays
        # UNATTRIBUTED (never guessed, never notified).
        assert len(result["entries"]) == 1, site
        assert result["notices_sent"] == [], site
        assert len(result["unattributed"]) == 1, site
        assert result["unattributed"][0]["outcome"] == "unattributed", site
        assert manager.delivered == [], site
    elif site == "rate_limited":
        # The seeded prior notice row is returned once released -> skipped.
        assert len(result["entries"]) == 1, site
        assert result["entries"][0]["outcome"] == "rate-limited", site
        assert result["notices_sent"] == [], site
        assert manager.delivered == [], site
    elif site == "insert_notice":
        # The released write lands in the durable ledger.
        assert len(result["notices_sent"]) == 1, site
        assert manager.delivered, site
        assert manager.delivered[0]["instance_id"] == "inst-owner-1", site
        row = storage.latest_notice(
            engine, kind=NOTICE_KIND, subject="inst-owner-1"
        )
        assert row is not None and row.outcome == "sent", site
        assert row.path == str(result["notices_sent"][0]["path"]), site
    elif site == "post_board":
        assert len(result["notices_sent"]) == 1, site
        assert result["board_item"] is not None, site
        assert result["board_item"]["created"] is True, site
    else:  # scan_tmp_entries, proc_walk, owner_is_dead -> holder notifies
        assert len(result["notices_sent"]) == 1, site
        sent = result["notices_sent"][0]
        assert sent["instance_id"] == "inst-owner-1", site
        assert sent["evidence"] == "holder-cgroup", site
        assert sent["outcome"] == "notified", site
        assert len(manager.delivered) == 1, site


# The parametrisation: one blocked site at a time.
@pytest.fixture(autouse=True)
def _reset_scan_state():
    """The in-memory scan stamps never leak between tests."""
    owner_tap._LAST_SCAN_AT.clear()
    yield
    owner_tap._LAST_SCAN_AT.clear()


SITES = [
    "scan_tmp_entries",
    "spawn_rows_manager",
    "spawn_rows_engine",
    "hint_rows",
    "proc_walk",
    "owner_is_dead",
    "rate_limited",
    "insert_notice",
    "post_board",
    "deleted_open_owner_is_dead",
    "deleted_open_rate_limited",
    "deleted_open_insert_notice",
]


@pytest.mark.asyncio
@pytest.mark.parametrize("site", SITES, ids=SITES)
async def test_owner_tap_yields_while_blocked(site, engine, tmp_path, monkeypatch):
    """Each blocked site must run on a worker thread, not the loop thread."""
    loop_ident = threading.get_ident()
    gate = _Gate()
    gate.start_safety()

    entry, tmp_root = _make_entry(tmp_path)
    manager = None
    service = None
    proc_root = tmp_path / "proc"

    try:
        # ── per-site fixture wiring ──────────────────────────────────────
        if site == "scan_tmp_entries":
            # A canned entry returned by the (blocked) scan.
            blocked_scan = lambda *a, **k: [
                {
                    "path": str(entry),
                    "size_bytes": 4096,
                    "mtime_epoch": time.time() - 60,
                    "size_exact": True,
                }
            ]

            def _double_scan(*a, **k):
                gate.records.append(("scan_tmp_entries", threading.get_ident()))
                gate.entered.set()
                gate.gate.wait(5)
                return blocked_scan(*a, **k)

            monkeypatch.setattr(owner_tap, "scan_tmp_entries", _double_scan)
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root = _make_holder(tmp_path, entry)

        elif site == "spawn_rows_manager":
            # Manager repo carries rows; list_all is the blocking double.
            repo = manager = None  # placeholder
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            real_list_all = manager._bash_spawn_repository.list_all

            def _dbl_list_all():
                gate.records.append(
                    ("manager._bash_spawn_repository.list_all", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_list_all()

            monkeypatch.setattr(
                manager._bash_spawn_repository, "list_all", _dbl_list_all
            )
            service = FakeService(engine=engine, manager=manager)
            # Empty proc root → the holder leg fails → unattributed.
            proc_root.mkdir(exist_ok=True)

        elif site == "spawn_rows_engine":
            # Production shape: no manager repo → _rows_from_engine is used.
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[],
                engine=engine,
            )
            # Remove the manager repository entirely.
            manager._bash_spawn_repository = None
            real_rows = owner_tap._rows_from_engine

            def _dbl_rows(engine_, *a, **k):
                gate.records.append(
                    ("owner_tap._rows_from_engine", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_rows(engine_, *a, **k)

            monkeypatch.setattr(owner_tap, "_rows_from_engine", _dbl_rows)
            service = FakeService(engine=engine, manager=manager)
            proc_root.mkdir(exist_ok=True)

        elif site == "hint_rows":
            # Empty proc root so the holder leg fails → hint leg is reached.
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                hints=[],
                engine=engine,
            )
            real_list_rh = manager._bash_spawn_repository.list_recent_hints

            def _dbl_list_rh(limit=None):
                gate.records.append(
                    ("manager._bash_spawn_repository.list_recent_hints", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_list_rh(limit)

            monkeypatch.setattr(
                manager._bash_spawn_repository, "list_recent_hints", _dbl_list_rh
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root.mkdir(exist_ok=True)

        elif site == "proc_walk":
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root = _make_holder(tmp_path, entry)
            proxy = _make_os_proxy(proc_root, gate)
            monkeypatch.setattr(owner_tap, "os", proxy)

        elif site == "owner_is_dead":
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root = _make_holder(tmp_path, entry)
            real_get = manager._instance_repository.get

            def _dbl_get(instance_id):
                gate.records.append(
                    ("manager._instance_repository.get", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_get(instance_id)

            monkeypatch.setattr(manager._instance_repository, "get", _dbl_get)

        elif site == "rate_limited":
            _seed_rate_limit(engine)
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root = _make_holder(tmp_path, entry)
            real_latest = storage.latest_notice

            def _dbl_latest(engine_, *a, **k):
                gate.records.append(
                    ("owner_tap.storage.latest_notice", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_latest(engine_, *a, **k)

            monkeypatch.setattr(owner_tap.storage, "latest_notice", _dbl_latest)

        elif site == "insert_notice":
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root = _make_holder(tmp_path, entry)
            real_insert = storage.insert_notice

            def _dbl_insert(engine_, *a, **k):
                gate.records.append(
                    ("owner_tap.storage.insert_notice", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_insert(engine_, *a, **k)

            monkeypatch.setattr(owner_tap.storage, "insert_notice", _dbl_insert)

        elif site == "post_board":
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[_spawn_row()],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)
            proc_root = _make_holder(tmp_path, entry)
            real_list_items = manager._board_service.list_items

            def _dbl_list_items(**kw):
                gate.records.append(
                    ("manager._board_service.list_items", threading.get_ident())
                )
                gate.entered.set()
                gate.gate.wait(5)
                return real_list_items(**kw)

            monkeypatch.setattr(
                manager._board_service, "list_items", _dbl_list_items
            )

        elif site.startswith("deleted_open_"):
            # The deleted-open trio via notify_deleted_open_holders.
            holder = {
                "pid": 42,
                "comm": "python",
                "unit": "ensemble-exec-abc.service",
                "path": "/var/tmp/held.bin",
                "bytes": 1024,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            }
            scan = {
                "available": True,
                "deleted_open_bytes": 1024,
                "lower_bound": False,
                "sized_entries": 1,
                "count_only_entries": 0,
                "top_holders": [holder],
            }
            manager = FakeManager(
                instances=[_live_instance()],
                spawn_rows=[],
                engine=engine,
            )
            service = FakeService(engine=engine, manager=manager)

            if site == "deleted_open_owner_is_dead":
                real_get = manager._instance_repository.get

                def _dbl_get(instance_id):
                    gate.records.append(
                        ("manager._instance_repository.get", threading.get_ident())
                    )
                    gate.entered.set()
                    gate.gate.wait(5)
                    return real_get(instance_id)

                monkeypatch.setattr(manager._instance_repository, "get", _dbl_get)

            elif site == "deleted_open_rate_limited":
                _seed_rate_limit(engine)
                real_latest = storage.latest_notice

                def _dbl_latest(engine_, *a, **k):
                    gate.records.append(
                        ("owner_tap.storage.latest_notice", threading.get_ident())
                    )
                    gate.entered.set()
                    gate.gate.wait(5)
                    return real_latest(engine_, *a, **k)

                monkeypatch.setattr(owner_tap.storage, "latest_notice", _dbl_latest)

            elif site == "deleted_open_insert_notice":
                real_insert = storage.insert_notice

                def _dbl_insert(engine_, *a, **k):
                    gate.records.append(
                        ("owner_tap.storage.insert_notice", threading.get_ident())
                    )
                    gate.entered.set()
                    gate.gate.wait(5)
                    return real_insert(engine_, *a, **k)

                monkeypatch.setattr(owner_tap.storage, "insert_notice", _dbl_insert)

            # Stash the scan on the service's manager for the call below.
            service._deleted_scan = scan
            # We'll call notify_deleted_open_holders with `scan` below.
            # Store it on a closure var via a list.
            service._scan = scan

        else:
            pytest.fail(f"unknown site {site}")

        # ── run the tap as a task while a site is blocked ─────────────────
        # ORDER MATTERS: the heartbeat deadline is armed (its task created)
        # BEFORE the tap task, so on the base tree — where the blocking call
        # runs inline ON the loop thread — the 1 s deadline is already
        # expired when the loop unblocks, and wait_for raises TimeoutError
        # (the loop-starved proof) instead of letting the batched heartbeat
        # wake-ups win the timer heap.
        heartbeat_task = asyncio.create_task(_heartbeat())
        hb = asyncio.create_task(asyncio.wait_for(heartbeat_task, 1.0))
        entered_task = asyncio.create_task(_wait_entered(gate.entered))
        if site.startswith("deleted_open_"):
            scan = service._scan
            tap = asyncio.create_task(
                owner_tap.notify_deleted_open_holders(service, scan)
            )
        else:
            verdict = SimpleNamespace(used_ratio=0.93, avail_bytes=10**9)
            tap = asyncio.create_task(
                owner_tap.run_owner_tap(
                    service,
                    verdict,
                    tmp_root=str(tmp_root),
                    proc_root=str(proc_root),
                )
            )

        try:
            await asyncio.wait_for(entered_task, 6.0)
            # The heartbeat must complete within 1 s — on the loop thread
            # (base) it cannot, so this raises TimeoutError.
            await hb
        except asyncio.TimeoutError:
            pytest.fail(
                "the event loop was starved: wait_for(heartbeat) "
                "TimeoutError while the blocked site was gated "
                "(the blocking call ran ON the loop thread)"
            )
        finally:
            gate.release()
            gate.cancel_safety()

        assert not tap.done(), "the tap finished while a site was still gated"
        gate.release()
        result = await asyncio.wait_for(tap, 5)

        # The double must have run on a worker thread, not the loop thread.
        assert gate.records, f"site {site} was never entered"
        name, ident = gate.records[0]
        assert ident != loop_ident, (
            f"site {site} ran on the loop thread ({ident})"
        )

        # The findings the fixture implies (proves the run really went
        # THROUGH the blocked path and produced the expected outcome).
        _assert_findings(site, result, manager, engine)

    finally:
        gate.release()
        gate.cancel_safety()
        if not tap.done():
            tap.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await tap


# ── the real-engine leg ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_owner_tap_real_engine_end_to_end(engine, tmp_path):
    """Real in-memory SQLite (StaticPool + check_same_thread=False) end to end.

    Imports the bash-spawn models at module scope (above) so create_all
    carries their tables. Inserts real rows, runs the tap, and asserts
    attribution + a storage.latest_notice row.
    """
    import os
    from datetime import datetime, timezone

    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogNotice  # noqa: F401
    from daemon.repositories.bash_spawn.models import (
        BashSpawnPathHint,
        BashSpawnRecord,
    )

    BashSpawnRecord.__table__.create(engine, checkfirst=True)
    BashSpawnPathHint.__table__.create(engine, checkfirst=True)
    DiskWatchdogNotice.__table__.create(engine, checkfirst=True)

    entry, tmp_root = _make_entry(tmp_path, name="real-entry.bin", size=4096)
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)  # empty → no live holder

    tracking_id = "track-real-1"
    instance_id = "inst-real-1"
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    with Session(engine) as session:
        session.add(
            BashSpawnRecord(
                pid=4242,
                pgid=4242,
                tracking_id=tracking_id,
                instance_id=instance_id,
                command_sanitized="bash -lc /bin/true",
                boot_id="boot-1",
                daemon_pid=1,
            )
        )
        session.add(
            BashSpawnPathHint(
                tracking_id=tracking_id,
                instance_id=instance_id,
                cwd=None,
                path_hints=[str(entry)],
                created_at=now_iso,
            )
        )
        session.commit()

    manager = FakeManager(
        instances=[_live_instance(instance_id=instance_id)],
        spawn_rows=[],
        engine=engine,
    )
    # Production shape: no spawn repository → the engine is the source.
    manager._bash_spawn_repository = None
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_root),
        proc_root=str(proc_root),
    )

    assert result["scanned"] is True
    assert len(result["notices_sent"]) == 1
    sent = result["notices_sent"][0]
    assert sent["instance_id"] == instance_id
    assert sent["evidence"] == "spawn-path-hint"
    assert sent["outcome"] == "notified"

    notice = storage.latest_notice(
        engine, kind=NOTICE_KIND, subject=instance_id
    )
    assert notice is not None
    assert notice.path == str(entry)
    assert notice.size_bytes == 4096
    assert notice.outcome == "sent"
    # keep os import honest
    assert os.path.exists(str(entry))
