#!/usr/bin/env bash
# tests/test_security_audit_scripts.sh
#
# Pack: security_audit_scripts — HERMETIC.
#   * builds its own fixtures under a single mktemp dir
#   * writes NOTHING outside that dir (all SECURITY_AUDIT_* targets are
#     redirected into it; all scanners are fixture SHIMS, never real tools)
#   * cleans up on exit
#
# Covers the frozen exit-code contract of the air-gapped security-audit lane:
#   provision.sh   (probe/install/warm-cache usage + probe verdicts)
#   precondition.sh (READY / NOT READY / usage / --json / READ-ONLY)
#   mirror-refresh.sh (loud no-egress refusal, nothing swapped, no stamp)
#   scan-offline.sh (usage / precondition-unmet / --out containment /
#                    go.mod+go.sum mutation guard / findings / tool error /
#                    trivy secret redaction / clean pass)
#
# A gated REAL-HOST leg (T-REAL) runs the live `provision.sh probe` only
# when all four real tools resolve on this host; otherwise it SKIPS.
#
# Exit codes: 0 = PASS, 1 = FAIL.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
LANE="$REPO_ROOT/scripts/security-audit"

PASS=0; FAIL=0; SKIP=0
FX=""

note() { echo "  .. $*"; }
pass() { PASS=$((PASS + 1)); echo "PASS: $*"; }
fail() { FAIL=$((FAIL + 1)); echo "FAIL: $*"; }
skip() { SKIP=$((SKIP + 1)); echo "SKIP: $*"; }

# run_rc <cmd...> — capture combined output into OUT_TXT, rc into OUT_RC.
OUT_RC=0; OUT_TXT=""
run_rc() {
    OUT_RC=0; OUT_TXT=""
    OUT_TXT="$("$@" 2>&1)" || OUT_RC=$?
}

FX="$(mktemp -d "${TMPDIR:-/tmp}/sec-audit-pack.XXXXXX")"
cleanup() { rm -rf "$FX"; }
trap cleanup EXIT

BIN="$FX/bin"; mkdir -p "$BIN"

# ---------------------------------------------------------------- fixtures --

# make_osv <dir> <count> — a flat OSV snapshot fixture with <count> entries.
make_osv() {
    _mo_dir="$1"; _mo_n="$2"
    rm -rf "$_mo_dir"
    mkdir -p "$_mo_dir"
    _mo_i=0
    while [ "$_mo_i" -lt "$_mo_n" ]; do
        printf '{"id":"GO-0000-0000","modified":"2026-01-01T00:00:00Z"}\n' \
            > "$_mo_dir/GHSA-test-$(printf '%04d' "$_mo_i").json"
        _mo_i=$((_mo_i + 1))
    done
}

# make_stamp <path> <epoch> — a freshness stamp fixture.
make_stamp() {
    _ms_path="$1"; _ms_epoch="$2"
    mkdir -p "$(dirname "$_ms_path")"
    {
        printf '{\n'
        printf '  "refreshed_at": "1970-01-01T00:00:00Z",\n'
        printf '  "refreshed_at_epoch": %s,\n' "$_ms_epoch"
        printf '  "osv_source": "fixture",\n'
        printf '  "osv_sha256": "fixture",\n'
        printf '  "osv_entry_count": 1001,\n'
        printf '  "trivy_db_updated_at": "2026-11-30T00:00:00Z",\n'
        printf '  "tool_versions": {"go": "1.26.1"}\n'
        printf '}\n'
    } > "$_ms_path"
}

# make_trivy_db <dir> — the trivy cache fixture.
make_trivy_db() {
    _mt="$1"
    mkdir -p "$_mt/db"
    printf '{"Version":2,"UpdatedAt":"2026-11-30T00:00:00Z","NextUpdate":"2099-01-01T00:00:00Z"}\n' > "$_mt/db/metadata.json"
    : > "$_mt/db/trivy.db"
}

# make_trivy_db_expired — a fixture whose NextUpdate is in the PAST.
make_trivy_db_expired() {
    _mt="$1"
    mkdir -p "$_mt/db"
    printf '{"Version":2,"UpdatedAt":"2020-01-01T00:00:00Z","NextUpdate":"2020-01-01T00:00:00Z"}\n' > "$_mt/db/metadata.json"
    : > "$_mt/db/trivy.db"
}

# make_module <dir> — a minimal Go module fixture.
make_module() {
    _mm="$1"
    mkdir -p "$_mm"
    printf 'module example.com/fixture\n\ngo 1.26\n' > "$_mm/go.mod"
    printf '' > "$_mm/go.sum"
}

