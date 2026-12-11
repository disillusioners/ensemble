#!/usr/bin/env bash
# SELF-RETIRING release-stage-tree retire path (Emperor ruling: the class is
# RELEASED FROM G3 — a superseded stage tree is retired BY RULE, not by
# per-event human ruling).
#
# KEEP SET (by ROLE, not by name) — THREE roles:
#   - the CURRENT release's tree        (current-release)
#   - the ROLLBACK TARGET's tree        (rollback-target)
#   - the STAGED, NOT-YET-PROMOTED release's tree (staged-release)
#   current/rollback auto-detect from the install root (`current` symlink +
#   releases/state.json `previous`); overridable via --current / --rollback.
#   The staged role is established by an explicit --staged <tag> flag OR
#   auto-detected from releases/state.json when the release journal records a
#   staged-but-not-promoted release (a `staged` event with no later
#   successful `commit` naming the same tag).  A caller which KNOWS the
#   staged tag MUST pass --staged: the KV claim row (`wt.claim.*` with
#   `state: staged` and `stage_tag`) is the authority the ceremony lane
#   writes, and the executor never guesses it.  NO staged release being
#   established is NOT permission to retire — see the successor rule.
#
# SUCCESSOR-PROMOTED REQUIREMENT (fail closed):
#   "Superseded" is PROVEN, never inferred from "not current / not rollback".
#   A tree may be retired only when (a) its tag is neither current,
#   rollback-target nor staged, AND (b) the release journal shows a
#   SUCCESSFUL promote of a release NEWER than the tree's tag.  Absence of
#   that evidence is a named REFUSAL (successor-unproven(...)), never a
#   retirement.
#
# THE CLASS (content-defined, never name-defined — runbook §3): a candidate
#   is a tree that carries BOTH build-provenance sidecars
#   (`dist/ensemble-prod.build-provenance.json` AND
#   `frontend/dist/frontend/browser/index.html.build-provenance.json`) AND
#   is DETACHED at a release tag.  The code was WIDER than the runbook
#   (at-least-one sidecar; detachment not required) — narrowing it is the
#   conservative direction (a narrower class => fewer removals).  The two
#   decision points (DP-1, DP-2) are stated at the check site.
#
# KEEP-RULE CROSS-CHECK (the staged pin vs the release directory):
#   the `staged-release` keep role is granted ONLY IF the staged release's
#   own directory still exists (`<install_root>/releases/<tag>`).  When that
#   directory is ABSENT the tag does NOT get the keep role: it is recorded
#   with the label `staged-release-void` and the reason token
#   `staged-release-dir-absent`, and the tree falls through to the NORMAL
#   ladder (the ladder's verdict stands; the token is a RECORD, not an axis
#   failure).  An UNKNOWN/unreadable install root never drops a keep role.
#
# ABSOLUTE EXCEPTIONS — hard refusals, never overridable by a flag:
#   (a) D4 PROTECT: the tree's HEAD commit is reachable from NO local branch,
#       NO tag, and NO remote-tracking ref — its content exists NOWHERE ELSE.
#   (b) UNPUSHED: `git rev-list --count origin/latest..HEAD` > 0 (PER-TREE
#       truth — never a repo-global count; every tree shares one object store).
#
# OWNERSHIP CENSUS GATE (canonical vocabulary IMPORTED from
# scripts/maintenance/disk_reclaim_eligibility.py — never re-declared):
#   an ownership verdict of OWNED_BY_LIVE_LANE or OWNERSHIP_UNKNOWN REFUSES;
#   OWNED_BY_DEAD_LANE / NOT_OWNED / NOT_APPLICABLE are permissive.  The
#   census rows come from --census <file> (or $ENSEMBLE_WT_CENSUS), a JSON
#   object of `wt.active.*` / `wt.claim.*` KV rows.  A MISSING, UNREADABLE or
#   EMPTY census is an INCOMPLETE read — which is OWNERSHIP_UNKNOWN and a
#   REFUSAL (an empty census read is not proof that nothing is claimed).
#
# PROCESS CENSUS COMPLETENESS (fail closed):
#   an UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD — never unheld (a process
#   you cannot inspect may be holding the tree).  The scan is gated on
#   completeness: entries present vs entries inspectable; a PARTIAL census
#   refuses every non-keep tree, exactly as the decision core refuses on a
#   partial ProcessTable.  --proc-root exists ONLY as a test seam.
#
# PER-TREE VERIFICATION, all axes recorded per candidate:
#   clean/dirty  (git status --porcelain)   — dirty is REPORTED and REFUSED
#               by default (dirt may be the only copy of someone's work)
#   pushed/unpushed (per-tree count, named in the refusal)
#   held/unheld  (live process cwd under the path; own pid excluded; cwd leg
#               only — the exe leg is unreliable for venv interpreters)
#   D4           (content exists elsewhere: reachable from branch/tag/remote)
#   ownership    (lane-ownership census verdict)
#   successor    (a later release proven promoted)
#
# TAG-LINEAGE (POK disk-03) STANDS: reachable-from-a-tag IS exists-elsewhere,
# so a superseded tree may be retired even if UNMERGED — the rule never
# refuses on "unmerged into latest" alone.
#
# MECHANICS: enumeration is `git worktree list --porcelain` (EXACT registered
# paths).  Removal is `git worktree remove <path>` ONLY — never `rm -rf`,
# never bare, NEVER `git worktree prune`.  No `--force`.  Immediately before
# any removal the FULL decision is re-computed fresh (roles, journal, both
# censuses, all axes) and only a still-RETIRE tree is acted on.
#
# SELF-RETIRING: the whole-class pass is non-interactive and drivable by an
# event.  DEFAULT IS DRY-RUN; --apply makes it act.  --ceremony-closed is
# accepted as a legacy no-op — it is NOT required to act; the pre-ceremony
# protection is the staged-release ROLE plus the successor-promoted proof,
# not a handshake flag.
#
# EVENT THAT SHOULD CALL IT: a successful promote that supersedes a tree.
# Resolve the outcome with promote_outcome.py (TERMINAL event — Fixture 7)
# and on terminal `commit` run:
#     scripts/maintenance/retire_stage_trees.sh --apply --staged <next-tag> \
#         --census <wt-claim-census.json>
#
# Usage:
#   retire_stage_trees.sh [--repo PATH] [--install-root PATH]
#                         [--current TAG] [--rollback TAG]
#                         [--staged TAG]... [--census FILE]
#                         [--proc-root PATH (TEST SEAM ONLY)]
#                         [--apply] [--json] [--ceremony-closed]
set -euo pipefail

