#!/bin/sh
# ============================================================================
# disk_sweep_fence.sh — read-only-by-construction registration fence
# ============================================================================
# PURPOSE
#   The ONLY structural defence against a repeat of /tmp/wt-base-c2
#   (2026-12-01): a REGISTERED, DIRTY worktree that a class rule deleted
#   because the rule carried NO git-worktree-registration membership check.
#   This fence runs BEFORE any delete verdict: a candidate it refuses MUST
#   NOT be deleted, and its refusal MUST appear in the actions/receipt log.
#
# READ-ONLY BY CONSTRUCTION
#   This script NEVER deletes, moves, shortens, rewrites, changes modes,
#   copies, or otherwise modifies ANY path. It invokes no removal, move,
#   copy, truncation, mode-change, or worktree-removal command, and no
#   find deletion or exec action. It creates NO temp files (no temporary-
#   file helper) and writes NO file:
#   its only output channels are stdout and stderr. All work uses command
#   substitution and in-memory shell variables.
#
# ASYMMETRY (the fence's contract - put here, per clause):
#   A REFUSAL IS SAFE (exit 4 => hard stop), but a FALSE CLEAR returns exit 0
#   and the sweep PROCEEDS - so the fence's contract is ASYMMETRIC, and all
#   five blockers sit in the DANGEROUS direction.
#   THE FENCE'S DEFAULT ON ANY DOUBT IS REFUSED, NEVER FENCE_OK.
#   1. an EMPTY repo set => REFUSED_ENUMERATION_ERROR - never "there was
#      nothing to refuse";
#   2. a CENSUS FAILURE must NOT narrow the set SILENTLY - it must REFUSE
#      every candidate it could not evaluate, because a partial membership
#      set cannot clear anything;
#   3. WHITESPACE and CR in a candidate path must NORMALISE or REFUSE - a
#      path that cannot be parsed is not a clear;
#   4. a HALF-NORMALISED root lookup must resolve to the REFUSAL path, never
#      to "ok".
#
# FAIL-CLOSED
#   Any uncertainty REFUSES rather than approving: a missing git binary, an
#   unreadable/missing root, an unreadable subtree, a repo whose
#   `git worktree list` fails or times out, or a timed-out discovery — all
#   REFUSE the affected candidates (REFUSED_ENUMERATION_ERROR). The fence
#   NEVER silently narrows the repo set; a repo it cannot list is not skipped,
#   its candidates are refused.
#
# BOUNDED DISCOVERY
#   The discovery scan (`find`) runs under a bounded timeout (default 30s,
#   overridable DOWNWARD via --discovery-timeout <n> or
#   DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT). A discovery that exceeds the bound
#   counts as a FAILED root: its candidates are REFUSED. The bound can only
#   be made SHORTER, never disabled: a malformed or non-positive value is
#   refused (CLI) or falls back to the 30s default with a warning (env).
#
# VERDICTS (first match wins, in this order) - canonical clause labels:
#   (0) REFUSED_PROTECTED          - P is (or is under) a protected path, or its
#                                    basename is system.img / matches *.qcow2.
#   (1) REFUSED_ENUMERATION_ERROR  - P is under a root/subtree/repo whose
#                                    discovery or listing failed, OR the
#                                    candidate set was EMPTY (nothing was
#                                    checked - never "everything is clear").
#   (2) REFUSED_LINKED_WORKTREE     - P/.git is a regular FILE (linked worktree).
#   (3) REFUSED_REGISTERED_WORKTREE - P equals or is under a registered worktree
#                                    of some derived repo (defence in depth: a
#                                    standalone clone still goes through this),
#                                    OR P is an ANCESTOR of a registered
#                                    worktree (reason
#                                    `registered_worktree_ancestor`, below),
#                                    OR P is inside a repo working tree found by
#                                    the discovery-independent `.git`-ENTRY
#                                    walk (reason `repo_working_tree`, below).
#   (4) FENCE_OK                   - otherwise.
#
# EXIT-CLASS MAPPING (new verdicts):
#   REFUSED_HOST_UNRESOLVED -> exit 3 (global enumeration error)
#   REFUSED_LIVE_COMMISSION -> exit 4 (refusal)
#
# M1 - THE CONTAINER OF A WORKING TREE IS REFUSED
#   A fence whose contract is "refuse anything that is, or is inside, a
#   working tree" must ALSO refuse the CONTAINER of a working tree: a sweep
#   of the container destroys what the container holds. So a candidate that
#   is a COMPONENT-WISE ANCESTOR of a registered worktree path (the
#   registered path starts with `cand + "/"`) is REFUSED with the reason
#   `registered_worktree_ancestor`. Live shape (2026-12-01):
#   /home/nea/Code/opensource-projects holds 7 registered MAIN checkouts -
#   a sweep fed that parent would have deleted all seven, and the clause
#   list below said nothing about it. The comparison is component-wise, so
#   a raw string prefix never matches (/tmp/foobar is not an ancestor of the
#   registered /tmp/foo). The rule is the SAFE direction: it can refuse a
#   path that a sweep would have left alone, never the reverse.
#   CONSEQUENCE (stated, not hidden): a candidate that CONTAINS a registered
#   worktree is refused even when the sweep would have deleted only the
#   container's own files. That is the intended trade - a refusal stops the
#   sweep, a false clear destroys a worktree.
#
# READING THE STDERR REPOS TABLE
#   stderr carries the derived repo set, one "<repo>\t<status>" row per repo.
#   <status> is the number of registered worktrees, or the VERDICT TOKEN
#   `REFUSED_ENUMERATION_ERROR` when that repo's listing failed. The token is
#   the SAME vocabulary as the per-candidate verdicts, so ONE grep finds
#   every enumeration failure wherever it is reported:
#       grep -c 'REFUSED_ENUMERATION_ERROR' >&2
#   A bare "ERROR" is deliberately NOT used as the marker: it is not in the
#   verdict vocabulary, so an operator following this header and grepping
#   for the documented token would have found nothing.
#
# THE EMPTY CANDIDATE SET
#   A candidate file with no candidate in it means NOTHING WAS CHECKED. It is
#   an enumeration error (exit 3), never exit 0: "no candidates" and "all
#   candidates are clear" are different statements, and only one of them may
#   let a sweep proceed.
#
# D1 - INSIDE A REPO WORKING TREE (DISCOVERY-INDEPENDENT)
#   The fence must NEVER clear a candidate that is, or is inside, a
#   repository's WORKING TREE: walk UP from the candidate and if any ancestor
#   directory - INCLUDING the candidate itself - contains a `.git` ENTRY, refuse
#   (reason `repo_working_tree`, verdict REFUSED_REGISTERED_WORKTREE).
#   A `.git` ENTRY is a DIRECTORY (a repo's main worktree) OR a FILE (a
#   LINKED worktree): the walk must stop at BOTH, because a candidate INSIDE
#   a linked worktree is inside a working tree too. The walk tests
#   EXISTENCE (`-e`), not "is a directory" - a `-d` test walked straight
#   THROUGH a linked worktree root and cleared its interior (B1).
#   A repo root is by definition a registered worktree (that repo's main
#   worktree), so refusing it is correct, not conservative. This guard
#   consults the FILESYSTEM ONLY - never the derived repo set - so it fires
#   precisely when discovery MISSED the repo, which is the whole point: a
#   partial membership set cannot clear anything. The worktree ROOT itself
#   keeps the more specific `.git`-as-FILE refusal (REFUSED_LINKED_WORKTREE),
#   because that clause is evaluated first.
#
# DISCOVERY DEPTH CONTRACT
#   The discovery must REACH a repo's worktree set. MEASURED on this host:
#   with `--root /home/nea` at --max-depth 3 the discovery derives 12 roots
#   and MISSES 19 registered worktrees, INCLUDING 7 MAIN CHECKOUTS
#   (/home/nea/Code/opensource-projects/{Hy-Memory,LightRAG,MemoryScope,
#   ReMe,TokenEconomizer,llm-supervisor-proxy,tencentdb-agent-memory}); at
#   --max-depth 4 the same root derives 19 roots and misses none. Under the
#   asymmetry rule a doubt is a refusal, so a default that can silently miss
#   worktrees is a FALSE-CLEAR DEFAULT: the default is therefore 4. A deeper
#   nesting than 4 requires an explicit --max-depth. The envelope pins
#   --max-depth 4 explicitly and NEVER relies on the default. /home/nea/Code
#   stays in the default root list - it is load-bearing.
#
# THE FENCE'S REFUSAL SET IS BOUNDED BY ITS DISCOVERY.
#   A worktree of a repo the fence never discovered cannot be matched against
#   the registry. The guard that walks up for a `.git` DIRECTORY is
#   discovery-independent and closes the "inside a repo working tree" case;
#   but the registry-membership check is only as complete as the derived repo
#   set. The completeness guarantee therefore comes from the operator's
#   INDEPENDENT ENUMERATION - the envelope's ground-truth leg - not from the
#   fence. That is a disclosure, not a defect.
#
# PATH COLUMN AND THE TWO FORMS
#   The `path` column of a classify row is the candidate AS WRITTEN - the
#   exact string from the candidate table, echoed verbatim (no normalisation,
#   no symlink resolution). Every helper normalises into LOCAL variables, so
#   no helper can overwrite the caller's candidate.
#   Membership and protection are evaluated against BOTH forms of the
#   candidate: the as-written form (lexical normalisation only) and the
#   resolved form (symlinks followed). A candidate is refused if EITHER form
#   matches - so a symlink that ESCAPES a registered worktree (a candidate
#   written as "worktree/escape-link") is refused even though its resolved
#   target lies outside that worktree.
#
# NOTE: the prefix check (clause 3) is COMPONENT-WISE (equality OR a
# path-component descendant), so a registered root also refuses any
# legitimate lane-scratch tree nested under it (base-extract clones,
# -base clones). This CHANGES sweep behaviour vs. a class rule alone; it
# is the safe direction and is consistent with "a class rule is never
# sufficient on its own". Do NOT weaken it.
# REPO SET (derived at run time, never hardcoded):
#   Default roots /home/nea AND /home/nea/Code (both required: /home/nea alone
#   is slow, and /home/nea/Code is what covers /home/nea/Code/vkey with its
#   registered worktrees plus the opensource-projects/* repos - it is
#   LOAD-BEARING and is NOT dropped). Discovery = <root>/**/.git at depth <= 4
#   (see DISCOVERY DEPTH CONTRACT above: the default was a false-clear
#   configuration at depth 3).
#   Env override DISK_SWEEP_FENCE_ROOTS (colon-separated) replaces defaults,
#   like --root. Plus explicit --repo and --census (KV-census path field).
#   /home/nea/Code/vkey is NOT in the projects table, so the census alone
#   would miss it -- the derived roots are what cover it.
#
# CENSUS IS A STALE SUPERSET (measured 2026-12-01): the live
# shared_context_metadata wt.* rows name 261 distinct paths, of which 215 no
# longer exist on disk (400 rows total). The census is therefore a STALE
# SUPERSET of the live registration set and is NOT a registration-membership
# (not a removal receipt). MEMBERSHIP = `git worktree list
# --porcelain` for a derived repo, and NOTHING ELSE. A candidate is refused
# under clause 1 ONLY if it appears in a derived repo's worktree list.
# Never consult the census for membership -- doing so would refuse 215 paths
# that no longer exist (a fence that cries wolf and gets disabled). The
# census's ONLY role is to ADD REPOS to consult: for each census-named path,
# resolve its nearest ancestor containing a .git (directory) and include that repo.
# A census path that no longer exists still correctly identifies its repo.
#
# This artifact is the structural defence against /tmp/wt-base-c2.
# ============================================================================

# SIZE RATIONALE: single-file POSIX-sh constraint — must run standalone
# under sh/dash from the frozen bundle (no sourcing/splitting), so all
# logic lives in this one file. Major sections: arg parsing, host-facts
# block, repo derivation, per-candidate classification, live-commission
# windows, receipt. If the file keeps growing, the live-commission block
# is the first extraction candidate.

set -u

# ---------- helpers ----------

# B4: a CR from a CRLF-encoded argument or candidate file must never ride
# into a path. $_CR is produced by the printf BUILTIN (no fork).
_CR=$(printf '\r')
# A TAB is the only ALLOWED control character in a host-facts record (it is
# a separator). The facts block scopes IFS to SP/TAB ONLY, so the shell
# tokeniser and the daemon-side parser split a record the SAME way.
_TAB=$(printf '\t')
# The Unicode line separators and NEL are NEVER [[:cntrl:]] in the C
# locale, so they need their own bytes to be rejected by the host-facts
# parser (the daemon-side parser rejects the same characters).
_U2028=$(printf '\342\200\250')
_U2029=$(printf '\342\200\251')
_NEL=$(printf '\302\205')
# hoisted binary lookups (one fork each at startup; per-path calls then stay
# off the fork path)
RP_BIN=""
_rp_probe=$(command -v realpath 2>&1) && RP_BIN=$_rp_probe
RL_BIN=""
_rl_probe=$(command -v readlink 2>&1) && RL_BIN=$_rl_probe