# fixture_env — export the standard hermetic SECURITY_AUDIT_* env for a case.
fixture_env() {
    export SECURITY_AUDIT_GO_BIN="$BIN/go"
    export SECURITY_AUDIT_GOVULNCHECK_BIN="$BIN/govulncheck"
    export SECURITY_AUDIT_GITLEAKS_BIN="$BIN/gitleaks"
    export SECURITY_AUDIT_TRIVY_BIN="$BIN/trivy"
    export SECURITY_AUDIT_OSV_DIR="$FX/osv"
    export SECURITY_AUDIT_TRIVY_DB_DIR="$FX/trivy-db"
    export SECURITY_AUDIT_STAMP="$FX/stamp/freshness.json"
    export SECURITY_AUDIT_STAGING_DIR="$FX/staging"
    unset SECURITY_AUDIT_MAX_AGE_HOURS SECURITY_AUDIT_MIN_OSV_ENTRIES 2>/dev/null || true
}

# standard READY fixture: pinned shims + full snapshot + fresh stamp + trivy db
make_ready_fixture() {
    mkdir -p "$FX/out"
    make_osv "$FX/osv" 1001
    make_stamp "$FX/stamp/freshness.json" "$(date -u +%s)"
    make_trivy_db "$FX/trivy-db"
    write_shims
    fixture_env
}

# ------------------------------------------------------------------- shims --

# write_shims — fixture scanner shims. Behavior knobs (env, all optional):
#   FX_GO_VER (default 1.26.1)          FX_GV_VER (default v1.10.0)
#   FX_GV_SCAN_RC (default 0)           FX_GL_VER (default 8.30.1)
#   FX_GL_DETECT_RC (default 0)         FX_TV_VER (default 0.76.2)
#   FX_TV_FS_RC (default 0)             FX_TV_JSON (path of a JSON payload the
#                                                    trivy shim writes as output)
#   FX_GV_MUTATE (dir whose go.mod the govulncheck shim mutates — T14 only)
write_shims() {
    cat > "$BIN/go" <<'EOF'
#!/bin/bash
printf 'go version go%s darwin/arm64\n' "${FX_GO_VER:-1.26.1}"
exit 0
EOF
    cat > "$BIN/govulncheck" <<'EOF'
#!/bin/bash
if [ "${1:-}" = "-version" ]; then
    printf 'Scanner: govulncheck@%s\n' "${FX_GV_VER:-v1.10.0}"
    exit 0
fi
if [ -n "${FX_GV_MUTATE:-}" ] && [ -f "$FX_GV_MUTATE/go.mod" ]; then
    printf 'mutated-by-shim %s\n' "$$" >> "$FX_GV_MUTATE/go.mod"
fi
printf '=== Symbol Results ===\n(fixture shim output)\n'
printf 'ENV:GOPROXY=%s\n' "${GOPROXY:-}"
printf 'ENV:HTTP_PROXY=%s\n' "${HTTP_PROXY:-}"
printf 'ENV:HTTPS_PROXY=%s\n' "${HTTPS_PROXY:-}"
printf 'ENV:ALL_PROXY=%s\n' "${ALL_PROXY:-}"
printf 'ENV:GOFLAGS=%s\n' "${GOFLAGS:-}"
printf 'ENV:GOTOOLCHAIN=%s\n' "${GOTOOLCHAIN:-}"
printf 'ENV:GOVULNDB=%s\n' "${GOVULNDB:-}"
if [ -n "${FX_GV_MARKER:-}" ]; then
    touch "$FX_GV_MARKER"
fi
exit "${FX_GV_SCAN_RC:-0}"
EOF
    cat > "$BIN/gitleaks" <<'EOF'
#!/bin/bash
if [ "${1:-}" = "version" ]; then
    printf '%s\n' "${FX_GL_VER:-8.30.1}"
    exit 0
fi
_out=""
_prev=""
for _a in "$@"; do
    if [ "$_prev" = "--report-path" ]; then _out="$_a"; fi
    _prev="$_a"
done
if [ -n "$_out" ] && [ -n "${FX_GL_REPORT_JSON:-}" ] && [ -f "$FX_GL_REPORT_JSON" ]; then
    cat "$FX_GL_REPORT_JSON" > "$_out"
elif [ -n "$_out" ] && [ "${FX_GL_DETECT_RC:-0}" -eq 0 ]; then
    printf '[]\n' > "$_out"
fi
printf 'fixture shim: no leaks (redact)\n'
exit "${FX_GL_DETECT_RC:-0}"
EOF
    cat > "$BIN/trivy" <<'EOF'
#!/bin/bash
case "${1:-}" in
    --version)
        printf 'Version: %s\n' "${FX_TV_VER:-0.76.2}"
        exit 0 ;;
    image)
        exit "${FX_TV_IMG_RC:-0}" ;;
    fs)
        _out=""
        _prev=""
        for _a in "$@"; do
            if [ "$_prev" = "--output" ]; then _out="$_a"; fi
            _prev="$_a"
        done
        if [ -n "$_out" ]; then
            if [ -n "${FX_TV_JSON:-}" ] && [ -f "$FX_TV_JSON" ]; then
                cat "$FX_TV_JSON" > "$_out"
            else
                printf '{"Results":[{"Target":"go.mod","Secrets":[],"Vulnerabilities":[]}]}\n' > "$_out"
            fi
        fi
        exit "${FX_TV_FS_RC:-0}" ;;
    *)
        exit 0 ;;
