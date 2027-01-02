#!/usr/bin/env python3
"""worktree_retire.py — the repeatable WORKTREE AUTO-RETIREMENT instrument.

WHY THIS MODULE EXISTS
---------------------
A finished commission leaves its worktree behind, and nothing in the house
ever removes it.  Hundreds of registered linked worktrees accumulate on the
disk until a hand-driven reclaim sweep has to reason about each one.  This
instrument turns that sweep into a RULE: it censuses every registration,
PROVES a retirement class, and (only under --execute) removes exactly the
trees whose class is proven — with `git worktree remove`, never `rm -rf`,
never `--force`, never `git worktree prune`, never `git stash`.

DEFAULT IS DRY-RUN.  --execute is the only mode that mutates the worktree
set, and even there the mutations are (1) a plain `git worktree remove
<path>` per proven tree and (2) the receipt/manifest files written into
--receipt-dir.  The default fetch updates remote-tracking refs; --no-fetch
opts out (a fetch failure aborts the run with exit 1).

THE PROVENANCE OF THE INVARIANTS (ported, not re-invented)
----------------------------------------------------------
scripts/maintenance/retire_stage_trees.sh supplied the keep-by-ROLE model
(current / rollback / staged-unpromoted), the successor-promoted proof, the
D4 protect class and the per-tree (never repo-global) unpushed truth.
scripts/maintenance/disk_reclaim_eligibility.py supplied the fail-closed
census vocabulary and the component-wise containment test.  The two
invariants this module must never weaken:

  * D4 PROTECT — a HEAD reachable from NO ref exists NOWHERE ELSE and is
    never reclaimable, whatever the class rule says;
  * UNPUSHED — the per-tree truth (`origin/<branch>..HEAD`, or a
    remote-tracking ref containing HEAD when detached), never a repo-global
    count: every linked worktree shares one object store and one ref
    namespace, so a global count is not a fact about any tree.

THE REGISTRY GATE
-----------------
The raw store (<git-common-dir>/worktrees/*/gitdir) is the authority.  A
candidate is BLOCKED when any OTHER registration has its worktree path or
its gitdir target inside the candidate root but is not fully self-contained
there (a nested registration would be destroyed by removing the container).
The raw store is re-read immediately before every removal and the candidate
is re-evaluated; a verdict change means SKIP + RECORD, never a force.

LIVE-PROCESS OCCUPANCY (common to every rule)
---------------------------------------------
One run-wide process-cwd census (read-only /proc/*/cwd, cwd leg only, own
pid + scanner child excluded, boundary-anchored, "(deleted)" filtered) is
reused by EVERY candidate under rules (a), (b), (c) and --retire-base-class.
Completeness is gated: an unreadable cwd makes the census PARTIAL, and a
partial census is UNKNOWN for every candidate whose cwd match cannot be
excluded — UNKNOWN BLOCKS.  Sources: --occupancy-source auto (default) runs /proc first, then on a
partial /proc falls back to the commission-fenced READ-ONLY
`sudo -n lsof -a -d cwd -Fpn`, merges and records BOTH; `proc`, `lsof`
and `file` (--occupancy-census, pid<TAB>cwd or lsof -Fpn pairs) select one
source explicitly.  A partial result after merge fails closed.  A live cwd
inside the candidate is "held-by-live-process" and BLOCKS; the census is
re-scanned immediately before every removal; only UNHELD proceeds.
Report-only classes and stage KEEP roles are NOT gated: they stay REPORT
with held=unknown under any census.  WORKTREE_RETIRE_PROC_ROOT and
WORKTREE_RETIRE_LSOF_CMD are TEST SEAMS ONLY.

THE MEASUREMENT CONTRACT
------------------------
bytes_freed is df -B1 used(before) - used(after), never manifest arithmetic.
`du -s --block-size=1` is REAL allocated blocks; `du -sb` is APPARENT bytes;
every number in the receipt says which one it is.  No positive control, no
verdict: before any verdict is trusted a synthetic classifier fixture must
prove merged+clean=>RETIRE / dirty=>BLOCK / unpushed=>BLOCK, and a 64 MiB
receipt-dir write must move df used by >=32 MiB and return on delete.

THE STAGED-RELEASE CROSS-CHECK
------------------------------
A "staged" keep role is granted ONLY IF the staged release's directory still
exists (`<install_root>/releases/<tag>`).  A staged release whose release
directory was evicted — scripts/upgrade/lib.sh's `retention_evict` REMOVES the
directory and LEAVES the journal's `staged` row — must not pin its stage tree
forever: the role is VOIDED, the keep-role label `staged-release-void` and the
reason token `staged-release-dir-absent` are RECORDED (the tokens are
IDENTICAL to the sibling executor scripts/maintenance/retire_stage_trees.sh —
two implementations of one rule must not drift), and the candidate falls
through to the NORMAL ladder.  This module removes NOTHING by itself: the
void only decides the keep role.  An UNKNOWN install root NEVER drops a keep
role — a keep role is never dropped on an unknown.

Stdlib only (Python 3.13).
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time

EXIT_OK = 0
EXIT_USAGE = 1
EXIT_CONTROL = 2

SCHEMA_ID = "worktree-retire-receipt/v1"
MANIFEST_SCHEMA_ID = "worktree-retire-manifest/v1"
ARCHIVE_MODE = "manifest-replaces-payload"
DEFAULT_LATEST_REF = "origin/latest"
DEFAULT_REPO = "/home/nea/ensemble-src"
DEFAULT_INSTALL_ROOT = "/home/nea/agents-ensemble"
DEFAULT_RECEIPT_DIR = "./.worktree-retire-receipts"
DEFAULT_RECEIPT_PREFIX = "worktree-retire"
RECLAIM_ARCHIVE = "/home/nea/reclaim-archive"
THRESHOLD_LADDER = (0.90, 0.95, 0.96, 0.97, 0.98, 0.99, 1.00)

#: Known-size positive control (filesystem allocation block = 4096).
CONTROL_BLOCK_BYTES = 4096
CONTROL_LARGE_BYTES = 16 * 1024 * 1024
CONTROL_SMALL_BYTES = 1024 * 1024
CONTROL_DF_WRITE_BYTES = 64 * 1024 * 1024
CONTROL_DF_RISE_BYTES = 32 * 1024 * 1024
CONTROL_DF_RETURN_BYTES = 64 * 1024 * 1024

#: The interval model MUST be labelled as a pump-only model.
INTERVAL_MODEL_STATEMENT = (
    "growth model = worktree-class pump only (creations_per_day × "
    "avg real tree bytes); volume-level tap not modeled"
)

#: A version tag: vX[.Y[.Z]].  Used for stage-tree versions and journal tags.
VERSION_RE = re.compile(r"v(\d+(?:\.\d+){0,2})")
BARE_VERSION_RE = re.compile(r"\d+(?:\.\d+){0,2}")
STAGE_GLOB = "*wt-stage-*"
BASE_PATTERNS = (
    re.compile(r"-base$", re.IGNORECASE),
    re.compile(r"-base\d+$", re.IGNORECASE),
    re.compile(r"-base-[0-9A-Za-z._-]+$", re.IGNORECASE),
    re.compile(r"l3base$", re.IGNORECASE),
)

#: Report-only class labels (never candidates).
RO_MISSING = "registration-directory-missing"
RO_PROTECTED = "protected"
RO_TMP = "tmp"
RO_BASE = "base"
RO_SCRIPTS_PIN = "scripts-pin"
RO_LATEST_BRANCH = "latest-branch"
RO_LOCKED = "locked"
RO_ARCHIVE = "reclaim-archive"
RO_SYSTEM_IMAGE = "system-image"
RO_QCOW2 = "qcow2"

#: Verdicts.
V_RETIRE = "RETIRE"
V_BLOCK = "BLOCK"
V_REPORT = "REPORT"

#: THE HOUSE HOLD MARKERS — a marker directory under the canonical repo, the
#: STRUCTURED marker line, and the reason token.  A marker is an explicit,
#: NON-documentation file (not ``README*``, not ``*.md``) whose structured
#: line is ``path: <absolute path>`` (``path=<abs>``; a leading ``held `` is
#: accepted).  A bare path in prose is NOT a hold.
#:
#: THE REGEX IS COPIED, NOT IMPORTED: the house reference implementation is
#: scripts/maintenance/disk_class_tmp_unattended.py and the modules of one
#: commission are file-disjoint by contract — a shared import would couple
#: two files that must merge separately.
HOLD_DIR_RELATIVE = (".agents", "shared", "maintenance", "holds")
HELD_LINE_RE = re.compile(r"^\s*(?:held\s+)?path\s*[:=]\s*(\S+)\s*$")
REASON_HELD_BY_NAME = "held-by-name"

#: Abandoned window, in days.
ABANDONED_DAYS = 7.0
REPORT_WINDOW_DAYS = 5.0


class UsageError(RuntimeError):
    """A usage/IO failure — exit 1."""


# ─────────────────────────────────────────────────────────────────────────────
# Process / git plumbing.  stderr is NEVER suppressed: it is captured and
# recorded, which is not the same thing as discarding it.
# ─────────────────────────────────────────────────────────────────────────────


def _coerce_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def run(cmd, *, timeout: float | None = None, cwd: str | None = None):
    """Run ``cmd``; return ``(rc, stdout, stderr)``.

    ``rc is None`` means the command could not be run (timeout / missing
    executable) — the caller treats that as UNKNOWN, never as success.
    """
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired as exc:
        return None, _coerce_text(exc.stdout), f"TIMEOUT after {timeout}s"
    except FileNotFoundError as exc:
        return None, "", f"executable-not-found: {exc}"
    except OSError as exc:
        return None, "", f"os-error: {exc}"
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def git_cmd(cwd: str, *args, timeout: float = 120):
    return run(["git", "-C", str(cwd), *[str(a) for a in args]], timeout=timeout)


def rev_parse(cwd: str, spec: str) -> str | None:
    rc, out, _ = git_cmd(cwd, "rev-parse", "--verify", spec)
    text = out.strip()
    return text if rc == 0 and text else None


def rev_list_count(cwd: str, spec: str, timeout: float = 120) -> int | None:
    rc, out, _ = git_cmd(cwd, "rev-list", "--count", spec, timeout=timeout)
    if rc != 0:
        return None
    try:
        return int(out.strip().splitlines()[0])
    except (IndexError, ValueError):
        return None


def porcelain_status(cwd: str):
    """``(lines, error)`` for `git status --porcelain` (untracked counted)."""
    rc, out, err = git_cmd(cwd, "status", "--porcelain")
    if rc != 0:
        return None, err.strip() or f"rc={rc}"
    return [line for line in out.splitlines() if line.strip()], None


def d4_count(cwd: str, head: str) -> int | None:
    """Commits of HEAD reachable from NO branch/tag/remote-tracking ref."""
    rc, out, _err = git_cmd(
        cwd, "rev-list", "--count", head,
        "--not", "--branches", "--tags", "--remotes",
    )
    if rc != 0:
        return None
    try:
        return int(out.strip().splitlines()[0])
    except (IndexError, ValueError):
        return None


def remote_refs_containing(cwd: str, head: str):
    rc, out, err = git_cmd(
        cwd, "for-each-ref", "--contains", head,
        "--format=%(refname)", "refs/remotes/",
    )
    if rc != 0:
        return None, err.strip() or f"rc={rc}"
    return [line.strip() for line in out.splitlines() if line.strip()], None


# ─────────────────────────────────────────────────────────────────────────────
# Paths, versions, time
# ─────────────────────────────────────────────────────────────────────────────


def path_is_within(child: str | None, parent: str | None) -> bool:
    """True when ``child`` is ``parent`` or lives UNDER it, component-wise.

    Ported shape from disk_reclaim_eligibility.path_is_within: a raw string
    prefix never matches (`/tmp/foobar` is not inside `/tmp/foo`).  Real
    filesystem paths are resolved first so a registration written through a
    symlink still compares truthfully.
    """
    if not child or not parent:
        return False
    try:
        c = os.path.realpath(child)
        p = os.path.realpath(parent)
    except OSError:
        return False
    if c == p:
        return True
    if p == os.sep:
        return True
    return c.startswith(p + os.sep)


def normalize_version_core(core: str) -> tuple[int, ...] | None:
    """The ONE version normalisation: a version CORE to a tuple, or None.

    A DOTTED core keeps its parts ("0.32.143" -> (0, 32, 143)).  A COMPACT
    core of exactly six digits expands to (major, minor, patch) — the
    release tooling's compact spelling of "v0.32.143" is "v032143" — so
    "032143" -> (0, 32, 143).  ANY OTHER single numeric component is
    AMBIGUOUS ("0338" is 0.3.38 OR 0.33.8; "03214" is 0.32.14 OR 0.3.214)
    and is therefore INCOMPARABLE (None): an incomparable version NEVER
    compares as newer, and a tree whose version cannot be parsed is
    BLOCKED, never retired.
    """
    parts = core.split(".")
    if len(parts) == 1:
        digits = parts[0]
        if len(digits) != 6 or not digits.isdigit():
            return None
        return (int(digits[0]), int(digits[1:3]), int(digits[3:6]))
    if not all(part.isdigit() for part in parts):
        return None
    return tuple(int(part) for part in parts)


def parse_version(value: object):
    """A dotted version tuple from a tag/field, or None when incomparable."""
    if value is None:
        return None
    text = str(value).strip()
    match = VERSION_RE.search(text)
    if match:
        return normalize_version_core(match.group(1))
    if BARE_VERSION_RE.fullmatch(text):
        return normalize_version_core(text)
    return None


def _padded(version: tuple[int, ...], width: int) -> tuple[int, ...]:
    return version + (0,) * (width - len(version))


def version_gt(left: tuple[int, ...], right: tuple[int, ...]) -> bool:
    width = max(len(left), len(right))
    return _padded(left, width) > _padded(right, width)


def version_eq(left: tuple[int, ...], right: tuple[int, ...]) -> bool:
    width = max(len(left), len(right))
    return _padded(left, width) == _padded(right, width)


def stage_version_tag(base: str) -> str | None:
    match = VERSION_RE.search(base)
    return match.group(0) if match else None


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def epoch_to_iso(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def fsync_dir(path: str) -> None:
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


# ─────────────────────────────────────────────────────────────────────────────
# Census — union of `git worktree list --porcelain` and the RAW STORE.
# ─────────────────────────────────────────────────────────────────────────────


def git_common_dir(repo: str) -> str:
    rc, out, _ = git_cmd(repo, "rev-parse", "--git-common-dir")
    if rc == 0 and out.strip():
        path = out.strip()
        if not os.path.isabs(path):
            path = os.path.join(os.path.realpath(repo), path)
        return os.path.realpath(path)
    return os.path.join(os.path.realpath(repo), ".git")


def read_raw_store(repo: str):
    """Read every ``<git-common-dir>/worktrees/*/gitdir`` registration.

    The gitdir file's content is ``<worktree-path>/.git``; that is the ONLY
    authoritative worktree path for a registration, so it is parsed, never
    guessed from the store directory's name.
    """
    store = git_common_dir(repo)
    wt_dir = os.path.join(store, "worktrees")
    registrations: dict[str, dict] = {}
    try:
        names = sorted(os.listdir(wt_dir))
    except OSError:
        return store, registrations
    for name in names:
        gitdir_file = os.path.join(wt_dir, name, "gitdir")
        try:
            with open(gitdir_file, encoding="utf-8", errors="replace") as handle:
                content = handle.read().strip()
        except OSError:
            continue
        worktree_path = None
        if content.endswith("/.git"):
            worktree_path = content[: -len("/.git")]
        elif content:
            worktree_path = os.path.dirname(content)
        registrations[name] = {
            "name": name,
            "gitdir_file": gitdir_file,
            "gitdir_target": os.path.dirname(gitdir_file),
            "worktree_path": worktree_path,
            "content": content,
        }
    return store, registrations


def enumerate_porcelain(repo: str) -> list[dict]:
    rc, out, err = git_cmd(repo, "worktree", "list", "--porcelain")
    if rc != 0:
        raise UsageError(
            f"git worktree list failed in {repo}: {err.strip() or f'rc={rc}'}"
        )
    blocks: list[dict] = []
    current: dict = {}
    for line in out.splitlines():
        if not line.strip():
            if current:
                blocks.append(current)
                current = {}
            continue
        if line.startswith("worktree "):
            current["path"] = line[len("worktree "):].strip()
        elif line.startswith("HEAD "):
            current["head"] = line[len("HEAD "):].strip()
        elif line.startswith("branch "):
            current["branch"] = line[len("branch "):].strip()
        elif line.strip() == "detached":
            current["detached"] = True
        elif line.startswith("locked"):
            current["locked"] = True
    if current:
        blocks.append(current)
    return blocks


def build_census(repo: str):
    """Union the two census legs, dedup by realpath.  Returns (records, raw, store)."""
    store, raw = read_raw_store(repo)
    canonical = os.path.realpath(repo)
    merged: dict[str, dict] = {}
    for block in enumerate_porcelain(repo):
        path = block.get("path")
        if not path:
            continue
        real = os.path.realpath(path)
        merged[real] = {
            "path": path,
            "real": real,
            "head": block.get("head"),
            "branch": block.get("branch"),
            "detached": bool(block.get("detached")),
            "locked": bool(block.get("locked")),
            "raw_name": None,
            "missing": not os.path.isdir(real),
            "source": "porcelain",
        }
    for name, registration in raw.items():
        worktree_path = registration.get("worktree_path")
        if not worktree_path:
            continue
        real = os.path.realpath(worktree_path)
        record = merged.get(real)
        if record is None:
            merged[real] = {
                "path": worktree_path,
                "real": real,
                "head": None,
                "branch": None,
                "detached": True,
                "locked": False,
                "raw_name": name,
                "missing": not os.path.isdir(real),
                "source": "raw-store",
            }
        else:
            record["raw_name"] = name
    if canonical not in merged:
        merged[canonical] = {
            "path": repo,
            "real": canonical,
            "head": rev_parse(repo, "HEAD"),
            "branch": None,
            "detached": True,
            "locked": False,
            "raw_name": None,
            "missing": False,
            "source": "canonical",
        }
    records = sorted(merged.values(), key=lambda record: record["real"])
    return records, raw, store


def census_summary(records: list[dict], raw: dict, canonical: str) -> dict:
    canonical_count = sum(1 for record in records if record["real"] == canonical)
    return {
        "registrations_total": len(records),
        "linked": sum(1 for record in records if record["real"] != canonical),
        "canonical": canonical,
        "canonical_count": canonical_count,
        "tmp": sorted(
            record["real"]
            for record in records
            if path_is_within(record["real"], "/tmp")
        ),
        "raw_store_entries": len(raw),
    }


def registry_fingerprint(raw: dict) -> tuple:
    return tuple(sorted((name, record.get("content", "")) for name, record in raw.items()))


def default_hold_dir(repo: str) -> str:
    """The house hold-marker directory: ``<repo>/.agents/shared/maintenance/holds``."""
    return os.path.join(repo, *HOLD_DIR_RELATIVE)


def is_documentation_file(path: str) -> bool:
    """A README/``.md`` documents the convention; it never asserts a hold."""
    base = os.path.basename(path)
    if base.lower().startswith("readme"):
        return True
    return base.lower().endswith(".md")


def extract_held_paths(content: str) -> list[str]:
    """The absolute paths a marker names — STRUCTURED lines only.

    ``path: <abs>`` / ``path=<abs>`` (a leading ``held `` is accepted).  A
    bare path mentioned in PROSE is not a hold.
    """
    out: list[str] = []
    for line in (content or "").splitlines():
        match = HELD_LINE_RE.match(line)
        if not match:
            continue
        value = match.group(1).strip()
        if value.startswith("/"):
            out.append(value)
    return out


def read_hold_markers(repo: str) -> tuple[set[str], list[str]]:
    """``(held_paths, marker_files)`` — the paths the house hold markers name.

    An ABSENT directory means ZERO holds (not an error) — the house
    convention.  A marker that cannot be read asserts nothing; a marker that
    names no absolute path asserts nothing; a README/``.md`` file is
    documentation, never a marker.  Both the literal path and its
    realpath-normalised form are held, so a symlinked registration still
    matches.
    """
    held: set[str] = set()
    files: list[str] = []
    directory = default_hold_dir(repo)
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return held, files
    for name in names:
        path = os.path.join(directory, name)
        try:
            if not os.path.isfile(path) or is_documentation_file(path):
                continue
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                content = handle.read()
        except OSError:
            continue
        files.append(path)
        for held_path in extract_held_paths(content):
            held.add(held_path)
            held.add(os.path.realpath(held_path))
    return held, files


def registry_gate(candidate_real: str, raw: dict) -> str | None:
    """The named refusal when a nested registration is not self-contained.

    For every registration R other than the candidate's own: when R's
    worktree path OR its gitdir target lies inside the candidate root, R
    must be SELF-CONTAINED (both inside); otherwise removing the candidate
    would destroy a registration that lives elsewhere.
    """
    for name, registration in raw.items():
        worktree_path = registration.get("worktree_path")
        if not worktree_path:
            continue
        worktree_real = os.path.realpath(worktree_path)
        if worktree_real == candidate_real:
            continue  # the candidate's own registration
        gitdir_real = os.path.realpath(registration["gitdir_target"])
        worktree_inside = path_is_within(worktree_real, candidate_real)
        gitdir_inside = path_is_within(gitdir_real, candidate_real)
        if worktree_inside or gitdir_inside:
            if not (worktree_inside and gitdir_inside):
                return (
                    f"registry-external({name}:"
                    f"worktree={worktree_real}:gitdir={gitdir_real})"
                )
    return None


#: The occupancy scan program.  It is passed to `python3 -c` as a ONE-LINE
#: source (`exec(<repr of body>)`) so the receipt can carry the exact command
#: line without embedded newlines.  Read-only; cwd leg ONLY (the exe leg is
#: unreliable for venv interpreters); own pid excluded; "(deleted)" filtered.
PROC_SCAN_BODY = """
import json,os,sys
root=sys.argv[1]
own=int(sys.argv[2])
rows=[]
present=0
gone=0
unreadable=0
unreadable_pids=[]
try:
    entries=os.listdir(root)
except OSError as exc:
    print(json.dumps({"error": type(exc).__name__+":"+str(exc)}))
    sys.exit(2)
for name in entries:
    if not name.isdigit():
        continue
    pid=int(name)
    if pid==own or pid==os.getpid():
        continue
    present+=1
    try:
        cwd=os.readlink(os.path.join(root,name,"cwd"))
    except FileNotFoundError:
        gone+=1
        continue
    except OSError:
        unreadable+=1
        unreadable_pids.append(pid)
        continue
    rows.append([pid,cwd])
print(json.dumps({"rows":rows,"present":present,"gone":gone,"unreadable":unreadable,"unreadable_pids":unreadable_pids,"inspectable":len(rows)+gone}))
"""
PROC_SCAN_SOURCE = "exec(" + repr(PROC_SCAN_BODY) + ")"

#: Default lsof census command (READ-ONLY; never write with sudo).  The
#: TEST SEAM env WORKTREE_RETIRE_LSOF_CMD replaces it wholesale.
DEFAULT_LSOF_CMD = "sudo -n lsof -a -d cwd -Fpn"


def _proc_scan_snapshot() -> dict:
    """The /proc/*/cwd census leg (cwd only, own pid + scanner child excluded)."""
    proc_root = os.environ.get("WORKTREE_RETIRE_PROC_ROOT", "/proc")
    command = [sys.executable, "-c", PROC_SCAN_SOURCE, proc_root, str(os.getpid())]
    snapshot = {
        "source": "proc",
        "proc_root": proc_root,
        "command": shlex.join(command),
        "exit": 124,
        "stdout": "",
        "stderr": "",
        "error": None,
        "rows": [],
        "present": 0,
        "inspectable": 0,
        "unreadable": 0,
        "unreadable_pids": [],
    }
    rc, out, err = run(command, timeout=120)
    snapshot["exit"] = 124 if rc is None else int(rc)
    snapshot["stdout"] = out
    snapshot["stderr"] = err
    if rc != 0:
        snapshot["error"] = err.strip() or out.strip() or f"rc={rc}"
        return snapshot
    try:
        document = json.loads(out)
    except ValueError as exc:
        snapshot["error"] = f"scan-output-unparseable:{exc}"
        return snapshot
    if isinstance(document, dict) and document.get("error"):
        snapshot["error"] = str(document["error"])
        return snapshot
    rows: list[tuple[int, str]] = []
    for item in document.get("rows", []) if isinstance(document, dict) else []:
        try:
            pid, raw_cwd = int(item[0]), item[1]
        except (TypeError, ValueError, IndexError):
            continue
        if not isinstance(raw_cwd, str) or raw_cwd.endswith(" (deleted)"):
            continue
        try:
            cwd = os.path.realpath(raw_cwd)
        except OSError:
            cwd = raw_cwd
        rows.append((pid, cwd))
    unreadable_pids: list[int] = []
    for value in document.get("unreadable_pids", []) if isinstance(document, dict) else []:
        try:
            unreadable_pids.append(int(value))
        except (TypeError, ValueError):
            continue
    snapshot.update(
        rows=rows,
        present=int(document.get("present", 0)),
        inspectable=int(document.get("inspectable", len(rows))),
        unreadable=int(document.get("unreadable", len(unreadable_pids))),
        unreadable_pids=sorted(set(unreadable_pids)),
    )
    return snapshot


def _parse_lsof_cwd_stream(text: str, own_pid: int, exclude_pids: set[int]) -> list[tuple[int, str]]:
    """Parse `lsof -Fpn` p<pid>/n<path> pairs into (pid, realpath cwd) rows."""
    rows: dict[int, str] = {}
    current: int | None = None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            current = int(line[1:])
        elif line.startswith("n") and current is not None:
            raw = line[1:]
            pid = current
            if pid == own_pid or pid in exclude_pids:
                continue
            if raw.endswith(" (deleted)"):
                continue
            try:
                cwd = os.path.realpath(raw)
            except OSError:
                cwd = raw
            rows.setdefault(pid, cwd)
    return sorted(rows.items())


def _lsof_scan_snapshot() -> dict:
    """The read-only lsof cwd census leg (sudo -n lsof -a -d cwd -Fpn)."""
    command_text = os.environ.get("WORKTREE_RETIRE_LSOF_CMD", DEFAULT_LSOF_CMD)
    command = shlex.split(command_text)
    snapshot = {
        "source": "lsof",
        "command": shlex.join(command) if command else command_text,
        "exit": 124,
        "stdout": "",
        "stderr": "",
        "error": None,
        "rows": [],
        "used": False,
    }
    if not command:
        snapshot["error"] = "empty-lsof-command"
        return snapshot
    try:
        child = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
    except OSError as exc:
        snapshot["error"] = f"lsof-exec-failed:{type(exc).__name__}:{exc}"
        return snapshot
    child_pid = child.pid
    try:
        out, err = child.communicate(timeout=120)
        rc = child.returncode
    except subprocess.TimeoutExpired:
        child.kill()
        out, err = child.communicate()
        rc = None
    snapshot["exit"] = 124 if rc is None else int(rc)
    snapshot["stdout"] = out
    snapshot["stderr"] = err
    rows = _parse_lsof_cwd_stream(out, os.getpid(), {child_pid})
    snapshot["rows"] = rows
    snapshot["used"] = rc == 0
    if rc != 0:
        snapshot["error"] = err.strip() or out.strip() or f"rc={rc}"
    return snapshot


def _parse_occupancy_census_file(text: str, own_pid: int) -> list[tuple[int, str]]:
    """Parse a pre-collected table: `pid<TAB>cwd` lines OR lsof -Fpn pairs."""
    rows: dict[int, str] = {}
    current: int | None = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if "\t" in line:
            left, right = line.split("\t", 1)
            left = left.strip()
            if not left.isdigit():
                continue
            pid, raw = int(left), right.strip()
        elif line.startswith("p") and line[1:].isdigit():
            current = int(line[1:])
            continue
        elif line.startswith("n") and current is not None:
            pid, raw = current, line[1:]
        else:
            continue
        if pid == own_pid or raw.endswith(" (deleted)"):
            continue
        try:
            cwd = os.path.realpath(raw)
        except OSError:
            cwd = raw
        rows.setdefault(pid, cwd)
    return sorted(rows.items())


def _file_scan_snapshot(path: str) -> dict:
    snapshot = {
        "source": "file",
        "command": f"read {path}",
        "exit": 0,
        "stdout": "",
        "stderr": "",
        "error": None,
        "rows": [],
        "used": False,
    }
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError as exc:
        snapshot["exit"] = 2
        snapshot["error"] = f"occupancy-census-unreadable:{type(exc).__name__}:{exc}"
        return snapshot
    snapshot["rows"] = _parse_occupancy_census_file(text, os.getpid())
    snapshot["stdout"] = text
    snapshot["used"] = True
    return snapshot


def _proc_complete(snapshot: dict) -> bool:
    return not snapshot.get("error") and int(snapshot.get("unreadable", 0)) == 0


def capture_occupancy(source: str = "auto", census_path: str | None = None) -> dict:
    """Build ONE occupancy census from the selected source(s).

    auto: /proc first; if incomplete, run lsof and merge; still incomplete =>
    fail closed.  proc: /proc only.  lsof: lsof only.  file: the pre-collected
    --occupancy-census table.  Sources that ran are always recorded.
    """
    source = (source or "auto").strip().lower()
    components: list[dict] = []
    rows: list[tuple[int, str]] = []
    proc_present = 0
    proc_readable = 0
    lsof_used = False
    lsof_entries = 0
    unreadable_after: int | None = None
    complete = False
    error: str | None = None
    source_used = source

    if source == "file":
        if not census_path:
            error = "occupancy-census-not-provided"
            components.append({
                "source": "file", "command": "(none)", "exit": 2,
                "stdout": "", "stderr": error, "error": error, "rows": [],
            })
        else:
            snapshot = _file_scan_snapshot(census_path)
            components.append(snapshot)
            rows = snapshot["rows"]
            complete = not snapshot["error"]
            error = snapshot["error"]
            unreadable_after = 0 if complete else None
        source_used = "file"
    elif source == "lsof":
        snapshot = _lsof_scan_snapshot()
        components.append(snapshot)
        rows = snapshot["rows"]
        lsof_used = bool(snapshot["used"])
        lsof_entries = len(rows)
        complete = lsof_used
        error = snapshot["error"]
        unreadable_after = 0 if complete else None
        source_used = "lsof"
    else:
        proc = _proc_scan_snapshot()
        components.append(proc)
        proc_present = int(proc.get("present", 0))
        proc_readable = len(proc["rows"])
        rows = list(proc["rows"])
        unreadable_pids = set(int(pid) for pid in proc.get("unreadable_pids", []))
        if _proc_complete(proc):
            complete = True
            unreadable_after = 0
            source_used = "proc"
        elif source == "auto":
            lsof = _lsof_scan_snapshot()
            components.append(lsof)
            lsof_used = bool(lsof["used"])
            lsof_entries = len(lsof["rows"])
            merged = {pid: cwd for pid, cwd in proc["rows"]}
            for pid, cwd in lsof["rows"]:
                merged.setdefault(pid, cwd)
            rows = sorted(merged.items())
            covered = {pid for pid, _cwd in lsof["rows"]}
            remaining = unreadable_pids - covered
            unreadable_after = len(remaining)
            if proc.get("error"):
                complete = lsof_used
            else:
                complete = lsof_used and not remaining
            source_used = "proc+lsof"
            if not complete:
                error = (
                    lsof.get("error")
                    or proc.get("error")
                    or f"unreadable_after_merge={unreadable_after}"
                )
        else:  # explicit proc only
            complete = False
            unreadable_after = len(unreadable_pids)
            error = proc.get("error") or f"unreadable_after_merge={unreadable_after}"
            source_used = "proc"

    leg_exit = 0
    if components:
        last_exit = components[-1].get("exit", 0)
        leg_exit = 124 if last_exit is None else int(last_exit)
    return {
        "source_used": source_used,
        "proc_present": proc_present,
        "proc_readable": proc_readable,
        "lsof_used": lsof_used,
        "lsof_entries": lsof_entries,
        "unreadable_after_merge": unreadable_after,
        "complete": bool(complete),
        "error": error,
        "rows": rows,
        "components": components,
        "leg_exit": leg_exit,
    }


def occupancy_complete(snapshot: dict | None) -> bool:
    return bool(snapshot) and bool(snapshot.get("complete"))


def occupancy_signature(snapshot: dict | None):
    if not snapshot:
        return None
    return (
        snapshot.get("source_used"),
        bool(snapshot.get("complete")),
        snapshot.get("error"),
        snapshot.get("unreadable_after_merge"),
        tuple(sorted(snapshot.get("rows", []))),
    )


def cwd_inside(cwd: str, candidate_real: str) -> bool:
    """Boundary-anchored: cwd == realpath OR cwd starts with realpath + '/'."""
    real = candidate_real.rstrip("/") or "/"
    path = cwd.rstrip("/") or "/"
    if path == real:
        return True
    if real == "/":
        return path.startswith("/")
    return path.startswith(real + "/")


def occupancy_for(candidate_real: str, snapshot: dict | None) -> dict:
    """The common occupancy verdict for ONE candidate: unheld / held / unknown."""
    if not snapshot:
        return {
            "verdict": "unknown",
            "pids": [],
            "reason": "process-census-incomplete(scan-unavailable)",
        }
    pids = sorted(
        pid for pid, cwd in snapshot.get("rows", []) if cwd_inside(cwd, candidate_real)
    )
    if pids:
        return {
            "verdict": "held",
            "pids": pids,
            "reason": "held-by-live-process(pids=" + ",".join(map(str, pids)) + ")",
        }
    if not snapshot.get("complete"):
        detail = snapshot.get("error") or (
            f"unreadable_after_merge={snapshot.get('unreadable_after_merge')}"
        )
        return {
            "verdict": "unknown",
            "pids": [],
            "reason": f"process-census-incomplete({detail})",
        }
    return {"verdict": "unheld", "pids": [], "reason": None}


def held_display(candidate: dict) -> str:
    held = candidate.get("held") or {}
    verdict = held.get("verdict", "unknown")
    pids = held.get("pids") or []
    if verdict == "held":
        return "held:pids:" + ",".join(map(str, pids)) if pids else "held"
    return verdict


# ─────────────────────────────────────────────────────────────────────────────
# Release journal — keep roles (current / rollback / staged-unpromoted) and
# the successor-promoted proof.
# ─────────────────────────────────────────────────────────────────────────────


def load_state(install_root: str):
    for path in (
        os.path.join(install_root, "releases", "state.json"),
        os.path.join(install_root, "state.json"),
    ):
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    return json.load(handle), None
            except (OSError, ValueError) as exc:
                return None, f"unreadable-state-json({path}): {type(exc).__name__}: {exc}"
    return None, "no-state-json"


def journal_facts(state: object):
    """Walk the journal IN ORDER.

    Returns ``(staged, promoted)``: ``staged`` maps a version tag to its
    tuple for every `staged` event with NO LATER promote event naming it;
    ``promoted`` is the tuple list named by events whose name contains
    "promot".  Rollback/abort/failure events prove nothing and are ignored.
    """
    staged: dict[str, tuple[int, ...]] = {}
    promoted: list[tuple[int, ...]] = []
    if not isinstance(state, dict):
        return staged, promoted
    history = state.get("history")
    if not isinstance(history, list):
        return staged, promoted
    for event in history:
        if not isinstance(event, dict):
            continue
        name = str(event.get("event", "")).strip().lower()
        detail = str(event.get("detail", ""))
        blob_parts = [str(event.get(key, "")) for key in ("tag", "version", "release", "detail") if event.get(key)]
        blob = " ".join(blob_parts)
        match = VERSION_RE.search(blob)
        version = parse_version(match.group(0)) if match else None
        if name == "staged" or ("staged" in detail.lower() and "promot" not in name):
            if match and version is not None:
                staged[match.group(0)] = version
        if "promot" in name and match and version is not None:
            promoted.append(version)
            staged.pop(match.group(0), None)
            for tag, staged_version in list(staged.items()):
                if version_eq(staged_version, version):
                    staged.pop(tag)
    return staged, promoted


def scripts_pin_paths(state: object, repo: str) -> set[str]:
    """Paths the journal names alongside ``scripts_pin`` (+ the canonical name)."""
    paths = {os.path.realpath(repo + "-wt-scripts-pin")}
    seen: set[str] = set()

    def walk(value: object) -> None:
        if isinstance(value, str):
            if "scripts_pin" not in value:
                return
            for token in re.findall(r"/[^\s\"',;()]+", value):
                cleaned = token.rstrip(".:")
                if cleaned and cleaned not in seen:
                    seen.add(cleaned)
                    paths.add(os.path.realpath(cleaned))
        elif isinstance(value, dict):
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(state)
    return paths


#: THE STAGED-RELEASE CROSS-CHECK — the keep-role label and the reason token
#: for a staged release whose RELEASE DIRECTORY no longer exists.  THE TOKENS
#: ARE IDENTICAL to the sibling executor
#: (scripts/maintenance/retire_stage_trees.sh): two implementations of ONE
#: rule must not drift — a label that means one thing here and another thing
#: there is a defect waiting to happen.
KEEP_ROLE_STAGED_RELEASE_VOID = "staged-release-void"
REASON_STAGED_RELEASE_DIR_ABSENT = "staged-release-dir-absent"

#: The three states of the staged release's directory.
STAGED_DIR_PRESENT = "present"
STAGED_DIR_ABSENT = "absent"
STAGED_DIR_UNKNOWN = "unknown"


def install_root_of(ctx: dict) -> str | None:
    """The install root carried by the decision context, or None.

    ONE SOURCE OF TRUTH: `make_context` opens the release journal with
    `load_state(args.install_root)` and reads `current` / `rollback` from
    THAT journal, so the install root is carried through the SAME place —
    never a second, parallel source.
    """
    root = ctx.get("install_root")
    if not root:
        return None
    return str(root)


def staged_release_dir_state(version_tag: str | None, ctx: dict) -> str:
    """``present`` / ``absent`` / ``unknown`` for the staged release's dir.

    The release payload of tag ``V`` lives at ``<install_root>/releases/V``.

    WHY THE CROSS-CHECK EXISTS (the defect it repairs)
    --------------------------------------------------
    ``scripts/upgrade/lib.sh``'s ``retention_evict`` REMOVES a release
    directory but LEAVES the journal's ``staged`` row in place.  The keep
    rule then reads that row as "staged, not promoted" and pins the stage
    trees of the evicted releases FOREVER (measured on the live host: the
    stage trees of v0.32.51 / v0.32.52 / v03247 hold 4,896,174,080 B of
    REAL allocated blocks).  The cross-check is the chosen repair: a staged
    role whose release directory is gone is VOID.

    THE WRITE-SIDE ALTERNATIVE WAS REJECTED: the ``staged`` row's format is
    FROZEN (it is greppable by ``_retention_staged_line`` in
    ``scripts/upgrade/lib.sh``), so the row cannot be annotated in place; and
    a write-side repair reaches only the rows written AFTER it — the
    HISTORICAL rows (the ones that pin the trees today) would survive it.
    The read-side cross-check covers EVERY row, present and future.

    UNKNOWN IS NOT ABSENT — fail closed
    -----------------------------------
    The state is UNKNOWN (and the keep role is KEPT) when:
      * the install root is absent from the context, missing, or unreadable;
      * the RELEASE AREA ``<install_root>/releases`` does not exist or is
        unreadable — an install root may legitimately carry its journal at
        ``<install_root>/state.json`` with NO release area at all
        (``load_state`` reads BOTH), so the absence of ``releases/V`` then
        proves NOTHING about the release;
      * the tag is unknown, or the directory cannot be stat'ed for a reason
        other than "it is not there".

    A keep role is NEVER dropped on an unknown.
    """
    root = install_root_of(ctx)
    if root is None:
        return STAGED_DIR_UNKNOWN
    area = os.path.join(root, "releases")
    try:
        area_stat = os.stat(area)
    except OSError:
        # No release area (or it cannot be read): UNKNOWN, never ABSENT.
        return STAGED_DIR_UNKNOWN
    if not stat.S_ISDIR(area_stat.st_mode):
        return STAGED_DIR_UNKNOWN
    if not version_tag:
        return STAGED_DIR_UNKNOWN
    try:
        tag_stat = os.stat(os.path.join(area, version_tag))
    except FileNotFoundError:
        return STAGED_DIR_ABSENT
    except OSError:
        return STAGED_DIR_UNKNOWN
    if not stat.S_ISDIR(tag_stat.st_mode):
        return STAGED_DIR_ABSENT
    return STAGED_DIR_PRESENT


def stage_keep_decision(version: tuple[int, ...], version_tag: str | None, ctx: dict) -> dict:
    """The keep-role decision for a stage tree.

    Returns ``{"role": str | None, "void_label": str | None}``:

      * ``role`` is ``current`` / ``rollback`` / ``staged`` / ``in-pipeline``
        (a KEEP role) or None (no keep role — a retire candidate);
      * ``void_label`` is set ONLY when the ``staged`` role was CONSIDERED
        and VOIDED because the staged release's directory no longer exists.
        The role is then NOT ``staged``: the candidate falls through to the
        NORMAL ladder, and the label + the reason token are RECORDED on it.

    THE CROSS-CHECK NEVER REMOVES ANYTHING: it decides the keep role only.
    """
    current = parse_version(ctx.get("current"))
    rollback = parse_version(ctx.get("rollback"))
    if current is not None and version_eq(current, version):
        return {"role": "current", "void_label": None}
    if rollback is not None and version_eq(rollback, version):
        return {"role": "rollback", "void_label": None}
    staged = (
        (version_tag is not None and version_tag in (ctx.get("staged_tags") or ()))
        or version in (ctx.get("staged_versions") or ())
        or (version_tag is not None and version_tag in (ctx.get("staged_journal_tags") or ()))
        or version in (ctx.get("staged_journal_versions") or ())
    )
    if staged:
        state = staged_release_dir_state(version_tag, ctx)
        if state == STAGED_DIR_PRESENT:
            return {"role": "staged", "void_label": None}
        if state == STAGED_DIR_ABSENT:
            # The release directory is GONE: the staged role is VOID.
            return {"role": None, "void_label": KEEP_ROLE_STAGED_RELEASE_VOID}
        # UNKNOWN — the keep role is KEPT (never dropped on an unknown).
        return {"role": "staged", "void_label": None}
    if current is not None and version_gt(version, current):
        return {"role": "in-pipeline", "void_label": None}
    return {"role": None, "void_label": None}


def stage_keep_role(version: tuple[int, ...], version_tag: str | None, ctx: dict) -> str | None:
    """The keep ROLE of a stage tree, or None when it is a retire candidate.

    The narrow, role-only view of `stage_keep_decision`; the cross-check's
    void is reported by the decision (label + reason), not by this wrapper.
    """
    return stage_keep_decision(version, version_tag, ctx)["role"]


def successor_proven(version: tuple[int, ...], ctx: dict) -> tuple[bool, str]:
    """A successful promote of a release NEWER than ``version`` is proven."""
    for field in ("current", "previous"):
        candidate = parse_version(ctx.get(field))
        if candidate is not None and version_gt(candidate, version):
            return True, field
    for promoted in ctx.get("promoted_versions") or []:
        if promoted is not None and version_gt(promoted, version):
            return True, "promoted-history"
    return False, "successor-unproven(no-later-promotion)"


# ─────────────────────────────────────────────────────────────────────────────
# Measurement — df (authoritative bytes_freed), du REAL vs APPARENT, newest
# write (bounded, per-tree timeout; timeout/unreadable = UNKNOWN).
# ─────────────────────────────────────────────────────────────────────────────


def df_snapshot(path: str):
    """``(snapshot, raw_lines, error)`` for df -B1 on ``path``."""
    rc, out, err = run(["df", "-B1", path], timeout=30)
    if rc != 0:
        return None, [], (err.strip() or f"rc={rc}")
    lines = [line for line in out.splitlines() if line.strip()]
    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 4:
            continue
        try:
            size = int(parts[1])
            used = int(parts[2])
            avail = int(parts[3])
        except ValueError:
            continue
        ratio = (used / size) if size else None
        snapshot = {
            "size": size,
            "used": used,
            "avail": avail,
            "ratio": round(ratio, 6) if ratio is not None else None,
        }
        return snapshot, lines, (err.strip() or None)
    return None, lines, "df-unparseable"


def du_bytes(path: str, timeout: float, apparent: bool):
    """``(bytes, error)``.  REAL = `du -s --block-size=1`; APPARENT = `du -sb`."""
    cmd = ["du", "-sb", path] if apparent else ["du", "-s", "--block-size=1", path]
    rc, out, err = run(cmd, timeout=timeout)
    if rc != 0:
        return None, (err.strip() or f"rc={rc}")
    first = out.strip().splitlines()[0].split()[0] if out.strip() else ""
    try:
        return int(first), None
    except ValueError:
        return None, f"du-unparseable:{out.strip()[:120]}"


def newest_write_age(root: str, maxdepth: int, timeout: float):
    """``(age_days, error)`` for the newest mtime at depth <= maxdepth.

    Root mtimes are clobbered, so the walk takes the newest mtime anywhere
    in the bounded tree (files AND directories, as `find -maxdepth N`
    reports them).  A deadline of ``timeout`` seconds and an unreadable root
    both yield ``(None, reason)`` — UNKNOWN, never "cold".
    """
    try:
        newest = os.stat(root).st_mtime
    except OSError as exc:
        return None, f"unreadable-root:{type(exc).__name__}"
    deadline = time.monotonic() + timeout
    stack: list[tuple[str, int]] = [(root, 0)]
    while stack:
        if time.monotonic() > deadline:
            return None, f"timeout>{timeout}s"
        dirpath, depth = stack.pop()
        try:
            entries = list(os.scandir(dirpath))
        except OSError:
            continue
        for entry in entries:
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if info.st_mtime > newest:
                newest = info.st_mtime
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                is_dir = False
            if is_dir and depth < maxdepth:
                stack.append((entry.path, depth + 1))
    return (time.time() - newest) / 86400.0, None


# ─────────────────────────────────────────────────────────────────────────────
# Classification
# ─────────────────────────────────────────────────────────────────────────────


def report_only_label(real: str, base: str, record: dict, ctx: dict) -> str | None:
    """The report-only class label, or None when the registration is a candidate."""
    for protected in ctx["protect"]:
        if path_is_within(real, protected):
            return RO_PROTECTED
    if record.get("missing") or not os.path.isdir(real):
        return RO_MISSING
    if path_is_within(real, "/tmp"):
        return RO_TMP
    if not ctx.get("retire_base_class"):
        for pattern in BASE_PATTERNS:
            if pattern.search(base):
                return RO_BASE
    if (
        real in ctx["pin_paths"]
        or base == "ensemble-src-wt-scripts-pin"
        or real == os.path.realpath(ctx["repo"] + "-wt-scripts-pin")
    ):
        return RO_SCRIPTS_PIN
    latest_branch = ctx["latest_ref"].rsplit("/", 1)[-1]
    branch = record.get("branch")
    if branch and branch in (
        f"refs/heads/{latest_branch}",
        ctx["latest_ref"],
        latest_branch,
    ):
        return RO_LATEST_BRANCH
    if record.get("locked"):
        return RO_LOCKED
    if path_is_within(real, RECLAIM_ARCHIVE):
        return RO_ARCHIVE
    if base == "system.img":
        return RO_SYSTEM_IMAGE
    if base.lower().endswith(".qcow2"):
        return RO_QCOW2
    return None


def pushed_proof(cwd: str, head: str, branch: str | None):
    """Per-tree pushed truth: ``(pushed, unpushed_count, reason)``.

    Named branch: ``refs/remotes/origin/<branch>`` must exist and
    ``rev-list --count origin/<branch>..HEAD`` must be 0.  Detached: HEAD
    must be reached by >= 1 ``refs/remotes/*`` ref and that ref's count must
    be 0.  A missing remote ref is NOT pushed — never "assume pushed".
    """
    if branch:
        short = branch[len("refs/heads/"):] if branch.startswith("refs/heads/") else branch
        ref = f"refs/remotes/origin/{short}"
        if rev_parse(cwd, ref) is None:
            return False, None, f"no-remote-ref:{ref}"
        count = rev_list_count(cwd, f"{ref}..HEAD")
        if count is None:
            return None, None, f"rev-list-failed:{ref}..HEAD"
        return count == 0, count, None
    refs, error = remote_refs_containing(cwd, head)
    if refs is None:
        return None, None, f"for-each-ref-failed:{error}"
    if not refs:
        return False, None, "no-remote-ref-contains-HEAD"
    ref = refs[0]
    count = rev_list_count(cwd, f"{ref}..HEAD")
    if count is None:
        return None, None, f"rev-list-failed:{ref}..HEAD"
    return count == 0, count, None


def _public_candidate(candidate: dict) -> dict:
    return {
        "path": candidate["path"],
        "class": candidate["class"],
        "verdict": candidate["verdict"],
        "reasons": list(candidate["reasons"]),
        "head": candidate["head"],
        "branch": candidate["branch"],
        "detached": candidate["detached"],
        "locked": candidate["locked"],
        "clean": candidate["clean"],
        "untracked": candidate["untracked"],
        "pushed": candidate["pushed"],
        "unpushed_branch": candidate["unpushed_branch"],
        "unpushed_latest": candidate["unpushed_latest"],
        "reachable_latest": candidate["reachable_latest"],
        "newest_write_age_days": candidate["newest_write_age_days"],
        "real_bytes": candidate["real_bytes"],
        "apparent_bytes": candidate["apparent_bytes"],
        "is_stage": candidate["is_stage"],
        "stage_version": candidate["stage_version"],
        "keep_role": candidate["keep_role"],
        "held": {
            "verdict": (candidate.get("held") or {}).get("verdict", "unknown"),
            "pids": list((candidate.get("held") or {}).get("pids", [])),
        },
    }


def tree_real_bytes(real: str, ctx: dict):
    """REAL bytes for one tree, reusing the fleet census measurement if present."""
    cached = (ctx.get("fleet_per_tree") or {}).get(real)
    if cached is not None:
        return cached, None
    return du_bytes(real, ctx["du_timeout"], apparent=False)


def _measure_for_manifest(candidate: dict, real: str, ctx: dict) -> list[str]:
    """Fill real/apparent bytes + tree_sha; return the named refusal reasons."""
    reasons: list[str] = []
    real_bytes, real_err = tree_real_bytes(real, ctx)
    apparent_bytes, apparent_err = du_bytes(real, ctx["du_timeout"], apparent=True)
    candidate["real_bytes"] = real_bytes
    candidate["apparent_bytes"] = apparent_bytes
    if real_bytes is None:
        reasons.append(f"measurement-unknown(real:{real_err})")
    if apparent_bytes is None:
        reasons.append(f"measurement-unknown(apparent:{apparent_err})")
    tree_sha = rev_parse(real, "HEAD^{tree}")
    if tree_sha is None:
        reasons.append("tree-sha-unavailable")
    candidate["_tree_sha"] = tree_sha
    return reasons


def _evaluate_inner(record: dict, ctx: dict) -> dict | None:
    """Classify ONE registration.  The canonical checkout is never a candidate."""
    real = record["real"]
    if real == ctx["canonical"]:
        return None
    base = os.path.basename(real.rstrip(os.sep)) or real
    # ── THE STAGE CLASS — DECISION POINT (read this before widening it) ─────
    #
    # THIS PLANNER'S CLASS IS THE NAME GLOB.  `docs/runbooks/stage-tree-
    # lifecycle.md` §3 defines the class by CONTENT: a release stage tree is
    # (a) DETACHED at a release tag AND (b) CARRYING BOTH build-provenance
    # sidecars (`dist/ensemble-prod.build-provenance.json` and
    # `frontend/dist/frontend/browser/index.html.build-provenance.json`).
    # The name is a HINT in the runbook, never the definition — so THE GLOB
    # IS WIDER THAN THE RUNBOOK'S PREDICATE: it admits FE-only trees and
    # branch-attached trees that the content predicate puts OUT of the class.
    #
    # (i)   THE DIVERGENCE IS RECORDED, NOT REPAIRED.  The parallel executor
    #       `scripts/maintenance/retire_stage_trees.sh` implements the CONTENT
    #       predicate; THIS planner implements the GLOB.  Two implementations
    #       of one class WILL drift — that divergence is named here so a
    #       reader of either side knows which predicate it is looking at.
    # (ii)  THIS COMMISSION DID NOT WIDEN ANYTHING and DID NOT REWRITE THE
    #       CLASS LOGIC.  The class predicate, the removal verbs, the
    #       thresholds and the axes are UNCHANGED; the ONLY change is in the
    #       KEEP-ROLE decision below (the staged-release cross-check), which
    #       adds a label and a reason and removes NOTHING.
    # (iii) THE REJECTED WIDENINGS (and what each would admit):
    #         * "at least ONE sidecar"  => wt-stage-v0.32.43 / wt-stage-v0.32.44
    #         * "branch-attached at the tag" => ensemble-src-wt-stage-v0.32.16
    #       Both were rejected: each ADMITS trees the runbook's content
    #       predicate excludes (a tree carrying only the FE sidecar; a tree
    #       attached to a branch rather than detached at the tag), and
    #       widening the class is a release-content decision ABOVE this
    #       module.  The class is left EXACTLY as it was.
    is_stage = bool(fnmatch.fnmatch(base, STAGE_GLOB))
    is_base = any(pattern.search(base) for pattern in BASE_PATTERNS)
    version_tag = stage_version_tag(base) if is_stage else None

    candidate = {
        "path": real,
        "class": None,
        "verdict": None,
        "reasons": [],
        "head": record.get("head"),
        "branch": record.get("branch"),
        "detached": bool(record.get("detached")) or not record.get("branch"),
        "locked": bool(record.get("locked")),
        "clean": None,
        "untracked": None,
        "pushed": None,
        "unpushed_branch": None,
        "unpushed_latest": None,
        "reachable_latest": None,
        "newest_write_age_days": None,
        "real_bytes": None,
        "apparent_bytes": None,
        "is_stage": is_stage,
        "stage_version": version_tag,
        "keep_role": None,
        "held": {"verdict": "unknown", "pids": []},
        "_tree_sha": None,
    }
    if not candidate["head"] and os.path.isdir(real):
        candidate["head"] = rev_parse(real, "HEAD")

    # ── LIVE-PROCESS OCCUPANCY (common to every rule): computed from the ONE
    #    run-wide cwd snapshot; a held/unknown verdict BLOCKS a rule candidate.
    occupancy = occupancy_for(real, ctx.get("occupancy"))
    candidate["held"] = {"verdict": occupancy["verdict"], "pids": list(occupancy["pids"])}
    candidate["_occupancy_reason"] = occupancy["reason"]
    candidate["_gated"] = True

    # ── REPORT-ONLY classes: never candidates, whatever their hygiene.  They
    #    stay REPORT and held=unknown under ANY census (ordering fix).
    # ────────────────────────────────────────────────────────────────────────
    label = report_only_label(real, base, record, ctx)
    if label is not None:
        candidate["class"] = label
        candidate["verdict"] = V_REPORT
        candidate["reasons"] = [label]
        candidate["_gated"] = False
        return candidate

    # ── THE HOUSE HOLD MARKERS ─────────────────────────────────────────────
    # A marker that names this tree is an EXPLICIT operator assertion: the
    # tree is held and is NEVER proposed for retirement (the house reason
    # token is "held-by-name", the same token the tmp sweeper uses).  The
    # check sits BEFORE the registry gate and the rule ladder because a hold
    # is a statement about THIS tree, not about its class.
    if ctx.get("held_paths") and real in ctx["held_paths"]:
        candidate["class"] = "stage" if is_stage else ("base" if is_base else "worktree")
        candidate["verdict"] = V_REPORT
        candidate["reasons"] = [REASON_HELD_BY_NAME]
        candidate["_gated"] = False  # a hold is a KEEP: never gated, never retired
        return candidate

    # ── REGISTRY GATE: before anything else. ────────────────────────────────
    gate = registry_gate(real, ctx["raw"])
    if gate is not None:
        candidate["class"] = "stage" if is_stage else ("base" if is_base else "worktree")
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [gate]
        return candidate

    # ── Cleanliness (untracked counts; ignored does not). ───────────────────
    status_lines, status_error = porcelain_status(real)
    if status_lines is None:
        candidate["class"] = "stage" if is_stage else ("base" if is_base else "worktree")
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [f"status-unknown:{status_error}"]
        return candidate
    candidate["clean"] = not status_lines
    candidate["untracked"] = sum(1 for line in status_lines if line.startswith("??"))

    if not candidate["head"]:
        candidate["class"] = "stage" if is_stage else ("base" if is_base else "worktree")
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = ["head-unavailable"]
        return candidate

    # ── Per-tree latest count + D4 reachability. ────────────────────────────
    latest_count = rev_list_count(real, f"{ctx['latest_ref']}..HEAD")
    candidate["unpushed_latest"] = latest_count
    candidate["reachable_latest"] = None if latest_count is None else latest_count == 0
    uncovered = d4_count(real, candidate["head"])
    d4_reason = None
    if uncovered is None:
        d4_reason = "d4-reachability-unknown"
    elif uncovered > 0:
        d4_reason = f"d4-protect(commits-nowhere-else:{uncovered})"

    # ── STAGE CLASS — evaluated ONLY under rule (c). ────────────────────────
    if is_stage:
        candidate["class"] = "stage"
        version = parse_version(version_tag) if version_tag else None
        if version is None:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = ["stage-version-unparseable"]
            return candidate
        decision = stage_keep_decision(version, version_tag, ctx)
        role = decision["role"]
        if role is not None:
            candidate["keep_role"] = role
            candidate["verdict"] = V_REPORT
            candidate["reasons"] = [f"keep-role:{role}"]
            candidate["_gated"] = False  # KEEP roles stay REPORT, held=unknown
            return candidate
        # ── THE STAGED ROLE WAS CONSIDERED AND VOIDED: the staged release's
        #    directory no longer exists, so the stage tree is NOT pinned by
        #    it.  The keep-role label + the reason token are RECORDED and
        #    the candidate FALLS THROUGH to the normal ladder below — this
        #    change decides the keep role ONLY; it removes nothing, and the
        #    ladder's own gates (successor proof, D4, cleanliness, pushed)
        #    still decide what happens next.
        void_reasons: list[str] = []
        if decision["void_label"]:
            # The keep-role field records the VOIDED role label (the tree is
            # NOT kept by it — it fell through); the ladder's own verdict and
            # reasons follow.  An in-pipeline tree below overwrites the label
            # with the role that actually keeps it.
            candidate["keep_role"] = decision["void_label"]
            void_reasons = [
                f"keep-role:{decision['void_label']}",
                REASON_STAGED_RELEASE_DIR_ABSENT,
            ]
        current_version = parse_version(ctx.get("current")) if ctx.get("current") else None
        if current_version is None:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = [*void_reasons, "stage-current-unproven(no-state-json-current)"]
            return candidate
        if not version_gt(current_version, version):
            # Defensive: anything not recognised above and not below the
            # current release is in-pipeline and is KEPT.
            candidate["keep_role"] = "in-pipeline"
            candidate["verdict"] = V_REPORT
            candidate["reasons"] = [*void_reasons, "keep-role:in-pipeline"]
            candidate["_gated"] = False
            return candidate
        reasons: list[str] = []
        if not candidate["clean"]:
            reasons.append(f"dirty={len(status_lines)}")
        if candidate["unpushed_latest"] is None:
            reasons.append("latest-count-unknown")
        elif candidate["unpushed_latest"] > 0:
            reasons.append(f"unpushed-latest={candidate['unpushed_latest']}")
        proven, proof = successor_proven(version, ctx)
        if not proven:
            reasons.append(proof)
        if d4_reason is not None:
            reasons.append(d4_reason)
        if reasons:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = [*void_reasons, *reasons]
            return candidate
        reasons = _measure_for_manifest(candidate, real, ctx)
        if reasons:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = [*void_reasons, *reasons]
            return candidate
        candidate["verdict"] = V_RETIRE
        candidate["reasons"] = [
            *void_reasons,
            f"superseded(version={version_tag},current={ctx.get('current')})",
            "clean",
            "latest-contained",
        ]
        return candidate

    # ── NON-STAGE worktrees: rule (a) merged+pushed, else rule (b). ─────────
    candidate["class"] = "worktree"
    if d4_reason is not None:
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [d4_reason]
        return candidate

    measure_reasons = []
    real_bytes, real_err = tree_real_bytes(real, ctx)
    apparent_bytes, apparent_err = du_bytes(real, ctx["du_timeout"], apparent=True)
    candidate["real_bytes"] = real_bytes
    candidate["apparent_bytes"] = apparent_bytes
    if real_bytes is None:
        measure_reasons.append(f"measurement-unknown(real:{real_err})")
    if apparent_bytes is None:
        measure_reasons.append(f"measurement-unknown(apparent:{apparent_err})")

    # ── --retire-base-class (OPT-IN, default OFF): rule (a) ONLY, plus the
    #    process-cwd occupancy check.  Base trees never enter rule (b).
    if is_base:
        candidate["class"] = "base"
        if candidate["clean"] and candidate["reachable_latest"]:
            candidate["pushed"] = True
            reasons = list(measure_reasons)
            tree_sha = rev_parse(real, "HEAD^{tree}")
            if tree_sha is None:
                reasons.append("tree-sha-unavailable")
            candidate["_tree_sha"] = tree_sha
            if reasons:
                candidate["verdict"] = V_BLOCK
                candidate["reasons"] = reasons
                return candidate
            candidate["verdict"] = V_RETIRE
            candidate["reasons"] = [
                "base-class(retire-base-class)",
                "merged-into-latest",
                "porcelain-empty",
                "pushed",
            ]
            return candidate
        reasons = ["base-class:rule-a-not-proven"]
        if not candidate["clean"]:
            reasons.append(f"dirty={len(status_lines)}")
        if candidate["reachable_latest"] is None:
            reasons.append("latest-count-unknown")
        elif candidate["reachable_latest"] is False:
            reasons.append("not-merged-into-latest")
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = reasons
        return candidate

    # (a) MERGED+PUSHED — HEAD ancestor of latest_ref AND porcelain empty.
    if candidate["clean"] and candidate["reachable_latest"]:
        candidate["class"] = "merged-pushed"
        candidate["pushed"] = True
        reasons = list(measure_reasons)
        tree_sha = rev_parse(real, "HEAD^{tree}")
        if tree_sha is None:
            reasons.append("tree-sha-unavailable")
        candidate["_tree_sha"] = tree_sha
        if reasons:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = reasons
            return candidate
        candidate["verdict"] = V_RETIRE
        candidate["reasons"] = ["merged-into-latest", "porcelain-empty", "pushed"]
        return candidate

    # (b) ABANDONED — dirty and unpushed are HARD blocks, at any age.
    if not candidate["clean"]:
        candidate["class"] = "merged-pushed" if candidate["reachable_latest"] else "worktree"
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [f"dirty={len(status_lines)}"]
        return candidate
    pushed, unpushed_branch, push_error = pushed_proof(
        real, candidate["head"], candidate["branch"]
    )
    candidate["pushed"] = pushed
    candidate["unpushed_branch"] = unpushed_branch
    if pushed is not True:
        reason = push_error or (
            f"unpushed-branch={unpushed_branch}" if unpushed_branch else "unpushed-unknown"
        )
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [f"unpushed({reason})"]
        return candidate

    age, age_error = newest_write_age(real, ctx["maxdepth"], ctx["du_timeout"])
    candidate["newest_write_age_days"] = round(age, 3) if age is not None else None
    if age is None:
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [f"newest-write-unknown({age_error})"]
        return candidate
    if age < REPORT_WINDOW_DAYS:
        # <5d is NOT abandoned and NOT report-only: it is a BLOCKED candidate.
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [f"active(<{REPORT_WINDOW_DAYS:g}d)"]
        return candidate
    if age < ABANDONED_DAYS:
        candidate["verdict"] = V_REPORT
        candidate["reasons"] = ["abandoned-window(5-7d-report-only)"]
        return candidate
    candidate["class"] = "abandoned"
    reasons = list(measure_reasons)
    tree_sha = rev_parse(real, "HEAD^{tree}")
    if tree_sha is None:
        reasons.append("tree-sha-unavailable")
    candidate["_tree_sha"] = tree_sha
    if reasons:
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = reasons
        return candidate
    candidate["verdict"] = V_RETIRE
    candidate["reasons"] = [
        f"abandoned(age={age:.1f}d>={ABANDONED_DAYS:g}d)",
        "porcelain-empty",
        "pushed",
    ]
    return candidate


def evaluate(record: dict, ctx: dict) -> dict | None:
    """Rule verdict + the common occupancy gate.

    Report-only classes and stage KEEP roles are NEVER gated: they remain
    REPORT with held=unknown under any census.  Every other (rule) candidate
    becomes BLOCK when the census is held or incomplete.
    """
    candidate = _evaluate_inner(record, ctx)
    if candidate is None:
        return None
    if not candidate.pop("_gated", True):
        candidate["held"] = {"verdict": "unknown", "pids": []}
        candidate.pop("_occupancy_reason", None)
        return candidate
    reason = candidate.pop("_occupancy_reason", None)
    held = candidate.get("held") or {"verdict": "unknown", "pids": []}
    if held.get("verdict") != "unheld":
        blocker = reason or "process-census-incomplete(scan-unavailable)"
        candidate["verdict"] = V_BLOCK
        candidate["reasons"] = [blocker] + [
            item for item in candidate["reasons"] if item != blocker
        ]
    return candidate


def evaluate_all(ctx: dict) -> list[dict]:
    candidates = []
    for record in ctx["census"]:
        candidate = evaluate(record, ctx)
        if candidate is not None:
            candidates.append(candidate)
    return candidates


# ─────────────────────────────────────────────────────────────────────────────
# Positive controls — BEFORE any verdict is trusted.
# ─────────────────────────────────────────────────────────────────────────────


def _pc_git(*args, cwd: str | None = None):
    rc, out, err = run(["git", *[str(a) for a in args]], cwd=cwd, timeout=120)
    if rc != 0:
        raise RuntimeError(f"git {' '.join(str(a) for a in args)} failed: {err.strip()}")
    return out


def _pc_write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)


def _control_base_dir() -> str:
    """A non-/tmp base for the synthetic classifier fixture (tmp is report-only)."""
    for candidate in (
        os.path.join(os.path.expanduser("~"), ".cache"),
        os.path.expanduser("~"),
        os.getcwd(),
    ):
        if candidate and os.path.isdir(candidate):
            return candidate
    return tempfile.gettempdir()


def classifier_positive_control():
    """Build a throwaway repo and prove the three classifier obligations."""
    with tempfile.TemporaryDirectory(
        prefix="worktree-retire-pc-", dir=_control_base_dir()
    ) as tmp:
        origin = os.path.join(tmp, "origin.git")
        src = os.path.join(tmp, "src")
        _pc_git("init", "--bare", origin)
        _pc_git("init", src)
        _pc_git("-C", src, "config", "user.name", "worktree-retire-pc")
        _pc_git("-C", src, "config", "user.email", "pc@example.invalid")
        _pc_write(os.path.join(src, "README.md"), "positive control\n")
        _pc_git("-C", src, "add", "README.md")
        _pc_git("-C", src, "commit", "-m", "init")
        _pc_git("-C", src, "branch", "-M", "latest")
        _pc_git("-C", src, "remote", "add", "origin", origin)
        _pc_git("-C", src, "push", "-u", "origin", "latest")
        _pc_git("-C", src, "fetch", "origin")

        merged = os.path.join(tmp, "wt-merged")
        dirty = os.path.join(tmp, "wt-dirty")
        unpushed = os.path.join(tmp, "wt-unpushed")
        _pc_git("-C", src, "worktree", "add", "--detach", merged, "latest")
        _pc_git("-C", src, "worktree", "add", "--detach", dirty, "latest")
        _pc_write(os.path.join(dirty, "scratch-only-copy.txt"), "dirt\n")
        _pc_git("-C", src, "worktree", "add", "-b", "feature", unpushed, "latest")
        _pc_write(os.path.join(unpushed, "unpushed.txt"), "unpushed\n")
        _pc_git("-C", unpushed, "add", "unpushed.txt")
        _pc_git("-C", unpushed, "commit", "-m", "unpushed commit")

        census, raw, _store = build_census(src)
        ctx = {
            "repo": src,
            "canonical": os.path.realpath(src),
            "latest_ref": "origin/latest",
            "latest_sha": rev_parse(src, "origin/latest"),
            # No install root in the control: the staged-release cross-check
            # is UNKNOWN there, so a keep role is never dropped on an unknown.
            "install_root": None,
            "state": None,
            "current": None,
            "rollback": None,
            "previous": None,
            "staged_tags": set(),
            "staged_versions": set(),
            "staged_journal_tags": set(),
            "staged_journal_versions": set(),
            "promoted_versions": [],
            "pin_paths": set(),
            "protect": [],
            "raw": raw,
            "fingerprint": registry_fingerprint(raw),
            "census": census,
            "retire_base_class": False,
            # The classifier control exercises CLASSIFICATION only; it uses a
            # synthetic complete/empty process table so the occupancy gate is
            # a clean pass (the occupancy gate has its own synthetic controls).
            "occupancy": {
                "error": None, "rows": [], "present": 0,
                "inspectable": 0, "unreadable": 0, "complete": True,
            },
            "maxdepth": 3,
            "du_timeout": 10.0,
        }
        verdicts: dict[str, dict] = {}
        for record in census:
            candidate = evaluate(record, ctx)
            if candidate is not None:
                verdicts[os.path.basename(record["real"])] = {
                    "verdict": candidate["verdict"],
                    "reasons": candidate["reasons"],
                }
        merged_v = verdicts.get("wt-merged", {})
        dirty_v = verdicts.get("wt-dirty", {})
        unpushed_v = verdicts.get("wt-unpushed", {})
        merged_ok = merged_v.get("verdict") == V_RETIRE
        dirty_ok = dirty_v.get("verdict") == V_BLOCK and any(
            "dirty" in reason for reason in dirty_v.get("reasons", [])
        )
        unpushed_ok = unpushed_v.get("verdict") == V_BLOCK and any(
            "unpushed" in reason or "no-remote" in reason
            for reason in unpushed_v.get("reasons", [])
        )
        detail = {
            "merged_clean_retire": merged_ok,
            "dirty_block": dirty_ok,
            "unpushed_block": unpushed_ok,
            "verdicts": verdicts,
        }
        return merged_ok and dirty_ok and unpushed_ok, detail


def _write_exact_bytes(path: str, size: int) -> None:
    with open(path, "wb") as handle:
        written = 0
        while written < size:
            chunk = os.urandom(min(1024 * 1024, size - written))
            handle.write(chunk)
            written += len(chunk)
        handle.flush()
        os.fsync(handle.fileno())


def known_size_positive_control(receipt_dir: str):
    """Write known sizes; `du -s --block-size=1` must report each within 1 block."""
    os.makedirs(receipt_dir, exist_ok=True)
    detail: dict = {"allocated_block_bytes": CONTROL_BLOCK_BYTES}
    ok = True
    for label, size in (("large", CONTROL_LARGE_BYTES), ("small", CONTROL_SMALL_BYTES)):
        path = os.path.join(
            receipt_dir,
            f".worktree-retire-known-size-{label}-{os.getpid()}-{time.time_ns()}.bin",
        )
        measured = None
        measured_error = None
        try:
            _write_exact_bytes(path, size)
            fsync_dir(receipt_dir)
            measured, measured_error = du_bytes(path, 30.0, apparent=False)
            delta = abs(measured - size) if measured is not None else None
            leg_ok = measured is not None and delta is not None and delta <= CONTROL_BLOCK_BYTES
        except Exception as exc:
            leg_ok = False
            delta = None
            measured_error = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                os.unlink(path)
                fsync_dir(receipt_dir)
            except OSError:
                pass
        detail[label] = {
            "written_bytes": size,
            "du_real_bytes": measured,
            "delta_bytes": delta,
            "within_one_block": leg_ok,
            "error": measured_error,
        }
        ok = ok and leg_ok
    return ok, detail


def measurement_positive_control(receipt_dir: str):
    """df control: write 64 MiB under receipt-dir; used rises >=32 MiB, returns on delete."""
    os.makedirs(receipt_dir, exist_ok=True)
    size = CONTROL_DF_WRITE_BYTES
    path = os.path.join(
        receipt_dir, f".worktree-retire-positive-control-{os.getpid()}-{time.time_ns()}.bin"
    )
    before, _before_lines, before_err = df_snapshot(receipt_dir)
    if before is None:
        return False, {"error": f"df-before-failed:{before_err}"}
    written_ok = False
    try:
        _write_exact_bytes(path, size)
        fsync_dir(receipt_dir)
        written_ok = True
        after_write, _lines, write_err = df_snapshot(receipt_dir)
        if after_write is None:
            return False, {"error": f"df-after-write-failed:{write_err}"}
        rise = after_write["used"] - before["used"]
        write_ok = rise >= CONTROL_DF_RISE_BYTES
        os.unlink(path)
        fsync_dir(receipt_dir)
        after_delete, _dlines, delete_err = df_snapshot(receipt_dir)
        if after_delete is None:
            return False, {"error": f"df-after-delete-failed:{delete_err}"}
        delta = abs(after_delete["used"] - before["used"])
        delete_ok = delta <= CONTROL_DF_RETURN_BYTES
        detail = {
            "before_used": before["used"],
            "after_write_used": after_write["used"],
            "after_delete_used": after_delete["used"],
            "rise_bytes": rise,
            "rise_required_bytes": CONTROL_DF_RISE_BYTES,
            "return_delta_bytes": delta,
            "return_tolerance_bytes": CONTROL_DF_RETURN_BYTES,
            "write_ok": write_ok,
            "delete_ok": delete_ok,
        }
        return write_ok and delete_ok, detail
    finally:
        if written_ok or os.path.exists(path):
            try:
                os.unlink(path)
            except OSError:
                pass


def run_positive_controls(receipt_dir: str) -> dict:
    """Three legs, each fail-closed: classifier, known-size path, df."""
    classifier_ok = False
    classifier_detail: dict
    try:
        classifier_ok, classifier_detail = classifier_positive_control()
    except Exception as exc:  # a control that cannot run is a FAILED control
        classifier_detail = {"error": f"{type(exc).__name__}: {exc}"}
    known_ok = False
    known_detail: dict
    try:
        known_ok, known_detail = known_size_positive_control(receipt_dir)
    except Exception as exc:
        known_detail = {"error": f"{type(exc).__name__}: {exc}"}
    measurement_ok = False
    measurement_detail: dict
    try:
        measurement_ok, measurement_detail = measurement_positive_control(receipt_dir)
    except Exception as exc:
        measurement_detail = {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "classifier": "pass" if classifier_ok else "fail",
        "measurement": "pass" if measurement_ok else "fail",
        "known_size": "pass" if known_ok else "fail",
        "detail": {
            "classifier": classifier_detail,
            "known_size": known_detail,
            "measurement": measurement_detail,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Interval math
# ─────────────────────────────────────────────────────────────────────────────


def creation_counts(census: list[dict], canonical: str, days: int = 7) -> list[int]:
    """Rolling per-day counts of worktree-directory mtimes (a proxy, labelled)."""
    now = time.time()
    counts = [0] * days
    for record in census:
        real = record["real"]
        if real == canonical:
            continue
        try:
            mtime = os.stat(real).st_mtime
        except OSError:
            continue
        age_days = (now - mtime) / 86400.0
        bucket = 0 if age_days < 0 else int(age_days)
        if 0 <= bucket < days:
            counts[bucket] += 1
    return counts


def sampled_survivor_real_bytes(
    census: list[dict], canonical: str, retired_reals: set[str], timeout: float
):
    survivors = sorted(
        record["real"]
        for record in census
        if record["real"] != canonical
        and record["real"] not in retired_reals
        and os.path.isdir(record["real"])
    )
    if len(survivors) > 10:
        indexes = sorted({
            round(index * (len(survivors) - 1) / 9) for index in range(10)
        })
        picked = [survivors[index] for index in indexes]
    else:
        picked = survivors[:10]
    total = 0
    measured = 0
    for path in picked:
        value, _error = du_bytes(path, timeout, apparent=False)
        if value is not None:
            total += value
            measured += 1
    return total, measured, picked


def fleet_hardlink_census(census: list[dict], canonical: str, du_timeout: float, notes: list[str]):
    """Per-tree sum vs ONE deduped fleet invocation (hardlink discipline).

    Summing per-tree `du` numbers double-counts inodes shared by hardlinked
    worktree files; GNU `du -sc` with all paths as ARGUMENTS dedupes them
    within the single invocation.  The residual is recorded, never forced
    into a balance.
    """
    paths = sorted(
        record["real"]
        for record in census
        if record["real"] != canonical and os.path.isdir(record["real"])
    )
    per_tree_total = 0
    measured = 0
    failed = 0
    per_tree_bytes: dict[str, int] = {}
    for path in paths:
        value, _error = du_bytes(path, du_timeout, apparent=False)
        if value is None:
            failed += 1
        else:
            per_tree_bytes[path] = value
            per_tree_total += value
            measured += 1
    fleet = None
    if paths:
        command = ["du", "-sc", "--block-size=1", *paths]
        rc, out, err = run(command, timeout=max(300.0, float(du_timeout) * 4.0))
        if rc == 0 and out.strip():
            last = out.strip().splitlines()[-1].split()
            try:
                fleet = int(last[0])
            except (IndexError, ValueError):
                fleet = None
        if fleet is None:
            notes.append(
                "fleet deduped du failed ("
                + (err.strip() or f"rc={rc}")
                + "); hardlink residual unknown"
            )
    if failed:
        notes.append(
            f"fleet per-tree du: {failed} path(s) unmeasurable; "
            "per_tree_sum_real_bytes is a partial sum"
        )
    return {
        "fleet_real_bytes_deduped": fleet,
        "per_tree_sum_real_bytes": per_tree_total,
        "hardlink_residual_bytes": (
            (per_tree_total - fleet) if fleet is not None else None
        ),
        "measured_paths_count": measured,
        "fleet_paths_count": len(paths),
        "per_tree_bytes": per_tree_bytes,
    }


def compute_interval(
    df_after: dict | None,
    census: list[dict],
    canonical: str,
    retired_entries: list[dict],
    du_timeout: float,
    notes: list[str],
    fleet: dict | None = None,
) -> dict:
    counts = creation_counts(census, canonical)
    creations_per_day = sum(counts) / float(len(counts)) if counts else 0.0
    fleet = fleet or {}
    if (
        fleet.get("fleet_real_bytes_deduped") is not None
        and fleet.get("measured_paths_count")
    ):
        average_real_bytes = int(round(
            fleet["fleet_real_bytes_deduped"] / fleet["measured_paths_count"]
        ))
        average_source = (
            "deduped fleet mean (one du -sc invocation; hardlink-shared "
            "inodes counted once)"
        )
    else:
        retired_total = sum(
            entry.get("real_bytes") or 0 for entry in retired_entries
            if entry.get("real_bytes") is not None
        )
        retired_measured = sum(
            1 for entry in retired_entries if entry.get("real_bytes") is not None
        )
        survivor_total, survivor_measured, _picked = sampled_survivor_real_bytes(
            census, canonical, {entry["path"] for entry in retired_entries}, du_timeout
        )
        measured_total = retired_measured + survivor_measured
        average_real_bytes = (
            int(round((retired_total + survivor_total) / measured_total))
            if measured_total
            else None
        )
        average_source = (
            "per-tree mean over retired + up to 10 sampled survivors "
            "(possibly double-counts hardlink-shared inodes)"
        )

    assumptions = [
        INTERVAL_MODEL_STATEMENT,
        "df used counters are filesystem-wide bytes, sampled before/after; concurrent churn is possible",
        "du -s --block-size=1 is REAL allocated blocks; du -sb is APPARENT bytes",
        "per-tree real_bytes = single-invocation du on that path; hardlink-shared inodes may be counted in >1 tree",
        "creations_per_day is a 7-day rolling worktree dir-mtime proxy, not an event log",
        f"avg_tree_real_bytes source: {average_source}",
        "days assume linear growth at the mean rate; the band uses the 7-day min/max daily rates",
    ]

    threshold_ratio = None
    bytes_to_threshold = 0
    days: object = 0.0
    ratio = None
    if df_after is None:
        notes.append("interval unknown: df-after snapshot unavailable")
        days = "unbounded"
        threshold_ratio = None
    else:
        size = df_after["size"]
        used = df_after["used"]
        ratio = (used / size) if size else None
        threshold_ratio = next(
            (threshold for threshold in THRESHOLD_LADDER if ratio is not None and threshold > ratio),
            None,
        )
        if threshold_ratio is None:
            notes.append(
                "interval: post-run used ratio is at/above the tallest threshold "
                f"({THRESHOLD_LADDER[-1]:.2f}); no next threshold above it"
            )
            days = 0.0
        else:
            threshold_bytes = int(threshold_ratio * size)
            bytes_to_threshold = max(0, threshold_bytes - used)
            growth = creations_per_day * (average_real_bytes or 0)
            if growth <= 0:
                days = "unbounded"
                notes.append(
                    "interval unbounded: growth<=0 (creations_per_day or "
                    "avg_tree_real_bytes is zero)"
                )
            else:
                days = bytes_to_threshold / growth

    def _days_at(rate: float):
        if threshold_ratio is None or df_after is None:
            return "unbounded" if rate > 0 else 0.0
        if average_real_bytes is None:
            return "unbounded"
        growth = rate * average_real_bytes
        if growth <= 0:
            return "unbounded"
        return round(bytes_to_threshold / growth, 3)

    rate_min = float(min(counts)) if counts else 0.0
    rate_max = float(max(counts)) if counts else 0.0
    band = {
        "rate_min_per_day": rate_min,
        "rate_max_per_day": rate_max,
        "days_at_min_rate": _days_at(rate_min),
        "days_at_max_rate": _days_at(rate_max),
    }

    weeks = (round(days / 7.0, 3) if isinstance(days, (int, float)) else days)
    months = (round(days / 30.44, 3) if isinstance(days, (int, float)) else days)
    return {
        "threshold_ratio": threshold_ratio,
        "bytes_to_threshold": bytes_to_threshold,
        "creations_per_day": round(creations_per_day, 6),
        "avg_tree_real_bytes": average_real_bytes,
        "days": (round(days, 3) if isinstance(days, (int, float)) else days),
        "weeks": weeks,
        "months": months,
        "band": band,
        "assumptions": assumptions,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Receipt / manifest writing
# ─────────────────────────────────────────────────────────────────────────────


def write_json_file(path: str, document: object) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(document, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    fsync_dir(os.path.dirname(path) or ".")


def render_leg(leg: dict) -> str:
    lines = [f"===== {leg['kind']} LEG {leg['id']}: {leg['name']} ====="]
    lines.extend(leg["body"])
    lines.append(f"exit={leg['exit']}")
    return "\n".join(lines)


def write_text_file(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    fsync_dir(os.path.dirname(path) or ".")


def lint_receipt(md_path: str):
    sibling = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence_receipt_lint.py")
    if not os.path.isfile(sibling):
        return None, "lint-not-found"
    rc, out, err = run([sys.executable, sibling, md_path], timeout=120)
    detail = (out.strip() or err.strip() or "").replace("\n", " | ")
    return rc, detail


# ─────────────────────────────────────────────────────────────────────────────
# Context — one decision pass's inputs.
# ─────────────────────────────────────────────────────────────────────────────


def make_context(args) -> dict:
    repo = os.path.realpath(args.repo)
    if not os.path.isdir(repo):
        raise UsageError(f"--repo is not a directory: {args.repo}")
    latest_sha = rev_parse(repo, args.latest_ref)
    if latest_sha is None:
        raise UsageError(
            f"latest ref {args.latest_ref!r} does not resolve in {repo}"
        )
    state, state_error = load_state(args.install_root)
    current = args.current if args.current else (
        state.get("current") if isinstance(state, dict) else None
    )
    rollback = args.rollback if args.rollback else (
        state.get("previous") if isinstance(state, dict) else None
    )
    staged_journal, promoted = journal_facts(state)
    staged_tags = set(args.staged or [])
    staged_versions = {
        parsed for parsed in (parse_version(tag) for tag in staged_tags) if parsed is not None
    }
    journal_versions = {
        parsed for parsed in staged_journal.values() if parsed is not None
    }
    census, raw, _store = build_census(repo)
    held_paths, hold_markers = read_hold_markers(repo)
    return {
        "repo": repo,
        "canonical": repo,
        "latest_ref": args.latest_ref,
        "latest_sha": latest_sha,
        "install_root": args.install_root,
        "state": state,
        "state_error": state_error,
        "current": current,
        "rollback": rollback,
        "previous": state.get("previous") if isinstance(state, dict) else None,
        "staged_tags": staged_tags,
        "staged_versions": staged_versions,
        "staged_journal_tags": set(staged_journal.keys()),
        "staged_journal_versions": journal_versions,
        "promoted_versions": promoted,
        "pin_paths": scripts_pin_paths(state, repo),
        "held_paths": held_paths,
        "hold_markers": hold_markers,
        "protect": [os.path.realpath(path) for path in (args.protect or [])],
        "raw": raw,
        "fingerprint": registry_fingerprint(raw),
        "census": census,
        "retire_base_class": bool(args.retire_base_class),
        "maxdepth": args.maxdepth,
        "du_timeout": float(args.du_timeout),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Execute — the ONLY worktree mutation is `git worktree remove <path>`.
# ─────────────────────────────────────────────────────────────────────────────


def execute_removals(args, ctx: dict, candidates: list[dict], legs: list[dict], notes: list[str]):
    """Re-verify, write the payload manifest, then remove proven trees."""
    initial_retire = [candidate for candidate in candidates if candidate["verdict"] == V_RETIRE]
    if not initial_retire:
        return [], None, []

    # Pre-manifest re-check against the current registry, so the payload
    # manifest describes trees that are still RETIRE at this instant.
    fresh_ctx = make_context(args)
    fresh_ctx["occupancy"] = ctx.get("occupancy")
    fresh_by_path: dict[str, dict] = {}
    for record in fresh_ctx["census"]:
        candidate = evaluate(record, fresh_ctx)
        if candidate is not None:
            fresh_by_path[candidate["path"]] = candidate
    planned: list[dict] = []
    for candidate in initial_retire:
        fresh = fresh_by_path.get(candidate["path"])
        if fresh is None or fresh["verdict"] != V_RETIRE:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = [
                "pre-manifest-recheck:"
                + ("unregistered" if fresh is None else fresh["verdict"])
            ]
            continue
        planned.append(fresh)
    if not planned:
        return [], None, []

    run_id = ctx["run_id"]
    prefix = args.receipt_prefix
    manifest_path = os.path.join(
        ctx["receipt_dir"], f"{prefix}-{run_id}.manifest.json"
    )
    entries = [
        {
            "path": candidate["path"],
            "head": candidate["head"],
            "tree_sha": candidate["_tree_sha"],
            "real_bytes": candidate["real_bytes"],
            "apparent_bytes": candidate["apparent_bytes"],
            "removed_at": None,
        }
        for candidate in planned
    ]
    write_json_file(
        manifest_path,
        {
            "schema": MANIFEST_SCHEMA_ID,
            "run_id": run_id,
            "archive_mode": ARCHIVE_MODE,
            "entries": entries,
        },
    )
    entries_by_path = {entry["path"]: entry for entry in entries}
    legs.append({
        "kind": "MUTATING",
        "id": str(len([leg for leg in legs if leg["kind"] == "MUTATING"]) + 1),
        "name": "write-payload-manifest-before-removal",
        "body": [
            f"command: internal:write {manifest_path}",
            f"entries: {len(entries)}",
            f"path: {manifest_path}",
        ],
        "exit": 0,
    })

    retired: list[dict] = []
    for candidate in sorted(planned, key=lambda item: item["path"]):
        # Re-read the RAW STORE immediately before EVERY removal and
        # re-evaluate; a verdict change means SKIP + RECORD.
        before_fingerprint = fresh_ctx["fingerprint"]
        # Occupancy freshness: re-scan immediately before EVERY removal.
        fresh_occupancy = capture_occupancy(
            args.occupancy_source, args.occupancy_census
        )
        if occupancy_signature(fresh_occupancy) != occupancy_signature(ctx.get("occupancy")):
            notes.append(
                "process occupancy census changed during the run; candidate "
                "re-evaluated before removal: " + candidate["path"]
            )
        current_ctx = make_context(args)
        current_ctx["occupancy"] = fresh_occupancy
        if current_ctx["fingerprint"] != before_fingerprint:
            notes.append(
                "raw store changed during the run; candidate re-evaluated before removal: "
                + candidate["path"]
            )
        fresh = None
        for record in current_ctx["census"]:
            if record["real"] == candidate["path"]:
                fresh = evaluate(record, current_ctx)
                break
        if fresh is None or fresh["verdict"] != V_RETIRE:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = [
                "pre-removal-recheck:"
                + ("unregistered" if fresh is None else f"{fresh['verdict']}({','.join(fresh['reasons'])})")
            ]
            continue
        command = ["git", "-C", args.repo, "worktree", "remove", candidate["path"]]
        rc, out, err = run(command, timeout=300)
        exit_code = 124 if rc is None else int(rc)
        body = [
            f"command: {shlex.join(command)}",
            "command-output:",
        ]
        output_lines = [line for line in (out.strip() or err.strip() or "(no output)").splitlines()]
        body.extend(output_lines)
        body.append(f"result: {'removed' if rc == 0 else 'refused'}")
        legs.append({
            "kind": "MUTATING",
            "id": str(len([leg for leg in legs if leg["kind"] == "MUTATING"]) + 1),
            "name": f"remove {os.path.basename(candidate['path'])}",
            "body": body,
            "exit": exit_code,
        })
        if rc == 0:
            removed_at = now_iso()
            retired.append({
                "path": candidate["path"],
                "head": candidate["head"],
                "tree_sha": candidate["_tree_sha"],
                "real_bytes": candidate["real_bytes"],
                "apparent_bytes": candidate["apparent_bytes"],
                "removed_at": removed_at,
                "command": shlex.join(command),
            })
            entries_by_path[candidate["path"]]["removed_at"] = removed_at
        else:
            candidate["verdict"] = V_BLOCK
            candidate["reasons"] = [
                f"remove-refused(rc={exit_code}): {(err.strip() or out.strip() or 'no output')}"
            ]
    notes.append(
        "payload manifest was written before the removals; removed_at is finalized "
        "after the removal pass (null for a skipped entry)"
    )
    write_json_file(
        manifest_path,
        {
            "schema": MANIFEST_SCHEMA_ID,
            "run_id": run_id,
            "archive_mode": ARCHIVE_MODE,
            "entries": entries,
        },
    )
    legs.append({
        "kind": "MUTATING",
        "id": str(len([leg for leg in legs if leg["kind"] == "MUTATING"]) + 1),
        "name": "finalize-payload-manifest",
        "body": [
            f"command: internal:write {manifest_path}",
            f"removed: {len(retired)}",
            f"skipped: {len(entries) - len(retired)}",
        ],
        "exit": 0,
    })
    return retired, manifest_path, entries


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # usage/IO is exit 1, never argparse's 2
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="worktree_retire.py",
        description=(
            "Repeatable worktree auto-retirement. Dry-run by default; --execute "
            "removes only proven trees with `git worktree remove` and writes a "
            "receipt + manifest. Positive controls run before any verdict."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "exit codes: 0 = run completed (blocked candidates are normal) · "
            "1 = usage/IO · 2 = positive-control failure (nothing acted)"
        ),
    )
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--install-root", default=DEFAULT_INSTALL_ROOT)
    parser.add_argument("--latest-ref", default=DEFAULT_LATEST_REF)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="classify only (default)")
    mode.add_argument("--execute", action="store_true", help="act on proven RETIRE trees")
    parser.add_argument("--json", action="store_true", help="also print the JSON receipt")
    parser.add_argument("--receipt-dir", default=DEFAULT_RECEIPT_DIR)
    parser.add_argument("--receipt-prefix", default=DEFAULT_RECEIPT_PREFIX)
    parser.add_argument("--protect", action="append", default=[], metavar="PATH",
                        help="never selectable (repeatable)")
    parser.add_argument("--staged", action="append", default=[], metavar="TAG",
                        help="staged release tag (repeatable; adds to journal detection)")
    parser.add_argument("--current", default=None, metavar="TAG")
    parser.add_argument("--rollback", default=None, metavar="TAG")
    parser.add_argument("--no-fetch", action="store_true",
                        help="skip `git fetch` (default fetches the latest ref)")
    parser.add_argument("--retire-base-class", action="store_true",
                        help="OPT-IN: let *-base/*l3base trees enter rule (a), with all "
                             "gates plus the process-cwd occupancy check (default OFF)")
    parser.add_argument("--occupancy-source", choices=("auto", "proc", "lsof", "file"),
                        default="auto",
                        help="process-cwd census source; auto=/proc then lsof fallback")
    parser.add_argument("--occupancy-census", default=None, metavar="FILE",
                        help="pre-collected complete table (pid<TAB>cwd or lsof -Fpn) for --occupancy-source file")
    parser.add_argument("--maxdepth", type=int, default=3)
    parser.add_argument("--du-timeout", type=float, default=30.0)
    parser.add_argument("--self-audit", default="nothing learned")
    parser.add_argument("--note", action="append", default=[])
    parser.add_argument("--self-test", action="store_true",
                        help="run the positive controls and exit 0/2")
    return parser


def _fetch_latest(repo: str, latest_ref: str):
    """Fetch the latest ref; translate `origin/latest` to remote=origin ref=latest."""
    rc, out, err = git_cmd(repo, "remote")
    remotes = set(out.split()) if rc == 0 else set()
    remote = "origin"
    refspec = latest_ref
    if "/" in latest_ref:
        head, tail = latest_ref.split("/", 1)
        if head in remotes:
            remote, refspec = head, tail
    command = ["git", "-C", repo, "fetch", remote, refspec]
    rc2, out2, err2 = run(command, timeout=300)
    return command, rc2, out2, err2


def _summary_lines(
    receipt: dict,
    candidates: list[dict],
    fetch_display: str,
    census: dict,
    control: dict,
    receipt_paths: dict,
    lint_status: str,
) -> list[str]:
    lines = [
        f"worktree-retire: run_id={receipt['run_id']} mode={receipt['mode']} "
        f"archive_mode={receipt['archive_mode']}",
        f"repo={receipt['repo']} latest_ref={receipt['latest_ref']} "
        f"latest_sha={receipt['latest_sha']}",
        f"fetch={fetch_display}",
        f"census: total={census['registrations_total']} linked={census['linked']} "
        f"canonical={census['canonical']} tmp={len(census['tmp'])} "
        f"raw_store={census['raw_store_entries']}",
        f"positive-control: classifier={control['classifier']} "
        f"known-size={control['known_size']} df={control['measurement']}",
        f"fleet: deduped_real_bytes={census.get('fleet_real_bytes_deduped')} "
        f"per_tree_sum_real_bytes={census.get('per_tree_sum_real_bytes')} "
        f"hardlink_residual_bytes={census.get('hardlink_residual_bytes')}",
        f"occupancy: source={census.get('occupancy', {}).get('source_used')} "
        f"complete={census.get('occupancy', {}).get('complete')} "
        f"proc={census.get('occupancy', {}).get('proc_readable')}/"
        f"{census.get('occupancy', {}).get('proc_present')} "
        f"lsof_used={census.get('occupancy', {}).get('lsof_used')} "
        f"unreadable_after_merge={census.get('occupancy', {}).get('unreadable_after_merge')}",
    ]
    retire = [candidate for candidate in candidates if candidate["verdict"] == V_RETIRE]
    blocked = [candidate for candidate in candidates if candidate["verdict"] == V_BLOCK]
    reported = [candidate for candidate in candidates if candidate["verdict"] == V_REPORT]
    lines.append(
        f"candidates: retire={len(retire)} block={len(blocked)} report={len(reported)}"
    )
    for candidate in candidates:
        lines.append(
            f"{candidate['verdict']} {candidate['path']} class={candidate['class']} "
            f"held={held_display(candidate)} "
            f"reasons={','.join(candidate['reasons']) or '-'}"
        )
    before = receipt["df_before"]
    after = receipt["df_after"]
    lines.append(
        "df: before_used="
        + (str(before["used"]) if before else "unknown")
        + " after_used="
        + (str(after["used"]) if after else "unknown")
        + f" bytes_freed_df={receipt['bytes_freed_df']}"
    )
    interval = receipt["interval"]
    lines.append(
        f"interval: ratio={after['ratio'] if after else None} "
        f"next_threshold={interval['threshold_ratio']} "
        f"bytes_to_threshold={interval['bytes_to_threshold']} "
        f"days={interval['days']} weeks={interval['weeks']} months={interval['months']}"
    )
    lines.append(
        f"receipt: md={receipt_paths['md']} json={receipt_paths['json']} "
        f"manifest={receipt_paths['manifest'] or '-'}"
    )
    lines.append(f"receipt-lint: {lint_status}")
    lines.append(f"SELF-AUDIT: {receipt['self_audit']}")
    return lines


def run_self_test(args) -> int:
    receipt_dir = os.path.abspath(args.receipt_dir)
    try:
        os.makedirs(receipt_dir, exist_ok=True)
    except OSError as exc:
        raise UsageError(f"cannot create --receipt-dir {receipt_dir}: {exc}")
    control = run_positive_controls(receipt_dir)
    print(json.dumps(control["detail"], indent=2))
    print(
        f"SELF-TEST classifier={control['classifier']} "
        f"known-size={control['known_size']} df={control['measurement']}"
    )
    if (
        control["classifier"] == "pass"
        and control["known_size"] == "pass"
        and control["measurement"] == "pass"
    ):
        return EXIT_OK
    print("SELF-TEST: FAILED — positive control(s) failed; nothing acted", file=sys.stderr)
    return EXIT_CONTROL


def run_main(args) -> int:
    started_epoch = time.time()
    started_at = now_iso()
    repo = os.path.realpath(args.repo)
    if not os.path.isdir(repo):
        raise UsageError(f"--repo is not a directory: {args.repo}")
    receipt_dir = os.path.abspath(args.receipt_dir)
    try:
        os.makedirs(receipt_dir, exist_ok=True)
    except OSError as exc:
        raise UsageError(f"cannot create --receipt-dir {receipt_dir}: {exc}")
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(started_epoch)) + f"-{os.getpid()}"

    # ── fetch (default) ──────────────────────────────────────────────────────
    if args.no_fetch:
        fetch_display = "skipped(--no-fetch)"
    else:
        fetch_cmd, fetch_rc, fetch_out, fetch_err = _fetch_latest(args.repo, args.latest_ref)
        fetch_display = (
            f"{shlex.join(fetch_cmd)} rc={fetch_rc} "
            f"{(fetch_out.strip() or fetch_err.strip() or 'ok').splitlines()[0] if (fetch_out.strip() or fetch_err.strip()) else 'ok'}"
        )
        if fetch_rc != 0:
            print(
                f"worktree-retire: fetch failed (rc={fetch_rc}): "
                f"{fetch_err.strip() or fetch_out.strip()}",
                file=sys.stderr,
            )
            return EXIT_USAGE

    # ── positive controls: before ANY verdict is trusted (THREE legs) ───────
    control = run_positive_controls(receipt_dir)
    if (
        control["classifier"] != "pass"
        or control["known_size"] != "pass"
        or control["measurement"] != "pass"
    ):
        print(
            "worktree-retire: POSITIVE-CONTROL FAILURE (nothing acted): "
            + json.dumps(control["detail"]),
            file=sys.stderr,
        )
        return EXIT_CONTROL

    df_before, df_before_lines, df_before_error = df_snapshot(repo)
    if df_before is None:
        raise UsageError(f"df before failed on {repo}: {df_before_error}")

    notes = list(args.note or [])
    if not args.no_fetch:
        notes.append(
            f"fetch ran ({fetch_display}); remote-tracking refs may have been updated; "
            "--no-fetch disables the fetch"
        )
    # ONE process-cwd census for the whole run (re-scanned before removals).
    if args.occupancy_source == "file" and not args.occupancy_census:
        raise UsageError("--occupancy-source file requires --occupancy-census FILE")
    occupancy = capture_occupancy(args.occupancy_source, args.occupancy_census)
    notes.append(
        "occupancy census: source_used=" + str(occupancy["source_used"])
        + f" proc_readable={occupancy['proc_readable']}/{occupancy['proc_present']}"
        + f" lsof_used={occupancy['lsof_used']}"
        + f" lsof_entries={occupancy['lsof_entries']}"
        + f" unreadable_after_merge={occupancy['unreadable_after_merge']}"
        + f" complete={occupancy['complete']}"
    )
    ctx = make_context(args)
    ctx["occupancy"] = occupancy
    ctx["run_id"] = run_id
    ctx["receipt_dir"] = receipt_dir
    # Hardlink discipline: per-tree sum vs ONE deduped fleet invocation.
    fleet = fleet_hardlink_census(ctx["census"], repo, ctx["du_timeout"], notes)
    ctx["fleet"] = fleet
    ctx["fleet_per_tree"] = fleet.get("per_tree_bytes", {})
    candidates = evaluate_all(ctx)

    legs: list[dict] = []

    # READ-ONLY leg 1: fetch (recorded, never stderr-suppressed).
    legs.append({
        "kind": "READ-ONLY",
        "id": "1",
        "name": "fetch-latest-ref",
        "body": [fetch_display],
        "exit": 0,
    })
    # READ-ONLY leg 2: census.
    census_body = [
        f"registrations_total: {len(ctx['census'])}",
        f"linked: {sum(1 for record in ctx['census'] if record['real'] != repo)}",
        f"canonical: {repo}",
        f"raw_store_entries: {len(ctx['raw'])}",
        f"fleet_real_bytes_deduped: {ctx['fleet']['fleet_real_bytes_deduped']} "
        "(one du -sc --block-size=1 over all paths; hardlink-shared inodes counted once)",
        f"per_tree_sum_real_bytes: {ctx['fleet']['per_tree_sum_real_bytes']} "
        "(sum of per-tree du; hardlink-shared inodes may be counted in >1 tree)",
        f"hardlink_residual_bytes: {ctx['fleet']['hardlink_residual_bytes']} "
        "(per_tree_sum - fleet_deduped; hardlink sharing is expected, never forced to balance)",
    ]
    for record in ctx["census"]:
        census_body.append(
            f"registration: {record['real']} head={record.get('head') or '-'} "
            f"branch={record.get('branch') or '-'} "
            f"locked={bool(record.get('locked'))} source={record.get('source')}"
        )
    legs.append({
        "kind": "READ-ONLY", "id": "2", "name": "census-union", "body": census_body, "exit": 0,
    })
    # READ-ONLY leg 2b: the process occupancy census (exact scan command line).
    occupancy_meta = {
        "source_used": occupancy["source_used"],
        "proc_present": occupancy["proc_present"],
        "proc_readable": occupancy["proc_readable"],
        "lsof_used": occupancy["lsof_used"],
        "lsof_entries": occupancy["lsof_entries"],
        "unreadable_after_merge": occupancy["unreadable_after_merge"],
        "complete": occupancy["complete"],
    }
    occupancy_body = [f"census.occupancy: {json.dumps(occupancy_meta)}"]
    if occupancy.get("error"):
        occupancy_body.append(f"occupancy_error: {occupancy['error']}")
    for component in occupancy["components"]:
        # SPEC AMENDMENT 2: the leg carries the exact scan command line.
        occupancy_body.append(f"command: {component.get('command')}")
        occupancy_body.append(f"source: {component['source']}")
        occupancy_body.append(f"source_exit: {component.get('exit')}")
        if (component.get("stderr") or "").strip():
            occupancy_body.append(
                f"source_stderr: {component['stderr'].strip()}"
            )
        occupancy_body.append(
            "source_stdout: " + ((component.get("stdout") or "").strip() or "(empty)")
        )
    occupancy_body.append(f"cwd_rows: {len(occupancy['rows'])}")
    for pid, cwd in occupancy["rows"]:
        occupancy_body.append(f"row: pid={pid} cwd={cwd}")
    if not occupancy["rows"]:
        occupancy_body.append("(no readable cwd rows)")
    legs.append({
        "kind": "READ-ONLY", "id": "2b", "name": "process occupancy census",
        "body": occupancy_body, "exit": occupancy["leg_exit"],
    })
    # READ-ONLY leg 3: classifier positive control.
    legs.append({
        "kind": "READ-ONLY", "id": "3", "name": "positive-control-classifier",
        "body": [json.dumps(control["detail"].get("classifier", {}), indent=2)],
        "exit": 0,
    })
    # READ-ONLY leg 4: known-size path positive control.
    legs.append({
        "kind": "READ-ONLY", "id": "4", "name": "positive-control-known-size",
        "body": [json.dumps(control["detail"].get("known_size", {}), indent=2)],
        "exit": 0,
    })
    # READ-ONLY leg 5: df positive control.
    legs.append({
        "kind": "READ-ONLY", "id": "5", "name": "positive-control-df",
        "body": [json.dumps(control["detail"].get("measurement", {}), indent=2)],
        "exit": 0,
    })
    # READ-ONLY leg 6: df before.
    before_body = list(df_before_lines)
    if df_before_error:
        before_body.append(f"df-stderr: {df_before_error}")
    legs.append({
        "kind": "READ-ONLY", "id": "6", "name": "df-before", "body": before_body, "exit": 0,
    })
    # READ-ONLY leg 7: candidate verdicts + measurements (labels explicit).
    verdict_body = []
    for candidate in candidates:
        verdict_body.append(
            f"{candidate['verdict']} {candidate['path']} class={candidate['class']} "
            f"held={held_display(candidate)} "
            f"reasons={','.join(candidate['reasons']) or '-'}"
        )
        if candidate["real_bytes"] is not None or candidate["apparent_bytes"] is not None:
            verdict_body.append(
                f"measure {candidate['path']} real_bytes(per-tree du -s --block-size=1; "
                f"hardlink-shared inodes may be counted in >1 tree)="
                f"{candidate['real_bytes']} apparent_bytes(du -sb)={candidate['apparent_bytes']}"
            )
    if not verdict_body:
        verdict_body.append("no candidates")
    legs.append({
        "kind": "READ-ONLY", "id": "7", "name": "candidate-verdicts", "body": verdict_body, "exit": 0,
    })

    retired: list[dict] = []
    manifest_path = None
    manifest_entries: list[dict] = []
    if args.execute:
        retired, manifest_path, manifest_entries = execute_removals(
            args, ctx, candidates, legs, notes
        )

    df_after, df_after_lines, df_after_error = df_snapshot(repo)
    after_body = list(df_after_lines)
    if df_after_error:
        after_body.append(f"df-stderr: {df_after_error}")
    legs.append({
        "kind": "READ-ONLY", "id": "8", "name": "df-after", "body": after_body, "exit": 0,
    })

    # Post-run census (registrations may have changed) for the interval proxy.
    try:
        post_census, _post_raw, _store = build_census(repo)
    except UsageError:
        post_census = [record for record in ctx["census"]
                       if record["real"] not in {entry["path"] for entry in retired}]
    interval = compute_interval(
        df_after, post_census, repo, retired, ctx["du_timeout"], notes,
        fleet=ctx.get("fleet"),
    )
    interval_body = [
        f"threshold_ratio: {interval['threshold_ratio']}",
        f"bytes_to_threshold: {interval['bytes_to_threshold']}",
        f"creations_per_day(dir-mtime proxy): {interval['creations_per_day']}",
        f"avg_tree_real_bytes(du real): {interval['avg_tree_real_bytes']}",
        f"days: {interval['days']} weeks: {interval['weeks']} months: {interval['months']}",
        f"band: {json.dumps(interval['band'])}",
        "assumptions:",
    ]
    interval_body.extend(f"- {assumption}" for assumption in interval["assumptions"])
    legs.append({
        "kind": "READ-ONLY", "id": "9", "name": "interval-math", "body": interval_body, "exit": 0,
    })

    bytes_freed = None
    if df_before is not None and df_after is not None:
        bytes_freed = df_before["used"] - df_after["used"]

    receipt_paths = {
        "md": os.path.join(receipt_dir, f"{args.receipt_prefix}-{run_id}.md"),
        "json": os.path.join(receipt_dir, f"{args.receipt_prefix}-{run_id}.json"),
        "manifest": manifest_path,
    }

    finished_epoch = time.time()
    census_block = census_summary(ctx["census"], ctx["raw"], repo)
    census_block["fleet_real_bytes_deduped"] = ctx["fleet"]["fleet_real_bytes_deduped"]
    census_block["per_tree_sum_real_bytes"] = ctx["fleet"]["per_tree_sum_real_bytes"]
    census_block["hardlink_residual_bytes"] = ctx["fleet"]["hardlink_residual_bytes"]
    census_block["occupancy"] = {
        "source_used": occupancy["source_used"],
        "proc_present": occupancy["proc_present"],
        "proc_readable": occupancy["proc_readable"],
        "lsof_used": occupancy["lsof_used"],
        "lsof_entries": occupancy["lsof_entries"],
        "unreadable_after_merge": occupancy["unreadable_after_merge"],
        "complete": occupancy["complete"],
    }
    receipt = {
        "schema": SCHEMA_ID,
        "run_id": run_id,
        "mode": "execute" if args.execute else "dry-run",
        "archive_mode": ARCHIVE_MODE,
        "started_at": started_at,
        "finished_at": now_iso(),
        "runtime_s": round(finished_epoch - started_epoch, 3),
        "repo": repo,
        "latest_ref": args.latest_ref,
        "latest_sha": ctx["latest_sha"],
        "df_before": df_before,
        "df_after": df_after,
        "bytes_freed_df": bytes_freed,
        "census": census_block,
        "candidates": [_public_candidate(candidate) for candidate in candidates],
        "retired": retired,
        "blocked": [
            {"path": candidate["path"], "reasons": list(candidate["reasons"])}
            for candidate in candidates if candidate["verdict"] == V_BLOCK
        ],
        "reported": [
            {"path": candidate["path"], "reasons": list(candidate["reasons"])}
            for candidate in candidates if candidate["verdict"] == V_REPORT
        ],
        "manifest": {"path": manifest_path, "entries": manifest_entries},
        "positive_control": {
            "classifier": control["classifier"],
            "known_size": control["known_size"],
            "measurement": control["measurement"],
            "detail": control["detail"],
        },
        "interval": interval,
        "self_audit": args.self_audit,
        "notes": notes,
    }

    # The final MUTATING leg is the receipt write itself.
    legs.append({
        "kind": "MUTATING",
        "id": str(len([leg for leg in legs if leg["kind"] == "MUTATING"]) + 1),
        "name": "write-receipt",
        "body": [
            f"command: internal:write {receipt_paths['md']} {receipt_paths['json']}",
            f"receipt-json: {receipt_paths['json']}",
            f"receipt-md: {receipt_paths['md']}",
        ],
        "exit": 0,
    })

    preamble = [
        "# Worktree auto-retirement receipt",
        f"run_id: {run_id}",
        f"mode: {receipt['mode']}",
        f"repo: {repo}",
        f"latest_ref: {args.latest_ref} latest_sha: {ctx['latest_sha']}",
        f"archive_mode: {ARCHIVE_MODE}",
        "notes:",
        *notes,
        "",
    ]
    md_text = "\n".join(preamble + [render_leg(leg) for leg in legs]) + "\n"
    write_text_file(receipt_paths["md"], md_text)

    lint_rc, lint_detail = lint_receipt(receipt_paths["md"])
    if lint_rc is None:
        lint_status = f"unavailable({lint_detail})"
    elif lint_rc == 0:
        lint_status = f"OK {lint_detail}"
    else:
        lint_status = f"VIOLATIONS {lint_detail}"
    receipt["notes"] = notes
    write_json_file(receipt_paths["json"], receipt)

    if args.json:
        print(json.dumps(receipt, indent=2))
    for line in _summary_lines(
        receipt, candidates, fetch_display,
        receipt["census"], control, receipt_paths, lint_status,
    ):
        print(line)
    return EXIT_OK


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.self_test:
            return run_self_test(args)
        return run_main(args)
    except UsageError as exc:
        print(f"worktree-retire: error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except KeyboardInterrupt:
        print("worktree-retire: interrupted", file=sys.stderr)
        return EXIT_USAGE
    except Exception as exc:  # the CLI contract is exit 1, never a bare traceback
        print(f"worktree-retire: fatal: {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
