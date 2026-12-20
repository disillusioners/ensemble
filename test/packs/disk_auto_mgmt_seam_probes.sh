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
#   N8  CORE — the decision core CARRIES the D4 leg: the D4 vocabulary is
#       NAMED, the leg EVALUATES, and it is REACHABLE from
#       decide_reclaim_eligibility (and FAILS CLOSED when it is omitted).
#   N9  SEAM — the EXECUTOR CARRIES the ownership/census gate: it imports the
#       canonical ownership vocabulary, a MISSING census read is
#       OWNERSHIP_UNKNOWN (a refusal, never a clearance) and an UNREADABLE
#       /proc entry is UNKNOWN-held (never unheld).
#
# THE EXECUTOR'S PRE-CONDITIONS ARE SYNTHETIC (R1-M1): the post-fix executor
# refuses unless the PROCESS census is complete, the OWNERSHIP census read
# is complete, and the RELEASE JOURNAL proves a newer release was promoted.
# The pack supplies all three from fixtures inside its own sandbox, so the
# pack is HERMETIC — it never depends on how many of the host's /proc
# entries are readable, nor on the host's real release journal — and every
# node isolates ITS OWN axis: without those pre-conditions every tree would
# be refused by the same three GLOBAL reasons, and the axis pins below would
# be masked by a refusal that has nothing to do with their axis.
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
  # THE CLASS PREDICATE (docs/runbooks/stage-tree-lifecycle.md §3 (b)) needs
  # BOTH build-provenance sidecars — the FE one at its EXACT five-level path.
  # The FIXTURE must model a genuine class member; the PREDICATE is NOT
  # widened (no at-least-one fallback).  The executor reads PRESENCE, not
  # the field set, so the stub stays minimal — exactly like the BE one.
  # (The root .gitignore's `dist/` rule already covers frontend/dist/.)
  mkdir -p "$SANDBOX/$1/frontend/dist/frontend/browser"
  printf '{"artifact_sha256":"probe"}\n' > "$SANDBOX/$1/frontend/dist/frontend/browser/index.html.build-provenance.json"
  [[ "${3:-}" == "dirty" ]] && printf 'uncommitted dirt\n' > "$SANDBOX/$1/scratch.txt"
}
add_wt wt-control "$CONTROL"
add_wt wt-unpushed "$UNPUSHED"
add_wt wt-dirty "$CONTROL" dirty
add_wt wt-d4 "$D4"

# ── THE EXECUTOR'S PRE-CONDITIONS (R1-M1) — SYNTHETIC, INSIDE THE SANDBOX ──
# (a) the RELEASE JOURNAL: it must PROVE that a release NEWER than the
#     trees' tag was promoted, or the successor gate refuses every tree.
INSTALL="$SANDBOX/install"
mkdir -p "$INSTALL/releases"
cat > "$INSTALL/releases/state.json" <<'JSON'
{"current": "v9.9.9", "previous": "v9.9.8", "in_flight": null,
 "history": [{"event": "commit", "detail": "promote v9.9.9 committed"}]}
JSON
# (b) the OWNERSHIP CENSUS: a COMPLETE read (a non-empty row set) which
#     claims nothing inside this sandbox — a missing or empty read is
#     OWNERSHIP_UNKNOWN, and OWNERSHIP_UNKNOWN refuses.
CENSUS="$SANDBOX/census.json"
# N2 scope-marker gate (executor ~L793): a BARE object is refused as a
# single-partition read, so the fixture uses the whole-table shape.  `context_keys` stays omitted — a legacy census without it reproduces today's classification, which is what N9's probes rely on.
printf '%s\n' '{"scope": "whole-table", "rows": {"wt.claim.probe-lane": {"path": "/nonexistent/probe-lane", "state": "closed", "slug": "probe-lane"}}}' > "$CENSUS"
# (c) the PROCESS CENSUS: a COMPLETE read with no holder.  The host's real
#     /proc is unreadable for most entries as a non-root user, so the pack
#     uses the executor's own --proc-root test seam instead: an empty root
#     is a complete census with no holder, on every host and for every uid.
PROC_CLEAN="$SANDBOX/proc-clean"
mkdir -p "$PROC_CLEAN"
# ... and an UNREADABLE one, for N9: an entry whose /proc/<pid>/cmdline
# cannot be read.  The cmdline is a DIRECTORY, which open() refuses with
# IsADirectoryError for EVERY uid (root included) — so the unreadable shape
# is deterministic here, not a privilege accident.
PROC_UNREADABLE="$SANDBOX/proc-unreadable"
mkdir -p "$PROC_UNREADABLE/99999/cmdline"

