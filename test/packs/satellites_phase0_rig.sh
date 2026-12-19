#!/usr/bin/env bash
# satellites_phase0_rig.sh — FENCED sidecar rig for SATELLITES Phase 0 (rig slice, deliverables A/B/C).
#
# Subcommands (each one is SELF-CONTAINED inside a single invocation: start → observe → SIGTERM →
# measure → report; the harness reaps a bash call's tree when the call ends, so cross-call
# process ownership is deliberately not attempted):
#   cycle [--hold S] [--prototype]   one start → /views/livez up → [prototype /proc legs] → SIGTERM → exit, timed
#   measure-teardown [N]            N cycles (default 7); prints every sample + min/median/max/mean
#   prototype                        one cycle that computes the E13 version legs (exe + starttime) and the verdict
#   drain-probe                      keep-alive request loop against a mid-loop SIGTERM (in-flight completion)
#   smoke-main [S]                   bounded SOURCE-MODE main boot on the worktree .env (127.0.0.1:8079):
#                                    boot → /readyz → SIGTERM → exit, timed (default bound 120 s)
#   clean                            remove /tmp/satellites_phase0 (rig state root only)
#
# FENCES (hard):
#   * ports 9850/9851/9852 are REFUSED anywhere in this rig's configuration (FORBIDDEN_PORTS) —
#     the LIVE satellite on 192.168.1.151:9850 is never signalled, read destructively, or configured.
#   * NO systemctl verbs at all; no ensemble-* unit is touched.
#   * NO live-shaped paths: refuses to run when the worktree root matches /home/nea/agents-ensemble,
#     /home/nea/ensemble-src or a /releases/ path. HOME is a mktemp FAKE_HOME (escape-guarded cleanup).
#     The one sanctioned main-checkout use is the READ-ONLY main venv interpreter.
#   * The fence is the WORKTREE .env (ENSEMBLE_SELF_ENV=dev, ensemble_dev, DAEMON_PORT=8079); ambient
#     env is scrubbed PER VARIABLE (bash does not glob env names; `env -u PREFIX_*` is a silent no-op).
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and ENSEMBLE_RAM_GUARD=0 are pinned (a 2nd daemon from
#     a daemon-child shell must never run the boot/RAM sweeps that kill live tool execs).
#   * Runtime state lives ONLY in /tmp/satellites_phase0.
#
# Exit codes: 0 ok · 2 fence/guard refusal · 3 boot/health failure · 4 stop failure · 5 usage.

set -euo pipefail

RIG_ROOT="/tmp/satellites_phase0"
BIND_HOST="127.0.0.1"
BIND_PORT="19861"                     # dev-coder-env's slice owns 19872
HEALTH_PATH="/views/livez"
MAIN_PORT="8079"
FORBIDDEN_PORTS="9850|9851|9852"
LIVE_SHAPED_PATH_RE='(^/home/nea/agents-ensemble($|/))|(^/home/nea/ensemble-src($|/))|(/releases/)'
SANCTIONED_INTERPRETER="/home/nea/ensemble-src/.venv/bin/python"   # READ-ONLY main venv (commission allowance)
PINS=(
  "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0"
  "ENSEMBLE_RAM_GUARD=0"
  "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface"
  "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=${BIND_HOST}"
  "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=${BIND_PORT}"
  "PYTHONDONTWRITEBYTECODE=1"
  "ENSEMBLE_DB_AMBIENT_ALLOW=1"   # sanctioned first boot on the ambient-POSTGRES tier (no data/ensemble.json in the fence)
)
SCRUB_VARS=(
  POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
  ENSEMBLE_SELF_ENV ENSEMBLE_DATA_DIR DAEMON_PORT
  ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST
  ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL
  ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES ENSEMBLE_RAM_GUARD SYSTEM_ENCRYPTION_KEY
  PYTHONDONTWRITEBYTECODE HOME
)
ENV_EXPORT_KEYS=(ENSEMBLE_SELF_ENV POSTGRES_DB POSTGRES_USER POSTGRES_HOST POSTGRES_PORT POSTGRES_PASSWORD DAEMON_PORT)

die() { echo "[rig] REFUSAL/FATAL: $*" >&2; exit "${2:-2}"; }

resolve_wt_root() {
  local src_dir
  src_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
  WT_ROOT="$(dirname "$(dirname "$src_dir")")"
}

fence_check() {
  resolve_wt_root
  [[ -f "${WT_ROOT}/.env" ]] || die "worktree .env missing at ${WT_ROOT}/.env (the fence IS the .env)" 2
  local resolved; resolved="$(readlink -f "${WT_ROOT}")"
  [[ "${resolved}" =~ ${LIVE_SHAPED_PATH_RE} ]] \
    && die "worktree root ${resolved} matches a LIVE-SHAPED path" 2
  [[ -x "${SANCTIONED_INTERPRETER}" ]] || die "interpreter ${SANCTIONED_INTERPRETER} missing" 2
  [[ "${BIND_PORT}" =~ ^[0-9]+$ ]] || die "bind port not numeric" 2
  [[ ! "${BIND_HOST}" =~ ^(${FORBIDDEN_PORTS})$ && ! "${BIND_PORT}" =~ ^(${FORBIDDEN_PORTS})$ ]] \
    || die "rig config carries a FORBIDDEN port" 2
  command -v curl >/dev/null || die "curl missing" 2
}

load_env_fence() {
  local key val
  for key in "${ENV_EXPORT_KEYS[@]}"; do
    val="$(grep -E "^${key}=" "${WT_ROOT}/.env" | head -1 | cut -d= -f2-)"
    [[ -n "${val}" ]] || die "fence key ${key} missing from worktree .env" 2
    if [[ "${key}" == "DAEMON_PORT" || "${key}" == "POSTGRES_PORT" ]]; then
      [[ "${val}" =~ ^(${FORBIDDEN_PORTS})$ ]] && die ".env ${key}=${val} is a FORBIDDEN port" 2
    fi
    export "${key}=${val}"
  done
}

build_env_args() {
  # env -u <one per var> ... <pins> <fence exports> HOME=<fake>
  ENV_ARGS=()
  local v pin kv
  for v in "${SCRUB_VARS[@]}"; do ENV_ARGS+=("-u" "${v}"); done
  for pin in "${PINS[@]}"; do ENV_ARGS+=("${pin}"); done
  for kv in "${ENV_EXPORT_KEYS[@]}"; do ENV_ARGS+=("${kv}=${!kv}"); done
  ENV_ARGS+=("HOME=${FAKE_HOME}")
}

mk_fake_home() {
  mkdir -p "${RIG_ROOT}"
  FAKE_HOME="$(mktemp -d "${RIG_ROOT}/fakehome-XXXXXX")" || die "mktemp fake home failed" 2
  chmod 700 "${FAKE_HOME}"
}
rm_fake_home() {
  if [[ -n "${FAKE_HOME:-}" && "${FAKE_HOME}" == "${RIG_ROOT}"/fakehome-* ]]; then
    rm -rf "${FAKE_HOME}"   # escape guard: only the literal mktemp-issued path
  fi
  FAKE_HOME=""
}

proc_starttime_ticks() {  # robust field 22: strip "pid (comm) " then field 20 of the remainder
  local pid="$1" f
  [[ -r "/proc/${pid}/stat" ]] || return 1
  f="$(sed -E 's/^[0-9]+ \([^)]*\) (.*)$/\1/' "/proc/${pid}/stat")" || return 1
  printf '%s\n' "${f}" | awk '{print $20}'
}

livez_body() {  # prints "CODE<TAB>BODY"; ok when 200/503 with role public-surface + base keys
  local raw code body
  raw="$(curl -sS -m 2 -w $'\n%{http_code}' "http://${BIND_HOST}:${BIND_PORT}${HEALTH_PATH}" 2>/dev/null)" || return 1
  code="$(printf '%s' "${raw}" | tail -1)"
  body="$(printf '%s' "${raw}" | head -n -1)"
  printf '%s\t%s\n' "${code}" "${body}"
  [[ "${code}" == "200" || "${code}" == "503" ]] || return 1
  grep -q '"role": *"public-surface"' <<<"${body}" || return 1
  grep -q '"status"' <<<"${body}" || return 1
}

# ── one self-contained start→observe→SIGTERM→measure cycle ─────────────────────
# Sets: C_PID C_STARTTIME C_BOOT_S C_STOP_MS C_LIVEZ
run_cycle() {   # $1 = kind (sidecar|main) · $2 = budget s · $3... = extra observer hook name
  local kind="$1" budget="$2" hook="${3:-}"
  local d="${RIG_ROOT}/${kind}"; mkdir -p "${d}"
  local log="${d}/boot.log"; : > "${log}"
  fence_check
  load_env_fence
  if [[ "${kind}" == "main" ]]; then
    # main smoke: the same fenced env, but WITHOUT the public-surface pins (a full main boot)
    # main smoke: the fenced env, but WITHOUT the public-surface pins (a full main boot).
    # PORT is pinned because config.yaml's daemon block is `port: ${PORT:-8088}` and the YAML
    # tier BEATS the DAEMON_PORT env var for the daemon block (measured: without PORT the main
    # binds 8088, not the .env's DAEMON_PORT=8079).
    PINS=("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0" "ENSEMBLE_RAM_GUARD=0" "PYTHONDONTWRITEBYTECODE=1" "ENSEMBLE_DB_AMBIENT_ALLOW=1" "PORT=${MAIN_PORT}")
  fi
  mk_fake_home
  build_env_args

  local t_boot0 t_boot1
  t_boot0=$(date +%s%N)
  nohup setsid env "${ENV_ARGS[@]}" "${SANCTIONED_INTERPRETER}" -m daemon >> "${log}" 2>&1 &
  C_PID=$!
  C_STARTTIME="$(proc_starttime_ticks "${C_PID}")" || die "child vanished instantly (see ${log})" 3

  # health wait
  local ok=0
  while :; do
    if [[ "${kind}" == "sidecar" ]]; then
      if C_LIVEZ="$(livez_body)"; then ok=1; break; fi
    else
      if curl -sS -m 2 -o /dev/null -w '%{http_code}' "http://127.0.0.1:${MAIN_PORT}/readyz" 2>/dev/null | grep -q '^200$'; then ok=1; break; fi
    fi
    [[ "$(proc_starttime_ticks "${C_PID}" 2>/dev/null)" == "${C_STARTTIME}" ]] || {
      echo "[rig] ${kind} DIED during boot; log tail:" >&2; tail -15 "${log}" >&2; exit 3; }
    (( ($(date +%s%N) - t_boot0) / 1000000000 >= budget )) && {
      echo "[rig] ${kind} not healthy within ${budget}s; log tail:" >&2; tail -15 "${log}" >&2
      kill -KILL "${C_PID}" 2>/dev/null || true; exit 3; }
    sleep 0.2
  done
  t_boot1=$(date +%s%N)
  C_BOOT_S=$(( (t_boot1 - t_boot0) / 1000000 ))

  [[ -n "${hook}" ]] && "${hook}"

  # SIGTERM → exit measurement (pid-reuse guarded: same starttime before the signal).
  # A hook may already have signalled and reaped the child (drain-probe) — then nothing is left to do.
  if [[ "$(proc_starttime_ticks "${C_PID}" 2>/dev/null)" == "${C_STARTTIME}" ]]; then
    local t0; t0=$(date +%s%N)
    kill -TERM "${C_PID}"
    while [[ "$(proc_starttime_ticks "${C_PID}" 2>/dev/null)" == "${C_STARTTIME}" ]]; do
      (( ($(date +%s%N) - t0) / 1000000000 >= 30 )) && {
        echo "[rig] ${kind} survived 30 s of SIGTERM grace — SIGKILL (finding!)" >&2
        kill -KILL "${C_PID}" 2>/dev/null || true; break; }
      sleep 0.02
    done
    C_STOP_MS=$(( ($(date +%s%N) - t0) / 1000000 ))
  else
    C_STOP_MS="${C_STOP_MS:-0}"   # the hook already measured the teardown
  fi
  rm_fake_home
}

hook_prototype() {   # runs while the sidecar is alive: record the /proc facts to a file
  local d="${RIG_ROOT}/prototype"; mkdir -p "${d}"
  {
    echo "pid=${C_PID}"
    echo "exe_readlink=$(readlink "/proc/${C_PID}/exe" 2>&1)"
    echo "exe_resolved=$(readlink -f "/proc/${C_PID}/exe" 2>&1)"
    echo "cwd=$(readlink "/proc/${C_PID}/cwd" 2>&1)"
    echo "cmdline=$(tr '\0' ' ' < "/proc/${C_PID}/cmdline" 2>/dev/null | cut -c1-200)"
    echo "starttime_ticks=$(proc_starttime_ticks "${C_PID}")"
    echo "clk_tck=$(getconf CLK_TCK)"
    echo "btime=$(awk '/^btime/{print $2}' /proc/stat)"
    echo "euid=$(awk '/^Uid:/{print $2}' "/proc/${C_PID}/status")"
    echo "wt_root_mtime=$(stat -c %Y "${WT_ROOT}")"
  } > "${d}/proc-facts.txt"
  cat "${d}/proc-facts.txt"
}

prototype_verdict() {
  # E13 version legs (PROTOTYPE, source mode), computed from the recorded facts.
  # Frozen case would be: exe → releases/<ver>/ensemble-prod (release learnable from the exe path).
  local d="${RIG_ROOT}/prototype" exe ticks btime clk start_epoch release_mtime exe_leg st_leg verdict
  declare -A F=()
  local k v
  while IFS='=' read -r k v; do F["${k}"]="${v}"; done < "${d}/proc-facts.txt"
  exe="${F[exe_resolved]:-}"
  ticks="${F[starttime_ticks]:-}"
  btime="${F[btime]:-0}"
  clk="${F[clk_tck]:-100}"
  release_mtime="${F[wt_root_mtime]:-0}"
  start_epoch="$(awk -v b="${btime}" -v t="${ticks}" -v c="${clk}" 'BEGIN{printf "%.2f", b + t/c}')"
  exe_leg="unestablishable"
  if [[ -n "${exe}" && "${exe}" =~ /releases/([^/]+) ]]; then exe_leg="release:${BASH_REMATCH[1]}"; fi
  st_leg="consistent"
  if awk -v s="${start_epoch}" -v m="${release_mtime}" 'BEGIN{exit !(s < m - 1)}'; then
    st_leg="process-older-than-release"
  fi
  verdict="${exe_leg}"
  if [[ "${exe_leg}" == "unestablishable" ]]; then
    verdict="unestablishable → REFUSE, kill nothing (E13 fail-safe); starttime_leg=${st_leg}"
  fi
  echo "[rig] prototype: exe_resolved=${exe}"
  echo "[rig] prototype: cmdline0=${F[cmdline]:-}"
  echo "[rig] prototype: start_epoch=${start_epoch} release_dir_mtime=${release_mtime} starttime_leg=${st_leg}"
  echo "[rig] prototype: verdict=${verdict}"
}
cmd_cycle() {
  local hold=0 proto=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --hold) hold="$2"; shift 2 ;;
      --prototype) proto=1; shift ;;
      *) die "cycle: unknown arg $1" 5 ;;
    esac
  done
  local hook=""
  [[ "${proto}" == "1" ]] && hook="hook_prototype"
  run_cycle sidecar 120 "${hook}"
  [[ "${hold}" != "0" ]] && sleep "${hold}"
  echo "[rig] cycle: boot=${C_BOOT_S}ms teardown=${C_STOP_MS}ms livez=${C_LIVEZ:-n/a}"
  if [[ "${proto}" == "1" ]]; then prototype_verdict; fi
  return 0
}

