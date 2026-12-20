# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""FIX CLUSTER G — N1 (the CORRECTION record must not be laundered into a
normal kill), M1 (the fallbacks must not be silent downgrades) and M2 (the
``ControlGroup`` read must not fork ``systemctl`` on the 1 Hz path).

Every pin here was proved RED against the pre-fix tree (the reverted
behaviour), and each asserts the behaviour that matters — not the
implementation.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest

from daemon.services.observer_channel import ObserverChannel
from daemon.services.observer_channel.writer import _validate_event_record
from daemon.services import ram_guard_events as events_mod
from daemon.services.ram_guard.guard import (
    DURABLE_KIND_CONTAINMENT_KILL,
    DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED,
)
from daemon.services.ram_guard.platform.base import ArmedExecution
from daemon.services.ram_guard.platform import linux_cgroup
from daemon.services.ram_guard.platform.linux_cgroup import (
    ControlGroupCache,
    _cgroup_dir_for,
)
from daemon.services.ram_guard_events import (
    make_durable_appender,
    make_durable_snapshot_writer,
    seam_event_record,
)

TS = "2026-12-09T03:27:15.581768+00:00"


def _record(**over):
    """A complete lane-side containment-kill record."""
    record = {
        "ts": TS,
        "kind": DURABLE_KIND_CONTAINMENT_KILL,
        "instance_id": "daemon-1",
        "lane": "bash",
        "surface": "bash.exec",
        "unit": "ensemble-exec-t-1.service",
        "tracking_id": "t-1",
        "reason": "ceiling-exceeded",
        "limit_bytes": 4096,
        "reserved_bytes": 2048,
        "evidence": "/var/lib/ensemble/state.json",
    }
    record.update(over)
    return record


# ── N1 — the correction record is NOT laundered into a normal kill ─────────


def test_the_failure_path_record_carries_its_own_kind():
    """(i) THE PIN — the CORRECTION record's kind is ``…_unsucceeded``."""
    mapped = seam_event_record(
        _record(
            kind=DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED,
            outcome="kill_failed:no-enforcer",
        )
    )
    assert mapped["kind"] == "containment_kill_unsucceeded"
    assert mapped["kind"] != DURABLE_KIND_CONTAINMENT_KILL


def test_the_correction_marker_carries_the_outcome():
    """(ii) THE PIN — the outcome travels in the marker."""
    mapped = seam_event_record(
        _record(
            kind=DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED,
            outcome="kill_failed:no-enforcer",
        )
    )
    assert "outcome:kill_failed:no-enforcer" in mapped["marker"]


def test_a_correction_record_is_byte_distinct_from_a_real_kill():
    """(iii) THE PIN — the kind AND the marker differ."""
    real = seam_event_record(_record())
    correction = seam_event_record(
        _record(
            kind=DURABLE_KIND_CONTAINMENT_KILL_UNSUCCEEDED,
            outcome="kill_failed:no-enforcer",
        )
    )
    assert real["kind"] != correction["kind"]
    assert real["marker"] != correction["marker"]
    assert json.dumps(real, sort_keys=True) != json.dumps(correction, sort_keys=True)


def test_the_real_kill_record_is_unchanged():
    """(iv) THE PIN — the real kill's kind and marker are unchanged."""
    mapped = seam_event_record(_record())
    assert mapped["kind"] == "containment_kill"
    assert mapped["marker"] == (
        "surface:bash.exec|unit:ensemble-exec-t-1.service"
        "|tracking:t-1|reason:ceiling-exceeded"
    )


