"""NO FAKE ZERO in the SERVICE — a notice carries either the sampler's
CURRENT REAL READING or an EXPLICIT NO-MEASUREMENT (None).

House rule ``watchdog-01-zero-sample-is-no-sample``: a ``0.0000``/``0B``
pair is an EMPTY read, NEVER a healthy volume (0.0 is the SHAPE of a
clean reading — the fail-closed precedent stores NULL/absent on a
degraded path, never 0.0).  Before this module the service handed the
alerter ``used_ratio=0.0`` / ``avail_bytes=0`` at NINETEEN call sites, so
a notice that carried NO disk measurement rendered as a HEALTHY-LOOKING
ZERO.

THE AGE RIDES WITH THE READING (R3): a measurement's AGE is part of the
fact — a bare ``used_ratio=0.6423`` could be seconds old or hours old.
Every measurement-bearing notice the service emits now carries the
reading's ABSOLUTE stamp, so the alerter renders HOW OLD the reading is
(never a bare number, never an unknown age dressed as current).  The
no-measurement notices carry NO reading AND no age.

PINS
----
* **P1** — no rendered notice body carries a fake zero (no
  ``used_ratio=0.0000``, no ``avail=0B``), plus a STATIC pin: no file
  under ``daemon/services/disk_watchdog/`` holds the literal call-site
  placeholders ``used_ratio=0.0`` / ``avail_bytes=0`` any more.
* **P2** — the census notice is UNTOUCHED except for its Observed line:
  it still says "census DISABLED", keeps its text / severity / alert key
  / once-per-arm cadence, and now carries the NO-MEASUREMENT line.
* **P3** — a measurement-bearing notice carries the sampler's REAL
  reading AND the reading's AGE (the expected line is REBUILT from the
  historical formula, never copied from today's output).
* **P4** — the STALLED notice and the two no-sample notices carry NO
  measurement AND no age.
* **P5** — a no-measurement VERDICT carries None (never 0.0) and reads
  as a LOUD failure state; the MEASURED transition wording is unchanged
  (and carries the age).
* **P6** — the run_now path where the statvfs FAILS and the ring is
  empty produces the loud no-measurement verdict and NO dispatch (the
  fail-closed posture survives).
* **P7** — the two mints (the operator override + the work-due mint)
  are still AUTHORISED with a real sample present and carry the
  SAMPLE's real ratio/avail — never None, never a laundered 0.0.

HERMETIC: an in-memory SQLite engine (the shared fixture), a stubbed
``statvfs_sample`` (never the live host disk), no network.
"""

from __future__ import annotations

import ast
import asyncio
import io
import pathlib
import tokenize
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from sqlmodel import Session, select

from daemon.models.disk_watchdog import DiskWatchdogAlert
from daemon.services.disk_watchdog.alerts import (
    AGE_FRAGMENT_FRESH,
    AGE_FRAGMENT_STALE,
    AGE_FRAGMENT_UNKNOWN,
    Alerter,
)
from daemon.services.disk_watchdog.evaluator import (
    KIND_DISK_CLEANUP,
    Evaluator,
    ReclaimVerdict,
)
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.service import DiskWatchdogService
from daemon.services.disk_watchdog.sampler import DiskSampler, Sample

from .conftest import FakeJobQueueService, FakeManager, make_sample, watchdog_config
from .test_run_now import _FencesWithProbe, _stub_stage_tree_census

#: THE canonical reading the measurement-bearing pins use (the same
#: numbers the sibling alerter-module pin uses).
REAL_RATIO = 0.6423
REAL_AVAIL = 88298385408

#: The pinned "now" for the age-bearing pins — the alerter's render
#: clock is pinned to it, so the age derived from a reading's ABSOLUTE
#: stamp is deterministic.
NOW = 1_800_000_000.0

#: The rendered age-fragment PREFIXES (the shapes the measurement
#: vocabulary owns): a notice carries an age iff its body carries one of
#: these — a no-measurement notice carries NONE.
_AGE_PREFIXES = (
    AGE_FRAGMENT_FRESH.split("{", 1)[0],
    AGE_FRAGMENT_STALE.split("{", 1)[0],
    AGE_FRAGMENT_UNKNOWN,
)


def _carries_age(body: str) -> bool:
    """Does this rendered body carry a MEASURED-AGE fragment?"""
    return any(prefix in body for prefix in _AGE_PREFIXES)


