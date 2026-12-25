"""V2.1 owner-tap attribution legs (dw21-owner-tap-legs).

The dead ``spawn-cmdline`` leg is replaced by two recorded-hint legs in
``owner_tap.attribute()``:

* **(a) holder-cgroup** — a live holder process (unchanged).
* **(b) spawn-path-hint** — a spawn whose recorded ``/tmp`` path hints
  name the entry, a parent, or something inside it, inside the entry's
  creation window.
* **(c) spawn-cwd** — a spawn whose recorded cwd lies under the entry,
  inside the same window.

Precedence is (a) → (b) → (c); each leg returns the FIRST matching
row's instance (rows are newest-first). ``_hint_rows`` is monkeypatched
here — the real ``path_hints`` repository module lands in a sibling
module and is never imported by these tests.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from daemon.services.disk_watchdog import owner_tap, storage
from daemon.services.disk_watchdog.owner_tap import NOTICE_KIND

from .conftest import watchdog_config


# ── the fakes (own copies — the shared conftest is frozen) ──────────────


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
    """The spawn-ledger repository stand-in (rows only)."""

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

    def update_item(self, **kwargs):
        return dict(self.items[0]) if self.items else {}


class FakeManager:
    """Positional-accepting manager stand-in (the notice call is
    ``enqueue_message_job(owner_id, message, source=...)``)."""

    def __init__(self, *, instances=(), spawn_rows=()):
        self.engine = None
        self._instance_repository = FakeInstanceRepository(instances)
        self._bash_spawn_repository = FakeBashSpawnRepository(spawn_rows)
        self._board_service = FakeBoard()
        self.delivered: list[dict] = []

    @property
    def board_service(self):
        return self._board_service

    async def enqueue_message_job(self, *args, **kwargs):
        self.delivered.append({"args": args, "kwargs": kwargs})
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
        self.evaluator = None


def _live_instance(instance_id="inst-owner-1", status="idle"):
    """A live (non-terminal) owner instance.

    The DEFAULT status is ``idle``: under the D8 instance-status guard a
    notice to an owner whose status is ``running`` / ``waiting_children``
    is DEFERRED (outcome ``deferred-instance-busy``), never dropped. The
    delivery fixtures below therefore model an IDLE owner — the busy-owner
    deferral itself is pinned by test_owner_tap_instance_busy.py.
    """
    return SimpleNamespace(
        instance_id=instance_id, instance_metadata={}, status=status
    )


def _spawn_row(*, tracking_id="track-holder", instance_id="inst-holder"):
    return SimpleNamespace(
        tracking_id=tracking_id,
        instance_id=instance_id,
        command_sanitized="bash",  # argv[0] only — the real sanitized shape
        created_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    )


def _hint_row(
    *,
    tracking_id="track-hint",
    instance_id="inst-hint",
    path_hints=(),
    cwd=None,
    created_epoch=None,
):
    if created_epoch is None:
        created_epoch = time.time() - 30
    return SimpleNamespace(
        tracking_id=tracking_id,
        instance_id=instance_id,
        cwd=cwd,
        path_hints=list(path_hints),
        created_at=datetime.fromtimestamp(
            created_epoch, timezone.utc
        ).isoformat(),
    )


def _entry(path, mtime_epoch, *, size=4096):
    return {
        "path": str(path),
        "size_bytes": size,
        "mtime_epoch": mtime_epoch,
        "size_exact": True,
    }


def _empty_proc(tmp_path):
    proc_root = tmp_path / "proc"
    proc_root.mkdir(exist_ok=True)
    return proc_root


def _make_entry(tmp_path, *, name="big-entry", size=4096, age_s=60):
    root = tmp_path / "tmp"
    root.mkdir(exist_ok=True)
    entry = root / name
    entry.write_bytes(b"x" * size)
    stamp = time.time() - age_s
    os.utime(entry, (stamp, stamp))
    return entry


@pytest.fixture(autouse=True)
def _reset_scan_state():
    owner_tap._LAST_SCAN_AT.clear()
    yield
    owner_tap._LAST_SCAN_AT.clear()


def _patch_hints(monkeypatch, rows):
    monkeypatch.setattr(
        owner_tap, "_hint_rows", lambda *_a, **_k: list(rows)
    )


# ── leg (b): recorded path hint ─────────────────────────────────────────


def test_leg_b_direct_hint_matches_the_entry(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/big", mtime)
    _patch_hints(
        monkeypatch,
        [_hint_row(path_hints=["/tmp/x/big"], created_epoch=mtime + 10)],
    )
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result == {
        "instance_id": "inst-hint",
        "evidence": "spawn-path-hint",
    }


def test_leg_b_parent_hint_matches(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/sub", mtime)
    _patch_hints(
        monkeypatch,
        [_hint_row(path_hints=["/tmp/x"], created_epoch=mtime + 10)],
    )
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result["instance_id"] == "inst-hint"
    assert result["evidence"] == "spawn-path-hint"


def test_leg_b_child_hint_matches(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x", mtime)
    _patch_hints(
        monkeypatch,
        [_hint_row(path_hints=["/tmp/x/out.csv"], created_epoch=mtime + 10)],
    )
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result["instance_id"] == "inst-hint"
    assert result["evidence"] == "spawn-path-hint"


# ── leg (c): recorded cwd under the entry ───────────────────────────────


def test_leg_c_cwd_under_entry_and_cwd_equal_entry(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    proc_root = _empty_proc(tmp_path)

    # cwd UNDER the entry
    entry = _entry("/tmp/x/dir", mtime)
    _patch_hints(
        monkeypatch,
        [
            _hint_row(
                instance_id="inst-cwd-under",
                cwd="/tmp/x/dir/sub/child",
                created_epoch=mtime + 10,
            )
        ],
    )
    result = owner_tap.attribute(entry, None, None, proc_root=str(proc_root))
    assert result["instance_id"] == "inst-cwd-under"
    assert result["evidence"] == "spawn-cwd"

    # cwd EQUAL to the entry
    _patch_hints(
        monkeypatch,
        [
            _hint_row(
                instance_id="inst-cwd-equal",
                cwd="/tmp/x/dir",
                created_epoch=mtime + 10,
            )
        ],
    )
    result = owner_tap.attribute(entry, None, None, proc_root=str(proc_root))
    assert result["instance_id"] == "inst-cwd-equal"
    assert result["evidence"] == "spawn-cwd"


def test_leg_c_cwd_outside_the_entry_does_not_match(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/dir", mtime)
    _patch_hints(
        monkeypatch,
        [_hint_row(cwd="/tmp/x/other", created_epoch=mtime + 10)],
    )
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result == {"instance_id": None, "evidence": ""}


# ── the window (both recorded legs share it) ────────────────────────────


@pytest.mark.parametrize("leg", ["hint", "cwd"])
def test_window_bounds(tmp_path, monkeypatch, leg):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/big", mtime)
    proc_root = _empty_proc(tmp_path)

    def row(created_epoch):
        if leg == "hint":
            return _hint_row(
                path_hints=["/tmp/x/big"], created_epoch=created_epoch
            )
        return _hint_row(cwd="/tmp/x/big/sub", created_epoch=created_epoch)

    # 1 s before the window start -> no match
    _patch_hints(
        monkeypatch,
        [row(mtime - owner_tap.MAX_ENTRY_AGE_S - 1.0)],
    )
    assert owner_tap.attribute(
        entry, None, None, proc_root=str(proc_root)
    ) == {"instance_id": None, "evidence": ""}

    # 1 s after the window end -> no match
    _patch_hints(
        monkeypatch,
        [row(mtime + owner_tap.SPAWN_WINDOW_TAIL_S + 1.0)],
    )
    assert owner_tap.attribute(
        entry, None, None, proc_root=str(proc_root)
    ) == {"instance_id": None, "evidence": ""}

    # inside the window -> match
    _patch_hints(monkeypatch, [row(mtime + 100.0)])
    result = owner_tap.attribute(entry, None, None, proc_root=str(proc_root))
    assert result["instance_id"] == "inst-hint"
    assert result["evidence"] == (
        "spawn-path-hint" if leg == "hint" else "spawn-cwd"
    )


# ── precedence + newest row wins ────────────────────────────────────────


def test_precedence_holder_over_hint_over_cwd(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/big", mtime)

    # (a) holder beats both recorded legs
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "1234"
    pid_dir.mkdir(parents=True, exist_ok=True)
    (pid_dir / "cgroup").write_text(
        "0::/system.slice/ensemble-exec-track-holder.service\n",
        encoding="utf-8",
    )
    os.symlink("/tmp/x/big/sub", str(pid_dir / "cwd"))
    manager = FakeManager(spawn_rows=[_spawn_row()])
    _patch_hints(
        monkeypatch,
        [
            _hint_row(
                instance_id="inst-hint",
                path_hints=["/tmp/x/big"],
                cwd="/tmp/x/big",
                created_epoch=mtime + 10,
            )
        ],
    )
    result = owner_tap.attribute(
        entry, None, manager, proc_root=str(proc_root)
    )
    assert result == {
        "instance_id": "inst-holder",
        "evidence": "holder-cgroup",
    }

    # (b) hint beats (c) even when the cwd row is NEWER
    _patch_hints(
        monkeypatch,
        [
            _hint_row(
                instance_id="inst-cwd",
                cwd="/tmp/x/big",
                created_epoch=mtime + 20,
            ),
            _hint_row(
                instance_id="inst-hint",
                path_hints=["/tmp/x/big"],
                created_epoch=mtime + 10,
            ),
        ],
    )
    proc_empty = tmp_path / "proc-empty"
    proc_empty.mkdir(exist_ok=True)
    result = owner_tap.attribute(
        entry, None, manager, proc_root=str(proc_empty)
    )
    assert result == {
        "instance_id": "inst-hint",
        "evidence": "spawn-path-hint",
    }


def test_most_recent_matching_row_wins(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/big", mtime)
    # rows are newest-first; the first matching row is returned
    _patch_hints(
        monkeypatch,
        [
            _hint_row(
                instance_id="inst-new",
                path_hints=["/tmp/x/big"],
                created_epoch=mtime + 20,
            ),
            _hint_row(
                instance_id="inst-old",
                path_hints=["/tmp/x/big"],
                created_epoch=mtime + 10,
            ),
        ],
    )
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result["instance_id"] == "inst-new"
    assert result["evidence"] == "spawn-path-hint"


# ── unattributable + never-raise ────────────────────────────────────────


def test_unattributable_entry_is_none_with_empty_evidence(
    tmp_path, monkeypatch
):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/big", mtime)
    _patch_hints(
        monkeypatch,
        [
            _hint_row(
                path_hints=["/tmp/elsewhere/file"],
                cwd="/tmp/elsewhere",
                created_epoch=mtime + 10,
            )
        ],
    )
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result == {"instance_id": None, "evidence": ""}


def test_hint_rows_raising_never_raises(tmp_path, monkeypatch):
    mtime = 1_700_000_000.0
    entry = _entry("/tmp/x/big", mtime)

    def boom(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(owner_tap, "_hint_rows", boom)
    result = owner_tap.attribute(
        entry, None, None, proc_root=str(_empty_proc(tmp_path))
    )
    assert result == {"instance_id": None, "evidence": ""}


def test_real_hint_rows_absence_is_an_empty_list():
    """The hint repository module is not in this tree yet — the real
    ``_hint_rows`` swallows the ImportError and returns []."""
    rows = owner_tap._hint_rows(None, None)
    assert rows == []


# ── rate limit unchanged on the recorded legs ───────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("leg", ["hint", "cwd"])
async def test_rate_limit_applies_to_recorded_legs(
    engine, tmp_path, monkeypatch, leg
):
    from sqlmodel import Session

    from daemon.models.disk_watchdog import DiskWatchdogNotice

    entry = _make_entry(tmp_path, size=4096)
    proc_root = _empty_proc(tmp_path)
    now = time.time()
    if leg == "hint":
        rows = [_hint_row(path_hints=[str(entry)], created_epoch=now - 30)]
    else:
        rows = [_hint_row(cwd=str(entry), created_epoch=now - 30)]
    _patch_hints(monkeypatch, rows)
    manager = FakeManager(instances=[_live_instance("inst-hint")])
    service = FakeService(engine=engine, manager=manager)
    one_hour_ago = datetime.now(timezone.utc).replace(
        tzinfo=None, microsecond=0
    ) - timedelta(hours=1)
    with Session(engine) as session:
        session.add(
            DiskWatchdogNotice(
                kind=NOTICE_KIND,
                population="host:/",
                subject="inst-hint",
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
    assert len(result["entries"]) == 1
    finding = result["entries"][0]
    assert finding["instance_id"] == "inst-hint"
    assert finding["evidence"] == (
        "spawn-path-hint" if leg == "hint" else "spawn-cwd"
    )
    assert finding["outcome"] == "rate-limited"


# ── result["legs"] counts ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_run_owner_tap_reports_per_leg_counts(
    engine, tmp_path, monkeypatch
):
    entry_a = _make_entry(tmp_path, name="alpha", size=4096)
    entry_b = _make_entry(tmp_path, name="beta", size=4096)
    entry_c = _make_entry(tmp_path, name="gamma", size=4096)
    _make_entry(tmp_path, name="delta", size=4096)  # unattributed

    # (a) a live holder of alpha
    proc_root = tmp_path / "proc"
    pid_dir = proc_root / "4321"
    pid_dir.mkdir(parents=True, exist_ok=True)
    (pid_dir / "cgroup").write_text(
        "0::/system.slice/ensemble-exec-track-holder.service\n",
        encoding="utf-8",
    )
    os.symlink(str(entry_a), str(pid_dir / "cwd"))

    created = time.time() - 30
    rows = [
        _hint_row(
            instance_id="inst-beta",
            path_hints=[str(entry_b)],
            created_epoch=created,
        ),
        _hint_row(
            instance_id="inst-gamma",
            cwd=str(entry_c),
            created_epoch=created,
        ),
    ]
    _patch_hints(monkeypatch, rows)

    instances = [
        _live_instance("inst-holder"),
        _live_instance("inst-beta"),
        _live_instance("inst-gamma"),
    ]
    manager = FakeManager(instances=instances, spawn_rows=[_spawn_row()])
    service = FakeService(engine=engine, manager=manager)

    result = await owner_tap.run_owner_tap(
        service,
        SimpleNamespace(used_ratio=0.93, avail_bytes=10**9),
        tmp_root=str(tmp_path / "tmp"),
        proc_root=str(proc_root),
    )

    assert result["legs"] == {
        "holder-cgroup": 1,
        "spawn-path-hint": 1,
        "spawn-cwd": 1,
        "unattributed": 1,
    }
    assert len(result["entries"]) == 4
    by_path = {item["path"]: item for item in result["entries"]}
    assert by_path[str(entry_a)]["evidence"] == "holder-cgroup"
    assert by_path[str(entry_b)]["evidence"] == "spawn-path-hint"
    assert by_path[str(entry_c)]["evidence"] == "spawn-cwd"
    assert by_path[str(entry_a)]["instance_id"] == "inst-holder"
    assert by_path[str(entry_b)]["instance_id"] == "inst-beta"
    assert by_path[str(entry_c)]["instance_id"] == "inst-gamma"
    delta = [
        item for item in result["entries"] if item["evidence"] == ""
    ]
    assert len(delta) == 1
    assert delta[0]["instance_id"] is None
    assert storage.latest_notice(engine, kind=NOTICE_KIND, subject="inst-beta")