_fence_help() {
    cat <<'EOF'
Usage:
  disk_sweep_fence.sh classify       <candidate-file> [opts]
  disk_sweep_fence.sh actions-lines  <candidate-file> [opts]
  disk_sweep_fence.sh repos          [opts]
  disk_sweep_fence.sh help
  disk_sweep_fence.sh --classify      --candidates <file> [opts]
  disk_sweep_fence.sh --actions-lines --candidates <file> [opts]
  disk_sweep_fence.sh --repos         [opts]
  disk_sweep_fence.sh --help

The candidate table is BY PATH: the script NEVER reads stdin. (stdin carries
the script body under `sh -s --`, so consuming stdin would be fatal.)

Column contract (classify): a HEADER row is emitted first, then one row per
candidate, tab-separated:
  F4_registration	reason	path
Allowed values:
  F4_registration: FENCE_OK | REFUSED_PROTECTED | REFUSED_HOST_UNRESOLVED | REFUSED_LINKED_WORKTREE | REFUSED_REGISTERED_WORKTREE | REFUSED_LIVE_COMMISSION | REFUSED_ENUMERATION_ERROR
  reason:          see "Reason values" below - the COMPLETE emitted set (not a
                   partial list: `protected_path` and every enumeration_error
                   sub-reason are documented there)
  path:            the candidate path, echoed VERBATIM - exactly as it
                   appears in the candidate table (no normalisation, no
                   symlink resolution).

Receipt (classify, STDOUT, after the rows - one "# key=value" line each):
  # candidates=<n>            rows emitted
  # refused=<n>               rows whose verdict is a REFUSED_*
  # refused_by_reason: ...    one counter per reason (the emitted set)
  # fence_ok=<n>              rows cleared
  # repos=<n>                 repos in the derived set
  # timestamp=<ISO8601Z>      when this receipt was produced
  # host_facts_sha256=<sha>  sha256 of the evaluated host-facts file (or "unavailable")
  # candidates-file=<path>    the candidate file this receipt is about
  # candidate-set-digest=<s>  sha256 over the candidate SET (as-written lines,
                              CR stripped, empty lines dropped, sorted and
                              de-duplicated) - a reader recomputes it from the
                              candidate file and PROVES the fence saw exactly
                              that set. This is what makes "BOUND vs PRESENT"
                              checkable at the reader layer. "unavailable" when
                              sha256sum is not on PATH.
  # sources: ...              what each source contributed (roots, census
                              files/paths/repos, repo args)
  # discovery-timeout=<n>     the effective bound
  # flags: ...                the effective flags (roots, depth, census, repo,
                              protected)
  # enumeration_error=empty_candidate_set
                              present only when the candidate file held NO
                              candidate: nothing was checked, so the run is an
                              enumeration error (exit 3), never a clear.

REFUSAL SHAPES (why a candidate was refused):
  protected_path                - P is at or under a protected path
  git_is_file                   - P/.git is a regular FILE (a LINKED worktree)
  registered_worktree           - P equals or is under a registered worktree
  registered_worktree_ancestor  - P CONTAINS a registered worktree: a sweep of
                                  the container destroys what it contains, so
                                  the container is refused (component-wise)
  repo_working_tree             - P is at or under a working tree whose repo
                                  the discovery missed
  host_facts_unresolved        - host facts unresolved/malformed/empty (fail-closed)
  live_commission              - live-commission hard-keep (the reason arm
                                 carried no specific value)
  live_commission_family       - (a) live-commission family match
  live_commission_open_handle  - (b) name-mate sibling held open
  live_commission_recent_write - (c) entry modified in commission window
  enumeration_error:<clause>    - the candidate could not be evaluated

DUAL-FORM EVALUATION (membership and protection):
  Membership (REFUSED_REGISTERED_WORKTREE) and protection
  (REFUSED_PROTECTED) are evaluated against BOTH forms of the candidate:
    * the AS-WRITTEN form - lexical normalisation only (trailing slash,
      "//" and "/./" collapsed, "/../" resolved lexically), NO symlink
      resolution. This is what the candidate table names and what the
      receipt must echo.
    * the RESOLVED form - symlinks followed where the path exists. This is
      what the filesystem SEES.
  A candidate is refused if EITHER form matches. Either form means refuse is
  the safe direction, and it honours the documented clause for a symlink
  that ESCAPES a registered worktree: a candidate written as
  "worktree/escape-link" is refused even though its resolved target lies
  outside that worktree.

Options:
  --candidates <file>   One absolute candidate path per line - the WHOLE line
                        is the candidate (no whitespace truncation); a CR from
                        a CRLF file is stripped.
  --root <dir>          Discovery root (repeatable). Replaces defaults.
  --repo <path>         Explicit repo to consult (repeatable).
  --census <file>       KV-census file whose lines carry a path field (repeatable).
  --protected <path>    ADDITIVE protected path (repeatable). There is NO
                        switch that turns the protected set off: the set is
                        always the HOST-PROTECTED set (host-keyed, see HOST-PROTECTED) plus every --protected
                        path, and a candidate at or under any of them is
                        REFUSED_PROTECTED.
  Fence 4 (b): a name-mate sibling held open by a process (lsof) keeps
  the candidate; if lsof is unavailable or times out, fail-closed (held).
  Fence 4 (c): per-ENTRY mtime scan against the commission window; top-level
  mtime alone is insufficient.
  --host <key>          Host key for the host-facts source (overrides
                        DISK_SWEEP_FENCE_HOST and hostname -s).
  --host-facts <file>   Host-facts source file (overrides the default
                        location). Empty/malformed still fail closed.
                        A path that is NOT a regular readable file (a
                        DIRECTORY, a missing file) is MALFORMED: the fence
                        fails closed (exit 3) and refuses EVERY candidate.
  --print-host-facts <key>
                        Dump the host-facts resolution for <key> (status, the
                        protected paths, the roots, the canonical host) and
                        exit 0 when the facts resolved, 3 when they did not.
                        It is a MODE: it cannot be combined with
                        --classify / --actions-lines / --repos.
  --live-commission <f>  Declare an additional live-commission family (repeatable).
  --live-commissions-file <file>
                        File of live-commission records: family<TAB>start<TAB>end.
  Canonical date format for the commissions file: "YYYY-MM-DD HH:MM"
  (or "YYYY-MM-DDTHH:MM[:SS][Z]"; normalized internally). end may be "now".
  DISK_SWEEP_FENCE_LSOFF_TIMEOUT (default 10s) bounds the (b) lsof probe;
  a timeout is treated as held (fail-closed).
  --max-depth <n>       Discovery depth under each root (default 4; the depth
                        the discovery needs to REACH a repo's worktree set -
                        at depth 3 a repo one level too deep is MISSED and
                        its worktrees false-clear). The envelope pins 4
                        explicitly and never relies on the default.
  --class <label>       Sweep class label for actions-lines (default "candidate").
  --discovery-timeout <n>
                        Seconds the discovery scan may take (1..30, default 30).
                        Production default is 30s; lowering it only SHORTENS the
                        wait. A malformed or non-positive value is refused
                        (usage error) - it never disables the timeout. The env
                        form DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT behaves the
                        same way but falls back to the 30s default with a
                        warning on stderr.

THE FENCE'S REFUSAL SET IS BOUNDED BY ITS DISCOVERY. A worktree of a repo the
fence never discovered cannot be matched against the registry; the guard that
walks up for a `.git` DIRECTORY is discovery-independent and closes the "inside
a repo working tree" case, but the registry-membership check is only as
complete as the derived repo set. The completeness guarantee comes from the
operator's INDEPENDENT ENUMERATION, not from the fence. That is a disclosure,
not a defect.

Exit codes:
  0  EVERY candidate is FENCE_OK  -> cleanup may proceed
  4  AT LEAST ONE refusal, and NO enumeration error -> HARD STOP, no delete
     verdict may be issued
  3  ANY enumeration / global error, even if refusals were also emitted
     (precedence: 3 wins over 4). Rows ARE printed - classification output is
     produced; "3" means the caller must treat the WHOLE run as untrusted.
     An EMPTY candidate file is an enumeration error too: nothing was
     checked, so the run must not be read as "everything is clear".
  2  usage error                -> fail closed

HOST-PROTECTED SET (host-keyed via scripts/maintenance/disk_sweep_host_facts):
  Resolution order: --host > DISK_SWEEP_FENCE_HOST > hostname -s > UNRESOLVED.
  A host that does not resolve (or an empty/malformed facts file) fails
  closed: HOST_FACTS_STATUS != ok => no candidate is FENCE_OK.
  The protected paths are those listed for the resolved host in the facts
  file (e.g. /home/nea/... on nea, /Users/.../agents-ensemble on mac).
  --protected ADDS to this set; there is NO switch that turns it off.

HOST-FACTS FILE FORMAT (scripts/maintenance/disk_sweep_host_facts). The
SAME file is parsed by the daemon-side resolver
(daemon/services/disk_watchdog/fences.py::_parse_host_facts) and the two
parsers MUST agree - record for record, status for status:
  host <primary> [alias...]
  protected <hostkey> [<hostkey>...] <path>
  root <hostkey> [<hostkey>...] <path>
  * host keys are SPACE separated - ONE KEY PER TOKEN. A comma is NOT a
    separator: "nea,mac" is ONE (unknown) key => the file is malformed.
  * records are tokenised on ASCII SPACE/TAB ONLY. A UNICODE whitespace
    byte (NBSP, U+2000-U+200A, U+202F, U+205F, U+3000) is PART of the
    token it appears in, never a separator - BOTH parsers use this rule.
  * a NUL byte anywhere in the file makes it MALFORMED (the shell `read`
    drops a NUL silently, so the file is checked as a whole).
  * the source must be a REGULAR READABLE FILE; a directory (or a missing
    file) is MALFORMED - the fence fails closed and refuses every
    candidate.
  * the host keys are validated against the WHOLE file, so a host key
    declared AFTER the record that references it (a FORWARD reference) is
    accepted: the key IS declared in the file.
  * the file is split on "\n" ONLY; AT MOST ONE trailing CR is stripped
    (CRLF). A bare-CR line (a CR and nothing else) is BLANK.
  * a control character (any C0 control except TAB, plus DEL, NEL, U+2028
    and U+2029) or a glob metacharacter ("*", "?", "[") anywhere in a
    record makes the file MALFORMED. A record this parser cannot evaluate
    literally must never NARROW the protected set (a narrowed protected
    set is a FALSE CLEAR).

Reason values (the COMPLETE emitted set - pinned by a test that compares this
list, as a set, against every reason literal in the script):
  ok
  protected_path
  git_is_file
  registered_worktree
  registered_worktree_ancestor
  repo_working_tree
  enumeration_error:no_repo_set
  enumeration_error:census_unreadable
  enumeration_error:census_unresolved
  enumeration_error:git_missing
  enumeration_error:not_root_attributed
  enumeration_error:enumeration_failed
  enumeration_error:root_discovery_failed
  host_facts_unresolved
  live_commission
  live_commission_family
  live_commission_open_handle
  live_commission_recent_write

Envelope pre-checks (run BEFORE piping the script; any failure is a HARD STOP, no classification):
  git -C /home/nea/ensemble-src cat-file -t <MERGE_SHA>
      # must print: commit
  git -C /home/nea/ensemble-src cat-file -e <MERGE_SHA>:scripts/maintenance/disk_sweep_fence.sh
      # must exit 0

The object will NORMALLY already be present: the finalize merge happens IN that
repo (the worktrees share its .git), so the merge commit's objects land there
with NO fetch. cat-file reads OBJECTS, not HEAD -- the stale detached HEAD is
irrelevant to this check.

THE ALLOWED REPAIR WHEN ABSENT:
  git -C /home/nea/ensemble-src fetch origin latest
BY EXPLICIT REFSPEC, NEVER --tags (house rule: local v0.27.5/v0.29.6 diverge
from origin). It touches remote-tracking refs (refs/remotes/origin/latest) and
objects ONLY -- no working tree, no local branch, no tag -- and it does NOT
move the canonical checkout's HEAD, so the boundary and the stale REBASE_HEAD
marker are untouched.

Envelope integrity check (BEFORE executing):
  git -C /home/nea/ensemble-src show <MERGE_SHA>:scripts/maintenance/disk_sweep_fence.sh | sha256sum
  # must equal the pinned expected blob sha256 carried in the envelope receipt
EOF
}

