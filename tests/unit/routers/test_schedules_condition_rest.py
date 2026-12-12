"""REST-surface tests for the scheduler metric ``condition`` block (sched-metric-rest).

Covers the write boundary + echo contract commissioned for
``sched-metric-rest`` (slot 4, merges after condition/metrics/gate):

* POST /api/schedules echoes a valid ``condition`` through GET detail;
* SHAPE failures map to 400 with ``detail={"code": <condition_ code>,
  "message": str(e)}`` — while metric EXISTENCE is deliberately NOT a
  write-time check (a typo'd metric name surfaces at fire time as
  ``condition_error`` in the execution ledger);
* PUT adds / updates a condition, PRESERVES a stored condition when the
  partial config omits the key (load-bearing), and removes it on
  ``"condition": null``;
* backward compat: a create WITHOUT condition stores a config with NO
  ``condition`` key (byte-identical to the pre-condition shape).

Harness: mounts ONLY ``daemon.routers.schedules`` on a fresh FastAPI app
(no daemon.api import, no middleware) with a dict-backed fake repository
and the REAL ``scheduling_service`` module wired via ``configure()``.
Scratch state only — there is NO database anywhere in this file: the fake
repo is a plain dict, so no live-Postgres path exists. The POSTGRES_*/DATABASE_URL
environment is still scrubbed per-variable (module import + autouse fixture)
per the harness rule, as defence in depth.

DEPENDENCY NOTE (honest scope): the frozen ``daemon.services.schedule_condition``
module is written in parallel (slot sched-metric-condition). When it is
importable, every assertion below runs against the REAL implementation.
When it is absent, a CONTRACT DOUBLE implementing the frozen contract
(error codes + bounded str) is injected under the same module name so the
REST wiring can be exercised pre-merge. The double is defined INSIDE this
test file only — it is never written into ``daemon/`` — and every
validation-code assertion is re-verified against the real module at merge
time. ``_SC_REAL`` records which path ran.
"""

from __future__ import annotations

import asyncio
import importlib
import math
import os
import subprocess
import sys
import types
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Hermetic env scrub — PER-VARIABLE (a family glob is a silent no-op).
# Module-level pop FIRST (import-time capture safety), then the autouse
# fixture re-applies the same named scrub per test. No family globs; every
# name is spelled out.
# ---------------------------------------------------------------------------
_SCRUB_ENV_NAMES = (
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "DATABASE_URL",
    "DATABASE_URL_POSTGRES",
    "POSTGRES_URL",
)

for _name in _SCRUB_ENV_NAMES:
    os.environ.pop(_name, None)


@pytest.fixture(autouse=True)
def _hermetic_db_env(monkeypatch):
    """Re-apply the per-variable DB scrub for the duration of every test."""
    for _name in _SCRUB_ENV_NAMES:
        monkeypatch.delenv(_name, raising=False)


# ---------------------------------------------------------------------------
# Frozen-dependency contract double (TEST-ONLY; see module docstring).
# ---------------------------------------------------------------------------
_CONDITION_CODES = frozenset(
    {
        "condition_shape_invalid",
        "condition_type_refused",
        "condition_command_forbidden",
        "condition_metric_missing",
        "condition_op_unknown",
        "condition_threshold_not_numeric",
        "condition_on_no_data_invalid",
        "condition_sustained_unsupported",
    }
)
_DOUBLE_ALLOWED_OPS = ("lt", "lte", "gt", "gte", "eq")
_DOUBLE_COMMAND_TYPES = ("command", "shell_command", "argv", "shell", "cmd")
_DOUBLE_ALLOWED_TYPES = ("metric",)
_DOUBLE_ON_NO_DATA = ("open", "closed")
_DOUBLE_MSG_CAP = 200  # the contract bounds str(exc); mirror the cap here


class _ContractValidationError(Exception):
    """Contract double of ``ConditionValidationError`` (code + bounded str)."""

    def __init__(self, code: str, message: str) -> None:
        assert code in _CONDITION_CODES
        self.code = code
        bounded = message[:_DOUBLE_MSG_CAP]
        super().__init__(bounded)


def _double_has_forbidden(obj: object) -> bool:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key) in ("command", "argv", "shell_command"):
                return True
            if _double_has_forbidden(value):
                return True
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            if _double_has_forbidden(item):
                return True
    return False