REPO="${ENSEMBLE_REPO:-/home/nea/ensemble-src}"
INSTALL_ROOT="${ENSEMBLE_INSTALL_ROOT:-/home/nea/agents-ensemble}"
CURRENT=""
ROLLBACK=""
STAGED=""
CENSUS="${ENSEMBLE_WT_CENSUS:-}"
PROC_ROOT="/proc"
APPLY=0
JSON=0
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="$2"; shift 2 ;;
    --install-root) INSTALL_ROOT="$2"; shift 2 ;;
    --current) CURRENT="$2"; shift 2 ;;
    --rollback) ROLLBACK="$2"; shift 2 ;;
    --staged) STAGED="${STAGED:+${STAGED},}$2"; shift 2 ;;
    --census) CENSUS="$2"; shift 2 ;;
    --proc-root) PROC_ROOT="$2"; shift 2 ;;   # TEST SEAM ONLY — never in prod
    --apply) APPLY=1; shift ;;
    --json) JSON=1; shift ;;
    --ceremony-closed) shift ;;   # legacy no-op — NOT required to act
    --help|-h) sed -n '1,106p' "$0"; exit 0 ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CURRENT" ]]; then
  if [[ -L "$INSTALL_ROOT/current" ]]; then
    CURRENT="$(basename "$(readlink -f "$INSTALL_ROOT/current")")"
  elif [[ -f "$INSTALL_ROOT/releases/state.json" ]]; then
    CURRENT="$(python3 -c "import json;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('current',''))")"
  fi
fi
if [[ -z "$ROLLBACK" && -f "$INSTALL_ROOT/releases/state.json" ]]; then
  ROLLBACK="$(python3 -c "import json;print(json.load(open('$INSTALL_ROOT/releases/state.json')).get('previous',''))")"
fi

