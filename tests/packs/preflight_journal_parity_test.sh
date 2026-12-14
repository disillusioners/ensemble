#!/usr/bin/env bash
# tests/packs/preflight_journal_parity_test.sh
#
# SC2 / AC1 / AC2 / AC3 / AC12 / AC13 / AC14 / AC17 — the DIFFERENTIAL
# harness for the O(N) journal read helper (scripts/upgrade/journal_read.py).
#
# The oracle is the BASE bash scanner itself, extracted VERBATIM from the
# pinned rev's lib.sh (`PF_BASE_REV`), not re-typed and not re-read. Every
# assertion is old-vs-new on the same input:
#
#   verdict parity          rc identical, stdout BYTE-identical, stderr class
#                           identical (the NUL-drop warning is a bash script
#                           name/line artifact => matched by class)
#   `sub` parity            _json_sub output bytes identical
#   `update` parity         the resulting JOURNAL BYTES identical, including
#                           the duplicate-key corruption (BASE-bug-preserving)
#   adjacency legs          duplicate-key exact bytes, NUL-adjacent-to-backslash,
#                           4-byte-emoji escape skip, trailing-newline strip
#   locale invariance       case 22 under C / C.UTF-8 / en_US.UTF-8
#   single read             structural (one open() in the read path) +
#                           concurrent atomic-replace race (never a torn view)
#
# ── THE C2-b RE-CUT (plan §5.4, C2-b) ───────────────────────────────────────
#
# "cmp_verify cannot assert NEW ≡ BASE on rows whose semantics this change
# deliberately alters.  Leaving it as-is turns the fix red on its own parity
# pack for the *right* reason and the *wrong* signal."
#
# The plan's §3.1 change set replaces the balance-scan reader with a REAL JSON
# parse of the longest valid prefix (the P2 precedence) and REQUIRES the
# trailing-bytes class to be reported LOUDLY.  Rows whose semantics that
# change alters therefore CANNOT satisfy the BASE differential any more.  The
# pack is re-cut into THREE explicit row classes — the classification was
# DERIVED EMPIRICALLY (BASE and NEW run over every row; the verdict is
# whatever the two actually do), not assumed:
#
#   class A — BASE-differential, STRICT (unchanged): rc + stdout sha + stderr
#             class + stderr bytes are all identical.  The pin keeps its full
#             strength here.
#   class B — BASE-differential on rc + stdout bytes; the STDERR delta is the
#             plan's REQUIRED loud trailing-bytes report (the trailing bytes
#             must now be REPORTED — count + first/last bytes).  The BASE
#             comparison is narrowed to the unaffected part and the affected
#             part is pinned separately.
#   class C — verdict-differential: the BASE comparison NO LONGER applies.
#             The NEW expectation is pinned EXPLICITLY (the expected verdict
#             TOKEN + the expected rc + the expected stdout bytes + the
#             expected stderr class), with the plan's citation per row.
#
# THE CLASSIFICATION MUST BE COMPLETE: an unclassified row is a FAIL (a new
# corpus row forces an explicit adjudication — it is never silently swept
# into the BASE differential).
#
# Usage: bash tests/packs/preflight_journal_parity_test.sh

set -u
PF_PACK_NAME="preflight-journal-parity"
. "$(cd "$(dirname "$0")/.." && pwd)/helpers/preflight_pack_common.sh"

pf_fence_init
trap pf_fence_cleanup EXIT

HELPER="$PF_REPO_ROOT/scripts/upgrade/journal_read.py"
SPLICE="$PF_REPO_ROOT/scripts/upgrade/journal_splice.py"
PY=/usr/bin/python3
ORACLE="$PF_SB/oracle.sh"
pf_base_oracle "$ORACLE"
[ -f "$HELPER" ] || pf_die "helper missing: $HELPER"

printf '%s\n' "== oracle: BASE bodies from $PF_BASE_REV =="
printf '%s\n' "== helper: $HELPER ($($PY "$HELPER" --probe)) =="

# ── helpers -----------------------------------------------------------------

# base_verify <fixture> -> sets BV_RC / BV_SHA / BV_LEN / BV_CLASS / BV_OUT
base_verify() {
    local f="$1" out="$PF_SB/bv.out" err="$PF_SB/bv.err"
    "$ORACLE" verify "$f" > "$out" 2> "$err"
    BV_RC=$?
    BV_LEN="$(pf_bytes "$out")"
    BV_SHA="$(pf_sha256 "$out")"
    BV_CLASS="$(pf_stderr_class "$err")"
    BV_STDERR="$(pf_stderr_without_nul_warning "$err")"
}

# new_verify <fixture> -> sets NV_*
new_verify() {
    local f="$1" out="$PF_SB/nv.out" err="$PF_SB/nv.err"
    "$PY" "$HELPER" verify "$f" > "$out" 2> "$err"
    NV_RC=$?
    NV_LEN="$(pf_bytes "$out")"
    NV_SHA="$(pf_sha256 "$out")"
    NV_CLASS="$(pf_stderr_class "$err")"
    NV_STDERR="$(pf_stderr_without_nul_warning "$err")"
}

cmp_verify() {
    local f="$1" name; name="$(basename "$f" .json)"
    base_verify "$f"
    new_verify "$f"
    if [ "$BV_RC" = "$NV_RC" ] && [ "$BV_SHA" = "$NV_SHA" ] && [ "$BV_CLASS" = "$NV_CLASS" ] \
       && [ "$BV_STDERR" = "$NV_STDERR" ]; then
        pf_ok "verify parity: $name (rc=$BV_RC len=$BV_LEN out=${BV_SHA:0:12} stderr=$BV_CLASS)"
    else
        pf_bad "verify parity: $name  BASE(rc=$BV_RC len=$BV_LEN sha=${BV_SHA:0:12} cls=$BV_CLASS) vs NEW(rc=$NV_RC len=$NV_LEN sha=${NV_SHA:0:12} cls=$NV_CLASS) stderr[$BV_STDERR|$NV_STDERR]"
    fi
}

# ── the C2-b re-cut: three explicit row classes ────────────────────────────
#
# new_verdict <fixture> -> sets NV_TOKEN (the helper's `verdict` verb: the
# shared five-token verdict surface, plan §3.1).  The TOKEN is the parity
# surface; the rc is a coarse transport.
new_verdict() {
    local f="$1"
    NV_TOKEN="$("$PY" "$HELPER" verdict "$f" 2>/dev/null | head -1)"
}

