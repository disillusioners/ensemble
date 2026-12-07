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
                                  => PROCEED (with a WARNING log line)

The guard is INERT outside a project checkout (a repo root carrying a
``.agents/`` or ``.ephemeral/`` directory) — M7(b): a fail-closed refuse
in repos without ``.agents/`` would break every other project's commits.
"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass

from daemon.services.ephemeral_default_manifest import DEFAULT_MANIFEST_VERSION
from daemon.services.ephemeral_manifest import (
    ManifestError,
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

#: Directory names that make a repository root a PROJECT checkout.
PROJECT_ROOT_MARKERS = (".agents", ".ephemeral")

#: The exact fix line the ``git pull`` refusal carries (M7(a)).
PULL_FIX_LINE = "git fetch origin latest && git merge --no-ff origin/latest"

__all__ = [
    "check",
    "guard",
    "inspect",
    "resolve_manifest",
    "mirror_for",
    "refusal_text",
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


def _parse_name_status(stdout: str) -> list[tuple[str, str]]:
    """Parse ``git diff --name-status`` output into ``(status, path)`` pairs."""
    pairs: list[tuple[str, str]] = []
    for line in (stdout or "").splitlines():
        parts = line.split()
        if not parts:
            continue
        status = parts[0]
        path = parts[-1]
        pairs.append((status, path))
    return pairs


# ── the effective repository (F2: redirection bypass) ───────────────────────


@dataclass(frozen=True)
class RepoContext:
    """Where the verification runs, and which repository it verifies."""

    root: str
    git_env: dict
    overrides: dict
    work_tree_redirected: bool = False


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

    work_tree_redirected = False
    if work_tree:
        work_tree_redirected = os.path.normpath(work_tree) != os.path.normpath(
            project_root or ""
        )

    return RepoContext(
        root=project_root,
        git_env=env,
        overrides=overrides,
        work_tree_redirected=work_tree_redirected,
    )


def _is_project_checkout(root: str | None) -> bool:
    """True when ``root`` carries a project ``.agents/`` or ``.ephemeral/``."""
    if not root:
        return False
    for marker in PROJECT_ROOT_MARKERS:
        if os.path.isdir(os.path.join(root, marker)):
            return True
    return False


# ── the delta ───────────────────────────────────────────────────────────────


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
        ["git", "diff", "--cached", "--name-status", "--", *DELTA_PATHSPECS],
        root,
        env,
    )
    if not res.ok:
        return pairs, f"index leg failed ({res.error or res.stderr.strip()[:200]})"
    pairs.extend(_parse_name_status(res.stdout))

    # Leg 2 — the UNTRACKED delta.
    res = _run_git(
        ["git", "ls-files", "-o", "--exclude-standard", "--", *DELTA_PATHSPECS],
        root,
        env,
    )
    if not res.ok:
        return pairs, f"untracked leg failed ({res.error or res.stderr.strip()[:200]})"
    for line in (res.stdout or "").splitlines():
        if line.strip():
            pairs.append(("A", line.strip()))

    # Leg 3 — the WORKTREE delta, only when the commit sweeps it (-a).
    if any(call.commit_all for call in intent.calls):
        res = _run_git(
            ["git", "diff", "--name-status", "--", *DELTA_PATHSPECS],
            root,
            env,
        )
        if not res.ok:
            return pairs, (
                f"worktree leg failed ({res.error or res.stderr.strip()[:200]})"
            )
        pairs.extend(_parse_name_status(res.stdout))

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
                "git", "diff", "--name-status", f"HEAD...{operand}",
                "--", *DELTA_PATHSPECS,
            ],
            root,
            env,
        )
        if not res.ok:
            return pairs, (
                f"merge-range leg failed ({res.error or res.stderr.strip()[:200]})"
            )
        pairs.extend(_parse_name_status(res.stdout))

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


def _fix_for(path: str, mirror: str) -> str:
    if path.replace("\\", "/").startswith(".ephemeral"):
        return (
            f"unstage it from the index only (git rm --cached -- {path}); "
            "the file stays in the .ephemeral/ mirror"
        )
    return f"mkdir -p {mirror} && mv {path} {mirror}"


