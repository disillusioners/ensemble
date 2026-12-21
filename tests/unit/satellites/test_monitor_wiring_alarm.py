"""X14 out-of-tree pin: satellites re-ensure monitor WIRING-FAILURE alarm path.

PROVES the contract at daemon/api.py (tip ba2ac94ea, v0.32.120):
when the re-ensure monitor fails to WIRE (construction/scheduling raises),
the boot path must
  (1) log a WARNING that boot continues and NEVER re-raise (non-fatal boot),
  (2) fire the house alarm through the REAL make_default_alarm with outcome
      "reensure:monitor-wiring-failed" (observed via a fake anomaly service
      recorder — the same seam the monitor pins use),
  (3) if the alarm scheduling itself raises, log ERROR and still never
      re-raise (double fault stays non-fatal).

HOW IT DRIVES THE REAL CODE
The wiring block is INLINE in lifespan() (daemon/api.py:972) — not callable
in isolation, and calling lifespan would boot InstanceManager and schedule
the REAL satellite_ensure (a live act — fenced out). So this pin executes
the EXACT production region — the monitor-wiring try/except chain,
daemon/api.py lines 1389-1512 — read at runtime, byte-for-byte, from the
IMPORTED module's own file (daemon.api.__file__), compiled and exec'd with
production objects at every seam the region actually dereferences:

  make_default_alarm            REAL daemon.satellites.ensure.make_default_alarm
                                (unpatched in cases 1 and 3b)
  daemon_logger                 REAL daemon.logging_setup daemon_logger
  SatelliteReEnsureMonitor      REAL module attribute, REPLACED per-test with
                                a raising stub (the fault injection)
  os / Any / asyncio            real stdlib
  app / manager / config / _sat_*  inert wiring stubs — never dereferenced on
                                the failure path; the REAL satellite_ensure is
                                NEVER called (no live acts, stage-only).

The pin fails if the extracted region does not contain the real anchors, so
it can never silently drive a re-typed replica.
"""

import asyncio
import logging
import os
import textwrap
from pathlib import Path
from typing import Any

import pytest

import daemon.api  # noqa: F401 — the module under test (imported via PYTHONPATH)
import daemon.satellites.monitor as _monitor_module
import daemon.satellites.ensure as _ensure_module
from daemon.logging_setup import daemon_logger
from daemon.satellites.ensure import make_default_alarm as REAL_MAKE_DEFAULT_ALARM

# ── module-path fence: prove WHICH source file we are driving ────────────
EXPECTED_API = Path(os.environ.get("X14_EXPECT_API_PATH", daemon.api.__file__)).resolve()
IMPORTED_API = Path(daemon.api.__file__).resolve()


def test_module_under_test_is_the_expected_source_file():
    assert IMPORTED_API == EXPECTED_API, (
        f"imported daemon.api is {IMPORTED_API}, expected {EXPECTED_API}"
    )
    print(f"X14 imported-module-path: {IMPORTED_API}")


# ── fault-injection stubs (inputs only — never the assertions) ───────────
class _BoomMonitor:
    """Stands in for daemon.satellites.monitor.SatelliteReEnsureMonitor and
    raises at CONSTRUCTION — the wiring failure X14 guards against."""

    def __init__(self, *args, **kwargs):
        raise RuntimeError("X14 fault injection: monitor constructor blew up")


class _RecorderAlarmService:
    """Fake anomaly service: records every accept_report call (the monitor
    pins use the same seam). Optionally raises to model a broken service."""

    def __init__(self, accept_raises=None):
        self.calls = []
        self.accept_raises = accept_raises

    async def accept_report(self, **kwargs):
        self.calls.append(dict(kwargs))
        if self.accept_raises is not None:
            raise self.accept_raises
        return "recorded"


def _flaky_alarm_factory():
    """make_default_alarm stand-in for the DOUBLE-FAULT case: the first call
    (the monitor's own alarm kwarg) returns the REAL alarm; the SECOND call
    (the handler's alarm scheduling at api.py:1493) RAISES at construction.
    The real factory object is still used for the first call."""

    calls = {"n": 0}

    def factory(anomaly_service=None):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("X14 fault injection: alarm scheduling blown")
        return REAL_MAKE_DEFAULT_ALARM(anomaly_service)

    factory.calls = calls
    return factory


