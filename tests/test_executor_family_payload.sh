#!/bin/bash
# ============================================================================
# tests/test_executor_family_payload.sh — the D3 LAYOUT PIN (hermetic)
# ============================================================================
# What this pins (the gap that made the v0.29.16 promote halt possible):
#   NO packaging lane shipped the install dir's scripts/ trees — the staged
#   release payload carried no scripts/ at all and `make install` shipped
#   only scripts/watchdog-watcher.sh. The promote stop step resolves its
#   stop script via TWO legs (lib.sh stop_via_stop_script):
#     (1) the SIBLING one level up of the CALLING script's dir — lib.sh:4849
#         anchors BASH_SOURCE[1] (promote.sh's dir) ⇒ <scripts_dir>/../stop-ensemble.sh
#     (2) [RETIRED by W4] the old $(pwd)/scripts fallback — the SIBLING leg
#         is now the single source of truth; the fixtures below assert the
#         sibling-only world
#   BOTH legs miss in an install layout ⇒ bash: No such file or directory ⇒
#   rc=127 ⇒ the promote aborts before the flip. PR1 (edbf3c92f) closed the
#   DAEMON side (a fail-closed arm preflight); THIS suite pins the SHIPPING
#   side — the executor family must be PRESENT, at the sibling path the stop
#   step resolves, EXECUTABLE, under the release's integrity contract, and
#   with NO plist riding along.
#
# HERMETIC BY CONSTRUCTION:
#   * every fixture is built under a fresh mktemp dir under $TMPDIR — the
#     LIVE install dir is NEVER read or written (no ~/agents-ensemble, no
#     make install, no stop-ensemble.sh execution, no daemon lifecycle);
#   * the payload fixture is built by the SAME function stage.sh calls
#     (executor_family_install) — the pin is on the real shipping logic,
#     not on a re-implementation of it;
#   * the stamp-coverage gate is exercised against a SYNTHETIC git repo
#     (positive + negative legs), never against the live install;
#   * `make -n install` is a DRY RUN: make PRINTS the recipe and executes
#     NOTHING (no install dir is created, no daemon is touched).
#
# Exit codes: 0 = all pass, 1 = failures.
# ============================================================================

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The WORKING TREE the anti-drift census observes (§1b-bis and the
# scripts/upgrade/ anti-drift block below). Overridable so this suite can be
# pointed at another checkout/working tree; it defaults to the repo root
# derived from this script's own location.
CENSUS_ROOT="${EXECUTOR_FAMILY_PAYLOAD_ROOT:-$REPO_ROOT}"
FAMILY="$REPO_ROOT/scripts/upgrade/executor_family.sh"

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
    return 0
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [ "$expected" = "$actual" ]; then _pass; else _fail "$name" "$expected" "$actual"; fi
}
assert_contains() {
    local name="$1" needle="$2" haystack="$3"
    case "$haystack" in
        *"$needle"*) _pass ;;
        *) _fail "$name" "contains '$needle'" "$haystack" ;;
    esac
}
assert_not_contains() {
    local name="$1" needle="$2" haystack="$3"
    case "$haystack" in
        *"$needle"*) _fail "$name" "must NOT contain '$needle'" "$haystack" ;;
        *) _pass ;;
    esac
}
section() { printf '\n== %s ==\n' "$1"; }

FIXTURE="$(mktemp -d "${TMPDIR:-/tmp}/exec-family-test.XXXXXX")"
FIXTURE="$(cd "$FIXTURE" && pwd)"
cleanup() { rm -rf "$FIXTURE"; }
trap cleanup EXIT INT TERM

# The family library is sourced the way stage.sh sources it.
# shellcheck source=scripts/upgrade/executor_family.sh
. "$FAMILY"

# ─── 0. syntax gates ────────────────────────────────────────────────────────
section "syntax gates"
if bash -n "$FAMILY" 2>/dev/null; then _pass; else _fail "executor_family.sh passes bash -n"; fi
if bash -n "$REPO_ROOT/scripts/upgrade/stage.sh" 2>/dev/null; then _pass; else _fail "stage.sh passes bash -n"; fi
if bash -n "$REPO_ROOT/scripts/deploy.sh" 2>/dev/null; then _pass; else _fail "deploy.sh passes bash -n"; fi

# ─── 1. the canonical family list ───────────────────────────────────────────
section "canonical family list"
FAMILY_PATHS="$(executor_family_paths)"
FAMILY_COUNT="$(printf '%s\n' "$FAMILY_PATHS" | grep -c . || true)"
assert_eq "family list is non-empty" "yes" "$([ "$FAMILY_COUNT" -gt 0 ] && echo yes || echo no)"

# every listed path exists in the source tree
_missing=""
while IFS= read -r p; do
    [ -n "$p" ] || continue
    [ -f "$REPO_ROOT/$p" ] || _missing="$_missing $p"
done <<EOF
$FAMILY_PATHS
EOF
assert_eq "every family path exists in the repo" "" "$_missing"

# the load-bearing members are present in the list
for required in \
    scripts/upgrade/promote.sh \
    scripts/upgrade/lib.sh \
    scripts/upgrade/stage.sh \
    scripts/upgrade/restart.sh \
    scripts/upgrade/rollback.sh \
    scripts/upgrade/status.sh \
    scripts/upgrade/adopt-unit.sh \
    scripts/upgrade/ledger_check.py \
    scripts/upgrade/journal_read.py \
    scripts/upgrade/journal_splice.py \
    scripts/upgrade/_build_frontend.sh \
    scripts/stop-ensemble.sh \
    scripts/install-dir-guard.sh \
    scripts/maintenance/disk_sweep_fence.sh
do
    if printf '%s\n' "$FAMILY_PATHS" | grep -qx "$required"; then _pass; else
        _fail "family list contains $required" "listed" "absent"
    fi
done

# Fix #3 (ENSEMBLE-32): the plugin-staleness predicate slice IS a family
# member — a family list without it stages payloads whose promote refuses
# FAIL-CLOSED at the staleness gate (incident 2026-11-14 §3.3/§7 defect #3).
if printf '%s\n' "$FAMILY_PATHS" | grep -qx 'daemon/plugin_subsystem/promote_staleness.py'; then _pass; else
    _fail "family list carries the plugin-staleness slice" "listed" "absent"
fi

# the slice projection (daemon_slice_paths) is exactly the non-scripts/ set
DAEMON_SLICE_PATHS="$(executor_family_daemon_slice_paths)"
assert_contains "slice projection carries the staleness module" \
    "daemon/plugin_subsystem/promote_staleness.py" "$DAEMON_SLICE_PATHS"
_unlisted_scripts="$(printf '%s\n' "$DAEMON_SLICE_PATHS" | grep -c '^scripts/' || true)"
assert_eq "slice projection carries NO scripts/ member" "0" "$_unlisted_scripts"

# NO PLIST in the family (property, not accident — the plists are operator-side)
if printf '%s\n' "$FAMILY_PATHS" | grep -q '\.plist$'; then
    _fail "family list carries NO *.plist" "no plist" "plist listed"
else
    _pass
fi

# RETIRED (satellites-cutover, 2026-12-20): the pre-cutover legacy public-views
# pair is NOT a family member anymore — the two artifacts stay in the repo as
# ARCHIVED references (rollback source), but the payload must NOT carry them.
# RED-capable: re-adding either entry to executor_family_paths() fails here.
for _retired in scripts/systemd/ensemble-views scripts/systemd/ensemble-views.service; do
    if printf '%s\n' "$FAMILY_PATHS" | grep -Fxq "$_retired"; then
        _fail "retired legacy-views unit path is NOT in the family list ($_retired)" "absent (archived, not shipped)" "listed"
    else
        _pass
    fi
done
# and the exec-bit list must not carry it either (a stale exec entry for a
# non-member fails executor_family_install's exec-bit post-condition — the
# destination file would never exist).
EXEC_PATHS_NOW="$(executor_family_exec_paths)"
if printf '%s\n' "$EXEC_PATHS_NOW" | grep -Fxq "scripts/systemd/ensemble-views"; then
    _fail "retired legacy-views wrapper is NOT in executor_family_exec_paths" "absent" "listed"
else
    _pass
fi
if printf '%s\n' "$EXEC_PATHS_NOW" | grep -Fvx "$(printf '%s\n' "$FAMILY_PATHS")" | grep -Eq '^scripts/'; then
    _fail "every exec-path entry is a family member" "exec paths ⊆ family paths" "exec-only entries present"
else
    _pass
fi

