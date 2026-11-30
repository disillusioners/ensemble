#!/usr/bin/env bash
# test/packs/security_audit_docker_scope_test.sh
#
# Pack: security_audit_docker_scope — hermetic coverage for the
# CREDENTIAL-STORE ISOLATION that the air-gapped audit lane's host-side
# refresh applies to the trivy DB download.
#
# WHY THIS PACK EXISTS (coverage gap, not a new feature):
#   The lane's other pack (security_audit_scripts) has exactly ONE
#   mirror-refresh leg (T10), which refuses at the egress step — so the
#   `DOCKER_CONFIG="$TRIVY_DOCKER_CONFIG"` scoping on the trivy DOWNLOAD
#   (module F of pok-frontdoor-audit-fix2) had NO automated coverage at all.
#   The merged change's only other production edits are the two `|| true`
#   guards, which T24j covers.
#
# WHAT IT PINS:
#   The trivy DOWNLOAD must never consult the host's docker credential store
#   by accident: on this host ~/.docker/config.json declares
#   "credsStore": "desktop" and docker-credential-desktop is NOT installed,
#   which aborted the download with "error getting credentials". The fix
#   scopes an EMPTY DOCKER_CONFIG to the download process ONLY, and lets an
#   operator override it.
#
# Legs (5 asserts over 4 runs):
#   DS1  default (neither var set)     -> the download gets an EMPTY,
#                                         task-scoped credential store, NOT
#                                         the host's config
#   DS2  SECURITY_AUDIT_DOCKER_CONFIG  -> the operator override, verbatim
#   DS3  DOCKER_CONFIG                 -> the ambient value, verbatim
#   DS4  precedence                    -> SECURITY_AUDIT_DOCKER_CONFIG wins
#   DS5  the host's docker config file is NEVER read/written by the refresh
#
# The shim records EVERY trivy invocation, because the refresh calls trivy
# TWICE: the download (`image --download-db-only`, which carries the scoped
# DOCKER_CONFIG) and the stamp's version probe (`--version`, which does
# NOT — a version probe never touches the credential store). The assertions
# read the DOWNLOAD invocation; the probe invocation is reported, not asserted.
#
# HERMETIC: a FAKE HOME, a shimmed curl (serves a local zip — NO network),
# a shimmed trivy (records its DOCKER_CONFIG and writes a metadata.json),
# shimmed go/govulncheck/gitleaks. Every write lands inside the mktemp dir;
# the real ~/.docker/config.json is never touched.
#
# Exit codes: 0 = PASS, 1 = FAIL.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
LANE="$REPO_ROOT/scripts/security-audit"

PASS=0; FAIL=0
note() { echo "  .. $*"; }
pass() { PASS=$((PASS + 1)); echo "PASS: $*"; }
fail() { FAIL=$((FAIL + 1)); echo "FAIL: $*"; }

FX="$(mktemp -d "${TMPDIR:-/tmp}/sec-audit-docker-scope.XXXXXX")"
cleanup() { rm -rf "$FX"; }
trap cleanup EXIT

BIN="$FX/bin"; mkdir -p "$BIN"

# --- fake home: the "host" whose docker config must never be consulted -----
HOME_FAKE="$FX/home"; mkdir -p "$HOME_FAKE/.docker"
HOST_CFG="$HOME_FAKE/.docker/config.json"
printf '{"credsStore":"desktop","marker":"host-config-must-not-be-consulted"}\n' > "$HOST_CFG"
HOST_CFG_SHA_BEFORE="$(shasum -a 256 "$HOST_CFG" | cut -d' ' -f1)"

# --- the local OSV bundle the curl shim serves (NO network) ----------------
mkdir -p "$FX/osv-src"
for _i in 1 2 3; do
    printf '{"id":"GO-TEST-000%s","modified":"2026-01-01T00:00:00Z"}\n' "$_i" \
        > "$FX/osv-src/GO-TEST-000$_i.json"
done
python3 - "$FX/osv-src" "$FX/osv-all.zip" <<'PYEOF'
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
    for name in sorted(os.listdir(src)):
        zf.write(os.path.join(src, name), arcname=name)
PYEOF

# --- shims -----------------------------------------------------------------
# The trivy shim APPENDS one line per invocation:
#     <invocation-kind> <DOCKER_CONFIG value>
# so a later invocation can never overwrite an earlier one's record.
cat > "$BIN/trivy" <<EOF
#!/bin/bash
_dc="\${DOCKER_CONFIG:-}"
_kind="other"
for _a in "\$@"; do
    if [ "\$_a" = "image" ]; then _kind="download"; fi
    if [ "\$_a" = "--version" ]; then _kind="version"; fi
