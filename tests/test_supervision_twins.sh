#!/bin/bash
# ============================================================================
# tests/test_supervision_twins.sh — TWINS-AGREE DRIFT GUARD
# (supervision-detection commission P5, mission matrix items 10 + 12)
# ============================================================================
# The classification ladder + the declared×verified outcome map are
# implemented TWICE — the shell twin (scripts/upgrade/lib.sh
# supervision_classify / supervision_map_outcome, pipeline-side) and the
# python twin (daemon/tools/upgrade_journal.py supervision_detect /
# supervision_outcome, daemon-side). The ~6-line cgroup-leaf parse is
# DELIBERATELY duplicated (cross-language seam — do not "DRY" them). This
# suite fails if EITHER twin drifts:
#
#   A. outcome map — all 19 cells: outcome AND reason STRING byte-identical
#      across supervision_map_outcome (bash) and supervision_outcome
#      (python), plus the DUAL_FIGHT/unknown arms.
#   B. classification ladder — env-matrix cells × synthetic leaves: the
#      shell classifier (with owned-pid/cgroup stubs feeding the SAME
#      synthetic leaf the python leaf-table sees) agrees with
#      _supervision_classify_leaf + the env ladder on (state, unit, mode).
#   C. cgroup-leaf parse — the twins-pinned ~6-line /proc parse: every
#      READABLE pid on this host yields the SAME leaf from both twins'
#      parsers (real-shape drift guard; the shell parse reads
#      /proc/<pid>/cgroup directly, the python parse via Path.read_text),
#      plus a synthetic v1/v2 line matrix driven through the shell parse
#      grammar vs the python parse on the same raw lines.
#
# Run:
#   bash tests/test_supervision_twins.sh
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPGRADE_DIR="$REPO_ROOT/scripts/upgrade"

PASS=0
FAIL=0
FAILED_TESTS=""
_pass() { PASS=$((PASS + 1)); }
_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  ✗ $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass "$name"; else _fail "$name" "$expected" "$actual"; fi
}
section() { printf '\n== %s ==\n' "$1"; }

HOST_HAS_SYSTEMD=0
[ "$(uname -s)" = "Linux" ] && [ -d /run/systemd/system ] && HOST_HAS_SYSTEMD=1

WORK="$(mktemp -d -t suptwins.XXXXXX)"

# the python twin, loaded the same isolated way the exemplar uses — a tiny
# runner script that prints one CSV line per request on stdin rows
# "declared|verified|unit"
PY_RUNNER="$WORK/outcome_runner.py"
cat > "$PY_RUNNER" <<'PYEOF'
import sys
sys.path.insert(0, "")
import importlib.machinery, importlib.util, types
from pathlib import Path
REPO = Path(sys.argv[1])
m = types.ModuleType("daemon"); m.__path__ = ["daemon"]
c = types.ModuleType("daemon.constants"); c.is_reserved_source = lambda x: False
sys.modules["daemon"] = m; sys.modules["daemon.constants"] = c
loader = importlib.machinery.SourceFileLoader(
    "uj_twins", str(REPO / "daemon" / "tools" / "upgrade_journal.py"))
spec = importlib.util.spec_from_loader("uj_twins", loader)
uj = importlib.util.module_from_spec(spec); sys.modules["uj_twins"] = uj
loader.exec_module(uj)
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    declared, verified, unit = (line.split("|") + ["", ""])[:3]
    o = uj.supervision_outcome(declared, verified, unit)
    print(f"{declared}|{verified}|{unit}|{o.outcome}|{o.reason}")
PYEOF

# shell twin: source lib.sh quietly; print the same CSV shape
sh_outcome() { # <declared|verified|unit>
    printf '%s' "$1" | {
        IFS='|' read -r d v u
        out="$(INSTALL_DIR="$WORK" bash -c '
            . "$1" >/dev/null 2>&1
            supervision_map_outcome "$2" "$3" "$4"
        ' _ "$UPGRADE_DIR/lib.sh" "$d" "$v" "$u")"
        printf '%s|%s|%s|%s\n' "$d" "$v" "$u" "${out%%|*}"
        printf 'REASON:%s\n' "${out#*|}"
    }
}

# ===========================================================================
section "A — outcome map: 24 cells, outcome AND reason byte-identical"

CELLS='
script|SCRIPT_NOHUP|
script|UNIT_MANAGED|
script|SCOPE_SURVIVOR|
unit|UNIT_MANAGED|ensemble-tw.service
unit|UNIT_MANAGED|
unit|SCRIPT_NOHUP|
unit|SCOPE_SURVIVOR|
auto|SCRIPT_NOHUP|
auto|UNIT_MANAGED|ensemble-tw2.service
auto|SCOPE_SURVIVOR|
script|DUAL_FIGHT|
unit|DUAL_FIGHT|ensemble-tw3.service
auto|DUAL_FIGHT|
|SCRIPT_NOHUP|
script|GARBAGE_STATE|
unit|GARBAGE_STATE|
auto|GARBAGE_STATE|
SCRIPT|weird_state|
Unit|UNIT_MANAGED|ensemble-tw4.service
launchd|LAUNCHD_MANAGED|com.ensemble.prod
launchd|LAUNCHD_MANAGED|
script|LAUNCHD_MANAGED|
unit|LAUNCHD_MANAGED|
auto|LAUNCHD_MANAGED|
'
PY_LINES="$(printf '%s\n' "$CELLS" | grep -v '^$' | python3 "$PY_RUNNER" "$REPO_ROOT")"

N=0
while IFS= read -r cell; do
    [ -n "$cell" ] || continue
    N=$((N + 1))
    # line-anchored: an empty-declared cell's pattern would otherwise
    # substring-collide with the same-verified named cells
    py_line="$(printf '%s\n' "$PY_LINES" | grep "^$cell|")"
    sh_blk="$(sh_outcome "$cell")"
    sh_line="$(printf '%s\n' "$sh_blk" | head -1)"
    sh_reason="$(printf '%s\n' "$sh_blk" | sed -n 's/^REASON://p')"
    py_reason="${py_line#*|*|*|}"; py_reason="${py_line##*|}"
    py_out="$(printf '%s' "$py_line" | awk -F'|' '{print $(NF-1)}')"
    sh_out="$(printf '%s' "$sh_line" | awk -F'|' '{print $(NF)}')"
    assert_eq "A cell $N [$cell] outcome" "$py_out" "$sh_out"
    assert_eq "A cell $N [$cell] reason byte-identical" "$py_reason" "$sh_reason"
done <<EOF
$CELLS
EOF

# ===========================================================================
section "B — classification ladder agreement (env matrix × synthetic leaves)"

if [ "$HOST_HAS_SYSTEMD" = "1" ]; then
    # python leaf-table expectations for the same synthetic leaves
    py_leaf() { # <leaf> → "state|unit"
        python3 "$WORK/leaf_runner.py" "$1"
    }
    cat > "$WORK/leaf_runner.py" <<'PYEOF'
import importlib.machinery, importlib.util, types, sys
from pathlib import Path
REPO = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/nonexistent")
m = types.ModuleType("daemon"); m.__path__ = ["daemon"]
c = types.ModuleType("daemon.constants"); c.is_reserved_source = lambda x: False
sys.modules["daemon"] = m; sys.modules["daemon.constants"] = c
loader = importlib.machinery.SourceFileLoader(
    "uj_twins2", str(Path(sys.argv[2]) / "daemon" / "tools" / "upgrade_journal.py"))