# ─── 1a. the EXEC-LIST LOWER BOUND — a NAMED set, never a count ─────────────
# A COUNT IS NOT PROOF — NAMES ARE.  The two exec legs above observe the exec
# list in ONE direction only: EVERY exec entry IS a family member (the subset
# direction) and ONE retired name is absent (a retired-name check).  Nothing
# observes the MEMBER -> EXEC-LIST direction, so deleting a member's line from
# executor_family_exec_paths() leaves this pack GREEN — and the installer then
# stops post-onditioning that member's exec bit (a copy that dropped its bit
# would arrive unusable: a non-executable helper is a broken helper).
#
# THE BOUND IS A LOWER BOUND (subset-of, NEVER set equality): every member
# NAMED below that EXISTS in the tree MUST appear in
# executor_family_exec_paths() (exact whole-line match).  A legitimate
# upstream ADDITION to the exec list must NOT red here — only a NAMED member
# that FELL OUT of the list does.
#
# THE NAMED SET — each member with the invocation site that makes its exec bit
# load-bearing (grepped from this tree):
#   scripts/stop-ensemble.sh
#     the promote/restart ARM GATE tests os.access(X_OK) on the stop-script
#     sibling and refuses the arm without the bit
#     (daemon/tools/upgrade_tools.py).
#   scripts/install-dir-guard.sh
#     the install-dir guard every mutating make target runs FIRST (Makefile).
#     The Makefile invokes it as `bash <path>`, so its exec-bit post-condition
#     is CONSERVATIVE hardening (the house lists it among the exec-bit-critical
#     members) — the pin freezes the house's classification, not a runtime
#     requirement.
#   scripts/maintenance/disk_sweep_fence.sh
#     the disk-sweep registration fence the maintenance lane runs DIRECTLY
#     (scripts/upgrade/executor_family.sh's own declaration).
#   scripts/maintenance/run_disk_inflight_detector.sh
#     the in-flight detector envelope, invoked by ABSOLUTE path from the
#     reclaim lane's skill (agents/giter/skills-template/worktree-reclaim.md).
#   scripts/maintenance/retire_stage_trees.sh
#     the stage-tree retire executor the disk-watchdog leg runs
#     (daemon/services/disk_watchdog/stage_tree_leg.py); the OPERATOR command
#     is a DIRECT invocation (docs/runbooks/disk-stage-tree-retire.md).
#   scripts/maintenance/create_stage_tree.sh
#     the release lane's stage-tree CREATION helper, invoked as
#     `create_stage_tree.sh --version <v> --owner-instance <id>`
#     (docs/runbooks/stage-tree-lifecycle.md).
#
# EACH MEMBER IS ASSERTED IN ITS OWN LEG: a FAIL then NAMES the member that
# fell out of the exec list instead of reporting a count.
#
# THE BOUND IS CONDITIONED ON EXISTENCE: a member that is no longer in the
# tree is out of this leg's scope (the bound binds the members that EXIST), so
# a tree-side deletion never false-reds here.
_exec_listed_state() {
    local member="$1"
    if [ ! -f "$REPO_ROOT/$member" ]; then
        printf 'listed'
        return 0
    fi
    if printf '%s\n' "$EXEC_PATHS_NOW" | grep -Fxq "$member"; then
        printf 'listed'
    else
        printf 'MISSING-FROM-THE-EXEC-LIST'
    fi
}
assert_eq "the named exec-critical member scripts/stop-ensemble.sh is exec-listed" \
    "listed" "$(_exec_listed_state scripts/stop-ensemble.sh)"
assert_eq "the named exec-critical member scripts/install-dir-guard.sh is exec-listed" \
    "listed" "$(_exec_listed_state scripts/install-dir-guard.sh)"
assert_eq "the named exec-critical member scripts/maintenance/disk_sweep_fence.sh is exec-listed" \
    "listed" "$(_exec_listed_state scripts/maintenance/disk_sweep_fence.sh)"
assert_eq "the named exec-critical member scripts/maintenance/run_disk_inflight_detector.sh is exec-listed" \
    "listed" "$(_exec_listed_state scripts/maintenance/run_disk_inflight_detector.sh)"
assert_eq "the named exec-critical member scripts/maintenance/retire_stage_trees.sh is exec-listed" \
    "listed" "$(_exec_listed_state scripts/maintenance/retire_stage_trees.sh)"
assert_eq "the named exec-critical member scripts/maintenance/create_stage_tree.sh is exec-listed" \
    "listed" "$(_exec_listed_state scripts/maintenance/create_stage_tree.sh)"

# ─── 1b. the maintenance/ member — DECLARED, not side-listed ────────────────
# ONE TRANSPORT, ONE LIST (2026-12-01): the executor family ships through
# the LIST only. There is NO directory-shaped second transport — a directory
# copy is fail-OPEN (it ships every file under the directory, including
# files nobody declared or stamped), while the list-iterating transport is
# fail-CLOSED (an undeclared file simply does not ship, and a declared file
# that is missing aborts with the path named).
section "the maintenance/ member is a declared family member"
FENCE_PATH="scripts/maintenance/disk_sweep_fence.sh"
if printf '%s\n' "$FAMILY_PATHS" | grep -qx "$FENCE_PATH"; then _pass; else
    _fail "family list carries the maintenance/ fence ($FENCE_PATH)" "listed" "absent"
fi
# the family list is the WHOLE shipped set: it declares FILE paths, never a
# directory (a directory entry would be a shape the per-file transport
# cannot copy — and a directory copy is the fail-OPEN shape this lane
# removed).
_fam_dirs="$(printf '%s\n' "$FAMILY_PATHS" | grep -c '/$' || true)"
assert_eq "the family list declares NO directory-shaped entry" "0" "$_fam_dirs"
# (a) THE PROPERTY, asserted against a set that CAN hold the payload path.
#     The stamp-coverage gate REACHES the maintenance member: the shipped
#     set IS the covered set (the old side-list deliberately kept it out).
#
#     WHAT THIS LEG OBSERVES: the gate's COVERED SET — the set of paths
#     executor_family_verify_stamp_coverage checks at the stamp. That gate
#     prints every COVERED path that is ABSENT at the stamp, so against a
#     synthetic repo with an EMPTY tree the printed set IS the complete
#     covered set (every covered path is absent at an empty stamp). The
#     assertion below therefore reads the gate's own output: the
#     maintenance path MUST appear in that output.
COVERED_REPO="$FIXTURE/covered-repo"
mkdir -p "$COVERED_REPO"
(
    cd "$COVERED_REPO" || exit 1
    git init -q .
    git config user.email "family@test.invalid"
    git config user.name "family pin"
    git commit -q --allow-empty -m "empty stamp" >/dev/null 2>&1
) >/dev/null 2>&1
COVERED_STAMP="$(git -C "$COVERED_REPO" rev-parse HEAD 2>/dev/null || true)"
COVERED_SET="$(executor_family_verify_stamp_coverage "$COVERED_REPO" "$COVERED_STAMP" 2>&1 || true)"
_cov_viol=""
if [ -z "$COVERED_SET" ]; then
    # an EMPTY observation would make the coverage check below vacuous again
    _cov_viol="EMPTY-COVERED-SET"
else
    # the observation must be COMPLETE — a partial one could hide a payload path
    _cov_n="$(printf '%s\n' "$COVERED_SET" | grep -c . || true)"
    _fam_n="$(printf '%s\n' "$FAMILY_PATHS" | grep -c . || true)"
    [ "$_cov_n" = "$_fam_n" ] || _cov_viol="INCOMPLETE-COVERED-SET"
    # the maintenance member MUST be reached by the stamp-coverage gate
    printf '%s\n' "$COVERED_SET" | grep -qx "$FENCE_PATH" \
        || _cov_viol="MAINTENANCE-MEMBER-NOT-COVERED"
fi
assert_eq "the stamp-coverage gate's covered set REACHES the maintenance/ member (the shipped set == the list)" "" "$_cov_viol"

# ─── 1b-bis. the scripts/maintenance/ census (STRICT — no non-shipped
#              exception for this directory) ────────────────────────────────
# Every REGULAR file under scripts/maintenance/ (recursive, skipping
# __pycache__/ directories) MUST be a declared family member. There is NO
# NON_SHIPPED exception for this directory — deliberately STRICT, unlike
# scripts/upgrade/ (whose checkout-side tools the upstream census commit
# 77f40fd11 enumerates explicitly): the point of declaring the fence in the
# list is that the shipped set and the list are ONE set, and a file nobody
# declared must not ship. A new unlisted file here is RED.
#
# NOTE (2026-12-01, merge hygiene): the upstream census commit (77f40fd11)
# rewrites the scripts/upgrade/ ANTI-DRIFT block above to add an explicit
# NON_SHIPPED-siblings allow-list for the checkout-side tools that
# legitimately do not ship (scripts/upgrade/boot_smoke.sh,
# scripts/upgrade/pointer-alias-repair.sh). That region is DELIBERATELY NOT
# TOUCHED by this lane — the giter's merge takes the upstream block
# verbatim; this lane's own census extension stands HERE, in its own
# self-contained block, in a region the upstream does not touch.
#
# The allow-list below exists ONLY to make that STRICTNESS PINNED rather
# than merely documented: it is EMPTY by construction and must stay EMPTY
# (an entry here would be a silent exemption — the exact shape the ruling
# removed). The assertion right below pins that emptiness.
MAINTENANCE_NON_SHIPPED=""
_maint_files=""
_maint_unlisted=""
if [ ! -d "$CENSUS_ROOT/scripts/maintenance" ]; then
    # NON-VACUOUS: an ABSENT census directory must FAIL — a census over a
    # directory that does not exist proves nothing and must never pass.
    _fail "the scripts/maintenance/ census directory exists (non-vacuous)" \
        "present" "absent: $CENSUS_ROOT/scripts/maintenance"
