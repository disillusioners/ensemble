#!/usr/bin/env bash
# tests/packs/pointer_alias_remedy_path_test.sh
#
# pointer-alias remedy PATH-RESOLUTION pin.
#
# The operator-facing pointer-alias warn names a remedy script. A STRING
# assertion is NOT enough: the named path must ACTUALLY RESOLVE in the frame
# the warning can be emitted from, and it must BE the repo's repair tool.
#
# CONTRACT (the operator's resolution rule — implemented verbatim below):
#   C1 the warn names the tool: the output contains the literal
#      `scripts/upgrade/pointer-alias-repair.sh`
#   C2 the warn states the ROOT the named path resolves against: the named
#      token is ABSOLUTE, OR the warn message contains the token `checkout`
#   C3 the named path, resolved per C2, EXISTS as a regular file
#      absolute -> [ -f "$named" ]; relative -> [ -f "<checkout-root>/$named" ]
#   C4 the resolved path IS the repo's repair tool (readlink -f equality)
#
# The captured "warn message" is the WHOLE captured output of the
# pointer_alias_assert_commit call — the frame the operator actually sees.
#
# FRAMES (both are real: the staged release payload ships the executor family
# — scripts/upgrade/lib.sh — but NOT the repair tool, so a warn emitted from
# a payload tree cannot resolve a bare relative path):
#   (A) CHECKOUT frame — the emitting lib.sh sits in a tree that HAS the
#       repair tool as its sibling.
#   (B) PAYLOAD  frame — the emitting lib.sh sits in a tree WITHOUT it; the
#       operator there must be told to run it from the ensemble checkout.
#
# LEG 1 CHECKOUT frame  — ABSENT arm + MIS-POINTED arm from the lib.sh under
#                         test; C1..C4 asserted for BOTH arms.
# LEG 2 PAYLOAD frame   — fake payload tree carrying ONLY scripts/upgrade/
#                         lib.sh (no repair tool): the fixture really lacks
#                         the tool (negative fixture assertion), the warn does
#                         NOT name a path that resolves inside the payload
#                         root, C1..C4 hold with the checkout root as the
#                         root, and the checkout-root-relative named path
#                         EXISTS.
# LEG 3 NEGATIVE CONTROL — a mutated lib.sh whose emitted remedy path names a
#                         file that does not exist => the SAME resolution
#                         assertion FAILS (the pack goes RED). Plus a
#                         synthetic control whose named path KEEPS the literal
#                         but does not exist => the resolution check (C3)
#                         fails on its own (a string check alone is not what
#                         is being asserted).
# LEG 4 self-check      — the pack's own resolution helper REJECTS a
#                         deliberately nonexistent path (and an output with no
#                         pointer-alias warn at all): the helper is not
#                         vacuous.
#
# Fences: mktemp FAKE install dirs only; per-variable POSTGRES_* scrub (never
# a glob); no live install contact; no daemon; no network; the live install
# path is refused as a fixture root.
#
# DEV SEAM: PA_REMEDY_LIB overrides the lib.sh under test (used to validate
# this pack against a scratch copy before the sibling fix lands). The tester
# lane runs the pack with the default (the repo's own scripts/upgrade/lib.sh).

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UPGRADE_DIR="$REPO_ROOT/scripts/upgrade"
REPO_REPAIR_TOOL="$UPGRADE_DIR/pointer-alias-repair.sh"
LIB_SH="${PA_REMEDY_LIB:-$UPGRADE_DIR/lib.sh}"
LIVE_INSTALL="/home/nea/agents-ensemble"

PASS=0
FAIL=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); }
_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  x $1"
    printf 'FAIL: %s\n' "$1" >&2
    if [ "$#" -ge 2 ]; then
        printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
    fi
    return 0
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}
assert_probe_rejects() {  # <name> <output-file> <checkout-root>
    local name="$1" out="$2" checkout="$3" probe rc
    probe="$(remedy_probe "$out" "$checkout")"; rc=$?
    if [ "$rc" -ne 0 ]; then
        _pass
    else
        _fail "$name" "the resolution assertion REJECTS" "it ACCEPTED: $(printf '%s' "$probe" | tr '\n' ' ')"
    fi
    return 0
}
assert_probe_accepts() {  # <name> <output-file> <checkout-root>
    local name="$1" out="$2" checkout="$3" probe rc
    probe="$(remedy_probe "$out" "$checkout")"; rc=$?
    if [ "$rc" -eq 0 ]; then
        _pass
    else
        _fail "$name" "the resolution assertion ACCEPTS" "it REJECTED: $(printf '%s' "$probe" | tr '\n' ' ')"
    fi
    return 0
}