_normlex() {
    # LEXICAL normalisation only - the "as written" form of a path: strip
    # trailing slashes (keep "/" itself), collapse duplicate slashes, drop
    # "/./" components, resolve "/../" lexically. NO filesystem access and
    # NO symlink resolution: a symlink stays the symlink.
    local _l_in _l_abs
    _l_in=$1
    if [ -z "$_l_in" ]; then printf '%s' ""; return 0; fi
    _l_abs=0
    case "$_l_in" in /*) _l_abs=1 ;; esac
    # ONE awk pass over the slash components: empty components collapse the
    # duplicate slashes, "." is dropped, ".." pops lexically, and a trailing
    # empty component drops the trailing slash.
    printf '%s' "$_l_in" | awk -v abs="$_l_abs" '
        BEGIN { RS="/" }
        {
            if ($0 == "" || $0 == ".") next
            if ($0 == "..") { if (n > 0) n--; next }
            comp[n++] = $0
        }
        END {
            out = ""
            for (i = 0; i < n; i++) out = out (i ? "/" : "") comp[i]
            if (abs) out = "/" out
            if (out == "") out = "/"
            printf "%s", out
        }'
}

_normpath() {
    # RESOLVED normalisation - the "what the filesystem SEES" form of a path:
    # symlinks are followed where the path exists, otherwise the lexical
    # form is used. Both helpers normalise BOTH SIDES of every comparison.
    local _n_in _n_out
    _n_in=$1
    if [ -z "$_n_in" ]; then printf '%s' ""; return 0; fi
    if [ -n "$RP_BIN" ]; then
        if [ -e "$_n_in" ]; then
            _n_out=$($RP_BIN "$_n_in" 2>&1) && { printf '%s' "$_n_out"; return 0; }
        fi
        _n_out=$($RP_BIN -m "$_n_in" 2>&1) && { printf '%s' "$_n_out"; return 0; }
    fi
    if [ -n "$RL_BIN" ]; then
        if [ -e "$_n_in" ]; then
            _n_out=$($RL_BIN -f "$_n_in" 2>&1) && [ -n "$_n_out" ] && { printf '%s' "$_n_out"; return 0; }
        fi
    fi
    _normlex "$_n_in"
}


_most_specific_root() {
    # echo the longest root that contains $1 (resolved form, component-wise).
    # NOTE: every helper normalises into LOCAL variables - a helper must
    # never overwrite the caller's candidate (that global clobber is what
    # made the path column echo the normalised path instead of the
    # candidate as written).
    local _cand _r _best
    _cand=$(_normpath "$1")
    _best=""
    while IFS= read -r _r; do
        [ -n "$_r" ] || continue
        _r=$(_normpath "$_r")
        [ -n "$_r" ] || continue
        case "$_cand" in
            "$_r"|"$_r"/*)
                if [ "${#_r}" -gt "${#_best}" ]; then _best="$_r"; fi
                ;;
        esac
    done <<EOF
$ROOTS_LIST
EOF
    printf '%s' "$_best"
}

_is_failed_prefix() {
    local _cand _fp
    _cand=$(_normpath "$1")
    while IFS= read -r _fp; do
        [ -n "$_fp" ] || continue
        _fp=$(_normpath "$_fp")
        [ -n "$_fp" ] || continue
        [ "$_cand" = "$_fp" ] && return 0
        case "$_cand" in "$_fp"/*) return 0 ;; esac
    done <<EOF
$FAILED_PREFIXES
EOF
    return 1
}

_is_registered() {
    # $1 = candidate path, $2 = form: "lex" (as written) or "res" (resolved),
    # $3 = optional pre-normalised candidate (the caller may reuse it).
    # MEMBERSHIP = git worktree list --porcelain ONLY. The KV census is a
    # STALE SUPERSET and is NEVER consulted here. Normalise BOTH sides with
    # the SAME function for the requested form (one-sided normalisation is
    # how B1 happened) and test component-wise: a candidate is refused if it
    # equals a registered worktree OR is a path-component descendant of one.
    # A raw string prefix would wrongly refuse /tmp/foobar when /tmp/foo is
    # registered; the trailing-separator component-wise form prevents that.
    # BOTH forms are evaluated by the caller: the as-written form is what
    # the candidate table names, the resolved form is what the filesystem
    # SEES (an escaping symlink must not slip through).
    local _cand _wt _set
    if [ "$2" = "lex" ]; then
        _set=$REG_WORKTREES_LEX
        if [ -n "$3" ]; then _cand=$3; else _cand=$(_normlex "$1"); fi
    else
        _set=$REG_WORKTREES_RES
        if [ -n "$3" ]; then _cand=$3; else _cand=$(_normpath "$1"); fi
    fi
    [ -n "$_cand" ] || return 1
    while IFS= read -r _wt; do
        [ -n "$_wt" ] || continue
        case "$_cand" in
            "$_wt"|"$_wt"/*) return 0 ;;
        esac
    done <<EOF
$_set
EOF
    return 1
}

_is_ancestor_of_registered() {
    # $1 = candidate path, $2 = form: "lex" (as written) or "res" (resolved),
    # $3 = optional pre-normalised candidate (the caller may reuse it).
    # M1: the REVERSE of _is_registered. A candidate that is a COMPONENT-WISE
    # ANCESTOR of a registered worktree path CONTAINS that worktree: a sweep
    # of the container destroys what the container holds, so the container is
    # REFUSED (reason `registered_worktree_ancestor`). Live shape:
    # /home/nea/Code/opensource-projects holds 7 registered MAIN checkouts -
    # a sweep fed that parent would delete all seven.
    # The comparison is component-wise (the registered path starts with
    # `cand + "/"`), so a raw string prefix never matches: /tmp/foobar is not
    # an ancestor of the registered /tmp/foo.
    # BOTH forms are evaluated by the caller (as-written and resolved).
    local _cand _wt _set
    if [ "$2" = "lex" ]; then
        _set=$REG_WORKTREES_LEX
        if [ -n "$3" ]; then _cand=$3; else _cand=$(_normlex "$1"); fi
    else
        _set=$REG_WORKTREES_RES
        if [ -n "$3" ]; then _cand=$3; else _cand=$(_normpath "$1"); fi
    fi
    [ -n "$_cand" ] || return 1
    while IFS= read -r _wt; do
        [ -n "$_wt" ] || continue
        case "$_wt" in
            "$_cand"/*) return 0 ;;
        esac
    done <<EOF
$_set
EOF
    return 1
}

_is_protected() {
    # $1 = candidate path, $2 = form: "lex" (as written) or "res" (resolved),
    # $3 = optional pre-normalised candidate (the caller may reuse it).
    # Protected set: default-protected paths (component-wise, normalised) plus
    # any --protected entries, plus a name-pattern backstop (basename
    # system.img or *.qcow2). Returns 0 if protected. BOTH forms are
    # evaluated by the caller, so a symlink pointing INTO a protected path
    # is refused.
    local _cand _pp _base _set
    if [ "$2" = "lex" ]; then
        _set=$PROTECTED_LEX
        if [ -n "$3" ]; then _cand=$3; else _cand=$(_normlex "$1"); fi
    else
        _set=$PROTECTED_RES
        if [ -n "$3" ]; then _cand=$3; else _cand=$(_normpath "$1"); fi
    fi
    [ -n "$_cand" ] || return 1
    # default + extra protected paths
    while IFS= read -r _pp; do
        [ -n "$_pp" ] || continue
        case "$_cand" in
            "$_pp"|"$_pp"/*) return 0 ;;
        esac
    done <<EOF
$_set
EOF
    # name-pattern backstop (catches relocated copies)
    _base=${_cand##*/}
    [ "$_base" = "system.img" ] && return 0
    case "$_base" in *.qcow2) return 0 ;; esac
    return 1
}

_inside_repo_worktree() {
    # D1: the DISCOVERY-INDEPENDENT guard. Walk UP from the candidate; if ANY
    # ancestor directory (INCLUDING the candidate itself) contains a `.git`
    # ENTRY - a DIRECTORY (a repo's main worktree) or a FILE (a LINKED
    # worktree) - the candidate is - or is inside - a repository's WORKING
    # TREE, and MUST NOT be cleared. A repo root is by definition a registered
    # worktree (that repo's main worktree), so refusing it is correct, not
    # conservative. A linked worktree's `.git` is a FILE, so the walk must
    # stop there too: a candidate INSIDE a linked worktree is inside a
    # working tree as well (B1).
    #
    # This guard consults the FILESYSTEM only - never the derived repo set -
    # so it fires precisely when discovery MISSED the repo.
    local _w_cand _w_dir
    for _w_cand in "$@"; do
        [ -n "$_w_cand" ] || continue
        _w_dir=$_w_cand
        while [ -n "$_w_dir" ] && [ "$_w_dir" != "/" ]; do
            # B1: `-e` (EXISTS), not `-d` (DIRECTORY): a LINKED worktree's
            # `.git` is a FILE, and a walk that ignored it ran straight
            # through the worktree root and cleared its interior.
            if [ -e "$_w_dir/.git" ]; then return 0; fi
            # fork-free dirname
            case "$_w_dir" in
                */*) _w_dir=${_w_dir%/*} ;;
                *)   _w_dir="" ;;
            esac
        done
        if [ -e "/.git" ]; then return 0; fi
    done
    return 1
}

_root_status() {
    # B5: the ROOT_STATUS table is keyed by the NORMALISED root, so the
    # lookup key is normalised too. An UNKNOWN root REFUSES - it never
    # defaults to "ok" (the asymmetry contract: the default on any doubt is
    # refused, never a clear).
    local r st
    r=$(_normpath "$1")
    st=$(printf '%s\n' "$ROOT_STATUS" | awk -F'\t' -v root="$r" '$1==root{print $2}')
    if [ -z "$st" ]; then
        st="unknown"
    fi
    printf '%s' "$st"
}

# ---------- argument parsing ----------

MODE=""
CANDIDATES_FILE=""
MAX_DEPTH=4
CLASS_LABEL="candidate"

# ---------- discovery timeout (bounded, overridable; default 30s) ----------
# The discovery `find` is wrapped in `timeout`. The production default is
# 30s and is UNCHANGED. An operator (or a test) on a slow host may bound the
# wait further with --discovery-timeout <n> or DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT.
# A malformed / non-positive / out-of-range value NEVER disables the timeout:
# the CLI form is refused (usage error) and the env form falls back to the
# 30s default with a warning on stderr.
DISCOVERY_TIMEOUT=30
if [ -n "${DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT:-}" ]; then
    case "${DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT}" in
        ''|*[!0-9]*)
            printf 'disk_sweep_fence: DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT is malformed; using the 30s default\n' >&2
            ;;
        *)
            if [ "${DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT}" -le 0 ] || [ "${DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT}" -gt 30 ]; then
                printf 'disk_sweep_fence: DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT is out of range (1..30); using the 30s default\n' >&2
            else
                DISCOVERY_TIMEOUT="${DISK_SWEEP_FENCE_DISCOVERY_TIMEOUT}"
            fi
            ;;
    esac
fi
ROOTS_SET=0
ROOTS_LIST=""
REPO_EXTRA=""
HOST_ARG=""
EXTRA_PROTECTED=""
LIVE_FAMILIES=""
LIVE_COMMISSIONS_FILE=""
HOST_FACTS_FILE="${DISK_SWEEP_FENCE_HOST_FACTS:-}"
CENSUS_LIST=""
# HOST-PROTECTED (host-keyed via scripts/maintenance/disk_sweep_host_facts).
# The protected set is resolved at runtime from the facts source (single
# source of truth shared by this fence and the daemon-side resolver); there
# is NO switch that turns it off. Resolution order: --host > DISK_SWEEP_FENCE_HOST
# > hostname -s > UNRESOLVED. An unresolved host, empty protected list, or
# malformed facts source fails closed (every candidate refused). --protected
# ADDS to this set (additive only).
PROTECTED_LIST=""
ROOTS_FROM_ARGS=""
HAS_ENUM_ERROR=0
HAS_REFUSAL=0

# ---------- positional mode normalization ----------
# Accept "classify"/"actions-lines"/"repos"/"help" as a leading positional
# mode (in addition to the --long forms). For classify/actions-lines, a
# following non-option token is taken as the candidate file.
if [ $# -gt 0 ]; then
    case "$1" in
        classify|actions-lines|repos|help)
            # (the former duplicate-mode guard here was DEAD: MODE is always
            # empty at this point. removed.)
            MODE="--$1"
            shift
            if [ "$MODE" = "--classify" ] || [ "$MODE" = "--actions-lines" ]; then
                if [ $# -gt 0 ]; then
                    case "$1" in
                        -*)
                            ;;
                        classify|actions-lines|repos|help)
                            # a mode keyword is never a candidate file
                            ;;
                        *)
                            CANDIDATES_FILE="$1"
                            shift
                            ;;
                    esac
                fi
            fi
            ;;
    esac
fi

while [ $# -gt 0 ]; do
    case "$1" in
        --classify|--actions-lines|--repos|--help)
            if [ -n "$MODE" ]; then
                printf 'disk_sweep_fence: duplicate mode %s\n' "$1" >&2
                exit 2
            fi
            MODE="$1"
            shift
            ;;
        --candidates)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --candidates requires a file\n' >&2; exit 2; }
            CANDIDATES_FILE="$2"
            shift 2
            ;;
        --root)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --root requires a dir\n' >&2; exit 2; }
            ROOTS_FROM_ARGS="$ROOTS_FROM_ARGS${2%"$_CR"}
"
            ROOTS_SET=1
            shift 2
            ;;
        --repo)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --repo requires a path\n' >&2; exit 2; }
            REPO_EXTRA="$REPO_EXTRA${2%"$_CR"}
"
            shift 2
            ;;
        --census)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --census requires a file\n' >&2; exit 2; }
            CENSUS_LIST="$CENSUS_LIST${2%"$_CR"}
"
            shift 2
            ;;
        --protected)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --protected requires a path\n' >&2; exit 2; }
            EXTRA_PROTECTED="$EXTRA_PROTECTED${2%"$_CR"}
"
            shift 2
            ;;
        --max-depth)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --max-depth requires a number\n' >&2; exit 2; }
            case "$2" in
                ''|*[!0-9]*) printf 'disk_sweep_fence: --max-depth must be a positive integer\n' >&2; exit 2 ;;
            esac
            if [ "$2" -le 1 ]; then
                printf 'disk_sweep_fence: --max-depth must be at least 2 (0 and 1 are refused)\n' >&2; exit 2
            fi
            MAX_DEPTH="$2"
            shift 2
            ;;
        --class)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --class requires a label\n' >&2; exit 2; }
            CLASS_LABEL="$2"
            shift 2
            ;;
        --discovery-timeout)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --discovery-timeout requires a number\n' >&2; exit 2; }
            case "$2" in
                ''|*[!0-9]*) printf 'disk_sweep_fence: --discovery-timeout must be a positive integer\n' >&2; exit 2 ;;
            esac
            if [ "$2" -le 0 ] || [ "$2" -gt 30 ]; then
                printf 'disk_sweep_fence: --discovery-timeout must be between 1 and 30\n' >&2; exit 2
            fi
            DISCOVERY_TIMEOUT="$2"
            shift 2
            ;;
        --host)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --host requires a key\n' >&2; exit 2; }
            HOST_ARG="${2%"$_CR"}"
            shift 2
            ;;
        --host-facts)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --host-facts requires a file\n' >&2; exit 2; }
            DISK_SWEEP_FENCE_HOST_FACTS="${2%"$_CR"}"
            HOST_FACTS_FILE="${2%"$_CR"}"
            shift 2
            ;;
        --print-host-facts)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --print-host-facts requires a key\n' >&2; exit 2; }
            # a MODE was already selected: the dump mode is a MODE, so a
            # second one is a usage error (the same guard as --classify).
            if [ -n "$MODE" ]; then
                printf 'disk_sweep_fence: duplicate mode %s\n' "$1" >&2
                exit 2
            fi
            PRINT_HOST_FACTS_KEY="${2%"$_CR"}"
            HOST_ARG="${2%"$_CR"}"
            MODE="--print-host-facts"
            shift 2
            ;;
        --live-commission)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --live-commission requires a family\n' >&2; exit 2; }
            [ -n "$2" ] || { printf 'disk_sweep_fence: --live-commission family must be non-empty\n' >&2; exit 2; }
            LIVE_FAMILIES="$LIVE_FAMILIES${2%"$_CR"}
"
            shift 2
            ;;
        --live-commissions-file)
            [ $# -ge 2 ] || { printf 'disk_sweep_fence: --live-commissions-file requires a file\n' >&2; exit 2; }
            LIVE_COMMISSIONS_FILE="${2%"$_CR"}"
            shift 2
            ;;
        *)
            printf 'disk_sweep_fence: unknown argument: %s\n' "$1" >&2
            exit 2
            ;;
    esac
done

if [ -z "$MODE" ]; then
    printf 'disk_sweep_fence: a mode is required (--classify, --actions-lines, --repos, --help)\n' >&2
    exit 2
fi

if [ "$MODE" = "--help" ]; then
    _fence_help
    exit 0
fi

if [ "$MODE" = "--classify" ] || [ "$MODE" = "--actions-lines" ]; then
    if [ -z "$CANDIDATES_FILE" ]; then
        printf 'disk_sweep_fence: --candidates <file> is required for %s\n' "$MODE" >&2
        exit 2
    fi
    if [ ! -f "$CANDIDATES_FILE" ] || [ ! -r "$CANDIDATES_FILE" ]; then
        printf 'disk_sweep_fence: candidates file missing or unreadable: %s\n' "$CANDIDATES_FILE" >&2
        exit 3
    fi
fi

# D4: per-source contribution counters (what each source ADDED to the run).
SRC_ROOTS=0
SRC_CENSUS_FILES=0
SRC_CENSUS_PATHS=0
SRC_CENSUS_REPOS=0
SRC_REPO_ARGS=0
SRC_REPO_ARGS_REPOS=0

# ---------- resolve host + load host facts ----------
# Host resolution order: --host > DISK_SWEEP_FENCE_HOST > hostname -s > UNRESOLVED.
if [ -n "$HOST_ARG" ]; then
    RESOLVED_HOST="$HOST_ARG"
elif [ -n "${DISK_SWEEP_FENCE_HOST:-}" ]; then
    RESOLVED_HOST="${DISK_SWEEP_FENCE_HOST}"
else
    _hn=$(hostname -s 2>&1); _hrc=$?
    if [ "$_hrc" -ne 0 ] || [ -z "$_hn" ]; then
        RESOLVED_HOST=""
    else
        RESOLVED_HOST="$_hn"
    fi
fi
[ -n "$RESOLVED_HOST" ] || RESOLVED_HOST="UNRESOLVED"

# Locate the host-facts source.
if [ -z "$HOST_FACTS_FILE" ]; then
    _hf_dir=""
    case "$0" in
        */*) _hf_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd 2>&1) ;;
    esac
    if [ -n "$_hf_dir" ] && [ -r "$_hf_dir/disk_sweep_host_facts" ]; then
        HOST_FACTS_FILE="$_hf_dir/disk_sweep_host_facts"
    else
        _d=$(pwd)
        while [ -n "$_d" ] && [ "$_d" != "/" ]; do
            if [ -r "$_d/scripts/maintenance/disk_sweep_host_facts" ]; then
                HOST_FACTS_FILE="$_d/scripts/maintenance/disk_sweep_host_facts"
                break
            fi
            _nd=$(dirname "$_d")
            [ "$_nd" = "$_d" ] && break
            _d="$_nd"
        done
    fi
