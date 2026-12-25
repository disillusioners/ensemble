"""OT1-OT4 — the owner tap (R6).

Pins the attribution legs and the notice discipline:

* **OT1** — a LIVE HOLDER (a process whose cwd/fd points inside the
  candidate, whose cgroup names the RAM-guard unit) resolves to the
  owning instance; the owner is notified and the notice row is written.
* **OT2** — the SPAWN EVENT (a ledger row whose command line names the
  candidate inside the creation window) resolves to the owner.
* **OT3** — an entry with NO evidence is UNATTRIBUTED: never guessed,
  never notified, always listed for the human.
* **OT4** — the notice is RATE LIMITED per owner (one per six hours).

Plus the scan contracts: the floor, the age window, the walk budget,
the ten-minute scan interval, the disabled knob, and the never-raise
posture.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import owner_tap, storage
from daemon.services.disk_watchdog.owner_tap import (
    NOTICE_KIND,
    SCAN_INTERVAL_S,
)

from .conftest import watchdog_config


# ── the fakes ───────────────────────────────────────────────────────────


class FakeInstanceRepository:
    """The instance repository stand-in (get + list)."""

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
    """The spawn-ledger repository stand-in (rows + tracking map)."""

    def __init__(self, rows=()):
        self.rows = list(rows)

    def list_all(self):
        return list(self.rows)


class FakeBoard:
    """The board service stand-in."""

    def __init__(self):
        self.items: list[dict] = []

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
    """The manager stand-in (repositories + the enqueue recorder)."""

    def __init__(self, *, instances=(), spawn_rows=()):
        self.engine = None
        self._instance_repository = FakeInstanceRepository(instances)
        self._bash_spawn_repository = FakeBashSpawnRepository(spawn_rows)
        self._board_service = FakeBoard()
        self.delivered: list[dict] = []

    @property
    def board_service(self):
        return self._board_service

    async def enqueue_message_job(self, instance_id, message, **kwargs):
        self.delivered.append(
            {"instance_id": instance_id, "message": message, **kwargs}
        )
        return {"status": "queued"}


class FakeFences:
    """The fences stand-in (the population only)."""

    def __init__(self, population="host:/"):
        self._population = population

    def population(self):
        return self._population


class FakeService:
    """The service stand-in (engine + manager + config + fences)."""

    def __init__(self, *, engine, manager, config=None):
        self.engine = engine
        self.manager = manager
        self.config = config or watchdog_config(
            owner_notice_enabled=True, owner_size_floor_bytes=10
        )
        self.fences = FakeFences()
        self.evaluator = None


def _spawn_row(
    *,
    tracking_id="track-abc123",
    instance_id="inst-owner-1",
    command="bash -lc /bin/true",
    created_at=None,
):
    return SimpleNamespace(
        tracking_id=tracking_id,
        instance_id=instance_id,
        command_sanitized=command,
        created_at=created_at
        or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )


def _live_instance(instance_id="inst-owner-1", status="idle"):
    """A live (non-terminal) owner instance.

    The DEFAULT status is ``idle``: under the D8 instance-status guard a
    notice to an owner whose status is ``running`` / ``waiting_children``
    is DEFERRED (outcome ``deferred-instance-busy``), never dropped. The
    delivery fixtures below therefore model an IDLE owner — the busy-owner
    deferral itself is pinned by test_owner_tap_instance_busy.py. The
    EXPLICIT terminal status (``completed``) below models the dead-owner
    case and is left alone.
    """
    return SimpleNamespace(
        instance_id=instance_id, instance_metadata={}, status=status
    )


@pytest.fixture(autouse=True)
def _reset_scan_state():
    """The in-memory scan stamps never leak between tests."""
    owner_tap._LAST_SCAN_AT.clear()
    yield
    owner_tap._LAST_SCAN_AT.clear()


def _make_entry(tmp_path, *, name="big-entry", size=4096, age_s=60):
    """A first-level temp entry of ``size`` bytes, ``age_s`` old."""
    root = tmp_path / "tmp"
    root.mkdir(exist_ok=True)
    entry = root / name
    entry.write_bytes(b"x" * size)
    stamp = time.time() - age_s
    os.utime(entry, (stamp, stamp))
    return entry


def _make_holder(tmp_path, entry_path, *, tracking_id="track-abc123", pid="1234"):
    """A fake proc tree whose holder's cwd points inside the entry."""
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / pid
    pid_dir.mkdir(parents=True, exist_ok=True)
    (pid_dir / "cgroup").write_text(
        f"0::/system.slice/ensemble-exec-{tracking_id}.service\n",
        encoding="utf-8",
    )
    os.symlink(str(entry_path), str(pid_dir / "cwd"))
    return proc_root


