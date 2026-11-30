#!/usr/bin/env bash
# test/packs/security_audit_scripts_test.sh
#
# Thin wrapper — repo convention: `cd $WT && timeout 600 bash test/packs/<name>.sh`
# The real hermetic pack lives at tests/test_security_audit_scripts.sh.
#
# Pack: security_audit_scripts — the air-gapped security-audit lane's
# exit-code contract (provision / precondition / mirror-refresh / scan-offline),
# exercised entirely through fixture shims under a single mktemp dir.
#
# Exit codes: 0=PASS, 1=FAIL.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

exec bash "$REPO_ROOT/tests/test_security_audit_scripts.sh" "$@"