esac
EOF
    chmod +x "$BIN/go" "$BIN/govulncheck" "$BIN/gitleaks" "$BIN/trivy"
}

# ---------------------------------------------------------------- T01 syntax --

echo "== T01: bash -n syntax of all lane scripts"
syn_ok=1
for s in provision.sh mirror-refresh.sh precondition.sh scan-offline.sh; do
    if bash -n "$LANE/$s" 2>"$FX/t01.err"; then
        note "$s: syntax OK"
    else
        syn_ok=0
        fail "T01 bash -n $s: $(cat "$FX/t01.err")"
    fi
done
if [ "$syn_ok" -eq 1 ]; then pass "T01 all four scripts parse"; fi

# ------------------------------------------------------- T02 provision usage --

echo "== T02: provision.sh usage errors"
run_rc bash "$LANE/provision.sh" bogus-subcommand
if [ "$OUT_RC" -eq 2 ]; then pass "T02a bogus subcommand -> exit 2"; else fail "T02a expected exit 2, got $OUT_RC"; fi
run_rc bash "$LANE/provision.sh" probe extra-arg
if [ "$OUT_RC" -eq 2 ]; then pass "T02b probe with extra arg -> exit 2"; else fail "T02b expected exit 2, got $OUT_RC"; fi
run_rc bash "$LANE/provision.sh" warm-cache
if [ "$OUT_RC" -eq 2 ]; then pass "T02c warm-cache without a dir -> exit 2"; else fail "T02c expected exit 2, got $OUT_RC"; fi

# ---------------------------------------------------- T03 precondition usage --

echo "== T03: precondition.sh usage errors"
run_rc bash "$LANE/precondition.sh" --bogus
if [ "$OUT_RC" -eq 2 ]; then pass "T03a --bogus -> exit 2"; else fail "T03a expected exit 2, got $OUT_RC"; fi
run_rc bash "$LANE/precondition.sh" extra-positional
if [ "$OUT_RC" -eq 2 ]; then pass "T03b extra positional -> exit 2"; else fail "T03b expected exit 2, got $OUT_RC"; fi

# ------------------------------------------------------- T04 scan usage errs --

echo "== T04: scan-offline.sh usage errors"
run_rc bash "$LANE/scan-offline.sh"
if [ "$OUT_RC" -eq 2 ]; then pass "T04a no args -> exit 2"; else fail "T04a expected exit 2, got $OUT_RC"; fi
make_module "$FX/mod/usage"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/usage" --frobnicate
if [ "$OUT_RC" -eq 2 ]; then pass "T04b unknown option -> exit 2"; else fail "T04b expected exit 2, got $OUT_RC"; fi

# ------------------------------------------- T05 precondition NOT READY (cold) --

echo "== T05: precondition NOT READY on a cold fixture (missing tools + snapshot)"
fixture_env
# point the tool overrides at NONEXISTENT paths so the check is host-independent
export SECURITY_AUDIT_GO_BIN="$FX/missing/go"
export SECURITY_AUDIT_GOVULNCHECK_BIN="$FX/missing/govulncheck"
export SECURITY_AUDIT_GITLEAKS_BIN="$FX/missing/gitleaks"
export SECURITY_AUDIT_TRIVY_BIN="$FX/missing/trivy"
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ]; then
    pass "T05a cold fixture -> exit 1"
else
    fail "T05a expected exit 1, got $OUT_RC: $OUT_TXT"
fi
for toolname in go govulncheck gitleaks trivy osv-snapshot freshness-stamp trivy-db; do
    case "$OUT_TXT" in
        *"FAIL"*"$toolname"*) note "names [FAIL] $toolname" ;;
        *) fail "T05b output does not flag '$toolname' as FAIL" ;;
    esac
done

# --------------------------------------------------- T06 precondition READY --

echo "== T06: precondition READY on a full fixture (+ --json)"
make_ready_fixture
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 0 ]; then pass "T06a full fixture -> exit 0"; else fail "T06a expected exit 0, got $OUT_RC: $OUT_TXT"; fi
case "$OUT_TXT" in *"READY (7 checks passed)"*) pass "T06b verdict line present" ;; *) fail "T06b no READY verdict line: $OUT_TXT" ;; esac
run_rc bash "$LANE/precondition.sh" --json
if [ "$OUT_RC" -eq 0 ] && printf '%s' "$OUT_TXT" | grep -q '"ready": true'; then
    pass "T06c --json ready:true + exit 0"