python3 - "$REPO" "$CURRENT" "$ROLLBACK" "$STAGED" "$APPLY" "$JSON" \
          "$INSTALL_ROOT" "$CENSUS" "$PROC_ROOT" "$SCRIPT_DIR" <<'PYEOF'
import json, os, re, subprocess, sys

repo, current, rollback = sys.argv[1], sys.argv[2].strip(), sys.argv[3].strip()
cli_staged = [t.strip() for t in sys.argv[4].split(",") if t.strip()]
apply_mode, json_mode = sys.argv[5] == "1", sys.argv[6] == "1"
install_root, census_arg, proc_root, script_dir = (
    sys.argv[7], sys.argv[8].strip(), sys.argv[9].strip() or "/proc", sys.argv[10])
#: THE CLASS PREDICATE's sidecar legs (docs/runbooks/stage-tree-lifecycle.md
#: §3 (b)) — BOTH build-provenance sidecars, at their EXACT depths.  The FE
#: sidecar is FIVE levels deep: a shallow sweep misses it.
SIDECAR_BE = ("dist", "ensemble-prod.build-provenance.json")
SIDECAR_FE = ("frontend", "dist", "frontend", "browser",
              "index.html.build-provenance.json")
SIDECARS = (SIDECAR_BE, SIDECAR_FE)


def git(*args, cwd=None, check=True):
    cmd = ["git"] + (["-C", cwd] if cwd else ["-C", repo]) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"{cmd} failed: {r.stderr.strip()}")
    return r.stdout.strip()


# ── THE OWNERSHIP VOCABULARY IS IMPORTED, NEVER RE-DECLARED ─────────────────
# scripts/maintenance/disk_reclaim_eligibility.py is the canonical source of
# the ownership verdicts (OWNED_BY_LIVE_LANE / OWNED_BY_DEAD_LANE /
# OWNERSHIP_UNKNOWN / NOT_OWNED / NOT_APPLICABLE) and of the census readers.
# A specification authored in two places is a specification that drifts, so
# the executor imports.  A FAILED import is a FAIL-CLOSED event: nothing may
# be permissive, every non-keep tree is refused, and --apply removes nothing.
VOCAB_OK, VOCAB_ERR = True, None
try:
    sys.path.insert(0, script_dir)
    from disk_reclaim_eligibility import (  # noqa: PLC0415 - canonical vocabulary
        OWNERSHIP_LIVE_LANE,
        OWNERSHIP_UNKNOWN,
        census_read_is_complete,
        evaluate_lane_ownership,
        lane_ownerships_from_kv_rows,
        path_is_within,
        read_process_table,
    )
except Exception as exc:  # fail closed — refuse, never guess
    VOCAB_OK, VOCAB_ERR = False, f"{type(exc).__name__}: {exc}"

#: refusing ownership verdicts (only built when the vocabulary imported).
#: DEAD_LANE / NOT_OWNED / NOT_APPLICABLE are permissive BY THE CORE's own
#: definitions; the executor adds no verdict of its own.
REFUSING_OWNERSHIP = {OWNERSHIP_LIVE_LANE, OWNERSHIP_UNKNOWN} if VOCAB_OK else set()


# ── RELEASE JOURNAL — the promotion/staging authority ───────────────────────
def load_release_state(root):
    """Read the install root's release state, or name why it is absent."""
    path = os.path.join(root, "releases", "state.json")
    if not os.path.isfile(path):
        return None, f"no-release-journal:{path}"
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:
        return None, f"unreadable-release-journal:{type(exc).__name__}:{exc}"


_VTAG = r"v[0-9A-Za-z][0-9A-Za-z._+-]*"
_STAGED_RE = re.compile(rf"release\s+({_VTAG})\s+staged\b")
_PROMOTED_RES = (
    re.compile(rf"promote\s+({_VTAG})\s+committed\b"),
    re.compile(rf"release\s+({_VTAG})\s+promoted\b"),
)
#: terminal SUCCESS event names only — a rollback/abort/fail never proves a
#: promotion (subset of promote_outcome.py's TERMINAL_EVENT_NAMES minus the
#: failure names; the conjunction with the detail regex keeps it safe).
_SUCCESS_EVENT_NAMES = frozenset({
    "commit", "committed", "promote", "promoted", "success", "succeeded",
    "completed", "complete", "done", "finished", "finish",
})


