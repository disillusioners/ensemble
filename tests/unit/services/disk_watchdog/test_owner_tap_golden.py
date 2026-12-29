"""GOLDEN — byte-identical owner-tap result pin (anomaly 730b2f9b).

ORIGINAL derivation (run on the BASE tree, pre-change):
  /home/nea/ensemble-src/.venv/bin/python -m tests.unit.services.disk_watchdog.test_owner_tap_golden --derive

Base commit: ae57716f96ca4a2c3e3cea61ddc5a6e212599bbc
Derivation date: 2026-12-22

RE-DERIVATION (D8, 2026-12-25) — base commit
b6aea735a9d5089a42f0bfb053797813567a0be7. The canonical venv's editable
.pth points at a FOREIGN worktree, so PYTHONPATH MUST be pinned to the
tree being derived and ``daemon.__file__`` MUST be printed (and checked)
before deriving:

  cd /home/nea/ensemble-src-wt-ari-d8-owner-tap-repin
  PYTHONPATH=$PWD /home/nea/ensemble-src-wt-ari-wedge-d7d8/.venv/bin/python \
    -c "import daemon; print(daemon.__file__)"
  PYTHONPATH=$PWD /home/nea/ensemble-src-wt-ari-wedge-d7d8/.venv/bin/python \
    -m tests.unit.services.disk_watchdog.test_owner_tap_golden --derive

The D8 instance-status guard added ONE key to the scan result —
``result.deferred_instance_busy`` (0 when nothing was deferred). The
delivery owners were re-pinned from status "running" to "idle" (a busy
owner is DEFERRED, never notified — that deferral is pinned by
test_owner_tap_instance_busy.py). The ONLY payload delta versus the
previous golden is the added ``"deferred_instance_busy": 0`` key; every
other byte is unchanged.

RE-DERIVATION (R3 renderers-age, 2026-12-29) — base commit
c8555ce46 (the fix wave's integration tip).  THE READING'S AGE IS NOW
PART OF THE FACT: the owner-tap board body carries the age fragment
(``(sampled 37s ago)`` / ``(STALE — sampled 4210s ago)`` /
``(STALE — sampled age unknown)``), and the age is TIME-DEPENDENT — a
byte-exact golden cannot pin a moving value.  So:

* the golden's verdict is now a REAL ``ReclaimVerdict`` carrying the
  reading's ABSOLUTE stamp (the dataclass has carried the field since
  the R3 vocabulary landed), 37 s before the frozen now;
* the ONE volatile field — the age fragment — is NORMALISED to the
  canonical token ``<AGE>`` before the comparison, so the golden keeps
  pinning EVERY OTHER byte byte-for-byte (the delta versus the previous
  golden is the fragment alone: ``used.`` → ``used <AGE>.``);
* the age itself is pinned where it belongs:
  ``test_verdict_reading_age.py``.

Derivation (the canonical venv's editable .pth points at a FOREIGN
worktree — PYTHONPATH MUST be pinned and ``daemon.__file__`` MUST be
printed and checked before deriving):

  cd /home/nea/ensemble-src-wt-dw-fx-renderers
  PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python \
    -c "import daemon; print(daemon.__file__)"
  PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python \
    -m tests.unit.services.disk_watchdog.test_owner_tap_golden --derive

FINAL FIX WAVE (2026-12-29, golden-shape A) — THE NORMALISER IS
SHAPE-ANCHORED, NEVER KEYWORD-ANCHORED.  The R3 normaliser matched ANY
parenthesised fragment that merely CONTAINED the word "sampled"
(``\\([^()]*sampled[^()]*\\)``), so a MALFORMED age — ``(sampled later)`` /
``(sampled 37 ago)`` / ``(sampled age unknown)`` — normalised away and the
golden STILL PASSED: the pin was on the PRESENCE of the age, never on its
SHAPE.  Now:

* ONE strict shape (``_STRICT_AGE_RE``) — the fresh form
  ``(sampled 37s ago)`` and the stale form ``(STALE — sampled 4210s ago)``,
  N an integer >= 0 (``(sampled 0s ago)`` is the N=0 instance of the
  FRESH shape — the STALE MARKER, not the number, distinguishes stale);
* the normaliser ONLY ever normalises a WELL-FORMED age — a malformed
  fragment is LEFT IN PLACE, so the golden's comparison FAILS;
* a FUTURE parenthetical that merely contains the word "sampled" (e.g.
  ``(sampled from the pool)``) is NOT swallowed;
* the strict shape is asserted on the RAW (pre-normalised) body;
* the MUTATION PROOF: a SCRATCH COPY of the renderer with the age
  DELETED and one with the age MALFORMED both make the golden RED.

The test asserts ``json.dumps(collect(), sort_keys=True) ==
json.dumps(GOLDEN, sort_keys=True)`` and PASSES on base. The collect()
function freezes ``owner_tap._now_epoch`` and ``owner_tap.storage.now_iso``,
clears ``_LAST_SCAN_AT``, builds the fixture under a temp root (whose
path is normalised to ``<ROOT>``), and runs the tap end to end with local
fakes modelled on test_owner_tap.py's FakeManager/FakeBoard/FakeService/
FakeFences. The scan order is normalised to sorted-by-path so the golden
is deterministic.

The preloaded ``attribute(..., spawn_rows=, hint_rows=)`` form is checked
by a separate test guarded by ``inspect.signature`` (it runs once the
sibling module lands) and is deliberately NOT part of the byte-identical
golden, so the golden stays stable across the offload change.
"""

