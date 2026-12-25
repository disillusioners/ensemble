"""DO1-DO9 — the DELETED-BUT-OPEN estimate (R10).

Pins the read-only /proc scan that names files unlinked while a
process still holds them open:

* **DO1** — a deleted-open fd is counted AND sized (count + bytes).
* **DO2** — the threshold line fires above the knob and is absent
  below it.
* **DO3** — a NORMAL open file is never a false positive.
* **DO4** — an unreadable proc root is UNAVAILABLE with bytes None
  (never a false 0).
* **DO5** — the sized vs count-only split (an unsizeable entry is
  counted, the total is a LOWER BOUND).
* **DO6** — the root-mount filter (another device's fd is skipped).
* **DO7** — the top-holders ordering (bytes descending, count-only
  last).
* **DO8** — the 600 s per-population gate.
* **DO9** — the notice path reuses the owner tap's 6 h ledger and the
  owner-tap helpers; plus the REAL-world leg: a file opened and
  unlinked in tmp_path, scanned through THIS test process's own
  /proc/<pid> directory.
"""

from __future__ import annotations

import asyncio
import ast
import os
import pathlib
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import deleted_open, owner_tap

from .conftest import FakeManager, watchdog_config

ROOT = "/"
DEV = 4242


# ── the fakes ──────────────────────────────────────────────────────────


class FakeStat:
    """The stat seam: fd links resolve, the root mount has DEV."""

    def __init__(self, entries: dict[str, int], root_dev: int = DEV):
        self.entries = dict(entries)
        self.root_dev = root_dev

    def __call__(self, path):
        if path == ROOT:
            return SimpleNamespace(st_dev=self.root_dev, st_size=0)
        if path in self.entries:
            value = self.entries[path]
            if isinstance(value, int):
                return SimpleNamespace(st_dev=self.root_dev, st_size=value)
            return SimpleNamespace(st_dev=value[0], st_size=value[1])
        raise FileNotFoundError(f"no such file: {path}")


class FakeFences:
    def __init__(self, population="host:/"):
        self._population = population

    def population(self):
        return self._population


class FakeService:
    def __init__(self, *, engine, manager, config=None):
        self.engine = engine
        self.manager = manager
        self.config = config or watchdog_config()
        self.fences = FakeFences()


@pytest.fixture(autouse=True)
def _reset_scan_state():
    deleted_open._LAST_SCAN_AT.clear()
    owner_tap._LAST_SCAN_AT.clear()
    yield
    deleted_open._LAST_SCAN_AT.clear()
    owner_tap._LAST_SCAN_AT.clear()


def _make_proc(tmp_path, fds: dict[str, list[str]], comm: str = "python"):
    """A fake proc root: ``{pid: [fd targets]}`` (fd N -> targets[N])."""
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)
    for pid, targets in fds.items():
        pid_dir = proc_root / pid
        (pid_dir / "fd").mkdir(parents=True, exist_ok=True)
        (pid_dir / "comm").write_text(comm + "\n", encoding="utf-8")
        for index, target in enumerate(targets):
            os.symlink(target, str(pid_dir / "fd" / str(index)))
    return proc_root


def _entries_for(proc_root, sizes: dict[str, int]) -> dict[str, int]:
    """Map every fd link of the fake proc root to its size."""
    entries: dict[str, int] = {}
    for pid_dir in (proc_root).iterdir():
        fd_dir = pid_dir / "fd"
        if not fd_dir.is_dir():
            continue
        for fd in fd_dir.iterdir():
            if str(fd) in sizes:
                entries[str(fd)] = sizes[str(fd)]
    return entries


# ── DO1: count + bytes ────────────────────────────────────────────────


def test_do1_a_deleted_open_fd_is_counted_and_sized(tmp_path):
    proc_root = _make_proc(
        tmp_path, {"1234": ["/var/tmp/huge.bin (deleted)"]}
    )
    stat = FakeStat(_entries_for(proc_root, sizes={}) | {})
    stat.entries[str(proc_root / "1234" / "fd" / "0")] = 3 * 1024**3
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["available"] is True
    assert scan["error"] == ""
    assert scan["deleted_open_bytes"] == 3 * 1024**3
    assert scan["sized_entries"] == 1
    assert scan["count_only_entries"] == 0
    assert scan["lower_bound"] is False
    holder = scan["top_holders"][0]
    assert holder["pid"] == 1234
    assert holder["comm"] == "python"
    assert holder["path"] == "/var/tmp/huge.bin"
    assert holder["bytes"] == 3 * 1024**3
    assert holder["size_exact"] is True


# ── DO2: the threshold line ──────────────────────────────────────────


