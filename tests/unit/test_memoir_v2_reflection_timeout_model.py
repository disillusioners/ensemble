"""Memoir Store v2 — the REFLECTION LANE's timeout budget + model lane.

What this suite pins (the two live defects of the reflection lane):

* **THE OUTER BUDGET** — the reflection call's WHOLE budget is the
  per-call timeout (180 s), and it must reach the house facade as
  ``wall_clock_cap_s``.  The facade's SHARED default is 45.0 s, so a
  service that raised only its own constant and did NOT pass the
  per-call keyword form would still be cut at 45 s: the call died with
  an ``APITimeoutError`` after ~48 s, every pass, forever (live
  journal: ``syntheses=0 llm_calls=1``).  T1 is the pin that FAILS on
  exactly that mutation;
* **THE MODEL LANE** — the reflection lane asks for the cheap
  ``quick`` lane, NOT the global ``OPENAI_MODEL`` (= ``agentic`` on
  live).  A measured live call of the REAL reflection prompt took
  78.1 s on ``agentic`` and 19.2 s on ``quick``;
* the two copies of the default agree (the module constant, the config
  section, the resolved per-tick settings);
* the derived facade budget yields AT MOST 2 attempts (1 without a
  backup endpoint, 2 with one) — the ladder must not multiply the
  180 s budget.

NO network, NO provider contact, NO database: the ``openai`` client is
a local fake and the facade is driven in-process.

Precedent: ``tests/unit/test_memoir_v2_reflection_service.py`` (the
SQLite in-memory lane) and ``tests/unit/test_memoir_v2_jev_classifier.py``
(the fake-``openai`` helper).
"""

from __future__ import annotations

import inspect
from unittest.mock import MagicMock

import pytest

from daemon.config import MemoirReflectionConfig
from daemon.services import llm_failover
from daemon.services.memoir_reflection_service import (
    MEMOIR_REFLECTION_CALL_TIMEOUT_S,
    MEMOIR_REFLECTION_MODEL,
    MemoirReflectionService,
    ReflectionSettings,
    resolve_reflection_settings,
)

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

#: The GLOBAL model the daemon runs its agent chat on (live: ``agentic``).
#: The reflection lane must NOT inherit it — the boot-time dict carries
#: it and the lane's own knob must win.
GLOBAL_MODEL = "agentic"

#: The lane's purpose-bound model.
LANE_MODEL = "quick"


# ── the environment fence ─────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean_lane_env(monkeypatch):
    """Clear every ``ENSEMBLE_MEMOIR_REFLECTION_*`` knob (hermetic)."""
    import os

    for name in list(os.environ):
        if name.startswith("ENSEMBLE_MEMOIR_REFLECTION_"):
            monkeypatch.delenv(name, raising=False)
    yield


# ── the helpers ───────────────────────────────────────────────────────────


def _install_fake_openai(monkeypatch, content: str = "OK"):
    """Install a fake ``openai.OpenAI`` — NO network, NO provider contact."""
    import openai

    calls: list[dict] = []
    created: list[object] = []

    class _FakeMessage:
        def __init__(self, text: str) -> None:
            self.content = text

    class _FakeChoice:
        def __init__(self, text: str) -> None:
            self.message = _FakeMessage(text)

    class _FakeResponse:
        def __init__(self, text: str) -> None:
            self.choices = [_FakeChoice(text)]

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _FakeResponse(content)

    class _FakeChat:
        def __init__(self) -> None:
            self.completions = _FakeCompletions()

    class _FakeOpenAI:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.chat = _FakeChat()
            created.append(self)

    monkeypatch.setattr(openai, "OpenAI", _FakeOpenAI)
    return calls, created


def _service(
    *,
    settings: ReflectionSettings | None = None,
    persona_repository=None,
    llm_config: dict | None = None,
    **settings_kwargs,
) -> MemoirReflectionService:
    """A service on the HOUSE LLM lane (``llm_caller=None``).

    The boot-time dict carries the GLOBAL model on purpose: the lane's
    own knob must win over it.
    """
    defaults = {"agent_id": "ari"}
    defaults.update(settings_kwargs)
    return MemoirReflectionService(
        reflection_repository=MagicMock(),
        syntheses_repository=MagicMock(),
        persona_repository=persona_repository,
        settings=settings or ReflectionSettings(**defaults),
        llm_config=(
            llm_config
            if llm_config is not None
            else {
                "model": GLOBAL_MODEL,
                "api_key": "test-key",
                "base_url": "http://127.0.0.1:9/v1",
            }
        ),
        # THE HOUSE PATH — no injected caller, so the REAL facade runs.
        llm_caller=None,
    )


