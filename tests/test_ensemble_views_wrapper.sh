#!/bin/bash
# ============================================================================
# tests/test_ensemble_views_wrapper.sh — the exec wrapper's test suite (F-4).
# ============================================================================
# Plain bash, self-asserting (the house shape: tests/test_launcher.sh). Exits
# non-zero on ANY failed node.
#
#   bash tests/test_ensemble_views_wrapper.sh
#
# NO daemon. NO real launcher. NO real binary. NO network. NO DB. NO live
# install dir. NO HOME-derived path. The wrapper is exercised against a STUB
# launcher.sh inside a mktemp scratch layout under /tmp; the child is
# /usr/bin/env (it PRINTS its own environment, so the test reads the child's
# environment directly).
#
# NODES:
#   1. STATIC PIN — the ALLOWED_ENV_NAMES array's exact contents (names,
#      ORDER, count), proven RED-capable by a mutation leg.
#   2. CANARY — an inherited UNLISTED variable must not reach the child, and
#      the child's names must EQUAL the allow-list EXACTLY.
#   3. THE ROLE GUARD — six near-misses must each exit 78 (the guard is
#      EXACT: case-sensitive, no pattern, no trimming).
#   4. THE F-1 REFUSAL — a .env beside the binary must exit 78; the SAME
#      layout without the .env must proceed (so the refusal is the .env and
#      not something else).
#
# The wrapper's two sweep pins are set EXPLICITLY (never `env -u`ed) on every
# process this script starts: an absent value can mean the host-wide boot
# sweep or the RAM guard is ON.
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WRAPPER="$REPO_ROOT/scripts/systemd/ensemble-views"

PASS=0
FAIL=0
SKIP=0
FAILED_TESTS=""

_pass() { PASS=$((PASS + 1)); }

_fail() {
    FAIL=$((FAIL + 1))
    FAILED_TESTS="$FAILED_TESTS
  x $1"
    printf 'FAIL: %s\n' "$1" >&2
    [ $# -gt 1 ] && printf '      expected: %s\n      actual:   %s\n' "$2" "$3" >&2
    return 0
}

_skip() { SKIP=$((SKIP + 1)); printf 'SKIP: %s\n' "$1" >&2; }

assert_eq() {
    if [ "$2" = "$3" ]; then _pass; else _fail "$1" "$2" "$3"; fi
}

assert_ne() {
    if [ "$2" != "$3" ]; then _pass; else _fail "$1" "not equal to '$2'" "equal to '$2'"; fi
}

assert_contains() {
    case "$3" in *"$2"*) _pass ;; *) _fail "$1" "contains '$2'" "does not contain it" ;; esac
}

assert_not_contains() {
    case "$3" in *"$2"*) _fail "$1" "does not contain '$2'" "contains '$2'" ;; *) _pass ;; esac
}

section() { printf '\n== %s ==\n' "$1"; }

# ── The scratch layout (OUTSIDE the repo, never HOME-derived) ──────────────
SCRATCH="$(mktemp -d /tmp/evw-wrapper-test.XXXXXX)" || {
    printf 'FATAL: could not create the scratch layout\n' >&2
    exit 1
}

cleanup() {
    case "${SCRATCH:-}" in
        /tmp/evw-wrapper-test.*)
            [ -d "$SCRATCH" ] && rm -rf -- "$SCRATCH"
            ;;
    esac
}
trap cleanup EXIT

