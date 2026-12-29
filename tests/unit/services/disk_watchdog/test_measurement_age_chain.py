"""THE MEASUREMENT'S AGE, END TO END — the stamp survives EVERY hop.

THE TESTER'S EXPLICIT GAP: "cross-module end-to-end flow not spanned by
a shipped unit test".  The vocabulary module (alerts + evaluator) pinned
the age on ITS OWN surfaces, and the service module pinned the READING
— but NO shipped test walked the WHOLE chain, so a hop could drop the
stamp (or re-derive it wrongly) and every surface would still look
green.

THE CHAIN (one test, ONE reading, every hop asserted):

  1. the SAMPLE carries an ABSOLUTE stamp (the SOURCE of the age);
  2. the EVALUATOR's verdict carries that stamp;
  3. the SERVICE's own ``_current_reading`` hands the stamp on;
  4. the SERVICE's notice (``_alert_once``) carries it to the alerter;
  5. the ALERTER renders the age FROM the stamp (AT RENDER TIME);
  6. the PERSISTED ROW carries the ABSOLUTE stamp AND the measurement
     marker (never a snapshot age).

At EVERY hop the age must be neither dropped nor re-derived wrongly, and
NO hop may substitute a bare number (the rendered body must carry the
age fragment, never a bare ``used_ratio=...`` without it).

PINS
----
* **PIN A** — the END-TO-END chain pin above (the whole walk, in ONE
  test: the service's own ``_current_reading`` + ``_alert_once`` + the
  REAL alerter + the shared SQLite engine fixture).
* **PIN B** — a STALE reading through the service renders the STALE
  marker WITH its age (the marker never travels without it).
* **PIN C** — the minted verdict carries the SAMPLE's stamp, and BOTH
  mints are still AUTHORISED with a real sample present.

HERMETIC: an in-memory SQLite engine (the shared fixture), a stubbed
``statvfs_sample`` (never the live host disk), no network.
"""

from __future__ import annotations

import asyncio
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
from daemon.services.disk_watchdog.evaluator import Evaluator
from daemon.services.disk_watchdog.fences import Fences
from daemon.services.disk_watchdog.sampler import DiskSampler, Sample
from daemon.services.disk_watchdog.service import DiskWatchdogService

from .conftest import FakeJobQueueService, FakeManager, watchdog_config
from .test_run_now import _stub_stage_tree_census

#: The pinned "now" — the alerter's render clock AND the service's own
#: clock are pinned to it, so the age derived from a reading's ABSOLUTE
#: stamp is deterministic (and both renderings agree).
NOW = 1_800_000_000.0

#: The pinned reading (the historical house numbers).
RATIO = 0.6423
AVAIL = 88298385408

#: The rendered age-fragment PREFIXES (the shapes the measurement
#: vocabulary owns): a body carries an age iff it carries one of these.
_AGE_PREFIXES = (
    AGE_FRAGMENT_FRESH.split("{", 1)[0],
    AGE_FRAGMENT_STALE.split("{", 1)[0],
    AGE_FRAGMENT_UNKNOWN,
)


def _carries_age(body: str) -> bool:
    """Does this rendered body carry a MEASURED-AGE fragment?"""
    return any(prefix in body for prefix in _AGE_PREFIXES)