# ── the fixtures ────────────────────────────────────────────────────────


def _alerter(engine, *, now: float | None = None) -> Alerter:
    """A REAL Alerter with every SURFACE stubbed out — these pins read
    the RENDERED BODY (the persisted row's message), not the room /
    anomaly / watcher fan-out.

    ``now`` PINS the render clock: the age is derived AT RENDER TIME
    from the reading's ABSOLUTE stamp, so a pinned clock makes the
    rendered age deterministic.
    """

    async def _noop(*_a, **_k):
        return {"ok": True}

    kwargs = {} if now is None else {"clock": (lambda: now)}
    return Alerter(
        engine,
        anomaly_reporter_provider=lambda: None,
        room_message_provider=lambda: None,
        enqueue_message_provider=_noop,
        **kwargs,
    )


def _service(
    engine, *, job_service=None, live_rows=None, now: float | None = None
) -> DiskWatchdogService:
    """A composed service with the REAL alerter (bodies are rendered
    and persisted) and the census seam pinned."""
    from daemon.services.disk_watchdog.actuation import Actuator

    cfg = watchdog_config()
    ev = Evaluator(cfg)
    fences = _FencesWithProbe(Fences(engine, cfg), live_rows)
    actuator = Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=(lambda: job_service),
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )
    return DiskWatchdogService(
        manager=FakeManager(job_service=job_service),
        engine=engine,
        config=cfg,
        sampler=DiskSampler(engine=engine, mount=cfg.mount, interval_s=60.0),
        evaluator=ev,
        fences=fences,
        actuator=actuator,
        alerter=_alerter(engine, now=now),
        ensure_backstop=False,
        skill_head_guard_required=False,
    )


def _rows(engine):
    with Session(engine) as session:
        return list(session.exec(select(DiskWatchdogAlert)))


def _bodies(engine) -> list[str]:
    """Every rendered notice body (the row's persisted message)."""
    return [str(row.payload.get("message", "")) for row in _rows(engine)]


def _body_with(engine, needle: str) -> str:
    """The ONE body that carries ``needle`` (fail-loud if 0 or >1)."""
    matches = [body for body in _bodies(engine) if needle in body]
    assert len(matches) == 1, (
        f"expected exactly ONE body carrying {needle!r}, got {len(matches)}"
    )
    return matches[0]


async def _drain(svc) -> None:
    """Let the service's hand-off tasks run on the bound loop.

    ``_hand_off`` schedules the coroutine as a TASK when the caller IS
    the bound loop's own thread (the self-deadlock guard) — the task
    needs a turn of the loop before the row lands.
    """
    for _ in range(8):
        pending = [
            task
            for task in list(getattr(svc, "_onloop_tasks", ()))
            if not task.done()
        ]
        if not pending:
            await asyncio.sleep(0)
            continue
        await asyncio.gather(*pending, return_exceptions=True)
        await asyncio.sleep(0)


def _sample(used_ratio: float, avail_bytes: int) -> Sample:
    return make_sample(used_ratio=used_ratio, avail_bytes=avail_bytes)


def _stamp(age_s: float) -> str:
    """The naive-UTC ISO-8601 stamp of a reading taken ``age_s`` ago.

    The shape mirrors the sampler's own stamp
    (``datetime.now(timezone.utc).replace(tzinfo=None).isoformat()``).
    """
    return (
        datetime.fromtimestamp(NOW - age_s, tz=timezone.utc)
        .replace(tzinfo=None)
        .isoformat()
    )


def _sample_at(age_s: float, used_ratio: float, avail_bytes: int) -> Sample:
    """A sample stamped ``age_s`` seconds before the pinned NOW.

    The stamp is the reading's ABSOLUTE stamp — the source of the age
    the alerter derives at render time.
    """
    size = 100_000_000_000  # 100 GB (matches make_sample)
    return Sample(
        mount="/",
        ts=_stamp(age_s),
        size_bytes=size,
        used_bytes=int(size * used_ratio),
        avail_bytes=avail_bytes,
        used_ratio=used_ratio,
    )


def _failing_statvfs(mount, *, clock=None):
    """A statvfs read that FAILS (the blind-watchdog scenario)."""
    raise OSError(f"simulated statvfs failure on {mount!r}")