def refusal_text(
    reason: str,
    *,
    path: str | None = None,
    cls: str | None = None,
    token: str | None = None,
    mirror: str | None = None,
    fix: str | None = None,
) -> str:
    """Build the refusal string.

    It names the offending PATH, the CLASS, the MANIFEST token, the MIRROR
    destination and the FIX — and it never echoes file content.  The tail
    carries the "relocate with mv, do NOT rm/discard" clause verbatim
    (design §2.3.2): the giter's Close Gate says "discard your own
    scratch", and without this line evidence gets destroyed.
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
    parts.append("relocate with mv, do NOT rm/discard.")
    return " — ".join(parts)


def _refuse(
    reason: str,
    *,
    resolution: ManifestResolution,
    path: str | None = None,
    cls: str | None = None,
    fix: str | None = None,
) -> str:
    mirror = mirror_for(path) if path else None
    return refusal_text(
        reason,
        path=path,
        cls=cls,
        token=resolution.token,
        mirror=mirror,
        fix=fix if fix is not None else (_fix_for(path, mirror) if path else None),
    )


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

    # Hole 13 — the tool-call env overlay may not redirect the repository.
    if intent.env_redirect:
        return refusal_text(
            "the tool-call env overlay redirects the repository "
            "(GIT_DIR / GIT_WORK_TREE / GIT_INDEX_FILE are refused)",
            cls="unknown",
        )

    # The inert allowlist pays NOTHING (no index check, no timing cost).
    if intent.inert_only:
        return None

    base = workdir or cwd or os.getcwd()
    ctx = _effective_repo(intent, str(base))
    if not _is_project_checkout(ctx.root):
        # M7(b) — INERT outside a project checkout.
        return None

    try:
        resolution = resolve_manifest(ctx.root)
    except Exception as exc:  # a classifier crash fails CLOSED, outright
        return refusal_text(
            "cannot verify index — the ephemeral manifest could not be "
            f"resolved ({type(exc).__name__}: {exc})",
            cls="unknown",
        )

    # (1) Force-adding an .ephemeral literal — the leak vector itself.
    if intent.force_add_ephemeral and intent.ephemeral_paths:
        path = intent.ephemeral_paths[0]
        return _refuse(
            "force-adding an .ephemeral path would stage the ephemeral mirror",
            resolution=resolution,
            path=path,
            cls="ephemeral",
        )

    # (2) The manifest-INDEPENDENT hard rule: a path whose FIRST segment
    # is .ephemeral never reaches a commit.
    if intent.ephemeral_paths:
        path = intent.ephemeral_paths[0]
        return _refuse(
            "an .ephemeral path is in the command's pathspec",
            resolution=resolution,
            path=path,
            cls="ephemeral",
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
        )

    # (4) The settled-index rule — a commit intent paired in the SAME
    # command with an index-mutating verb.  Stage in a separate call.
    if intent.commit_verbs and intent.index_mutating:
        return _refuse(
            "commit intent paired with an index-mutating verb — "
            "stage in a separate call",
            resolution=resolution,
            cls="unknown",
        )

    # (5) `git pull` — a fetch+merge with an unknowable pre-state (M7(a)).
    if intent.is_pull:
        return _refuse(
            "git pull is refused in a project checkout",
            resolution=resolution,
            cls="unknown",
            fix=PULL_FIX_LINE,
        )

    # (6) Plumbing verbs are refused outright (hole 21).
    if intent.plumbing:
        return _refuse(
            "git fast-import / git commit-tree are refused outright",
            resolution=resolution,
            cls="unknown",
        )

    # (7) The delta check — the index / untracked / worktree / range legs.
    pairs, error = _collect_delta(ctx, intent)
    if error is not None:
        return _refuse(
            f"cannot verify index — {error}",
            resolution=resolution,
            cls="unknown",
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
        if path.replace("\\", "/").split("/", 1)[0] == ".ephemeral":
            return _refuse(
                f"{trigger_note}an .ephemeral path is in the commit delta",
                resolution=resolution,
                path=path,
                cls="ephemeral",
            )

    # (9) The manifest fail-closed row — a manifest that cannot be read
    # leaves no vocabulary, so an anchored commit is refused.
    if not resolution.ok:
        for status, path in pairs:
            if status.startswith("D"):
                continue
            first = path.replace("\\", "/").split("/", 1)[0]
            if first in (".agents", ".ephemeral"):
                return _refuse(
                    "the ephemeral manifest could not be read — "
                    f"cannot classify the commit delta ({resolution.error})",
                    resolution=resolution,
                    path=path,
                    cls="unknown",
                )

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