# The scratch must NOT be HOME-derived (a HOME-derived fixture is how a live
# install got deleted twice).
case "$SCRATCH" in
    "$HOME"/*) printf 'FATAL: the scratch layout resolved under HOME (%s)\n' "$SCRATCH" >&2; exit 1 ;;
esac

FAKE_HOME="$SCRATCH/fake-home"
mkdir -p "$FAKE_HOME"
INSTALL="$SCRATCH/install"
mkdir -p "$INSTALL"

TEST_PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

# ── The STUB launcher (the house's three pure helpers, nothing else) ───────
# Sourcing it runs NOTHING: the wrapper sources it for these three helpers
# only, and the real launcher's source guard (launcher.sh:6175-6177) is the
# reason that is safe.
STUB_TERM="EVW_STUB_EOF_$$_${RANDOM}"
cat > "$INSTALL/launcher.sh" <<"EVW_STUB_${STUB_TERM}"
load_env_file(){ :; }
resolve_install_dir(){ printf '%s\n' "$ENSEMBLE_INSTALL_DIR"; }
resolve_binary(){ printf '/usr/bin/env\n'; }
EVW_STUB_${STUB_TERM}

# An INDEPENDENT byte-verification of that fixture: the same bytes built by
# printf, compared with cmp. A truncated heredoc is caught here (a heredoc
# stops expansion, not termination).
printf '%s\n' \
    'load_env_file(){ :; }' \
    'resolve_install_dir(){ printf '"'"'%s\n'"'"' "$ENSEMBLE_INSTALL_DIR"; }' \
    'resolve_binary(){ printf '"'"'/usr/bin/env\n'"'"'; }' \
    > "$SCRATCH/stub.expected"

# ── The expected allow-list (names, ORDER, count) ──────────────────────────
EXPECTED_ALLOWED=(
    SYSTEM_ENCRYPTION_KEY
    POSTGRES_DB
    POSTGRES_USER
    POSTGRES_PASSWORD
    POSTGRES_HOST
    POSTGRES_PORT
    ENSEMBLE_POSTGRES_ENV_OVERRIDE
    PORT
    HOST
    PATH
    HOME
    LANG
    MALLOC_ARENA_MAX
    FORWARDED_ALLOW_IPS
    ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE
    ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST
    ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT
    ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT
    ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES
    ENSEMBLE_RAM_GUARD
    ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL
)
EXPECTED_ALLOWED_COUNT=21

# The wrapper's OWN environment. Every allow-listed name is present and
# non-empty (an empty value is "absent" to the wrapper), so the child's
# environment is the allow-list and nothing else. The two sweep pins are
# EXPLICIT (never `env -u`ed): an absent value can mean the host-wide sweep
# or the RAM guard is ON.
WRAPPER_ENV_BASE=(
    "PATH=$TEST_PATH"
    "HOME=$FAKE_HOME"
    "LANG=C"
    "MALLOC_ARENA_MAX=2"
    "FORWARDED_ALLOW_IPS=dummy-forwarded-allow-ips"
    "SYSTEM_ENCRYPTION_KEY=dummy-system-encryption-key"
    "POSTGRES_DB=dummy_db"
    "POSTGRES_USER=dummy_user"
    "POSTGRES_PASSWORD=dummy_password"
    "POSTGRES_HOST=127.0.0.1"
    "POSTGRES_PORT=5432"
    "PORT=8088"
    "HOST=127.0.0.1"
    "ENSEMBLE_POSTGRES_ENV_OVERRIDE=db"
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST=127.0.0.1"
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=9850"
    "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT=true"
    "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL=dummy-external-base-url"
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0"
    "ENSEMBLE_RAM_GUARD=0"
)

OUT="$SCRATCH/stdout"
ERR="$SCRATCH/stderr"

# run_wrapper <install_dir> <role_value> [extra env assignments...]
# Runs the wrapper with a CLEAN environment (env -i): the wrapper's own
# environment is exactly what this test says it is, so "the child saw only
# the allow-list" is a statement about the wrapper and not about the host.
run_wrapper() {
    local install_dir="$1" role="$2"
    shift 2
    env -i "${WRAPPER_ENV_BASE[@]}" \
        "ENSEMBLE_INSTALL_DIR=$install_dir" \
        "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=$role" \
        "$@" \
        bash "$WRAPPER" >"$OUT" 2>"$ERR"
}

# run_wrapper_at <wrapper_path> <install_dir> <role_value> [extra env assignments...]
# Like run_wrapper but targets an explicit wrapper path (used by mutation legs
# that need to exercise a copy of the wrapper with a name removed from its
# allow-list).
run_wrapper_at() {
    local wrapper_path="$1" install_dir="$2" role="$3"
    shift 3
    env -i "${WRAPPER_ENV_BASE[@]}" \
        "ENSEMBLE_INSTALL_DIR=$install_dir" \
        "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE=$role" \
        "$@" \
        bash "$wrapper_path" >"$OUT" 2>"$ERR"
}

# extract_env_array <file> <array_name> — the array's members, one per line.
extract_env_array() {
    awk -v arr="$2" '
        index($0, arr "=(") == 1 { inarr=1; next }
        inarr && /^\)$/ { exit }
        inarr {
            line=$0
            gsub(/^[ \t]+/, "", line)
            gsub(/[ \t]+$/, "", line)
            if (line != "") print line
        }
    ' "$1"
}

printf 'tests/test_ensemble_views_wrapper.sh\n'
printf '  wrapper: %s\n' "$WRAPPER"
printf '  scratch: %s\n' "$SCRATCH"

# ============================================================================
section "PRE-FLIGHT"
# ============================================================================
if [ ! -r "$WRAPPER" ]; then
    printf 'FATAL: the wrapper is not readable at %s\n' "$WRAPPER" >&2
    exit 1
fi
assert_eq "the wrapper is executable (the unit's ExecStart needs it)" "yes" \
    "$([ -x "$WRAPPER" ] && echo yes || echo no)"
assert_eq "the wrapper is a bash script" "#!/bin/bash" \
    "$(head -1 "$WRAPPER")"
assert_eq "the stub launcher is byte-identical to the expected fixture" "identical" \
    "$(cmp -s "$INSTALL/launcher.sh" "$SCRATCH/stub.expected" && echo identical || echo differs)"
assert_eq "the stub launcher has exactly 3 lines (a truncated heredoc would not)" \
    "3" "$(grep -c . "$INSTALL/launcher.sh")"
printf '  stub launcher: %s bytes, sha256 %s\n' \
    "$(wc -c < "$INSTALL/launcher.sh" | tr -d ' ')" \
    "$(sha256sum "$INSTALL/launcher.sh" | cut -d' ' -f1)"

# ============================================================================
section "NODE 1 — STATIC PIN: the ALLOWED_ENV_NAMES array"
# ============================================================================
mapfile -t ACTUAL_ALLOWED < <(extract_env_array "$WRAPPER" ALLOWED_ENV_NAMES)
ACTUAL_ALLOWED_COUNT="${#ACTUAL_ALLOWED[@]}"

assert_eq "the allow-list has exactly $EXPECTED_ALLOWED_COUNT names" \
    "$EXPECTED_ALLOWED_COUNT" "$ACTUAL_ALLOWED_COUNT"

ORDER_MISMATCH=""
for i in "${!EXPECTED_ALLOWED[@]}"; do
    if [ "${ACTUAL_ALLOWED[$i]:-}" != "${EXPECTED_ALLOWED[$i]}" ]; then
        ORDER_MISMATCH="position $((i + 1)): expected '${EXPECTED_ALLOWED[$i]}', got '${ACTUAL_ALLOWED[$i]:-<absent>}'"
        break
    fi
done
assert_eq "the allow-list's names AND order are exact" "none" "${ORDER_MISMATCH:-none}"

assert_not_contains "ENSEMBLE_INSTALL_DIR is NOT in the allow-list" \
    "ENSEMBLE_INSTALL_DIR" "$(printf '%s\n' "${ACTUAL_ALLOWED[@]}")"
assert_contains "ENSEMBLE_RAM_GUARD IS in the allow-list" \
    "ENSEMBLE_RAM_GUARD" "$(printf '%s\n' "${ACTUAL_ALLOWED[@]}")"
assert_contains "ENSEMBLE_POSTGRES_ENV_OVERRIDE IS in the allow-list" \
    "ENSEMBLE_POSTGRES_ENV_OVERRIDE" "$(printf '%s\n' "${ACTUAL_ALLOWED[@]}")"
# The TRUSTED-FRONT anchor: the operator sets it ONCE and BOTH processes must
# receive the SAME value, so it has to ride the allow-list to the child.
assert_contains "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT IS in the allow-list" \
    "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT" "$(printf '%s\n' "${ACTUAL_ALLOWED[@]}")"

# RED-CAPABILITY LEG: mutate a copy of the wrapper and prove the pin above
# would go red. A pin that cannot go red is not a pin.
cp "$WRAPPER" "$SCRATCH/mutant"
sed -i 's/^    POSTGRES_HOST$/    POSTGRES_HOST_MUTATED/' "$SCRATCH/mutant"
mapfile -t MUTANT_ALLOWED < <(extract_env_array "$SCRATCH/mutant" ALLOWED_ENV_NAMES)
MUTANT_MISMATCH="identical"
for i in "${!EXPECTED_ALLOWED[@]}"; do
    if [ "${MUTANT_ALLOWED[$i]:-}" != "${EXPECTED_ALLOWED[$i]}" ]; then
        MUTANT_MISMATCH="differs at position $((i + 1))"
        break
    fi
done
assert_ne "the pin is RED-capable (a mutated name breaks it)" "identical" "$MUTANT_MISMATCH"

# ============================================================================
section "NODE 2 — CANARY: the child's environment IS the allow-list"
# ============================================================================
run_wrapper "$INSTALL" "public-surface" "LLM_CANARY=1"
RC=$?
assert_eq "the wrapper runs clean with the stub layout" "0" "$RC"

CHILD_OUT="$(cat "$OUT")"
CHILD_NAMES="$(printf '%s\n' "$CHILD_OUT" | cut -d= -f1 | grep -v '^$')"
CHILD_NAME_COUNT="$(printf '%s\n' "$CHILD_NAMES" | grep -c . )"

assert_eq "the child received exactly $EXPECTED_ALLOWED_COUNT names" \
    "$EXPECTED_ALLOWED_COUNT" "$CHILD_NAME_COUNT"

SORTED_EXPECTED="$(printf '%s\n' "${EXPECTED_ALLOWED[@]}" | sort)"
SORTED_ACTUAL="$(printf '%s\n' "$CHILD_NAMES" | sort)"
assert_eq "the child's names EQUAL the allow-list exactly" \
    "$SORTED_EXPECTED" "$SORTED_ACTUAL"

assert_not_contains "the unlisted canary did NOT reach the child" \
    "LLM_CANARY" "$CHILD_OUT"
assert_not_contains "ENSEMBLE_INSTALL_DIR did not reach the child" \
    "ENSEMBLE_INSTALL_DIR" "$CHILD_OUT"
assert_not_contains "the child's environment carries no provider key" \
    "_API_KEY" "$CHILD_OUT"

# ============================================================================
section "NODE 3 — THE ROLE GUARD (exact: case-sensitive, no pattern)"
# ============================================================================
# Each near-miss must exit 78. The refusal happens BEFORE the binary is
# resolved, so no child is started in this node.
for near_miss in '' 'Public-Surface' 'public-surface ' ' public-surface' 'public-surfaceX' 'main-fenced'; do
    run_wrapper "$INSTALL" "$near_miss"
    RC=$?
    assert_eq "role near-miss '${near_miss}' exits 78" "78" "$RC"
    assert_contains "role near-miss '${near_miss}' logs the refusal" \
        "FATAL" "$(cat "$ERR")"
done

# The control: the exact role passes the guard (and reaches the child).
run_wrapper "$INSTALL" "public-surface"
RC=$?
assert_eq "the exact role 'public-surface' passes the guard" "0" "$RC"

# ============================================================================
section "NODE 4 — THE F-1 REFUSAL: a .env beside the binary"
# ============================================================================
# The F-1 layout: a binary with a .env in its OWN directory. The stub's
# resolve_binary is the ONLY difference from the base stub — the base stub
# hard-codes /usr/bin/env, and creating a .env under /usr would be a
# live-system write (forbidden).
F1_DIR="$SCRATCH/f1-bin"
mkdir -p "$F1_DIR"
F1_BIN="$F1_DIR/ensemble-prod"
cat > "$F1_BIN" <<"EVW_BIN_${STUB_TERM}"
#!/bin/bash
echo CHILD_OK
EVW_BIN_${STUB_TERM}
chmod 755 "$F1_BIN"

F1_INSTALL="$SCRATCH/f1-install"
mkdir -p "$F1_INSTALL"
cat > "$F1_INSTALL/launcher.sh" <<"EVW_STUBF1_${STUB_TERM}"
load_env_file(){ :; }
resolve_install_dir(){ printf '%s\n' "$ENSEMBLE_INSTALL_DIR"; }
resolve_binary(){ printf '%s\n' "${F1_BIN:-}"; }
EVW_STUBF1_${STUB_TERM}

# 4a — the .env is PRESENT: the wrapper must refuse with 78.
printf 'SYSTEM_ENCRYPTION_KEY=dummy-not-a-secret\n' > "$F1_DIR/.env"
run_wrapper "$F1_INSTALL" "public-surface" "F1_BIN=$F1_BIN"
RC=$?
assert_eq "a .env beside the binary exits 78" "78" "$RC"
F1_ERR="$(cat "$ERR")"
assert_contains "the refusal names the .env it found" ".env" "$F1_ERR"
assert_contains "the refusal names the binary's directory" "$F1_DIR" "$F1_ERR"
assert_contains "the refusal states the reason (the entry reloads it)" \
    "run_app.py" "$F1_ERR"
assert_eq "the refusal did NOT exec the child" "0" \
    "$(grep -c 'CHILD_OK' "$OUT")"

# 4b — the SAME layout WITHOUT the .env: the wrapper must proceed. Without
# this leg the node cannot tell "the .env was refused" from "something else
# refused".
rm -f "$F1_DIR/.env"
run_wrapper "$F1_INSTALL" "public-surface" "F1_BIN=$F1_BIN"
RC=$?
assert_eq "the same layout WITHOUT a .env proceeds (rc 0)" "0" "$RC"
assert_contains "the child ran in the no-.env control" "CHILD_OK" "$(cat "$OUT")"

# ============================================================================
# NODE 5 — THE POSITIVE CASE: FORWARDED_ALLOW_IPS passes through
# ============================================================================
# With FORWARDED_ALLOW_IPS set to a distinctive value in the wrapper's env,
# the child's environment contains FORWARDED_ALLOW_IPS with THAT EXACT VALUE.
# (The canary proves an UNLISTED var does not reach the child; this node
# proves a LISTED var DOES, value intact.)  RED-CAPABLE: deleting the name
# from the array must make this node FAIL (the value no longer reaches the
# child).
section "NODE 5 — POSITIVE CASE: FORWARDED_ALLOW_IPS passes through"
FA_VALUE="evw-fwd-allow-ips-canary-$$-${RANDOM}"
run_wrapper "$INSTALL" "public-surface" "FORWARDED_ALLOW_IPS=$FA_VALUE"
RC=$?
assert_eq "the wrapper runs clean with FORWARDED_ALLOW_IPS set" "0" "$RC"
FA_CHILD_OUT="$(cat "$OUT")"
assert_contains "FORWARDED_ALLOW_IPS reaches the child with its exact value" \
    "FORWARDED_ALLOW_IPS=$FA_VALUE" "$FA_CHILD_OUT"

# RED-CAPABILITY LEG: a copy of the wrapper with FORWARDED_ALLOW_IPS removed
# from the allow-list must NOT pass the value through — proving the positive
# case above is driven by the name's presence in the array (not by accident).
cp "$WRAPPER" "$SCRATCH/mutant-fwd"
sed -i '/^    FORWARDED_ALLOW_IPS$/d' "$SCRATCH/mutant-fwd"
run_wrapper_at "$SCRATCH/mutant-fwd" "$INSTALL" "public-surface" \
    "FORWARDED_ALLOW_IPS=$FA_VALUE"
MUTANT_RC=$?
MUTANT_FA_OUT="$(cat "$OUT")"
assert_not_contains "the mutant (name removed) does NOT pass FORWARDED_ALLOW_IPS through" \
    "FORWARDED_ALLOW_IPS" "$MUTANT_FA_OUT"

# ============================================================================
section "SUMMARY"
# ============================================================================
printf 'PASS=%d FAIL=%d SKIP=%d\n' "$PASS" "$FAIL" "$SKIP"
if [ "$FAIL" -gt 0 ]; then
    printf 'FAILED:%s\n' "$FAILED_TESTS" >&2
    exit 1
fi
printf 'ALL NODES GREEN\n'
exit 0