cmd_measure() {
  local n="${1:-7}" i
  mkdir -p "${RIG_ROOT}/measure"
  local -a samples=()
  for ((i = 1; i <= n; i++)); do
    run_cycle sidecar 120
    samples+=("${C_STOP_MS}")
    echo "sample ${i}: ${C_STOP_MS} ms (boot ${C_BOOT_S} ms)" | tee -a "${RIG_ROOT}/measure/samples.txt"
  done
  local sorted min med max sum=0 s
  mapfile -t sorted < <(printf '%s\n' "${samples[@]}" | sort -n)
  min="${sorted[0]}"; max="${sorted[${#sorted[@]}-1]}"; med="${sorted[${#sorted[@]}/2]}"
  for s in "${samples[@]}"; do sum=$((sum + s)); done
  {
    echo "N=${n}"
    echo "samples_ms: ${samples[*]}"
    echo "min=${min} median=${med} max=${max} mean=$((sum / n))"
    echo "command: kill -TERM <pid> ; wall = SIGTERM → /proc/<pid>/stat gone (20 ms poll, starttime guarded)"
    echo "grace observed: 30 s (uvicorn default teardown; plan grace 10 s, unit TimeoutStopSec=90)"
  } | tee -a "${RIG_ROOT}/measure/summary.txt"
}

