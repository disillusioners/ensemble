#!/bin/bash
# ============================================================================
# tests/packs/rollback_target_chain_parity_test.sh — AC-D5-12 + SLICE 2b
# (upgrade-journal-tearproof §3.5.2 D3 / C-1…C-6): ONE fixture table resolved
# IDENTICALLY by launcher.sh, lib.sh, AND the Python resolver — 3-way parity.
#
# SLICE 2B EXTENSIONS (the SLICE 2B SHARED CONTRACT):
#   * the TSV carries 4 NEW columns (journal_readable · sidecar · arch ·
#     jquar) and the pack passes them as resolver args 9-12 to ALL THREE
#     engines — the SIDE rung (journal unreadable only), the R-ARCH rung
#     (after the sidecar, never before), the R-DISK rung (last, never
#     filtered on rollback_safe, never slid to N-2), and the readable-
#     journal consistency rules (sidecar conflicts ⇒ halt sidecar_conflict;
#     a run-id DIFFERENCE is NOT a discard reason — the resolver's
#     identity order is AGE → POINTER, and the readable path is a
#     facts-consistency check ONLY).
#   * @NOW@ substitution: a sidecar/arch started_at of "@NOW@" is replaced
#     with a FRESH ISO stamp (now − 1h) at args-file build time — the rows
#     can never age out of the 24h window.
#   * PYVENV: the worktree's own .venv when it exists, else the canonical
#     main venv — and a PACK LEG asserts daemon.__file__ resolves under
#     REPO_ROOT (never the main checkout).
#   * RUN COUNTS asserted per engine (rows × engines): an engine that runs
#     zero rows is a FAIL.
#   * GATE legs (OUTSIDE the resolver): (a) the manifest gate — the resolver
#     resolves the rollback_safe=false newest candidate (TSV row
#     rdisk-unsafe-newest-never-slides) and lib.sh's manifest_field must
#     read `false` off that manifest — the REFUSAL belongs to rollback.sh's
#     gate, exercised live below (rollback.sh manifest-gate harness); (b)
#     quarantine_unknown — a torn journal + an absent sidecar ⇒
#     journal_is_quarantined_or_unknown rc 3 (fail closed, C-1) and the
#     rollback.sh quarantine gate halts naming the token.
#   * MUTATION legs (each restore sha-verified byte-identical, backups
#     OUTSIDE the fixture tree, terminal traps restore-then-exit):
#       M-SIDE  the sidecar_conflict token corrupted ⇒ the readable+sidecar
#               conflict rows flip (the readable supply set is unchanged).
#       M-STALE the pointer-identity tokens corrupted ⇒ the foreign rows
#               flip (the sidecar/archive foreign rule is load-bearing).
#       M-DISK  the disk source token corrupted ⇒ every disk row flips.
#       M-ARCH  journal_sidecar_read renamed (the sidecar read fails ⇒ the
#               resolver falls to the archive) ⇒ the sidecar-precedes-arch
#               row flips (the rung ORDER is load-bearing).
#       M-PY-R4 readability-flag flip on the python engine (0 ⇒ 1) ⇒ the
#               jread0-r4-previous-ignored row flips to `resolve vA previous`
#               (the unreadable branch is what withholds R4).
#
# The TSV (tests/fixtures/rollback_target_chain_cases.tsv) pins resolved
# VALUES and rung ORDER for every case (R0 wins over conflicting
# R2/R3/R4), INCLUDING present-but-invalid R0 ⇒ HALT capture_invalid
# (never fall-through, F3) and lost-capture/new-format-absent ⇒ the
# documented fall-through disposition.
#
# Run:   timeout 600 env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD \
#            -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV \
#            ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
#            bash tests/packs/rollback_target_chain_parity_test.sh
# ============================================================================
set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LIBSH="$REPO_ROOT/scripts/upgrade/lib.sh"
LAUNCHER="$REPO_ROOT/launcher.sh"
TSV="$REPO_ROOT/tests/fixtures/rollback_target_chain_cases.tsv"

# ── SLICE 2b: the PYVENV fix — the worktree's own .venv first, else the
# canonical main venv (the worktree has NO .venv today; some do).  Never a
# whole-suite run; the guard leg pins daemon.__file__ under REPO_ROOT.
if [ -x "$REPO_ROOT/.venv/bin/python" ]; then
    PYVENV="$REPO_ROOT/.venv/bin/python"
elif [ -x /home/nea/ensemble-src/.venv/bin/python ]; then
    PYVENV="/home/nea/ensemble-src/.venv/bin/python"
else
    echo "FATAL: no .venv found (worktree or canonical main) — refusing to run" >&2
    exit 1
fi

# SLICE 2b (leader requirements 2+3): the tracked sources this pack READS
# (and whose MUTATION LEGS would copy) are pinned NOW — sha256 AND the
# git porcelain state — before ANY exit path can fire.  The byte-identity
# gate (pack_cleanup) compares against THESE pins.
TRACKED_SOURCES=(
    "scripts/upgrade/lib.sh"
    "scripts/upgrade/rollback.sh"
    "scripts/upgrade/promote.sh"
    "launcher.sh"
    "daemon/services/rollback_target_chain.py"
    "daemon/tools/upgrade_journal.py"
)
TRACKED_SHAS_BEFORE=()
TRACKED_PORCELAIN_BEFORE=()
for _f in "${TRACKED_SOURCES[@]}"; do
    TRACKED_SHAS_BEFORE+=("$(sha256sum "$REPO_ROOT/$_f" 2>/dev/null | cut -d' ' -f1)")
    TRACKED_PORCELAIN_BEFORE+=("$(git -C "$REPO_ROOT" status --porcelain --untracked-files=all -- "$_f" 2>/dev/null)")
done
unset _f
# ── THE DIRTY-SURFACE GUARD (G) — REFUSE to run on a dirty surface ─────────
# The mutation legs copy their three surfaces from HEAD, so a pre-existing
# modification could never be mistaken for a planted mutation — but the
# RESULT would then be measured against a surface the pack never read, and
# the post-run restore could not be verified against what the tree actually
# contained.  The OLD guard compared the HEAD blob with ITSELF (it copied
# `git show HEAD:<file>` and then asserted the copy's sha == HEAD's sha) —
# a tautology that could never fire, which is what the tester measured.
# THIS guard asks the question that matters: does any tracked source this
# pack reads (and may mutate) DIFFER from HEAD in the WORKING TREE?
#
# It runs BEFORE the fixture, the engines and the mutation legs, so the
# refusal path mutates NOTHING — there is nothing for the post-run
# byte-identity gate to verify there (that gate covers the pack's MAIN path
# via the EXIT/TERM/INT traps).
DIRTY_SURFACES=""
for _f in "${TRACKED_SOURCES[@]}"; do
    if ! git -C "$REPO_ROOT" diff --quiet HEAD -- "$_f" 2>/dev/null; then
        DIRTY_SURFACES="$DIRTY_SURFACES $_f"
    fi