spec = importlib.util.spec_from_loader("uj_twins2", loader)
uj = importlib.util.module_from_spec(spec); sys.modules["uj_twins2"] = uj
loader.exec_module(uj)
state, unit = uj._supervision_classify_leaf(sys.argv[1])
mode = "unit" if state == "UNIT_MANAGED" else "script"
print(f"{state}|{unit}|{mode}")
PYEOF

    LB_MATRIX='
ensemble-live.service
ensemble-upgrade-r-abc.scope
session-1.scope
init.scope
user.slice
user-1000.slice
machine.slice
foo-machine.slice
unknown-leaf-shape
'
    while IFS= read -r leaf; do
        [ -n "$leaf" ] || continue
        want="$(python3 "$WORK/leaf_runner.py" "$leaf" "$REPO_ROOT")"
        want_state="$(printf '%s' "$want" | cut -d'|' -f1)"
        want_unit="$(printf '%s' "$want" | cut -d'|' -f2)"
        want_mode="$(printf '%s' "$want" | cut -d'|' -f3)"
        # shell classifier with the synthetic leaf stubbed at the same
        # seam the classify suite uses
        got="$(
            INSTALL_DIR="$WORK" ENSEMBLE_SUPERVISION=auto bash -c '
                # hermetic (env-poison lesson 3, 2026-09-30): runners inside
                # the live daemon inherit ambient ENSEMBLE_RESTART_UNIT,
                # which the classifier tail §3-override would consume and
                # desync this agreement pin — scrub it like every other
                # supervision harness does.
                unset ENSEMBLE_RESTART_UNIT
                . "$1" >/dev/null 2>&1
                _supervision_owned_pids() { printf "%s\n" 424242; }
                _supervision_pid_cgroup_leaf() { printf "%s\n" "$SUP_TWINS_LEAF"; return 0; }
                export SUP_TWINS_LEAF="'"$leaf"'"
                supervision_classify >/dev/null 2>&1
                printf "%s|%s|%s\n" "${SUPERVISION_MODE:-}" "${SUPERVISION_STATE:-}" "${SUPERVISION_UNIT:-}"
            ' _ "$UPGRADE_DIR/lib.sh"
        )"
        got_mode="$(printf '%s' "$got" | cut -d'|' -f1)"
        got_state="$(printf '%s' "$got" | cut -d'|' -f2)"
        got_unit="$(printf '%s' "$got" | cut -d'|' -f3)"
        assert_eq "B leaf [$leaf] state" "$want_state" "$got_state"
        assert_eq "B leaf [$leaf] unit" "$want_unit" "$got_unit"
        assert_eq "B leaf [$leaf] mode" "$want_mode" "$got_mode"
    done <<EOF
$LB_MATRIX
EOF

    # env-ladder top agreement (deterministic, no /proc): the resolved
    # (state, unit) for explicit/opt-out/garbage must match the python
    # env-seam detector cell-for-cell
    env_cell() { # <ENSEMBLE_SUPERVISION=value> <extra python env k=v>
        local sup="$1" extra="$2"
        local py sh
        py="$(python3 - "$REPO_ROOT" "$sup" "$extra" <<'PYEOF'
import importlib.machinery, importlib.util, types, sys
from pathlib import Path
m = types.ModuleType("daemon"); m.__path__ = ["daemon"]
c = types.ModuleType("daemon.constants"); c.is_reserved_source = lambda x: False
sys.modules["daemon"] = m; sys.modules["daemon.constants"] = c
loader = importlib.machinery.SourceFileLoader(
    "uj_twins3", str(Path(sys.argv[1]) / "daemon" / "tools" / "upgrade_journal.py"))
spec = importlib.util.spec_from_loader("uj_twins3", loader)
uj = importlib.util.module_from_spec(spec); sys.modules["uj_twins3"] = uj
loader.exec_module(uj)
env = {}
if sys.argv[2] != "-":
    env["ENSEMBLE_SUPERVISION"] = sys.argv[2]
if sys.argv[3] != "-":
    k, _, v = sys.argv[3].partition("=")
    env[k] = v
det = uj._supervision_detect_real(env)
print(f"{det.state}|{det.unit}|{det.mode}")
PYEOF
)"
        sh="$(INSTALL_DIR="$WORK" bash -c '
            . "$1" >/dev/null 2>&1
            _supervision_owned_pids() { return 0; }
            _supervision_pid_cgroup_leaf() { return 1; }
            [ "$2" = "-" ] || export "$2"
            [ -z "${3:-}" ] || [ "$3" = "-" ] || export "$3"
            supervision_classify >/dev/null 2>&1
            printf "%s|%s|%s\n" "${SUPERVISION_STATE:-}" "${SUPERVISION_UNIT:-}" "${SUPERVISION_MODE:-}"
        ' _ "$UPGRADE_DIR/lib.sh" "ENSEMBLE_SUPERVISION=${sup}" "${extra:+$extra}")"
        assert_eq "B env [$sup ${extra:-}] twins agree" "$py" "$sh"
    }
    env_cell unit 'ENSEMBLE_RESTART_UNIT=ensemble-agree.service'
    env_cell script -
    env_cell 0 -
    env_cell false -
    env_cell no -
    env_cell off -
    env_cell garbage -
else
    _skip() { :; }
    printf 'SKIP: B ladder agreement — FENCE: no /run/systemd/system on this host\n' >&2
fi

# ===========================================================================
section "B2 — C4 satellite carve-out twins (shared fixture corpus)"

# The C4 carve predicate is realised TWICE: the shell twin (lib.sh
# _supervision_satellite_carve — the GATE) and the python twin
# (daemon/tools/upgrade_journal.py _supervision_classify_satellite — the
# advisory mirror). Both are driven over ONE fixture corpus of unit dirs;
# verdict AND reason must be byte-identical cell-for-cell.
#   verdict vocabulary: satellite = carved out of the owned set (shell rc 0)
#                       unknown   = NOT carved — stays owned (shell rc 1)
#   reason  vocabulary: the shell _SAT_REASON tokens.
# No guard rows (the ExecStart / .wants anchors are CUT — adjudication §6.4).
#
# Row format (pipe-separated):
#   case | leaf | target (u:<name>=SUPERVISION_UNIT, r:<name>=ENSEMBLE_RESTART_
#   UNIT, - = none) | core (comma-separated core leaves or -) | unit dirs
#   (comma-separated; FIRST = highest precedence; - = none) | leaves override
#   (- = default set, SPACE = a whitespace-only override) | nonlinux (0|1) |
#   selfenv (ENSEMBLE_SELF_ENV value for shape B, or - = unset; harness
#   unsets POSTGRES_DB and points INSTALL_DIR at a nonexistent fixture so
#   auto-derive has no signal)
#
# SHAPE B (extension 2026-12-19, devops 992dc578): the user-bus transient
# satellite `ensemble-satellite-views@<self-env>.service` — anchored full
# leaf equality against the resolved self-env; no unit file, no PartOf=.
# selfenv may also be DOTENV:<fixture-dir> — INSTALL_DIR points at that
# fixture (its .env carries the marker; S2 quote rows).
#
# W3 (2026-12-19 review): the EFFECTIVE drop-in dir set is parsed under the
# same strict rule — `<unit>.d`, every dash-truncation (`a-b-.service.d`,
# `a-.service.d`) and the type-level `service.d`; same-basename collisions:
# unit-dir precedence OUTER, dir specificity INNER (first wins).

SATROOT="$WORK/sat"
mkdir -p "$SATROOT"