# ── T1: the OUTER-BUDGET pin ──────────────────────────────────────────────


def test_the_facade_receives_the_outer_budget(monkeypatch):
    """T1: the per-call timeout reaches the facade as ``wall_clock_cap_s``.

    THE POINT OF THIS PIN: the facade's SHARED default is 45.0 s, so
    raising the memoir-side constant ALONE is NOT enough — the facade
    would still cut the call at 45 s.  The fake facade below mirrors the
    REAL facade's signature (including its 45.0 shared default), so a
    service that stops passing the keyword receives 45.0 here and this
    test goes RED.
    """
    captured: dict = {}

    def _fake_invoke(
        factory,
        llm_config,
        *,
        transient_max: int = 3,
        timeout_max: int = 2,
        wall_clock_cap_s: float = 45.0,
    ):
        captured.update(
            transient_max=transient_max,
            timeout_max=timeout_max,
            wall_clock_cap_s=wall_clock_cap_s,
        )
        return factory()

    monkeypatch.setattr(llm_failover, "invoke_raw_with_failover", _fake_invoke)
    _install_fake_openai(monkeypatch)

    service = _service()
    service._house_llm_call("hello")

    assert captured["wall_clock_cap_s"] >= 180.0
    # THE RETRY DISCIPLINE IS THIN: one attempt per endpoint.
    assert captured["transient_max"] == 1
    assert captured["timeout_max"] == 1


def test_the_facades_shared_default_is_untouched():
    """The FENCE: the facade's SHARED default stays 45.0 s.

    Widening the shared default would make EVERY other raw-SDK call
    site slower to fail over; the per-call keyword form is the only
    lever this lane is allowed to pull.
    """
    signature = inspect.signature(llm_failover.invoke_raw_with_failover)
    assert signature.parameters["wall_clock_cap_s"].default == 45.0


# ── T2: the client's own timeout ──────────────────────────────────────────


def test_the_client_timeout_is_at_least_180(monkeypatch):
    """T2: the constructed client's read timeout is the lane's budget."""
    _calls, created = _install_fake_openai(monkeypatch)

    service = _service()
    service._house_llm_call("hello")

    assert created, "the house lane must construct the OpenAI client"
    timeout = created[0].kwargs["timeout"]
    assert float(timeout.read) >= 180.0
    # THE CONNECT AXIS IS A DIFFERENT AXIS — it stays at 5 s.
    assert float(timeout.connect) == 5.0
    # THE SDK'S OWN RETRY IS OFF — the facade owns the retry discipline.
    assert created[0].kwargs["max_retries"] == 0


# ── T3: the REFLECTION-PATH model pin ─────────────────────────────────────


def test_the_reflection_path_asks_for_the_quick_lane(monkeypatch):
    """T3: the model that reaches the provider is the lane's ``quick``.

    This is a PATH pin, not a constant assertion: the boot-time dict
    carries the GLOBAL model (``agentic``) on purpose, so the assertion
    only passes if the lane's own knob actually wins on the way to
    ``chat.completions.create``.
    """
    calls, _created = _install_fake_openai(monkeypatch)

    service = _service()
    service._house_llm_call("hello")

    assert calls, "the house lane must reach the provider"
    assert calls[0]["model"] == LANE_MODEL
    assert calls[0]["model"] != GLOBAL_MODEL


def test_the_env_knob_overrides_the_lane_model(monkeypatch):
    """T3 (second leg): ``ENSEMBLE_MEMOIR_REFLECTION_MODEL`` is honoured.

    This proves the DEFAULT is what is pinned, not a hard-coded string:
    a deployment that names another lane must get that lane.
    """
    monkeypatch.setenv("ENSEMBLE_MEMOIR_REFLECTION_MODEL", GLOBAL_MODEL)

    settings = resolve_reflection_settings()
    assert settings.model == GLOBAL_MODEL

    calls, _created = _install_fake_openai(monkeypatch)
    service = _service(settings=settings)
    service._house_llm_call("hello")

    assert calls[0]["model"] == GLOBAL_MODEL


# ── T4/T5: the copies of the default agree ────────────────────────────────


def test_the_two_copies_of_the_default_agree():
    """T4: the module constant and the config section agree."""
    assert MEMOIR_REFLECTION_MODEL == MemoirReflectionConfig().model == LANE_MODEL


def test_the_resolved_settings_carry_the_budget_and_the_lane_model():
    """T5: the per-tick resolution carries the new budget + the model."""
    settings = resolve_reflection_settings()
    assert settings.call_timeout_s == 180.0
    assert settings.tick_budget_s >= 180.0
    assert settings.model == LANE_MODEL


# ── T6: the persona gate rides the same timeout ───────────────────────────


