"""A1 — the generic system-owned schedule ROW-CLASS chokepoint.

Pins ``daemon/services/schedule_row_class.py``:

* the CLASS RULE — owner class "system" iff ``system_owned is True`` OR
  ``config["system_key"]`` is a non-empty string (EITHER signal; strict
  ``is True`` on the flag — a truthy test-double attribute is not it);
* the CLOSED VOCABULARY — one typed reason code per refused verb family,
  the run-now fence taxonomy, and the total set (no code outside it);
* the typed refusal — ``SystemScheduleRefused`` (a
  ``SystemOwnedScheduleError`` so every legacy ``except`` keeps working),
  carrying ``code`` / ``verb`` / ``system_key`` / ``source_id``;
* the operator override — the ONE env escape, allow + WARN;
* create-as-system refusal + the run-now refusal classifier.

SAFETY FENCE: pure unit tests — SimpleNamespace doubles only; no DB, no
daemon boot.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from daemon.services.schedule_row_class import (
    CODE_CANCEL,
    CODE_CONDITION_EDIT,
    CODE_CONFIG_REPLACE,
    CODE_CREATE_AS_SYSTEM,
    CODE_DELETE,
    CODE_ENABLE_DISABLE,
    CODE_PAUSE,
    CODE_RESUME,
    CODE_RUN_NOW_BACKOFF,
    CODE_RUN_NOW_CONFIG_DEGRADED,
    CODE_RUN_NOW_FENCE_REFUSED,
    CODE_RUN_NOW_LANE_IN_FLIGHT,
    CODE_RUN_NOW_LANE_WINDOW,
    CODE_RUN_NOW_NOT_AUTHORISED,
    CODE_RUN_NOW_NOT_PERMITTED,
    CODE_RUN_NOW_UNAVAILABLE,
    CODE_START,
    CODE_STOP,
    CODE_UPDATE,
    OWNER_AGENT,
    OWNER_SYSTEM,
    REFUSAL_CODES,
    SYSTEM_OWNED_WRITE_OVERRIDE_ENV,
    VERB_REASON_CODES,
    SystemOwnedScheduleError,
    SystemScheduleRefused,
    assert_not_creating_system_row,
    assert_row_mutable,
    owner_class,
    refusal_code_for,
    run_now_refusal_code,
    is_system_owned_flag,
    is_system_row,
    system_key_of,
    system_owned_write_override_enabled,
)


def _row(
    *,
    system_owned: bool | object = False,
    config: dict | None = None,
    source_id: str = "backstop-1",
    name: str = "disk-watchdog-backstop",
) -> SimpleNamespace:
    return SimpleNamespace(
        source_id=source_id,
        name=name,
        source_type="scheduler",
        status="running",
        enabled=True,
        system_owned=system_owned,
        config=config if config is not None else {"agent": "ari"},
    )


@pytest.fixture(autouse=True)
def _no_override(monkeypatch):
    monkeypatch.delenv(SYSTEM_OWNED_WRITE_OVERRIDE_ENV, raising=False)


# ── the class rule ─────────────────────────────────────────────────────


def test_flag_true_classifies_system():
    assert is_system_row(_row(system_owned=True))
    assert owner_class(_row(system_owned=True)) == OWNER_SYSTEM


def test_system_key_classifies_system_without_the_flag():
    row = _row(system_owned=False, config={"system_key": "disk_watchdog_backstop_v1"})
    assert is_system_row(row)
    assert owner_class(row) == OWNER_SYSTEM
    assert system_key_of(row) == "disk_watchdog_backstop_v1"


def test_either_signal_suffices():
    assert is_system_row(_row(system_owned=True, config={}))
    assert is_system_row(_row(system_owned=False, config={"system_key": "k"}))


def test_neither_signal_is_agent():
    row = _row(system_owned=False, config={"agent": "ari"})
    assert not is_system_row(row)
    assert owner_class(row) == OWNER_AGENT
    assert system_key_of(row) is None


def test_strict_is_true_on_the_flag():
    # A truthy non-True attribute is NOT the protection flag.
    assert is_system_owned_flag(SimpleNamespace(system_owned="yes")) is False
    assert is_system_row(SimpleNamespace(system_owned=1, config={})) is False
    assert is_system_owned_flag(SimpleNamespace(system_owned=True)) is True


def test_blank_or_nonstring_system_key_is_not_identity():
    assert system_key_of(_row(config={"system_key": "   "})) is None
    assert system_key_of(_row(config={"system_key": 123})) is None
    assert system_key_of(SimpleNamespace(config=None)) is None
    assert system_key_of(SimpleNamespace()) is None
    assert not is_system_row(None)


# ── the closed vocabulary ──────────────────────────────────────────────


def test_one_reason_code_per_verb_family():
    assert VERB_REASON_CODES == {
        "create-as-system": CODE_CREATE_AS_SYSTEM,
        "update": CODE_UPDATE,
        "condition-edit": CODE_CONDITION_EDIT,
        "pause": CODE_PAUSE,
        "resume": CODE_RESUME,
        "stop": CODE_STOP,
        "start": CODE_START,
        "cancel": CODE_CANCEL,
        "delete": CODE_DELETE,
        "enable-disable-toggle": CODE_ENABLE_DISABLE,
        "config-replace": CODE_CONFIG_REPLACE,
        "run-now": CODE_RUN_NOW_FENCE_REFUSED,
    }


def test_run_now_taxonomy_is_inside_the_closed_set():
    expected = {
        CODE_RUN_NOW_FENCE_REFUSED,
        CODE_RUN_NOW_LANE_IN_FLIGHT,
        CODE_RUN_NOW_LANE_WINDOW,
        CODE_RUN_NOW_BACKOFF,
        CODE_RUN_NOW_NOT_AUTHORISED,
        CODE_RUN_NOW_CONFIG_DEGRADED,
        CODE_RUN_NOW_NOT_PERMITTED,
        CODE_RUN_NOW_UNAVAILABLE,
    }
    assert expected <= REFUSAL_CODES


def test_every_verb_code_is_inside_the_closed_set():
    assert set(VERB_REASON_CODES.values()) <= REFUSAL_CODES
    assert len(REFUSAL_CODES) == 19  # 11 verb families (run-now == 1) + 8 run-now


def test_refusal_code_for_unknown_verb_falls_back_to_update():
    assert refusal_code_for("cancel") == CODE_CANCEL
    assert refusal_code_for("not-a-verb") == CODE_UPDATE


# ── the typed refusal ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("verb", "expected_code"),
    [
        ("cancel", CODE_CANCEL),
        ("pause", CODE_PAUSE),
        ("resume", CODE_RESUME),
        ("start", CODE_START),
        ("stop", CODE_STOP),
        ("condition-edit", CODE_CONDITION_EDIT),
        ("config-replace", CODE_CONFIG_REPLACE),
        ("enable-disable-toggle", CODE_ENABLE_DISABLE),
        ("delete", CODE_DELETE),
        ("update", CODE_UPDATE),
    ],
)
def test_assert_row_mutable_raises_the_verb_code(verb, expected_code):
    with pytest.raises(SystemScheduleRefused) as ei:
        assert_row_mutable(_row(system_owned=True), verb=verb)
    refusal = ei.value
    assert refusal.code == expected_code
    assert refusal.verb == verb
    assert refusal.source_id == "backstop-1"
    assert expected_code in REFUSAL_CODES


def test_refusal_is_a_system_owned_schedule_error_and_carries_the_key():
    row = _row(system_owned=False, config={"system_key": "disk_watchdog_backstop_v1"})
    with pytest.raises(SystemOwnedScheduleError) as ei:
        assert_row_mutable(row, verb="cancel")
    assert isinstance(ei.value, SystemScheduleRefused)
    assert ei.value.system_key == "disk_watchdog_backstop_v1"
    msg = str(ei.value)
    assert "SYSTEM-OWNED" in msg
    assert "NOT agent-cancellable" in msg
    assert "Emperor" in msg
    assert "disk-watchdog" in msg
    assert "[SYSTEM_SCHEDULE_CANCEL]" in msg
    assert SYSTEM_OWNED_WRITE_OVERRIDE_ENV in msg


def test_assert_row_mutable_noops_for_an_agent_row():
    assert_row_mutable(_row(system_owned=False), verb="cancel")
    assert_row_mutable(None, verb="cancel")


def test_operator_override_allows_and_warns(monkeypatch, caplog):
    monkeypatch.setenv(SYSTEM_OWNED_WRITE_OVERRIDE_ENV, "1")
    assert system_owned_write_override_enabled() is True
    with caplog.at_level("WARNING"):
        assert_row_mutable(_row(system_owned=True), verb="cancel")
    assert any(
        SYSTEM_OWNED_WRITE_OVERRIDE_ENV in record.message
        or SYSTEM_OWNED_WRITE_OVERRIDE_ENV in record.getMessage()
        for record in caplog.records
    )


def test_caller_supplied_code_wins_the_taxonomy():
    with pytest.raises(SystemScheduleRefused) as ei:
        assert_row_mutable(
            _row(system_owned=True), verb="run-now", code=CODE_RUN_NOW_LANE_IN_FLIGHT
        )
    assert ei.value.code == CODE_RUN_NOW_LANE_IN_FLIGHT


# ── create-as-system ───────────────────────────────────────────────────


def test_create_as_system_refused_when_system_key_rides_the_config():
    with pytest.raises(SystemScheduleRefused) as ei:
        assert_not_creating_system_row({"system_key": "disk_watchdog_backstop_v1"})
    assert ei.value.code == CODE_CREATE_AS_SYSTEM
    assert ei.value.verb == "create-as-system"


def test_create_without_system_key_is_allowed():
    assert_not_creating_system_row({"agent": "ari", "message": "m"})
    assert_not_creating_system_row(None)
    assert_not_creating_system_row({"system_key": ""})


# ── the run-now refusal classifier (A4 fence taxonomy) ─────────────────


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (
            "post-void backoff: a retry for this population is refused "
            "until 2026-12-15T20:00:00",
            CODE_RUN_NOW_BACKOFF,
        ),
        (
            "refused by fences: rule 3 (in-flight census): 1 live "
            "same-kind (disk-cleanup) lane(s) cross-project",
            CODE_RUN_NOW_LANE_IN_FLIGHT,
        ),
        (
            "refused: another dispatch is already in flight (in-process "
            "dispatch lock)",
            CODE_RUN_NOW_LANE_IN_FLIGHT,
        ),
        (
            "refused by fences: rule 6 (ONE lane per 24h per population): "
            "a disk-cleanup lane was already dispatched",
            CODE_RUN_NOW_LANE_WINDOW,
        ),
        (
            "not authorised: no sustained breach (two-sample rule unmet)",
            CODE_RUN_NOW_NOT_AUTHORISED,
        ),
        (
            "config degraded (NEUTRAL): destructive trigger fail-closed",
            CODE_RUN_NOW_CONFIG_DEGRADED,
        ),
        ("some other fence refusal", CODE_RUN_NOW_FENCE_REFUSED),
        (None, CODE_RUN_NOW_FENCE_REFUSED),
        ("", CODE_RUN_NOW_FENCE_REFUSED),
    ],
)
def test_run_now_refusal_code_mapping(reason, expected):
    assert run_now_refusal_code(reason) == expected
    assert expected in REFUSAL_CODES


# ── the MINTED shape (seeder contract) classifies SYSTEM ───────────────
#
# The boot seeder (daemon/services/system_schedules/seeder.py) mints a
# member row as ``config = registry MemberDef.config_json()`` (which
# carries ``system_key``) with ``system_owned=True`` and NO instance
# binding.  A freshly minted row must be refused by EVERY mutating verb
# from the first second — pin the exact minted shape here.


def _minted_row() -> SimpleNamespace:
    """The row shape the seeder's ``create_source_config`` call produces."""
    from daemon.services.system_schedules.registry import DISK_WATCHDOG_BACKSTOP

    return SimpleNamespace(
        source_id="minted-backstop-1",
        name=DISK_WATCHDOG_BACKSTOP.label,
        source_type="scheduler",
        status="starting",  # repository mints 'stopped'; seeder resets to 'starting'
        enabled=True,
        system_owned=True,
        config=dict(DISK_WATCHDOG_BACKSTOP.config_json()),
    )