# cmp_verify_loud — class B: the BASE differential still holds for rc + stdout
# bytes; the STDERR delta is the plan's REQUIRED loud trailing-bytes report.
cmp_verify_loud() {
    local f="$1" name; name="$(basename "$f" .json)"
    local want_sub; want_sub="${ROW_SUB[$name]}"
    base_verify "$f"
    new_verify "$f"
    if [ "$BV_RC" != "$NV_RC" ] || [ "$BV_SHA" != "$NV_SHA" ]; then
        pf_bad "verify parity (loud class): $name — the rc/stdout differential changed (BASE rc=$BV_RC sha=${BV_SHA:0:12} vs NEW rc=$NV_RC sha=${NV_SHA:0:12})"
        return 0
    fi
    if ! grep -qF "$want_sub" "$PF_SB/nv.err" 2>/dev/null; then
        pf_bad "verify parity (loud class): $name — the NEW lane did NOT report the trailing bytes (stderr: $(head -1 "$PF_SB/nv.err"))"
        return 0
    fi
    if grep -qF "$want_sub" "$PF_SB/bv.err" 2>/dev/null; then
        pf_bad "verify parity (loud class): $name — the BASE oracle reported the trailing bytes too (the BASE differential is supposed to be silent there)"
        return 0
    fi
    pf_ok "verify parity (loud class): $name (BASE rc=$BV_RC sha=${BV_SHA:0:12} == NEW; NEW reports the trailing bytes LOUDLY)"
}

# cmp_verify_new — class C: the BASE comparison no longer applies; the NEW
# expectation is pinned EXPLICITLY (token + rc + stdout bytes + stderr class
# + the required substring).
cmp_verify_new() {
    local f="$1" name; name="$(basename "$f" .json)"
    local want_tok want_rc want_sha want_cls want_sub
    want_tok="${ROW_TOKEN[$name]}"; want_rc="${ROW_RC[$name]}"; want_sha="${ROW_SHA[$name]}"
    want_cls="${ROW_CLS[$name]}"; want_sub="${ROW_SUB[$name]}"
    new_verify "$f"
    new_verdict "$f"
    if [ "$NV_TOKEN" != "$want_tok" ]; then
        pf_bad "verify verdict (NEW-pinned): $name — the verdict token is '$NV_TOKEN', want '$want_tok' (${ROW_WHY[$name]})"
        return 0
    fi
    if [ "$NV_RC" != "$want_rc" ]; then
        pf_bad "verify verdict (NEW-pinned): $name — the rc is $NV_RC, want $want_rc (${ROW_WHY[$name]})"
        return 0
    fi
    if [ "$NV_SHA" != "$want_sha" ]; then
        pf_bad "verify verdict (NEW-pinned): $name — the stdout sha is ${NV_SHA:0:12}, want ${want_sha:0:12} (${ROW_WHY[$name]})"
        return 0
    fi
    case "$want_cls" in
        *'*') case "$NV_CLASS" in ${want_cls}*) : ;; *)
                pf_bad "verify verdict (NEW-pinned): $name — the stderr class is '$NV_CLASS', want the prefix '$want_cls' (${ROW_WHY[$name]})"
                return 0 ;; esac ;;
        *)   if [ "$NV_CLASS" != "$want_cls" ]; then
                pf_bad "verify verdict (NEW-pinned): $name — the stderr class is '$NV_CLASS', want '$want_cls' (${ROW_WHY[$name]})"
                return 0
            fi ;;
    esac
    if [ -n "$want_sub" ] && ! grep -qF "$want_sub" "$PF_SB/nv.err" 2>/dev/null; then
        pf_bad "verify verdict (NEW-pinned): $name — stderr does not carry '$want_sub' (${ROW_WHY[$name]})"
        return 0
    fi
    pf_ok "verify verdict (NEW-pinned): $name (token=$NV_TOKEN rc=$NV_RC sha=${NV_SHA:0:12} stderr=$NV_CLASS) — ${ROW_WHY[$name]}"
}

# cmp_row — dispatch one row through its CLASS.  An unclassified row is a
# FAIL: a new corpus row must be adjudicated explicitly, never silently swept
# into the BASE differential.
cmp_row() {
    local f="$1" name klass; name="$(basename "$f" .json)"
    klass="${ROW_CLASS[$name]:-}"
    case "$klass" in
        A) cmp_verify "$f" ;;
        B) cmp_verify_loud "$f" ;;
        C) cmp_verify_new "$f" ;;
        "") pf_bad "verify parity: $name — the row is UNCLASSIFIED (the C2-b re-cut demands an explicit class: A/B/C)" ;;
    esac
}

# ── phase A: verdict + stdout-byte parity (25 byte-level rows) --------------
#
# THE ROW CLASSIFICATION (plan §5.4 C2-b) — derived EMPIRICALLY: BASE and NEW
# were run over every row and the verdict is what the two actually do.  The
# expected token / rc / stdout bytes of every verdict-differential row are
# pinned HERE, explicitly, with the plan's citation.
#
#   class A — the BASE differential still holds in full (rc + stdout sha +
#            stderr class + stderr bytes).
#   class B — the BASE differential still holds for rc + stdout bytes; the
#            stderr delta is the plan's REQUIRED loud trailing-bytes report.
#   class C — the BASE comparison no longer applies: the row's semantics
#            changed, so the NEW expectation is pinned explicitly.
#
# fields: class|row|token|rc|stdout_sha|stderr_class(required)|substring|why
#   stderr_class  "malformed" / "nul-warning" — exact; "other:*" — a prefix
#                 match (the loud report's first line carries the path).

declare -A ROW_CLASS ROW_TOKEN ROW_RC ROW_SHA ROW_CLS ROW_SUB ROW_WHY
PF_ROW_A=0; PF_ROW_B=0; PF_ROW_C=0

pf_row() { # <class> <row> <token> <rc> <sha> <cls> <substr> <why>
    ROW_CLASS["$2"]="$1"
    ROW_TOKEN["$2"]="$3"; ROW_RC["$2"]="$4"; ROW_SHA["$2"]="$5"
    ROW_CLS["$2"]="$6";  ROW_SUB["$2"]="$7"; ROW_WHY["$2"]="$8"
    case "$1" in
        A) PF_ROW_A=$((PF_ROW_A + 1)) ;;
        B) PF_ROW_B=$((PF_ROW_B + 1)) ;;
        C) PF_ROW_C=$((PF_ROW_C + 1)) ;;
    esac
}

EMPTY_SHA="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

# ── class A: the BASE differential is UNCHANGED (the pin keeps its strength) ─
pf_row A 01-canonical-empty-journal      "" "" "" "" "" "a complete journal — unchanged"
pf_row A 02-live-shaped-journal         "" "" "" "" "" "a complete journal — unchanged"
pf_row A 03-empty-file                  "" "" "" "" "" "an empty journal — both refuse"
pf_row A 04-truncated-mid-object         "" "" "" "" "" "torn mid-object — both refuse"
pf_row A 05-truncated-mid-array          "" "" "" "" "" "torn mid-array — both refuse"
pf_row A 06-unterminated-string         "" "" "" "" "" "EOF inside a string — both refuse"
pf_row A 07-escaped-quote-in-string      "" "" "" "" "" "an escaped quote — both accept"
pf_row A 09-braces-inside-string         "" "" "" "" "" "braces inside a string — both accept"
pf_row A 10-multibyte-utf8              "" "" "" "" "" "multibyte UTF-8 — both accept"
pf_row A 11-invalid-utf8                "" "" "" "" "" "invalid UTF-8 (the byte-domain carve-out) — both accept"
pf_row A 14-top-level-array             "" "" "" "" "" "a top-level array — both accept"
pf_row A 17-newline-only                "" "" "" "" "" "a newline only — both refuse"
pf_row A 20-nul-inside-string           "" "" "" "" "" "a NUL inside a string (dropped by the processed domain) — both accept"
pf_row A 21-duplicate-key               "" "" "" "" "" "duplicate keys — both accept (the BASE-bug-preserving corruption)"
pf_row A 23-f2-unclosed-bracket-in-string "" "" "" "" "" "F2-a: the bracket is inside a CLOSED string — both accept"
pf_row A 24-f2-eof-inside-string         "" "" "" "" "" "F2-b: EOF inside a string — both refuse"
pf_row A G5-processed-bytes-divergence   "" "" "" "" "" "the NUL-on-an-escape shape — both refuse"