def _stub_statvfs(used_ratio: float, avail_bytes: int):
    """A deterministic statvfs read (never the live host disk)."""
    from daemon.services.disk_watchdog import storage

    size = 100_000_000_000  # 100 GB (matches make_sample)

    def _stub(mount, *, clock=None):
        used = int(size * used_ratio)
        return Sample(
            mount=mount,
            ts=storage.now_iso(),
            size_bytes=size,
            used_bytes=used,
            avail_bytes=avail_bytes,
            used_ratio=used_ratio,
        )

    return _stub


def _measured_verdict(**overrides) -> ReclaimVerdict:
    base = dict(
        issued_at_epoch=0.0,
        kind=KIND_DISK_CLEANUP,
        population="host:/",
        sustained=True,
        ratio_breach=True,
        avail_breach=False,
        relay=False,
        used_ratio=REAL_RATIO,
        avail_bytes=REAL_AVAIL,
        cap_ratio=0.91,
        relay_ratio=0.95,
        caution_bytes=100,
        sustain_s=300,
        config_valid=True,
        reason="sustained cap breach",
        token="t",
        level="cap",
    )
    base.update(overrides)
    return ReclaimVerdict(**base)


def _code_without_comments(source: str) -> str:
    """The source with its COMMENTS stripped (the code, verbatim)."""
    tokens = [
        token
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type != tokenize.COMMENT
    ]
    return tokenize.untokenize(tokens)


# ── P1 — NO FAKE ZERO ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_pin1a_no_rendered_notice_body_carries_a_fake_zero(engine, monkeypatch):
    """Every notice the service renders in the pinned scenarios carries
    NO ``0.0000``/``0B`` pair — the fake zero is GONE."""
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())
    # A REAL reading in the sampler (the measurement-bearing notices).
    svc.sampler.preload([_sample(REAL_RATIO, REAL_AVAIL)])

    # (1) the STALLED notice (NO measurement — the reading is stale)
    await svc._emit_stale_sample_alert(400.0, 180.0)
    # (2) the on-loop hand-off FAILURE notice (NOT a disk reading)
    await svc._alert_handoff_failure(RuntimeError("boom"))
    # (3) the census DISABLED notice (a CONFIG state, not a reading)
    monkeypatch.delenv("ENSEMBLE_STAGE_TREE_REPO", raising=False)
    svc._notice_stage_tree_disabled()
    await _drain(svc)
    # (4) a MEASUREMENT-BEARING notice (the sampler's real reading)
    svc._alert_lane_unknown("lane-x", None, detail="the row is unreadable")
    await _drain(svc)

    bodies = _bodies(engine)
    assert bodies, "no notice was emitted — the pin would be vacuous"
    for body in bodies:
        assert "used_ratio=0.0000" not in body, body
        assert "avail=0B" not in body, body


def test_pin1b_no_package_file_holds_the_literal_fake_zero_placeholders():
    """STATIC pin: the call-site placeholders are GONE from the package.

    The scan is AST-based on purpose: it finds the CALL SITES that hand
    the alerter the literal ``0``/``0.0`` (the placeholder), and it does
    NOT trip on prose (``getattr(verdict, "used_ratio", 0.0)`` is a
    DIFFERENT pattern, and a comment that NAMES the placeholder is not a
    call site).
    """
    root = pathlib.Path(__file__).parents[4] / "daemon/services/disk_watchdog"
    assert root.is_dir(), root
    offenders: list[str] = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                if keyword.arg not in ("used_ratio", "avail_bytes"):
                    continue
                value = keyword.value
                if not isinstance(value, ast.Constant):
                    continue
                if isinstance(value.value, bool):
                    continue
                if value.value in (0, 0.0):
                    offenders.append(
                        f"{path.name}:{node.lineno} {keyword.arg}="
                        f"{value.value!r}"
                    )
        # The SECOND (independent) check: the literal text, with the
        # COMMENTS stripped (a comment may NAME the placeholder; the code
        # may not HOLD it).
        code = _code_without_comments(source)
        for needle in ("used_ratio=0.0", "avail_bytes=0"):
            if needle in code:
                offenders.append(f"{path.name}: literal {needle}")
    assert offenders == [], f"fake-zero placeholders still present: {offenders}"


# ── P2 — the census notice is UNTOUCHED except the Observed line ────────