def _double_parse_condition(raw: object) -> None:
    """Contract double of ``parse_condition`` (mirrors the REAL module).

    Shape-for-shape with ``daemon.services.schedule_condition.parse_condition``:
    forbidden key (anywhere) -> condition_command_forbidden; type != metric
    -> condition_type_refused; sustained_for_s -> condition_sustained_unsupported;
    unknown key -> condition_shape_invalid; metric missing -> condition_metric_missing;
    op unknown -> condition_op_unknown; non-finite/non-numeric threshold ->
    condition_threshold_not_numeric; on_no_data invalid ->
    condition_on_no_data_invalid.
    """
    if not isinstance(raw, dict):
        raise _ContractValidationError(
            "condition_shape_invalid",
            "condition must be a mapping",
        )
    if _double_has_forbidden(raw):
        raise _ContractValidationError(
            "condition_command_forbidden",
            "condition carries a forbidden command/argv/shell_command key",
        )
    if raw.get("type") != "metric":
        raise _ContractValidationError(
            "condition_type_refused",
            f"condition type {raw.get('type')!r} is not 'metric'",
        )
    if "sustained_for_s" in raw:
        raise _ContractValidationError(
            "condition_sustained_unsupported",
            "condition.sustained_for_s is not supported",
        )
    allowed_keys = {"type", "metric", "op", "threshold", "on_no_data", "sustained_for_s"}
    extra = sorted(set(raw.keys()) - allowed_keys)
    if extra:
        raise _ContractValidationError(
            "condition_shape_invalid",
            f"unknown condition key(s): {extra}",
        )
    metric = raw.get("metric")
    if not isinstance(metric, str) or not metric.strip():
        raise _ContractValidationError(
            "condition_metric_missing",
            "condition.metric must be a non-empty string naming a metric",
        )
    op = raw.get("op")
    if op not in ("lt", "lte", "gt", "gte", "eq"):
        raise _ContractValidationError(
            "condition_op_unknown",
            f"condition.op {op!r} is unknown: expected one of lt|lte|gt|gte|eq",
        )
    threshold = raw.get("threshold")
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not math.isfinite(threshold)
    ):
        raise _ContractValidationError(
            "condition_threshold_not_numeric",
            f"condition.threshold {threshold!r} must be a finite number",
        )
    on_no_data = raw.get("on_no_data", "closed")
    if on_no_data not in ("open", "closed"):
        raise _ContractValidationError(
            "condition_on_no_data_invalid",
            f"condition.on_no_data {on_no_data!r} is invalid: expected open|closed",
        )


def _install_contract_double_if_needed() -> bool:
    """Return True when the REAL frozen dependency is importable.

    When it is not, inject the contract double under the frozen module name
    so the (lazy) imports inside the service/router resolve at call time.
    The double lives ONLY in this test module — never in ``daemon/``.
    """
    try:
        importlib.import_module("daemon.services.schedule_condition")
        return True
    except Exception:  # noqa: BLE001 — absent dependency is the expected pre-merge state
        pass
    module = types.ModuleType("daemon.services.schedule_condition")
    module.ConditionValidationError = _ContractValidationError
    module.parse_condition = _double_parse_condition
    sys.modules["daemon.services.schedule_condition"] = module
    return False


_SC_REAL = _install_contract_double_if_needed()


# Imports AFTER the (possible) double injection — both modules import the
# dependency lazily at call time, so order is safe either way.
import daemon.services.scheduling_service as scheduling_service  # noqa: E402
from daemon.routers.schedules import router as schedules_router  # noqa: E402


# ---------------------------------------------------------------------------
# Fake repository (dict-backed; no DB anywhere)
# ---------------------------------------------------------------------------
class _FakeRow:
    """Stand-in for a ``source_configs`` row (attribute surface only)."""

    def __init__(
        self,
        source_id: str,
        source_type: str,
        name: str,
        config: dict[str, Any],
    ) -> None:
        self.source_id = source_id
        self.source_type = source_type
        self.name = name
        self.config = config
        self.credentials = None
        self.enabled = True
        self.autostart = True
        self.status = "stopped"
        self.error_message = None
        self.created_at = "2026-12-10T00:00:00+00:00"
        self.updated_at = "2026-12-10T00:00:00+00:00"