def test_do2_the_threshold_line_fires_above_and_not_below():
    scan = {
        "available": True,
        "deleted_open_bytes": 3 * 1024**3,
        "lower_bound": False,
        "sized_entries": 1,
        "count_only_entries": 0,
        "top_holders": [
            {
                "pid": 1,
                "comm": "python",
                "unit": "ensemble-exec-abc.service",
                "bytes": 3 * 1024**3,
                "size_exact": True,
            }
        ],
    }
    above = deleted_open.format_deleted_open_lines(scan, 2 * 1024**3)
    assert len(above) == 2
    assert "exceed the alert threshold" in above[1]
    assert "limits.disk_watchdog_deleted_open_alert_bytes" in above[1]
    below = deleted_open.format_deleted_open_lines(scan, 4 * 1024**3)
    assert len(below) == 1
    assert "exceed" not in below[0]
    assert "3.0 GiB" in below[0]
    assert "pid 1 (python, ensemble-exec-abc.service)" in below[0]


# ── DO3: no false positive on a normal open file ─────────────────────


def test_do3_a_normal_open_file_is_not_a_holder(tmp_path):
    proc_root = _make_proc(tmp_path, {"1234": ["/var/tmp/plain.bin"]})
    stat = FakeStat(_entries_for(proc_root, sizes={}))
    stat.entries[str(proc_root / "1234" / "fd" / "0")] = 1024
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["available"] is True
    assert scan["deleted_open_bytes"] == 0
    assert scan["sized_entries"] == 0
    assert scan["count_only_entries"] == 0
    assert scan["top_holders"] == []


# ── DO4: unavailable, never 0 ────────────────────────────────────────


def test_do4_an_unreadable_proc_root_is_unavailable_never_zero(tmp_path):
    missing = tmp_path / "no-such-proc"
    scan = deleted_open.scan_deleted_open(
        proc_root=str(missing), root_mount=ROOT, stat_fn=FakeStat({})
    )
    assert scan["available"] is False
    assert scan["deleted_open_bytes"] is None
    assert scan["error"].startswith("FileNotFoundError:")
    lines = deleted_open.format_deleted_open_lines(scan, 0)
    assert lines == [
        f"deleted-but-open estimate UNAVAILABLE: {scan['error']}"
    ]


def test_do4b_an_unreadable_root_mount_is_unavailable(tmp_path):
    proc_root = _make_proc(tmp_path, {"1234": ["/x (deleted)"]})
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount="/no-such-mount",
        stat_fn=FakeStat({}),
    )
    assert scan["available"] is False
    assert scan["deleted_open_bytes"] is None


# ── DO5: sized vs count-only ─────────────────────────────────────────


def test_do5_an_unsizeable_entry_is_count_only_and_the_total_is_a_lower_bound(
    tmp_path,
):
    proc_root = _make_proc(
        tmp_path, {"1234": ["/a (deleted)", "/b (deleted)"]}
    )
    stat = FakeStat({})
    stat.entries[str(proc_root / "1234" / "fd" / "0")] = 1024
    # fd 1 stays unstatable -> count-only
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["available"] is True
    assert scan["sized_entries"] == 1
    assert scan["count_only_entries"] == 1
    assert scan["deleted_open_bytes"] == 1024
    assert scan["lower_bound"] is True
    line = deleted_open.format_deleted_open_lines(scan, 10**12)[0]
    assert line.startswith("deleted-but-open: at least ")
    assert "(1 sized, 1 count-only)" in line


# ── DO6: the root-mount filter ───────────────────────────────────────


def test_do6_an_entry_on_another_device_is_skipped(tmp_path):
    proc_root = _make_proc(
        tmp_path, {"1234": ["/other/fs.bin (deleted)"]}
    )
    stat = FakeStat({})
    stat.entries[str(proc_root / "1234" / "fd" / "0")] = (DEV + 1, 5 * 1024**3)
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["deleted_open_bytes"] == 0
    assert scan["sized_entries"] == 0
    assert scan["top_holders"] == []


# ── DO7: the ordering ───────────────────────────────────────────────


def test_do7_top_holders_sort_by_bytes_desc_with_count_only_last(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {"1": ["/small (deleted)"], "2": ["/big (deleted)"],
         "3": ["/unknown (deleted)"]},
    )
    stat = FakeStat({})
    stat.entries[str(proc_root / "1" / "fd" / "0")] = 10
    stat.entries[str(proc_root / "2" / "fd" / "0")] = 5000
    # pid 3's fd stays unstatable -> count-only, ordered last
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat, top_n=10
    )
    paths = [holder["path"] for holder in scan["top_holders"]]
    assert paths == ["/big", "/small", "/unknown"]
    assert scan["top_holders"][-1]["size_exact"] is False


# ── DO8: the gate ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_do8_the_second_scan_inside_ten_minutes_is_skipped(
    engine, tmp_path,
):
    proc_root = _make_proc(tmp_path, {})
    manager = FakeManager()
    service = FakeService(engine=engine, manager=manager)
    first = await deleted_open.run_deleted_open(
        service, SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        proc_root=str(proc_root),
    )
    assert first["scanned"] is True
    second = await deleted_open.run_deleted_open(
        service, SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        proc_root=str(proc_root),
    )
    assert second["scanned"] is False
    assert second["skipped_reason"] == "scan-interval"