from __future__ import annotations

import argparse
import importlib.util
import inspect
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine, Session

from daemon.services.disk_watchdog import owner_tap, storage
from daemon.services.disk_watchdog.owner_tap import NOTICE_KIND

from .conftest import watchdog_config

# Local fakes (modelled on test_owner_tap.py).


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
    def __init__(self, spawn_rows=(), hints=()):
        self.spawn_rows = list(spawn_rows)
        self.hints = list(hints)

    def list_all(self):
        return list(self.spawn_rows)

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
    def __init__(self, *, instances=(), spawn_rows=(), hints=(), engine=None):
        self.engine = engine
        self._instance_repository = FakeInstanceRepository(instances)
        self._bash_spawn_repository = FakeBashSpawnRepository(spawn_rows, hints)
        self._board_service = FakeBoard()
        self.delivered = []
        self._boom = False

    @property
    def board_service(self):
        return self._board_service

    async def enqueue_message_job(self, instance_id, message, **kwargs):
        if instance_id == "inst-fail":
            raise RuntimeError("boom")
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


def _live_instance(instance_id, status="idle"):
    """A live (non-terminal) owner instance.

    The DEFAULT status is ``idle``: under the D8 instance-status guard a
    notice to an owner whose status is ``running`` / ``waiting_children``
    is DEFERRED (outcome ``deferred-instance-busy``), never dropped. The
    golden's delivery fixtures below therefore model an IDLE owner — the
    busy-owner deferral itself is pinned by test_owner_tap_instance_busy.py.
    The EXPLICIT terminal status (``completed``) below models the
    dead-owner case and is left alone.
    """
    return SimpleNamespace(instance_id=instance_id, instance_metadata={}, status=status)


def _spawn_row(*, tracking_id, instance_id):
    return SimpleNamespace(
        tracking_id=tracking_id,
        instance_id=instance_id,
        command_sanitized="bash -lc /bin/true",
        created_at=None,  # filled in by caller
    )


FROZEN_NOW = 1_700_000_000.0
FROZEN_NOW_ISO = datetime.fromtimestamp(FROZEN_NOW, timezone.utc).replace(
    tzinfo=None
).isoformat()
FROZEN_NOW_ISO_AWARE = datetime.fromtimestamp(
    FROZEN_NOW, timezone.utc
).isoformat()

#: The reading's ABSOLUTE stamp — 37 s before the frozen now.  The
#: golden's verdict is a REAL ``ReclaimVerdict`` (the dataclass carries
#: the stamp field), so the age is derived exactly as production does.
READING_AGE_S = 37.0
READING_STAMP = datetime.fromtimestamp(
    FROZEN_NOW - READING_AGE_S, timezone.utc
).replace(tzinfo=None).isoformat()