fi
[ -n "$HOST_FACTS_FILE" ] || HOST_FACTS_FILE="disk_sweep_host_facts"

HOST_FACTS_STATUS="ok"
HOST_RECORDS=""
PROTECTED_RECORDS=""
ROOT_RECORDS=""
# The facts parser tokenises every record with `set --`; the positional
# parameters are SAVED and RESTORED around the parser so that the parser
# can never CONSUME them. The restore is explicit: nothing may rely on the
# accident that no later code reads "$@" (the arguments are re-set as a
# fully quoted list, so a path with a space survives the round trip).
_hf_saved_args=$(for _hf_a in "$@"; do printf "'%s' " "$(printf '%s' "$_hf_a" | sed "s/'/'\\\\''/g")"; done)
# parse
# GLOBBING IS DISABLED for the whole facts block: every record is
# tokenised with an UNQUOTED `set --`, so a host key or a protected path
# that carries a wildcard would otherwise be PATHNAME-EXPANDED into
# whatever the current directory happens to hold. The flag state is
# restored on the way out (a fence must not change the caller's options).
case "$-" in
    *f*) _hf_noglob_was=1 ;;
    *) _hf_noglob_was=0 ;;
esac
set -f
# LC_ALL=C for the whole block: the control-character class and the
# whitespace class must be the C-locale ones, so that this parser and the
# daemon-side Python parser agree BYTE for BYTE.
_hf_lc_was="${LC_ALL-}"
_hf_lc_set="${LC_ALL+set}"
LC_ALL=C
export LC_ALL
# IFS is scoped to the facts block and set to SP/TAB ONLY. Every `set --`
# inside the block tokenises a record on ASCII SPACE/TAB and NEVER on a
# UNICODE whitespace byte (NBSP, U+2000-U+200A, U+202F, U+205F, U+3000):
# such a byte is PART of the token it appears in, never a separator. The
# daemon-side parser tokenises with the SAME rule, so the two parsers can
# never disagree about where a record's tokens end - the daemon side used
# to NARROW a record the shell side read literally (a one-directional
# divergence in the protected set). The IFS state is restored on the way
# out (a fence must not change the caller's options).
_hf_ifs_was="${IFS-}"
_hf_ifs_set="${IFS+set}"
IFS=" $_TAB"
# The host-facts source MUST be a REGULAR READABLE FILE. A DIRECTORY (or a
# missing file) is MALFORMED: the fence fails closed and refuses every
# candidate. It used to be read as if it were a file, which aborted the
# script mid-parse on an UNBOUND read variable (rc 1, no receipt, and the
# set -f / IFS / positional-argument restores never ran).
if [ ! -f "$HOST_FACTS_FILE" ] || [ ! -r "$HOST_FACTS_FILE" ]; then
    HOST_FACTS_STATUS="malformed"