else
    fail "T06c --json mode broken (rc=$OUT_RC): $OUT_TXT"
fi

# -------------------------------------------------------- T07/T08 stamp age --

echo "== T07: stale stamp -> NOT READY"
make_ready_fixture
make_stamp "$FX/stamp/freshness.json" "$(($(date -u +%s) - 7200))"
export SECURITY_AUDIT_MAX_AGE_HOURS=1
run_rc bash "$LANE/precondition.sh"
unset SECURITY_AUDIT_MAX_AGE_HOURS
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q "STALE"; then
    pass "T07 stale stamp detected -> exit 1"
else
    fail "T07 expected exit 1 + STALE, got rc=$OUT_RC: $OUT_TXT"
fi

echo "== T08: SECURITY_AUDIT_MAX_AGE_HOURS=0 -> even a fresh stamp is stale"
make_ready_fixture
make_stamp "$FX/stamp/freshness.json" "$(($(date -u +%s) - 3600))"
export SECURITY_AUDIT_MAX_AGE_HOURS=0
run_rc bash "$LANE/precondition.sh"
unset SECURITY_AUDIT_MAX_AGE_HOURS
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q "STALE"; then
    pass "T08 zero max age -> stale -> exit 1"
else
    fail "T08 expected exit 1, got rc=$OUT_RC: $OUT_TXT"
fi

echo "== T20: stamp in the FUTURE -> NOT READY (clock-skew refusal)"
make_ready_fixture
make_stamp "$FX/stamp/freshness.json" "$(($(date -u +%s) + 100000))"
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q "FUTURE"; then
    pass "T20 future stamp refused -> exit 1"
else
    fail "T20 expected exit 1 + FUTURE, got rc=$OUT_RC: $OUT_TXT"
fi

# -------------------------------------------------------- T09 osv count gate --

echo "== T09: OSV snapshot below the entry floor -> NOT READY"
make_ready_fixture
make_osv "$FX/osv" 999
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q "osv-snapshot"; then
    pass "T09 999-entry snapshot -> exit 1"
else
    fail "T09 expected exit 1 naming osv-snapshot, got rc=$OUT_RC: $OUT_TXT"
fi

# ------------------------------------------ T10 mirror-refresh refusal --

echo "== T10: mirror-refresh refuses without egress (exit 3), nothing swapped"
make_ready_fixture
rm -f "$FX/stamp/freshness.json"
printf '{"id":"sentinel"}\n' > "$FX/osv/GHSA-sentinel-0000.json"
# no proxies: the refusal test needs a DIRECT connection-refused, instantly
unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy 2>/dev/null || true
# trivy shim so the refresh's FIRST leg (trivy DB) never touches the network
export SECURITY_AUDIT_TRIVY_BIN="$BIN/trivy"
export SECURITY_AUDIT_OSV_URL="http://127.0.0.1:9/osv-all.zip"
run_rc bash "$LANE/mirror-refresh.sh"
unset SECURITY_AUDIT_OSV_URL
if [ "$OUT_RC" -eq 3 ]; then
    pass "T10a refused with exit 3"
else
    fail "T10a expected exit 3, got $OUT_RC: $OUT_TXT"
fi
case "$OUT_TXT" in
    *"no egress"*) pass "T10b message names the no-egress rule" ;;
    *) fail "T10b no 'no egress' message: $OUT_TXT" ;;
esac
if [ -f "$FX/osv/GHSA-sentinel-0000.json" ]; then
    pass "T10c OSV dir untouched (sentinel intact)"
else
    fail "T10c OSV dir was modified on refusal"
fi
if [ ! -e "$FX/stamp/freshness.json" ]; then
    pass "T10d no stamp written on refusal"
else
    fail "T10d a stamp was written despite refusal"
