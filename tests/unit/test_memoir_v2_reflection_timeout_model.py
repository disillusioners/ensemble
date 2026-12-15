"""Memoir Store v2 — the REFLECTION LANE's timeout budget + model lane.

What this suite pins (the lane's two live defects, now carried through the
shared STREAMING helper):

* **THE OUTER BUDGET** — the lane's per-attempt deadline (its own
  ``call_timeout_s``, 180 s) and its HARD TOTAL cap (the documented
  ``T + backoff + T`` = 362 s) must reach
  :func:`daemon.services.embedded_llm_stream.stream_text` PER SITE.  The
  helper's defaults are 180 s / 180 s / 3 / 2 — a site that passes
  nothing inherits them, and the facade's SHARED wall-clock default is
  45.0 s, so a service that stopped passing its budget would have the
  call cut far short of its documented window.  T1 is the pin that
  FAILS on exactly that mutation;
* **THE TOTAL WALL CLOCK** — the facade's ``wall_clock_cap_s`` is an
  INPUT to tenacity's stop predicate, NOT a hard total: it is checked
  BETWEEN attempts, after the wait is computed, so a primary that fails
  just under it still buys a SECOND attempt with a FRESH per-attempt
  read timeout and the total is ``T + backoff + T`` = 362 s.  The helper
  now ENFORCES that total with its own hard mid-flight cap
  (``total_cap_s``), and T8 MEASURES the ladder through the REAL helper
  (the fake engine client plays a per-attempt SCRIPT) — never the
  network;
* **THE MODEL LANE** — the reflection lane asks for the cheap
  ``quick`` lane, NOT the global ``OPENAI_MODEL`` (= ``agentic`` on
  live).  A measured live call of the REAL reflection prompt took
  78.1 s on ``agentic`` and 19.2 s on ``quick``;
* the two copies of the default agree (the module constant, the config
  section, the resolved per-tick settings);
* the derived facade budget yields AT MOST 2 attempts (1 without a
  backup endpoint, 2 with one) — the ladder must not multiply the
  180 s budget.

NO network, NO provider contact, NO database: the shared helper is
either a recording FAKE (T1/T3 — the call-args pin) or driven end to end
with a fake ENGINE CLIENT (T2/T8), and the facade is the real one.

Precedent: ``tests/unit/test_memoir_v2_reflection_service.py`` (the
SQLite in-memory lane) and ``tests/unit/test_memoir_v2_jev_classifier.py``
(the persona-gate lane).
"""

from __future__ import annotations

import inspect
import time
from unittest.mock import MagicMock

import pytest

