#!/usr/bin/env bash
# test/packs/install_snapshot_scope_test.sh
#
# Thin wrapper — repo convention: `cd $WT && timeout 600 bash test/packs/<name>.sh`
# The real hermetic pack lives at tests/test_install_snapshot_scope.sh.
#
# Pack: install_snapshot_scope — the Step-1 scope contract of
# scripts/protection/ensemble-install-snapshot.sh (install-snapshot-scope):
# the EXCLUDES array, the RETAIN=7 default, the RETAIN>=1 guard pin (the
# guard refuses non-integers and integers < 1 BEFORE the lock/prune; removing
# or moving it goes RED), BOTH rsync branches (first-
# snapshot + link-dest), the survival/absence shape of a snapshot AND of a
# restore copy (state.json / dangling releases/current / no v0.32.* payload /
# data / .env / .agents/shared), and the mutation-sensitivity proof (the
# --exclude line removed => the payload-absent assertions go RED). Fixtures
# live under ONE mktemp dir; nothing is written outside it.
#
# Exit codes: 0=PASS, 1=FAIL.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

exec bash "$REPO_ROOT/tests/test_install_snapshot_scope.sh" "$@"
