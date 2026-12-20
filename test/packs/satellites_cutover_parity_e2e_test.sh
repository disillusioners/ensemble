#!/usr/bin/env bash
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# 420s (was 240): the run's fixed tail is 77s (17 + 4x15) plus boot/flip
# legs; a SIGTERM mid-run would orphan the setsid'd children without
# running the harness's finally (the predecessor's leftover scenario).
timeout 420 env PYTHONPATH="$ROOT" "$ROOT/.venv/bin/python" "$ROOT/test/packs/satellites_cutover_parity_e2e_mock.py"
rc=$?
exit $rc
