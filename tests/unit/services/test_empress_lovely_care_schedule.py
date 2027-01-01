"""M1 — the Empress_Lovely_Care SYSTEM SCHEDULE row (member #2) + the reconcile.

WHAT THIS PINS
==============
* **member #2** — ``empress_lovely_care_sweep_v1`` exists in the code-owned
  registry with the council's C3 condition (the EXISTING
  ``ensemble_workers_busy`` gauge, ``lt 1``, ``on_no_data="closed"``),
  the every-two-hours Ari payload (ONE tool call) and an ``enabled_resolver``
  that reads the Empress_Lovely_Care flag's CACHE;
* **member #1 is BYTE-IDENTICAL** — the disk row's frozen snapshot and
  its two source digests are pinned (the new field is the ONLY delta
  and it is ``None`` for member #1);
* **the drift fight (Y5)** — a row the flag keeps OFF is NOT re-enabled
  by the seeder's drift repair on the next boot (the two-boot leg);
* **the cold-boot ON leg** — with the flag armed through the boot
  record (the boot path), the row ends ENABLED and its adapter
  STARTED;
* **the write-path callback (Y5-d)** — a post-boot arm/disarm flips
  the row (and starts/stops the adapter);
* **the metric gate** — the REAL evaluator fires below 1, skips at 1
  and never fires on a never-published gauge.
* **the BOOT CHAIN** — the adapter is ARMED from the POST-SEED row: the
  reconcile re-reads the row and hands it to the rebuild seam; the REAL
  ``SchedulerAdapter`` built from the CAPTURED row carries the ordered
  condition and the armed every-two-hours cron.

THE EMPEROR'S ORDER (2027-01-01)
=================================
``Reduce the threshold to 1`` and ``sweep every two hours``: member #2's
condition threshold moves ``3 -> 1`` and its cron moves
``"0 * * * *" -> "0 */2 * * *"``. Every pin below is re-pointed at the
ORDERED values — never weakened to make the change pass.

Fence discipline: in-process only — a temp SQLite engine, the REAL
registry / seeder / condition modules, a RECORDING adapter seam. No
daemon boot, no live DB, no live schedule fire, no instance contact.
The ``Empress_Lovely_Care`` env var is NEVER ambient: every test pins it
explicitly (monkeypatch) and the flag module state is reset around
every test.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import inspect
import json
import pathlib
from asyncio import sleep as _sleep

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from daemon.models.app_settings import AppSetting
from daemon.manager import InstanceManager
from daemon.repositories.source.models import SourceConfig
from daemon.services import empress_lovely_care, scheduling_service, settings_service
from daemon.services.empress_lovely_care import MANAGED_KEY
from daemon.services.schedule_condition import (
    default_reader,
    evaluate,
    parse_condition,
)
from daemon.services.system_schedules import registry as reg
from daemon.services.system_schedules import seeder

# ── the frozen shape ──────────────────────────────────────────────────────

#: The EXACT condition the member ships — the member ships EXACTLY this
#: condition. The council bound the EXISTING gauge (no new one) and
#: ``on_no_data`` CLOSED (never "open"); the Emperor's 2027-01-01 order
#: ("Reduce the threshold to 1") moves the threshold ``3 -> 1`` and
#: nothing else.
EMPRESS_CONDITION = {
    "type": "metric",
    "metric": "ensemble_workers_busy",
    "op": "lt",
    "threshold": 1,
    "on_no_data": "closed",
}

#: The EXACT message the row carries (the payload carries the fired Ari's
#: ONE tool call). The Emperor's 2027-01-01 order ("sweep every two
#: hours") re-points the payload's wording; the ONE-tool-call guard
#: (``futurer_sweep_tick``) is unchanged.
EMPRESS_MESSAGE = (
    "Empress_Lovely_Care sweep every two hours — call futurer_sweep_tick "
    "exactly once; if it reports UNARMED or DEFERRED stop; otherwise read the "
    "returned status and stop."
)

#: The FROZEN pre-edit snapshot of MEMBER #1 — the canonical JSON
#: rendering of ``dataclasses.asdict(SYSTEM_SCHEDULES[0])`` with every
#: callable mapped to its ``__qualname__``. Captured BEFORE the member
#: #2 edit (worktree ``/home/nea/ensemble-src-wt-empress-love`` at tip
#: ``b4d7e3b6c``) — member #1 must not move.
BASE_MEMBER_ONE_SNAPSHOT_JSON = r"""{
  "autostart_default": true,
  "condition": {
    "metric": "ensemble_disk_watchdog_work_due",
    "on_no_data": "closed",
    "op": "gte",
    "threshold": 1,
    "type": "metric"
  },
  "description": "Hourly disk-watchdog backstop — fires while the combined work-due metric is set (sustained breach OR an aged stage tree >= 24 h). The row is the TIMER for BOTH the sustained-breach backstop AND the 24 h stage-tree rule: one combined metric, no OR logic in the condition model. The wake reports honestly: it requests a timer run only when the timer path can actually dispatch, and it makes no run-now request at the critical level (the metric path owns that bypass).",
  "enabled_default": true,
  "key": "disk_watchdog_backstop_v1",
  "label": "disk-watchdog-backstop",
  "owner": "daemon.services.disk_watchdog",
  "owner_service_resolver": "_disk_watchdog_service",
  "payload": {
    "agent": "ari",
    "instance_mode": "new_instance",
    "local_time": "",
    "message": "Hourly disk-watchdog backstop (the improvement, not the mechanism). 1) Run disk_watchdog_status. 2) Request disk_watchdog_run_now with trigger=\"timer\" ONLY when WORK IS DUE (status.work_due is true: a sustained breach OR aged_stage_trees.count >= 1) AND the timer path can actually dispatch: NO reclaim lane is in flight (the census counts are empty AND every anchors[].admissible is true), NO anchor is blocking, and the lane is NOT in backoff (spacing.in_backoff is false, spacing.next_auto_dispatch_at has passed and post_void_backoff_until has passed). Otherwise REPORT ONLY — never force a run. 3) NEVER request trigger=\"manual\" from this row — the manual trigger is the operator's bypass and this row is not the operator. 4) You NEVER delete anything yourself: the evaluator authorises the stage-tree leg and the LANE runs the Stage-Tree Close Gate S1-S6 (docs/runbooks/stage-tree-lifecycle.md); this seat only reports and requests. 5) At the critical level (verdict.critical or verdict.level == \"critical\") make NO run-now request: the metric path owns that bypass and dispatches immediately. 6) Never message the human's chat from this row — the daemon-side critical alert is the human channel. The watchdog service owns the two-sample decision — this schedule is a backstop, not the mechanism.",
    "recurrence": "cron",
    "schedule": "0 * * * *",
    "timezone": "UTC"
  },
  "settings_key_prefix": "limits.disk_watchdog",
  "threshold_keys": [
    "limits.disk_watchdog_mount",
    "limits.disk_watchdog_cap_ratio",
    "limits.disk_watchdog_caution_bytes",
    "limits.disk_watchdog_relay_ratio",
    "limits.disk_watchdog_sample_interval_s",
    "limits.disk_watchdog_sustain_s",
    "limits.disk_watchdog_critical_sustain_s",
    "limits.disk_watchdog_min_spacing_s",
    "limits.disk_watchdog_backoff_base_s",
    "limits.disk_watchdog_backoff_cap_s",
    "limits.disk_watchdog_noop_threshold_bytes",
    "limits.disk_watchdog_owner_notice_enabled",
    "limits.disk_watchdog_owner_size_floor_bytes",
    "limits.disk_watchdog_deleted_open_alert_bytes",
    "limits.disk_watchdog_stage_tree_repo"
  ],
  "trigger_kind": "metric"
}"""

#: The sha256 of the canonical rendering of the snapshot above (the
#: PRE-EDIT witness — captured from the live member #1 before the edit).
BASE_MEMBER_ONE_SNAPSHOT_SHA256 = (
    "3f838c4c3d2c2a22d617631b3f87676af48bb7dd9c7dd4b7186616c6b37b8eb1"
)

#: The sha256 of member #1's builder SOURCE (pre-edit).
DISK_MEMBER_SOURCE_SHA256 = (
    "9ff9e07ac82c5d5a2f4a2b036b48be0fcce2700c613bbb3372ef6220452e6880"
)

#: The sha256 of the disk-watchdog service resolver's SOURCE (pre-edit).
DISK_SERVICE_SOURCE_SHA256 = (
    "396363014d030547b23191431a14714322e96eafaa40a3a665a2e44e73fe082d"
)


def _normalise(obj):
    """``dataclasses.asdict`` with every callable mapped to its name."""
    if callable(obj) and not isinstance(obj, (str, bytes)):
        return getattr(obj, "__qualname__", repr(obj))
    if isinstance(obj, dict):
        return {k: _normalise(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_normalise(v) for v in obj]
    return obj


def _canonical_json(payload) -> str:
    """The canonical rendering the digests are taken over."""
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2)


# ── the fixtures ──────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _hermetic_flag(monkeypatch: pytest.MonkeyPatch):
    """Every test starts from a COLD, UNBOUND flag with the env ABSENT.

    The flag module's caches leak across tests in one session — the
    reset is mandatory, not hygiene. The reset ALSO clears the state
    callbacks, so a manager fake built INSIDE a test subscribes fresh.
    """
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)
    monkeypatch.delenv("EMPRESS_LOVELY_CARE", raising=False)
    monkeypatch.setattr(settings_service, "_resolution_snapshot", None)
    monkeypatch.setattr(settings_service, "_last_applied_resolution", None)
    empress_lovely_care.reset_for_tests()
    seeder._RESOLVER_WARNED.clear()
    yield
    empress_lovely_care.reset_for_tests()
    seeder._RESOLVER_WARNED.clear()


@pytest.fixture(autouse=True)
def _bind_offload_seam():
    """Re-bind the db-offload seam to THIS test.

    The seam (``daemon.services.db_offload``) is a PROCESS-level
    singleton bound to the first loop that used it; pytest-asyncio hands
    every async test a FRESH loop, so a stale binding would fail the
    read with "Event loop is closed".
    """
    from daemon.services import db_offload

    db_offload.configure(loop=None)
    yield


@pytest.fixture()
def engine(tmp_path):
    """A REAL file-backed SQLite engine over the REAL ``source_configs``.

    FILE-BACKED on purpose: the flag's write-path callback schedules a
    reconcile TASK, so a reconcile can overlap the awaited one. An
    in-memory engine with ``StaticPool`` hands ONE connection to both
    threads (the cursor is then shared — a corrupt fetch, not a product
    bug); a file-backed engine gives every session its own connection,
    exactly like the production repository.
    """
    from daemon.models.disk_watchdog import (  # noqa: F401
        DiskWatchdogAlert,
        DiskWatchdogLaneAnchor,
        DiskWatchdogSample,
        DiskWatchdogWatcher,
    )
    from daemon.repositories.job_queue.models import JobItem  # noqa: F401
    from daemon.repositories.source.models import SourceConfig  # noqa: F401

    eng = create_engine(
        f"sqlite:///{tmp_path}/system-schedules.db",
        connect_args={"check_same_thread": False},
    )
    SQLModel.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture()
def svc(tmp_path):
    """A REAL SettingsService over a temp-SQLite engine (the DB tier)."""
    eng = create_engine(f"sqlite:///{tmp_path}/empress.db")
    SQLModel.metadata.create_all(eng, tables=[AppSetting.__table__])
    try:
        yield settings_service.SettingsService(engine=eng)
    finally:
        eng.dispose()


class _Repo:
    """The daemon-internal write paths over the REAL table (the harness
    the seeder's own test uses)."""

    def __init__(self, engine):
        self.engine = engine
        self.status_updates: list[tuple[str, str]] = []

    def list_source_configs(self, _a=None, _b=None, limit=200, offset=0):
        with Session(self.engine) as session:
            stmt = (
                select(SourceConfig)
                .order_by(SourceConfig.created_at)
                .offset(offset)
                .limit(limit)
            )
            return list(session.exec(stmt))

    def get_source_config(self, source_id):
        with Session(self.engine) as session:
            return session.get(SourceConfig, source_id)

    def create_source_config(
        self, source_type, name, config, credentials=None, enabled=True,
        autostart=True, source_id=None, system_owned=False,
    ):
        import uuid
        from datetime import datetime, timezone

        row = SourceConfig(
            source_id=source_id or str(uuid.uuid4()),
            source_type=source_type,
            name=name,
            config=config,
            credentials=credentials,
            enabled=enabled,
            autostart=autostart,
            system_owned=bool(system_owned),
            status="stopped",
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        with Session(self.engine) as session:
            session.add(row)
            session.commit()
            session.refresh(row)
        return row

    def update_source_config(
        self, source_id, source_type=None, name=None, config=None,
        credentials=None, enabled=None, autostart=None,
    ):
        from datetime import datetime, timezone

        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            if source_type is not None:
                row.source_type = source_type
            if name is not None:
                row.name = name
            if config is not None:
                row.config = config
            if enabled is not None:
                row.enabled = enabled
            if autostart is not None:
                row.autostart = autostart
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row

    def update_source_status(self, source_id, status, error_message=None):
        from datetime import datetime, timezone

        self.status_updates.append((source_id, status))
        with Session(self.engine) as session:
            row = session.get(SourceConfig, source_id)
            if row is None:
                return None
            row.status = status
            row.error_message = error_message
            row.updated_at = datetime.now(timezone.utc).isoformat()
            session.add(row)
            session.commit()
            session.refresh(row)
            return row


class _FakeRegistry:
    """The source-registry seam — RECORDING (no real adapter)."""

    def __init__(self) -> None:
        self.adapters: dict[str, object] = {}
        self.running: set[str] = set()
        self.started: list[str] = []
        self.stopped: list[str] = []

    def get(self, source_id):
        return self.adapters.get(source_id)

    async def start_adapter(self, source_id) -> bool:
        self.adapters.setdefault(source_id, object())
        self.running.add(source_id)
        self.started.append(source_id)
        return True

    async def stop_adapter(self, source_id) -> bool:
        self.running.discard(source_id)
        self.stopped.append(source_id)
        return True


class _Seams:
    """The RECORDING start/stop seam (the daemon-internal seams)."""

    def __init__(self, registry: _FakeRegistry) -> None:
        self.registry = registry
        self.rebuilt: list[str] = []
        self.evicted: list[str] = []

    async def rebuild_register_start(self, source_id, _row) -> bool:
        self.rebuilt.append(source_id)
        self.registry.adapters.setdefault(source_id, object())
        self.registry.running.add(source_id)
        return True

    async def evict_and_stop_adapter(self, source_id) -> None:
        self.evicted.append(source_id)
        self.registry.running.discard(source_id)


class _FakeManager:
    """The manager surface the reconcile touches.

    The REAL ``InstanceManager`` methods are bound onto this fake (as
    class attributes), so the legs exercise the production code — only
    the repository, the registry and the scheduling module are faked.
    """

    # The REAL implementations (bound to the fake instance).
    _reconcile_empress_lovely_care_schedule = (
        InstanceManager._reconcile_empress_lovely_care_schedule
    )
    _ensure_empress_lovely_care_adapter_started = (
        InstanceManager._ensure_empress_lovely_care_adapter_started
    )
    _ensure_empress_lovely_care_adapter_stopped = (
        InstanceManager._ensure_empress_lovely_care_adapter_stopped
    )
    _on_empress_lovely_care_state_change = InstanceManager._on_empress_lovely_care_state_change
    _schedule_empress_lovely_care_reconcile_followup = (
        InstanceManager._schedule_empress_lovely_care_reconcile_followup
    )
    def __init__(self, repo, registry=None):
        self._source_repository = repo
        self.source_registry = registry if registry is not None else _FakeRegistry()
        self.scheduling_service = scheduling_service
        self._empress_lovely_care_reconcile_tasks: set = set()
        # The REAL manager subscribes at CONSTRUCTION time — the fake
        # mirrors it (the callback list is process-global).
        empress_lovely_care.register_state_callback(self._on_empress_lovely_care_state_change)


def _patch_seams(monkeypatch, registry: _FakeRegistry) -> _Seams:
    """Patch the daemon-internal start/stop seams with recorders."""
    seams = _Seams(registry)

    async def _fake_rebuild(source_id, row):
        return await seams.rebuild_register_start(source_id, row)

    async def _fake_evict(source_id):
        return await seams.evict_and_stop_adapter(source_id)

    monkeypatch.setattr(
        scheduling_service, "_rebuild_register_start", _fake_rebuild
    )
    monkeypatch.setattr(
        scheduling_service, "_evict_and_stop_adapter", _fake_evict
    )
    return seams


def _empress_row(repo) -> object:
    """The Empress row (by its SYSTEM KEY — never by the label)."""
    rows = [
        r
        for r in repo.list_source_configs()
        if (r.config or {}).get("system_key") == reg.EMPRESS_LOVELY_CARE_SWEEP.key
    ]
    assert len(rows) == 1, rows
    return rows[0]


async def _boot_pass(manager) -> None:
    """The EXACT sequence ``InstanceManager.initialize()`` runs.

    The real ``initialize()`` cannot be driven with a fake (it builds a
    checkpointer and an engine), so the legs MIRROR its two calls in
    its order — and ``test_the_boot_order_is_seed_then_reconcile`` pins
    that order in the real source.
    """
    await seeder.ensure_all_system_schedules(manager, start=False)
    await manager._reconcile_empress_lovely_care_schedule()


def _boot_filter(registry: _FakeRegistry, rows) -> None:
    """The CENTRAL boot filter's rule (``source_registry.start_all()``).

    An ENABLED + autostart + non-stopped row starts; a DISABLED row
    never does. Mirrored here so the legs can assert what the boot
    filter WOULD do without running the real registry.
    """
    for row in rows:
        if not row.enabled:
            continue
        if not getattr(row, "autostart", True):
            continue
        if row.status in {"stopped", "cancelled"}:
            continue
        registry.running.add(row.source_id)


async def _settle(predicate, *, attempts: int = 200, delay_s: float = 0.01) -> bool:
    """Wait (bounded) for an ASYNC effect to land."""
    for _ in range(attempts):
        if predicate():
            return True
        await _sleep(delay_s)
    return bool(predicate())


# ── (a) the member's shape ────────────────────────────────────────────────


class TestMemberTwo:
    """MEMBER #2 — the Empress_Lovely_Care every-two-hours futurer sweep."""

    def test_the_member_is_registered_at_slot_two(self) -> None:
        assert reg.EMPRESS_LOVELY_CARE_SWEEP is reg.SYSTEM_SCHEDULES[1]
        assert reg.EMPRESS_LOVELY_CARE_SWEEP.key == "empress_lovely_care_sweep_v1"
        assert reg.EMPRESS_LOVELY_CARE_SWEEP.label == "empress-lovely-care-futurer-sweep"
        assert reg.EMPRESS_LOVELY_CARE_SWEEP.owner == "daemon.services.futurer_sweep"
        assert reg.get_definition("empress_lovely_care_sweep_v1") is reg.EMPRESS_LOVELY_CARE_SWEEP

    def test_the_condition_is_the_council_binding(self) -> None:
        """The EXISTING gauge, ``lt 1``, ``on_no_data`` CLOSED.

        The council bound the gauge and the closed ``on_no_data``; the
        Emperor's 2027-01-01 order ("Reduce the threshold to 1") moved
        the threshold alone. The WHOLE-condition assertion stays: the
        member ships EXACTLY ``EMPRESS_CONDITION``.
        """
        member = reg.EMPRESS_LOVELY_CARE_SWEEP
        assert dict(member.condition) == EMPRESS_CONDITION
        assert member.condition["on_no_data"] == "closed"
        assert member.condition["metric"] == "ensemble_workers_busy"
        assert member.trigger_kind == reg.TRIGGER_KIND_METRIC
        assert member.condition["type"] == member.trigger_kind

    def test_the_payload_is_the_bi_hourly_ari_pass(self) -> None:
        payload = reg.EMPRESS_LOVELY_CARE_SWEEP.payload
        assert payload["agent"] == "ari"
        assert payload["message"] == EMPRESS_MESSAGE
        assert payload["timezone"] == "UTC"
        assert payload["recurrence"] == "cron"
        assert payload["local_time"] == ""
        assert payload["instance_mode"] == "new_instance"
        # The Emperor's 2027-01-01 order — every two hours, not hourly.
        assert payload["schedule"] == "0 */2 * * *"
        # ONE tool call (the daemon does the rest).
        assert payload["message"].count("futurer_sweep_tick") == 1

    def test_the_resolver_reads_the_flag_cache(self) -> None:
        """The resolver is the flag's SYNC, CACHE-ONLY read."""
        member = reg.EMPRESS_LOVELY_CARE_SWEEP
        assert callable(member.enabled_resolver)
        # A COLD cache is DISABLED (fail-closed) — never an exception.
        assert member.enabled_resolver() is False

    def test_the_condition_parses_with_the_real_parser(self) -> None:
        condition = parse_condition(reg.EMPRESS_LOVELY_CARE_SWEEP.condition)
        assert condition.metric == "ensemble_workers_busy"
        assert condition.op == "lt"
        assert condition.threshold == 1.0
        assert condition.on_no_data == "closed"


# ── (a2) the ORDERED constants reach a LIVE row ──────────────────────────


class TestTheOrderedConstantsReachTheRow:
    """THE ACCEPTANCE — the ordered constants are not only in the source.

    Two non-vacuous legs:

    * the RED-on-pre-fix leg reads the condition out of the member's
      OWN drift contract (``expected_config()`` — the keys the seeder
      re-asserts on every boot) and asserts the ORDERED threshold; it
      is RED while the registry still carries the pre-order ``3``;
    * the convergence leg builds a row that still carries the
      pre-order values, asks the seeder's OWN drift path which keys
      drifted, and then drives the seeder's OWN repair path and reads
      the REPAIRED row back — the order reaches a LIVE row.
    """

    def test_the_drift_contract_carries_the_ordered_threshold(self) -> None:
        """RED-on-pre-fix — the drift contract carries threshold 1.

        A test that passes on BOTH trees proves NOTHING: this leg
        reads the member's own ``expected_config()`` (the contract the
        seeder repairs a live row against), so it is RED on any tree
        whose registry still carries the pre-order threshold.
        """
        expected = reg.EMPRESS_LOVELY_CARE_SWEEP.expected_config()
        assert expected["condition"]["threshold"] == 1

    @pytest.mark.asyncio
    async def test_the_order_reaches_a_live_row_through_the_drift_path(
        self, engine
    ) -> None:
        """THE BOOT-CONVERGENCE LEG — the order reaches a LIVE row.

        ``config_json()`` is a FLAT dict (the payload fields +
        ``condition`` + ``system_key``), so the nested threshold shows
        up under the TOP-LEVEL key ``condition`` and the cron under
        ``schedule``. A row that still carries the PRE-ORDER threshold
        and the PRE-ORDER cron must be SEEN as drifted by the seeder's
        own drift path, and its own repair path must write the ordered
        values back into the row.

        The seeder is DRIVEN AS IT IS — never changed to make this
        pass.
        """
        repo = _Repo(engine)
        member = reg.EMPRESS_LOVELY_CARE_SWEEP

        # The row as the member's OWN contract carries it, with the
        # pre-order threshold and the pre-order cron put back.
        stale = dict(member.expected_config())
        stale["condition"] = {**stale["condition"], "threshold": 3}
        stale["schedule"] = "0 * * * *"
        repo.create_source_config(
            source_type="scheduler",
            name=member.label,
            config=stale,
            enabled=False,
            autostart=True,
            system_owned=True,
        )
        row = _empress_row(repo)

        drift = seeder._expected_drift(member, row)
        assert "condition" in drift, drift
        assert "schedule" in drift, drift

        await seeder._converge_existing(repo, member, row, start=False)

        repaired = repo.get_source_config(row.source_id)
        assert repaired.config["condition"]["threshold"] == 1, repaired.config
        assert repaired.config["schedule"] == "0 */2 * * *", repaired.config


# ── (b) member #1 is BYTE-IDENTICAL ──────────────────────────────────────


class TestMemberOneIsUnchanged:
    """The disk row must not move (the shared-file coordination)."""

    def test_the_frozen_snapshot_is_intact(self) -> None:
        """The frozen JSON is the PRE-EDIT witness — its digest is pinned."""
        digest = hashlib.sha256(
            BASE_MEMBER_ONE_SNAPSHOT_JSON.encode("utf-8")
        ).hexdigest()
        assert digest == BASE_MEMBER_ONE_SNAPSHOT_SHA256

    def test_member_one_matches_the_frozen_snapshot(self) -> None:
        """The ONLY delta is the NEW field — and it is ``None`` for #1."""
        frozen = json.loads(BASE_MEMBER_ONE_SNAPSHOT_JSON)
        live = _normalise(dataclasses.asdict(reg.SYSTEM_SCHEDULES[0]))
        assert live.pop("enabled_resolver", None) is None
        assert live == frozen
        # The frozen witness still digests to the captured value.
        assert (
            hashlib.sha256(
                _canonical_json(frozen).encode("utf-8")
            ).hexdigest()
            == BASE_MEMBER_ONE_SNAPSHOT_SHA256
        )

    def test_member_one_carries_no_resolver(self) -> None:
        assert reg.SYSTEM_SCHEDULES[0].enabled_resolver is None
        assert reg.DISK_WATCHDOG_BACKSTOP.enabled_resolver is None

    def test_the_member_one_source_is_untouched(self) -> None:
        """The builder's SOURCE is byte-identical (the digest is pinned)."""
        member_src = inspect.getsource(reg._disk_watchdog_backstop_member)
        service_src = inspect.getsource(reg._disk_watchdog_service)
        assert (
            hashlib.sha256(member_src.encode("utf-8")).hexdigest()
            == DISK_MEMBER_SOURCE_SHA256
        )
        assert (
            hashlib.sha256(service_src.encode("utf-8")).hexdigest()
            == DISK_SERVICE_SOURCE_SHA256
        )


# ── (c) the two-boot leg (the drift fight) ───────────────────────────────


class TestTwoBootLeg:
    """Boot N (flag OFF) mints + disables; boot N+1 must NOT re-enable."""

    @pytest.mark.asyncio
    async def test_the_second_boot_does_not_re_enable_the_row(
        self, engine, monkeypatch
    ) -> None:
        registry = _FakeRegistry()
        seams = _patch_seams(monkeypatch, registry)
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)

        # The boot path: the flag's boot re-verify warms the cache
        # (the api lifespan does this BEFORE the manager exists).
        state = await empress_lovely_care.reverify_at_boot()
        assert state.enabled is False

        # ── boot N ──────────────────────────────────────────────────────
        await _boot_pass(manager)
        row = _empress_row(repo)
        source_id = row.source_id
        assert row.enabled is False, "the reconcile must disable the row"
        # The boot filter never starts a DISABLED row.
        _boot_filter(registry, repo.list_source_configs())
        assert source_id not in registry.running
        assert seams.rebuilt == [], "no adapter may be started while OFF"
        assert registry.started == []

        # ── boot N+1 (the flag is STILL off, the cache is still warm) ──
        outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
        assert outcomes[reg.EMPRESS_LOVELY_CARE_SWEEP.key].action == seeder.ACTION_ADOPTED
        assert outcomes[reg.EMPRESS_LOVELY_CARE_SWEEP.key].drift == ()
        await manager._reconcile_empress_lovely_care_schedule()

        row = _empress_row(repo)
        assert row.enabled is False, "the drift repair re-enabled the row"
        _boot_filter(registry, repo.list_source_configs())
        assert source_id not in registry.running
        assert seams.rebuilt == [], "the start seam must never have run"
        assert registry.started == []

    @pytest.mark.asyncio
    async def test_the_resolver_is_read_instead_of_the_static_default(
        self, engine, monkeypatch
    ) -> None:
        """The seeder's expected ``enabled`` comes from the resolver."""
        repo = _Repo(engine)
        manager = _FakeManager(repo)
        await empress_lovely_care.reverify_at_boot()
        await seeder.ensure_all_system_schedules(manager, start=False)
        row = _empress_row(repo)
        assert row.enabled is True, "the mint uses enabled_default (unchanged)"
        # The drift check now reads the resolver (OFF) — so the row IS
        # drift and the repair writes the RESOLVER's value, not the
        # static default.
        assert seeder._expected_enabled(reg.EMPRESS_LOVELY_CARE_SWEEP) is False
        assert "enabled" in seeder._expected_drift(reg.EMPRESS_LOVELY_CARE_SWEEP, row)

    @pytest.mark.asyncio
    async def test_a_raising_resolver_is_reported_once_and_disables(
        self, caplog
    ) -> None:
        """FAIL-CLOSED — a broken resolver disables the row, once per boot."""
        def _boom():
            raise RuntimeError("resolver exploded")

        # The registry member is FROZEN — the broken resolver is a
        # replacement instance (the seeder reads the resolver off the
        # definition it is handed).
        broken = dataclasses.replace(
            reg.EMPRESS_LOVELY_CARE_SWEEP, enabled_resolver=_boom
        )
        seeder._RESOLVER_WARNED.clear()
        with caplog.at_level(
            "WARNING", logger="daemon.services.system_schedules.seeder"
        ):
            first = seeder._expected_enabled(broken)
            second = seeder._expected_enabled(broken)
        assert first is False
        assert second is False
        warnings = [
            r.getMessage()
            for r in caplog.records
            if "enabled_resolver RAISED" in r.getMessage()
        ]
        assert len(warnings) == 1, warnings


# ── (d) the cold-boot ON leg ─────────────────────────────────────────────


class TestColdBootOn:
    """The flag is armed through the BOOT RECORD (the boot path)."""

    @pytest.mark.asyncio
    async def test_an_armed_flag_ends_enabled_and_started(
        self, engine, svc, monkeypatch
    ) -> None:
        registry = _FakeRegistry()
        seams = _patch_seams(monkeypatch, registry)
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)

        # (a) the env tier and (b) the DB tier — the DB tier wins.
        monkeypatch.setenv("Empress_Lovely_Care", "true")
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        record = settings_service.resolve(
            MANAGED_KEY,
            settings_service.get_settings_resolution_snapshot(),
            db_overrides=svc.get_overrides(),
        )
        assert record["source"] == "db"
        settings_service.set_last_applied_resolution({MANAGED_KEY: record})

        # The boot re-verify warms the cache (the api lifespan runs it
        # BEFORE the manager exists — so the service is NOT bound yet).
        state = await empress_lovely_care.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "db"

        await _boot_pass(manager)

        row = _empress_row(repo)
        assert row.enabled is True
        # The adapter is RUNNING (the boot filter only runs at boot, so
        # the reconcile starts it itself).
        assert seams.rebuilt == [row.source_id]
        assert row.source_id in registry.running

    @pytest.mark.asyncio
    async def test_skipping_the_boot_reverify_leaves_the_row_disabled(
        self, engine, svc, monkeypatch
    ) -> None:
        """THE COUNTER-MUTATION — the cold cache must fail CLOSED.

        Without the boot re-verify the cache is COLD and the runtime
        settings service is NOT bound yet (the boot path), so the
        reconcile's resolve is UNREADABLE ⇒ OFF ⇒ the row ends
        DISABLED. This leg proves the boot order is load-bearing; the
        mutation (removing the ``reverify_at_boot()`` call) turns THIS
        test red — never the committed code.
        """
        registry = _FakeRegistry()
        _patch_seams(monkeypatch, registry)
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)

        monkeypatch.setenv("Empress_Lovely_Care", "true")
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        record = settings_service.resolve(
            MANAGED_KEY,
            settings_service.get_settings_resolution_snapshot(),
            db_overrides=svc.get_overrides(),
        )
        settings_service.set_last_applied_resolution({MANAGED_KEY: record})
        # NOTE: the boot re-verify is DELIBERATELY skipped here.

        await _boot_pass(manager)

        row = _empress_row(repo)
        assert row.enabled is False
        assert row.source_id not in registry.running