def parse_journal(state):
    """Walk the journal IN ORDER.

    Returns (staged_tags, promoted_tags): a `staged` event adds its tag to
    the staged set; a SUCCESSFUL promote event names a tag, records it as
    promoted, and REMOVES it from the staged set (a staged release that was
    successfully promoted is no longer staged — it is current).  A rollback,
    abort or failure event proves nothing and is ignored.
    """
    staged_seen, promoted = [], []
    if not isinstance(state, dict):
        return staged_seen, promoted
    history = state.get("history")
    if not isinstance(history, list):
        return staged_seen, promoted
    for ev in history:
        if not isinstance(ev, dict):
            continue
        name = str(ev.get("event", "")).strip().lower()
        detail = str(ev.get("detail", ""))
        if name == "staged":
            m = _STAGED_RE.search(detail)
            if m:
                staged_seen.append(m.group(1))
            continue
        if name in _SUCCESS_EVENT_NAMES:
            for rx in _PROMOTED_RES:
                m = rx.search(detail)
                if m:
                    tag = m.group(1)
                    promoted.append(tag)
                    if tag in staged_seen:
                        staged_seen.remove(tag)
                    break
    return staged_seen, promoted


def parse_version(tag):
    """Dotted-numeric version tuple, or None when the tag is incomparable."""
    if not tag or not tag.startswith("v"):
        return None
    core = tag[1:].split("-", 1)[0].split("+", 1)[0]
    parts = core.split(".")
    if not parts or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)


def version_newer(a, b):
    """True when version(a) > version(b); None when incomparable (fail closed)."""
    va, vb = parse_version(a), parse_version(b)
    if va is None or vb is None:
        return None
    n = max(len(va), len(vb))
    va, vb = va + (0,) * (n - len(va)), vb + (0,) * (n - len(vb))
    return va > vb


def successor_gate(tag, state_present, promoted):
    """THE SUCCESSOR-PROMOTED PROOF.

    A tree may be retired only when the journal PROVES a successful promote
    of a release NEWER than the tree's tag.  Returns (proven, refusal_reason).
    """
    if not state_present:
        return False, "successor-unproven(no-release-journal)"
    if parse_version(tag) is None:
        return False, f"successor-unproven(tag-not-version-comparable:{tag or 'untagged'})"
    newer = [p for p in promoted if version_newer(p, tag)]
    if newer:
        return True, None
    if not promoted:
        return False, "successor-unproven(no-successful-promotion-in-journal)"
    return False, f"successor-unproven(no-promoted-release-newer-than:{tag or 'untagged'})"


def read_census(census_path):
    """Load the `wt.active.*` / `wt.claim.*` census rows (JSON object)."""
    if not census_path:
        return None, "no-census-source"
    try:
        with open(census_path, encoding="utf-8") as fh:
            loaded = json.load(fh)
    except Exception as exc:
        return None, f"census-unreadable:{type(exc).__name__}"
    if not isinstance(loaded, dict):
        return None, "census-not-a-json-object"
    return loaded, None


def scan_proc(root, exclude):
    """ONE process-census scan per decision pass (the core's reader)."""
    if not VOCAB_OK:
        return None, None, "proc-census-unavailable(ownership-vocabulary-import-failed)"
    try:
        entries = [e for e in os.listdir(root) if e.isdigit()]
    except OSError as exc:
        return None, None, f"proc-census-unreadable:{type(exc).__name__}"
    present = len(entries) - sum(1 for e in entries if int(e) in exclude)
    table = read_process_table(root, exclude_pids=exclude)
    err = None
    return table, present, err


