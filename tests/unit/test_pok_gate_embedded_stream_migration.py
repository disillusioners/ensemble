"""FIX-1 migration evidence: the POK judge reads finish_reason="length" intact.

Round 1 migrated ``_house_llm_call`` onto ``stream_text`` but left
``check_truncation`` at its default ``True``. The engine's Check 1
(``daemon/response_validation._is_truncated_response``) then raises
``LLMResponseValidationError`` inside the facade's retry scope (it is in
``TRANSIENT_EXCEPTIONS``), so the facade burned its transient budget and
re-raised; ``_house_llm_call`` only catches ``EmptyLLMResponseError``, so
``_call_judge_with_retry`` classified the answer ``llm_error``. Two
consequences: (a) a COMPLETE parseable verdict with finish_reason=length
was refused as llm_error (the exact 128-live-refusals defect M1 fixed);
(b) a parse failure with finish_reason=length classified llm_error, not
truncated, so the M1 escalated retry never fired. The M1 pins in round 1
used ``_install_scripted_seam`` and never reached ``validate_llm_response``
— that is why they stayed green.

The fix is ONE kwarg: ``check_truncation=False`` on the ``stream_text``
call, so the judge's M1 owns truncation classification. Everything else
is unchanged (total_cap_s=remaining, per_attempt=min(timeout_s,remaining),
cancel_grace_s=0.0, retry 3/2, sdk 0, site, sink, the pre-check, the error
contract, ``_call_judge_with_retry`` byte-identical).

Everything here is NETWORK-FREE: the outbound request is intercepted at the
httpx transport boundary with ``httpx.MockTransport`` (in-process, no ports,
no sockets, no live model). The M1 pins run through the ACTUAL facade —
``httpx.MockTransport`` SSE whose final chunk carries finish_reason="length",
NO ``_install_scripted_seam``, NO monkeypatching of
``validate_llm_response`` / ``classify_llm_errors`` / the facade; only
``http_client=`` is injected via the module-level ``stream_text`` wrapper
that forwards to the real helper.

Verification map:

* (1) length + COMPLETE parseable verdict JSON -> ``_call_judge_with_retry``
      ACCEPTS it on attempt 1 (verdict parsed; exactly ONE request; no
      retry; no POKGateUnavailable).
* (2) length + UNPARSEABLE body -> classified ``truncated`` -> the ONE
      retry is the ESCALATED attempt (attempt 2's request body carries the
      JSON-only clause in the system prompt and the larger max_tokens); if
      attempt 2 also fails -> POKGateUnavailable reason ``truncated``.
* (3) length + both fields empty -> ``truncated`` (M1's both-empty rule;
      exercised with the empty-response guard disabled, since with the
      guard ON the empty aggregate is Check 3 -> llm_error — see (5)).
* (4) MUTANTS (patch SOURCE -> RED -> restore byte-identical sha -> GREEN),
      both directions proven: M-1 remove ``check_truncation=False`` from the
      call -> (1) RED (llm_error) and (2) RED (llm_error instead of
      truncated/escalated); M-2 make ``_call_judge_with_retry`` classify a
      parse failure with finish_reason==length as ``unparsable`` instead of
      ``truncated`` -> (2) RED.
* (5) Check 3 unchanged through the wire: an empty response still ->
      llm_error (the existing empty test stays green).
* (6) exact-kwargs pin: ``check_truncation is False`` (everything else
      pinned as before); the drop-the-header mutation leg and the negative
      pins stay green.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time

import httpx
import pytest

from daemon.services import embedded_llm_stream as els
from daemon.services import llm_stream_watchdog as wd
from daemon.services import pok_gate
from daemon.services.pok_gate import (
    JSON_ONLY_ESCALATION_CLAUSE,
    POKGateUnavailable,
    JudgePrompt,
    _call_judge_with_retry,
    _house_llm_call,
    parse_verdict_payload,
)
from daemon.services.pok_gate_timeout_resolver import (
    DEFAULT_GATE_MAX_TOKENS,
    reset_gate_timeout_resolver_for_tests,
)

PROXY_BASE_URL = "https://llm.test.local/v1"
SECRET_KEY = "sk-SECRET-KEY-4b8e"
MODEL = "quick"

SYSTEM_HALF = "SYSTEM-HALF: judge the write"
USER_HALF = "USER-HALF: slug s, body b, reason r"

_JUDGE_JSON = (
    '{"verdict": "ACCEPT", "family": "scope", "explanation": "ok", '
    '"alternative": null, "confidence": 0.9, "target_slug": null, '
    '"merged_body_proposal": null, "proposed_slug": null, "question": null}'
)

CONNECTED = b": connected\n\n"
HEARTBEAT = b": heartbeat\n\n"
DONE = b"data: [DONE]\n\n"

_USAGE = {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46}


def _chunk(delta, finish_reason=None, usage=None, model="test-model", cid="chatcmpl-pg-1"):
    c = {
        "id": cid,
        "object": "chat.completion.chunk",
        "created": 1735689600,
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    if usage is not None:
        c["usage"] = usage
    return c


def _sse_event(payload):
    return ("data: " + json.dumps(payload, separators=(",", ":")) + "\n\n").encode("utf-8")


def _sse_body(content, finish_reason="stop"):
    out = [CONNECTED]
    out.append(_sse_event(_chunk({"role": "assistant"})))
    if content:
        out.append(_sse_event(_chunk({"content": content})))
        out.append(HEARTBEAT)
    out.append(_sse_event(_chunk({}, finish_reason=finish_reason, usage=_USAGE)))
    out.append(DONE)
    return b"".join(out)


class _WireTap:
    def __init__(self, content=_JUDGE_JSON, finish_reason="stop"):
        self.bodies = []
        self.headers = []
        self._content = content
        self._finish_reason = finish_reason

    def handler(self, request):
        body = json.loads(request.content)
        self.bodies.append(body)
        self.headers.append(dict(request.headers))
        if body.get("stream"):
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=_sse_body(self._content, self._finish_reason),
                request=request,
            )
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            content=json.dumps(
                {
                    "id": "chatcmpl-pg-1",
                    "object": "chat.completion",
                    "created": 1735689600,
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": self._content},
                            "finish_reason": self._finish_reason,
                        }
                    ],
                    "usage": _USAGE,
                }
            ).encode("utf-8"),
            request=request,
        )


class _ErrorTap:
    def __init__(self, status_code=500):
        self.status_code = status_code
        self.requests = 0

    def handler(self, request):
        self.requests += 1
        return httpx.Response(
            self.status_code,
            headers={"Content-Type": "application/json"},
            content=b'{"error": "boom"}',
            request=request,
        )


def _mock_client(tap):
    return httpx.Client(transport=httpx.MockTransport(tap.handler), base_url=PROXY_BASE_URL)


def _install_real_seam(monkeypatch, client):
    real = els.stream_text

    def _wrapper(**kwargs):
        kwargs.setdefault("http_client", client)
        return real(**kwargs)

    monkeypatch.setattr(pok_gate, "stream_text", _wrapper)


def _llm_config(**extra):
    cfg = {"api_key": SECRET_KEY, "base_url": PROXY_BASE_URL}
    cfg.update(extra)
    return cfg


def _prompt():
    return JudgePrompt(system=SYSTEM_HALF, user=USER_HALF)


def _gate_call():
    return _call_judge_with_retry(
        _prompt(), llm_config=_llm_config(), llm_call=None, model=MODEL
    )


@pytest.fixture(autouse=True)
def _hermetic_gate_env(monkeypatch):
    import os

    from daemon.services import llm_failover
    from tenacity import wait_none

    for var in (
        "ENSEMBLE_POK_GATE_TIMEOUT_S",
        "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
        "POK_GATE_MAX_TOKENS",
    ):
        os.environ.pop(var, None)
    reset_gate_timeout_resolver_for_tests()
    monkeypatch.setattr(
        llm_failover, "wait_exponential_jitter", lambda: wait_none()
    )
    yield
    for var in (
        "ENSEMBLE_POK_GATE_TIMEOUT_S",
        "ENSEMBLE_POK_GATE_WALL_CLOCK_S",
        "POK_GATE_MAX_TOKENS",
    ):
        os.environ.pop(var, None)
    reset_gate_timeout_resolver_for_tests()


def _fast_wall(monkeypatch, cap_s=5.0):
    monkeypatch.setattr(pok_gate, "get_gate_wall_clock_cap_s", lambda: cap_s)
    monkeypatch.setattr(pok_gate, "get_gate_timeout_s", lambda: cap_s)
    monkeypatch.setattr(pok_gate, "get_gate_max_retries", lambda: 1)


def _assert_wire(tap):
    assert len(tap.bodies) == 1
    body = tap.bodies[0]
    assert body.get("stream") is True
    headers = tap.headers[0]
    assert headers.get("x-proxy-app") == "ensemble"
    assert headers.get("x-proxy-interleaved-thinking") == "True"
    assert headers.get("x-llmproxy-buffer-response") == "true"
    assert body.get("model") == MODEL
    assert body.get("temperature") == 0.0
    wire_cap = body.get("max_tokens")
    if wire_cap is None:
        wire_cap = body.get("max_completion_tokens")
    assert wire_cap == DEFAULT_GATE_MAX_TOKENS
    assert body.get("messages") == [
        {"role": "system", "content": SYSTEM_HALF},
        {"role": "user", "content": USER_HALF},
    ]


# ---------------------------------------------------------------------------
# (1) length + complete parseable verdict -> ACCEPTED on attempt 1
# ---------------------------------------------------------------------------


class TestLengthCompleteVerdictAccepted:
    def test_length_with_complete_parseable_verdict_is_accepted_on_attempt_one(
        self, monkeypatch
    ):
        tap = _WireTap(content=_JUDGE_JSON, finish_reason="length")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        _fast_wall(monkeypatch)
        try:
            raw = _gate_call()
        finally:
            client.close()
        assert parse_verdict_payload(raw)["verdict"] == "ACCEPT"
        assert parse_verdict_payload(raw)["family"] == "scope"
        # exactly ONE request, no retry, no POKGateUnavailable
        assert len(tap.bodies) == 1


# ---------------------------------------------------------------------------
# (2) length + unparseable -> truncated, escalated retry
# ---------------------------------------------------------------------------


class TestLengthUnparseableTruncatedEscalates:
    def test_length_with_unparseable_body_classifies_truncated_and_escalates(
        self, monkeypatch
    ):
        tap = _WireTap(content="total garbage not json", finish_reason="length")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        _fast_wall(monkeypatch)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
        finally:
            client.close()
        assert excinfo.value.reason == "truncated"
        assert len(tap.bodies) == 2
        # escalated attempt: JSON-only clause in the system prompt + bigger cap
        assert tap.bodies[1]["messages"][0]["content"].endswith(
            JSON_ONLY_ESCALATION_CLAUSE
        )
        assert not tap.bodies[0]["messages"][0]["content"].endswith(
            JSON_ONLY_ESCALATION_CLAUSE
        )
        cap0 = tap.bodies[0].get("max_tokens")
        if cap0 is None:
            cap0 = tap.bodies[0].get("max_completion_tokens")
        cap1 = tap.bodies[1].get("max_tokens")
        if cap1 is None:
            cap1 = tap.bodies[1].get("max_completion_tokens")
        assert cap1 > cap0
        assert cap1 == 16384


# ---------------------------------------------------------------------------
# (3) length + both fields empty -> truncated (guard disabled)
# ---------------------------------------------------------------------------


class TestLengthBothEmptyTruncated:
    def test_length_with_both_fields_empty_is_truncated(self, monkeypatch):
        from daemon.response_validation import install_empty_guard_config

        install_empty_guard_config(enabled=False, compaction_skip=False)
        try:
            tap = _WireTap(content="", finish_reason="length")
            client = _mock_client(tap)
            _install_real_seam(monkeypatch, client)
            _fast_wall(monkeypatch)
            try:
                with pytest.raises(POKGateUnavailable) as excinfo:
                    _gate_call()
            finally:
                client.close()
            assert excinfo.value.reason == "truncated"
        finally:
            install_empty_guard_config(enabled=True, compaction_skip=False)
            reset_gate_timeout_resolver_for_tests()


# ---------------------------------------------------------------------------
# (5) Check 3 unchanged through the wire: empty -> llm_error
# ---------------------------------------------------------------------------


class TestEmptyResponseStillLlmError:
    def test_an_empty_response_classifies_llm_error(self, monkeypatch):
        tap = _WireTap(content=None, finish_reason="stop")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        _fast_wall(monkeypatch)
        try:
            with pytest.raises(POKGateUnavailable) as excinfo:
                _gate_call()
        finally:
            client.close()
        assert excinfo.value.reason == "llm_error"

    def test_an_empty_response_records_the_empty_shape_and_the_typed_valueerror(
        self, monkeypatch
    ):
        tap = _WireTap(content=None, finish_reason="stop")
        client = _mock_client(tap)
        _install_real_seam(monkeypatch, client)
        sink = {}
        try:
            with pytest.raises(ValueError) as excinfo:
                _house_llm_call(
                    _llm_config(),
                    _prompt(),
                    model=MODEL,
                    timeout_s=10.0,
                    wall_clock_cap_s=10.0,
                    shape_sink=sink,
                )
        finally:
            client.close()
        assert "pok_gate_response_empty: no choices" in str(excinfo.value)
        assert sink["model"] == MODEL
        assert sink["content_len"] == 0
        assert sink["reasoning_len"] == 0
        assert sink["finish_reason"] is None
        # content-free sink: no raw text leaked
        assert "content" not in sink
        assert "reasoning_content" not in sink


# ---------------------------------------------------------------------------
# (6) exact-kwargs pin (real seam)
# ---------------------------------------------------------------------------


class TestExactKwargsShipped:
    def test_the_exact_stream_text_kwargs_shipped(self, monkeypatch):
        # scripted seam is fine here: this pins the kwargs the judge HANDS
        # the seam, which are computed before any wire traffic.
        calls = []
        remaining_script = [{"content": _JUDGE_JSON, "finish_reason": "stop"}]

        def _fake(**kwargs):
            calls.append(dict(kwargs))
            return _JUDGE_JSON

        monkeypatch.setattr(pok_gate, "stream_text", _fake)
        deadline = time.monotonic() + 0.5
        _house_llm_call(
            _llm_config(base_url_backup="https://backup.test.local/v1"),
            _prompt(),
            model=MODEL,
            timeout_s=600.0,
            wall_clock_cap_s=600.0,
            deadline=deadline,
        )
        assert len(calls) == 1
        kwargs = calls[0]
        assert kwargs["total_cap_s"] <= 0.5 + 1e-3
        assert kwargs["total_cap_s"] > 0.0
        assert kwargs["total_cap_s"] < 1.0
        assert kwargs["per_attempt_timeout_s"] == min(600.0, kwargs["total_cap_s"])
        assert kwargs["per_attempt_timeout_s"] < 600.0
        assert kwargs["cancel_grace_s"] == 0.0
        assert kwargs["transient_max"] == 3
        assert kwargs["timeout_max"] == 2
        assert kwargs["sdk_max_retries"] == 0
        assert kwargs["site"] == "pok_gate.judge"
        assert kwargs["check_truncation"] is False
        assert kwargs["model"] == MODEL
        assert kwargs["temperature"] == 0.0
        assert kwargs["max_tokens"] == DEFAULT_GATE_MAX_TOKENS
        assert kwargs["messages"] == [
            {"role": "system", "content": SYSTEM_HALF},
            {"role": "user", "content": USER_HALF},
        ]
        assert kwargs["llm_config"] == {
            "base_url": PROXY_BASE_URL,
            "base_url_backup": "https://backup.test.local/v1",
            "api_key": SECRET_KEY,
        }


# ---------------------------------------------------------------------------
# drop-the-header mutation leg (kept green)
# ---------------------------------------------------------------------------


class TestDropTheHeaderMutationLeg:
    def test_dropping_x_proxy_app_turns_the_wire_assertion_red_then_green(
        self, monkeypatch
    ):
        real_headers = els._proxy_default_headers

        def mutant(llm_config, headers):
            out = real_headers(llm_config, headers)
            out.pop("x-proxy-app", None)
            return out

        els._proxy_default_headers = mutant
        try:
            tap = _WireTap()
            client = _mock_client(tap)
            _install_real_seam(monkeypatch, client)
            try:
                _house_llm_call(
                    _llm_config(),
                    _prompt(),
                    model=MODEL,
                    timeout_s=10.0,
                    wall_clock_cap_s=10.0,
                )
            finally:
                client.close()
        finally:
            els._proxy_default_headers = real_headers

        with pytest.raises(AssertionError):
            _assert_wire(tap)
        assert "x-proxy-app" not in tap.headers[0]

        tap2 = _WireTap()
        client2 = _mock_client(tap2)
        _install_real_seam(monkeypatch, client2)
        try:
            _house_llm_call(
                _llm_config(),
                _prompt(),
                model=MODEL,
                timeout_s=10.0,
                wall_clock_cap_s=10.0,
            )
        finally:
            client2.close()
        _assert_wire(tap2)


# ---------------------------------------------------------------------------
# (4) MUTANTS — patch SOURCE -> RED -> restore byte-identical sha -> GREEN
# ---------------------------------------------------------------------------


def _run_pytest(nodeids):
    """Run the given nodeids in a subprocess; return the return code."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        *nodeids,
        "-q",
        "--timeout=300",
        "-p",
        "no:cacheprovider",
    ]
    proc = subprocess.run(
        cmd,
        cwd="/home/nea/ensemble-src-wt-els-pokgate-fix1",
        capture_output=True,
        text=True,
        env={
            **__import__("os").environ,
            "PYTHONPATH": "/home/nea/ensemble-src-wt-els-pokgate-fix1",
            "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
        },
    )
    return proc.returncode, proc.stdout + proc.stderr