def test_the_persona_gate_rides_the_lane_call_timeout():
    """T6: the lane's call timeout reaches the persona gate.

    TWO legs: the DEFAULT budget reaches the gate, and a NON-DEFAULT
    knob propagates too (so the pin is real and not a coincidence of
    two hard-coded copies).
    """
    service = _service(persona_repository=MagicMock())
    gate = service._persona_gate
    assert gate is not None
    assert float(gate._call_timeout_s) == 180.0

    service = _service(persona_repository=MagicMock(), call_timeout_s=181.5)
    gate = service._persona_gate
    assert gate is not None
    assert float(gate._call_timeout_s) == 181.5


# ── T7: the derived facade budget ─────────────────────────────────────────


def test_the_derived_budget_yields_at_most_two_attempts():
    """T7: ONE attempt per endpoint (2 with a backup).

    The facade's convention is ``transient_max=N`` allows ``N-1``
    retries, so 1/1 means ONE attempt — a wide ladder would multiply
    the 180 s budget (6 x 180 s) and the pass would never finish
    inside its own tick budget.
    """
    import httpx

    from daemon.services.llm_failover import invoke_raw_with_failover

    attempts = {"n": 0}

    def _failing_factory():
        attempts["n"] += 1
        raise httpx.ConnectTimeout("the endpoint is unreachable")

    # NO backup endpoint — one attempt, then the error surfaces.
    attempts["n"] = 0
    with pytest.raises(Exception):
        invoke_raw_with_failover(
            _failing_factory,
            {
                "base_url": "http://127.0.0.1:9/v1",
                "base_url_backup": None,
            },
            transient_max=1,
            timeout_max=1,
            wall_clock_cap_s=180.0,
        )
    assert attempts["n"] == 1

    # WITH a backup endpoint — the primary plus a single swap.
    attempts["n"] = 0
    with pytest.raises(Exception):
        invoke_raw_with_failover(
            _failing_factory,
            {
                "base_url": "http://127.0.0.1:9/v1",
                "base_url_backup": "http://127.0.0.1:10/v1",
            },
            transient_max=1,
            timeout_max=1,
            wall_clock_cap_s=180.0,
        )
    assert attempts["n"] == 2


# ── the boot-time dict (the API seam) ─────────────────────────────────────


def test_the_boot_time_dict_carries_the_lane_model():
    """The boot-time dict carries the lane's model — not the global one.

    The SHARED builder is untouched (the poignancy lane reads the same
    dict and is out of scope): only the reflection lane's copy is
    overridden.
    """
    from types import SimpleNamespace

    from daemon.api import _poignancy_llm_config, _reflection_llm_config

    config = SimpleNamespace(
        llm=SimpleNamespace(
            base_url="http://primary/v1",
            base_url_backup="http://backup/v1",
            api_key="test-key",
            model=GLOBAL_MODEL,
        ),
        memoir_reflection=SimpleNamespace(model=LANE_MODEL),
    )

    reflection = _reflection_llm_config(config)
    assert reflection["model"] == LANE_MODEL
    # THE SHARED KEYS SURVIVE — the builder is still the builder.
    assert reflection["base_url"] == "http://primary/v1"
    assert reflection["base_url_backup"] == "http://backup/v1"
    assert reflection["api_key"] == "test-key"

    # THE SIBLING LANE IS UNCHANGED — it still carries the global model.
    assert _poignancy_llm_config(config)["model"] == GLOBAL_MODEL


def test_the_override_is_scoped_to_a_real_config():
    """A config WITHOUT the reflection section keeps the global model.

    The daemon's ``Config`` ALWAYS carries the section (a field with a
    default factory), so the production path always overrides.  A
    hand-built stub config is not a daemon config — the shared
    builder's global model stands there, which is what the pre-existing
    F2 pin (``test_the_real_reflection_llm_config_carries_the_failover_backup``)
    asserts.
    """
    from types import SimpleNamespace

    from daemon.api import _reflection_llm_config

    stub = SimpleNamespace(
        llm=SimpleNamespace(
            base_url="http://primary/v1",
            base_url_backup="http://backup/v1",
            api_key="test-key",
            model=GLOBAL_MODEL,
        )
    )
    assert _reflection_llm_config(stub)["model"] == GLOBAL_MODEL


# ── the constants themselves ───────────────────────────────────────────────


def test_the_module_constant_is_the_lane_budget():
    """The module constant IS the budget the lane spends."""
    assert MEMOIR_REFLECTION_CALL_TIMEOUT_S == 180.0
    assert MemoirReflectionConfig().call_timeout_s == 180.0
    assert MemoirReflectionConfig().tick_budget_s == 180.0