@pytest.mark.asyncio
async def test_pin2a_the_census_disabled_notice_is_untouched(engine, monkeypatch):
    """The DISABLED-census notice keeps its text / severity / alert key
    / once-per-arm cadence and now carries the NO-MEASUREMENT line."""
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())
    monkeypatch.delenv("ENSEMBLE_STAGE_TREE_REPO", raising=False)

    svc._notice_stage_tree_disabled()
    await _drain(svc)

    rows = _rows(engine)
    assert len(rows) == 1, "the census notice must fire ONCE"
    row = rows[0]
    body = str(row.payload.get("message", ""))
    # The TEXT is unchanged.
    assert "census DISABLED" in body
    assert "limits.disk_watchdog_stage_tree_repo is unset" in body
    assert "count=0, work_due=false" in body
    # The SEVERITY is unchanged.
    assert row.severity == "caution"
    # The ALERT KEY is unchanged (the per-key dedupe map is its ledger).
    assert ("stage_tree_census_disabled",) in svc._alert_last_at
    # The Observed line is now the EXPLICIT no-measurement line.
    assert "no disk measurement" in body
    assert "used_ratio=" not in body
    assert "avail=" not in body
    assert row.payload.get("measurement") == "none"
    # A notice with NO reading carries NO age either (the absence stays
    # absent — the census notice is otherwise UNTOUCHED).
    assert not _carries_age(body)
    assert row.payload.get("sampled_at") is None

    # The ONCE-per-arm cadence survives (a second call says nothing).
    svc._notice_stage_tree_disabled()
    await _drain(svc)
    assert len(_rows(engine)) == 1, "the census notice fired twice"


# ── P3 — a measurement-bearing notice carries the REAL reading ───────────


@pytest.mark.asyncio
async def test_pin3a_a_measurement_bearing_notice_carries_the_real_reading(
    engine,
):
    """A notice that IS about disk state carries the sampler's CURRENT
    REAL READING AND THE READING'S AGE — the expected line is REBUILT
    from the historical formula plus the age fragment.

    The age rides WITH the reading: a bare ``used_ratio=0.6423`` could
    be seconds old or hours old, so the notice says how old it is.  The
    plumbing supplies the reading's ABSOLUTE stamp, so the age is never
    UNKNOWN (an unknown age would read as "current" to a reader).
    """
    svc = _service(engine, now=NOW)
    svc.bind_loop(asyncio.get_running_loop())
    svc.sampler.preload([_sample_at(37.0, REAL_RATIO, REAL_AVAIL)])

    svc._alert_lane_unknown("lane-x", None, detail="the row is unreadable")
    await _drain(svc)

    body = _body_with(engine, "outcome is UNKNOWN")
    # The expected line is REBUILT from the historical formula + the age.
    expected_line = (
        f"Observed: used_ratio={REAL_RATIO:.4f}, avail={REAL_AVAIL}B "
        "(sampled 37s ago)."
    )
    assert expected_line in body
    assert "used_ratio=0.6423" in body
    assert "avail=88298385408B" in body
    assert "no disk measurement" not in body
    # The BARE historical line (the reading with no age) is GONE.
    assert (
        f"Observed: used_ratio={REAL_RATIO:.4f}, avail={REAL_AVAIL}B."
        not in body
    )
    # The age is KNOWN (the plumbing supplied the reading's stamp) and it
    # is the RIGHT age (37 s before the pinned now).
    assert "age unknown" not in body
    assert _carries_age(body)


# ── P4 — the NO-MEASUREMENT notices ─────────────────────────────────────


@pytest.mark.asyncio
async def test_pin4a_the_stalled_notice_carries_no_measurement(engine):
    """The STALLED notice carries NO measurement (its reading is STALE
    and must not read as current) — and NO age."""
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())
    svc.sampler.preload([_sample(REAL_RATIO, REAL_AVAIL)])

    await svc._emit_stale_sample_alert(400.0, 180.0)

    body = _body_with(engine, "sampler STALLED")
    assert "no disk measurement" in body
    assert "used_ratio=" not in body
    assert "avail=" not in body
    assert not _carries_age(body)