cmd_drain() {
  local d="${RIG_ROOT}/drain"; mkdir -p "${d}"
  # phase 1: boot inside this call, keep alive via a helper that holds the SAME invocation
  run_cycle sidecar 120 hook_drain_start
}

hook_drain_start() {
  # the sidecar is alive; run the keep-alive client and SIGTERM mid-loop, all in this invocation
  local d="${RIG_ROOT}/drain"; mkdir -p "${d}"
  python3 - "${BIND_HOST}" "${BIND_PORT}" "${C_PID}" "${d}" <<'PY' | tee "${d}/drain-result.txt"
import http.client, json, os, signal, sys, time
host, port, pid, outdir = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
conn = http.client.HTTPConnection(host, port, timeout=2)
path = "/views/livez"
n = 0; after = 0; t_sig = None; t0 = time.time()
sig_file = os.path.join(outdir, "sig_at")
try: os.unlink(sig_file)
except FileNotFoundError: pass
while time.time() - t0 < 6:
    try:
        conn.request("GET", path); r = conn.getresponse(); r.read(); n += 1
    except Exception:
        break
    if t_sig is None and n >= 3:
        t_sig = time.time()
        os.kill(pid, signal.SIGTERM)
        open(sig_file, "w").write(str(t_sig))
    if t_sig is not None and time.time() >= t_sig:
        after += 1
try: conn.close()
except Exception: pass
print(json.dumps({"responses_total": n, "responses_completed_after_sigterm": after,
                  "sigterm_sent_after_n": 3}))
PY
  # the SIGTERM already landed; wait for exit and report
  local t0; t0=$(date +%s%N)
  while [[ "$(proc_starttime_ticks "${C_PID}" 2>/dev/null)" == "${C_STARTTIME}" ]]; do
    (( ($(date +%s%N) - t0) / 1000000000 >= 30 )) && { kill -KILL "${C_PID}" 2>/dev/null || true; break; }
    sleep 0.02
  done
  echo "[rig] drain: teardown after mid-loop SIGTERM = $(( ($(date +%s%N) - t0) / 1000000 )) ms"
  rm_fake_home
}

cmd_smoke_main() {
  local budget="${1:-120}"
  run_cycle main "${budget}"
  echo "[rig] main smoke: boot→readyz=${C_BOOT_S}ms  readyz→exit(after SIGTERM)=${C_STOP_MS}ms"
}

cmd_clean() { rm -rf "${RIG_ROOT}"; echo "[rig] clean: removed ${RIG_ROOT}"; }

usage() { sed -n '3,20p' "${BASH_SOURCE[0]}" | grep -E '^#   ' | sed 's/^# *//'; exit 5; }

FAKE_HOME=""; C_PID=""; C_STARTTIME=""; C_BOOT_S=""; C_STOP_MS=""; C_LIVEZ=""; WT_ROOT=""
case "${1:-}" in
  cycle)            shift; cmd_cycle "$@" ;;
  measure-teardown) shift; cmd_measure "${1:-7}" ;;
  prototype)        cmd_cycle --prototype ;;
  drain-probe)      cmd_drain ;;
  smoke-main)       shift; cmd_smoke_main "${1:-120}" ;;
  clean)            cmd_clean ;;
  *)                usage ;;
esac
