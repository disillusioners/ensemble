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
* **THE TOTAL WALL CLOCK** — the facade's ``wall_clock_cap_s`` is an
  INPUT to tenacity's stop predicate, NOT a hard total: it is checked
  BETWEEN attempts, after the wait is computed.  The TOTAL of one
  reflection call is therefore ``C + backoff + T`` = 180 + ≤2 + 180 =
  362 s — which now OUTLIVES the 180 s tick budget (the tick budget is
  a PRE-DISPATCH check BETWEEN chunks and NEVER aborts an in-flight
  call).  T8 MEASURES that shape (with ``time.monotonic``)
  through the REAL facade — never the network;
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
import time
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

#: The per-call timeout the lane SHIPS with (the per-attempt read
#: timeout AND the facade's between-attempts cap — the same number).
LANE_TIMEOUT_S = 180.0

#: The TOTAL wall-clock bound the sizing buys:
#: ``C + backoff + T`` = 180 + ≤2 + 180.
LANE_TOTAL_BOUND_S = 362.0

#: The Emperor's number: the per-pass TICK budget — a PRE-DISPATCH
#: check BETWEEN chunks that bounds how much of the pass is LEFT TO
#: DISPATCH and NEVER aborts an in-flight call.  It is deliberately NOT
#: an upper bound on the TOTAL per call any more: the 362 s total now
#: OUTLIVES it (that is BY DESIGN).
TOTAL_BUDGET_S = 180.0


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

    # THE PER-CALL WIRING: the facade receives the lane's OWN number —
    # 180 s, the per-attempt read timeout AND the between-attempts cap.
    assert captured["wall_clock_cap_s"] == LANE_TIMEOUT_S
    # ... AND IT IS NOT THE SHARED 45.0 DEFAULT: a service that stopped
    # passing the keyword form would land on 45.0 here and go RED.
    assert captured["wall_clock_cap_s"] != 45.0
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


def test_the_client_timeout_is_the_lane_budget(monkeypatch):
    """T2: the constructed client's read timeout is the lane's budget."""
    _calls, created = _install_fake_openai(monkeypatch)

    service = _service()
    service._house_llm_call("hello")

    assert created, "the house lane must construct the OpenAI client"
    timeout = created[0].kwargs["timeout"]
    # THE READ AXIS IS THE PER-ATTEMPT TIMEOUT: 180 s (the same number
    # the facade receives as its between-attempts cap).
    assert float(timeout.read) == LANE_TIMEOUT_S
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
    assert settings.call_timeout_s == LANE_TIMEOUT_S
    # THE TICK BUDGET IS A SEPARATE, LARGER BOUND — it must not sit
    # BELOW the per-call timeout.
    assert settings.tick_budget_s >= LANE_TIMEOUT_S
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
    assert float(gate._call_timeout_s) == LANE_TIMEOUT_S

    service = _service(persona_repository=MagicMock(), call_timeout_s=89.5)
    gate = service._persona_gate
    assert gate is not None
    assert float(gate._call_timeout_s) == 89.5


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
            wall_clock_cap_s=LANE_TIMEOUT_S,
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
            wall_clock_cap_s=LANE_TIMEOUT_S,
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
    assert MEMOIR_REFLECTION_CALL_TIMEOUT_S == LANE_TIMEOUT_S
    assert MemoirReflectionConfig().call_timeout_s == LANE_TIMEOUT_S
    assert MemoirReflectionConfig().tick_budget_s == TOTAL_BUDGET_S


# ── T8: the MEASURED total wall clock ─────────────────────────────────────
#
# THE SHAPE (the front door's ruling): the facade's ``wall_clock_cap_s``
# is an INPUT to tenacity's stop predicate, NOT a hard total —
# ``stop_after_delay(C)`` is checked BETWEEN attempts, and only AFTER the
# wait has been computed.  A primary that fails JUST UNDER the cap
# therefore still buys a SECOND attempt with a FRESH per-attempt
# timeout, and the TOTAL of one reflection call is
#
#     C (the cap) + backoff (≤ 2 s) + T (the per-attempt timeout).
#
# THE LEGS BELOW MEASURE that shape through the REAL facade
# (:func:`daemon.services.llm_failover.invoke_raw_with_failover`) with a
# monkeypatched ``openai.OpenAI`` — never the network.

