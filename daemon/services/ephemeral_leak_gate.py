"""I/O + policy layer for the ephemeral commit-intent guard (Phase 1 T1.4).

design.md §3.4 mandates the TWO-PART structure:

    (i)  PURE intent detection (no I/O, unit-testable)
         -> ``daemon/tools/_git_commit_guard.py``
    (ii) the I/O check (index + manifest classification)
         -> THIS module.

Fail-closed semantics (design.md §3.4, architect §1.3 table — binding):

* a detected violation            => REFUSE (a hard refusal string)
* a check that cannot run         => REFUSE ("cannot verify index")
* a commit whose delta touches neither ``.agents/`` nor ``.ephemeral/``
                                  => PROCEED (with an INFO log line — the
                                  design table's WARNING is the
                                  redirect=off violation loudness, not the
                                  allow path)

**Activation (BL-1 — the ONE activation set).** The guard (hence the
``.ephemeral`` hard rule, the settled-index rule, the merge-family range
check and the manifest fail-closed row) activates ONLY when BOTH hold
for the command's EFFECTIVE repository root ``R``:

  (i)  ``R`` carries the ``.agents/`` anchor (the anchor's parent is R);
  (ii) ``R``'s root ``.gitignore`` carries the ``/.ephemeral/`` ignore
       line — the router's activation switch (design.md §2.2 (ii)).

Missing EITHER => the checkout is NON-ADOPTING and the guard is FULLY
INERT: no check, no refusal, no fix line.  A non-adopting checkout must
never see an unactionable refusal (decisions.md §2Q.1 BL-1 row).

The ignore line is read ONCE per REPOSITORY ROOT and invalidated by that
root ``.gitignore``'s ``(mtime_ns, size)`` — never process-wide (a
process-wide flag would let the first checkout probed decide for every
other checkout) and never leaked across roots.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from dataclasses import dataclass

from daemon.services.ephemeral_default_manifest import DEFAULT_MANIFEST_VERSION
from daemon.services.ephemeral_manifest import (
    ManifestError,
    classify_path_detailed,
    load_default_manifest,
    load_project_manifest,
    merge_manifests,
)
from daemon.tools import _git_commit_guard as _guard

logger = logging.getLogger(__name__)

#: Hard cap on every git invocation the guard makes (design §3.4: ≈5 s).
GIT_TIMEOUT_S = 5.0

#: The two pathspecs every delta leg names EXPLICITLY (M6: the
#: ``.agents/``-only limiter could never return ``.ephemeral/**``).
DELTA_PATHSPECS = (".agents/", ".ephemeral/")

#: The exact fix line the ``git pull`` refusal carries (M7(a)).
PULL_FIX_LINE = "git fetch origin latest && git merge --no-ff origin/latest"

#: BL-1 (ii): the root-anchored ignore line that marks a checkout as
#: ADOPTING the ephemeral split (design.md §2.2 (ii)).
ADOPTION_IGNORE_LINE = "/.ephemeral/"

#: The refusal's explicit adopting-status line (BL-1 sub-clause —
#: design.md §3.4 refusal-text row: "in an ADOPTING checkout the refusal
#: text must state the checkout's adopting status explicitly").
ADOPTION_STATUS = (
    "adoption: this checkout has ADOPTED the ephemeral split "
    "(the root .gitignore carries the /.ephemeral/ ignore line)"
)

__all__ = [
    "check",
    "guard",
    "inspect",
    "resolve_manifest",
    "mirror_for",
    "refusal_text",
    "root_ignore_line_adopts",
    "checkout_is_adopting",
    "ManifestResolution",
]


# ── manifest resolution ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class ManifestResolution:
    """The outcome of resolving the two-layer manifest for a repo root."""

    ok: bool
    token: str
    error: str | None = None
    manifest: dict | None = None


def resolve_manifest(repo_root) -> ManifestResolution:
    """Resolve the two-layer manifest for ``repo_root``.

    The loader reads the WORKTREE copy (``.agents/shared/ephemeral-manifest.yaml``
    on disk), NEVER ``HEAD:`` — a HEAD read would deadlock the fix commit
    (the fix is not committed yet, so HEAD carries the broken manifest).

    Returns a :class:`ManifestResolution`.  ``ok`` is False when a layer
    is absent-or-unparseable, which is the fail-closed row: a commit
    whose delta touches ``.agents/``/``.ephemeral/`` is then REFUSED.
    """
    try:
        default_data = load_default_manifest()
    except Exception as exc:  # pragma: no cover - defensive
        return ManifestResolution(
            ok=False,
            token="manifest=default:unparseable+project:unparseable",
            error=f"default layer: {type(exc).__name__}: {exc}",
        )
    default_version = default_data.get("version", DEFAULT_MANIFEST_VERSION)
    try:
        project_data = load_project_manifest(repo_root)
    except ManifestError as exc:
        return ManifestResolution(
            ok=False,
            token=f"manifest=default:{default_version}+project:unparseable",
            error=f"project layer: {exc}",
        )
    except Exception as exc:  # pragma: no cover - defensive
        return ManifestResolution(
            ok=False,
            token=f"manifest=default:{default_version}+project:unparseable",
            error=f"project layer: {type(exc).__name__}: {exc}",
        )
    try:
        merged = merge_manifests(default_data, project_data)
    except ManifestError as exc:
        return ManifestResolution(
            ok=False,
            token=f"manifest=default:{default_version}+project:unparseable",
            error=f"merge: {exc}",
        )
    token = merged.get("version_token") or (
        f"manifest=default:{default_version}+project:{project_data['version']}"
    )
    return ManifestResolution(ok=True, token=token, manifest=merged)


# ── git plumbing ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class GitResult:
    """The outcome of one guarded git invocation."""

    returncode: int
    stdout: str = ""
    stderr: str = ""
    error: str | None = None  # "timeout" | "spawn-failed"

    @property
    def ok(self) -> bool:
        return self.error is None and self.returncode == 0


def _run_git(args, cwd, env=None, timeout: float = GIT_TIMEOUT_S) -> GitResult:
    """Run one git command under the hard cap (a hung git never hangs the tool)."""
    try:
        proc = subprocess.run(
            list(args),
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return GitResult(returncode=-1, error="timeout")
    except Exception as exc:
        return GitResult(returncode=-1, error=f"{type(exc).__name__}: {exc}")
    return GitResult(
        returncode=proc.returncode,
        stdout=proc.stdout or "",
        stderr=proc.stderr or "",
    )


def _git_env(overrides: dict | None = None) -> dict:
    """The environment for a guarded git call — the AMBIENT ``GIT_*`` is dropped."""
    env = dict(os.environ)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    if overrides:
        env.update(overrides)
    return env


#: Git's C-quoting escapes (the non-``-z`` fallback has to undo them).
_C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


def _unquote_git_path(text: str) -> str:
    """Undo git's C-quoting of a path (the non-``-z`` fallback).

    Git quotes a path that carries a space, a quote, a control character or a
    non-ASCII byte: ``"a b"`` / ``"\\346\\226\\207"``.  The octal escapes
    are per BYTE, so the whole quoted body is decoded as UTF-8 at the end
    (``\\346\\226\\207`` is ONE character, not three).  The ``-z`` form is
    raw (no quoting at all), so this is only needed for the fallback.
    """
    if len(text) < 2 or not text.startswith('"') or not text.endswith('"'):
        return text
    body = text[1:-1]
    out = bytearray()
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt in _C_ESCAPES:
                out.append(_C_ESCAPES[nxt])
                i += 2
                continue
            if nxt in "01234567":
                digits = ""
                j = i + 1
                while j < len(body) and len(digits) < 3 and body[j] in "01234567":
                    digits += body[j]
                    j += 1
                if digits:
                    try:
                        out.append(int(digits, 8) & 0xFF)
                        i = j
                        continue
                    except ValueError:
                        pass
            out.extend(nxt.encode("utf-8"))
            i += 2
            continue
        out.extend(ch.encode("utf-8"))
        i += 1
    return out.decode("utf-8", errors="replace")


def _parse_name_status(stdout: str, *, nul: bool = False) -> list[tuple[str, str]]:
    """Parse ``git diff --name-status`` output into ``(status, path)`` pairs.

    WHY the ``-z`` form (C2): the whitespace-splitting parser took the LAST
    whitespace-delimited token as the path, so a path carrying a SPACE lost
    its prefix (``"A  .ephemeral/my file.md"`` parsed as ``("A", "file.md")``)
    and a C-quoted path stayed quoted.  With ``-z`` the records are NUL
    separated and RAW (never quoted), and a rename/copy record carries THREE
    fields (status, old path, new path) — the NEW path is the one that can
    leak.

    The fallback (no ``-z``) slices the tab-separated COLUMNS and unquotes.
    """
    pairs: list[tuple[str, str]] = []
    if nul:
        fields = [f for f in (stdout or "").split("\0") if f != ""]
        i = 0
        while i < len(fields):
            status = fields[i]
            i += 1
            if not status:
                continue
            if status[0] in ("R", "C"):
                # status, OLD path, NEW path — the NEW path is the live one.
                if i + 1 < len(fields):
                    pairs.append((status, fields[i + 1]))
                    i += 2
                    continue
                i += 1
                continue
            if i < len(fields):
                pairs.append((status, fields[i]))
                i += 1
        return pairs
    for line in (stdout or "").splitlines():
        if not line.strip():
            continue
        columns = line.split("\t")
        status = columns[0].split(" ")[0]
        if not status:
            continue
        path = columns[-1]
        pairs.append((status, _unquote_git_path(path)))
    return pairs


def _strip_pathspec_magic(path: str) -> tuple[str, bool]:
    """Strip git's PATHSPEC MAGIC prefixes (``:(glob)``, ``:(top)``,
    ``:(icase)``, ``:(exclude)`` and their combinations) — they are
    matching MODES, not path text, and leaving them on defeated the
    first-segment test (F7).  Returns ``(path, icase)``.
    """
    text = str(path or "").replace("\\", "/")
    icase = False
    while text.startswith(":("):
        end = text.find(")", 2)
        if end < 0:
            break
        mode = text[2:end].lower()
        icase = icase or "icase" in mode
        text = text[end + 1:]
    return text, icase


def _resolve_pathspec(path: str, base: str | None, root: str | None) -> str:
    """Resolve ONE pathspec against the CALL's cwd, then against the ROOT.

    A pathspec is relative to the command's cwd, not to the repository root
    (``cd sub && git add ../.ephemeral/x.txt`` targets
    ``<repo>/.ephemeral/x.txt``) — so the cwd is applied FIRST (C2).
    Pathspec MAGIC is stripped first (F7); an ``icase`` pathspec is matched
    case-insensitively (git stages the mirror regardless of the case the
    command used).
    """
    text, icase = _strip_pathspec_magic(path)
    if icase:
        text = text.lower()
    if text.startswith("/"):
        return _path_relative_to_root(text, root)
    if base:
        return _path_relative_to_root(f"{str(base).rstrip('/')}/{text}", root)
    return _path_relative_to_root(text, root)


def _read_pathspec_file(path: str, base: str | None = None, root: str | None = None) -> list[str] | None:
    """The pathspecs in a ``--pathspec-from-file`` file (one per line).

    ``git add --pathspec-from-file=<f>`` stages whatever the FILE names —
    the pathspec never appears in the command line, so the lexical view
    cannot see it (tester F2).  The file is read HERE (the guard stays
    PURE — no I/O in the detector); an unreadable file yields NO paths and
    the leg fails closed by the manifest row.
    """
    candidate = path
    if not os.path.isabs(candidate):
        for anchor in (base, root):
            if anchor:
                cand = os.path.join(str(anchor), candidate)
                if os.path.exists(cand):
                    candidate = cand
                    break
    out: list[str] = []
    try:
        with open(candidate, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    out.append(stripped)
    except OSError:
        return None
    return out


def _patch_paths(path: str, base: str | None = None, root: str | None = None) -> list[str] | None:
    """The paths a patch file touches (``+++ b/<path>`` lines).

    ``git apply --index <patch>`` stages the patch's paths — the pathspec is
    in the FILE, not in the command line (tester F2).
    """
    candidate = path
    if not os.path.isabs(candidate):
        for anchor in (base, root):
            if anchor:
                cand = os.path.join(str(anchor), candidate)
                if os.path.exists(cand):
                    candidate = cand
                    break
    out: list[str] = []
    try:
        with open(candidate, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if line.startswith("+++ "):
                    target = line[4:].strip().split("\t")[0]
                    if target.startswith("b/"):
                        target = target[2:]
                    if target and target != "/dev/null":
                        out.append(target)
    except OSError:
        return None
    return out


def _staging_paths(call, root: str | None) -> tuple[list[str], bool]:
    """The paths a call REALLY stages.  Returns ``(paths, unreadable)``."""
    paths = list(call.paths)
    args = list(call.args)
    base = call.cwd or root
    unreadable = False
    for i, arg in enumerate(args):
        if arg.startswith("--pathspec-from-file="):
            res = _read_pathspec_file(arg.split("=", 1)[1], base=base, root=root)
            if res is None:
                unreadable = True
            else:
                paths.extend(res)
        elif arg == "--pathspec-from-file" and i + 1 < len(args):
            res = _read_pathspec_file(args[i + 1], base=base, root=root)
            if res is None:
                unreadable = True
            else:
                paths.extend(res)
    if call.subcommand == "apply" and (call.flags & {"--index", "--cached"}):
        for arg in args:
            if arg.startswith("-"):
                continue
            res = _patch_paths(arg, base=base, root=root)
            if res is None:
                unreadable = True
            else:
                paths.extend(res)
    if call.subcommand == "am":
        for arg in args:
            if arg.startswith("-"):
                continue
            res = _patch_paths(arg, base=base, root=root)
            if res is None:
                unreadable = True
            else:
                paths.extend(res)
            break
    return paths, unreadable


def _path_relative_to_root(path: str, root: str | None) -> str:
    """The path RELATIVE to the repository root (C2).

    The hard rule reads a path's FIRST SEGMENT — so an ABSOLUTE pathspec
    (``/abs/.ephemeral/a.md``), a ``..`` pathspec (``../wt/.ephemeral/a.md``)
    or a ``./``-prefixed one must be normalised against the ROOT first, or
    the first segment reads ``abs`` / ``..`` / ``.`` and the rule never fires.
    """
    text = str(path or "").replace("\\", "/")
    if root:
        root_text = os.path.realpath(str(root)).replace("\\", "/").rstrip("/")
        if text == root_text:
            text = ""
        elif text.startswith(root_text + "/"):
            text = text[len(root_text) + 1:]
    parts: list[str] = []
    for segment in text.split("/"):
        if segment in ("", "."):
            continue
        if segment == "..":
            if parts:
                parts.pop()
            else:
                # The path ESCAPES the root: it is not this repository's
                # file (git refuses such a pathspec anyway) — the escape is
                # preserved so the first segment never reads as ".ephemeral".
                parts.append("..")
            continue
        parts.append(segment)
    return "/".join(parts)


# ── the effective repository (F2: redirection bypass) ───────────────────────


@dataclass(frozen=True)
class RepoContext:
    """Where the verification runs, and which repository it verifies."""

    root: str
    git_env: dict
    overrides: dict
    work_tree_redirected: bool = False
    #: The ROOT probe (`git rev-parse --show-toplevel`) FAILED — the root
    #: could not be verified (C3).  The guard then fails CLOSED unless the
    #: cwd is ITSELF an adopting root (the one case where the activation
    #: predicate can still be evaluated).
    root_unverified: bool = False


def _effective_repo(intent, base_cwd: str) -> RepoContext:
    """Resolve the repository the command ACTUALLY commits into.

    A command may redirect its repository with ``cd <dir> &&``, ``-C <dir>``,
    ``--git-dir=<path>``, ``--work-tree=<path>`` or ``GIT_DIR`` /
    ``GIT_WORK_TREE`` / ``GIT_INDEX_FILE`` assignments.  The verification
    MUST run against THAT repository — verifying a different one is the
    redirection bypass (the guard checked a repo that need not be the repo
    the command commits into).
    """
    git_dir = work_tree = index_file = None
    for call in intent.calls:
        if call.git_dir:
            git_dir = call.git_dir
        if call.work_tree:
            work_tree = call.work_tree
        if call.index_file:
            index_file = call.index_file

    overrides: dict = {}
    project_root: str | None = None
    root_unverified = False
    if git_dir:
        overrides["GIT_DIR"] = git_dir
        trimmed = git_dir.rstrip("/")
        if os.path.basename(trimmed) == ".git":
            # The INDEX lives in <repo>/.git — that repository is the one
            # the command commits into.
            project_root = os.path.dirname(trimmed)
        elif os.path.isdir(os.path.join(os.path.dirname(trimmed), ".git")):
            project_root = os.path.dirname(trimmed)
    if work_tree:
        overrides["GIT_WORK_TREE"] = work_tree
    if index_file:
        overrides["GIT_INDEX_FILE"] = index_file

    cwd = intent.cwd or base_cwd
    env = _git_env(overrides)

    if project_root is None or not os.path.isdir(project_root):
        # Probe WITHOUT the work-tree redirect: the repo root (where
        # ``.agents/``/``.ephemeral/`` live) is the INDEX's repository, not
        # wherever the work tree was pointed.
        probe_env = _git_env(
            {k: v for k, v in overrides.items() if k != "GIT_WORK_TREE"}
        )
        probe = _run_git(["git", "rev-parse", "--show-toplevel"], cwd, probe_env)
        if probe.ok and probe.stdout.strip():
            project_root = probe.stdout.strip()
        elif project_root is None:
            project_root = cwd
            # C3: the probe failed and no root was otherwise known — the
            # root is UNVERIFIED.  Falling back to the cwd made the guard
            # evaluate adoption against a SUBDIRECTORY, find it
            # non-adopting and ALLOW — a transient probe failure silently
            # disabled the only daemon-side leak-prevention layer.
            root_unverified = True

    work_tree_redirected = False
    if work_tree:
        work_tree_redirected = os.path.normpath(work_tree) != os.path.normpath(
            project_root or ""
        )

    return RepoContext(
        root_unverified=root_unverified,
        root=project_root,
        git_env=env,
        overrides=overrides,
        work_tree_redirected=work_tree_redirected,
    )


# ── BL-1: the activation predicate ──────────────────────────────────────────


def _strip_trailing_comment(line: str) -> str:
    """Drop a trailing ``# comment`` from an ignore line."""
    marker = line.find("#")
    if marker < 0:
        return line
    return line[:marker]


