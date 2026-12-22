"""PHASE-2 PROOF — the FAST-TICK LANE (design §3.1) + the Phase-0 gate.

WHAT THIS FILE PINS (design §9.1 row 16 / §9.3):

* **M1** — the fast lane RUNS: a job that declared ``check_interval_seconds``
  gets its OWN task and ticks on its own cadence; the main loop's
  ``check_interval_minutes`` (15) is untouched.
* **M1b** — the main loop NEVER invokes a fast job (the §3.1 step-5 filter).
* **P1** — a DEFAULT job (``check_interval_seconds is None``) still runs from
  the main loop exactly as before (the 15 pre-existing jobs are unperturbed).
* **I1b** — the ``_run_one`` extraction is a SINGLE-TOKEN change: the moved
  body is AST-identical to the FROZEN pristine baseline modulo
  ``continue`` → ``return``. The mutation (any other token changed in the
  moved body) REDs this pin.
* **M5** — ``stop()``'s house ``CancelledError`` swallow is LOAD-BEARING: a
  stray ``CancelledError`` out of ``stop()`` would skip ``dispose_db_pools``
  and every later shutdown step of ``manager.stop()``.
* **A4** — a fast job offered AFTER ``start()`` is REFUSED visibly (the
  return value is ``False`` and an ERROR is logged).
* **A8** — the ``__post_init__`` construction guard (the dataclass is
  constructible outside ``register()``).
* **A1** — the CALL-TIME validation: the floor is read from the module
  global AT CALL TIME, so a monkeypatched ``MIN_CHECK_INTERVAL_SECONDS`` is
  honoured by the very next registration.
* the "all 16 registrations precede ``start()``" pin (``daemon/manager.py``).
* the COMMITTED Phase-0 enumerator gate — REUSED, never re-implemented: the
  committed ``tests/unit/services/_enumerate_maintenance_jobs.py`` and its
  committed baseline fixture are the single source of truth for the I1
  invariance rules (I1 / I1c / I1c-sibling / I1d); this file RUNS that
  gate and asserts its GREEN verdict + the expected row counts.
* the FAST-TICK UNIQUENESS pin — ``rag_health_probe`` is the ONLY job that
  may carry a ``check_interval_seconds`` (the tenth compared field of the
  committed enumerator: the legacy rows are all ``"none"``).

NO WALL-CLOCK SLEEPS BEYOND THE PATCHED FLOOR (design §6, A8): the fast
lane's initial delay and the interval are module-level constants that the
tests patch; the only real sleeping is the patched 0.05 s tick.
"""

from __future__ import annotations

import ast
import asyncio
import hashlib
import importlib.util
import inspect
import json
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from daemon.services import maintenance as maintenance_mod
from daemon.services.maintenance import (
    IdlePolicy,
    MaintenanceJob,
    MaintenanceService,
)

REPO_ROOT = Path(__file__).resolve().parents[3]