# ── fences ────────────────────────────────────────────────────────────────
case "${TMPDIR:-/tmp}" in
    /home/nea/agents-ensemble*) echo "REFUSING live-shaped TMPDIR" >&2; exit 2 ;;
esac
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_SELF_ENV ENSEMBLE_UPGRADE_LIVE

# mktmp <tag> — a fixture root that is NEVER inside the live install.
mktmp() {
    local tag="$1" d
    d="$(mktemp -d -t "$tag.XXXXXX")" || { echo "mktemp failed" >&2; exit 2; }
    case "$d" in
        "$LIVE_INSTALL"*) echo "REFUSING live-shaped fixture root: $d" >&2; exit 2 ;;
    esac
    printf '%s' "$d"
}

# ── the resolution helper (the operator's rule) ───────────────────────────
# _hint_token <text> — the path token the message names (empty if none).
#   The token is the first whitespace-delimited run carrying the repair-tool
#   name; surrounding quotes/punctuation are stripped.
_hint_token() {
    printf '%s\n' "$1" \
        | grep -oE '[^[:space:]]*pointer-alias-repair[^[:space:]]*' \
        | head -1 | sed -e "s/^['\"(\[]*//" -e "s/['\"),:;]*\$//"
}

# _warn_line <output-file> — the pointer-alias warn line (the canonical one).
_warn_line() {
    grep -m1 -F 'pointer alias:' "$1" 2>/dev/null || true
}

# _named_from_output <output-file> — the path the captured message names:
#   the canonical warn line's token, else the first token of the message.
_named_from_output() {
    local out="$1" line named
    line="$(_warn_line "$out")"
    if [ -n "$line" ]; then
        named="$(_hint_token "$line")"
        if [ -n "$named" ]; then printf '%s' "$named"; return 0; fi
    fi
    _hint_token "$(cat "$out")"
}

