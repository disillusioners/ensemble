#!/usr/bin/env bash
# Test pack: the fenced real-boot RED harness for the sidecar /notify door.
#
# THIN WRAPPER — one command, one physical line, no continuations (a "#"
# inside a backslash-continued command SPLITS it).
#
# The pack prints the pack banner and then the RESULT line the wrapper
# produced (PASS / FAIL / TIMEOUT) and exits with the wrapper's rc.

echo "=== Test Pack: live_view_notify_real_creator_red_test ==="
cd "$(dirname "$0")/../.." && timeout 300 bash tests/e2e/run_live_view_notify_real_creator.sh "$@"
PACK_RC=$?
exit $PACK_RC