#: The FROZEN pristine per-job body — the ``_run_pending_jobs`` inner block
#: at the PRISTINE tip ``e877d238db9ee364bb9648ec357afbb6abe89371`` (the
#: tree the design was written against), with the ONE token of the
#: extraction already applied (the idle-gate ``continue`` became
#: ``return``).  It is the baseline of the I1b invariance pin: the live
#: ``_run_one`` must be AST-identical to this.
#:
#: RE-POINTED at the v2 base: the lane was re-derived onto the pristine tip
#: ``b8967e2e4b4cd23d61613533fb083d27a4aada45`` (the tip this lane lands on
#: — the SAME sha the regenerated baseline fixture's ``generated_at_tip``
#: names).  The frozen TEXT is UNCHANGED: it was MEASURED AST-identical to
#: the live ``_run_one`` at that base (a Phase-1 addition ABOVE the body
#: moves its line numbers, never its tokens), so only the NAMED TIP moved —
#: the pin's MEANING is unchanged.
#:
#: The text is FROZEN (never regenerated from the live source — that would
#: make the pin a tautology): a change to the live ``_run_one`` that is not
#: the documented extraction REDs the pin.
FROZEN_RUN_ONE_BODY = '''gated = job.idle_policy == IdlePolicy.IDLE_GATED
forced = gated and self._is_stale(job)
if gated and not forced:
    # ``_is_due`` and ``_run_one`` live INSIDE the try ...
    if not await self._is_idle():
        self._record_skip(job, "system not idle")
        return
elif forced:
    logger.warning(
        "Maintenance job '%s' running despite a busy system: "
        "max_staleness_hours=%s exceeded (last_success_ts=%s) "
        "— the guaranteed-execution override fired",
        job.name,
        job.max_staleness_hours,
        (
            job.last_success_ts.isoformat()
            if job.last_success_ts is not None
            else "never"
        ),
    )

try:
    # Stamp the ATTEMPT before the call ...
    job.last_attempt_ts = utcnow()
    await job.execute_fn()
    job.last_run = utcnow()
    job.last_success_ts = job.last_run
    job.consecutive_skips = 0
    logger.info(f"Maintenance job '{job.name}' completed successfully")
except Exception as e:
    logger.error(f"Maintenance job '{job.name}' failed: {e}")
    # Don't update last_run — will retry next cycle
'''


# ── helpers ───────────────────────────────────────────────────────────────


class _FakeJob:
    """A fake maintenance job — a call log and a controllable body."""

    def __init__(self, name: str = "fake") -> None:
        self.name = name
        self.calls: list[float] = []
        self.thread_ids: list[int] = []

    async def __call__(self) -> None:
        self.calls.append(asyncio.get_running_loop().time())
        self.thread_ids.append(threading.get_ident())

    @property
    def count(self) -> int:
        return len(self.calls)


def _fast_service() -> MaintenanceService:
    """A maintenance service with the house defaults (15-minute tick)."""
    return MaintenanceService(check_interval_minutes=15)


def _register_fast(
    service: MaintenanceService,
    fake: _FakeJob,
    *,
    name: str = "fast_probe",
    interval: float = 0.05,
) -> bool:
    """Register a fast-lane job (the probe's own shape, §2.1)."""
    return service.register(
        name=name,
        min_interval_hours=interval / 3600.0,
        execute_fn=fake,
        idle_policy=IdlePolicy.UN_GATED,
        check_interval_seconds=interval,
    )


# ── M1 — the fast lane RUNS ──────────────────────────────────────────────


async def test_m1_the_fast_lane_runs_on_its_own_tick(monkeypatch):
    """M1 — the fast lane's OWN task runs the job repeatedly.

    The floor AND the initial delay are patched (the injectable clock of
    design §6/A8): the fast job must tick ≥3 times inside 0.4 s.
    """
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(maintenance_mod, "FAST_TICK_INITIAL_DELAY_SECONDS", 0.01)

    service = _fast_service()
    fake = _FakeJob()
    assert _register_fast(service, fake, interval=0.05) is True

    await service.start()
    try:
        await asyncio.sleep(0.4)
    finally:
        await service.stop()

    assert fake.count >= 3, (
        f"the fast lane must tick on its own (>=3 calls in 0.4s); got "
        f"{fake.count}"
    )


async def test_m1_the_main_tick_is_untouched(monkeypatch):
    """M1 — the main loop's cadence is NOT changed by the fast lane."""
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(maintenance_mod, "FAST_TICK_INITIAL_DELAY_SECONDS", 0.01)

    service = _fast_service()
    assert service._check_interval == 15 * 60, (
        "the main maintenance tick stays 15 minutes (the fast lane is a "
        "PER-JOB own tick; the main loop is untouched)"
    )

    fake = _FakeJob()
    _register_fast(service, fake, interval=0.05)
    await service.start()
    try:
        await asyncio.sleep(0.15)
    finally:
        await service.stop()

    assert service._check_interval == 15 * 60


