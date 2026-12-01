#!/usr/bin/env bash
# tests/packs/journal_tear_class_verdict_unit_test.sh
#
# PLAN §5.3 PIN 3 — "ONE AGREED VERDICT ACROSS BOTH FAMILIES", for every
# GENERATED tear class (plan §5.2, T1–T8), plus the two F2 defect-class
# fixtures (plan §5.4 pin 14).
#
# WHAT THIS PACK PINS (and what it deliberately does NOT):
#
#   * THE TOKEN IS THE PARITY SURFACE — NEVER THE rc (plan §3.1, C3).  The
#     three lanes have DIFFERENT rc vocabularies (the launcher's 3-value rc,
#     the python exit codes 0/1/2/78); the pin asserts TOKEN equality and
#     says NOTHING about rc equality across families.
#   * ALL THREE LANES RUN, ON EVERY VARIANT:
#       shell    — scripts/upgrade/lib.sh      `journal_verdict <path>`
#       daemon   — daemon/tools/upgrade_journal.py `journal_verdict(install_dir)`
#       launcher — launcher.sh                  `_js_journal_verdict <path>`
#     "A family that disagrees is a FAIL, not a skip" (plan §5.3 pin 3): the
#     pack COUNTS the families that actually ran and ASSERTS the count — a
#     family that silently skipped would leave the count short and turn the
#     pack RED.  A green sweep that skipped a file proves nothing.
#   * THE EXPECTATIONS ARE HARD-CODED, NOT RE-DERIVED.  The table below is
#     written out per variant (name -> token) from the plan's precedence
#     (P1–P5) and the plan's §5.2 class table.  The pack NEVER re-derives
#     an expectation with the same rules it is testing — a self-referential
#     pin is a copy of the implementation, not a pin.
#   * EXACTLY ONE TOKEN + "\n" ON STDOUT PER LANE, byte for byte (a token
#     with a stray byte, a missing newline, or a diagnostic on stdout is a
#     FAIL — the token surface is a byte contract).
#
# THE FIVE TOKENS (plan §3.1):
#   ok | ok-with-trailing-bytes | truncated | unbalanced | unavailable
#
# THE T5 EXEMPTION (plan §5.2, the ONE row where two tokens are legitimate):
#   T5 injects a NUL byte.  The two python families judge the PROCESSED
#   bytes (the NUL is DROPPED — the same domain corpus row G5 pins), so a
#   benign NUL leaves the document complete -> `ok`.  The LAUNCHER cannot
#   represent a NUL byte at all (bash command substitution drops it, and the
#   launcher refuses to guess) -> its verdict is UNKNOWN -> `unavailable`
#   (never a CONTENT verdict).  The exemption is ENCODED EXPLICITLY below:
#   it is asserted, labelled, AND negatively asserted (the launcher MUST NOT
#   answer a content verdict for a NUL row), and a CONTROL leg (the same
#   document WITHOUT the NUL) proves the launcher's `unavailable` is caused
#   by the NUL and not by the document.  T5 is NEVER skipped.
#
# THE F2 ROWS (plan §5.4 pin 14 — the fixture IS the defect class):
#   23-f2-unclosed-bracket-in-string -> `ok`       (the bracket sits inside a
#       CLOSED string; the document is complete JSON)
#   24-f2-eof-inside-string           -> `truncated` (P3: EOF inside a string
#       literal — the X1 rule's own row)
#   ...in ALL THREE lanes, with NO exemption.
#
# Usage: timeout 300 bash tests/packs/journal_tear_class_verdict_unit_test.sh
# FENCE: mktemp sandbox + FAKE_HOME + the escape guard (preflight_pack_common.sh).
#        The live install is NEVER touched; every byte is generated into the
#        sandbox.

set -u
PF_PACK_NAME="journal-tear-class-verdict"
. "$(cd "$(dirname "$0")/.." && pwd)/helpers/preflight_pack_common.sh"

pf_fence_init
trap pf_fence_cleanup EXIT