done
unset _f
if [ -n "$DIRTY_SURFACES" ]; then
    printf 'FATAL: the parity pack REFUSES to run on a DIRTY surface — these tracked sources differ from HEAD:%s\n' "$DIRTY_SURFACES" >&2
    printf '       A pre-existing modification could never be a planted mutation, and the restore could not be verified against it.\n' >&2
    printf '       Commit (or stash) the change, or run the pack from a clean checkout.\n' >&2
    exit 78
fi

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
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}
section() { printf '\n== %s ==\n' "$1"; }

# ── SLICE 2b: the daemon.__file__ guard leg — the canonical interpreter run
# FROM THE WORKTREE CWD must import THIS tree's daemon, never the main
# checkout's.  (G5: the pack is fenced; this leg keeps the fence honest for
# the python engine too.)
section "PYVENV + daemon.__file__ guard (slice 2b)"
PY_DIVE="$(cd "$REPO_ROOT" && "$PYVENV" -c "
import sys
sys.path.insert(0, '$REPO_ROOT')
import daemon.tools.upgrade_journal as m
from pathlib import Path
root = Path('$REPO_ROOT').resolve()
f = Path(m.__file__).resolve()
print('UNDER' if f.is_relative_to(root) else 'ESCAPES')
print(f)
" 2>&1 | tail -2)"
if [ "$(printf '%s\n' "$PY_DIVE" | head -1)" = "UNDER" ]; then
    _pass
else
    _fail "daemon.__file__ resolves under REPO_ROOT (the canonical-venv guard)" \
        "UNDER" "$PY_DIVE"
fi

# ── THE DERIVE-ARCH LEG (upgrade-journal-tearproof round 2, B9/B1): the
# archive→facts GRAMMAR parity.  The case rows below feed the three
# RESOLVERS a PRE-DERIVED `arch` facts JSON — they never run the archive→
# facts DERIVATION, so a grammar divergence between the two derivations was
# never comparable.  The `# @derive-arch` rows in the TSV (skipped by the
# case parser: they begin with `#`) are consumed HERE: each row's history
# row is written to a one-row archive under a fake INSTALL_DIR; the LIVE
# shell derivation (lib.sh journal_archive_facts — the path rollback.sh
# runs) and the python REFERENCE ORACLE (upgrade_journal._derive_archive_
# facts) are run on the SAME row and BOTH must equal the row's expected
# facts.  Nothing tracked is written; no fixtures, no mutation legs.
# Isolated run:   RDP_ONLY=derive bash tests/packs/rollback_target_chain_parity_test.sh
DERIVE_ARCH_TS="2026-12-01T00:00:00Z"
DERIVE_ARCH_FILE="2026-12-01T000000Z.json"
_jnorm() {
    "$PYVENV" -c 'import json, sys; print(json.dumps(json.loads(sys.argv[1]), sort_keys=True, separators=(",", ":")))' "$1" 2>/dev/null
}
derive_arch_leg() {
    local scratch rows name event detail expected n=0 rows_json got_shell got_py exp
    scratch="$(mktemp -d -t d5derive-arch.XXXXXX.$$)"
    rows="$scratch/rows.tsv"
    awk -F'\t' '$1 == "# @derive-arch" { print $2 "\t" $3 "\t" $4 "\t" $5 }' "$TSV" > "$rows"
    while IFS="$(printf "\t")" read -r name event detail expected; do
        [ -n "$name" ] || continue
        n=$((n + 1))
        rows_json="$("$PYVENV" -c 'import json, sys; print(json.dumps([{"ts": sys.argv[1], "event": sys.argv[2], "detail": sys.argv[3]}]))' \
            "$DERIVE_ARCH_TS" "$event" "$detail")"
        mkdir -p "$scratch/$n/releases/journal-history"
        printf '%s\n' "$rows_json" > "$scratch/$n/releases/journal-history/$DERIVE_ARCH_FILE"
        got_shell="$(INSTALL_DIR="$scratch/$n" ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 timeout 60 bash -c '
            . "$1" >/dev/null 2>&1
            journal_archive_facts
        ' _ "$LIBSH" 2>/dev/null)"
        got_py="$(cd "$REPO_ROOT" && timeout 60 "$PYVENV" -c '
import json, sys
sys.path.insert(0, ".")
from daemon.tools.upgrade_journal import _derive_archive_facts
print(json.dumps(_derive_archive_facts(json.loads(sys.argv[1])), sort_keys=True, separators=(",", ":")))
' "$rows_json" 2>/dev/null)"
        exp="$(_jnorm "$expected")"
        assert_eq "derive-arch $name: the LIVE shell grammar derives the expected facts" \
            "$exp" "$(_jnorm "$got_shell")"
        assert_eq "derive-arch $name: the python ORACLE derives the same facts" \
            "$exp" "$(_jnorm "$got_py")"
    done < "$rows"
    rm -rf "$scratch"
    assert_eq "derive-arch: the TSV carries the round-2 grammar rows (>= 5)" "1" \
        "$([ "$n" -ge 5 ] && printf 1 || printf 0)"
}

if [ "${RDP_ONLY:-}" = "derive" ]; then
    section "DERIVE-ARCH: archive→facts grammar parity (shell LIVE vs python ORACLE)"
    derive_arch_leg
    printf '\n== summary (RDP_ONLY=derive) ==\n'
    printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
    if [ "$FAIL" -gt 0 ]; then
        printf 'FAILED:%s\n' "$FAILED_TESTS"
        exit 1
    fi
    printf '=== DERIVE-ARCH LEG PASSED ===\n'
    exit 0
fi