# ── (e) the write-path callback ──────────────────────────────────────────


class TestStateCallback:
    """A post-boot arm/disarm flips the row through the callback."""

    @pytest.mark.asyncio
    async def test_an_arm_after_boot_enables_and_starts_the_row(
        self, engine, svc, monkeypatch
    ) -> None:
        registry = _FakeRegistry()
        seams = _patch_seams(monkeypatch, registry)
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)

        # The runtime path: the service IS bound (the router wires it).
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.reverify_at_boot()
        await _boot_pass(manager)
        row = _empress_row(repo)
        source_id = row.source_id
        assert row.enabled is False

        # The operator arms the flag (the DB tier) — the write path
        # invalidates the L5 cache; the NEXT consult observes the flip
        # and notifies the subscribers (our callback).
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is True

        assert await _settle(
            lambda: (
                _empress_row(repo).enabled is True
                and source_id in registry.running
            )
        ), "the callback never flipped the row"
        row = _empress_row(repo)
        assert row.enabled is True
        assert source_id in registry.running
        assert seams.rebuilt == [source_id]

    @pytest.mark.asyncio
    async def test_a_disarm_after_boot_disables_and_stops_the_row(
        self, engine, svc, monkeypatch
    ) -> None:
        registry = _FakeRegistry()
        seams = _patch_seams(monkeypatch, registry)
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)

        empress_lovely_care.bind_settings_service(svc)
        monkeypatch.setenv("Empress_Lovely_Care", "true")
        await empress_lovely_care.reverify_at_boot()
        await _boot_pass(manager)
        row = _empress_row(repo)
        source_id = row.source_id
        assert row.enabled is True
        assert source_id in registry.running

        svc.set_override(MANAGED_KEY, False, updated_by="operator")
        state = await empress_lovely_care.is_empress_lovely_care_enabled()
        assert state.enabled is False

        assert await _settle(
            lambda: (
                _empress_row(repo).enabled is False
                and source_id not in registry.running
            )
        ), "the callback never flipped the row back"
        row = _empress_row(repo)
        assert row.enabled is False
        assert source_id not in registry.running
        assert seams.evicted == [source_id]

    def test_a_callback_outside_a_running_loop_is_skipped(
        self, engine, caplog
    ) -> None:
        """No running loop ⇒ nothing to schedule onto — and NO raise."""
        repo = _Repo(engine)
        manager = _FakeManager(repo)
        with caplog.at_level(
            "WARNING", logger="daemon.manager"
        ):
            manager._on_empress_lovely_care_state_change(
                empress_lovely_care.FlagState(True, "db", "resolved")
            )
        messages = [
            r.getMessage()
            for r in caplog.records
            if "outside a running loop" in r.getMessage()
        ]
        assert messages, "the skip was not reported"


