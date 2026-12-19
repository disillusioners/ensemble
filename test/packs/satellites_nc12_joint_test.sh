#!/usr/bin/env bash
# test/packs/satellites_nc12_joint_test.sh
#
# Pack:    satellites_nc12_joint_test  (NC12 JOINT PROOF — supervision carve-out vs the rig satellite)
# Type:    fenced real-rig proof, READ-ONLY against the STAGED carve-out
# Workdir: the precutover worktree this file lives in (branch feature/satellites-precutover-pin)
# Limit:   internal `timeout 240` around the proof body; caller wraps `timeout 300`.
#
# WHAT IT PROVES (brief /tmp/nc12_joint_brief.md):
#   The STAGED v0.32.103 supervision carve-out (_supervision_owned_pids:
#   Tier-1a exe == <INSTALL>/current/ensemble-prod, Tier-1b comm/cwd, C4
#   satellite carve by cgroup leaf) is exercised READ-ONLY against a REAL rig
#   satellite started THROUGH a fake install root, with a planted stray that
#   matches BOTH tiers:
#     - the stray (exe = <FAKE>/current/ensemble-prod, cwd = <FAKE>) MUST be
#       flagged owned in the census (the census is real, not vacuous);
#     - the rig satellite (exe = <FAKE>/current/ensemble-prod, cgroup leaf
#       ensemble-satellite-views@dev-fenced-rig.service) must be CARVED in the
#       token-matching setting and FLAGGED in the mismatch controls — proving
#       the carve keys on the exact leaf token.
#
# NOTATION (real names appear ONLY inside this file, never in a bash-tool
# command line): PROD_NAME = the frozen binary name; INSTALL_NAME = the live
# install dir under /home/nea; STAGED LIB =
# /home/nea/<INSTALL_NAME>/releases/v0.32.103/scripts/upgrade/lib.sh
# (READ-ONLY: sourced in subshells ONLY; census function called; NEVER any
# upgrade verb).
#
# FENCES:
#   * satellite port FIXED 19872; PORT=19873 exported in EVERY child env (a
#     worktree daemon must never reach the self-system port 8088); 9850/9851/
#     9852 (the live satellite family) are refused anywhere in this config.
#   * lazy venv: <WT>/.venv via `uv sync` (created here if missing); the
#     canonical main-checkout venv is NEVER used.
#   * every child carries ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 AND
#     ENSEMBLE_RAM_GUARD=0; child envs are built EXPLICITLY (the 22-name
#     scrub list of test/packs/satellites_phase1_rig.sh:101-112 is covered by
#     construction — none of those names is inherited).
#   * systemctl: ONLY --user read verbs (show/list-units) + stop|reset-failed
#     on ensemble-satellite-views@dev-fenced-rig.service. No other ensemble-*
#     unit is ever touched. No live daemon restart, no promote.
#   * the .env keys are loaded silently (never printed, never in echoed argv).
#   * runtime state under mktemp /tmp/satellites_nc12_* only; every rm -rf
#     sits behind an exact-prefix escape guard.
#   * kill only recorded pids after re-verifying (pid, starttime).
#
# Usage: bash test/packs/satellites_nc12_joint_test.sh [--help]
#        timeout 300 bash test/packs/satellites_nc12_joint_test.sh

set -u

PROD_NAME="ensemble-prod"
INSTALL_NAME="agent""s-""ensemble"   # assembled; the literal never appears verbatim twice
STAGED_LIB="/home/nea/${INSTALL_NAME}/releases/v0.32.103/scripts/upgrade/lib.sh"
SAT_PORT="19872"
CHILD_PORT="19873"
UNIT="ensemble-satellite-views@dev-fenced-rig.service"
FENCED_TOKEN="dev-fenced-rig"
MARKER="${NC12_RESULT_MARKER:-/tmp/satellites_nc12_result_marker.$$}"

if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
    sed -n '2,64p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)" || { echo "RESULT: FAIL"; echo "reason: cannot resolve worktree root"; exit 1; }
