"""FRESH-INSTALL ACCEPTANCE — the disk cleanup lane on a fresh payload (COMPONENT 3).

THE BINDING INTENT THIS FILE PROVES (Emperor, system-disk-metric-alert)
=======================================================================
    "When any new user installs ensemble, they must have the disk cleanup
     feature already running, no setup. Our system won't surprise users
     with a disk that hit 100% and stopped."

WHAT IS REAL HERE (and what is deliberately simulated)
======================================================
Real, from the landed wave-1/wave-2 code:

  * a REAL ``InstanceManager`` built through the house chat-source harness
    (``tests/integration/chat_source_harness.wire_manager_only`` — a real
    manager + real repositories over a file-backed SQLite engine; the
    heavy async ``initialize()`` lifespan and the graph stack are NOT
    involved, which is the closest hermetic equivalent of a zero-config
    install payload);
  * the REAL boot seeder (``system_schedules.seeder.ensure_all_system_schedules``)
    over the REAL code-owned registry — the row it mints is the row a
    fresh install gets;
  * the REAL sampler thread (``DiskSampler``) doing REAL ``statvfs`` reads
    of a temp mount, REAL persistence into ``disk_watchdog_sample`` and
    REAL published liveness metrics (gauges + the samples counter);
  * the REAL two-sample evaluator, the REAL fences (rule 6 / rule 3), the
    REAL actuator and the REAL ``JobQueueService.enqueue`` — the fire test
    dispatches a genuine ``JobItem`` row;
  * the REAL chokepoints every refusal goes through (``schedule_row_class``,
    ``system_locked_settings``, ``scheduling_service``, the agent tools and
    the REST router), asserted by TYPED reason code (never by prose);
  * the REAL shipped agent payload (``agents/maintenancer`` + its
    ``lane-disk-sweep`` skill) and a REAL graph assembly from it with a
    MOCKED LLM (the daemon's own ``build_instance_graph`` path);
  * the REAL CENTRAL scheduler adapter — built by the production factory
    (``SourceRegistry._create_adapter_from_config``) over the SAME engine and
    driven through its OWN fire entry (``_emit_scheduled_message``, the body
    of the central core's tick), for rule 5's schedule-fire leg: a
    ``schedule_executions`` row + report on the FIRE **and** on the
    nothing-reclaimed CONDITION SKIP.

Simulated (inside temp fixtures only — NO destructive disk action):
  * the *breach reading*: ``disk_watchdog.sampler.statvfs_sample`` is
    monkeypatched to return a fabricated high-usage ``Sample`` for the
    fire/refusal legs (the host is at ~96% and must never be the input to
    a test assertion), and
  * the cleanup itself: nothing is ever deleted. The reclaim "lane" is a
    ``JobItem`` left QUEUED in the temp DB.

HERMETIC DISCIPLINE (binding)
=============================
  * A FAKE ``HOME`` under the pytest temp root, with an escape guard that
    refuses any HOME/mount path not under that root (the 2026-10-12
    precedent — two live installs were deleted by an unfenced HOME-shaped
    fixture; never again).
  * Fresh file-backed SQLite per test; NO live DB, NO DSN, NO subprocess
    census (K4(a) stays in-process), NO live schedule is touched
    (7498f3c0 / da59ccfc are never referenced), NO daemon boot.
  * The env scrub is per-variable in the pack wrapper (never
    ``env -u POSTGRES_*`` — a silent no-op).

Run (scoped — this file only):
    cd <worktree> && PYTHONPATH="$PWD" .venv/bin/python -m pytest \\
        tests/integration/test_fresh_install_disk_watchdog_acceptance.py \\
        -m integration -q -p no:cacheprovider --timeout=180
or via the pack: ``bash tests/packs/fresh_install_disk_watchdog_acceptance.sh``
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlmodel import Session, SQLModel, select

from tests.integration.chat_source_harness import (
    build_chat_source_engine,
    wire_manager_only,
)

pytestmark = pytest.mark.integration

# ── the landed contract (read-only imports — the test asserts AGAINST it) ──
REPO_ROOT = Path(__file__).resolve().parents[2]
AGENTS_DIR = REPO_ROOT / "agents"

SYSTEM_KEY = "disk_watchdog_backstop_v1"
BACKSTOP_LABEL = "disk-watchdog-backstop"
KIND_DISK_CLEANUP = "disk-cleanup"
GAUGE_SUSTAINED = "ensemble_disk_watchdog_sustained_breach"

#: The reclaim agent + the skill the shipped payload must carry (the
#: dispatch table in ``disk_watchdog.actuation.KIND_TARGET_AGENT``).
RECLAIM_AGENT = "maintenancer"
RECLAIM_SKILL = "lane-disk-sweep"

#: The 19-code refusal vocabulary is closed — spot-check the codes this
#: file drives (the full roster lives in ``schedule_row_class``).
CODE_CANCEL = "SYSTEM_SCHEDULE_CANCEL"
CODE_STOP = "SYSTEM_SCHEDULE_STOP"
CODE_UPDATE = "SYSTEM_SCHEDULE_UPDATE"
CODE_CONDITION_EDIT = "SYSTEM_SCHEDULE_CONDITION_EDIT"
CODE_RUN_NOW_LANE_IN_FLIGHT = "SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT"
CODE_SETTING_READ_ONLY = "SYSTEM_SETTING_READ_ONLY"


# ===========================================================================
# Hermetic fences — fake HOME + path escape guard
# ===========================================================================


def _assert_inside(path: str | os.PathLike[str], root: Path) -> Path:
    """REFUSE any path outside ``root`` (the HOME-shaped escape guard).

    A HOME-shaped fixture that resolves outside the pytest temp root is
    exactly the 2026-10-12 incident shape (two live installs deleted).
    This guard makes that impossible by construction: nothing this file
    points at, and nothing it hands to production code as HOME or as the
    sampled mount, may live outside the test's own temp root.
    """
    resolved = Path(path).resolve()
    root_resolved = root.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise AssertionError(
            f"HERMETIC ESCAPE REFUSED: {resolved} is outside the test root "
            f"{root_resolved} — a HOME/mount-shaped path must never reach "
            "the live filesystem"
        )
    real_home = Path(os.path.expanduser("~")).resolve()
    if resolved == real_home:
        raise AssertionError(
            f"HERMETIC ESCAPE REFUSED: {resolved} is the REAL home directory"
        )
    return resolved


@pytest.fixture()
def fake_home(tmp_path, monkeypatch) -> Path:
    """A fake HOME under the test root + the escape guard applied."""
    home = tmp_path / "fake-home"
    home.mkdir()
    fenced = _assert_inside(home, tmp_path)
    monkeypatch.setenv("HOME", str(fenced))
    # The operator override would turn EVERY refusal into an allow — the
    # negative controls are meaningless if it is armed.
    monkeypatch.delenv("ENSEMBLE_SYSTEM_OWNED_WRITE_OVERRIDE", raising=False)
    # The dispatch dry-run would suppress the enqueue the fire test asserts.
    monkeypatch.delenv("ENSEMBLE_DISK_WATCHDOG_DRY_RUN", raising=False)
    monkeypatch.setenv("ENSEMBLE_AUTH_ENABLED", "false")
    return fenced


def _create_all(engine) -> None:
    """Create every table this harness touches on the fresh SQLite file.

    ``build_chat_source_engine`` already creates the core model tables; the
    scheduler + watchdog + app_settings models are imported here so
    ``SQLModel.metadata`` knows them before ``create_all`` runs.
    """
    import daemon.models.app_settings  # noqa: F401
    import daemon.models.disk_watchdog  # noqa: F401
    import daemon.repositories.source.models  # noqa: F401

    SQLModel.metadata.create_all(engine)


@pytest.fixture()
def env(tmp_path, fake_home):
    """A fresh payload: file-backed SQLite + a REAL InstanceManager."""
    engine = build_chat_source_engine(str(tmp_path / "fresh-install.db"))
    _create_all(engine)
    with wire_manager_only(engine) as manager:
        assert manager._source_repository is not None
        yield SimpleNamespace(
            engine=engine,
            manager=manager,
            repo=manager._source_repository,
            tmp=tmp_path,
            home=fake_home,
        )


# ===========================================================================
# Small helpers
# ===========================================================================


async def _await_until(predicate, *, timeout: float = 15.0, interval: float = 0.02) -> bool:
    """Async wait (never block the loop — the sampler's hand-off needs it)."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return bool(predicate())


async def _seed_system_rows(manager):
    """Run the REAL boot seeder (the fresh-install path)."""
    from daemon.services.system_schedules.seeder import ensure_all_system_schedules

    return await ensure_all_system_schedules(manager, start=False)


def _wire_job_stack(engine, manager):
    """Surgically wire the REAL job stack (mirrors
    ``tests/integration/test_scheduled_tasks_e2e._wire_job_stack``).

    ``wire_manager_only`` skips ``initialize()``, so the durable enqueue
    path would crash on ``manager._job_queue_service is None``. This is
    the production wiring ORDER (repos → lock manager → service →
    set_event_loop → set_job_queue_service), not a stub.
    """
    from daemon.repositories import create_job_queue_repository, create_job_repository
    from daemon.repositories.job_queue.lock_repository import LockRepository
    from daemon.services.job_lock_manager import JobLockManager
    from daemon.services.job_queue_mgmt_service import JobQueueMgmtService
    from daemon.services.job_queue_service import JobQueueService

    job_repo = create_job_repository(engine=engine, create_tables=True)
    queue_repo = create_job_queue_repository(engine=engine, create_tables=True)
    lock_repo = LockRepository(engine=engine)
    service = JobQueueService(
        repository=job_repo,
        lock_manager=JobLockManager(lock_repo=lock_repo),
        queue_repo=queue_repo,
        instance_manager=manager,
    )
    service.set_event_loop(asyncio.get_running_loop())
    manager.set_job_queue_service(service)

    mgmt = JobQueueMgmtService(
        queue_repo=queue_repo,
        job_repo=job_repo,
        task_repo=getattr(manager, "_task_repo", None),
    )
    # The watchdog's queue-paused probe resolves the DEFAULT project through
    # the manager's project repository — a missing row makes it RAISE and the
    # actuator then (correctly) treats the queue as PAUSED.
    system_project_id = manager._project_repository.ensure_system_default_project()
    return job_repo, mgmt, system_project_id


async def _provision_queues(mgmt, system_project_id):
    await mgmt.auto_provision_system_queues(system_project_id)


def _watchdog_service(env, *, mount: Path, cap_ratio: float, caution_bytes: int,
                      relay_ratio: float, interval_s: float = 0.02):
    """Build the REAL composed watchdog service (no arm(), no backstop start).

    ``ensure_backstop=False``: the backstop ROW is the seeder's job in this
    file (already asserted), so the service is the pure mechanism here.
    The sampler's on_sample/on_tick hooks are forwarded to the service
    instance (built after the sampler — hence the holder).
    """
    from daemon.services.disk_watchdog.config import WatchdogConfig
    from daemon.services.disk_watchdog.sampler import DiskSampler
    from daemon.services.disk_watchdog.service import DiskWatchdogService

    fenced_mount = _assert_inside(mount, env.tmp)
    cfg = WatchdogConfig(
        mount=str(fenced_mount),
        cap_ratio=cap_ratio,
        caution_bytes=caution_bytes,
        relay_ratio=relay_ratio,
        sample_interval_s=1,
        sustain_s=0,
        valid=True,
    )
    holder: dict = {}
    sampler = DiskSampler(
        engine=env.engine,
        mount=str(fenced_mount),
        interval_s=interval_s,
        on_sample=lambda sample: holder["svc"]._on_sample(sample),
        on_tick=lambda sample: holder["svc"]._on_tick_health(sample),
    )
    svc = DiskWatchdogService(
        manager=env.manager,
        engine=env.engine,
        config=cfg,
        sampler=sampler,
        ensure_backstop=False,
        skill_head_guard_required=False,
    )
    holder["svc"] = svc
    return svc


def _breach_sample(mount: str, *, used_ratio: float = 0.97, avail_bytes: int = 1024):
    """A fabricated HIGH-USAGE sample (the injected reading)."""
    from daemon.services.disk_watchdog.sampler import Sample
    from daemon.services.disk_watchdog.storage import now_iso

    size = 1_000_000_000
    return Sample(
        mount=mount,
        ts=now_iso(),
        size_bytes=size,
        used_bytes=int(size * used_ratio),
        avail_bytes=avail_bytes,
        used_ratio=used_ratio,
    )


def _disk_jobitems(job_repo) -> list:
    """JobItems the watchdog dispatched (``source='disk_watchdog'``)."""
    jobs, _total = job_repo.list(job_types=["task"], limit=200)
    return [job for job in jobs if job.source == "disk_watchdog"]


def _message_jobs(job_repo) -> list:
    """Message-type JobItems (the scheduler's delivery shape)."""
    jobs, _total = job_repo.list(job_types=["message"], limit=200)
    return list(jobs)


def _exec_rows(engine, schedule_id: str) -> list:
    """The ``schedule_executions`` LEDGER rows for ONE schedule (rule 5)."""
    from daemon.repositories.source.models import ScheduleExecution

    with Session(engine) as session:
        return list(
            session.exec(
                select(ScheduleExecution)
                .where(ScheduleExecution.schedule_id == schedule_id)
                .order_by(ScheduleExecution.triggered_at)
            )
        )


def _seed_instance(engine, instance_id: str, agent_id: str, project_id: str) -> None:
    """One live Instance row (the fire's new-instance dispatch target)."""
    from daemon.repositories.instance.models import Instance

    with Session(engine) as session:
        session.add(
            Instance(
                instance_id=instance_id,
                agent_id=agent_id,
                agent_dir=f"/agents/{agent_id}",
                status="running",
                project_id=project_id,
            )
        )
        session.commit()


async def _build_central_scheduler_adapter(env, row):
    """Build the scheduler adapter the CENTRAL core builds.

    ``SourceRegistry._create_adapter_from_config`` is the SAME construction
    the central core uses (``daemon/sources/registry.py:786``) — it injects
    the real source repo, instance repo, manager and job service. The node
    then drives the adapter's OWN fire entry
    (``_emit_scheduled_message``, the body of the core's tick at
    ``daemon/sources/adapters/scheduler.py:1054``), so NO daemon boot and NO
    live DB are involved.
    """
    adapter = await env.manager.source_registry._create_adapter_from_config(row)
    assert adapter is not None, "the production factory refused the seeded row"
    assert adapter.source_id == row.source_id
    # ``start()`` is the ONLY place the execution semaphore is minted
    # (scheduler.py:826-828). This node simulates the TICK, not the loop, so
    # it mirrors that ONE line rather than starting a polling loop (a live
    # loop could fire on its own cadence and blur the evidence).
    adapter._execution_semaphore = asyncio.Semaphore(adapter._max_concurrent)
    return adapter



def _final_nonempty_line(text: str) -> str:
    lines = [line for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _alert_rows(engine) -> list:
    from daemon.models.disk_watchdog import DiskWatchdogAlert

    with Session(engine) as session:
        return list(
            session.exec(
                select(DiskWatchdogAlert).order_by(DiskWatchdogAlert.id.desc())
            )
        )


def _sample_rows(engine, mount: str) -> list:
    from daemon.models.disk_watchdog import DiskWatchdogSample

    with Session(engine) as session:
        return list(
            session.exec(
                select(DiskWatchdogSample).where(DiskWatchdogSample.mount == mount)
            )
        )


def _registered_metric_names() -> set[str]:
    from daemon import checkpoint_metrics as cm

    return {metric.name for metric in cm.registered_metrics()}


# ===========================================================================
# (i) SEEDING + SAMPLING on a fresh payload
# ===========================================================================


async def test_i_fresh_payload_seeds_the_system_row_and_samples(env):
    """A fresh payload gets the protected row, and the watchdog really samples.

    Asserts BOTH halves of "no setup":
      * the ROW exists (present, enabled, autostart, owner=system, bound to
        NO instance, carrying the registry's exact condition), and
      * the SAMPLER actually runs: ≥ N real samples land in the ledger, the
        counter increments, and the whole liveness roster is REGISTERED
        (queryable from boot — not only after the first publish).
    """
    from daemon.services.disk_watchdog import liveness
    from daemon.services.system_schedules.registry import DISK_WATCHDOG_BACKSTOP
    from daemon.services.schedule_row_class import is_system_row, owner_class

    outcomes = await _seed_system_rows(env.manager)
    assert set(outcomes) == {SYSTEM_KEY}, outcomes
    outcome = outcomes[SYSTEM_KEY]
    assert outcome.ok, outcome.as_log()
    assert outcome.action == "minted"
    assert outcome.context == "mint"

    row = env.repo.get_source_config(outcome.source_id)
    assert row is not None
    assert row.name == BACKSTOP_LABEL
    assert row.source_type == "scheduler"
    assert row.enabled is True
    assert row.autostart is True
    assert row.status == "starting", "the boot filter must be able to start it"
    assert row.system_owned is True, "the PROTECTION FLAG must be written"
    assert is_system_row(row) is True
    assert owner_class(row) == "system"
    # The identity is the config key (never the human label).
    assert row.config["system_key"] == SYSTEM_KEY
    # The condition is the registry's — the metric the sampler publishes.
    assert row.config["condition"] == dict(DISK_WATCHDOG_BACKSTOP.condition)
    assert row.config["condition"]["metric"] == GAUGE_SUSTAINED

    # NO instance binding: the C1 self-alarm key shape is absent.
    from daemon.repositories.source.models import InstanceMapping

    with Session(env.engine) as session:
        bindings = list(
            session.exec(
                select(InstanceMapping).where(
                    InstanceMapping.source_id == row.source_id
                )
            )
        )
    assert bindings == [], f"a system row must carry NO instance binding: {bindings}"

    # ── the sampling half ────────────────────────────────────────────────
    mount = env.tmp / "mount"
    mount.mkdir()
    svc = _watchdog_service(
        env,
        mount=mount,
        # A cap the real host can never cross: this leg measures SAMPLING,
        # not firing (the fire leg below injects its own reading).
        cap_ratio=0.999,
        caution_bytes=0,
        relay_ratio=0.9999,
    )
    liveness.register_metrics()
    counters = liveness.register_counters()
    gauges = liveness.register_gauges()
    before = counters[liveness.COUNTER_SAMPLES].get()

    svc.sampler.start()
    try:
        arrived = await _await_until(
            lambda: (counters[liveness.COUNTER_SAMPLES].get() or 0) - (before or 0) >= 5,
            timeout=15.0,
        )
    finally:
        # NEVER block the event loop on the bounded join: a tick may be
        # mid-hand-off (the sampler thread WAITS on the loop's follow-
        # through), so a sync stop() here would deadlock the loop for the
        # whole 5 s join and strand the hand-off.
        await asyncio.to_thread(svc.sampler.stop)

    assert svc.sampler.tick_count >= 5, svc.sampler.tick_count
    assert arrived, (
        "the sampler produced < 5 samples inside the window — "
        f"tick_count={svc.sampler.tick_count} last_error={svc.sampler.last_error!r}"
    )
    assert not svc.sampler.last_error, svc.sampler.last_error

    # REAL samples persisted to the ledger for THIS mount.
    rows = _sample_rows(env.engine, str(_assert_inside(mount, env.tmp)))
    assert len(rows) >= 5, f"expected >= 5 persisted samples, got {len(rows)}"
    assert all(0.0 <= r.used_ratio <= 1.0 for r in rows)

    # The liveness surface is REGISTERED (boot-queryable) and PUBLISHED.
    registered = _registered_metric_names()
    for name in liveness.METRIC_ROSTER:
        assert name in registered, f"{name} must be registered from boot"
    assert gauges[liveness.GAUGE_UP].get() == 1.0, "a sampling watchdog publishes up=1"
    assert gauges[liveness.GAUGE_LAST_AGE].get() is not None
    assert counters[liveness.COUNTER_SAMPLES].get() >= 5


# ===========================================================================
# (ii) THE FIRE — breach → evaluator authorises → dispatch → rows recorded
# ===========================================================================


async def test_ii_sustained_breach_authorises_and_dispatches_a_reclaim_lane(
    env, monkeypatch
):
    """The whole chain, end to end, on the fresh payload.

    injected reading → sampler tick → two-sample evaluator (the ONLY
    authoriser) mints a capability token → fences clear → the actuator
    enqueues a REAL JobItem carrying the typed ``kind=`` token → the
    rule-6 anchor and the rule-5 alert row are recorded.
    """
    from daemon.services import schedule_condition
    from daemon.services.disk_watchdog import service as watchdog_service_mod
    from daemon.services.disk_watchdog import storage

    job_repo, mgmt, system_project_id = _wire_job_stack(env.engine, env.manager)
    await _provision_queues(mgmt, system_project_id)

    outcomes = await _seed_system_rows(env.manager)
    row = env.repo.get_source_config(outcomes[SYSTEM_KEY].source_id)
    assert row is not None

    mount = env.tmp / "mount"
    mount.mkdir()
    fenced_mount = str(_assert_inside(mount, env.tmp))

    # ── THE INJECTED READING (the only simulated input) ──────────────────
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        lambda mnt, clock=None: _breach_sample(fenced_mount),
    )

    svc = _watchdog_service(
        env,
        mount=mount,
        cap_ratio=0.90,
        caution_bytes=0,
        relay_ratio=0.95,
        interval_s=0.02,
    )
    svc.bind_loop(asyncio.get_running_loop())
    svc.sampler.start()
    population = f"host:{fenced_mount}"
    try:
        fired = await _await_until(
            lambda: len(_disk_jobitems(job_repo)) > 0, timeout=20.0
        )
        assert fired, (
            "no reclaim lane was dispatched on a sustained breach — "
            f"verdict={svc.evaluator.last_verdict!r} "
            f"sampler_error={svc.sampler.last_error!r}"
        )
        # The reservation is written with an EMPTY lane_ref BEFORE the
        # enqueue await (the C1 bar); the settle STAMPS the real job id
        # after the enqueue returns. Wait for the settled end-state — the
        # job row alone is not the settled dispatch.
        settled = await _await_until(
            lambda: (anchor := storage.latest_anchor(env.engine, population))
            is not None
            and bool(anchor.lane_ref),
            timeout=20.0,
        )
        assert settled, (
            "the rule-6 reservation was never STAMPED with the landed lane — "
            f"anchor={storage.latest_anchor(env.engine, population)!r}"
        )
    finally:
        # Same discipline as (i): join the sampler OFF the event loop so a
        # mid-flight hand-off can finish (a sync stop() would block the very
        # loop the handed follow-through needs).
        await asyncio.to_thread(svc.sampler.stop)

    # ── the dispatched job (the execution row) ──────────────────────────
    items = _disk_jobitems(job_repo)
    assert len(items) == 1, f"exactly ONE lane per population window, got {len(items)}"
    item = items[0]
    assert item.agent_id == RECLAIM_AGENT
    assert item.source == "disk_watchdog"
    # THE TYPED TOKEN: the final non-empty line of the commission.
    assert _final_nonempty_line(item.message) == f"kind={KIND_DISK_CLEANUP}"
    metadata = item.job_metadata or {}
    assert metadata["disk_watchdog"]["kind"] == KIND_DISK_CLEANUP
    assert metadata["disk_watchdog"]["population"] == f"host:{fenced_mount}"

    # ── the rule-6 anchor (the window reservation, stamped with the lane) ──
    anchor = storage.latest_anchor(env.engine, population)
    assert anchor is not None, "a dispatched lane must leave a rule-6 anchor"
    assert anchor.kind == KIND_DISK_CLEANUP
    assert anchor.lane_ref == item.job_id, "the anchor is STAMPED with the real job id"

    # ── the report (rule 5 — report, never silence) ─────────────────────
    alerts = _alert_rows(env.engine)
    assert alerts, "a dispatched lane MUST leave an alert row (rule 5)"
    dispatched = [
        a for a in alerts if "DISPATCHED" in (a.payload or {}).get("message", "")
    ]
    assert dispatched, [a.payload for a in alerts]
    reported = dispatched[0].payload
    assert reported["kind"] == KIND_DISK_CLEANUP
    assert reported["lane_ref"] == item.job_id
    assert reported["agent"] == RECLAIM_AGENT

    # ── the CONDITION on the SEEDED row fires off the published gauge ────
    # (the backstop schedule's own gate: a metric condition over the gauge
    # the sampler/evaluator published — read through the production reader).
    condition = schedule_condition.parse_condition(row.config["condition"])
    decision = schedule_condition.evaluate(condition, freshness_s=600.0)
    assert decision.decision == "fire", (
        f"the seeded backstop condition did not fire: {decision.detail}"
    )
    assert decision.observed == 1.0
    assert decision.reason == "comparison_true"


# ===========================================================================
# (iii) IT CAN ACTUALLY RUN FROM A FRESH PAYLOAD
# ===========================================================================


def test_iii_the_reclaim_agent_and_its_skill_are_in_the_shipped_payload(
    fake_home, monkeypatch, tmp_path
):
    """Tree/manifest-level proof + a REAL graph assembly with a MOCKED LLM.

    Three layers, each stronger than the last:
      1. the SHIPPED payload: ``agents/maintenancer`` (meta.json) and its
         ``lane-disk-sweep`` skill template exist in the tree, and the
         skill-set declares exactly the version the template carries;
      2. the discovered REGISTRY (the set the job processor resolves
         through) knows the agent and the skill;
      3. the daemon's OWN graph builder assembles a runnable graph from
         that payload (system prompt composed by the real loader) with a
         mocked LLM — the payload is not merely present, it LOADS.
    """
    import yaml

    from daemon.registry import AgentRegistry

    agent_dir = AGENTS_DIR / RECLAIM_AGENT
    assert agent_dir.is_dir(), f"the shipped payload is missing {agent_dir}"
    meta = json.loads((agent_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["id"] == RECLAIM_AGENT
    assert meta.get("skill_injection") is True

    skill_set = yaml.safe_load(
        (agent_dir / "skill-set.yaml").read_text(encoding="utf-8")
    )
    declared = {
        entry["name"]: entry for entry in (skill_set.get("skills") or [])
    }
    assert RECLAIM_SKILL in declared, sorted(declared)
    skill_row = declared[RECLAIM_SKILL]
    template = agent_dir / "skills-template" / f"{RECLAIM_SKILL}.md"
    assert template.is_file(), f"the skill template is missing: {template}"
    body = template.read_text(encoding="utf-8")
    assert body.startswith("---")
    assert f"version: {skill_row['version']}" in body.split("---")[1]

    # ── the discovered registry (what the daemon resolves at dispatch) ──
    registry = AgentRegistry(AGENTS_DIR)
    registry.discover()
    assert registry.get(RECLAIM_AGENT) is not None
    # NOTE (measured, do NOT "fix" by asserting otherwise): ``find_skill``
    # indexes ONLY the innate registry + the legacy per-agent
    # ``skills/<name>/skill.md`` layout. A DYNAMIC-skill body lives in
    # ``skills-template/<name>.md`` and is resolved by the seed service —
    # so ``find_skill`` is the WRONG probe here (it returns [] by design).
    # The production seed path IS driven, immediately below.

    # ── the skill LOADS: the production seed service writes it ──────────
    from daemon.repositories.skill.skill_bank_repository import (
        SkillBankRepository,
    )
    from daemon.services.skill_seed_service import SkillSeedService

    import daemon.repositories.skill.models  # noqa: F401  (skill_bank table)

    skill_engine = build_chat_source_engine(str(tmp_path / "skills.db"))
    SQLModel.metadata.create_all(skill_engine)
    bank = SkillBankRepository(skill_engine)
    summary = SkillSeedService(bank, AGENTS_DIR).seed_agent(
        RECLAIM_AGENT, agent_dir, agent_dir / "skill-set.yaml"
    )
    assert summary["errors"] == 0, summary
    banked = bank.get_by_name_and_agent(RECLAIM_SKILL, RECLAIM_AGENT)
    assert banked is not None, f"{RECLAIM_SKILL} did not seed into skill_bank"
    assert banked.template_version == skill_row["version"]
    assert "REGISTRATION FENCE" in (banked.content or ""), (
        "the seeded body is not the SHIPPED skill body"
    )

    # ── the payload LOADS: real loader + real build_instance_graph ──────
    # Real graph construction needs the REAL langgraph (the repo conftest
    # injects mock modules) — the house pattern is the evict/restore pair
    # (tests/helpers/checkpoint_prune_pg, mirroring
    # tests/integration/test_long_tool_nudge_graph_smoke.py).
    import importlib
    import sys
    from unittest.mock import MagicMock, patch

    from tests.helpers.checkpoint_prune_pg import (
        evict_langgraph_mocks,
        restore_langgraph_mocks,
    )

    from daemon.loader import compose_system_prompt, load_agent_prompts

    prompts = load_agent_prompts(agent_dir)
    system_prompt = compose_system_prompt(prompts)
    assert system_prompt.strip(), "the shipped payload composes an EMPTY prompt"
    assert "Maintenancer" in system_prompt

    saved_lg = evict_langgraph_mocks()
    saved_graph = sys.modules.pop("daemon.graph", None)
    try:
        graph_mod = importlib.import_module("daemon.graph")
        from langgraph.checkpoint.memory import MemorySaver

        mock_llm = MagicMock(name="mock-llm")
        mock_llm.bind_tools.return_value = MagicMock(name="mock-llm-with-tools")
        with patch.object(graph_mod, "ThinkingChatOpenAI", return_value=mock_llm):
            graph = graph_mod.build_instance_graph(
                tools=[],
                checkpointer=MemorySaver(),
                llm_config={"model": "gpt-4o", "api_key": "test"},
                system_prompt=system_prompt,
                manager=None,
                user_language="Auto",
                language_check_enabled=False,
            )
        nodes = set(graph.get_graph().nodes)
    finally:
        sys.modules.pop("daemon.graph", None)
        if saved_graph is not None:
            sys.modules["daemon.graph"] = saved_graph
        restore_langgraph_mocks(saved_lg)

    assert "agent" in nodes, sorted(nodes)
    assert "tools" in nodes, sorted(nodes)


# ===========================================================================
# (iv) NEGATIVE CONTROLS — every mutation REFUSED with the TYPED code
# ===========================================================================


async def _seeded_row(env):
    outcomes = await _seed_system_rows(env.manager)
    row = env.repo.get_source_config(outcomes[SYSTEM_KEY].source_id)
    assert row is not None and row.system_owned is True
    return row



async def _create_agent_row(env, label: str) -> str:
    """Mint an AGENT-class schedule row (no stored system_key) for B1."""
    created = await env.manager.scheduling_service.create_schedule(
        {
            "label": label,
            "agent": "ari",
            "message": "ordinary agent fire",
            "when": "2030-01-15T09:00:00+00:00",
            "timezone": "UTC",
            "recurrence": "once",
            "priority": 5,
            "instance_mode": "new_instance",
        },
        caller_instance_id="integration-test",
        caller_agent_id="tester",
    )
    return created.source_id


def _scheduling_tools(env):
    from daemon.tools.scheduling import create_scheduling_tools

    tools = create_scheduling_tools(
        env.manager.scheduling_service,
        source_repo=env.repo,
        current_instance_id="inst-fresh-install",
        agent_id="worker",
    )
    return {tool.name: tool for tool in tools}


async def test_iv_agent_cancel_is_refused_typed(env):
    """`task_schedule_cancel` (source_id AND label) refuses, typed."""
    from daemon.services.schedule_row_class import REFUSAL_CODES

    row = await _seeded_row(env)
    tools = _scheduling_tools(env)
    cancel = tools["task_schedule_cancel"]

    by_id = await cancel.coroutine(source_id=row.source_id)
    assert isinstance(by_id, str) and by_id.startswith("ERROR:"), by_id
    assert CODE_CANCEL in by_id, by_id
    assert CODE_CANCEL in REFUSAL_CODES

    by_label = await cancel.coroutine(label=BACKSTOP_LABEL)
    assert isinstance(by_label, str) and by_label.startswith("ERROR:"), by_label
    assert CODE_CANCEL in by_label, by_label

    still = env.repo.get_source_config(row.source_id)
    assert still is not None and still.system_owned is True
    assert still.status != "cancelled"


async def test_iv_one_call_cancel_shape_cannot_kill_the_lane(env):
    """The 2026-12-13 ONE-CALL CANCEL shape: ONE call, label-only, no
    confirmation, no second call — and the protected lane survives it."""
    row = await _seeded_row(env)
    tools = _scheduling_tools(env)

    # EXACTLY the reconstructed shape: ONE call, resolved by the label.
    result = await tools["task_schedule_cancel"].coroutine(label=BACKSTOP_LABEL)
    assert isinstance(result, str) and result.startswith("ERROR:"), result
    assert CODE_CANCEL in result
    assert "SYSTEM-OWNED" in result  # loud, not a silent no-op

    still = env.repo.get_source_config(row.source_id)
    assert still is not None
    assert still.status != "cancelled"
    assert still.enabled is True and still.autostart is True
    assert still.system_owned is True


async def test_iv_update_message_and_when_are_refused_typed(env):
    """The update surface (message / when) is a mutation — refused, typed."""
    row = await _seeded_row(env)
    tools = _scheduling_tools(env)
    update = tools["task_schedule_update"]

    by_message = await update.coroutine(source_id=row.source_id, message="pwned")
    assert isinstance(by_message, str) and by_message.startswith("ERROR:"), by_message
    assert CODE_UPDATE in by_message, by_message

    by_when = await update.coroutine(source_id=row.source_id, when="23:59")
    assert isinstance(by_when, str) and by_when.startswith("ERROR:"), by_when
    assert CODE_UPDATE in by_when, by_when

    still = env.repo.get_source_config(row.source_id)
    assert (still.config or {}).get("message") == row.config["message"]


def test_iv_stop_and_condition_edit_are_refused_typed_over_rest(env):
    """The REST route's guards: POST /stop and a PUT carrying `condition`.

    Both are driven through the REAL router on a minimal app (the router
    only needs ``request.app.state.manager``), so the assertions are on the
    wire envelope the frontend parses: 403 + the TYPED ``code``.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from daemon.routers import schedules as schedules_router

    async def _seed():
        return await _seeded_row(env)

    row = asyncio.run(_seed())

    app = FastAPI()
    app.include_router(schedules_router.router, prefix="/api")
    app.state.manager = env.manager
    client = TestClient(app)

    stop = client.post(f"/api/schedules/{row.source_id}/stop")
    assert stop.status_code == 403, stop.text
    assert stop.json()["detail"]["code"] == CODE_STOP, stop.text
    assert stop.json()["detail"]["verb"] == "stop"

    put_condition = client.put(
        f"/api/schedules/{row.source_id}",
        json={"config": {"condition": None}},
    )
    assert put_condition.status_code == 403, put_condition.text
    assert put_condition.json()["detail"]["code"] == CODE_CONDITION_EDIT
    assert put_condition.json()["detail"]["verb"] == "condition-edit"

    put_update = client.put(
        f"/api/schedules/{row.source_id}",
        json={"config": {"message": "pwned"}},
    )
    assert put_update.status_code == 403, put_update.text
    assert put_update.json()["detail"]["code"] == CODE_UPDATE

    # The REST operator path for a system row's trigger is NOT permitted
    # (the fence path is owner-only) — 403, typed.
    trigger = client.post(f"/api/schedules/{row.source_id}/trigger")
    assert trigger.status_code == 403, trigger.text
    assert (
        trigger.json()["detail"]["code"]
        == "SYSTEM_SCHEDULE_RUN_NOW_NOT_PERMITTED"
    )

    still = env.repo.get_source_config(row.source_id)
    assert still is not None and still.system_owned is True
    assert (still.config or {}).get("condition") == row.config["condition"]


def test_iv_settings_set_on_a_threshold_key_is_refused_typed(env, monkeypatch):
    """`settings_set` on a locked threshold key: `SYSTEM_SETTING_READ_ONLY`.

    Driven through the REAL agent tool with a REAL ``SettingsService``
    wired into the router DI global the tools read at call time — the exact
    front door an agent holds.
    """
    from daemon.routers import settings as settings_router
    from daemon.services.settings_service import SettingsService
    from daemon.services.system_locked_settings import SYSTEM_LOCKED_KEYS
    from daemon.tools.settings_tools import create_settings_tools

    service = SettingsService(engine=env.engine)
    monkeypatch.setattr(settings_router, "_settings_service", service)

    tools = {tool.name: tool for tool in create_settings_tools(None, "inst-fresh")}
    for key in sorted(SYSTEM_LOCKED_KEYS):
        result = tools["settings_set"].invoke({"key": key, "value": 0.99})
        assert isinstance(result, str) and result.startswith("ERROR:"), result
        assert CODE_SETTING_READ_ONLY in result, (key, result)
    assert service.get_overrides() == {}, "a refused write must persist NOTHING"

    # The read indicator tells the caller BEFORE it tries.
    listed = json.loads(tools["settings_get"].invoke({"key": "limits.disk_watchdog_cap_ratio"}))
    assert listed["locked"] is True and listed["writable"] is False


async def test_iv_run_now_while_a_lane_is_in_flight_is_refused_typed(env, monkeypatch):
    """Run-now CANNOT bypass the fences: a live same-kind lane bars it.

    The caller IS the permitted agent (``ari``) — so the refusal is the
    FENCE (not the caller gate): rule 3's in-flight census sees a live
    ``kind=disk-cleanup`` lane and the typed code is
    ``SYSTEM_SCHEDULE_RUN_NOW_LANE_IN_FLIGHT``.
    """
    from daemon.services.disk_watchdog import get_disk_watchdog, set_disk_watchdog
    from daemon.services.schedule_row_class import SystemScheduleRefused

    job_repo, mgmt, system_project_id = _wire_job_stack(env.engine, env.manager)
    await _provision_queues(mgmt, system_project_id)
    row = await _seeded_row(env)

    mount = env.tmp / "mount"
    mount.mkdir()
    fenced_mount = str(_assert_inside(mount, env.tmp))
    monkeypatch.setattr(
        "daemon.services.disk_watchdog.sampler.statvfs_sample",
        lambda mnt, clock=None: _breach_sample(fenced_mount),
    )
    # A sustained ring (two-sample rule met) so the manual run DOES reach
    # the fences instead of stopping at "not authorised".
    svc = _watchdog_service(
        env, mount=mount, cap_ratio=0.90, caution_bytes=0, relay_ratio=0.95
    )
    svc.sampler.preload([_breach_sample(fenced_mount), _breach_sample(fenced_mount)])

    # A LIVE same-kind lane (QUEUED, never processed) — the in-flight census.
    live = await env.manager._job_queue_service.enqueue(
        agent_id=RECLAIM_AGENT,
        message=f"DISK RECLAIM LANE — {KIND_DISK_CLEANUP}\nkind={KIND_DISK_CLEANUP}",
        source="disk_watchdog",
        priority=2,
        job_type="task",
    )
    assert live.job_id

    set_disk_watchdog(svc)
    try:
        assert get_disk_watchdog() is svc
        with pytest.raises(SystemScheduleRefused) as excinfo:
            await env.manager.scheduling_service.run_schedule_now(
                row.source_id,
                caller_instance_id="inst-fresh-install",
                caller_agent_id="ari",
                reason="fresh-install acceptance (run-now fence)",
            )
    finally:
        set_disk_watchdog(None)

    assert excinfo.value.code == CODE_RUN_NOW_LANE_IN_FLIGHT, excinfo.value
    assert excinfo.value.verb == "run-now"
    assert str(excinfo.value).startswith(f"REFUSED [{CODE_RUN_NOW_LANE_IN_FLIGHT}]")

    # NOTHING was dispatched by the refused run (the only lane is the one
    # the test seeded).
    assert len(_disk_jobitems(job_repo)) == 1


async def test_iv_gc_and_retention_leave_the_system_row_untouched(env):
    """GC / supersession release SKIPS a system row (a decided non-release).

    Three REAL paths, each of which "cancels armed schedules bound to a
    superseded instance" at base:
      * R5  — ``supersession_release.release_handle('schedule_configs')``
        (the disarm);
      * R13 — ``release_handle('schedule_executions')`` (the carrier reset);
      * the legacy wrapper — ``scheduling_service.release_schedules_for_supersede``.
    All three must record the SKIP and leave the protected row armed.
    """
    from daemon.services import supersession_release as supersession

    row = await _seeded_row(env)
    predecessor = f"inst-superseded-{uuid.uuid4().hex[:10]}"

    # The C1 self-alarm binding (source_id, source_id) that makes this row
    # an ARM of the predecessor — the shape every release path scans.
    env.repo.create_instance_mapping(
        source_id=row.source_id,
        external_user_id=row.source_id,
        agent_instance_id=predecessor,
        agent_id="worker",
        agent_dir="./agents/worker",
        metadata={
            "bound_to_caller": True,
            "caller_instance_id": predecessor,
        },
    )
    # A DEFERRED execution row of the predecessor (R13's bulk UPDATE target,
    # and proof that the row's OWN deferral carrier is what is protected).
    before_status = env.repo.get_source_config(row.source_id).status

    disarm = await supersession.release_handle(
        "schedule_configs", predecessor, env.engine
    )
    carrier = await supersession.release_handle(
        "schedule_executions", predecessor, env.engine
    )
    legacy = await env.manager.scheduling_service.release_schedules_for_supersede(
        predecessor
    )

    for outcomes, noun in ((disarm, "R5/disarm"), (carrier, "R13/carrier")):
        skipped = [
            outcome
            for outcome in outcomes
            if outcome.status == supersession.RECEIPT_SKIPPED_PROTECTED
        ]
        assert skipped, f"{noun} did not record a protected skip: {outcomes}"
        assert any(row.source_id in outcome.note for outcome in skipped), outcomes
        assert not [
            outcome
            for outcome in outcomes
            if outcome.status == supersession.RECEIPT_RELEASED
            and outcome.count
        ], f"{noun} RELEASED something it must not: {outcomes}"

    assert legacy["skipped_protected"], legacy
    assert legacy["skipped_protected"][0]["source_id"] == row.source_id
    assert legacy["released"] == [], legacy
    assert legacy["released_ids"] == [], legacy

    # The protected row: still present, still armed, still NOT cancelled.
    still = env.repo.get_source_config(row.source_id)
    assert still is not None
    assert still.status == before_status != "cancelled"
    assert still.enabled is True and still.autostart is True
    assert still.system_owned is True


# ===========================================================================
# (v) RULE 5 ON THE SCHEDULE-FIRE LEG — an execution row + a report for EVERY
#     fire, INCLUDING the fire where NOTHING is reclaimed
# ===========================================================================


async def test_v_every_schedule_fire_records_an_execution_row_and_a_report(env):
    """Rule 5 ("report-never-silence") on the CENTRAL core's own fire path.

    Two REAL ticks of the REAL scheduler adapter, built by the production
    factory for the SEEDED system row:

      * the gauge is CLEAR -> the metric-condition gate SKIPS the fire
        (nothing is reclaimed) — the run STILL leaves one terminal
        ``schedule_executions`` row carrying the decision report, and mints
        NO delivery;
      * the gauge is SUSTAINED -> the gate passes -> the fire dispatches a
        message JobItem — and the run leaves one ``schedule_executions`` row
        carrying the condition report AND the durable JobItem handle whose
        message is the report instruction.

    ONE documented stub only: the manager's ``spawn_instance_with_mcp`` (the
    graph-stack spawn), the same seam ``tests/integration/
    test_scheduled_tasks_e2e.py`` stubs — the mapping row, the enqueue and
    everything downstream of it are real.
    """
    from unittest.mock import AsyncMock

    from daemon.services.disk_watchdog import liveness
    from daemon.services.system_schedules.registry import DISK_WATCHDOG_BACKSTOP

    # The agent the SEEDED row is configured to wake (its payload's agent —
    # the row shape itself is pinned by node (i)).
    expected_agent = DISK_WATCHDOG_BACKSTOP.payload["agent"]

    job_repo, mgmt, system_project_id = _wire_job_stack(env.engine, env.manager)
    await _provision_queues(mgmt, system_project_id)
    seeded_instance = f"inst-fire-{uuid.uuid4().hex[:10]}"
    _seed_instance(env.engine, seeded_instance, expected_agent, system_project_id)
    env.manager.spawn_instance_with_mcp = AsyncMock(return_value=seeded_instance)

    row = await _seeded_row(env)
    adapter = await _build_central_scheduler_adapter(env, row)
    assert adapter._condition is not None, (
        "the seeded row's metric condition did not parse into the adapter"
    )

    liveness.register_metrics()

    # ── leg A: THE GATE SKIPS — "even when nothing is reclaimed" ────────
    liveness.publish(up=True, last_sample_age_s=0.0, sustained=False)
    jobs_before = len(_message_jobs(job_repo))
    await adapter._emit_scheduled_message()
    await _await_until(
        lambda: len(_exec_rows(env.engine, row.source_id)) == 1, timeout=15.0
    )
    rows = _exec_rows(env.engine, row.source_id)
    assert len(rows) == 1, f"a skipped fire must leave exactly ONE row: {rows}"
    skip_row = rows[0]
    assert skip_row.status == "skipped_by_condition", skip_row.status
    assert skip_row.completed_at is not None, (
        "the skip row is TERMINAL — a closed report, not an open one"
    )
    skip_report = json.loads(skip_row.error_message)["condition"]
    assert skip_report["decision"] == "skipped"
    assert skip_report["metric"] == GAUGE_SUSTAINED
    assert skip_report["op"] == "gte"
    assert skip_report["threshold"] == 1
    assert skip_report["observed"] == 0.0
    assert skip_report["resolution"] == "skipped"
    # "Nothing is reclaimed" is LITERAL: no delivery was minted at all.
    assert len(_message_jobs(job_repo)) == jobs_before
    assert skip_row.job_item_id is None

    # ── leg B: THE GATE PASSES — the fire dispatches ────────────────────
    liveness.publish(up=True, last_sample_age_s=0.0, sustained=True)
    await adapter._emit_scheduled_message()
    awaited = await _await_until(
        lambda: any(
            exec_row.execution_id != skip_row.execution_id
            and exec_row.job_item_id
            for exec_row in _exec_rows(env.engine, row.source_id)
        ),
        timeout=25.0,
    )
    rows = _exec_rows(env.engine, row.source_id)
    assert awaited, (
        "the fire leg left no dispatched receipt: "
        f"{[(r.status, r.job_item_id) for r in rows]}"
    )
    assert len(rows) == 2, [(r.execution_id, r.status) for r in rows]
    fire_row = [r for r in rows if r.execution_id != skip_row.execution_id][0]
    assert fire_row.status in ("triggered", "dispatched"), fire_row.status
    assert fire_row.instance_id == seeded_instance, fire_row.instance_id
    assert fire_row.job_item_id, "the fire's row carries the durable JobItem handle"

    # the report INSTRUCTION the row's handle points at
    delivered = [j for j in _message_jobs(job_repo) if j.job_id == fire_row.job_item_id]
    assert delivered, "the receipt's job_item_id must resolve to a real JobItem"
    # The fire lands on the row's OWN configured agent (the payload's agent),
    # via the instance the mapper resolved — not on some harness default.
    assert delivered[0].agent_id == expected_agent, delivered[0].agent_id
    assert delivered[0].source == "scheduler"
    message = delivered[0].message
    assert "disk_watchdog_status" in message
    assert "disk_watchdog_run_now" in message

    # and the fire's own condition report rides its row (written at INSERT
    # from the gate's detail — "why did this fire?")
    fire_report = json.loads(fire_row.error_message)["condition"]
    assert fire_report["decision"] == "fired"
    assert fire_report["observed"] == 1.0
    assert fire_report["resolution"] == "fired"

    # RULE 5, stated as a contract: two fires (one skipped, one dispatched)
    # -> two execution rows, each with a report. Never zero, never silent.
    assert [r.status for r in rows] == ["skipped_by_condition", fire_row.status]
    assert all(r.error_message for r in rows), "every row carries its report"



# ===========================================================================
# (vi) B1 — a free-form PUT can never PROMOTE an agent row into the SYSTEM
#     class (the guard that answers FIRST for a row with no stored key)
# ===========================================================================


def test_vi_b1_put_cannot_promote_an_agent_row_into_the_system_class(env):
    """B1 (fix pass): ``PUT /api/schedules/{id}`` with an incoming
    ``config.system_key`` is refused with the TYPED create-as-system code,
    the stored row is UNCHANGED (config byte-equal, ``system_owned`` unchanged
    and absent, still classifies AGENT / not GC-exempt), and an
    identical-value echo is NOT refused by this guard.

    The row-class gate classifies the EXISTING row; an agent row carries no
    stored key, so the promotion helper (``assert_config_not_promoting_system``)
    is the check under test.
    """
    import asyncio
    import copy
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from daemon.routers import schedules as schedules_router
    from daemon.services.schedule_row_class import is_system_row

    async def _mint():
        return await _create_agent_row(env, "int-b1-" + uuid.uuid4().hex[:8])

    source_id = asyncio.run(_mint())
    before = env.repo.get_source_config(source_id)
    assert before is not None
    assert not is_system_row(before), "precondition: the row must classify AGENT"
    assert before.system_owned is not True
    before_config = copy.deepcopy(before.config)
    before_so = before.system_owned

    app = FastAPI()
    app.include_router(schedules_router.router, prefix="/api")
    app.state.manager = env.manager
    client = TestClient(app)

    # ── the promotion attempt: refused, 403, typed ───────────────────────
    refused = client.put(
        f"/api/schedules/{source_id}",
        json={"config": {"system_key": "x"}},
    )
    assert refused.status_code == 403, refused.text
    detail = refused.json()["detail"]
    assert detail["code"] == "SYSTEM_SCHEDULE_CREATE_AS_SYSTEM", detail
    assert detail["legacy_code"] == "SYSTEM_KEY_RESERVED", detail

    # ── the row is byte-unchanged (the guard fired BEFORE any merge) ────
    after = env.repo.get_source_config(source_id)
    assert after is not None
    assert after.config == before_config, (
        "the PUT must not persist anything when the guard refuses: "
        f"before={before_config!r} after={after.config!r}"
    )
    assert after.system_owned == before_so
    assert not is_system_row(after), "the row must still classify AGENT (not GC-exempt)"
    assert after.system_owned is not True

    # ── an identical-value echo is NOT refused by this guard ─────────────
    echoed = client.put(
        f"/api/schedules/{source_id}",
        json={"config": {"system_key": None}},
    )
    assert echoed.status_code != 403 or echoed.json().get("detail", {}).get("code") != "SYSTEM_SCHEDULE_CREATE_AS_SYSTEM", (
        "an identical-value echo must pass the promotion guard: " + echoed.text
    )

    # the row is still an agent row after the echo round-trip
    final = env.repo.get_source_config(source_id)
    assert final is not None and not is_system_row(final)


# ===========================================================================
# The belt-and-braces pin: the guard env is OFF and the closure is CLOSED
# ===========================================================================


def test_the_refusal_vocabulary_is_closed_and_the_override_is_unarmed(fake_home):
    """The negative controls are only meaningful while the ONE override is off."""
    from daemon.services.schedule_row_class import (
        REFUSAL_CODES,
        VERB_REASON_CODES,
        system_owned_write_override_enabled,
    )
    from daemon.services.system_locked_settings import SYSTEM_LOCKED_KEYS

    assert system_owned_write_override_enabled() is False
    for code in (
        CODE_CANCEL,
        CODE_STOP,
        CODE_UPDATE,
        CODE_CONDITION_EDIT,
        CODE_RUN_NOW_LANE_IN_FLIGHT,
    ):
        assert code in REFUSAL_CODES
    assert set(VERB_REASON_CODES.values()) <= REFUSAL_CODES
    # The locked set is ENUMERATED from the settings registry by the
    # ``limits.disk_watchdog_`` prefix, so it grew with the disk-cleanup-v2
    # trigger-matrix knobs (commission disk-cleanup-v2 R7): six -> thirteen
    # (critical_sustain_s, min_spacing_s, backoff_base_s, backoff_cap_s,
    # noop_threshold_bytes, owner_notice_enabled, owner_size_floor_bytes)
    # and with R10's deleted-open alert threshold (thirteen -> fourteen).
    # The count stays pinned so a registry change must be deliberate — the
    # membership pin lives in tests/unit/services/test_system_locked_settings_unit.py.
    assert len(SYSTEM_LOCKED_KEYS) == 14
    assert CODE_SETTING_READ_ONLY not in REFUSAL_CODES  # a DIFFERENT family