#: The per-attempt timeout the measuring legs run at.  It is SMALL on
#: purpose: the SHAPE of the bound is scale-invariant, and 0.3 s keeps
#: the leg fast.  The production scale (180 s) is pinned separately.
MEASURE_TIMEOUT_S = 0.3

#: The tenacity backoff between attempts: ``wait_exponential_jitter()``
#: = ``initial * 2**(n-1) + U(0, jitter)`` = 1 s + U(0, 1) for the FIRST
#: retry — so it lies in [1.0, 2.0] s.  It is a CONSTANT: it does NOT
#: scale with the per-attempt timeout.
BACKOFF_MAX_S = 2.0

#: The scheduling tolerance the assertions allow (a loaded box can
#: overshoot a sleep).
SCHED_TOL_S = 0.35

#: The endpoints the measuring legs use (the fake client records which
#: one each attempt was built against — that is how a leg proves the
#: ladder reached the backup).
PRIMARY_URL = "http://127.0.0.1:9/v1"
BACKUP_URL = "http://127.0.0.1:10/v1"


def _install_scripted_openai(monkeypatch, script):
    """Install a fake ``openai.OpenAI`` driven by a per-attempt SCRIPT.

    ``script`` is a list of behaviours, ONE PER ATTEMPT, in order:

    * ``("ok", sleep_s, text)`` — sleep, then answer with ``text``;
    * ``("timeout", sleep_s)`` — sleep, then raise
      ``openai.APITimeoutError`` (what the ``httpx`` READ timeout
      raises when a peer stops answering);
    * ``("status", sleep_s, code)`` — sleep, then raise an
      ``openai.APIStatusError`` with that status (503 is the
      retryable-status shape the facade swaps on).

    The fake RECORDS every attempt — the endpoint the client was built
    against and the behaviour it played.  NO network, NO provider
    contact.
    """
    import httpx
    import openai

    attempts: list[dict] = []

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
        def __init__(self, endpoint: str | None) -> None:
            self._endpoint = endpoint

        def create(self, **kwargs):
            index = len(attempts)
            behaviour = script[index] if index < len(script) else script[-1]
            kind = behaviour[0]
            sleep_s = float(behaviour[1])
            if sleep_s > 0:
                time.sleep(sleep_s)
            attempts.append(
                {"index": index, "kind": kind, "endpoint": self._endpoint}
            )
            request = httpx.Request(
                "POST", self._endpoint or "http://127.0.0.1:9/v1"
            )
            if kind == "ok":
                return _FakeResponse(behaviour[2])
            if kind == "timeout":
                raise openai.APITimeoutError(request=request)
            # "status" — a retryable HTTP status (503).
            response = httpx.Response(int(behaviour[2]), request=request)
            raise openai.InternalServerError(
                "the peer is unwell", response=response, body=None
            )

    class _FakeChat:
        def __init__(self, endpoint: str | None) -> None:
            self.completions = _FakeCompletions(endpoint)

    class _FakeOpenAI:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.endpoint = kwargs.get("base_url")
            self.chat = _FakeChat(self.endpoint)

    monkeypatch.setattr(openai, "OpenAI", _FakeOpenAI)
    return attempts


def _measuring_service(timeout_s: float = MEASURE_TIMEOUT_S):
    """A house-lane service with a SMALL per-call timeout + a backup."""
    return _service(
        settings=ReflectionSettings(call_timeout_s=timeout_s),
        llm_config={
            "model": GLOBAL_MODEL,
            "api_key": "test-key",
            "base_url": PRIMARY_URL,
            "base_url_backup": BACKUP_URL,
        },
    )


def _neutralise_the_wait(monkeypatch):
    """Zero the tenacity backoff for a STRUCTURAL measurement.

    ``wait_exponential_jitter()`` is a CONSTANT 1-2 s — it does NOT
    scale with the per-attempt timeout, so at the measurement scale it
    would DOMINATE the timing and mask the structure the leg exists to
    prove (C + T).  The constant is added back ANALYTICALLY in the
    bound assertion, and the SECOND leg measures the production shape
    (with the REAL wait) end to end.
    """
    monkeypatch.setattr(
        llm_failover,
        "wait_exponential_jitter",
        lambda *args, **kwargs: (lambda retry_state: 0.0),
    )