# ── the fixture: a releases dir with every version the TSV names ──────────
FIX="$(mktemp -d -t d5parity-scratch.XXXXXX.$$)"
# SLICE 2b (leader binding + dispatcher item 3): the traps exist ONLY to
# clean the THROWAWAY fixture trees and to run the post-run byte-identity
# gate — the pack NEVER plants in the tracked sources (the mutation legs
# operate on the MUTROOT copy), so there is nothing to reclaim on any exit
# path.  The terminal-signal handlers are restore-then-EXIT
# (143 = 128+SIGTERM, 130 = 128+SIGINT) and the EXIT gate FAILS the pack
# (non-zero) if the tracked sources moved.
# SLICE 2b (dispatcher item 3): the plant/restore machinery (PLANTED_LIST,
# restore_plants, and its git-checkout fallback) is REMOVED ENTIRELY — the
# mutation legs operate on the MUTROOT COPY and never touch the tracked
# sources, so there is nothing to reclaim.  The leader binding forbids the
# `git checkout -- <file>` fallback (it clobbers a legitimately dirty
# file); the forbidden fallback died with the machinery that used it.
SB="$(mktemp -d -t d5parity-state-scratch.XXXXXX.$$)"
# SLICE 2b (leader requirement 2): the POST-RUN BYTE-IDENTITY GATE runs on
# EVERY exit path (the EXIT trap + the TERM/INT handlers).  For every
# tracked file this pack READS (and would mutate in the copy design), the
# sha256 must equal the pre-run pin AND `git status --porcelain
# --untracked-files=all -- <file>` must print exactly what it printed at
# ENTRY (nothing on a clean tree).  A pack that cannot PROVE it left the
# tree byte-identical FAILS (non-zero rc) — never passes.
verify_byte_identity() {
    local gate_rc=0 i f sha_now por_now por_then
    for i in "${!TRACKED_SOURCES[@]}"; do
        f="${TRACKED_SOURCES[$i]}"
        sha_now="$(sha256sum "$REPO_ROOT/$f" 2>/dev/null | cut -d' ' -f1)"
        if [ "$sha_now" != "${TRACKED_SHAS_BEFORE[$i]:-}" ]; then
            printf 'GATE-FAIL: %s sha changed during the pack (%s != %s)\n' \
                "$f" "${sha_now:-<missing>}" "${TRACKED_SHAS_BEFORE[$i]:-<none>}" >&2
            gate_rc=1
        fi
        por_now="$(git -C "$REPO_ROOT" status --porcelain --untracked-files=all -- "$f" 2>/dev/null)"
        por_then="${TRACKED_PORCELAIN_BEFORE[$i]:-}"
        if [ "$por_now" != "$por_then" ]; then
            printf 'GATE-FAIL: %s porcelain changed during the pack (%q -> %q)\n' \
                "$f" "$por_then" "$por_now" >&2
            gate_rc=1
        fi
    done
    return "$gate_rc"
}
pack_cleanup() {
    rm -rf "$FIX" "$SB" "${MUTROOT:-}" "${GATE_FIX:-}" "${QU_FIX:-}" 2>/dev/null
    if ! verify_byte_identity; then
        printf 'FATAL: the post-run byte-identity gate FAILED — the pack cannot prove it left the tracked sources untouched (rc forced non-zero)\n' >&2
        exit 1
    fi
}
# MAJOR-3: terminal signals restore-then-EXIT — the handler itself must
# be terminal or bash resumes the script after it.
on_term() { pack_cleanup; exit 143; }
on_int()  { pack_cleanup; exit 130; }
trap pack_cleanup EXIT
trap on_term TERM
trap on_int INT

# make_release <ver> <rollback_safe> [staged_at] — vX omits staged_at (the
# dir-mtime fallback row); every other release carries one.
make_release() {
    local ver="$1" safe="${2:-true}" staged="${3:-}"
    mkdir -p "$FIX/releases/$ver"
    if [ -n "$staged" ]; then
        printf '{"manifest_version":"1.0.0","binary_version":"%s","rollback_safe":%s,"staged_at":"%s"}\n' \
            "$ver" "$safe" "$staged" > "$FIX/releases/$ver/manifest.json"
    else
        printf '{"manifest_version":"1.0.0","binary_version":"%s","rollback_safe":%s}\n' \
            "$ver" "$safe" > "$FIX/releases/$ver/manifest.json"
    fi
}
make_release vA true 2026-01-01T00:00:00Z
make_release vB true 2026-02-01T00:00:00Z
make_release vC true 2026-03-01T00:00:00Z
make_release vD true 2026-04-01T00:00:00Z
make_release vE true 2026-05-01T00:00:00Z
make_release vT true 2026-06-01T00:00:00Z
make_release vG1 false 2026-07-01T00:00:00Z   # the manifest-gate candidate (newest, unsafe)
make_release vG2 true 2026-06-25T00:00:00Z    # the slide-to-N-2 witness (older, safe)
make_release v0.32.9 true 2026-06-10T00:00:00Z    # the numeric tie pair…
make_release v0.32.10 true 2026-06-10T00:00:00Z   # …same staged_at ⇒ field tie-break
make_release v1.2 true 2026-06-20T00:00:00Z    # the unbreakable-tie pair…
make_release v1.02 true 2026-06-20T00:00:00Z   # …numerically EQUAL fields
make_release vX true                           # NO staged_at ⇒ dir-mtime fallback
# vZ deliberately ABSENT (the missing-dir case).

# ── @NOW@ substitution + normalization ────────────────────────────────────
# A fresh started_at (now − 1h) for every @NOW@ in the TSV's sidecar/arch
# cells — substituted ONCE so all three engines see the identical string.
FRESH_TS="$(date -u -d '1 hour ago' '+%Y-%m-%dT%H:%M:00Z' 2>/dev/null || date -u '+%Y-%m-%dT%H:%M:00Z')"

# normalize the TSV into an args file (11 engine-input columns:
# tgt live cap to cur dis prev jread sidecar arch jquar) + a map file
# (name expkind expval expsrc).  `-` (absent) maps to the literal `null`
# for the FIRST SEVEN value columns (every resolver treats `null` as
# ABSENT at every rung; a tab-IFS `read` collapses EMPTY fields); the four
# slice-2b columns pass through VERBATIM ("-" = absent at the seam).
ARGS="$FIX/args.tsv"
MAP="$FIX/name-map.tsv"
awk -F'\t' '
    /^#/ { next }
    NF < 15 { next }
    {
        tgt=$2; live=$3; cap=$4; to=$5; cur=$6; dis=$7; prev=$8
        jread=$12; side=$13; arch=$14; jquar=$15
        gsub(/@NOW@/, "'"$FRESH_TS"'", side)
        gsub(/@NOW@/, "'"$FRESH_TS"'", arch)
        if (live == "-") live = "null"; if (cap == "-") cap = "null"
        if (to == "-") to = "null"; if (cur == "-") cur = "null"
        if (dis == "-") dis = "null"; if (prev == "-") prev = "null"
        printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", tgt, live, cap, to, cur, dis, prev, jread, side, arch, jquar > "'"$ARGS"'"
        printf "%s\t%s\t%s\t%s\n", $1, $9, $10, $11 > "'"$MAP"'"
    }
' "$TSV"
N_ROWS="$(wc -l < "$ARGS" | tr -d ' ')"
# THE FLOOR (round-3 fix): the TSV committed 50 case rows — 48 after slice
# 2b + the 2 quarantine-contract rows (acc90e320) — so the floor is THAT
# number: a TSV that lost even ONE row refuses to run (the old `-ge 20`
# passed on a mere fraction).  Rows may GROW (the floor is >=); they may
# never shrink silently.
[ "$N_ROWS" -ge 50 ] || { echo "FATAL: TSV produced $N_ROWS rows (need >= 50 — the committed case-row count; a TSV that lost even one row refuses to run)"; exit 1; }