#: THE AGE IS TIME-DEPENDENT — the golden NORMALISES it out (one
#: canonical token) so it keeps pinning every OTHER byte exactly.  The
#: age itself is pinned where it belongs:
#: ``test_verdict_reading_age.py``.  NOTHING else is normalised: the
#: golden's value is the drift detection of every other byte.
#:
#: THE MATCHER IS SHAPE-ANCHORED, NEVER KEYWORD-ANCHORED.  The R3
#: matcher (``\([^()]*sampled[^()]*\)``) swallowed ANY parenthesised
#: fragment that merely CONTAINED the word "sampled" — so a MALFORMED
#: age (``(sampled later)`` / ``(sampled 37 ago)`` / ``(sampled age
#: unknown)``) normalised away and the golden STILL PASSED: the pin was
#: on the PRESENCE of the age, never on its SHAPE.  The strict shape is
#: ONE regex, anchored on the SHAPE:
#:
#: * ``(sampled 37s ago)`` — fresh (inside the staleness bound);
#: * ``(STALE — sampled 4210s ago)`` — past the bound.
#:
#: N is an INTEGER >= 0 — ``(sampled 0s ago)`` is simply the N=0
#: instance of the FRESH shape (the STALE MARKER, not the number, is
#: what distinguishes stale).
_STRICT_AGE_RE = re.compile(r"\((?:STALE — )?sampled \d+s ago\)")


def _norm_age(text: str) -> str:
    """The reading's age fragment → one canonical token.

    ONLY a WELL-FORMED age is normalised: a malformed fragment is LEFT
    IN PLACE, so the golden's comparison against the expected literal
    FAILS — a malformed age can never hide behind the token.  The
    matcher is SHAPE-anchored, so a future parenthetical that merely
    contains the word "sampled" (e.g. ``(sampled from the pool)``) is
    NOT swallowed either.

    The golden pins WHERE the age rides (beside the reading), never its
    value.
    """
    return _STRICT_AGE_RE.sub("<AGE>", text)


def _verdict():
    """The golden's verdict — a REAL ``ReclaimVerdict`` carrying the
    reading's ABSOLUTE stamp (the dataclass has carried the field since
    the R3 vocabulary landed; the age is derived from it at render
    time)."""
    from daemon.services.disk_watchdog.evaluator import (
        KIND_DISK_CLEANUP,
        ReclaimVerdict,
    )

    return ReclaimVerdict(
        issued_at_epoch=FROZEN_NOW,
        kind=KIND_DISK_CLEANUP,
        population="host:/",
        sustained=True,
        ratio_breach=True,
        avail_breach=False,
        relay=False,
        used_ratio=0.93,
        avail_bytes=1 << 30,
        cap_ratio=0.91,
        relay_ratio=0.95,
        caution_bytes=100,
        sustain_s=300,
        config_valid=True,
        reason="sustained cap breach",
        token="t",
        level="critical",
        sampled_at=READING_STAMP,
    )


def _norm(obj, root):
    if isinstance(obj, str):
        return obj.replace(root, "<ROOT>")
    if isinstance(obj, dict):
        return {k: _norm(v, root) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_norm(x, root) for x in obj]
    return obj


