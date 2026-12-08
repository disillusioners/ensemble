"""Sibling-lane per-call timeout treatment (memoir-reflect-siblings).

Pins that the two SIBLING memoir lanes that share the reflection engine's
LLM facade — the PERSONA GATE and the POIGNANCY scorer — carry the same
per-call timeout treatment as the reflection engine's own cut:

* the facade is invoked with ``transient_max=1``, ``timeout_max=1`` and
  ``wall_clock_cap_s == <the lane's own call timeout>``;
* the constructed ``openai.OpenAI`` client's ``httpx`` timeout equals that
  same value;
* the persona gate's model fallback literal agrees with the lane family's
  default (``"quick"``).
"""

from __future__ import annotations

import pathlib
from unittest.mock import MagicMock

import openai
import pytest
from sqlmodel import SQLModel, create_engine

from daemon.repositories.memoir.repository import MemoirRepository
from daemon.repositories.memoir.repository import MemoirPersonaRepository
from daemon.services.memoir_persona_gate import MemoirPersonaGateService
from daemon.services.memoir_poignancy_service import (
    MEMOIR_POIGNANCY_CALL_TIMEOUT_S,
    MemoirPoignancyService,
)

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


def _fake_response(content="OK"):
    class _Msg:
        pass

    _Msg.content = content

    class _Choice:
        message = _Msg()

    class _Resp:
        choices = [_Choice()]

    return _Resp()


def _install_fake_openai(created, calls):
    """Patch openai.OpenAI with a fake that records construction + calls."""

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _fake_response("OK")

    class _FakeChat:
        def __init__(self):
            self.completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(self)
            self.chat = _FakeChat()

    import openai as _openai

    return _FakeClient


# ── Persona gate ─────────────────────────────────────────────────────────────


def test_s1_persona_gate_facade_kwargs(engine, persona_repo, monkeypatch):
    """S1: facade gets wall_clock_cap_s == own timeout + transient/timeout_max==1."""
    created = []
    calls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _fake_response("OK")

    class _FakeChat:
        def __init__(self):
            self.completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(self)
            self.chat = _FakeChat()

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)

    captured = {}

    def _fake_invoke(factory, llm_config, **kwargs):
        captured["llm_config"] = dict(llm_config)
        captured["factory_kwargs"] = kwargs
        return factory()

    import daemon.services.llm_failover as failover

    monkeypatch.setattr(failover, "invoke_raw_with_failover", _fake_invoke)
    monkeypatch.setattr(failover, "current_failover_url", lambda: None)

    svc = MemoirPersonaGateService(
        engine,
        persona_repository=persona_repo,
        llm_config={"model": "test-model", "api_key": "k", "base_url": "http://127.0.0.1:9/v1"},
        call_timeout_s=12.5,
    )
    assert svc._house_llm_call("hello") == "OK"

    assert captured["factory_kwargs"].get("transient_max") == 1
    assert captured["factory_kwargs"].get("timeout_max") == 1
    assert captured["factory_kwargs"].get("wall_clock_cap_s") == 12.5
    assert captured["factory_kwargs"].get("wall_clock_cap_s") == svc._call_timeout_s


def test_s2_persona_gate_httpx_timeout(engine, persona_repo, monkeypatch):
    """S2: constructed client's httpx timeout == gate's own call timeout."""
    created = []
    calls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _fake_response("OK")

    class _FakeChat:
        def __init__(self):
            self.completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(self)
            self.chat = _FakeChat()

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)

    def _fake_invoke(factory, llm_config, **kwargs):
        return factory()

    import daemon.services.llm_failover as failover

    monkeypatch.setattr(failover, "invoke_raw_with_failover", _fake_invoke)
    monkeypatch.setattr(failover, "current_failover_url", lambda: None)

    svc = MemoirPersonaGateService(
        engine,
        persona_repository=persona_repo,
        llm_config={"model": "test-model", "api_key": "k", "base_url": "http://127.0.0.1:9/v1"},
        call_timeout_s=12.5,
    )
    assert svc._house_llm_call("hello") == "OK"

    assert len(created) == 1
    timeout = created[0].kwargs["timeout"]
    assert float(timeout.read) == 12.5
    assert float(timeout.connect) == 5.0


def test_s3_persona_gate_model_fallback_quick(engine, persona_repo, monkeypatch):
    """S3: empty-model config -> model kwarg reaching create is 'quick'."""
    created = []
    calls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _fake_response("OK")

    class _FakeChat:
        def __init__(self):
            self.completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(self)
            self.chat = _FakeChat()

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)

    def _fake_invoke(factory, llm_config, **kwargs):
        return factory()

    import daemon.services.llm_failover as failover

    monkeypatch.setattr(failover, "invoke_raw_with_failover", _fake_invoke)
    monkeypatch.setattr(failover, "current_failover_url", lambda: None)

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


def test_s5_poignancy_facade_kwargs(engine, monkeypatch):
    """S5: facade gets wall_clock_cap_s == 30.0 + transient/timeout_max==1."""
    from sqlmodel import Session

    repo = MemoirRepository(engine)

    created = []
    calls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _fake_response("5")

    class _FakeChat:
        def __init__(self):
            self.completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(self)
            self.chat = _FakeChat()

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)

    captured = {}

    def _fake_invoke(factory, llm_config, **kwargs):
        captured["llm_config"] = dict(llm_config)
        captured["factory_kwargs"] = kwargs
        return factory()

    import daemon.services.llm_failover as failover

    monkeypatch.setattr(failover, "invoke_raw_with_failover", _fake_invoke)
    monkeypatch.setattr(failover, "current_failover_url", lambda: None)

    service = MemoirPoignancyService(
        repository=repo,
        config=None,
        llm_config={"base_url": "http://example.invalid/v1", "model": "m", "api_key": "k"},
    )
    # drive house caller
    assert service._house_llm_call("hello") == "5"

    assert captured["factory_kwargs"].get("transient_max") == 1
    assert captured["factory_kwargs"].get("timeout_max") == 1
    assert captured["factory_kwargs"].get("wall_clock_cap_s") == 30.0


def test_s6_poignancy_httpx_timeout(engine, monkeypatch):
    """S6: constructed client's httpx timeout is 30.0."""
    repo = MemoirRepository(engine)

    created = []
    calls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return _fake_response("5")

    class _FakeChat:
        def __init__(self):
            self.completions = _FakeCompletions()

    class _FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            created.append(self)
            self.chat = _FakeChat()

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)

    def _fake_invoke(factory, llm_config, **kwargs):
        return factory()

    import daemon.services.llm_failover as failover

    monkeypatch.setattr(failover, "invoke_raw_with_failover", _fake_invoke)
    monkeypatch.setattr(failover, "current_failover_url", lambda: None)

    service = MemoirPoignancyService(
        repository=repo,
        config=None,
        llm_config={"base_url": "http://example.invalid/v1", "model": "m", "api_key": "k"},
    )
    assert service._house_llm_call("hello") == "5"

    assert len(created) == 1
    timeout = created[0].kwargs["timeout"]
    assert float(timeout.read) == 30.0
    assert float(timeout.connect) == 5.0