# ── THE ROW SELECTOR (round-4 W-7): `RDP_ONLY=case:<name>` runs the parity
# gate on ONE case row and exits before the gate/mutation legs.  THE FLOOR
# ABOVE STILL GATES THE FULL TSV (the selector filters AFTER it, so a
# truncated fixture can never be smuggled past the floor by naming a row).
# The ARGS and MAP files are emitted in LOCKSTEP (one pair per TSV row), so
# the named MAP line number selects the matching ARGS line.
if [ -n "${RDP_ONLY:-}" ] && [ "${RDP_ONLY#case:}" != "${RDP_ONLY}" ]; then
    _rdsel="${RDP_ONLY#case:}"
    _rdln="$(awk -F'\t' -v n="$_rdsel" '$1 == n { print NR; exit }' "$MAP")"
    if [ -z "$_rdln" ]; then
        printf 'FATAL: no TSV case row named %s (RDP_ONLY=case:<name>)\n' "$_rdsel"
        exit 1
    fi
    awk -v k="$_rdln" 'NR == k' "$ARGS" > "$ARGS.rdsel" && mv "$ARGS.rdsel" "$ARGS"
    awk -v k="$_rdln" 'NR == k' "$MAP"  > "$MAP.rdsel"  && mv "$MAP.rdsel" "$MAP"
    N_ROWS=1
    printf 'row selector: %s (the floor above still gated the FULL TSV)\n' "$_rdsel"
fi

# ── engine 1: lib.sh (args 9-12 appended) ─────────────────────────────────
# $1 = the lib.sh PATH to source — the REAL tracked file for the main
# parity section, a THROWAWAY COPY for the mutation legs (slice 2b hazard
# fix: the mutation legs NEVER touch the shared worktree's tracked files).
run_lib() {
    local lib="$1"
    INSTALL_DIR="$FIX" timeout 120 bash -c '
        . "'"$lib"'" >/dev/null 2>&1
        while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
            out="$(_rollback_target_resolve "'"$FIX"'/releases" "$tgt" "$live" "$cap" "$to" "$cur" "$dis" "$prev" "$jread" "$side" "$arch" "$jquar" 2>/dev/null)"
            rc=$?
            printf "%s\t%s\n" "$rc" "$out"
        done < "'"$ARGS"'"
    ' 2>/dev/null
}

# ── engine 2: launcher.sh (the _js_ twin, args 9-12 appended) ─────────────
run_launcher() {
    local lau="$1"
    INSTALL_DIR="$FIX" timeout 120 bash -c '
        . "'"$lau"'" >/dev/null 2>&1
        while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
            out="$(_js_rollback_target_resolve "'"$FIX"'/releases" "$tgt" "$live" "$cap" "$to" "$cur" "$dis" "$prev" "$jread" "$side" "$arch" "$jquar" 2>/dev/null)"
            rc=$?
            printf "%s\t%s\n" "$rc" "$out"
        done < "'"$ARGS"'"
    ' 2>/dev/null
}

# ── engine 3: the Python resolver (the new CLI flags) ─────────────────────
# $1 = the TREE ROOT whose daemon/ the module resolves from (the real
# worktree for the main section, the throwaway MUTROOT copy for the
# mutation legs); $2 = the args file.  Runs FROM that root so
# `import daemon` resolves THAT tree.
run_python_from() {
    local root="$1" argfile="$2"
    ( cd "$root" && while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
        out="$(timeout 20 "$PYVENV" -m daemon.services.rollback_target_chain \
            --releases-dir "$FIX/releases" --target "$tgt" \
            --live-link "$live" --capture "$cap" --to "$to" \
            --current "$cur" --displaced "$dis" --previous "$prev" \
            --journal-readable "$jread" --sidecar "$side" \
            --arch "$arch" --journal-quarantined "$jquar" 2>/dev/null)"
        rc=$?
        printf '%s\t%s\n' "$rc" "$out"
    done < "$argfile" )
}
run_python() { run_python_from "$REPO_ROOT" "$1"; }

# ── engine 3-mutation driver: the SAME CLI with an argv rewrite (the
# M-PY-R4 mutation harness — see the mutation section; this one plants NO
# file mutation — it flips the readability FLAG, so it runs against the
# real tree).
run_python_mutated_r4() {
    ( cd "$REPO_ROOT" && while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
        out="$(timeout 20 "$PYVENV" -m daemon.services.rollback_target_chain \
            --releases-dir "$FIX/releases" --target "$tgt" \
            --live-link "$live" --capture "$cap" --to "$to" \
            --current "$cur" --displaced "$dis" --previous "$prev" \
            --journal-readable 1 --sidecar "$side" \
            --arch "$arch" --journal-quarantined "$jquar" 2>/dev/null)"
        rc=$?
        printf '%s\t%s\n' "$rc" "$out"
    done < "$1" )
}

# render one engine output line to the canonical expectation string:
#   rc=0 + "resolve vD captured"  -> "resolve vD captured"
#   rc=1 + "halt capture_invalid" -> "halt capture_invalid"
render() {
    # $1=rc $2=out
    if [ "$1" = "0" ]; then printf 'resolve %s' "${2#resolve }"
    else printf 'halt %s' "${2#halt }"; fi
}

section "3-way parity over $N_ROWS cases (AC-D5-12 + slice 2b rungs)"

LIB_OUT="$(run_lib "$LIBSH")"
LAUNCHER_OUT="$(run_launcher "$LAUNCHER")"
PY_OUT="$(run_python "$ARGS")"

# SLICE 2b: RUN COUNTS — an engine that runs zero rows is a FAIL.
LIB_LINES="$(printf '%s\n' "$LIB_OUT" | grep -c . || true)"
LAU_LINES="$(printf '%s\n' "$LAUNCHER_OUT" | grep -c . || true)"
PY_LINES="$(printf '%s\n' "$PY_OUT" | grep -c . || true)"
assert_eq "lib.sh engine ran every row (rows × engines)" "$N_ROWS" "$LIB_LINES"
assert_eq "launcher engine ran every row (rows × engines)" "$N_ROWS" "$LAU_LINES"
assert_eq "python engine ran every row (rows × engines)" "$N_ROWS" "$PY_LINES"

# zip through the streams in lockstep
LIB_N="$(printf '%s\n' "$LIB_OUT")"
LAU_N="$(printf '%s\n' "$LAUNCHER_OUT")"
PY_N="$(printf '%s\n' "$PY_OUT")"

