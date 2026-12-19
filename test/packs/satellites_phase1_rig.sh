#!/usr/bin/env bash
# satellites_phase1_rig.sh — FENCED Phase-1 rig for the satellite ENSURE path.
#
# Subcommands (each self-contained inside ONE invocation; the harness reaps a
# bash call's tree when the call ends, so cross-call process ownership is
# deliberately not attempted):
#   smoke-fresh   nothing on 127.0.0.1:19872 → `ensure --once --fenced-rig` →
#                 expect started:ok + audit rows → /views/livez answers →
#                 stop the fenced unit FROM PYTHON CODE → port free → cleanup.
#   smoke-living  start the fenced sidecar DIRECTLY on 19872, then ensure →
#                 source-mode exe ⇒ expect refused-version-unestablished,
#                 nothing killed, the SAME pid still serving → cleanup.
#   clean         remove /tmp/satellites_phase1 (rig state root only).
#
# HARD FENCES (W9):
#   * ports 9850/9851/9852 are REFUSED anywhere in this rig's configuration
#     (FORBIDDEN_PORTS) — the LIVE satellite is never signalled or configured.
#   * the ONLY `ensemble-*` unit this rig may touch is
#     `ensemble-satellite-views@dev-fenced-rig.service`, and ONLY from Python
#     code (never `systemd-run`/`systemctl` as a bash-tool command token).
#   * NO live-shaped paths: refuses a worktree root matching
#     /home/nea/agents-ensemble, /home/nea/ensemble-src or a /releases/ path.
#     The one sanctioned main-checkout use is the READ-ONLY venv interpreter.
#   * HOME is a mktemp FAKE_HOME (escape-guarded cleanup); ambient env is
#     scrubbed PER VARIABLE (bash does not glob env names; `env -u PREFIX_*`
#     is a silent no-op).
#   * ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 and ENSEMBLE_RAM_GUARD=0 are
#     pinned for anything this rig boots (a 2nd daemon from a daemon-child
#     shell must never run the sweeps that kill live tool execs).
#   * runtime state lives ONLY under /tmp/satellites_phase1.
#
# Exit codes: 0 ok · 2 fence/guard refusal · 3 boot/health failure ·
#             4 stop failure · 5 usage.

set -euo pipefail

RIG_ROOT="/tmp/satellites_phase1"
BIND_HOST="127.0.0.1"
BIND_PORT="19872"
HEALTH_PATH="/views/livez"
MAIN_PORT="18080"
DEPLOYMENT="dev-fenced-rig"
UNIT="ensemble-satellite-views@${DEPLOYMENT}.service"
FORBIDDEN_PORTS="9850|9851|9852"
SIDECAR_PID=""        # the sidecar THIS rig started (smoke-living); guarded kill
SIDECAR_STARTTIME=""  # its /proc starttime (the pid-reuse discriminator)
LIVE_SHAPED_PATH_RE='(^/home/nea/agents-ensemble($|/))|(^/home/nea/ensemble-src($|/))|(/releases/)'
SANCTIONED_INTERPRETER="/home/nea/ensemble-src/.venv/bin/python"   # READ-ONLY main venv (preferred; fence_check falls back to python3 on PATH)
UDIR="/run/user/$(id -u)"
PINS=(
  "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0"
  "ENSEMBLE_RAM_GUARD=0"
  "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=public-surface"
  "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=${BIND_HOST}"
  "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=${BIND_PORT}"
  "PYTHONDONTWRITEBYTECODE=1"
)
SCRUB_VARS=(
  POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
  ENSEMBLE_SELF_ENV ENSEMBLE_DATA_DIR DAEMON_PORT PORT
  ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST
  ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL
  ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES
  ENSEMBLE_RAM_GUARD SYSTEM_ENCRYPTION_KEY ENSEMBLE_DB_AMBIENT_ALLOW
  PYTHONDONTWRITEBYTECODE HOME XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS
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
  [[ "${resolved}" == /tmp/satellites_phase1* ]] \
    && die "worktree root is inside the rig state root" 2
  # Interpreter: PREFER the read-only main venv (house form for a stub-venv
  # worktree), fall back to a PATH python3, and die only when NEITHER exists.
  if [[ ! -x "${SANCTIONED_INTERPRETER}" ]]; then
    local fallback_py
    fallback_py="$(command -v python3 2>/dev/null || true)"
    [[ -n "${fallback_py}" ]] \
      || die "interpreter missing: neither ${SANCTIONED_INTERPRETER} nor python3 on PATH" 2
    SANCTIONED_INTERPRETER="${fallback_py}"
  fi
  [[ ! "${BIND_HOST}" =~ ^(${FORBIDDEN_PORTS})$ && ! "${BIND_PORT}" =~ ^(${FORBIDDEN_PORTS})$ ]] \
    || die "rig config carries a FORBIDDEN port" 2
  command -v curl >/dev/null || die "curl missing" 2
}