def test_seeder_config_json_carries_the_system_key():
    from daemon.services.system_schedules.registry import DISK_WATCHDOG_BACKSTOP

    cfg = DISK_WATCHDOG_BACKSTOP.config_json()
    assert cfg.get("system_key") == DISK_WATCHDOG_BACKSTOP.key


def test_minted_row_is_classified_system():
    row = _minted_row()
    assert is_system_row(row)
    assert owner_class(row) == OWNER_SYSTEM
    assert system_key_of(row) == "disk_watchdog_backstop_v1"


def test_minted_row_is_refused_by_every_mutating_verb():
    """From the first second of its life, a minted row refuses them all."""
    row = _minted_row()
    expectations = {
        "update": CODE_UPDATE,
        "cancel": CODE_CANCEL,
        "delete": CODE_DELETE,
        "pause": CODE_PAUSE,
        "stop": CODE_STOP,
        "start": CODE_START,
    }
    for verb, code in expectations.items():
        with pytest.raises(SystemScheduleRefused) as ei:
            assert_row_mutable(row, verb=verb)
        assert ei.value.code == code, verb


def test_minted_row_system_key_alone_still_protects():
    """Even if the flag were somehow absent, the identity key protects."""
    from daemon.services.system_schedules.registry import DISK_WATCHDOG_BACKSTOP

    row = SimpleNamespace(
        source_id="minted-backstop-2",
        name="x",
        source_type="scheduler",
        status="running",
        enabled=True,
        system_owned=False,  # flag missing — the key alone must classify
        config=dict(DISK_WATCHDOG_BACKSTOP.config_json()),
    )
    assert is_system_row(row)
    with pytest.raises(SystemScheduleRefused):
        assert_row_mutable(row, verb="cancel")