# _sat_unit <dir> <unitname> <partof-tokens or ''> — clean-shape base unit.
_sat_unit() {
    mkdir -p "$1"
    {
        printf '[Unit]\n'
        printf 'Description=satellite twins fixture\n'
        [ -n "$3" ] && printf 'PartOf=%s\n' "$3"
        printf '[Service]\n'
        printf 'Type=simple\n'
        printf 'ExecStart=/bin/true\n'
        printf '[Install]\n'
        printf 'WantedBy=multi-user.target\n'
    } > "$1/$2"
}

# base fixtures
_sat_unit "$SATROOT/d_qual" ensemble-views.service "ensemble-main.service"
_sat_unit "$SATROOT/d_multi" ensemble-views.service "ensemble-other.service ensemble-main.service"
_sat_unit "$SATROOT/d_other" ensemble-views.service "ensemble-other.service"
_sat_unit "$SATROOT/d_nopartof" ensemble-views.service ""
mkdir -p "$SATROOT/d_missing"   # empty dir: the unit file is absent

mkdir -p "$SATROOT/d_masked"
ln -s /dev/null "$SATROOT/d_masked/ensemble-views.service"

mkdir -p "$SATROOT/d_mask_prec_a"
ln -s /dev/null "$SATROOT/d_mask_prec_a/ensemble-views.service"
_sat_unit "$SATROOT/d_mask_prec_b" ensemble-views.service "ensemble-main.service"

mkdir -p "$SATROOT/d_alias"
_sat_unit "$SATROOT/d_alias" ensemble-other.service "ensemble-main.service"
ln -s ensemble-other.service "$SATROOT/d_alias/ensemble-views.service"

_sat_unit "$SATROOT/d_dropin_partof" ensemble-views.service ""
mkdir -p "$SATROOT/d_dropin_partof/ensemble-views.service.d"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$SATROOT/d_dropin_partof/ensemble-views.service.d/10-p.conf"

_sat_unit "$SATROOT/d_dropin_after" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_dropin_after/ensemble-views.service.d"
printf '[Unit]\nAfter=other.service\n' > "$SATROOT/d_dropin_after/ensemble-views.service.d/10-a.conf"

_sat_unit "$SATROOT/d_dropin_exec" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_dropin_exec/ensemble-views.service.d"
printf '[Service]\nExecStart=/bin/false\n' > "$SATROOT/d_dropin_exec/ensemble-views.service.d/10-e.conf"

_sat_unit "$SATROOT/d_dropin_benign" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_dropin_benign/ensemble-views.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_dropin_benign/ensemble-views.service.d/10-b.conf"

mkdir -p "$SATROOT/d_quoted"
printf '[Unit]\nPartOf="ensemble-main.service"\n[Service]\nType=simple\n' > "$SATROOT/d_quoted/ensemble-views.service"

mkdir -p "$SATROOT/d_cont"
printf '[Unit]\nPartOf=ensemble-main.service \\\nWants=x.service\n[Service]\nType=simple\n' > "$SATROOT/d_cont/ensemble-views.service"

mkdir -p "$SATROOT/d_noeq"
printf '[Unit]\nDescription=bad\nnonsense-line\n' > "$SATROOT/d_noeq/ensemble-views.service"

mkdir -p "$SATROOT/d_dirunit/ensemble-views.service"   # unit path is a directory ⇒ unreadable

_sat_unit "$SATROOT/d_unreadable" ensemble-views.service "ensemble-main.service"
chmod 000 "$SATROOT/d_unreadable/ensemble-views.service"

# drop-in merge-order fixtures (systemd.unit(5)): same basename in two dirs
# resolves to the HIGHEST-precedence dir (first wins); different basenames
# apply in lexicographic order regardless of dir; every read drop-in carrying
# a relationship key refuses the unit.
_sat_unit "$SATROOT/d_mo_bad_a" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_bad_a/ensemble-views.service.d"
printf '[Unit]\nAfter=other.service\n' > "$SATROOT/d_mo_bad_a/ensemble-views.service.d/10-x.conf"
_sat_unit "$SATROOT/d_mo_bad_b" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_bad_b/ensemble-views.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_mo_bad_b/ensemble-views.service.d/10-x.conf"

_sat_unit "$SATROOT/d_mo_good_a" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_good_a/ensemble-views.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_mo_good_a/ensemble-views.service.d/10-x.conf"
_sat_unit "$SATROOT/d_mo_good_b" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_good_b/ensemble-views.service.d"
printf '[Unit]\nAfter=other.service\n' > "$SATROOT/d_mo_good_b/ensemble-views.service.d/10-x.conf"

_sat_unit "$SATROOT/d_mo_lex" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_lex/ensemble-views.service.d"
printf '[Service]\nEnvironment=A=1\n' > "$SATROOT/d_mo_lex/ensemble-views.service.d/10-a.conf"
printf '[Unit]\nAfter=other.service\n' > "$SATROOT/d_mo_lex/ensemble-views.service.d/20-b.conf"

_sat_unit "$SATROOT/d_mo_across_a" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_across_a/ensemble-views.service.d"
printf '[Service]\nEnvironment=A=1\n' > "$SATROOT/d_mo_across_a/ensemble-views.service.d/10-a.conf"
mkdir -p "$SATROOT/d_mo_across_b/ensemble-views.service.d"
printf '[Unit]\nAfter=other.service\n' > "$SATROOT/d_mo_across_b/ensemble-views.service.d/30-c.conf"

_sat_unit "$SATROOT/d_mo_altdir" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_altdir/ensemble-.service.d"
printf '[Service]\nEnvironment=A=1\n' > "$SATROOT/d_mo_altdir/ensemble-.service.d/10-c.conf"

_sat_unit "$SATROOT/d_mo_noconf" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_mo_noconf/ensemble-views.service.d"
printf 'not a drop-in\n' > "$SATROOT/d_mo_noconf/ensemble-views.service.d/README"