def test_both_kinds_are_ACCEPTED_by_the_channel(tmp_path):
    """(v) THE PIN — the seam ACCEPTS both kinds (asserted, not assumed)."""
    root = tmp_path / "install"
    (root / "releases" / "v0.0.1").mkdir(parents=True)
    channel = ObserverChannel(install_root=root)
    for kind, outcome in (
        ("containment_kill", None),
        ("containment_kill_unsucceeded", "kill_failed:no-enforcer"),
    ):
        record = seam_event_record(_record(kind=kind, outcome=outcome))
        assert _validate_event_record(record) is None, kind
        result = channel.append_record(record)
        assert bool(result), (kind, getattr(result, "reason", "unknown"))
    events = (
        root / ".agents" / "shared" / "state" / "events.jsonl"
    ).read_text(encoding="utf-8")
    kinds = {json.loads(line)["kind"] for line in events.splitlines() if line}
    assert kinds == {"containment_kill", "containment_kill_unsucceeded"}


def test_the_correction_record_reaches_the_ledger_through_the_guard(tmp_path):
    """The whole path: the guard's correction record → the channel's ledger."""
    from daemon.services.ram_guard import guard as guard_mod

    root = tmp_path / "install"
    (root / "releases" / "v0.0.1").mkdir(parents=True)
    channel = ObserverChannel(install_root=root)
    appender = make_durable_appender(channel=channel)
    guard = guard_mod.RamGuard.__new__(guard_mod.RamGuard)
    guard._durable_append = appender
    guard._lock = __import__("threading").RLock()
    guard._counters = _Counter()
    record = _spawn_record()
    assert guard._append_durable_outcome(record, "kill_failed", "no-enforcer") is True
    events = (
        root / ".agents" / "shared" / "state" / "events.jsonl"
    ).read_text(encoding="utf-8")
    kinds = {json.loads(line)["kind"] for line in events.splitlines() if line}
    assert kinds == {"containment_kill_unsucceeded"}, kinds
    assert "outcome:kill_failed:no-enforcer" in events


class _Counter:
    def bump(self, key):
        return None


def _spawn_record():
    """The fields the durable-record builder reads (a stand-in record)."""
    from types import SimpleNamespace

    return SimpleNamespace(
        instance_id="daemon-1",
        lane="bash",
        tracking_id="t-1",
        pid=1234,
        pgid=1234,
        unit="ensemble-exec-t-1.service",
        ceiling_bytes=4096,
        observed_peak_bytes=9000,
        reason="ceiling-exceeded",
        trigger="ceiling-exceeded",
        budget={},
        reserved_bytes=2048,
    )


# ── M1 — the fallbacks are not silent downgrades ──────────────────────────


def test_the_fallback_refuses_an_env_assignment_shaped_value(tmp_path):
    """M1 — the fallback applies the seam's shape check too."""
    target = tmp_path / "channel" / "events.jsonl"
    appender = make_durable_appender(path=target, allow_tmp=True)
    assert appender(_record(reason="OPENAI_API_KEY=sk-abcdefghijklmnopqrst")) is False
    assert not target.exists() or target.read_text(encoding="utf-8") == ""


def test_the_fallback_refuses_to_write_unlocked(tmp_path, monkeypatch):
    """M1 — the fallback takes the seam's LOAD-BEARING lock."""

    @contextlib.contextmanager
    def _unlocked(directory):
        yield False

    monkeypatch.setattr(events_mod, "_seam_lock", _unlocked)
    target = tmp_path / "channel" / "events.jsonl"
    appender = make_durable_appender(path=target, allow_tmp=True)
    assert appender(_record()) is False


def test_the_fallback_refuses_a_volatile_path(tmp_path):
    """M1 (the volatility minor) — the fallback never lands in /tmp."""
    volatile = Path("/tmp") / "ram-guard-fallback-probe"
    appender = make_durable_appender(path=volatile / "events.jsonl")
    assert appender(_record()) is False


def test_the_fallback_rotates_the_ledger_at_the_cap(tmp_path, monkeypatch):
    """M1 (the rotation minor) — the fallback is BOUNDED."""
    from daemon.services.observer_channel import writer as seam_writer

    monkeypatch.setattr(seam_writer, "DEFAULT_MAX_EVENT_LINES", 2)
    target = tmp_path / "channel" / "events.jsonl"
    appender = make_durable_appender(path=target, allow_tmp=True)
    for index in range(4):
        assert appender(_record(tracking_id="t-%d" % index)) is True
    lines = [line for line in target.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) <= 2, lines
    assert (target.parent / "events.jsonl.1").exists()