@pytest.mark.asyncio
async def test_do8b_a_skipped_gate_still_keeps_the_estimate_independent_of_the_owner_knob(
    engine, tmp_path,
):
    """The ESTIMATE runs with the owner-notice knob OFF: only the
    holder notices are gated by that knob (in owner_tap), so the scan
    and its top holders survive."""
    proc_root = _make_proc(tmp_path, {})
    service = FakeService(
        engine=engine,
        manager=FakeManager(),
        config=watchdog_config(owner_notice_enabled=False),
    )
    result = await deleted_open.run_deleted_open(
        service, SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        proc_root=str(proc_root),
    )
    assert result["scanned"] is True
    assert result["scan"]["available"] is True


# ── DO9: the notice path + the real-world leg ───────────────────────


@pytest.mark.asyncio
async def test_do9_a_holder_owner_is_notified_once_and_rate_limited(
    engine, tmp_path,
):
    from datetime import datetime, timedelta, timezone

    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogNotice

    class _PositionalManager(FakeManager):
        """The real enqueue signature (positional id + message)."""

        async def enqueue_message_job(
            self, instance_id, message, **kwargs
        ):
            self.delivered.append(
                {"instance_id": instance_id, "message": message, **kwargs}
            )
            return {"status": "queued"}

    manager = _PositionalManager()

    class _InstanceRepo:
        # The owner is IDLE: under the D8 instance-status guard a notice to
        # a busy owner (status running / waiting_children) is DEFERRED
        # (outcome "deferred-instance-busy"), never delivered. The delivery
        # fixtures here model an idle owner — the busy-owner deferral is
        # pinned by test_owner_tap_instance_busy.py.
        def get(self, instance_id):
            if instance_id == "inst-owner-1":
                return SimpleNamespace(
                    instance_id="inst-owner-1", status="idle"
                )
            return None

    manager._instance_repository = _InstanceRepo()
    service = FakeService(engine=engine, manager=manager)
    scan = {
        "top_holders": [
            {
                "pid": 42,
                "comm": "python",
                "unit": "ensemble-exec-track-1.service",
                "path": "/var/tmp/huge.bin",
                "bytes": 3 * 1024**3,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            }
        ]
    }
    sent = await owner_tap.notify_deleted_open_holders(service, scan)
    assert len(sent) == 1
    assert manager.delivered[0]["instance_id"] == "inst-owner-1"
    assert manager.delivered[0]["source"] == (
        "system:disk_watchdog_owner_tap"
    )
    message = manager.delivered[0]["message"]
    assert "deleted 3.0 GiB file" in message
    assert "/var/tmp/huge.bin" in message
    assert "close/reopen it to free" in message
    row = owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    )
    assert row is not None
    assert row.path == "/var/tmp/huge.bin"
    assert row.payload["kind"] == "deleted-open"
    # The SAME 6 h ledger: a second notice inside the window is skipped.
    sent_again = await owner_tap.notify_deleted_open_holders(service, scan)
    assert sent_again == []
    assert len(manager.delivered) == 1
    # And the ledger row really is the shared one the /tmp tap reads.
    one_hour_ago = datetime.now(timezone.utc).replace(
        tzinfo=None, microsecond=0
    ) - timedelta(hours=1)
    with Session(engine) as session:
        session.add(
            DiskWatchdogNotice(
                kind=owner_tap.NOTICE_KIND,
                population="host:/",
                subject="inst-owner-2",
                path="",
                size_bytes=0,
                notified_at=one_hour_ago.isoformat(),
                outcome="sent",
                payload={},
            )
        )
        session.commit()
    assert owner_tap._rate_limited(engine, "inst-owner-2", owner_tap._now_epoch())


def test_do9b_the_real_proc_readlink_and_stat_path_works(tmp_path):
    """The real-world leg: open + unlink a REAL file, then scan ONLY this
    test process's own /proc/<pid> dir (no fake seam)."""
    size = 4096
    path = tmp_path / "held-open.bin"
    handle = open(path, "wb")
    try:
        handle.write(b"x" * size)
        handle.flush()
        os.unlink(path)
        pid_dir = f"/proc/{os.getpid()}"
        scan = deleted_open.scan_deleted_open(
            proc_root=pid_dir, root_mount="/"
        )
    finally:
        handle.close()
    assert scan["available"] is True
    assert scan["sized_entries"] >= 1
    assert scan["deleted_open_bytes"] >= size
    paths = [holder["path"] for holder in scan["top_holders"]]
    assert str(path) in paths
    holder = next(h for h in scan["top_holders"] if h["path"] == str(path))
    assert holder["size_exact"] is True
    assert holder["bytes"] == size
    assert holder["pid"] == os.getpid()


# ── DO10: the service wiring (the hand-off, the row, the status) ───────


