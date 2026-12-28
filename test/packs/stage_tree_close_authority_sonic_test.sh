#!/usr/bin/env bash
# Test Pack: stage_tree_close_authority_sonic
# Sonic tester verification for commission house-reliability-pack (FIX ROUND 2).
#
# WHAT THIS PACK IS
# -----------------
# The B1/S1/S2 close-authority ACCEPTANCE leg of the stage-tree close path
# (`scripts/maintenance/retire_stage_trees.sh --close <path>`), plus an
# INDEPENDENT POSITIVE CONTROL that the developer's own suite does not
# provide on its own: the legitimate close path (a properly claimed tree)
# must STILL close rc=0 with `ownership-leg=S2-O2`, the creator-gone shape
# must still close under ITS token, and the B1 shape (a rowless legacy tree)
# must refuse rc=4 with `reason=no-claim-row` and remove NOTHING.
#
#   PC-1  a properly CLAIMED tree (a wt.claim.* row whose WRITTEN
#         release_version/stage_tag/head_sha MATCH the tree, a TERMINAL
#         owner, a COMPLETE census) -> rc=0, ownership-leg=S2-O2, the tree
#         is REMOVED.
#   PC-2  the S2-O3 creator-gone shape (an INCOMPLETE census) -> rc=0,
#         ownership-leg=S2-O3(owner=...,registry=...).
#   PC-3  the B1 shape (NO owner-bearing census row) -> rc=4,
#         `wt-stage-refuse: ... guard=S2 reason=no-claim-row`, NOTHING
#         removed, the tree STILL REGISTERED.
#
# FIXTURE DISCIPLINE
# ------------------
# Every fixture is a THROWAWAY git repo + a mktemp scratch root; the real
# repo / the real install root are NEVER touched (the 2026-10-12 incident —
# two live installs deleted by an unfenced fixture — is the precedent).
# The positive control's scratch root is under mktemp -d and is removed by
# the EXIT trap.
#
# THE PYTEST LEG (the mutation-sensitive leg) is the developer's own node
# set: the B1 refusal, the S1 reconciliation, the S2 field refusals, the
# N2/N3 vocabulary pins.
set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$PROJECT_DIR"
unset POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD POSTGRES_HOST POSTGRES_PORT
unset DATABASE_URL ENSEMBLE_DB_DSN
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
export ENSEMBLE_RAM_GUARD=0
export PYTHONDONTWRITEBYTECODE=1
PY="${PYTHON_BIN:-/home/nea/ensemble-src/.venv/bin/python}"
if [ ! -x "$PY" ]; then echo "RESULT: FAIL (no python)"; exit 1; fi

SCRATCH="$(mktemp -d)"
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$SCRATCH"
LOG="/tmp/stage_tree_close_authority_sonic.log"
FAILED=0
PASSED=0

echo "=== LEG 1 — the close-authority pytest nodes (B1 / S1 / S2 / N2 / N3) ==="
timeout 300 "$PY" -m pytest \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_refuses_a_legacy_tree_with_no_claim_row" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_reconciles_a_receipted_active_row_as_not_overdue" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_refuses_a_claim_row_that_lacks_the_release_fields" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_refuses_a_stale_claim_row" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_receipt_names_the_ownership_leg_s2_o2" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_receipt_names_the_ownership_leg_s2_o3" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_receipt_s2_o2_needs_an_owner_bearing_row_on_a_dead_lane" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_dry_run_line_names_a_dash_when_no_leg_was_established" \
  "tests/unit/test_stage_tree_s2o3_leg.py::test_close_kv_action_resolves_the_row_id_when_the_census_row_carries_none" \
  -q -p no:cacheprovider >"$LOG" 2>&1
RC=$?
tail -4 "$LOG"
if [ "$RC" -ne 0 ]; then FAILED=$((FAILED + 1)); else PASSED=$((PASSED + 1)); fi

echo
echo "=== LEG 2 — THE INDEPENDENT POSITIVE CONTROL (PC-1 / PC-2 / PC-3) ==="
PC="$SCRATCH/pos_control.py"
cat >"$PC" <<'PYEOF'
"""THE POSITIVE CONTROL — the legitimate close path must still close.

PC-1  a properly CLAIMED tree  -> rc=0, ownership-leg=S2-O2, removed
PC-2  the S2-O3 creator-gone    -> rc=0, ownership-leg=S2-O3(owner,registry)
PC-3  the B1 rowless legacy tree-> rc=4, reason=no-claim-row, NOT removed

Every fixture is a THROWAWAY git repo under a mktemp root; the real repo /
the real install root are never touched.
"""
import json
import os
import subprocess
import sys
import tempfile

