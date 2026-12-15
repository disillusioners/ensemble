"""Sibling-lane per-call timeout treatment (memoir-reflect-siblings).

Pins that the two SIBLING memoir lanes that share the reflection engine's
LLM lane — the PERSONA GATE and the POIGNANCY scorer — carry the same
per-call timeout treatment as the reflection engine's own cut, THROUGH
THE SHARED STREAMING HELPER
(:func:`daemon.services.embedded_llm_stream.stream_text`) that is now the
one seam every embedded caller uses:

* the helper is called with ``transient_max=1``, ``timeout_max=1``,
  ``per_attempt_timeout_s == <the lane's own call timeout>`` and
  ``total_cap_s == T + backoff + T`` (the documented total worst case,
  which is now the helper's HARD mid-flight cap);
* the engine client the helper constructs carries that same value as its
  ``request_timeout``, keeps the SDK's own retry OFF
  (``max_retries=0``) and is a STREAMING client (``streaming=True``);
* the persona gate's model fallback literal agrees with the lane family's
  default (``"quick"``).

NO network: the helper is either a recording FAKE (the call-args pins) or
driven end to end with a fake ENGINE CLIENT (the client-level pins).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlmodel import SQLModel, create_engine

from daemon.repositories.memoir.repository import MemoirRepository
from daemon.repositories.memoir.repository import MemoirPersonaRepository
from daemon.services.memoir_persona_gate import MemoirPersonaGateService
from daemon.services.memoir_poignancy_service import (
    MEMOIR_POIGNANCY_CALL_TIMEOUT_S,
    MemoirPoignancyService,
)
from daemon.services.memoir_reflection_service import MEMOIR_LLM_CALL_BACKOFF_MAX_S

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_ALL_KNOBS = (
    "ENSEMBLE_MEMOIR_POIGNANCY_ENABLED",
    "ENSEMBLE_MEMOIR_POIGNANCY_BACKFILL_MAX",
    "ENSEMBLE_MEMOIR_POIGNANCY_TICK_S",
    "ENSEMBLE_MEMOIR_POIGNANCY_BATCH_CAP",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for name in _ALL_KNOBS:
        monkeypatch.delenv(name, raising=False)
    try:
        from daemon.config import _reset_v2_knob_warnings
        from daemon.tools.memoir_knob import reset_boot_log_state

        _reset_v2_knob_warnings()
        reset_boot_log_state()
    except Exception:  # noqa: BLE001
        pass
    yield
    try:
        from daemon.config import _reset_v2_knob_warnings
        from daemon.tools.memoir_knob import reset_boot_log_state

        _reset_v2_knob_warnings()
        reset_boot_log_state()
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture()
def engine():
    eng = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def persona_repo(engine):
    repo = MemoirPersonaRepository(engine)
    draft = repo.create_draft("ari", "# Ari Persona\n\nI am Ari.", source="seed")
    repo.submit(draft.id)
    actor = MagicMock()
    actor.auth_method = "session"
    repo.approve(draft.id, actor)
    return repo


def _install_fake_stream_text(monkeypatch, text: str = "OK"):
    """Install a fake ``stream_text`` — records the per-site call args."""
    calls: list[dict] = []

    def _fake_stream_text(**kwargs):
        calls.append(kwargs)
        return text

    monkeypatch.setattr(
        "daemon.services.embedded_llm_stream.stream_text", _fake_stream_text
    )
    return calls


def _install_recording_client(monkeypatch, text: str = "OK"):
    """Patch the ENGINE client so the REAL helper + facade run offline.

    The fake records every construction (the wire-level contract: the
    request deadline, the SDK retry, the streaming flag) and answers
    ``text`` on every attempt.  The class-level defaults
    ``clean_llm_config`` reads are copied from the REAL class.
    """
    import daemon.graph as graph_mod
    from langchain_core.messages import AIMessage

    created: list[object] = []

    class _RootClient:
        def __init__(self, base_url):
            self.base_url = base_url

    class _FakeThinkingClient:
        default_streaming = graph_mod.ThinkingChatOpenAI.default_streaming
        default_request_gzip = graph_mod.ThinkingChatOpenAI.default_request_gzip
        default_request_timeout = graph_mod.ThinkingChatOpenAI.default_request_timeout

        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.root_client = _RootClient(kwargs.get("base_url"))
            self.root_async_client = self.root_client
            created.append(self)

        def invoke(self, messages, **kwargs):
            return AIMessage(content=text)

    monkeypatch.setattr(graph_mod, "ThinkingChatOpenAI", _FakeThinkingClient)
    return created


def _expected_total_cap(timeout_s: float) -> float:
    """The documented total the site derives: ``T + backoff + T``."""
    return timeout_s + MEMOIR_LLM_CALL_BACKOFF_MAX_S + timeout_s


# ── Persona gate ─────────────────────────────────────────────────────────────


def test_s1_persona_gate_hands_the_lane_budget_to_the_helper(
    engine, persona_repo, monkeypatch
):
    """S1: the helper gets the gate's own timeout + the documented total."""
    calls = _install_fake_stream_text(monkeypatch, text="OK")

    svc = MemoirPersonaGateService(
        engine,
        persona_repository=persona_repo,
        llm_config={"model": "test-model", "api_key": "k", "base_url": "http://127.0.0.1:9/v1"},
        call_timeout_s=12.5,
    )
    assert svc._house_llm_call("hello") == "OK"

    assert len(calls) == 1
    call = calls[0]
    # THE PER-ATTEMPT DEADLINE RIDES THE GATE'S OWN KNOB.
    assert call["per_attempt_timeout_s"] == 12.5
    assert call["per_attempt_timeout_s"] == svc._call_timeout_s
    # THE HARD TOTAL CAP RIDES IT TOO: T + backoff + T.
    assert call["total_cap_s"] == _expected_total_cap(12.5) == 27.0
    # THE RETRY DISCIPLINE IS THIN: one attempt per endpoint.
    assert call["transient_max"] == 1
    assert call["timeout_max"] == 1
    # THE SDK'S OWN RETRY IS OFF — the facade owns the retry discipline.
    assert call["sdk_max_retries"] == 0
    # THE GATE'S OWN TEMPERATURE AND MESSAGES SHAPE.
    assert call["temperature"] == 0.2
    assert call["messages"] == [{"role": "user", "content": "hello"}]