# ── OT1: the live holder ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ot1_holder_resolves_the_owner_and_notifies(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(
        instances=[_live_instance()],
        spawn_rows=[_spawn_row(command="bash -lc /bin/true")],
    )
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert result["enabled"] is True
    assert result["scanned"] is True
    assert len(result["notices_sent"]) == 1
    sent = result["notices_sent"][0]
    assert sent["instance_id"] == "inst-owner-1"
    assert sent["evidence"] == "holder-cgroup"
    assert sent["outcome"] == "notified"
    assert len(manager.delivered) == 1
    call = manager.delivered[0]
    assert call["instance_id"] == "inst-owner-1"
    assert call["source"] == "system:disk_watchdog_owner_tap"
    assert str(entry) in call["message"]
    notice = storage.latest_notice(
        engine, kind=NOTICE_KIND, subject="inst-owner-1"
    )
    assert notice is not None
    assert notice.path == str(entry)
    assert notice.size_bytes == 4096
    assert notice.outcome == "sent"


@pytest.mark.asyncio
async def test_ot1_the_spawn_ledger_is_read_from_the_own_engine(
    engine, tmp_path
):
    """The production seam: the manager holds NO spawn repository, so
    the ledger is read from the daemon's own engine."""
    from daemon.repositories.bash_spawn.models import BashSpawnRecord
    from sqlmodel import Session

    BashSpawnRecord.__table__.create(engine, checkfirst=True)
    entry = _make_entry(tmp_path, size=4096)
    with Session(engine) as session:
        session.add(
            BashSpawnRecord(
                pid=4242,
                pgid=4242,
                tracking_id="track-abc123",
                instance_id="inst-owner-1",
                command_sanitized="bash -lc /bin/true",
                boot_id="boot-1",
                daemon_pid=1,
            )
        )
        session.commit()

    manager = FakeManager(instances=[_live_instance()])
    manager._bash_spawn_repository = None  # the production shape
    service = FakeService(engine=engine, manager=manager)
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)
    _make_holder(tmp_path, entry)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )
    assert len(result["notices_sent"]) == 1
    assert result["notices_sent"][0]["instance_id"] == "inst-owner-1"


# ── OT2: the recorded spawn hint / cwd legs ────────────────────────────


def _hint_row(
    *,
    tracking_id="track-abc123",
    instance_id="inst-owner-1",
    path_hints=(),
    cwd=None,
    created_at=None,
):
    return SimpleNamespace(
        tracking_id=tracking_id,
        instance_id=instance_id,
        cwd=cwd,
        path_hints=list(path_hints),
        created_at=created_at
        or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )


@pytest.mark.asyncio
async def test_ot2_spawn_event_command_line_resolves_the_owner(
    engine, tmp_path, monkeypatch
):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)
    stamp = time.time() - 120
    # The old spawn-cmdline leg is retired; a recorded path hint carries
    # the evidence now (the sanitizer kept only argv[0] of the command).
    monkeypatch.setattr(
        owner_tap,
        "_hint_rows",
        lambda *_a, **_k: [
            _hint_row(
                path_hints=[str(entry)],
                created_at=datetime.fromtimestamp(
                    stamp, timezone.utc
                ).isoformat(),
            )
        ],
    )
    manager = FakeManager(
        instances=[_live_instance()],
        spawn_rows=[_spawn_row()],
    )
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert len(result["notices_sent"]) == 1
    sent = result["notices_sent"][0]
    assert sent["instance_id"] == "inst-owner-1"
    assert sent["evidence"] == "spawn-path-hint"
    assert len(manager.delivered) == 1