else
    _hf_malformed=0
    # A NUL BYTE is malformed in BOTH parsers. The shell's `read` DROPS a
    # NUL byte SILENTLY, so a record carrying one would be tokenised as if
    # the byte were not there - a FALSE CLEAR the daemon-side parser
    # (which rejects \x00) would never make. The file is therefore checked
    # as a WHOLE: any NUL byte anywhere => malformed.
    # `tr` is the only byte filter this script has; if it is unavailable the
    # file CANNOT be proven NUL-free, so it is MALFORMED (fail closed) -
    # never "assumed clean".
    _hf_tr_bin=""
    _hf_tr_probe=$(command -v tr 2>&1) && _hf_tr_bin="$_hf_tr_probe"
    if [ -z "$_hf_tr_bin" ]; then
        _hf_malformed=1
    else
        _hf_nul=$("$_hf_tr_bin" -dc '\000' < "$HOST_FACTS_FILE" | wc -c | tr -d ' \t')
        [ -n "$_hf_nul" ] || _hf_nul=0
        if [ "$_hf_nul" -gt 0 ]; then
            _hf_malformed=1
        fi
    fi
    # the read variable is INITIALISED: a read error on the FIRST record
    # must not leave it unbound (an unbound variable aborted the script
    # mid-block, skipping the set -f / IFS / positional-arg restores).
    _hf_line=""
    while IFS= read -r _hf_line || [ -n "$_hf_line" ]; do
        # strip AT MOST ONE trailing CR (CRLF). NEVER use the "%" form
        # with a backslash-escaped "r" as the pattern: inside a
        # parameter-expansion pattern a backslash escapes the next
        # character, so that form strips a LITERAL "r" and every record
        # ending in "r" (a protected path, a host key) was silently
        # truncated.
        _hf_line="${_hf_line%"$_CR"}"
        # CONTROL CHARACTERS: rejected BEFORE the SP/TAB trim, so a trailing
        # control byte can never be silently trimmed away. TAB is the only
        # control character allowed (it is a separator). DEL, NEL, U+2028
        # and U+2029 are never [[:cntrl:]] in the C locale, so they get
        # their own test.
        case "$_hf_line" in
            *[[:cntrl:]]*)
                _hf_probe=$(printf '%s' "$_hf_line" | tr -d '\t')
                case "$_hf_probe" in
                    *[[:cntrl:]]*) _hf_malformed=1; continue ;;
                esac
                ;;
        esac
        case "$_hf_line" in
            *"$_U2028"*|*"$_U2029"*|*"$_NEL"*) _hf_malformed=1; continue ;;
        esac
        # trim SP/TAB ONLY ([[:blank:]] in the C locale = space + tab) -
        # every other whitespace byte is a control character and was
        # already rejected, and the daemon-side parser strips exactly
        # " \t" (the SAME rule, so the two parsers agree token for token).
        _hf_trimmed=$(printf '%s' "$_hf_line" | sed 's/^[[:blank:]]*//;s/[[:blank:]]*$//')
        [ -z "$_hf_trimmed" ] && continue
        case "$_hf_trimmed" in \#*) continue ;; esac
        # reject inline comments (fail-closed)
        case "$_hf_trimmed" in
            *\#*) _hf_malformed=1; continue ;;
        esac
        # reject GLOB METACHARACTERS (fail-closed): a host key or a
        # protected path that carries a wildcard is a record this parser
        # cannot evaluate literally, and a narrowed protected set is a
        # FALSE CLEAR.
        case "$_hf_trimmed" in
            *'*'*|*'?'*|*'['*) _hf_malformed=1; continue ;;
        esac
        set -- $_hf_trimmed
        case "$1" in
            host)
                [ $# -ge 2 ] || { _hf_malformed=1; continue; }
                HOST_RECORDS="$HOST_RECORDS$_hf_trimmed
"
                ;;
            protected|root)
                # keys = leading tokens up to first /-prefixed token; path = remainder
                _hf_kw="$1"; shift
                _hf_keys=""
                while [ $# -gt 0 ]; do
                    case "$1" in
                        /*) break ;;
                    esac
                    _hf_keys="$_hf_keys $1"
                    shift
                done
                [ -n "$_hf_keys" ] || { _hf_malformed=1; continue; }
                [ $# -ge 1 ] || { _hf_malformed=1; continue; }
                case "$1" in /*) ;; *) _hf_malformed=1; continue ;; esac
                if [ "$_hf_kw" = "protected" ]; then
                    PROTECTED_RECORDS="$PROTECTED_RECORDS$_hf_trimmed
"
                else
                    ROOT_RECORDS="$ROOT_RECORDS$_hf_trimmed
"
                fi
                ;;
            *)
                _hf_malformed=1
                ;;
        esac
    done < "$HOST_FACTS_FILE"
    # Validate that every host key referenced in protected/root records is declared.
    if [ "$_hf_malformed" -eq 0 ]; then
        while IFS= read -r _vr; do
            [ -n "$_vr" ] || continue
            set -- $_vr
            [ "$1" = "protected" ] || [ "$1" = "root" ] || continue
            shift
            for _vk in "$@"; do
                case "$_vk" in /*) break ;; esac
                _known=0
                while IFS= read -r _vhr; do
                    [ -n "$_vhr" ] || continue
                    set -- $_vhr
                    [ "$1" = "host" ] && shift
                    for _va in "$@"; do
                        if [ "$_va" = "$_vk" ]; then _known=1; break 2; fi
                    done
                done <<EOF
$HOST_RECORDS
EOF
                if [ "$_known" -eq 0 ]; then _hf_malformed=1; break 2; fi
            done
        done <<EOF
$PROTECTED_RECORDS
$ROOT_RECORDS
EOF
    fi
    if [ "$_hf_malformed" -eq 1 ]; then
        HOST_FACTS_STATUS="malformed"
    fi
fi

# Resolve canonical host key.
HOST_CANONICAL=""
if [ "$HOST_FACTS_STATUS" = "ok" ]; then
    while IFS= read -r _hr; do
        [ -n "$_hr" ] || continue
        set -- $_hr
        # skip keyword
        [ "$1" = "host" ] && shift
        _h_primary="$1"; shift
        if [ "$RESOLVED_HOST" = "$_h_primary" ]; then
            HOST_CANONICAL="$_h_primary"; break
        fi
        for _a in "$@"; do
            if [ "$RESOLVED_HOST" = "$_a" ]; then
                HOST_CANONICAL="$_h_primary"; break 2
            fi
        done
    done <<EOF
$HOST_RECORDS
EOF
fi
if [ "$HOST_FACTS_STATUS" = "ok" ] && [ -z "$HOST_CANONICAL" ]; then
    HOST_FACTS_STATUS="unresolved"
fi

# Collect protected paths + roots for the canonical host.
HOST_PROTECTED=""
HOST_ROOTS=""
if [ "$HOST_FACTS_STATUS" = "ok" ]; then
    while IFS= read -r _pr; do
        [ -n "$_pr" ] || continue
        set -- $_pr
        # skip keyword
        [ "$1" = "protected" ] || [ "$1" = "root" ] && shift
        _hosts=""
        while [ $# -gt 0 ]; do
            case "$1" in /*) break ;; esac
            _hosts="$_hosts $1"
            shift
        done
        _path="$*"
        _hosts="${_hosts# }"
        # host keys are SPACE separated - ONE KEY PER TOKEN. A comma is NOT
        # a separator: "nea,mac" is ONE (unknown) key and the key validation
        # above rejects it, so the comma path was UNREACHABLE.
        _match=0
        for _h in $_hosts; do
            if [ "$_h" = "$HOST_CANONICAL" ]; then _match=1; break; fi
            # alias resolution: the key is an ALIAS of the canonical host
            while IFS= read -r _hr2; do
                [ -n "$_hr2" ] || continue
                set -- $_hr2
                [ "$1" = "host" ] && shift
                _prim="$1"; shift
                if [ "$_prim" = "$HOST_CANONICAL" ]; then
                    for _a in "$@"; do
                        if [ "$_a" = "$_h" ]; then _match=1; break 2; fi
                    done
                    if [ "$_h" = "$_prim" ]; then _match=1; break; fi
                fi
            done <<EOF
$HOST_RECORDS
EOF
        done
        if [ "$_match" -eq 1 ]; then
            HOST_PROTECTED="$HOST_PROTECTED$_path
"
        fi
    done <<EOF
$PROTECTED_RECORDS
EOF
    while IFS= read -r _rr; do
        [ -n "$_rr" ] || continue
        set -- $_rr
        [ "$1" = "root" ] && shift
        _hosts=""
        while [ $# -gt 0 ]; do
            case "$1" in /*) break ;; esac
            _hosts="$_hosts $1"
            shift
        done
        _path="$*"
        _hosts="${_hosts# }"
        # host keys are SPACE separated - ONE KEY PER TOKEN (see the
        # protected-collection pass above).
        _match=0
        for _h in $_hosts; do
            if [ "$_h" = "$HOST_CANONICAL" ]; then _match=1; break; fi
            while IFS= read -r _hr2; do
                [ -n "$_hr2" ] || continue
                set -- $_hr2
                [ "$1" = "host" ] && shift
                _prim="$1"; shift
                if [ "$_prim" = "$HOST_CANONICAL" ]; then
                    for _a in "$@"; do
                        if [ "$_a" = "$_h" ]; then _match=1; break 2; fi
                    done
                    if [ "$_h" = "$_prim" ]; then _match=1; break; fi
                fi
            done <<EOF
$HOST_RECORDS
EOF
        done
        if [ "$_match" -eq 1 ]; then
            HOST_ROOTS="$HOST_ROOTS$_path
"
        fi
    done <<EOF
$ROOT_RECORDS
EOF
fi

# restore the shell state the facts block changed (the block above is the
# only place that tokenises records, so the restore happens here)
if [ "$_hf_noglob_was" -eq 0 ]; then set +f; fi
if [ -n "$_hf_ifs_set" ]; then
    IFS="$_hf_ifs_was"
else
    unset IFS
fi
if [ -n "$_hf_lc_set" ]; then
    LC_ALL="$_hf_lc_was"
    export LC_ALL
else
    unset LC_ALL
fi

# restore the positional parameters the facts parser consumed
eval "set -- $_hf_saved_args"

# Empty protected set => fail closed.
if [ "$HOST_FACTS_STATUS" = "ok" ]; then
    _hp_count=$(printf '%s\n' "$HOST_PROTECTED" | sed '/^$/d' | grep -c . || true)
    [ -n "$_hp_count" ] || _hp_count=0
    if [ "$_hp_count" -eq 0 ]; then
        HOST_FACTS_STATUS="empty"
    fi
fi

# Apply host protected set to PROTECTED_LIST.
if [ "$HOST_FACTS_STATUS" = "ok" ]; then
    PROTECTED_LIST="$HOST_PROTECTED"
else
    PROTECTED_LIST=""
fi
PROTECTED_LIST="$PROTECTED_LIST$EXTRA_PROTECTED"

# ---------- resolve roots ----------

if [ "$ROOTS_SET" -eq 1 ]; then
    ROOTS_LIST="$ROOTS_FROM_ARGS"
elif [ -n "${DISK_SWEEP_FENCE_ROOTS:-}" ]; then
    ROOTS_LIST=$(printf '%s\n' "$DISK_SWEEP_FENCE_ROOTS" | tr ':' '\n')
elif [ "$HOST_FACTS_STATUS" = "ok" ]; then
    ROOTS_LIST="$HOST_ROOTS"
else
    ROOTS_LIST=""
fi

# dedup roots
ROOTS_LIST=$(printf '%s\n' "$ROOTS_LIST" | sed '/^$/d' | sort -u)
SRC_ROOTS=$(printf '%s\n' "$ROOTS_LIST" | sed '/^$/d' | grep -c . || true)
[ -n "$SRC_ROOTS" ] || SRC_ROOTS=0

# Host-facts failure => fail closed (global enumeration error).
if [ "$HOST_FACTS_STATUS" != "ok" ]; then
    HAS_ENUM_ERROR=1
fi

# ---------- print-host-facts dump mode ----------
if [ -n "${PRINT_HOST_FACTS_KEY:-}" ]; then
    printf 'status=%s\n' "$HOST_FACTS_STATUS"
    printf 'protected:\n'
    printf '%s\n' "$HOST_PROTECTED" | sed '/^$/d'
    printf 'roots:\n'
    printf '%s\n' "$HOST_ROOTS" | sed '/^$/d'
    printf 'canonical=%s\n' "$HOST_CANONICAL"
    # The dump ALWAYS prints (the operator has to see WHY it failed), but
    # a status other than "ok" IS a failure of the facts resolution: the
    # exit code is the fence's own global-error code (3), never 0.
    if [ "$HOST_FACTS_STATUS" = "ok" ]; then
        exit 0
    fi
    exit 3
fi

# Host-facts integrity: sha256 of the evaluated facts file (best-effort).
HOST_FACTS_SHA=""
if [ -r "$HOST_FACTS_FILE" ]; then
    if command -v sha256sum 2>&1 | grep -q .; then
        HOST_FACTS_SHA=$(sha256sum "$HOST_FACTS_FILE" 2>&1 | cut -d' ' -f1)
    elif command -v shasum 2>&1 | grep -q .; then
        HOST_FACTS_SHA=$(shasum -a 256 "$HOST_FACTS_FILE" 2>&1 | cut -d' ' -f1)
    fi
fi
# validate shape: only accept a 64-hex sha; otherwise unavailable
case "$HOST_FACTS_SHA" in
    *[!0-9a-f]*|"") HOST_FACTS_SHA="unavailable" ;;
esac
[ "${#HOST_FACTS_SHA}" -eq 64 ] || HOST_FACTS_SHA="unavailable"

# ---------- live commissions input ----------
# Env: comma-separated families (for the (a) name convention + declared families).
if [ -n "${DISK_SWEEP_FENCE_LIVE_COMMISSIONS:-}" ]; then
    _lc_env=$(printf '%s' "$DISK_SWEEP_FENCE_LIVE_COMMISSIONS" | tr ',' '\n')
    while IFS= read -r _f; do
        [ -z "$_f" ] && continue
        LIVE_FAMILIES="$LIVE_FAMILIES$_f
"
    done <<EOF
$_lc_env
EOF
fi
# Env file override.
if [ -z "$LIVE_COMMISSIONS_FILE" ] && [ -n "${DISK_SWEEP_FENCE_LIVE_COMMISSIONS_FILE:-}" ]; then
    LIVE_COMMISSIONS_FILE="${DISK_SWEEP_FENCE_LIVE_COMMISSIONS_FILE}"
fi

# LIVE_COMMISSION_WINDOWS: newline records "family<TAB>start<TAB>end(optional)".
LIVE_COMMISSION_WINDOWS=""
if [ -n "$LIVE_COMMISSIONS_FILE" ]; then
    if [ ! -r "$LIVE_COMMISSIONS_FILE" ]; then
        printf 'disk_sweep_fence: live-commissions file unreadable: %s\n' "$LIVE_COMMISSIONS_FILE" >&2
        exit 2
    fi
    while IFS= read -r _ln || [ -n "$_ln" ]; do
        _ln="${_ln%"$_CR"}"
        _trim=$(printf '%s' "$_ln" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        [ -z "$_trim" ] && continue
        case "$_trim" in \#*) continue ;; esac
        # Canonical input is TAB-separated: family<TAB>start<TAB>end(optional).
        # Parse with IFS tab (never awk whitespace split).
        IFS="$_TAB" read -r _f _s _e <<EOF
$_trim
EOF
        [ -n "$_f" ] && [ -n "$_s" ] || { printf 'disk_sweep_fence: malformed live-commission line: %s\n' "$_trim" >&2; exit 2; }
        [ -z "$_e" ] && _e="now"
        # Normalize ISO-ish dates to a form find -newermt accepts:
        # replace T with space and strip trailing Z.
        _sn=$(printf '%s' "$_s" | sed 's/T/ /; s/Z$//')
        _en="$_e"
        [ "$_en" != "now" ] && _en=$(printf '%s' "$_e" | sed 's/T/ /; s/Z$//')
        # validate dates with find
        _vf=$(TZ=UTC find / -maxdepth 0 -newermt "$_sn" 2>&1); _vrc=$?
        if [ "$_vrc" -ne 0 ]; then
            printf 'disk_sweep_fence: malformed live-commission start date: %s\n' "$_s" >&2; exit 2
        fi
        if [ "$_en" != "now" ]; then
            _vf=$(TZ=UTC find / -maxdepth 0 -newermt "$_en" 2>&1); _vrc=$?
            if [ "$_vrc" -ne 0 ]; then
                printf 'disk_sweep_fence: malformed live-commission end date: %s\n' "$_e" >&2; exit 2
            fi
        fi
        LIVE_COMMISSION_WINDOWS="$LIVE_COMMISSION_WINDOWS$_f	$_sn	$_en
"
    done < "$LIVE_COMMISSIONS_FILE"
fi

# ---------- git availability ----------

GIT_MISSING=0
if _git_path=$(command -v git 2>&1) && [ -n "$_git_path" ]; then
    GIT_MISSING=0
else
    GIT_MISSING=1
    HAS_ENUM_ERROR=1
fi

# ---------- discovery + repo set ----------

FAILED_PREFIXES=""
ROOT_STATUS=""
REPO_ROOT_MAP=""
REPOS_LIST=""
# B2: census failures are tracked SEPARATELY so the refusal reason can name
# the census clause (a generic failed-prefix reason would mask it).
CENSUS_UNREADABLE=""
CENSUS_UNRESOLVED=""
CENSUS_UNREADABLE_SEEN=0
CENSUS_UNRESOLVED_ALL=0

# track timeout availability
TIMEOUT_BIN=""
if _timeout_path=$(command -v timeout 2>&1) && [ -n "$_timeout_path" ]; then
    TIMEOUT_BIN="timeout"
else
    TIMEOUT_BIN=""
fi

# process each root
while IFS= read -r root; do
    [ -n "$root" ] || continue
    # resolve the root (symlink-safe) before scanning
    root=$(_normpath "$root")
    [ -n "$root" ] || continue
    if [ ! -d "$root" ] || [ ! -r "$root" ] || [ ! -x "$root" ]; then
        FAILED_PREFIXES="$FAILED_PREFIXES$root
"
        ROOT_STATUS="$ROOT_STATUS$root	failed
"
        HAS_ENUM_ERROR=1
        continue
    fi
    # run find, merging stdout+stderr (wrapped in timeout when available)
    if [ -n "$TIMEOUT_BIN" ]; then
        find_output=$($TIMEOUT_BIN "$DISCOVERY_TIMEOUT" find "$root" -maxdepth "$MAX_DEPTH" -name .git -prune -print 2>&1)
        find_rc=$?
    else
        # NO timeout binary => the discovery CANNOT be bounded => FAIL CLOSED,
        # exactly like the git-listing leg (rc=124). An unbounded scan is
        # never run: the root is marked failed and its candidates are
        # refused.
        find_output=""
        find_rc=124
    fi
    find_git_lines=$(printf '%s\n' "$find_output" | grep -v '^find: ')
    find_err_lines=$(printf '%s\n' "$find_output" | grep '^find: ')
    if [ "$find_rc" -ne 0 ]; then
        # classify the errors
        non_pd=$(printf '%s\n' "$find_err_lines" | grep -v ': Permission denied$' | grep -c .) || non_pd=0
        [ -n "$non_pd" ] || non_pd=0
        extracted=""
        if [ "$non_pd" -eq 0 ]; then
            extracted=$(printf '%s\n' "$find_err_lines" | sed -n 's/^find: //p' | sed -n 's/: Permission denied$//p' | sed "s/^['‘\"]//;s/['’\"]$//")
        fi
        if [ "$non_pd" -gt 0 ] || [ -z "$extracted" ]; then
            # unattributable -> whole root failed
            FAILED_PREFIXES="$FAILED_PREFIXES$root
"
            ROOT_STATUS="$ROOT_STATUS$root	failed
"
            HAS_ENUM_ERROR=1
        else
            FAILED_PREFIXES="$FAILED_PREFIXES$extracted
"
            ROOT_STATUS="$ROOT_STATUS$root	ok
"
        fi
    else
        ROOT_STATUS="$ROOT_STATUS$root	ok
"
    fi
    # collect repos from find hits
    new_entries=$(printf '%s\n' "$find_git_lines" | while IFS= read -r g; do
        [ -n "$g" ] || continue
        # CORRECTION 1: only .git DIRECTORIES are repo roots. A .git FILE is a
        # linked worktree, not a repo root — skip it; its registration is
        # already covered by the repo it belongs to.
        [ -d "$g" ] || continue
        repo=$(dirname "$g")
        printf '%s\t%s\n' "$root" "$repo"
    done)
    REPO_ROOT_MAP="$REPO_ROOT_MAP$new_entries
"
done <<EOF
$ROOTS_LIST
EOF

# explicit --repo
while IFS= read -r r; do
    [ -n "$r" ] || continue
    SRC_REPO_ARGS=$((SRC_REPO_ARGS + 1))
    SRC_REPO_ARGS_REPOS=$((SRC_REPO_ARGS_REPOS + 1))
    REPO_ROOT_MAP="$REPO_ROOT_MAP	$r
"
done <<EOF
$REPO_EXTRA
EOF

# --census
while IFS= read -r cfile; do
    [ -n "$cfile" ] || continue
    if [ ! -r "$cfile" ]; then
        # B2: an unreadable census must NOT narrow the repo set silently.
        # Refuse the affected candidates (HAS_ENUM_ERROR) and leave a note.
        FAILED_PREFIXES="$FAILED_PREFIXES$cfile
"
        CENSUS_UNREADABLE="$CENSUS_UNREADABLE$cfile
"
        CENSUS_UNREADABLE_SEEN=1
        HAS_ENUM_ERROR=1
        printf 'disk_sweep_fence: census unreadable: %s\n' "$cfile" >&2
        continue
    fi
    # Census path extraction: ALL paths, from BOTH forms.
    # The JSON pass used to be GREEDY (one match per line - the LAST "path"
    # key on that line), so a census carrying two objects on one line yielded
    # ONE path and the other was silently dropped. `grep -o` emits EVERY
    # occurrence, one per line.
    # The KV pass is a SECOND FORM, not a fallback: a census that mixes JSON
    # rows and KV rows must contribute BOTH (first-form-wins dropped the KV
    # rows entirely). The two forms are disjoint by construction: the JSON
    # key is QUOTED ("path"), the KV key is not (path= / path:).
    # M2: the KV bracket expression must be [^[:space:],}] - a dropped comma
    # left it UNTERMINATED, GNU sed then failed with an "unterminated 's'
    # command" error, yielded NOTHING, and every non-JSON census degraded
    # to zero paths (=> rc 3).
    json_paths=$(grep -o '"path"[[:space:]]*:[[:space:]]*"[^"]*"' "$cfile" \
        | sed 's/^.*"\([^"]*\)"$/\1/')
    kv_paths=$(grep -o 'path[[:space:]]*[:=][[:space:]]*[^[:space:],}]*' "$cfile" \
        | sed 's/^[^:=]*[:=][[:space:]]*//; s/^"//; s/"$//')
    paths=$(printf '%s\n%s\n' "$json_paths" "$kv_paths" | sed '/^$/d' | sort -u)
    # D3: a census file that is NON-EMPTY but yields ZERO parseable paths is
    # STRUCTURALLY INERT (e.g. a bare path list) - it cannot be evaluated, so
    # it must NOT silently narrow the repo set. Refuse the candidates it
    # could not evaluate. An ABSENT or EMPTY census stays the no-census case.
    if [ -s "$cfile" ] && [ -z "$paths" ]; then
        FAILED_PREFIXES="$FAILED_PREFIXES$cfile
"
        CENSUS_UNRESOLVED="$CENSUS_UNRESOLVED$cfile
"
        CENSUS_UNRESOLVED_ALL=1
        HAS_ENUM_ERROR=1
        printf 'disk_sweep_fence: census yields no parseable paths: %s\n' "$cfile" >&2
        continue
    fi
    SRC_CENSUS_FILES=$((SRC_CENSUS_FILES + 1))
    census_entries=""
    while IFS= read -r p; do
        [ -n "$p" ] || continue
        SRC_CENSUS_PATHS=$((SRC_CENSUS_PATHS + 1))
        # M5: a RELATIVE census path has no guaranteed termination (dirname
        # "." is ".") and no absolute anchor - refuse it.
        case "$p" in
            /*) ;;
            *)
                FAILED_PREFIXES="$FAILED_PREFIXES$p
"
                HAS_ENUM_ERROR=1
                # a relative path cannot be anchored to any candidate, so it
                # affects EVERY candidate (the safe direction)
                CENSUS_UNRESOLVED_ALL=1
                printf 'disk_sweep_fence: census path is relative: %s\n' "$p" >&2
                continue
                ;;
        esac
        cur="$p"
        found_repo=""
        while [ -n "$cur" ] && [ "$cur" != "/" ]; do
            _prev="$cur"
            if [ -d "$cur/.git" ]; then found_repo="$cur"; break; fi
            # linked worktree: .git is a FILE with a gitdir: line
            if [ -f "$cur/.git" ]; then
                # try git -C (read-only, under timeout guard)
                _cd=""
                if [ -n "$TIMEOUT_BIN" ]; then
                    _cd=$($TIMEOUT_BIN 30 git -C "$cur" rev-parse --git-common-dir 2>&1)
                    _rc=$?
                else
                    # no timeout binary: skip the bounded-git attempt; the
                    # gitdir: file-parse fallback below is a bounded read
                    _cd=""
                    _rc=1
                fi
                if [ "$_rc" -eq 0 ] && [ -n "$_cd" ]; then
                    case "$_cd" in /*) ;; *) _cd="$cur/$_cd" ;; esac
                    _cd=$(_normpath "$_cd")
                    found_repo=$(dirname "$_cd")
                    [ -d "$found_repo/.git" ] || found_repo=""
                    break
                fi
                # fallback: parse gitdir: line
                _gd=$(sed -n 's/^gitdir: *//p' "$cur/.git" 2>&1 | head -n 1)
                if [ -n "$_gd" ]; then
                    case "$_gd" in /*) ;; *) _gd="$cur/$_gd" ;; esac
                    _gd=$(_normpath "$_gd")
                    # gitdir points at <repo>/.git/worktrees/<name>; repo is 3 levels up
                    _r1=$(dirname "$_gd")
                    _r2=$(dirname "$_r1")
                    _r3=$(dirname "$_r2")
                    if [ -d "$_r3/.git" ]; then found_repo="$_r3"; break; fi
                fi
                # malformed -> refuse to add (fail closed): stop walking
                break
            fi
            cur=$(dirname "$cur")
            # M5: termination guarantee - dirname("x")=="x" for "." and for a
            # single-component path whose parent does not exist would loop
            # forever; break when the parent equals the current path.
            [ "$cur" = "$_prev" ] && break
        done
        if [ -z "$found_repo" ]; then
            # B2: an unresolvable census path drops a repo from the set -
            # refuse the affected candidates rather than silently narrowing.
            FAILED_PREFIXES="$FAILED_PREFIXES$p
"
            CENSUS_UNRESOLVED="$CENSUS_UNRESOLVED$p
"
            HAS_ENUM_ERROR=1
            printf 'disk_sweep_fence: census unresolved: %s\n' "$p" >&2
            continue
        fi
        SRC_CENSUS_REPOS=$((SRC_CENSUS_REPOS + 1))
        census_entries="$census_entries	$found_repo
"
    done <<EOF
$paths
EOF
    REPO_ROOT_MAP="$REPO_ROOT_MAP$census_entries"
done <<EOF
$CENSUS_LIST
EOF

# dedup REPO_ROOT_MAP by repo (second field), keep first
REPO_ROOT_MAP=$(printf '%s\n' "$REPO_ROOT_MAP" | awk -F'\t' 'NF>=2 && $2!="" { if (!seen[$2]++) print }')

# build REPOS_LIST from REPO_ROOT_MAP
REPOS_LIST=$(printf '%s\n' "$REPO_ROOT_MAP" | cut -f2)

# ---------- test each repo ----------

REG_WORKTREES=""
REPO_COUNT_CACHE=""

while IFS= read -r line; do
    [ -n "$line" ] || continue
    root=$(printf '%s' "$line" | cut -f1)
    repo=$(printf '%s' "$line" | cut -f2)
    [ -n "$repo" ] || continue
    # test the repo
    out=""
    rc=0
    if [ "$GIT_MISSING" -eq 1 ]; then
        rc=1
    elif [ -z "$TIMEOUT_BIN" ]; then
        # timeout missing -> fail closed (rc=124), exactly like the discovery
        # leg: no timeout binary means no bounded execution.
        out=""
        rc=124
    else
        out=$($TIMEOUT_BIN 30 git -C "$repo" worktree list --porcelain 2>&1)
        rc=$?
    fi
    if [ "$rc" -ne 0 ]; then
        # repo failed
        if [ -n "$root" ]; then
            ROOT_STATUS=$(printf '%s\n' "$ROOT_STATUS" | awk -F'\t' -v r="$root" 'BEGIN{OFS="\t"} { if ($1==r) $2="failed"; print }')
            HAS_ENUM_ERROR=1
        else
            FAILED_PREFIXES="$FAILED_PREFIXES$repo
"
            HAS_ENUM_ERROR=1
        fi
        REPO_COUNT_CACHE="$REPO_COUNT_CACHE$repo	REFUSED_ENUMERATION_ERROR
"
    else
        # collect worktree paths
        wt_lines=$(printf '%s\n' "$out" | sed -n 's/^worktree //p')
        # malformed porcelain (no worktree lines) -> fail closed
        if [ -z "$wt_lines" ]; then
            if [ -n "$root" ]; then
                ROOT_STATUS=$(printf '%s\n' "$ROOT_STATUS" | awk -F'\t' -v r="$root" 'BEGIN{OFS="\t"} { if ($1==r) $2="failed"; print }')
                HAS_ENUM_ERROR=1
            else
                FAILED_PREFIXES="$FAILED_PREFIXES$repo
"
                HAS_ENUM_ERROR=1
            fi
            REPO_COUNT_CACHE="$REPO_COUNT_CACHE$repo	REFUSED_ENUMERATION_ERROR
"
        else
            REG_WORKTREES="$REG_WORKTREES$wt_lines
"
            cnt=$(printf '%s\n' "$out" | grep -c '^worktree ') || true
            [ -n "$cnt" ] || cnt=0
            REPO_COUNT_CACHE="$REPO_COUNT_CACHE$repo	$cnt
"
        fi
    fi
done <<EOF
$REPO_ROOT_MAP
EOF

# dedup REG_WORKTREES
REG_WORKTREES=$(printf '%s\n' "$REG_WORKTREES" | sed '/^$/d' | sort -u)

# Pre-normalise the membership and protected sets ONCE, in BOTH forms (as
# written / resolved). The per-candidate path then normalises only the
# candidate, so the dual-form evaluation stays cheap. --repos classifies no
# candidates, so it skips this work entirely.
REG_WORKTREES_LEX=""
REG_WORKTREES_RES=""
PROTECTED_LEX=""
PROTECTED_RES=""
if [ "$MODE" != "--repos" ]; then
    while IFS= read -r _nw; do
        [ -n "$_nw" ] || continue
        _nl=$(_normlex "$_nw")
        [ -n "$_nl" ] && REG_WORKTREES_LEX="$REG_WORKTREES_LEX$_nl
"
        _nr=$(_normpath "$_nw")
        [ -n "$_nr" ] && REG_WORKTREES_RES="$REG_WORKTREES_RES$_nr
"
    done <<EOF
$REG_WORKTREES
EOF
    while IFS= read -r _nw; do
        [ -n "$_nw" ] || continue
        _nl=$(_normlex "$_nw")
        [ -n "$_nl" ] && PROTECTED_LEX="$PROTECTED_LEX$_nl
"
        _nr=$(_normpath "$_nw")
        [ -n "$_nr" ] && PROTECTED_RES="$PROTECTED_RES$_nr
"
    done <<EOF
$PROTECTED_LIST
EOF
fi

# derived counts (CORRECTION 1): repo count + registered worktrees under /tmp
REPO_COUNT=$(printf '%s\n' "$REPOS_LIST" | sed '/^$/d' | sort -u | grep -c . || true)
[ -n "$REPO_COUNT" ] || REPO_COUNT=0
# B1: an EMPTY repo set is unguarded -> refuse EVERY candidate, never "there
# was nothing to refuse". (exit 3 via HAS_ENUM_ERROR.)
NO_REPO_SET=0
if [ "$REPO_COUNT" -eq 0 ]; then
    NO_REPO_SET=1
    HAS_ENUM_ERROR=1
fi
TMP_COUNT=0
while IFS= read -r _wt; do
    [ -n "$_wt" ] || continue
    _nt=$(_normlex "$_wt")
    case "$_nt" in /tmp|/tmp/*) TMP_COUNT=$((TMP_COUNT + 1)) ;; esac
done <<EOF
$REG_WORKTREES
EOF

# ---------- emit derived repo set to stderr (for classify/actions-lines) or stdout (repos) ----------

_emit_summary() {
    printf '# repos: %s\n' "$REPO_COUNT" >&2
    printf '# registered worktrees under /tmp: %s\n' "$TMP_COUNT" >&2
    printf '# discovery timeout: %s\n' "$DISCOVERY_TIMEOUT" >&2
}

_emit_repos() {
    # prints "<repo>\t<count>" per repo, reusing the cached listing from the
    # discovery phase (no second git worktree list, no git stderr leak).
    printf '%s\n' "$REPO_COUNT_CACHE" | awk -F'\t' 'NF>=2 && $1!="" && !seen[$1]++ { print }'
}

if [ "$MODE" = "--repos" ]; then
    _emit_repos
    _emit_summary
    if [ "$HAS_ENUM_ERROR" -eq 1 ]; then
        # M6: --repos must not exit 0 when a repo listing failed.
        exit 3
    fi
    exit 0
fi

# For classify/actions-lines: repo set goes to stderr
_emit_repos >&2
_emit_summary >&2

# ---------- live-commission helpers ----------
LSOFF_BIN=""
if _lsof_path=$(command -v lsof 2>&1) && [ -n "$_lsof_path" ]; then
    LSOFF_BIN="$_lsof_path"
fi

_held_open() {
    # $1 = path. Returns 0 if held open by a process (or fail-closed unknown).
    if [ -z "$LSOFF_BIN" ]; then
        # lsof unavailable => fail closed: treat as held.
        return 0
    fi
    if [ -z "$TIMEOUT_BIN" ]; then
        # no timeout binary => fail closed (F5 pattern)
        return 0
    fi
    _ho_out=$($TIMEOUT_BIN ${DISK_SWEEP_FENCE_LSOFF_TIMEOUT:-10} "$LSOFF_BIN" +D "$1" 2>&1)
    _ho_rc=$?
    if [ "$_ho_rc" -eq 124 ]; then
        # timeout => fail closed: treat as held
        return 0
    fi
    if [ "$_ho_rc" -ge 2 ]; then
        # lsof errored => fail closed: treat as held.
        return 0
    fi
    if [ -n "$_ho_out" ]; then
        return 0
    fi
    return 1
}

# _is_live_commission sets global _LC_REASON (empty if not live) and returns 0 if live.
#   $1 = the candidate as written, $2 = its LEXICAL form, $3 = its RESOLVED form.
# The RESOLVED form is what the filesystem SEES: a candidate whose ".."
# crosses a SYMLINK resolves to a DIFFERENT subtree than its lexical form
# (the kernel follows the symlink BEFORE it applies "..", while _normlex
# pops ".." textually), so the subtree a sweep would really touch is the
# RESOLVED one. The (c) window scan therefore targets the RESOLVED
# subtree; the (a) family match and the (b) name-mate check are evaluated
# against BOTH forms, so nothing that used to be kept is now dropped
# (fail-safe direction: a keep is never traded for a clear).
_LC_REASON=""
_is_live_commission() {
    _LC_REASON=""
    _lc_cand="$2"
    _lc_cand_res="$3"
    if [ -z "$_lc_cand" ]; then _lc_cand=$(_normlex "$1"); fi
    if [ -z "$_lc_cand_res" ]; then _lc_cand_res=$(_normpath "$1"); fi
    # (a) default name convention *-live-* on any component/basename, ALWAYS ON.
    if _lc_family_hit "$_lc_cand" || _lc_family_hit "$_lc_cand_res"; then
        _LC_REASON="live_commission_family"
        return 0
    fi
    # (b) name-mate sibling held open.
    if _lc_name_mate_held "$_lc_cand" || _lc_name_mate_held "$_lc_cand_res"; then
        _LC_REASON="live_commission_open_handle"
        return 0
    fi
    # (c) any entry in subtree modified within a declared window. The
    # RESOLVED subtree is scanned FIRST (that is the subtree the sweep
    # would really touch); the lexical subtree is scanned afterwards, so a
    # keep that used to hold still holds.
    if _lc_window_hit "$_lc_cand_res" "$_lc_cand" "$_lc_cand_res"; then
        _LC_REASON="live_commission_recent_write"
        return 0
    fi
    if [ "$_lc_cand" != "$_lc_cand_res" ]; then
        if _lc_window_hit "$_lc_cand" "$_lc_cand" "$_lc_cand_res"; then
            _LC_REASON="live_commission_recent_write"
            return 0
        fi
    fi
    return 1
}

# (a) helper: $1 = a path form; 0 when the form carries a live-commission
# family token on any component or the *-live-* name convention.
_lc_family_hit() {
    local _lf_path _lf_comp _lf_fam _lf_hit _lf_oldifs
    _lf_path="$1"
    [ -n "$_lf_path" ] || return 1
    _lf_hit=0
    _lf_oldifs="$IFS"
    IFS=/
    for _lf_comp in $_lf_path; do
        [ -n "$_lf_comp" ] || continue
        case "$_lf_comp" in
            *-live-*) _lf_hit=1 ;;
        esac
        # declared families: substring match
        while IFS= read -r _lf_fam; do
            [ -n "$_lf_fam" ] || continue
            case "$_lf_comp" in
                *"$_lf_fam"*) _lf_hit=1 ;;
            esac
        done <<EOF
$LIVE_FAMILIES
EOF
    done
    IFS="$_lf_oldifs"
    [ "$_lf_hit" -eq 1 ]
}

# (b) helper: $1 = a path form; 0 when a name-mate sibling of the
# candidate is a live-commission family AND is held open by a process.
_lc_name_mate_held() {
    local _ln_cand _ln_parent _ln_base _ln_stem _ln_sib _ln_sib_base _ln_sib_stem _ln_sib_live _ln_fam
    _ln_cand="$1"
    [ -n "$_ln_cand" ] || return 1
    _ln_parent=$(dirname "$_ln_cand")
    _ln_base="${_ln_cand##*/}"
    # stem = remove last hyphen token if *-live-*, else whole
    _ln_stem="$_ln_base"
    case "$_ln_base" in
        *-live-*) _ln_stem="${_ln_base%-*}" ;;
    esac
    [ -d "$_ln_parent" ] || return 1
    while IFS= read -r _ln_sib; do
        [ -n "$_ln_sib" ] || continue
        [ -e "$_ln_sib" ] || continue
        _ln_sib="$(_normlex "$_ln_sib")"
        _ln_sib_base="${_ln_sib##*/}"
        [ "$_ln_sib_base" = "$_ln_base" ] && continue
        # name-mate: shares stem
        _ln_sib_stem="$_ln_sib_base"
        case "$_ln_sib_base" in
            *-live-*) _ln_sib_stem="${_ln_sib_base%-*}" ;;
        esac
        [ "$_ln_sib_stem" = "$_ln_stem" ] || continue
        # sibling must be a live-commission family
        _ln_sib_live=0
        case "$_ln_sib_base" in *-live-*) _ln_sib_live=1 ;; esac
        if [ "$_ln_sib_live" -eq 0 ]; then
            _ln_sib_live=0
            while IFS= read -r _ln_fam; do
                [ -n "$_ln_fam" ] || continue
                case "$_ln_sib_base" in *"$_ln_fam"*) _ln_sib_live=1 ;; esac
            done <<EOF