else
    _maint_files="$(cd "$CENSUS_ROOT/scripts/maintenance" && find . -type f -not -path '*/__pycache__/*' 2>/dev/null | sed 's|^\./||' | sort)"
    while IFS= read -r f; do
        [ -n "$f" ] || continue
        rel="scripts/maintenance/$f"
        printf '%s\n' "$FAMILY_PATHS" | grep -qx "$rel" && continue
        printf '%s\n' "$MAINTENANCE_NON_SHIPPED" | grep -qx "$rel" && continue
        _maint_unlisted="$_maint_unlisted $rel"
    done <<EOF
$_maint_files
EOF
fi
assert_eq "no scripts/maintenance/ file is missing from the family list" "" "$_maint_unlisted"

# the STRICTNESS is PINNED: the maintenance/ allow-list carries NO entry
# (a non-empty list would be a silent exemption — the census there has NO
# exception, and the DIRECTORY itself may never be an entry: it is a
# directory, and the walk skips directories by design, so such an entry
# would be a vacuous exemption).
_maint_nonshipped=""
while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    case "$rel" in
        scripts/maintenance|scripts/maintenance/*) _maint_nonshipped="$_maint_nonshipped $rel" ;;
    esac
done <<EOF
$MAINTENANCE_NON_SHIPPED
EOF
assert_eq "no scripts/maintenance/ path is exempted from the census (that census is STRICT)" "" "$_maint_nonshipped"

# ─── 1c. the DISCLOSURE pins (M10a / M10b / M10c) ───────────────────────────
# A disclosure that lives only in a commit message is not a rule — it can be
# deleted silently. Each block below is asserted PRESENT (and, for M10c, the
# stale claim asserted ABSENT), so removing one REDs this suite.
section "disclosure + rationale pins"

# the canonical texts (verbatim) — the .sh copies carry them as "# "-prefixed
# comment lines, so the comparison runs against a comment-stripped copy.
DISCLOSURE_RECORDED="$(cat <<'EOF'
RECORDED, NOT RE-VERIFIED: the maintenance/ member's integrity is RECORDED
by the stage manifest (manifest.scripts_manifest per-file sha256 map +
manifest.scripts_tree_sha256 aggregate), but it is NOT re-verified at
promote - lib.sh's integrity_verify walks agents + frontend only. Adding
scripts/ to integrity_verify would widen the promote's integrity gate,
which is the Emperor's ceremony surface, and is outside this commission's
scope.
EOF
)"
DISCLOSURE_ONE_TRANSPORT="$(cat <<'EOF'
ONE TRANSPORT, ONE LIST: the executor family ships through the LIST only -
executor_family_install iterates executor_family_paths and copies each
member to its payload-relative path. There is NO directory-shaped second
transport: a directory copy is fail-OPEN (it ships every file under the
directory, including files nobody declared or stamped), while the
list-iterating transport is fail-CLOSED (an undeclared file simply does not
ship, and a declared file that is missing aborts with the path named).
scripts/maintenance/disk_sweep_fence.sh therefore travels in BOTH the
staged payload AND the flat install - it is a declared family member, and
the stamp covers it.
EOF
)"
RATIONALE_WALK="$(cat <<'EOF'
NOT small-and-fixed-size any more: the family walk is a WHOLE-TREE recursive
walk over $STAGE_TMP/scripts (executor_family.sh's executor_family_manifest_lines
- `find . -type f`), so it now also covers the maintenance/ member
(scripts/maintenance/disk_sweep_fence.sh) that lands in the same tree. Unlike the
agents/frontend/plugins walks above (_stage_tree_walk -> _run_bounded in
lib.sh), THIS walk is NOT bounded by _run_bounded / STAGE_TREE_BUDGET_S - it
is a KNOWN, RECORDED bound (this branch: scripts/maintenance/ holds one
file, scripts/maintenance/disk_sweep_fence.sh), not a bounded one.
EOF
)"

# comment-stripped copies (a leading "#" plus at most one space is removed)
_NORM_EXEC="$FIXTURE/norm-executor_family.sh"
_NORM_STAGE="$FIXTURE/norm-stage.sh"
sed -e 's/^#[[:space:]]\{0,1\}//' "$REPO_ROOT/scripts/upgrade/executor_family.sh" > "$_NORM_EXEC"
sed -e 's/^#[[:space:]]\{0,1\}//' "$REPO_ROOT/scripts/upgrade/stage.sh" > "$_NORM_STAGE"

# _has_block <file> <expected-text> — literal (non-glob) containment
_has_block() {
    local file="$1" expected="$2" hay
    hay="$(cat "$file")"
    case "$hay" in
        *"$expected"*) return 0 ;;
        *) return 1 ;;
    esac
}

# M10a — the RECORDED / NOT RE-VERIFIED disclosure, in BOTH lane artifacts
_m10a_missing=""
_has_block "$_NORM_EXEC" "$DISCLOSURE_RECORDED" || _m10a_missing="$_m10a_missing scripts/upgrade/executor_family.sh"
_has_block "$_NORM_STAGE" "$DISCLOSURE_RECORDED" || _m10a_missing="$_m10a_missing scripts/upgrade/stage.sh"
assert_eq "the RECORDED/NOT RE-VERIFIED disclosure is present in executor_family.sh AND stage.sh" "" "$_m10a_missing"

# M10b — the ONE TRANSPORT / ONE LIST note (the only shipping transport is
#        the LIST; the fence ships in BOTH carriers), in BOTH files
_m10b_missing=""
_has_block "$_NORM_EXEC" "$DISCLOSURE_ONE_TRANSPORT" || _m10b_missing="$_m10b_missing scripts/upgrade/executor_family.sh"
_has_block "$_NORM_STAGE" "$DISCLOSURE_ONE_TRANSPORT" || _m10b_missing="$_m10b_missing scripts/upgrade/stage.sh"
assert_eq "the ONE TRANSPORT/ONE LIST note is present in executor_family.sh AND stage.sh" "" "$_m10b_missing"

# M10b-bis — the REMOVED side transport is gone from both artifacts (the
#            disclosure is not enough: the mechanism must be ABSENT)
_m10b2_leaked=""
_has_block "$_NORM_EXEC" "executor_family_payload_dirs" && _m10b2_leaked="$_m10b2_leaked executor_family.sh"
_has_block "$_NORM_STAGE" "executor_family_payload_dirs" && _m10b2_leaked="$_m10b2_leaked stage.sh"
_has_block "$_NORM_EXEC" "executor_family_install_payload_dirs" && _m10b2_leaked="$_m10b2_leaked executor_family.sh"
_has_block "$_NORM_STAGE" "executor_family_install_payload_dirs" && _m10b2_leaked="$_m10b2_leaked stage.sh"
assert_eq "the removed directory-copy transport appears in NEITHER executor_family.sh NOR stage.sh" "" "$_m10b2_leaked"

# M10c — the corrected family-walk rationale is present, and the stale
#       "small and fixed-size" claim is GONE
_m10c_viol=""
_has_block "$_NORM_STAGE" "$RATIONALE_WALK" || _m10c_viol="corrected-rationale-absent"
case "$(cat "$REPO_ROOT/scripts/upgrade/stage.sh")" in
    *"small and fixed-size (the canonical list)"*) _m10c_viol="stale-rationale-still-present" ;;
esac
assert_eq "stage.sh's family-walk rationale states the whole-tree/unbounded truth (and the stale claim is gone)" "" "$_m10c_viol"

# ANTI-DRIFT: every file that currently lives in scripts/upgrade/ must be in
# the list. A new executor script that nobody added to the list would ship
# OUT of the payload — the exact "the family is what the list says" failure
# this lane exists to close.
#
# The EXCEPTION is an EXPLICIT list of NON_SHIPPED siblings. The criterion
# is "DOES IT SHIP" — a stable property of the file: ABSENT from
# executor_family_paths() means executor_family_install never places it, so
# it is NOT a payload member. The invocation observation is recorded as
# SECONDARY corroboration, never as the criterion. One entry per file (never
# a wildcard, never a directory glob), each annotated with its commit + why.
# A new unlisted file is still RED: the census keeps its anti-drift teeth.
#
#   scripts/upgrade/boot_smoke.sh
#     DOES NOT SHIP: ABSENT from executor_family_paths(), so
#     executor_family_install never places it in a payload — NOT a payload
#     member. (Secondary corroboration: nothing in the shipped set sources
#     or invokes it.)
#     commit d3051ad894 "fix(settings): opt-out DB/env-only
#       wedge_notice_emission_enabled + fail-soft boot apply + boot-smoke gate"
#     A PACKAGED-ARTIFACT boot smoke: devops/tester run it by hand against
#     the staged artifact ("--binary <path>", per its own usage header and
#     the PACKS.md `boot_smoke_v0319` row). It resolves its own repo root
#     (SCRIPT_DIR/../..) and needs the checkout's config.yaml/agents, so it
#     is a CHECKOUT-side tool — the payload carries no artifact to smoke.
#
#   scripts/upgrade/pointer-alias-repair.sh
#     DOES NOT SHIP: ABSENT from executor_family_paths(), so
#     executor_family_install never places it in a payload — NOT a payload
#     member. (Secondary corroboration: the shipped set only NAMES it inside
#     a warn string inside the two advisory `_warn` sites in `pointer_alias_assert_commit` — the *releases/current is ABSENT* site and the *releases/current -> … != journal current* site, each closing with `$(_pointer_alias_remedy_hint)` — nothing sources or invokes it.)
#     commit 2e36aaa70 "fix(upgrade): relcur-m1 pointer lifecycle — own
#       releases/current alias + eviction pin + repair CLI"
#     An OPERATOR repair CLI for the LIVE install dir's releases/current
#     alias (idempotent, operator-run by hand: it reads the live
#     releases/state.json and probes the live /livez) — it needs the live
#     install, not a payload.
#
#   scripts/upgrade/remove_legacy_views_unit.sh
#     DOES NOT SHIP: ABSENT from executor_family_paths(), so
#     executor_family_install never places it in a payload - NOT a payload
#     member. (Secondary corroboration: nothing in the shipped set sources
#     or invokes it; the helper itself CALLS the shipped journal_splice.py -
#     the census leg (iv) direction is shipped->excluded, not excluded->shipped.)
#     commit (satellites-cutover lane, feature/satellites-cutover, 2026-12-20)
#     An OPERATOR removal helper for the pre-cutover legacy public-views unit
#     (docs/runbooks/satellites-cutover.md §4a): root-run by hand against the
#     LIVE host's /etc/systemd placement objects + the live install dir
#     (backups, journal/upgrade.log), with --root/--install-dir overrides for
#     its fenced tests. Needs the live install, not a payload.
#
# SCOPE: this census walks scripts/upgrade/ FILES only. A payload DIRECTORY
# member (e.g. scripts/maintenance/) is not enumerated here and needs no
# NON_SHIPPED entry. PARKED: if a directory ever reaches THIS enumeration,
# per-file exclusion must be re-derived — a file inside a shipped directory
# cannot be excluded (the directory ships wholesale).
NON_SHIPPED_SIBLINGS="scripts/upgrade/boot_smoke.sh
scripts/upgrade/pointer-alias-repair.sh
scripts/upgrade/remove_legacy_views_unit.sh"

# (i) every REGULAR FILE in scripts/upgrade/ is in the family list OR in the
#     explicit NON_SHIPPED allow-list. DIRECTORIES are skipped — an untracked
#     __pycache__/ is not a shipped member and must not trip the census.
_unlisted=""
while IFS= read -r f; do
    [ -n "$f" ] || continue
    rel="scripts/upgrade/$f"
    [ -f "$CENSUS_ROOT/$rel" ] || continue
    printf '%s\n' "$FAMILY_PATHS" | grep -Fqx "$rel" && continue
    printf '%s\n' "$NON_SHIPPED_SIBLINGS" | grep -Fqx "$rel" && continue
    _unlisted="$_unlisted $rel"
done <<EOF
$(ls "$CENSUS_ROOT/scripts/upgrade" | sort)
EOF
assert_eq "no scripts/upgrade/ file is missing from the family list" "" "$_unlisted"

# (ii) the allow-list CANNOT ROT: every NON_SHIPPED sibling still exists on
#      disk (a renamed/removed file must fail loudly, not silently pass).
_missing_nonshipped=""
while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    [ -f "$CENSUS_ROOT/$rel" ] || _missing_nonshipped="$_missing_nonshipped $rel"
done <<EOF
$NON_SHIPPED_SIBLINGS
EOF
assert_eq "every NON_SHIPPED sibling still exists on disk" "" "$_missing_nonshipped"

# (iii) the exclusion is DELIBERATE and PINNED: a NON_SHIPPED sibling must
#       NOT be in the family list. If one ever starts shipping, this
#       allow-list is stale and must be corrected — never silently widened.
_leaked=""
while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    printf '%s\n' "$FAMILY_PATHS" | grep -qx "$rel" && _leaked="$_leaked $rel"
done <<EOF
$NON_SHIPPED_SIBLINGS
EOF
assert_eq "no NON_SHIPPED sibling appears in the family list" "" "$_leaked"

# (iv) NO SHIPPED SCRIPT MAY INVOKE a NON_SHIPPED sibling. The exclusion is
#      only honest while the upgrade/promote path never RUNS the excluded
#      file: an invocation would make the payload lack a script the ceremony
#      needs (the v0.29.16 rc=127 promote-halt class) or a silent skip (the
#      the advisory *releases/current is ABSENT* warn site in `pointer_alias_assert_commit` — the one closing with `$(_pointer_alias_remedy_hint)` — returns 0). Pinned over invocation SHAPES on the
#      EXCLUDED basenames only, so the advisory _warn MENTION (a double-
#      quoted tail: no dir-var prefix, no `bash` token in command position,
#      no `.`/`source`/`exec` before the path) does NOT trip it, and the
#      family's own cross-invocations of DECLARED members (`bash
#      scripts/stop-ensemble.sh`, `executor_family.sh --install`,
#      `. "$SCRIPT_DIR/lib.sh"`) are unaffected.
_invocations=""
for _excl in $NON_SHIPPED_SIBLINGS; do
    [ -n "$_excl" ] || continue
    _base="${_excl##*/}"
    # escape ERE metacharacters so the basename can only ever match itself
    # (two passes: backslash first, then the ERE-active set — the class keeps
    #  `[` off the `.`/`:` positions so POSIX `[[.` collating parsing cannot
    #  swallow the expression)
    _bre="$(printf '%s' "$_base" | sed -e 's#\\#\\\\#g' -e 's#[].*/:+?^$(){}|[]#\\&#g')"
    # dir-var-prefixed path (covers `"$SCRIPT_DIR/x"`, `"$self_dir/x"`, and
    # the `.` / `source` / `exec` forms of the same)
    _inv_re="\\\$?(SCRIPT_DIR|SELF_DIR|self_dir|_self_dir)/${_bre}"
    # `bash`/`sh` in command position with any path form
    _inv_re="${_inv_re}|(^|[[:space:];&|(])(ba)?sh[[:space:]]+[^[:space:]]*/?${_bre}"
    # `.`-source and `source` of a relative path (no dir var)
    _inv_re="${_inv_re}|(^|[[:space:];&|(])\.[[:space:]]+[^[:space:]]*/?${_bre}"
    _inv_re="${_inv_re}|(^|[[:space:];&|(])source[[:space:]]+[^[:space:]]*/?${_bre}"
    # `exec` of a relative path (no dir var)
    _inv_re="${_inv_re}|(^|[[:space:];&|(])exec[[:space:]]+[^[:space:]]*/?${_bre}"
    for _shipped in $FAMILY_PATHS; do
        [ -n "$_shipped" ] || continue
        [ -f "$CENSUS_ROOT/$_shipped" ] || continue
        while IFS= read -r _hit; do
            [ -n "$_hit" ] || continue
            _invocations="$_invocations ${_base}@${_shipped}:${_hit%%:*}"
        done <<EOFHITS
