"""``disk_class_tmp_unattended`` — the ``tmp-first-level-unattended`` janitor class.

WHY THIS MODULE EXISTS: ``/tmp`` accumulates first-level subdirectories that no
one has touched in days.  A bounded, fence-gated janitor removes the OLD ones
so the filesystem does not fill up, while it is IMPOSSIBLE for the janitor to
remove anything the fences have not cleared.

WHAT IT IS: a PEER of the sibling disk machinery
(``disk_class_budget.py``, ``disk_reclaim_eligibility.py``,
``worktree_retire.py``) that runs in the maintenance lane and needs no daemon
state.  It authors NO budget values and NO thresholds of its own — the sibling
table is the ONE spec, and this class deliberately has NO over-budget gate: its
bound is the AGE GUARD and the fence set.  (The ephemeral sibling's
``byte_budget == 0 => measure-only`` interlock must NOT be copied — this
class's bound is age + fences, not bytes.)

AGE IS DESCENDANT-INCLUSIVE.  "Age" is ``max(directory mtime, newest
descendant mtime)``.  A directory mtime is CLOBBERED by content churn, so a
top-level-only mtime LIES (on 2026-12-10 ``/tmp/v3236-fx-jb80wxm0`` had a
3-day-old top mtime and a child written the same hour).  Descendant-inclusive
is STRICTLY MORE CONSERVATIVE than the literal rule and is the correct
reading of "not touched in 3 days".

THE AGE PROBE IS LOCAL: ``max_descendant_mtime_including_dirs`` in THIS module
computes it (descendant-INCLUSIVE — directory mtimes at every depth, not just
regular files).  No sibling owns the probe.  Descendant-inclusive is STRICTER
than the literal ruling (commission HANDOFF, Known risks #4): it makes the
day-one count smaller, never larger.

CONSUME, DO NOT RE-IMPLEMENT: ``_load_sibling`` searches HERE then the
installed maintenance dir; a sibling that will not load is a HARD refusal —
the ONE exception is the OPTIONAL ``disk_class_ephemeral`` load below, whose
guard catches the family's typed refusal (even one raised INSIDE the
ephemeral import) and records the degrade.
Loaded siblings — WHAT IS ACTUALLY USED (and what is NOT):

  * ``disk_class_budget``     -> ``entry_for(CLASS_KEY)`` ONLY (defensive: may
    be ``None`` pre-merge; fall back to module-local constants + record a note)
  * ``disk_reclaim_eligibility`` -> LOADED BUT UNUSED.  No function of it is
    called: the age probe is LOCAL to this module (see
    ``max_descendant_mtime_including_dirs`` below).  The load is a FAIL-CLOSED
    PRESENCE CHECK — an absent sibling raises ``SiblingUnavailable`` and the
    module refuses to import.  DO NOT delete the load.
  * ``worktree_retire``       -> the occupancy legs ONLY:
    ``capture_occupancy``, ``occupancy_complete``, ``occupancy_for``.
    ``cwd_inside`` is NEVER called.

THE VERDICT VOCABULARY IS OWNED BY NO SIBLING: every token below — the
STRUCTURAL token, the 16 FENCE tokens and the 2 ADDITIVE tokens — is declared
HERE (the ``R_*`` / ``AGE_UNREADABLE`` / ``NOT_OLD_ENOUGH`` constants).  No
sibling supplies, overrides or validates a token.

FENCES (ordered; first match wins for the REPORTED reason; every match BLOCKS):
  1  dot-dir                     basename startswith "."
  2  systemd-private             basename startswith "systemd-private-"
  3  systemd-tmpfiles            basename startswith "systemd-tmpfiles-"
  4  snap-private-tmp            basename == "snap-private-tmp"
  5  snap                        basename startswith "snap."
  6  hsperfdata                  basename startswith "hsperfdata_"
  7  registered-worktree         candidate realpath == a registered worktree path
  8  registered-worktree-ancestor a registered worktree path startswith
     cand_real + "/" (component-wise; never a raw string prefix)
  9  in-use                      occupancy held, OR census incomplete/unknown
     (fail-closed: a PARTIAL census BLOCKS)
 10 git-repo-may-be-investigation candidate carries a ``.git`` entry (file OR
     dir).  RATIONALE (must be written down): the .git-marked dirs under /tmp
     are OPEN-SOURCE REPOSITORIES THIS SYSTEM PULLED because a lane is
     investigating them to answer questions (QnA) or mining them for external
     experience to bring into our projects.  They are WORK IN PROGRESS, not
     abandoned clones, and the content may be the only local copy of an
     investigation in flight.  A fence whose reason is not written down gets
     removed by the next engineer who thinks it is over-cautious.  The class
     NEVER age-sweeps a .git dir: even a 30-day-old one is not harvestable by
     mtime because the investigation may be PAUSED, not finished — its OWNER
     tears it down.
 11 symlink                     os.path.islink(cand) — refuse; never follow
     (os.lstat only)
 12 not-a-directory             not os.path.isdir(cand) when not following
 13 mount-point                 os.path.ismount(cand)
 14 nested-git                  candidate CONTAINS a ``.git`` entry at ANY
     depth (BOUNDED walk: cap depth and entries; a cap hit BLOCKS, never
     "no git found")
 15 secret-bearing-content      candidate CONTAINS a secret-bearing file at ANY
     depth: .env, .env.*, keystore*, local.properties, *.pem, *.key,
     id_rsa*, .netrc.  WHOLE-CANDIDATE refusal: one hit poisons the whole
     candidate, never a narrowed scan.
 16 held-by-name                a hold marker names this candidate

STRUCTURAL (applied first): ``not-first-level`` when
``os.path.dirname(cand) != root`` — the root itself and any deeper path are
never candidates.

ADDITIVE VOCABULARY (two tokens beyond the closed list, because a closed
vocabulary with no way to say "unknown" forces a silent fail-open):
  * ``age-unreadable`` (BLOCK — the age probe failed)
  * ``not-old-enough`` (a SKIP, not a BLOCK)
Reason: without these, a failed age probe or a young candidate would have to
be shoe-horned into an unrelated token, hiding the real reason.

HOLD-BY-NAME: ``--hold-file F`` and ``--hold-dir D``, both REPEATABLE.  Default
hold dir ``<repo>/.agents/shared/maintenance/holds/`` — NEVER under /tmp, never
under any sweep class.  A marker file whose CONTENT names a candidate path in
the STRUCTURED form blocks that candidate with reason ``held-by-name``.
Marker format accepted: a line matching ``path:`` or ``path=`` followed by an
absolute path (a leading ``held `` is accepted).  A BARE occurrence of a path
in prose is NOT a hold.  Documentation is NEVER a marker: a README/``.md``
documents the convention; it does not assert a hold — a marker is an explicit,
non-documentation file.  Documentation files are SKIPPED when scanning hold
dirs; an explicit ``--hold-file`` that IS a README/``.md`` is an operator
error and is REFUSED (rc 2).  Missing hold dir = zero holds, NOT an error.
Dry-run reports the hold count.

MANIFEST-BEFORE-REMOVE: before ANY removal, write a manifest into an evidence
dir (default ``<repo>/.agents/shared/planning/sonic-team/tmp-unattended/evidence/
tmp-sweep-<UTC-stamp>/``, ``--evidence-dir`` overrides; NEVER under /tmp).  One
row per candidate: path, bytes, mtime, age_s, age_basis, verdict, reason.
ESCAPE EVERY CELL and fsync before removal.  ``--archive-dir`` is RETIRED (a same-fs
move frees ZERO bytes): passing it FAILS LOUDLY (named refusal, non-zero
exit, NO removals performed).  Default path DELETES (rmtree/remove) after
the manifest — that is the correct reclaim.

PER-REMOVAL RE-READ: liveness is read AT REMOVAL, not at enumeration.  Inside
the removal loop, PER PATH, re-read: existence, type, bytes, age/quiet-window,
a FRESH occupancy read, .git/registration, and the hold markers — then decide
again.  Those are the fields re-read; ``owner`` is NOT among them (no owner
check is made at removal time).  A candidate that became unsafe => SKIP +
RECORD, CONTINUE the loop, and the pass exits 4.  A failed removal exits 5.

APPLY INTERLOCK / SCOPE:
  * Default DRY-RUN.  ``--apply`` requires ``--confirm-tmp-sweep``.
  * ``--apply`` against a root whose realpath is not exactly "/tmp" requires
    ``--allow-non-tmp-root`` (test-only; prints a LOUD banner).
  * ``--root`` defaults to "/tmp".  Structural: only first-level DIRECTORIES
    are candidates; the root itself and first-level FILES are never touched.

CLI:
  disk_class_tmp_unattended.py [--root /tmp] [--apply --confirm-tmp-sweep]
    [--allow-non-tmp-root] [--hold-file F]... [--hold-dir D]...
    [--evidence-dir D] [--archive-dir D (RETIRED: fails loudly)] [--json] [--age-seconds N]
    [--occupancy-source auto|proc|lsof|file] [--occupancy-census FILE]

Pass the occupancy source/census THROUGH to the sibling so tests can inject a
FAKE census (no real sudo/lsof in tests).

DRY-RUN OUTPUT CONTRACT (exact tokens):
  RETIRE <path> age=<s> bytes=<n>
  BLOCK reason=<token> <path>
  SKIP reason=not-old-enough <path>
  SUMMARY retire=<n> block=<n> skip=<n>
  block_reason[<token>]=<n>   (one per reason with non-zero count)
  GIT_REPOS count=<n> bytes=<n>
  HOLDS count=<n>
  REGISTERED_WORKTREES_UNDER_TMP count=<n>
  DF_BEFORE <the df -B1 line>
  DF_AFTER <the df -B1 line>   (in dry-run AFTER MUST EQUAL BEFORE)

EXIT CODES: 0 pass completed · 2 usage/interlock refusal · 3 census-incomplete
(APPLY only) · 4 a selected candidate BECAME unsafe at removal time (pass
continues) · 5 removal failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Any, Optional, Sequence

HERE = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(_PARENT)
#: The installed-layout fallback ROOT for sibling lookup (the installed
#: ``scripts/`` dir); the maintenance fallback derives from it.  Overridable
#: from the environment (``ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR``) so a
#: STAGED-LAYOUT probe can neutralize the installed tree — point it at a
#: nonexistent dir — and never resolve a sibling from the live install.
#: Unset (or empty) = today's bytes: the live install path.
#: Test seam for the staged-payload probes; unset/empty = the live install
#: literal; not an operator knob — setting it redirects sibling loading.
INSTALLED_SCRIPTS_DIR = (
    os.environ.get("ENSEMBLE_JANITOR_SIBLING_FALLBACK_DIR")
    or "/home/nea/agents-ensemble/current/scripts"
)
INSTALLED_MAINTENANCE_DIR = os.path.join(INSTALLED_SCRIPTS_DIR, "maintenance")

CLASS_KEY = "tmp-first-level-unattended"
AGE_THRESHOLD_S = 3 * 86400
SCOPE_ROOT = "/tmp"

EXIT_OK = 0
EXIT_USAGE_REFUSED = 2
EXIT_CENSUS_INCOMPLETE = 3
EXIT_BECAME_UNSAFE = 4
EXIT_REMOVAL_FAILED = 5

AGE_UNREADABLE = "age-unreadable"
NOT_OLD_ENOUGH = "not-old-enough"

R_DOT = "dot-dir"
R_SYSTEMD_PRIVATE = "systemd-private"
R_SYSTEMD_TMPFILES = "systemd-tmpfiles"
R_SNAP_PRIVATE_TMP = "snap-private-tmp"
R_SNAP = "snap"
R_HSPERFDATA = "hsperfdata"
R_REGISTERED_WT = "registered-worktree"
R_REGISTERED_WT_ANCESTOR = "registered-worktree-ancestor"
R_IN_USE = "in-use"
R_GIT_REPO = "git-repo-may-be-investigation"
R_SYMLINK = "symlink"
R_NOT_DIR = "not-a-directory"
R_MOUNT = "mount-point"
R_NESTED_GIT = "nested-git"
R_SECRET = "secret-bearing-content"
R_HELD_BY_NAME = "held-by-name"
R_NOT_FIRST_LEVEL = "not-first-level"

FENCE_ORDER = [
    R_DOT, R_SYSTEMD_PRIVATE, R_SYSTEMD_TMPFILES, R_SNAP_PRIVATE_TMP, R_SNAP,
    R_HSPERFDATA, R_REGISTERED_WT, R_REGISTERED_WT_ANCESTOR, R_IN_USE,
    R_GIT_REPO, R_SYMLINK, R_NOT_DIR, R_MOUNT, R_NESTED_GIT, R_SECRET,
    R_HELD_BY_NAME,
]

NESTED_DEPTH_CAP = 6
NESTED_ENTRY_CAP = 10000


# The family's ONE typed refusal is DECLARED by the root sibling
# (``disk_class_budget.SiblingUnavailable``) and re-exported here.  Until the
# root has loaded there is no typed refusal to raise, so a MISSING ROOT is the
# plain ``RuntimeError``; the name is rebound to the ONE class object right
# after the root loads and every later raise shares that identity — so the
# optional-sibling guard below catches a refusal raised INSIDE the ephemeral
# janitor's own import (two unrelated classes of the same name made that guard
# dead code: the staged payload of 2026-12-17 crashed this module at import).
SiblingUnavailable = RuntimeError


def _loaded_sibling(path: str) -> Any:
    """The family module ALREADY loaded from ``path`` (resolved), or ``None``.

    ONE module object PER FILE: a sibling that this janitor — or another
    janitor's own import — has already executed is REUSED, never re-executed.
    That is what makes class IDENTITY survive across the family (the root
    sibling's ``SiblingUnavailable`` is the same object everywhere).
    """
    target = os.path.realpath(path)
    for module in list(sys.modules.values()):
        if getattr(module, "__disk_sibling_file__", None) == target:
            return module
    return None


def _load_sibling(name: str, search_dirs: Sequence[str]) -> Any:
    import importlib.util
    for base in search_dirs:
        path = os.path.join(base, name + ".py")
        if not os.path.isfile(path):
            continue
        cached = _loaded_sibling(path)
        if cached is not None:
            return cached
        spec = importlib.util.spec_from_file_location(f"tmp_unattended_janitor.{name}", path)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(spec.name, None)  # a half-executed sibling is never reused
            raise
        module.__disk_sibling_file__ = os.path.realpath(path)
        return module
    raise SiblingUnavailable(
        f"sibling {name}.py not found in {list(search_dirs)} — the janitor "
        "refuses to run without its siblings (no re-declared vocabulary)"
    )


_budget = _load_sibling("disk_class_budget", (HERE, INSTALLED_MAINTENANCE_DIR))
SiblingUnavailable = _budget.SiblingUnavailable  # the family's ONE class object
_elig = _load_sibling("disk_reclaim_eligibility", (HERE, INSTALLED_MAINTENANCE_DIR))
_wt = _load_sibling("worktree_retire", (HERE, INSTALLED_MAINTENANCE_DIR))
# OPTIONAL sibling: the registered-worktree census falls back to the SAME
# ``git worktree list --porcelain`` probe (``registered_worktree_set`` below).
# The guard catches the family's ONE typed refusal wherever it originates —
# including INSIDE the ephemeral import — and the degrade is RECORDED
# (``_ephemeral_unavailable_reason`` + stderr), never silent.  Any OTHER
# exception is a defect and still propagates.
_ephemeral_unavailable_reason: Optional[str] = None
try:
    _ephemeral = _load_sibling("disk_class_ephemeral", (HERE, INSTALLED_MAINTENANCE_DIR))
except SiblingUnavailable as _eph_exc:
    _ephemeral = None
    _ephemeral_unavailable_reason = str(_eph_exc)
    sys.stderr.write(
        "[disk_class_tmp_unattended] DEGRADED: optional sibling "
        f"disk_class_ephemeral unavailable — {_ephemeral_unavailable_reason}; "
        "the registered-worktree census falls back to 'git worktree list "
        "--porcelain'\n"
    )

_budget_entry = None
_budget_note = None
try:
    _budget_entry = _budget.entry_for(CLASS_KEY)
except Exception:
    _budget_entry = None
if _budget_entry is None:
    _budget_note = (
        f"class row {CLASS_KEY!r} absent from sibling BUDGET_TABLE "
        "(pre-merge tree); using module-local constants"
    )


def _house_repo_roots() -> list[str]:
    roots = [REPO_ROOT]
    for cand in ("/home/nea/ensemble-src", "/home/nea/agents-ensemble/current"):
        if os.path.isdir(cand) and cand not in roots:
            roots.append(cand)
    return roots


def registered_worktree_set() -> set[str]:
    result: set[str] = set()
    for repo in _house_repo_roots():
        try:
            if _ephemeral is not None:
                paths = _ephemeral.registered_worktree_paths(repo)
            else:
                proc = subprocess.run(
                    ["git", "worktree", "list", "--porcelain"],
                    cwd=repo, capture_output=True, text=True, timeout=30,
                )
                paths = []
                if proc.returncode == 0:
                    for line in proc.stdout.splitlines():
                        if line.startswith("worktree "):
                            paths.append(line[len("worktree "):].strip())
        except Exception:
            paths = []
        for p in paths:
            try:
                result.add(os.path.realpath(p))
            except Exception:
                result.add(os.path.abspath(p))
    return result


def capture_occupancy(source: str = "auto", census_path: Optional[str] = None) -> Any:
    return _wt.capture_occupancy(source, census_path)


def occupancy_complete(snapshot: Any) -> bool:
    return bool(_wt.occupancy_complete(snapshot))


def occupancy_for(candidate_real: str, snapshot: Any) -> Any:
    return _wt.occupancy_for(candidate_real, snapshot)


def _default_hold_dir() -> str:
    return os.path.join(REPO_ROOT, ".agents", "shared", "maintenance", "holds")


def collect_hold_files(hold_files: Sequence[str], hold_dirs: Sequence[str]) -> list[str]:
    files: list[str] = list(hold_files or [])
    for d in (hold_dirs or []):
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                p = os.path.join(d, name)
                if os.path.isfile(p) and not is_documentation_file(p):
                    files.append(p)
    dd = _default_hold_dir()
    if os.path.isdir(dd):
        for name in sorted(os.listdir(dd)):
            p = os.path.join(dd, name)
            if os.path.isfile(p) and not is_documentation_file(p):
                files.append(p)
    seen = set()
    out = []
    for f in files:
        if f in seen:
            continue
        seen.add(f)
        out.append(f)
    return out


def collect_hold_contents(hold_files_list: Sequence[str]) -> list[str]:
    contents = []
    for f in hold_files_list:
        try:
            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                contents.append(fh.read())
        except OSError:
            continue
    return contents


def is_documentation_file(path: str) -> bool:
    """A README/``.md`` documents the convention; it does not assert a hold."""
    base = os.path.basename(path)
    if base.lower().startswith("readme"):
        return True
    if base.lower().endswith(".md"):
        return True
    return False


_HELD_LINE_RE = re.compile(r"^\s*(?:held\s+)?path\s*[:=]\s*(\S+)\s*$")


def extract_held_paths(content: str) -> list[str]:
    """Structured marker lines only: ``path: <abs>`` / ``path=<abs>`` (leading ``held `` ok)."""
    out = []
    for line in content.splitlines():
        m = _HELD_LINE_RE.match(line)
        if not m:
            continue
        val = m.group(1).strip()
        if val.startswith("/"):
            out.append(val)
    return out


def is_held_by_name(cand_real: str, hold_contents: Sequence[str]) -> bool:
    for content in hold_contents:
        for held in extract_held_paths(content):
            if held == cand_real or held.rstrip("/") == cand_real.rstrip("/"):
                return True
    return False


def is_secret_basename(name: str) -> bool:
    if name == ".env":
        return True
    if name.startswith(".env."):
        return True
    if name.startswith("keystore"):
        return True
    if name == "local.properties":
        return True
    if name.endswith(".pem"):
        return True
    if name.endswith(".key"):
        return True
    if name.startswith("id_rsa"):
        return True
    if name == ".netrc":
        return True
    return False


def has_nested_git(cand: str) -> tuple[bool, bool]:
    found = False
    cap_hit = False
    count = 0
    try:
        for dirpath, dirnames, filenames in os.walk(cand, onerror=lambda exc: None, followlinks=False):
            rel = os.path.relpath(dirpath, cand)
            depth = 0 if rel == "." else rel.count(os.sep) + 1
            if depth > NESTED_DEPTH_CAP:
                dirnames[:] = []
                cap_hit = True
                continue
            for name in list(dirnames) + list(filenames):
                if name == ".git":
                    found = True
                    return found, cap_hit
            count += len(dirnames) + len(filenames)
            if count > NESTED_ENTRY_CAP:
                cap_hit = True
                break
    except OSError:
        cap_hit = True
    return found, cap_hit


def has_secret_content(cand: str) -> bool:
    cap_hit = False
    count = 0
    try:
        for dirpath, dirnames, filenames in os.walk(cand, onerror=lambda exc: None, followlinks=False):
            for name in filenames:
                if is_secret_basename(name):
                    return True
            count += len(dirnames) + len(filenames)
            if count > NESTED_ENTRY_CAP:
                cap_hit = True
                break
    except OSError:
        cap_hit = True
    if cap_hit:
        return True
    return False


def tree_bytes(path: str) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path, onerror=lambda exc: None):
        for name in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                continue
    try:
        if os.path.isfile(path) and not os.path.isdir(path):
            total += os.lstat(path).st_size
    except OSError:
        pass
    return total


def max_descendant_mtime_including_dirs(path: str) -> Optional[float]:
    """Newest mtime among ALL descendant entries (files AND directories).

    WHY THIS EXISTS (do not delete): the sibling's
    ``disk_reclaim_eligibility.max_descendant_mtime`` considers REGULAR FILES
    only.  A tree made of directories with zero files therefore yields
    ``newest is None``, and a caller that trusted that would silently fall back
    to a top-level mtime that LIES about content churn (on 2026-12-10
    ``/tmp/v3236-fx-jb80wxm0`` had a 3-day-old top mtime and a child
    directory written two hours ago, with zero regular files).  This helper
    includes DIRECTORY mtimes at every depth so a directory-only tree is never
    misclassified as cold.  The sibling is NOT modified: its files-only
    semantics may be correct for its other consumers.
    """
    newest: Optional[float] = None
    try:
        for dirpath, dirnames, filenames in os.walk(
            path, onerror=lambda exc: None, followlinks=False
        ):
            for name in list(dirnames) + list(filenames):
                full = os.path.join(dirpath, name)
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if newest is None or st.st_mtime > newest:
                    newest = st.st_mtime
    except OSError:
        return None
    return newest


def candidate_age_seconds(cand: str, now: float) -> tuple[Optional[float], str]:
    try:
        st = os.lstat(cand)
    except OSError:
        return None, "lstat-failed"
    mtimes = [st.st_mtime]
    basis = "mtime"
    if os.path.isdir(cand) and not os.path.islink(cand):
        newest = max_descendant_mtime_including_dirs(cand)
        if newest is not None:
            mtimes.append(newest)
            basis = "max(dir-mtime,descendant-mtime)"
    try:
        newest_mtime = max(mtimes)
    except ValueError:
        return None, "no-mtime"
    return max(0.0, now - newest_mtime), basis


def make_context(args, occupancy=None, now: Optional[float] = None) -> dict:
    if now is None:
        now = time.time()
    root = getattr(args, "root", SCOPE_ROOT)
    if occupancy is None:
        occ_source = getattr(args, "occupancy_source", "auto")
        occ_census = getattr(args, "occupancy_census", None)
        occupancy = capture_occupancy(occ_source, occ_census)
    hold_files = getattr(args, "hold_file", None) or []
    hold_dirs = getattr(args, "hold_dir", None) or []
    hf_list = collect_hold_files(hold_files, hold_dirs)
    hold_contents = collect_hold_contents(hf_list)
    registered = registered_worktree_set()
    age_threshold = getattr(args, "age_seconds", None)
    if age_threshold is None:
        age_threshold = AGE_THRESHOLD_S
    return {
        "root": root,
        "now": now,
        "occupancy": occupancy,
        "registered": registered,
        "hold_files": hf_list,
        "hold_contents": hold_contents,
        "age_threshold": age_threshold,
        "args": args,
    }


def classify(cand: str, ctx: dict) -> dict:
    root = ctx["root"]
    now = ctx["now"]
    registered = ctx["registered"]
    occupancy = ctx["occupancy"]
    hold_contents = ctx["hold_contents"]

    if os.path.dirname(cand) != root:
        age, basis = candidate_age_seconds(cand, now)
        nbytes = tree_bytes(cand)
        return {
            "path": cand, "verdict": "block", "reason": R_NOT_FIRST_LEVEL,
            "age": age, "bytes": nbytes, "basis": basis,
            "real": cand,
        }

    real = os.path.realpath(cand) if os.path.lexists(cand) else os.path.abspath(cand)
    basename = os.path.basename(cand.rstrip(os.sep))

    reason = None
    if basename.startswith("."):
        reason = R_DOT
    elif basename.startswith("systemd-private-"):
        reason = R_SYSTEMD_PRIVATE
    elif basename.startswith("systemd-tmpfiles-"):
        reason = R_SYSTEMD_TMPFILES
    elif basename == "snap-private-tmp":
        reason = R_SNAP_PRIVATE_TMP
    elif basename.startswith("snap."):
        reason = R_SNAP
    elif basename.startswith("hsperfdata_"):
        reason = R_HSPERFDATA
    elif real in registered:
        reason = R_REGISTERED_WT
    else:
        anc = any(rp.startswith(real + "/") for rp in registered)
        if anc:
            reason = R_REGISTERED_WT_ANCESTOR
        else:
            occ = occupancy_for(real, occupancy)
            if occ.get("verdict") in ("held", "unknown"):
                reason = R_IN_USE
            else:
                git_marker = os.path.join(cand, ".git")
                if os.path.lexists(git_marker):
                    reason = R_GIT_REPO
                elif os.path.islink(cand):
                    reason = R_SYMLINK
                elif not os.path.isdir(cand):
                    reason = R_NOT_DIR
                elif os.path.ismount(cand):
                    reason = R_MOUNT
                else:
                    found, cap_hit = has_nested_git(cand)
                    if found or cap_hit:
                        reason = R_NESTED_GIT
                    elif has_secret_content(cand):
                        reason = R_SECRET
                    elif is_held_by_name(real, hold_contents):
                        reason = R_HELD_BY_NAME

    age, basis = candidate_age_seconds(cand, now)
    nbytes = tree_bytes(cand)

    if reason is not None:
        return {
            "path": cand, "verdict": "block", "reason": reason,
            "age": age, "bytes": nbytes, "basis": basis, "real": real,
        }

    if age is None:
        return {
            "path": cand, "verdict": "block", "reason": AGE_UNREADABLE,
            "age": None, "bytes": nbytes, "basis": basis, "real": real,
        }
    if age < ctx["age_threshold"]:
        return {
            "path": cand, "verdict": "skip", "reason": NOT_OLD_ENOUGH,
            "age": age, "bytes": nbytes, "basis": basis, "real": real,
        }
    return {
        "path": cand, "verdict": "retire", "reason": None,
        "age": age, "bytes": nbytes, "basis": basis, "real": real,
    }


def recheck_before_remove(cand: dict, ctx: dict) -> dict:
    path = cand["path"]
    if not os.path.lexists(path):
        return {"verdict": "block", "reason": "gone", "path": path}
    args = ctx["args"]
    occ_source = getattr(args, "occupancy_source", "auto")
    occ_census = getattr(args, "occupancy_census", None)
    fresh_occ = capture_occupancy(occ_source, occ_census)
    ctx["occupancy"] = fresh_occ
    ctx["registered"] = registered_worktree_set()
    hold_files = getattr(args, "hold_file", None) or []
    hold_dirs = getattr(args, "hold_dir", None) or []
    hf_list = collect_hold_files(hold_files, hold_dirs)
    ctx["hold_files"] = hf_list
    ctx["hold_contents"] = collect_hold_contents(hf_list)
    return classify(path, ctx)


def df_line(root: str) -> str:
    try:
        proc = subprocess.run(
            ["df", "-B1", root],
            capture_output=True, text=True, timeout=30,
        )
        lines = proc.stdout.strip().splitlines()
        if len(lines) >= 2:
            return lines[1].strip()
        if lines:
            return lines[-1].strip()
        return ""
    except Exception:
        return ""


def write_manifest(evidence_dir: str, rows: list[dict]) -> str:
    os.makedirs(evidence_dir, exist_ok=True)
    path = os.path.join(evidence_dir, "manifest.json")
    safe_rows = []
    for r in rows:
        safe_rows.append({
            "path": str(r.get("path")),
            "bytes": int(r.get("bytes", 0)),
            "mtime": r.get("mtime"),
            "age_s": r.get("age_s"),
            "age_basis": str(r.get("age_basis")),
            "verdict": str(r.get("verdict")),
            "reason": "" if r.get("reason") is None else str(r.get("reason")),
        })
    payload = {
        "schema": "tmp-sweep-manifest-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rows": safe_rows,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=True, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    return path


def _parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="disk_class_tmp_unattended.py",
        description="tmp-first-level-unattended janitor (default dry-run).",
    )
    parser.add_argument("--root", default=SCOPE_ROOT)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm-tmp-sweep", action="store_true", dest="confirm_tmp_sweep")
    parser.add_argument("--allow-non-tmp-root", action="store_true", dest="allow_non_tmp_root")
    parser.add_argument("--hold-file", action="append", default=[], dest="hold_file")
    parser.add_argument("--hold-dir", action="append", default=[], dest="hold_dir")
    parser.add_argument("--evidence-dir", default=None, dest="evidence_dir")
    parser.add_argument("--archive-dir", default=None, dest="archive_dir")
    parser.add_argument("--json", action="store_true", dest="json_out")
    parser.add_argument("--age-seconds", type=int, default=None, dest="age_seconds")
    parser.add_argument("--occupancy-source", choices=("auto", "proc", "lsof", "file"), default="auto", dest="occupancy_source")
    parser.add_argument("--occupancy-census", default=None, dest="occupancy_census")
    parser.add_argument("--verbose", action="store_true", dest="verbose")
    args = parser.parse_args(list(argv) if argv is not None else None)
    args.hold_file = args.hold_file or []
    args.hold_dir = args.hold_dir or []
    return args


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)

    if args.archive_dir:
        sys.stderr.write(
            "refused: --archive-dir is RETIRED (a same-filesystem move frees "
            "ZERO bytes on this single-filesystem volume); archive-as-reclaim "
            "is no longer performed. Re-run without --archive-dir (the default "
            "path DELETES after the manifest).\n"
        )
        return EXIT_USAGE_REFUSED
    if args.apply and not args.confirm_tmp_sweep:
        sys.stderr.write("refused: --apply requires --confirm-tmp-sweep\n")
        return EXIT_USAGE_REFUSED
    root_real = os.path.realpath(args.root)
    if args.apply and root_real != "/tmp" and not args.allow_non_tmp_root:
        sys.stderr.write("refused: --apply against non-/tmp root requires --allow-non-tmp-root\n")
        return EXIT_USAGE_REFUSED
    if args.apply and args.allow_non_tmp_root:
        sys.stderr.write("!!! LOUD BANNER: --allow-non-tmp-root active; operating on " + root_real + " !!!\n")
    for f in (args.hold_file or []):
        if is_documentation_file(f):
            sys.stderr.write(
                f"refused: --hold-file {f} is a README/.md documentation file, "
                "not a hold marker; write a structured marker file instead\n"
            )
            return EXIT_USAGE_REFUSED

    try:
        occupancy = capture_occupancy(args.occupancy_source, args.occupancy_census)
    except Exception as exc:
        sys.stderr.write(f"occupancy capture failed: {exc}\n")
        occupancy = None

    if args.apply and not occupancy_complete(occupancy):
        sys.stderr.write("refused: occupancy census incomplete\n")
        return EXIT_CENSUS_INCOMPLETE

    ctx = make_context(args, occupancy=occupancy)
    ctx["now"] = time.time()

    try:
        _entries = sorted(os.listdir(args.root))
    except OSError as exc:
        sys.stderr.write(f"cannot list root {args.root}: {exc}\n")
        return EXIT_USAGE_REFUSED
    import stat as _stat
    dir_names = []
    non_dir_count = 0
    for name in _entries:
        p = os.path.join(args.root, name)
        try:
            st = os.lstat(p)
        except OSError:
            non_dir_count += 1
            continue
        if _stat.S_ISDIR(st.st_mode):
            dir_names.append(name)
        else:
            non_dir_count += 1
    cand_paths = [os.path.join(args.root, name) for name in dir_names]

    results = []
    for cp in cand_paths:
        r = classify(cp, ctx)
        results.append(r)

    retire_n = sum(1 for r in results if r["verdict"] == "retire")
    block_n = sum(1 for r in results if r["verdict"] == "block")
    skip_n = sum(1 for r in results if r["verdict"] == "skip")

    block_reason_counts: dict[str, int] = {}
    for r in results:
        if r["verdict"] == "block" and r.get("reason"):
            block_reason_counts[r["reason"]] = block_reason_counts.get(r["reason"], 0) + 1
    skip_reason_counts: dict[str, int] = {}
    for r in results:
        if r["verdict"] == "skip" and r.get("reason"):
            skip_reason_counts[r["reason"]] = skip_reason_counts.get(r["reason"], 0) + 1

    git_repos = [r for r in results if os.path.lexists(os.path.join(r["path"], ".git"))]
    git_count = len(git_repos)
    git_bytes = sum(r["bytes"] for r in git_repos)

    holds_count = len(ctx["hold_files"])

    reg_under_tmp = sum(
        1 for rp in ctx["registered"]
        if (os.path.realpath(rp) == os.path.realpath(args.root))
        or os.path.realpath(rp).startswith(os.path.realpath(args.root).rstrip("/") + "/")
    )

    df_before = df_line(args.root)

    if not getattr(args, "json_out", False):
        for r in results:
            if r["verdict"] == "retire":
                print(f"  RETIRE {r['path']} age={int(r['age'])} bytes={r['bytes']}")
            elif r["verdict"] == "block":
                print(f"  BLOCK reason={r['reason']} {r['path']}")
            elif r["verdict"] == "skip":
                if getattr(args, "verbose", False):
                    print(f"  SKIP reason={r['reason']} {r['path']}")
        print(f"  SUMMARY retire={retire_n} block={block_n} skip={skip_n} non_directories={non_dir_count}")
        for token in FENCE_ORDER + [AGE_UNREADABLE]:
            if block_reason_counts.get(token, 0) > 0:
                print(f"  block_reason[{token}]={block_reason_counts[token]}")
        for token, cnt in block_reason_counts.items():
            if token not in FENCE_ORDER and token != AGE_UNREADABLE and cnt > 0:
                print(f"  block_reason[{token}]={cnt}")
        # skip_reason lines
        skip_reason_counts: dict[str, int] = {}
        for r in results:
            if r["verdict"] == "skip" and r.get("reason"):
                skip_reason_counts[r["reason"]] = skip_reason_counts.get(r["reason"], 0) + 1
        for token, cnt in skip_reason_counts.items():
            if cnt > 0:
                print(f"  skip_reason[{token}]={cnt}")
        print(f"  GIT_REPOS count={git_count} bytes={git_bytes}")
        print(f"  HOLDS count={holds_count}")
        print(f"  REGISTERED_WORKTREES_UNDER_TMP count={reg_under_tmp}")
        print(f"  DF_BEFORE {df_before}")

    rc = EXIT_OK
    if args.apply:
        evidence_dir = args.evidence_dir
        if not evidence_dir:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            evidence_dir = os.path.join(
                REPO_ROOT, ".agents", "shared", "planning", "sonic-team",
                "tmp-unattended", "evidence", f"tmp-sweep-{stamp}",
            )
        os.makedirs(evidence_dir, exist_ok=True)
        rows = []
        for r in results:
            try:
                mtime = os.lstat(r["path"]).st_mtime
            except OSError:
                mtime = None
            rows.append({
                "path": r["path"],
                "bytes": r["bytes"],
                "mtime": mtime,
                "age_s": None if r["age"] is None else int(r["age"]),
                "age_basis": r["basis"],
                "verdict": r["verdict"],
                "reason": r.get("reason"),
            })
        write_manifest(evidence_dir, rows)

        became_unsafe = False
        removal_failed = False
        planned = [r for r in results if r["verdict"] == "retire"]
        for r in sorted(planned, key=lambda x: x["path"]):
            fresh = recheck_before_remove(r, ctx)
            if fresh.get("verdict") != "retire":
                became_unsafe = True
                print(f"  SKIP became-unsafe {r['path']} ({fresh.get('reason')})")
                continue
            target = r["path"]
            try:
                if os.path.isdir(target) and not os.path.islink(target):
                    shutil.rmtree(target)
                else:
                    os.remove(target)
            except Exception as exc:
                removal_failed = True
                print(f"  ERROR removal failed {target}: {exc}")
                continue
        if removal_failed:
            rc = EXIT_REMOVAL_FAILED
        elif became_unsafe:
            rc = EXIT_BECAME_UNSAFE
        else:
            rc = EXIT_OK

    df_after = df_before if not args.apply else df_line(args.root)
    if not getattr(args, "json_out", False):
        print(f"  DF_AFTER {df_after}")
        if not args.apply:
            print("  (dry-run: no changes; DF_AFTER == DF_BEFORE)")
    else:
        out = {
            "retire": retire_n,
            "block": block_n,
            "skip": skip_n,
            "non_directories": non_dir_count,
            "block_reasons": block_reason_counts,
            "skip_reasons": skip_reason_counts,

            "git_repos": {"count": git_count, "bytes": git_bytes},
            "holds": holds_count,
            "registered_worktrees_under_tmp": reg_under_tmp,
            # None when the optional disk_class_ephemeral sibling loaded; the
            # RECORDED reason when it did not (a degraded pass must say so in
            # its RESULT, not only on stderr).
            "ephemeral_unavailable_reason": _ephemeral_unavailable_reason,
            "df_before": df_before,
            "df_after": df_after,
            "rc": rc,
        }
        print(json.dumps(out))

    if not args.apply:
        return EXIT_OK
    return rc


if __name__ == "__main__":
    sys.exit(main())