load_env_fence() {
  local key val
  for key in "${ENV_EXPORT_KEYS[@]}"; do
    val="$(grep -E "^${key}=" "${WT_ROOT}/.env" | head -1 | cut -d= -f2-)" || true
    [[ -n "${val}" ]] || continue
    if [[ "${key}" == "DAEMON_PORT" || "${key}" == "POSTGRES_PORT" ]]; then
      [[ "${val}" =~ ^(${FORBIDDEN_PORTS})$ ]] && die ".env ${key}=${val} is a FORBIDDEN port" 2
    fi
    export "${key}=${val}"
  done
}

build_env_args() {
  ENV_ARGS=()
  local v pin kv
  for v in "${SCRUB_VARS[@]}"; do ENV_ARGS+=("-u" "${v}"); done
  for pin in "${PINS[@]}"; do ENV_ARGS+=("${pin}"); done
  for kv in "${ENV_EXPORT_KEYS[@]}"; do
    [[ -n "${!kv:-}" ]] && ENV_ARGS+=("${kv}=${!kv}")
  done
  ENV_ARGS+=("HOME=${FAKE_HOME}")
}

mk_fake_home() {
  mkdir -p "${RIG_ROOT}"
  chmod 700 "${RIG_ROOT}"   # S9: the rig state dir (incl. the audit db) is private
  FAKE_HOME="$(mktemp -d "${RIG_ROOT}/fakehome-XXXXXX")" || die "mktemp fake home failed" 2
  chmod 700 "${FAKE_HOME}"
}
rm_fake_home() {
  if [[ -n "${FAKE_HOME:-}" && "${FAKE_HOME}" == "${RIG_ROOT}"/fakehome-* ]]; then
    # `|| true`: this runs inside the EXIT trap under `set -e` — an rm failure
    # must never abort the trap and mask the preserved exit code.
    rm -rf "${FAKE_HOME}" || true   # escape guard: only the literal mktemp-issued path
  fi
  FAKE_HOME=""
}

livez_body() {  # prints "CODE<TAB>BODY"; ok when 200/503 with role public-surface
  local raw code body
  raw="$(curl -sS -m 2 -w $'\n%{http_code}' "http://${BIND_HOST}:${BIND_PORT}${HEALTH_PATH}" 2>/dev/null)" || return 1
  code="$(printf '%s' "${raw}" | tail -1)"
  body="$(printf '%s' "${raw}" | head -n -1)"
  printf '%s\t%s\n' "${code}" "${body}"
  [[ "${code}" == "200" || "${code}" == "503" ]] || return 1
  grep -q '"role": *"public-surface"' <<<"${body}" || return 1
}

port_free() { ! curl -sS -m 1 -o /dev/null "http://${BIND_HOST}:${BIND_PORT}${HEALTH_PATH}" 2>/dev/null; }

proc_starttime_ticks() {
  local pid="$1"
  [[ -r "/proc/${pid}/stat" ]] || return 1
  sed -E 's/^[0-9]+ \([^)]*\) (.*)$/\1/' "/proc/${pid}/stat" | awk '{print $20}'
}

# All unit control happens INSIDE python (never a systemctl/systemd-run token
# as a bash-tool command) — the endpoints of the house tripwire stay clean.
unit_ctl_py() {  # $1 = stop | reset-failed
  # N10: use the interpreter fence_check resolved (it falls back to python3 on
  # PATH when the sanctioned venv is missing) — never a hardcoded venv path.
  "${SANCTIONED_INTERPRETER}" - "$1" "${UNIT}" "${UDIR}" <<'PY'
import os, subprocess, sys
verb, unit, udir = sys.argv[1], sys.argv[2], sys.argv[3]
env = {
    "XDG_RUNTIME_DIR": udir,
    "DBUS_SESSION_BUS_ADDRESS": f"unix:path={udir}/bus",
    "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
}
cp = subprocess.run(
    ["/usr/bin/systemctl", "--user", verb, unit],
    env=env, capture_output=True, text=True, timeout=60,
)
print(f"[unit-ctl] {verb} {unit} rc={cp.returncode} stderr={cp.stderr.strip()[:300]}")
sys.exit(0 if cp.returncode == 0 else 1)
PY
}