$LIVE_FAMILIES
EOF
        fi
        [ "$_ln_sib_live" -eq 1 ] || continue
        if _held_open "$_ln_sib"; then
            return 0
        fi
    done <<EOF
$(find "$_ln_parent" -maxdepth 1 -name "$_ln_stem-*" 2>&1)
EOF
    return 1
}

# (c) helper: $1 = the subtree root to scan, $2 = the candidate's LEXICAL
# form, $3 = the candidate's RESOLVED form; 0 when the subtree carries an
# entry inside a declared commission window (a scan failure counts as a
# hit - fail closed).
_lc_window_hit() {
    local _lw_root _lw_lex _lw_res _lw_line _lw_fam _lw_start _lw_end _lw_out _lw_rc _lw_match
    _lw_root="$1"
    _lw_lex="$2"
    _lw_res="$3"
    [ -n "$_lw_root" ] || return 1
    if [ ! -e "$_lw_root" ]; then return 1; fi
    while IFS= read -r _lw_line; do
        [ -n "$_lw_line" ] || continue
        _lw_fam=$(printf '%s' "$_lw_line" | cut -f1)
        _lw_start=$(printf '%s' "$_lw_line" | cut -f2)
        _lw_end=$(printf '%s' "$_lw_line" | cut -f3)
        [ -n "$_lw_fam" ] && [ -n "$_lw_start" ] || continue
        # Scope this window to its family: only candidates whose path
        # contains the declared family token, or *-live-* name-mates - in
        # EITHER form (the lexical and the resolved one).
        _lw_match=0
        case "$_lw_lex" in *"$_lw_fam"*) _lw_match=1 ;; esac
        case "${_lw_lex##*/}" in *-live-*) _lw_match=1 ;; esac
        case "$_lw_res" in *"$_lw_fam"*) _lw_match=1 ;; esac
        case "${_lw_res##*/}" in *-live-*) _lw_match=1 ;; esac
        [ "$_lw_match" -eq 1 ] || continue
        if [ -z "$TIMEOUT_BIN" ]; then
            _lw_rc=124
            _lw_out=""
        elif [ "$_lw_end" = "now" ]; then
            # no upper bound
            _lw_out=$($TIMEOUT_BIN ${DISK_SWEEP_FENCE_LSOFF_TIMEOUT:-10} env TZ=UTC find "$_lw_root" -newermt "$_lw_start" -print 2>&1)
            _lw_rc=$?
        else
            _lw_out=$($TIMEOUT_BIN ${DISK_SWEEP_FENCE_LSOFF_TIMEOUT:-10} env TZ=UTC find "$_lw_root" -newermt "$_lw_start" ! -newermt "$_lw_end" -print 2>&1)
            _lw_rc=$?
        fi
        if [ "$_lw_rc" -ne 0 ]; then
            # any non-zero exit (incl. timeout 124, 137, ...) => fail closed (hit)
            return 0
        fi
        if [ -n "$_lw_out" ]; then
            return 0
        fi
    done <<EOF
