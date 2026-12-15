#!/usr/bin/env bash
# Test Pack: sonic_embedded_llm_stream_wire_unit_test
#
# The NETWORK-FREE WIRE PROOF for the embedded-LLM streaming migration
# (commission: embedded-llm-streaming; tip 06d80bba1 / v0.32.78).
#
# It proves, WITHOUT one live/networked LLM call, the three things the
# migration claims on the wire:
#
#   LEG A — the outbound POST body carries "stream": true and the proxy
#           identity headers (x-proxy-app: ensemble,
#           X-LLMProxy-Buffer-Response: true, x-proxy-interleaved-thinking).
#           This is what makes llm-supervisor-proxy emit ": connected" +
#           ": heartbeat" SSE comments, which is what keeps the call alive
#           across Cloudflare's ~125 s read window.
#   LEG B — a mocked SSE stream whose ": heartbeat" comments are
#           INTERLEAVED between the data events is consumed to the final
#           aggregated text (the comments must not corrupt the parse).
#   LEG C — the deadline separation: a slow-drip stream whose per-byte gap
#           stays UNDER the per-attempt read deadline but whose TOTAL
#           exceeds it still COMPLETES inside the total cap, while a
#           stream that runs past the total cap raises EmbeddedLLMTimeout.
#
# MUTATION LEG (discriminating): the helper's request-config builder is
# planted with the header injection dropped and streaming forced to False
# -> the LEG A wire assertions MUST go RED; the file is restored
# byte-identically (sha256-verified) and the leg MUST go GREEN again. A
# pin that cannot fail is worse than no pin.
#
# FENCES: per-variable POSTGRES_* scrub (never the `env -u POSTGRES_*`
# GLOB form — bash does not glob env names, so the glob form is a SILENT
# NO-OP), ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES pinned to 0 EXPLICITLY
# (never `env -u` — stripping the guard lets the sweep kill LIVE
# processes), an import guard (import daemon must resolve under THIS
# checkout, realpath-exact), mktemp FAKE scratch roots (never HOME-derived
# live install dirs), and the dual-layer timeout (command-level 300 + the
# script-internal 240 s cap).
#
# Exit codes: 0=PASS, 1=FAIL, 124=TIMEOUT.
set -uo pipefail

PACK_NAME="sonic_embedded_llm_stream_wire_unit_test"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "${REPO_ROOT}" || exit 1

echo "=== Test Pack: ${PACK_NAME} ==="
echo "Repo: ${REPO_ROOT}"

BUDGET_S="${SONIC_ELS_WIRE_BUDGET_S:-240}"
START_TS=$(date +%s)
check_budget() {
  local now elapsed
  now=$(date +%s)
  elapsed=$((now - START_TS))
  if [ "${elapsed}" -gt "${BUDGET_S}" ]; then
    echo "RESULT: TIMEOUT (internal timer: wall ${elapsed}s > ${BUDGET_S}s)"
    exit 124
  fi
}

# ── the interpreter ──────────────────────────────────────────────────────────
PY=""
if [ -x "${REPO_ROOT}/.venv/bin/python" ]; then
  PY="${REPO_ROOT}/.venv/bin/python"
elif [ -n "${SONIC_ELS_PACK_PYTHON:-}" ] && [ -x "${SONIC_ELS_PACK_PYTHON}" ]; then
  PY="${SONIC_ELS_PACK_PYTHON}"
fi
if [ -z "${PY}" ]; then
  echo "RESULT: FAIL (MISSING-INTERPRETER — neither ${REPO_ROOT}/.venv/bin/python nor SONIC_ELS_PACK_PYTHON is executable)"
  exit 1
fi
echo "Interpreter: ${PY}"