# ── FIX-10: system_key_of reads the SERIALIZED attribute too ───────────


def test_key_only_serialized_row_is_system():
    """A ScheduleDetail-style fallback carrying ``system_key`` with NO
    ``config`` must classify SYSTEM (the tool pre-gate's loud message
    depends on it)."""
    row = SimpleNamespace(source_id="s-1", label="backstop", system_key="k1")
    assert system_key_of(row) == "k1"
    assert is_system_row(row)


def test_key_only_serialized_row_blank_or_none_is_agent():
    assert not is_system_row(SimpleNamespace(system_key="  "))
    assert not is_system_row(SimpleNamespace(system_key=None))
    assert not is_system_row(SimpleNamespace(system_key=123))


def test_config_key_wins_over_the_attribute():
    row = SimpleNamespace(config={"system_key": "from-config"}, system_key="from-attr")
    assert system_key_of(row) == "from-config"


# ── FIX-7: census-UNKNOWN is NOT lane-in-flight ────────────────────────


def test_census_unknown_maps_to_the_generic_fence_refusal():
    text = (
        "rule 3 (in-flight census): census UNKNOWN (not 'none') — "
        "refusing to dispatch: boom"
    )
    assert run_now_refusal_code(text) == CODE_RUN_NOW_FENCE_REFUSED