# W3: type-level / dash-truncated drop-in dirs ARE part of the effective config
_sat_unit "$SATROOT/d_svc_ok" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_svc_ok/service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_svc_ok/service.d/10-svc.conf"
_sat_unit "$SATROOT/d_svc_partof" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_svc_partof/service.d"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$SATROOT/d_svc_partof/service.d/10-p.conf"
_sat_unit "$SATROOT/d_svc_after" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_svc_after/service.d"
printf '[Unit]\nAfter=x.service\n' > "$SATROOT/d_svc_after/service.d/10-a.conf"
_sat_unit "$SATROOT/d_trunc_partof" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_trunc_partof/ensemble-.service.d"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$SATROOT/d_trunc_partof/ensemble-.service.d/10-p.conf"
_sat_unit "$SATROOT/d_spec_beats_type" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_spec_beats_type/ensemble-views.service.d" "$SATROOT/d_spec_beats_type/service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_spec_beats_type/ensemble-views.service.d/10-x.conf"
printf '[Unit]\nAfter=x.service\n' > "$SATROOT/d_spec_beats_type/service.d/10-x.conf"
_sat_unit "$SATROOT/d_type_loses_rev" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_type_loses_rev/ensemble-views.service.d" "$SATROOT/d_type_loses_rev/service.d"
printf '[Unit]\nAfter=x.service\n' > "$SATROOT/d_type_loses_rev/ensemble-views.service.d/10-x.conf"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_type_loses_rev/service.d/10-x.conf"
_sat_unit "$SATROOT/d_etc_type_a" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_etc_type_a/service.d"
printf '[Unit]\nAfter=x.service\n' > "$SATROOT/d_etc_type_a/service.d/10-x.conf"
_sat_unit "$SATROOT/d_run_spec_b" ensemble-views.service "ensemble-main.service"
mkdir -p "$SATROOT/d_run_spec_b/ensemble-views.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_run_spec_b/ensemble-views.service.d/10-x.conf"
_sat_unit "$SATROOT/d_dropin_file" ensemble-views.service "ensemble-main.service"
printf 'not a directory\n' > "$SATROOT/d_dropin_file/ensemble-views.service.d"
_sat_unit "$SATROOT/d_dash3_partof" ens-a-b.service "ensemble-main.service"
mkdir -p "$SATROOT/d_dash3_partof/ens-a-.service.d" "$SATROOT/d_dash3_partof/ens-.service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_dash3_partof/ens-.service.d/10-svc.conf"
printf '[Unit]\nPartOf=ensemble-main.service\n' > "$SATROOT/d_dash3_partof/ens-a-.service.d/10-p.conf"
_sat_unit "$SATROOT/d_dash3_ok" ens-a-b.service "ensemble-main.service"
mkdir -p "$SATROOT/d_dash3_ok/ens-a-.service.d" "$SATROOT/d_dash3_ok/ens-.service.d" "$SATROOT/d_dash3_ok/service.d"
printf '[Service]\nEnvironment=X=1\n' > "$SATROOT/d_dash3_ok/ens-a-.service.d/10-svc.conf"
printf '[Service]\nEnvironment=Y=1\n' > "$SATROOT/d_dash3_ok/ens-.service.d/10-svc2.conf"
printf '[Service]\nEnvironment=Z=1\n' > "$SATROOT/d_dash3_ok/service.d/10-svc3.conf"
# Obs-1: `PartOf=` EMPTY RESET fixtures (systemd: an empty assignment resets
# a list setting — a set-then-reset base file has an effective EMPTY PartOf)
mkdir -p "$SATROOT/d_po_reset" "$SATROOT/d_po_emptyset" "$SATROOT/d_po_srs" "$SATROOT/d_po_sset_reset"
printf '[Unit]\nDescription=po\nPartOf=ensemble-main.service\nPartOf=\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$SATROOT/d_po_reset/ensemble-views.service"
printf '[Unit]\nDescription=po\nPartOf=\nPartOf=ensemble-main.service\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$SATROOT/d_po_emptyset/ensemble-views.service"
printf '[Unit]\nDescription=po\nPartOf=ensemble-main.service\nPartOf=\nPartOf=ensemble-main.service\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$SATROOT/d_po_srs/ensemble-views.service"
printf '[Unit]\nDescription=po\nPartOf=ensemble-main.service\nPartOf=ensemble-other.service\nPartOf=\n[Service]\nType=simple\nExecStart=/bin/true\n' > "$SATROOT/d_po_sset_reset/ensemble-views.service"
# S2: .env marker fixtures (quote forms)
mkdir -p "$SATROOT/d_env_bal" "$SATROOT/d_env_mal" "$SATROOT/d_env_exp"
printf 'ENSEMBLE_SELF_ENV="live"\n' > "$SATROOT/d_env_bal/.env"
printf 'ENSEMBLE_SELF_ENV="live\n' > "$SATROOT/d_env_mal/.env"
printf "export ENSEMBLE_SELF_ENV = 'dev'\n" > "$SATROOT/d_env_exp/.env"
_sat_unit "$SATROOT/d_peer" ensemble-peer.service "ensemble-main.service"
_sat_unit "$SATROOT/d_sat" 'ensemble-satellite-views@live.service' "ensemble-main.service"
_sat_unit "$SATROOT/d_sat_nopartof" 'ensemble-satellite-views@live.service' ""

# non-Linux uname stub for the PATH-injected shell cell
SAT_UNAME_BIN="$WORK/nonlinux-bin"
mkdir -p "$SAT_UNAME_BIN"
SAT_REAL_UNAME="$(command -v uname)"
cat > "$SAT_UNAME_BIN/uname" <<STUB
#!/bin/bash
case "\$1" in
    -s) echo "Darwin" ;;
    *) "$SAT_REAL_UNAME" "\$@" ;;
esac
STUB
chmod +x "$SAT_UNAME_BIN/uname"

# python side over the same rows (batch, one interpreter)
cat > "$WORK/sat_runner.py" <<'PYEOF'
import sys
import importlib.machinery, importlib.util, types
from pathlib import Path
REPO = Path(sys.argv[1])
m = types.ModuleType("daemon"); m.__path__ = ["daemon"]
c = types.ModuleType("daemon.constants"); c.is_reserved_source = lambda x: False
sys.modules["daemon"] = m; sys.modules["daemon.constants"] = c
loader = importlib.machinery.SourceFileLoader(
    "uj_twins_sat", str(REPO / "daemon" / "tools" / "upgrade_journal.py"))
spec = importlib.util.spec_from_loader("uj_twins_sat", loader)
uj = importlib.util.module_from_spec(spec); sys.modules["uj_twins_sat"] = uj
loader.exec_module(uj)
import os as _os
_SATROOT = _os.environ.get("SATROOT", "")
for raw in sys.stdin:
    raw = raw.rstrip("\n")
    if not raw:
        continue
    parts = (raw.split("|") + [""] * 8)[:8]
    case, leaf, target, core, dirs, leaves, nonlinux, selfenv = parts
    env = {}
    if selfenv and selfenv != "-":
        if selfenv.startswith("DOTENV:"):
            env["INSTALL_DIR"] = _os.path.join(_SATROOT, selfenv[len("DOTENV:"):])
        else:
            env["ENSEMBLE_SELF_ENV"] = selfenv
    if dirs and dirs != "-":
        dl = dirs.split(",")
        env["ENSEMBLE_SUPERVISION_UNIT_DIRS"] = " ".join(dl)
        env["SUPERVISION_UNIT_DIR"] = dl[0]
    if leaves and leaves != "-":
        env["ENSEMBLE_SUPERVISION_SATELLITE_LEAVES"] = " " if leaves == "SPACE" else leaves
    if target.startswith("u:"):
        env["SUPERVISION_UNIT"] = target[2:]
    elif target.startswith("r:"):
        env["ENSEMBLE_RESTART_UNIT"] = target[2:]
    core_arg = [] if core in ("", "-") else core.split(",")
    v, r = uj._supervision_classify_satellite(
        leaf, core_leaves=core_arg, env=env, is_linux=(nonlinux != "1"))
    print(f"{case}|{v}|{r}")
PYEOF