def test_s2_persona_gate_client_deadline(engine, persona_repo, monkeypatch):
    """S2: the constructed client's request deadline is the gate's timeout.

    MEASURED through the real helper + the real facade (only the engine
    client is fake): the helper maps ``per_attempt_timeout_s`` onto the
    client's ``request_timeout``, keeps the SDK's retry OFF and streams.
    """
    created = _install_recording_client(monkeypatch)

    svc = MemoirPersonaGateService(
        engine,
        persona_repository=persona_repo,
        llm_config={"model": "test-model", "api_key": "k", "base_url": "http://127.0.0.1:9/v1"},
        call_timeout_s=12.5,
    )
    assert svc._house_llm_call("hello") == "OK"

    assert len(created) == 1
    kwargs = created[0].kwargs
    assert kwargs["request_timeout"] == 12.5
    assert kwargs["max_retries"] == 0
    assert kwargs["streaming"] is True


def test_s3_persona_gate_model_fallback_quick(engine, persona_repo, monkeypatch):
    """S3: empty-model config -> the model handed to the helper is 'quick'."""
    calls = _install_fake_stream_text(monkeypatch, text="OK")

    # empty model: config has no model key
    svc = MemoirPersonaGateService(
        engine,
        persona_repository=persona_repo,
        llm_config={"api_key": "k", "base_url": "http://127.0.0.1:9/v1"},
        call_timeout_s=12.5,
    )
    assert svc._house_llm_call("hello") == "OK"

    assert calls and calls[0]["model"] == "quick"


# ── Poignancy ────────────────────────────────────────────────────────────────


def test_s4_poignancy_constant():
    """S4: MEMOIR_POIGNANCY_CALL_TIMEOUT_S == 30.0 (V2-44: the per-call knob stays 30 s)."""
    assert MEMOIR_POIGNANCY_CALL_TIMEOUT_S == 30.0


def test_s5_poignancy_hands_the_lane_budget_to_the_helper(engine, monkeypatch):
    """S5: the helper gets the poignancy lane's own budget + the total."""
    repo = MemoirRepository(engine)
    calls = _install_fake_stream_text(monkeypatch, text="5")

    service = MemoirPoignancyService(
        repository=repo,
        config=None,
        llm_config={"base_url": "http://example.invalid/v1", "model": "m", "api_key": "k"},
    )
    assert service._house_llm_call("hello") == "5"

    call = calls[0]
    assert call["per_attempt_timeout_s"] == 30.0
    # THE HARD TOTAL CAP: 30 + 2 + 30 = 62 s.
    assert call["total_cap_s"] == _expected_total_cap(30.0) == 62.0
    assert call["transient_max"] == 1
    assert call["timeout_max"] == 1
    assert call["sdk_max_retries"] == 0
    assert call["temperature"] == 0.0


def test_s6_poignancy_client_deadline(engine, monkeypatch):
    """S6: the constructed client's request deadline is 30.0 — and it streams."""
    repo = MemoirRepository(engine)
    created = _install_recording_client(monkeypatch, text="5")

    service = MemoirPoignancyService(
        repository=repo,
        config=None,
        llm_config={"base_url": "http://example.invalid/v1", "model": "m", "api_key": "k"},
    )
    assert service._house_llm_call("hello") == "5"

    assert len(created) == 1
    kwargs = created[0].kwargs
    assert kwargs["request_timeout"] == 30.0
    assert kwargs["max_retries"] == 0
    assert kwargs["streaming"] is True