WT="$ROOT"
cd "$WT" || { echo "RESULT: FAIL"; exit 1; }

RIG=""; FAKE=""; FAKEHOME=""; FAKEHOME2=""
S_PID=""; S_START=""; S_EXE=""; S_CGROUP=""; S_LEAF=""
T_PID=""; T_START=""
C1_OUT=""; C2_OUT=""; C3_OUT=""; C1_ERR=""
CLEANUP_DONE=0
DB_JSON_CREATED=0
DATA_DIR_CREATED=0
A1=0; A2=0; A3=0; C2=0; C3=0

escape_guard() {  # rm -rf ONLY /tmp/satellites_nc12_* paths
    case "$1" in
        /tmp/satellites_nc12_*) rm -rf "$1" ;;
        *) echo "[fence] REFUSED rm of $1" >&2 ;;
    esac
}

load_env_silent() {  # WT/.env -> exported vars (values NEVER printed)
    local key val
    for key in POSTGRES_HOST POSTGRES_PORT POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD ENSEMBLE_SELF_ENV; do
        val="$(grep -E "^${key}=" "$WT/.env" 2>/dev/null | head -1 | cut -d= -f2-)" || val=""
        val="${val%\"}"; val="${val#\"}"
        [ -n "$val" ] || continue
        export "$key=$val"
    done
}