def _wiring_service(engine):
    """The house service helper (a recorder alerter + fake manager)."""
    from .test_b2_review_rounds import _Repo, _service

    return _service(engine, _Repo(engine))


def _stub_scan(**kwargs):
    return {
        "available": True,
        "error": "",
        "deleted_open_bytes": 3 * 1024**3,
        "lower_bound": False,
        "sized_entries": 1,
        "count_only_entries": 0,
        "top_holders": [
            {
                "pid": 7,
                "comm": "python",
                "unit": "ensemble-exec-t.service",
                "path": "/var/tmp/x",
                "bytes": 3 * 1024**3,
                "size_exact": True,
                "instance_id": None,
                "evidence": "",
            }
        ],
        "unattributed": [],
        "scan_ms": 1,
    }


@pytest.mark.asyncio
async def test_do10_the_handoff_records_the_row_the_payload_and_the_status(
    engine, monkeypatch,
):
    from .conftest import make_sample

    monkeypatch.setattr(deleted_open, "scan_deleted_open", _stub_scan)
    svc, alerter = _wiring_service(engine)
    svc.loop = asyncio.get_running_loop()
    # The CAP band (>= cap 0.91, < relay 0.95): sustained, not critical.
    verdict = svc.evaluator.evaluate(
        [
            make_sample(used_ratio=0.92, offset_s=0.0),
            make_sample(used_ratio=0.92, offset_s=300.0),
        ]
    )
    assert verdict.sustained is True
    assert verdict.critical is False

    await svc._emit_deleted_open(verdict)

    rows = [call for call in alerter.calls if "deleted-but-open" in str(
        call.get("text", ""))]
    assert len(rows) == 1
    row = rows[0]
    assert row["severity"] == "caution"  # the cap level, not critical
    assert row["payload"]["deleted_open"]["scan"]["deleted_open_bytes"] == (
        3 * 1024**3
    )
    assert svc._last_deleted_open is not None
    view = await svc.status()
    assert view["deleted_open"] == svc._last_deleted_open


@pytest.mark.asyncio
async def test_do10b_a_critical_verdict_records_a_critical_row(engine):
    from .test_c1_async_dispatch import _sustained

    svc, alerter = _wiring_service(engine)
    svc.loop = asyncio.get_running_loop()
    verdict = _sustained(svc.evaluator)
    assert verdict.critical is True

    await svc._emit_deleted_open(verdict)

    row = next(
        call for call in alerter.calls
        if "deleted-but-open" in str(call.get("text", ""))
    )
    assert row["severity"] == "critical"


@pytest.mark.asyncio
async def test_do10c_a_rate_limit_skip_writes_no_row(engine):
    svc, alerter = _wiring_service(engine)
    svc.loop = asyncio.get_running_loop()
    verdict = SimpleNamespace(
        sustained=True, critical=False, used_ratio=0.93, avail_bytes=10**9
    )
    base = deleted_open.owner_tap._now_epoch()
    first = await deleted_open.run_deleted_open(
        svc, verdict, scan=_stub_scan, now_epoch=base
    )
    assert first["scanned"] is True
    svc._last_deleted_open = first["scan"]
    await svc._emit_deleted_open(verdict)  # gate now closed -> no row
    assert [c for c in alerter.calls if "deleted-but-open" in str(
        c.get("text", ""))] == []


@pytest.mark.asyncio
async def test_do10d_an_unavailable_scan_still_writes_its_one_line_alert(
    engine, tmp_path,
):
    from .test_c1_async_dispatch import _sustained

    svc, alerter = _wiring_service(engine)
    svc.loop = asyncio.get_running_loop()
    verdict = _sustained(svc.evaluator)
    missing = tmp_path / "no-proc"

    await svc._emit_deleted_open(verdict)
    # reset the gate, then run against a missing proc root
    deleted_open._LAST_SCAN_AT.clear()
    alerter.calls.clear()
    result = await deleted_open.run_deleted_open(
        svc, verdict, proc_root=str(missing)
    )
    assert result["scan"]["available"] is False
    assert result["scan"]["deleted_open_bytes"] is None
    assert result["lines"][0].startswith(
        "deleted-but-open estimate UNAVAILABLE:"
    )
    assert result["skipped_reason"] == ""

# ── ITEM 6: static "never deletes / never kills / never closes" pin ──────


def _deleted_open_path() -> pathlib.Path:
    return pathlib.Path(__file__).parents[4] / "daemon/services/disk_watchdog/deleted_open.py"


FORBIDDEN_CALL_ATTRS_DO = {"remove", "unlink", "rmdir", "rmtree", "kill", "killpg", "close"}


def _forbidden_hits_do(path: pathlib.Path) -> list[tuple[int, str]]:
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
                    if alias.name in FORBIDDEN_CALL_ATTRS_DO:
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
                    and func.attr in FORBIDDEN_CALL_ATTRS_DO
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