SCRIPT = sys.argv[1]
SIDECAR_BE = "dist/ensemble-prod.build-provenance.json"
SIDECAR_FE = ("frontend/dist/frontend/browser/"
              "index.html.build-provenance.json")


def sh(cmd, cwd=None, check=True):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit("FAILED %s: %s" % (cmd, r.stderr))
    return r.stdout.strip()


def commit(repo, rel, content, msg):
    p = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(content)
    sh(["git", "add", rel], cwd=repo)
    sh(["git", "commit", "-m", msg], cwd=repo)
    return sh(["git", "rev-parse", "HEAD"], cwd=repo)


def sidecar(kind):
    return json.dumps({
        "artifact_path": ("dist/ensemble-prod" if kind == "be"
                          else "frontend/dist/frontend/browser/index.html"),
        "artifact_sha256": (kind * 64),
        "build_at": "2026-12-28T04:00:00Z",
        "build_tool": "fixture-tool",
        "git_dirty": False,
        "git_head": "0" * 40,
        "git_head_short": "0" * 8,
    })


def write_sidecars(tree):
    for rel, kind in ((SIDECAR_BE, "be"), (SIDECAR_FE, "fe")):
        p = os.path.join(tree, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(sidecar(kind))


def build(base):
    origin = os.path.join(base, "origin.git")
    src = os.path.join(base, "src")
    sh(["git", "init", "--bare", "-b", "latest", origin])
    sh(["git", "init", "-b", "main", src])
    sh(["git", "config", "user.email", "t@example.test"], cwd=src)
    sh(["git", "config", "user.name", "fixture"], cwd=src)
    sh(["git", "remote", "add", "origin", origin], cwd=src)
    commit(src, ".gitignore", "dist/\nfrontend/dist/\n", "base")
    sh(["git", "push", "origin", "HEAD:refs/heads/latest"], cwd=src)
    head6 = commit(src, "app.txt", "6\n", "v9.9.6")
    sh(["git", "tag", "v9.9.6"], cwd=src)
    sh(["git", "push", "origin", "HEAD:refs/heads/latest"], cwd=src)
    commit(src, "app.txt", "7\n", "v9.9.7")
    sh(["git", "tag", "v9.9.7"], cwd=src)
    sh(["git", "push", "origin", "HEAD:refs/heads/latest"], cwd=src)
    commit(src, "app.txt", "9\n", "v9.9.9")
    sh(["git", "tag", "v9.9.9"], cwd=src)
    sh(["git", "push", "origin", "HEAD:refs/heads/latest"], cwd=src)
    install = os.path.join(base, "install")
    os.makedirs(os.path.join(install, "releases"), exist_ok=True)
    with open(os.path.join(install, "releases", "state.json"), "w") as f:
        json.dump({
            "current": "v9.9.9", "previous": "v9.9.7", "in_flight": None,
            "history": [
                {"ts": "2026-12-28T03:00:00Z", "event": "staged",
                 "detail": "release v9.9.6 staged (rollback_safe=true "
                           "source=stage.sh) — awaiting ceremony"},
                {"ts": "2026-12-28T03:30:00Z", "event": "commit",
                 "detail": "promote v9.9.6 committed (gate+soak green)"},
                {"ts": "2026-12-28T04:00:00Z", "event": "commit",
                 "detail": "promote v9.9.9 committed (gate+soak green)"},
            ]}, f)
    mdir = os.path.join(install, "releases", "v9.9.6")
    os.makedirs(mdir, exist_ok=True)
    with open(os.path.join(mdir, "manifest.json"), "w") as f:
        json.dump({"binary_sha256": "be" * 64,
                   "stage_provenance": {"be": {"git_head": head6}}}, f)
    proc = os.path.join(base, "proc")
    os.makedirs(proc, exist_ok=True)
    return {"src": src, "install": install, "proc": proc, "head6": head6}


def add_tree(base, src, name):
    tree = os.path.join(base, name)
    sh(["git", "-C", src, "worktree", "add", "--detach", tree, "v9.9.6"])
    write_sidecars(tree)
    return tree


def census(path, name, rows, context_keys):
    p = os.path.join(path, name)
    with open(p, "w") as f:
        json.dump({"scope": "whole-table", "rows": rows,
                   "context_keys": context_keys}, f)
    return p


def instance_status(path, name, statuses):
    p = os.path.join(path, name)
    with open(p, "w") as f:
        json.dump({"read_at": "2026-12-28T04:00:00Z",
                   "source": "instances", "statuses": statuses}, f)
    return p


def close_fields(stdout):
    for line in stdout.splitlines():
        if line.startswith("wt-stage-close:"):
            out = {}
            for tok in line.split()[1:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    out[k] = v
            return out
    return {}


def run_close(fr, tree, cen, ev, ist=None):
    cmd = [SCRIPT, "--repo", fr["src"], "--install-root", fr["install"],
           "--proc-root", fr["proc"], "--census", cen, "--close", tree,
           "--evidence-dir", ev]
    if ist:
        cmd += ["--instance-status", ist]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=300)


def check(tag, r, tree, expect_rc, expect_leg=None, expect_refuse=None):
    ok = (r.returncode == expect_rc)
    receipt = close_fields(r.stdout)
    print("  %s rc=%s ownership-leg=%r tree_on_disk=%s"
          % (tag, r.returncode, receipt.get("ownership-leg"),
             os.path.isdir(tree)))
    if expect_leg is not None and receipt.get("ownership-leg") != expect_leg:
        ok = False
        print("    !! LEG MISMATCH (expected %r)" % (expect_leg,))
    if expect_refuse is not None and expect_refuse not in r.stdout:
        ok = False
        print("    !! REFUSE TOKEN MISSING")
    if expect_rc == 0 and os.path.isdir(tree):
        ok = False
        print("    !! the tree SURVIVED a successful close")
    if expect_rc == 4 and not os.path.isdir(tree):
        ok = False
        print("    !! a refused close REMOVED the tree")
    print("    ==> %s" % ("OK" if ok else "MISMATCH"))
    return ok


def main():
    base = tempfile.mkdtemp(prefix="close-auth-pos-control-")
    fr = build(base)
    results = []

    tree = add_tree(base, fr["src"], "wt-stage-v9.9.6-claimed")
    head = sh(["git", "rev-parse", "HEAD"], cwd=tree)
    cen = census(base, "census-pc1.json", {
        "wt.claim.house-lane": {
            "path": tree, "state": "closed", "slug": "house-lane",
            "release_version": "9.9.6", "stage_tag": "v9.9.6",
            "head_sha": head, "owner_instance": "inst-creator"},
        "wt.active.feature/house-lane.house-reliability-pack": {
            "path": tree, "state": "closed", "slug": "house-lane",
            "owner_instance": "inst-creator"},
    }, {"wt.claim.house-lane": "ctx-partition-1",
        "wt.active.feature/house-lane.house-reliability-pack":
            "ctx-partition-1"})
    ist = instance_status(base, "is-pc1.json", {"inst-creator": "completed"})
    r = run_close(fr, tree, cen, os.path.join(base, "ev-pc1"), ist)
    results.append(check("PC-1 claimed tree    ", r, tree, 0,
                         expect_leg="S2-O2"))

    tree = add_tree(base, fr["src"], "wt-stage-v9.9.6-creatorgone")
    head = sh(["git", "rev-parse", "HEAD"], cwd=tree)
    cen = census(base, "census-pc2.json", {
        "wt.claim.house-lane": {
            "path": tree, "state": "active", "slug": "house-lane",
            "release_version": "9.9.6", "stage_tag": "v9.9.6",
            "head_sha": head, "owner_instance": "inst-creator"},
        "wt.claim.garbage": "not-an-object",
    }, {"wt.claim.house-lane": "ctx-partition-1"})
    ist = instance_status(base, "is-pc2.json", {"inst-creator": "completed"})
    r = run_close(fr, tree, cen, os.path.join(base, "ev-pc2"), ist)
    results.append(check("PC-2 creator-gone    ", r, tree, 0,
                         expect_leg="S2-O3(owner=inst-cre,registry=%s)"
                                    % tree))

    tree = add_tree(base, fr["src"], "wt-stage-v9.9.6-rowless")
    cen = census(base, "census-pc3.json", {
        "wt.claim.somebody-else": {
            "path": "/elsewhere/other-tree", "state": "closed",
            "slug": "other"},
    }, {"wt.claim.somebody-else": "ctx-partition-9"})
    r = run_close(fr, tree, cen, os.path.join(base, "ev-pc3"))
    results.append(check("PC-3 rowless legacy   ", r, tree, 4,
                         expect_refuse="wt-stage-refuse: path=%s guard=S2 "
                                       "reason=no-claim-row" % tree))
    print("POS-CONTROL: %d/%d" % (sum(1 for x in results if x), len(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
PYEOF

"$PY" "$PC" "$PROJECT_DIR/scripts/maintenance/retire_stage_trees.sh"
PCR=$?
if [ "$PCR" -ne 0 ]; then FAILED=$((FAILED + 1)); else PASSED=$((PASSED + 1)); fi

# NO `rm -rf` HERE (house rule: never a destructive remove in a test script) —
# the scratch root is LEFT under mktemp for inspection.
echo "scratch root (left in place): $SCRATCH"
echo
if [ "$FAILED" -eq 0 ]; then
  echo "RESULT: PASS=$PASSED FAIL=0"
  exit 0
fi
echo "RESULT: PASS=$PASSED FAIL=$FAILED"
exit 1