done
printf '%s|%s\n' "\$_kind" "\$_dc" >> "$FX/trivy-invocations.txt"
if [ "\$_kind" = "download" ]; then
    if [ -n "\$_dc" ] && [ -d "\$_dc" ]; then
        ls -A "\$_dc" > "$FX/trivy-store-ls.txt" 2>/dev/null || : > "$FX/trivy-store-ls.txt"
    else
        : > "$FX/trivy-store-ls.txt"
    fi
fi
_cache=""; _prev=""
for _a in "\$@"; do
    if [ "\$_prev" = "--cache-dir" ]; then _cache="\$_a"; fi
    _prev="\$_a"
done
if [ -n "\$_cache" ]; then
    mkdir -p "\$_cache/db"
    printf '{"Version":2,"UpdatedAt":"2026-01-01T00:00:00Z","NextUpdate":"2099-01-01T00:00:00Z"}\n' \
        > "\$_cache/db/metadata.json"
fi
exit 0
EOF
chmod +x "$BIN/trivy"

cat > "$BIN/curl" <<EOF
#!/bin/bash
# Shim: emulate 'curl -fSL --max-time N --connect-timeout N -o OUT -w %{http_code} URL'
# by serving the local zip. NO network egress.
_out=""; _prev=""
for _a in "\$@"; do
    case "\$_prev" in
        -o) _out="\$_a" ;;
    esac
    case "\$_a" in
        -o|--max-time|--connect-timeout|-w) _prev="\$_a" ;;
        *) _prev="" ;;
    esac
done
if [ -n "\$_out" ]; then cp "$FX/osv-all.zip" "\$_out"; fi
printf '200'
exit 0
EOF
chmod +x "$BIN/curl"

cat > "$BIN/go" <<'EOF'
#!/bin/bash
printf 'go version go1.26.1 darwin/arm64\n'
exit 0
EOF
cat > "$BIN/govulncheck" <<'EOF'
#!/bin/bash
printf 'Scanner: govulncheck@v1.10.0\n'
exit 0
EOF
cat > "$BIN/gitleaks" <<'EOF'
#!/bin/bash
printf '8.30.1\n'
exit 0
EOF
chmod +x "$BIN/go" "$BIN/govulncheck" "$BIN/gitleaks"

# --- run the refresh under a leg's env ------------------------------------
# run_refresh [env VAR=VAL ...] — the DOWNLOAD invocation's credential scope
# lands in $FX/scope-download; every invocation is logged to
# $FX/trivy-invocations.txt.
run_refresh() {
    rm -f "$FX/trivy-invocations.txt" "$FX/trivy-store-ls.txt"
    rm -rf "$FX/osv" "$FX/trivy-db" "$FX/stamp" "$FX/staging"
    OUT_RC=0
    OUT_TXT="$(env PATH="$BIN:$PATH" HOME="$HOME_FAKE" \
        SECURITY_AUDIT_OSV_URL="https://osv.invalid/all.zip" \
        SECURITY_AUDIT_OSV_DIR="$FX/osv" \
        SECURITY_AUDIT_TRIVY_DB_DIR="$FX/trivy-db" \
        SECURITY_AUDIT_STAMP="$FX/stamp/freshness.json" \
        SECURITY_AUDIT_STAGING_DIR="$FX/staging" \
        SECURITY_AUDIT_MIN_OSV_ENTRIES=3 \
        SECURITY_AUDIT_GO_BIN="$BIN/go" \
        SECURITY_AUDIT_GOVULNCHECK_BIN="$BIN/govulncheck" \
        SECURITY_AUDIT_GITLEAKS_BIN="$BIN/gitleaks" \
        SECURITY_AUDIT_TRIVY_BIN="$BIN/trivy" \
        "$@" \
        bash "$LANE/mirror-refresh.sh" 2>&1)" || OUT_RC=$?
    RC="$OUT_RC"; TXT="$OUT_TXT"
    SCOPE=""; SCOPE_LS=""; PROBE=""
    if [ -f "$FX/trivy-invocations.txt" ]; then
        # the DOWNLOAD invocation's scope (first 'download|' record)
        SCOPE="$(grep '^download|' "$FX/trivy-invocations.txt" | head -n 1 | cut -d'|' -f2-)"
        # the stamp's version-probe scope (informational)
        PROBE="$(grep '^version|' "$FX/trivy-invocations.txt" | head -n 1 | cut -d'|' -f2-)"
    fi
    [ -f "$FX/trivy-store-ls.txt" ] && SCOPE_LS="$(cat "$FX/trivy-store-ls.txt")"
}