def test_static_deleted_open_never_deletes_kills_or_closes():
    hits = _forbidden_hits_do(_deleted_open_path())
    assert not hits, "forbidden destructive calls in deleted_open.py: " + ", ".join(
        f"line {ln}: {desc}" for ln, desc in hits
    )


@pytest.mark.asyncio
async def test_behavioural_deleted_open_notice_path_does_not_delete_entry(
    engine, tmp_path,
):
    """The notice path runs (enqueue + ledger) and still does not delete.

    The scan dict is hand-built here (one attributed holder whose path is
    the fixture entry); ``scan_deleted_open`` itself never runs in this
    test — the mounted-proc scanner leg is covered by DO9b.
    """
    from types import SimpleNamespace

    from .conftest import FakeManager, watchdog_config

    entry = tmp_path / "held.bin"
    entry.write_text("x", encoding="utf-8")
    assert entry.exists()

    class _PositionalManager(FakeManager):
        async def enqueue_message_job(
            self, instance_id, message, **kwargs
        ):
            self.delivered.append(
                {"instance_id": instance_id, "message": message, **kwargs}
            )
            return {"status": "queued"}

    manager = _PositionalManager()

    class _InstanceRepo:
        def get(self, instance_id):
            if instance_id == "inst-owner-1":
                return SimpleNamespace(
                    instance_id="inst-owner-1", status="idle"
                )
            return None

    manager._instance_repository = _InstanceRepo()

    scan = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 1024,
        "lower_bound": False,
        "sized_entries": 1,
        "count_only_entries": 0,
        "top_holders": [
            {
                "pid": 11,
                "comm": "python",
                "unit": "ensemble-exec-track-1.service",
                "path": str(entry),
                "bytes": 1024,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            }
        ],
    }
    service = FakeService(
        engine=engine,
        manager=manager,
        config=watchdog_config(owner_notice_enabled=True),
    )

    sent = await owner_tap.notify_deleted_open_holders(service, scan)
    assert manager.delivered, "notice enqueued"
    assert manager.delivered[0]["instance_id"] == "inst-owner-1"
    row = owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    )
    assert row is not None
    assert entry.exists()

# ── BLOCKING 1: effective knob-gate test (attributed + unattributed) ──────


@pytest.mark.asyncio
async def test_deleted_open_knob_off_skips_notices_keeps_estimate_and_board(
    engine, tmp_path,
):
    """Knob OFF: no notices enqueued, no ledger row, estimate+board survive."""
    from .conftest import FakeManager, watchdog_config

    # The production notice call passes (instance_id, message) POSITIONALLY;
    # the conftest FakeManager is keyword-only (`async def
    # enqueue_message_job(self, **kwargs)`), which the per-owner
    # except-swallow would hide. This fake accepts the real call shape so
    # a REMOVED gate would visibly enqueue (and write the ledger row).
    class _PositionalManager(FakeManager):
        async def enqueue_message_job(
            self, instance_id, message, **kwargs
        ):
            self.delivered.append(
                {"instance_id": instance_id, "message": message, **kwargs}
            )
            return {"status": "queued"}

    class _FakeBoard:
        def __init__(self):
            self.items = []

        def list_items(self, **kwargs):
            return {"items": list(self.items), "count": len(self.items)}

        def update_item(self, **kwargs):
            for item in self.items:
                if item.get("id") == kwargs.get("item_id"):
                    if kwargs.get("body_md") is not None:
                        item["body_md"] = kwargs["body_md"]
                    return dict(item)
            raise KeyError(kwargs.get("item_id"))

        def create_item(self, **kwargs):
            item = {
                "id": f"board-{len(self.items) + 1}",
                "title": kwargs.get("title", ""),
                "body_md": kwargs.get("body_md", ""),
                "tags": list(kwargs.get("tags") or []),
                "status": "todo",
            }
            self.items.append(item)
            return item

    manager = _PositionalManager()
    manager._board_service = _FakeBoard()

    class _InstanceRepo:
        def get(self, instance_id):
            if instance_id == "inst-owner-1":
                return SimpleNamespace(
                    instance_id="inst-owner-1", status="idle"
                )
            return None

    manager._instance_repository = _InstanceRepo()
    # attributed holder (instance resolves) + unattributed holder (no instance)
    scan = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 3 * 1024**3,
        "lower_bound": False,
        "sized_entries": 2,
        "count_only_entries": 0,
        "top_holders": [
            {
                "pid": 11,
                "comm": "python",
                "unit": "ensemble-exec-track-1.service",
                "path": "/var/tmp/held.bin",
                "bytes": 2 * 1024**3,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            },
            {
                "pid": 22,
                "comm": "node",
                "unit": "",
                "path": "/var/tmp/unknown.bin",
                "bytes": 1 * 1024**3,
                "size_exact": True,
                "instance_id": None,
                "evidence": "",
            },
        ],
    }
    service = FakeService(
        engine=engine,
        manager=manager,
        config=watchdog_config(owner_notice_enabled=False),
    )

    # (a) notify returns []
    sent = await owner_tap.notify_deleted_open_holders(service, scan)
    assert sent == []

    # (b) no enqueue
    assert manager.delivered == []

    # (c) no ledger row
    row = owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    )
    assert row is None

    # (d) run_deleted_open result still carries estimate + threshold lines
    # (use a stub scan so the gate does not re-run the /proc walk)
    import daemon.services.disk_watchdog.deleted_open as _do

    orig_scan = _do.scan_deleted_open
    _do.scan_deleted_open = lambda **kw: scan
    try:
        result = await _do.run_deleted_open(
            service,
            SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        )
    finally:
        _do.scan_deleted_open = orig_scan
    assert result["scan"]["deleted_open_bytes"] == 3 * 1024**3
    assert result["lines"], "threshold/estimate lines still produced"
    assert result["notices_sent"] == []

    # board card lists BOTH holder kinds
    posted = owner_tap.post_deleted_open_board(service, scan)
    assert posted is not None
    assert len(manager._board_service.items) == 1
    body = manager._board_service.items[0]["body_md"]
    assert "attributed:" in body
    assert "unattributed:" in body