# ── the helpers ────────────────────────────────────────────────────────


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
    every downstream surface derives AT RENDER TIME.
    """
    size = 100_000_000_000  # 100 GB (the shared fixture's geometry)
    return Sample(
        mount="/",
        ts=_stamp(age_s),
        size_bytes=size,
        used_bytes=int(size * used_ratio),
        avail_bytes=avail_bytes,
        used_ratio=used_ratio,
    )


def _alerter(engine, *, now: float = NOW) -> Alerter:
    """A REAL Alerter with every SURFACE stubbed out and a PINNED clock.

    These pins read the rendered body and the persisted row, not the
    room / anomaly / watcher fan-out.
    """

    async def _noop(*_a, **_k):
        return {"ok": True}

    return Alerter(
        engine,
        anomaly_reporter_provider=lambda: None,
        room_message_provider=lambda: None,
        enqueue_message_provider=_noop,
        clock=lambda: now,
    )


def _service(engine, *, job_service=None, now: float = NOW) -> DiskWatchdogService:
    """A composed service with the REAL alerter and a PINNED clock."""
    from daemon.services.disk_watchdog.actuation import Actuator

    cfg = watchdog_config()
    ev = Evaluator(cfg)
    fences = Fences(engine, cfg)
    actuator = Actuator(
        engine,
        cfg,
        evaluator=ev,
        fences=fences,
        job_queue_service_provider=(lambda: job_service),
        agent_exists=lambda _a: True,
        skill_head_guard_required=False,
    )
    svc = DiskWatchdogService(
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
    # The SERVICE's own clock is pinned to the same "now" the alerter
    # renders with (in production both are ``time.time``).
    svc._clock = lambda: now
    return svc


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


def _stub_statvfs(used_ratio: float, avail_bytes: int, *, ts: str):
    """A deterministic statvfs read with a KNOWN stamp (never the live
    host disk)."""
    from daemon.services.disk_watchdog import storage

    size = 100_000_000_000  # 100 GB

    def _stub(mount, *, clock=None):
        return Sample(
            mount=mount,
            ts=ts or storage.now_iso(),
            size_bytes=size,
            used_bytes=int(size * used_ratio),
            avail_bytes=avail_bytes,
            used_ratio=used_ratio,
        )

    return _stub


# ── PIN A — the END-TO-END chain ───────────────────────────────────────


@pytest.mark.asyncio
async def test_pin_a_the_measurement_age_survives_the_whole_chain(engine):
    """THE END-TO-END CHAIN — ONE reading, EVERY hop asserted.

    The sample's ABSOLUTE stamp reaches the verdict, the service's
    reading helper, the service's notice, the rendered body and the
    persisted row.  At no hop is the age dropped, re-derived wrongly, or
    replaced by a bare number.
    """
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())

    # ── HOP 1: the SAMPLE carries the ABSOLUTE stamp (the source) ──
    sample = _sample_at(37.0, RATIO, AVAIL)
    svc.sampler.preload([sample])
    assert sample.ts == _stamp(37.0)

    # ── HOP 2: the EVALUATOR's verdict carries that stamp ──
    verdict = svc.evaluator.evaluate([sample])
    assert verdict.sampled_at == sample.ts
    assert verdict.used_ratio == pytest.approx(RATIO)
    assert verdict.avail_bytes == AVAIL

    # ── HOP 3: the SERVICE's own reading helper hands the stamp on ──
    ratio, avail, sampled_at = svc._current_reading()
    assert ratio == pytest.approx(RATIO)
    assert avail == AVAIL
    assert sampled_at == sample.ts

    # ── HOP 4: the SERVICE's notice carries it to the alerter ──
    await svc._alert_once(
        key=("chain_probe",),
        severity="caution",
        state="firing",
        text="the chain probe",
        used_ratio=ratio,
        avail_bytes=avail,
        sampled_at=sampled_at,
        payload={"probe": True},
        cfg=svc.config,
        room_key="health",
    )
    # AND the service's OWN notice site does the same on its own (the
    # call-site plumbing, not just the helper).
    svc._alert_lane_unknown("lane-x", None, detail="the row is unreadable")
    await _drain(svc)

    rows = _rows(engine)
    assert len(rows) == 2, rows
    for row in rows:
        body = str(row.payload.get("message", ""))

        # ── HOP 5: the ALERTER rendered the age FROM the stamp ──
        assert (
            f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B "
            "(sampled 37s ago)."
        ) in body
        assert _carries_age(body)
        # NO hop substituted a bare number, and the age is never
        # UNKNOWN (the plumbing supplied the reading's stamp).
        assert (
            f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B." not in body
        )
        assert "age unknown" not in body

        # ── HOP 6: the PERSISTED ROW carries the stamp + the marker ──
        assert row.payload.get("sampled_at") == sample.ts
        assert row.payload.get("measurement") == "ok"
        assert row.ratio == pytest.approx(RATIO)
        assert row.avail == AVAIL
        # The row carries the STAMP, never a snapshot age.
        for key in ("age", "age_s", "sample_age_s"):
            assert key not in row.payload


# ── PIN B — a STALE reading says STALE WITH its age ────────────────────


@pytest.mark.asyncio
async def test_pin_b_a_stale_reading_through_the_service_says_stale_with_its_age(
    engine,
):
    """A reading older than the staleness bound renders the STALE marker
    WITH its age — the marker never travels without the age, and the age
    is the RIGHT one (the stamp's, not a re-derived one)."""
    svc = _service(engine)
    svc.bind_loop(asyncio.get_running_loop())
    svc.sampler.preload([_sample_at(4210.0, RATIO, AVAIL)])

    svc._alert_lane_unknown("lane-x", None, detail="the row is unreadable")
    await _drain(svc)

    body = _body_with(engine, "outcome is UNKNOWN")
    assert (
        f"Observed: used_ratio={RATIO:.4f}, avail={AVAIL}B "
        "(STALE — sampled 4210s ago)."
    ) in body
    assert "STALE" in body
    assert "4210s ago" in body
    assert "age unknown" not in body


# ── PIN C — the mints carry the SAMPLE's stamp ─────────────────────────


@pytest.mark.asyncio
async def test_pin_c_the_operator_override_mint_carries_the_samples_stamp(
    engine, monkeypatch
):
    """The operator override is still AUTHORISED, and the MINTED verdict
    carries the FRESH SAMPLE's absolute stamp (the age's source) — never
    a computed age, never None."""
    stamp = _stamp(37.0)
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(RATIO, AVAIL, ts=stamp),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=0)

    minted: list[dict] = []
    verdicts: list[object] = []
    real_mint = svc.evaluator.mint_operator_override

    def _spy(**kwargs):
        minted.append(kwargs)
        verdict = real_mint(**kwargs)
        verdicts.append(verdict)
        return verdict

    svc.evaluator.mint_operator_override = _spy  # type: ignore[method-assign]

    result = await svc.run_now(
        reason="manual request", requester_agent_id="ari", trigger="manual"
    )

    # The mint is still the authoriser (a token was really minted).
    assert result["authorised_by"] == "operator-override"
    assert result["verdict"]["authorised"] is True
    assert result["verdict"]["used_ratio"] == pytest.approx(RATIO)
    assert result["verdict"]["avail_bytes"] == AVAIL
    assert svc.evaluator.live_token_count() >= 1

    # The mint RECEIVED the sample's absolute stamp …
    assert len(minted) == 1, minted
    assert minted[0]["sampled_at"] == stamp
    # … and the MINTED VERDICT carries it (the age's source rides the
    # authorisation, so every downstream notice can say how old the
    # reading is).
    assert len(verdicts) == 1, verdicts
    assert verdicts[0].sampled_at == stamp