fi
_osv_n=0
for _f in "$FX/osv"/*.json; do
    if [ -e "$_f" ]; then _osv_n=$((_osv_n + 1)); fi
done
if [ "$_osv_n" -eq 1002 ]; then
    pass "T10e OSV entry count intact (1002 = fixture + sentinel)"
else
    fail "T10e OSV entry count changed: $_osv_n"
fi

# ------------------------------------------------- T11 precondition READ-ONLY --

echo "== T11: precondition is strictly READ-ONLY (fixture snapshot identical)"
make_ready_fixture
FX2="$(mktemp -d "${TMPDIR:-/tmp}/sec-audit-pack2.XXXXXX")"
(cd "$FX" && find . | sort) > "$FX2/t11.before"
run_rc bash "$LANE/precondition.sh"
(cd "$FX" && find . | sort) > "$FX2/t11.after"
if diff "$FX2/t11.before" "$FX2/t11.after" > "$FX2/t11.diff" 2>&1; then
    pass "T11 fixture tree unchanged by the probe"
else
    fail "T11 probe WROTE something: $(cat "$FX2/t11.diff")"
fi
rm -rf "$FX2"

# ------------------------------------- T12 scan-offline precondition unmet --

echo "== T12: scan-offline refuses (exit 3) when the stamp is missing"
make_ready_fixture
rm -f "$FX/stamp/freshness.json"
make_module "$FX/mod/t12"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t12" --out "$FX/out/t12"
if [ "$OUT_RC" -eq 3 ]; then
    pass "T12a missing stamp -> exit 3"
else
    fail "T12a expected exit 3, got $OUT_RC: $OUT_TXT"
fi
case "$OUT_TXT" in *"STAMP"*|*"stamp"*) pass "T12b message names the stamp" ;; *) fail "T12b message does not name the stamp: $OUT_TXT" ;; esac

# ------------------------------------------------ T13 --out containment gate --

echo "== T13: scan-offline refuses --out inside the module (BEFORE creating it)"
make_ready_fixture
make_module "$FX/mod/t13"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t13" --out "$FX/mod/t13/artifacts"
if [ "$OUT_RC" -eq 2 ]; then
    pass "T13a --out inside module -> exit 2"
else
    fail "T13a expected exit 2, got $OUT_RC: $OUT_TXT"
fi
if [ ! -e "$FX/mod/t13/artifacts" ]; then
    pass "T13b refusal did not create the dir inside the module"
else
    fail "T13b the refusal itself mutated the module (created artifacts/)"
fi

# ---------------------------------------------------- T14 mutation guard (4) --

echo "== T14: scan-offline exits 4 when the module is mutated mid-scan"
make_ready_fixture
make_module "$FX/mod/t14"
export FX_GV_MUTATE="$FX/mod/t14"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t14" --out "$FX/out/t14"
unset FX_GV_MUTATE
if [ "$OUT_RC" -eq 4 ]; then
    pass "T14a mutated go.mod detected -> exit 4"
else
    fail "T14a expected exit 4, got $OUT_RC: $OUT_TXT"
fi

# ---------------------------------------------------------- T15 findings (1) --

echo "== T15: scan-offline reports findings -> exit 1, artifacts present"
make_ready_fixture
make_module "$FX/mod/t15"
export FX_GV_SCAN_RC=3
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t15" --out "$FX/out/t15"
unset FX_GV_SCAN_RC
if [ "$OUT_RC" -eq 1 ]; then
    pass "T15a govulncheck rc=3 -> findings exit 1"
else
    fail "T15a expected exit 1, got $OUT_RC: $OUT_TXT"
fi
if [ -s "$FX/out/t15/govulncheck.txt" ]; then
    pass "T15b govulncheck artifact written"
else
    fail "T15b govulncheck artifact missing/empty"
fi

# ------------------------------------------- T16 trivy secret redaction case --

echo "== T16: trivy secret match lines are REDACTED everywhere"
make_ready_fixture
make_module "$FX/mod/t16"
mkdir -p "$FX/payload"
cat > "$FX/payload/trivy.json" <<'EOF'
{"Results":[{"Target":"config.yaml","Secrets":[{"RuleID":"generic-api-key","Category":"Secrets","Severity":"HIGH","MatchedLine":"SUPERSECRETVALUE=totally-real-42","StartLine":3,"EndLine":3}],"Vulnerabilities":[]}]}
EOF
export FX_TV_JSON="$FX/payload/trivy.json"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t16" --out "$FX/out/t16"
unset FX_TV_JSON
if [ "$OUT_RC" -eq 1 ]; then
    pass "T16a trivy secret counted -> findings exit 1"
else
    fail "T16a expected exit 1, got $OUT_RC: $OUT_TXT"
fi
if [ -f "$FX/out/t16/trivy.json" ] && grep -q 'SUPERSECRETVALUE' "$FX/out/t16/trivy.json"; then
    fail "T16b RAW secret value survived in trivy.json"
else
    pass "T16b no raw secret value in trivy.json"
fi
if grep -q '\[REDACTED\]' "$FX/out/t16/trivy.json"; then
    pass "T16c match line replaced by [REDACTED]"
else
    fail "T16c no [REDACTED] marker in trivy.json"
fi
if grep -q 'generic-api-key.*config.yaml:3-3' "$FX/out/t16/trivy-summary.txt"; then
    pass "T16d summary reports the fingerprint (rule id + location)"
else
    fail "T16d summary missing the fingerprint line: $(cat "$FX/out/t16/trivy-summary.txt" 2>/dev/null)"
fi
if printf '%s' "$OUT_TXT" | grep -q 'SUPERSECRETVALUE'; then
    fail "T16e stdout printed the secret value"
else
    pass "T16e stdout carries no secret value"
fi

# -------------------------------------------------------------- T17 clean (0) --

echo "== T17: clean scan -> exit 0"
make_ready_fixture
make_module "$FX/mod/t17"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t17" --out "$FX/out/t17"
if [ "$OUT_RC" -eq 0 ]; then
    pass "T17 clean scan -> exit 0"
else
    fail "T17 expected exit 0, got $OUT_RC: $OUT_TXT"
fi

# --------------------------------------------------------- T18 tool error (2) --

echo "== T18: a scanner failing outright -> exit 2 (tool error)"
make_ready_fixture
make_module "$FX/mod/t18"
export FX_GV_SCAN_RC=7
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t18" --out "$FX/out/t18"
unset FX_GV_SCAN_RC
if [ "$OUT_RC" -eq 2 ]; then
    pass "T18 govulncheck rc=7 -> tool error exit 2"
else
    fail "T18 expected exit 2, got $OUT_RC: $OUT_TXT"
fi

# ----------------------------------------------- T19 version-gate mutations --

echo "== T19: version gates reject off-pin tools"
make_ready_fixture
export FX_GO_VER=1.25.9
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q 'FAIL] go:'; then
    pass "T19a go 1.25.9 < pin -> FAIL"
else
    fail "T19a go below-min not rejected (rc=$OUT_RC)"
fi
export FX_GO_VER=1.27.0
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 0 ]; then
    pass "T19b go 1.27.0 >= pin accepted (floor, not exact)"
else
    fail "T19b go 1.27.0 wrongly rejected (rc=$OUT_RC): $OUT_TXT"
fi
unset FX_GO_VER
export FX_GV_VER=v1.9.0
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q 'FAIL] govulncheck'; then
    pass "T19c govulncheck v1.9.0 -> FAIL"
else
    fail "T19c govulncheck off-pin not rejected (rc=$OUT_RC)"
fi
unset FX_GV_VER
export FX_GL_VER=8.30.0
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q 'FAIL] gitleaks'; then
    pass "T19d gitleaks 8.30.0 -> FAIL"
else
    fail "T19d gitleaks off-pin not rejected (rc=$OUT_RC)"
fi
unset FX_GL_VER
export FX_TV_VER=0.76.3
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q 'FAIL] trivy'; then
    pass "T19e trivy 0.76.3 -> FAIL"
else
    fail "T19e trivy off-pin not rejected (rc=$OUT_RC)"
fi
unset FX_TV_VER

# ------------------------------------------- T23 gitleaks report capture --

echo "== T23: gitleaks findings reach the artifacts (report file + redacted summary)"
make_ready_fixture
make_module "$FX/mod/t23"
mkdir -p "$FX/payload"
cat > "$FX/payload/gitleaks.json" <<'EOF'
[{"RuleID":"generic-api-key","Description":"Generic API Key","File":"config/app.yaml","StartLine":11,"EndLine":11,"Secret":"GITLEAKSSECRET=real-value-99","Commit":"0123456789abcdef0123456789abcdef01234567"}]
EOF
export FX_GL_REPORT_JSON="$FX/payload/gitleaks.json"
export FX_GL_DETECT_RC=1
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t23" --out "$FX/out/t23"
unset FX_GL_REPORT_JSON FX_GL_DETECT_RC
if [ "$OUT_RC" -eq 1 ]; then
    pass "T23a gitleaks leak -> findings exit 1"
else
    fail "T23a expected exit 1, got $OUT_RC: $OUT_TXT"
fi
if [ -f "$FX/out/t23/gitleaks-summary.txt" ] && grep -q '^leaks: 1' "$FX/out/t23/gitleaks-summary.txt"; then
    pass "T23b gitleaks summary counts the leak"
else
    fail "T23b gitleaks summary missing the leak count: $(cat "$FX/out/t23/gitleaks-summary.txt" 2>/dev/null)"
fi
if grep -q 'generic-api-key.*config/app.yaml:11' "$FX/out/t23/gitleaks-summary.txt"; then
    pass "T23c gitleaks summary reports the fingerprint (rule id + location)"
else
    fail "T23c gitleaks summary missing the fingerprint line"
fi
if grep -q 'GITLEAKSSECRET' "$FX/out/t23/gitleaks.json"; then
    fail "T23d RAW secret survived in gitleaks.json"
else
    pass "T23d no raw secret in gitleaks.json"
fi
if grep -q 'GITLEAKSSECRET' "$FX/out/t23/gitleaks-summary.txt"; then
    fail "T23e RAW secret survived in gitleaks-summary.txt"
else
    pass "T23e no raw secret in gitleaks-summary.txt"
fi
if printf '%s' "$OUT_TXT" | grep -q 'GITLEAKSSECRET'; then
    fail "T23f stdout printed the secret value"
else
    pass "T23f stdout carries no secret value"
fi

# ------------------------------------------- T24 expired trivy DB --

echo "== T24: an EXPIRED trivy DB fails the probe (exit 1) AND the scan (exit 3, pre-flight)"
# T24a: expired fixture DB -> probe exit 1 naming the expiry
make_ready_fixture
make_trivy_db_expired "$FX/trivy-db"
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -qi "EXPIRED"; then
    pass "T24a expired trivy DB -> probe exit 1 (names EXPIRED)"
else
    fail "T24a expected exit 1 + EXPIRED, got rc=$OUT_RC: $OUT_TXT"
fi
case "$OUT_TXT" in
    *"mirror-refresh.sh"*) pass "T24b probe names the cure (mirror-refresh.sh)" ;;
    *) fail "T24b probe does not name the cure: $OUT_TXT" ;;
esac

# T24c: a DB whose metadata.json has NO NextUpdate field -> probe exit 1
make_ready_fixture
printf '{"Version":2,"UpdatedAt":"2026-11-30T00:00:00Z"}\n' > "$FX/trivy-db/db/metadata.json"
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -qi "NextUpdate"; then
    pass "T24c missing NextUpdate field -> probe exit 1 (names NextUpdate)"
else
    fail "T24c expected exit 1 naming NextUpdate, got rc=$OUT_RC: $OUT_TXT"
fi

# T24d: an expired trivy DB -> scan-offline exits 3 in the PRE-FLIGHT
make_ready_fixture
make_trivy_db_expired "$FX/trivy-db"
make_module "$FX/mod/t24"
export FX_GV_MARKER="$FX/t24-gv-ran.marker"
rm -f "$FX/t24-gv-ran.marker"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t24" --out "$FX/out/t24"
unset FX_GV_MARKER
if [ "$OUT_RC" -eq 3 ]; then
    pass "T24d expired trivy DB -> scan exit 3 (pre-flight refusal)"
else
    fail "T24d expected exit 3, got $OUT_RC: $OUT_TXT"
fi
case "$OUT_TXT" in
    *"EXPIRED"*) pass "T24e scan message names EXPIRED" ;;
    *) fail "T24e scan message does not name EXPIRED: $OUT_TXT" ;;
esac
case "$OUT_TXT" in
    *"mirror-refresh.sh"*) pass "T24f scan message names the cure (mirror-refresh.sh)" ;;
    *) fail "T24f scan message does not name the cure: $OUT_TXT" ;;
esac
if [ ! -e "$FX/t24-gv-ran.marker" ]; then
    pass "T24g pre-flight: govulncheck NEVER ran (no marker file) — refusal happened before the scanners"
else
    fail "T24g govulncheck RAN despite the expired DB (marker present) — refusal was NOT in the pre-flight"
fi
if [ ! -e "$FX/out/t24/govulncheck.txt" ]; then
    pass "T24h no govulncheck artifact written (refusal before artifacts)"
else
    fail "T24h govulncheck.txt exists — the scan ran past the pre-flight"
fi

# T24i: a FUTURE NextUpdate keeps the probe READY (avoids a vacuous always-fail check).
make_ready_fixture
run_rc bash "$LANE/precondition.sh"
if [ "$OUT_RC" -eq 0 ]; then
    pass "T24i future NextUpdate -> probe READY (exit 0)"
else
    fail "T24i expected exit 0 with a future NextUpdate, got $OUT_RC: $OUT_TXT"
fi

# T24j: an UNPARSEABLE NextUpdate -> probe exit 1 naming the value AND scan exit 3
# naming the cure. Regression for the silent-abort defect: rfc3339_epoch returns 1,
# and the pre-fix unguarded assignment aborts under set -euo pipefail BEFORE the
# guard can print (probe: empty output, rc=1; scan: rc=1 instead of 3).
make_ready_fixture
printf '{"Version":2,"UpdatedAt":"2026-11-30T00:00:00Z","NextUpdate":"not-a-timestamp"}\n' > "$FX/trivy-db/db/metadata.json"
run_rc bash "$LANE/precondition.sh"
_probe_rc="$OUT_RC"; _probe_txt="$OUT_TXT"
make_module "$FX/mod/t24j"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t24j" --out "$FX/out/t24j"
if [ "$_probe_rc" -eq 1 ] && printf '%s' "$_probe_txt" | grep -q 'not-a-timestamp' \
   && [ "$OUT_RC" -eq 3 ] && printf '%s' "$OUT_TXT" | grep -q 'mirror-refresh.sh'; then
    pass "T24j unparseable NextUpdate -> probe exit 1 (names value) + scan exit 3 (names mirror-refresh.sh)"
else
    fail "T24j expected probe rc=1 naming value + scan rc=3 naming mirror-refresh.sh, got probe rc=$_probe_rc: $_probe_txt ; scan rc=$OUT_RC: $OUT_TXT"
fi

# -------------------------------------------- T22 hermetic env hard-block --

echo "== T22: the scanners are handed the hermetic recipe (network hard-block)"
make_ready_fixture
make_module "$FX/mod/t22"
run_rc bash "$LANE/scan-offline.sh" "$FX/mod/t22" --out "$FX/out/t22"
if [ "$OUT_RC" -ne 0 ]; then
    fail "T22a clean scan expected exit 0, got $OUT_RC: $OUT_TXT"
else
    pass "T22a clean scan ran"
fi
ENVF="$FX/out/t22/govulncheck.txt"
for pair in "GOPROXY=off" "HTTP_PROXY=http://127.0.0.1:9" "HTTPS_PROXY=http://127.0.0.1:9" \
            "ALL_PROXY=http://127.0.0.1:9" "GOFLAGS=-mod=readonly" "GOTOOLCHAIN=local"; do
    if grep -q "^ENV:$pair\$" "$ENVF" 2>/dev/null; then
        note "pinned $pair"
    else
        fail "T22b scanner env does not carry $pair (artifact: $(grep '^ENV:' "$ENVF" 2>/dev/null | tr '\n' ' '))"
    fi
done
if grep -q '^ENV:GOVULNDB=file://' "$ENVF" 2>/dev/null; then
    fail "T22c GOVULNDB env is set — govulncheck v1.10.0 has NO such env var (the -db flag is the only selector)"
else
    pass "T22c no bogus GOVULNDB env (the -db flag carries the mirror)"
fi

# ------------------------------------------- T21 provision probe verdicts --

echo "== T21: provision.sh probe verdicts (shimmed READY / cold NOT READY)"
make_ready_fixture
run_rc bash "$LANE/provision.sh" probe
if [ "$OUT_RC" -eq 0 ] && printf '%s' "$OUT_TXT" | grep -q "READY"; then
    pass "T21a shimmed toolchain -> exit 0 READY"
else
    fail "T21a expected exit 0 + READY, got rc=$OUT_RC: $OUT_TXT"
fi
export SECURITY_AUDIT_GO_BIN="$FX/missing/go"
export SECURITY_AUDIT_GOVULNCHECK_BIN="$FX/missing/govulncheck"
export SECURITY_AUDIT_GITLEAKS_BIN="$FX/missing/gitleaks"
export SECURITY_AUDIT_TRIVY_BIN="$FX/missing/trivy"
run_rc bash "$LANE/provision.sh" probe
if [ "$OUT_RC" -eq 1 ] && printf '%s' "$OUT_TXT" | grep -q "NOT READY"; then
    pass "T21b cold toolchain -> exit 1 + NOT READY"
else
    fail "T21b expected exit 1 + NOT READY, got rc=$OUT_RC: $OUT_TXT"
fi
for toolname in go govulncheck gitleaks trivy; do
    case "$OUT_TXT" in
        *"$toolname"*) note "NOT READY names $toolname" ;;
        *) fail "T21c NOT READY output does not name '$toolname'" ;;
    esac
done

# ------------------------------------------------------- T-REAL live probe --

echo "== T-REAL: real provision.sh probe on THIS host (gated on the real tools)"
_real_ok=1
[ -x /usr/local/go/bin/go ] || _real_ok=0
[ -x "${HOME}/go/bin/govulncheck" ] || _real_ok=0
[ -x /opt/homebrew/bin/gitleaks ] || _real_ok=0
[ -x /opt/homebrew/bin/trivy ] || _real_ok=0
if [ "$_real_ok" -eq 1 ]; then
    run_rc env -u SECURITY_AUDIT_GO_BIN -u SECURITY_AUDIT_GOVULNCHECK_BIN \
        -u SECURITY_AUDIT_GITLEAKS_BIN -u SECURITY_AUDIT_TRIVY_BIN \
        -u SECURITY_AUDIT_OSV_DIR -u SECURITY_AUDIT_TRIVY_DB_DIR \
        -u SECURITY_AUDIT_STAMP -u SECURITY_AUDIT_STAGING_DIR \
        bash "$LANE/provision.sh" probe
    if [ "$OUT_RC" -eq 0 ]; then
        pass "T-REAL live probe READY (exit 0)"
    else
        fail "T-REAL live probe expected exit 0, got $OUT_RC: $OUT_TXT"
    fi
else
    skip "T-REAL: real toolchain not fully present on this host"
fi

# ------------------------------------------------------------------ summary --

echo ""
if [ "$FAIL" -eq 0 ]; then
    echo "RESULT: PASS ($PASS passed, $FAIL failed, $SKIP skipped)"
    exit 0
fi
echo "RESULT: FAIL ($PASS passed, $FAIL failed, $SKIP skipped)"
exit 1