@pytest.mark.asyncio
async def test_deleted_open_knob_on_notices_with_same_scan(engine, tmp_path):
    """Knob ON: notices enqueued and ledger row written (twin of the OFF test)."""
    from .conftest import FakeManager, watchdog_config

    manager = FakeManager()
    # The conftest recorder is keyword-only (`**kwargs`); the production
    # call passes the id/message POSITIONALLY, so the ON-side fake must
    # accept that shape (the DO9 precedent).
    class _PositionalManager(FakeManager):
        async def enqueue_message_job(
            self, instance_id, message, **kwargs
        ):
            self.delivered.append(
                {"instance_id": instance_id, "message": message, **kwargs}
            )
            return {"status": "queued"}

    manager = _PositionalManager()

    class _InstanceRepo:
        def get(self, instance_id):
            if instance_id == "inst-owner-1":
                return SimpleNamespace(
                    instance_id="inst-owner-1", status="idle"
                )
            return None

    manager._instance_repository = _InstanceRepo()
    scan = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 3 * 1024**3,
        "lower_bound": False,
        "sized_entries": 2,
        "count_only_entries": 0,
        "top_holders": [
            {
                "pid": 11,
                "comm": "python",
                "unit": "ensemble-exec-track-1.service",
                "path": "/var/tmp/held.bin",
                "bytes": 2 * 1024**3,
                "size_exact": True,
                "instance_id": "inst-owner-1",
                "evidence": "holder-cgroup",
            },
            {
                "pid": 22,
                "comm": "node",
                "unit": "",
                "path": "/var/tmp/unknown.bin",
                "bytes": 1 * 1024**3,
                "size_exact": True,
                "instance_id": None,
                "evidence": "",
            },
        ],
    }
    service = FakeService(
        engine=engine,
        manager=manager,
        config=watchdog_config(owner_notice_enabled=True),
    )

    sent = await owner_tap.notify_deleted_open_holders(service, scan)
    assert len(sent) >= 1
    assert manager.delivered, "a notice was enqueued"
    assert manager.delivered[0]["instance_id"] == "inst-owner-1"

    row = owner_tap.storage.latest_notice(
        engine, kind=owner_tap.NOTICE_KIND, subject="inst-owner-1"
    )
    assert row is not None


# ── v2.1 requirement B: per-pid holders + zero-entry suppression ─────────


def _fd(proc_root, pid: str, index: int) -> str:
    return str(proc_root / pid / "fd" / str(index))


def test_dedup_one_pid_with_four_fds_renders_one_holder_with_max_bytes(
    tmp_path,
):
    proc_root = _make_proc(
        tmp_path,
        {
            "1234": [
                "/var/tmp/a (deleted)",
                "/var/tmp/b (deleted)",
                "/var/tmp/c (deleted)",
                "/var/tmp/d (deleted)",
            ]
        },
    )
    stat = FakeStat(
        {
            _fd(proc_root, "1234", 0): 100,
            _fd(proc_root, "1234", 1): 4096,
            _fd(proc_root, "1234", 2): 2048,
            _fd(proc_root, "1234", 3): 512,
        }
    )
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    # The stats still count FDs and sum every fd's bytes.
    assert scan["deleted_open_bytes"] == 100 + 4096 + 2048 + 512
    assert scan["sized_entries"] == 4
    assert scan["count_only_entries"] == 0
    assert scan["lower_bound"] is False
    # ONE holder for the pid: max bytes, that fd's path, fd_count 4.
    assert len(scan["top_holders"]) == 1
    holder = scan["top_holders"][0]
    assert holder["pid"] == 1234
    assert holder["bytes"] == 4096
    assert holder["path"] == "/var/tmp/b"
    assert holder["size_exact"] is True
    assert holder["fd_count"] == 4