def test_the_total_wall_clock_is_cap_plus_attempt(monkeypatch):
    """T8 (LEG 1): the TOTAL wall clock is C + backoff + T — MEASURED.

    THE SHAPE: the facade's ``wall_clock_cap_s`` is an INPUT to
    tenacity's stop predicate, NOT a hard total, so a primary that
    fails JUST UNDER the cap still buys a SECOND attempt with a FRESH
    per-attempt timeout.

    THE MEASUREMENT: the primary sleeps just under the cap and raises
    a timeout (what the ``httpx`` READ timeout raises); the backup
    sleeps the FULL per-attempt timeout and raises the same way.  The
    measured total must stay inside the derived bound — and it must be
    measurably BELOW the old doubled (~362 s) shape.

    THE WAIT IS NEUTRALISED HERE (see :func:`_neutralise_the_wait`): the
    backoff is a CONSTANT 1-2 s, so at this scale it would mask the
    structure.  The constant is added back in the bound assertion.
    """
    from daemon.services import memoir_reflection_service as svc_mod

    monkeypatch.setattr(
        svc_mod, "MEMOIR_REFLECTION_CALL_CONNECT_TIMEOUT_S", MEASURE_TIMEOUT_S
    )
    _neutralise_the_wait(monkeypatch)

    attempts = _install_scripted_openai(
        monkeypatch,
        [
            # the primary: JUST UNDER the cap — so the ladder survives
            ("timeout", MEASURE_TIMEOUT_S * 0.9),
            # the backup: a FULL per-attempt attempt
            ("timeout", MEASURE_TIMEOUT_S),
        ],
    )

    service = _measuring_service()
    started = time.monotonic()
    with pytest.raises(Exception):
        service._house_llm_call("hello")
    elapsed = time.monotonic() - started

    # THE LADDER RAN: two attempts — the primary, then the backup.
    assert len(attempts) == 2
    assert attempts[0]["endpoint"] == PRIMARY_URL
    assert attempts[1]["endpoint"] == BACKUP_URL

    # THE MEASUREMENT IS REAL: both sleeps actually happened.
    assert elapsed >= 1.9 * MEASURE_TIMEOUT_S - 0.1
    # THE STRUCTURAL BOUND: C + T (the backoff is zeroed in this leg).
    assert elapsed <= 2 * MEASURE_TIMEOUT_S + SCHED_TOL_S
    # ... AND THE TOTAL IS MEASURABLY BELOW THE OLD DOUBLED SHAPE.
    assert elapsed < 3 * MEASURE_TIMEOUT_S + SCHED_TOL_S
    # THE DERIVED BOUND WITH THE BACKOFF ADDED BACK (the production
    # shape: cap + backoff + attempt).
    assert elapsed <= (
        MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S
    )
    print(
        "[memoir-t8] LEG 1 (structural, wait neutralised): "
        f"T={MEASURE_TIMEOUT_S}s C={MEASURE_TIMEOUT_S}s "
        f"elapsed={elapsed:.3f}s "
        f"bound={2 * MEASURE_TIMEOUT_S + SCHED_TOL_S:.3f}s"
    )


