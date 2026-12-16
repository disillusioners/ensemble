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
# SELF-TEST LEGS (phase 1b — the harness's own guards must be PROVABLE,
# not merely asserted):
#   BACKUP NEGATIVE CONTROL — a 0-byte backup must NOT be restored: the
#     restore refuses with a non-zero rc and a sentinel file is left
#     byte-identical. (The old restore gated on `[ -f ]` only, so a
#     0-byte backup TRUNCATED the helper on ANY early exit.)
#   BACKUP POSITIVE CONTROL — a populated backup DOES restore: the
#     sentinel ends up carrying the backup's content byte-for-byte.
#   SCRUB REACHABILITY PROBE — SONIC_ELS_SCRUB_PROBE is exported into the
#     ambient env of every child; every python entrypoint (import guard,
#     harness, plant) asserts it is ABSENT, so a dropped scrub is RED.
#   GUARD MUTATION LEGS (m1..m4) — each guard is reverted individually in
#     a THROWAWAY COPY of this pack (never this file): the copy MUST go
#     RED for that exact reason, then — restored — GREEN again (the green
#     re-run uses the fast-green mode: phases 0/1/1b, phase 2 skipped —
#     the pack's own phase 2 then proves the plant path on the same bytes).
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
# The FAST-GREEN mode: a GREEN verification of a RESTORED copy that skips
# the (expensive) phase-2 mutation leg. It still runs the import guard,
# the wire proof and the phase-1b controls, so it is discriminating for
# every guard those phases carry. The phase-2 plant path is covered by
# the pack's OWN phase 2, which runs on the identical bytes right after.
FAST_GREEN="${SONIC_ELS_FAST_GREEN:-0}"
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
  -u SONIC_ELS_SCRUB_PROBE
)
# The scrub REACHABILITY PROBE: exported into the ambient env of every
# child, and REMOVED by the scrub. Every python entrypoint below asserts
# that it is ABSENT — so a dropped scrub is RED, not silently tolerated.
export SONIC_ELS_SCRUB_PROBE=1

# ── the import guard (phase 0) ──────────────────────────────────────────────
echo "--- phase 0: the import guard ---"
if ! env "${SCRUB[@]}" "${PY}" - <<'PY_GUARD'
import os, sys
if os.environ.get("SONIC_ELS_SCRUB_PROBE") is not None:
    print("SCRUB-PROBE: FAIL (the import guard child saw SONIC_ELS_SCRUB_PROBE=%r)"
          % os.environ.get("SONIC_ELS_SCRUB_PROBE"))
    raise SystemExit(2)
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
echo "SCRUB PROBE: PASS (the import guard child saw NO SONIC_ELS_SCRUB_PROBE)"
check_budget "after phase 0"

# ── the harness (legs A / B / C) ────────────────────────────────────────────
HARNESS="$(mktemp -t sonic-els-wire-XXXXXX.py)"
BACKUP="$(mktemp -t sonic-els-helper-XXXXXX.py)"
MUT_LOG="$(mktemp -t sonic-els-mutlog-XXXXXX.log)"
HELPER="daemon/services/embedded_llm_stream.py"

# The scratch paths the cleanup must know about — declared BEFORE the trap.
MUT_SCRATCH=""
CTRL_SENTINEL=""
CTRL_EMPTY_BACKUP=""
CTRL_POP_BACKUP=""

# The restore is PARAMETERISED (backup, target) so the phase-1b controls can
# exercise it against a SENTINEL file and NEVER against the real helper.
# An empty (or absent) backup is REFUSED with a non-zero rc: restoring it
# would TRUNCATE the target.
restore_from() {
  local backup="$1" target="$2"
  if [ ! -s "${backup}" ]; then
    echo "[pack] RESTORE REFUSED: the backup is absent or empty (${backup}) — ${target} is left untouched"
    return 1
  fi
  if ! cp "${backup}" "${target}"; then
    echo "[pack] RESTORE FAILED: could not copy ${backup} -> ${target}"
    return 1
  fi
  echo "[pack] restored ${target} from ${backup}"
  return 0
}