# shell side for one row: the REAL carve predicate (leaf read stubbed at the
# same seam the classify suite uses), verdict mapped rc 0=satellite / else
# unknown, reason = _SAT_REASON.
sh_sat() { # <leaf> <target> <core-sh> <dirs_csv> <leaves> <nonlinux> <selfenv>
    SAT_LEAF="$1" SAT_TARGET="$2" SAT_CORE="$3" SAT_DIRS="$4" SAT_LEAVES="$5" \
    SAT_NONLINUX="$6" SAT_SELFENV="$7" SAT_NOINSTALL="$SATROOT/no-install" SATROOT="$SATROOT" \
    SAT_UNAME_BIN="$SAT_UNAME_BIN" \
    bash -c '
        unset SUPERVISION_UNIT ENSEMBLE_RESTART_UNIT ENSEMBLE_SUPERVISION_SATELLITE_LEAVES \
              ENSEMBLE_SUPERVISION_UNIT_DIRS SUPERVISION_UNIT_DIR \
              ENSEMBLE_SELF_ENV POSTGRES_DB
        export INSTALL_DIR="$SAT_NOINSTALL"
        case "$SAT_SELFENV" in
            DOTENV:*) export INSTALL_DIR="$SATROOT/${SAT_SELFENV#DOTENV:}" ;;
        esac
        . "$1" >/dev/null 2>&1
        _supervision_pid_cgroup_leaf() { printf "%s\n" "$SAT_LEAF"; return 0; }
        case "$SAT_SELFENV" in ""|-|DOTENV:*) : ;; *) export ENSEMBLE_SELF_ENV="$SAT_SELFENV" ;; esac
        case "$SAT_DIRS" in ""|-) : ;; *) export ENSEMBLE_SUPERVISION_UNIT_DIRS="${SAT_DIRS//,/ }" ;; esac
        case "$SAT_LEAVES" in
            ""|-) : ;;
            SPACE) export ENSEMBLE_SUPERVISION_SATELLITE_LEAVES=" " ;;
            *) export ENSEMBLE_SUPERVISION_SATELLITE_LEAVES="$SAT_LEAVES" ;;
        esac
        case "$SAT_TARGET" in
            u:*) export SUPERVISION_UNIT="${SAT_TARGET#u:}" ;;
            r:*) export ENSEMBLE_RESTART_UNIT="${SAT_TARGET#r:}" ;;
        esac
        _SAT_CACHE=""
        if [ "$SAT_NONLINUX" = "1" ]; then
            PATH="$SAT_UNAME_BIN:$PATH" _supervision_satellite_carve 424242 "$SAT_CORE"
        else
            _supervision_satellite_carve 424242 "$SAT_CORE"
        fi
        rc=$?
        if [ "$rc" = 0 ]; then v=satellite; else v=unknown; fi
        printf "%s|%s\n" "$v" "${_SAT_REASON:-}"
    ' _ "$UPGRADE_DIR/lib.sh" 2>/dev/null
}

SAT_ROWS="
explicit-qualified|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_qual|-|0|-
auto-qualified|ensemble-views.service|-|ensemble-main.service|$SATROOT/d_qual|-|0|-
restart-unit-target|ensemble-views.service|r:ensemble-main.service|-|$SATROOT/d_qual|-|0|-
auto-multi-partof|ensemble-views.service|-|ensemble-main.service|$SATROOT/d_multi|-|0|-
explicit-target-mismatch|ensemble-views.service|u:ensemble-other.service|-|$SATROOT/d_qual|-|0|-
explicit-other-target-qualified|ensemble-views.service|u:ensemble-other.service|-|$SATROOT/d_other|-|0|-
auto-no-core-partof|ensemble-views.service|-|ensemble-main.service|$SATROOT/d_other|-|0|-
auto-no-partof|ensemble-views.service|-|ensemble-main.service|$SATROOT/d_nopartof|-|0|-
leaf-not-satellite|ensemble-peer.service|u:ensemble-main.service|-|$SATROOT/d_peer|-|0|-
unit-missing|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_missing|-|0|-
unit-masked|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_masked|-|0|-
masked-higher-precedence-wins|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mask_prec_a,$SATROOT/d_mask_prec_b|-|0|-
exotic-alias|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_alias|-|0|-
partof-in-dropin|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_dropin_partof|-|0|-
dropin-relationship-key-after|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_dropin_after|-|0|-
dropin-relationship-key-execstart|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_dropin_exec|-|0|-
benign-dropin-qualified|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_dropin_benign|-|0|-
quoted-partof-unparsable|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_quoted|-|0|-
continuation-line-unparsable|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_cont|-|0|-
line-without-eq-unparsable|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_noeq|-|0|-
non-regular-unit-unreadable|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_dirunit|-|0|-
dropin-same-name-higher-precedence-bad|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mo_bad_a,$SATROOT/d_mo_bad_b|-|0|-
dropin-same-name-higher-precedence-good|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mo_good_a,$SATROOT/d_mo_good_b|-|0|-
dropin-lex-order-both-read|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mo_lex|-|0|-
dropin-across-dirs-merged|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mo_across_a,$SATROOT/d_mo_across_b|-|0|-
trunc-d-service-only-qualified|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mo_altdir|-|0|-
dropin-non-conf-ignored|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_mo_noconf|-|0|-
userbus-unresolved-env|ensemble-satellite-views@live.service|u:ensemble-main.service|-|$SATROOT/d_sat|-|0|-
shapeA-override-of-usernamed-leaf|ensemble-satellite-views@live.service|u:ensemble-main.service|-|$SATROOT/d_sat|ensemble-views.service ensemble-satellite-*@*.service|0|-
override-without-partof|ensemble-satellite-views@live.service|-|ensemble-main.service|$SATROOT/d_sat_nopartof|ensemble-views.service ensemble-satellite-*@*.service|0|-
non-linux-noop|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_qual|-|1|-
no-core-leaves|ensemble-views.service|-|-|$SATROOT/d_qual|-|0|-
no-satellite-leaves|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_qual|SPACE|0|-
leaf-empty||u:ensemble-main.service|-|$SATROOT/d_qual|-|0|-
userbus-resolved-env|ensemble-satellite-views@dev.service|-|-|-|-|0|dev
userbus-other-env|ensemble-satellite-views@live.service|-|-|-|-|0|dev
userbus-opt-out|ensemble-satellite-views@dev.service|-|-|-|-|0|off
userbus-garbage-no-signal|ensemble-satellite-views@dev.service|-|-|-|-|0|bogus
userbus-user-manager-leaf|user@1000.service|-|-|-|-|0|dev
userbus-portal-leaf|xdg-desktop-portal.service|-|-|-|-|0|dev
userbus-prefix-variant|xensemble-satellite-views@dev.service|-|-|-|-|0|dev
userbus-suffix-variant|ensemble-satellite-views@dev.service.bak|-|-|-|-|0|dev
userbus-empty-env-name|ensemble-satellite-views@.service|-|-|-|-|0|dev
userbus-other-env-shapeA-override|ensemble-satellite-views@live.service|u:ensemble-main.service|-|$SATROOT/d_sat|ensemble-views.service ensemble-satellite-*@*.service|0|dev
service-d-service-only-qualified|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_svc_ok|-|0|-
service-d-partof-refused|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_svc_partof|-|0|-
service-d-relationship-key-refused|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_svc_after|-|0|-
trunc-d-partof-refused|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_trunc_partof|-|0|-
name-specific-beats-type-same-dir|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_spec_beats_type|-|0|-
type-loses-to-specific-reverse|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_type_loses_rev|-|0|-
etc-type-beats-run-specific|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_etc_type_a,$SATROOT/d_run_spec_b|-|0|-
dropin-path-is-file-exotic|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_dropin_file|-|0|-
dash3-deepest-truncation-partof|ens-a-b.service|u:ensemble-main.service|-|$SATROOT/d_dash3_partof|ens-a-b.service|0|-
dash3-service-only-truncations|ens-a-b.service|u:ensemble-main.service|-|$SATROOT/d_dash3_ok|ens-a-b.service|0|-
dotenv-balanced-quote-live|ensemble-satellite-views@live.service|-|-|-|-|0|DOTENV:d_env_bal
dotenv-malformed-quote-unresolved|ensemble-satellite-views@live.service|-|-|-|-|0|DOTENV:d_env_mal
dotenv-export-form-dev|ensemble-satellite-views@dev.service|-|-|-|-|0|DOTENV:d_env_exp
partof-set-then-reset|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_po_reset|-|0|-
partof-set-then-reset-auto|ensemble-views.service|-|ensemble-main.service|$SATROOT/d_po_reset|-|0|-
partof-empty-then-set|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_po_emptyset|-|0|-
partof-set-reset-set|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_po_srs|-|0|-
partof-two-sets-then-reset|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_po_sset_reset|-|0|-
"
# the unreadable-file row only exists where chmod 000 actually denies the read
if [ "$(id -u)" != "0" ]; then
    SAT_ROWS="$SAT_ROWS