def test_the_snapshot_writer_refuses_an_env_assignment_shaped_value(tmp_path):
    """M1 — the seam-backed snapshot writer applies the shape check."""
    writer = make_durable_snapshot_writer(tmp_path / "state" / "state.json", allow_tmp=True)
    assert writer({"fleet_limit_bytes": 1, "note": "OPENAI_API_KEY=sk-abcdefghijklmnop"}) is False


def test_the_publisher_refuses_when_no_writer_is_wired(tmp_path, caplog):
    """M1 — the fallback writer is DELETED, not degraded."""
    from daemon.services.ram_guard.publisher import BudgetPublisher

    publisher = BudgetPublisher(tmp_path / "state" / "state.json")
    with caplog.at_level(logging.ERROR):
        assert publisher.publish({"fleet_limit_bytes": 1}) is False
    assert publisher.publish_failures == 1
    assert publisher.published is False


# ── M2 — the ControlGroup read is not on the hot path ─────────────────────


def _runner_returning(rc, stdout=""):
    def runner(argv, timeout=None):
        return subprocess.CompletedProcess(argv, rc, stdout=stdout, stderr="")

    return runner


def test_a_second_read_within_the_ttl_does_NOT_fork(tmp_path):
    """M2 — the TTL removes the fork from the steady-state path."""
    calls = []

    def runner(argv, timeout=None):
        calls.append(list(argv))
        return subprocess.CompletedProcess(
            argv, 0, stdout="ControlGroup=/system.slice/x.service\n", stderr=""
        )

    root = tmp_path / "cgroup"
    (root / "system.slice" / "x.service").mkdir(parents=True)
    cache = ControlGroupCache(ttl_seconds=60.0)
    first = _cgroup_dir_for("x.service", root, runner=runner, cache=cache)
    second = _cgroup_dir_for("x.service", root, runner=runner, cache=cache)
    assert first == second
    assert len(calls) == 1, calls
    assert cache.reads == 1
    assert cache.hits == 1


def test_a_miss_logs_at_WARNING_and_is_counted(tmp_path, caplog):
    """M2 — a miss is a WARNING (not an ERROR) and it is COUNTED."""
    cache = ControlGroupCache(ttl_seconds=60.0)
    with caplog.at_level(logging.DEBUG):
        result = _cgroup_dir_for(
            "gone.service", tmp_path, runner=_runner_returning(1), cache=cache
        )
    assert result is None
    assert cache.misses == 1
    levels = [record.levelno for record in caplog.records]
    assert logging.WARNING in levels
    assert logging.ERROR not in levels


def test_a_miss_is_cached_so_a_lingering_record_cannot_log_per_second(tmp_path):
    """M2 — the miss is cached: the second read does not fork either."""
    calls = []

    def runner(argv, timeout=None):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")

    cache = ControlGroupCache(ttl_seconds=60.0)
    assert _cgroup_dir_for("gone.service", tmp_path, runner=runner, cache=cache) is None
    assert _cgroup_dir_for("gone.service", tmp_path, runner=runner, cache=cache) is None
    assert len(calls) == 1, calls


# ── C1/C3 — the liveness complement + the NO-ControlGroup latch ─────────────


def _no_controlgroup_runner(argv, timeout=None):
    """A runner whose unit reports NO ControlGroup (the vanished shape)."""
    return subprocess.CompletedProcess(
        argv,
        0,
        stdout=(
            "ControlGroup=\n"
            "ActiveState=inactive\n"
            "SubState=dead\n"
            "LoadState=not-found\n"
            "Result=success\n"
        ),
        stderr="",
    )