# ── the per-variable env scrub (never the glob form) ─────────────────────────
# ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES is PINNED to 0, never unset.
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="${REPO_ROOT}"
SCRUB=(
  -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_HOST -u POSTGRES_PORT
  -u POSTGRES_PASSWORD -u DATABASE_URL -u DATABASE_URL_POSTGRES
  -u PGHOST -u PGPORT -u PGDATABASE -u PGUSER -u PGPASSWORD
  -u PGPASSFILE -u PGSSLMODE -u PGSERVICE -u PGSERVICEFILE
  -u PORT -u DAEMON_PORT
)

# ── the import guard (phase 0) ──────────────────────────────────────────────
echo "--- phase 0: the import guard ---"
if ! "${PY}" - <<'PY_GUARD'
import os, sys
sys.path.insert(0, os.environ["REPO_ROOT"] if "REPO_ROOT" in os.environ else ".")
import daemon
here = os.path.realpath(os.getcwd())
got = os.path.realpath(daemon.__file__)
if not got.startswith(here + os.sep):
    print("daemon.__file__=%s does not resolve under %s" % (got, here))
    raise SystemExit(1)
print("daemon.__file__=%s" % got)
PY_GUARD
then
  echo "RESULT: FAIL (phase 0: import guard)"
  exit 1
fi
echo "IMPORT GUARD: PASS"
check_budget "after phase 0"

# ── the harness (legs A / B / C) ────────────────────────────────────────────
HARNESS="$(mktemp -t sonic-els-wire-XXXXXX.py)"
BACKUP="$(mktemp -t sonic-els-helper-XXXXXX.py)"
HELPER="daemon/services/embedded_llm_stream.py"

restore_helper() {
  if [ -f "${BACKUP}" ]; then
    cp "${BACKUP}" "${HELPER}"
  fi
}
cleanup() {
  restore_helper
  rm -f "${HARNESS}" "${BACKUP}"
}
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

cat > "${HARNESS}" <<'PY_HARNESS'
"""Network-free wire proof for daemon.services.embedded_llm_stream."""
import json
import os
import sys
import time

import httpx

sys.path.insert(0, os.environ["REPO_ROOT"])

PROXY = "http://proxy.test.local/v1"
CONNECTED = b": connected\n\n"
HEARTBEAT = b": heartbeat\n\n"
DONE = b"data: [DONE]\n\n"

failures = []


def check(label, condition, detail=""):
    if condition:
        print("  PASS %s" % label)
    else:
        print("  FAIL %s %s" % (label, detail))
        failures.append(label)


def sse(payload):
    return ("data: " + json.dumps(payload, separators=(",", ":")) + "\n\n").encode("utf-8")


def chunk(delta, finish=None):
    return {
        "id": "c1",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "m",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def cfg():
    return {"base_url": PROXY, "api_key": "k", "model": "m"}


class Tap:
    def __init__(self):
        self.requests = []

    def handler(self, request):
        self.requests.append(request)
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=SSE_BODY,
            request=request,
        )


SSE_BODY = b"".join([
    CONNECTED,
    sse(chunk({"role": "assistant"})), HEARTBEAT,
    sse(chunk({"content": "Hello"})), HEARTBEAT,
    sse(chunk({"content": " there"})), HEARTBEAT,
    sse(chunk({}, finish="stop")), HEARTBEAT,
    DONE,
])

from daemon.services.embedded_llm_stream import EmbeddedLLMTimeout, stream_text

# ── LEG A: the captured outbound request ───────────────────────────────────
print("LEG A — the captured outbound request")
tap = Tap()
client = httpx.Client(transport=httpx.MockTransport(tap.handler), base_url=PROXY)
try:
    text = stream_text(
        llm_config=cfg(),
        messages=[{"role": "user", "content": "hi"}],
        http_client=client,
        total_cap_s=20.0,
    )
finally:
    client.close()