_POK_GATE_PATH = "/home/nea/ensemble-src-wt-els-pokgate-fix1/daemon/services/pok_gate.py"


class TestMutants:
    def test_m1_removing_check_truncation_false_turns_the_real_wire_red(
        self, monkeypatch
    ):
        """M-1: dropping ``check_truncation=False`` from the call makes
        (1) classify llm_error (the verdict is refused) and (2) classify
        llm_error instead of truncated/escalated. RED with the mutation,
        GREEN once the source is restored byte-identical."""
        original = open(_POK_GATE_PATH, "rb").read()
        original_sha = hashlib.sha256(original).hexdigest()
        mutated = original.replace(b"            check_truncation=False,\n", b"")
        assert mutated != original, "the mutation must actually change the file"
        open(_POK_GATE_PATH, "wb").write(mutated)
        try:
            rc, out = _run_pytest(
                [
                    "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthCompleteVerdictAccepted",
                    "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
                ]
            )
            assert rc != 0, (
                "M-1 must turn the real-wire pins RED\n" + out[-1500:]
            )
        finally:
            open(_POK_GATE_PATH, "wb").write(original)
        assert hashlib.sha256(open(_POK_GATE_PATH, "rb").read()).hexdigest() == original_sha
        rc, out = _run_pytest(
            [
                "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthCompleteVerdictAccepted",
                "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
            ]
        )
        assert rc == 0, "restore must be GREEN\n" + out[-1500:]

    def test_m2_classifying_length_as_unparsable_turns_the_escalation_red(
        self, monkeypatch
    ):
        """M-2: if ``_call_judge_with_retry`` classified a parse failure
        with finish_reason==length as ``unparsable`` instead of
        ``truncated``, the escalated retry never fires -> (2) RED."""
        original = open(_POK_GATE_PATH, "rb").read()
        original_sha = hashlib.sha256(original).hexdigest()
        needle = b'            if finish_reason == "length" or both_empty:'
        replacement = b'            if both_empty:'
        assert needle in original
        mutated = original.replace(needle, replacement)
        assert mutated != original
        open(_POK_GATE_PATH, "wb").write(mutated)
        try:
            rc, out = _run_pytest(
                [
                    "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
                ]
            )
            assert rc != 0, "M-2 must turn the escalation pin RED\n" + out[-1500:]
        finally:
            open(_POK_GATE_PATH, "wb").write(original)
        assert hashlib.sha256(open(_POK_GATE_PATH, "rb").read()).hexdigest() == original_sha
        rc, out = _run_pytest(
            [
                "tests/unit/test_pok_gate_embedded_stream_migration.py::TestLengthUnparseableTruncatedEscalates",
            ]
        )
        assert rc == 0, "restore must be GREEN\n" + out[-1500:]


# ---------------------------------------------------------------------------
# negative pins
# ---------------------------------------------------------------------------


_POK_GATE_SOURCE = open(_POK_GATE_PATH).read()


class TestNegativePins:
    def test_no_raw_openai_client_in_pok_gate(self):
        assert "openai.OpenAI(" not in _POK_GATE_SOURCE

    def test_no_openai_import_in_pok_gate(self):
        assert "import openai" not in _POK_GATE_SOURCE

    def test_the_fix_landed(self):
        assert "check_truncation=False" in _POK_GATE_SOURCE
        assert 'site="pok_gate.judge"' in _POK_GATE_SOURCE
        assert "total_cap_s=remaining" in _POK_GATE_SOURCE
        assert "cancel_grace_s=0.0" in _POK_GATE_SOURCE