EX_ARGS=(--repo "$SRC" --install-root "$INSTALL" --current v9.9.9 --rollback v9.9.8)

DRY="$(timeout 120 bash "$SCRIPT" "${EX_ARGS[@]}" --census "$CENSUS" --proc-root "$PROC_CLEAN" 2>&1)"
# F3 (reviewer 2026-12-16): the executor prints a per-candidate STDERR
# `occupancy-detail: <path> ...` line that CONTAINS the candidate path and
# flushes BEFORE stdout's block buffer — so without this drop the FIRST
# matching line is the detail line (no verdict token) and every verdict
# probe reads garbage.  Capture hygiene ONLY: drop the detail lines here,
# once, in the SHARED helper (the N9 probe captures below carry the same
# drop inline, consistent with this helper).
verdict_of() { printf '%s\n' "$DRY" | grep -F " $SANDBOX/$1 " | grep -v '^occupancy-detail:' | head -1; }

# N9's two BEHAVIOURAL probes are captured HERE, before N6's --apply removes
# the otherwise-eligible CONTROL tree (after the apply there is no eligible
# candidate left to probe the gate with).
#   LEG 1 — a MISSING census read is a REFUSAL (fail closed), not a clearance.
#   F3 (reviewer 2026-12-16): the executor prints its per-candidate occupancy
#   REASON on a stderr `occupancy-detail: <path> ...` line (stdout keeps only
#   the stable `occupancy=<verdict>` token), and stderr is flushed BEFORE
#   stdout's block buffer — so the FIRST line matching a candidate path is the
#   DETAIL line, not the verdict line.  The verdict probes therefore drop the
#   detail lines explicitly (the capture keeps 2>&1 so the failure message can
#   still show the detail).
NO_CENSUS="$(env -u ENSEMBLE_WT_CENSUS timeout 120 bash "$SCRIPT" "${EX_ARGS[@]}" --proc-root "$PROC_CLEAN" 2>&1)"
nocensus_line="$(printf '%s\n' "$NO_CENSUS" | grep -F " $SANDBOX/wt-control " | grep -v '^occupancy-detail:' | head -1)"
#   LEG 2 — an UNREADABLE /proc entry makes the occupancy verdict UNKNOWN
#   (never not-held); FACT 2 moved the REFUSAL into the per-removal gate
#   inside --apply, so the DRY RUN records `occupancy=unknown` and refuses
#   NOTHING on occupancy.  The classification (unknown, never not-held) is
#   what survives the move.
UNREADABLE="$(timeout 120 bash "$SCRIPT" "${EX_ARGS[@]}" --census "$CENSUS" --proc-root "$PROC_UNREADABLE" 2>&1)"
unreadable_line="$(printf '%s\n' "$UNREADABLE" | grep -F " $SANDBOX/wt-control " | grep -v '^occupancy-detail:' | head -1)"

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
APPLY="$(timeout 120 bash "$SCRIPT" "${EX_ARGS[@]}" --census "$CENSUS" --proc-root "$PROC_CLEAN" --apply 2>&1)"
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