# ── (f) the metric gate (the REAL evaluator) ─────────────────────────────


class TestSingleFlightReconcile:
    """The reconcile is SINGLE-FLIGHT — no self-sustaining chain.

    The reconcile's FIRST act is another flag consult, and an unreadable
    consult notifies the subscribers again. An UN-COALESCED notify would
    make the reconcile feed itself: reconcile -> consult -> unreadable
    -> notify -> reconcile -> ... (a DB connection attempt and a
    ``[empress-lovely-care-schedule] reconcile ...`` log row per iteration, for
    as long as the flag stays unreadable).

    So a state change that arrives while a reconcile is IN FLIGHT is
    COALESCED: one info line, no new task.

    COUNTER-MUTATION (documented, never committed): removing the
    in-flight coalescing from
    ``InstanceManager._on_empress_lovely_care_state_change`` (the
    ``if any(not task.done() ...)`` guard) turns
    ``test_fifty_state_changes_schedule_one_reconcile`` RED — the task
    set holds 50 tasks instead of 1 (OBSERVED: 50 tasks, 1 expected).
    """

    @pytest.mark.asyncio
    async def test_fifty_state_changes_schedule_one_reconcile(
        self, engine, monkeypatch, caplog
    ) -> None:
        """50 state changes while a reconcile is in flight ⇒ ONE task."""
        repo = _Repo(engine)
        manager = _FakeManager(repo)
        release = asyncio.Event()

        async def _blocking() -> None:
            await release.wait()

        monkeypatch.setattr(
            manager, "_reconcile_empress_lovely_care_schedule", _blocking
        )
        with caplog.at_level("INFO", logger="daemon.manager"):
            for _ in range(50):
                manager._on_empress_lovely_care_state_change(
                    empress_lovely_care.FlagState(True, "db", "resolved")
                )
        assert len(manager._empress_lovely_care_reconcile_tasks) == 1
        coalesced = [
            r.getMessage()
            for r in caplog.records
            if "already in flight" in r.getMessage()
        ]
        # The first change scheduled the task; the other 49 were coalesced.
        assert len(coalesced) == 49, coalesced
        assert all(
            "state change coalesced" in message for message in coalesced
        ), coalesced

        # The in-flight task finishes ⇒ the set is empty again.
        release.set()
        assert await _settle(
            lambda: len(manager._empress_lovely_care_reconcile_tasks) == 0
        ), "the finished task was never discarded"

        # A NEW state change schedules a NEW task (the coalescing is not
        # a permanent lock-out).
        manager._on_empress_lovely_care_state_change(
            empress_lovely_care.FlagState(True, "db", "resolved")
        )
        assert len(manager._empress_lovely_care_reconcile_tasks) == 1
        release.set()
        assert await _settle(
            lambda: len(manager._empress_lovely_care_reconcile_tasks) == 0
        )

    @pytest.mark.asyncio
    async def test_fifty_unreadable_consults_schedule_at_most_one_reconcile(
        self, engine, svc, monkeypatch
    ) -> None:
        """The END-TO-END leg: the reconcile must not feed itself.

        The flag service is UNBOUND ⇒ every consult is UNREADABLE ⇒ the
        real callback fires. The reconcile's OWN consult must not
        schedule another reconcile.
        """
        repo = _Repo(engine)
        manager = _FakeManager(repo)
        calls: list[int] = []
        real_reconcile = manager._reconcile_empress_lovely_care_schedule

        async def _counting() -> None:
            calls.append(1)
            await real_reconcile()

        monkeypatch.setattr(
            manager, "_reconcile_empress_lovely_care_schedule", _counting
        )
        # A bound service with a SILENT baseline resolving OFF, then a
        # broken reader: the first unreadable consult is a TRANSITION
        # (source change) and notifies ⇒ the reconcile is scheduled ONCE.
        empress_lovely_care.bind_settings_service(svc)
        await empress_lovely_care.is_empress_lovely_care_enabled()  # silent baseline resolving OFF

        def _boom(*a, **k):
            raise RuntimeError("boom")

        monkeypatch.setattr(svc, "get_overrides", _boom)
        empress_lovely_care.invalidate_cache()
        for _ in range(50):
            await empress_lovely_care.is_empress_lovely_care_enabled()
        assert await _settle(lambda: len(calls) >= 1), (
            "the unreadable consult never scheduled a reconcile"
        )
        # Let any (self-sustaining) successor run.
        await _sleep(0.05)
        assert len(calls) == 1, calls