@pytest.mark.usefixtures("gauge_roster_isolated")
@pytest.mark.asyncio
async def test_pin4b_the_boot_blind_notice_carries_no_measurement(
    engine, monkeypatch
):
    """The boot-BLIND notice (no sample at boot) carries NO measurement."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _failing_statvfs,
    )
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())
    try:
        await svc.arm()
        await _drain(svc)
    finally:
        await svc.disarm()

    body = _body_with(engine, "produced NO sample at boot")
    assert "the watchdog is BLIND" in body
    assert "no disk measurement" in body
    assert "used_ratio=" not in body
    assert "avail=" not in body
    assert not _carries_age(body)


@pytest.mark.asyncio
async def test_pin4c_the_no_sample_notice_carries_no_measurement(engine):
    """The per-tick "produced NO sample" notice carries NO measurement."""
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())

    svc._on_tick_health(None)
    await _drain(svc)

    body = _body_with(engine, "disk watchdog produced NO sample")
    assert "the watchdog is BLIND" in body
    assert "no disk measurement" in body
    assert "used_ratio=" not in body
    assert "avail=" not in body
    assert not _carries_age(body)


# ── P5 — a no-measurement VERDICT is a LOUD failure state ───────────────


def test_pin5a_a_no_measurement_verdict_carries_none_and_never_zero():
    """The verdict carries None (never 0.0) and says so LOUDLY."""
    ev = Evaluator(watchdog_config())
    verdict = ev.evaluate([])
    assert verdict.used_ratio is None
    assert verdict.avail_bytes is None
    assert verdict.used_ratio != 0.0
    assert verdict.avail_bytes != 0
    reason = verdict.reason.lower()
    assert "no measurement" in reason
    assert "blind" in reason
    assert "0.0" not in verdict.reason


@pytest.mark.asyncio
async def test_pin5b_the_level_transition_reads_loud_without_a_measurement(
    engine,
):
    """``_maybe_alert_level_transition`` renders the LOUD no-measurement
    wording (NO number) and never crashes on None — while the MEASURED
    wording keeps the historical formula AND carries the reading's age
    (a bare percentage could be seconds old or hours old)."""
    svc = _service(engine, now=NOW)
    svc.bind_loop(asyncio.get_running_loop())
    # The service's own clock is pinned to the same "now" the alerter
    # renders with — so the transition's wording and the rendered body
    # describe ONE reading with ONE age.
    svc._clock = lambda: NOW

    blind = replace(_measured_verdict(), used_ratio=None, avail_bytes=None)
    svc._last_alert_level = "none"
    svc._maybe_alert_level_transition(blind)
    await _drain(svc)

    blind_bodies = _bodies(engine)
    assert len(blind_bodies) == 1, blind_bodies
    body = blind_bodies[0]
    assert "NO MEASUREMENT" in body
    assert "0.0% used" not in body
    assert "0B avail" not in body
    assert "no disk measurement" in body
    # A LOUD no-measurement verdict carries NO age either.
    assert not _carries_age(body)

    # The MEASURED transition keeps the historical bytes (rebuilt from
    # the historical formula, never copied from today's output) and
    # carries the age.
    measured = _measured_verdict(sampled_at=_stamp(37.0))
    svc._last_alert_level = "none"
    svc._maybe_alert_level_transition(measured)
    await _drain(svc)

    measured_bodies = _bodies(engine)
    assert len(measured_bodies) == 2, measured_bodies
    expected = (
        f"disk watchdog verdict none → cap — "
        f"{measured.used_ratio * 100:.1f}% used, "
        f"{measured.avail_bytes}B avail (sampled 37s ago)"
    )
    assert expected in measured_bodies[1]
    assert "NO MEASUREMENT" not in measured_bodies[1]
    assert _carries_age(measured_bodies[1])


# ── P6 — the blind run_now: loud, and NO dispatch ──────────────────────


@pytest.mark.asyncio
async def test_pin6a_run_now_with_a_failed_statvfs_is_loud_and_dispatches_nothing(
    engine, monkeypatch
):
    """A statvfs failure with an EMPTY ring: the verdict carries NO
    measurement, the refusal says so, and NOTHING is dispatched."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _failing_statvfs,
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=0)

    result = await svc.run_now(
        reason="manual request", requester_agent_id="ari", trigger="manual"
    )

    # The VERDICT is the loud no-measurement one.
    verdict = result["verdict"]
    assert verdict["used_ratio"] is None
    assert verdict["avail_bytes"] is None
    assert "no measurement" in str(verdict["reason"]).lower()
    # The refusal is the fail-closed one (NOT a fence refusal, NOT a
    # dispatch): no telemetry, no authorisation.
    assert result["dispatched"] is False
    assert "not authorised: no sample" in str(result["result"])
    # NOTHING was dispatched.
    assert jobs.calls == []
    assert result.get("lane_ref") in (None, "")