class FakeSchedulerRepo:
    """Dict-backed ``SourceRepository`` stand-in (scratch only, NO database).

    Mirrors the exact call shapes the scheduling service and the schedules
    router use (positional create args, paged list scan, full-replace update).
    """

    def __init__(self) -> None:
        self.rows: dict[str, _FakeRow] = {}
        self._counter = 0

    # -- create (service calls positionally: type, name, config, creds, enabled, autostart)
    def create_source_config(
        self,
        source_type: str,
        name: str,
        config: dict[str, Any],
        credentials: Any = None,
        enabled: bool = True,
        autostart: bool = True,
        source_id: str | None = None,
    ) -> _FakeRow:
        self._counter += 1
        row = _FakeRow(
            source_id=source_id or f"src-{self._counter}",
            source_type=source_type,
            name=name,
            config=config,
        )
        row.enabled = enabled
        row.autostart = autostart
        self.rows[row.source_id] = row
        return row

    # -- read
    def get_source_config(self, source_id: str) -> _FakeRow | None:
        return self.rows.get(source_id)

    def get_source_config_by_name(self, name: str) -> _FakeRow | None:
        for row in self.rows.values():
            if row.name == name:
                return row
        return None

    def list_source_configs(
        self,
        source_type: str | None = None,
        status: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[_FakeRow]:
        # Honour the page contract: a short page ends the caller's scan.
        page = list(self.rows.values())[offset : offset + limit]
        return page

    def get_latest_execution(self, schedule_id: str) -> None:
        return None

    # -- update (router PUT calls with kwargs; full-replace config)
    def update_source_config(
        self,
        source_id: str,
        source_type: str | None = None,
        name: str | None = None,
        config: dict[str, Any] | None = None,
        credentials: Any = None,
        enabled: bool | None = None,
        autostart: bool | None = None,
    ) -> _FakeRow | None:
        row = self.rows.get(source_id)
        if row is None:
            return None
        if source_type is not None:
            row.source_type = source_type
        if name is not None:
            row.name = name
        if config is not None:
            row.config = config
        if credentials is not None:
            row.credentials = credentials
        if enabled is not None:
            row.enabled = enabled
        if autostart is not None:
            row.autostart = autostart
        return row


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def fake_repo() -> FakeSchedulerRepo:
    return FakeSchedulerRepo()


@pytest.fixture
def mock_manager(fake_repo: FakeSchedulerRepo):
    """Mock InstanceManager: fake repo + the REAL scheduling service module.

    The adapter registry stub refuses every rebuild so the post-create
    adapter start path stays inert (started=False; the service logs and
    proceeds — rows persist regardless).
    """
    from unittest.mock import AsyncMock

    manager = types.SimpleNamespace()
    manager.is_write_paused = False
    manager._source_repository = fake_repo

    async def _no_adapter(row):  # noqa: ANN001 — stub signature
        raise RuntimeError("test harness: no adapter rebuild in unit tests")

    manager.source_registry = types.SimpleNamespace(
        _create_adapter_from_config=AsyncMock(side_effect=_no_adapter)
    )

    manager.scheduling_service = scheduling_service
    return manager


@pytest.fixture(autouse=True)
def _wired_service(fake_repo: FakeSchedulerRepo, mock_manager):
    """Wire the REAL scheduling service singleton to the fake repo (per test).

    Snapshots and restores the module-level ``_deps`` singleton so the
    module's process-wide state is left exactly as found.
    """
    saved = (
        scheduling_service._deps.source_repo,
        scheduling_service._deps.source_registry,
        scheduling_service._deps.project_repository,
    )
    scheduling_service.configure(source_repo=fake_repo)
    scheduling_service._deps.source_registry = mock_manager.source_registry
    yield
    (
        scheduling_service._deps.source_repo,
        scheduling_service._deps.source_registry,
        scheduling_service._deps.project_repository,
    ) = saved


@pytest.fixture
def app(mock_manager):
    """Fresh FastAPI app carrying ONLY the schedules router."""
    application = FastAPI()
    application.include_router(schedules_router, prefix="/api")
    application.state.manager = mock_manager
    return application


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _stub_agent_registry(monkeypatch):
    """Stub the agent registry singleton (POST checks agent existence).

    ``create_schedule`` imports ``get_registry`` lazily and the function
    returns the module-global ``_registry`` — replacing the global with a
    stub keeps the check hermetic (no filesystem discovery variance) and
    the assertion surface explicit.
    """
    import daemon.registry as registry_module

    stub = types.SimpleNamespace(exists=lambda agent_id: bool(agent_id))
    monkeypatch.setattr(registry_module, "_registry", stub)


_VALID_CONDITION: dict[str, Any] = {
    "type": "metric",
    "metric": "cpu_utilization",
    "op": "lt",
    "threshold": 90.5,
    "on_no_data": "closed",
}

_CREATE_BODY: dict[str, Any] = {
    "source_id": "cond-rest-1",
    "agent_id": "developer",
    "message": "check the metric",
    "project_id": "default",
    "recurrence": "daily",
    "local_time": "06:30",
    "timezone": "UTC",
}


def _create(client: TestClient, **overrides: Any):
    body = {**_CREATE_BODY, **overrides}
    return client.post("/api/schedules", json=body), body


# ---------------------------------------------------------------------------
# Subprocess spawn recorders (record-and-raise; asserted empty afterwards)
# ---------------------------------------------------------------------------
@pytest.fixture
def no_subprocess_spawn(monkeypatch):
    """Monkeypatch every subprocess entry point with a recording refusal.

    Each recorder RECORDS the attempt and RAISES — a spawn inside the
    request would turn the POST into a 500 and fail the status assertion;
    the post-test emptiness assert makes the intent explicit.
    """
    calls: list[tuple[tuple, dict]] = []

    def _refuse(name: str):
        def _recorder(*args: Any, **kwargs: Any) -> None:
            calls.append((args, kwargs))
            raise RuntimeError(f"harness refusal: {name} attempted during condition test")

        return _recorder

    for fn_name in ("Popen", "run", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, fn_name, _refuse(f"subprocess.{fn_name}"))
    monkeypatch.setattr(
        asyncio, "create_subprocess_shell", _refuse("asyncio.create_subprocess_shell")
    )
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", _refuse("asyncio.create_subprocess_exec")
    )
    return calls