def _build_context(engine, tmp_root):
    """Build the fixture entries + manager + proc_root under tmp_root."""
    import os

    os.makedirs(tmp_root, exist_ok=True)
    scan_root = os.path.join(tmp_root, "scan")
    os.makedirs(scan_root, exist_ok=True)

    names = [
        "01-holder",
        "02-hint",
        "03-cwd",
        "04-unattributed",
        "05-dead",
        "06-fail",
        "07-pair-a",
        "08-pair-b",
    ]
    entries = {}
    for name in names:
        p = os.path.join(scan_root, name)
        with open(p, "wb") as fh:
            fh.write(b"x" * 4096)
        stamp = FROZEN_NOW - 60
        os.utime(p, (stamp, stamp))
        entries[name] = p

    proc_root = os.path.join(tmp_root, "proc")
    os.makedirs(proc_root, exist_ok=True)
    pid_dir = os.path.join(proc_root, "1234")
    os.makedirs(pid_dir, exist_ok=True)
    with open(os.path.join(pid_dir, "cgroup"), "w", encoding="utf-8") as fh:
        fh.write("0::/system.slice/ensemble-exec-track-holder.service\n")
    os.symlink(entries["01-holder"], os.path.join(pid_dir, "cwd"))

    # Spawn row for the holder (created_at aware, within the window).
    holder_spawn = SimpleNamespace(
        tracking_id="track-holder",
        instance_id="inst-holder",
        command_sanitized="bash -lc /bin/true",
        created_at=FROZEN_NOW_ISO_AWARE,
    )

    hint_rows = [
        SimpleNamespace(
            tracking_id="track-hint",
            instance_id="inst-hint",
            cwd=None,
            path_hints=[entries["02-hint"]],
            created_at=FROZEN_NOW_ISO_AWARE,
        ),
        SimpleNamespace(
            tracking_id="track-cwd",
            instance_id="inst-cwd",
            cwd=os.path.join(entries["03-cwd"], "sub"),
            path_hints=[],
            created_at=FROZEN_NOW_ISO_AWARE,
        ),
        SimpleNamespace(
            tracking_id="track-dead",
            instance_id="inst-dead",
            cwd=None,
            path_hints=[entries["05-dead"]],
            created_at=FROZEN_NOW_ISO_AWARE,
        ),
        SimpleNamespace(
            tracking_id="track-fail",
            instance_id="inst-fail",
            cwd=None,
            path_hints=[entries["06-fail"]],
            created_at=FROZEN_NOW_ISO_AWARE,
        ),
        SimpleNamespace(
            tracking_id="track-pair",
            instance_id="inst-pair",
            cwd=None,
            path_hints=[entries["07-pair-a"], entries["08-pair-b"]],
            created_at=FROZEN_NOW_ISO_AWARE,
        ),
    ]

    instances = [
        # The DELIVERY owners are IDLE: under the D8 instance-status guard
        # a notice to a busy owner (running / waiting_children) is DEFERRED,
        # not delivered. The dead owner keeps its explicit terminal status.
        _live_instance("inst-holder", "idle"),
        _live_instance("inst-hint", "idle"),
        _live_instance("inst-cwd", "idle"),
        _live_instance("inst-dead", "completed"),
        _live_instance("inst-fail", "idle"),
        _live_instance("inst-pair", "idle"),
    ]

    manager = FakeManager(
        instances=instances,
        spawn_rows=[holder_spawn],
        hints=hint_rows,
        engine=engine,
    )

    config = watchdog_config(owner_notice_enabled=True, owner_size_floor_bytes=10)
    service = FakeService(engine=engine, manager=manager, config=config)

    return {
        "scan_root": scan_root,
        "proc_root": proc_root,
        "entries": entries,
        "manager": manager,
        "service": service,
        "config": config,
    }


def _lazy_attributes(ctx):
    """Lazy attribute() result per entry."""
    out = {}
    for name, path in ctx["entries"].items():
        out[name] = owner_tap.attribute(
            {"path": path, "size_bytes": 4096, "mtime_epoch": FROZEN_NOW - 60},
            ctx["service"].engine,
            ctx["manager"],
            proc_root=ctx["proc_root"],
        )
    return out