class Ctx:
    """One decision pass's inputs: roles, journal, both censuses."""

    def __init__(self):
        state, state_err = load_release_state(install_root)
        self.state, self.state_err = state, state_err
        self.staged_journal, self.promoted = parse_journal(state)
        self.staged_set = set(self.staged_journal) | set(cli_staged)
        if cli_staged and self.staged_journal:
            self.staged_source = "cli+journal"
        elif cli_staged:
            self.staged_source = "cli"
        elif self.staged_journal:
            self.staged_source = "journal"
        else:
            self.staged_source = "none"
        self.census_rows, self.census_err = read_census(census_arg)
        if VOCAB_OK and self.census_rows is not None:
            self.ownerships = lane_ownerships_from_kv_rows(self.census_rows)
            self.census_complete = census_read_is_complete(self.census_rows)
        else:
            self.ownerships, self.census_complete = (), False
        exclude = {os.getpid()}
        self.proc_table, self.proc_present, self.proc_err = scan_proc(proc_root, exclude)
        if self.proc_table is not None:
            self.proc_complete = self.proc_table.complete
            self.proc_inspected = len(self.proc_table.rows)
            self.proc_unreadable = sorted(
                set(self.proc_table.unreadable_cwd_pids)
                | set(self.proc_table.unreadable_cmdline_pids))
        else:
            self.proc_complete, self.proc_inspected, self.proc_unreadable = False, 0, []

    def held_pids(self, real_path):
        """Live pids whose cwd is under the tree; None when unknowable.

        An UNREADABLE /proc/<pid>/cwd is UNKNOWN-HELD, never unheld — it is
        carried by the completeness gate (partial ⇒ refuse) and named via the
        unreadable count; a process you cannot inspect may hold the tree.
        """
        if self.proc_table is None:
            return None
        out = []
        for row in self.proc_table.rows:
            if row.cwd and path_is_within(os.path.realpath(row.cwd), real_path):
                out.append(row.pid)
        return sorted(out)

    def proc_reason(self):
        """The named refusal for an incomplete / unavailable proc census."""
        if self.proc_err:
            return self.proc_err
        unread = len(self.proc_unreadable)
        return (f"proc-census-partial(inspected={self.proc_inspected}"
                f"/of={self.proc_present},unreadable={unread})+unknown-held")

    def ownership_reason(self, path):
        """Named refusal for the ownership gate, or None when permissive."""
        if not VOCAB_OK:
            return f"ownership=unavailable(vocabulary-import-failed:{VOCAB_ERR})"
        decision = evaluate_lane_ownership(
            path, self.ownerships, census_complete=self.census_complete)
        if decision.verdict in REFUSING_OWNERSHIP:
            return f"ownership={decision.verdict}({decision.reason})"
        return None

    def staged_release_dir(self, tag):
        """THE KEEP-RULE CROSS-CHECK's read of the staged release's directory.

        Returns (present, known):
          present — `<install_root>/releases/<tag>` EXISTS (the staged
                    release is still on disk);
          known   — the install root's `releases/` directory could be READ,
                    so an absent directory means EVICTED, not unknown.

        An UNKNOWN or UNREADABLE install root NEVER drops a keep role: the
        safe direction is to KEEP.
        """
        releases_root = os.path.join(install_root, "releases")
        if not os.path.isdir(releases_root):
            return False, False  # unknown install root -> keep
        try:
            os.listdir(releases_root)
        except OSError:
            return False, False  # unreadable install root -> keep
        return os.path.isdir(os.path.join(releases_root, tag)), True