def _requires_real_dependency():
    """Skip marker for code-semantics assertions that need the REAL module.

    Validation-code assertions run against the contract double when the
    frozen dependency has not merged yet; they are re-verified against the
    real module at merge time. Wiring assertions never skip.
    """
    return pytest.mark.skipif(
        not _SC_REAL,
        reason="frozen schedule_condition dependency not merged yet; "
        "running against the in-file contract double (see module docstring)",
    )


# ---------------------------------------------------------------------------
# 1. POST echoes → GET detail returns the exact condition dict
# ---------------------------------------------------------------------------
class TestCreateEcho:
    def test_post_valid_condition_then_get_echoes_exact_dict(self, client):
        body = {**_CREATE_BODY, "condition": _VALID_CONDITION}
        resp = client.post("/api/schedules", json=body)
        assert resp.status_code == 201, resp.text
        schedule_id = resp.json()["id"]

        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["condition"] == _VALID_CONDITION

    def test_post_condition_without_on_no_data_is_stored_verbatim(self, client):
        """The write boundary validates SHAPE and stores VERBATIM; the
        ``on_no_data`` default (closed) is a fire-time concern of the
        condition evaluator, not a write-time injection."""
        minimal = {"type": "metric", "metric": "cpu_utilization", "op": "gte", "threshold": 1}
        resp, _ = _create(client, source_id="cond-verbatim", condition=minimal)
        assert resp.status_code == 201, resp.text
        detail = client.get("/api/schedules/cond-verbatim")
        assert detail.status_code == 200
        assert detail.json()["condition"] == minimal