# ── P7 — the two mints carry the SAMPLE's REAL reading ──────────────────


@pytest.mark.asyncio
async def test_pin7a_the_operator_override_mint_carries_the_samples_reading(
    engine, monkeypatch
):
    """The operator override is still AUTHORISED and carries the FRESH
    SAMPLE's real ratio/avail — not the verdict's stale value, not
    None, not a laundered 0.0."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(REAL_RATIO, REAL_AVAIL),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=0)

    # The VERDICT's own value is deliberately DIFFERENT from the fresh
    # sample's — the mint must carry the SAMPLE's reading.
    real_evaluate = svc.evaluator.evaluate

    def _stale_evaluate(samples):
        verdict = real_evaluate(samples)
        return replace(verdict, used_ratio=0.11, avail_bytes=7)

    svc.evaluator.evaluate = _stale_evaluate  # type: ignore[method-assign]

    result = await svc.run_now(
        reason="manual request", requester_agent_id="ari", trigger="manual"
    )

    verdict = result["verdict"]
    assert result["authorised_by"] == "operator-override"
    assert verdict["authorised"] is True
    assert verdict["used_ratio"] == pytest.approx(REAL_RATIO)
    assert verdict["avail_bytes"] == REAL_AVAIL
    assert verdict["used_ratio"] != 0.0
    assert verdict["used_ratio"] != 0.11
    assert verdict["avail_bytes"] not in (0, 7)
    # A token was really minted (the mint stayed the authoriser).
    assert svc.evaluator.live_token_count() >= 1


@pytest.mark.asyncio
async def test_pin7b_the_work_due_mint_carries_the_samples_reading(
    engine, monkeypatch
):
    """The work-due mint is still AUTHORISED and carries the FRESH
    SAMPLE's real ratio/avail — never None, never a laundered 0.0."""
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(REAL_RATIO, REAL_AVAIL),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=2)

    real_evaluate = svc.evaluator.evaluate

    def _stale_evaluate(samples):
        verdict = real_evaluate(samples)
        return replace(verdict, used_ratio=0.11, avail_bytes=7)

    svc.evaluator.evaluate = _stale_evaluate  # type: ignore[method-assign]

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    verdict = result["verdict"]
    assert result["effective_mode"] == "timer"
    assert result["authorised_by"] == "work-due"
    assert verdict["authorised"] is True
    assert verdict["used_ratio"] == pytest.approx(REAL_RATIO)
    assert verdict["avail_bytes"] == REAL_AVAIL
    assert verdict["used_ratio"] != 0.0
    assert verdict["used_ratio"] != 0.11
    assert verdict["avail_bytes"] not in (0, 7)
    assert svc.evaluator.live_token_count() >= 1


@pytest.mark.asyncio
async def test_pin7c_a_blind_sample_never_reaches_the_float_only_mint(
    engine, monkeypatch
):
    """A reading that carries NO measurement never reaches the mint API
    (the override mint is float/int-only) — the request is refused."""
    def _blind_statvfs(mount, *, clock=None):
        from daemon.services.disk_watchdog import storage

        size = 100_000_000_000
        return Sample(
            mount=mount,
            ts=storage.now_iso(),
            size_bytes=size,
            used_bytes=0,
            avail_bytes=0,
            used_ratio=None,  # a DELIBERATE contract violation
        )

    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _blind_statvfs,
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs, live_rows=[])
    _stub_stage_tree_census(svc, count=0)
    # The evaluation is blind too (the evaluator reads the sample's
    # ratio, so a blind sample needs a blind verdict).
    svc.evaluator.evaluate = lambda _samples: _measured_verdict(  # type: ignore[method-assign]
        used_ratio=None,
        avail_bytes=None,
        sustained=False,
        ratio_breach=False,
        token="",
        level="none",
        reason="NO MEASUREMENT: the watchdog is BLIND (fail-closed)",
    )

    minted: list[dict] = []
    real_mint = svc.evaluator.mint_operator_override

    def _spy(**kwargs):
        minted.append(kwargs)
        return real_mint(**kwargs)

    svc.evaluator.mint_operator_override = _spy  # type: ignore[method-assign]

    result = await svc.run_now(
        reason="manual request", requester_agent_id="ari", trigger="manual"
    )

    assert minted == [], "a blind reading reached the float-only mint API"
    assert result["dispatched"] is False
    assert "not authorised: no measurement" in str(result["result"])
    assert jobs.calls == []