@pytest.mark.asyncio
async def test_ot2_a_spawn_outside_the_window_is_not_attributed(
    engine, tmp_path, monkeypatch
):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)
    outside = time.time() - 3 * 86400
    monkeypatch.setattr(
        owner_tap,
        "_hint_rows",
        lambda *_a, **_k: [
            _hint_row(
                path_hints=[str(entry)],
                created_at=datetime.fromtimestamp(
                    outside, timezone.utc
                ).isoformat(),
            )
        ],
    )
    manager = FakeManager(
        instances=[_live_instance()],
        spawn_rows=[_spawn_row()],
    )
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert result["notices_sent"] == []
    assert len(result["unattributed"]) == 1
    assert manager.delivered == []


# ── OT3: unattributed ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_ot3_an_unattributed_entry_is_listed_never_guessed(
    engine, tmp_path
):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)
    manager = FakeManager(instances=[_live_instance()], spawn_rows=[])
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert result["notices_sent"] == []
    assert len(result["unattributed"]) == 1
    assert result["unattributed"][0]["path"] == str(entry)
    assert manager.delivered == []
    # The human still sees it: the board card lists it.
    assert result["board_item"] is not None
    card = manager.board_service.items[0]
    assert owner_tap.BOARD_TAG in card["tags"]
    assert str(entry) in card["body_md"]
    assert "unattributed" in card["body_md"]
    # No notice row for an unattributed entry.
    assert storage.latest_notice(engine, kind=NOTICE_KIND) is None


# ── OT4: the per-owner rate limit ──────────────────────────────────────


@pytest.mark.asyncio
async def test_ot4_a_notice_within_six_hours_is_skipped(engine, tmp_path):
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogNotice

    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(
        instances=[_live_instance()],
        spawn_rows=[_spawn_row()],
    )
    service = FakeService(engine=engine, manager=manager)
    one_hour_ago = datetime.now(timezone.utc).replace(
        tzinfo=None, microsecond=0
    ) - timedelta(hours=1)
    with Session(engine) as session:
        session.add(
            DiskWatchdogNotice(
                kind=NOTICE_KIND,
                population="host:/",
                subject="inst-owner-1",
                path="",
                size_bytes=0,
                notified_at=one_hour_ago.isoformat(),
                outcome="sent",
                payload={},
            )
        )
        session.commit()

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert result["notices_sent"] == []
    assert manager.delivered == []
    assert result["entries"][0]["outcome"] == "rate-limited"
    assert DiskWatchdogNotice is not None


# ── the extra contracts ────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_dead_owner_is_listed_but_never_notified(engine, tmp_path):
    entry = _make_entry(tmp_path, size=4096)
    proc_root = _make_holder(tmp_path, entry)
    manager = FakeManager(
        instances=[_live_instance(status="completed")],
        spawn_rows=[_spawn_row()],
    )
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert result["notices_sent"] == []
    assert len(result["owner_dead"]) == 1
    assert result["owner_dead"][0]["outcome"] == "owner-dead"
    assert manager.delivered == []
    assert storage.latest_notice(engine, kind=NOTICE_KIND) is None


def test_a_small_entry_is_skipped(tmp_path):
    _make_entry(tmp_path, name="tiny", size=10)
    assert owner_tap.scan_tmp_entries(
        1000, tmp_root=str(tmp_path / "tmp")
    ) == []


def test_an_old_entry_is_skipped(tmp_path):
    _make_entry(tmp_path, name="old", size=4096, age_s=48 * 3600)
    assert owner_tap.scan_tmp_entries(
        100, tmp_root=str(tmp_path / "tmp")
    ) == []


def test_a_fresh_large_entry_qualifies(tmp_path):
    entry = _make_entry(tmp_path, name="large", size=4096)
    found = owner_tap.scan_tmp_entries(
        100, tmp_root=str(tmp_path / "tmp")
    )
    assert [item["path"] for item in found] == [str(entry)]
    assert found[0]["size_bytes"] == 4096
    assert found[0]["size_exact"] is True