unreadable-unit-file|ensemble-views.service|u:ensemble-main.service|-|$SATROOT/d_unreadable|-|0|-"
fi

PY_SAT_LINES="$(printf '%s\n' "$SAT_ROWS" | grep -v '^$' | SATROOT="$SATROOT" python3 "$WORK/sat_runner.py" "$REPO_ROOT")"

SAT_N=0
SAT_CARVED=0
while IFS='|' read -r scase sleaf starget score sdirs sleaves snonlinux sselfenv; do
    [ -n "$scase" ] || continue
    SAT_N=$((SAT_N + 1))
    if [ -z "$score" ] || [ "$score" = "-" ]; then
        sh_core=""
    else
        sh_core=" ${score//,/ }"
    fi
    sh_out="$(sh_sat "$sleaf" "$starget" "$sh_core" "$sdirs" "$sleaves" "$snonlinux" "$sselfenv")"
    sh_verdict="${sh_out%%|*}"
    sh_reason="${sh_out#*|}"
    py_line="$(printf '%s\n' "$PY_SAT_LINES" | grep "^$scase|")"
    py_verdict="$(printf '%s' "$py_line" | cut -d'|' -f2)"
    py_reason="$(printf '%s' "$py_line" | cut -d'|' -f3)"
    assert_eq "B2 [$scase] verdict (py=satellite/unknown, sh=rc0/rc1)" "$py_verdict" "$sh_verdict"
    assert_eq "B2 [$scase] reason byte-identical" "$py_reason" "$sh_reason"
    [ "$sh_verdict" = "satellite" ] && SAT_CARVED=$((SAT_CARVED + 1))
done <<EOF
$SAT_ROWS
EOF

# S4: root-aware — the chmod-000 row is appended only when the read is
# actually denied; assert the loop consumed EXACTLY the rows present.
SAT_EXPECT="$(printf '%s\n' "$SAT_ROWS" | grep -c '|')"
[ "$SAT_N" = "$SAT_EXPECT" ] && _pass "B2 corpus size ($SAT_N rows = rows present)" || _fail "B2 corpus size mismatch" "$SAT_EXPECT" "$SAT_N"
[ "$SAT_N" -ge 60 ] && _pass "B2 corpus floor ($SAT_N rows)" || _fail "B2 corpus too small" ">=60" "$SAT_N"
[ "$SAT_CARVED" -gt 0 ] && _pass "B2 corpus exercises the carved verdict ($SAT_CARVED rows)" \
    || _fail "B2 corpus has NO carved row (vacuous)"
[ "$SAT_CARVED" -lt "$SAT_N" ] && _pass "B2 corpus exercises refusals ($((SAT_N - SAT_CARVED)) rows)" \
    || _fail "B2 corpus has NO refusal row (vacuous)"

# anchored expected verdicts — the twins agreeing on the WRONG answer is not
# agreement: pin the load-bearing cells against literal expectations.
_sat_line() { printf '%s\n' "$PY_SAT_LINES" | grep "^$1|"; }
assert_eq "B2 expected explicit-qualified" \
    "explicit-qualified|satellite|qualified" "$(_sat_line explicit-qualified)"
assert_eq "B2 expected auto-qualified" \
    "auto-qualified|satellite|qualified" "$(_sat_line auto-qualified)"
assert_eq "B2 expected explicit-target-mismatch" \
    "explicit-target-mismatch|unknown|partof-target-mismatch" "$(_sat_line explicit-target-mismatch)"
assert_eq "B2 expected auto-no-partof" \
    "auto-no-partof|unknown|no-core-partof" "$(_sat_line auto-no-partof)"
assert_eq "B2 expected partof-in-dropin" \
    "partof-in-dropin|unknown|partof-in-dropin" "$(_sat_line partof-in-dropin)"
assert_eq "B2 expected dropin-relationship-key-after" \
    "dropin-relationship-key-after|unknown|dropin-relationship-key" "$(_sat_line dropin-relationship-key-after)"
assert_eq "B2 expected unit-masked" \
    "unit-masked|unknown|unit-masked" "$(_sat_line unit-masked)"
assert_eq "B2 expected unit-missing" \
    "unit-missing|unknown|unit-missing" "$(_sat_line unit-missing)"
assert_eq "B2 expected merge-order (higher precedence benign wins)" \
    "dropin-same-name-higher-precedence-good|satellite|qualified" "$(_sat_line dropin-same-name-higher-precedence-good)"
assert_eq "B2 expected merge-order (higher precedence bad fires)" \
    "dropin-same-name-higher-precedence-bad|unknown|dropin-relationship-key" "$(_sat_line dropin-same-name-higher-precedence-bad)"
assert_eq "B2 expected lex-order both read" \
    "dropin-lex-order-both-read|unknown|dropin-relationship-key" "$(_sat_line dropin-lex-order-both-read)"
assert_eq "B2 expected non-linux no-op" \
    "non-linux-noop|unknown|non-linux" "$(_sat_line non-linux-noop)"
assert_eq "B2 expected userbus resolved-env carved (shape B)" \
    "userbus-resolved-env|satellite|qualified-user-bus" "$(_sat_line userbus-resolved-env)"
assert_eq "B2 expected userbus other-env stays owned" \
    "userbus-other-env|unknown|leaf-not-satellite" "$(_sat_line userbus-other-env)"
assert_eq "B2 expected userbus opt-out fails closed" \
    "userbus-opt-out|unknown|leaf-not-satellite" "$(_sat_line userbus-opt-out)"
assert_eq "B2 expected userbus garbage + no signal fails closed" \
    "userbus-garbage-no-signal|unknown|leaf-not-satellite" "$(_sat_line userbus-garbage-no-signal)"
assert_eq "B2 expected user manager leaf (path component) never matched" \
    "userbus-user-manager-leaf|unknown|leaf-not-satellite" "$(_sat_line userbus-user-manager-leaf)"
assert_eq "B2 expected portal leaf never matched" \
    "userbus-portal-leaf|unknown|leaf-not-satellite" "$(_sat_line userbus-portal-leaf)"
assert_eq "B2 expected prefix variant never matched" \
    "userbus-prefix-variant|unknown|leaf-not-satellite" "$(_sat_line userbus-prefix-variant)"
assert_eq "B2 expected suffix variant never matched" \
    "userbus-suffix-variant|unknown|leaf-not-satellite" "$(_sat_line userbus-suffix-variant)"
assert_eq "B2 expected empty-env unit name never matched" \
    "userbus-empty-env-name|unknown|leaf-not-satellite" "$(_sat_line userbus-empty-env-name)"
assert_eq "B2 expected shape-A override still routes a userbus-named leaf (selfenv mismatch)" \
    "userbus-other-env-shapeA-override|satellite|qualified" "$(_sat_line userbus-other-env-shapeA-override)"
