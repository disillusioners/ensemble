#!/usr/bin/env bash
# GATE E — live fence capture (PRE / MID / POST). READ-ONLY.
set -uo pipefail
LABEL="$1"
RUN=<scratch>
STATE=<abs-path>
{
  echo "=== LIVE FENCE $LABEL ($(date -u +%FT%TZ)) ==="
  echo "state.json sha256 : $(sha256sum "$STATE" | awk '{print $1}')"
  echo "current symlink   : $(readlink <abs-path>)"
  echo "live :9797 pid    : $(ss -ltnp 2>/dev/null | grep -E ':9797\b' | grep -oE 'pid=[0-9]+' | head -1 | tr -d 'pid=')"
  echo "demo :7979 pid    : $(ss -ltnp 2>/dev/null | grep -E ':7979\b' | grep -oE 'pid=[0-9]+' | head -1 | tr -d 'pid=')"
  echo "live livez        : $(curl -s -m 5 http://<host>:<port>/livez)"
  echo "demo livez        : $(curl -s -m 5 http://<host>:<port>/livez)"
} | tee "$RUN/fence-${LABEL}.txt"