def evaluate_tree(block, ctx):
    """All axes for ONE candidate, against ONE decision pass's inputs."""
    path = block.get("path", "")
    if not path:
        return None
    if os.path.realpath(path) == os.path.realpath(repo):
        return None  # canonical checkout is never a candidate
    # ── THE CLASS PREDICATE (docs/runbooks/stage-tree-lifecycle.md §3) ──────
    # A release stage tree is CONTENT-DEFINED, never name-defined:
    #   (b) it carries BOTH build-provenance sidecars, AND
    #   (a) it is DETACHED at a release tag.
    # The code was WIDER than the runbook; narrowing it is the conservative
    # direction (a narrower class => fewer removals).
    #
    # ── DECISION POINT DP-1 — THE SIDECAR LEG (b) ─────────────────────────
    # QUESTION: does class membership require BOTH sidecars (the runbook's
    #   predicate) or AT LEAST ONE (what this code used to accept)?
    # DEFAULT KEPT (what THIS code applies): BOTH — the BE sidecar AND the
    #   FE sidecar at its exact five-level path.  A tree carrying only one
    #   of them is NOT a class member: it returns None, exactly as a tree
    #   with no sidecar at all does today.
    # REJECTED ALTERNATIVE: at-least-one sidecar.
    # WHAT THE REJECTED ALTERNATIVE WOULD ADMIT: the FE-only trees
    #   `ensemble-src-wt-stage-v0.32.43` and `ensemble-src-wt-stage-v0.32.44`
    #   — trees that carry NO backend provenance at all.
    # RULING: the Emperor/leader's.  This code states the default it applies
    #   and that the predicate was NOT widened.
    for _sidecar_rel in SIDECARS:
        if not os.path.isfile(os.path.join(path, *_sidecar_rel)):
            return None  # a missing sidecar -> not in the class
    #
    # ── DECISION POINT DP-2 — THE DETACHMENT LEG (a) ──────────────────────
    # QUESTION: does class membership require the tree to be DETACHED at a
    #   release tag (the runbook's predicate), or is a tree sitting ON A
    #   BRANCH at that tag good enough?  (`git describe --tags --exact-match`
    #   matches BOTH — that was the wider behaviour.)
    # DEFAULT KEPT (what THIS code applies): DETACHED — the porcelain block's
    #   own `detached` flag.  A branch-attached tree is NOT a class member.
    # REJECTED ALTERNATIVE: branch-attached-at-the-tag counts as the class.
    # WHAT THE REJECTED ALTERNATIVE WOULD ADMIT: `ensemble-src-wt-stage-v0.32.16`
    #   — the IN-FLIGHT release's own stage tree (HEAD ->
    #   refs/heads/release/v0.32.16), which must NOT be closed before its
    #   own promote.
    # RULING: the Emperor/leader's.  This code states the default it applies
    #   and that the predicate was NOT widened.
    if not block.get("detached"):
        return None  # branch-attached -> not in the class
    try:
        tag = git("describe", "--tags", "--exact-match", cwd=path, check=False) or ""
    except Exception:
        tag = ""
    head = block.get("head", "") or git("rev-parse", "HEAD", cwd=path, check=False)
    real = os.path.realpath(path).rstrip("/")
    # AXIS 1: clean/dirty
    dirty = len(git("status", "--porcelain", cwd=path).splitlines())
    # AXIS 2: pushed/unpushed — PER-TREE, never repo-global
    if subprocess.run(["git", "-C", path, "rev-parse", "--verify",
                       "refs/remotes/origin/latest"],
                      capture_output=True).returncode != 0:
        unpushed = None
    else:
        unpushed = int(git("rev-list", "--count", "origin/latest..HEAD", cwd=path))
    # AXIS 3: held/unheld (+ census completeness)
    held = ctx.held_pids(real)
    # AXIS 4: D4 — content exists elsewhere?
    d4_count = int(git("rev-list", "--count", head,
                       "--not", "--branches", "--tags", "--remotes", cwd=path))
    d4_elsewhere = d4_count == 0

    # ---- role (THREE keep roles) -------------------------------------------
    role = None
    staged_void = False
    if current and tag and tag == current:
        role = "current-release"
    elif rollback and tag and tag == rollback:
        role = "rollback-target"
    elif tag and tag in ctx.staged_set:
        # ── (D) THE KEEP-RULE CROSS-CHECK — the staged pin vs the release dir
        # QUESTION: may a `staged` journal row pin a stage tree FOREVER once
        #   the staged release's OWN directory is gone?
        # DEFAULT KEPT (what THIS code applies): the `staged-release` keep
        #   role is granted ONLY IF `<install_root>/releases/<tag>` still
        #   EXISTS.  When that directory is ABSENT the tag does NOT get the
        #   keep role: it is recorded with the DISTINCT label
        #   `staged-release-void` and the reason token
        #   `staged-release-dir-absent`, and the tree FALLS THROUGH to the
        #   normal ladder — the ladder's own verdict stands (the token is a
        #   RECORD of the voided pin, never an axis failure of its own).
        #   An UNKNOWN/unreadable install root NEVER drops a keep role: the
        #   safe direction is to keep.
        # CONTEXT: retention_evict (scripts/upgrade/lib.sh) removes a
        #   release directory but leaves the journal's `staged` row, so the
        #   keep rule kept reading it as "staged, not promoted" and pinned
        #   the stage trees of v0.32.51 / v0.32.52 / v03247 forever
        #   (4,896,174,080 B).
        # REJECTED ALTERNATIVE: clearing/annotating the `staged` row on
        #   eviction — that row's format is FROZEN and greppable by lib.sh's
        #   `_retention_staged_line`, so a WRITE-side repair reaches only
        #   FUTURE rows: the historical `staged` rows are already written in
        #   that frozen format and the keep rule has already consumed them.
        #   The live journal carries NINE `retention_evict` rows
        #   (2026-12-10T17:51:07Z through 2026-12-11T11:11:30Z, incl.
        #   v0.32.51 and v0.32.52) — the eviction path is NOT inert, and
        #   those rows did not un-pin the historical trees.  The READ-side
        #   cross-check is what repairs the historical pins.
        # RULING: the Emperor/leader's; this code states the default it
        #   applies and that the keep rule was NOT widened.
        _present, _known = ctx.staged_release_dir(tag)
        if _present or not _known:
            role = "staged-release"
        else:
            role = "staged-release-void"
            staged_void = True

    reasons = []
    if role and not staged_void:
        verdict = "KEEP"
        reasons.append(role)
    else:
        # (a) D4 / (b) unpushed — ABSOLUTE, unchanged
        if not d4_elsewhere:
            reasons.append(f"D4-protect(commits-nowhere-else:{d4_count})")
        if unpushed is None:
            reasons.append("unpushed=unknown(cannot-verify-origin/latest)")
        elif unpushed > 0:
            reasons.append(f"unpushed={unpushed}")
        if dirty > 0:
            reasons.append(f"dirty={dirty}")
        # held: unknown when the census is unavailable; holders named when seen
        if held is None:
            reasons.append("held=unknown(proc-census-unavailable)")
        elif held:
            reasons.append("held=pids:" + ",".join(map(str, held)))
        if not ctx.proc_complete:
            reasons.append(ctx.proc_reason())  # partial census ==> unknown-held
        # ownership census gate
        own_reason = ctx.ownership_reason(path)
        if own_reason:
            reasons.append(own_reason)
        # successor-promoted proof
        proven, unproven = successor_gate(tag, ctx.state is not None, ctx.promoted)
        if not proven:
            reasons.append(unproven)
        verdict = "REFUSE" if reasons else "RETIRE"
        if staged_void:
            # THE VOIDED PIN IS RECORDED, never an axis failure: the verdict
            # above is the NORMAL LADDER's alone — this token never converts
            # a ladder-RETIRE into a refusal, and it never removes anything
            # by itself.
            reasons.insert(0, "staged-release-dir-absent")

    ownership_display = "n/a"
    if not VOCAB_OK:
        ownership_display = "unavailable"
    else:
        decision = evaluate_lane_ownership(
            path, ctx.ownerships, census_complete=ctx.census_complete)
        ownership_display = decision.verdict

    return {
        "path": path, "tag": tag or None, "head": head[:12],
        "detached": bool(block.get("detached")), "locked": bool(block.get("locked")),
        "dirty": dirty, "unpushed": unpushed, "held_pids": held if held else [],
        "held_unknown": held is None or not ctx.proc_complete,
        "d4_elsewhere": d4_elsewhere, "d4_uncovered": d4_count,
        "ownership": ownership_display,
        "verdict": verdict, "reasons": reasons, "role": role,
    }