def root_ignore_line_adopts(lines) -> bool:
    """True when the root ``.gitignore`` lines carry the ADOPTION line.

    Matcher discipline (BL-1 / design.md §2.2 (ii); TIGHTENED by review I2 —
    git honours a rule only as the WHOLE line):

    * ACCEPTED — the EXACT line ``/.ephemeral/`` or ``/.ephemeral``.
      A trailing ``# comment`` makes the line a PATTERN git would try to
      match (git treats ``#`` as a comment only at line START) — such a line
      ignores NOTHING, so it is NOT adoption.  An indented line is likewise
      NOT adoption.
    * NOT ACCEPTED — a broader or unanchored pattern (``.ephemeral/``,
      ``**/.ephemeral/``, ``/*``): those match more than the mirror, so
      they are not the activation switch.
    * NOT ACCEPTED — any pattern that would capture ``.agents/``: the
      committed tree must never be ignored by the switch that arms the
      guard.
    * A LATER ``!``-negation naming ``.ephemeral`` ⇒ NOT adopted (git's
      last-matching-pattern-wins).

    This function is the STRICT FALLBACK; on a healthy checkout the
    per-root cache consults ``git check-ignore`` instead (git's own
    semantics are the authority — see ``_root_ignore_line_adopting``).
    """
    accepted_at: int | None = None
    negated_after = False
    for idx, raw in enumerate(lines or ()):
        line = raw.rstrip("\n")
        if line.startswith("!") and ".ephemeral" in line:
            if accepted_at is not None:
                negated_after = True
            continue
        if line in ("/.ephemeral/", "/.ephemeral"):
            if accepted_at is None:
                accepted_at = idx
    return accepted_at is not None and not negated_after


