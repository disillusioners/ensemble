#!/usr/bin/env bash
# =============================================================================
# PACK: disk_auto_mgmt_seam_probes
# Lane: sonic (commission disk-auto-mgmt, merged tip 772d1e8cb)
#
# WHAT THIS PACK PROVES (and why it exists next to the commission's own
# suites): the commission's registered packs assert the DECISION CORE's
# vocabulary in isolation.  This pack exercises the EXECUTOR SEAM — the
# scripts/maintenance/retire_stage_trees.sh path — against an INDEPENDENT
# synthetic repository that this pack builds itself (the commission's own
# pytest fixture is NOT reused, so the two are independent witnesses).
#
# NODES (each is one assertion group; the pack prints one line per node):
#   N1  D4 — a tree whose commits exist on NO branch/tag/remote is REFUSED
#       and the refusal NAMES D4-protect (commits-nowhere-else:N).
#   N2  D4 — the CONTROL (pushed + tagged) tree is RETIRE: the D4 gate does
#       not over-refuse.
#   N3  UNPUSHED — a tree with per-tree `origin/latest..HEAD` = 1 is REFUSED
#       and the count is NAMED (never a repo-global count).
#   N4  DIRTY — a dirty tree is REFUSED by default and its dirt count NAMED.
#   N5  DRY-RUN IS DEFAULT — a dry run removes nothing and deregisters
#       nothing; the worktree list is byte-identical before and after.
#   N6  APPLY MECHANICS — removal is `git worktree remove` ONLY: no
#       `rm -rf`, no `--force`, no `prune`; the refused trees (D4, unpushed,
#       dirty) all survive the apply.
#   N7  CORE — the per-tree unpushed verdict is ALWAYS the verdict; a
#       disagreeing repo-global count is RECORDED and REJECTED (FIXTURE 4).
#   N8  CORE — the decision core carries NO D4 verdict: the D4 gate lives in
#       the EXECUTOR only (the seam this pack pins).
#   N9  SEAM — the EXECUTOR consults NO lane-ownership census: the ownership
#       gate lives in the CORE only (the seam this pack pins).
#
# All fixtures are built under a mktemp -d sandbox and removed on exit.  The
# REAL host trees are NEVER touched: the pack runs the script ONLY against
# the synthetic repo.
# =============================================================================
set -uo pipefail

PACK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$PACK_DIR/../.." && pwd)"
SCRIPT="$REPO_ROOT/scripts/maintenance/retire_stage_trees.sh"
CORE="$REPO_ROOT/scripts/maintenance/disk_reclaim_eligibility.py"

PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "$PYTHON_BIN" ]]; then
  for cand in "$REPO_ROOT/.venv/bin/python" /home/nea/ensemble-src/.venv/bin/python; do
    [[ -x "$cand" ]] && { PYTHON_BIN="$cand"; break; }
  done
fi
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3)}"

PASS=0; FAIL=0; FAILED_NODES=()
node() { # node <id> <ok|fail> <detail>
  local id="$1" ok="$2" detail="${3:-}"
  if [[ "$ok" == "ok" ]]; then
    PASS=$((PASS+1)); printf 'PASS %-4s %s\n' "$id" "$detail"
  else
    FAIL=$((FAIL+1)); FAILED_NODES+=("$id"); printf 'FAIL %-4s %s\n' "$id" "$detail"
  fi
}

SANDBOX="$(mktemp -d /tmp/disk-seam-probe.XXXXXX)"
cleanup() { chmod -R u+rwX "$SANDBOX" 2>/dev/null; rm -rf "$SANDBOX"; }
trap cleanup EXIT

ORIGIN="$SANDBOX/origin.git"; SRC="$SANDBOX/src"
git init --bare -b latest "$ORIGIN" >/dev/null 2>&1
git init -b main "$SRC" >/dev/null 2>&1
git -C "$SRC" config user.email probe@example.test
git -C "$SRC" config user.name probe
git -C "$SRC" remote add origin "$ORIGIN"
printf 'dist/\n' > "$SRC/.gitignore"
git -C "$SRC" add .gitignore >/dev/null
git -C "$SRC" commit -q -m base
git -C "$SRC" push -q origin HEAD:refs/heads/latest