def test_dedup_two_pids_render_two_holders_sorted(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {
            "200": ["/var/tmp/p200-a (deleted)", "/var/tmp/p200-b (deleted)"],
            "100": ["/var/tmp/p100 (deleted)"],
        },
    )
    stat = FakeStat(
        {
            _fd(proc_root, "200", 0): 5000,
            _fd(proc_root, "200", 1): 10,
            _fd(proc_root, "100", 0): 9000,
        }
    )
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["sized_entries"] == 3
    assert scan["deleted_open_bytes"] == 5000 + 10 + 9000
    holders = scan["top_holders"]
    assert [h["pid"] for h in holders] == [100, 200]
    assert holders[0]["bytes"] == 9000
    assert holders[0]["fd_count"] == 1
    assert holders[1]["bytes"] == 5000
    assert holders[1]["path"] == "/var/tmp/p200-a"
    assert holders[1]["fd_count"] == 2


def test_dedup_ties_are_deterministic(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {
            "20": ["/var/tmp/twenty (deleted)"],
            "10": ["/var/tmp/ten-first (deleted)", "/var/tmp/ten-second (deleted)"],
        },
    )
    stat = FakeStat(
        {
            _fd(proc_root, "20", 0): 4096,
            _fd(proc_root, "10", 0): 4096,
            _fd(proc_root, "10", 1): 4096,
        }
    )
    first = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    second = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert first["top_holders"] == second["top_holders"]
    # Equal bytes: pid ascending; within the pid the FIRST fd wins.
    holders = first["top_holders"]
    assert [h["pid"] for h in holders] == [10, 20]
    assert holders[0]["path"] == "/var/tmp/ten-first"
    assert holders[0]["fd_count"] == 2
    assert holders[1]["fd_count"] == 1


def test_dedup_top_n_is_applied_after_the_dedup(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {
            "1": ["/var/tmp/1a (deleted)", "/var/tmp/1b (deleted)"],
            "2": ["/var/tmp/2a (deleted)", "/var/tmp/2b (deleted)"],
            "3": ["/var/tmp/3a (deleted)"],
        },
    )
    stat = FakeStat(
        {
            _fd(proc_root, "1", 0): 100,
            _fd(proc_root, "1", 1): 50,
            _fd(proc_root, "2", 0): 400,
            _fd(proc_root, "2", 1): 300,
            _fd(proc_root, "3", 0): 200,
        }
    )
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat, top_n=2
    )
    # The stats still count every fd / sum every byte.
    assert scan["sized_entries"] == 5
    assert scan["deleted_open_bytes"] == 100 + 50 + 400 + 300 + 200
    holders = scan["top_holders"]
    assert [h["pid"] for h in holders] == [2, 3]
    assert holders[0]["bytes"] == 400
    assert holders[0]["fd_count"] == 2
    assert holders[1]["bytes"] == 200
    assert holders[1]["fd_count"] == 1


def test_dedup_count_only_pid_is_sorted_last_and_fd_count_counts(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {
            "5": ["/var/tmp/u1 (deleted)", "/var/tmp/u2 (deleted)"],
            "6": ["/var/tmp/sized (deleted)"],
        },
    )
    stat = FakeStat({_fd(proc_root, "6", 0): 1024})
    # pid 5's fds stay unstatable -> count-only
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["sized_entries"] == 1
    assert scan["count_only_entries"] == 2
    assert scan["deleted_open_bytes"] == 1024
    assert scan["lower_bound"] is True
    holders = scan["top_holders"]
    assert [h["pid"] for h in holders] == [6, 5]
    last = holders[-1]
    assert last["size_exact"] is False
    assert last["bytes"] == 0
    assert last["path"] == "/var/tmp/u1"
    assert last["fd_count"] == 2
    line = deleted_open.format_deleted_open_lines(scan, 10**12)[0]
    assert "size unknown ×2 fds" in line


def test_dedup_sized_fd_beats_a_count_only_fd_of_the_same_pid(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {"7": ["/var/tmp/gone (deleted)", "/var/tmp/kept (deleted)"]},
    )
    stat = FakeStat({_fd(proc_root, "7", 1): 2048})
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert len(scan["top_holders"]) == 1
    holder = scan["top_holders"][0]
    assert holder["size_exact"] is True
    assert holder["bytes"] == 2048
    assert holder["path"] == "/var/tmp/kept"
    assert holder["fd_count"] == 2