class TestMetricGate:
    """The condition through the REAL parser + evaluator."""

    @pytest.fixture(autouse=True)
    def _reset_gauge(self):
        from daemon.services.metrics_query.wiring import w2

        w2.workers_busy.reset()
        yield
        w2.workers_busy.reset()

    def _decide(self):
        condition = parse_condition(reg.EMPRESS_LOVELY_CARE_SWEEP.condition)
        return evaluate(condition, reader=default_reader)

    @pytest.mark.parametrize("busy", [0])
    def test_the_row_fires_while_the_system_is_idle(self, busy) -> None:
        """The FIRE side of the ordered boundary (``lt 1`` ⇒ only 0).

        The Emperor's 2027-01-01 order moved the threshold ``3 -> 1``,
        so the FIRE window shrank to a SINGLE value: only an idle
        ensemble (zero busy workers) fires the row. The skip side
        starts at 1 (``test_the_row_skips_at_one_busy_worker``).
        """
        from daemon.services.metrics_query.wiring import w2

        w2.workers_busy.set(busy, pool="worker")
        decision = self._decide()
        assert decision.decision == "fire", decision.detail
        assert decision.observed == float(busy)

    @pytest.mark.parametrize("busy", [1, 2, 3])
    def test_the_row_skips_at_one_busy_worker(self, busy) -> None:
        """The SKIP side of the ordered boundary (``lt 1`` ⇒ skips at 1+).

        Three cases where the old boundary had ONE: the ordered
        boundary is TIGHTER, so the skip window starts at 1 and is
        pinned at 1, 2 AND 3.
        """
        from daemon.services.metrics_query.wiring import w2

        w2.workers_busy.set(busy, pool="worker")
        decision = self._decide()
        assert decision.decision == "skip", decision.detail
        assert decision.reason == "comparison_false"

    def test_a_never_published_gauge_never_fires(self) -> None:
        """``metric_never_published`` ⇒ CLOSED ⇒ the row never fires."""
        from daemon.services.metrics_query.wiring import w2

        assert w2.workers_busy.last_publish_monotonic() == 0
        value, age, reason = default_reader("ensemble_workers_busy")
        assert reason == "metric_never_published"
        decision = self._decide()
        assert decision.decision == "skip", decision.detail
        assert decision.reason == "no_data_closed"
        assert decision.detail["on_no_data"] == "closed"