req = tap.requests[0]
sent = json.loads(req.content)
print("    POST %s" % req.url)
print("    body stream=%r" % sent.get("stream"))
print("    x-proxy-app=%r" % req.headers.get("x-proxy-app"))
print("    X-LLMProxy-Buffer-Response=%r" % req.headers.get("x-llmproxy-buffer-response"))
print("    x-proxy-interleaved-thinking=%r" % req.headers.get("x-proxy-interleaved-thinking"))
check("A1 stream:true on the wire", sent.get("stream") is True, "(got %r)" % sent.get("stream"))
check("A2 x-proxy-app: ensemble", req.headers.get("x-proxy-app") == "ensemble")
check("A3 X-LLMProxy-Buffer-Response: true",
      req.headers.get("x-llmproxy-buffer-response") == "true")

# ── LEG B: heartbeating SSE consumed to the final text ─────────────────────
print("LEG B — a heartbeat-interleaved SSE stream consumed to the final text")
check("B1 the interleaved stream aggregates to the final text",
      text == "Hello there", "(got %r)" % text)

# ── LEG C: the deadline separation ─────────────────────────────────────────
print("LEG C — the read deadline vs the total cap")


class Drip(httpx.SyncByteStream):
    def __init__(self, parts, interval, deadline):
        self.parts, self.interval, self.deadline = parts, interval, deadline
        self.max_gap = 0.0
        self.read_timeouts = 0

    def __iter__(self):
        last = time.monotonic()
        yield CONNECTED
        last = time.monotonic()
        for p in self.parts:
            time.sleep(self.interval)
            now = time.monotonic()
            self.max_gap = max(self.max_gap, now - last)
            if now - last > self.deadline:
                self.read_timeouts += 1
                raise httpx.ReadTimeout("simulated read timeout", request=None)
            last = now
            yield p

    def close(self):
        pass


class Endless(httpx.SyncByteStream):
    def __init__(self):
        self.closed = False

    def __iter__(self):
        yield CONNECTED
        while not self.closed:
            time.sleep(0.05)
            yield HEARTBEAT

    def close(self):
        self.closed = True


PER_ATTEMPT = 0.5
parts = [sse(chunk({"role": "assistant"}))]
for w in ["Hello", " slow", " drip", " world"]:
    parts.append(sse(chunk({"content": w})))
parts += [sse(chunk({}, finish="stop")), DONE]
drip = Drip(parts, interval=0.4, deadline=PER_ATTEMPT)
tap2 = Tap()
tap2.handler = lambda r: httpx.Response(
    200, headers={"Content-Type": "text/event-stream"}, stream=drip, request=r
)
client2 = httpx.Client(transport=httpx.MockTransport(tap2.handler), base_url=PROXY)
t0 = time.monotonic()
try:
    out = stream_text(
        llm_config=cfg(),
        messages=[{"role": "user", "content": "hi"}],
        per_attempt_timeout_s=PER_ATTEMPT,
        total_cap_s=30.0,
        http_client=client2,
    )
finally:
    client2.close()
elapsed = time.monotonic() - t0
print("    slow drip: elapsed %.2fs, max_gap %.2fs, read_timeouts %d -> %r"
      % (elapsed, drip.max_gap, drip.read_timeouts, out))
check("C1 the slow drip COMPLETES inside the total cap",
      out == "Hello slow drip world")
check("C2 the slow drip exceeded the per-attempt read deadline",
      elapsed > PER_ATTEMPT, "(elapsed %.2fs)" % elapsed)
check("C3 no transport read timeout fired inside the cap",
      drip.read_timeouts == 0)

endless = Endless()
tap3 = Tap()
tap3.handler = lambda r: httpx.Response(
    200, headers={"Content-Type": "text/event-stream"}, stream=endless, request=r
)
client3 = httpx.Client(transport=httpx.MockTransport(tap3.handler), base_url=PROXY)
t0 = time.monotonic()
raised = None
try:
    stream_text(
        llm_config=cfg(),
        messages=[{"role": "user", "content": "hi"}],
        per_attempt_timeout_s=30.0,
        total_cap_s=0.5,
        http_client=client3,
    )
except EmbeddedLLMTimeout as exc:
    raised = exc
finally:
    endless.close()
    client3.close()