def enumerate_blocks():
    blocks, cur = [], {}
    for line in subprocess.check_output(
        ["git", "-C", repo, "worktree", "list", "--porcelain"], text=True
    ).splitlines():
        if line.strip() == "":
            if cur:
                blocks.append(cur); cur = {}
            continue
        if line.startswith("worktree "):
            cur["path"] = line[len("worktree "):].strip()
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):].strip()
        elif line == "detached":
            cur["detached"] = True
        elif line.startswith("branch "):
            cur["branch"] = line[len("branch "):].strip()
        elif line.startswith("locked"):
            cur["locked"] = True
    if cur:
        blocks.append(cur)
    return blocks


def full_pass():
    ctx = Ctx()
    candidates = []
    for b in enumerate_blocks():
        c = evaluate_tree(b, ctx)
        if c:
            candidates.append(c)
    return ctx, candidates


ctx, candidates = full_pass()
keep = [c for c in candidates if c["verdict"] == "KEEP"]
refuse = [c for c in candidates if c["verdict"] == "REFUSE"]
retire = [c for c in candidates if c["verdict"] == "RETIRE"]


def fmt(c):
    held_disp = ("unknown" if c["held_unknown"] else
                 ("yes:" + ",".join(map(str, c["held_pids"])) if c["held_pids"] else "no"))
    return (f"{c['verdict']:<6} {c['path']} role={c['role'] or '-'} "
            f"tag={c['tag'] or '-'} head={c['head']} "
            f"dirty={c['dirty']} unpushed={c['unpushed'] if c['unpushed'] is not None else 'unknown'} "
            f"held={held_disp} "
            f"d4={'elsewhere' if c['d4_elsewhere'] else 'nowhere-else'} "
            f"ownership={c['ownership']} "
            f"reasons={','.join(c['reasons']) or '-'}")