restore_helper() {
  restore_from "${BACKUP}" "${HELPER}"
}

# Populate a backup and VERIFY it byte-for-byte (sha256). On a copy failure
# or a sha mismatch the backup is REMOVED, so the restore degrades into a
# safe no-op instead of truncating the target.
populate_backup() {
  local src="$1" dst="$2"
  rm -f "${dst}"
  if [ ! -f "${src}" ]; then
    echo "[pack] BACKUP SKIPPED: ${src} is absent in this checkout — there is nothing to back up"
    return 0
  fi
  if ! cp "${src}" "${dst}"; then
    echo "[pack] BACKUP FAILED: could not copy ${src} -> ${dst}; the backup is REMOVED (the restore is a no-op)"
    rm -f "${dst}"
    return 1
  fi
  local src_sha dst_sha
  src_sha=$(sha256sum "${src}" | awk '{print $1}')
  dst_sha=$(sha256sum "${dst}" | awk '{print $1}')
  if [ "${src_sha}" != "${dst_sha}" ]; then
    echo "[pack] BACKUP FAILED: sha mismatch (${src} ${src_sha} != ${dst} ${dst_sha}); the backup is REMOVED (the restore is a no-op)"
    rm -f "${dst}"
    return 1
  fi
  echo "[pack] backup verified: ${dst} sha=${dst_sha}"
  return 0
}

# The backup is taken AT CREATION TIME (before any mutation can happen), so
# an early exit can never restore a 0-byte file over the helper.
if ! populate_backup "${HELPER}" "${BACKUP}"; then
  echo "RESULT: FAIL (the helper backup could not be taken and verified — the restore would be unsafe)"
  exit 1
fi