async def test_m1b_the_main_loop_never_invokes_a_fast_job(monkeypatch):
    """M1b — a fast job is EXCLUDED from the main loop (§3.1 step 5)."""
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)

    service = _fast_service()
    fast = _FakeJob("fast")
    default = _FakeJob("default")
    _register_fast(service, fast, interval=0.05)
    service.register(
        name="default_job",
        min_interval_hours=0.0 + 1e-9,  # due now
        execute_fn=default,
        idle_policy=IdlePolicy.UN_GATED,
    )

    # The main loop's own body — called directly (the main loop's first
    # sleep is 60 s, so driving it by hand is the deterministic form).
    await service._run_pending_jobs()

    assert fast.count == 0, (
        "the main loop MUST NOT run a fast-cadence job (its own task owns "
        f"it); the main loop invoked it {fast.count} time(s)"
    )
    assert default.count == 1, (
        "a DEFAULT job (check_interval_seconds=None) still runs from the "
        "main loop exactly as before"
    )


async def test_p1_a_default_job_runs_from_the_main_loop_only(monkeypatch):
    """P1 — the default (non-fast) job is unperturbed by the fast lane."""
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(maintenance_mod, "FAST_TICK_INITIAL_DELAY_SECONDS", 0.01)

    service = _fast_service()
    default = _FakeJob("default")
    service.register(
        name="default_job",
        min_interval_hours=1e-9,
        execute_fn=default,
        idle_policy=IdlePolicy.UN_GATED,
    )

    await service.start()
    try:
        await asyncio.sleep(0.15)
        # The main loop sleeps 60 s before its first tick — the default
        # job must NOT have run from the fast lane.
        assert default.count == 0, (
            "a default job must not run on the fast lane's own tick"
        )
        await service._run_pending_jobs()
        assert default.count == 1
    finally:
        await service.stop()


async def test_p1_a_default_job_is_not_run_when_it_is_not_due(monkeypatch):
    """P1 — the main tick's due-check still governs the default jobs."""
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)

    service = _fast_service()
    default = _FakeJob("default")
    service.register(
        name="default_job",
        min_interval_hours=24.0,  # the legacy cadence
        execute_fn=default,
        idle_policy=IdlePolicy.UN_GATED,
    )
    # Stamp ``last_run`` so the elapsed time is far below 24 h — the job
    # is NOT due, so the main loop must leave it alone.
    service._jobs[-1].last_run = maintenance_mod.utcnow()

    await service._run_pending_jobs()
    assert default.count == 0, "a not-due job must not run from the main loop"


# ── I1b — the extraction is a SINGLE-TOKEN change ─────────────────────────