def collect_raw():
    """The deterministic snapshot — WITHOUT the age normalisation.

    The bodies carry the reading's AGE VERBATIM here: the strict shape
    of the age fragment is asserted on this RAW text (a normaliser that
    swallows a malformed fragment would hide the malformation behind
    the token).
    """
    import os

    # Frozen clock.
    orig_now = owner_tap._now_epoch
    orig_iso = owner_tap.storage.now_iso
    owner_tap._now_epoch = lambda: FROZEN_NOW
    owner_tap.storage.now_iso = lambda: FROZEN_NOW_ISO

    # Fresh engine.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    # Make sure the notice table exists (conftest imports it; here we import).
    from daemon.models.disk_watchdog import DiskWatchdogNotice  # noqa: F401

    DiskWatchdogNotice.__table__.create(engine, checkfirst=True)

    tmp_root = tempfile.mkdtemp(prefix="owner-tap-golden-")
    owner_tap._LAST_SCAN_AT.clear()

    # Wrap scan_tmp_entries so the processing order is deterministic.
    real_scan = owner_tap.scan_tmp_entries

    def _sorted_scan(*a, **k):
        rows = real_scan(*a, **k)
        return sorted(rows, key=lambda r: r["path"])

    owner_tap.scan_tmp_entries = _sorted_scan

    try:
        ctx = _build_context(engine, tmp_root)
        service = ctx["service"]
        manager = ctx["manager"]
        verdict = _verdict()

        # run_owner_tap is async → drive it with a fresh event loop.
        import asyncio

        async def _run():
            return await owner_tap.run_owner_tap(
                service,
                verdict,
                tmp_root=ctx["scan_root"],
                proc_root=ctx["proc_root"],
            )

        loop = asyncio.new_event_loop()
        try:
            run_result = loop.run_until_complete(_run())
        finally:
            loop.close()

        # Card body from the FakeBoard.
        card_body = ""
        if manager._board_service.items:
            card_body = manager._board_service.items[0].get("body_md", "")

        board_body = owner_tap._board_body(run_result, verdict)

        # (iii) deleted-open body.
        deleted_scan = {
            "available": True,
            "error": "",
            "deleted_open_bytes": 3 * 1024**3,
            "lower_bound": True,
            "sized_entries": 1,
            "count_only_entries": 2,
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
        deleted_result = {
            "deleted_open": deleted_scan,
            "entries": [],
            "notices_sent": [],
            "owner_dead": [],
            "unattributed": [],
        }
        deleted_body = owner_tap._board_body(deleted_result, verdict)

        # (iv) lazy attributes.
        attrs = _lazy_attributes(ctx)

        payload = {
            "result": _norm(run_result, tmp_root),
            # The bodies carry the reading's AGE — the ONE volatile
            # field.  Here the age rides VERBATIM (the strict shape is
            # asserted on this RAW text); ``collect()`` normalises it to
            # the canonical token (the golden pins every OTHER byte,
            # exactly as before).
            "card_body_md": _norm(card_body, tmp_root),
            "board_body_md": _norm(board_body, tmp_root),
            "deleted_open_body_md": _norm(deleted_body, tmp_root),
            "attributes": _norm(attrs, tmp_root),
        }
        return payload
    finally:
        owner_tap.scan_tmp_entries = real_scan
        owner_tap._now_epoch = orig_now
        owner_tap.storage.now_iso = orig_iso
        owner_tap._LAST_SCAN_AT.clear()
        shutil.rmtree(tmp_root, ignore_errors=True)
        engine.dispose()


def collect():
    """The deterministic snapshot used by the golden comparison.

    THE AGE IS TIME-DEPENDENT — the ONE volatile field is normalised to
    the canonical token ``<AGE>`` so the golden keeps pinning every
    OTHER byte byte-for-byte.  ONLY a WELL-FORMED age is normalised (see
    ``_norm_age``): a malformed fragment is left in place, so the
    golden's comparison FAILS rather than hiding it behind the token.
    """
    payload = collect_raw()
    for key in ("card_body_md", "board_body_md", "deleted_open_body_md"):
        payload[key] = _norm_age(payload[key])
    return payload


# Placeholder; replaced by the derived output.
GOLDEN_JSON = r"""{
 "attributes": {
  "01-holder": {
   "evidence": "holder-cgroup",
   "instance_id": "inst-holder"
  },
  "02-hint": {
   "evidence": "spawn-path-hint",
   "instance_id": "inst-hint"
  },
  "03-cwd": {
   "evidence": "spawn-cwd",
   "instance_id": "inst-cwd"
  },
  "04-unattributed": {
   "evidence": "",
   "instance_id": null
  },
  "05-dead": {
   "evidence": "spawn-path-hint",
   "instance_id": "inst-dead"
  },
  "06-fail": {
   "evidence": "spawn-path-hint",
   "instance_id": "inst-fail"
  },
  "07-pair-a": {
   "evidence": "spawn-path-hint",
   "instance_id": "inst-pair"
  },
  "08-pair-b": {
   "evidence": "spawn-path-hint",
   "instance_id": "inst-pair"
  }
 },
 "board_body_md": "disk owner tap \u2014 temporary artefacts at or above the size floor.\nverdict: critical \u2014 93.0% used <AGE>.\n\nattributed (owner notified):\n- <ROOT>/scan/01-holder (4.0 KiB) \u2014 owner inst-holder [holder-cgroup]\n- <ROOT>/scan/02-hint (4.0 KiB) \u2014 owner inst-hint [spawn-path-hint]\n- <ROOT>/scan/03-cwd (4.0 KiB) \u2014 owner inst-cwd [spawn-cwd]\n- <ROOT>/scan/07-pair-a (4.0 KiB) \u2014 owner inst-pair [spawn-path-hint]\n\nattributed (owner gone \u2014 no notice):\n- <ROOT>/scan/05-dead (4.0 KiB) \u2014 owner inst-dead is terminal\n\nunattributed (no evidence \u2014 never guessed):\n- <ROOT>/scan/04-unattributed (4.0 KiB)",
 "card_body_md": "disk owner tap \u2014 temporary artefacts at or above the size floor.\nverdict: critical \u2014 93.0% used <AGE>.\n\nattributed (owner notified):\n- <ROOT>/scan/01-holder (4.0 KiB) \u2014 owner inst-holder [holder-cgroup]\n- <ROOT>/scan/02-hint (4.0 KiB) \u2014 owner inst-hint [spawn-path-hint]\n- <ROOT>/scan/03-cwd (4.0 KiB) \u2014 owner inst-cwd [spawn-cwd]\n- <ROOT>/scan/07-pair-a (4.0 KiB) \u2014 owner inst-pair [spawn-path-hint]\n\nattributed (owner gone \u2014 no notice):\n- <ROOT>/scan/05-dead (4.0 KiB) \u2014 owner inst-dead is terminal\n\nunattributed (no evidence \u2014 never guessed):\n- <ROOT>/scan/04-unattributed (4.0 KiB)",
 "deleted_open_body_md": "disk owner tap \u2014 temporary artefacts at or above the size floor.\nverdict: critical \u2014 93.0% used <AGE>.\n\ndeleted-but-open holders (unlinked files still open):\n- estimate: at least 3.0 GiB across 3 entries (1 sized / 2 count-only)\nattributed:\n- pid 11 (python, ensemble-exec-t1.service) 3.0 GiB /var/tmp/held.bin \u2014 owner inst-owner-1\nunattributed:\n- pid 22 (node, ) size unknown /var/tmp/unknown.bin",
 "result": {
  "board_item": {
   "created": true,
   "detail": "card created",
   "item_id": "board-1"
  },
  "deferred_instance_busy": 0,
  "deferred_mid_cycle": 0,
  "enabled": true,
  "entries": [
   {
    "age_s": 60.0,
    "evidence": "holder-cgroup",
    "instance_id": "inst-holder",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/01-holder",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-hint",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/02-hint",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-cwd",
    "instance_id": "inst-cwd",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/03-cwd",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "",
    "instance_id": null,
    "outcome": "unattributed",
    "path": "<ROOT>/scan/04-unattributed",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-dead",
    "outcome": "owner-dead",
    "path": "<ROOT>/scan/05-dead",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-fail",
    "outcome": "enqueue-failed: RuntimeError",
    "path": "<ROOT>/scan/06-fail",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-pair",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/07-pair-a",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-pair",
    "outcome": "rate-limited",
    "path": "<ROOT>/scan/08-pair-b",
    "size_bytes": 4096
   }
  ],
  "legs": {
   "holder-cgroup": 1,
   "spawn-cwd": 1,
   "spawn-path-hint": 5,
   "unattributed": 1
  },
  "notices_sent": [
   {
    "age_s": 60.0,
    "evidence": "holder-cgroup",
    "instance_id": "inst-holder",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/01-holder",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-hint",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/02-hint",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-cwd",
    "instance_id": "inst-cwd",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/03-cwd",
    "size_bytes": 4096
   },
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-pair",
    "notified_at": "2023-11-14T22:13:20",
    "outcome": "notified",
    "path": "<ROOT>/scan/07-pair-a",
    "size_bytes": 4096
   }
  ],
  "owner_dead": [
   {
    "age_s": 60.0,
    "evidence": "spawn-path-hint",
    "instance_id": "inst-dead",
    "outcome": "owner-dead",
    "path": "<ROOT>/scan/05-dead",
    "size_bytes": 4096
   }
  ],
  "scanned": true,
  "skipped_reason": "",
  "unattributed": [
   {
    "age_s": 60.0,
    "evidence": "",
    "instance_id": null,
    "outcome": "unattributed",
    "path": "<ROOT>/scan/04-unattributed",
    "size_bytes": 4096
   }
  ]
 }
}
"""
GOLDEN = json.loads(GOLDEN_JSON)

#: The renderer's fragment assignment — the MUTATION POINT.  Matched by
#: shape (never by exact indentation) so a re-indent cannot silently
#: turn the mutation into a NO-OP; the count assertion in
#: ``_mutated_renderer`` makes such a drift LOUD.
_FRAGMENT_ASSIGN_RE = re.compile(
    r"(?P<indent>[ \t]*)age_fragment = _reading_age_fragment\(verdict, cfg=cfg\)"
)


def _assert_golden_matches(payload=None):
    """THE GOLDEN COMPARISON — one assertion, shared by the golden and
    the mutation proof (so the proof can never drift from the golden)."""
    if payload is None:
        payload = collect()
    got = json.dumps(payload, sort_keys=True)
    want = json.dumps(GOLDEN, sort_keys=True)
    assert got == want


def _mutated_renderer(tmp_path, monkeypatch, replacement: str):
    """A SCRATCH COPY of the renderer module with the age fragment mutated.

    THE TREE UNDER TEST IS NEVER TOUCHED: the renderer's source is
    COPIED into the scratch dir, mutated THERE and loaded as a module.
    The mutation replaces the ONE line that produces the age fragment,
    so the mutated copy renders either NO age or a MALFORMED age.
    """
    src = Path(owner_tap.__file__)
    text = src.read_text(encoding="utf-8")
    mutated, count = _FRAGMENT_ASSIGN_RE.subn(
        lambda m: f"{m.group('indent')}age_fragment = {replacement}", text
    )
    assert count == 1, (
        "the renderer no longer has the fragment assignment the mutation "
        f"targets (matched {count} times) — the mutation proof would be "
        "a NO-OP"
    )
    scratch = Path(tmp_path) / "owner_tap_mutated.py"
    scratch.write_text(mutated, encoding="utf-8")
    name = "daemon.services.disk_watchdog._owner_tap_mutated"
    spec = importlib.util.spec_from_file_location(name, scratch)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def _collect_under_mutation(tmp_path, monkeypatch, replacement: str):
    """The golden payload, collected with a MUTATED renderer."""
    mutated = _mutated_renderer(tmp_path, monkeypatch, replacement)
    monkeypatch.setattr(sys.modules[__name__], "owner_tap", mutated)
    return collect()


def test_owner_tap_golden_byte_identical():
    _assert_golden_matches()


def test_golden_raw_body_age_fragment_is_strictly_shaped():
    """The RAW (pre-normalised) body carries a STRICTLY SHAPED age.

    The shape is asserted on the RAW text, not only on the normalised
    text: a normaliser that swallowed a malformed fragment would hide
    the malformation behind the token.
    """
    raw = collect_raw()
    for key in ("card_body_md", "board_body_md", "deleted_open_body_md"):
        body = raw[key]
        fragments = _STRICT_AGE_RE.findall(body)
        assert len(fragments) == 1, (
            f"{key} must carry exactly ONE strict-shaped age fragment; "
            f"got {fragments!r} in {body!r}"
        )
        # EVERY occurrence of the keyword rides a strict-shaped fragment
        # (no malformed sibling rides along).
        assert body.count("sampled") == len(fragments), (
            f"{key} carries a 'sampled' occurrence outside a strict-shaped "
            f"fragment: {body!r}"
        )


def test_norm_age_normalises_the_two_well_formed_forms():
    """The WELL-FORMED forms normalise to the canonical token."""
    assert _norm_age("used (sampled 37s ago).") == "used <AGE>."
    assert _norm_age("used (STALE — sampled 4210s ago).") == "used <AGE>."
    # N=0 is the fresh form's zero instance — the STALE MARKER, not the
    # number, is what distinguishes stale.
    assert _norm_age("used (sampled 0s ago).") == "used <AGE>."


@pytest.mark.parametrize(
    "malformed",
    [
        "(sampled later)",
        "(sampled 37 ago)",
        "(sampled age unknown)",
        "(sampled 37.5s ago)",
        "(sampled -1s ago)",
        "(sampled 37s ago",  # unbalanced
        "sampled 37s ago)",  # unbalanced
    ],
)
def test_norm_age_leaves_a_malformed_fragment_in_place(malformed):
    """A MALFORMED age is LEFT IN PLACE — it never hides behind <AGE>."""
    text = f"verdict: critical — 93.0% used {malformed}."
    assert _norm_age(text) == text
    assert "<AGE>" not in _norm_age(text)


def test_norm_age_does_not_swallow_a_future_parenthetical():
    """A future parenthetical that merely CONTAINS the keyword is NOT
    normalised — the matcher is SHAPE-anchored, never keyword-anchored."""
    text = "verdict: critical — 93.0% used (sampled from the pool)."
    assert _norm_age(text) == text
    assert "<AGE>" not in _norm_age(text)


def test_golden_is_red_when_the_age_fragment_is_deleted(tmp_path, monkeypatch):
    """MUTATION PROOF (i) — the age DELETED from the renderer → RED.

    The mutation runs on a SCRATCH COPY of the renderer module (the tree
    under test is NEVER touched).  A golden that still passed with the
    age gone would pin nothing about the age.
    """
    payload = _collect_under_mutation(tmp_path, monkeypatch, '""')
    # The age is GONE from every rendered body ...
    for key in ("card_body_md", "board_body_md", "deleted_open_body_md"):
        assert "<AGE>" not in payload[key]
    # ... so the golden MUST be RED.
    with pytest.raises(AssertionError):
        _assert_golden_matches(payload)


def test_golden_is_red_when_the_age_fragment_is_malformed(
    tmp_path, monkeypatch
):
    """MUTATION PROOF (ii) — the age MALFORMED → RED.

    The malformed fragment rides the body IN PLACE (the normaliser only
    ever normalises a WELL-FORMED age), so the golden MUST be RED.
    """
    payload = _collect_under_mutation(tmp_path, monkeypatch, '"(sampled later)"')
    for key in ("card_body_md", "board_body_md", "deleted_open_body_md"):
        assert "(sampled later)" in payload[key]
        assert "<AGE>" not in payload[key]
    with pytest.raises(AssertionError):
        _assert_golden_matches(payload)


def test_attribute_preloaded_form_matches_lazy_form():
    """Guarded: runs only once the sibling module lands."""
    import inspect

    params = inspect.signature(owner_tap.attribute).parameters
    if "spawn_rows" not in params or "hint_rows" not in params:
        pytest.skip("sibling not landed: attribute() has no preloaded params")

    # Build a context with the pytest engine/tmp_path.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    from daemon.models.disk_watchdog import DiskWatchdogNotice  # noqa: F401

    DiskWatchdogNotice.__table__.create(engine, checkfirst=True)

    tmp_root = tempfile.mkdtemp(prefix="owner-tap-preloaded-")
    owner_tap._LAST_SCAN_AT.clear()
    orig_now = owner_tap._now_epoch
    orig_iso = owner_tap.storage.now_iso
    owner_tap._now_epoch = lambda: FROZEN_NOW
    owner_tap.storage.now_iso = lambda: FROZEN_NOW_ISO
    try:
        ctx = _build_context(engine, tmp_root)
        spawn_rows = owner_tap._bash_spawn_rows(
            ctx["service"].engine, ctx["manager"]
        )
        hint_rows = owner_tap._hint_rows(ctx["service"].engine, ctx["manager"])
        lazy = _lazy_attributes(ctx)
        preloaded = {}
        for name, path in ctx["entries"].items():
            preloaded[name] = owner_tap.attribute(
                {"path": path, "size_bytes": 4096, "mtime_epoch": FROZEN_NOW - 60},
                ctx["service"].engine,
                ctx["manager"],
                proc_root=ctx["proc_root"],
                spawn_rows=spawn_rows,
                hint_rows=hint_rows,
            )
        assert preloaded == lazy
    finally:
        owner_tap._now_epoch = orig_now
        owner_tap.storage.now_iso = orig_iso
        owner_tap._LAST_SCAN_AT.clear()
        shutil.rmtree(tmp_root, ignore_errors=True)
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--derive", action="store_true")
    args = parser.parse_args()
    if args.derive:
        print(json.dumps(collect(), indent=1, sort_keys=True))
        return
    raise SystemExit("use --derive")


if __name__ == "__main__":
    main()