$LIVE_COMMISSION_WINDOWS
EOF
    return 1
}

# ---------- classify candidates ----------

# B3/B4: ingest WHOLE LINES (no awk "$1" truncation at whitespace) and strip
# a CR from CRLF candidate files. A path that cannot be parsed is not a clear.
CANDIDATES=$(tr -d '\r' < "$CANDIDATES_FILE")

# MINOR 4: the CANDIDATE-SET DIGEST. A reader recomputes it from the
# candidate file and proves the fence saw exactly that set - that is what
# makes "BOUND vs PRESENT" checkable at the reader layer. It is the digest
# of the AS-WRITTEN lines (CR stripped, empty lines dropped), sorted and
# de-duplicated, so it does not depend on the order of the file. Computed
# through a pipe - the fence creates NO temp file.
CAND_SET_DIGEST="unavailable"
if _sha_path=$(command -v sha256sum 2>&1) && [ -n "$_sha_path" ]; then
    _cand_digest=$(printf '%s\n' "$CANDIDATES" | sed '/^$/d' | sort -u | sha256sum)
    case "$_cand_digest" in
        [0-9a-f][0-9a-f]*) CAND_SET_DIGEST="sha256:${_cand_digest%% *}" ;;
    esac
fi

# timestamp
TS=$(date -u +%Y-%m-%dT%H:%M:%SZ) || TS='1970-01-01T00:00:00Z'

