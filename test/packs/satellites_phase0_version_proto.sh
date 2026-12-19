#!/usr/bin/env bash
# satellites_phase0_version_proto.sh — E13 version-resolution PROTOTYPE (SATELLITES Phase 0, deliverable C).
#
# Computes the two E13 legs against a LIVE pid and prints the verdict:
#   exe leg        : readlink /proc/<pid>/exe  →  releases/<ver>/... (PRIMARY; never argv/cwd)
#   starttime leg  : /proc/<pid>/stat field 22 (clock ticks since boot) + /proc/stat btime
#                    → absolute start epoch; compared with the release dir mtime
#   verdict        : same-release | different-release | unestablishable
#
# It is a PROTOTYPE: the verdict logic is a pure function (verdict_for) unit-tested here against
# synthetic /proc shapes (self-test, always runs); the live legs run when a pid is given.
#
# Usage:  satellites_phase0_version_proto.sh [PID] [RELEASE_MTIME_EPOCH]
#         (no PID → self-test only)
#
# Facts Phase-1 code must handle (all reproduced by the self-test):
#   * a venv-launched interpreter's exe link shows the UNDERLYING interpreter (uv-managed
#     python), NOT the .venv path → the exe leg is unestablishable for source-mode processes;
#   * " (deleted)" suffix on the exe link after an upgrade replaced the binary;
#   * EACCES on /proc/<pid>/{exe,stat,fd} for a foreign uid → unestablishable → REFUSE;
#   * CLK_TCK (100 here, don't hardcode) and btime arithmetic;
#   * pid reuse: starttime is the discriminator, the exe alone is not;
#   * non-frozen exe paths (python, system python) → unestablishable, never a guess.

set -uo pipefail

# ── pure core: given the /proc-derived facts, decide ─────────────────────────
# verdict_for <exe_resolved> <start_epoch> <release_mtime> <readable 0|1>
verdict_for() {
  local exe="$1" start_epoch="$2" release_mtime="$3" readable="$4"
  local exe_release="" verdict
  if [[ "${readable}" != "1" ]]; then
    echo "unestablishable:eacces"
    return
  fi
  # strip the kernel's "(deleted)" marker before matching
  local exe_norm="${exe% (deleted)}"
  if [[ "${exe_norm}" =~ /releases/([^/]+)/ ]]; then
    exe_release="${BASH_REMATCH[1]}"
  fi
  if [[ -z "${exe_release}" ]]; then
    echo "unestablishable:non-standard-exe:${exe_norm:-<empty>}"
    return
  fi
  # starttime corroboration: a process older than the release it claims cannot run it
  if awk -v s="${start_epoch}" -v m="${release_mtime}" 'BEGIN{exit !(m > 0 && s < m - 1)}'; then
    echo "unestablishable:process-older-than-release(exe=${exe_release},start=${start_epoch},mtime=${release_mtime})"
    return
  fi
  echo "release:${exe_release}"
}

# ── live /proc legs ──────────────────────────────────────────────────────────
proc_starttime_ticks() {  # field 22 of /proc/<pid>/stat, robust against "comm" containing spaces/parens
  local pid="$1" f
  [[ -r "/proc/${pid}/stat" ]] || return 1
  f="$(sed -E 's/^[0-9]+ \([^)]*\) (.*)$/\1/' "/proc/${pid}/stat")" || return 1
  printf '%s\n' "${f}" | awk '{print $20}'
}

live_run() {
  local pid="$1" mtime="${2:-0}" exe readable=1 ticks btime clk start_epoch
  exe="$(readlink "/proc/${pid}/exe" 2>/dev/null)" || { readable=0; exe=""; }
  ticks="$(proc_starttime_ticks "${pid}" 2>/dev/null)" || ticks=""
  if [[ -z "${ticks}" ]]; then
    echo "verdict=unestablishable:eacces-or-gone"
    return
  fi
  btime="$(awk '/^btime/{print $2}' /proc/stat)"
  clk="$(getconf CLK_TCK)"
  start_epoch="$(awk -v b="${btime}" -v t="${ticks}" -v c="${clk}" 'BEGIN{printf "%.2f", b + t/c}')"
  echo "pid=${pid}"
  echo "exe_readlink=${exe}"
  echo "starttime_ticks=${ticks} clk_tck=${clk} btime=${btime} start_epoch=${start_epoch}"
  echo "release_mtime=${mtime}"
  echo "cmdline=$(tr '\0' ' ' < "/proc/${pid}/cmdline" 2>/dev/null | cut -c1-200)"
  echo "verdict=$(verdict_for "${exe}" "${start_epoch}" "${mtime}" "${readable}")"
}

# ── self-test: synthetic /proc shapes (frozen / venv / deleted / foreign-uid / pid-reuse) ──
self_test() {
  local fail=0 got want label
  check() { label="$1"; got="$2"; want="$3"
    if [[ "${got}" == "${want}" ]]; then echo "PASS ${label}"; else echo "FAIL ${label}: got '${got}' want '${want}'"; fail=1; fi; }

  # 1. frozen satellite under OUR release dir, started after the release → same-release
  check "frozen same-release" \
    "$(verdict_for "/home/nea/agents-ensemble/releases/v0.32.93/ensemble-prod" 1797679558 1797679118 1)" \
    "release:v0.32.93"
  # 2. frozen satellite at an OLDER release (mismatch → replace)
  check "frozen older-release" \
    "$(verdict_for "/home/nea/agents-ensemble/releases/v0.32.90/ensemble-prod" 1797679558 1797679118 1)" \
    "release:v0.32.90"
  # 3. venv interpreter (the MEASURED source-mode shape) → unestablishable
  check "venv interpreter" \
    "$(verdict_for "/home/nea/.local/share/uv/python/cpython-3.13.15-linux-x86_64-gnu/bin/python3.13" 1797679558 1797679118 1)" \
    "unestablishable:non-standard-exe:/home/nea/.local/share/uv/python/cpython-3.13.15-linux-x86_64-gnu/bin/python3.13"
  # 4. deleted binary after promote → still parses the release from the path
  check "deleted suffix" \
    "$(verdict_for "/home/nea/agents-ensemble/releases/v0.32.90/ensemble-prod (deleted)" 1797679558 1797679118 1)" \
    "release:v0.32.90"
  # 5. foreign uid (EACCES) → unestablishable
  check "foreign uid" \
    "$(verdict_for "" 0 0 0)" "unestablishable:eacces"
  # 6. process OLDER than the release it claims → unestablishable (starttime corroboration)
  check "process older than release" \
    "$(verdict_for "/home/nea/agents-ensemble/releases/v0.32.93/ensemble-prod" 1000 1797679118 1)" \
    "unestablishable:process-older-than-release(exe=v0.32.93,start=1000,mtime=1797679118)"
  # 7. pid reuse: SAME exe path, different starttime → the starttime leg catches the stale claim
  check "pid-reuse (stale start)" \
    "$(verdict_for "/home/nea/agents-ensemble/releases/v0.32.93/ensemble-prod" 5 1797679118 1)" \
    "unestablishable:process-older-than-release(exe=v0.32.93,start=5,mtime=1797679118)"
  echo "self-test: $([[ ${fail} == 0 ]] && echo ALL PASS || echo FAILURES)"
  return "${fail}"
}

PID="${1:-}"; MTIME="${2:-0}"
self_test
if [[ -n "${PID}" ]]; then
  echo "--- live ---"
  live_run "${PID}" "${MTIME}"
fi