echo "== DS: the trivy DB download must not consult the host docker credential store"

# ---- DS1: default -> an EMPTY, task-scoped credential store ----------------
run_refresh
if [ "$RC" -ne 0 ]; then
    fail "DS1 refresh did not complete (rc=$RC): $TXT"
elif [ -z "$SCOPE" ]; then
    fail "DS1 the trivy DOWNLOAD ran with NO DOCKER_CONFIG (pre-fix shape: the host credential store would be consulted)"
elif [ "$SCOPE" = "$HOST_CFG" ]; then
    fail "DS1 the trivy DOWNLOAD was handed the HOST docker config verbatim ($SCOPE) — the host credential store is still consulted"
elif [ "${SCOPE#"$FX/staging/"}" = "$SCOPE" ]; then
    fail "DS1 the trivy credential store is not task-scoped under the staging dir: $SCOPE"
elif [ -n "$SCOPE_LS" ]; then
    fail "DS1 the scoped credential store is NOT empty: $(printf '%s' "$SCOPE_LS" | tr '\n' ' ')"
else
    pass "DS1 default: the trivy download gets an EMPTY task-scoped credential store (not the host's)"
fi

# ---- DS2: SECURITY_AUDIT_DOCKER_CONFIG override --------------------------
mkdir -p "$FX/opcfg"; printf 'operator-store\n' > "$FX/opcfg/operator-marker"
run_refresh env SECURITY_AUDIT_DOCKER_CONFIG="$FX/opcfg"
if [ "$RC" -ne 0 ]; then
    fail "DS2 refresh did not complete (rc=$RC): $TXT"
elif [ "$SCOPE" != "$FX/opcfg" ]; then
    fail "DS2 SECURITY_AUDIT_DOCKER_CONFIG not honoured by the download (trivy saw: '$SCOPE')"
else
    pass "DS2 SECURITY_AUDIT_DOCKER_CONFIG override is used verbatim by the download"
fi

# ---- DS3: ambient DOCKER_CONFIG ------------------------------------------
mkdir -p "$FX/ambientcfg"; printf 'ambient-store\n' > "$FX/ambientcfg/ambient-marker"
run_refresh env DOCKER_CONFIG="$FX/ambientcfg"
if [ "$RC" -ne 0 ]; then
    fail "DS3 refresh did not complete (rc=$RC): $TXT"
elif [ "$SCOPE" != "$FX/ambientcfg" ]; then
    fail "DS3 DOCKER_CONFIG not honoured by the download (trivy saw: '$SCOPE')"
else
    pass "DS3 ambient DOCKER_CONFIG is used verbatim by the download"
fi

# ---- DS4: precedence ------------------------------------------------------
run_refresh env SECURITY_AUDIT_DOCKER_CONFIG="$FX/opcfg" DOCKER_CONFIG="$FX/ambientcfg"
if [ "$RC" -ne 0 ]; then
    fail "DS4 refresh did not complete (rc=$RC): $TXT"
elif [ "$SCOPE" != "$FX/opcfg" ]; then
    fail "DS4 SECURITY_AUDIT_DOCKER_CONFIG must win over DOCKER_CONFIG (trivy saw: '$SCOPE')"
else
    pass "DS4 SECURITY_AUDIT_DOCKER_CONFIG takes precedence over DOCKER_CONFIG"
fi

# ---- DS5: the host's docker config is never touched ------------------------
HOST_CFG_SHA_AFTER="$(shasum -a 256 "$HOST_CFG" | cut -d' ' -f1)"
if [ "$HOST_CFG_SHA_BEFORE" != "$HOST_CFG_SHA_AFTER" ]; then
    fail "DS5 the host docker config was MUTATED by the refresh"
else
    pass "DS5 the host docker config is byte-identical after every leg"
fi

echo
echo "RESULT: $([ "$FAIL" -eq 0 ] && echo PASS || echo FAIL) ($PASS passed, $FAIL failed, 0 skipped)"
[ "$FAIL" -eq 0 ] || exit 1
exit 0