def test_format_suppresses_the_line_when_there_are_zero_entries(tmp_path):
    proc_root = _make_proc(tmp_path, {"1": ["/var/tmp/plain.bin"]})
    stat = FakeStat({_fd(proc_root, "1", 0): 1024})
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["available"] is True
    assert scan["deleted_open_bytes"] == 0
    assert scan["sized_entries"] == 0
    assert scan["count_only_entries"] == 0
    assert scan["top_holders"] == []
    # Zero entries -> NO line at all (never "0.0 B across 0 entries"),
    # regardless of the threshold.
    assert deleted_open.format_deleted_open_lines(scan, 0) == []
    assert deleted_open.format_deleted_open_lines(scan, 10**12) == []
    # A hand-built zero-entry scan behaves the same way.
    zero = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 0,
        "lower_bound": False,
        "sized_entries": 0,
        "count_only_entries": 0,
        "top_holders": [],
    }
    assert deleted_open.format_deleted_open_lines(zero, 0) == []


def test_format_unavailable_stays_unavailable_with_zero_entries(tmp_path):
    missing = tmp_path / "no-such-proc"
    scan = deleted_open.scan_deleted_open(
        proc_root=str(missing), root_mount=ROOT, stat_fn=FakeStat({})
    )
    assert scan["available"] is False
    assert scan["deleted_open_bytes"] is None
    assert scan["sized_entries"] == 0
    assert scan["count_only_entries"] == 0
    # The zero-entry suppression NEVER applies to an unavailable scan.
    lines = deleted_open.format_deleted_open_lines(scan, 0)
    assert lines == [f"deleted-but-open estimate UNAVAILABLE: {scan['error']}"]
    # total None on an available scan is still "no byte estimate".
    none_total = {
        "available": True,
        "error": "",
        "deleted_open_bytes": None,
        "lower_bound": False,
        "sized_entries": 0,
        "count_only_entries": 0,
        "top_holders": [],
    }
    assert deleted_open.format_deleted_open_lines(none_total, 0) == [
        "deleted-but-open estimate UNAVAILABLE: no byte estimate"
    ]


def test_format_holder_renders_fd_count_only_when_above_one():
    scan = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 5 * 1024**3,
        "lower_bound": False,
        "sized_entries": 3,
        "count_only_entries": 0,
        "top_holders": [
            {
                "pid": 11,
                "comm": "python",
                "unit": "ensemble-exec-t.service",
                "path": "/var/tmp/many",
                "bytes": 3 * 1024**3,
                "size_exact": True,
                "fd_count": 2,
            },
            {
                "pid": 22,
                "comm": "node",
                "unit": "",
                "path": "/var/tmp/one",
                "bytes": 2 * 1024**3,
                "size_exact": True,
                "fd_count": 1,
            },
        ],
    }
    line = deleted_open.format_deleted_open_lines(scan, 10**12)[0]
    assert "pid 11 (python, ensemble-exec-t.service) 3.0 GiB ×2 fds" in line
    assert "pid 22 (node) 2.0 GiB" in line
    assert "pid 22 (node) 2.0 GiB ×" not in line


def test_threshold_line_still_only_above_the_threshold_after_dedup(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {"1234": ["/var/tmp/a (deleted)", "/var/tmp/b (deleted)"]},
    )
    stat = FakeStat(
        {
            _fd(proc_root, "1234", 0): 3 * 1024**3,
            _fd(proc_root, "1234", 1): 1 * 1024**3,
        }
    )
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    assert scan["deleted_open_bytes"] == 4 * 1024**3
    above = deleted_open.format_deleted_open_lines(scan, 2 * 1024**3)
    assert len(above) == 2
    assert "exceed the alert threshold" in above[1]
    exact = deleted_open.format_deleted_open_lines(scan, 4 * 1024**3)
    assert len(exact) == 1
    assert "exceed" not in exact[0]
    below = deleted_open.format_deleted_open_lines(scan, 8 * 1024**3)
    assert len(below) == 1


def test_owner_tap_board_body_renders_the_new_holder_shape(tmp_path):
    proc_root = _make_proc(
        tmp_path,
        {
            "1234": ["/var/tmp/a (deleted)", "/var/tmp/b (deleted)"],
            "5678": ["/var/tmp/u (deleted)"],
        },
    )
    stat = FakeStat(
        {
            _fd(proc_root, "1234", 0): 100,
            _fd(proc_root, "1234", 1): 4096,
        }
    )
    scan = deleted_open.scan_deleted_open(
        proc_root=str(proc_root), root_mount=ROOT, stat_fn=stat
    )
    scan["top_holders"][0]["instance_id"] = "inst-owner-1"
    body = owner_tap._deleted_open_body(scan)
    assert body
    text = "\n".join(body)
    assert "deleted-but-open holders (unlinked files still open):" in text
    assert "pid 1234 (python, ) 4.0 KiB /var/tmp/b" in text
    assert "pid 5678 (python, ) size unknown /var/tmp/u" in text
    # The unmodified owner-tap helper renders an fd_count-bearing scan
    # with no error too (and the zero-entry scan renders only the header).
    zero = {
        "available": True,
        "error": "",
        "deleted_open_bytes": 0,
        "lower_bound": False,
        "sized_entries": 0,
        "count_only_entries": 0,
        "top_holders": [],
    }
    assert owner_tap._deleted_open_body(zero)