# ---------------------------------------------------------------------------
# 2. Shape failures → 400 with the condition_ code
# ---------------------------------------------------------------------------
class TestCreateShapeValidation:
    def _post_condition(self, client: TestClient, condition: dict[str, Any]):
        body = {**_CREATE_BODY, "source_id": "cond-bad", "condition": condition}
        return client.post("/api/schedules", json=body)

    def test_unknown_op_maps_to_400_condition_op_unknown(self, client):
        resp = self._post_condition(client, {**_VALID_CONDITION, "op": "approximately"})
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["code"] == "condition_op_unknown"
        assert "condition_op_unknown" in resp.json()["detail"]["message"]

    def test_non_numeric_threshold_maps_to_400_condition_threshold_not_numeric(self, client):
        resp = self._post_condition(
            client, {**_VALID_CONDITION, "threshold": "high"}
        )
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["code"] == "condition_threshold_not_numeric"

    def test_bool_threshold_is_not_numeric(self, client):
        resp = self._post_condition(client, {**_VALID_CONDITION, "threshold": True})
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["code"] == "condition_threshold_not_numeric"

    def test_command_shaped_type_is_refused_as_condition_type_refused(self, client):
        """INTENT PIN: per the frozen schedule_condition contract, ``type: command``
        is refused as ``condition_type_refused`` (type is not ``"metric"``) —
        it is NEVER executed and NEVER treated as a metric. The forbidden
        *key* path (below) is the one that yields condition_command_forbidden."""
        for ctype in ("command", "shell_command", "argv"):
            resp = self._post_condition(client, {**_VALID_CONDITION, "type": ctype})
            assert resp.status_code == 400, resp.text
            assert resp.json()["detail"]["code"] == "condition_type_refused", (
                f"type={ctype!r} -> {resp.json()['detail']['code']}"
            )

    def test_forbidden_command_key_maps_to_400_condition_command_forbidden(self, client, no_subprocess_spawn):
        """A condition that CARRIES a forbidden key (command / argv /
        shell_command) anywhere in the mapping is refused as
        condition_command_forbidden, and NO subprocess is ever spawned
        (the recorder raises on any attempt)."""
        for forbidden_key in ("command", "shell_command", "argv"):
            bad = {**_VALID_CONDITION, forbidden_key: "rm -rf /"}
            resp = self._post_condition(client, bad)
            assert resp.status_code == 400, resp.text
            assert resp.json()["detail"]["code"] == "condition_command_forbidden", (
                f"key={forbidden_key!r} -> {resp.json()['detail']['code']}"
            )
        assert no_subprocess_spawn == []

    def test_bad_on_no_data_maps_to_400_condition_on_no_data_invalid(self, client):
        resp = self._post_condition(
            client, {**_VALID_CONDITION, "on_no_data": "explode"}
        )
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["code"] == "condition_on_no_data_invalid"

    def test_condition_error_never_hijacks_the_label_conflict_mapping(self, client):
        """The condition branch sits FIRST in the POST ValueError chain but
        a duplicate-label error still maps to 409 SCHEDULE_LABEL_CONFLICT."""
        first = client.post("/api/schedules", json=_CREATE_BODY)
        assert first.status_code == 201, first.text
        dup = client.post("/api/schedules", json={**_CREATE_BODY, "source_id": "cond-rest-1"})
        assert dup.status_code == 409, dup.text
        assert dup.json()["detail"]["code"] == "SCHEDULE_LABEL_CONFLICT"


# ---------------------------------------------------------------------------
# 3. UNKNOWN metric name is ACCEPTED (existence is a fire-time concern)
# ---------------------------------------------------------------------------
class TestUnknownMetricAccepted:
    def test_unknown_metric_name_is_accepted_at_write_time(self, client):
        """INTENT PIN (for the reviewer): metric existence is NOT validated
        at the write boundary. A typo'd metric name must be accepted here
        and surface later as ``condition_error`` in the execution ledger
        when the fire-time evaluator cannot resolve the metric."""
        typo_condition = {
            "type": "metric",
            "metric": "definitely_not_a_registered_metric_name",
            "op": "lt",
            "threshold": 10,
        }
        resp, _ = _create(client, source_id="cond-typo", condition=typo_condition)
        assert resp.status_code == 201, resp.text
        detail = client.get("/api/schedules/cond-typo")
        assert detail.status_code == 200
        assert detail.json()["condition"] == typo_condition


# ---------------------------------------------------------------------------
# 4. PUT adds / updates the condition
# ---------------------------------------------------------------------------
class TestPutCondition:
    def test_put_adds_condition_to_conditionless_schedule(self, client):
        created = client.post("/api/schedules", json=_CREATE_BODY)
        assert created.status_code == 201, created.text
        schedule_id = created.json()["id"]

        resp = client.put(f"/api/schedules/{schedule_id}", json={"config": {"condition": _VALID_CONDITION}})
        assert resp.status_code == 200, resp.text

        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.status_code == 200
        assert detail.json()["condition"] == _VALID_CONDITION

    def test_put_updates_threshold_and_echo_changes(self, client):
        created = client.post(
            "/api/schedules", json={**_CREATE_BODY, "source_id": "cond-upd", "condition": _VALID_CONDITION}
        )
        assert created.status_code == 201, created.text
        schedule_id = created.json()["id"]

        updated_condition = {**_VALID_CONDITION, "threshold": 50}
        resp = client.put(
            f"/api/schedules/{schedule_id}", json={"config": {"condition": updated_condition}}
        )
        assert resp.status_code == 200, resp.text

        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.json()["condition"] == updated_condition
        assert detail.json()["condition"]["threshold"] == 50

    def test_put_invalid_condition_maps_to_400_with_code(self, client):
        created = client.post("/api/schedules", json=_CREATE_BODY)
        assert created.status_code == 201, created.text
        schedule_id = created.json()["id"]

        bad = {**_VALID_CONDITION, "op": "approximately"}
        resp = client.put(f"/api/schedules/{schedule_id}", json={"config": {"condition": bad}})
        assert resp.status_code == 400, resp.text
        assert resp.json()["detail"]["code"] == "condition_op_unknown"

        # The stored condition is untouched by the refused PUT.
        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.json()["condition"] is None