def test_a_directory_over_the_walk_budget_still_qualifies(tmp_path):
    root = tmp_path / "tmp"
    root.mkdir(exist_ok=True)
    big = root / "dir"
    big.mkdir()
    for index in range(5):
        (big / f"file-{index}").write_bytes(b"x" * 100)
    found = owner_tap.scan_tmp_entries(
        10,
        tmp_root=str(root),
        walk_budget_entries=2,
    )
    assert len(found) == 1
    assert found[0]["path"] == str(big)
    assert found[0]["size_exact"] is False


def test_a_symlinked_entry_is_never_followed(tmp_path):
    root = tmp_path / "tmp"
    root.mkdir(exist_ok=True)
    real = tmp_path / "elsewhere"
    real.mkdir()
    (real / "payload").write_bytes(b"x" * 4096)
    os.symlink(str(real), str(root / "link"))
    found = owner_tap.scan_tmp_entries(10, tmp_root=str(root))
    assert found == []


def test_the_scan_never_raises_on_a_vanished_entry(tmp_path, monkeypatch):
    class _Vanished:
        path = "/tmp/vanished"

        def is_symlink(self):
            return False

        def is_dir(self, follow_symlinks=True):
            return False

        def stat(self, follow_symlinks=True):
            raise OSError("vanished")

    class _FakeScandir:
        def __iter__(self):
            return iter([_Vanished()])

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    real_os = owner_tap.os

    class _OsProxy:
        def __getattr__(self, name):
            return getattr(real_os, name)

        def scandir(self, path):
            return _FakeScandir()

    monkeypatch.setattr(owner_tap, "os", _OsProxy())
    assert owner_tap.scan_tmp_entries(10, tmp_root="/tmp") == []


def test_the_scan_of_a_missing_root_is_empty_not_an_error(tmp_path):
    assert owner_tap.scan_tmp_entries(
        10, tmp_root=str(tmp_path / "absent")
    ) == []


@pytest.mark.asyncio
async def test_a_scan_with_no_entries_reports_no_entries(engine, tmp_path):
    """A finding-less scan is NOT a finding: the caller records no
    alert row for it."""
    manager = FakeManager(instances=[_live_instance()])
    service = FakeService(engine=engine, manager=manager)
    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path),
        proc_root=str(tmp_path / "proc"),
    )
    assert result["scanned"] is True
    assert result["entries"] == []
    assert result["skipped_reason"] == "no-entries"
    assert result["board_item"] is None
    assert manager.delivered == []


@pytest.mark.asyncio
async def test_the_scan_interval_skips_a_second_scan(engine, tmp_path):
    manager = FakeManager(instances=[_live_instance()])
    service = FakeService(engine=engine, manager=manager)
    first = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path),
        proc_root=str(tmp_path / "proc"),
    )
    assert first["scanned"] is True
    second = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path),
        proc_root=str(tmp_path / "proc"),
    )
    assert second["scanned"] is False
    assert second["skipped_reason"] == "scan-interval"


@pytest.mark.asyncio
async def test_the_disabled_knob_skips_the_tap(engine, tmp_path):
    manager = FakeManager(instances=[_live_instance()])
    service = FakeService(
        engine=engine,
        manager=manager,
        config=watchdog_config(owner_notice_enabled=False),
    )
    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path),
        proc_root=str(tmp_path / "proc"),
    )
    assert result["enabled"] is False
    assert result["scanned"] is False
    assert result["skipped_reason"] == "disabled"
    assert manager.delivered == []


@pytest.mark.asyncio
async def test_the_tap_never_raises_on_a_broken_service(engine):
    class Broken:
        engine = None
        manager = None
        config = None
        fences = None

    result = await owner_tap.run_owner_tap(
        Broken(), SimpleNamespace(used_ratio=0.93)
    )
    assert result["scanned"] is False
    assert result["entries"] == []