# remedy_probe <output-file> <checkout-root>
#   Prints one line per contract check ("C<n> ok" / "C<n> FAIL — why") and
#   returns 0 iff C1..C4 ALL hold for the captured pointer-alias message.
remedy_probe() {
    local out="$1" checkout="$2"
    local named resolved expected
    local c1="fail" c2="fail" c3="fail" c4="fail"
    local r1="output does not name scripts/upgrade/pointer-alias-repair.sh"
    local r2="no repair-tool path token in the captured message"
    local r3="no resolved path to check"
    local r4="no resolved path to check"

    # C1 — the message names the tool (literal substring).
    if grep -Fq 'scripts/upgrade/pointer-alias-repair.sh' "$out" 2>/dev/null; then
        c1="ok"; r1=""
    fi
    # the named path: prefer the canonical warn line, else the first line of
    # the captured message that carries the tool name.
    named="$(_named_from_output "$out")"
    if [ -n "$named" ]; then
        r2=""
        case "$named" in
            /*)
                # absolute: resolves against itself
                c2="ok"; resolved="$named"
                ;;
            *)
                # relative: the message must STATE the root it resolves against
                if grep -qiF 'checkout' "$out" 2>/dev/null; then
                    c2="ok"; resolved="$checkout/$named"
                else
                    r2="named path '$named' is RELATIVE and the message states no root (no 'checkout' token)"
                fi
                ;;
        esac
        if [ -n "${resolved:-}" ]; then
            # a doubled 'scripts/upgrade/scripts/upgrade' segment is the
            # characteristic defect of an absolute path built from the lib
            # dir instead of the tree root — name it in the diagnostic.
            local doubled=""
            case "$resolved" in
                */scripts/upgrade/scripts/upgrade/*) doubled=" (the named path DOUBLES the scripts/upgrade segment — an absolute remedy path must be built from the TREE ROOT, not from the emitting lib.sh's dir)" ;;
            esac
            if [ -f "$resolved" ]; then
                c3="ok"; r3=""
            else
                r3="resolved path '$resolved' is not an existing regular file$doubled"
            fi
            expected="$checkout/scripts/upgrade/pointer-alias-repair.sh"
            if [ "$(readlink -f "$resolved" 2>/dev/null || echo '')" \
                = "$(readlink -f "$expected" 2>/dev/null || echo '')" ]; then
                c4="ok"; r4=""
            else
                r4="resolved path '$resolved' is NOT the repo repair tool '$expected'"
            fi
        fi
    fi

    printf 'C1 %s%s\n' "$c1" "${r1:+ — $r1}"
    printf 'C2 %s%s\n' "$c2" "${r2:+ — $r2}"
    printf 'C3 %s%s\n' "$c3" "${r3:+ — $r3}"
    printf 'C4 %s%s\n' "$c4" "${r4:+ — $r4}"
    [ "$c1$c2$c3$c4" = "okokokok" ]
}

# assert_contract <label> <output-file> <checkout-root> — 4 granular nodes
# (C1..C4) for one captured message.
assert_contract() {
    local label="$1" out="$2" checkout="$3"
    local probe c1 c2 c3 c4
    probe="$(remedy_probe "$out" "$checkout")" || true
    c1="$(printf '%s\n' "$probe" | sed -n 's/^C1 \(.*\)$/\1/p')"
    c2="$(printf '%s\n' "$probe" | sed -n 's/^C2 \(.*\)$/\1/p')"
    c3="$(printf '%s\n' "$probe" | sed -n 's/^C3 \(.*\)$/\1/p')"
    c4="$(printf '%s\n' "$probe" | sed -n 's/^C4 \(.*\)$/\1/p')"
    assert_eq "$label C1 names the repair tool" "ok" "$c1"
    assert_eq "$label C2 states the resolving root" "ok" "$c2"
    assert_eq "$label C3 named path resolves to a real file" "ok" "$c3"
    assert_eq "$label C4 resolved path IS the repo repair tool" "ok" "$c4"
}

# ── fixture helpers ───────────────────────────────────────────────────────
# make_install <dir> <journal-current> — releases/ + state.json.
make_install() {
    local d="$1" cur="$2"
    rm -rf "$d"
    mkdir -p "$d/releases/vA" "$d/releases/vB"
    printf '{"current":"%s","previous":null,"history":[]}\n' "$cur" > "$d/releases/state.json"
}

# run_assert_commit <install-dir> <lib> <journal-current> <alias|"__ABSENT__"> <out>
#   Sources <lib> and calls pointer_alias_assert_commit; all output -> <out>.
run_assert_commit() {
    local inst="$1" lib="$2" jcur="$3" alias="$4" out="$5"
    (
        export INSTALL_DIR="$inst"
        export REPO_ROOT="$REPO_ROOT"
        # shellcheck disable=SC1090
        . "$lib"
        if [ "$alias" != "__ABSENT__" ]; then
            ln -sfn "$alias" "$inst/releases/current"
        fi
        pointer_alias_assert_commit "vB" "$jcur"
    ) > "$out" 2>&1
    return 0
}

# ── PREFLIGHT ─────────────────────────────────────────────────────────────
assert_eq "P1 the repo ships the repair tool (the C4 anchor)" "yes" \
    "$([ -f "$REPO_REPAIR_TOOL" ] && echo yes || echo no)"
assert_eq "P2 the lib.sh under test exists" "yes" \
    "$([ -f "$LIB_SH" ] && echo yes || echo no)"

# ── LEG 1: CHECKOUT frame — ABSENT arm + MIS-POINTED arm ─────────────────
FIXT="$(mktmp pa-remedy-co)"
INST="$FIXT/install"
make_install "$INST" vB

# L1a — the alias is ABSENT (no releases/current symlink at all).
OUT="$FIXT/absent.out"
run_assert_commit "$INST" "$LIB_SH" "vB" "__ABSENT__" "$OUT"
if grep -Fq 'pointer alias:' "$OUT"; then _pass; else _fail "L1a the ABSENT arm fired" "a pointer-alias warn" "$(head -2 "$OUT" | tr '\n' ' ')"; fi
if grep -Fq 'is ABSENT' "$OUT"; then _pass; else _fail "L1a the ABSENT arm (releases/current ABSENT) fired" "is ABSENT" "$(grep -m1 -F 'pointer alias:' "$OUT")"; fi
assert_contract "L1a CHECKOUT/ABSENT" "$OUT" "$REPO_ROOT"

# L1b — the alias is MIS-POINTED (alias -> vA, journal current -> vB).
OUT="$FIXT/mispointed.out"
run_assert_commit "$INST" "$LIB_SH" "vB" "vA" "$OUT"
if grep -Fq 'pointer alias:' "$OUT"; then _pass; else _fail "L1b the MIS-POINTED arm fired" "a pointer-alias warn" "$(head -2 "$OUT" | tr '\n' ' ')"; fi
if grep -Fq "!= journal current 'vB'" "$OUT"; then _pass; else _fail "L1b the MIS-POINTED arm fired" "!= journal current 'vB'" "$(grep -m1 -F 'pointer alias:' "$OUT")"; fi
assert_contract "L1b CHECKOUT/MIS-POINTED" "$OUT" "$REPO_ROOT"
rm -rf "$FIXT"

# ── LEG 2: PAYLOAD frame — the staged payload ships lib.sh but NOT the tool ─
FIXT="$(mktmp pa-remedy-payload)"
PAYLOAD="$FIXT/payload"
mkdir -p "$PAYLOAD/scripts/upgrade"
cp "$LIB_SH" "$PAYLOAD/scripts/upgrade/lib.sh"
INST="$FIXT/install"
make_install "$INST" vB

# negative fixture assertion — the payload tree really lacks the repair tool.
assert_eq "L2 the payload fixture carries the lib.sh" "yes" \
    "$([ -f "$PAYLOAD/scripts/upgrade/lib.sh" ] && echo yes || echo no)"
assert_eq "L2 the payload fixture really LACKS the repair tool" "yes" \
    "$([ ! -e "$PAYLOAD/scripts/upgrade/pointer-alias-repair.sh" ] && echo yes || echo no)"
assert_eq "L2 no repair-tool file anywhere in the payload tree" "0" \
    "$(find "$PAYLOAD" -name 'pointer-alias-repair*' | wc -l | tr -d ' ')"

OUT="$FIXT/payload.out"
run_assert_commit "$INST" "$PAYLOAD/scripts/upgrade/lib.sh" "vB" "vA" "$OUT"
if grep -Fq 'pointer alias:' "$OUT"; then _pass; else _fail "L2 the payload frame emitted the pointer-alias warn" "a pointer-alias warn" "$(head -2 "$OUT" | tr '\n' ' ')"; fi

NAMED="$(_named_from_output "$OUT")"
PAYLOAD_REAL="$(readlink -f "$PAYLOAD")"
case "$NAMED" in
    "$PAYLOAD_REAL"/*)
        _fail "L2 the warn names a path inside the payload root" "a path outside $PAYLOAD_REAL" "$NAMED"
        ;;
    /*)
        # absolute: it is not inside the payload root
        _pass
        ;;
    "")
        _fail "L2 the warn names a path inside the payload root" "a named path" "<none>"
        ;;
    *)
        # relative: resolving it inside the payload root must NOT work
        if [ -e "$PAYLOAD_REAL/$NAMED" ]; then
            _fail "L2 the warn names a path inside the payload root" "a path outside $PAYLOAD_REAL" "$NAMED (resolves inside the payload)"
        else
            _pass
        fi
        ;;
esac

# C1..C4 with the CHECKOUT root as the root.
assert_contract "L2 PAYLOAD" "$OUT" "$REPO_ROOT"

# the checkout-root-relative named path EXISTS
REL_NAMED="$NAMED"
case "$REL_NAMED" in
    "$REPO_ROOT"/*) REL_NAMED="${REL_NAMED#"$REPO_ROOT"/}" ;;
esac
if [ -n "$REL_NAMED" ] && [ -f "$REPO_ROOT/$REL_NAMED" ]; then
    _pass
else
    _fail "L2 the checkout-root-relative named path EXISTS" "$REPO_ROOT/$REL_NAMED" "missing"
fi
rm -rf "$FIXT"

# ── LEG 3: NEGATIVE CONTROL — a mutated remedy path must go RED ──────────
FIXT="$(mktmp pa-remedy-mut)"

# L3a — mutate the emitted remedy path so it names a file that does not exist.
#       (a) the mutated lib.sh ALONE (no tool sibling -> the ABSENT shape)
LIBCOPY="$FIXT/lib-alone.sh"
cp "$LIB_SH" "$LIBCOPY"
if python3 - "$LIBCOPY" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
if 'pointer-alias-repair.sh' in s:
    s = s.replace('pointer-alias-repair.sh', 'pointer-alias-repair-DOES-NOT-EXIST.sh')
elif 'pointer-alias-repair' in s:
    s = s.replace('pointer-alias-repair', 'pointer-alias-repair-DOES-NOT-EXIST')
else:
    sys.exit(3)
open(p, 'w').write(s)
PY
then
    MUT_OK=yes
else
    MUT_OK=no
fi
assert_eq "L3a the remedy-path mutation anchor exists in the lib.sh under test" "yes" "$MUT_OK"

INST="$FIXT/install"
make_install "$INST" vB
OUT="$FIXT/mut-alone.out"
run_assert_commit "$INST" "$LIBCOPY" "vB" "vA" "$OUT"
if grep -Fq 'pointer alias:' "$OUT"; then _pass; else _fail "L3a the mutated run still emitted the pointer-alias warn (the rejection must be attributable)" "a pointer-alias warn" "$(head -2 "$OUT" | tr '\n' ' ')"; fi
assert_probe_rejects "L3a the mutated remedy path makes the resolution assertion FAIL (RED proven)" \
    "$OUT" "$REPO_ROOT"

# (b) the mutated lib.sh WITH the repair tool as its sibling (the PRESENT shape)
MUTTREE="$FIXT/tree"
mkdir -p "$MUTTREE/scripts/upgrade"
cp "$LIBCOPY" "$MUTTREE/scripts/upgrade/lib.sh"
ln -sfn "$REPO_REPAIR_TOOL" "$MUTTREE/scripts/upgrade/pointer-alias-repair.sh"
INST2="$FIXT/install2"
make_install "$INST2" vB
OUT="$FIXT/mut-tree.out"
run_assert_commit "$INST2" "$MUTTREE/scripts/upgrade/lib.sh" "vB" "vA" "$OUT"
if grep -Fq 'pointer alias:' "$OUT"; then _pass; else _fail "L3b the mutated run still emitted the pointer-alias warn (the rejection must be attributable)" "a pointer-alias warn" "$(head -2 "$OUT" | tr '\n' ' ')"; fi
assert_probe_rejects "L3b the mutated remedy path (tool-present shape) makes the resolution assertion FAIL (RED proven)" \
    "$OUT" "$REPO_ROOT"

# (c) synthetic control: the named path KEEPS the literal but does not exist
#     -> the existence check (C3) alone must reject it.
SYN="$FIXT/synthetic.out"
printf '%s\n' "pointer alias: releases/current is ABSENT while journal current='vB' (promoted=vB) — the release pointer is stranded; repair: bash /nonexistent-pa-root/scripts/upgrade/pointer-alias-repair.sh --install-dir $FIXT" > "$SYN"
assert_probe_rejects "L3c a named path that keeps the literal but does not exist is REJECTED (C3 is load-bearing)" \
    "$SYN" "$REPO_ROOT"
rm -rf "$FIXT"

# ── LEG 4: self-check — the helper is not vacuous ─────────────────────────
FIXT="$(mktmp pa-remedy-self)"

# (a) relative named path + a 'checkout' root statement, but the file is absent
SYN="$FIXT/rel-missing.out"
printf '%s\n' "pointer alias: releases/current is ABSENT while journal current='vB' (promoted=vB) — repair: bash scripts/upgrade/pointer-alias-repair-DOES-NOT-EXIST.sh --install-dir $FIXT — run it from the ensemble checkout" > "$SYN"
assert_probe_rejects "L4a the helper REJECTS a relative path that does not exist" \
    "$SYN" "$REPO_ROOT"

# (b) the relative path DOES exist under the checkout root -> the helper accepts
#     (the reject in (a) is the existence check, not a blanket refusal)
SYN="$FIXT/rel-present.out"
printf '%s\n' "pointer alias: releases/current is ABSENT while journal current='vB' (promoted=vB) — repair: bash scripts/upgrade/pointer-alias-repair.sh --install-dir $FIXT — run it from the ensemble checkout" > "$SYN"
assert_probe_accepts "L4b the helper ACCEPTS the same relative path when it exists under the checkout root" \
    "$SYN" "$REPO_ROOT"

# (c) an output with no pointer-alias warn at all -> rejected (no vacuous pass)
SYN="$FIXT/nothing.out"
printf '%s\n' "some unrelated upgrade log line" > "$SYN"
assert_probe_rejects "L4c the helper REJECTS an output with no pointer-alias warn" \
    "$SYN" "$REPO_ROOT"
rm -rf "$FIXT"

printf '\n== summary: %d passed, %d failed ==\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS"
    exit 1
fi
exit 0