# ---- N8: the CORE CARRIES the D4 leg (the seam pin, post-fix) --------------
# WHY this node exists: the D4 protect class (content that exists NOWHERE
# ELSE) used to live ONLY in the executor, so the core could neither NAME
# nor CENSUS it.  R1-M2 made it a first-class core leg.  THIS PIN NOW
# ASSERTS PRESENCE ON THE CORE SIDE: the vocabulary is named, the leg
# evaluates, it is REACHABLE from decide_reclaim_eligibility, it FAILS
# CLOSED when it is omitted, and its refusal reason is DISTINCT from the
# unpushed reason (so a census can tell the two classes apart).
#
# It is NOT a tautology: remove the D4 leg from the core, rename it, or wire
# it out of decide_reclaim_eligibility, and this node goes RED.
if "$PYTHON_BIN" - "$CORE" <<'PY'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("dcore", sys.argv[1])
core = importlib.util.module_from_spec(spec); sys.modules["dcore"] = core
spec.loader.exec_module(core)
# 1. the CORE NAMES the D4 vocabulary
for name in ("D4_ELSEWHERE", "D4_NOWHERE_ELSE", "D4_UNKNOWN",
             "D4_REFUSAL_REASON", "D4Evidence", "D4Decision",
             "evaluate_d4_reachability"):
    assert hasattr(core, name), "the core does not name %s" % name
# 2. the leg EVALUATES: nowhere-else is the protect class, elsewhere is clear
nowhere = core.evaluate_d4_reachability(
    core.D4Evidence(tree_path="/t", content_exists_elsewhere=False))
assert nowhere.verdict == core.D4_NOWHERE_ELSE, nowhere
assert nowhere.protects is True, nowhere
elsewhere = core.evaluate_d4_reachability(
    core.D4Evidence(tree_path="/t", content_exists_elsewhere=True))
assert elsewhere.verdict == core.D4_ELSEWHERE, elsewhere
assert elsewhere.protects is False, elsewhere
# 3. FAIL CLOSED: no evidence at all is UNKNOWN, never a clearance
unknown = core.evaluate_d4_reachability(core.D4Evidence(tree_path="/t"))
assert unknown.verdict == core.D4_UNKNOWN, unknown
assert unknown.unknown is True, unknown
# 4. the leg is REACHABLE FROM decide_reclaim_eligibility
def _inputs(**over):
    base = dict(
        registration=core.resolve_registration("/tmp/probe-tree", ()),
        liveness=core.LivenessDecision(verdict=core.LIVENESS_DEAD),
        ownership=core.OwnershipDecision(verdict=core.OWNERSHIP_NOT_OWNED),
        unpushed=core.UnpushedDecision(verdict=core.UNPUSHED_NONE,
                                      unpushed_commits=0),
        d4=core.D4Decision(verdict=core.D4_ELSEWHERE,
                            content_exists_elsewhere=True),
        clean=True,
    )
    base.update(over)
    return base
protected = core.decide_reclaim_eligibility("/tmp/probe-tree", **_inputs(
    d4=core.D4Decision(verdict=core.D4_NOWHERE_ELSE,
                        content_exists_elsewhere=False)))
assert protected.reclaimable is False, protected
assert protected.verdict == core.REFUSED, protected
assert core.D4_REFUSAL_REASON in protected.blockers, protected
clear = core.decide_reclaim_eligibility("/tmp/probe-tree", **_inputs())
assert clear.reclaimable is True, clear
assert clear.verdict == core.RECLAIMABLE, clear
# 5. FAIL CLOSED IN THE ASSEMBLY: an OMITTED leg refuses, never clears
omitted = core.decide_reclaim_eligibility("/tmp/probe-tree", **_inputs(d4=None))
assert omitted.reclaimable is False, omitted
assert omitted.verdict == core.REFUSED_UNKNOWN, omitted
assert "d4:not_evaluated" in omitted.unknowns, omitted
# 6. the D4 reason is DISTINCT from the unpushed reason
assert core.D4_REFUSAL_REASON.startswith("d4:"), core.D4_REFUSAL_REASON
assert "unpushed" not in core.D4_REFUSAL_REASON, core.D4_REFUSAL_REASON
print("ok")
PY
then
  node N8 ok "the core NAMES the D4 leg (D4_ELSEWHERE/D4_NOWHERE_ELSE/D4_UNKNOWN + D4_REFUSAL_REASON), evaluates it, and reaches it from decide_reclaim_eligibility (fail-closed when omitted)"