def _live_run_one_body() -> list[ast.stmt]:
    """The live ``_run_one`` body statements (the docstring excluded)."""
    source = inspect.getsource(maintenance_mod.MaintenanceService._run_one)
    tree = ast.parse(textwrap.dedent(source))
    fn = tree.body[0]
    assert isinstance(fn, ast.AsyncFunctionDef)
    body = list(fn.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(
        body[0].value, ast.Constant
    ):
        body = body[1:]  # the docstring is documentation, not behaviour
    return body


def test_i1b_the_run_one_extraction_changed_exactly_one_token():
    """I1b — the moved body is AST-identical to the frozen baseline.

    The baseline is the PRISTINE per-job body with the ONE documented
    substitution (``continue`` → ``return``). Any other token change in
    the moved block REDS this pin (design §6, M-I1b).
    """
    frozen_source = (
        "async def _run_one(self, job):\n"
        + "".join(
            ("    " + line if line.strip() else line)
            for line in FROZEN_RUN_ONE_BODY.splitlines(keepends=True)
        )
    )
    frozen_fn = ast.parse(frozen_source).body[0]
    assert isinstance(frozen_fn, ast.AsyncFunctionDef)

    frozen_body = list(frozen_fn.body)
    live_body = _live_run_one_body()

    assert len(frozen_body) == len(live_body), (
        "the moved body must carry the SAME statement count as the frozen "
        f"baseline ({len(frozen_body)} vs {len(live_body)})"
    )
    for index, (frozen, live) in enumerate(zip(frozen_body, live_body)):
        assert ast.dump(frozen) == ast.dump(live), (
            "the moved body diverged from the frozen baseline at statement "
            f"{index} — the extraction is a SINGLE-TOKEN change "
            "(continue → return) and nothing else"
        )


def test_i1b_the_idle_gate_branch_returns_rather_than_continues():
    """I1b — the one substituted token is really there (and only there)."""
    source = inspect.getsource(maintenance_mod.MaintenanceService._run_one)
    tree = ast.parse(textwrap.dedent(source))
    fn = tree.body[0]
    assert isinstance(fn, ast.AsyncFunctionDef)
    returns = [
        node
        for node in ast.walk(fn)
        if isinstance(node, ast.Return)
    ]
    assert len(returns) == 1, (
        "the extracted body must contain exactly ONE return — the "
        "idle-gate skip (the substitution of the old 'continue')"
    )
    continues = [
        node
        for node in ast.walk(fn)
        if isinstance(node, ast.Continue)
    ]
    assert not continues, (
        "the extracted body must contain NO 'continue' — inside a per-job "
        "helper a skip is a 'return' (a 'continue' would be a syntax error "
        "outside a loop)"
    )


# ── M5 — the house swallow in stop() is LOAD-BEARING ──────────────────────


async def test_m5_stop_swallows_the_job_task_cancellation(monkeypatch):
    """M5 — ``stop()`` must NOT let a ``CancelledError`` escape.

    ``manager.stop()`` runs its shutdown steps in a loop that catches
    ``Exception`` ONLY — a stray ``CancelledError`` out of
    ``MaintenanceService.stop()`` would skip ``dispose_db_pools`` and
    every later step (a stop-semantics change for EVERY job).
    """
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(maintenance_mod, "FAST_TICK_INITIAL_DELAY_SECONDS", 30.0)

    service = _fast_service()
    fake = _FakeJob("fast")
    _register_fast(service, fake, interval=0.05)

    await service.start()
    # Let the dedicated task reach its sleep (so the cancel lands on it).
    await asyncio.sleep(0)

    sentinel = {"reached": False}

    async def _after_stop() -> None:
        await service.stop()
        sentinel["reached"] = True

    # The mutation (the swallow removed) lets the CancelledError escape
    # ``stop()`` ⇒ the sentinel is never reached.
    await _after_stop()
    assert sentinel["reached"] is True, (
        "stop() must complete normally — a CancelledError escaping it "
        "would skip manager.stop()'s later shutdown steps"
    )


# ── A4 — the post-start refusal is VISIBLE ───────────────────────────────


async def test_a4_a_fast_job_registered_after_start_is_refused(
    caplog, monkeypatch
):
    """A4 — a fast job offered after ``start()`` is REFUSED, not silently
    dropped (the return value is ``False`` and an ERROR is logged)."""
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(maintenance_mod, "FAST_TICK_INITIAL_DELAY_SECONDS", 0.01)

    service = _fast_service()
    await service.start()
    try:
        with caplog.at_level("ERROR"):
            refused = _register_fast(service, _FakeJob("late"), interval=0.05)
        assert refused is False, (
            "a fast job registered AFTER start() must be REFUSED "
            "(it would have no owning task)"
        )
        assert "late" not in {job.name for job in service._jobs}
        assert any(
            "REFUSED" in record.getMessage() for record in caplog.records
        ), "the refusal must be LOUD (an ERROR log naming the job)"
    finally:
        await service.stop()


# ── A8 / A1 — the validation pins ─────────────────────────────────────────


def test_a8_the_post_init_guard_rejects_an_illegal_interval(monkeypatch):
    """A8 — the dataclass is constructible OUTSIDE ``register()``."""
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 1.0)

    with pytest.raises(ValueError):
        MaintenanceJob(
            name="direct",
            min_interval_hours=1.0,
            last_run=None,
            execute_fn=_FakeJob(),
            check_interval_seconds=0.0,
        )

    with pytest.raises(ValueError):
        MaintenanceJob(
            name="direct",
            min_interval_hours=1.0,
            last_run=None,
            execute_fn=_FakeJob(),
            check_interval_seconds=float("inf"),
        )

    with pytest.raises(ValueError):
        # a fast tick on a DISABLED job (min_interval_hours <= 0) could
        # never run — the guard refuses the combination.
        MaintenanceJob(
            name="direct",
            min_interval_hours=0.0,
            last_run=None,
            execute_fn=_FakeJob(),
            check_interval_seconds=60.0,
        )

    # The legal construction still works.
    job = MaintenanceJob(
        name="direct",
        min_interval_hours=1.0,
        last_run=None,
        execute_fn=_FakeJob(),
        check_interval_seconds=60.0,
    )
    assert job.check_interval_seconds == 60.0