def test_a_lingering_unit_warns_about_no_controlgroup_once(tmp_path, caplog):
    """T4 — the NO-ControlGroup WARNING is LATCHED per unit.

    The miss is re-read once per tick (the cache's TTL is one tick
    interval), so a lingering unit produced ONE WARNING PER SECOND — the
    daemon's WARNING volume was dominated by this single line (151,003
    lines in 24 h).  With the latch: the FIRST occurrence warns, every
    later one is a DEBUG line (one line per unit, never one per second).

    The node asserts LOG LINES (the fork-count node above pins the
    forks) — the two are different observations.
    """
    unit = "ensemble-exec-t-latch-%s.service" % uuid4().hex[:8]

    # a ZERO TTL ⇒ every read re-reads (the production shape: the entry
    # expires between two 1 Hz ticks).
    cache = ControlGroupCache(ttl_seconds=0.0)
    with caplog.at_level(
        logging.DEBUG, logger="daemon.services.ram_guard.platform.linux_cgroup"
    ):
        for _ in range(5):
            assert (
                _cgroup_dir_for(
                    unit, tmp_path, runner=_no_controlgroup_runner, cache=cache
                )
                is None
            )

    warned = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and "reports NO ControlGroup" in record.getMessage()
    ]
    assert len(warned) == 1, [record.getMessage() for record in caplog.records]
    debugged = [
        record
        for record in caplog.records
        if record.levelno == logging.DEBUG and "NO ControlGroup" in record.getMessage()
    ]
    assert len(debugged) == 4, [record.getMessage() for record in caplog.records]


def test_the_no_controlgroup_latch_is_bounded():
    """The latch never grows without bound.

    The unit names are UNIQUE per execution, so an unbounded set would
    grow for the whole daemon lifetime — a leak of its own.  The latch
    is an LRU with a hard cap, and it lives on the CACHE (the enforcer's)
    — so no state is shared between unrelated readers.
    """
    cache = ControlGroupCache(ttl_seconds=0.0)
    for index in range(linux_cgroup.NO_CONTROLGROUP_LATCH_MAX + 5):
        cache.note_no_controlgroup("unit-%d.service" % index)
    assert (
        len(cache._no_controlgroup_warned) == linux_cgroup.NO_CONTROLGROUP_LATCH_MAX
    ), len(cache._no_controlgroup_warned)


def test_the_cgroup_procs_emptiness_is_the_liveness_complement(
    tmp_path, monkeypatch
):
    """C1's complement — the unit's ``cgroup.procs`` EMPTINESS.

    The unit's cgroup DIRECTORY can outlive its payload (systemd removes
    it lazily), so the directory's existence is not liveness.  An EMPTY
    ``cgroup.procs`` is the positive proof that the unit holds nothing.

    ``True`` ⇒ empty · ``False`` ⇒ at least one process · ``None`` ⇒
    UNKNOWN (no unit, no path, no readable file) — NEVER "empty".
    """
    unit = "ensemble-exec-t-probe.service"
    directory = tmp_path / "system.slice" / unit
    directory.mkdir(parents=True, exist_ok=True)
    procs = directory / "cgroup.procs"

    enforcer = linux_cgroup.LinuxCgroupEnforcer(cgroup_root=tmp_path)
    handle = ArmedExecution(kind="linux-cgroup", unit=unit, tracking_id="t-1")

    # the path resolver is stubbed (NO host read): the probe reads the
    # cgroup tree, never systemd.
    monkeypatch.setattr(
        linux_cgroup, "_cgroup_dir_for", lambda *a, **k: directory
    )

    # a MISSING cgroup.procs ⇒ UNKNOWN (never "empty")
    assert enforcer.unit_cgroup_empty(handle) is None

    # an EMPTY cgroup.procs ⇒ the unit holds nothing
    procs.write_text("")
    assert enforcer.unit_cgroup_empty(handle) is True

    # a populated cgroup.procs ⇒ the unit holds a process
    procs.write_text("4242\n4243\n")
    assert enforcer.unit_cgroup_empty(handle) is False

    # no unit ⇒ the question does not apply
    assert enforcer.unit_cgroup_empty(
        ArmedExecution(kind="linux-cgroup", unit=None, tracking_id="t-2")
    ) is None