i=0
while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar \
      && IFS="$(printf "\t")" read -r name expkind expval expsrc <&3 \
      && IFS="$(printf "\t")" read -r lrc lout <&4 \
      && IFS="$(printf "\t")" read -r urc uout <&5 \
      && IFS="$(printf "\t")" read -r prc pout <&6; do
    i=$(( i + 1 ))
    if [ "$expkind" = "resolve" ]; then
        expect="resolve $expval $expsrc"
        exprc=0
    else
        expect="halt $expval"
        exprc=1
    fi
    lrender="$(render "$lrc" "$lout")"
    urender="$(render "$urc" "$uout")"
    prender="$(render "$prc" "$pout")"
    assert_eq "[$name] lib.sh resolves per the TSV" "$expect" "$lrender"
    assert_eq "[$name] launcher.sh twin resolves per the TSV" "$expect" "$urender"
    assert_eq "[$name] the Python resolver resolves per the TSV" "$expect" "$prender"
    assert_eq "[$name] lib.sh rc matches kind" "$exprc" "$lrc"
    assert_eq "[$name] python rc matches kind" "$exprc" "$prc"
done < "$ARGS" 3< "$MAP" 4< <(printf '%s\n' "$LIB_N") 5< <(printf '%s\n' "$LAU_N") 6< <(printf '%s\n' "$PY_N")

assert_eq "every TSV row was exercised" "$N_ROWS" "$i"

# ── THE ROW SELECTOR's EXIT: the one row was compared across all three
# engines (above) ⇒ report and stop BEFORE the gate/mutation legs (the
# full pack is the tester's).
if [ -n "${RDP_ONLY:-}" ] && [ "${RDP_ONLY#case:}" != "${RDP_ONLY}" ]; then
    printf '\n== summary (RDP_ONLY=%s) ==\n' "$RDP_ONLY"
    printf 'PASS=%s FAIL=%s\n' "$PASS" "$FAIL"
    if [ "$FAIL" -gt 0 ]; then
        printf 'FAILED:%s\n' "$FAILED_TESTS"
        exit 1
    fi
    printf '=== ROW SELECTOR PASSED ===\n'
    exit 0
fi

# ── THE DERIVE-ARCH LEG IS PART OF THE DEFAULT GATE (round-4 N-3): until
# now the archive→facts GRAMMAR parity ran ONLY under `RDP_ONLY=derive`, so
# the STANDARD gate never executed it and a grammar divergence between the
# LIVE shell derivation (lib.sh journal_archive_facts — the path
# rollback.sh runs) and the python REFERENCE ORACLE escaped the default
# run.  It runs HERE — before the gate/mutation legs — with the leg's own
# isolation intact: its own mktemp scratch, one archive per row, and
# NOTHING written under the fixture tree, the tracked sources or the
# worktree.  The 9 `# @derive-arch` rows are NOT resolver cases (the case
# parser skips them) and the 51 case rows are untouched by the leg.
section "DERIVE-ARCH: archive→facts grammar parity (shell LIVE vs python ORACLE)"
derive_arch_leg

# ── SLICE 2b: the readable-rows supply census — a readable journal NEVER
# resolves from sidecar/archive/disk (C-5: "when the journal parses, the
# supply set is UNCHANGED").  Sweep the MAP: every jread=1 row's source
# must be one of the five classic rungs (or "-").
BAD_SRC="$(awk -F'\t' -v args="$ARGS" '
    BEGIN { while ((getline line < args) > 0) { n++; split(line, a, "\t"); jr[n] = a[8] } }
    /^#/ { next }
    NF < 11 { next }
    {
        if (jr[NR] == "1" && ($4 == "sidecar" || $4 == "archive" || $4 == "disk"))
            print $1 " -> " $4
    }
' "$MAP")"
if [ -z "$BAD_SRC" ]; then
    _pass
else
    _fail "readable rows never resolve from sidecar/archive/disk (supply set unchanged)" \
        "no fallback source on readable rows" "$BAD_SRC"
fi

# ── GATE leg (a): the manifest gate — the RESOLVER resolves the unsafe
# newest candidate (row rdisk-unsafe-newest-never-slides above); the
# REFUSAL belongs to rollback.sh's gate.  lib.sh's manifest_field must
# read `false` off vG1's manifest, and rollback.sh driven through the
# smallest existing harness (the test_rollback_target.sh C8 sandbox shape)
# must halt 78 naming the gate — BEFORE any repoint (the current symlink
# is byte-unchanged).
section "GATE (a): the manifest gate (rollback_safe=false never slides)"
VG1_MANIFEST="$FIX/releases/vG1/manifest.json"
VG1_SAFE="$(INSTALL_DIR="$FIX" bash -c '
    . "'"$LIBSH"'" >/dev/null 2>&1
    manifest_field "vG1" rollback_safe 2>/dev/null
')"
assert_eq "manifest_field reads rollback_safe=false off the unsafe newest" "false" "$VG1_SAFE"

# rollback.sh manifest-gate harness: the C8 sandbox shape (HOME=fake
# install, TARGET=sandbox, no supervision contact).  The stop-script
# sibling probe must pass (the repo carries its own sibling), the lock is
# free in the throwaway install, and the gate fires BEFORE the txn opens.
GATE_FIX="$(mktemp -d -t d5gate-scratch.XXXXXX.$$)"
mkdir -p "$GATE_FIX/releases"
make_release_into() { # <dir> <ver> <safe> <staged>
    mkdir -p "$1/releases/$2"
    printf '{"manifest_version":"1.0.0","binary_version":"%s","rollback_safe":%s,"staged_at":"%s"}\n' \
        "$2" "$3" "$4" > "$1/releases/$2/manifest.json"
}
make_release_into "$GATE_FIX" vNow true 2026-06-01T00:00:00Z
make_release_into "$GATE_FIX" vG1x false 2026-07-01T00:00:00Z
ln -sfn "releases/vNow" "$GATE_FIX/current"
printf 'PORT=19999\nENSEMBLE_UPGRADE_LIVE=1\nENSEMBLE_SELF_ENV=test\nENSEMBLE_SANDBOX_GUARD=1\n' > "$GATE_FIX/.env"
printf '{"current":"vNow","previous":"vNow","in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$GATE_FIX/releases/state.json"
GATE_OUT="$(HOME="$GATE_FIX" TARGET=sandbox INSTALL_DIR="$GATE_FIX" PORT=19999 \
    ROLLBACK_TARGET=vG1x timeout 90 bash "$REPO_ROOT/scripts/upgrade/rollback.sh" sandbox 2>&1)"
GATE_RC=$?
case "$GATE_RC" in
    78) _pass ;;
    *) _fail "rollback.sh manifest gate: unsafe target refused (exit 78)" "78" "$GATE_RC" ;;
esac
case "$GATE_OUT" in
    *"rollback_safe"*) _pass ;;
    *) _fail "rollback.sh manifest gate: the refusal names the gate" "*rollback_safe*" "$(printf '%s' "$GATE_OUT" | tail -3)" ;;
esac
GATE_LINK="$(readlink "$GATE_FIX/current" 2>/dev/null || true)"
assert_eq "manifest-gate halt repoints NOTHING (current unchanged)" "releases/vNow" "$GATE_LINK"
rm -rf "$GATE_FIX"