def test_attribute_returns_no_evidence_for_an_empty_entry(engine):
    found = owner_tap.attribute({}, engine, None)
    assert found == {"instance_id": None, "evidence": ""}


def test_the_scan_interval_constant_is_the_designed_one():
    assert SCAN_INTERVAL_S == 600.0
    assert owner_tap.NOTICE_INTERVAL_S == 21600.0
    assert owner_tap.TMP_ROOT == "/tmp"


# ── R10 item 5: the deleted-open holders on the board card ─────────────


def _deleted_scan():
    return {
        "available": True,
        "error": "",
        "deleted_open_bytes": 3 * 1024**3,
        "lower_bound": True,
        "sized_entries": 1,
        "count_only_entries": 1,
        "top_holders": [
            {
                "pid": 11,
                "comm": "python",
                "unit": "ensemble-exec-t1.service",
                "path": "/var/tmp/held.bin",
                "bytes": 3 * 1024**3,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            },
            {
                "pid": 22,
                "comm": "node",
                "unit": "",
                "path": "/var/tmp/unknown.bin",
                "bytes": 0,
                "size_exact": False,
                "instance_id": None,
                "evidence": "",
            },
        ],
        "unattributed": [],
        "scan_ms": 3,
    }


def test_r10_the_board_card_lists_both_holder_kinds_and_the_estimate():
    """One attributed + one unattributed holder -> the card names both
    and the estimate; a second scan refreshes the SAME open card."""
    manager = FakeManager()
    service = FakeService(engine=None, manager=manager)
    scan = _deleted_scan()

    first = owner_tap.post_deleted_open_board(service, scan)
    assert first is not None and first["created"] is True
    card = manager.board_service.items[0]
    assert owner_tap.BOARD_TAG in card["tags"]
    body = card["body_md"]
    assert "deleted-but-open holders (unlinked files still open):" in body
    assert "estimate: at least 3.0 GiB across 2 entries (1 sized / 1 count-only)" in body
    # attributed: owner, pid, comm, unit, size, path
    assert "pid 11 (python, ensemble-exec-t1.service) 3.0 GiB /var/tmp/held.bin" in body
    assert "owner inst-owner-1" in body
    # unattributed: pid, comm, unit, size (unknown), path
    assert "pid 22 (node, ) size unknown /var/tmp/unknown.bin" in body
    assert body.index("attributed:") < body.index("unattributed:")

    # The dedupe holds: a second scan creates NO second card, it
    # refreshes the open one in place.
    second = owner_tap.post_deleted_open_board(service, scan)
    assert second["created"] is False
    assert second["detail"] == "the open card's body was refreshed in place"
    assert len(manager.board_service.items) == 1

# ── ITEM 6: static "never deletes / never kills / never closes" pin ──────


import ast
import pathlib


def _owner_tap_path() -> pathlib.Path:
    return pathlib.Path(__file__).parents[4] / "daemon/services/disk_watchdog/owner_tap.py"


FORBIDDEN_CALL_ATTRS = {"remove", "unlink", "rmdir", "rmtree", "kill", "killpg", "close"}