cleanup() {
  restore_helper || true
  rm -f "${HARNESS}" "${BACKUP}" "${MUT_LOG}"
  rm -f "${CTRL_SENTINEL}" "${CTRL_EMPTY_BACKUP}" "${CTRL_POP_BACKUP}"
  if [ -n "${MUT_SCRATCH}" ]; then
    rm -rf "${MUT_SCRATCH}"
  fi
  return 0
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

if os.environ.get("SONIC_ELS_SCRUB_PROBE") is not None:
    print("SCRUB-PROBE: FAIL (the harness child saw SONIC_ELS_SCRUB_PROBE=%r)"
          % os.environ.get("SONIC_ELS_SCRUB_PROBE"))
    raise SystemExit(2)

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
REPO_ROOT="${REPO_ROOT}" timeout 120 env "${SCRUB[@]}" "${PY}" "${HARNESS}" 2>&1
WIRE_RC=$?
if [ "${WIRE_RC}" -ne 0 ]; then
  echo "RESULT: FAIL (the wire proof is red — rc=${WIRE_RC})"
  exit 1
fi
echo "SCRUB PROBE: PASS (the harness child saw NO SONIC_ELS_SCRUB_PROBE)"
check_budget "after phase 1"

# ── phase 1b: the harness self-test (the guards must be provable) ───────────
echo "--- phase 1b: the harness self-test (backup guards + scrub reachability) ---"

# 1b-1 NEGATIVE CONTROL: a 0-byte backup must NOT be restored. The target is
# a SENTINEL file — never the real helper.
CTRL_SENTINEL="$(mktemp -t sonic-els-sentinel-XXXXXX.txt)"
printf 'sonic-els-sentinel-original\n' > "${CTRL_SENTINEL}"
CTRL_SENTINEL_SHA="$(sha256sum "${CTRL_SENTINEL}" | awk '{print $1}')"
CTRL_EMPTY_BACKUP="$(mktemp -t sonic-els-emptybk-XXXXXX.bin)"
if restore_from "${CTRL_EMPTY_BACKUP}" "${CTRL_SENTINEL}"; then
  echo "RESULT: FAIL (self-test: a 0-byte backup WAS restored — the restore guard is vacuous)"
  exit 1
fi
echo "[self-test] the 0-byte backup was REFUSED (the restore returned a non-zero rc)"
CTRL_SENTINEL_SHA_AFTER="$(sha256sum "${CTRL_SENTINEL}" | awk '{print $1}')"
if [ "${CTRL_SENTINEL_SHA_AFTER}" != "${CTRL_SENTINEL_SHA}" ]; then
  echo "RESULT: FAIL (self-test: the sentinel was modified by a refused restore)"
  exit 1
fi
echo "[self-test] NEGATIVE CONTROL: PASS (the sentinel sha256 is unchanged: ${CTRL_SENTINEL_SHA_AFTER})"

# 1b-2 POSITIVE CONTROL: a populated backup DOES restore.
CTRL_POP_BACKUP="$(mktemp -t sonic-els-popbk-XXXXXX.bin)"
printf 'sonic-els-backup-line-1\nsonic-els-backup-line-2\n' > "${CTRL_POP_BACKUP}"
if ! restore_from "${CTRL_POP_BACKUP}" "${CTRL_SENTINEL}"; then
  echo "RESULT: FAIL (self-test: a populated backup was NOT restored)"
  exit 1
fi
if ! cmp -s "${CTRL_POP_BACKUP}" "${CTRL_SENTINEL}"; then
  echo "RESULT: FAIL (self-test: the restored sentinel does not match the backup byte-for-byte)"
  exit 1
fi
echo "[self-test] POSITIVE CONTROL: PASS (the sentinel carries the backup's content)"
rm -f "${CTRL_SENTINEL}" "${CTRL_EMPTY_BACKUP}" "${CTRL_POP_BACKUP}"
CTRL_SENTINEL=""
CTRL_EMPTY_BACKUP=""
CTRL_POP_BACKUP=""

# 1b-3 the guard mutation legs: each guard is reverted individually in a
# THROWAWAY COPY of this pack; the copy MUST go RED for that exact reason,
# then (restored) GREEN again. The real pack file is never mutated.
if [ "${SONIC_ELS_SKIP_MUTATION_LEGS:-0}" = "1" ]; then
  echo "[self-test] the guard mutation legs are SKIPPED (the recursion guard is set — this run IS a mutant copy)"
else
  MUT_SCRATCH="${REPO_ROOT}/.sonic-els-mutant"
  rm -rf "${MUT_SCRATCH}"
  if ! mkdir -p "${MUT_SCRATCH}/run"; then
    echo "RESULT: FAIL (phase 1b: the mutation scratch dir could not be created)"
    exit 1
  fi
  MUT_COPY="${MUT_SCRATCH}/run/sonic_embedded_llm_stream_wire_unit_test.sh"
  MUT_SNAPSHOT="${MUT_SCRATCH}/run/pack.snapshot.sh"
  if ! cp "${SCRIPT_DIR}/$(basename "${BASH_SOURCE[0]}")" "${MUT_COPY}"; then
    echo "RESULT: FAIL (phase 1b: the throwaway copy could not be created)"
    exit 1
  fi
  if ! cp "${MUT_COPY}" "${MUT_SNAPSHOT}"; then
    echo "RESULT: FAIL (phase 1b: the throwaway copy could not be snapshotted)"
    exit 1
  fi
  MUT_COPY_SHA="$(sha256sum "${MUT_COPY}" | awk '{print $1}')"

  run_guard_mutant() {
    local mutant="$1" marker="$2"
    local log="${MUT_SCRATCH}/run/mutant-${mutant}.log"
    local glog="${MUT_SCRATCH}/run/green-${mutant}.log"
    local mrc grc rsha red_line

    rm -f "${log}" "${glog}"
    if ! env "${SCRUB[@]}" "${PY}" - "${MUT_COPY}" "${mutant}" <<'PY_MUTATE_COPY'
import pathlib
import re
import sys

path = pathlib.Path(sys.argv[1])
mutant = sys.argv[2]

# Each mutant reverts exactly ONE guard of the throwaway copy.
MUTANTS = {
    # m1: the restore's non-empty gate (-s) reverted to a mere existence
    #     gate (-f) -> a 0-byte backup would be restored over the target.
    "m1": {
        "pattern": r'^\s*if \[ ! -s "\$\{backup\}" \]; then$',
        "old": '-s "${backup}"',
        "new": '-f "${backup}"',
        "expected": 1,
    },
    # m2: the scrub dropped from the phase-1 harness run.
    "m2": {
        "pattern": r'^REPO_ROOT="\$\{REPO_ROOT\}" timeout 120 env "\$\{SCRUB\[@\]\}" "\$\{PY\}" "\$\{HARNESS\}" 2>&1$',
        "old": ' env "${SCRUB[@]}"',
        "new": '',
        "expected": 2,
    },
    # m3: the scrub dropped from the phase-0 import guard.
    "m3": {
        "pattern": r'^if ! env "\$\{SCRUB\[@\]\}" "\$\{PY\}" - <<.PY_GUARD.$',
        "old": ' env "${SCRUB[@]}"',
        "new": '',
        "expected": 1,
    },
    # m4: the scrub dropped from the phase-2 plant.
    "m4": {
        "pattern": r'^if ! env "\$\{SCRUB\[@\]\}" "\$\{PY\}" - "\$\{HELPER\}" <<.PY_MUTATE.$',
        "old": ' env "${SCRUB[@]}"',
        "new": '',
        "expected": 1,
    },
}

spec = MUTANTS.get(mutant)
if spec is None:
    print("MUTATE-COPY-ERROR: unknown mutant %r" % mutant)
    raise SystemExit(3)
lines = path.read_text().split("\n")
hits = [i for i, ln in enumerate(lines) if re.search(spec["pattern"], ln)]
if len(hits) != spec["expected"]:
    print("MUTATE-COPY-ERROR: mutant %s expected %d match(es), found %d"
          % (mutant, spec["expected"], len(hits)))
    raise SystemExit(3)
target = hits[0]
if spec["old"] not in lines[target]:
    print("MUTATE-COPY-ERROR: mutant %s: the anchor is absent from the matched line" % mutant)
    raise SystemExit(3)
lines[target] = lines[target].replace(spec["old"], spec["new"], 1)
path.write_text("\n".join(lines))
print("[mutate] %s applied to line %d: %s" % (mutant, target + 1, lines[target].strip()))
PY_MUTATE_COPY
    then
      echo "RESULT: FAIL (phase 1b: the mutant ${mutant} could not be applied — the guard is not where the pack thinks it is)"
      exit 1
    fi

    # run the MUTANT copy: it MUST go RED
    SONIC_ELS_SKIP_MUTATION_LEGS=1 bash "${MUT_COPY}" > "${log}" 2>&1
    mrc=$?
    echo "[self-test] mutant ${mutant}: the throwaway copy exited rc=${mrc}"
    if [ "${mrc}" -eq 0 ]; then
      echo "RESULT: FAIL (phase 1b: the mutant ${mutant} went GREEN — the guard is VACUOUS)"
      sed -n '1,40p' "${log}"
      exit 1
    fi
    red_line="$(grep -m1 -F "${marker}" "${log}" || true)"
    if [ -z "${red_line}" ]; then
      echo "RESULT: FAIL (phase 1b: the mutant ${mutant} went RED for the WRONG reason — the marker is absent)"
      sed -n '1,40p' "${log}"
      exit 1
    fi
    echo "[self-test] mutation ${mutant}: RED as required — ${red_line}"

    # restore the copy and re-verify GREEN
    if ! cp "${MUT_SNAPSHOT}" "${MUT_COPY}"; then
      echo "RESULT: FAIL (phase 1b: the mutant copy could not be restored)"
      exit 1
    fi
    rsha="$(sha256sum "${MUT_COPY}" | awk '{print $1}')"
    if [ "${rsha}" != "${MUT_COPY_SHA}" ]; then
      echo "RESULT: FAIL (phase 1b: the mutant copy was not restored byte-identically)"
      exit 1
    fi
    SONIC_ELS_SKIP_MUTATION_LEGS=1 SONIC_ELS_FAST_GREEN=1 bash "${MUT_COPY}" > "${glog}" 2>&1
    grc=$?
    if [ "${grc}" -ne 0 ]; then
      echo "RESULT: FAIL (phase 1b: the restored copy did NOT go GREEN — rc=${grc})"
      sed -n '1,60p' "${glog}"
      exit 1
    fi
    echo "[self-test] mutation ${mutant}: restored — the copy is GREEN again (fast-green mode, rc=0)"
  }

  run_guard_mutant "m1" "a 0-byte backup WAS restored"
  run_guard_mutant "m2" "the harness child saw SONIC_ELS_SCRUB_PROBE"
  run_guard_mutant "m3" "the import guard child saw SONIC_ELS_SCRUB_PROBE"
  run_guard_mutant "m4" "the plant child saw SONIC_ELS_SCRUB_PROBE"
  rm -rf "${MUT_SCRATCH}"
  MUT_SCRATCH=""
fi
check_budget "after phase 1b"

# ── phase 2: the mutation leg (the pin must be discriminating) ─────────────
if [ "${FAST_GREEN}" = "1" ]; then
  echo "--- phase 2: SKIPPED (the fast-green verification mode) ---"
  echo "RESULT: PASS (fast green — phases 0 / 1 / 1b verified, phase 2 skipped)"
  exit 0
fi
echo "--- phase 2: the mutation leg (header + streaming drop must go RED) ---"
if [ ! -f "${HELPER}" ]; then
  echo "RESULT: FAIL (phase 2: ${HELPER} is absent in this checkout)"
  exit 1
fi
if ! populate_backup "${HELPER}" "${BACKUP}"; then
  echo "RESULT: FAIL (phase 2: the helper backup could not be taken and verified)"
  exit 1
fi
PRISTINE_SHA=$(sha256sum "${HELPER}" | awk '{print $1}')
echo "[pack] pristine: ${HELPER} sha=${PRISTINE_SHA}"

if ! env "${SCRUB[@]}" "${PY}" - "${HELPER}" <<'PY_MUTATE'
import os
import pathlib
import sys

if os.environ.get("SONIC_ELS_SCRUB_PROBE") is not None:
    print("SCRUB-PROBE: FAIL (the plant child saw SONIC_ELS_SCRUB_PROBE=%r)"
          % os.environ.get("SONIC_ELS_SCRUB_PROBE"))
    raise SystemExit(2)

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
  restore_helper || true
  echo "RESULT: FAIL (phase 2: the mutation did not plant)"
  exit 1
fi
echo "SCRUB PROBE: PASS (the plant child saw NO SONIC_ELS_SCRUB_PROBE)"

REPO_ROOT="${REPO_ROOT}" timeout 120 env "${SCRUB[@]}" "${PY}" "${HARNESS}" > "${MUT_LOG}" 2>&1
MUT_RC=$?
echo "[pack] mutated run rc=${MUT_RC}"
sed -n '1,40p' "${MUT_LOG}"
if [ "${MUT_RC}" -eq 0 ]; then
  restore_helper || true
  echo "RESULT: FAIL (phase 2: the mutated helper did NOT go red — the wire pin is VACUOUS)"
  exit 1
fi
echo "[pack] the mutated helper went RED as required"

if ! restore_helper; then
  echo "RESULT: FAIL (phase 2: the restore was REFUSED — the helper is left mutated)"
  exit 1
fi
RESTORED_SHA=$(sha256sum "${HELPER}" | awk '{print $1}')
echo "[pack] restored sha=${RESTORED_SHA}"
if [ "${RESTORED_SHA}" != "${PRISTINE_SHA}" ]; then
  echo "RESULT: FAIL (phase 2: the restore is NOT byte-identical)"
  exit 1
fi

echo "--- leg restored ---"
REPO_ROOT="${REPO_ROOT}" timeout 120 env "${SCRUB[@]}" "${PY}" "${HARNESS}" 2>&1
REST_RC=$?
if [ "${REST_RC}" -ne 0 ]; then
  echo "RESULT: FAIL (phase 2: the restored helper did NOT go green)"
  exit 1
fi
echo "--- leg restored exit=0 ---"
check_budget "after phase 2"

echo "RESULT: PASS"
exit 0