# rig_cleanup — wired into each smoke's EXIT trap: a die()/signal between start
# and stop must NOT leave the fenced unit (smoke-fresh) or the rig's sidecar
# (smoke-living) alive to wedge the next run on ${BIND_PORT}. Both legs are
# FENCED: the unit stop + reset-failed go through unit_ctl_py (python code —
# never a `systemctl`/`systemd-run` bash token), and the sidecar is killed ONLY
# when its recorded pid still carries the recorded starttime (never a pattern
# kill). The triggering exit code is preserved.
rig_cleanup() {
  local rc=$?
  trap - EXIT              # disarm (no recursion via the exit below)
  # 1. the FENCED unit only — stop + reset-failed from python code (idempotent).
  unit_ctl_py stop >/dev/null 2>&1 || true
  unit_ctl_py reset-failed >/dev/null 2>&1 || true
  # 2. the sidecar THIS rig started — pid + starttime guarded (no pattern kill).
  if [[ -n "${SIDECAR_PID}" && -n "${SIDECAR_STARTTIME}" ]] \
     && [[ "$(proc_starttime_ticks "${SIDECAR_PID}" 2>/dev/null)" == "${SIDECAR_STARTTIME}" ]]; then
    kill -TERM "${SIDECAR_PID}" 2>/dev/null || true
    local t0; t0=$(date +%s%N)
    while [[ "$(proc_starttime_ticks "${SIDECAR_PID}" 2>/dev/null)" == "${SIDECAR_STARTTIME}" ]]; do
      (( ($(date +%s%N) - t0) / 1000000000 >= 10 )) && { kill -KILL "${SIDECAR_PID}" 2>/dev/null || true; break; }
      sleep 0.05
    done
  fi
  # 3. the FAKE_HOME (escape-guarded inside rm_fake_home).
  rm_fake_home
  exit "${rc}"
}

# ── smoke-fresh ─────────────────────────────────────────────────────────────
smoke_fresh() {
  fence_check
  load_env_fence
  mk_fake_home
  trap 'rig_cleanup' EXIT
  local d="${RIG_ROOT}/fresh"; mkdir -p "${d}"; chmod 700 "${d}"
  local fake_root="${d}/fake-root" env_dir="${WT_ROOT}" db="${d}/audit.db"
  local log="${d}/ensure.log"
  rm -rf "${fake_root}"; rm -f "${db}"; : > "${log}"

  port_free || die "127.0.0.1:${BIND_PORT} is ALREADY occupied — smoke-fresh needs a free port" 2

  build_env_args
  echo "[rig] smoke-fresh: ensure --once --fenced-rig on ${BIND_HOST}:${BIND_PORT}"
  set +e
  ( cd "${WT_ROOT}" && env "${ENV_ARGS[@]}" timeout 300 "${SANCTIONED_INTERPRETER}" \
      -m daemon.satellites.ensure --once --fenced-rig \
      --port "${BIND_PORT}" --fake-install-root "${fake_root}" \
      --env-install-dir "${env_dir}" --db "${db}" --main-port "${MAIN_PORT}" \
      >>"${log}" 2>&1 )
  local rc=$?
  set -e
  cat "${log}"
  [[ ${rc} -eq 0 ]] || die "ensure exited rc=${rc} (see ${log})" 3
  grep -q "outcome=started:ok" "${log}" \
    || die "expected outcome=started:ok — see ${log}" 3
  grep -q "started:ok" "${log}" || die "no started:ok audit row — see ${log}" 3

  local ok=0 i
  for i in $(seq 1 40); do
    if livez_body >/dev/null; then ok=1; break; fi
    sleep 0.25
  done
  [[ ${ok} -eq 1 ]] || die "/views/livez not answering on ${BIND_PORT} after started:ok" 3
  echo "[rig] smoke-fresh PASS: started:ok + /views/livez answering"

  # ── stop the fenced unit FROM PYTHON CODE, then verify the port frees ──
  unit_ctl_py stop || echo "[rig] WARN: systemctl --user stop returned non-zero"
  unit_ctl_py reset-failed || true
  ok=0
  for i in $(seq 1 60); do
    if port_free; then ok=1; break; fi
    sleep 0.25
  done
  [[ ${ok} -eq 1 ]] || die "port ${BIND_PORT} still occupied after stopping ${UNIT}" 4
  echo "[rig] smoke-fresh PASS: ${UNIT} stopped, port ${BIND_PORT} free"
  echo "[rig] audit db: ${db}"
}