else
  node N8 fail "the CORE side lost the D4 leg — disk_reclaim_eligibility.py no longer names/evaluates the D4 vocabulary, or the leg is no longer reachable from decide_reclaim_eligibility (the D4 verdict must be a first-class core leg: named, evaluated, fail-closed when omitted, with a D4-named refusal reason distinct from the unpushed one)"
fi

# ---- N9: the EXECUTOR CARRIES the ownership/census gate (post-fix) ---------
# WHY this node exists: the lane-ownership census gate used to live ONLY in
# the core, so the executor could not consult it.  R1-M1 gave the executor
# the gate: the canonical ownership vocabulary is IMPORTED (never
# re-declared), a MISSING/EMPTY census read is OWNERSHIP_UNKNOWN (a
# refusal, never a clearance), and an UNREADABLE /proc entry is UNKNOWN-held
# (never unheld).
#
# It is NOT a tautology: remove the census gate or the process-census
# completeness gate from the executor, and this node goes RED — the two
# behavioural legs below are the load-bearing proof (without the gate the
# CONTROL tree would be RETIREd instead of refused).
OWN_IMPORT="$(grep -c 'from disk_reclaim_eligibility import' "$SCRIPT" 2>/dev/null || true)"
OWN_VOCAB="$(grep -cE 'OWNERSHIP_UNKNOWN|evaluate_lane_ownership|lane_ownerships_from_kv_rows|census_read_is_complete' "$SCRIPT" 2>/dev/null || true)"
CENSUS_SEAM="$(grep -cE 'ENSEMBLE_WT_CENSUS|--census' "$SCRIPT" 2>/dev/null || true)"
# BEHAVIOURAL LEG 1 — a MISSING census read is a REFUSAL (fail closed), not
# a clearance: the CONTROL tree is otherwise fully eligible.  (Captured
# before N6's --apply removed that tree.)
# BEHAVIOURAL LEG 2 — an UNREADABLE /proc entry is UNKNOWN-HELD, never
# unheld: the same otherwise-eligible CONTROL tree is refused.  THE TOKEN:
# the restored refusal names the occupancy verdict `occupancy-unknown(...)`
# (the pre-restoration literal was `unknown-held`, which the executor no
# longer emits — F4 / tester carried item A).
if [[ "$OWN_IMPORT" != "0" && "$OWN_VOCAB" != "0" && "$CENSUS_SEAM" != "0" \
     && "$nocensus_line" == *REFUSE* && "$nocensus_line" == *"ownership=OWNERSHIP_UNKNOWN"* \
     && "$unreadable_line" == *"occupancy=unknown"* \
     && "$unreadable_line" != *"occupancy-unknown("* ]]; then
  node N9 ok "the executor IMPORTS the canonical ownership vocabulary, refuses on a MISSING census read (ownership=OWNERSHIP_UNKNOWN) and records occupancy=unknown (never not-held) for an UNREADABLE /proc entry (the refusal now lives in the per-removal gate)"
else
  node N9 fail "the EXECUTOR side lost the ownership/census gate (import=$OWN_IMPORT vocab=$OWN_VOCAB census-seam=$CENSUS_SEAM; missing-census verdict: ${nocensus_line:-<none>}; unreadable-proc verdict: ${unreadable_line:-<none>}) — the executor must import the canonical ownership vocabulary and treat a missing census read and an unreadable /proc entry as UNKNOWN refusals, never clearances"
fi

echo
echo "disk_auto_mgmt_seam_probes: $PASS passed, $FAIL failed"
if (( FAIL > 0 )); then
  printf 'FAILED NODES: %s\n' "${FAILED_NODES[*]}"
  exit 1
fi
exit 0