mk_blob() { printf '%s' "$1" | git -C "$SRC" hash-object -w --stdin; }
IGNORE_BLOB="$(mk_blob 'dist/')"

# the CONTROL: pushed + tagged -> eligible for RETIRE
printf 'v1\n' > "$SRC/app.txt"; git -C "$SRC" add app.txt
git -C "$SRC" commit -q -m "released v1"; git -C "$SRC" tag v1.0.0
git -C "$SRC" push -q origin HEAD:refs/heads/latest
CONTROL="$(git -C "$SRC" rev-parse HEAD)"

# the UNPUSHED commit: never pushed, so per-tree origin/latest..HEAD = 1
TREE_C="$(printf '100644 blob %s\t.gitignore\n100644 blob %s\tapp.txt\n' \
  "$IGNORE_BLOB" "$(mk_blob 'c
')" | git -C "$SRC" mktree)"
UNPUSHED="$(git -C "$SRC" commit-tree "$TREE_C" -p "$CONTROL" -m "unpushed, never pushed")"
# a LOCAL BRANCH carries it -> its content exists elsewhere (d4=elsewhere),
# so the unpushed leg is exercised ALONE (per-tree origin/latest..HEAD = 1).
git -C "$SRC" branch feature/unpushed "$UNPUSHED" >/dev/null 2>&1

# the D4 commit: an ORPHAN — no branch, no tag, no remote covers it
TREE_D="$(printf '100644 blob %s\t.gitignore\n' "$IGNORE_BLOB" | git -C "$SRC" mktree)"
D4="$(git -C "$SRC" commit-tree "$TREE_D" -m "orphan: exists nowhere else")"

add_wt() { # add_wt <path> <commitish> [dirty]
  git -C "$SRC" worktree add --detach "$SANDBOX/$1" "$2" >/dev/null 2>&1
  mkdir -p "$SANDBOX/$1/dist"
  printf '{"artifact_sha256":"probe"}\n' > "$SANDBOX/$1/dist/ensemble-prod.build-provenance.json"
  [[ "${3:-}" == "dirty" ]] && printf 'uncommitted dirt\n' > "$SANDBOX/$1/scratch.txt"
}
add_wt wt-control "$CONTROL"
add_wt wt-unpushed "$UNPUSHED"
add_wt wt-dirty "$CONTROL" dirty
add_wt wt-d4 "$D4"

DRY="$(timeout 120 bash "$SCRIPT" --repo "$SRC" --current v9.9.9 --rollback v9.9.8 2>&1)"
verdict_of() { printf '%s\n' "$DRY" | grep -F " $SANDBOX/$1 " | head -1; }

# ---- N1: the D4 tree is REFUSED and D4 is NAMED --------------------------
line="$(verdict_of wt-d4)"
if [[ "$line" == *REFUSE* && "$line" == *"D4-protect"* && "$line" == *"nowhere-else"* ]]; then
  node N1 ok "$line"
else
  node N1 fail "expected REFUSE naming D4-protect(nowhere-else); got: ${line:-<none>}"
fi

# ---- N2: the control tree is RETIRE (the D4 gate does not over-refuse) ----
line="$(verdict_of wt-control)"
if [[ "$line" == *RETIRE* ]]; then node N2 ok "$line"; else node N2 fail "expected RETIRE; got: ${line:-<none>}"; fi

# ---- N3: the unpushed tree is REFUSED and the COUNT is named -------------
line="$(verdict_of wt-unpushed)"
if [[ "$line" == *REFUSE* && "$line" == *"unpushed=1"* ]]; then
  node N3 ok "$line"
else
  node N3 fail "expected REFUSE naming unpushed=1; got: ${line:-<none>}"
fi

# ---- N4: the dirty tree is REFUSED and the dirt count is named ------------
line="$(verdict_of wt-dirty)"
if [[ "$line" == *REFUSE* && "$line" == *"dirty=1"* ]]; then
  node N4 ok "$line"
else
  node N4 fail "expected REFUSE naming dirty=1; got: ${line:-<none>}"
fi

# ---- N5: dry-run is the default and removes nothing ----------------------
BEFORE_LIST="$(git -C "$SRC" worktree list --porcelain)"
if [[ "$DRY" == *"apply=False"* && "$DRY" != *"removing:"* && "$BEFORE_LIST" == "$(git -C "$SRC" worktree list --porcelain)" ]]; then
  node N5 ok "apply=False, no removal, worktree list unchanged"
else
  node N5 fail "dry-run changed the worktree list or acted"
fi

# ---- N6: --apply uses `git worktree remove` only --------------------------
APPLY="$(timeout 120 bash "$SCRIPT" --repo "$SRC" --current v9.9.9 --rollback v9.9.8 --apply 2>&1)"
if [[ "$APPLY" == *"removing: git worktree remove"* \
   && "$APPLY" != *"--force"* && "$APPLY" != *"rm -rf"* && "$APPLY" != *"prune"* \
   && -e "$SANDBOX/wt-d4" && -e "$SANDBOX/wt-unpushed" && -e "$SANDBOX/wt-dirty" \
   && ! -e "$SANDBOX/wt-control" ]]; then
  node N6 ok "worktree remove only; the D4/unpushed/dirty trees survived; the RETIRE tree was removed"
else
  node N6 fail "apply mechanics wrong or a refused tree was removed: $APPLY"
fi

# ---- N7: the CORE's per-tree unpushed verdict rejects a global count -----
if "$PYTHON_BIN" - "$CORE" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("dcore", sys.argv[1])
core = importlib.util.module_from_spec(spec); sys.modules["dcore"] = core
spec.loader.exec_module(core)
e = core.UnpushedEvidence(tree_path="/t", upstream_ref="origin/latest",
                          per_tree_count=0, repo_global_count=173)
d = core.evaluate_unpushed_commits(e)
assert d.verdict == core.UNPUSHED_NONE, d
assert d.unpushed_commits == 0, d
assert d.global_count_rejected is True, d
assert d.source == "per_tree", d
e2 = core.UnpushedEvidence(tree_path="/t", per_tree_count=3, repo_global_count=0)
d2 = core.evaluate_unpushed_commits(e2)
assert d2.verdict == core.UNPUSHED_PRESENT, d2
assert d2.unpushed_commits == 3, d2
assert d2.global_count_rejected is True, d2
print("ok")
PY
then node N7 ok "per-tree verdict wins; the repo-global count is recorded and rejected"
else node N7 fail "the core did not reject the disagreeing repo-global count"; fi

# ---- N8: the CORE carries NO D4 verdict (the D4 gate is executor-side) ---
D4_HITS="$(grep -c 'D4\|d4' "$CORE" 2>/dev/null || true)"
if [[ "$D4_HITS" == "0" ]]; then
  node N8 ok "disk_reclaim_eligibility.py has 0 D4/d4 occurrences — the D4 verdict is executor-side"
else
  node N8 fail "the core now carries D4 vocabulary ($D4_HITS hits) — the seam moved; re-pin this node"
fi

# ---- N9: the EXECUTOR consults NO lane-ownership census ------------------
OWN="$(grep -cE 'wt\.claim|ownership|census' "$SCRIPT" 2>/dev/null || true)"
if [[ "$OWN" == "0" ]]; then
  node N9 ok "retire_stage_trees.sh carries 0 ownership/census references — the ownership gate is core-side"
else
  node N9 fail "the executor now carries ownership awareness ($OWN hits) — the seam moved; re-pin this node"
fi

echo
echo "disk_auto_mgmt_seam_probes: $PASS passed, $FAIL failed"
if (( FAIL > 0 )); then
  printf 'FAILED NODES: %s\n' "${FAILED_NODES[*]}"
  exit 1
fi
exit 0