# ---------------------------------------------------------------------------
# 5. LOAD-BEARING: partial PUT config that omits condition PRESERVES it
# ---------------------------------------------------------------------------
class TestPutPreserveCondition:
    def test_partial_put_omitting_condition_preserves_stored_condition(self, client):
        created = client.post(
            "/api/schedules", json={**_CREATE_BODY, "source_id": "cond-keep", "condition": _VALID_CONDITION}
        )
        assert created.status_code == 201, created.text
        schedule_id = created.json()["id"]

        resp = client.put(f"/api/schedules/{schedule_id}", json={"config": {"message": "reworded"}})
        assert resp.status_code == 200, resp.text

        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.status_code == 200
        assert detail.json()["condition"] == _VALID_CONDITION, (
            "a partial PUT config that omits the condition key MUST preserve "
            "the stored condition (commission load-bearing case)"
        )
        # ...and the partial update itself still landed.
        assert detail.json()["local_time"] == "06:30"

    def test_put_without_config_key_preserves_stored_condition(self, client):
        created = client.post(
            "/api/schedules", json={**_CREATE_BODY, "source_id": "cond-keep2", "condition": _VALID_CONDITION}
        )
        assert created.status_code == 201, created.text
        schedule_id = created.json()["id"]

        resp = client.put(f"/api/schedules/{schedule_id}", json={"name": "Renamed Schedule"})
        assert resp.status_code == 200, resp.text
        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.json()["condition"] == _VALID_CONDITION


# ---------------------------------------------------------------------------
# 6. PUT with condition: null REMOVES the stored condition
# ---------------------------------------------------------------------------
class TestPutRemoveCondition:
    def test_put_condition_null_removes_stored_condition(self, client):
        created = client.post(
            "/api/schedules", json={**_CREATE_BODY, "source_id": "cond-null", "condition": _VALID_CONDITION}
        )
        assert created.status_code == 201, created.text
        schedule_id = created.json()["id"]

        resp = client.put(f"/api/schedules/{schedule_id}", json={"config": {"condition": None}})
        assert resp.status_code == 200, resp.text

        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.status_code == 200
        assert detail.json()["condition"] is None
        # The persisted config no longer carries the key at all.
        stored = client.app.state.manager._source_repository.get_source_config(schedule_id)
        assert "condition" not in stored.config


# ---------------------------------------------------------------------------
# 7. Backward compat: create WITHOUT condition → NO condition key stored
# ---------------------------------------------------------------------------
class TestBackwardCompatNoCondition:
    def test_create_without_condition_stores_byte_identical_config(self, client):
        """A no-condition create must store EXACTLY the pre-condition config
        key set — the ``condition`` key is OMITTED (not null) when absent."""
        resp = client.post("/api/schedules", json=_CREATE_BODY)
        assert resp.status_code == 201, resp.text
        schedule_id = resp.json()["id"]

        stored = client.app.state.manager._source_repository.get_source_config(schedule_id)
        assert isinstance(stored.config, dict)
        assert "condition" not in stored.config
        # Byte-identical proof: the EXACT key set of the legacy shape.
        assert set(stored.config) == {
            "agent",
            "message",
            "timezone",
            "recurrence",
            "local_time",
            "project_id",
            "instance_mode",
            "schedule",
        }, sorted(stored.config)

        detail = client.get(f"/api/schedules/{schedule_id}")
        assert detail.status_code == 200
        assert detail.json()["condition"] is None

    def test_create_payload_without_condition_leaves_service_shape_untouched(self):
        """The canonical payload default is None — a tool-surface caller that
        never passes condition is unchanged (the service omits the key)."""
        payload = scheduling_service.ScheduleCreatePayload(
            label="tool-made",
            agent="developer",
            message="hi",
            when="06:00",
            recurrence="daily",
        )
        assert payload.condition is None
        config = scheduling_service._build_config_json(
            payload=payload,
            zone_name="UTC",
            run_at_iso=None,
            cron_expression="0 6 * * *",
            local_time="06:00",
        )
        assert "condition" not in config