proc_disp = (f"partial(inspected={ctx.proc_inspected}/of={ctx.proc_present},"
             f"unreadable={len(ctx.proc_unreadable)})"
             if not ctx.proc_complete else "complete")
if ctx.proc_err:
    proc_disp = ctx.proc_err
if ctx.census_rows is None:
    census_disp = f"unavailable({ctx.census_err})"
elif ctx.census_complete:
    census_disp = f"complete(rows={len(ctx.census_rows)})"
else:
    census_disp = "incomplete(empty-read)"

if json_mode:
    print(json.dumps({
        "current": current, "rollback": rollback,
        "staged": sorted(ctx.staged_set), "staged_source": ctx.staged_source,
        "staged_journal": ctx.staged_journal, "promoted_journal": ctx.promoted,
        "release_journal": {"present": ctx.state is not None, "error": ctx.state_err},
        "proc_census": {"complete": ctx.proc_complete,
                        "inspected": ctx.proc_inspected,
                        "present": ctx.proc_present,
                        "unreadable": len(ctx.proc_unreadable),
                        "error": ctx.proc_err},
        "ownership_census": {"source": census_arg or None,
                             "complete": ctx.census_complete,
                             "rows": (len(ctx.census_rows)
                                      if ctx.census_rows is not None else None),
                             "error": ctx.census_err},
        "ownership_vocabulary": {"imported": VOCAB_OK, "error": VOCAB_ERR},
        "apply": apply_mode,
        "keep": keep, "refuse": refuse, "retire": retire,
    }, indent=2))
else:
    print(f"current={current or '-'} rollback={rollback or '-'} "
          f"staged={','.join(sorted(ctx.staged_set)) or '-'} "
          f"staged-source={ctx.staged_source} apply={apply_mode} "
          f"candidates={len(candidates)} keep={len(keep)} refuse={len(refuse)} "
          f"retire={len(retire)}")
    print(f"proc-census={proc_disp} ownership-census={census_disp} "
          f"ownership-vocabulary={'canonical-import' if VOCAB_OK else 'unavailable'}")
    for c in keep + refuse + retire:
        print(fmt(c))

if apply_mode:
    rc = 0
    removed = 0
    for c in retire:
        # FULL FRESH RE-DECISION immediately before acting: roles, journal,
        # both censuses and all four axes are re-read.  Only a tree the fresh
        # pass still says RETIRE about may be removed.
        fresh_ctx = Ctx()
        fresh = None
        for b in enumerate_blocks():
            if os.path.realpath(b.get("path", "")) == os.path.realpath(c["path"]):
                fresh = evaluate_tree(b, fresh_ctx)
                break
        if fresh is None or fresh["verdict"] != "RETIRE":
            why = "unregistered" if fresh is None else fresh["verdict"]
            frs = ",".join(fresh["reasons"]) if fresh else "-"
            print(f"REFUSE(now-{why}) {c['path']} reasons={frs}", file=sys.stderr)
            rc = 4
            continue
        print(f"removing: git worktree remove {c['path']}")
        r = subprocess.run(["git", "-C", repo, "worktree", "remove", c["path"]],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print(f"FAILED removing {c['path']}: {r.stderr.strip()}", file=sys.stderr)
            rc = 5
        else:
            print(f"removed {c['path']}")
            removed += 1
    print(f"applied: removed={removed} keep={len(keep)} refuse={len(refuse)}")
    sys.exit(rc)
PYEOF