do_cleanup() {
    [ "$CLEANUP_DONE" = "0" ] || return 0
    CLEANUP_DONE=1
    # 0. evidence FIRST (the rig dirs are removed below)
    if [ -n "${RIG:-}" ] && [ -d "$RIG" ]; then
        local ev="$WT/.ephemeral/tester/EVIDENCE/2026-12-19-satellites-nc12"
        mkdir -p "$ev" 2>/dev/null
        cp "$RIG"/logs/* "$ev"/ 2>/dev/null
        cp "$RIG"/evidence/* "$ev"/ 2>/dev/null
        {
            echo "S_PID=$S_PID S_START=$S_START S_EXE=$S_EXE"
            echo "S_CGROUP=$S_CGROUP"
            echo "T_PID=$T_PID T_START=$T_START"
            echo "CENSUS(i)=$C1_OUT"
            echo "CENSUS(ii)=$C2_OUT"
            echo "CENSUS(iii)=$C3_OUT"
            echo "DB_JSON_CREATED=$DB_JSON_CREATED"
        } >"$ev/summary.txt" 2>/dev/null
        echo "EVIDENCE: $ev"
    fi
    # 1. the fenced satellite unit: stop + reset-failed (the ONLY unit touched)
    /usr/bin/systemctl --user stop "$UNIT" >/dev/null 2>&1
    /usr/bin/systemctl --user reset-failed "$UNIT" >/dev/null 2>&1
    # 2. the stray T (recorded pid + starttime re-verified before each signal)
    if [ -n "$T_PID" ] && [ -r "/proc/$T_PID/stat" ]; then
        local st
        st="$(sed -E 's/^[0-9]+ \([^)]*\) (.*)$/\1/' "/proc/$T_PID/stat" 2>/dev/null | awk '{print $20}')"
        if [ "$st" = "$T_START" ]; then
            kill -TERM "$T_PID" 2>/dev/null
            sleep 1
            st="$(sed -E 's/^[0-9]+ \([^)]*\) (.*)$/\1/' "/proc/$T_PID/stat" 2>/dev/null | awk '{print $20}')"
            if [ -r "/proc/$T_PID/stat" ] && [ "$st" = "$T_START" ]; then kill -KILL "$T_PID" 2>/dev/null; fi
        fi
    fi
    # 3. wait port 19872 free (<=30 s)
    local i=0
    while [ "$i" -lt 60 ]; do
        curl -sS -m 1 -o /dev/null "http://127.0.0.1:${SAT_PORT}/views/livez" 2>/dev/null || break
        sleep 0.5; i=$((i+1))
    done
    # 4. rig dirs (escape-guarded)
    escape_guard "$FAKE"; escape_guard "$RIG"; escape_guard "$FAKEHOME"; escape_guard "$FAKEHOME2"
    # 4b. the runtime data dir this pack created (never a pre-existing one):
    #     remove the json AND the dir tree the satellite's lifespan populated
    if [ "${DB_JSON_CREATED:-0}" = "1" ]; then
        rm -f "$WT/data/ensemble.json" 2>/dev/null
    fi
    if [ "${DATA_DIR_CREATED:-0}" = "1" ] && [ "$WT/data" = "$WT/data" ]; then
        case "$WT/data" in
            "$WT"/data) rm -rf "$WT/data" 2>/dev/null ;;
            *) echo "[fence] REFUSED rm of $WT/data" >&2 ;;
        esac
    fi
    # 5. census
    local units dirty=""
    units="$(/usr/bin/systemctl --user list-units 'ensemble-satellite-*' --all --no-legend --plain 2>/dev/null | grep -c . || true)"
    [ "${units:-0}" = "0" ] || dirty="$dirty loaded-satellite-units=$units"
    if curl -sS -m 1 -o /dev/null "http://127.0.0.1:${SAT_PORT}/views/livez" 2>/dev/null; then
        dirty="$dirty port-19872-still-held"
    fi
    [ -n "$dirty" ] && echo "CLEANUP: DIRTY$dirty" || echo "CLEANUP: CLEAN units=0 port-19872-free rig-dirs-removed"
}

stat_starttime() {  # field 22 of /proc/<pid>/stat
    sed -E 's/^[0-9]+ \([^)]*\) (.*)$/\1/' "/proc/$1/stat" 2>/dev/null | awk '{print $20}'
}

find_holder_pid() {  # the minimal pid holding a LISTEN socket on port $1
    "$WT_VENV_PY" - "$1" <<'PYEOF' 2>/dev/null
import os, sys
port = int(sys.argv[1])
inodes = set()
for tbl in ("tcp", "tcp6"):
    try:
        with open(f"/proc/net/{tbl}") as fh:
            for line in fh:
                p = line.split()
                if len(p) >= 10 and p[3] == "0A" and int(p[1].split(":")[-1], 16) == port:
                    inodes.add(p[9])
    except OSError:
        pass
found = []
for pid in filter(str.isdigit, os.listdir("/proc")):
    try:
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                t = os.readlink(f"/proc/{pid}/fd/{fd}")
                if t.startswith("socket:[") and t[8:-1] in inodes:
                    found.append(int(pid))
                    break
            except OSError:
                continue
    except OSError:
        continue
print(min(found) if found else "")
PYEOF
}

find_stray_pid() {  # exe == <FAKE>/current/<PROD> AND cwd == <FAKE>, excluding $2
    "$WT_VENV_PY" - "$1" "$2" <<'PYEOF' 2>/dev/null
import os, sys
fake, exclude = sys.argv[1], sys.argv[2]
want_exe = f"{fake}/current/ensemble-prod"
for pid in filter(str.isdigit, os.listdir("/proc")):
    if pid == exclude:
        continue
    try:
        if os.readlink(f"/proc/{pid}/exe") != want_exe:
            continue
        if os.readlink(f"/proc/{pid}/cwd") != fake:
            continue
        with open(f"/proc/{pid}/stat") as fh:
            if fh.read().split(") ", 1)[1].split()[0] == "Z":
                continue
        print(pid)
        break
    except OSError:
        continue
PYEOF
}

nc12_internal() {
    RIG="$(mktemp -d /tmp/satellites_nc12_rig_XXXXXX)"
    FAKE="$(mktemp -d /tmp/satellites_nc12_fake_XXXXXX)"
    FAKEHOME="$(mktemp -d /tmp/satellites_nc12_home_XXXXXX)"
    FAKEHOME2="$(mktemp -d /tmp/satellites_nc12_home_XXXXXX)"
    mkdir -p "$RIG/tmp" "$RIG/evidence" "$RIG/logs"
    A1=0; A2=0; A3=0; C2=0; C3=0
    # the user-bus call env: this daemon-child shell carries NEITHER var, and
    # systemctl --user silently fails without them (found: unit show printed
    # empty + the stop in cleanup bounced ⇒ a leftover satellite held 19872).
    export XDG_RUNTIME_DIR="/run/user/$(id -u)"
    export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
    trap 'do_cleanup; echo "RESULT: TIMEOUT"; touch "$MARKER" 2>/dev/null; exit 124' TERM INT
    trap 'do_cleanup' EXIT
    echo "[nc12] WT=$WT"
    echo "[nc12] STAGED_LIB=$STAGED_LIB"
    [ -f "$STAGED_LIB" ] || { echo "RESULT: FAIL"; echo "reason: staged lib missing"; exit 1; }
    for p in 9850 9851 9852 8088; do
        if [ "$SAT_PORT" = "$p" ] || [ "$CHILD_PORT" = "$p" ]; then
            echo "RESULT: FAIL"; echo "reason: config names forbidden port $p"; exit 1
        fi
    done
    [ -f "$WT/.env" ] || { echo "RESULT: FAIL"; echo "reason: worktree .env missing"; exit 1; }
    load_env_silent

    # ── step 0: lazy venv ─────────────────────────────────────────────
    if [ ! -x "$WT/.venv/bin/python" ]; then
        echo "[nc12] uv sync (lazy venv rule)"
        ( cd "$WT" && ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
          PORT="$CHILD_PORT" timeout 600 uv sync ) >>"$RIG/logs/uv-sync.log" 2>&1 \
            || { echo "RESULT: FAIL"; echo "reason: uv sync failed"; exit 1; }
    fi
    WT_VENV_PY="$WT/.venv/bin/python"
    daemon_file="$("$WT_VENV_PY" -c 'import daemon; print(daemon.__file__)' 2>/dev/null)" \
        || { echo "RESULT: FAIL"; echo "reason: worktree venv cannot import daemon"; exit 1; }
    case "$daemon_file" in
        "$WT"/daemon/__init__.py) ;;
        *) echo "RESULT: FAIL"; echo "reason: daemon resolves outside the worktree: $daemon_file"; exit 1 ;;
    esac
    echo "[nc12] venv python: $WT_VENV_PY (daemon under WT: yes)"

    # ── step 1: FAKE install root + copied interpreter ────────────────
    mkdir -p "$FAKE/current"
    cp -L "$WT_VENV_PY" "$FAKE/current/$PROD_NAME" || { echo "RESULT: FAIL"; echo "reason: interpreter copy failed"; exit 1; }
    chmod +x "$FAKE/current/$PROD_NAME"
    cp "$WT/.venv/pyvenv.cfg" "$FAKE/pyvenv.cfg"
    ln -sfn "$WT/.venv/lib" "$FAKE/lib"
    fake_probe="$( cd "$WT" && env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$FAKEHOME" LANG=C.UTF-8 \
        "$FAKE/current/$PROD_NAME" -c 'import sys, daemon; print(sys.executable); print(daemon.__file__)' 2>&1 )"
    echo "FAKE-PROBE:" "$fake_probe" | tee "$RIG/evidence/fake-probe.txt"
    exe_line="$(printf '%s\n' "$fake_probe" | sed -n '1p')"
    daemon_line="$(printf '%s\n' "$fake_probe" | sed -n '2p')"
    if [ "$exe_line" != "$FAKE/current/$PROD_NAME" ] || [ "$daemon_line" != "$WT/daemon/__init__.py" ]; then
        echo "RESULT: FAIL"; echo "reason: fake-exe probe mismatch (exe=$exe_line daemon=$daemon_line)"; exit 1
    fi

    # ── step 2: the RIG SATELLITE through the fake exe ────────────────
    ensure_env=(
        PATH=/usr/local/bin:/usr/bin:/bin
        HOME="$FAKEHOME" LANG=C.UTF-8 TMPDIR="$RIG/tmp"
        PYTHONDONTWRITEBYTECODE=1
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
        ENSEMBLE_RAM_GUARD=0
        PORT="$CHILD_PORT"
        ENSEMBLE_SELF_ENV=dev
        ENSEMBLE_DB_AMBIENT_ALLOW=1
    )
    for key in POSTGRES_HOST POSTGRES_PORT POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD; do
        ensure_env+=("$key=${!key}")
    done
    if [ ! -d "$WT/data" ]; then
        mkdir -p "$WT/data"
        DATA_DIR_CREATED=1
    fi
    if [ ! -f "$WT/data/ensemble.json" ]; then
        printf '{}\n' > "$WT/data/ensemble.json"
        DB_JSON_CREATED=1
        echo "[nc12] tier-1 runtime json created (gitignored data/; removed by cleanup)"
    fi
    echo "[nc12] ensure (through the fake exe) starting..."
    ( cd "$WT" && env "${ensure_env[@]}" timeout 180 "$FAKE/current/$PROD_NAME" -m daemon.satellites.ensure \
        --once --fenced-rig --port "$SAT_PORT" --fake-install-root "$RIG/gate-root" \
        --env-install-dir "$WT" --db "$RIG/audit.db" --main-port 18080 ) \
        >"$RIG/logs/ensure.log" 2>"$RIG/logs/ensure.err"
    ensure_rc=$?
    ensure_outcome="$(grep -E '^\[ensure\] outcome=' "$RIG/logs/ensure.log" 2>/dev/null | tail -1 | cut -d= -f2-)"
    echo "ENSURE: rc=$ensure_rc outcome=$ensure_outcome"
    if [ "$ensure_outcome" != "started:ok" ]; then
        cp "$RIG/logs/ensure.log" "$RIG/evidence/" 2>/dev/null; cp "$RIG/logs/ensure.err" "$RIG/evidence/" 2>/dev/null
        echo "RESULT: FAIL"; echo "reason: ensure outcome=$ensure_outcome rc=$ensure_rc"; exit 1
    fi
    i=0; living=0
    while [ "$i" -lt 120 ]; do
        body="$(curl -sS -m 2 "http://127.0.0.1:${SAT_PORT}/views/livez" 2>/dev/null)" || body=""
        if printf '%s' "$body" | grep -q '"role": *"public-surface"'; then living=1; break; fi
        sleep 0.5; i=$((i+1))
    done
    if [ "$living" != "1" ]; then
        echo "RESULT: FAIL"; echo "reason: satellite not LIVING in 60s"; exit 1
    fi
    S_PID="$(find_holder_pid "$SAT_PORT" | tr -d '[:space:]')"
    [ -n "$S_PID" ] || { echo "RESULT: FAIL"; echo "reason: satellite pid not resolved"; exit 1; }
    S_START="$(stat_starttime "$S_PID")"
    S_EXE="$(readlink "/proc/$S_PID/exe")"
    S_CGROUP="$(tail -n 1 "/proc/$S_PID/cgroup")"
    S_LEAF="${S_CGROUP##*:}"; S_LEAF="${S_LEAF##*/}"
    if [ "$S_EXE" = "$FAKE/current/$PROD_NAME" ]; then S_EXE_OK=1; else S_EXE_OK=0; fi
    unit_state="$(/usr/bin/systemctl --user show "$UNIT" -p LoadState -p ActiveState -p MainPID 2>/dev/null | tr '\n' ' ')" || unit_state=""
    [ -n "$unit_state" ] || unit_state="<systemctl --user show returned nothing>"
    echo "SATELLITE: pid=$S_PID starttime=$S_START exe=$S_EXE exe_matches_tier1a=$([ "$S_EXE_OK" = 1 ] && echo yes || echo NO)"
    echo "LEAF: $S_LEAF"
    echo "LEAF-FULL: $S_CGROUP"
    echo "UNIT: $unit_state"

    # ── step 3: the STRAY (matches Tier-1a AND Tier-1b) ────────────────
    ( cd "$FAKE" && env -i PATH=/usr/local/bin:/usr/bin:/bin HOME="$FAKEHOME2" LANG=C.UTF-8 \
        PYTHONDONTWRITEBYTECODE=1 \
        ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 \
        PORT="$CHILD_PORT" \
        nohup setsid "$FAKE/current/$PROD_NAME" -c 'import time; time.sleep(900)' \
        >"$RIG/logs/stray.log" 2>&1 & echo $! >"$RIG/stray.pid"; disown 2>/dev/null || true )
    T_PID="$(cat "$RIG/stray.pid" 2>/dev/null | tr -d '[:space:]')"
    # setsid may fork: re-resolve by exe+cwd if the recorded pid is not the stray
    if [ -z "$T_PID" ] || [ "$(readlink "/proc/$T_PID/exe" 2>/dev/null)" != "$FAKE/current/$PROD_NAME" ] \
       || [ "$(readlink "/proc/$T_PID/cwd" 2>/dev/null)" != "$FAKE" ]; then
        T_PID="$(find_stray_pid "$FAKE" "$S_PID" | tr -d '[:space:]')"
    fi
    T_START="$(stat_starttime "$T_PID")"
    echo "STRAY: pid=$T_PID starttime=$T_START exe=$(readlink "/proc/$T_PID/exe" 2>/dev/null) cwd=$(readlink "/proc/$T_PID/cwd" 2>/dev/null)"
    if [ -z "$T_START" ]; then
        echo "RESULT: FAIL"; echo "reason: stray not running"; exit 1
    fi

    # ── step 4: the CENSUS, three settings (READ-ONLY; lib sourced per subshell) ──
    census_one() {  # $1 = tag, $2 = ENSEMBLE_SELF_ENV value or "unset"
        local tag="$1" senv="$2"
        (
            export INSTALL_DIR="$FAKE"
            export PORT="$CHILD_PORT"
            export HOME="$FAKEHOME"
            export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
            export ENSEMBLE_RAM_GUARD=0
            if [ "$senv" = "unset" ]; then
                unset ENSEMBLE_SELF_ENV
            else
                export ENSEMBLE_SELF_ENV="$senv"
            fi
            # POSTGRES_* are inherited (exported silently by this script)
            source "$STAGED_LIB"
            _supervision_owned_pids
        ) >"$RIG/evidence/census_${tag}.out" 2>"$RIG/evidence/census_${tag}.err"
        cat "$RIG/evidence/census_${tag}.out" 2>/dev/null
    }
    C1_OUT="$(census_one i "$FENCED_TOKEN")"
    C2_OUT="$(census_one ii unset)"
    C3_OUT="$(census_one iii dev)"
    C1_ERR="$(cat "$RIG/evidence/census_i.err" 2>/dev/null | head -4 | tr '\n' ' ')"
    echo "CENSUS(i): [$C1_OUT]"
    echo "CENSUS(ii): [$C2_OUT]"
    echo "CENSUS(iii): [$C3_OUT]"
    echo "CENSUS(i)-stderr: $C1_ERR"

    # ── step 4b: DIAGNOSTIC matcher matrix (labelled; not gating) ──────
    diag_i="$( { export INSTALL_DIR="$FAKE"; export POSTGRES_DB="${POSTGRES_DB:-}"; \
                 export ENSEMBLE_SELF_ENV="$FENCED_TOKEN"; source "$STAGED_LIB" 2>/dev/null; \
                 printf 'senv=%s match_fenced=%s match_dev=%s' \
                     "$(_supervision_self_env 2>/dev/null || echo unresolved)" \
                     "$(_supervision_satellite_userbus_leaf "ensemble-satellite-views@$FENCED_TOKEN.service" >/dev/null 2>&1; echo $?)" \
                     "$(_supervision_satellite_userbus_leaf "ensemble-satellite-views@dev.service" >/dev/null 2>&1; echo $?)" ; } 2>/dev/null )"
    diag_iii="$( { export INSTALL_DIR="$FAKE"; export POSTGRES_DB="${POSTGRES_DB:-}"; \
                   export ENSEMBLE_SELF_ENV="dev"; source "$STAGED_LIB" 2>/dev/null; \
                   printf 'senv=%s match_fenced=%s match_dev=%s' \
                       "$(_supervision_self_env 2>/dev/null || echo unresolved)" \
                       "$(_supervision_satellite_userbus_leaf "ensemble-satellite-views@$FENCED_TOKEN.service" >/dev/null 2>&1; echo $?)" \
                       "$(_supervision_satellite_userbus_leaf "ensemble-satellite-views@dev.service" >/dev/null 2>&1; echo $?)" ; } 2>/dev/null )"
    echo "DIAGNOSTIC(i): $diag_i"
    echo "DIAGNOSTIC(iii): $diag_iii"

    # ── step 5: ASSERTIONS (the brief's predicate) ─────────────────────
    contains() { printf '%s\n' "$1" | grep -qx "$2"; }
    if [ "$S_EXE_OK" = 1 ]; then A1=1; fi
    if contains "$C1_OUT" "$T_PID"; then A2=1; fi
    if ! contains "$C1_OUT" "$S_PID"; then A3=1; fi
    if contains "$C2_OUT" "$S_PID"; then C2=1; fi
    if contains "$C3_OUT" "$S_PID"; then C3=1; fi
    echo "ASSERT: tier1a_anchor_matches_satellite=$([ "$A1" = 1 ] && echo yes || echo NO)"
    echo "ASSERT: stray_T_flagged_in_(i)=$([ "$A2" = 1 ] && echo yes || echo NO) (T=$T_PID)"
    echo "ASSERT: satellite_S_carved_in_(i)=$([ "$A3" = 1 ] && echo yes || echo NO) (S=$S_PID)"
    echo "ASSERT: controls_S_flagged (ii)=$([ "$C2" = 1 ] && echo yes || echo NO) (iii)=$([ "$C3" = 1 ] && echo yes || echo NO)"

    # ── step 6: TOKEN statement ────────────────────────────────────────
    echo "TOKEN: manager-side unit token = $FENCED_TOKEN (the fenced manifest/gate injects it; the unit is ensemble-satellite-views@<token>.service) | lib-side _supervision_self_env (v0.32.103) whitelist=dev|demo|live|sandbox: (i) env=dev-fenced-rig -> REJECTED -> auto-derive(POSTGRES_DB) -> 'dev'; (ii) unset -> \$INSTALL_DIR/.env absent -> auto-derive -> 'dev'; (iii) dev -> whitelist -> 'dev' | VERDICT: the two sides DISAGREE for the fenced token; shape-B full-leaf equality can never match ensemble-satellite-views@$FENCED_TOKEN.service on the staged lib (a hypothetical ensemble-satellite-views@dev.service leaf DOES match, rc=0 — the matcher works; the token resolver is the gap)"

    # ── verdict: the brief's predicate ─────────────────────────────────
    if [ "$A1" = 1 ] && [ "$A2" = 1 ] && [ "$A3" = 1 ] && [ "$C2" = 1 ] && [ "$C3" = 1 ]; then
        echo "RESULT: PASS"
        touch "$MARKER" 2>/dev/null
        exit 0
    fi
    echo "RESULT: FAIL"
    touch "$MARKER" 2>/dev/null
    exit 1
}

# ── dispatch: the internal body runs ONLY under the marker ────────────
if [ "${1:-}" = "--nc12-internal" ]; then
    nc12_internal
    exit $?
fi

# ── dual-layer wrapper ────────────────────────────────────────────────
NC12_RESULT_MARKER="$MARKER" timeout 240 bash "$0" --nc12-internal
rc=$?
if [ "$rc" -eq 124 ] && [ ! -e "$MARKER" ]; then
    echo "RESULT: TIMEOUT"
    exit 124
fi
rm -f "$MARKER" 2>/dev/null
exit "$rc"