# ── GATE leg (b): quarantine_unknown — a torn journal + an absent sidecar
# ⇒ journal_is_quarantined_or_unknown rc 3 (fail closed, C-1) and the
# rollback.sh quarantine gate halts naming the token.
section "GATE (b): quarantine_unknown (torn journal + no sidecar ⇒ rc 3)"
QU_FIX="$(mktemp -d -t d5quar-scratch.XXXXXX.$$)"
mkdir -p "$QU_FIX/releases"
make_release_into "$QU_FIX" vNow true 2026-06-01T00:00:00Z
make_release_into "$QU_FIX" vSafe true 2026-06-25T00:00:00Z
ln -sfn "releases/vNow" "$QU_FIX/current"
printf 'PORT=19999\nENSEMBLE_UPGRADE_LIVE=1\nENSEMBLE_SELF_ENV=test\nENSEMBLE_SANDBOX_GUARD=1\n' > "$QU_FIX/.env"
printf '{"current":"vNow","previous":"vNow","in_flight":null,"rollback_window_count":{"24h":0,"window_start":null},"cooldown_until":null,"quarantined":[],"history":[]}\n' > "$QU_FIX/releases/state.json"
# Tear the journal (T1: cut at half).
J_BYTES="$(wc -c < "$QU_FIX/releases/state.json")"
head -c $((J_BYTES / 2)) "$QU_FIX/releases/state.json" > "$QU_FIX/releases/state.json.cut"
mv "$QU_FIX/releases/state.json.cut" "$QU_FIX/releases/state.json"
QU_RC3="$(INSTALL_DIR="$QU_FIX" bash -c '
    . "'"$LIBSH"'" >/dev/null 2>&1
    journal_is_quarantined_or_unknown vSafe >/dev/null 2>&1
    echo $?
')"
assert_eq "journal_is_quarantined_or_unknown: torn + no sidecar ⇒ rc 3 UNKNOWN" "3" "$QU_RC3"
QU_OUT="$(HOME="$QU_FIX" TARGET=sandbox INSTALL_DIR="$QU_FIX" PORT=19999 \
    ROLLBACK_TARGET=vSafe timeout 90 bash "$REPO_ROOT/scripts/upgrade/rollback.sh" sandbox 2>&1)"
QU_RC=$?
assert_eq "rollback.sh quarantine gate: unknown quarantine refused (exit 78)" "78" "$QU_RC"
case "$QU_OUT" in
    *quarantine_unknown*) _pass ;;
    *) _fail "rollback.sh quarantine gate: the refusal names quarantine_unknown" \
        "*quarantine_unknown*" "$(printf '%s' "$QU_OUT" | tail -3)" ;;
esac
rm -rf "$QU_FIX"

# ── mutation legs (F3, MINOR-6): each planted mutation MUST redden ────────
#
# SLICE 2b HAZARD FIX (dispatcher item 1): the mutations are planted in a
# THROWAWAY COPY of the mutation surfaces (scripts/ + daemon/ +
# launcher.sh under MUTROOT) — NEVER the shared worktree's tracked files
# (a prior revision sed-planted the tracked sources and a failed restore
# left the mutations PERSISTING in the worktree).  Every leg is bounded
# by its own timeout; the tracked sources are sha-pinned BEFORE the pack
# starts and re-verified byte-identical at the END (a final leg).
section "mutation legs — a broken resolver MUST redden the parity pin (on a TREE COPY)"

# ── the ENTRY GUARD + the HEAD-content copy (leader requirement 3) ────────
# The three mutation surfaces are taken from the COMMITTED baseline
# (`git show HEAD:<file>`), NOT from the working tree: a pre-existing
# dirty file must never be mistaken for the pack's mutation nor mutated
# against as if it were the baseline.  The copy's sha is asserted
# mechanically against HEAD — a mismatch REFUSES the mutation legs (a
# loud, counted SKIP naming the file), never a silent pass.
MUTROOT="$(mktemp -d -t d5mut-scratch.XXXXXX.$$)"
mkdir -p "$MUTROOT/scripts" "$MUTROOT/daemon"
cp -r "$REPO_ROOT/scripts/." "$MUTROOT/scripts/" 2>/dev/null
cp -r "$REPO_ROOT/daemon/." "$MUTROOT/daemon/" 2>/dev/null
cp "$REPO_ROOT/launcher.sh" "$MUTROOT/launcher.sh"
find "$MUTROOT" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
MUT_LIB="$MUTROOT/scripts/upgrade/lib.sh"
MUT_LAUNCHER="$MUTROOT/launcher.sh"
MUT_RTC="$MUTROOT/daemon/services/rollback_target_chain.py"
RUN_MUTATIONS=1
SKIP=0
MUT_DIRTY=""
mut_surface_head_copy() { # <repo-rel-path> <dest>
    if git -C "$REPO_ROOT" show "HEAD:$1" > "$2" 2>/dev/null; then
        local head_sha copy_sha
        head_sha="$(git -C "$REPO_ROOT" show "HEAD:$1" | sha256sum | cut -d' ' -f1)"
        copy_sha="$(sha256sum "$2" | cut -d' ' -f1)"
        if [ "$head_sha" != "$copy_sha" ]; then
            MUT_DIRTY="$MUT_DIRTY $1(copy!=HEAD)"
            return 1
        fi
        return 0
    fi
    MUT_DIRTY="$MUT_DIRTY $1(no-HEAD-blob)"
    return 1
}
mut_surface_head_copy "scripts/upgrade/lib.sh" "$MUT_LIB" || { RUN_MUTATIONS=0; SKIP=$((SKIP + 1)); }
mut_surface_head_copy "launcher.sh" "$MUT_LAUNCHER" || { RUN_MUTATIONS=0; SKIP=$((SKIP + 1)); }
mut_surface_head_copy "daemon/services/rollback_target_chain.py" "$MUT_RTC" || { RUN_MUTATIONS=0; SKIP=$((SKIP + 1)); }
if [ "$RUN_MUTATIONS" != "1" ]; then
    printf 'SKIP: the mutation legs are REFUSED — a surface could not be pinned to the committed baseline:%s\n' "$MUT_DIRTY" >&2
fi
[ -f "$MUT_LIB" ] && [ -f "$MUT_LAUNCHER" ] && [ -f "$MUT_RTC" ] \
    || _fail "the MUTROOT copy of the mutation surfaces is incomplete"