$(grep -En -- "$_inv_re" "$CENSUS_ROOT/$_shipped" 2>/dev/null || true)
EOFHITS
    done
done
assert_eq "no shipped script invokes a NON_SHIPPED sibling" "" "$_invocations"

# ─── 1b-ter. the BUILD-TIME working-tree census gate ───────────────────────
# executor_family_verify_working_tree_census is what stage.sh runs BEFORE it
# assembles the payload: a red census REFUSES TO STAGE, so an omission fails
# the BUILD — not weeks later as a mechanism that does not run. Exercised
# here against mktemp fixtures (never the live tree), plus a GREEN leg on the
# real tree.
section "working-tree census gate (build-time anti-drift)"

# (d) GREEN on the real tree: every existing scripts/ file is declared.
CENSUS_REAL_OUT="$(executor_family_verify_working_tree_census "$CENSUS_ROOT" 2>&1)"
CENSUS_REAL_RC=$?
assert_eq "the working-tree census gate is GREEN on the real tree" "0" "$CENSUS_REAL_RC"
assert_eq "the green gate prints no offending path" "" "$CENSUS_REAL_OUT"

# (b) RED on a fixture tree carrying ONE undeclared file under
#     scripts/maintenance/ — the exact shape this gate exists to catch.
GATE_RED="$FIXTURE/gate-red"
mkdir -p "$GATE_RED/scripts/maintenance" "$GATE_RED/scripts/upgrade"
printf '#!/usr/bin/env bash\n# an undeclared maintenance file\n' \
    > "$GATE_RED/scripts/maintenance/undeclared_orphan.sh"
GATE_RED_OUT="$(executor_family_verify_working_tree_census "$GATE_RED" 2>&1)"
GATE_RED_RC=$?
assert_eq "the gate REFUSES an undeclared scripts/maintenance/ file (rc != 0)" "1" "$GATE_RED_RC"
assert_contains "the refusal NAMES the undeclared maintenance path" \
    "scripts/maintenance/undeclared_orphan.sh" "$GATE_RED_OUT"