def test_a1_the_floor_is_read_at_call_time(monkeypatch):
    """A1 — the floor is the MODULE GLOBAL, read at CALL TIME.

    A captured default would make the floor un-patchable and the fast
    lane untestable (M1's monkeypatch would be a no-op).
    """
    service = _fast_service()

    # The default floor (1.0 s) refuses a sub-second interval.
    with pytest.raises(ValueError):
        service.register(
            name="too_fast",
            min_interval_hours=1e-6,
            execute_fn=_FakeJob(),
            idle_policy=IdlePolicy.UN_GATED,
            check_interval_seconds=0.5,
        )

    # The patched floor is honoured by the VERY NEXT registration.
    monkeypatch.setattr(maintenance_mod, "MIN_CHECK_INTERVAL_SECONDS", 0.05)
    assert (
        service.register(
            name="fast_enough",
            min_interval_hours=1e-6,
            execute_fn=_FakeJob(),
            idle_policy=IdlePolicy.UN_GATED,
            check_interval_seconds=0.05,
        )
        is True
    )


def test_a1_a_non_finite_interval_is_refused():
    """A1 — a NaN/inf interval is refused (it would busy-loop)."""
    service = _fast_service()
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            service.register(
                name="bad",
                min_interval_hours=1e-6,
                execute_fn=_FakeJob(),
                idle_policy=IdlePolicy.UN_GATED,
                check_interval_seconds=bad,
            )


# ── the registration-order pin (manager.py) ───────────────────────────────


def _manager_registration_lines() -> tuple[list[int], int]:
    """The ``register`` call lines + the ``start()`` line in manager.py."""
    source = (REPO_ROOT / "daemon" / "manager.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    register_lines: list[int] = []
    start_line = -1
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute):
            continue
        receiver = func.value
        tail = getattr(receiver, "attr", None)
        if func.attr == "register" and tail == "_maintenance_service":
            register_lines.append(node.lineno)
        if func.attr == "start" and tail == "_maintenance_service":
            start_line = node.lineno
    return sorted(register_lines), start_line


def test_all_sixteen_registrations_precede_start():
    """All 16 registrations (15 legacy + the probe) precede ``start()``.

    A fast job registered after ``start()`` has no owning task (A4), so
    the ORDER is load-bearing.
    """
    register_lines, start_line = _manager_registration_lines()
    assert start_line > 0, "the maintenance service start() call was not found"
    assert len(register_lines) == 16, (
        f"expected 16 registrations (15 legacy + rag_health_probe); got "
        f"{len(register_lines)} at lines {register_lines}"
    )
    late = [line for line in register_lines if line > start_line]
    assert not late, (
        f"registrations AFTER start() would have no owning task: {late}"
    )


# ── the COMMITTED Phase-0 enumerator gate (reused, never re-implemented) ──