#: Per-REPOSITORY-ROOT cache: root -> ((mtime_ns, size), adopted).
#: Never process-wide: a process-wide flag would let the first checkout
#: probed decide for every other checkout (design.md §2.2 (ii)).
_IGNORE_LINE_CACHE: dict[str, tuple[tuple[int, int], bool]] = {}


def _root_ignore_line_adopting(root: str) -> bool:
    """Read (and cache) ``root``'s adoption verdict — keyed by root,
    invalidated by that root ``.gitignore``'s ``(mtime_ns, size)``.

    I2: GIT is the AUTHORITY — on a cache miss the gate runs ONE
    ``git check-ignore -v -- .ephemeral/probe`` in the root and accepts the
    adoption ONLY when the answer names the ROOT ``.gitignore`` with the
    root-anchored ``/.ephemeral/`` (or ``/.ephemeral``) pattern.  A trailing
    comment, an indentation, or a later ``!``-negation all change git's
    answer, and git's answer is the truth the invariant
    "redirect set ≡ ignore-rule set" needs.  When the subprocess FAILS the
    gate falls back to the STRICT exact-line matcher
    (:func:`root_ignore_line_adopts`) — no comment strip, no leading strip.
    """
    gitignore = os.path.join(root, ".gitignore")
    try:
        stat = os.stat(gitignore)
    except OSError:
        _IGNORE_LINE_CACHE.pop(root, None)
        return False
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _IGNORE_LINE_CACHE.get(root)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    probe = _run_git(
        ["git", "check-ignore", "-v", "--", ".ephemeral/probe"],
        root,
        _git_env(None),
    )
    if probe.ok:
        adopted = False
        out = (probe.stdout or "").strip()
        if out and "\t" in out:
            meta = out.rsplit("\t", 1)[0]
            parts = meta.split(":", 2)
            if len(parts) == 3:
                source, _line, pattern = parts
                source_ok = source in (".gitignore", gitignore)
                adopted = source_ok and pattern in ("/.ephemeral/", "/.ephemeral")
    else:
        # The subprocess FAILED — the strict exact-line fallback.
        try:
            with open(gitignore, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            lines = []
        adopted = root_ignore_line_adopts(lines)
    _IGNORE_LINE_CACHE[root] = (stamp, adopted)
    return adopted


def _committed_agents_entries(root: str) -> bool:
    """True when the COMMITTED tree (HEAD) carries a ``.agents/`` entry.

    NEW-C2: the anchor predicate must NOT be switchable by DELETING the
    worktree anchor — ``git rm -r .agents/`` (or ``rm -rf .agents``)
    removes the directory, and a worktree-only predicate would switch
    the whole guard OFF for the very commit that empties the tree (the
    commit then lands unchallenged, and the escalation commits
    ``.ephemeral/x`` at HEAD).

    The COMMITTED tree is the honest anchor: while HEAD still carries the
    ``.agents/`` entries, the checkout is adopting — the deletion is
    exactly what the guard must refuse.

    Cost: ONE extra git subprocess, and only when the worktree anchor is
    MISSING (the common adopting checkout pays nothing).  The house note
    (A18) already accepts a two-subprocess non-adopting checkout; this
    makes it three in that case.
    """
    res = _run_git(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", "--", ".agents"],
        root,
        _git_env(),
    )
    if not res.ok:
        return False
    return bool(res.stdout.strip())


#: The stash actions that CREATE a stash commit (the mirror can ride into
#: it — the N2 refusal).  Every other action (``pop``, ``apply``,
#: ``drop``, ``clear``, ``list``, ``show``, ``branch``) only removes or
#: restores — it is remediation and must not be refused.
_STASH_CREATING = frozenset({"", "push", "save", "store"})


def _stash_action(call) -> str:
    """The stash action word (``push``/``pop``/…); ``""`` for the default."""
    for arg in call.args:
        if arg.startswith("-"):
            continue
        return arg
    return ""


def _checkout_is_adopting(root: str | None) -> bool:
    """BL-1: has this checkout ADOPTED the ephemeral split?

    BOTH conditions must hold for the command's EFFECTIVE repository
    root ``R``:

    (i)  ``R`` carries the ``.agents/`` anchor — the anchor's parent is R.
         NEW-C2: the anchor counts if the worktree DIRECTORY exists (a
         fresh, uncommitted project) **OR** if the COMMITTED tree carries
         a ``.agents/`` entry (the anchor was removed from the worktree —
         the checkout is still adopting, so deleting the anchor cannot
         switch the guard off);
    (ii) ``R``'s root ``.gitignore`` carries the ``/.ephemeral/`` line.

    Missing EITHER => NON-ADOPTING => the guard is FULLY INERT.
    """
    if not root or not os.path.isdir(root):
        return False
    if not os.path.isdir(os.path.join(root, ".agents")):
        # condition (i): no worktree anchor — the COMMITTED tree decides.
        if not _committed_agents_entries(root):
            return False
    return _root_ignore_line_adopting(root)  # condition (ii)


#: PUBLIC alias (Phase 2 T2.1b): the router and the read-through MUST
#: activate under this SAME predicate — BL-1's ONE activation set (the
#: leader's binding: "do NOT write a second activation check").  The gate
#: OWNS the predicate; every other consumer imports it from here.
checkout_is_adopting = _checkout_is_adopting


# ── the delta ───────────────────────────────────────────────────────────────


def _base_repo_root(base_cwd: str) -> str | None:
    """B3 — the BASE (cwd) repository root, probed WITHOUT the command's
    redirect.  The redirect must never switch the guard OFF."""
    probe = _run_git(
        ["git", "rev-parse", "--show-toplevel"], base_cwd, _git_env(None)
    )
    if probe.ok and (probe.stdout or "").strip():
        return probe.stdout.strip()
    return None


def _redirect_repo_root(git_dir: str | None) -> str | None:
    """B3 — the repository a ``GIT_DIR``/``--git-dir`` redirect points at."""
    if not git_dir:
        return None
    trimmed = git_dir.rstrip("/")
    if os.path.basename(trimmed) == ".git":
        return os.path.dirname(trimmed)
    parent = os.path.dirname(trimmed)
    if os.path.isdir(os.path.join(parent, ".git")):
        return parent
    return trimmed


def _tracked_mirror_paths(ctx: RepoContext) -> list[str]:
    """B1 — the ``.ephemeral/`` paths the INDEX TRACKS.

    A stash CREATES A COMMIT OBJECT from the index, so any tracked
    ``.ephemeral/`` path rides into ``refs/stash`` / ``refs/stash^2``
    regardless of ``-u``/``-a``/pathspec.  The refusal is conditioned on
    the TRACKED state, so a clean tree still allows a plain stash.  An
    unreadable index FAILS CLOSED (a refusal, never an allow).
    """
    res = _run_git(
        ["git", "ls-files", "--", ".ephemeral"], ctx.root, ctx.git_env
    )
    if not res.ok:
        return ["<unreadable-index>"]
    return [ln for ln in (res.stdout or "").splitlines() if ln.strip()]


def _collect_delta(ctx: RepoContext, intent) -> tuple[list[tuple[str, str]], str | None]:
    """Collect the commit delta of the effective repository.

    Returns ``(pairs, error)``.  ``error`` is set when a leg could not
    run — the caller then fails CLOSED.
    """
    pairs: list[tuple[str, str]] = []
    root = ctx.root
    env = ctx.git_env

    # Leg 1 — the INDEX (staged) delta.  The pathspecs are EXPLICIT so
    # the leg neither enumerates the whole tree nor misses the mirror.
    res = _run_git(
        ["git", "diff", "--cached", "--name-status", "-z", "--", *DELTA_PATHSPECS],
        root,
        env,
    )
    if not res.ok:
        return pairs, f"index leg failed ({res.error or res.stderr.strip()[:200]})"
    pairs.extend(_parse_name_status(res.stdout, nul=True))

    # Leg 2 — the UNTRACKED delta.
    res = _run_git(
        ["git", "ls-files", "-o", "--exclude-standard", "-z", "--", *DELTA_PATHSPECS],
        root,
        env,
    )
    if not res.ok:
        return pairs, f"untracked leg failed ({res.error or res.stderr.strip()[:200]})"
    for record in (res.stdout or "").split("\0"):
        if record.strip():
            rel = _unquote_git_path(record)
            # A6: the untracked leg over-reaches for `.agents/` (an
            # untracked stray under .agents/ is NOT in the commit and its
            # `git rm --cached` fix line is unactionable).  Drop untracked
            # `.agents/` paths from this leg; keep untracked `.ephemeral/`
            # (the hard rule must still see them).
            if rel.split("/", 1)[0] == ".agents":
                continue
            pairs.append(("A", rel))

    # Leg 3 — the WORKTREE delta of a PATHSPEC commit (`git commit -- <p>`
    # / `-o <p>`): the commit's delta is ITS pathspec, so the hard rule
    # must see those paths (I5).  A `-a` commit sweeps the tree (below).
    for call in intent.calls:
        if not call.commit_only or not call.paths:
            continue
        res = _run_git(
            ["git", "diff", "--name-status", "-z", "--", *call.paths],
            root,
            env,
        )
        if not res.ok:
            return pairs, (
                f"pathspec-delta leg failed ({res.error or res.stderr.strip()[:200]})"
            )
        pairs.extend(_parse_name_status(res.stdout, nul=True))

    # Leg 3 — the WORKTREE delta, only when the commit sweeps it (-a).
    if any(call.commit_all for call in intent.calls):
        res = _run_git(
            ["git", "diff", "--name-status", "-z", "--", *DELTA_PATHSPECS],
            root,
            env,
        )
        if not res.ok:
            return pairs, (
                f"worktree leg failed ({res.error or res.stderr.strip()[:200]})"
            )
        pairs.extend(_parse_name_status(res.stdout, nul=True))

    # Leg 4 — the incoming RANGE of the merge family (the giter's landing
    # path).  An unresolvable operand fails CLOSED.
    for call in intent.calls:
        if call.subcommand not in _guard.MERGE_RANGE_VERBS:
            continue
        operand = call.operand
        if not operand:
            return pairs, f"unresolvable merge operand ({call.subcommand})"
        res = _run_git(
            [
                "git", "diff", "--name-status", "-z", f"HEAD...{operand}",
                "--", *DELTA_PATHSPECS,
            ],
            root,
            env,
        )
        if not res.ok:
            return pairs, (
                f"merge-range leg failed ({res.error or res.stderr.strip()[:200]})"
            )
        pairs.extend(_parse_name_status(res.stdout, nul=True))

    return pairs, None


# ── the refusal text ────────────────────────────────────────────────────────


def mirror_for(path: str) -> str:
    """The mirror destination of ``path`` (manifest-INDEPENDENT)."""
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized == ".agents":
        return ".ephemeral"
    if normalized.startswith(".agents/"):
        return ".ephemeral/" + normalized[len(".agents/"):]
    return normalized


def _fix_for(path: str, mirror: str, *, index_entry: bool = False) -> str:
    """The fix line for a refused path.

    ``index_entry=True`` means the path IS in the index (a commit-delta
    refusal): the fix must name BOTH steps — the index entry must go AND
    the file must move (a plain ``mv`` leaves the path tracked).  A
    pathspec refusal (the file is not staged yet) and the kill-switch's
    manual arm (redirect=off — there is no mirror mapping in play) keep the
    plain ``mkdir -p … && mv …`` form.
    """
    if path.replace("\\", "/").startswith(".ephemeral"):
        return (
            f"unstage it from the index only (git rm --cached -- {path}); "
            "the file stays in the .ephemeral/ mirror"
        )
    mirror_dir = mirror.rsplit("/", 1)[0] if "/" in mirror else "."
    if index_entry:
        return (
            f"git rm --cached -- {path} && mkdir -p {mirror_dir} && "
            f"mv {path} {mirror}"
        )
    return f"mkdir -p {mirror_dir} && mv {path} {mirror}"


def refusal_text(
    reason: str,
    *,
    path: str | None = None,
    cls: str | None = None,
    token: str | None = None,
    mirror: str | None = None,
    fix: str | None = None,
    adoption: str | None = None,
    code: str = "",
    detail: str | None = None,
    hint: str | None = None,
    relocate_tail: bool = False,
) -> str:
    """Build the refusal string.

    Returns TWO lines separated by a single "\\n":
      LINE 1 — the legacy human text (same parts/order/join/prefix), with the
      "relocate with mv, do NOT rm/discard." tail appended ONLY when
      ``relocate_tail=True``.
      LINE 2 — a JSON object with keys in fixed order:
      ok, code, surface, reason, detail, hint, message.

    ``reason`` (the envelope field) = the legacy reason string up to the
    first " — ".
    """
    parts = [f"REFUSED: {reason}"]
    if path:
        parts.append(f"path: {path}")
    if cls:
        parts.append(f"class: {cls}")
    if token:
        parts.append(str(token))
    if mirror:
        parts.append(f"mirror: {mirror}")
    if fix:
        parts.append(f"fix: {fix}")
    if adoption:
        parts.append(adoption)
    if relocate_tail:
        parts.append("relocate with mv, do NOT rm/discard.")
    line1 = " — ".join(parts)

    if detail is None:
        if path is not None:
            detail = f"path: {path} — class: {cls if cls is not None else 'unknown'}"
        else:
            detail = "cwd: (unknown)"
    if hint is None:
        if code == "git_ephemeral_path":
            hint = fix if fix else "relocate the offending path with mv (see the fix line)"
        else:
            hint = ""

    reason_field = reason.split(" — ", 1)[0]
    payload = {
        "ok": False,
        "code": code,
        "surface": "bash.exec",
        "reason": reason_field,
        "detail": detail,
        "hint": hint,
        "message": line1,
    }
    return line1 + "\n" + json.dumps(payload, ensure_ascii=False)


def _refuse(
    reason: str,
    *,
    resolution: ManifestResolution,
    path: str | None = None,
    cls: str | None = None,
    fix: str | None = None,
    adoption: str | None = None,
    index_entry: bool = False,
    code: str = "",
    detail: str | None = None,
    hint: str | None = None,
    relocate_tail: bool = False,
) -> str:
    mirror = mirror_for(path) if path else None
    text = refusal_text(
        reason,
        path=path,
        cls=cls,
        token=resolution.token,
        mirror=mirror,
        fix=fix if fix is not None else (
            _fix_for(path, mirror, index_entry=index_entry) if path else None
        ),
        adoption=adoption,
        code=code,
        detail=detail,
        hint=hint,
        relocate_tail=relocate_tail,
    )
    # Phase 2 T2.6 — the kill-switch's GATE arm: the gate is ENFORCING for
    # EVERY switch value (never report-only), and at redirect=off each
    # violation is LOUDER: the per-violation refusal PLUS a WARNING log
    # PLUS a bounded journal row.  The manual fix line at redirect=off is
    # mkdir+mv (the router is off — nothing auto-relocates).
    try:
        from daemon.config import ephemeral_redirect_boot_state

        state = ephemeral_redirect_boot_state()
        if not state.enabled:
            logger.warning(
                "ephemeral gate refusal at redirect=off: %s", text
            )
            if len(_OFF_REFUSAL_JOURNAL) >= _OFF_REFUSAL_JOURNAL_MAX:
                _OFF_REFUSAL_JOURNAL.pop(0)
            _OFF_REFUSAL_JOURNAL.append(
                {
                    "reason": reason,
                    "path": path,
                    "class": cls,
                    "token": resolution.token,
                    "redirect_off": True,
                }
            )
    except Exception:  # the gate arm must never break the refusal itself
        pass
    return text


#: Bounded journal of refusals emitted while redirect=off (T2.6 gate arm).
_OFF_REFUSAL_JOURNAL: list = []
_OFF_REFUSAL_JOURNAL_MAX = 200


def off_refusal_journal() -> list:
    """The journal rows recorded while the redirect was off (T2.6)."""
    return list(_OFF_REFUSAL_JOURNAL)


# ── the guard ───────────────────────────────────────────────────────────────


def check(
    command,
    *,
    cwd=None,
    env=None,
    input=None,
    workdir=None,
) -> str | None:
    """Guard one command.  Returns a refusal string, or ``None`` to allow.

    Args:
        command: The command string or argv list.
        cwd: The tool call's cwd.
        env: The tool call's env overlay — a ``GIT_*`` entry is a
            repository redirect (hole 13) and is REFUSED, never followed.
        input: The tool call's stdin payload.
        workdir: The tool call's workdir (wins over ``cwd``).
    """
    intent = _guard.detect_intent(
        command, cwd=cwd, env=env, input=input, workdir=workdir
    )
    if not intent.calls:
        return None

    # The inert allowlist pays NOTHING (no index check, no timing cost).
    if intent.inert_only:
        return None

    base = workdir or cwd or os.getcwd()
    ctx = _effective_repo(intent, str(base))

    # BL-1 — the ONE activation set.  A NON-ADOPTING checkout (no root
    # ``.agents/`` anchor, or no ``/.ephemeral/`` ignore line) is FULLY
    # INERT: no check, no refusal, no fix line.  The guard can never fire
    # an unactionable refusal in a checkout that never adopted the split.
    # A4: repo-creating / read-only inspection verbs are exempt from the
    # root-unverified refusal (they run fine outside a repo).
    # A4: a chain whose FIRST git call RE-CREATES the repository (``git
    # init`` / ``git clone``) is exempt from the root-unverified refusal —
    # the chain runs fine outside a repo, and refusing it asserts a false
    # adoption status for a directory that is not a checkout at all.
    # B3 — a GIT_DIR/--git-dir redirect to a DIFFERENT repository used to
    # make the guard fully INERT: the effective root became the TARGET
    # (not adopting), so every check was skipped and the commit landed
    # the mirror content at <target>/HEAD while the cwd-side probes read
    # NO-OP.  The activation verdict is the BASE (cwd) repository's, and
    # a redirect AWAY from it is refused.
    _git_dir_redirect = next(
        (c.git_dir for c in intent.calls if c.git_dir), None
    )
    _base_root = _base_repo_root(str(base))
    _base_adopting = bool(_base_root) and _checkout_is_adopting(_base_root)
    _redirect_root = _redirect_repo_root(_git_dir_redirect)
    if _redirect_root and _base_root and _base_adopting:
        try:
            _same = os.path.realpath(_redirect_root) == os.path.realpath(_base_root)
        except OSError:
            _same = False
        if not _same:
            return refusal_text(
                "the repository is redirected (GIT_DIR / GIT_WORK_TREE / "
                "GIT_INDEX_FILE / GIT_OBJECT_DIRECTORY are refused, in the "
                "tool-call env overlay, an in-string assignment or an env -S "
                "string) — run the command WITHOUT the redirect; the guard "
                "verifies the real index",
                cls="unknown",
                adoption=ADOPTION_STATUS,
                code="git_repository_redirected",
                detail=f"cwd: {intent.cwd or base}",
                hint="the repository is redirected (GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE / GIT_OBJECT_DIRECTORY) — run the command WITHOUT the redirect",
                relocate_tail=False,
            )
    _adopting_root = _checkout_is_adopting(ctx.root)
    _first_sub = intent.calls[0].subcommand if intent.calls else ""
    _repo_creating = bool(intent.calls) and (
        _first_sub in ("init", "clone")
        or all(c.subcommand in ("init", "clone", "rev-parse") for c in intent.calls)
    )
    if ctx.root_unverified and not _adopting_root and not _repo_creating:
        # C3: the ROOT could not be verified (the probe failed) and the cwd
        # is not ITSELF an adopting root — the guard cannot know whether the
        # command runs in a protected checkout, so it FAILS CLOSED.
        _eff_cwd = intent.cwd or base
        _unexpanded = None
        for _c in intent.calls:
            for _val in (list(_c.paths) + [_c.cwd, _c.git_dir, _c.work_tree, _c.index_file, _c.operand]):
                if _val and "$" in str(_val):
                    _unexpanded = _val
                    break
            if _unexpanded is not None:
                break
        if _unexpanded is not None:
            return refusal_text(
                "cannot verify index — the repository root could not be "
                "determined (the root probe failed)",
                cls="unknown",
                adoption=ADOPTION_STATUS if _adopting_root else None,
                code="git_path_unexpanded",
                detail=f"operand: {_unexpanded} — cwd: {_eff_cwd}",
                hint="the git path holds an unexpanded shell variable — the guard reads the raw command string and does not expand it; use a literal path (or pass `workdir=<repo path>`)",
                relocate_tail=False,
            )
        if workdir is None:
            _hint = (
                f"no `workdir` was supplied and the effective cwd "
                f"(`{_eff_cwd}`) is not a git repository — pass "
                f"`workdir=<repo path>`"
            )
            _detail = f"cwd: {_eff_cwd}"
        else:
            _hint = (
                f"the supplied `workdir` (`{_eff_cwd}`) is not a git "
                f"repository — pass `workdir=<repo path>`"
            )
            _detail = f"cwd: {_eff_cwd} — workdir: {workdir}"
        return refusal_text(
            "cannot verify index — the repository root could not be "
            "determined (the root probe failed)",
            cls="unknown",
            adoption=ADOPTION_STATUS if _adopting_root else None,
            code="git_root_unverified",
            detail=_detail,
            hint=_hint,
            relocate_tail=False,
        )
    if not _checkout_is_adopting(ctx.root):
        return None

    # Every refusal below is raised in an ADOPTING checkout, so it states
    # the checkout's adopting status explicitly (BL-1 sub-clause).
    adoption = ADOPTION_STATUS

    try:
        resolution = resolve_manifest(ctx.root)
    except Exception as exc:  # a classifier crash fails CLOSED, outright
        return refusal_text(
            "cannot verify index — the ephemeral manifest could not be "
            f"resolved ({type(exc).__name__}: {exc})",
            cls="unknown",
            adoption=adoption,
            code="git_manifest_unresolvable",
            detail=f"cwd: {intent.cwd or base}",
            hint="the ephemeral manifest could not be resolved in this checkout — run the command in a checkout whose root .gitignore carries the /.ephemeral/ line",
            relocate_tail=False,
        )

    # X1: the mass-deletion sanity check — a delta that deletes EVERY
    # tracked .agents/ path would empty the committed tree.  It is a
    # HELPER so it can be evaluated BOTH before the redirect refusal (the
    # redirect must not be the only thing standing between the agent and
    # an empty tree) and at the end of the ordinary path.
    def _mass_deletion(pairs) -> tuple[str, str] | None:
        deleted = [
            pp for (ss, pp) in pairs
            if ss.startswith("D")
            and _path_relative_to_root(pp, ctx.root).split("/", 1)[0] == ".agents"
        ]
        if not deleted:
            return None
        # The TRACKED set is read from HEAD's TREE (not the index) — the
        # index may be the redirected one (an empty alt index would report
        # zero tracked paths and hide the mass deletion).
        tracked = _run_git(
            ["git", "ls-tree", "-r", "--name-only", "HEAD", "--", ".agents"],
            cwd=ctx.root,
        )
        tracked_count = len(
            [ln for ln in (tracked.stdout or "").splitlines() if ln.strip()]
        )
        if tracked_count > 0 and len(deleted) >= tracked_count:
            return deleted[0], "the entire .agents tree would be deleted"
        return None

    def _mass_deletion_refusal(pairs):
        hit = _mass_deletion(pairs)
        if hit is None:
            return None
        path, reason = hit
        return _refuse(
            reason,
            resolution=resolution,
            path=path,
            cls="unknown",
            adoption=adoption,
            fix="restore the index (git reset --hard HEAD) before committing",
            code="git_mass_deletion",
            hint="the commit would delete the entire tracked .agents tree — restore the index (git reset --hard HEAD) and stage the intended paths instead",
            relocate_tail=False,
        )

    # Hole 13 — a repository redirect is refused (the tool-call env
    # overlay or an in-string assignment, incl. an ``env -S`` string).
    # NEW-C4: the refusal NAMES THE REDIRECT and its remedy is NOT
    # destructive — a redirect cannot be fixed by wiping the index, and
    # the old mass-deletion-first ordering printed
    # "git reset --hard HEAD" for a cause it could not fix.
    if intent.env_redirect:
        return refusal_text(
            "the repository is redirected (GIT_DIR / GIT_WORK_TREE / "
            "GIT_INDEX_FILE / GIT_OBJECT_DIRECTORY are refused, in the "
            "tool-call env overlay, an in-string assignment or an env -S "
            "string) — run the command WITHOUT the redirect; the guard "
            "verifies the real index",
            cls="unknown",
            adoption=adoption,
            code="git_repository_redirected",
            detail=f"cwd: {intent.cwd or base}",
            hint="the repository is redirected (GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE / GIT_OBJECT_DIRECTORY) — run the command WITHOUT the redirect",
            relocate_tail=False,
        )

    # A1: remediation / un-stage verbs are ALLOWED — they remove index
    # entries and cannot leak.  When EVERY call in the command is a
    # remediation verb, skip all classification (pathspec + delta).
    # B1: the tracked-mirror state gates the stash remediation arm — a
    # CREATING stash COMMITS the index, so a tracked .ephemeral/ path
    # rides into refs/stash even with no -u/-a and no .ephemeral pathspec.
    _tracked_mirror = _tracked_mirror_paths(ctx)
    _remediation = bool(intent.calls)
    for _call in intent.calls:
        _sub = _call.subcommand
        _is_remed = False
        if _sub == "rm" and ("--cached" in _call.flags or "--cached" in _call.args):
            _is_remed = True
        elif _sub == "reset":
            _is_remed = True
        elif _sub == "restore" and ("--staged" in _call.flags or "--staged" in _call.args):
            _is_remed = True
        elif _sub == "checkout" and "--" in _call.args:
            _is_remed = True
        elif _sub == "update-index" and (
            "--force-remove" in _call.flags or "--force-remove" in _call.args
        ):
            _is_remed = True
        elif _sub == "read-tree" and (
            {"-m", "-u"} & (set(_call.flags) | set(_call.args))
        ):
            # the guard's OWN index-wipe remedy (``git read-tree -m -u
            # HEAD``) — it REMOVES the residue, it never commits it.
            _is_remed = True
        elif _sub == "checkout-index":
            # writes the WORKTREE from the index — it never stages or
            # commits anything.
            _is_remed = True
        elif _sub == "checkout" and ({"-b", "-B"} & set(_call.flags)):
            # a BRANCH creation — the pointer moves, nothing is committed.
            _is_remed = True
        elif _sub == "stash":
            # ``stash pop``/``apply``/``drop``/``clear`` … REMOVE or restore
            # a stash — they never CREATE one (the N2 over-refusal).
            _args = list(_call.args)
            _action = ""
            for _a in _args:
                if _a == "--":
                    break
                if _a.startswith("-"):
                    continue
                _action = _a
                break
            if _action in _STASH_CREATING:
                # A creating form — remediation ONLY if it carries no
                # untracked/-a/--all, no .ephemeral pathspec, AND the tree
                # TRACKS no .ephemeral/ path (B1: a creating stash commits
                # the index, so a tracked mirror path rides into
                # refs/stash regardless of flags).
                _flags = set(_call.flags) | set(_args)
                if (
                    not (_flags & {"-u", "--include-untracked", "-a", "--all"})
                    and not _tracked_mirror
                    and not any(
                        a.split("/", 1)[0] == ".ephemeral"
                        for a in _args if not a.startswith("-") and a != "--"
                    )
                ):
                    _is_remed = True
            else:
                _is_remed = True
        if not _is_remed:
            _remediation = False
            break
    if _remediation:
        logger.info(
            "ephemeral commit-intent guard: allowing remediation/unstage "
            "(repo=%s)", ctx.root,
        )
        return None

    # C2: the PATHSPEC side is re-normalized against the REPO ROOT before
    # the first-segment test — an ABSOLUTE pathspec
    # (``/abs/<repo>/.ephemeral/a.md``) or a ``./``-prefixed one must not
    # read as "abs" / "." and slip past the hard rule.
    root_ephemeral: list[str] = []
    root_agents: list[str] = []
    force_added_ephemeral = False
    _unreadable_operand = False
    for call in intent.calls:
        _sp, _unr = _staging_paths(call, ctx.root)
        if _unr:
            _unreadable_operand = True
        for path in _sp:
            # A5: exclude/negation magic (``:(exclude)…`` or ``:!…``) is
            # an EXCLUSION, never a path — skip classification.
            _t = str(path or "").lstrip()
            if _t.startswith(":!") or (":(" in _t[:4] and "exclude" in _t.lower().split(")", 1)[0]):
                continue
            rel = _resolve_pathspec(path, call.cwd, ctx.root)
            first = rel.split("/", 1)[0] if rel else ""
            if first == ".ephemeral":
                root_ephemeral.append(path)
                if call.subcommand == "add" and call.force:
                    force_added_ephemeral = True
            elif first == ".agents":
                root_agents.append(path)
    ephemeral_paths = list(intent.ephemeral_paths) + [
        p for p in root_ephemeral if p not in intent.ephemeral_paths
    ]

    # A8: an unreadable/mis-resolved operand fails closed.
    if _unreadable_operand:
        logger.warning(
            "ephemeral commit-intent guard: unreadable pathspec/patch/mbox "
            "operand (repo=%s) — failing closed", ctx.root,
        )
        return _refuse(
            "cannot read the pathspec/patch/mbox operand",
            resolution=resolution,
            cls="unknown",
            adoption=adoption,
            code="git_operand_unreadable",
            detail=f"cwd: {intent.cwd or base}",
            hint="the pathspec/patch/mbox operand could not be read — name an explicit readable path (the guard reads the raw command string)",
            relocate_tail=False,
        )

    # ── F1: the `.agents/` CLASSIFICATION gate ─────────────────────────────
    # EVERY staged/pathspec `.agents/` path is classified against the ACTIVE
    # manifest classes — an ephemeral-class path is REFUSED with its CLASS
    # id.  (The tester CRITICAL F1: the guard never classified `.agents/`
    # paths at all, so an ephemeral-shaped file under `.agents/` was
    # committed while the classifier called it ephemeral.)
    # PENDING rows NEVER count (they are durable + pending), and an
    # UNMATCHED path stays DURABLE (the fail-safe, design §1.2).
    def _agents_classification(relative: str) -> tuple[str, str | None]:
        if not resolution.ok or resolution.manifest is None:
            return "unknown", None
        absolute = (
            path if os.path.isabs(path) else os.path.join(ctx.root, relative)
        )
        try:
            durability, class_id, pending = classify_path_detailed(
                absolute, resolution.manifest
            )
        except Exception:  # a classifier crash fails CLOSED
            return "unknown", None
        if pending:
            return "durable", None  # a pending row never refuses
        return durability, class_id

    for path in root_agents:
        relative = _resolve_pathspec(path, ctx.root, ctx.root)
        if not resolution.ok:
            # F1/rule 9 kept: an UNREADABLE manifest leaves no vocabulary, so
            # an anchored pathspec is refused rather than allowed blind.
            return _refuse(
                "the ephemeral manifest could not be read — cannot classify "
                f"the command's pathspec ({resolution.error})",
                resolution=resolution,
                path=path,
                cls="unknown",
                adoption=adoption,
                code="git_manifest_unresolvable",
                hint="the ephemeral manifest could not be resolved in this checkout — run the command in a checkout whose root .gitignore carries the /.ephemeral/ line",
                relocate_tail=False,
            )
        durability, class_id = _agents_classification(relative)
        if durability == "ephemeral":
            return _refuse(
                "an ephemeral-class file under .agents/ is in the command's "
                "pathspec",
                resolution=resolution,
                path=path,
                cls=class_id,
                adoption=adoption,
                code="git_ephemeral_path",
                hint=None,
                relocate_tail=True,
            )

    # A2: a patch fed via stdin (``git am`` / ``git apply --index`` with no
    # inspectable operand, or ``-``) cannot be inspected — REFUSE rather
    # than let an uninspectable body land in HEAD.
    for call in intent.calls:
        if call.subcommand == "am":
            operand = None
            for arg in call.args:
                if arg.startswith("-"):
                    continue
                operand = arg
                break
            if operand is None or operand == "-":
                return _refuse(
                    "stdin patch body is not inspectable — write the patch to "
                    "a file outside .ephemeral/ first",
                    resolution=resolution,
                    cls="unknown",
                    adoption=adoption,
                    code="git_patch_uninspectable",
                    detail=f"cwd: {intent.cwd or base}",
                    hint="the patch body comes from stdin and cannot be inspected — write the patch to a file outside .ephemeral/ and pass that path",
                    relocate_tail=False,
                )
        if call.subcommand == "apply":
            # A2: an apply whose body comes from STDIN (``-`` or no
            # operand) is not inspectable — REFUSE.  A file operand is
            # inspected by the A8 leg.
            file_operands = [
                a for a in call.args if not a.startswith("-") and a != "-"
            ]
            stdin_operand = any(a == "-" for a in call.args)
            if stdin_operand or not file_operands:
                return _refuse(
                    "stdin patch body is not inspectable — write the patch "
                    "to a file outside .ephemeral/ first",
                    resolution=resolution,
                    cls="unknown",
                    adoption=adoption,
                    code="git_patch_uninspectable",
                    detail=f"cwd: {intent.cwd or base}",
                    hint="the patch body comes from stdin and cannot be inspected — write the patch to a file outside .ephemeral/ and pass that path",
                    relocate_tail=False,
                )

    # N2: a stash CREATES A COMMIT OBJECT — .ephemeral/ content that rides
    # into it is a committed leak (reachable from refs/stash).
    #   * `-a` / `--all` sweeps the IGNORED files (the mirror) into
    #     refs/stash^3  => ALWAYS refused in an adopting checkout;
    #   * `-u` / plain stash carry the TRACKED modifications — the mirror
    #     leaks only when the tree TRACKS a .ephemeral/ path (measured:
    #     `git stash show --name-only` names .ephemeral/x).  Refused then,
    #     with an actionable fix; allowed otherwise (-u does not sweep the
    #     ignored mirror).
    for call in intent.calls:
        if call.subcommand == "stash":
            # The stash action is the first positional that appears BEFORE
            # any '--' separator — the pathspec comes after '--' and must
            # NOT be mistaken for the action (the round-4 C3 addition).
            _args = list(call.args)
            _action = ""
            for _a in _args:
                if _a == "--":
                    break
                if _a.startswith("-"):
                    continue
                _action = _a
                break
            if _action not in _STASH_CREATING:
                continue  # pop/apply/drop/... — remediation, never a leak
            _stash_flags = set(call.flags) | set(_args)
            _carries_untracked = bool(
                _stash_flags & {"-u", "--include-untracked", "-a", "--all"}
            )
            _pathspecs = [
                a for a in _args if not a.startswith("-") and a != "--"
            ]
            _pathspec_eph = any(
                p.split("/", 1)[0] == ".ephemeral" for p in _pathspecs
            )
            # B1 — the tracked-mirror refusal (REINSTATED: 0d9c38439
            # dropped it and plain stash leaked the mirror).  A creating
            # stash COMMITS the index, so ANY tracked .ephemeral/ path
            # rides into refs/stash regardless of -u/-a/pathspec.  The
            # refusal is conditioned on the TRACKED state — a clean tree
            # still allows a plain stash.
            _tracked = _tracked_mirror_paths(ctx)
            if _tracked:
                return _refuse(
                    "git stash would commit the TRACKED .ephemeral/ path "
                    "into refs/stash (the stash commits the index — "
                    "unstage the mirror first)",
                    resolution=resolution,
                    path=_tracked[0],
                    cls="ephemeral",
                    adoption=adoption,
                    fix="git rm --cached -- " + _tracked[0] + " && git stash",
                    code="git_ephemeral_path",
                    hint=None,
                    relocate_tail=True,
                )
            # The refusal covers EVERY stash carrying -u/--include-
            # untracked/-a/--all regardless of pathspec, AND any stash
            # whose pathspec names .ephemeral (with or without -u).  A
            # plain stash on a CLEAN tree is ALLOWED (nothing tracked
            # rides into refs/stash).
            if _carries_untracked:
                return _refuse(
                    "git stash would carry .ephemeral/ content into the "
                    "stash commit (untracked/ignored paths swept in)",
                    resolution=resolution,
                    cls="ephemeral",
                    adoption=adoption,
                    fix="git stash",
                    code="git_ephemeral_path",
                    hint=None,
                    relocate_tail=True,
                )
            if _pathspec_eph:
                return _refuse(
                    "git stash would carry the .ephemeral/ path into the stash "
                    "commit",
                    resolution=resolution,
                    path=_pathspecs[0] if _pathspecs else ".ephemeral",
                    cls="ephemeral",
                    adoption=adoption,
                    fix="git stash",
                    code="git_ephemeral_path",
                    hint=None,
                    relocate_tail=True,
                )
            # neither carries untracked nor names .ephemeral — ALLOWED
            continue

    # (1) Force-adding an .ephemeral literal — the leak vector itself.
    if (intent.force_add_ephemeral or force_added_ephemeral) and ephemeral_paths:
        path = ephemeral_paths[0]
        return _refuse(
            "force-adding an .ephemeral path would stage the ephemeral mirror",
            resolution=resolution,
            path=path,
            cls="ephemeral",
            adoption=adoption,
            code="git_ephemeral_path",
            hint=None,
            relocate_tail=True,
        )

    # (2) The manifest-INDEPENDENT hard rule: a path whose FIRST segment
    # is .ephemeral never reaches a commit.
    if ephemeral_paths:
        path = ephemeral_paths[0]
        return _refuse(
            "an .ephemeral path is in the command's pathspec",
            resolution=resolution,
            path=path,
            cls="ephemeral",
            adoption=adoption,
            code="git_ephemeral_path",
            hint=None,
            relocate_tail=True,
        )

    # (3) A work-tree redirect points the command at a DIFFERENT tree than
    # the repository whose index it commits — fail closed rather than
    # verify the wrong tree (design §3.4: "never silently checked in the
    # wrong repo").
    if ctx.work_tree_redirected:
        return _refuse(
            "cannot verify index — the work tree is redirected to a "
            "different directory than the repository",
            resolution=resolution,
            cls="unknown",
            adoption=adoption,
            code="git_work_tree_redirected",
            detail=f"cwd: {intent.cwd or base}",
            hint="the work tree is redirected to a different directory than the repository — run the command without the redirect",
            relocate_tail=False,
        )

    # (4) The settled-index rule — a commit intent paired in the SAME
    # command with an index-mutating verb.  Stage in a separate call.
    if intent.commit_verbs and intent.index_mutating:
        return _refuse(
            "commit intent paired with an index-mutating verb — "
            "stage in a separate call",
            resolution=resolution,
            cls="unknown",
            adoption=adoption,
            code="git_commit_paired_index_mutation",
            detail=f"cwd: {intent.cwd or base}",
            hint="the command pairs a commit with an index-mutating verb — stage in a separate call, then commit",
            relocate_tail=False,
        )

    # (5) `git pull` — a fetch+merge with an unknowable pre-state (M7(a)).
    if intent.is_pull:
        return _refuse(
            "git pull is refused in a project checkout",
            resolution=resolution,
            cls="unknown",
            fix=PULL_FIX_LINE,
            adoption=adoption,
            code="git_pull_refused",
            detail=f"cwd: {intent.cwd or base}",
            hint="git pull is refused in a project checkout — fetch and merge explicitly (git fetch origin latest && git merge --no-ff origin/latest)",
            relocate_tail=False,
        )

    # (6) Plumbing verbs are refused outright (hole 21).
    if intent.plumbing:
        return _refuse(
            "git fast-import / git commit-tree are refused outright",
            resolution=resolution,
            cls="unknown",
            adoption=adoption,
            code="git_plumbing_refused",
            detail=f"cwd: {intent.cwd or base}",
            hint="the plumbing verbs are refused outright — use the porcelain commit path (git add <path> && git commit -m <message>)",
            relocate_tail=False,
        )

    # (7) The delta check — the index / untracked / worktree / range legs.
    pairs, error = _collect_delta(ctx, intent)
    # A1(iii): a pathspec commit (`git commit -- <paths>`) only commits the
    # INTERSECTION of the staged set and the pathspecs — filter the delta
    # accordingly, so an unrelated stray does not block it.
    if any(c.commit_only for c in intent.calls):
        pathspecs = []
        for c in intent.calls:
            if c.commit_only:
                pathspecs.extend(c.paths)
        if pathspecs:
            filtered = []
            for status, pth in pairs:
                rel = _path_relative_to_root(pth, ctx.root)
                keep = False
                for ps in pathspecs:
                    ps_rel = _path_relative_to_root(ps, ctx.root) if (ps and not os.path.isabs(ps)) else ps.lstrip("./")
                    # normalise
                    ps_rel = ps_rel.strip("./") if ps_rel.startswith("./") else ps_rel
                    if rel == ps_rel or rel.startswith(ps_rel.rstrip("/") + "/") or ps_rel in ("", ".", "./"):
                        keep = True
                        break
                if keep:
                    filtered.append((status, pth))
            pairs = filtered
    if error is not None:
        return _refuse(
            f"cannot verify index — {error}",
            resolution=resolution,
            cls="unknown",
            adoption=adoption,
            code="git_index_unverifiable",
            detail=f"cwd: {intent.cwd or base}",
            hint="the index could not be verified for this command — re-run it in the project checkout (pass `workdir=<repo path>`)",
            relocate_tail=False,
        )

    # L6: the ``add``-under-``.agents/`` trigger is an EARLY FEEDBACK
    # signal — the guard's check runs at the ``git add``, not silently at
    # the commit.  The refusal says so, so the trigger is observable.
    trigger_note = (
        "early feedback (an add under .agents/ triggered this check): "
        if intent.add_under_agents
        else ""
    )

    # (8) The manifest-INDEPENDENT hard rule over the DELTA.
    for status, path in pairs:
        if status.startswith("D"):
            continue  # a deleted path is not a leak
        relative = _path_relative_to_root(path, ctx.root)
        if relative.split("/", 1)[0] == ".ephemeral":
            return _refuse(
                f"{trigger_note}an .ephemeral path is in the commit delta",
                resolution=resolution,
                path=path,
                cls="ephemeral",
                adoption=adoption,
                index_entry=True,
                code="git_ephemeral_path",
                hint=None,
                relocate_tail=True,
            )
        if relative.split("/", 1)[0] == ".agents":
            # F1 — the staged `.agents/` path is CLASSIFIED: an
            # ephemeral-class shape is refused with its class id.
            durability, class_id = _agents_classification(relative)
            if durability == "ephemeral":
                return _refuse(
                    f"{trigger_note}an ephemeral-class file under .agents/ is "
                    "in the commit delta",
                    resolution=resolution,
                    path=path,
                    cls=class_id,
                    adoption=adoption,
                    index_entry=True,
                    code="git_ephemeral_path",
                    hint=None,
                    relocate_tail=True,
                )

    # (9) The manifest fail-closed row — a manifest that cannot be read
    # leaves no vocabulary, so an anchored commit is refused.
    if not resolution.ok:
        for status, path in pairs:
            if status.startswith("D"):
                continue
            first = _path_relative_to_root(path, ctx.root).split("/", 1)[0]
            if first in (".agents", ".ephemeral"):
                return _refuse(
                    "the ephemeral manifest could not be read — "
                    f"cannot classify the commit delta ({resolution.error})",
                    resolution=resolution,
                    path=path,
                    cls="unknown",
                    adoption=adoption,
                    code="git_manifest_unresolvable",
                    hint="the ephemeral manifest could not be resolved in this checkout — run the command in a checkout whose root .gitignore carries the /.ephemeral/ line",
                    relocate_tail=False,
                )

    # X1 narrow sanity check: a delta that deletes EVERY tracked .agents/
    # path would empty the committed tree — refuse (a mass-deletion is
    # never an honest commit in this lane).
    _md_final = _mass_deletion_refusal(pairs)
    if _md_final is not None:
        return _md_final

    logger.info(
        "ephemeral commit-intent guard: allowing %s (repo=%s, manifest=%s)",
        intent.commit_verbs or "non-commit git",
        ctx.root,
        resolution.token,
    )
    return None


# ── aliases (kept for the historical import surface) ────────────────────────


def guard(*a, **k):
    return check(*a, **k)


def inspect(*a, **k):
    return check(*a, **k)