# (c) NON-VACUOUS: a fixture tree with NO scripts/maintenance/ must also
#     REFUSE — a census over an absent directory proves nothing.
GATE_NOMAINT="$FIXTURE/gate-nomaint"
mkdir -p "$GATE_NOMAINT/scripts/upgrade"
GATE_NOMAINT_OUT="$(executor_family_verify_working_tree_census "$GATE_NOMAINT" 2>&1)"
GATE_NOMAINT_RC=$?
assert_eq "the gate REFUSES an ABSENT scripts/maintenance/ (non-vacuous)" "1" "$GATE_NOMAINT_RC"
assert_contains "the non-vacuous refusal names the absent maintenance dir" \
    "scripts/maintenance" "$GATE_NOMAINT_OUT"

# ─── 2. the hermetic PAYLOAD fixture (the real shipping logic) ──────────────
section "payload fixture (executor_family_install — the stage.sh path)"
PAYLOAD="$FIXTURE/releases/v-test"
mkdir -p "$PAYLOAD"
if executor_family_install "$REPO_ROOT" "$PAYLOAD"; then _pass; else
    _fail "executor_family_install succeeds into a fresh payload root"
fi

# 2a. the payload-relative paths the promote stop step + arm gate need
[ -f "$PAYLOAD/scripts/upgrade/promote.sh" ] && _pass || _fail "payload: scripts/upgrade/promote.sh present"
[ -f "$PAYLOAD/scripts/upgrade/lib.sh" ] && _pass || _fail "payload: scripts/upgrade/lib.sh present"
[ -f "$PAYLOAD/scripts/upgrade/stage.sh" ] && _pass || _fail "payload: scripts/upgrade/stage.sh present"
[ -x "$PAYLOAD/scripts/stop-ensemble.sh" ] && _pass || _fail "payload: scripts/stop-ensemble.sh present AND executable"
[ -f "$PAYLOAD/scripts/install-dir-guard.sh" ] && _pass || _fail "payload: scripts/install-dir-guard.sh present"
[ -x "$PAYLOAD/scripts/install-dir-guard.sh" ] && _pass || _fail "payload: scripts/install-dir-guard.sh executable"

# 2g. the maintenance/ member travels THROUGH THE LIST: the family install
#     copies it to its payload-relative path, and the exec-bit
#     post-condition keeps it executable (it is an executable .sh the
#     maintenance lane runs DIRECTLY).
[ -f "$PAYLOAD/scripts/maintenance/disk_sweep_fence.sh" ] && _pass \
    || _fail "payload: scripts/maintenance/disk_sweep_fence.sh present (a declared family member)"
[ -x "$PAYLOAD/scripts/maintenance/disk_sweep_fence.sh" ] && _pass \
    || _fail "payload: scripts/maintenance/disk_sweep_fence.sh executable (the exec-bit post-condition)"

# 2g-bis. FAIL-CLOSED (the property the remaining transport keeps): a
#        DECLARED member that is missing from the source root aborts the
#        install with the path named — the list is authoritative; a missing
#        member is a packaging defect, never a silent skip. (The removed
#        directory-copy transport had the same fail-closed contract; this
#        leg is the surviving one.)
FC_SRC="$FIXTURE/failclosed-src"
mkdir -p "$FC_SRC"
while IFS= read -r p; do
    [ -n "$p" ] || continue
    mkdir -p "$FC_SRC/$(dirname "$p")"
    cp "$REPO_ROOT/$p" "$FC_SRC/$p"
done <<EOF
$FAMILY_PATHS
EOF
rm -f "$FC_SRC/scripts/maintenance/disk_sweep_fence.sh"
FC_DST="$FIXTURE/releases/v-failclosed"
FC_RC=0
FC_OUT="$(executor_family_install "$FC_SRC" "$FC_DST" 2>&1)" || FC_RC=$?
FC_VERDICT="ok"
if [ "$FC_RC" -eq 0 ]; then
    FC_VERDICT="missing-member-rc=0"
elif ! printf '%s' "$FC_OUT" | grep -q "MISSING source"; then
    FC_VERDICT="missing-member-refusal-is-not-loud"
else
    case "$FC_OUT" in
        *"scripts/maintenance/disk_sweep_fence.sh"*) : ;;
        *) FC_VERDICT="missing-member-refusal-does-not-name-the-path" ;;
    esac
fi
assert_eq "the family install FAILS CLOSED on a missing declared member (naming the path)" "ok" "$FC_VERDICT"

# 2g-ter. PAYLOAD HYGIENE (byte-code exclusion) — REMOVED WITH THE
#        MECHANISM IT TESTED. The assertion that used to stand here pinned
#        the directory-copy transport's __pycache__/ + *.pyc exclusion: a
#        property of a recursive DIRECTORY copy, which could sweep a
#        neighbouring byte-code file into the payload. Under the single
#        list-iterating transport (one declared path = ONE file copied)
#        byte-code hygiene is STRUCTURAL — copying
#        scripts/maintenance/disk_sweep_fence.sh cannot carry a
#        neighbouring __pycache__/ or *.pyc. A dangling assertion for a
#        removed mechanism would be a VACUOUS pin (it could only ever
#        observe a copy that no longer exists), so it is REMOVED — this
#        comment names the removal and its reason.
#        (The census's own __pycache__/ skip lives in §1b-bis, where the
#        maintenance/ walk skips __pycache__/ DIRECTORIES by design.)

# 2b. THE SIBLING PATH — computed exactly as the promote stop step resolves it
#     (lib.sh:4849: dirname(BASH_SOURCE[1] of the calling script) + "/../").
#     Here the calling script is the payload's own promote.sh, so the leg is
#     <payload>/scripts/upgrade/../stop-ensemble.sh. PR1's arm gate requires
#     the resolved file to exist AND carry the exec bit.
STOP_LEG_SIBLING="$PAYLOAD/scripts/upgrade/../stop-ensemble.sh"
[ -f "$STOP_LEG_SIBLING" ] && _pass || _fail "stop leg 1 (sibling): $STOP_LEG_SIBLING present"
[ -x "$STOP_LEG_SIBLING" ] && _pass || _fail "stop leg 1 (sibling): executable (PR1 arm-gate predicate)"

# 2c. the sibling file at its PAYLOAD-ROOT path — scripts/stop-ensemble.sh is
#     the SAME file 2b's sibling leg resolves to (…/upgrade/../stop-ensemble.sh);
#     asserted at the root path too because the family list ships it there.
#     (W4 deleted the old $(pwd)/scripts fallback — there is no second leg.)
[ -f "$PAYLOAD/scripts/stop-ensemble.sh" ] && _pass || _fail "payload root: scripts/stop-ensemble.sh present (the sibling target)"

# 2d. NO PLIST anywhere in the payload tree (the operator-side plists must
#     never ride along with a release payload)
_plists="$(find "$PAYLOAD" -name '*.plist' 2>/dev/null | tr '\n' ' ')"
assert_eq "no *.plist anywhere in the payload" "" "$_plists"

# 2e. the payload carries the RELEASE's stamp (not a stale out-of-band copy):
#     the arm-time guard parses PIPELINE_SCRIPTS_REV out of <scripts_dir>/lib.sh
REPO_STAMP="$(sed -n 's/^PIPELINE_SCRIPTS_REV="\{0,1\}\([0-9A-Za-z._/-]*\)"\{0,1\}[[:space:]]*$/\1/p' "$REPO_ROOT/scripts/upgrade/lib.sh" 2>/dev/null | head -1 || true)"
PAYLOAD_STAMP="$(sed -n 's/^PIPELINE_SCRIPTS_REV="\{0,1\}\([0-9A-Za-z._/-]*\)"\{0,1\}[[:space:]]*$/\1/p' "$PAYLOAD/scripts/upgrade/lib.sh" 2>/dev/null | head -1 || true)"
assert_eq "payload lib.sh carries the repo's PIPELINE_SCRIPTS_REV" "$REPO_STAMP" "$PAYLOAD_STAMP"
assert_eq "the stamp is a 40-hex commit sha (the daemon parses it as one)" "40" "${#REPO_STAMP}"

# 2f. Fix #3 (ENSEMBLE-32): the payload carries the plugin-staleness slice
#     at the EXACT payload-relative path the promote-time gate resolves
#     (<lib.sh-dir>/../../daemon/plugin_subsystem/promote_staleness.py) —
#     a release-staged promote runs the predicate from THIS file (incident
#     §3.3/§7 defect #3: the v0.30.5/v0.30.9 release-staged promotes
#     refused FAIL-CLOSED without it).
[ -f "$PAYLOAD/daemon/plugin_subsystem/promote_staleness.py" ] && _pass \
    || _fail "payload: daemon/plugin_subsystem/promote_staleness.py present (the staleness slice)"
STALENESS_ENTRY="$(executor_family_staleness_entry_check "$PAYLOAD" 2>&1)" \
    && _pass || _fail "staleness entry check PASSES on the fixture payload" "rc 0" "$STALENESS_ENTRY"