# the per-file pristine snapshots (a mutated MUT file is restored from
# these between legs so later legs see an unmutated copy)
PRISTINE="$SB/mut-pristine"
mkdir -p "$PRISTINE"
cp "$MUT_LIB" "$PRISTINE/lib.sh"
cp "$MUT_LAUNCHER" "$PRISTINE/launcher.sh"
cp "$MUT_RTC" "$PRISTINE/rtc.py"
mut_restore() { # <mut-file> <pristine-file> <label>
    cp "$2" "$1"
    assert_eq "mutation copy restored pristine ($3)" \
        "$(sha256sum "$2" | cut -d' ' -f1)" "$(sha256sum "$1" | cut -d' ' -f1)"
}

# ── a 1-row args subset per mutation leg (dispatcher item 3: the legs
# were re-running the WHOLE 46-row table per leg — hundreds of seconds of
# the 600 s budget; ONE anchor row per leg bounds each leg to seconds).
mut_args_row() { # <row-name> <out-file>
    awk -F'\t' -v want="$1" '
        /^#/ { next }
        NF >= 15 {
            if ($1 == want) {
                tgt=$2; live=$3; cap=$4; to=$5; cur=$6; dis=$7; prev=$8
                jread=$12; side=$13; arch=$14; jquar=$15
                gsub(/@NOW@/, "'"$FRESH_TS"'", side)
                gsub(/@NOW@/, "'"$FRESH_TS"'", arch)
                if (live == "-") live = "null"; if (cap == "-") cap = "null"
                if (to == "-") to = "null"; if (cur == "-") cur = "null"
                if (dis == "-") dis = "null"; if (prev == "-") prev = "null"
                printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", tgt, live, cap, to, cur, dis, prev, jread, side, arch, jquar
                exit
            }
        }
    ' "$TSV" > "$2"
}
# run one engine over ONE row: mut_run_engine <lib|launcher|python> <target> <args-file>
mut_run_engine() {
    local which="$1" target="$2" argsfile="$3"
    case "$which" in
        lib)
            INSTALL_DIR="$FIX" timeout 60 bash -c '
                . "'"$target"'" >/dev/null 2>&1
                while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
                    out="$(_rollback_target_resolve "'"$FIX"'/releases" "$tgt" "$live" "$cap" "$to" "$cur" "$dis" "$prev" "$jread" "$side" "$arch" "$jquar" 2>/dev/null)"
                    printf "%s\t%s\n" "$?" "$out"
                done < "'"$argsfile"'"
            ' 2>/dev/null
            ;;
        launcher)
            INSTALL_DIR="$FIX" timeout 60 bash -c '
                . "'"$target"'" >/dev/null 2>&1
                while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
                    out="$(_js_rollback_target_resolve "'"$FIX"'/releases" "$tgt" "$live" "$cap" "$to" "$cur" "$dis" "$prev" "$jread" "$side" "$arch" "$jquar" 2>/dev/null)"
                    printf "%s\t%s\n" "$?" "$out"
                done < "'"$argsfile"'"
            ' 2>/dev/null
            ;;
        python)
            (
                cd "$target" || exit 9
                while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
                    out="$(timeout 20 "$PYVENV" -m daemon.services.rollback_target_chain \
                        --releases-dir "$FIX/releases" --target "$tgt" \
                        --live-link "$live" --capture "$cap" --to "$to" \
                        --current "$cur" --displaced "$dis" --previous "$prev" \
                        --journal-readable "$jread" --sidecar "$side" \
                        --arch "$arch" --journal-quarantined "$jquar" 2>/dev/null)"
                    printf '%s\t%s\n' "$?" "$out"
                done < "$argsfile"
            )
            ;;
    esac
}

# ── M-SIDE: the sidecar_conflict token corrupted (the tree copies of
# lib.sh + the python resolver) ⇒ the readable+sidecar CONFLICT row flips
# (the supply-set rule is load-bearing: a sidecar may never resolve over
# a parseable journal, and the halt must NAME the conflict).
mut_args_row "sidecar-r-conflict-halt" "$SB/m-side.tsv"
if [ "$RUN_MUTATIONS" = "1" ]; then
    sed -i "s/sidecar_conflict/captured_MUTATION/g" "$MUT_LIB"
    if grep -q "captured_MUTATION" "$MUT_LIB"; then
        m_line="$(mut_run_engine lib "$MUT_LIB" "$SB/m-side.tsv" | head -1)"
        case "$m_line" in
            *"sidecar_conflict"*) _fail "M-SIDE (lib): the mutation did NOT flip the row (NOT discriminating)" \
                "the row flips away from sidecar_conflict" "$m_line" ;;
            *) _pass ;;
        esac
    else
        _fail "M-SIDE: the mutation did not plant in the lib.sh COPY (no sidecar_conflict literal?)"
    fi
    mut_restore "$MUT_LIB" "$PRISTINE/lib.sh" "M-SIDE lib"
else
    SKIP=$((SKIP + 1))
fi

if [ "$RUN_MUTATIONS" = "1" ]; then
    sed -i "s/sidecar_conflict/captured_MUTATION/g" "$MUT_RTC"
    if grep -q "captured_MUTATION" "$MUT_RTC"; then
        m_line="$(mut_run_engine python "$MUTROOT" "$SB/m-side.tsv" | head -1)"
        case "$m_line" in
            *"sidecar_conflict"*) _fail "M-SIDE (py): the mutation did NOT flip the row (NOT discriminating)" \
                "the row flips away from sidecar_conflict" "$m_line" ;;
            *) _pass ;;
        esac
    else
        _fail "M-SIDE: the mutation did not plant in the resolver COPY (no sidecar_conflict literal?)"
    fi
    mut_restore "$MUT_RTC" "$PRISTINE/rtc.py" "M-SIDE py"
else
    SKIP=$((SKIP + 1))
fi

# ── M-STALE: the pointer-identity tokens corrupted ⇒ the foreign rows
# flip (G12: the sidecar/archive foreign rule must never silently
# resolve a different target).
mut_args_row "sidecar-pointer-foreign" "$SB/m-stale1.tsv"
mut_args_row "r-arch-pointer-foreign" "$SB/m-stale2.tsv"
if [ "$RUN_MUTATIONS" = "1" ]; then
    sed -i "s/sidecar_foreign/no_previous_release_MUT/g; s/archive_foreign/no_previous_release_MUT/g" "$MUT_LIB"
    if grep -q "no_previous_release_MUT" "$MUT_LIB"; then
        m_line="$(mut_run_engine lib "$MUT_LIB" "$SB/m-stale1.tsv" | head -1)"
        case "$m_line" in
            *"sidecar_foreign"*) _fail "M-STALE (lib): the mutation did NOT flip the row (NOT discriminating)" \
                "the row flips away from sidecar_foreign" "$m_line" ;;
            *) _pass ;;
        esac
    else
        _fail "M-STALE: the mutation did not plant in the lib.sh COPY"
    fi
    mut_restore "$MUT_LIB" "$PRISTINE/lib.sh" "M-STALE lib"
else
    SKIP=$((SKIP + 1))
fi

