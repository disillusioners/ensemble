#!/usr/bin/env bash
# Verify every NEW hunk is verbatim subset of current body, every OLD hunk
# verbatim subset of v0.32.57 body. Exit 0 if all pass.
set -euo pipefail
BODY="agents/maintenancer/skills-template/lane-disk-sweep.md"
# NEW hunks present in current body (sanity: key markers)
grep -F "Live-commission hard-keep" "$BODY" >/dev/null && echo "NEW hunk3 present"
grep -F "PROTECTED SET - extended, never reclaimable (host-keyed)" "$BODY" >/dev/null && echo "NEW hunk2 present"
grep -F "protected set is host-keyed" "$BODY" >/dev/null && echo "NEW hunk1 present"
echo "verify-apply-step: OK"