# negative leg: a BROKEN module must fail the entry check (fail-closed)
mkdir -p "$FIXTURE/broken-payload/daemon/plugin_subsystem" \
         "$FIXTURE/broken-payload/scripts/upgrade"
cp "$REPO_ROOT/scripts/upgrade/lib.sh" "$FIXTURE/broken-payload/scripts/upgrade/lib.sh"
printf 'def broken(:\n    syntax error\n' > "$FIXTURE/broken-payload/daemon/plugin_subsystem/promote_staleness.py"
BROKEN_ENTRY="$(executor_family_staleness_entry_check "$FIXTURE/broken-payload" 2>&1)" \
    && _fail "staleness entry check REFUSES a broken module" "nonzero rc" "rc 0: $BROKEN_ENTRY" \
    || _pass
assert_contains "the broken-module refusal names the fail-closed token" \
    "plugin-staleness-payload" "$BROKEN_ENTRY"
# negative leg: a payload MISSING the module must fail with the defect-3 text
mkdir -p "$FIXTURE/noslice-payload/scripts/upgrade"
cp "$REPO_ROOT/scripts/upgrade/lib.sh" "$FIXTURE/noslice-payload/scripts/upgrade/lib.sh"
NOSLICE_ENTRY="$(executor_family_staleness_entry_check "$FIXTURE/noslice-payload" 2>&1)" \
    && _fail "staleness entry check REFUSES a payload without the slice" "nonzero rc" "rc 0" \
    || _pass
assert_contains "the missing-slice refusal names the incident defect" \
    "defect #3" "$NOSLICE_ENTRY"

# ─── 3. manifest / sha coverage over the SHIPPED set ───────────────────────
section "manifest coverage over the shipped set"
LINES="$(executor_family_manifest_lines "$PAYLOAD/scripts")"
TREE_HASH="$(executor_family_tree_hash "$LINES")"
assert_eq "the tree aggregate is a 64-hex sha256" "64" "${#TREE_HASH}"

# 3a. every shipped file is covered by the per-file map (the map is a 1:1
#     transform of these lines — the agents/frontend/plugins manifest shape)
SHIPPED_COUNT="$(find "$PAYLOAD/scripts" -type f | wc -l | tr -d ' ')"
MAPPED_COUNT="$(printf '%s\n' "$LINES" | grep -c . || true)"
assert_eq "the per-file map covers every shipped script" "$SHIPPED_COUNT" "$MAPPED_COUNT"

# 3b. the per-file sha values MATCH the bytes on disk (spot-check all of them)
_badmap=""
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    actual="$(shasum -a 256 "$PAYLOAD/scripts/$rel" 2>/dev/null | awk '{print $1}')"
    [ "$sha" = "$actual" ] || _badmap="$_badmap $rel"
done <<EOF
$LINES
EOF
assert_eq "every mapped sha256 matches the staged bytes" "" "$_badmap"

# 3c. the aggregate recomputes IDENTICALLY (content-derived, deterministic)
TREE_HASH2="$(executor_family_tree_hash "$(executor_family_manifest_lines "$PAYLOAD/scripts")")"
assert_eq "the tree aggregate recomputes identically" "$TREE_HASH" "$TREE_HASH2"

# 3d. BYTE-COMPAT with lib.sh's house walker (_tree_manifest / _tree_hash_of_lines)
#     — a lib.sh-side verifier must compute the same aggregate for the same
#     tree, or the manifest value would be unverifiable.
_COMPAT="$(bash -c '
set +u
. "'"$REPO_ROOT"'/scripts/upgrade/lib.sh"
. "'"$REPO_ROOT"'/scripts/upgrade/executor_family.sh"
mine="$(executor_family_manifest_lines "'"$PAYLOAD"'/scripts")"
theirs="$(_tree_manifest "'"$PAYLOAD"'/scripts" "")"
if [ "$mine" != "$theirs" ]; then echo "LINES-DIFFER"; exit 1; fi
if [ "$(executor_family_tree_hash "$mine")" != "$(_tree_hash_of_lines "$theirs")" ]; then echo "HASH-DIFFERS"; exit 1; fi
echo "COMPAT"
' 2>/dev/null)"
assert_eq "byte-compatible with lib.sh _tree_manifest/_tree_hash_of_lines" "COMPAT" "$_COMPAT"

# 3e. Fix #3 (ENSEMBLE-32): the daemon/ slice's per-path walker covers the
#     slice with the same line shape + aggregate algorithm — the slice
#     manifest must be verifiable exactly like the scripts tree manifest.
SLICE_PATHS="$(executor_family_daemon_slice_paths)"
SLICE_LINES="$(executor_family_manifest_lines_for "$PAYLOAD" $SLICE_PATHS)"
SLICE_HASH="$(executor_family_tree_hash "$SLICE_LINES")"
assert_eq "the slice tree aggregate is a 64-hex sha256" "64" "${#SLICE_HASH}"
_bad_slice=""
while IFS= read -r line; do
    [ -n "$line" ] || continue
    sha="${line%%  *}"; rel="${line#*  }"
    actual="$(shasum -a 256 "$PAYLOAD/$rel" 2>/dev/null | awk '{print $1}')"
    [ "$sha" = "$actual" ] || _bad_slice="$_bad_slice $rel"
done <<EOF
$SLICE_LINES
EOF
assert_eq "every slice sha256 matches the staged bytes" "" "$_bad_slice"
SLICE_MISSING="$(printf '%s\n' "$SLICE_PATHS" | while IFS= read -r p; do
    [ -f "$PAYLOAD/$p" ] || echo "$p"
done)"
assert_eq "the slice walker fails-closed iff a slice member is missing" "" "$SLICE_MISSING"

# ─── 4. the stamp-coverage gate (truthfulness over the shipped set) ─────────
# The gate is exercised against a SYNTHETIC git repo (never the live tree):
# the stamp is the commit the shipped scripts claim to contain, so a family
# member absent at the stamped commit makes the stamp a lie.
section "stamp-coverage gate (synthetic repo — positive + negative legs)"
GITREPO="$FIXTURE/stamp-repo"
mkdir -p "$GITREPO/scripts/upgrade"
cp "$REPO_ROOT/scripts/stop-ensemble.sh" "$GITREPO/scripts/stop-ensemble.sh"
cp "$REPO_ROOT/scripts/install-dir-guard.sh" "$GITREPO/scripts/install-dir-guard.sh"
while IFS= read -r p; do
    [ -n "$p" ] || continue
    mkdir -p "$GITREPO/$(dirname "$p")"
    cp "$REPO_ROOT/$p" "$GITREPO/$p"
done <<EOF
$FAMILY_PATHS
EOF
(
    cd "$GITREPO" || exit 1
    git init -q .
    git config user.email "family@test.invalid"
    git config user.name "family pin"
    git add -A >/dev/null 2>&1
    git commit -q -m "family" >/dev/null 2>&1
) >/dev/null 2>&1
FULL_STAMP="$(git -C "$GITREPO" rev-parse HEAD 2>/dev/null || true)"

# positive leg: the stamp covers the whole shipped set → NO output, rc 0
COVER_OUT="$(executor_family_verify_stamp_coverage "$GITREPO" "$FULL_STAMP" 2>&1)"
COVER_RC=$?
assert_eq "gate rc 0 when the stamp covers every shipped path" "0" "$COVER_RC"
assert_eq "gate reports nothing when the stamp covers the set" "" "$COVER_OUT"

# negative leg: drop one member from the stamped commit → the gate names it
PARTIAL="$FIXTURE/partial-repo"
mkdir -p "$PARTIAL/scripts/upgrade"
cp "$REPO_ROOT/scripts/stop-ensemble.sh" "$PARTIAL/scripts/stop-ensemble.sh"
while IFS= read -r p; do
    [ -n "$p" ] || continue
    mkdir -p "$PARTIAL/$(dirname "$p")"
    cp "$REPO_ROOT/$p" "$PARTIAL/$p"
done <<EOF
$FAMILY_PATHS
EOF
rm -f "$PARTIAL/scripts/install-dir-guard.sh"
(
    cd "$PARTIAL" || exit 1
    git init -q .
    git config user.email "family@test.invalid"
    git config user.name "family pin"
    git add -A >/dev/null 2>&1
    git commit -q -m "partial family" >/dev/null 2>&1
) >/dev/null 2>&1
PARTIAL_STAMP="$(git -C "$PARTIAL" rev-parse HEAD 2>/dev/null || true)"
PARTIAL_OUT="$(executor_family_verify_stamp_coverage "$PARTIAL" "$PARTIAL_STAMP" 2>&1)"
PARTIAL_RC=$?
assert_eq "gate rc 1 when a shipped path is absent at the stamp" "1" "$PARTIAL_RC"
assert_eq "gate names the uncovered shipped path" "scripts/install-dir-guard.sh" "$PARTIAL_OUT"