@pytest.mark.asyncio
async def test_pin_c2_the_work_due_mint_carries_the_samples_stamp(
    engine, monkeypatch
):
    """The work-due mint is still AUTHORISED, and the MINTED verdict
    carries the FRESH SAMPLE's absolute stamp too."""
    stamp = _stamp(37.0)
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        _stub_statvfs(RATIO, AVAIL, ts=stamp),
    )
    jobs = FakeJobQueueService()
    svc = _service(engine, job_service=jobs)
    _stub_stage_tree_census(svc, count=2)

    minted: list[dict] = []
    verdicts: list[object] = []
    real_mint = svc.evaluator.mint_work_due

    def _spy(**kwargs):
        minted.append(kwargs)
        verdict = real_mint(**kwargs)
        verdicts.append(verdict)
        return verdict

    svc.evaluator.mint_work_due = _spy  # type: ignore[method-assign]

    result = await svc.run_now(
        reason="hourly backstop", requester_agent_id="ari", trigger="timer"
    )

    assert result["effective_mode"] == "timer"
    assert result["authorised_by"] == "work-due"
    assert result["verdict"]["authorised"] is True
    assert result["verdict"]["used_ratio"] == pytest.approx(RATIO)
    assert result["verdict"]["avail_bytes"] == AVAIL

    assert len(minted) == 1, minted
    assert minted[0]["sampled_at"] == stamp
    assert len(verdicts) == 1, verdicts
    assert verdicts[0].sampled_at == stamp