# ── class B: the BASE differential on rc + stdout; the loud report pinned ───
pf_row B 08-trailing-backslash-outside-string ok-with-trailing-bytes 0 \
    "2970fe58e826e9067b1d043a1745fd4f6330a10fe74637e895eceafc8c42e43d" "other:*" "TRAILING BYTES" \
    "plan §3.1: ok-with-trailing-bytes is TOLERATED with a LOUD warning — the trailing bytes must be REPORTED (count + first/last); BASE's balance scanner never reported them"
pf_row B 18-trailing-garbage-bracefree ok-with-trailing-bytes 0 \
    "8b9da452abec1b94eb56ed133069194cae84b880591ce5b1b76568a424f9dd84" "other:*" "TRAILING BYTES" \
    "plan §3.1: the F1 trailing-bytes class must be reported LOUDLY (the valid prefix is used, the trailing bytes are reported)"

# ── class C: verdict-differential — the NEW expectation is pinned ──────────
pf_row C 12-single-quoted-pseudo-json truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2: the REAL JSON parse refuses single-quoted pseudo-JSON (the balance scanner accepted it) — a balanced-but-not-a-document is P5 truncated"
pf_row C 13-trailing-comma truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2: a trailing comma is not JSON — the real parse refuses it (P5 truncated), the balance scanner accepted it"
pf_row C 15-binary-garbage-no-braces truncated 1 "$EMPTY_SHA" "nul-warning" "MALFORMED" \
    "plan §3.1 P2 + §5.2's byte-domain note: the NUL is dropped by the processed domain (the NUL warning is unchanged) but binary garbage is not a document — P5 truncated"
pf_row C 16-whitespace-only truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2: whitespace is not a JSON value — P5 truncated (the balance scanner accepted it)"
pf_row C 19-trailing-garbage-with-brace ok-with-trailing-bytes 0 \
    "74ca86c1049af062d8afa771d25d8789fe4a019cda418e58cf7d7d3c58ac78cb" "other:*" "TRAILING BYTES" \
    "plan §5.2 T3 CHANGED: the prefix parses, so P2 wins — the stray closer is TRAILING BYTES (was unbalanced). The valid prefix is still printed, loudly"
pf_row C 22-escape-then-multibyte truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2: a backslash followed by a non-escape byte is an INVALID JSON escape — the real parse refuses it. §5.2's byte-domain note carves out only the invalid-UTF-8 case (row 11), not an invalid escape"

# ── the scratch adjacency rows (the same three classes) ────────────────────
pf_row B bs-outside ok-with-trailing-bytes 0 \
    "2970fe58e826e9067b1d043a1745fd4f6330a10fe74637e895eceafc8c42e43d" "other:*" "TRAILING BYTES" \
    "plan §3.1: a trailing backslash after the root close is the F1 trailing-bytes class — tolerated on read, reported loudly"
pf_row A bs-inside "" "" "" "" "" "a backslash at EOF inside a string — both refuse"
pf_row C emoji truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2: a backslash followed by the lead byte of a 4-byte emoji is an INVALID JSON escape — the real parse refuses it"
pf_row C esc-noparse truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2/P4-P5: the escaped quote keeps the literal open past the brace (the brace is INSIDE the string), so there is no complete parse and no EOF inside a string — the string-aware scan says balanced — P5 truncated. MUTATION-SENSITIVE: the scan's escape skip decides this row"
pf_row C inv-esc truncated 1 "$EMPTY_SHA" "malformed" "MALFORMED" \
    "plan §3.1 P2: a backslash followed by an invalid-UTF-8 byte is an INVALID JSON escape — the real parse refuses it (the surrogateescape tolerance covers the ENCODING, not the escape)"
pf_row A nl "" "" "" "" "" "a document plus a trailing newline — the newline is stripped by the processed domain"