assert_eq "B2 expected unresolved self-env fails closed (shape B not matched)" \
    "userbus-unresolved-env|unknown|leaf-not-satellite" "$(_sat_line userbus-unresolved-env)"
assert_eq "B2 expected shape-A override of a userbus-named leaf (no selfenv)" \
    "shapeA-override-of-usernamed-leaf|satellite|qualified" "$(_sat_line shapeA-override-of-usernamed-leaf)"
# W3 — the effective drop-in dir set is HANDLED (type.d / dash truncations)
assert_eq "B2 expected service.d [Service]-only keeps shape A qualified" \
    "service-d-service-only-qualified|satellite|qualified" "$(_sat_line service-d-service-only-qualified)"
assert_eq "B2 expected service.d PartOf refused" \
    "service-d-partof-refused|unknown|partof-in-dropin" "$(_sat_line service-d-partof-refused)"
assert_eq "B2 expected service.d relationship key refused" \
    "service-d-relationship-key-refused|unknown|dropin-relationship-key" "$(_sat_line service-d-relationship-key-refused)"
assert_eq "B2 expected dash-truncated dir [Service]-only qualified" \
    "trunc-d-service-only-qualified|satellite|qualified" "$(_sat_line trunc-d-service-only-qualified)"
assert_eq "B2 expected dash-truncated dir PartOf refused" \
    "trunc-d-partof-refused|unknown|partof-in-dropin" "$(_sat_line trunc-d-partof-refused)"
assert_eq "B2 expected name-specific beats type.d (same basename, same dir)" \
    "name-specific-beats-type-same-dir|satellite|qualified" "$(_sat_line name-specific-beats-type-same-dir)"
assert_eq "B2 expected type.d loses to name-specific (reverse)" \
    "type-loses-to-specific-reverse|unknown|dropin-relationship-key" "$(_sat_line type-loses-to-specific-reverse)"
assert_eq "B2 expected /etc type.d beats /run name-specific (outer unit-dir key, fail closed)" \
    "etc-type-beats-run-specific|unknown|dropin-relationship-key" "$(_sat_line etc-type-beats-run-specific)"
assert_eq "B2 expected drop-in path that is a FILE ⇒ exotic-dropin-dir" \
    "dropin-path-is-file-exotic|unknown|exotic-dropin-dir" "$(_sat_line dropin-path-is-file-exotic)"
assert_eq "B2 expected deepest dash-truncation PartOf refused (a-b-c → a-.d)" \
    "dash3-deepest-truncation-partof|unknown|partof-in-dropin" "$(_sat_line dash3-deepest-truncation-partof)"
assert_eq "B2 expected all truncations [Service]-only qualified" \
    "dash3-service-only-truncations|satellite|qualified" "$(_sat_line dash3-service-only-truncations)"
# S2 — .env quote forms (both ends required; malformed fails closed)
assert_eq "B2 expected .env balanced quotes ⇒ live carved" \
    "dotenv-balanced-quote-live|satellite|qualified-user-bus" "$(_sat_line dotenv-balanced-quote-live)"
assert_eq "B2 expected .env MALFORMED quote ⇒ unresolved ⇒ not carved" \
    "dotenv-malformed-quote-unresolved|unknown|leaf-not-satellite" "$(_sat_line dotenv-malformed-quote-unresolved)"
assert_eq "B2 expected .env export form ⇒ dev carved" \
    "dotenv-export-form-dev|satellite|qualified-user-bus" "$(_sat_line dotenv-export-form-dev)"
# Obs-1 — `PartOf=` EMPTY RESET is honoured (never admit a reset token)
assert_eq "B2 expected PartOf set-then-RESET ⇒ not a satellite (explicit target)" \
    "partof-set-then-reset|unknown|partof-target-mismatch" "$(_sat_line partof-set-then-reset)"
assert_eq "B2 expected PartOf set-then-RESET ⇒ not a satellite (AUTO)" \
    "partof-set-then-reset-auto|unknown|no-core-partof" "$(_sat_line partof-set-then-reset-auto)"
assert_eq "B2 expected PartOf empty-then-set re-adds ⇒ qualified" \
    "partof-empty-then-set|satellite|qualified" "$(_sat_line partof-empty-then-set)"
assert_eq "B2 expected PartOf set-reset-set re-adds ⇒ qualified" \
    "partof-set-reset-set|satellite|qualified" "$(_sat_line partof-set-reset-set)"
assert_eq "B2 expected two sets then RESET ⇒ not a satellite" \
    "partof-two-sets-then-reset|unknown|partof-target-mismatch" "$(_sat_line partof-two-sets-then-reset)"
assert_eq "B2 expected no-core-leaves short-circuit" \
    "no-core-leaves|unknown|no-core-leaves" "$(_sat_line no-core-leaves)"
assert_eq "B2 expected no-satellite-leaves" \
    "no-satellite-leaves|unknown|no-satellite-leaves" "$(_sat_line no-satellite-leaves)"
assert_eq "B2 expected leaf-empty cgroup-unreadable" \
    "leaf-empty|unknown|cgroup-unreadable" "$(_sat_line leaf-empty)"
assert_eq "B2 expected non-regular-unit-unreadable" \
    "non-regular-unit-unreadable|unknown|unit-unreadable" "$(_sat_line non-regular-unit-unreadable)"
if [ "$(id -u)" != "0" ]; then
    assert_eq "B2 expected unreadable-unit-file" \
        "unreadable-unit-file|unknown|unit-unreadable" "$(_sat_line unreadable-unit-file)"
fi
chmod 644 "$SATROOT/d_unreadable/ensemble-views.service" 2>/dev/null || true

# ===========================================================================
section "C — cgroup-leaf parse twins (the ~6-line duplication)"

# C1. REAL-shape agreement: every readable /proc/<pid>/cgroup on this host
#     yields the same leaf from both twins' parsers.
#     M2 (review cycle 1 fixback — de-flake): the leg used to let each
#     twin's parser do its OWN /proc/<pid>/cgroup read; a pid EXITING
#     between the python and shell reads produced leaf-vs-<none> and
#     counted as DRIFT (observed 1/168). The pid-taking twin functions
#     hardcode /proc and admit no content injection (stubbing them would
#     void the pin), so the same-bytes guarantee is enforced AROUND the
#     leg instead: the file is snapshotted BEFORE, both REAL parsers run,
#     and the file is re-read AFTER — a vanished pid or a changed cgroup
#     mid-leg is SKIP-not-drift (the drift guard must not cry wolf); only
#     a stable-content disagreement between the real parsers counts.
#     Both-parse-empty normalizes to agreement (shell "" and python
#     "<none>" are the same no-leaf verdict on identical bytes).
py_leaf_of_pid() { # <pid>
    python3 - "$REPO_ROOT" "$1" <<'PYEOF'
import importlib.machinery, importlib.util, types, sys
from pathlib import Path
m = types.ModuleType("daemon"); m.__path__ = ["daemon"]
c = types.ModuleType("daemon.constants"); c.is_reserved_source = lambda x: False
sys.modules["daemon"] = m; sys.modules["daemon.constants"] = c
loader = importlib.machinery.SourceFileLoader(
    "uj_twins4", str(Path(sys.argv[1]) / "daemon" / "tools" / "upgrade_journal.py"))
spec = importlib.util.spec_from_loader("uj_twins4", loader)
uj = importlib.util.module_from_spec(spec); sys.modules["uj_twins4"] = uj
loader.exec_module(uj)
leaf = uj._supervision_read_cgroup_leaf(int(sys.argv[2]))
print(leaf if leaf else "<none>")
PYEOF
}
sh_leaf_of_pid() { # <pid> — the shell twin's parse, verbatim from lib.sh
    INSTALL_DIR="$WORK" bash -c '
        . "$1" >/dev/null 2>&1
        _supervision_pid_cgroup_leaf "$2" || true
    ' _ "$UPGRADE_DIR/lib.sh" "$1"
}