# ── the BOOT CHAIN (the adapter arms from the POST-SEED row) ─────────────


class TestTheBootChainArmsFromThePostSeedRow:
    """THE BOOT-CHAIN LEG — the effect reaches the ADAPTER at the next boot.

    ``_patch_seams`` stubs ``scheduling_service._rebuild_register_start``
    with a recorder, so no leg above builds the REAL adapter from the
    post-seed row — the claim "the order reaches the adapter at the NEXT
    BOOT, no separate restart, no env write" is carried by code
    structure alone. This sibling leg pins the chain END TO END:

        InstanceManager._reconcile_empress_lovely_care_schedule
          → re-reads the row via ``_sysseeder.find_system_row`` (POST-SEED)
          → ``self._ensure_empress_lovely_care_adapter_started(source_id, row)``
          → ``scheduling_service._rebuild_register_start(source_id, row)``
          → ``registry._create_adapter_from_config(row)`` → the REAL
            ``SchedulerAdapter`` (condition + cron parsed from THAT row).

    The boot pass is driven in its EXACT order — the seeder (its first
    call), then the reconcile (its second call) — mirroring
    ``_boot_pass`` with assertions between the two halves. The arm
    recorder captures the row ARGUMENT it is handed; the REAL adapter
    is built from THAT captured row (never a hand-made dict).
    """

    @pytest.mark.asyncio
    async def test_the_adapter_arms_from_the_post_seed_row(
        self, engine, svc, monkeypatch
    ) -> None:
        """A PRE-ORDER row (threshold 3, hourly cron) arms with the
        ORDERED condition and the ARMED cron after ONE boot pass.

        The ADAPTER assertions LEAD: on a tree whose registry still
        carries the pre-order values, the armed adapter would carry
        threshold 3.0 and the hourly cron — this leg names THAT failure
        first (a leg that passes on both trees proves NOTHING).
        """
        from daemon.sources.adapters.scheduler import SchedulerAdapter

        registry = _FakeRegistry()
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)
        member = reg.EMPRESS_LOVELY_CARE_SWEEP

        # The flag is ARMED FIRST — BEFORE the row exists — through the
        # boot record (the same arming the cold-boot leg uses), so the
        # reconcile takes the ON branch and ARMS the adapter. The boot
        # re-verify notifies the write-path callback, which schedules
        # ONE reconcile task; with no row present that task is a no-op.
        # It MUST be drained before the row is created — otherwise it
        # races the explicit boot pass below (flipping the row's
        # ``enabled`` mid-seeder, run-order dependent).
        monkeypatch.setenv("Empress_Lovely_Care", "true")
        svc.set_override(MANAGED_KEY, True, updated_by="operator")
        record = settings_service.resolve(
            MANAGED_KEY,
            settings_service.get_settings_resolution_snapshot(),
            db_overrides=svc.get_overrides(),
        )
        assert record["source"] == "db"
        settings_service.set_last_applied_resolution({MANAGED_KEY: record})
        state = await empress_lovely_care.reverify_at_boot()
        assert state.enabled is True
        assert state.source == "db"

        pending = [
            t
            for t in list(manager._empress_lovely_care_reconcile_tasks)
            if not t.done()
        ]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        assert await _settle(
            lambda: not manager._empress_lovely_care_reconcile_tasks
        ), "the arm's write-path reconcile never drained"

        # (a) A row carrying the PRE-ORDER values — threshold 3, hourly.
        stale = dict(member.expected_config())
        stale["condition"] = {**stale["condition"], "threshold": 3}
        stale["schedule"] = "0 * * * *"
        repo.create_source_config(
            source_type="scheduler",
            name=member.label,
            config=stale,
            enabled=False,
            autostart=True,
            system_owned=True,
        )
        pre_row = repo.get_source_config(_empress_row(repo).source_id)
        assert pre_row.config["condition"]["threshold"] == 3, pre_row.config
        assert pre_row.config["schedule"] == "0 * * * *", pre_row.config

        # MY OWN recorder on the rebuild seam — it captures the row
        # ARGUMENT the real arm path hands to the adapter builder
        # (``registry._create_adapter_from_config(row)``).
        captured: list[tuple[str, object]] = []

        async def _recording_rebuild(source_id, row):
            captured.append((source_id, row))
            return True

        monkeypatch.setattr(
            scheduling_service, "_rebuild_register_start", _recording_rebuild
        )

        # (b) The boot pass, in its EXACT order — mirroring
        # ``_boot_pass`` — with the recorder armed from the start: the
        # seeder's repair (its FIRST call) rewrites the row to the
        # ORDERED values, and the seeder never arms (``start=False``).
        outcomes = await seeder.ensure_all_system_schedules(manager, start=False)
        outcome = outcomes[member.key]
        assert captured == [], "the seeder must not arm the adapter"

        # (c) The reconcile (its SECOND call) arms the adapter from the
        # POST-SEED row — the reconcile re-reads the row AFTER the
        # seeder ran and hands THAT row to the rebuild seam.
        await manager._reconcile_empress_lovely_care_schedule()
        assert len(captured) == 1, captured
        armed_source_id, armed_row = captured[0]
        assert armed_source_id == pre_row.source_id
        assert armed_row is not None

        # (d) The REAL adapter, built from the CAPTURED row exactly as
        # the real arm path builds it (``_create_adapter_from_config``).
        async def _noop(_message) -> None:
            return None

        adapter = SchedulerAdapter(config=armed_row, on_message=_noop)
        assert adapter._condition is not None
        assert adapter._condition.threshold == 1.0, adapter._condition
        assert adapter._condition.op == "lt"
        assert adapter._condition.metric == "ensemble_workers_busy"
        assert adapter._condition.on_no_data == "closed"
        # The ARMED cron — every two hours, not hourly.
        assert adapter._cron_expression == "0 */2 * * *", adapter._cron_expression
        assert adapter._schedule_type == SchedulerAdapter.SCHEDULE_TYPE_CRON

        # The supporting chain pins: the CAPTURED row is the POST-SEED
        # row (never a hand-made dict), and the seeder's repair is what
        # produced it.
        assert outcome.action == seeder.ACTION_CONVERGED, outcome.as_log()
        assert {"condition", "schedule"} <= set(outcome.drift), outcome.drift
        assert armed_row.config["condition"]["threshold"] == 1, armed_row.config
        assert armed_row.config["schedule"] == "0 */2 * * *", armed_row.config
        assert armed_row.config.get("system_key") == member.key
        post_row = repo.get_source_config(pre_row.source_id)
        assert post_row.config["condition"]["threshold"] == 1, post_row.config
        assert post_row.config["schedule"] == "0 */2 * * *", post_row.config
        assert post_row.enabled is True

    def test_the_reconcile_re_reads_the_row_before_the_arm_call(self) -> None:
        """SOURCE ORDER inside the reconcile: the row RE-READ
        (``find_system_row``) appears BEFORE the arm call
        (``_ensure_empress_lovely_care_adapter_started``) — the adapter
        can only ever be armed from the POST-SEED row."""
        source = inspect.getsource(
            InstanceManager._reconcile_empress_lovely_care_schedule
        )
        reread_at = source.index("find_system_row")
        arm_at = source.index("_ensure_empress_lovely_care_adapter_started")
        assert reread_at < arm_at