printf '\n-- A. verdict + stdout-byte parity (25 byte-level rows: 24 corpus + G5) --\n'
PF_CORPUS_COUNT=0
PF_CORPUS_A=0; PF_CORPUS_B=0; PF_CORPUS_C=0; PF_CORPUS_UNCLASSIFIED=0
for f in "$PF_FIXTURES"/*.json; do
    case "$(basename "$f")" in
        G1-*|G2-*|G3-*|G4-*) continue ;;   # guard-boundary, consumed by the size-guard pack
    esac
    cmp_row "$f"
    PF_CORPUS_COUNT=$((PF_CORPUS_COUNT + 1))
    case "${ROW_CLASS[$(basename "$f" .json)]:-}" in
        A) PF_CORPUS_A=$((PF_CORPUS_A + 1)) ;;
        B) PF_CORPUS_B=$((PF_CORPUS_B + 1)) ;;
        C) PF_CORPUS_C=$((PF_CORPUS_C + 1)) ;;
        *) PF_CORPUS_UNCLASSIFIED=$((PF_CORPUS_UNCLASSIFIED + 1)) ;;
    esac
done
[ "$PF_CORPUS_COUNT" -eq 25 ] \
    && pf_ok "fixture corpus count is 25 byte-level rows (24 corpus + G5)" \
    || pf_bad "fixture corpus count is $PF_CORPUS_COUNT, want 25 (24 corpus + G5)"
# the classification must be COMPLETE: an unclassified corpus row is a FAIL
[ "$PF_CORPUS_UNCLASSIFIED" -eq 0 ] \
    && pf_ok "every corpus row is explicitly classified (no row is silently swept into the BASE differential)" \
    || pf_bad "$PF_CORPUS_UNCLASSIFIED corpus rows are UNCLASSIFIED — the C2-b re-cut demands an explicit class per row"
[ "$((PF_CORPUS_A + PF_CORPUS_B + PF_CORPUS_C))" -eq 25 ] \
    && pf_ok "the row classification covers all 25 byte-level rows (A=$PF_CORPUS_A BASE-differential, B=$PF_CORPUS_B loud-report, C=$PF_CORPUS_C verdict-differential)" \
    || pf_bad "the row classification covers $((PF_CORPUS_A + PF_CORPUS_B + PF_CORPUS_C)) rows, want 25 (A=$PF_CORPUS_A B=$PF_CORPUS_B C=$PF_CORPUS_C)"

# The 4 guard-boundary fixtures exist at the DEFAULT threshold size.
for f in "$PF_FIXTURES"/G1-*.json "$PF_FIXTURES"/G2-*.json "$PF_FIXTURES"/G3-*.json "$PF_FIXTURES"/G4-*.json; do
    [ -f "$f" ] || { pf_bad "missing guard fixture: $f"; continue; }
done
for pair in "G1-guard-threshold-minus-1:98303" "G2-guard-threshold-exact:98304" \
            "G3-guard-threshold-plus-1:98305"; do
    gname="${pair%%:*}"; gwant="${pair##*:}"
    ggot="$(pf_bytes "$PF_FIXTURES/$gname.json")"
    [ "$ggot" = "$gwant" ] \
        && pf_ok "${gname%%-*} is $ggot B" \
        || pf_bad "${gname%%-*} size wrong: got ${ggot:-<missing>} B want $gwant B"
done

# ── phase B: `sub` parity (_json_sub) ---------------------------------------

printf '\n-- B. `sub` parity (_json_sub: string-NAIVE, first occurrence) --\n'
sub_case() {
    local f="$1" key="$2" name; name="$(basename "$f" .json)"
    "$ORACLE" sub "$key" < "$f" > "$PF_SB/bs.out" 2>/dev/null; local brc=$?
    "$PY" "$HELPER" sub "$key" < "$f" > "$PF_SB/ns.out" 2>/dev/null; local nrc=$?
    if [ "$brc" = "$nrc" ] && [ "$(pf_sha256 "$PF_SB/bs.out")" = "$(pf_sha256 "$PF_SB/ns.out")" ]; then
        pf_ok "sub parity: $name key=$key (rc=$brc bytes=$(pf_bytes "$PF_SB/bs.out"))"
    else
        pf_bad "sub parity: $name key=$key BASE(rc=$brc bytes=$(pf_bytes "$PF_SB/bs.out")) NEW(rc=$nrc bytes=$(pf_bytes "$PF_SB/ns.out"))"
    fi
}
sub_case "$PF_FIXTURES/01-canonical-empty-journal.json" quarantined
sub_case "$PF_FIXTURES/01-canonical-empty-journal.json" rollback_window_count
sub_case "$PF_FIXTURES/02-live-shaped-journal.json" history
sub_case "$PF_FIXTURES/02-live-shaped-journal.json" in_flight
sub_case "$PF_FIXTURES/21-duplicate-key.json" x
sub_case "$PF_FIXTURES/09-braces-inside-string.json" a
# brace INSIDE a string redirects the string-naive counter — BASE behaviour
printf '%s' '{"a":{"k":"}x"},"b":2}' > "$PF_SB/naive.json"
sub_case "$PF_SB/naive.json" a
# `sub` on a key with no value / no colon
printf '%s' '{"a":1}' > "$PF_SB/noquote.json"
sub_case "$PF_SB/noquote.json" a

# ── phase B2: `subq` parity (ANCHORED extractor: python vs bash fallback) ──
#
# The anchored verb exists because the string-NAIVE `sub` anchor landed
# inside a history detail STRING on the live journal (2026-12-13 incident
# r-20261213-080911-41ac) and read "absent" on a VALID armed pending_op.
# `subq` matches the key ONLY as a direct member of the ROOT object (depth
# 1, outside any string); the VALUE extraction is `sub`'s bracket counter
# term for term. Parity here is python-vs-BASH-FALLBACK byte identity on
# the same input (the BASE differential does not apply: BASE has no
# anchored verb).

printf '\n-- B2. `subq` parity (journal_read.py `subq` vs lib.sh `_json_sub_legacy_quoted`) --\n'

# subq_bash <file> <qkey> — the BASH FALLBACK lane: source the worktree
# lib.sh in a subshell with the read helper forced unavailable, call the
# anchored extractor, print its stdout (the rc is the function's).
subq_bash() {
    local f="$1" qkey="$2" json
    json="$(cat "$f")"
    (
        # shellcheck disable=SC1090
        . "$PF_REPO_ROOT/scripts/upgrade/lib.sh"
        JOURNAL_READ_HELPER=/nonexistent/journal_read.py
        _json_sub_quoted "$json" "$qkey" 2>/dev/null
    )
}

subq_case() { # <file> <qkey> <label> [want_substring]
    local f="$1" qkey="$2" label="$3" want="${4:-}" pyout pyrc bashout bashrc
    pyout="$("$PY" "$HELPER" subq "$qkey" < "$f" 2>/dev/null)"; pyrc=$?
    bashout="$(subq_bash "$f" "$qkey")"; bashrc=$?
    if [ "$pyrc" != "$bashrc" ] || [ "$pyout" != "$bashout" ]; then
        pf_bad "subq parity: $label PY(rc=$pyrc out=[$pyout]) BASH(rc=$bashrc out=[$bashout])"
        return 0
    fi
    # D6: parity alone would pass two identically-WRONG implementations —
    # where a correct answer is known, assert it explicitly.
    if [ -n "$want" ] && ! printf '%s' "$pyout" | grep -qF -- "$want"; then
        pf_bad "subq parity: $label — the CORRECT answer is missing (want '$want', got [$pyout])"
        return 0
    fi
    pf_ok "subq parity: $label (rc=$pyrc bytes=$(printf '%s' "$pyout" | wc -c | tr -d ' '))${want:+ [correct answer asserted]}"
}

# (a) plain doc — the anchored verb answers exactly like `sub` would.
printf '%s' '{"current":"v1","in_flight":{"kind":"restart","run_id":"r-1"},"history":[]}' > "$PF_SB/subq-plain.json"
subq_case "$PF_SB/subq-plain.json" '"in_flight":' "plain doc (in_flight)" '"run_id":"r-1"'
subq_case "$PF_SB/subq-plain.json" '"history":' "plain doc (history array)"
subq_case "$PF_SB/subq-plain.json" '"current":' "plain doc (non-container value -> absent)"
subq_case "$PF_SB/subq-plain.json" '"pending_op":' "plain doc (key absent)"

# (b) POISON doc — the decoy key token inside a history detail string sits
# BEFORE the real top-level key; three decoy forms, one fixture each. The
# CORRECT answer (`"run_id":"r-real"`, i.e. the real op — never the decoy's
# `r-decoy*`) is asserted on every leg (D6).
printf '%s' '{"history":[{"detail":"pending_op run_id=r-old cleared by reconcile: no in_flight, no terminal event"}],"pending_op":{"kind":"restart","run_id":"r-real"}}' \
    > "$PF_SB/subq-poison-bare.json"
subq_case "$PF_SB/subq-poison-bare.json" '"pending_op":' "poison: bare token decoy before the real key" '"run_id":"r-real"'
printf '%s' '{"history":[{"detail":"decoy \"pending_op\": {\"kind\":\"restart\",\"run_id\":\"r-decoy\"} in a string"}],"pending_op":{"kind":"restart","run_id":"r-real"}}' \
    > "$PF_SB/subq-poison-quoted.json"
subq_case "$PF_SB/subq-poison-quoted.json" '"pending_op":' "poison: quoted-form decoy before the real key" '"run_id":"r-real"'
printf '%s' '{"history":[{"detail":"decoy {\"pending_op\":{\"kind\":\"restart\"}} brace-embedded in a string"}],"pending_op":{"kind":"restart","run_id":"r-real"}}' \
    > "$PF_SB/subq-poison-brace.json"
subq_case "$PF_SB/subq-poison-brace.json" '"pending_op":' "poison: brace-embedded decoy before the real key" '"run_id":"r-real"'

# (b2) D5 — JSON permits whitespace before the colon (`"key" :`); the
# anchored scanner tolerates it on both paths (document AND qkey spelling).
printf '%s' '{"history":[],"pending_op" : {"kind":"restart","run_id":"r-real"}}' > "$PF_SB/subq-ws.json"
subq_case "$PF_SB/subq-ws.json" '"pending_op":' "whitespace before the colon (D5)" '"run_id":"r-real"'
subq_case "$PF_SB/subq-ws.json" '"pending_op" :' "qkey carrying the whitespace spelling (D5)" '"run_id":"r-real"'
printf '%s' '{"history":[{"detail":"pending_op run_id=r-old cleared: gone"}],"pending_op"  :  {"kind":"restart","run_id":"r-real"}}' \
    > "$PF_SB/subq-ws-poison.json"
subq_case "$PF_SB/subq-ws-poison.json" '"pending_op":' "whitespace before the colon + poison decoy (D5)" '"run_id":"r-real"'

# (b3) PRETTY-PRINTED doc (review iter 2, item 2): the extracted
# sub-document SPANS LINES. `read -n1` returned EMPTY for a newline (measured
# `a\nb` -> [a][][b]), so the bash fallback used to drop every newline inside
# the value and the "python == bash byte-identical" claim was false for this
# shape. `read -r -N1` fixes it: parity must be BYTE-identical here.
cat > "$PF_SB/subq-pretty.json" <<'PJ'
{
  "current": "v1",
  "history": [
    {"ts": "2026-12-13T00:00:00Z", "event": "sweep", "detail": "pending_op run_id=r-old cleared: gone"}
  ],
  "pending_op": {
    "kind": "restart",
    "run_id": "r-real",
    "nested": {"a": [1, 2]}
  }
}
PJ
subq_case "$PF_SB/subq-pretty.json" '"pending_op":' "PRETTY-PRINTED multi-line value (newline-preserving parity)" '"run_id": "r-real"'
# the newline preservation is asserted EXPLICITLY (parity alone would also
# pass if BOTH sides dropped them — the decorator asks for the property).
PRETTY_BASH="$(subq_bash "$PF_SB/subq-pretty.json" '"pending_op":')"
case "$PRETTY_BASH" in
    *$'\n'*) pf_ok "pretty-doc: the bash fallback PRESERVES the newlines inside the extracted value (read -N1)" ;;
    *) pf_bad "pretty-doc: the bash fallback LOST the newlines inside the extracted value (read -n1 defect back?)" ;;
esac
# and a pretty doc whose value is a SINGLE line still parses (mixed shape).
printf '%s\n' '{' '  "pending_op": {"kind": "restart", "run_id": "r-real"},' '  "x": 1' '}' > "$PF_SB/subq-pretty-inline.json"
subq_case "$PF_SB/subq-pretty-inline.json" '"pending_op":' "PRETTY-PRINTED doc, single-line value" '"run_id": "r-real"'

# (c) real key ABSENT, decoy only -> the SAME absent answer `sub` yields.
printf '%s' '{"history":[{"detail":"pending_op run_id=r-old cleared by reconcile: gone"}],"pending_op":null}' \
    > "$PF_SB/subq-decoy-only.json"
subq_case "$PF_SB/subq-decoy-only.json" '"pending_op":' "decoy only + top-level null -> absent"
printf '%s' '{"history":[{"detail":"pending_op run_id=r-old cleared by reconcile: gone"}],"other":1}' \
    > "$PF_SB/subq-absent.json"
subq_case "$PF_SB/subq-absent.json" '"pending_op":' "decoy only, key absent -> absent"

# (d) escaped quotes inside PRECEDING strings (the escape-aware anchor).
printf '%s' '{"history":[{"detail":"a \\\"quoted\\\" word and pending_op run_id=x: gone"}],"pending_op":{"kind":"restart","run_id":"r-real"}}' \
    > "$PF_SB/subq-escaped.json"
subq_case "$PF_SB/subq-escaped.json" '"pending_op":' "escaped quotes before the real key"

# (e) key value null -> the absent/null answer (sub's missing-key shape).
printf '%s' '{"history":[],"pending_op":null}' > "$PF_SB/subq-null.json"
subq_case "$PF_SB/subq-null.json" '"pending_op":' "top-level key with a null value -> absent"

# (f) key present ONLY as a nested non-root member -> never a match.
printf '%s' '{"a":{"pending_op":{"kind":"restart"}},"b":2}' > "$PF_SB/subq-nested.json"
subq_case "$PF_SB/subq-nested.json" '"pending_op":' "nested (depth > 1) key only -> absent"

# (g) WHY THE VERB EXISTS — the naive `sub` mis-reads the poison doc. The
# BASE oracle AND the port must BOTH answer "absent" (rc 1, no output) on
# the doc where `subq` answers the armed object: that mis-read IS the
# incident.
"$ORACLE" sub pending_op < "$PF_SB/subq-poison-bare.json" > "$PF_SB/naive-base.out" 2>/dev/null
NAIVE_BASE_RC=$?
"$PY" "$HELPER" sub pending_op < "$PF_SB/subq-poison-bare.json" > "$PF_SB/naive-port.out" 2>/dev/null
NAIVE_PORT_RC=$?
"$PY" "$HELPER" subq '"pending_op":' < "$PF_SB/subq-poison-bare.json" > "$PF_SB/subq-armed.out" 2>/dev/null
SUBQ_RC=$?
if [ "$NAIVE_BASE_RC" = "1" ] && [ ! -s "$PF_SB/naive-base.out" ] \
   && [ "$NAIVE_PORT_RC" = "1" ] && [ ! -s "$PF_SB/naive-port.out" ] \
   && [ "$SUBQ_RC" = "0" ] && grep -q '"run_id":"r-real"' "$PF_SB/subq-armed.out"; then
    pf_ok "the naive sub mis-reads the poison doc as ABSENT (BASE rc=1 + port rc=1) while subq reads the armed op — the incident's exact read, and why the anchored verb exists"
else
    pf_bad "naive-vs-anchored demonstration drifted (BASE rc=$NAIVE_BASE_RC port rc=$NAIVE_PORT_RC subq rc=$SUBQ_RC subq-out=[$(cat "$PF_SB/subq-armed.out" 2>/dev/null)])"
fi

# (h) INVARIANT: where the first occurrence IS the real top-level key AND the
# value carries no in-string brace/bracket (the plain doc below), the
# anchored verb is BYTE-IDENTICAL to the naive one — the anchor is the only
# difference on that shape. (The VALUE-walk difference is pinned by the M4
# legs further down: an in-string brace/bracket is where the two diverge,
# deliberately.)
"$PY" "$HELPER" sub in_flight < "$PF_SB/subq-plain.json" > "$PF_SB/inv-sub.out" 2>/dev/null
INV_SUB_RC=$?
"$PY" "$HELPER" subq '"in_flight":' < "$PF_SB/subq-plain.json" > "$PF_SB/inv-subq.out" 2>/dev/null
INV_SUBQ_RC=$?
if [ "$INV_SUB_RC" = "$INV_SUBQ_RC" ] && [ "$(pf_sha256 "$PF_SB/inv-sub.out")" = "$(pf_sha256 "$PF_SB/inv-subq.out")" ]; then
    pf_ok "anchor-only invariant: on a plain doc (no in-string brace/bracket in the value) sub and subq are byte-identical (rc=$INV_SUB_RC)"
else
    pf_bad "anchor-only invariant broken: sub(rc=$INV_SUB_RC) vs subq(rc=$INV_SUBQ_RC)"
fi

# ── (i) M4 (house gate): the NEW verb's VALUE extraction is string-AWARE ────
# A brace/bracket INSIDE a string value must not move the depth. The naive
# `sub` walk truncates at an in-string `}`/`]` and over-extracts (=> absent)
# at an in-string `{`/`[`; that BASE behaviour is untouched — `subq` has no
# BASE contract, so it extracts the BALANCED value (no dependency on
# PendingOp.to_json() field order). Python and bash must agree byte for byte
# AND the answer must be the CORRECT one.
printf '%s' '{"history":[{"detail":"pending_op run_id=r-old cleared: gone"}],"pending_op":{"kind":"restart","run_id":"r-real","note":"a } b"},"x":1}' > "$PF_SB/subq-m4-rbrace.json"
subq_case "$PF_SB/subq-m4-rbrace.json" '"pending_op":' "M4: in-string } + sibling (naive over-extracts to absent)" '"note":"a } b"}'
printf '%s' '{"history":[],"pending_op":{"kind":"restart","run_id":"r-real","note":"a ] b"}}' > "$PF_SB/subq-m4-rbrack.json"
subq_case "$PF_SB/subq-m4-rbrack.json" '"pending_op":' "M4: in-string ] (naive truncates at it)" '"note":"a ] b"}'
printf '%s' '{"history":[],"pending_op":{"note":"a { b"},"other":{"k":1}}' > "$PF_SB/subq-m4-lbrace.json"
subq_case "$PF_SB/subq-m4-lbrace.json" '"pending_op":' "M4: in-string { + sibling (naive over-extracts into the sibling)" '{"note":"a { b"}'
printf '%s' '{"history":[],"pending_op":{"note":"a \" b","kind":"restart"}}' > "$PF_SB/subq-m4-esc.json"
subq_case "$PF_SB/subq-m4-esc.json" '"pending_op":' "M4: escaped quote inside a value string (must not toggle in-string)" '"note":"a \" b","kind":"restart"}'

# the naive walk's three mis-reads, demonstrated on the same fixtures (the
# deliberate divergence — pinned so a "fix" of `sub` cannot pass silently)
"$PY" "$HELPER" sub pending_op < "$PF_SB/subq-m4-rbrace.json" > "$PF_SB/m4-naive-a.out" 2>/dev/null; M4A_RC=$?
"$PY" "$HELPER" sub pending_op < "$PF_SB/subq-m4-rbrack.json" > "$PF_SB/m4-naive-b.out" 2>/dev/null
"$PY" "$HELPER" sub pending_op < "$PF_SB/subq-m4-lbrace.json" > "$PF_SB/m4-naive-c.out" 2>/dev/null
if [ "$M4A_RC" = "1" ] && [ ! -s "$PF_SB/m4-naive-a.out" ] \
   && [ "$(cat "$PF_SB/m4-naive-b.out")" = '{"kind":"restart","run_id":"r-real","note":"a ]' ] \
   && [ "$(cat "$PF_SB/m4-naive-c.out")" = '{"note":"a { b"},"other":{"k":1}}' ]; then
    pf_ok "the naive sub mis-reads all three M4 shapes (absent / truncated / over-extracted) while subq extracts the balanced value — the divergence is deliberate and pinned"
else
    pf_bad "the naive sub's M4 mis-reads drifted (a: rc=$M4A_RC [$(cat "$PF_SB/m4-naive-a.out")] b: [$(cat "$PF_SB/m4-naive-b.out")] c: [$(cat "$PF_SB/m4-naive-c.out")])"
fi

# ── phase C: `update` parity (journal_update bytes) -------------------------

printf '\n-- C. `update` parity (journal_update: byte-identical journal) --\n'
update_case() {
    local f="$1" field="$2" raw="$3" name; name="$(basename "$f" .json)"
    # feed both sides the SAME processed bytes (BASE's own journal_read output)
    "$ORACLE" verify "$f" > "$PF_SB/proc.json" 2>/dev/null
    if [ ! -s "$PF_SB/proc.json" ]; then
        pf_note "update parity: $name skipped (journal_read refuses this fixture)"
        return 0
    fi
    cp "$PF_SB/proc.json" "$PF_SB/oracle-journal.json"
    "$ORACLE" update "$PF_SB/oracle-journal.json" "$field" "$raw" > "$PF_SB/bu.out" 2> "$PF_SB/bu.err"
    local brc=$?
    # journal_write appends exactly one '\n'; compare on the stripped form
    PF_TMPSTRIP="$PF_SB/bu.stripped"
    printf '%s' "$(cat "$PF_SB/oracle-journal.json")" > "$PF_TMPSTRIP"
    "$PY" "$HELPER" update "$field" "$raw" < "$PF_SB/proc.json" > "$PF_SB/nu.raw" 2>/dev/null
    local nrc=$?
    # the helper distinguishes its two refusal classes by exit code (3 =
    # field absent, 4 = splice failed) so the SHELL can emit the matching
    # `_warn`; both map to BASE's single rc 1 refusal.
    case "$nrc" in 3|4) nrc=1 ;; esac
    # strip the \x1f sentinel (it preserves trailing newlines through $( ))
    PF_TMPNEW="$PF_SB/nu.stripped"
    /usr/bin/python3 - "$PF_SB/nu.raw" "$PF_TMPNEW" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
if data.endswith(b"\x1f"):
    data = data[:-1]
open(sys.argv[2], "wb").write(data)
PY
    if [ "$brc" = "1" ] || [ "$nrc" = "1" ]; then
        # refusal: BASE returns before writing (journal untouched) and the
        # helper emits nothing. Assert BOTH refusals, and that the journal
        # was not mutated by either side.
        if [ "$brc" = "$nrc" ] && [ ! -s "$PF_TMPNEW" ] \
           && [ "$(pf_sha256 "$PF_SB/oracle-journal.json")" = "$(pf_sha256 "$PF_SB/proc.json")" ]; then
            pf_ok "update parity: $name field=$field raw=$raw (both REFUSE rc=1; journal untouched)"
        else
            pf_bad "update refusal parity: $name field=$field BASE(rc=$brc) NEW(rc=$nrc) journal_mutated=$([ "$(pf_sha256 "$PF_SB/oracle-journal.json")" = "$(pf_sha256 "$PF_SB/proc.json")" ] && echo no || echo yes)"
        fi
        return 0
    fi
    if [ "$brc" = "$nrc" ] && [ "$(pf_sha256 "$PF_TMPSTRIP")" = "$(pf_sha256 "$PF_TMPNEW")" ]; then
        pf_ok "update parity: $name field=$field raw=$raw (rc=$brc bytes=$(pf_bytes "$PF_TMPNEW"))"
    else
        pf_bad "update parity: $name field=$field raw=$raw BASE(rc=$brc) NEW(rc=$nrc) BASE=[$(head -c 120 "$PF_TMPSTRIP")] NEW=[$(head -c 120 "$PF_TMPNEW")]"
    fi
}
update_case "$PF_FIXTURES/01-canonical-empty-journal.json" current '"v9.9.9"'
update_case "$PF_FIXTURES/02-live-shaped-journal.json" cooldown_until '"2026-11-01T00:00:00Z"'
update_case "$PF_FIXTURES/02-live-shaped-journal.json" in_flight 'null'
update_case "$PF_FIXTURES/07-escaped-quote-in-string.json" a '"z"'
update_case "$PF_FIXTURES/21-duplicate-key.json" x '99'
update_case "$PF_FIXTURES/22-escape-then-multibyte.json" a '"q"'
# field-absent refusal
update_case "$PF_FIXTURES/01-canonical-empty-journal.json" no_such_field '1'

# the duplicate-key corruption, asserted EXPLICITLY (BASE-bug-preserving)
printf '%s' '{"x":10,"b":2,"x":20}' > "$PF_SB/dup.json"
"$ORACLE" update "$PF_SB/dup.json" x 99 >/dev/null 2>&1
DUP_BASE="$(cat "$PF_SB/dup.json")"
WANT_DUP='{"x":10,"b":2,"x":99,"b":2,"x":20}'
[ "$DUP_BASE" = "$WANT_DUP" ] \
    && pf_ok "duplicate-key corruption reproduced (BASE-bug-preserving): $DUP_BASE" \
    || pf_bad "duplicate-key BASE bytes unexpected: $DUP_BASE"
printf '%s' '{"x":10,"b":2,"x":20}' | "$PY" "$HELPER" update x 99 2>/dev/null \
    | /usr/bin/python3 -c 'import sys;d=sys.stdin.buffer.read();sys.stdout.buffer.write(d[:-1] if d.endswith(b"\x1f") else d)' > "$PF_SB/dup.new"
DUP_NEW="$(cat "$PF_SB/dup.new")"
[ "$DUP_NEW" = "$WANT_DUP" ] \
    && pf_ok "duplicate-key corruption preserved by the port (NOT 'fixed')" \
    || pf_bad "port changed the duplicate-key bytes: $DUP_NEW"

# ── phase D: adjacency legs ------------------------------------------------

printf '\n-- D. adjacency legs (mutation-meaningful edges) --\n'

# D1. G5 direction: BASE REFUSES `{"a":"x\<NUL>"}`; a RAW-byte scan ACCEPTS.
printf '{"a":"x\\\000"}' > "$PF_SB/g5.json"
base_verify "$PF_SB/g5.json"
new_verify "$PF_SB/g5.json"
[ "$BV_RC" = "1" ] && [ "$NV_RC" = "1" ] \
    && pf_ok "G5 direction: BASE refuses AND the helper refuses (processed-bytes verdict domain)" \
    || pf_bad "G5 direction: BASE rc=$BV_RC helper rc=$NV_RC (want 1/1)"
# the mutation: a raw-byte scanner (NUL kept) ACCEPTS the very same file
/usr/bin/python3 - "$PF_SB/g5.json" <<'PY' > "$PF_SB/g5.raw.verdict"
import sys
data = open(sys.argv[1], "rb").read()
ob = cb = os_ = cs = in_str = esc = 0
for c in data:                      # RAW bytes -- NUL NOT dropped
    if esc:
        esc = 0; continue
    if c == 0x5C:
        if in_str: esc = 1
        continue
    if c == 0x22:
        in_str = 1 - in_str; continue
    if in_str: continue
    if c == 0x7B: ob += 1
    elif c == 0x7D: cb += 1
    elif c == 0x5B: os_ += 1
    elif c == 0x5D: cs += 1
print("ACCEPT" if (ob == cb and os_ == cs and in_str == 0) else "REFUSE")
PY
[ "$(cat "$PF_SB/g5.raw.verdict")" = "ACCEPT" ] \
    && pf_ok "G5 mutation check: a raw-byte scanner ACCEPTS the same bytes (the pin is mutation-meaningful)" \
    || pf_bad "G5 mutation check: raw-byte scanner did not accept — the pin would be mutation-DEAD"

# D2. backslash at EOF outside a string: accept; inside a string: refuse.
printf '{"a":1}\\' > "$PF_SB/bs-outside.json"
printf '{"a":"x\\'  > "$PF_SB/bs-inside.json"
cmp_row "$PF_SB/bs-outside.json"
cmp_row "$PF_SB/bs-inside.json"

# D3. 4-byte emoji after an escape inside a string (the ${rest:2} cell).
printf '{"a":"x\\\360\237\230\200y","b":2}' > "$PF_SB/emoji.json"
cmp_row "$PF_SB/emoji.json"
update_case "$PF_SB/emoji.json" a '"q"'

# D5. the ESCAPE-SENSITIVE no-parse row (the M2 mutation target).
#
# The escaped quote keeps the literal open PAST the first brace, so that
# brace is INSIDE the string: there is no complete JSON value and the
# document does NOT end inside a string (it ends outside, mid-key), so the
# verdict is the string-aware scan's call (P5 truncated).  It is
# MUTATION-SENSITIVE: the scan's escape skip decides the row — drop that
# skip (mutation M2) and the balance verdict flips to `unbalanced`.
#
# It exists because the corpus rows that carry an escaped quote (row 07) are
# PARSEABLE documents: under the plan's P2 precedence the parse decides first
# and the string-aware scan is never consulted, so the escape-handling
# mutants have no discriminating power there.  (A first cut of this leg used
# `{"a":"x\","b":1}`, which is EOF-inside-a-string — P3 decides BEFORE the
# scan and the row was mutation-dead; this shape ends outside the string.)
printf '{"a":"x\\"}y","b":}' > "$PF_SB/esc-noparse.json"
cmp_row "$PF_SB/esc-noparse.json"

# D4. every real journal ends in exactly one newline: the stdout must drop it.
printf '%s\n' "$(cat "$PF_FIXTURES/02-live-shaped-journal.json")" > "$PF_SB/nl.json"
printf '\n' >> "$PF_SB/nl.json"
cmp_row "$PF_SB/nl.json"
base_verify "$PF_SB/nl.json"
new_verify "$PF_SB/nl.json"
[ "$BV_SHA" = "$NV_SHA" ] && [ "$NV_LEN" = "$(pf_bytes "$PF_FIXTURES/02-live-shaped-journal.json")" ] \
    && pf_ok "trailing-newline strip: stdout parity at len=$NV_LEN (raw dump would differ)" \
    || pf_bad "trailing-newline strip: BASE sha=${BV_SHA:0:12} NEW sha=${NV_SHA:0:12} len=$NV_LEN"

# ── phase E: locale invariance (case 22 + its invalid-UTF-8 sibling) --------

printf '\n-- E. locale invariance (case 22 + its invalid-UTF-8 sibling) --\n'
#
# RE-CUT (C2-b): the BASE comparison no longer applies to these two rows —
# their semantics changed (the real JSON parse refuses them: plan §3.1 P2),
# so a BASE-vs-NEW comparison would turn this leg red for the WRONG signal.
# The leg keeps pinning what it was DESIGNED to pin — the verdict is
# LOCALE-INVARIANT — against the NEW lane, and the NEW verdict is checked
# against the pinned expectation in EVERY locale (a locale that changed the
# verdict is still caught).
locale_leg() { # <file> <label> <expected-token> <expected-rc>
    local f="$1" label="$2" want_tok="$3" want_rc="$4"
    local loc base_sig="" seen=0
    for loc in C C.UTF-8 en_US.UTF-8; do
        if [ "$loc" = "en_US.UTF-8" ] && ! locale -a 2>/dev/null | grep -qx 'en_US.utf8\|en_US.UTF-8'; then
            pf_note "locale $loc unavailable on this host — skipped (disclosed)"
            continue
        fi
        LC_ALL="$loc" LANG="$loc" new_verify "$f"
        local tok; tok="$(LC_ALL="$loc" LANG="$loc" "$PY" "$HELPER" verdict "$f" 2>/dev/null | head -1)"
        local sig="$NV_RC/$NV_SHA/$NV_CLASS/$tok"
        if [ -z "$base_sig" ]; then
            base_sig="$sig"
        elif [ "$sig" != "$base_sig" ]; then
            pf_bad "locale $loc: $label — the verdict is NOT locale-invariant ($sig != $base_sig)"
            continue
        fi
        if [ "$tok" != "$want_tok" ] || [ "$NV_RC" != "$want_rc" ]; then
            pf_bad "locale $loc: $label — the NEW verdict is token='$tok' rc=$NV_RC (want '$want_tok' / $want_rc)"
            continue
        fi
        seen=$((seen + 1))
        pf_ok "locale $loc: $label — verdict invariant (rc=$NV_RC sha=${NV_SHA:0:12} token=$tok) and equal to the pinned expectation"
    done
    [ "$seen" -ge 1 ] \
        && pf_ok "locale leg ran in $seen locale(s) for $label" \
        || pf_bad "the locale leg for $label ran in NO locale — the leg is vacuous"
}
locale_leg "$PF_FIXTURES/22-escape-then-multibyte.json" "22-escape-then-multibyte" truncated 1
# invalid-UTF-8 + escape (the char-vs-byte cell) under the same locales
printf '{"a":"x\\\351y","b":2}' > "$PF_SB/inv-esc.json"
locale_leg "$PF_SB/inv-esc.json" "inv-esc" truncated 1

# ── phase F: single read + no torn view (AC17 / D1-16) ---------------------

printf '\n-- F. single read + atomic-replace race --\n'
READS="$(grep -c 'open(' "$HELPER" 2>/dev/null || true)"
[ "$READS" = "1" ] \
    && pf_ok "single read: exactly one open() in the helper (a planted second read turns this RED)" \
    || pf_bad "single read: found $READS open() calls in the helper (want 1)"

# concurrent atomic replace: the observed content is the OLD or the NEW
# journal, never a fragment.
A="$PF_SB/race-a.json"; B="$PF_SB/race-b.json"
printf '%s' '{"a":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}' > "$A"
printf '%s' '{"b":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}' > "$B"
RACE="$PF_SB/race.json"; cp "$A" "$RACE"
( i=0; while [ $i -lt 200 ]; do
      cp "$A" "$RACE.tmp" && mv -f "$RACE.tmp" "$RACE"
      cp "$B" "$RACE.tmp" && mv -f "$RACE.tmp" "$RACE"
      i=$((i + 1))
  done ) >/dev/null 2>&1 &
WRITER=$!
RACE_OK=1
i=0
while [ $i -lt 200 ]; do
    out="$("$PY" "$HELPER" verify "$RACE" 2>/dev/null)" || { RACE_OK=0; break; }
    case "$out" in
        '{"a":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}') : ;;
        '{"b":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}') : ;;
        *) RACE_OK=0; pf_note "torn view observed: [$out]"; break ;;
    esac
    i=$((i + 1))
done
wait "$WRITER" 2>/dev/null || true
[ "$RACE_OK" = "1" ] \
    && pf_ok "no torn view across $i concurrent atomic replaces (whole old OR whole new)" \
    || pf_bad "a torn view was observed across concurrent replaces"

# ── phase G: the helper never routes through the write path ----------------

printf '\n-- G. placement invariants (D1-13 / AC15) --\n'
grep -q 'journal_splice' "$HELPER" && ! grep -qE '^(import|from).*journal_splice' "$HELPER" \
    && pf_ok "helper does not import journal_splice (read path is its own file)" \
    || pf_bad "helper imports journal_splice"

# ── G2. THE WRITE PATH GATES ON THE SHARED VERDICT (RE-CUT) ────────────────
#
# THIS REPLACES AN EXISTING PIN.  The old assertion was:
#
#     "scripts/upgrade/journal_splice.py is untouched by this lane"
#     (a `git diff --name-only` on the WORKING TREE — blind to committed
#      changes, and FALSE BY DESIGN under the plan: §3.1 REQUIRES the write
#      helper to adopt the shared verdict, so the plan's own change set
#      touches it.)
#
# THE INVARIANT THAT STILL HOLDS: the READ path is its own file and does not
# import the write path (asserted above), and the WRITE path adopts that
# shared verdict — only `ok` is ever a write target.  The gate is asserted
# BEHAVIOURALLY: a torn journal (verdict `truncated`) is REFUSED with exit 78
# and the `torn-journal` token, and an `ok` journal is written.
[ -f "$SPLICE" ] || pf_bad "the write helper is missing: $SPLICE"
cp "$PF_FIXTURES/24-f2-eof-inside-string.json" "$PF_SB/gate-torn.json"
cp "$PF_FIXTURES/01-canonical-empty-journal.json" "$PF_SB/gate-good.json"
"$PY" "$SPLICE" "$PF_SB/gate-torn.json" append-history packtest "the verdict gate" \
    > "$PF_SB/gate.out" 2> "$PF_SB/gate.err"
GATE_RC=$?
if [ "$GATE_RC" -eq 78 ] && grep -q 'REFUSED: torn-journal' "$PF_SB/gate.err" \
   && grep -q 'verdict: truncated' "$PF_SB/gate.err"; then
    pf_ok "the write helper gates on the shared verdict: a torn journal (verdict truncated) is REFUSED (rc=78, token torn-journal)"
else
    pf_bad "the write helper did not refuse the torn journal (rc=$GATE_RC stderr: $(head -1 "$PF_SB/gate.err"))"
fi
"$PY" "$SPLICE" "$PF_SB/gate-good.json" append-history packtest "the verdict gate" \
    > "$PF_SB/gate2.out" 2> "$PF_SB/gate2.err"
GATE2_RC=$?
if [ "$GATE2_RC" -eq 0 ] && grep -q 'packtest' "$PF_SB/gate-good.json"; then
    pf_ok "the write helper accepts an 'ok' journal (rc=0) and the write landed"
else
    pf_bad "the write helper refused an 'ok' journal (rc=$GATE2_RC stderr: $(head -1 "$PF_SB/gate2.err"))"
fi

pf_summary