# ─── 5. the deploy model — the family must REACH an install dir ─────────────
section "deploy model wiring"
# 5a. the Makefile install target. `make -n` is a DRY RUN: make prints the
#     recipe and EXECUTES NOTHING (no install dir is created, nothing is
#     installed, no daemon is touched).
MAKE_OUT="$(cd "$REPO_ROOT" && make -n install INSTALL_DIR="$FIXTURE/make-install-probe" 2>&1)"
assert_contains "Makefile install stages the executor family" "executor_family.sh --install" "$MAKE_OUT"
assert_contains "Makefile install targets the scratch INSTALL_DIR" "$FIXTURE/make-install-probe" "$MAKE_OUT"
if [ -e "$FIXTURE/make-install-probe" ]; then
    _fail "make -n created NO install dir (dry-run must not execute)"
else
    _pass
fi

# 5b. deploy.sh phase 2 — the flat-install carrier (the behavioral proof for
#     this lane lives in tests/test_deploy.sh §6d-bis: a REAL staging run
#     against a throwaway fixture asserts the family lands in the install dir).
DEPLOY_SRC="$(cat "$REPO_ROOT/scripts/deploy.sh")"
assert_contains "deploy.sh stages the executor family" "executor_family.sh" "$DEPLOY_SRC"
assert_contains "deploy.sh stages it into the install dir" '--install "$REPO_ROOT" "$INSTALL_DIR"' "$DEPLOY_SRC"

# ─── 6. the stage.sh wiring (the payload carrier) ───────────────────────────
section "stage.sh wiring"
STAGE_SRC="$(cat "$REPO_ROOT/scripts/upgrade/stage.sh")"
assert_contains "stage.sh sources the family library" ". \"\$SCRIPT_DIR/executor_family.sh\"" "$STAGE_SRC"
assert_contains "stage.sh installs the family into the payload root" 'executor_family_install "$REPO_ROOT" "$STAGE_TMP"' "$STAGE_SRC"
# THE BUILD-TIME GATE: stage.sh runs the working-tree census on the tree it is
# staging BEFORE it assembles the payload; a red census refuses to stage.
assert_contains "stage.sh runs the working-tree census gate on the staged tree" \
    'executor_family_verify_working_tree_census "$REPO_ROOT"' "$STAGE_SRC"
_gate_ln="$(printf '%s\n' "$STAGE_SRC" | grep -n 'executor_family_verify_working_tree_census' | head -1 | cut -d: -f1)"
_install_ln="$(printf '%s\n' "$STAGE_SRC" | grep -n 'executor_family_install "\$REPO_ROOT" "\$STAGE_TMP"' | head -1 | cut -d: -f1)"
if [ -n "$_gate_ln" ] && [ -n "$_install_ln" ] && [ "$_gate_ln" -lt "$_install_ln" ]; then
    _pass
else
    _fail "stage.sh calls the census gate BEFORE executor_family_install" \
        "gate line < install line" "gate=${_gate_ln:-absent} install=${_install_ln:-absent}"
fi
# the SECOND transport is GONE: a directory-shaped copy would ship files
# nobody declared or stamped (fail-open). The list is the only transport.
assert_not_contains "stage.sh does NOT use the removed directory-copy transport" \
    "executor_family_install_payload_dirs" "$STAGE_SRC"
assert_not_contains "stage.sh declares NO payload-dir side list" \
    "executor_family_payload_dirs" "$STAGE_SRC"
assert_contains "stage.sh records the scripts tree aggregate" '"scripts_tree_sha256"' "$STAGE_SRC"
assert_contains "stage.sh records the scripts per-file map" '"scripts_manifest"' "$STAGE_SRC"
assert_contains "stage.sh records the shipped stamp" '"pipeline_scripts_rev"' "$STAGE_SRC"
assert_contains "stage.sh gates on the stamp covering the shipped set" "executor_family_verify_stamp_coverage" "$STAGE_SRC"
# Fix #3 (ENSEMBLE-32): the fail-closed staging assertion must be wired
assert_contains "stage.sh runs the staleness entry check BEFORE signing the manifest" \
    'executor_family_staleness_entry_check "$STAGE_TMP"' "$STAGE_SRC"
assert_contains "stage.sh REFUSES (exit 78) when the entry check fails" \
    "exit 78" "$STAGE_SRC"
assert_contains "stage.sh records the daemon-slice tree aggregate" '"daemon_slice_tree_sha256"' "$STAGE_SRC"
assert_contains "stage.sh records the daemon-slice per-file map" '"daemon_slice_manifest"' "$STAGE_SRC"
assert_contains "stage.sh re-hashes the daemon slice post-stage" \
    'post-stage daemon-slice tree hash MISMATCH' "$STAGE_SRC"

# ─── 7. D4 (self-service-promote Wave 5, §2.6): the STAGE-TIME pin advance
# and the manifest's source_commit / scripts_pin_commit (AC-D4-5/-7) ────────
section "D4 stage-time scripts-pin advance + manifest fields"

# 7a. AC-D4-5 (wiring half): the manifest carries BOTH new fields.
assert_contains "stage.sh records the release source commit" '"source_commit"' "$STAGE_SRC"
assert_contains "stage.sh records the advanced pin commit" '"scripts_pin_commit"' "$STAGE_SRC"
assert_contains "stage.sh resolves the pin via the shared helper" 'scripts_pin_from_env' "$STAGE_SRC"
assert_contains "stage.sh refuses (78) when a configured pin cannot advance" 'REFUSING TO STAGE: scripts-pin advance impossible' "$STAGE_SRC"
assert_contains "stage.sh journals the ownership transfer" 'stage-scripts-advance' "$STAGE_SRC"

# 7b. the PYTHON family mirror (daemon/tools/upgrade_journal.py
#     EXECUTOR_FAMILY_PATHS) must equal the shell list BYTE FOR BYTE —
#     the daemon-side coverage + parity gates consume the mirror.
D4_PY=""
for _cand in "$REPO_ROOT/.venv/bin/python" \
             "$REPO_ROOT/../ensemble-src/.venv/bin/python" \
             "$(command -v python3 || true)"; do
    [ -n "$_cand" ] && [ -x "$_cand" ] || continue
    if ( cd "$REPO_ROOT" && "$_cand" -c 'from daemon.tools.upgrade_journal import EXECUTOR_FAMILY_PATHS' ) >/dev/null 2>&1; then
        D4_PY="$_cand"
        break
    fi
done
if [ -n "$D4_PY" ]; then
    PY_FAMILY="$( cd "$REPO_ROOT" && "$D4_PY" -c 'from daemon.tools.upgrade_journal import EXECUTOR_FAMILY_PATHS; print("\n".join(EXECUTOR_FAMILY_PATHS))' 2>/dev/null )"
    assert_eq "the python family mirror equals the shell list" \
        "$(executor_family_paths)" "$PY_FAMILY"
else
    _fail "7b no interpreter can import the daemon family mirror (EXECUTOR_FAMILY_PATHS)"
fi

# 7c. FUNCTIONAL: the guarded advance against a synthetic pin repo shaped
#     like the real one — an OLDER family copy on HEAD (behind the floor)
#     and the floor→target line on an orphan branch.
d4_repo="$FIXTURE/d4-pin-repo"
d4_populate() { # <root> <stamp>
    local root="$1" stamp="$2" p
    while IFS= read -r p; do
        [ -n "$p" ] || continue
        mkdir -p "$root/$(dirname "$p")"
        if [ "$p" = "scripts/upgrade/lib.sh" ]; then
            printf '#!/usr/bin/env bash\nPIPELINE_SCRIPTS_REV=%s\n' "$stamp" > "$root/$p"
        else
            printf '#!/usr/bin/env bash\n# d4 fixture %s\n' "$p" > "$root/$p"
        fi
        chmod +x "$root/$p"
    done <<EOF
$(executor_family_paths)
EOF
}
d4_gc() { ( cd "$1" && git -c user.email=d4@t -c user.name=d4 "${@:2}" ) >/dev/null 2>&1; }
mkdir -p "$d4_repo"
d4_populate "$d4_repo" "0000000000000000000000000000000000000000"
d4_gc "$d4_repo" init -q -b main
d4_gc "$d4_repo" add -A
d4_gc "$d4_repo" commit -q -m "stale base (older family copy)"
d4_gc "$d4_repo" checkout -q --orphan lane
d4_populate "$d4_repo" "1111111111111111111111111111111111111111"
d4_gc "$d4_repo" add -A
d4_gc "$d4_repo" commit -q -m "floor"
D4_FLOOR="$(git -C "$d4_repo" rev-parse HEAD)"
printf '#!/usr/bin/env bash\n# d4 fixture target change\n' > "$d4_repo/scripts/upgrade/promote.sh"
d4_gc "$d4_repo" add -A
d4_gc "$d4_repo" commit -q -m "target"
D4_TARGET="$(git -C "$d4_repo" rev-parse HEAD)"
d4_gc "$d4_repo" checkout -q main