# ── smoke-living ────────────────────────────────────────────────────────────
smoke_living() {
  fence_check
  load_env_fence
  mk_fake_home
  trap 'rig_cleanup' EXIT
  local d="${RIG_ROOT}/living"; mkdir -p "${d}"; chmod 700 "${d}"
  local fake_root="${d}/fake-root" db="${d}/audit.db"
  local boot_log="${d}/boot.log" ensure_log="${d}/ensure.log"
  rm -rf "${fake_root}"; rm -f "${db}"; : > "${boot_log}"; : > "${ensure_log}"

  port_free || die "127.0.0.1:${BIND_PORT} is ALREADY occupied — smoke-living needs a free port" 2

  build_env_args
  echo "[rig] smoke-living: starting the fenced sidecar directly on ${BIND_HOST}:${BIND_PORT}"
  nohup setsid env "${ENV_ARGS[@]}" "${SANCTIONED_INTERPRETER}" -m daemon \
    >>"${boot_log}" 2>&1 &
  local pid=$!
  local starttime; starttime="$(proc_starttime_ticks "${pid}")" \
    || die "fenced sidecar vanished instantly (see ${boot_log})" 3
  SIDECAR_PID="${pid}"; SIDECAR_STARTTIME="${starttime}"

  local ok=0 i
  for i in $(seq 1 240); do
    if livez_body >/dev/null; then ok=1; break; fi
    [[ "$(proc_starttime_ticks "${pid}" 2>/dev/null)" == "${starttime}" ]] \
      || { tail -20 "${boot_log}" >&2; die "fenced sidecar DIED during boot" 3; }
    sleep 0.25
  done
  [[ ${ok} -eq 1 ]] || { tail -20 "${boot_log}" >&2; die "fenced sidecar not living within 60 s" 3; }
  echo "[rig] smoke-living: sidecar pid=${pid} starttime=${starttime} answering"

  set +e
  ( cd "${WT_ROOT}" && env "${ENV_ARGS[@]}" timeout 180 "${SANCTIONED_INTERPRETER}" \
      -m daemon.satellites.ensure --once --fenced-rig \
      --port "${BIND_PORT}" --fake-install-root "${fake_root}" \
      --env-install-dir "${WT_ROOT}" --db "${db}" --main-port "${MAIN_PORT}" \
      >>"${ensure_log}" 2>&1 )
  local rc=$?
  set -e
  cat "${ensure_log}"
  [[ ${rc} -eq 0 ]] || echo "[rig] WARN: ensure exited rc=${rc}"
  grep -q "outcome=refused-version-unestablished" "${ensure_log}" \
    || die "expected outcome=refused-version-unestablished — see ${ensure_log}" 3
  grep -q "kill-pending" "${ensure_log}" \
    && die "a kill-pending row appeared for a LIVING source-mode listener" 3

  # NOTHING KILLED: same pid + starttime, still answering.
  [[ "$(proc_starttime_ticks "${pid}" 2>/dev/null)" == "${starttime}" ]] \
    || die "the living sidecar pid CHANGED/DIED — it was signalled" 3
  livez_body >/dev/null || die "the living sidecar stopped answering — it was signalled" 3
  echo "[rig] smoke-living PASS: refused-version-unestablished, nothing killed (pid ${pid} intact)"

  # cleanup: SIGTERM the sidecar (pid-reuse guarded) and bound the wait.
  local t0; t0=$(date +%s%N)
  kill -TERM "${pid}" 2>/dev/null || true
  while [[ "$(proc_starttime_ticks "${pid}" 2>/dev/null)" == "${starttime}" ]]; do
    (( ($(date +%s%N) - t0) / 1000000000 >= 30 )) && { kill -KILL "${pid}" 2>/dev/null || true; break; }
    sleep 0.05
  done
  ok=0
  for i in $(seq 1 40); do
    if port_free; then ok=1; break; fi
    sleep 0.25
  done
  [[ ${ok} -eq 1 ]] || die "port ${BIND_PORT} still occupied after SIGTERM to ${pid}" 4
  echo "[rig] smoke-living PASS: sidecar stopped, port ${BIND_PORT} free"
  echo "[rig] audit db: ${db}"
}

clean() { rm -rf "${RIG_ROOT}"; echo "[rig] cleaned ${RIG_ROOT}"; }

case "${1:-}" in
  smoke-fresh)  smoke_fresh ;;
  smoke-living) smoke_living ;;
  clean)        clean ;;
  *) echo "usage: $0 {smoke-fresh|smoke-living|clean}" >&2; exit 5 ;;
esac