def test_the_total_wall_clock_with_the_real_backoff_stays_inside_the_bound(
    monkeypatch,
):
    """T8 (LEG 1b): the PRODUCTION shape, with the REAL tenacity wait.

    The same two slow failures, but with tenacity's own backoff
    (``wait_exponential_jitter()`` = 1 s + U(0, 1)) in play: the total
    must be the DERIVED BOUND — ``C + backoff + T`` — and it must
    really have paid the backoff (the elapsed time proves the wait was
    NOT skipped).
    """
    from daemon.services import memoir_reflection_service as svc_mod

    monkeypatch.setattr(
        svc_mod, "MEMOIR_REFLECTION_CALL_CONNECT_TIMEOUT_S", MEASURE_TIMEOUT_S
    )

    attempts = _install_scripted_openai(
        monkeypatch,
        [
            ("timeout", MEASURE_TIMEOUT_S * 0.9),
            ("timeout", MEASURE_TIMEOUT_S),
        ],
    )

    service = _measuring_service()
    started = time.monotonic()
    with pytest.raises(Exception):
        service._house_llm_call("hello")
    elapsed = time.monotonic() - started

    assert len(attempts) == 2
    assert attempts[0]["endpoint"] == PRIMARY_URL
    assert attempts[1]["endpoint"] == BACKUP_URL

    # THE BACKOFF WAS REALLY PAID (tenacity waits >= 1 s before the
    # second attempt).
    assert elapsed >= MEASURE_TIMEOUT_S * 0.9 + 1.0
    # THE DERIVED BOUND: C + backoff + T.
    assert elapsed <= (
        MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S
    )
    print(
        "[memoir-t8] LEG 1b (real tenacity wait): "
        f"T={MEASURE_TIMEOUT_S}s C={MEASURE_TIMEOUT_S}s "
        f"elapsed={elapsed:.3f}s "
        f"bound={MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S:.3f}s"
    )


def test_a_fast_primary_failure_still_reaches_the_backup(monkeypatch):
    """T8 (LEG 2): a FAST primary failure still reaches the backup.

    THE LADDER IS KEPT: the cap is a stop-predicate input, not a hard
    total, so a primary that fails FAST (a 503, well under the cap)
    buys the backup attempt — and the whole call still finishes inside
    the derived bound.
    """
    attempts = _install_scripted_openai(
        monkeypatch,
        [
            # the primary: an immediate retryable status
            ("status", 0.0, 503),
            # the backup: a short, healthy answer
            ("ok", 0.05, "the backup answered"),
        ],
    )

    service = _measuring_service()
    started = time.monotonic()
    result = service._house_llm_call("hello")
    elapsed = time.monotonic() - started

    # THE CALL SUCCEEDED ...
    assert result == "the backup answered"
    # ... THROUGH THE BACKUP.
    assert len(attempts) == 2
    assert attempts[0]["endpoint"] == PRIMARY_URL
    assert attempts[1]["endpoint"] == BACKUP_URL
    # ... AND THE TOTAL IS INSIDE THE DERIVED BOUND.
    assert elapsed <= (
        MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S
    )
    print(
        "[memoir-t8] LEG 2 (fast primary -> backup succeeds): "
        f"T={MEASURE_TIMEOUT_S}s C={MEASURE_TIMEOUT_S}s "
        f"elapsed={elapsed:.3f}s "
        f"bound={MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S:.3f}s"
    )


def test_the_production_sizing_documents_the_total_bound():
    """T8 (the production scale): 180 + 2 + 180 = 362 s.

    The measured legs prove the SHAPE at a small scale; this pins the
    production arithmetic the shape buys.

    THE NEW TRUTH (the 88 s -> 180 s raise): the TOTAL worst case per
    call (362 s) now OUTLIVES the 180 s tick budget.  That is BY
    DESIGN — the tick budget is a PRE-DISPATCH check BETWEEN chunks; it
    bounds how much of the pass is LEFT TO DISPATCH and NEVER aborts an
    in-flight call.  The PRE-raise contract (``LANE_TOTAL_BOUND_S <=
    TOTAL_BUDGET_S``) held at 88 s and is DELIBERATELY no longer
    asserted: this pin now records the HONEST relation (the per-call
    total EXCEEDS the tick budget) instead of hiding it.
    """
    assert MEMOIR_REFLECTION_CALL_TIMEOUT_S == LANE_TIMEOUT_S == 180.0
    assert (
        LANE_TIMEOUT_S + BACKOFF_MAX_S + LANE_TIMEOUT_S == LANE_TOTAL_BOUND_S
    )
    assert LANE_TOTAL_BOUND_S == 362.0
    # THE TICK BUDGET IS A SEPARATE KNOB AND IT IS UNCHANGED.
    assert MemoirReflectionConfig().tick_budget_s == TOTAL_BUDGET_S == 180.0
    # THE HONEST NEW SHAPE: the per-call worst case now OUTLIVES the
    # tick budget (the tick budget never aborts an in-flight call).
    assert LANE_TOTAL_BOUND_S > TOTAL_BUDGET_S