GEN="$PF_REPO_ROOT/tests/helpers/journal_fixture_corpus.py"
LIB="$PF_REPO_ROOT/scripts/upgrade/lib.sh"
LAUNCHER="$PF_REPO_ROOT/launcher.sh"
DAEMON_MOD="$PF_REPO_ROOT/daemon/tools/upgrade_journal.py"
PY=/usr/bin/python3
VAR="$PF_SB/variants"
LANE="$PF_SB/lane"
mkdir -p "$VAR" "$LANE"

[ -f "$GEN" ] || pf_die "tear-class generator missing: $GEN"
[ -f "$LIB" ] || pf_die "shell lane missing: $LIB"
[ -f "$LAUNCHER" ] || pf_die "launcher lane missing: $LAUNCHER"
[ -f "$DAEMON_MOD" ] || pf_die "daemon lane missing: $DAEMON_MOD"

# The five-token vocabulary (plan §3.1). A token outside this set is a FAIL.
TOKENS="ok ok-with-trailing-bytes truncated unbalanced unavailable"

# ── the lane runners ────────────────────────────────────────────────────────
# Each lane writes, per variant: <lane>/<name>.out (the RAW stdout bytes),
# <lane>/<name>.rc (the exit status) and <lane>/<name>.err (stderr).

lane_shell() {
    ( . "$LIB" >/dev/null 2>&1 || exit 90
      for f in "$VAR"/*.json; do
          b="$(basename "$f" .json)"
          journal_verdict "$f" > "$LANE/shell/$b.out" 2> "$LANE/shell/$b.err"
          printf '%s\n' "$?" > "$LANE/shell/$b.rc"
      done )
}

lane_launcher() {
    ( . "$LAUNCHER" >/dev/null 2>&1 || exit 90
      for f in "$VAR"/*.json; do
          b="$(basename "$f" .json)"
          _js_journal_verdict "$f" > "$LANE/launcher/$b.out" 2> "$LANE/launcher/$b.err"
          printf '%s\n' "$?" > "$LANE/launcher/$b.rc"
      done )
}

lane_daemon() {
    "$PY" - "$PF_REPO_ROOT" "$LANE/daemon" "$VAR" <<'PY'
import importlib.util
import sys
import types
from pathlib import Path

repo = Path(sys.argv[1])
outdir = Path(sys.argv[2])
vardir = Path(sys.argv[3])
outdir.mkdir(parents=True, exist_ok=True)

# The daemon lane is daemon/tools/upgrade_journal.py — loaded VERBATIM from
# the worktree.  It is loaded by path (not by `import daemon.tools...`) so
# the pack needs no third-party dependency: daemon/tools/__init__.py pulls in
# the whole tool registry, and daemon.constants (the only daemon import the
# module makes) is a leaf module by design.
sys.path.insert(0, str(repo))
pkg = types.ModuleType("daemon")
pkg.__path__ = [str(repo / "daemon")]
sys.modules["daemon"] = pkg
for name, rel in (
    ("daemon.constants", "daemon/constants.py"),
    ("daemon.tools.upgrade_journal", "daemon/tools/upgrade_journal.py"),
):
    spec = importlib.util.spec_from_file_location(name, repo / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
uj = sys.modules["daemon.tools.upgrade_journal"]

install = outdir / "install"
(install / "releases").mkdir(parents=True, exist_ok=True)
journal = install / "releases" / "state.json"
for f in sorted(vardir.glob("*.json")):
    journal.write_bytes(f.read_bytes())
    token = uj.journal_verdict(install)
    (outdir / (f.stem + ".out")).write_bytes((token + "\n").encode("utf-8"))
    (outdir / (f.stem + ".rc")).write_text("0\n", encoding="utf-8")
    (outdir / (f.stem + ".err")).write_text("", encoding="utf-8")
PY
}

# ── 1. the tear-class inventory (the corpus generator, via its CLI) ────────
#
# `journal_fixture_corpus.py --emit-class <C> --all` emits the class's whole
# variant list as TSV (name <TAB> sha256 <TAB> bytes); `--emit-class <C>
# --offset N` emits ONE variant's raw bytes on stdout.  The pack uses BOTH:
# the inventory names the variants, the offset emitter produces their bytes,
# and the sha256 of the emitted bytes is checked against the inventory — a
# variant whose bytes do not hash to the inventory entry is NOT that variant
# and is never asserted on.

knob_for() { # <class> <variant-name> -> the class's own offset knob
    case "$1" in
        T1|T2|T4|T5|T6) printf '%s' "${2##*-}" ;;
        T3) case "$2" in *brace*) printf '0' ;; *) printf '1' ;; esac ;;
        T7) printf '0' ;;
        T8) printf 'SWEEP' ;;
    esac
}

INV="$PF_SB/inventory.tsv"
: > "$INV"
for cls in T1 T2 T3 T4 T5 T6 T7 T8; do
    "$PY" "$GEN" --emit-class "$cls" --all > "$PF_SB/inv.$cls.tsv" \
        || pf_die "generator failed for class $cls"
    while IFS=$'\t' read -r name sha bytes; do
        [ -n "$name" ] || continue
        printf '%s\t%s\t%s\t%s\n' "$cls" "$name" "$sha" "$bytes" >> "$INV"
    done < "$PF_SB/inv.$cls.tsv"
done
# The variants whose bytes the CLI cannot emit: the T7 knob is IGNORED by the
# generator (`tear_class_bytes("T7", ...)` appends the newline and returns),
# so the second T7 inventory row (`T7-valid-newer`) has no offset that
# reproduces it.  The count AND the name are asserted, so a generator change
# that makes it reachable turns this pack RED (it must be re-adjudicated).
UNREACHABLE_NAME="T7-valid-newer"

MATERIALISED=0
UNREACHABLE=0
: > "$PF_SB/materialised.tsv"
: > "$PF_SB/unreachable.tsv"
while IFS=$'\t' read -r cls name sha bytes; do
    knob="$(knob_for "$cls" "$name")"
    f="$VAR/$name.json"
    if [ "$knob" = "SWEEP" ]; then
        # T8's inventory name carries the QUOTE OFFSET, not the quote INDEX
        # (the class's own knob).  Sweep the knob space and take the variant
        # whose bytes hash to the inventory entry.
        for k in $(seq 0 40); do
            "$PY" "$GEN" --emit-class "$cls" --offset "$k" > "$f.cand" 2>/dev/null
            if [ "$(pf_sha256 "$f.cand")" = "$sha" ]; then
                mv "$f.cand" "$f"
                break
            fi
        done
    else
        "$PY" "$GEN" --emit-class "$cls" --offset "$knob" > "$f" 2>/dev/null
    fi
    if [ -f "$f" ] && [ "$(pf_sha256 "$f")" = "$sha" ]; then
        MATERIALISED=$((MATERIALISED + 1))
        printf '%s\t%s\t%s\n' "$cls" "$name" "$sha" >> "$PF_SB/materialised.tsv"
    else
        rm -f "$f" "$f.cand"
        UNREACHABLE=$((UNREACHABLE + 1))
        printf '%s\t%s\n' "$cls" "$name" >> "$PF_SB/unreachable.tsv"
        printf '%s\n' "$name" > "$PF_SB/unreachable.name"
    fi
done < "$INV"

# The F2 rows + the G5 row + the T5 control join the variant space.
cp "$PF_FIXTURES/23-f2-unclosed-bracket-in-string.json" "$VAR/23-f2-unclosed-bracket-in-string.json"
cp "$PF_FIXTURES/24-f2-eof-inside-string.json" "$VAR/24-f2-eof-inside-string.json"
cp "$PF_FIXTURES/G5-processed-bytes-divergence.json" "$VAR/G5-processed-bytes-divergence.json"
# the T5 CONTROL: the very same base document WITHOUT the NUL — the launcher
# must answer `ok` for it (proving its `unavailable` on the T5 rows is
# caused by the NUL byte and not by the document's shape).
"$PY" "$GEN" --emit-class T7 --offset 0 > "$VAR/T5-control-no-nul.json"

# The banner reads ONE file (the inventory, $INV): the per-class TSVs
# ($PF_SB/inv.<cls>.tsv) are EIGHT files, so a glob redirect over them is
# AMBIGUOUS and bash emits a stderr diagnostic on every run of a registered
# pack — a diagnostic nobody reads is a skip wearing a costume.  The class
# count comes from the inventory itself; the variant count is the counted
# $MATERIALISED, not a re-derivation.
printf '== journal tear-class verdict: %s classes, %s variants materialised ==\n' \
    "$(cut -f1 "$INV" | sort -u | wc -l | tr -d ' ')" "$MATERIALISED"

# ── 2. run the three lanes ─────────────────────────────────────────────────

mkdir -p "$LANE/shell" "$LANE/launcher" "$LANE/daemon"
lane_shell    || pf_die "the shell lane runner failed"
lane_launcher || pf_die "the launcher lane runner failed"
lane_daemon   || pf_die "the daemon lane runner failed"

# ── 3. the hard-coded expectation table ────────────────────────────────────
#
# variant-name <TAB> expected-token <TAB> launcher-token <TAB> citation
#
# The expected token comes from the plan's §5.2 class table + the §3.1
# precedence; it is written out HERE, per variant, and never re-derived from
# the lanes under test.

cat > "$PF_SB/expect.tsv" <<'EXPECT'
T1-at-bracket-000084	unbalanced	unbalanced	P4: the cut leaves an UNCLOSED OPENER outside a string
T1-at-quote-000009	truncated	truncated	P3: the cut leaves the string literal unterminated (EOF in a string)
T1-in-string-000003	truncated	truncated	P3: the cut is INSIDE a string literal
T1-out-of-string-000020	unbalanced	unbalanced	P4: the cut leaves an unclosed opener outside a string
T1-at-quarter-000099	truncated	truncated	P3: the cut lands inside a string literal
T1-at-half-000199	truncated	truncated	P3: the cut lands inside a string literal
T1-at-three-quarters-000298	unbalanced	unbalanced	P4: the cut leaves an unclosed opener outside a string
T2-fragment-0	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, trailing bytes follow (F1)
T2-fragment-1	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, trailing bytes follow (F1)
T2-fragment-2	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, trailing bytes follow (F1)
T3-stray-brace	ok-with-trailing-bytes	ok-with-trailing-bytes	P2 (plan §5.2 T3 CHANGED): the prefix parses, so P2 wins; the stray closer is trailing bytes
T3-stray-bracket	ok-with-trailing-bytes	ok-with-trailing-bytes	P2 (plan §5.2 T3 CHANGED): the prefix parses, so P2 wins; the stray closer is trailing bytes
T4-head-of-newer-000001	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T4-head-of-newer-000016	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T4-head-of-newer-000064	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T4-head-of-newer-000199	ok-with-trailing-bytes	ok-with-trailing-bytes	P2: a complete JSON value parsed, the head of a newer document follows
T5-nul-at-start-000000	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-quarter-000099	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-half-000199	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-three-quarters-000298	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-at-last-byte-000397	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T5-nul-in-string-000003	ok	unavailable	T5 EXEMPTION: the NUL is DROPPED by the processed-bytes domain (the document stays complete)
T6-split-utf8-000278	truncated	truncated	P3: the cut is inside a multi-byte sequence, inside a string literal
T6-split-utf8-000279	truncated	truncated	P3: the cut is inside a multi-byte sequence, inside a string literal
T6-split-utf8-000282	truncated	truncated	P3: the cut is inside a multi-byte sequence, inside a string literal
T7-valid	ok	ok	P2: a complete document plus a trailing newline (a newline is NOT trailing bytes)
T8-eof-in-string-000009	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
T8-eof-in-string-000019	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
T8-eof-in-string-000243	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
T8-eof-in-string-000394	truncated	truncated	P3: the string's closing quote is removed -> EOF inside a string (the X1 row)
EXPECT

# The F2 rows + the G5 row + the T5 control, in the same shape.
cat >> "$PF_SB/expect.tsv" <<'EXPECT'
23-f2-unclosed-bracket-in-string	ok	ok	F2-a: the unclosed bracket sits inside a CLOSED string; the document is complete JSON
24-f2-eof-inside-string	truncated	truncated	F2-b (the X1 row): EOF inside a string literal
G5-processed-bytes-divergence	truncated	unavailable	T5 escape shape (corpus G5): the NUL lands on an escape -> the string never closes
T5-control-no-nul	ok	ok	T5 CONTROL: the same document WITHOUT the NUL -> all three lanes answer ok
EXPECT

# ── 4. the assertions ──────────────────────────────────────────────────────

ASSERTIONS=0
FAMILY_RUNS=0
CLASSES_SEEN=""

assert_token() { # <label> <lane> <variant> <expected> <out-file>
    local label="$1" lane="$2" variant="$3" want="$4" out="$5"
    local got bytes
    got="$(cat "$out" 2>/dev/null)"
    bytes="$(pf_bytes "$out")"
    if [ "$got" != "$want" ]; then
        pf_bad "$label: $variant — $lane token '$got' != expected '$want'"
        return 1
    fi
    if [ "$bytes" != "$(( ${#want} + 1 ))" ]; then
        pf_bad "$label: $variant — $lane stdout is $bytes B (want $(( ${#want} + 1 )) B: exactly one token + a newline)"
        return 1
    fi
    if [ "$(tail -c 1 "$out" | od -An -c | tr -d ' \n')" != "\\n" ]; then
        pf_bad "$label: $variant — $lane stdout does not end with a newline"
        return 1
    fi
    case " $TOKENS " in
        *" $want "*) : ;;
        *) pf_bad "$label: $variant — $lane token '$want' is OUTSIDE the five-token vocabulary"
           return 1 ;;
    esac
    ASSERTIONS=$((ASSERTIONS + 1))
    return 0
}

printf '\n-- A. the three lanes on every generated tear class --\n'
while IFS=$'\t' read -r name want want_l citation; do
    [ -n "$name" ] || continue
    for lane in shell daemon launcher; do
        out="$LANE/$lane/$name.out"
        FAMILY_RUNS=$((FAMILY_RUNS + 1))
        if [ ! -f "$out" ]; then
            pf_bad "verdict $name: the $lane lane produced NO output (a family that skipped is a FAIL, not a pass)"
            continue
        fi
        want_lane="$want"
        [ "$lane" = "launcher" ] && want_lane="$want_l"
        assert_token "verdict $name" "$lane" "$name" "$want_lane" "$out"
    done
    # the shell and the daemon families must agree TOKEN-FOR-TOKEN (the
    # parity surface).  The launcher is compared against ITS documented
    # structurally-equivalent token above (the T5 exemption lives there).
    if [ -f "$LANE/shell/$name.out" ] && [ -f "$LANE/daemon/$name.out" ]; then
        s="$(cat "$LANE/shell/$name.out")"; d="$(cat "$LANE/daemon/$name.out")"
        if [ "$s" = "$d" ]; then
            pf_ok "verdict $name: shell='$s' daemon='$d' launcher='$(cat "$LANE/launcher/$name.out" 2>/dev/null)' — $citation"
        else
            pf_bad "verdict $name: the shell family says '$s' and the daemon family says '$d' — the TOKEN is the parity surface"
        fi
    fi
done < "$PF_SB/expect.tsv"

# ── 5. the T5 exemption, asserted EXPLICITLY (never skipped) ───────────────

printf '\n-- B. the T5 exemption (asserted, labelled, never skipped) --\n'
T5_ROWS=0
while IFS=$'\t' read -r cls name sha bytes; do
    [ "$cls" = "T5" ] || continue
    T5_ROWS=$((T5_ROWS + 1))
    st="$(cat "$LANE/shell/$name.out" 2>/dev/null)"
    dt="$(cat "$LANE/daemon/$name.out" 2>/dev/null)"
    lt="$(cat "$LANE/launcher/$name.out" 2>/dev/null)"
    if [ "$st" = "ok" ] && [ "$dt" = "ok" ]; then
        pf_ok "T5 $name: the python families judge the PROCESSED bytes (the NUL is dropped) -> 'ok' on both"
    else
        pf_bad "T5 $name: the python families must both say 'ok' on a benign NUL (shell='$st' daemon='$dt')"
    fi
    if [ "$lt" = "unavailable" ]; then
        pf_ok "T5 $name: the launcher cannot represent a NUL byte -> 'unavailable' (the verdict is UNKNOWN, never a content verdict)"
    else
        pf_bad "T5 $name: the launcher must say 'unavailable' on a NUL row (it said '$lt')"
    fi
    case "$lt" in
        ok|ok-with-trailing-bytes|truncated|unbalanced)
            pf_bad "T5 $name: the launcher answered a CONTENT verdict ('$lt') — the exemption is void" ;;
    esac
done < "$PF_SB/materialised.tsv"
[ "$T5_ROWS" -eq 6 ] \
    && pf_ok "the T5 exemption covers all 6 generated NUL variants" \
    || pf_bad "the T5 exemption covered $T5_ROWS variants, want 6"

# the CONTROL: the same document without the NUL -> the launcher CAN answer
ctl="$(cat "$LANE/launcher/T5-control-no-nul.out" 2>/dev/null)"
[ "$ctl" = "ok" ] \
    && pf_ok "the T5 control (the same document without the NUL) -> the launcher answers 'ok': its 'unavailable' is caused by the NUL, not by the document" \
    || pf_bad "the T5 control did not answer 'ok' in the launcher lane (it said '$ctl')"

# ── 6. the counts (a pin that skips is not a pin) ──────────────────────────

printf '\n-- C. counts --\n'
[ "$MATERIALISED" -eq 30 ] \
    && pf_ok "30 tear-class variants materialised (31 inventory rows - 1 CLI-unreachable)" \
    || pf_bad "$MATERIALISED tear-class variants materialised, want 30"
[ "$UNREACHABLE" -eq 1 ] \
    && pf_ok "exactly 1 inventory row is not byte-reachable through the generator CLI ($UNREACHABLE_NAME: the T7 knob is ignored)" \
    || pf_bad "$UNREACHABLE inventory rows are not byte-reachable through the CLI, want 1"
grep -qx "$UNREACHABLE_NAME" "$PF_SB/unreachable.name" 2>/dev/null \
    && pf_ok "the CLI-unreachable inventory row is $UNREACHABLE_NAME (named, not just counted)" \
    || pf_bad "the CLI-unreachable inventory row is not $UNREACHABLE_NAME: $(tr '\n' ' ' < "$PF_SB/unreachable.tsv")"
# the class families are the TEAR CLASSES (T1..T8) — derived from the
# generator's own inventory, not from the expectation names (the F2/G5/control
# rows are NOT tear classes and must not be counted as families).
CLASSES_SEEN=""
while IFS=$'\t' read -r cls name sha; do
    case "$CLASSES_SEEN" in *" $cls "*) : ;; *) CLASSES_SEEN="$CLASSES_SEEN $cls " ;; esac
done < "$PF_SB/materialised.tsv"
case " $CLASSES_SEEN " in
    *" T1 "*" T2 "*" T3 "*" T4 "*" T5 "*" T6 "*" T7 "*" T8 "*) : ;;
    *) pf_bad "the class families that ran are [$CLASSES_SEEN] — all of T1..T8 must run" ;;
esac
[ "$(printf '%s' "$CLASSES_SEEN" | wc -w)" -eq 8 ] \
    && pf_ok "all 8 tear-class families ran (T1..T8)" \
    || pf_bad "$(printf '%s' "$CLASSES_SEEN" | wc -w) tear-class families ran, want 8"
# 34 expectations x 3 lanes
[ "$FAMILY_RUNS" -eq 102 ] \
    && pf_ok "102 lane runs happened (34 expectations x 3 families)" \
    || pf_bad "$FAMILY_RUNS lane runs happened, want 102 (34 expectations x 3 families)"
[ "$ASSERTIONS" -ge 90 ] \
    && pf_ok "$ASSERTIONS byte-level token assertions passed" \
    || pf_bad "only $ASSERTIONS byte-level token assertions passed, want >= 90"

pf_summary