class _LogCapture(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append(record)

    def messages(self):
        return [r.getMessage() for r in self.records]


# ── region extraction: the EXACT production bytes from the imported file ─
def _extract_region(api_path: Path):
    """Extract the production monitor-wiring block AND the outer catch-all
    handler that production nests it in.

    The monitor `try` lives at indent 8 (api.py:1389-1508); its enclosing
    catch-all `except Exception as _sat_err:` belongs to the OUTER ensure-
    scheduling try (api.py:1294) and sits at indent 4 (api.py:1509-1512).
    The driver pairs the extracted monitor block under a SYNTHETIC outer
    `try:` header so the real outer clause executes with exactly the
    production catch relation (any escape from the monitor block is caught
    by the real outer handler, verbatim). The production outer body before
    the monitor block (incl. the real satellite_ensure scheduling) is
    deliberately NOT executed — a live act, fenced out.
    """
    lines = api_path.read_text(encoding="utf-8").splitlines()

    sm = None
    for i, ln in enumerate(lines):
        if (
            ln.strip() == "try:"
            and i + 1 < len(lines)
            and lines[i + 1].strip()
            == "from daemon.satellites.monitor import SatelliteReEnsureMonitor"
        ):
            sm = i
            break
    assert sm is not None, "region start anchor (monitor wiring try) not found"

    sat_idx = next(
        i
        for i in range(sm, len(lines))
        if lines[i].strip().startswith("except Exception as _sat_err:")
    )

    oh_end = None  # exclusive — end of the outer handler body
    for i in range(sat_idx + 1, len(lines)):
        if lines[i].strip() == "":
            continue
        indent = len(lines[i]) - len(lines[i].lstrip())
        # The outer except CLAUSE sits at indent 4; its BODY at indent 8.
        # The handler ends at the first line back at the enclosing function
        # level (indent < 8) — NOT < 4 (the lifespan body continues for
        # thousands of lines at indent 4 and must NOT be swallowed).
        if indent < 8:
            oh_end = i
            break
    assert oh_end is not None, "region end anchor (outer except tail) not found"

    monitor_region = lines[sm:sat_idx]
    outer_region = lines[sat_idx:oh_end]

    # DEFENSIVE FENCE: the outer handler is 4 production lines
    # (except + 3-line warning call). A scan overshoot here would silently
    # execute unrelated lifespan body — refuse instead.
    assert len(outer_region) <= 12, (
        f"outer-handler extraction overshot: {len(outer_region)} lines "
        f"(api.py:{sat_idx + 1}-{oh_end})"
    )

    ind_m = min(
        len(l) - len(l.lstrip()) for l in monitor_region if l.strip()
    )
    ind_o = min(len(l) - len(l.lstrip()) for l in outer_region if l.strip())
    assert ind_m == 8, f"unexpected monitor-block common indent {ind_m}"
    assert ind_o == 4, f"unexpected outer-handler common indent {ind_o}"

    monitor_body = "\n".join(
        l[ind_m:] if l.strip() else "" for l in monitor_region
    )
    outer_body = "\n".join(
        l[ind_o:] if l.strip() else "" for l in outer_region
    )

    # REAL-CODE anchors — refuse to drive a replica
    for anchor in (
        "reensure:monitor-wiring-failed",
        "re-ensure monitor wiring failed (boot continues)",
        "re-ensure monitor wiring alarm failed",
        "except Exception as _monitor_err:",
        "except Exception as _sat_err:",
    ):
        assert anchor in (monitor_body + "\n" + outer_body), (
            f"REAL-code anchor missing from region: {anchor}"
        )

    provenance = (
        f"<x14-region {api_path.name}:{sm + 1}-{oh_end - 1} "
        f"(monitor try {sm + 1}-{sat_idx} + outer handler {sat_idx + 1}-{oh_end - 1})>"
    )
    return provenance, monitor_body, outer_body


def _make_driver(
    monitor_body: str, outer_body: str, provenance: str, *, alarm_factory, anomaly_service
):
    ns = {
        "os": os,
        "Any": Any,
        "asyncio": asyncio,
        "config": type("Cfg", (), {"daemon": None, "services": None})(),
        "manager": type("Mgr", (), {"anomaly_service": anomaly_service})(),
        "app": type("App", (), {"state": type("State", (), {})()})(),
        "satellite_ensure": None,  # never dereferenced on the failure path
        "_satellite_audit_repo": None,
        "_sat_manifest": None,
        "_sat_deps": None,
        "_roll_retry": None,
        "make_default_alarm": alarm_factory,
        "daemon_logger": daemon_logger,
    }
    # SYNTHETIC outer try header (declared scaffolding): pairs the REAL outer
    # except clause (api.py:1509-1512, verbatim below) with the extracted
    # monitor block (api.py:1389-1508, verbatim below) under the exact
    # production catch relation.
    wrapped = (
        "async def _x14_drive_region():\n"
        "    try:\n"
        + textwrap.indent(monitor_body, " " * 8)
        + "\n"
        + textwrap.indent(outer_body, " " * 4)
    )
    code = compile(wrapped, provenance, "exec")
    exec(code, ns)
    return ns["_x14_drive_region"]


def _run_case(monkeypatch, *, alarm_factory, anomaly_service):
    """Patch the real module attr, extract+exec the REAL region, drive it once.
    Returns (escaped_exception_or_None, captured_log_records)."""
    monkeypatch.setattr(
        _monitor_module, "SatelliteReEnsureMonitor", _BoomMonitor
    )
    provenance, monitor_body, outer_body = _extract_region(EXPECTED_API)
    driver = _make_driver(
        monitor_body,
        outer_body,
        provenance,
        alarm_factory=alarm_factory,
        anomaly_service=anomaly_service,
    )

    capture = _LogCapture()
    root = logging.getLogger()
    old_root_level, old_daemon_level = root.level, daemon_logger.level
    root.addHandler(capture)
    root.setLevel(logging.INFO)
    daemon_logger.setLevel(logging.INFO)
    try:
        escaped = None
        try:
            asyncio.run(driver())
        except BaseException as exc:  # anything escaping the region = boot-fatal
            escaped = exc
        return escaped, capture
    finally:
        root.removeHandler(capture)
        root.setLevel(old_root_level)
        daemon_logger.setLevel(old_daemon_level)


# ── CASE 1: wiring failure → WARNING + ONE alarm via the REAL alarm ──────
def test_x14_case1_wiring_failure_warns_and_alarms_once_no_escape(monkeypatch):
    recorder = _RecorderAlarmService()
    escaped, capture = _run_case(
        monkeypatch, alarm_factory=REAL_MAKE_DEFAULT_ALARM, anomaly_service=recorder
    )

    # (1) boot stays NON-FATAL: nothing escapes the region
    assert escaped is None, (
        f"boot-fatal: {type(escaped).__name__}: {escaped} escaped the wiring path"
    )

    msgs = capture.messages()
    # (1) the WARNING that boot continues
    warn = [m for m in msgs if "re-ensure monitor wiring failed (boot continues)" in m]
    assert warn, f"expected wiring-failure WARNING, got: {msgs}"
    assert "X14 fault injection: monitor constructor blew up" in warn[0]

    # (2) the alarm through the REAL make_default_alarm: EXACTLY ONE report
    assert len(recorder.calls) == 1, f"expected exactly ONE alarm report, got {len(recorder.calls)}: {recorder.calls}"
    report = recorder.calls[0]
    assert report["agent_id"] == "satellite-ensure"
    assert report["instance_id"] == "kingdom-node"
    assert report["category"] == "satellite-ensure"
    assert report["severity"] == "major"
    assert report["suspected_cause"] == "monitor-wiring-failure"  # api.py:1501
    assert report["description"].startswith(
        "satellite ensure outcome reensure:monitor-wiring-failed"
    ), report["description"]
    assert "RuntimeError" in report["description"] and "monitor constructor blew up" in report["description"]

    # the REAL alarm also raised its own house WARNING line
    house = [m for m in msgs if "satellite ensure ALARM: reensure:monitor-wiring-failed" in m]
    assert house, f"expected the real alarm's house WARNING, got: {msgs}"

    # the monitor task was never scheduled (constructor raised)
    # — driver namespace is internal; assert via logs only (no state leak)


# ── CASE 3: alarm SCHEDULING itself raises → ERROR, still no escape ──────
def test_x14_case3_alarm_scheduling_raises_logs_error_no_escape(monkeypatch):
    recorder = _RecorderAlarmService()
    factory = _flaky_alarm_factory()
    escaped, capture = _run_case(
        monkeypatch, alarm_factory=factory, anomaly_service=recorder
    )

    assert escaped is None, (
        f"boot-fatal on double fault: {type(escaped).__name__}: {escaped}"
    )

    msgs = capture.messages()
    # the wiring-failure WARNING still fires first
    assert any("re-ensure monitor wiring failed (boot continues)" in m for m in msgs)
    # the double-fault ERROR from the handler
    err = [m for m in msgs if "re-ensure monitor wiring alarm failed" in m]
    assert err, f"expected double-fault ERROR log, got: {msgs}"
    assert "X14 fault injection: alarm scheduling blown" in err[0]
    # the second alarm call raised BEFORE reaching the service ⇒ no report
    assert factory.calls["n"] == 2, f"alarm factory called {factory.calls['n']}x, expected 2"
    assert recorder.calls == [], f"no report may reach the service, got {recorder.calls}"


# ── CASE 3b: REAL alarm + broken anomaly service → alarm swallows (why the
#    handler's inner except is defensive), boot still non-fatal ────────────
def test_x14_case3b_real_alarm_absorbs_service_failure_no_escape(monkeypatch):
    recorder = _RecorderAlarmService(accept_raises=RuntimeError("X14: service down"))
    escaped, capture = _run_case(
        monkeypatch, alarm_factory=REAL_MAKE_DEFAULT_ALARM, anomaly_service=recorder
    )

    assert escaped is None, (
        f"boot-fatal: {type(escaped).__name__}: {escaped} — the REAL alarm must stay best-effort"
    )
    msgs = capture.messages()
    persist = [m for m in msgs if "satellite ensure alarm persist failed" in m]
    assert persist, f"expected the real alarm's best-effort WARNING, got: {msgs}"
    assert "X14: service down" in persist[0]
    # the handler's double-fault ERROR is NOT reached (the real alarm swallowed
    # the failure internally at daemon/satellites/ensure.py:315-316)
    assert not any("re-ensure monitor wiring alarm failed" in m for m in msgs)
    assert len(recorder.calls) == 1  # the real alarm DID attempt exactly one report