if [ "$RUN_MUTATIONS" = "1" ]; then
    sed -i "s/sidecar_foreign/no_previous_release_MUT/g; s/archive_foreign/no_previous_release_MUT/g" "$MUT_LAUNCHER"
    if grep -q "no_previous_release_MUT" "$MUT_LAUNCHER"; then
        m_line="$(mut_run_engine launcher "$MUT_LAUNCHER" "$SB/m-stale2.tsv" | head -1)"
        case "$m_line" in
            *"archive_foreign"*) _fail "M-STALE (launcher COPY): the mutation did NOT flip the row (NOT discriminating)" \
                "the row flips away from archive_foreign" "$m_line" ;;
            *) _pass ;;
        esac
    else
        _fail "M-STALE: the mutation did not plant in the launcher COPY"
    fi
    mut_restore "$MUT_LAUNCHER" "$PRISTINE/launcher.sh" "M-STALE launcher"
else
    SKIP=$((SKIP + 1))
fi

# ── M-DISK: the disk SOURCE token corrupted in the resolver COPY ⇒
# the disk row flips (the R-DISK rung must report itself as disk —
# a mislabeled source breaks the parity pin and any consumer's logging).
mut_args_row "rdisk-one-candidate" "$SB/m-disk.tsv"
if [ "$RUN_MUTATIONS" = "1" ]; then
    if grep -q '"disk"' "$MUT_RTC" 2>/dev/null; then
        sed -i 's/"disk"/"disk_MUT"/g' "$MUT_RTC"
        if grep -q "disk_MUT" "$MUT_RTC"; then
            m_line="$(mut_run_engine python "$MUTROOT" "$SB/m-disk.tsv" | head -1)"
            case "$m_line" in
                *" disk") _fail "M-DISK: the mutation did NOT flip the row (NOT discriminating)" \
                    "the source flips away from disk" "$m_line" ;;
                *) _pass ;;
            esac
        else
            _fail "M-DISK: the mutation did not plant"
        fi
        mut_restore "$MUT_RTC" "$PRISTINE/rtc.py" "M-DISK"
    else
        _fail 'M-DISK: no "disk" source literal in the resolver COPY'
    fi
else
    SKIP=$((SKIP + 1))
fi

# ── M-ARCH: the SIDE rung DISABLED in the lib.sh COPY (the sidecar facts
# treated ABSENT at the rung gate) ⇒ the resolver falls to R-ARCH ⇒ the
# sidecar-precedes-arch row flips to the ARCHIVE's candidate (the RUNG
# ORDER — sidecar BEFORE archive, never the reverse — is load-bearing).
# (The resolver takes the sidecar as an ARG STRING, so a read-helper
# rename cannot flip it; the rung-gate predicate is the seam that orders
# the two rungs.)
mut_args_row "sidecar-precedes-arch" "$SB/m-arch.tsv"
if [ "$RUN_MUTATIONS" = "1" ]; then
    if grep -q '_rollback_facts_present "\$sidecar"' "$MUT_LIB" 2>/dev/null; then
        sed -i 's/if _rollback_facts_present "$sidecar"; then/if false; then # MUTATION: the SIDE rung disabled/g' "$MUT_LIB"
        if grep -q "MUTATION: the SIDE rung disabled" "$MUT_LIB"; then
            m_line="$(mut_run_engine lib "$MUT_LIB" "$SB/m-arch.tsv" | head -1)"
            case "$m_line" in
                *"	resolve vB sidecar") _fail "M-ARCH: the mutation did NOT flip the row (NOT discriminating)" \
                    "the row flips to the archive rung (resolve vD archive)" "$m_line" ;;
                "1	halt archive_conflict"|"1	halt sidecar_conflict") _fail "M-ARCH: the row flipped to an UNRELATED halt" \
                    "resolve vD archive" "$m_line" ;;
                *) _pass ;;
            esac
        else
            _fail "M-ARCH: the mutation did not plant"
        fi
        mut_restore "$MUT_LIB" "$PRISTINE/lib.sh" "M-ARCH"
    else
        _fail "M-ARCH: the SIDE-rung gate not found in the lib.sh COPY"
    fi
else
    SKIP=$((SKIP + 1))
fi

# ── M-PY-R4: the readability flag flipped 0 ⇒ 1 on the python engine ⇒
# the jread0-r4-previous-ignored row resolves vA at the PREVIOUS rung
# (proving the unreadable branch is exactly what withholds R4 — the pin
# has teeth in both directions).  NO file mutation — a pure argv flip;
# it runs regardless of the copy guard.
mut_args_row "jread0-r4-previous-ignored" "$SB/m-r4.tsv"
m_line="$((
    cd "$REPO_ROOT" || exit 9
    while IFS="$(printf "\t")" read -r tgt live cap to cur dis prev jread side arch jquar; do
        out="$(timeout 20 "$PYVENV" -m daemon.services.rollback_target_chain \
            --releases-dir "$FIX/releases" --target "$tgt" \
            --live-link "$live" --capture "$cap" --to "$to" \
            --current "$cur" --displaced "$dis" --previous "$prev" \
            --journal-readable 1 --sidecar "$side" \
            --arch "$arch" --journal-quarantined "$jquar" 2>/dev/null)"
        printf '%s\t%s\n' "$?" "$out"
    done < "$SB/m-r4.tsv"
) | head -1)"
case "$m_line" in
    "0	resolve vA previous") _pass ;;
    *) _fail "M-PY-R4: flipping readability 0⇒1 FLIPS the row to R4-previous (discriminating)" \
        "resolve vA previous" "$m_line" ;;
esac

# ── THE INTEGRITY LEG: the shared worktree's tracked sources are
# BYTE-IDENTICAL before vs after the WHOLE pack (the mutation legs ran
# entirely inside MUTROOT; this assert is what makes that claim
# mechanical rather than a promise) — the same check the EXIT-trap gate
# enforces on every exit path.
TRACKED_SHAS_AFTER_OK=1
for _i in "${!TRACKED_SOURCES[@]}"; do
    _now="$(sha256sum "$REPO_ROOT/${TRACKED_SOURCES[$_i]}" 2>/dev/null | cut -d' ' -f1)"
    [ "$_now" = "${TRACKED_SHAS_BEFORE[$_i]}" ] || TRACKED_SHAS_AFTER_OK=0
done
unset _i _now
assert_eq "the tracked sources are byte-identical before vs after the pack (the mutation legs never touched them)" \
    "1" "$TRACKED_SHAS_AFTER_OK"
rm -rf "$MUTROOT"

# ── summary ────────────────────────────────────────────────────────────────
printf '\n== summary ==\n'
printf 'PASS=%s FAIL=%s SKIP=%s\n' "$PASS" "$FAIL" "$SKIP"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS"
    exit 1
fi
printf '=== ALL TESTS PASSED ===\n'
exit 0