# ── the boot order (the structural pin) ──────────────────────────────────


def test_the_boot_order_is_seed_then_reconcile() -> None:
    """``initialize()`` seeds FIRST, then reconciles (the boot order)."""
    source = inspect.getsource(InstanceManager.initialize)
    seed_at = source.index("ensure_all_system_schedules")
    reconcile_at = source.index("_reconcile_empress_lovely_care_schedule")
    assert seed_at < reconcile_at


def test_the_real_manager_subscribes_at_construction() -> None:
    """The callback is registered ONCE, in ``__init__`` (never in
    ``initialize()`` — a re-initialize must not subscribe twice)."""
    init_source = inspect.getsource(InstanceManager.__init__)
    assert "register_state_callback" in init_source
    assert "register_state_callback" not in inspect.getsource(
        InstanceManager.initialize
    )


def test_the_boot_call_site_is_inside_initialize() -> None:
    """The reconcile is called from ``initialize()`` (not elsewhere)."""
    source = pathlib.Path(
        "daemon/manager.py"
    ).read_text(encoding="utf-8")
    assert "await self._reconcile_empress_lovely_care_schedule()" in source


# ── N1 positive pin — mid-reconcile flip schedules one follow-up ────────


class TestMidReconcileFlipFollowup:
    """A single real mid-reconcile flip schedules exactly one follow-up.

    The reconcile's bounded re-check (wave 6) compares the flag state
    captured at the START of the reconcile against the CACHED state at
    the FINISH: when they differ (the flag flipped while the reconcile
    was in flight) exactly ONE follow-up reconcile is scheduled, which
    then applies the flipped state. With NO flip, zero follow-ups.

    This pin drives the REAL ``_reconcile_empress_lovely_care_schedule`` — only
    the flag resolver (one flip: True on the first consult, False on
    every later read) and the scheduling-service seams are patched.
    """

    @pytest.mark.asyncio
    async def test_a_single_mid_reconcile_flip_schedules_one_followup(
        self, engine, monkeypatch
    ) -> None:
        import daemon.services.empress_lovely_care as el

        registry = _FakeRegistry()
        seams = _patch_seams(monkeypatch, registry)
        repo = _Repo(engine)
        manager = _FakeManager(repo, registry)

        # The flag resolver flips ONCE: True on the first consult, then
        # stable False on every later read.
        counter = {"n": 0}

        async def _fake_resolve(*a, **k):
            counter["n"] += 1
            if counter["n"] == 1:
                return el.FlagState(True, "env", "resolved")
            return el.FlagState(False, "env", "resolved")

        monkeypatch.setattr(el, "_resolve_state", _fake_resolve)

        # Simulate the mid-reconcile flip: the cache is invalidated while
        # the (want=True) reconcile is in flight, so the finish-time
        # cached state differs from the state captured at the start.
        orig_rebuild = scheduling_service._rebuild_register_start

        async def _rebuild_with_invalidate(source_id, row):
            await orig_rebuild(source_id, row)
            el.invalidate_cache()

        monkeypatch.setattr(
            scheduling_service, "_rebuild_register_start", _rebuild_with_invalidate
        )

        # Count real reconcile invocations.
        calls: list[int] = []
        real_reconcile = manager._reconcile_empress_lovely_care_schedule

        async def _counting() -> None:
            calls.append(1)
            await real_reconcile()

        monkeypatch.setattr(
            manager, "_reconcile_empress_lovely_care_schedule", _counting
        )

        # Seed the row, then run the reconcile (the "initial" invocation).
        await _boot_pass(manager)

        # Settle so the scheduled follow-up runs.
        assert await _settle(lambda: len(calls) >= 2), (
            "the follow-up reconcile never ran"
        )
        await _sleep(0.05)

        assert len(calls) == 2, calls
        row = _empress_row(repo)
        assert row.enabled is False, "the row must end in the flipped state"
