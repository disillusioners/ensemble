#!/usr/bin/env bash
# Test pack: the fenced real-boot real-creator GREEN gate (RED pre-fix)
# for the sidecar /notify door — this pack WAS the lane's RED gate (it
# failed against the pre-fix product code) and is now the GREEN gate:
# --expect required PASSes on the product fix 61bfb4cc. The FILE NAME
# still says "red_test"; no rename here (follow-up 376cca4a owns it).
#
# THIN WRAPPER — one command, one physical line, no continuations (a "#"
# inside a backslash-continued command SPLITS it).
#
# The pack prints the pack banner and then the RESULT line the wrapper
# produced (PASS / FAIL / TIMEOUT) and exits with the wrapper's rc.
# All flags pass through: --expect both|required|today, --phase
# up|red|down|park, --extra-terminal-leg, the ports, --evidence-dir,
# --keep.

echo "=== Test Pack: live_view_notify_real_creator_red_test - real-creator GREEN gate (RED pre-fix) ==="
cd "$(dirname "$0")/../.." && timeout 300 bash tests/e2e/run_live_view_notify_real_creator.sh "$@"
PACK_RC=$?
exit $PACK_RC