from daemon.config import MemoirReflectionConfig
from daemon.services import llm_failover
from daemon.services.memoir_reflection_service import (
    MEMOIR_LLM_CALL_BACKOFF_MAX_S,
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


def _install_fake_stream_text(monkeypatch, text: str = "OK"):
    """Install a fake ``stream_text`` — NO network, NO provider contact.

    THE SEAM IS THE HELPER: the three memoir lanes import
    ``stream_text`` INSIDE the call (a call-time import), so patching
    the helper's OWN module attribute is load-bearing.  The fake records
    the CALL ARGS (the per-site budget) and returns a canned text.
    """
    calls: list[dict] = []

    def _fake_stream_text(**kwargs):
        calls.append(kwargs)
        return text

    monkeypatch.setattr(
        "daemon.services.embedded_llm_stream.stream_text", _fake_stream_text
    )
    return calls


def _install_scripted_client(monkeypatch, script):
    """Install a fake ENGINE client driven by a per-attempt SCRIPT.

    ``script`` is a list of behaviours, ONE PER ATTEMPT, in order:

    * ``("ok", sleep_s, text)`` — sleep, then answer with ``text``;
    * ``("timeout", sleep_s)`` — sleep, then raise
      ``openai.APITimeoutError`` (what the ``httpx`` READ timeout raises
      when a peer stops answering);
    * ``("status", sleep_s, code)`` — sleep, then raise an
      ``openai.InternalServerError`` with that status (503 is the
      retryable-status shape the facade swaps on).

    The fake stands in for ``daemon.graph.ThinkingChatOpenAI`` (the
    helper imports it at call time), so the WHOLE real stack runs —
    the helper, the real ``clean_llm_config`` choke point, the real HA
    facade — with no network and no provider contact.  It records the
    CONSTRUCTION kwargs (the wire-level contract) and every attempt
    (the endpoint the FailoverController had pointed the client at).

    ``root_client`` / ``root_async_client`` carry a plain settable
    ``base_url``: that is exactly the attribute the facade's
    ``FailoverController`` rewrites on a swap.
    """
    import httpx
    import openai
    from langchain_core.messages import AIMessage

    attempts: list[dict] = []
    created: list[object] = []

    # The REAL class supplies the class-level defaults ``clean_llm_config``
    # reads (``default_streaming`` / ``default_request_timeout`` /
    # ``default_request_gzip``) — the fake only overrides CONSTRUCTION and
    # ``invoke``, so the choke point runs against the production defaults.
    import daemon.graph as graph_mod

    class _RootClient:
        def __init__(self, base_url) -> None:
            self.base_url = base_url

    class _FakeThinkingClient:
        # The class-level defaults ``clean_llm_config`` reads — copied
        # from the REAL class so the choke point runs against the
        # production values.
        default_streaming = graph_mod.ThinkingChatOpenAI.default_streaming
        default_request_gzip = graph_mod.ThinkingChatOpenAI.default_request_gzip
        default_request_timeout = graph_mod.ThinkingChatOpenAI.default_request_timeout

        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs
            self.root_client = _RootClient(kwargs.get("base_url"))
            self.root_async_client = self.root_client
            created.append(self)

        def invoke(self, messages, **kwargs):
            index = len(attempts)
            behaviour = script[index] if index < len(script) else script[-1]
            kind = behaviour[0]
            sleep_s = float(behaviour[1])
            if sleep_s > 0:
                time.sleep(sleep_s)
            endpoint = self.root_client.base_url
            attempts.append(
                {"index": index, "kind": kind, "endpoint": endpoint}
            )
            request = httpx.Request("POST", endpoint or "http://127.0.0.1:9/v1")
            if kind == "ok":
                return AIMessage(content=behaviour[2])
            if kind == "timeout":
                raise openai.APITimeoutError(request=request)
            # "status" — a retryable HTTP status (503).
            response = httpx.Response(int(behaviour[2]), request=request)
            raise openai.InternalServerError(
                "the peer is unwell", response=response, body=None
            )

    monkeypatch.setattr(graph_mod, "ThinkingChatOpenAI", _FakeThinkingClient)
    return attempts, created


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


def test_the_site_hands_the_outer_budget_to_the_shared_helper(monkeypatch):
    """T1: the lane's budget reaches the shared helper — PER SITE.

    THE POINT OF THIS PIN: the helper's DEFAULTS are 180 s / 180 s / 3 / 2
    and the facade's SHARED wall-clock default is 45.0 s, so a service
    that passed NOTHING would inherit a budget that is not this lane's —
    the call would be cut far short of its documented window.  The fake
    helper records the call args, so a service that stops passing the
    per-site budget lands on the helper's defaults here and this test
    goes RED.

    THE TWO NUMBERS ARE SEPARATE CLAIMS: ``per_attempt_timeout_s`` is
    the lane's OWN per-attempt read deadline (180 s), while
    ``total_cap_s`` is the lane's DOCUMENTED TOTAL worst case
    (180 + backoff + 180 = 362 s — the helper's HARD mid-flight cap).
    """
    calls = _install_fake_stream_text(monkeypatch)

    service = _service()
    service._house_llm_call("hello")

    assert len(calls) == 1
    call = calls[0]
    # THE PER-ATTEMPT DEADLINE IS THE LANE'S OWN NUMBER — 180 s.
    assert call["per_attempt_timeout_s"] == LANE_TIMEOUT_S
    # THE HARD TOTAL CAP IS THE DOCUMENTED WORST CASE — 362 s.  It is
    # NOT the helper's 180 s default: that would silently HALVE the
    # lane's documented failover window.
    assert call["total_cap_s"] == LANE_TOTAL_BOUND_S
    assert call["total_cap_s"] != 180.0
    # THE RETRY DISCIPLINE IS THIN: one attempt per endpoint.
    assert call["transient_max"] == 1
    assert call["timeout_max"] == 1
    # THE SDK'S OWN RETRY IS OFF — the facade owns the retry discipline.
    assert call["sdk_max_retries"] == 0
    # THE OTHER PER-SITE PARAMETERS ARE THIS LANE'S — not the helper's.
    assert call["temperature"] == 0.2
    assert call["messages"] == [{"role": "user", "content": "hello"}]
    assert call["llm_config"] == service._llm_config


def test_the_facades_shared_default_is_untouched():
    """The FENCE: the facade's SHARED default stays 45.0 s.

    Widening the shared default would make EVERY other raw-SDK call
    site slower to fail over; the per-call keyword form is the only
    lever this lane is allowed to pull.
    """
    signature = inspect.signature(llm_failover.invoke_raw_with_failover)
    assert signature.parameters["wall_clock_cap_s"].default == 45.0


# ── T2: the client's own deadline + the wire flag ─────────────────────────


def test_the_client_is_streaming_with_the_lane_budget(monkeypatch):
    """T2: the constructed client's deadline is the lane's budget.

    MEASURED THROUGH THE REAL HELPER (only the engine client is faked):
    the helper hands ``clean_llm_config`` the lane's per-attempt timeout
    as ``request_timeout``, keeps the SDK's own retry OFF, and the
    streaming default puts ``"stream": true`` on the wire — the whole
    point of the migration (a non-streamed POST dies at Cloudflare's
    ~125 s read window).
    """
    _attempts, created = _install_scripted_client(
        monkeypatch, [("ok", 0.0, "OK")]
    )

    service = _service()
    service._house_llm_call("hello")

    assert created, "the house lane must construct the engine client"
    kwargs = created[0].kwargs
    # THE READ AXIS IS THE PER-ATTEMPT TIMEOUT: 180 s.
    assert kwargs["request_timeout"] == LANE_TIMEOUT_S
    # THE SDK'S OWN RETRY IS OFF — the facade owns the retry discipline.
    assert kwargs["max_retries"] == 0
    # THE WIRE IS STREAMED — the proxy's heartbeats keep it alive.
    assert kwargs["streaming"] is True
    # THE LANE'S PURPOSE-BOUND MODEL AND TEMPERATURE REACH THE WIRE.
    assert kwargs["model"] == LANE_MODEL
    assert kwargs["temperature"] == 0.2
    # THE PROXY IDENTITY PAIR + THE BUFFERING HEADER.
    headers = kwargs["default_headers"]
    assert headers["x-proxy-app"] == "ensemble"
    assert headers["x-proxy-interleaved-thinking"] == "True"
    assert headers["X-LLMProxy-Buffer-Response"] == "true"


# ── T3: the REFLECTION-PATH model pin ─────────────────────────────────────


def test_the_reflection_path_asks_for_the_quick_lane(monkeypatch):
    """T3: the model handed to the helper is the lane's ``quick``.

    This is a PATH pin, not a constant assertion: the boot-time dict
    carries the GLOBAL model (``agentic``) on purpose, so the assertion
    only passes if the lane's own knob actually wins on the way to the
    helper (which applies it to the wire config).
    """
    calls = _install_fake_stream_text(monkeypatch)

    service = _service()
    service._house_llm_call("hello")

    assert calls, "the house lane must reach the shared helper"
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

    calls = _install_fake_stream_text(monkeypatch)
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
# THE SHAPE (unchanged by the migration): the facade's
# ``wall_clock_cap_s`` is an INPUT to tenacity's stop predicate, NOT a
# hard total — ``stop_after_delay`` is checked BETWEEN attempts, so a
# primary that fails JUST UNDER the attempt deadline still buys a SECOND
# attempt with a FRESH per-attempt read timeout, and the TOTAL of one
# reflection call is
#
#     T (the per-attempt deadline) + backoff (≤ 2 s) + T.
#
# WHAT THE MIGRATION ADDED: the helper's ``total_cap_s`` is a HARD
# mid-flight cut at exactly that documented total (362 s at the shipped
# 180 s baseline), so the total is now ENFORCED as well as derived.
#
# THE LEGS BELOW MEASURE the ladder end to end through the REAL helper
# + the REAL facade (only the ENGINE CLIENT is a per-attempt script) —
# never the network.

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
#: one each attempt was pointed at — that is how a leg proves the ladder
#: reached the backup).
PRIMARY_URL = "http://127.0.0.1:9/v1"
BACKUP_URL = "http://127.0.0.1:10/v1"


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


def _measuring_total_cap(timeout_s: float = MEASURE_TIMEOUT_S) -> float:
    """The HARD total cap the lane derives for a given per-call timeout.

    The site derives it as ``T + backoff + T`` — the documented worst
    case — so at the measurement scale it is ``0.3 + 2.0 + 0.3 = 2.6``.
    """
    return timeout_s + MEMOIR_LLM_CALL_BACKOFF_MAX_S + timeout_s


def _neutralise_the_wait(monkeypatch):
    """Zero the tenacity backoff for a STRUCTURAL measurement.

    ``wait_exponential_jitter()`` is a CONSTANT 1-2 s — it does NOT
    scale with the per-attempt timeout, so at the measurement scale it
    would DOMINATE the timing and mask the structure the leg exists to
    prove (T + T).  The constant is added back ANALYTICALLY in the
    bound assertion, and the OTHER leg measures the real shape (with
    the REAL wait) end to end.
    """
    monkeypatch.setattr(
        llm_failover,
        "wait_exponential_jitter",
        lambda *args, **kwargs: (lambda retry_state: 0.0),
    )


def test_the_slow_primary_still_buys_the_backup_attempt(monkeypatch):
    """T8 (LEG 1): a primary just under the deadline still buys the swap.

    THE SHAPE: the facade's ``wall_clock_cap_s`` is an INPUT to
    tenacity's stop predicate, NOT a hard total, so a primary that
    fails JUST UNDER the per-attempt deadline still buys a SECOND
    attempt with a FRESH per-attempt read timeout.

    THE MEASUREMENT runs through the REAL helper + the REAL facade
    (only the ENGINE CLIENT is a per-attempt script): the primary
    sleeps just under the deadline and raises a timeout (what the
    ``httpx`` READ timeout raises); the backup sleeps the FULL deadline
    and raises the same way.

    THE WAIT IS NEUTRALISED HERE (see :func:`_neutralise_the_wait`) so
    the structural claim (T + T) is not masked by the constant backoff;
    the backoff is added back in the bound assertion and PAID FOR REAL
    in the next leg.
    """
    _neutralise_the_wait(monkeypatch)

    attempts, _created = _install_scripted_client(
        monkeypatch,
        [
            # the primary: JUST UNDER the per-attempt deadline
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
    # THE STRUCTURAL BOUND: T + T (the backoff is zeroed in this leg).
    assert elapsed <= 2 * MEASURE_TIMEOUT_S + SCHED_TOL_S
    # ... AND THE TOTAL IS MEASURABLY BELOW THE OLD DOUBLED SHAPE.
    assert elapsed < 3 * MEASURE_TIMEOUT_S + SCHED_TOL_S
    # THE DERIVED BOUND WITH THE BACKOFF ADDED BACK (the production
    # shape: T + backoff + T — which IS the hard cap the lane passes).
    assert elapsed <= (
        MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S
    )
    # THE HARD CAP DID NOT CUT THE LADDER: the total stayed inside it.
    assert elapsed < _measuring_total_cap()
    print(
        "[memoir-t8] LEG 1 (structural, wait neutralised): "
        f"T={MEASURE_TIMEOUT_S}s cap={_measuring_total_cap():.3f}s "
        f"elapsed={elapsed:.3f}s "
        f"bound={2 * MEASURE_TIMEOUT_S + SCHED_TOL_S:.3f}s"
    )


def test_the_real_backoff_is_paid_inside_the_documented_bound(monkeypatch):
    """T8 (LEG 1b): the PRODUCTION shape, with the REAL tenacity wait.

    A primary that fails FAST (an immediate retryable status) buys the
    backup attempt, with tenacity's own backoff
    (``wait_exponential_jitter()`` = 1 s + U(0, 1)) in play: the total
    is the DERIVED BOUND — ``T + backoff + T`` — and the elapsed time
    proves the wait was NOT skipped AND that the hard cap did not fire.
    """
    attempts, _created = _install_scripted_client(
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

    # THE BACKOFF WAS REALLY PAID (tenacity waits >= 1 s before the
    # second attempt).
    assert elapsed >= 1.0
    # THE DERIVED BOUND: T + backoff + T.
    assert elapsed <= (
        MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S
    )
    # THE HARD CAP DID NOT FIRE.
    assert elapsed < _measuring_total_cap()
    print(
        "[memoir-t8] LEG 1b (real tenacity wait): "
        f"T={MEASURE_TIMEOUT_S}s cap={_measuring_total_cap():.3f}s "
        f"elapsed={elapsed:.3f}s "
        f"bound={MEASURE_TIMEOUT_S + BACKOFF_MAX_S + MEASURE_TIMEOUT_S + SCHED_TOL_S:.3f}s"
    )


def test_the_production_sizing_documents_the_total_bound(monkeypatch):
    """T8 (the production scale): 180 + 2 + 180 = 362 s.

    The measured legs prove the SHAPE at a small scale; this pins the
    production arithmetic the shape buys — AS THE PARAMETERS THE SITE
    HANDS THE HELPER.

    THE NEW TRUTH (the 88 s -> 180 s raise): the TOTAL worst case per
    call (362 s) now OUTLIVES the 180 s tick budget.  That is BY
    DESIGN — the tick budget is a PRE-DISPATCH check BETWEEN chunks; it
    bounds how much of the pass is LEFT TO DISPATCH and NEVER aborts an
    in-flight call.  The PRE-raise contract (``LANE_TOTAL_BOUND_S <=
    TOTAL_BUDGET_S``) held at 88 s and is DELIBERATELY no longer
    asserted: this pin records the HONEST relation (the per-call total
    EXCEEDS the tick budget) instead of hiding it.
    """
    calls = _install_fake_stream_text(monkeypatch)
    _service()._house_llm_call("hello")

    assert MEMOIR_REFLECTION_CALL_TIMEOUT_S == LANE_TIMEOUT_S == 180.0
    assert MEMOIR_LLM_CALL_BACKOFF_MAX_S == BACKOFF_MAX_S
    assert (
        LANE_TIMEOUT_S + BACKOFF_MAX_S + LANE_TIMEOUT_S == LANE_TOTAL_BOUND_S
    )
    assert LANE_TOTAL_BOUND_S == 362.0
    # THE SITE SPENDS EXACTLY THAT ARITHMETIC — the per-attempt deadline
    # AND the hard total cap it hands the helper.
    assert calls[0]["per_attempt_timeout_s"] == LANE_TIMEOUT_S
    assert calls[0]["total_cap_s"] == LANE_TOTAL_BOUND_S
    # THE TICK BUDGET IS A SEPARATE KNOB AND IT IS UNCHANGED.
    assert MemoirReflectionConfig().tick_budget_s == TOTAL_BUDGET_S == 180.0
    # THE HONEST NEW SHAPE: the per-call worst case now OUTLIVES the
    # tick budget (the tick budget never aborts an in-flight call).
    assert LANE_TOTAL_BOUND_S > TOTAL_BUDGET_S