# We'll accumulate stdout output
if [ "$MODE" = "--classify" ]; then
    printf 'F4_registration\treason\tpath\n'
    # receipt counters (one per emitted reason; fork-free, no eval)
    RC_CANDS=0
    RC_OK=0
    RC_REFUSED=0
    RC_PP=0; RC_GIF=0; RC_REG=0; RC_RWT=0; RC_RWA=0; RC_NRS=0; RC_CU=0; RC_CUR=0
    RC_GM=0; RC_NRA=0; RC_EF=0; RC_RDF=0; RC_HF=0; RC_LC=0
    while IFS= read -r cand; do
        [ -n "$cand" ] || continue
        verdict="FENCE_OK"
        reason="ok"
        # the candidate's TWO forms, computed ONCE into distinct variables
        # (the loop variable `cand` itself is never modified)
        cand_lex=$(_normlex "$cand")
        cand_res=$(_normpath "$cand")
        # 0. protected set (early) - evaluated against BOTH the as-written
        #    (lexical) and the resolved (symlink-following) form of P, so a
        #    symlink pointing INTO a protected path is refused.
        if _is_protected "$cand" lex "$cand_lex" || _is_protected "$cand" res "$cand_res"; then
            verdict="REFUSED_PROTECTED"
            reason="protected_path"
        fi
        # 0b. host facts unresolved/empty/malformed => fail closed
        if [ "$verdict" = "FENCE_OK" ] && [ "$HOST_FACTS_STATUS" != "ok" ]; then
            verdict="REFUSED_HOST_UNRESOLVED"
            reason="host_facts_unresolved"
        fi
        # 1. enumeration error
        # B1: an EMPTY repo set refuses EVERY candidate (never "there was
        # nothing to refuse"). Checked AFTER git_missing, which is the more
        # specific root cause.
        if [ "$verdict" = "FENCE_OK" ] && [ "$NO_REPO_SET" -eq 1 ] && [ "$GIT_MISSING" -eq 0 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:no_repo_set"
        fi
        # B2: a census failure refuses the candidates it could not evaluate
        # (the reason names the census clause; a generic enumeration reason
        # would mask it). An UNREADABLE census affects EVERY candidate.
        if [ "$verdict" = "FENCE_OK" ] && [ "$CENSUS_UNREADABLE_SEEN" -eq 1 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:census_unreadable"
        fi
        if [ "$verdict" = "FENCE_OK" ] && [ "$CENSUS_UNRESOLVED_ALL" -eq 1 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:census_unresolved"
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            while IFS= read -r _cf; do
                [ -n "$_cf" ] || continue
                case "$cand_lex" in "$_cf"|"$_cf"/*)
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:census_unreadable"
                    break ;;
                esac
            done <<EOF
$CENSUS_UNREADABLE
EOF
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            while IFS= read -r _cf; do
                [ -n "$_cf" ] || continue
                case "$cand_lex" in "$_cf"|"$_cf"/*)
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:census_unresolved"
                    break ;;
                esac
                case "$cand_res" in "$_cf"|"$_cf"/*)
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:census_unresolved"
                    break ;;
                esac
            done <<EOF
$CENSUS_UNRESOLVED
EOF
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            if [ "$GIT_MISSING" -eq 1 ]; then
                verdict="REFUSED_ENUMERATION_ERROR"
                reason="enumeration_error:git_missing"
            else
                msr=$(_most_specific_root "$cand")
                if [ -z "$msr" ]; then
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:not_root_attributed"
                else
                    root_failed=0
                    st=$(_root_status "$msr")
                    # B5: an unknown root REFUSES (never defaults to "ok")
                    if [ "$st" != "ok" ]; then root_failed=1; fi
                    prefix_failed=0
                    if _is_failed_prefix "$cand"; then prefix_failed=1; fi
                    if [ "$root_failed" -eq 1 ] || [ "$prefix_failed" -eq 1 ]; then
                        verdict="REFUSED_ENUMERATION_ERROR"
                        if [ "$prefix_failed" -eq 1 ]; then
                            reason="enumeration_error:enumeration_failed"
                        else
                            reason="enumeration_error:root_discovery_failed"
                        fi
                    fi
                fi
            fi
        fi
        # 2. linked worktree (.git is a regular file)
        if [ "$verdict" = "FENCE_OK" ]; then
            if [ -f "$cand/.git" ] && [ ! -d "$cand/.git" ]; then
                verdict="REFUSED_LINKED_WORKTREE"
                reason="git_is_file"
            fi
        fi
        # 3. registered worktree
        if [ "$verdict" = "FENCE_OK" ]; then
            # membership is evaluated against BOTH forms: the as-written
            # form (what the candidate table names) and the resolved form
            # (what the filesystem SEES) - an escaping symlink under a
            # registered worktree must not slip through.
            if _is_registered "$cand" lex "$cand_lex" || _is_registered "$cand" res "$cand_res"; then
                verdict="REFUSED_REGISTERED_WORKTREE"
                reason="registered_worktree"
            fi
        fi
        # 3a. M1: the candidate is an ANCESTOR of a registered worktree - it
        #     CONTAINS that worktree, so a sweep of the container destroys
        #     what it contains. Live shape: /home/nea/Code/opensource-projects
        #     holds 7 registered MAIN checkouts. The comparison is
        #     component-wise (the registered path starts with `cand + "/"`),
        #     so a raw string prefix never matches.
        if [ "$verdict" = "FENCE_OK" ]; then
            if _is_ancestor_of_registered "$cand" lex "$cand_lex" \
               || _is_ancestor_of_registered "$cand" res "$cand_res"; then
                verdict="REFUSED_REGISTERED_WORKTREE"
                reason="registered_worktree_ancestor"
            fi
        fi
        # 3b. D1: inside a repo working tree (DISCOVERY-INDEPENDENT). A `.git`
        #    ENTRY (a DIRECTORY for a main worktree, a FILE for a LINKED
        #    worktree) in any ancestor (including the candidate itself) means
        #    the candidate is at or under a repository's WORKING TREE - and a
        #    repo's main worktree IS a registered worktree of that repo. It
        #    MUST NOT be cleared, whether or not discovery derived that repo.
        #    Evaluated AFTER the linked-worktree clause (the worktree ROOT
        #    keeps the more specific `git_is_file` reason) and AFTER the
        #    registry clauses (a repo the fence DID derive keeps the more
        #    specific `registered_worktree` reason).
        if [ "$verdict" = "FENCE_OK" ]; then
            if _inside_repo_worktree "$cand_lex" "$cand_res"; then
                verdict="REFUSED_REGISTERED_WORKTREE"
                reason="repo_working_tree"
            fi
        fi
        # 3c. LIVE COMMISSION hard-keep: applies to EVERY candidate.
        if [ "$verdict" = "FENCE_OK" ]; then
            if _is_live_commission "$cand" "$cand_lex" "$cand_res"; then
                verdict="REFUSED_LIVE_COMMISSION"
                reason=$_LC_REASON
                [ -n "$reason" ] || reason="live_commission"
            fi
        fi
        case "$verdict" in
            REFUSED_ENUMERATION_ERROR|REFUSED_HOST_UNRESOLVED) HAS_ENUM_ERROR=1 ;;
            REFUSED_PROTECTED|REFUSED_LINKED_WORKTREE|REFUSED_REGISTERED_WORKTREE|REFUSED_LIVE_COMMISSION) HAS_REFUSAL=1 ;;
        esac
        RC_CANDS=$((RC_CANDS + 1))
        if [ "$verdict" = "FENCE_OK" ]; then
            RC_OK=$((RC_OK + 1))
        else
            RC_REFUSED=$((RC_REFUSED + 1))
        fi
        case "$reason" in
            ok) : ;;  # FENCE_OK is already counted above
            protected_path) RC_PP=$((RC_PP + 1)) ;;
            git_is_file) RC_GIF=$((RC_GIF + 1)) ;;
            registered_worktree) RC_REG=$((RC_REG + 1)) ;;
            registered_worktree_ancestor) RC_RWA=$((RC_RWA + 1)) ;;
            repo_working_tree) RC_RWT=$((RC_RWT + 1)) ;;
            live_commission|live_commission_family|live_commission_open_handle|live_commission_recent_write) RC_LC=$((RC_LC + 1)) ;;
            host_facts_unresolved) RC_HF=$((RC_HF + 1)) ;;
            enumeration_error:no_repo_set) RC_NRS=$((RC_NRS + 1)) ;;
            enumeration_error:census_unreadable) RC_CU=$((RC_CU + 1)) ;;
            enumeration_error:census_unresolved) RC_CUR=$((RC_CUR + 1)) ;;
            enumeration_error:git_missing) RC_GM=$((RC_GM + 1)) ;;
            enumeration_error:not_root_attributed) RC_NRA=$((RC_NRA + 1)) ;;
            enumeration_error:enumeration_failed) RC_EF=$((RC_EF + 1)) ;;
            enumeration_error:root_discovery_failed) RC_RDF=$((RC_RDF + 1)) ;;
        esac
        printf '%s\t%s\t%s\n' "$verdict" "$reason" "$cand"
    done <<EOF
$CANDIDATES
EOF
    # MINOR 1: an EMPTY candidate set is "NOTHING WAS CHECKED", never
    # "everything is clear". The fence exits 3 (an enumeration error) and
    # says so LOUDLY on stderr and in the receipt - a silent exit 0 with
    # "# candidates=0" is false-clear-adjacent.
    if [ "$RC_CANDS" -eq 0 ]; then
        HAS_ENUM_ERROR=1
        printf 'disk_sweep_fence: candidates file is EMPTY - nothing was checked (refusing)\n' >&2
        printf '# enumeration_error=empty_candidate_set\n'
    fi
    # ---------- self-describing receipt (STDOUT; after the rows) ----------
    printf '# candidates=%s\n' "$RC_CANDS"
    printf '# refused=%s\n' "$RC_REFUSED"
    printf '# refused_by_reason: protected_path=%s git_is_file=%s registered_worktree=%s registered_worktree_ancestor=%s repo_working_tree=%s live_commission=%s host_facts_unresolved=%s enumeration_error:no_repo_set=%s enumeration_error:census_unreadable=%s enumeration_error:census_unresolved=%s enumeration_error:git_missing=%s enumeration_error:not_root_attributed=%s enumeration_error:enumeration_failed=%s enumeration_error:root_discovery_failed=%s\n' \
        "$RC_PP" "$RC_GIF" "$RC_REG" "$RC_RWA" "$RC_RWT" "$RC_LC" "$RC_HF" "$RC_NRS" "$RC_CU" "$RC_CUR" "$RC_GM" "$RC_NRA" "$RC_EF" "$RC_RDF"
    printf '# fence_ok=%s\n' "$RC_OK"
    printf '# repos=%s\n' "$REPO_COUNT"
    # MINOR 4: the receipt carries the TIMESTAMP, the CANDIDATES-FILE path and
    # the CANDIDATE-SET DIGEST - the digest is what makes "BOUND vs PRESENT"
    # provable AT THE READER LAYER: a reader recomputes it from the candidate
    # file and proves the fence saw exactly that set.
    printf '# timestamp=%s\n' "$TS"
    printf '# host_facts_sha256=%s\n' "$HOST_FACTS_SHA"
    printf '# candidates-file=%s\n' "$CANDIDATES_FILE"
    printf '# candidate-set-digest=%s\n' "$CAND_SET_DIGEST"
    printf '# sources: roots=%s census_files=%s census_paths=%s census_repos=%s repo_args=%s repo_args_repos=%s\n' \
        "$SRC_ROOTS" "$SRC_CENSUS_FILES" "$SRC_CENSUS_PATHS" "$SRC_CENSUS_REPOS" "$SRC_REPO_ARGS" "$SRC_REPO_ARGS_REPOS"
    printf '# discovery-timeout=%s\n' "$DISCOVERY_TIMEOUT"
    printf '# flags:'
    while IFS= read -r _r; do
        [ -n "$_r" ] || continue
        printf ' --root %s' "$_r"
    done <<EOF
$ROOTS_LIST
EOF
    printf ' --max-depth %s' "$MAX_DEPTH"
    while IFS= read -r _cf; do
        [ -n "$_cf" ] || continue
        printf ' --census %s' "$_cf"
    done <<EOF
$CENSUS_LIST
EOF
    while IFS= read -r _ra; do
        [ -n "$_ra" ] || continue
        printf ' --repo %s' "$_ra"
    done <<EOF
$REPO_EXTRA
EOF
    while IFS= read -r _pp; do
        [ -n "$_pp" ] || continue
        printf ' --protected %s' "$_pp"
    done <<EOF
$PROTECTED_LIST
EOF
    printf '\n'
else
    # --actions-lines: only refusals
    AC_CANDS=0
    while IFS= read -r cand; do
        [ -n "$cand" ] || continue
        AC_CANDS=$((AC_CANDS + 1))
        verdict="FENCE_OK"
        reason="ok"
        # B1: an empty repo set refuses EVERY candidate (no_repo_set)
        if [ "$NO_REPO_SET" -eq 1 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:no_repo_set"
        fi
        # the candidate's TWO forms, computed ONCE into distinct variables
        # (the loop variable `cand` itself is never modified)
        cand_lex=$(_normlex "$cand")
        cand_res=$(_normpath "$cand")
        # 0. protected set (early) - evaluated against BOTH the as-written
        #    (lexical) and the resolved (symlink-following) form of P, so a
        #    symlink pointing INTO a protected path is refused.
        if _is_protected "$cand" lex "$cand_lex" || _is_protected "$cand" res "$cand_res"; then
            verdict="REFUSED_PROTECTED"
            reason="protected_path"
        fi
        if [ "$verdict" = "FENCE_OK" ] && [ "$HOST_FACTS_STATUS" != "ok" ]; then
            verdict="REFUSED_HOST_UNRESOLVED"
            reason="host_facts_unresolved"
        fi
        # B1: an EMPTY repo set refuses EVERY candidate (never "there was
        # nothing to refuse"). Checked AFTER git_missing, which is the more
        # specific root cause.
        if [ "$verdict" = "FENCE_OK" ] && [ "$NO_REPO_SET" -eq 1 ] && [ "$GIT_MISSING" -eq 0 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:no_repo_set"
        fi
        # B2: a census failure refuses the candidates it could not evaluate
        # (the reason names the census clause; a generic enumeration reason
        # would mask it). An UNREADABLE census affects EVERY candidate.
        if [ "$verdict" = "FENCE_OK" ] && [ "$CENSUS_UNREADABLE_SEEN" -eq 1 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:census_unreadable"
        fi
        if [ "$verdict" = "FENCE_OK" ] && [ "$CENSUS_UNRESOLVED_ALL" -eq 1 ]; then
            verdict="REFUSED_ENUMERATION_ERROR"
            reason="enumeration_error:census_unresolved"
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            while IFS= read -r _cf; do
                [ -n "$_cf" ] || continue
                case "$cand_lex" in "$_cf"|"$_cf"/*)
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:census_unreadable"
                    break ;;
                esac
            done <<EOF
$CENSUS_UNREADABLE
EOF
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            while IFS= read -r _cf; do
                [ -n "$_cf" ] || continue
                case "$cand_lex" in "$_cf"|"$_cf"/*)
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:census_unresolved"
                    break ;;
                esac
                case "$cand_res" in "$_cf"|"$_cf"/*)
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:census_unresolved"
                    break ;;
                esac
            done <<EOF
$CENSUS_UNRESOLVED
EOF
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            if [ "$GIT_MISSING" -eq 1 ]; then
                verdict="REFUSED_ENUMERATION_ERROR"
                reason="enumeration_error:git_missing"
            else
                msr=$(_most_specific_root "$cand")
                if [ -z "$msr" ]; then
                    verdict="REFUSED_ENUMERATION_ERROR"
                    reason="enumeration_error:not_root_attributed"
                else
                    root_failed=0
                    st=$(_root_status "$msr")
                    # B5: an unknown root REFUSES (never defaults to "ok")
                    if [ "$st" != "ok" ]; then root_failed=1; fi
                    prefix_failed=0
                    if _is_failed_prefix "$cand"; then prefix_failed=1; fi
                    if [ "$root_failed" -eq 1 ] || [ "$prefix_failed" -eq 1 ]; then
                        verdict="REFUSED_ENUMERATION_ERROR"
                        if [ "$prefix_failed" -eq 1 ]; then
                            reason="enumeration_error:enumeration_failed"
                        else
                            reason="enumeration_error:root_discovery_failed"
                        fi
                    fi
                fi
            fi
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            if [ -f "$cand/.git" ] && [ ! -d "$cand/.git" ]; then
                verdict="REFUSED_LINKED_WORKTREE"
                reason="git_is_file"
            fi
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            # membership is evaluated against BOTH forms: the as-written
            # form (what the candidate table names) and the resolved form
            # (what the filesystem SEES) - an escaping symlink under a
            # registered worktree must not slip through.
            if _is_registered "$cand" lex "$cand_lex" || _is_registered "$cand" res "$cand_res"; then
                verdict="REFUSED_REGISTERED_WORKTREE"
                reason="registered_worktree"
            fi
        fi
        # 3a. M1: the candidate is an ANCESTOR of a registered worktree - it
        #     CONTAINS that worktree, so a sweep of the container destroys
        #     what it contains.
        if [ "$verdict" = "FENCE_OK" ]; then
            if _is_ancestor_of_registered "$cand" lex "$cand_lex" \
               || _is_ancestor_of_registered "$cand" res "$cand_res"; then
                verdict="REFUSED_REGISTERED_WORKTREE"
                reason="registered_worktree_ancestor"
            fi
        fi
        # D1: inside a repo working tree (DISCOVERY-INDEPENDENT)
        if [ "$verdict" = "FENCE_OK" ]; then
            if _inside_repo_worktree "$cand_lex" "$cand_res"; then
                verdict="REFUSED_REGISTERED_WORKTREE"
                reason="repo_working_tree"
            fi
        fi
        if [ "$verdict" = "FENCE_OK" ]; then
            if _is_live_commission "$cand" "$cand_lex" "$cand_res"; then
                verdict="REFUSED_LIVE_COMMISSION"
                reason=$_LC_REASON
                [ -n "$reason" ] || reason="live_commission"
            fi
        fi
        # only refusals
        if [ "$verdict" != "FENCE_OK" ]; then
            case "$verdict" in
                REFUSED_ENUMERATION_ERROR|REFUSED_HOST_UNRESOLVED) HAS_ENUM_ERROR=1 ;;
                REFUSED_PROTECTED|REFUSED_LINKED_WORKTREE|REFUSED_REGISTERED_WORKTREE|REFUSED_LIVE_COMMISSION) HAS_REFUSAL=1 ;;
            esac
            printf '%s FENCE class=%s path=%s verdict=%s reason=%s\n' "$TS" "$CLASS_LABEL" "$cand" "$verdict" "$reason"
        fi
    done <<EOF
$CANDIDATES
EOF
    # MINOR 1: an EMPTY candidate set is "NOTHING WAS CHECKED", never
    # "everything is clear" - the actions-lines mode refuses the same way
    # (exit 3 + a loud stderr line).
    if [ "$AC_CANDS" -eq 0 ]; then
        HAS_ENUM_ERROR=1
        printf 'disk_sweep_fence: candidates file is EMPTY - nothing was checked (refusing)\n' >&2
    fi
fi

if [ "$HAS_ENUM_ERROR" -eq 1 ]; then
    exit 3
elif [ "$HAS_REFUSAL" -eq 1 ]; then
    exit 4
else
    exit 0
fi