# ── NF-2 — the STOP-CONFIRMATION seam (the plumb C1 depends on) ───────────


class TestTheStopConfirmationSeam:
    """The platform's release returns the STOP CONFIRMATION.

    ``cleanup_unit`` used to return the ``reset-failed`` code and DISCARD
    the stop's code, so no caller could learn that the unit had actually
    stopped — and the contained-exec fast path (C1) depends on exactly
    that answer.  The seam was unasserted; these nodes pin it with a
    FAKE RUNNER (no host interaction, no systemctl).
    """

    @staticmethod
    def _fake_runner(calls, *, stop_rc):
        def runner(argv, timeout=None):
            calls.append(list(argv))
            # The stop verb sits after the optional ``--user`` flag
            # (user-bus migration, 2026-12-19).
            is_stop = argv[:1] == ["systemctl"] and "stop" in argv[:3]
            rc = stop_rc if is_stop else 0
            return subprocess.CompletedProcess(argv, rc, stdout="", stderr="")

        return runner

    @staticmethod
    def _has(calls, verb, unit):
        """A systemctl call for EXACTLY ``[systemctl, (--user), verb, unit]``.

        Exact shape, not a membership test: a widened argv (an extra option,
        a different unit) must FAIL this check.
        """
        return any(
            call in (
                ["systemctl", verb, unit],
                ["systemctl", "--user", verb, unit],
            )
            for call in calls
        )

    def test_a_failed_stop_confirms_nothing(self, monkeypatch):
        """stop rc != 0 (with reset-failed rc == 0) ⇒ the confirmation is False.

        The reset's success does NOT make the stop successful: the unit
        was never confirmed stopped, so no caller may treat its payload
        as dead.
        """
        from daemon.services.ram_guard.spawn import release_armed

        calls = []
        monkeypatch.setattr(
            linux_cgroup, "run", self._fake_runner(calls, stop_rc=1)
        )
        enforcer = linux_cgroup.LinuxCgroupEnforcer()
        armed = ArmedExecution(
            kind="linux-cgroup",
            unit="u.service",
            tracking_id="t-1",
            enforcer=enforcer,
        )
        assert release_armed(armed) is False
        assert self._has(calls, "stop", "u.service"), calls
        assert self._has(calls, "reset-failed", "u.service"), calls

    def test_a_successful_stop_confirms_the_unit(self, monkeypatch):
        """stop rc == 0 ⇒ the confirmation is True."""
        from daemon.services.ram_guard.spawn import release_armed

        calls = []
        monkeypatch.setattr(
            linux_cgroup, "run", self._fake_runner(calls, stop_rc=0)
        )
        enforcer = linux_cgroup.LinuxCgroupEnforcer()
        armed = ArmedExecution(
            kind="linux-cgroup",
            unit="u.service",
            tracking_id="t-1",
            enforcer=enforcer,
        )
        assert release_armed(armed) is True
        assert self._has(calls, "stop", "u.service"), calls

    def test_the_stop_argv_reaches_the_injected_runner(self, monkeypatch):
        """The stop's argv reaches the INJECTED runner, not module ``run``.

        The stop used to ignore the injected runner and always shell out
        to the module-global ``run`` (a live-host hazard in the tests).
        """
        calls = []

        def injected(argv, timeout=None):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        def module_run(argv, timeout=None):
            raise AssertionError("the module-global run was used")

        monkeypatch.setattr(linux_cgroup, "run", module_run)
        assert linux_cgroup.cleanup_unit("u.service", runner=injected) is True
        assert self._has(calls, "stop", "u.service"), calls
        assert self._has(calls, "reset-failed", "u.service"), calls