# 7c-pos: behind + local ⇒ advance, HEAD == T, T_old/T_new named
ADV_OUT="$(stage_scripts_pin_advance "$d4_repo/scripts/upgrade" "$D4_TARGET" "$D4_FLOOR" "$FIXTURE/definitely-not-the-pin" 2>&1)"
ADV_RC=$?
assert_eq "7c the advance succeeds on a behind pin with a local target" "0" "$ADV_RC"
assert_contains "7c the advance names T_old and T_new" "T_old=" "$ADV_OUT"
assert_eq "7c pin HEAD moved to the target" "$D4_TARGET" "$(git -C "$d4_repo" rev-parse HEAD)"
if [ ! -e "${d4_repo}.scripts-advance.lock.d" ]; then _pass; else _fail "7c the advance left the lock dir behind"; fi

# 7c-neg1: target absent locally ⇒ refusal names the exact hand command
ADV_OUT2="$(stage_scripts_pin_advance "$d4_repo/scripts/upgrade" "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee" "$D4_FLOOR" "$FIXTURE/nope" 2>&1)"
ADV_RC2=$?
assert_eq "7c an absent target refuses (rc 1)" "1" "$ADV_RC2"
assert_contains "7c the refusal names the fetch+checkout hand command" "fetch origin" "$ADV_OUT2"

# 7c-neg2 (AC-D4-7): a target missing a family path ⇒ coverage refusal
d4_gc "$d4_repo" checkout -q lane
d4_gc "$d4_repo" rm -q scripts/upgrade/status.sh
d4_gc "$d4_repo" commit -q -m "drop a member"
D4_HOLED="$(git -C "$d4_repo" rev-parse HEAD)"
d4_gc "$d4_repo" checkout -q main
ADV_OUT3="$(stage_scripts_pin_advance "$d4_repo/scripts/upgrade" "$D4_HOLED" "$D4_FLOOR" "$FIXTURE/nope" 2>&1)"
ADV_RC3=$?
assert_eq "7c a target with a family hole refuses (rc 1)" "1" "$ADV_RC3"
assert_contains "7c the refusal names the missing family path" "scripts/upgrade/status.sh" "$ADV_OUT3"

# 7c-neg3: the self-guard — the pin must not BE the staging tree
ADV_OUT4="$(stage_scripts_pin_advance "$d4_repo/scripts/upgrade" "$D4_TARGET" "$D4_FLOOR" "$d4_repo" 2>&1)"
ADV_RC4=$?
assert_eq "7c advancing the staging tree itself refuses (rc 1)" "1" "$ADV_RC4"
assert_contains "7c the self-guard refusal is named" "staging tree itself" "$ADV_OUT4"

# 7d. CYCLE-3 E2 (2026-11-20): the STAGE-TIME dirty guard — the arm-time
#     python twin (upgrade_tools.py review-fix d11) refused a dirty pin
#     worktree but this lane did NOT (RR2's asymmetry gap): a dirty tree
#     would fold local edits into the advanced HEAD or lose them.
#     §2.6(b) fail-closed: refuse, never move, release the lock.
D7D_HEAD_BEFORE="$(git -C "$d4_repo" rev-parse HEAD)"
printf '\n# operator local edit\n' >> "$d4_repo/scripts/upgrade/lib.sh"
ADV_OUT5="$(stage_scripts_pin_advance "$d4_repo/scripts/upgrade" "$D4_TARGET" "$D4_FLOOR" "$FIXTURE/definitely-not-the-pin" 2>&1)"
ADV_RC5=$?
assert_eq "7d a DIRTY pin worktree refuses (rc 1)" "1" "$ADV_RC5"
assert_contains "7d the refusal names the DIRTY tree" "DIRTY" "$ADV_OUT5"
assert_eq "7d the dirty refusal leaves HEAD unmoved" "$D7D_HEAD_BEFORE" "$(git -C "$d4_repo" rev-parse HEAD)"
if [ ! -e "${d4_repo}.scripts-advance.lock.d" ]; then _pass; else _fail "7d the dirty refusal released the advance lock"; fi
git -C "$d4_repo" checkout -q -- scripts/upgrade/lib.sh

# 7e. CYCLE-3 A2 (2026-11-20): the TRUE-CAS concurrent steal — the
#     pre-A2 rename-aside measured 2–3 CONCURRENT WINNERS (both lanes;
#     RR3-SC4 additionally proved the bash steal path had NO pin at
#     all). Race N REAL concurrent stealers (subshells behind a go-file
#     barrier) against one planted stale lock: EXACTLY ONE winner, the
#     losers refuse with a reason, no CAS debris survives.
E7_LOCK="${d4_repo}.scripts-advance.lock.d"
E7_DEAD="$(bash -c 'echo $$; exec true')"   # a pid that is gone by construction
mkdir "$E7_LOCK"
printf '%s\n' "$E7_DEAD" > "$E7_LOCK/owner"
printf '0\n' > "$E7_LOCK/heartbeat"
touch -d '400 seconds ago' "$E7_LOCK/owner" "$E7_LOCK/heartbeat" "$E7_LOCK"
E7_N=8
E7_GO="$FIXTURE/e7-go.$$"
rm -f "$E7_GO"
for _i in $(seq 1 $E7_N); do
    (
        while [ ! -e "$E7_GO" ]; do :; done
        if _stage_advance_lock_acquire "$E7_LOCK" > "$FIXTURE/e7-out.$$.${_i}" 2>&1; then
            echo WIN > "$FIXTURE/e7-res.$$.${_i}"
        else
            echo LOSE > "$FIXTURE/e7-res.$$.${_i}"
        fi
    ) &
done
: > "$E7_GO"
wait
E7_WIN=0; E7_LOSE=0
for _i in $(seq 1 $E7_N); do
    if [ "$(cat "$FIXTURE/e7-res.$$.${_i}" 2>/dev/null)" = "WIN" ]; then
        E7_WIN=$((E7_WIN + 1))
    else
        E7_LOSE=$((E7_LOSE + 1))
    fi
done
assert_eq "7e N-stealer race: EXACTLY ONE winner" "1" "$E7_WIN"
assert_eq "7e N-stealer race: the other stealers refused" "$((E7_N - 1))" "$E7_LOSE"
E7_LOSER_SILENT=0
for _i in $(seq 1 $E7_N); do
    if [ "$(cat "$FIXTURE/e7-res.$$.${_i}" 2>/dev/null)" = "LOSE" ] && [ ! -s "$FIXTURE/e7-out.$$.${_i}" ]; then
        E7_LOSER_SILENT=$((E7_LOSER_SILENT + 1))
    fi
done
assert_eq "7e every loser carries a refusal reason" "0" "$E7_LOSER_SILENT"
case "$(cat "$E7_LOCK/owner" 2>/dev/null)" in
    ''|*[!0-9]*|????????*) _fail "7e the winner wrote a valid in-range owner pid" "numeric<=7digits" "$(cat "$E7_LOCK/owner" 2>/dev/null)" ;;
    *) _pass ;;
esac
E7_STRAYS="$(find "$(dirname "$E7_LOCK")" -maxdepth 1 -name 'd4-pin-repo.scripts-advance.lock.d.*' | head -5)"
assert_eq "7e no CAS debris (claim/marker/retired) survives" "" "$E7_STRAYS"
rm -rf "$E7_LOCK" "$E7_GO" "$FIXTURE"/e7-out.$$.* "$FIXTURE"/e7-res.$$.*

# 7f. CYCLE-3 A3 (2026-11-20): an OUT-OF-RANGE owner pid is
#     unattributable — kill -0 misreports a 20-digit pid as dead (bash
#     kill errors without "not permitted"), which without the bound
#     made a nonsense lock stale-breakable. Bounded at the kernel
#     pid_max ceiling (2^22): refuse, never steal.
for E7_BAD_PID in 99999999999999999999 4194305 0004194305; do
    E7_LOCK="$FIXTURE/a3-pinroot.scripts-advance.lock.d"
    rm -rf "$E7_LOCK"
    mkdir "$E7_LOCK"
    printf '%s\n' "$E7_BAD_PID" > "$E7_LOCK/owner"
    printf '0\n' > "$E7_LOCK/heartbeat"
    touch -d '400 seconds ago' "$E7_LOCK/heartbeat" "$E7_LOCK"
    E7_OUT="$(_stage_advance_lock_acquire "$E7_LOCK" 2>&1)"; E7_RC=$?
    assert_eq "7f out-of-range pid ($E7_BAD_PID) refuses (rc 1)" "1" "$E7_RC"
    assert_contains "7f the refusal names the out-of-range pid ($E7_BAD_PID)" "out-of-range owner pid" "$E7_OUT"
    if [ -d "$E7_LOCK" ]; then _pass; else _fail "7f the unattributable lock ($E7_BAD_PID) survives"; fi
done
rm -rf "$FIXTURE/a3-pinroot.scripts-advance.lock.d"

# ─── summary ────────────────────────────────────────────────────────────────
printf '\n========================================\n'
printf 'executor family payload tests: %d passed, %d failed\n' "$PASS" "$FAIL"
if [ "$FAIL" -gt 0 ]; then
    printf 'failed:%s\n' "$FAILED_TESTS"
    exit 1
fi
printf 'ALL PASS\n'
exit 0