def test_the_committed_enumerator_gate_is_green():
    """Run the COMMITTED Phase-0 gate and assert its GREEN verdict.

    The enumerator + its committed baseline fixture are the SINGLE source
    of truth for the I1 invariance rules (I1 / I1c / I1c-sibling / I1d) —
    this file REUSES them (it does not re-implement a second baseline
    mechanism).
    """
    enumerator = REPO_ROOT / "tests" / "unit" / "services" / "_enumerate_maintenance_jobs.py"
    fixture = (
        REPO_ROOT
        / "tests"
        / "unit"
        / "services"
        / "fixtures"
        / "maintenance_jobs_baseline.json"
    )
    assert enumerator.is_file(), enumerator
    assert fixture.is_file(), fixture

    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            str(enumerator),
            str(REPO_ROOT),
            "--check",
            str(fixture),
            "--expect-added",
            "rag_health_probe",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 0, (
        "the committed enumerator gate must be GREEN (exit 0); it exited "
        f"{completed.returncode}\n{completed.stdout[-4000:]}"
    )
    report = json.loads(completed.stdout)
    assert report.get("status") == "GREEN", report.get("status")
    rules = {entry["rule"]: entry["status"] for entry in report["rules"]}
    assert all(status == "GREEN" for status in rules.values()), rules
    assert len(rules) == 10, f"the gate has 10 rules; got {sorted(rules)}"


def test_the_committed_baseline_fixture_is_unchanged():
    """The baseline fixture's sha256 is the committed one (tamper-evidence).

    The design's acceptance criterion #3 pins the fixture digest; a
    regenerated fixture would silently re-baseline the gate.
    """
    fixture = (
        REPO_ROOT
        / "tests"
        / "unit"
        / "services"
        / "fixtures"
        / "maintenance_jobs_baseline.json"
    )
    digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
    assert digest == "d6ddb35615608949b4eb639f4a209b157cd1d7a31210291c586a191e42aacc1e", (
        "the committed baseline fixture changed — the gate's SSOT moved"
    )


# ── the FAST-TICK UNIQUENESS pin (the tenth compared field) ───────────────


def _load_enumerator_module():
    """Import the COMMITTED enumerator as a module (never re-implemented)."""
    path = REPO_ROOT / "tests" / "unit" / "services" / "_enumerate_maintenance_jobs.py"
    spec = importlib.util.spec_from_file_location("ens_maint_enumerator", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rag_health_probe_is_the_only_fast_tick_job():
    """ONLY ``rag_health_probe`` may carry a ``check_interval_seconds``.

    The fast-tick lane gives a job its OWN task and EXCLUDES it from the
    15-minute main loop (design §3.1).  A SECOND fast job would be a
    second own task — the commission's "ONE service, ONE main loop task"
    fence reads as "the fast lane holds exactly one job" — and it would
    move an existing row off the main loop (the blast radius the I1 gate
    exists to keep at ZERO).

    This reads the LIVE enumeration through the COMMITTED enumerator (the
    single source of truth — never a second implementation): every A row
    carries the RESOLVED ``check_interval_seconds`` (``"none"`` = unset),
    and exactly ONE row may be set — the probe.

    It FAILS when a legacy row gains a fast tick: that is the X-A2 blind
    spot the tenth compared field closed (the keyword used to be parsed
    and DISCARDED, so such an edit left every gate rule GREEN).
    """
    module = _load_enumerator_module()
    document = module.enumerate_root(REPO_ROOT, generated_at_tip="LIVE")
    rows = document.get("maintenance_jobs") or []
    assert rows, "the live enumeration returned no A rows"

    missing = [
        str(row.get("name"))
        for row in rows
        if "check_interval_seconds" not in row
    ]
    assert not missing, (
        "every A row must carry the resolved check_interval_seconds; "
        f"missing from {missing}"
    )

    fast = [
        row
        for row in rows
        if str(row.get("check_interval_seconds")) not in {"", "none"}
    ]
    names = sorted(str(row.get("name")) for row in fast)
    assert names == ["rag_health_probe"], (
        "exactly ONE job may carry a check_interval_seconds (the fast-tick "
        f"lane holds one job); found {names}"
    )