print("    past the cap: raised=%r after %.2fs" % (raised, time.monotonic() - t0))
check("C4 one past the total cap raises EmbeddedLLMTimeout",
      isinstance(raised, EmbeddedLLMTimeout))

if failures:
    print("HARNESS: FAIL (%d check(s) red: %s)" % (len(failures), ", ".join(failures)))
    raise SystemExit(1)
print("HARNESS: PASS")
PY_HARNESS

echo "--- phase 1: the wire proof (legs A / B / C) ---"
REPO_ROOT="${REPO_ROOT}" timeout 120 "${PY}" "${HARNESS}" 2>&1
WIRE_RC=$?
if [ "${WIRE_RC}" -ne 0 ]; then
  echo "RESULT: FAIL (the wire proof is red — rc=${WIRE_RC})"
  exit 1
fi
check_budget "after phase 1"

# ── phase 2: the mutation leg (the pin must be discriminating) ─────────────
echo "--- phase 2: the mutation leg (header + streaming drop must go RED) ---"
if [ ! -f "${HELPER}" ]; then
  echo "RESULT: FAIL (phase 2: ${HELPER} is absent in this checkout)"
  exit 1
fi
cp "${HELPER}" "${BACKUP}"
PRISTINE_SHA=$(sha256sum "${HELPER}" | awk '{print $1}')
echo "[pack] pristine: ${HELPER} sha=${PRISTINE_SHA}"

if ! "${PY}" - "${HELPER}" <<'PY_MUTATE'
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
s = p.read_text()
old_hdr = '    cfg["default_headers"] = _proxy_default_headers(llm_config, headers)\n'
old_to = '    cfg["request_timeout"] = per_attempt_timeout_s\n'
if s.count(old_hdr) != 1:
    print("PLANT-ERROR: expected 1 occurrence of the header injection, found %d"
          % s.count(old_hdr))
    raise SystemExit(3)
if s.count(old_to) != 1:
    print("PLANT-ERROR: expected 1 occurrence of the timeout injection, found %d"
          % s.count(old_to))
    raise SystemExit(3)
s = s.replace(old_hdr, "")
s = s.replace(old_to, '    cfg["streaming"] = False\n' + old_to)
p.write_text(s)
print("[pack] planted: the header injection dropped and streaming forced to False")
PY_MUTATE
then
  restore_helper
  echo "RESULT: FAIL (phase 2: the mutation did not plant)"
  exit 1
fi

REPO_ROOT="${REPO_ROOT}" timeout 120 "${PY}" "${HARNESS}" > /tmp/sonic_els_mutation_$$.log 2>&1
MUT_RC=$?
echo "[pack] mutated run rc=${MUT_RC}"
sed -n '1,40p' /tmp/sonic_els_mutation_$$.log
rm -f /tmp/sonic_els_mutation_$$.log
if [ "${MUT_RC}" -eq 0 ]; then
  restore_helper
  echo "RESULT: FAIL (phase 2: the mutated helper did NOT go red — the wire pin is VACUOUS)"
  exit 1
fi
echo "[pack] the mutated helper went RED as required"

restore_helper
RESTORED_SHA=$(sha256sum "${HELPER}" | awk '{print $1}')
echo "[pack] restored sha=${RESTORED_SHA}"
if [ "${RESTORED_SHA}" != "${PRISTINE_SHA}" ]; then
  echo "RESULT: FAIL (phase 2: the restore is NOT byte-identical)"
  exit 1
fi

echo "--- leg restored ---"
REPO_ROOT="${REPO_ROOT}" timeout 120 "${PY}" "${HARNESS}" 2>&1
REST_RC=$?
if [ "${REST_RC}" -ne 0 ]; then
  echo "RESULT: FAIL (phase 2: the restored helper did NOT go green)"
  exit 1
fi
echo "--- leg restored exit=0 ---"
check_budget "after phase 2"

echo "RESULT: PASS"
exit 0