def test_census_in_flight_still_maps_to_lane_in_flight():
    text = "rule 3 (in-flight census): 1 live same-kind (disk-cleanup) lane(s) cross-project"
    assert run_now_refusal_code(text) == CODE_RUN_NOW_LANE_IN_FLIGHT


# ── B1 / FIX-1: the shared reserved-key helper ─────────────────────────


def test_config_promotion_refused_when_the_key_differs():
    from daemon.services.schedule_row_class import (
        assert_config_not_promoting_system,
    )

    with pytest.raises(SystemScheduleRefused) as ei:
        assert_config_not_promoting_system({"system_key": "new"}, None, surface="unit")
    assert ei.value.code == CODE_CREATE_AS_SYSTEM
    with pytest.raises(SystemScheduleRefused) as ei:
        assert_config_not_promoting_system({"system_key": "changed"}, "stored")
    assert ei.value.code == CODE_CREATE_AS_SYSTEM
    assert "SYSTEM_KEY_RESERVED" not in str(ei.value)  # primary vocabulary only


def test_config_promotion_allows_identical_and_absent():
    from daemon.services.schedule_row_class import (
        assert_config_not_promoting_system,
    )

    assert_config_not_promoting_system({"system_key": "same"}, "same")
    assert_config_not_promoting_system({"system_key": None}, "stored")
    assert_config_not_promoting_system({}, "stored")
    assert_config_not_promoting_system(None, "stored")
    assert_config_not_promoting_system("not-a-dict", "stored")


def test_strip_reserved_config_keys_drops_system_owned_only():
    from daemon.services.schedule_row_class import strip_reserved_config_keys

    cfg = {"system_owned": True, "system_key": "k", "agent": "ari"}
    out = strip_reserved_config_keys(cfg)
    assert out is cfg
    assert "system_owned" not in cfg
    assert cfg["system_key"] == "k"  # adjudicated by the promotion helper
    assert strip_reserved_config_keys(None) is None