def _forbidden_hits(path: pathlib.Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ("shutil", "signal"):
                    hits.append((node.lineno, f"import {alias.name}"))
        if isinstance(node, ast.ImportFrom):
            if node.module in ("os", "shutil", "signal", "pathlib"):
                for alias in node.names:
                    if alias.name in FORBIDDEN_CALL_ATTRS:
                        hits.append(
                            (node.lineno, f"from {node.module} import {alias.name}")
                        )
                    if node.module in ("shutil", "signal"):
                        hits.append(
                            (node.lineno, f"from {node.module} import ...")
                        )
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                if (
                    isinstance(func.value, ast.Name)
                    and func.value.id == "os"
                    and func.attr in FORBIDDEN_CALL_ATTRS
                ):
                    hits.append((node.lineno, f"os.{func.attr}(...)"))
                if (
                    isinstance(func.value, ast.Name)
                    and func.value.id == "shutil"
                    and func.attr == "rmtree"
                ):
                    hits.append((node.lineno, "shutil.rmtree(...)"))
                if isinstance(func.value, ast.Name) and func.value.id == "signal":
                    hits.append((node.lineno, f"signal.{func.attr}(...)"))
                if func.attr in ("unlink", "rmdir"):
                    hits.append((node.lineno, f".{func.attr}(...)"))
    return hits


def test_static_owner_tap_never_deletes_kills_or_closes():
    hits = _forbidden_hits(_owner_tap_path())
    assert not hits, "forbidden destructive calls in owner_tap.py: " + ", ".join(
        f"line {ln}: {desc}" for ln, desc in hits
    )


@pytest.mark.asyncio
async def test_behavioural_owner_tap_does_not_delete_tmp_entry(engine, tmp_path):
    entry = tmp_path / "held.bin"
    entry.write_text("x", encoding="utf-8")
    assert entry.exists()
    from types import SimpleNamespace

    service = FakeService(engine=engine, manager=FakeManager())
    await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path),
        proc_root=str(tmp_path / "proc"),
    )
    assert entry.exists()

# ── 501-row ordered-read test (BLOCKING 2) ───────────────────────────────


def test_owner_tap_rows_from_engine_orders_newest_first_at_500_limit(
    engine, tmp_path,
):
    """The spawn-ledger read is newest-first so the 500-row window keeps
    the newest tracking id even when 501 rows exist (insertion oldest-first
    would have cut the newest off under the old unordered read)."""
    from datetime import datetime, timedelta, timezone

    from sqlmodel import Session

    from daemon.repositories.bash_spawn.models import BashSpawnRecord

    BashSpawnRecord.__table__.create(engine, checkfirst=True)

    base = datetime.now(timezone.utc).replace(microsecond=0)
    tracking_newest = "track-newest-501"
    tracking_older = "track-older-cut-off"
    # 501 rows, oldest-first insertion order.
    with Session(engine) as session:
        for i in range(501):
            if i == 500:
                created = base + timedelta(seconds=500)
                tracking = tracking_newest
                instance = "inst-newest-501"
            elif i == 0:
                created = base
                tracking = tracking_older
                instance = "inst-older-cut-off"
            else:
                created = base + timedelta(seconds=i)
                tracking = f"track-mid-{i}"
                instance = f"inst-mid-{i}"
            session.add(
                BashSpawnRecord(
                    pid=4000 + i,
                    pgid=4000 + i,
                    tracking_id=tracking,
                    instance_id=instance,
                    command_sanitized="bash -lc /bin/true",
                    boot_id="boot-1",
                    daemon_pid=1,
                    created_at=created.isoformat(),
                )
            )
        session.commit()

    rows = owner_tap._rows_from_engine(engine)
    assert len(rows) == 500
    # newest row is first (max created_at)
    assert rows[0].tracking_id == tracking_newest

    # holder resolution: newest tracking -> instance resolves
    entry_path = tmp_path / "held.bin"
    entry_path.write_bytes(b"x" * 1024)
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "9999"
    pid_dir.mkdir(parents=True, exist_ok=True)
    (pid_dir / "cgroup").write_text(
        f"0::/system.slice/ensemble-exec-{tracking_newest}.service\n",
        encoding="utf-8",
    )
    import os as _os

    _os.symlink(str(entry_path), str(pid_dir / "cwd"))
    resolved = owner_tap._holder_instance(
        str(entry_path), rows, proc_root=str(proc_root)
    )
    assert resolved == "inst-newest-501"

    # older tracking is cut off -> does not resolve
    proc_root2 = tmp_path / "proc2"
    pid_dir2 = proc_root2 / "8888"
    pid_dir2.mkdir(parents=True, exist_ok=True)
    (pid_dir2 / "cgroup").write_text(
        f"0::/system.slice/ensemble-exec-{tracking_older}.service\n",
        encoding="utf-8",
    )
    _os.symlink(str(entry_path), str(pid_dir2 / "cwd"))
    resolved_older = owner_tap._holder_instance(
        str(entry_path), rows, proc_root=str(proc_root2)
    )
    assert resolved_older is None