AGREE=0; DISAGREE=0; UNREADABLE=0; VANISHED=0
if [ -d /proc ] && [ -r /proc/self/cgroup ]; then
for pid in $(pgrep -u "$(id -u)" | head -60); do
    snap_before="$(cat "/proc/$pid/cgroup" 2>/dev/null || true)"
    if [ -z "$snap_before" ]; then
        UNREADABLE=$((UNREADABLE + 1)); continue
    fi
    pl="$(py_leaf_of_pid "$pid")"
    sl="$(sh_leaf_of_pid "$pid")"
    snap_after="$(cat "/proc/$pid/cgroup" 2>/dev/null || true)"
    if [ -z "$snap_after" ] || [ "$snap_before" != "$snap_after" ]; then
        # the pid left (or its cgroup migrated) between the parsers'
        # reads — the parsers did NOT necessarily see the same bytes;
        # not a drift signal
        VANISHED=$((VANISHED + 1)); continue
    fi
    [ -n "$pl" ] || pl="<none>"
    [ -n "$sl" ] || sl="<none>"
    if [ "$pl" = "$sl" ]; then
        AGREE=$((AGREE + 1))
    else
        DISAGREE=$((DISAGREE + 1))
        printf 'C1 DRIFT at pid %s (stable content): python=%s shell=%s\n' "$pid" "$pl" "$sl" >&2
    fi
done
[ "$DISAGREE" -eq 0 ] && _pass "C1 real-pid parse agreement ($AGREE pids agree, $UNREADABLE unreadable, $VANISHED vanished-mid-leg skipped)" \
    || _fail "C1 real-pid parse agreement" "0 drifts" "$DISAGREE drifts"
if [ "$AGREE" -gt 0 ]; then
    _pass "C1 at least one real pid exercised"
else
    # No /proc on this host (macOS/BSD): the real-shape leg is fenced, not a
    # failure — agreement is still proven by the C2 synthetic matrix.
    _skip "C1 real-pid parse — FENCE: no readable /proc/<pid>/cgroup on this host (C2 synthetic matrix covers the grammar)"
fi
else
    _skip "C1 real-pid parse — FENCE: no /proc on this host (macOS/BSD); C2 synthetic matrix covers the grammar"
fi

# C2. synthetic line-shape matrix: the shell twin's parse grammar (tail -n1,
#     ${line##*:}, ${path##*/}) vs the python parse (last line, split(":",2)
#     [-1], rsplit("/",1)[-1]) on the same RAW lines. The shell grammar is
#     exercised through lib.sh's own function against a REAL pid whose
#     cgroup file IS that shape when available; synthetic lines drive the
#     documented grammar extraction — anchored to the load-bearing steps so
#     a lib.sh parse edit that changes semantics breaks the anchor.
LIB_PARSE_ANCHORED=0
if grep -q 'path="${line##\*:}"' "$UPGRADE_DIR/lib.sh" \
   && grep -q 'leaf="${path##\*/}"' "$UPGRADE_DIR/lib.sh"; then
    LIB_PARSE_ANCHORED=1
    _pass "C2 lib.sh parse steps anchored (path/leaf expansions present)"
else
    _fail "C2 lib.sh parse steps anchored" "present" "MISSING — the twins-pinned parse was edited"
fi
PY_PARSE_ANCHORED=0
if grep -q 'split(":", 2)\[-1\]' "$REPO_ROOT/daemon/tools/upgrade_journal.py" \
   && grep -q 'rsplit("/", 1)\[-1\]' "$REPO_ROOT/daemon/tools/upgrade_journal.py"; then
    PY_PARSE_ANCHORED=1
    _pass "C2 python parse steps anchored (split/rsplit present)"
else
    _fail "C2 python parse steps anchored" "present" "MISSING — the twins-pinned parse was edited"
fi
if [ "$LIB_PARSE_ANCHORED" = "1" ] && [ "$PY_PARSE_ANCHORED" = "1" ]; then
    # drive BOTH grammars on the same synthetic raw lines and compare
    while IFS= read -r raw; do
        [ -n "$raw" ] || continue
        sl="$(printf '%s\n' "$raw" | bash -c '
            line="$(cat)"; path="${line##*:}"; leaf="${path##*/}"
            [ -n "$leaf" ] && printf "%s" "$leaf" || printf "<none>"
        ')"
        pl="$(printf '%s\n' "$raw" | python3 -c '
import sys
raw = sys.stdin.read().strip()
lines = raw.splitlines()
line = lines[-1] if lines else ""
path = line.split(":", 2)[-1]
leaf = path.rstrip("/").rsplit("/", 1)[-1]
print(leaf if leaf else "<none>")
')"
        assert_eq "C2 parse of [$raw]" "$pl" "$sl"
    done <<'EOF'
0::/system.slice/ensemble-live.service
0::/system.slice/ensemble-upgrade-r-20260929-abc.scope
0::/user.slice/user-1000.slice/session-3.scope
3:name=systemd:/system.slice/ensemble-v1.service
2:cpu:/system.slice/foo.scope
0::/init.scope
0::/
1:name=systemd:/
EOF
fi

rm -rf "$WORK"

# ===========================================================================
# section D — PC-2 (ENSEMBLE-32 Family 2; incident 2026-11-14 §5.4 #4):
# INSTALL_DIR must reach BOTH supervision twins WITHOUT os.environ. The
# plist-lineage daemon's env carries PATH only, so the launcher EXPORTS the
# resolved dir (the launcher is that lineage's env source) and the sweep
# service passes its own install dir into the python detect path. The
# python arm's FUNCTIONAL pin is 9g in tests/unit/tools/test_supervision_
# python.py (drives the real injection); these are the shell-side
# constant-pins from the definition sites (a launcher-launch harness would
# drag the whole launcher suite here for a bash-inheritance fact).
LAUNCHER_SRC="$(cat "$REPO_ROOT/launcher.sh")"
assert_eq "D1 launcher.sh EXPORTS the resolved INSTALL_DIR (PC-2 shell twin)" \
          "found" \
          "$(printf '%s' "$LAUNCHER_SRC" | grep -Eq '^[[:space:]]*export INSTALL_DIR[[:space:]]*$' && printf found || printf missing)"
SWEEP_SRC="$(cat "$REPO_ROOT/daemon/services/upgrade_journal_sweep.py")"
assert_eq "D2 the sweep injects INSTALL_DIR into the detect env (PC-2 python twin)" \
          "found" \
          "$(printf '%s' "$SWEEP_SRC" | grep -qF 'env["INSTALL_DIR"] = str(self._install_dir)' && printf found || printf missing)"
assert_eq "D2b the detect call consumes the injected env (memo-seeding call)" \
          "found" \
          "$(printf '%s' "$SWEEP_SRC" | grep -qF 'uj.supervision_detect(env)' && printf found || printf missing)"

# ===========================================================================
section "summary"
printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED TESTS:%s\n' "$FAILED_TESTS"
    exit 1
fi
printf '\n=== ALL TESTS PASSED ===\n'
