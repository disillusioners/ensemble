"""File system tools for reading, writing, and listing files and directories.

This module is intentionally a single file: six ``@tool`` registrations
(``list_directory``, ``read_file``, ``glob_files``, ``write_file``,
``grep_files``, ``edit_file``), the bounded-walk subsystem
(``_bounded_walk`` / ``WalkReport`` / ``_file_matches_pattern`` /
``_walk_truncation_notice``) shared by ``glob_files`` and ``grep_files``,
and the WorkspaceGuard resolution shims
(``_resolve_within_workdir`` / ``_resolve_search_root`` / family) all
live here on one ``register_tool_category("filesystem")`` surface. Keeping
them together gives a single authorization surface (one category, one
allowlist) and a single shared resolution/walk machinery — splitting them
would either duplicate the workdir-aware path resolution or force a
second category and a second allowlist seam, both of which have bitten
this codebase before.
"""

import contextvars
import hashlib
import json
import logging
import os
import re
import stat
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePath

from daemon.services.workspace_guard import WorkspaceGuard
from ._schema_registry import tool
from ._tool_registry import register_tool_category
from ._truncate import truncate_output
from .prompt_artifacts import check_write as _check_prompt_artifact_write
from ._edit_engine import (
    DECLARED_OPERATIONS,
    FILE_NOT_FOUND,
    INVALID_PARAMS,
    INVALID_PATH,
    IO_ERROR,
    NOT_A_FILE,
    REFUSED,
    STALE_CONTENT,
    VERIFICATION_FAILED,
    EditEngineError,
    error_payload,
    FileRecord,
    OPERATION_APPLY_PATCH,
    OPERATION_DELETE,
    OPERATION_INSERT,
    OPERATION_REPLACE,
    OPERATION_REPLACE_LINES,
    run_apply_patch,
    run_delete,
    run_insert,
    run_replace,
    run_replace_lines,
    success_payload,
    validate_operation_params,
    validate_insert_shape,
    verify_plus_lines,
)

# F9 (read-surface honesty / scoped-refusal logging). The daemon journal
# carries INFO from this module (daemon/logging_setup.py installs the stderr
# handler; the systemd unit routes stderr to the journal). Before F9 this
# module had NO logger at all — a scoped refusal lived only inside the tool
# result, so no operator could count or audit it.
logger = logging.getLogger(__name__)

#: Stable, greppable token + structured event for scoped read refusals.
#: Both the message text and ``extra={"event": ...}`` are pinned so an
#: operator can count them with ONE grep of the unit journal.
READ_SCOPE_REFUSAL_TOKEN = "READ_SCOPE_REFUSAL"
READ_SCOPE_REFUSAL_EVENT = "read_scope_refusal"
#: Same for the silent candidate drop (denied basenames / symlinks).
READ_SCOPE_DROP_TOKEN = "READ_SCOPE_CANDIDATE_DROP"
READ_SCOPE_DROP_EVENT = "read_scope_candidate_drop"
#: Git object-id shape, single-sourced (L20): the read-surface resolver
#: and the raw-HEAD probe must accept exactly the same spellings.
_GIT_SHA_RE = re.compile(r"[0-9a-fA-F]{7,40}\Z")
#: Short-HEAD renderer width (L21); the rendered text still says 12-char.
_SHORT_SHA_LEN = 12

#: Journal level for the scoped-refusal + candidate-drop lines.
#:
#: WHY WARNING, not INFO (MEASURED 2026-11-26 on the live install,
#: v0.31.59, systemd unit ensemble-main.service): the live effective
#: thresholds are root=INFO, `daemon`=INFO, journal handler=INFO, file
#: handler=INFO — INFO sits EXACTLY ON THE FLOOR. If LOG_LEVEL_DAEMON or
#: LOG_LEVEL is ever set to `warning`, INFO is erased from BOTH sinks and
#: the failure this fix repairs (a refusal nobody can count) silently
#: reappears. WARNING is the house refusal convention AND survives that
#: tightening — strictly better on evidence, not merely on convention.
SCOPE_REFUSAL_LOG_LEVEL: int = logging.WARNING
#: Marker for the always-present read-surface disclosure block. Deliberately
#: DISTINCT from "⚠ Search incomplete" (that banner means a cap FIRED).
#: Each block line starts with "---" so existing result-line parsers that
#: skip pagination/hint lines keep counting only real match rows.
READ_SURFACE_MARKER = "[read surface]"

# ---------------------------------------------------------------------------
# Walk-tool guardrail constants (2026-09-23 memory-leak incident fix)
# ---------------------------------------------------------------------------
#
# These constants bound the traversal done by glob_files and grep_files.
# Before this fix both tools materialized the entire match set in memory
# with no cap, depth limit, or timeout. A bare absolute search root (e.g.
# /Users/...) widened by an explorer that hadn't found its target pushed
# the daemon past 16 GB RAM in ~3.5 minutes and it was SIGKILLed. The
# bounded walker (_bounded_walk) is the shared enforcement point: glob_files
# and grep_files both go through it.
#
# Module-level constants make these monkey-patchable from the unit tests
# (small timeouts, tiny counts) without rewriting the walker.
#
# Exclusions deliberately OVERLAP with the hidden-dir rule (e.g. .venv and
# .git both start with "."): the explicit list documents intent and covers
# non-hidden noise dirs (node_modules, Library, dist, build, target). Keep
# the two rules so future contributors understand which dirs are pruned
# for what reason. WorkspaceGuard.IGNORE_PATTERNS is a SEPARATE list with
# a SEPARATE purpose (HTTP workspace endpoints) — do not conflate.
WALK_EXCLUDED_DIRS: frozenset[str] = frozenset({
    "node_modules",  # JS deps — typically the largest dir in any JS project
    ".venv", "venv",  # Python virtualenvs
    ".git",  # Git internals (objects, refs, hooks)
    "__pycache__",  # Python bytecode cache
    "Library",  # macOS user Library dir (mitigates ~/ as a search root)
    ".cache",  # Generic cache dirs (pip, npm, etc.)
    ".next",  # Next.js build cache
    "dist",  # JS / Python build output
    "build",  # Various build outputs (setuptools, cmake, …)
    "target",  # Rust / Java build output
})
# Hidden-dir allowlist — dirs that start with "." but are intentionally NOT
# pruned by the hidden-dir rule. ``.agents/`` is this repo's core collaboration
# infra (plans/conventions/memories live there); pruning it silently would
# make grep/glob miss the very files agents most often look for — W-B review
# patch. Add to this set with care; the default is to KEEP hidden dirs hidden.
WALK_ALLOWED_HIDDEN_DIRS: frozenset[str] = frozenset({
    ".agents",
})
# Phase 2 T2.4 (design.md §2.6.3): `.ephemeral` is traversable CONTEXTUALLY,
# not flat — only as the SIBLING of a `.agents` directory (see the
# `_bounded_walk` pruning rule).  Exact-name matching: `.ephemeral-x` /
# `.ephemerals` stay pruned by the hidden-dir rule.
WALK_EPHEMERAL_DIR: str = ".ephemeral"
# The mirror's OWN walk sub-budget (files + bytes) — the committed tree is
# never starved of the 10,000-candidate cap by the mirror's share.  Walk
# bounds themselves are UNCHANGED (depth 10, 10,000 files, 1.5 MB/file,
# 20 s, 10,000 matches).
WALK_EPHEMERAL_MAX_FILES: int = 2_000  # the mirror's file share of the walk
WALK_EPHEMERAL_MAX_BYTES: int = 50_000_000  # the mirror's byte share (~50 MB)
WALK_MAX_DEPTH: int = 10  # visit dirs at depths 0..N, scan files at depths 0..N
WALK_MAX_FILE_COUNT: int = 10_000  # bound the materialized candidate list
WALK_MAX_FILE_SIZE_BYTES: int = 1_500_000  # ~1.5 MB — grep_files per-file read cap
WALK_TIMEOUT_SECONDS: float = 20.0  # per-call wall-clock cap (monotonic check)
WALK_MAX_MATCHES_PER_CALL: int = 10_000  # grep_files inner match-accumulation cap

# Tool-output character cap — NOT a walk-traversal guardrail. Bounds the
# joined content string that ``list_directory`` / ``read_file`` /
# ``glob_files`` / ``grep_files`` hand back before pagination kicks in.
# Distinct from WALK_* above: those bound TRAVERSAL (depth, count, file
# size, time); this bounds RESULT SIZE. Pinning the value in one place
# keeps the 5 call sites in lockstep — divergence here is a regression
# hazard the test suite pins via truncation-notice verbatim checks.
_MAX_OUTPUT_CHARS: int = 6000

CATEGORY_NAME = "File Operations"
CATEGORY_DOC = """\
Read, write, edit, and search files and directories.

**Rules**:
- **Scoped agents** (an agent that declares a bounded `read_scope`, e.g. the
  skill-keeper's `"project"`): the four READ tools (`read_file`, `list_directory`,
  `glob_files`, `grep_files`) accept **relative paths only**. The base is the
  **daemon-resolved trusted workdir** — the instance's project directory, bound by
  the tool factory — and the `workdir` argument is **not accepted** for a scoped
  agent (it is refused; an agent-supplied base could move its own boundary). An
  ABSOLUTE path is refused, a relative path that escapes the anchor is refused,
  and the `.env` family is refused at any depth (never readable, never listed,
  never matched by a search) — this is the credential-hazard class the scope
  exists to deny.
- **Undeclared agents** (the default — every other agent): the legacy semantics
  below are unchanged. `workdir` is required when `path` is relative. If `path` is
  absolute (e.g. `/abs/path` on Unix or `C:\\path\\to\\file` on Windows), `workdir` is
  REQUIRED for the WALK tools (`glob_files`, `grep_files`) — they walk unbounded
  trees and need an explicit scope. For the file tools (`read_file`, `write_file`,
  `edit_file`) and `list_directory`, `workdir` may be omitted for absolute paths
  and the path is used as-is.
- When `path` is relative, it is resolved against `workdir` and must stay within it.
- WALK tools (`glob_files`, `grep_files`) further require the resolved root to be within
  the workdir OR an allowed temp dir. Absolute roots outside the workdir (e.g. bare
  `/Users/...`) are REFUSED — narrow the root to a directory inside the workdir.
- Both walk tools apply traversal guardrails: excluded dirs (node_modules, .venv,
  .git, __pycache__, Library, .cache, .next, dist, build, target, and any hidden
  dir), depth cap (10 levels), file-count cap (10,000), per-file size cap
  (1.5 MB; grep_files only), and a 20-second wall-clock timeout. When a cap
  fires the result carries a loud "Search incomplete" notice pointing the
  caller to narrow the root or raise pattern specificity.

Example read_file (relative path):
```json
{
  "path": ".agents/shared/planning/<feature>/plan-overview.md",
  "workdir": "/path_to/current/working/project/directory"
}
```

Example read_file (absolute path, workdir not required):
```json
{
  "path": "/tmp/shared/plan-overview.md"
}
```

Example glob_files (absolute path, workdir REQUIRED for walk tools):
```json
{
  "pattern": "**/*.py",
  "path": "/abs/path/to/searchroot",
  "workdir": "/path_to/current/working/project/directory"
}
```

# Backward-compatible wrappers around WorkspaceGuard.
#
# The canonical implementation lives in ``daemon.services.workspace_guard``. These
# thin wrappers preserve the original signatures/error messages so existing
# @tool-decorated functions below and the test suite (``tests/unit/test_filesystem_*``)
# continue to work unchanged.
#
# Walk-tool boundary: ``_resolve_search_root`` (used ONLY by glob_files /
# grep_files) closes the absolute-path bypass that ``_resolve_within_workdir``
# intentionally keeps open for read/write/edit/list_directory. The 2026-09-23
# incident showed that an agent passing a bare ``/Users/...`` as a search
# root caused a 16 GB RAM walk — walk tools now require workdir whenever an
# absolute root is supplied.
"""


def _is_absolute_path(path: str) -> bool:
    """Return True if *path* is absolute on the current OS or matches a Windows
    absolute pattern (drive letter or UNC). Cross-platform safe: a Windows-style
    absolute path is still recognized as absolute when the daemon runs on Unix,
    so agents on either OS get consistent behavior.
    """
    return WorkspaceGuard._is_absolute_path(path)


def _resolve_target_path(
    path: str,
    workdir: str | None,
) -> tuple[Path | None, Path | None, str | None]:
    """Resolve *path* against *workdir* (relative) or use it as-is (absolute).

    Returns:
        (target_path, base_path, error). ``base_path`` is the workdir Path when
        *path* is relative, and ``None`` when *path* is absolute (no boundary check
        is applied). On error, target_path and base_path are None.
    """
    if _is_absolute_path(path):
        try:
            return Path(path).expanduser(), None, None
        except (OSError, RuntimeError) as e:
            return None, None, f"ERROR: Invalid absolute path: {e}"

    if not workdir or not workdir.strip():
        return (
            None,
            None,
            "ERROR: workdir is required for relative paths. Agents must always "
            "specify workdir explicitly — typically the project directory. "
            "Absolute paths do not need workdir.",
        )

    try:
        guard = WorkspaceGuard(workdir)
    except ValueError:
        return None, None, (
            f"ERROR: Working directory does not exist: {workdir} "
            "— check the workdir path. Was it typed correctly?"
        )

    return guard._resolve_target(path)


# ---------------------------------------------------------------------------
# B3 — the per-agent READ SCOPE (Phase-1 plan §6 B3, DS-15)
# ---------------------------------------------------------------------------
#
# Opt-in, default-OFF. An agent that does NOT declare a ``read_scope``
# in its ``meta.json`` keeps TODAY's behavior byte-for-byte — the
# fleet-wide default stays deferred (D8 res.9). The only declared
# scope in Phase 1 is ``"project"`` (skill-keeper).
#
# WHY the identity and not the scope value: the ambient binding carries
# the CALLING AGENT'S IDENTITY (bound by the scope-aware wrapper in
# ``daemon/tools/instance.py``, row 17b). The declared scope is then
# READABLE at the enforcement site. The agent can never widen its own
# scope — the binding is made by the factory, not by tool arguments.

#: The ambient calling agent identity for the CURRENT tool call.
_CURRENT_CALLER_AGENT_ID: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("ensemble_caller_agent_id", default=None)
)

#: The TRUSTED, daemon-resolved workdir for the CURRENT tool call.
#:
#: WHY a SEPARATE binding (Phase-1 fix round 1, D1): the scope's base
#: must NOT come from the tool-call ARGUMENTS. ``workdir`` is a
#: FIRST-CLASS agent-supplied argument (``read_file``'s schema carries
#: it), so anchoring the refusal to it let the agent move its own
#: boundary — the reviewed bypass drove
#: ``read_file("/etc/passwd", workdir="/")`` and GOT the file back.
#:
#: The anchor is bound by the tool FACTORY (``daemon/tools/instance.py``)
#: from the instance's project ``main_directory`` — the SAME directory
#: the read tool would default to. It travels beside the caller
#: identity, and both are set/reset around EVERY tool call.
_CURRENT_TRUSTED_WORKDIR: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("ensemble_trusted_workdir", default=None)
)

#: The TOOL NAME for the current call, bound by ``_make_read_scope_aware``
#: (daemon/tools/instance.py) alongside the caller identity and trusted
#: workdir. The filesystem resolver knows the agent id and the refusal
#: reason but NOT which of the four read tools was called — without this
#: binding the journal line could not name the tool. ``None`` outside the
#: factory (direct unit calls) renders as ``"unknown"``.
_CURRENT_READ_TOOL_NAME: contextvars.ContextVar[str | None] = (
    contextvars.ContextVar("ensemble_current_read_tool", default=None)
)

#: The only scope value Phase 1 defines. A DECLARED scope (any value)
#: means "bounded" — the declaration is the opt-in, the value names the
#: boundary in the refusal message.
READ_SCOPE_PROJECT = "project"

#: agent_id → ``(scope, meta_path, st_mtime_ns, st_size, st_ctime_ns)``.
#:
#: The META IDENTITY is part of the key (code-review council F-5). This
#: cache is process-global and was NEVER invalidated, so a stale ``None``
#: silently **UNBOUND** a scoped agent — the fence failed **OPEN** until
#: a daemon restart. The failure direction is what matters: an agent
#: whose scope had JUST been declared still read unbounded.
#:
#: Keying on the meta.json's identity (``path`` + ``st_mtime_ns`` +
#: ``st_size`` + ``st_ctime_ns``) makes the stat() the invalidation
#: trigger: any scope edit changes the identity, the entry no longer
#: matches, and the declaration is re-read on the NEXT call — no
#: restart, no invalidation hook, no manual cache clearing. One cheap
#: ``stat()`` per lookup, far cheaper than the JSON re-read it replaces.
#:
#: **RESIDUAL (disclosed, D-N15).** An edit that preserves the byte
#: length AND lands inside the filesystem's timestamp tick can still be
#: served stale. ``st_ctime_ns`` closes the ``utime``-restore case (a
#: restored mtime cannot restore ctime) and tightens the same-tick
#: window, but it does NOT eliminate it: every REAL scope
#: declaration/removal changes the length, so the practical fail-OPEN
#: direction is closed. The claim is deliberately NOT stronger than that.
_READ_SCOPE_CACHE: dict[str, tuple[str | None, str, int, int, int]] = {}


def set_caller_agent_id(agent_id: str | None):
    """Bind the calling agent's identity for the current tool call.

    Returns a token to hand back to :func:`reset_caller_agent_id`.
    """
    return _CURRENT_CALLER_AGENT_ID.set(agent_id or None)


def reset_caller_agent_id(token) -> None:
    """Restore the previous caller identity binding."""
    _CURRENT_CALLER_AGENT_ID.reset(token)


def current_caller_agent_id() -> str | None:
    """Return the calling agent's identity for the current tool call."""
    return _CURRENT_CALLER_AGENT_ID.get()


def set_trusted_workdir(workdir: str | None):
    """Bind the TRUSTED, daemon-resolved workdir for the current tool call.

    Returns a token to hand back to :func:`reset_trusted_workdir`.
    """
    return _CURRENT_TRUSTED_WORKDIR.set(workdir or None)


def reset_trusted_workdir(token) -> None:
    """Restore the previous trusted-workdir binding."""
    _CURRENT_TRUSTED_WORKDIR.reset(token)


def current_trusted_workdir() -> str | None:
    """Return the TRUSTED, daemon-resolved workdir for the current tool call.

    ``None`` means the daemon could not resolve an anchor — a scoped
    agent then has NO legal read base and every read is refused.
    """
    return _CURRENT_TRUSTED_WORKDIR.get()


def set_current_read_tool_name(name: str | None):
    """Bind the read TOOL NAME for the current call; return a reset token."""
    return _CURRENT_READ_TOOL_NAME.set(name or None)


def reset_current_read_tool_name(token) -> None:
    """Restore the previous tool-name binding."""
    _CURRENT_READ_TOOL_NAME.reset(token)


def current_read_tool_name() -> str:
    """Return the bound tool name, or ``"unknown"`` for direct calls."""
    return _CURRENT_READ_TOOL_NAME.get() or "unknown"


def declared_read_scope(agent_id: str | None) -> str | None:
    """Return the agent's declared read scope, or ``None`` when undeclared.

    The declaration lives in ``agents/<name>/meta.json`` as
    ``"read_scope"`` (top level) or ``tools.read_scope``. Absent ⇒
    ``None`` ⇒ unbounded ⇒ today's behavior.

    The declaration is cached per agent, but the cache entry carries the
    meta.json's IDENTITY (``path`` + ``st_mtime_ns`` + ``st_size``), so a
    scope edit invalidates it on the next call (council F-5 — the fence
    must never fail OPEN on a stale entry).
    """
    if not agent_id:
        return None
    cached = _READ_SCOPE_CACHE.get(agent_id)
    if cached is not None:
        scope, path, mtime_ns, size, ctime_ns = cached
        if _meta_identity_matches(path, mtime_ns, size, ctime_ns):
            return scope
    scope, path, mtime_ns, size, ctime_ns = _load_declared_read_scope(agent_id)
    if path:
        _READ_SCOPE_CACHE[agent_id] = (scope, path, mtime_ns, size, ctime_ns)
    else:
        # No meta.json at all — nothing stable to key on, so nothing is
        # cached (an agent whose meta.json appears later must be seen).
        _READ_SCOPE_CACHE.pop(agent_id, None)
    return scope


def _meta_identity_matches(
    path: str,
    mtime_ns: int,
    size: int,
    ctime_ns: int,
) -> bool:
    """True when the meta.json at *path* is still the one we cached.

    One ``stat()`` — the invalidation trigger for the scope cache. A
    missing file NEVER matches (the declaration must be re-read).

    ``st_ctime_ns`` is compared too (D-N15): ctime cannot be restored
    by ``utime``, so a hostile mtime-restore cannot pin a stale entry.
    """
    if not path:
        return False
    try:
        st = os.stat(path)
    except OSError:
        return False
    return (
        st.st_mtime_ns == mtime_ns
        and st.st_size == size
        and st.st_ctime_ns == ctime_ns
    )


def _load_declared_read_scope(
    agent_id: str,
) -> tuple[str | None, str, int, int, int]:
    """Read the agent's declared scope AND the meta.json's identity.

    Returns ``(scope, meta_path, st_mtime_ns, st_size, st_ctime_ns)``.
    ``meta_path`` is ``""`` when no meta.json was found (nothing to key
    the cache on).
    """
    from .prompt_artifacts import get_agents_roots

    for root in get_agents_roots():
        meta_path = root / agent_id / "meta.json"
        try:
            if not meta_path.is_file():
                continue
            st = meta_path.stat()
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            return None, str(meta_path), st.st_mtime_ns, st.st_size, st.st_ctime_ns
        scope = raw.get("read_scope")
        if scope is None:
            tools_cfg = raw.get("tools")
            if isinstance(tools_cfg, dict):
                scope = tools_cfg.get("read_scope")
        if isinstance(scope, str) and scope.strip():
            return (
                scope.strip().lower(),
                str(meta_path),
                st.st_mtime_ns,
                st.st_size,
                st.st_ctime_ns,
            )
        return None, str(meta_path), st.st_mtime_ns, st.st_size, st.st_ctime_ns
    return None, "", -1, -1, -1


#: Basenames a SCOPED agent may NEVER read, at ANY depth under the anchor
#: (iteration 2 — D-N2). The `.env` FAMILY is matched as a prefix
#: (``.env``, ``.env.local``, ``.env.production``, …).
#:
#: WHY this exists even though the primary fence is relative-only + the
#: trusted anchor: the anchor IS the project repo, so "relative only"
#: permits exactly the file the scope exists to deny — ``read_file(".env")``
#: RETURNED the live credential block (619 chars) in the re-adjudication.
#: DS-15 names this class explicitly ("the repo ``.env``, ``~/.ssh/*``,
#: ``/proc/self/environ``"); the latter two are outside the anchor and were
#: already refused, ``.env`` was not. This is the NAMED EXCEPTION for the
#: exact hazard class the commission enumerates — NOT a broad denylist.
_SCOPE_DENIED_BASENAMES: frozenset[str] = frozenset({".env"})


def _is_scope_denied_basename(name: str | None) -> bool:
    """True when *name* is a credential-hazard basename (see the constant).

    ``.env`` and the whole ``.env.*`` family are denied. The match is on
    the BASENAME only, so the rule applies at ANY depth under the anchor
    (``.env``, ``frontend/.env``, ``deploy/.env.production``).
    """
    if not name:
        return False
    lowered = str(name).strip().lower()
    for denied in _SCOPE_DENIED_BASENAMES:
        if lowered == denied or lowered.startswith(f"{denied}."):
            return True
    return False


def _trusted_scope_anchor() -> Path | None:
    """Return the TRUSTED read anchor for a scoped agent, or ``None``.

    The anchor is the daemon-resolved project workdir, bound by the
    tool FACTORY. It is NEVER derived from the tool-call's ``workdir``
    ARGUMENT — that argument is agent-supplied and would let the agent
    choose its own boundary (the reviewed D1 bypass: ``workdir="/"``
    turned ``read_file("/etc/passwd")`` into a success).
    """
    trusted = current_trusted_workdir()
    if not trusted or not str(trusted).strip():
        return None
    try:
        return Path(trusted).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def _log_scope_refusal(reason: str) -> tuple[None, str]:
    """Log ONE scoped refusal at WARNING and return the refusal tuple.

    Single choke point for all five authored refusal strings in
    :func:`_resolve_within_scope` — a refused call emits exactly one
    journal line, never one per check. Content is NEVER logged: only the
    agent id, tool name, and the full authored refusal sentence passed
    as ``reason`` (not a short token — the text is the tool's own
    error message, already free of file content).
    """
    logger.log(
        SCOPE_REFUSAL_LOG_LEVEL,
        "read scope refused: %s agent=%s tool=%s reason=%s",
        READ_SCOPE_REFUSAL_TOKEN,
        current_caller_agent_id() or "unknown",
        current_read_tool_name(),
        reason,
        extra={"event": READ_SCOPE_REFUSAL_EVENT},
    )
    return None, reason


def _git_commit_of_tree(anchor: Path | None) -> str:
    """Short HEAD commit of *anchor*, read from ``.git`` metadata ONLY.

    F9 read-surface honesty: a scoped agent must be able to SEE that its
    anchor is a stale detached checkout. Every pre-existing commit probe
    in the repo shells out to ``git`` (snapshot_tools.py:383,
    upgrade_tools.py:4734, doc_commit_service.py:459, git_diff_service.py:31)
    — none is a reusable read-only helper, and the tool layer must not
    spawn processes. This resolver only OPENS and READS files under
    ``.git``: no subprocess, no shell, no execution of repo content.

    Shapes handled: a real ``.git`` DIRECTORY; a worktree ``.git`` FILE
    containing ``gitdir: <path>`` (relative paths are relative to the
    anchor); an anchor that IS a git dir; HEAD as a raw sha or a
    ``ref: refs/...`` resolved from loose refs then ``packed-refs``
    (including a linked worktree's ``commondir``).

    Returns a short, greppable string. The commit is NEVER silently
    omitted — every path emits a ``commit: …`` clause. The UNKNOWN
    REASON is differentiated so that it stays factually TRUE about the
    anchor (an "UNKNOWN (not a git checkout)" reason is only ever used
    when the anchor really carries no ``.git`` marker):

    * ``UNKNOWN (no trusted anchor)``        — no anchor was supplied.
    * ``UNKNOWN (anchor path unresolvable)`` — the anchor path itself
      could not be resolved (OSError/RuntimeError/ValueError).
    * ``UNKNOWN (git metadata unreadable)``  — a ``.git`` marker EXISTS
      but its metadata could not be opened: the probe raised (e.g.
      permission denied), or a worktree ``gitdir:`` link points at a
      missing / non-directory target.
    * ``UNKNOWN (not a git checkout)``       — the anchor carries NO
      ``.git`` marker at all: genuinely not a checkout.
    * ``UNKNOWN (HEAD unreadable)``          — the git dir was found but
      its HEAD file could not be read.
    * ``UNKNOWN (no commit resolved)``       — HEAD was read but no
      commit could be resolved (unborn HEAD from a fresh ``git init``,
      a loose ref holding garbage, a missing ref / no refs at all).
    """
    if anchor is None:
        return "UNKNOWN (no trusted anchor)"
    try:
        anchor = Path(anchor).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return "UNKNOWN (anchor path unresolvable)"

    git_path = anchor / ".git"
    git_dir: Path | None = None
    # A ``.git`` marker EXISTS ⇒ the anchor LOOKS like a checkout, so a
    # failure to open its metadata must NOT be reported as "not a checkout".
    git_marker = False
    try:
        if git_path.is_dir():
            git_dir = git_path
            git_marker = True
        elif git_path.is_file():
            git_marker = True
            raw = git_path.read_text(encoding="utf-8", errors="replace").strip()
            if raw.startswith("gitdir:"):
                pointed = Path(raw[len("gitdir:"):].strip()).expanduser()
                if not pointed.is_absolute():
                    pointed = anchor / pointed
                git_dir = pointed.resolve()
        elif (anchor / "HEAD").is_file() and (anchor / "objects").is_dir():
            # Defensive: the anchor itself is a git dir (bare-ish shape).
            git_dir = anchor
            git_marker = True
    except (OSError, RuntimeError, ValueError):
        return "UNKNOWN (git metadata unreadable)"

    # NOTE: this check is deliberately NOT wrapped in the metadata probe's
    # try — ``_read_surface_context`` is the fail-safe boundary for any
    # exception raised here (EACCES from Path.is_dir() propagates).
    if git_dir is None or not git_dir.is_dir():
        if git_marker:
            # A ``.git`` marker is present but its metadata is unreadable
            # (e.g. a worktree ``.git`` file pointing at a missing gitdir).
            return "UNKNOWN (git metadata unreadable)"
        return "UNKNOWN (not a git checkout)"

    try:
        head = (git_dir / "HEAD").read_text(
            encoding="utf-8", errors="replace"
        ).strip()
    except OSError:
        return "UNKNOWN (HEAD unreadable)"

    sha: str | None = None
    if head.startswith("ref: "):
        sha = _resolve_git_ref(git_dir, head[len("ref: "):].strip())
    elif _GIT_SHA_RE.fullmatch(head):
        sha = head
    if not sha:
        return "UNKNOWN (no commit resolved)"
    return f"{sha[:_SHORT_SHA_LEN]} (12-char short HEAD sha)"


def _resolve_git_ref(git_dir: Path, ref: str) -> str | None:
    """Resolve *ref* under *git_dir* from loose refs, then packed-refs.

    A linked worktree keeps its refs in the shared ``commondir``, so that
    directory is checked too. Ref names are validated before use — no
    traversal, no absolute paths, no execution.

    NON-GOALS (stated honestly; L14 / L6-docstring / tidier deferred #6):

    * A SHA-256 (64-hex) object-format repository is NOT supported —
      only the 7..40-hex SHA-1 spelling is recognised. A 64-hex ref
      value is treated as unresolvable (``UNKNOWN (no commit
      resolved)``), never guessed at.
    * A SYMBOLIC-REF CHAIN is NOT followed. A loose ref whose content
      is ``ref: refs/...`` is not recursively resolved, and a
      symlinked ref file is read as a plain file (the target text is
      whatever the filesystem returns); only a literal hex object id
      in the loose ref or ``packed-refs`` resolves.
    """
    if not ref or Path(ref).is_absolute() or ".." in Path(ref).parts:
        return None

    common: Path | None = None
    try:
        raw_common = (git_dir / "commondir").read_text(
            encoding="utf-8", errors="replace"
        ).strip()
        if raw_common:
            candidate = Path(raw_common).expanduser()
            if not candidate.is_absolute():
                candidate = git_dir / candidate
            common = candidate.resolve()
    except (OSError, RuntimeError, ValueError):
        common = None

    for base in (git_dir, common):
        if base is None:
            continue
        try:
            text = (base / ref).read_text(encoding="utf-8", errors="replace").strip()
        except (OSError, ValueError):
            continue
        if _GIT_SHA_RE.fullmatch(text):
            return text

    for base in (git_dir, common):
        if base is None:
            continue
        try:
            packed = (base / "packed-refs").read_text(
                encoding="utf-8", errors="replace"
            )
        except (OSError, ValueError):
            continue
        for line in packed.splitlines():
            line = line.strip()
            if not line or line.startswith(("#", "^")):
                continue
            parts = line.split(None, 1)
            if (
                len(parts) == 2
                and parts[1].strip() == ref
                and _GIT_SHA_RE.fullmatch(parts[0])
            ):
                return parts[0]
    return None


def _read_surface_context(search_root: Path) -> str:
    """Always-present honesty footer for glob_files / grep_files results.

    States the RESOLVED SEARCH ROOT, the trusted ANCHOR when one governs
    the search, that anchor's own git COMMIT, and the walk LIMITS (so the
    cap is discoverable even when it did not fire). The distinct
    ``[read surface]`` marker is NOT the cap-fired "⚠ Search incomplete"
    banner. Each line begins with ``---`` so existing tests that count
    result rows while skipping hint lines keep working unchanged.

    The footer is BEST-EFFORT DISCLOSURE: it must never fail the search it
    describes. Any exception from anchor/commit/caps resolution is turned
    into ``commit: UNKNOWN (resolver error: <ExcName>)`` and the footer is
    still emitted. The success path is byte-identical to the pre-fail-safe
    footer.
    """
    anchor = None
    anchor_text = "none (undeclared read scope)"
    caps = "unavailable"
    try:
        anchor = _trusted_scope_anchor()
        subject = anchor or search_root
        commit = _git_commit_of_tree(subject)
        if anchor:
            anchor_text = str(anchor)
        g = globals()
        caps = (
            f"file-count={g['WALK_MAX_FILE_COUNT']:,}; "
            f"depth={g['WALK_MAX_DEPTH']}; "
            f"wall-clock={g['WALK_TIMEOUT_SECONDS']:g}s; "
            f"file-size={g['WALK_MAX_FILE_SIZE_BYTES'] / 1_048_576:.1f}MB; "
            f"matches={g['WALK_MAX_MATCHES_PER_CALL']:,}"
        )
    except Exception as exc:
        # A disclosure footer must never police the FS shape it describes.
        commit = f"UNKNOWN (resolver error: {type(exc).__name__})"
    return (
        f"\n--- {READ_SURFACE_MARKER} search root: {search_root} | "
        f"anchor: {anchor_text} | commit: {commit} | caps: {caps}"
    )


def _resolve_within_scope(
    path: str,
    scope: str,
) -> tuple[Path | None, str | None]:
    """Resolve a read path for an agent that DECLARES a read scope.

    The rules (iteration 2 — D1 / D-N1 / D-N2):

    * **ABSOLUTE path argument ⇒ REFUSED**, unconditionally. The
      acceptance list requires ``<repo>/.env`` to be refused even
      though the repo IS the anchor, so "inside the anchor" is not the
      rule — "relative only" is.
    * **RELATIVE path ⇒ resolved against the TRUSTED anchor** (the
      daemon-resolved project workdir), NEVER against the tool-call's
      ``workdir`` argument. A relative path that escapes the anchor is
      refused.
    * **A CREDENTIAL-HAZARD BASENAME ⇒ REFUSED at any depth under the
      anchor** (``.env`` / ``.env.*`` — see
      :data:`_SCOPE_DENIED_BASENAMES`). The anchor IS the project repo,
      so "relative-only" alone permits exactly the file the scope
      exists to deny.
    * **No anchor ⇒ every read is refused** (fail-closed).

    A DECLARED scope therefore means *relative-only reads, anchored at
    the daemon's own workdir, minus the named credential-hazard
    basenames* — the class DS-15 enumerates (the repo ``.env``,
    ``~/.ssh/*``, ``/proc/self/environ``, another agent's directory).

    Shared by the file tools AND the walk tools (``glob_files`` /
    ``grep_files``) so there is exactly ONE definition of what a scope
    permits.
    """
    anchor = _trusted_scope_anchor()
    if anchor is None:
        return _log_scope_refusal(
            f"ERROR: read scope {scope!r} has no trusted workdir anchor — the "
            "daemon could not resolve this instance's project directory. "
            "Reads are refused (the scope permits relative reads anchored "
            "at the trusted workdir only)."
        )
    if _is_absolute_path(path):
        return _log_scope_refusal(
            f"ERROR: read scope {scope!r} permits RELATIVE reads only, "
            f"anchored at {anchor}. The absolute path {path!r} is refused — "
            "read it as a relative path from the anchor."
        )
    try:
        guard = WorkspaceGuard(str(anchor))
    except ValueError:
        return _log_scope_refusal(
            f"ERROR: trusted workdir does not exist: {anchor} — the daemon "
            "could not resolve this instance's project directory."
        )
    target, err = guard.resolve(path)
    if err:
        return _log_scope_refusal(err)
    # STRICT containment — ``WorkspaceGuard.resolve`` ALSO allows any target
    # inside an allowed TEMP dir (the house's "trusted by design" allowance).
    # For a SCOPED agent that allowance is a hole: an anchor that itself
    # lives under a temp dir (a sandbox / test deploy) would let `../x`
    # climb out and land back inside temp and be accepted. A scope means the
    # anchor and nothing else.
    if target is not None and not WorkspaceGuard._normed_contains(anchor, target):
        return _log_scope_refusal(
            f"ERROR: read scope {scope!r} forbids reading outside the trusted "
            f"workdir ({anchor}); {target} is outside it."
        )
    if target is not None and _is_scope_denied_basename(target.name):
        return _log_scope_refusal(
            f"ERROR: read scope {scope!r} denies the credential-hazard "
            f"basename {target.name!r} — the `.env` family is refused at ANY "
            f"depth under the trusted workdir ({anchor})."
        )
    return target, None


def _scope_filter_candidates(
    files: list[Path],
    scope: str | None,
) -> list[Path]:
    """Drop credential-hazard basenames AND symlinks from a SCOPED agent's
    walk results.

    The walk tools (``glob_files`` / ``grep_files``) enumerate files rather
    than resolving ONE target, so :func:`_resolve_within_scope`'s basename
    rule cannot reach them. Without this filter a scoped agent could still
    ``glob`` the ``.env`` file's NAME or ``grep`` its CONTENT from inside
    its own anchor — the exact hazard the rule exists to deny.

    **SYMLINKS (code-review council F-1).** A file symlink INSIDE the
    anchor can point OUTSIDE it. The walker's ``followlinks=False`` stops
    it descending into symlinked DIRECTORIES, but a symlinked FILE is
    enumerated and then READ (``file_path.read_text()``) — so
    ``grep_files(path=".")`` returned the outside file's CONTENT while
    ``read_file`` on the same link was correctly REFUSED. The anchor
    cannot be trusted to contain a symlink's TARGET, so a SCOPED agent
    never sees a symlink candidate at all: neither its content (grep)
    nor its name (glob). Undeclared agents keep base behaviour — symlinks
    are still walked, exactly as before.
    """
    if not scope:
        return files
    kept: list[Path] = []
    dropped = 0
    for f in files:
        if _is_scope_denied_basename(f.name) or f.is_symlink():
            dropped += 1
        else:
            kept.append(f)
    if dropped:
        # F9: ONE journal line per CALL with the COUNT — never one line per
        # dropped file (a large tree could otherwise flood the journal).
        # No file NAMES or CONTENT are logged.
        logger.log(
            SCOPE_REFUSAL_LOG_LEVEL,
            "%s agent=%s tool=%s dropped=%d candidates=%d reason=denied-basename-or-symlink",
            READ_SCOPE_DROP_TOKEN,
            current_caller_agent_id() or "unknown",
            current_read_tool_name(),
            dropped,
            len(files),
            extra={"event": READ_SCOPE_DROP_EVENT},
        )
    return kept


def _resolve_within_workdir(
    path: str,
    workdir: str | None,
    scope_agent_id: str | None = None,
) -> tuple[Path | None, str | None]:
    """Resolve *path* and verify it stays within *workdir* (when relative).

    Combines ``_resolve_target_path`` with the boundary check, so callers get
    a single (target, err) tuple and can't forget to apply the boundary check.

    ``scope_agent_id`` is the OPT-IN read-scope hook (B3). When the agent
    declares NO scope — the write/edit call paths and every agent that
    declares none — the behavior is byte-identical to the pre-scope
    resolver. Only the READ call sites pass it.

    Returns:
        (target_path, error). On error, target_path is None. For absolute
        paths the boundary check is intentionally skipped UNLESS the
        caller opted into a declared read scope.
    """
    scope = declared_read_scope(scope_agent_id)
    if scope:
        # A SCOPED agent reads RELATIVE paths against the TRUSTED
        # daemon-resolved anchor only. The `workdir` ARGUMENT is never
        # consulted here — it is agent-supplied and must not be able to
        # move the boundary (D1).
        return _resolve_within_scope(path, scope)

    if _is_absolute_path(path):
        try:
            return Path(path).expanduser(), None
        except (OSError, RuntimeError) as e:
            return None, f"ERROR: Invalid absolute path: {e}"

    if not workdir or not workdir.strip():
        return (
            None,
            "ERROR: workdir is required for relative paths. Agents must always "
            "specify workdir explicitly — typically the project directory. "
            "Absolute paths do not need workdir.",
        )

    try:
        guard = WorkspaceGuard(workdir)
    except ValueError:
        return None, (
            f"ERROR: Working directory does not exist: {workdir} "
            "— check the workdir path. Was it typed correctly?"
        )

    return guard.resolve(path)


def _normed_contains(base: Path, target: Path) -> bool:
    """Check if target is within base using OS-appropriate case normalization."""
    return WorkspaceGuard._normed_contains(base, target)


def _is_within_workdir(workdir: Path, target: Path) -> bool:
    """Check if target path is within workdir boundary or a temp directory.

    Paths are allowed if they are:
    1. Within the workdir, OR
    2. Within the system temp directory or common temp directories
    """
    if WorkspaceGuard._normed_contains(workdir, target):
        return True
    return WorkspaceGuard._is_in_temp_dir(target)


def _resolve_search_root(
    path: str,
    workdir: str | None,
    scope_agent_id: str | None = None,
) -> tuple[Path | None, str | None]:
    """Resolve a search root for WALK tools (glob_files, grep_files) ONLY.

    Closes the absolute-path bypass that ``_resolve_within_workdir`` keeps open
    for read/write/edit/list_directory. Without this, an agent passing a bare
    absolute path (e.g. ``/Users/...``) makes the walk unbounded — the
    2026-09-23 incident root cause (16 GB RAM walk → SIGKILL).

    ``scope_agent_id`` is the OPT-IN read-scope hook (iteration 2 — D-N1).
    The walk tools were the SECOND surface with the SAME anchor bug the file
    tools had: the walk root was bounded against the AGENT-SUPPLIED
    ``workdir``, so ``grep_files(path=<out-of-anchor>, workdir="/")`` returned
    LIVE CONTENT to the keeper. When the agent DECLARES a scope the whole
    resolution is delegated to :func:`_resolve_within_scope` — relative-only,
    anchored at the daemon-resolved trusted workdir, credential-hazard
    basenames denied. Undeclared agents fall through to the base rules below,
    byte-identically.

    Semantics (undeclared agents — unchanged):
      - Relative path: delegates to ``_resolve_within_workdir`` (same workdir
        requirement and behavior as the file tools — relative path stays
        inside the workdir or temp dir).
      - Absolute path + workdir: allowed iff the resolved root is within the
        workdir (normed-contains, symlink-resolved via ``WorkspaceGuard``)
        OR within an allowed temp dir. Otherwise REFUSED with a redirecting
        error.
      - Absolute path + no workdir: allowed ONLY if the resolved root is
        within an allowed temp dir (matches ``WorkspaceGuard``'s existing
        "trusted by design" temp-dir allowance — see
        ``WorkspaceGuard._is_in_temp_dir``). Otherwise REFUSED — without
        workdir and outside temp, the walk has no declared scope and can
        grow to the whole filesystem (the incident shape).

    Returns:
        (target_path, error). On error, target_path is None.
    """
    scope = declared_read_scope(scope_agent_id)
    if scope:
        # A SCOPED agent's walk root obeys the SAME rules as its file
        # reads: relative-only, trusted anchor, no credential basenames.
        return _resolve_within_scope(path, scope)

    if not _is_absolute_path(path):
        # Relative paths keep the existing _resolve_within_workdir semantics.
        return _resolve_within_workdir(path, workdir)

    # Absolute path: resolve the target first, then check the boundary.
    try:
        target = Path(path).expanduser().resolve()
    except (OSError, RuntimeError, ValueError) as e:
        return None, f"ERROR: Invalid absolute path: {e}"

    # Path inside any allowed temp dir: allowed unconditionally (matches
    # WorkspaceGuard's "trusted by design" temp-dir allowance). Both with
    # and without workdir — temp roots are considered safe by design.
    if WorkspaceGuard._is_in_temp_dir(target):
        return target, None

    # Path outside temp + no workdir: REFUSE. This is the incident shape
    # — a bare absolute path like /Users/... with no workdir declaration.
    if not workdir or not workdir.strip():
        return None, (
            "ERROR: glob_files and grep_files require an explicit workdir when "
            "using an absolute search root that is not within an allowed temp "
            "directory. Bare absolute paths (e.g. /Users/...) can trigger "
            "runaway memory walks — this is the 2026-09-23 incident root "
            "cause. Pass workdir=<project_root> to scope the walk, or use "
            "a path under /tmp, /var/tmp, or the system temp dir. "
            f"Got path={path!r}, workdir={workdir!r}."
        )

    # Path outside temp + workdir provided: check workdir containment.
    try:
        guard = WorkspaceGuard(workdir)
    except ValueError:
        return None, (
            f"ERROR: Working directory does not exist: {workdir} "
            "— check the workdir path. Was it typed correctly?"
        )

    if not guard.is_within(target):
        return None, (
            f"ERROR: Search root outside workspace boundary: {path}. "
            f"glob_files / grep_files walks are bounded to the workdir "
            f"({workdir}) or allowed temp dirs — narrow the root to a "
            f"directory inside the workdir."
        )

    return target, None


@dataclass
class WalkReport:
    """Outcome of a bounded tree walk — drives both glob_files and grep_files.

    Attributes:
        files: All files (regular files only) found in the bounded walk.
            Excludes anything under directories in ``WALK_EXCLUDED_DIRS`` or
            hidden directories (name starts with ``.``) — except dirs in
            ``WALK_ALLOWED_HIDDEN_DIRS`` (``{".agents"}``), which stay
            traversable. Bounded by ``WALK_MAX_FILE_COUNT``,
            ``WALK_MAX_DEPTH``, and ``WALK_TIMEOUT_SECONDS`` — once any of
            those caps fires, the walk stops and the reason is recorded in
            ``stopped_reason``.
        stopped_reason: ``None`` if the walk completed normally; one of
            ``"file_count"`` / ``"depth"`` / ``"timeout"`` /
            ``"ephemeral_budget"`` (T2.4 — the mirror's own file+byte
            sub-budget) if a cap fired.
            Drives the "Search incomplete" notice appended to tool results
            and pins WHERE the walker stalled — the only diagnostic callers
            need to act on (no separate path field).
        deadline_monotonic: ``time.monotonic()`` deadline the walker enforced
            (start + ``WALK_TIMEOUT_SECONDS``). Exposed so post-walk phases
            (grep read loop, glob stat loop) can reuse the SAME budget
            instead of getting a fresh 20 s — prevents a slow walk + slow
            read phase from stalling the worker pool. ``0.0`` sentinel when
            the walker did not run (e.g. caller did not invoke it).
        post_walk_phase_timed_out: ``None`` if the post-walk phase (grep read
            or glob mtime-stat) completed within budget; ``"read"`` /
            ``"stat"`` to flag which phase exceeded the deadline. Drives a
            second clause of the truncation notice — W-A review patch.
    """

    files: list[Path] = field(default_factory=list)
    stopped_reason: str | None = None
    deadline_monotonic: float = 0.0
    post_walk_phase_timed_out: str | None = None


def _bounded_walk(
    search_path: Path,
    *,
    max_depth: int | None = None,
    max_file_count: int | None = None,
    timeout_seconds: float | None = None,
) -> WalkReport:
    """Walk ``search_path`` with exclusions, depth cap, count cap, and timeout.

    Replaces the naive ``Path.glob`` and ``search_path.glob('**/*')`` walks
    for the walk tools. Pathlib's glob materializes the FULL match list with
    no pruning hook — that's how the 2026-09-23 incident's 16 GB walk
    happened. ``os.walk(topdown=True)`` lets us prune ``dirs[:]`` in-place to
    honor exclusions and depth cap, AND stop the walk the moment a cap fires
    (don't keep walking to discard later).

    Symlinks: ``followlinks=False`` (default) — we do NOT follow symlinks. A
    symlinked directory appears in the listing but its contents are not
    iterated. This avoids symlink cycles and accidental escapes.

    Hidden files: NOT excluded (matches ``Path.glob`` semantics — both
    visible and hidden files match ``*.py``). Hidden DIRECTORIES are pruned
    (per requirement).

    Args:
        search_path: Absolute path to walk.
        max_depth: Visit dirs at depths ``0..max_depth`` (files at depths
            ``0..max_depth``). Default: ``WALK_MAX_DEPTH`` (looked up at
            CALL TIME via ``globals()`` so monkeypatch.setattr works in tests).
        max_file_count: Hard limit on the candidate list size. The walk
            STOPS the moment this is hit (stop-the-walk, not post-filter).
            Default: ``WALK_MAX_FILE_COUNT`` (looked up at call time).
        timeout_seconds: Per-call wall-clock budget via ``time.monotonic()``
            checks at the start of each directory. Default:
            ``WALK_TIMEOUT_SECONDS`` (looked up at call time).

    Returns:
        ``WalkReport`` with all matching files and ``stopped_reason`` set if
        any cap fired.
    """
    # Look up module-level constants at CALL TIME (not at function-definition
    # time) so monkeypatch.setattr in unit tests can override them. Defaults
    # are ``None`` to distinguish "use the current module value" from an
    # explicit caller override.
    if max_depth is None:
        max_depth = globals()["WALK_MAX_DEPTH"]
    if max_file_count is None:
        max_file_count = globals()["WALK_MAX_FILE_COUNT"]
    if timeout_seconds is None:
        timeout_seconds = globals()["WALK_TIMEOUT_SECONDS"]
    # WALK_EXCLUDED_DIRS is read from globals() too (consistent semantics —
    # tests can monkeypatch the exclusion set if they need a custom policy).
    excluded = globals()["WALK_EXCLUDED_DIRS"]

    files: list[Path] = []
    deadline = time.monotonic() + timeout_seconds
    timed_out = False
    saw_depth_cap = False
    eph_files = 0
    eph_bytes = 0
    # I3: the mirror's share hit its budget — the mirror subtree is PRUNED
    # and the walk CONTINUES (the committed tree must never be starved).
    mirror_pruned = False

    for dirpath, dirs, fnames in os.walk(
        str(search_path), topdown=True, followlinks=False,
    ):
        # Timeout check (cheap — done once per directory entry).
        if time.monotonic() > deadline:
            timed_out = True
            break

        current = Path(dirpath)

        # Depth computation (relative to search_path).
        try:
            rel = current.relative_to(search_path)
            depth = len(rel.parts)
        except ValueError:
            depth = 0

        # Prune excluded / hidden dirs (in-place for topdown=True).
        # Hidden-dir allowlist (WALK_ALLOWED_HIDDEN_DIRS) takes precedence
        # over the startswith(".") rule — e.g. ".agents/" is allowlisted
        # because plans/conventions live there and must stay searchable.
        # T2.4: `.ephemeral` is traversable CONTEXTUALLY — only as the
        # SIBLING of a `.agents` directory, so `<checkout>/.ephemeral` is
        # walkable and `<checkout>/src/.ephemeral` is not.  Exact-name
        # matching: near-misses stay pruned by the hidden-dir rule.
        # Sorted for deterministic walk order — helps test reproducibility.
        allowed_hidden = globals()["WALK_ALLOWED_HIDDEN_DIRS"]
        ephemeral_dir = globals()["WALK_EPHEMERAL_DIR"]
        kept_dirs = sorted(
            d for d in dirs
            if d not in excluded
            and (
                not d.startswith(".")
                or d in allowed_hidden
                or (d == ephemeral_dir and (current / ".agents").is_dir())
            )
        )
        dirs[:] = kept_dirs

        # Depth cap: at max_depth we don't descend further (files at this
        # depth are still scanned — only descent stops). Only flag the cap
        # when there were actually dirs to prune; a tree that GENUINELY ends
        # at the cap (dirs already empty) is not "incomplete" and would
        # otherwise emit a false truncation notice — W-F review patch.
        if depth >= max_depth:
            if dirs:
                saw_depth_cap = True
            dirs[:] = []

        # Add files (don't follow symlinks — already enforced by followlinks=False).
        # T2.4: the mirror's OWN sub-budget (files + bytes) bounds the
        # `.ephemeral` share of the candidate list — the committed tree is
        # never starved of the global 10,000-candidate cap by the mirror.
        try:
            in_mirror = ephemeral_dir in current.relative_to(search_path).parts
        except ValueError:
            in_mirror = False
        for fname in fnames:
            full = current / fname
            # is_file() filters out symlinks-to-directories, sockets, etc.
            if not full.is_file():
                continue
            files.append(full)
            if in_mirror:
                eph_files += 1
                try:
                    eph_bytes += full.stat().st_size
                except OSError:
                    pass
                if (
                    eph_files >= globals()["WALK_EPHEMERAL_MAX_FILES"]
                    or eph_bytes >= globals()["WALK_EPHEMERAL_MAX_BYTES"]
                ):
                    # I3: PRUNE the remaining `.ephemeral` subtree and CONTINUE.
                    # The old shape RETURNED here, so the mirror's share
                    # starved the COMMITTED tree of the whole walk (measured:
                    # with the cap at 5, nine committed directories — every
                    # one sorting AFTER `.ephemeral` — were never visited).
                    # The mirror's share is capped; the walk goes on.
                    mirror_pruned = True
                    # B2: prune at the PARENT (mirror) level — stop descending
                    # into further mirror subdirectories.  The old form removed
                    # only dirs named ".ephemeral", which never exists inside
                    # the mirror, so the prune was a no-op.
                    dirs[:] = []
                    break
            # Stop-the-walk on count cap (don't keep walking to discard later).
            if len(files) >= max_file_count:
                return WalkReport(
                    files=files,
                    stopped_reason="file_count",
                    deadline_monotonic=deadline,
                )

    # Determine final stopped_reason. Timeout wins over depth if both fired.
    stopped_reason: str | None = None
    if timed_out:
        stopped_reason = "timeout"
    elif saw_depth_cap:
        stopped_reason = "depth"
    elif mirror_pruned:
        # the MIRROR's share hit its budget — the committed tree was still
        # walked (the reason is recorded, not a walk-stop)
        stopped_reason = "ephemeral_budget"

    return WalkReport(
        files=files,
        stopped_reason=stopped_reason,
        deadline_monotonic=deadline,
    )


def _file_matches_pattern(
    file_path: Path,
    search_path: Path,
    pattern: str,
) -> bool:
    """Check if *file_path* (relative to *search_path*) matches the glob pattern.

    Uses ``PurePath.full_match`` (Python 3.13+) which reproduces pathlib glob
    semantics including ``**`` for recursive matching. The pattern is matched
    against the path RELATIVE to ``search_path`` — the same way
    ``search_path.glob(pattern)`` interprets it.

    Brace expansion is the CALLER's responsibility (see
    ``_expand_single_level_braces``); this function treats braces literally,
    matching ``Path.glob``'s native behaviour.

    Examples (search_path = /tmp/test):
        /tmp/test/foo.py            pattern="*.py"        → rel="foo.py" → True
        /tmp/test/nested/foo.py     pattern="*.py"        → rel="nested/foo.py"  → False (* doesn't cross /)
        /tmp/test/nested/foo.py     pattern="**/*.py"     → rel="nested/foo.py"  → True
        /tmp/test/src/sub/foo.py    pattern="src/**/*.py" → rel="src/sub/foo.py" → True
        /tmp/test/other/foo.py      pattern="src/**/*.py" → rel="other/foo.py"   → False (anchored)
    """
    try:
        rel = file_path.relative_to(search_path)
    except ValueError:
        return False
    return PurePath(str(rel)).full_match(pattern)


def _walk_truncation_notice(
    report: WalkReport,
    oversized_skips: int = 0,
    match_capped: bool = False,
) -> str:
    """Build the loud "Search incomplete" notice — only when a cap fired.

    Exclusions are ALWAYS on (not an incomplete signal). The notice fires
    ONLY when a cap (file count / depth / timeout / post-walk phase) or a
    size skip actually tripped during the current call. Happy-path result
    format is unchanged (notice is the empty string when nothing tripped).

    The notice redirects the caller to narrow the root or raise pattern
    specificity — the 2026-09-23 incident's behavioural driver was an agent
    WIDENING roots when searches found nothing; silent truncation would
    make that worse.

    Module-level constants are read via ``globals()`` so monkeypatch.setattr
    on the caller's module attribute surfaces in the notice text (tests
    with tiny caps pin the exact wording).
    """
    g = globals()
    max_file_count = g["WALK_MAX_FILE_COUNT"]
    max_depth = g["WALK_MAX_DEPTH"]
    timeout_seconds = g["WALK_TIMEOUT_SECONDS"]
    max_file_size_bytes = g["WALK_MAX_FILE_SIZE_BYTES"]
    max_matches = g["WALK_MAX_MATCHES_PER_CALL"]

    reasons: list[str] = []
    if report.stopped_reason == "file_count":
        reasons.append(f"file-count cap reached ({max_file_count:,} files)")
    elif report.stopped_reason == "depth":
        reasons.append(f"depth cap reached ({max_depth} levels)")
    elif report.stopped_reason == "timeout":
        reasons.append(f"timeout ({timeout_seconds:g}s)")
    elif report.stopped_reason == "ephemeral_budget":
        g_ = globals()
        reasons.append(
            "ephemeral mirror sub-budget reached "
            f"({g_['WALK_EPHEMERAL_MAX_FILES']:,} files / "
            f"{g_['WALK_EPHEMERAL_MAX_BYTES'] / 1_048_576:.0f}MB)"
        )
    if report.post_walk_phase_timed_out == "read":
        # Grep read phase (file read_text + line scan) ran past the
        # walker's deadline. Reported as a separate reason so the caller
        # can tell the walk itself was fine but the read loop was the
        # bottleneck — W-A review patch.
        reasons.append("timeout during read phase")
    elif report.post_walk_phase_timed_out == "stat":
        # Glob post-walk mtime-stat phase ran past the walker's deadline.
        # Same W-A intent: stat() per file is the bottleneck.
        reasons.append("timeout during stat phase")
    if oversized_skips > 0:
        size_mb = max_file_size_bytes / 1_048_576
        reasons.append(
            f"{oversized_skips} oversized file(s) skipped (>{size_mb:.1f}MB)"
        )
    if match_capped:
        reasons.append(
            f"match-count cap reached ({max_matches:,} matches)"
        )

    if not reasons:
        return ""

    return (
        "\n⚠ Search incomplete: " + "; ".join(reasons) + ". "
        "Results may be incomplete — narrow the root or raise pattern specificity."
    )


@register_tool_category("filesystem")
@tool
def list_directory(
    path: str,
    workdir: str | None = None,
    show_hidden: bool = False
) -> str:
    """List directory contents. Use tool_help("list_directory") for details."""
    # B3: the read call site opts into the declared read scope (the
    # ambient caller identity is bound by the scope-aware wrapper in
    # ``daemon/tools/instance.py``). Undeclared ⇒ no scope ⇒ unchanged.
    # D-N7: the enumerating twin of the read surface. The listing must
    # not leak credential-hazard NAMES either — the in-loop `_is_scope_denied_basename` check
    # drops them for a SCOPED agent only (names, never content, but the
    # name is itself the hazard: it tells the agent the file exists and
    # where). Undeclared agents get the untouched entry list.
    list_scope = declared_read_scope(current_caller_agent_id())
    dir_path, err = _resolve_within_workdir(path, workdir, current_caller_agent_id())
    if err:
        return err

    try:
        if not dir_path.exists():
            return f"ERROR: Path does not exist: {path}"
        
        if not dir_path.is_dir():
            return f"ERROR: Not a directory: {path}"

        # Phase 2 T2.3: the listing UNION (design.md §2.6.2) — the mirror
        # entries of this directory join the committed entries; the `+`
        # marker means "the mirror shadows this entry" (M newer by
        # st_mtime_ns, tie ⇒ mirror per the read-side ruling).
        mirror_dir = _ephemeral_read_through_dir(dir_path)
        mirror_entries: dict = {}
        if mirror_dir is not None and mirror_dir.is_dir():
            try:
                for entry in mirror_dir.iterdir():
                    mirror_entries[entry.name] = entry
            except OSError:
                mirror_entries = {}

        # F6: the union is keyed by NAME and rendered in SORT order — the
        # mirror-only entries used to be APPENDED after the committed ones,
        # so in a directory over the 150-line cap no mirror-only entry was
        # ever visible (the truncation cut them).
        display_by_name: dict = {}
        seen_names: set = set()
        for entry in sorted(dir_path.iterdir()):
            name = entry.name
            seen_names.add(name)

            # D-N7: a SCOPED agent never sees a denied basename — not
            # even as a NAME (and regardless of ``show_hidden``).
            if list_scope and _is_scope_denied_basename(entry.name):
                continue

            # D-N14: a SCOPED agent never sees a SYMLINK either — the
            # same principle the walk tools follow (F-1): the anchor
            # cannot be trusted to contain a symlink's TARGET, and the
            # NAME alone discloses that such a link exists (and where
            # it might point). Undeclared agents keep base behaviour —
            # the symlink is listed with the tool's own ``@`` marker.
            if list_scope and entry.is_symlink():
                continue

            # Skip hidden files unless requested
            if not show_hidden and name.startswith("."):
                continue
            
            # T2.3: the `+` marker — appended LAST after `/`, `@`, `*` —
            # when the mirror entry shadows this committed entry.  The
            # mirror lookup uses the RAW name (before any marker suffix).
            m_entry = mirror_entries.get(entry.name)
            shadowed = m_entry is not None and _mirror_shadows(entry, m_entry)
            if entry.is_dir():
                name += "/"
            elif entry.is_symlink():
                name += "@"
            elif os.access(entry, os.X_OK):
                name += "*"
            if shadowed:
                name += "+"

            display_by_name[name] = name

        # Mirror-only entries (no committed counterpart) listed normally.
        for m_name in sorted(set(mirror_entries) - seen_names):
            m_entry = mirror_entries[m_name]
            # D-N7 parity: a SCOPED agent never sees a denied basename.
            if list_scope and _is_scope_denied_basename(m_name):
                continue
            # I9: the mirror-only branch applies the SAME two filters the
            # committed branch applies — a SCOPED agent never sees a symlink
            # (the anchor cannot be trusted to contain the TARGET), and a
            # hidden name is hidden unless `show_hidden` was asked for.
            if list_scope and m_entry.is_symlink():
                continue
            if not show_hidden and m_name.startswith("."):
                continue
            m_display = m_name
            if m_entry.is_dir():
                m_display += "/"
            elif m_entry.is_symlink():
                m_display += "@"
            elif os.access(m_entry, os.X_OK):
                m_display += "*"
            display_by_name[m_display] = m_display

        if not display_by_name:
            return f"(empty directory: {dir_path})"

        # F6: the union in SORT order (the `+`-suffixed committed names and
        # the mirror-only names interleave by name)
        entries = sorted(display_by_name.values())
        # Apply truncation for safety
        content = "\n".join(entries)
        result = truncate_output(
            content,
            tool_name="list_directory",
            max_chars=_MAX_OUTPUT_CHARS,
            max_lines=150,
            offset_indexed=False,  # 1-indexed offset (for consistency with other tools)
        )
        
        if result.truncated:
            return result.content + "\n💡 **Tip:** Use more specific paths (e.g., `path=\"subdir\"`) to narrow the listing."
        return content
        
    except Exception as e:
        return f"ERROR: {str(e)}"

list_directory._full_doc_ = """List contents of a directory.

Args:
    path: Directory path to list. Absolute paths are allowed (workdir not needed);
          relative paths are resolved against `workdir`.
    workdir: Base directory for relative paths. Required when `path` is relative;
              optional (ignored) when `path` is absolute.
    show_hidden: Whether to show hidden files (default: False)

Returns:
    Directory listing with file type indicators:
    - / suffix for directories
    - @ suffix for symlinks
    - * suffix for executables
    - + suffix (appended LAST) when the .ephemeral/ mirror shadows the
      committed entry (mirror newer by st_mtime_ns — the read-through
      union; design.md §2.6.2). Mirror-only entries list normally.
"""

@register_tool_category("filesystem")
@tool
def read_file(
    path: str,
    workdir: str | None = None,
    offset: int = 1,
    limit: int = 2000,
) -> str:
    """Read file contents. Use tool_help("read_file") for details."""
    # B3: the read call site opts into the declared read scope (the
    # ambient caller identity is bound by the scope-aware wrapper in
    # ``daemon/tools/instance.py``). Undeclared ⇒ no scope ⇒ unchanged.
    file_path, err = _resolve_within_workdir(path, workdir, current_caller_agent_id())
    if err:
        return err

    # Phase 2 T2.3: read-through shadow (design.md §2.6.1) — the resolver
    # stays resolution-only; the shadow is a READ-side concern.
    read_path, shadow_note = _ephemeral_read_through(file_path)

    try:
        if not read_path.exists():
            return f"ERROR: File does not exist: {path}"
        
        if not read_path.is_file():
            return f"ERROR: Not a file: {path}"
        
        lines = read_path.read_text(encoding="utf-8").splitlines()
        
        # Apply offset and limit (1-indexed offset)
        start = max(0, offset - 1)
        end = start + limit
        selected_lines = lines[start:end]
        
        # Format with line numbers
        result = []
        for i, line in enumerate(selected_lines, start=offset):
            # Truncate very long lines
            if len(line) > 2000:
                line = line[:2000] + "... (truncated)"
            result.append(f"{i}: {line}")
        
        total_lines = len(lines)
        header = f"File: {read_path} ({total_lines} lines total){shadow_note}\n{'-' * 40}\n"
        formatted_content = header + "\n".join(result)
        
        # Check if truncation needed (character limit for safety)
        if len(formatted_content) > _MAX_OUTPUT_CHARS:
            # Find a good truncation point at line boundary
            truncated_lines = []
            char_count = 0
            for line in result:
                if char_count + len(line) + 1 > _MAX_OUTPUT_CHARS:
                    break
                truncated_lines.append(line)
                char_count += len(line) + 1
            
            shown_lines = len(truncated_lines)
            end_line = offset + shown_lines - 1
            next_offset = offset + shown_lines
            
            # Build pagination hint
            pagination_hint = (
                f"\n---\n"
                f"Showing lines {offset} to {end_line} of {total_lines}. "
                f"Use offset={next_offset} for more."
            )
            
            truncated_content = header + "\n".join(truncated_lines)
            return truncated_content + pagination_hint
        
        # Add hint when content fits char limit but lines exceed limit
        end_line = offset + len(selected_lines) - 1
        if total_lines > end_line:
            return formatted_content + f"\n\n---\nShowing lines {offset} to {end_line} of {total_lines}. Use offset={end_line + 1} for more."
        
        return formatted_content
        
    except UnicodeDecodeError:
        return f"ERROR: Cannot read file as text (binary file?): {path}"
    except Exception as e:
        return f"ERROR: {str(e)}"

read_file._full_doc_ = """Read contents of a file.

Args:
    path: File path to read. Absolute paths are allowed (workdir not needed);
          relative paths are resolved against `workdir`.
    workdir: Base directory for relative paths. Required when `path` is relative;
              optional (ignored) when `path` is absolute.
    offset: Line number to start from (1-indexed, default: 1)
    limit: Maximum number of lines to read (default: 2000)

Returns:
    File contents with line numbers (format: "line_num: content")
"""


@register_tool_category("filesystem")
@tool
def glob_files(
    pattern: str,
    workdir: str | None = None,
    path: str = ".",
    offset: int = 0,
    limit: int = 100,
) -> str:
    """Find files matching a glob pattern. Use tool_help("glob_files") for details."""
    # Walk-tool absolute-path guard (2026-09-23 incident fix). Bare absolute
    # roots outside the workdir are REFUSED — see _resolve_search_root.
    # D-N1: a SCOPED agent resolves its walk root through the SAME
    # relative-only / trusted-anchor rules as its file reads.
    glob_scope = declared_read_scope(current_caller_agent_id())
    search_path, err = _resolve_search_root(
        path, workdir, current_caller_agent_id()
    )
    if err:
        return err

    try:
        if not search_path.exists():
            return f"ERROR: Path does not exist: {path}"

        # F9 type guard (NOT a scope change): os.walk on a FILE yields zero
        # tuples, so a file-as-path was indistinguishable from a genuine
        # no-match. Tool-specific text names the real filter argument.
        if search_path.is_file():
            return (
                "ERROR: path is a FILE, not a directory — pass the containing "
                "directory as path and put the glob in pattern."
            )

        # F9: always-present anchor/commit/caps disclosure.
        surface = _read_surface_context(search_path)

        # Bounded walk — applies exclusions / depth / count / timeout caps.
        walk = _bounded_walk(search_path)
        # D-N1: a scoped agent's walk never enumerates credential-hazard
        # basenames — otherwise `glob '**/.env*'` would hand it the file
        # NAME the read scope denies.
        candidate_files = _scope_filter_candidates(walk.files, glob_scope)

        # Filter candidates by the user's pattern (uses _file_matches_pattern
        # internally; preserves Path.glob semantics including `**`).
        matches = [f for f in candidate_files if _file_matches_pattern(f, search_path, pattern)]
        # is_file() is already enforced by the walker, but a defensive double-
        # check covers the rare case of a file disappearing mid-walk.
        files = [m for m in matches if m.is_file()]

        if not files:
            truncation_notice = _walk_truncation_notice(walk)
            return (
                f"No files matching pattern: {pattern}"
                f"{truncation_notice}{surface}"
            )

        # Sort by modification time (newest first). One stat() per file; with
        # the walker's WALK_MAX_FILE_COUNT cap the syscall budget is bounded.
        # BUT a single slow stat() on a network FS or a contention-stalled
        # disk can stall the worker — check the walker's deadline before
        # each stat() so a no-match glob cannot hold a worker for minutes
        # past WALK_TIMEOUT_SECONDS — W-A review patch.
        files_with_mtime: list[tuple[float, Path]] = []
        stat_deadline = walk.deadline_monotonic or (
            time.monotonic() + globals()["WALK_TIMEOUT_SECONDS"]
        )
        for f in files:
            if time.monotonic() > stat_deadline:
                walk.post_walk_phase_timed_out = "stat"
                break
            try:
                mtime = f.stat().st_mtime
            except OSError:
                # File disappeared between walk and stat — skip it.
                continue
            files_with_mtime.append((mtime, f))
        files_with_mtime.sort(key=lambda x: x[0], reverse=True)
        files = [f for _, f in files_with_mtime]

        # Format output relative to search_path
        result = []
        for f in files:
            try:
                rel_path = f.relative_to(search_path)
                result.append(str(rel_path))
            except ValueError:
                result.append(str(f))

        # Apply pagination
        if offset > 0:
            result = result[offset:]
        if limit and limit > 0:
            result = result[:limit]

        truncation_notice = _walk_truncation_notice(walk)

        if not result:
            if truncation_notice:
                return (
                    f"No files matching pattern: {pattern}"
                    f"{truncation_notice}{surface}"
                )
            return f"No files matching pattern: {pattern}{surface}"

        content = "\n".join(result)

        # Check if truncation needed
        if len(content) > _MAX_OUTPUT_CHARS or len(result) > limit:
            # Truncate at line boundary
            truncated_lines = result[:limit]
            shown = len(truncated_lines)
            total = len(files)
            next_offset = offset + limit

            # Build pagination hint
            pagination_hint = (
                f"\n---\n"
                f"Showing results {offset + 1} to {offset + shown} of {total}. "
                f"Use offset={next_offset} for next page."
            )

            return (
                "\n".join(truncated_lines) + pagination_hint + truncation_notice
                + surface
            )

        return content + truncation_notice + surface

    except Exception as e:
        return f"ERROR: {str(e)}"

glob_files._full_doc_ = """Find files matching a glob pattern.

Args:
    pattern: Glob pattern (e.g., "**/*.py", "*.md", "src/**/*.ts")
    workdir: Base directory for relative paths. REQUIRED when `path` is
              absolute (walk-tool boundary — 2026-09-23 incident fix);
              required as usual when `path` is relative.
    path: Directory to search in. Absolute paths are accepted only when
          workdir is provided AND the resolved root is within the workdir
          or an allowed temp dir. Relative paths are resolved against
          `workdir`. Default: "."
    offset: Number of results to skip (default: 0)
    limit: Maximum results to return (default: 100)

Traversal guardrails: excluded dirs (node_modules, .venv, venv, .git,
__pycache__, Library, .cache, .next, dist, build, target, and any hidden
dir), depth cap (10 levels), file-count cap (10,000), and a 20-second
wall-clock timeout. When a cap fires the result carries a loud "Search
incomplete" notice pointing the caller to narrow the root or raise
pattern specificity. `path` must be a DIRECTORY — a file path is refused
explicitly (put the glob in `pattern` instead).

Every result carries a "--- [read surface]" footer stating the resolved
search root, the trusted anchor (when one governs), that tree's git commit,
and the walk caps — so staleness and limits are visible even on a no-match
or a successful search. "⚠ Search incomplete" appears ONLY when a cap fired.

Returns:
    List of matching file paths, sorted by modification time (newest first).
    A trailing "Search incomplete" notice is appended only when a cap fired.
"""


# ---------------------------------------------------------------------------
# Per-canonical-path write serialization + atomic write (2026-10-23 race fix)
# ---------------------------------------------------------------------------
#
# Incident 2026-10-22: LangGraph executes one message's tool calls in a
# THREAD POOL. Two edit_file calls on the SAME file inside one block
# interleaved at the read -> replace -> write seams: each thread read the
# same original content, computed its replacement against that same
# snapshot, and the last whole-file write discarded the other thread's
# replacement — while BOTH tools reported SUCCESS (phantom success). The
# non-atomic truncate+write also exposed readers (and a crash) to a
# half-written file.
#
# Fix, three layers (tool-level, in-process — tool calls run inside the
# daemon process, so in-process locking is the correct scope):
#   1. Per-canonical-path lock registry (_canonical_path_lock): same-file
#      writes serialize across edit_file AND write_file; different files
#      take different locks and stay parallel (no global lock).
#   2. Atomic replace (_atomic_write_text): unique temp file in the
#      target's own directory + os.replace() inode swap. A crash mid-write
#      leaves the original byte-identical; the file mode is preserved; the
#      temp file is removed on every failure path.
#   3. Read-back verification in both tool bodies: after the write the
#      file is re-read and compared against the intended post-write
#      content; a mismatch returns an honest ERROR instead of SUCCESS.
#
# Lock-key normalization (2026-10-23 reviewer fix): the registry key is
# case-normalized on case-insensitive filesystems (macOS default volumes)
# so every spelling of one file — "Config.txt" and "config.txt" — shares
# ONE lock. Without it, two spellings of one inode took two locks and
# raced into a lost write with both callers reporting SUCCESS (live-
# reproduced on Darwin 2026-10-23).
_PATH_WRITE_LOCKS: dict[str, threading.RLock] = {}
_PATH_WRITE_LOCKS_GUARD = threading.Lock()

# macOS APFS / HFS+ default volumes are case-INSENSITIVE: "Config.txt" and
# "config.txt" are ONE inode with two spellings, but ``os.path.realpath``
# does NOT normalize case — the two spellings would otherwise key TWO
# locks and race each other into a lost update.
#
# Linux filesystems are case-SENSITIVE by default: normalizing there would
# collapse two genuinely DISTINCT files ("a.txt" / "A.txt") onto ONE lock
# — a pure throughput loss with no correctness gain — so the normalization
# is platform-gated rather than unconditional.
#
# Residual caveat (accepted): on a case-SENSITIVE volume on macOS (APFS
# with case-sensitive formatting) "a.txt" and "A.txt" are genuinely
# distinct files that now share one lock — over-serialization (throughput
# loss only; no correctness loss: both files are still written correctly,
# just not concurrently). Unicode normalization variants (NFC vs NFD) are
# likewise out of scope: they are a distinct spelling class that macOS
# also treats as one file.
_LOCK_KEY_CASE_INSENSITIVE = sys.platform == "darwin"


def _lock_key(canonical: Path) -> str:
    """Return the registry key for a canonical path.

    The key is the canonical path string, case-normalized on platforms
    whose default filesystem is case-insensitive (see
    ``_LOCK_KEY_CASE_INSENSITIVE``). Case normalization touches ONLY the
    key — the canonical path itself (used for the actual I/O) keeps the
    caller's spelling, so the write still lands on the same inode.
    """
    key = str(canonical)
    if _LOCK_KEY_CASE_INSENSITIVE:
        key = key.casefold()
    return key


def _canonical_path_lock(file_path: Path) -> tuple[Path, threading.RLock]:
    """Return the canonical write target and its per-path serialization lock.

    The canonical target is ``os.path.realpath(file_path)``: symlinks are
    resolved so (a) two spellings of the same file share ONE lock, and
    (b) the atomic replace swaps the symlink TARGET's inode — preserving
    the historical write-through-the-symlink behavior of ``open(..., "w")``.
    The lock KEY is additionally case-normalized on case-insensitive
    filesystems (see ``_lock_key``) so "Config.txt" and "config.txt" — one
    inode, two spellings — share ONE lock instead of racing each other.

    Deadlock safety: the registry guard lock is released before the path
    lock is acquired (never nested), and a path lock is never held while
    acquiring another path lock. The lock is a ``threading.RLock`` so that
    a future refactor acquiring the same path lock twice on one thread
    cannot self-deadlock (no nested acquisition exists today).

    Known trade-offs (accepted):
      * Unbounded registry growth — one entry per distinct file ever
        written by this process (a lock + a path string each). Deliberate:
        evicting an entry could hand a still-running thread a DIFFERENT
        lock and reopen the race. A registry-size diagnostic (and any
        eviction policy) is a follow-up, not part of this fix.
      * No lock-acquisition timeout — a thread parked on a path lock waits
        for the holder. Intended: the holder always releases (the ``with``
        block), and a timeout would reintroduce the unsynchronized-write
        window it is meant to prevent.
      * The lock is released on EVERY exit path — including the fault
        paths — because it is held by a ``with`` block.
    """
    canonical = Path(os.path.realpath(file_path))
    key = _lock_key(canonical)
    with _PATH_WRITE_LOCKS_GUARD:
        lock = _PATH_WRITE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_WRITE_LOCKS[key] = lock
    return canonical, lock


def _read_process_umask() -> int:
    """Return the process umask WITHOUT leaving it changed.

    ``os.umask(0)`` returns the current mask while setting it to 0; the
    original value is restored immediately in the ``finally`` block. The
    zero-mask window is process-global (a file created by another thread
    inside that window would get 0o777 & ~0), so the mask is read once per
    write and restored right away.
    """
    mask = os.umask(0)
    try:
        return mask
    finally:
        os.umask(mask)


class _StaleContentError(RuntimeError):
    """Raised by _atomic_write_bytes on a CAS mismatch."""
    pass


def _atomic_write_bytes(
    target: Path, data: bytes, cas_expected: bytes | None = None
) -> None:
    """Atomically replace ``target`` with ``data`` (raw bytes).

    Mirror of ``_atomic_write_text`` (same temp naming/location, O_EXCL
    0o600, mode preserved, fsync, os.replace, dir fsync, cleanup on
    BaseException) — but operating on bytes and supporting an optional
    CAS re-check immediately before the rename (D5).
    """
    tmp_path: Path | None = None
    fd: int | None = None
    try:
        try:
            target_mode = stat.S_IMODE(os.stat(target).st_mode)
        except OSError:
            target_mode = None
        tmp_path = target.parent / f".{target.name}.tmp-{uuid.uuid4().hex}"
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            fd = None
            f.write(data)
            f.flush()
            if target_mode is not None:
                os.chmod(tmp_path, target_mode)
            else:
                os.chmod(tmp_path, 0o666 & ~_read_process_umask())
            os.fsync(f.fileno())
        if cas_expected is not None:
            try:
                current = target.read_bytes()
            except FileNotFoundError:
                current = b""
            if current != cas_expected:
                raise _StaleContentError(
                    "STALE_CONTENT: file changed during the edit — "
                    "re-read and retry"
                )
        os.replace(tmp_path, target)
        tmp_path = None
        try:
            dir_fd = os.open(str(target.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except BaseException:
        if fd is not None:
            os.close(fd)
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_text(target: Path, content: str) -> None:
    """Atomically replace ``target`` with ``content`` (UTF-8 text).

    Writes a unique temp file in the target's own directory (same
    filesystem — ``os.replace`` cannot cross devices) and then
    ``os.replace``s it over the target: readers see either the old or the
    new file, never a truncated mix, and a crash mid-write leaves the
    original untouched. The original file is never opened for mutation.

    Failure paths remove the temp file and re-raise, so the tool body
    reports an honest ERROR with the original byte-identical on disk.

    Mode handling: the temp file is created 0o600 — NEVER 0o666 — so the
    window between creation and the final chmod can never widen a secret
    target's permissions (the baseline in-place ``open(path, "w")`` kept the
    target's 0o600). An existing target's permission bits are then copied
    onto the temp file BEFORE the content fsync, so the mode is made durable
    together with the content and a crash right after cannot revert it to
    the creation mode. A new file is chmod'ed to the mode the baseline
    ``open(path, "w")`` would have produced (0o666 & ~umask — identical to
    the kernel's default for a fresh file).

    Known trade-offs (accepted): ``os.replace`` swaps the target's inode,
    so hard links elsewhere on disk stop sharing content with this path
    (the old truncate-in-place write kept them shared), and the write is
    O(file) in memory. Both are negligible for tool-scale text files.

    Further accepted trade-offs:
      * Parent-directory write permission is now required: the temp file is
        created and renamed inside the target's own directory, so a file
        that is writable but whose DIRECTORY is not now fails (the
        baseline ``open(path, "w")`` only needed write permission on the
        file itself).
      * Mode-ONLY preservation: the target's permission bits are copied
        onto the temp file, but owner / group / ACLs / xattrs are NOT —
        the swapped-in inode is a fresh one. The baseline in-place write
        kept the original inode and therefore all of its metadata.
      * The temp file path may appear in some ERROR strings (it is part of
        the failing operation's context); the error text is not a stable
        contract.
      * File fsync is FATAL by design: a failing ``fsync`` (FUSE / NFS
        mounts that reject fsync) aborts the write and surfaces an ERROR,
        where the baseline ``open(path, "w")`` succeeded. Durability is
        preferred over a silent best-effort write.
    """
    tmp_path: Path | None = None
    fd: int | None = None
    try:
        try:
            target_mode = stat.S_IMODE(os.stat(target).st_mode)
        except OSError:
            target_mode = None  # new file — use the umask-derived default
        # The temp file is created 0o600 — NEVER 0o666. Between creation and
        # the final chmod the temp lives in the TARGET'S OWN DIRECTORY: a
        # 0o666 create (0o644 under the usual umask) would expose a secret
        # target's new content to every user on the machine for the whole
        # write+fsync window — a WIDENING of the baseline ``open(path, "w")``
        # behaviour, which kept the target's 0o600 (CWE-732).
        tmp_path = target.parent / f".{target.name}.tmp-{uuid.uuid4().hex}"
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            fd = None  # ownership transferred to the file object
            f.write(content)
            f.flush()
            # The FINAL mode is applied BEFORE the content fsync: the fsync
            # then makes the content AND the mode durable together, and a
            # crash right after cannot revert the mode (a crash leaves the
            # temp at its 0o600 creation mode — never wider than the
            # target). Ordering rule: chmod -> fsync -> replace.
            if target_mode is not None:
                os.chmod(tmp_path, target_mode)
            else:
                # New file — baseline-equivalent mode: exactly what
                # ``open(path, "w")`` would have produced (0o666 & ~umask).
                os.chmod(tmp_path, 0o666 & ~_read_process_umask())
            os.fsync(f.fileno())
        os.replace(tmp_path, target)
        tmp_path = None  # renamed into place — nothing left to clean up
        try:
            dir_fd = os.open(str(target.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)  # best-effort: make the rename itself durable
            finally:
                os.close(dir_fd)
        except OSError:
            pass  # dir fsync is best-effort; the write already succeeded
    except BaseException:
        if fd is not None:
            os.close(fd)
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


# ── the ephemeral redirect hook (Phase 2 T2.1c/T2.2 — design.md §2.3) ───────
#
# POST-RESOLVE hook at the TWO write sites ONLY (write_file + edit_file) —
# the same two sites where the prompt-artifact guard is wired.  The resolver
# ``_resolve_within_workdir`` stays RESOLUTION-ONLY (it is shared with
# reads; precedent: daemon/tools/prompt_artifacts.py — a resolver-INTERNAL
# guard would fire on reads).  ORDER: resolve → redirect → check_write.
# Absolute glob/grep roots bypass the resolver entirely via
# ``_resolve_search_root`` and are untouched.


def _apply_ephemeral_redirect(
    file_path: Path, tool_name: str, *, cow_seed: bool = False
) -> tuple[Path, str | None, dict | None]:
    """Route one write path; on a redirect return the mirror + the note.

    Returns ``(final_path, result_note, redirect_info)`` — ``note`` is the
    ``[ephemeral]`` line the tool result carries; ``redirect_info`` is the
    ``redirect: {from, to, class, manifest_version}`` payload field for
    edit_file's structured envelope.

    ``cow_seed=True`` (T2.2) seeds the mirror from the COMMITTED bytes via
    ``_atomic_write_bytes`` BEFORE ``check_write`` AND before record
    capture — an edit of a committed ephemeral-shaped file reads, CASes
    and rolls back on the mirror, never on the committed original.
    """
    try:
        from daemon.services.ephemeral_router import route_write_path, split_anchor

        decision = route_write_path(file_path)
    except Exception as exc:  # the router is a convenience — never fail a write
        logger.error(
            "ephemeral_router: routing failed for %s (%s: %s) — writing "
            "where aimed",
            file_path, type(exc).__name__, exc,
        )
        return file_path, None, None
    if not decision.redirected:
        return file_path, None, None
    mirror = decision.final
    if cow_seed and not mirror.exists() and file_path.is_file():
        try:
            data = file_path.read_bytes()
            mirror.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_bytes(mirror, data)
        except OSError as exc:
            # Seeding is best-effort: on failure the write proceeds against
            # a FRESH mirror (the committed original is never touched).
            logger.warning(
                "ephemeral_router: COW seed failed for %s (%s: %s) — the "
                "mirror starts fresh",
                file_path, type(exc).__name__, exc,
            )
    # Observability (§2.4): ONE INFO line, repo-relative paths, no content.
    try:
        split = split_anchor(mirror)
        base = split[0] if split else file_path.parent
        orig_rel = os.path.relpath(decision.original, base)
        target_rel = os.path.relpath(mirror, base)
    except (ValueError, OSError):
        orig_rel, target_rel = str(decision.original), str(mirror)
    logger.info(
        "ephemeral_redirect agent=%s tool=%s original=%s target=%s "
        "class=%s manifest_version=%s",
        current_caller_agent_id() or "unknown",
        tool_name, orig_rel, target_rel,
        decision.class_id, decision.manifest_token,
    )
    note = (
        f"[ephemeral] {decision.original} → {mirror} "
        f"(class={decision.class_id}, manifest={decision.manifest_token})"
    )
    info = {
        "from": str(decision.original),
        "to": str(mirror),
        "class": decision.class_id,
        "manifest_version": decision.manifest_token,
    }
    return mirror, note, info


def _ephemeral_read_through(file_path: Path) -> tuple[Path, str]:
    """Read-through shadow resolution (Phase 2 T2.3 — design.md §2.6.1).

    Returns ``(read_path, header_suffix)``.  The mirror computation is
    manifest-INDEPENDENT and ACTIVE only under the router's BL-1 predicate
    (root anchor + adopting checkout + kill-switch on) — in a non-adopting
    checkout the read side NEVER consults a mirror.  Shadow by NEWER
    ``st_mtime_ns`` (architect §7):

      M absent            ⇒ read C (byte-identical to today)
      M present, C absent ⇒ read M
      both                ⇒ M newer ⇒ read M (the shadow)
                            C newer ⇒ read C (checkout bump ⇒ stale-copy
                            hazard resolved)
                            tie    ⇒ read M + a ``shadow_tie`` log line
                            (leader ruling: the mirror wins a tie)
    """
    try:
        from daemon.services.ephemeral_router import shadow_candidate

        mirror = shadow_candidate(file_path)
    except Exception as exc:  # reads must never fail over the shadow
        logger.error(
            "ephemeral read-through: shadow lookup failed for %s (%s: %s) "
            "— reading the committed path",
            file_path, type(exc).__name__, exc,
        )
        return file_path, ""
    if mirror is None:
        return file_path, ""
    mirror_exists = mirror.is_file()
    if not mirror_exists:
        return file_path, ""
    if not file_path.is_file():
        return mirror, ""
    try:
        m_mirror = mirror.stat().st_mtime_ns
        m_committed = file_path.stat().st_mtime_ns
    except OSError:
        return file_path, ""
    if m_mirror > m_committed:
        return mirror, f" [ephemeral shadow of {file_path}]"
    if m_committed > m_mirror:
        return file_path, f" [committed copy is newer than {mirror}; mirror ignored]"
    # Tie: the mirror wins (leader ruling) + the diagnostic log line.
    logger.info(
        "shadow_tie mirror=%s committed=%s — mirror used",
        mirror, file_path,
    )
    return mirror, (
        f" [mirror and committed copy share an mtime; mirror used — shadow_tie]"
    )


def _ephemeral_read_through_dir(dir_path: Path) -> Path | None:
    """The mirror DIRECTORY candidate for ``dir_path`` (list-side union).

    Same BL-1 activation predicate as the file read-through (root anchor
    + adopting checkout + kill-switch on); manifest-INDEPENDENT geometry.
    """
    try:
        from daemon.services.ephemeral_router import shadow_candidate

        return shadow_candidate(dir_path)
    except Exception:
        return None


def _mirror_shadows(committed_entry: Path, mirror_entry: Path) -> bool:
    """True when the mirror entry shadows the committed one (§2.6.2).

    ``st_mtime_ns`` comparison; a TIE shadows (the read-side ruling — the
    mirror wins ties — keeps the listing and the read consistent).
    """
    try:
        return mirror_entry.stat().st_mtime_ns >= committed_entry.stat().st_mtime_ns
    except OSError:
        return False


@register_tool_category("filesystem")
@tool
def write_file(
    content: str,
    path: str,
    workdir: str | None = None,
    append: bool = False
) -> str:
    """Write or append content to a file. Use tool_help("write_file") for details."""
    file_path, err = _resolve_within_workdir(path, workdir)
    if err:
        return err

    # Phase 2 T2.1c: the ephemeral redirect runs BEFORE the prompt-artifact
    # guard (order: resolve → redirect → check_write — design.md §2.3.1;
    # the two guards are structurally disjoint so the order changes no
    # verdict).  append=True seeds the COW copy FIRST (T2.2) so the append
    # lands on a mirror that carries the committed bytes.
    file_path, redirect_note, _redirect_info = _apply_ephemeral_redirect(
        file_path, "write_file", cow_seed=bool(append)
    )

    # Phase A T9 (C3 binding): refuse writes targeting versioned prompt
    # artifacts under agents/<name>/*.md. Shared helper at the TWO post-resolve
    # sites (write_file + edit_file). Reads are NOT guarded.
    guard_err = _check_prompt_artifact_write(file_path)
    if guard_err:
        return guard_err

    try:
        # Create parent directories if they don't exist
        file_path.parent.mkdir(parents=True, exist_ok=True)

        # Same-file serialization with edit_file (see the race-fix banner
        # above): whole-file writes go through the atomic replace; appends
        # are written under the same per-path lock (an edit_file + append
        # in one superstep would otherwise interleave into a lost update).
        lock_target, path_lock = _canonical_path_lock(file_path)
        with path_lock:
            if append:
                with open(lock_target, "a", encoding="utf-8") as f:
                    f.write(content)
                # Read-back verify: the appended content must be the file's
                # tail. (In-process writers are excluded by the lock; a
                # mismatch means an out-of-process writer intervened.)
                # newline="" disables universal-newline translation, so a
                # CRLF-bearing append is compared byte-exactly against what
                # was written (the default newline=None would rewrite
                # "\r\n" to "\n" and report a spurious mismatch).
                if not lock_target.read_text(encoding="utf-8", newline="").endswith(
                    content
                ):
                    return (
                        "ERROR: Read-back verification failed after appending to "
                        f"{path}: file tail does not match the appended content "
                        "(concurrent external modification?). Re-read the file "
                        "and retry."
                    )
            else:
                _atomic_write_text(lock_target, content)
                # Read-back verify: the file must be exactly the intended
                # content — never report SUCCESS on anything else.
                # newline="" disables universal-newline translation, so the
                # comparison is byte-exact against what was written (the
                # default newline=None rewrites "\r\n" to "\n" and reports a
                # spurious mismatch on a correct CRLF write).
                if lock_target.read_text(encoding="utf-8", newline="") != content:
                    return (
                        "ERROR: Read-back verification failed after writing "
                        f"{path}: file content does not match the intended "
                        "content (concurrent external modification?). Re-read "
                        "the file and retry."
                    )

        action = "Appended to" if append else "Written to"
        if redirect_note:
            return f"SUCCESS: {action} {file_path}\n{redirect_note}"
        return f"SUCCESS: {action} {file_path}"

    except Exception as e:
        return f"ERROR: {str(e)}"

write_file._full_doc_ = """Write or append content to a file.

Args:
    content: The text content to write
    path: File path to write to. Absolute paths are allowed (workdir not needed);
          relative paths are resolved against `workdir`.
    workdir: Base directory for relative paths. Required when `path` is relative;
              optional (ignored) when `path` is absolute.
    append: If True, append to existing file; if False, overwrite (default: False)

Returns:
    Success message with the file path

Note:
    Whole-file writes land via a same-directory temp file + atomic rename, and the
    file is re-read after the write to verify the content before SUCCESS is reported.
    Same-path writes (including appends and edit_file calls) are serialized per
    canonical path within the daemon process.
"""


def _expand_single_level_braces(pattern: str) -> list[str]:
    """Expand a single-level ``{a,b,c}`` group into one pattern per alternate.

    Only the first brace group is considered. Nested braces — a ``{`` found
    between the outermost open and close — are NOT expanded; the original
    pattern is returned unchanged so the caller can decide what to do with it
    (in practice ``Path.glob`` treats braces as literal characters).
    """
    open_idx = pattern.find("{")
    if open_idx == -1:
        return [pattern]
    close_idx = pattern.find("}", open_idx + 1)
    if close_idx == -1:
        return [pattern]
    # Nested-brace detection: another '{' between the outer pair means we
    # leave the pattern literal — nested expansion is out of scope.
    inner_open_idx = pattern.find("{", open_idx + 1)
    if inner_open_idx != -1 and inner_open_idx < close_idx:
        return [pattern]
    head = pattern[:open_idx]
    tail = pattern[close_idx + 1:]
    alts = pattern[open_idx + 1:close_idx].split(",")
    return [head + alt + tail for alt in alts]


def _filter_candidates_by_include(
    search_path: Path,
    include: str,
    candidate_files: list[Path],
) -> list[Path]:
    """Apply the user-supplied include filter to the bounded candidate list.

    Pure filter — does NOT walk the tree (that's ``_bounded_walk``'s job).
    Separating the walk from the pattern filter lets callers (notably
    ``grep_files``) do ONE walk and reuse the WalkReport for both filtering
    AND the truncation notice — otherwise the walk runs twice per call.

    Behavior (preserved from the original ``_expand_include_glob``):
    - Empty include returns the candidate list unchanged (the walker
      already bounded it). Sorted for deterministic output.
    - When ``include`` contains no ``**`` segment, ``**/`` is prepended so
      the filter is recursive at any depth under ``search_path``.
    - Patterns already containing ``**`` are used VERBATIM.
    - Single-level brace alternates (``{a,b,c}``) are expanded; each is
      matched against the candidate list and the union is deduped.
    - Nested braces (``{a,{b,c}}``) are NOT expanded; the pattern is matched
      literally against each candidate (matches ``Path.glob``'s native
      treatment of braces).
    """
    pattern = include if include else ""
    if not pattern:
        # No-include path: every candidate passes (walker already bounded).
        # Sorted for deterministic output — same observable property as the
        # pre-fix baseline.
        return sorted(candidate_files, key=str)

    # Recursion: prepend "**/" when the pattern does not already recurse.
    # ORDER MATTERS: the `**`-check runs BEFORE brace expansion. This keeps
    # the `**/` prefix intact in EVERY alternate — e.g. `*.{ts,html}` →
    # `**/*.{ts,html}` then expands to `**/*.ts` and `**/*.html`. A naive
    # refactor that expanded braces first and then unconditionally
    # prepended `**/` to each result would produce `**/**.ts` /
    # `**/**.html` for `**/*.{ts,html}` — a double-`/` glob pathlib treats
    # as literal `**` segments and matches nothing. Keep the prepend on
    # the WHOLE pre-expansion pattern (the prefix lives in `head`, the
    # brace group sits in the suffix).
    if "**" not in pattern:
        pattern = "**/" + pattern

    # Single-level brace expansion (nested braces fall through verbatim).
    globs = _expand_single_level_braces(pattern)

    seen: set[str] = set()
    results: list[Path] = []
    for g in globs:
        for f in candidate_files:
            if not _file_matches_pattern(f, search_path, g):
                continue
            key = str(f)
            if key in seen:
                continue
            seen.add(key)
            results.append(f)

    # Deterministic ordering.
    results.sort(key=str)
    return results


def _expand_include_glob(search_path: Path, include: str) -> list[Path]:
    """Return the deduped, deterministically-ordered list of FILES under
    ``search_path`` matched by ``include``.

    Refactored (2026-09-23 memory-leak fix): the tree traversal itself is now
    done by ``_bounded_walk`` (which applies the exclusions / depth / count /
    timeout guardrails), then ``_filter_candidates_by_include`` applies the
    user-supplied include filter on top of the bounded candidate list.

    External callers see the same 2-arg signature and the same observable
    semantics; the pin suite at
    ``tests/unit/test_filesystem_grep_include_recursive_regression.py`` stays
    green. Tool callers that need the WalkReport (e.g. ``grep_files``) should
    call ``_bounded_walk`` directly and then ``_filter_candidates_by_include``
    — that way the walk only runs once.
    """
    # Bounded walk — applies exclusions / depth / count / timeout caps.
    walk = _bounded_walk(search_path)
    return _filter_candidates_by_include(search_path, include, walk.files)


@register_tool_category("filesystem")
@tool
def grep_files(
    pattern: str,
    workdir: str | None = None,
    path: str = ".",
    include: str = "",
    case_sensitive: bool = False,
    whole_word: bool = False,
    offset: int = 0,
    limit: int = 100,
    fixed_string: bool = False,
) -> str:
    """Search file contents using regex patterns. Use tool_help("grep_files") for details."""
    # Walk-tool absolute-path guard (2026-09-23 incident fix). Bare absolute
    # roots outside the workdir are REFUSED — see _resolve_search_root.
    # D-N1: a SCOPED agent resolves its walk root through the SAME
    # relative-only / trusted-anchor rules as its file reads.
    grep_scope = declared_read_scope(current_caller_agent_id())
    search_path, err = _resolve_search_root(
        path, workdir, current_caller_agent_id()
    )
    if err:
        return err

    try:
        if not search_path.exists():
            return f"ERROR: Path does not exist: {path}"

        # F9 type guard (NOT a scope change): os.walk on a FILE yields zero
        # tuples, so a file-as-path was indistinguishable from a genuine
        # no-match. Tool-specific text names the real filter argument.
        if search_path.is_file():
            return (
                "ERROR: path is a FILE, not a directory — pass the containing "
                "directory as path and use include=<file basename>."
            )

        # F9: always-present anchor/commit/caps disclosure.
        surface = _read_surface_context(search_path)

        # Compile regex. Derive ONE literal form for fixed_string, then wrap
        # it for whole_word — never escape twice (re.escape(re.escape(x))
        # would match a literal backslash). whole_word-only keeps today's
        # byte-identical \b{re.escape(pattern)}\b behaviour.
        flags = 0 if case_sensitive else re.IGNORECASE
        if fixed_string:
            regex_source = re.escape(pattern)
            if whole_word:
                regex_source = rf"\b{regex_source}\b"
        elif whole_word:
            regex_source = rf"\b{re.escape(pattern)}\b"
        else:
            regex_source = pattern

        regex = re.compile(regex_source, flags)

        # Bounded walk — applies exclusions / depth / count / timeout caps.
        # Single walk reused for both the filtered candidate list AND the
        # truncation notice (WalkReport.stoppped_reason). Walking twice would
        # double the syscall budget on pathological trees.
        walk = _bounded_walk(search_path)

        # Resolve include filter on top of the bounded walk's output
        # (recursive + single-level brace expansion).
        # D-N1: a scoped agent's grep never READS credential-hazard
        # basenames — otherwise `grep '<secret>'` inside its own anchor
        # would return the `.env` CONTENT the read scope denies.
        candidate_files = _scope_filter_candidates(
            _filter_candidates_by_include(search_path, include, walk.files),
            grep_scope,
        )

        # Stamp ONE phase deadline (shared by stat + read phases below).
        # Reuses the walker's stamped deadline so a slow walk + slow post-walk
        # phases cannot combine into a worker stall past WALK_TIMEOUT_SECONDS
        # — N1 review patch. glob_files does the same for its mtime-stat loop.
        phase_deadline = walk.deadline_monotonic or (
            time.monotonic() + globals()["WALK_TIMEOUT_SECONDS"]
        )

        # Per-file size cap (the 2026-09-23 incident showed that read_text()
        # on a multi-GB file is itself a crash vector). Stat-then-skip — we
        # never even open files above the cap. Read at call time so
        # monkeypatch.setattr works in unit tests. Deadline also enforced
        # per-candidate so a slow stat() (network FS, contention-stalled disk)
        # cannot stall the worker past WALK_TIMEOUT_SECONDS — closes the N1
        # gap left over after W-A's walk-layer + read-layer fixes.
        max_file_size_bytes = globals()["WALK_MAX_FILE_SIZE_BYTES"]
        max_matches_per_call = globals()["WALK_MAX_MATCHES_PER_CALL"]
        oversized_skips = 0
        readable_files: list[Path] = []
        for f in candidate_files:
            if time.monotonic() > phase_deadline:
                walk.post_walk_phase_timed_out = "stat"
                break
            try:
                size = f.stat().st_size
            except OSError:
                continue
            if size > max_file_size_bytes:
                oversized_skips += 1
                continue
            readable_files.append(f)

        # Inner match-accumulation cap — even with the file-count cap, each
        # candidate file can yield many lines. Stop reading once we hit the
        # cap; this prevents one giant file from blowing past the worker's
        # caps. The user's `limit` then trims to their preferred pagination.
        # Deadline also enforced per-file so a slow read_text / line scan
        # cannot stall the worker past WALK_TIMEOUT_SECONDS — W-A review patch.
        # Shares the same phase_deadline as the stat loop above; the None-guard
        # prevents the read-phase check from overwriting a "stat" reason
        # stamped by the size-prefilter loop — N1 review patch.
        match_capped = False
        matches: list[str] = []
        read_budget = max_matches_per_call

        for file_path in readable_files:
            if (
                walk.post_walk_phase_timed_out is None
                and time.monotonic() > phase_deadline
            ):
                walk.post_walk_phase_timed_out = "read"
                break
            try:
                lines = file_path.read_text(encoding="utf-8").splitlines()
            except (UnicodeDecodeError, PermissionError, IsADirectoryError):
                continue

            for line_num, line in enumerate(lines, start=1):
                if regex.search(line):
                    # Truncate long lines
                    display_line = line[:500] + "..." if len(line) > 500 else line
                    matches.append(f"{file_path}:{line_num}: {display_line}")
                    if len(matches) >= read_budget:
                        match_capped = True
                        break
            if match_capped:
                break

        # Apply pagination
        if offset > 0:
            matches = matches[offset:]
        if limit and limit > 0:
            matches = matches[:limit]

        # Truncation notice combines walker-side caps (depth / file_count /
        # timeout) with grep-specific signals (oversized skips, match cap).
        truncation_notice = _walk_truncation_notice(
            walk,
            oversized_skips=oversized_skips,
            match_capped=match_capped,
        )

        if not matches:
            return (
                f"No matches found for: {pattern}"
                f"{truncation_notice}{surface}"
            )

        content = "\n".join(matches)

        # Check if truncation needed
        if len(content) > _MAX_OUTPUT_CHARS or len(matches) > limit:
            # Truncate at line boundary
            truncated_matches = matches[:limit]
            shown = len(truncated_matches)
            total = len(matches)
            next_offset = offset + limit

            # Build pagination hint
            pagination_hint = (
                f"\n---\n"
                f"Showing results {offset + 1} to {offset + shown} of {total}. "
                f"Use offset={next_offset} for next page."
            )

            return (
                "\n".join(truncated_matches) + pagination_hint + truncation_notice
                + surface
            )

        return content + truncation_notice + surface

    except re.error as e:
        return f"ERROR: Invalid regex pattern: {e}"
    except Exception as e:
        return f"ERROR: {str(e)}"

grep_files._full_doc_ = """Search file contents using regex patterns.

Args:
    pattern: Regex pattern to search for
    workdir: Base directory for relative paths. REQUIRED when `path` is
              absolute (walk-tool boundary — 2026-09-23 incident fix);
              required as usual when `path` is relative.
    path: Directory to search in. Absolute paths are accepted only when
          workdir is provided AND the resolved root is within the workdir
          or an allowed temp dir. Relative paths are resolved against
          `workdir`. Default: "."
    include: Glob pattern to filter files. Recursive by default — prefix-less
              patterns (e.g. "*.py", "*.{py,html}") match at ANY depth under
              `path` (the tool prepends `**/`). Path-prefixed patterns (e.g.
              "src/*.ts") are ANCHORED to a single `src/` directory and only
              match DIRECT children — use "src/**/*.ts" for deep matching
              under `src/`. Brace semantics: only the FIRST top-level
              `{a,b,c}` group is expanded (subsequent groups are treated
              literally — `*.{ts,html}.{bak,tmp}` only expands `ts`/`html`,
              the `.{bak,tmp}` suffix is left as-is). Empty alternates are
              harmless (`{a,}` works). Mixed-brace consequence: when the
              WHOLE pattern contains `**`, ALL alternates are used verbatim
              with no per-alternate `**/` prepend — so prefer
              `**/*.{ts,html}` (recursive over both extensions) over
              `{**/*.ts,*.html}` (the `*.html` alternate only matches
              root-level). Patterns already containing "**" (e.g. "**/*.ts",
              "src/**/*.py") are passed through verbatim. Examples: "*.py",
              "**/*.ts", "*.{js,ts}", "src/**/*.html"
    case_sensitive: Whether search is case-sensitive (default: False)
    whole_word: Match whole words only (default: False)
    fixed_string: Treat `pattern` as a LITERAL string, not a regex (default:
                  False). Composes with `whole_word` (literal AND whole-word)
                  and `case_sensitive`. `grep_files` ONLY — glob_files' pattern
                  is a glob, so a fixed-string mode is meaningless there.
    offset: Number of results to skip (default: 0)
    limit: Maximum matches to return (default: 100)

Traversal guardrails: excluded dirs (node_modules, .venv, venv, .git,
__pycache__, Library, .cache, .next, dist, build, target, and any hidden
dir), depth cap (10 levels), file-count cap (10,000), per-file size cap
(1.5 MB; oversized files are excluded from matching and counted in the
"Search incomplete" notice),
match-accumulation cap (10,000), and a 20-second wall-clock timeout. When
a cap fires the result carries a loud "Search incomplete" notice pointing
the caller to narrow the root or raise pattern specificity.

Every result carries a "--- [read surface]" footer stating the resolved
search root, the trusted anchor (when one governs), that tree's git commit,
and the walk caps — so staleness and limits are visible even on a no-match
or a successful search. "⚠ Search incomplete" appears ONLY when a cap fired.

Returns:
    Matching lines with file path and line number (format: "path:line: content").
    A trailing "Search incomplete" notice is appended only when a cap fired.
"""


@register_tool_category("filesystem")
@tool
def edit_file(
    path: str,
    old_string: str | None = None,
    new_string: str | None = None,
    workdir: str | None = None,
    replace_all: bool = False,
    operation: str | None = None,
    match_mode: str | None = None,
    min_similarity: float | None = None,
    similarity_margin: float | None = None,
    expected_hash: str | None = None,
    start_line: int | str | None = None,
    end_line: int | str | None = None,
    expected_content: str | None = None,
    content: str | None = None,
    position: str | None = None,
    line: int | str | None = None,
    anchor: str | None = None,
    patch: str | None = None,
) -> str:
    """Replace text in a file. Operations: replace (default), replace_lines,
    insert, delete, apply_patch. Use tool_help("edit_file") for details.
    insert: content + position before|after + line or anchor."""
    legacy_shape = (
        operation is None
        and match_mode is None
        and min_similarity is None
        and similarity_margin is None
        and expected_hash is None
        and start_line is None
        and end_line is None
        and expected_content is None
        and content is None
        and position is None
        and line is None
        and anchor is None
        and patch is None
    )
    file_path, err = _resolve_within_workdir(path, workdir)
    if err:
        if legacy_shape:
            return err
        return error_payload(
            EditEngineError(INVALID_PATH, err), str(path)
        )

    # Phase 2 T2.1c: the ephemeral redirect runs BEFORE the prompt-artifact
    # guard (resolve → redirect → check_write, design.md §2.3.1).  COW seed
    # (T2.2) happens HERE — before check_write AND before record capture —
    # so read → apply → CAS commit → rollback all operate on ONE path.
    file_path, redirect_note, redirect_info = _apply_ephemeral_redirect(
        file_path, "edit_file", cow_seed=True
    )

    guard_err = _check_prompt_artifact_write(file_path)
    if guard_err:
        if legacy_shape:
            return guard_err
        return error_payload(
            EditEngineError(REFUSED, guard_err, file_hash=None), str(file_path)
        )

    # ---- LEGACY CALL SHAPE (D1) ---------------------------------------
    if legacy_shape:
        if old_string is None:
            old_string = ""
        if new_string is None:
            new_string = ""
        # Empty old_string guard (D1 one deliberate exception).
        if not old_string:
            return "ERROR: old_string must not be empty"
        # ---- original byte-for-byte legacy path -------------------------
        try:
            if not file_path.exists():
                return f"ERROR: File does not exist: {path}"
            if not file_path.is_file():
                return f"ERROR: Not a file: {path}"

            lock_target, path_lock = _canonical_path_lock(file_path)
            with path_lock:
                content = lock_target.read_text(encoding="utf-8")

                if old_string not in content:
                    return f"ERROR: String not found in file: {old_string[:100]}"

                count = content.count(old_string)

                if replace_all:
                    new_content = content.replace(old_string, new_string)
                    action = f"Replaced all {count} occurrences"
                else:
                    if count > 1:
                        return (
                            f"ERROR: String found {count} times. "
                            "Use replace_all=True to replace all occurrences."
                        )
                    new_content = content.replace(old_string, new_string, 1)
                    action = "Replaced 1 occurrence"

                _atomic_write_text(lock_target, new_content)

                if lock_target.read_text(encoding="utf-8", newline="") != new_content:
                    return (
                        "ERROR: Read-back verification failed after editing "
                        f"{path}: file content does not match the intended "
                        "post-edit content (concurrent external modification?). "
                        "Re-read the file and retry."
                    )

            return (
                f"SUCCESS: {action} in {file_path}"
                + (f"\n{redirect_note}" if redirect_note else "")
            )

        except Exception as e:
            return f"ERROR: {str(e)}"

    # ---- NEW CALL SHAPE (D1) ------------------------------------------
    # Resolve the operation name.
    op = operation or OPERATION_REPLACE
    if op not in DECLARED_OPERATIONS:
        return error_payload(
            EditEngineError(
                INVALID_PARAMS,
                f"Unknown operation '{op}'. Valid operations: "
                f"{', '.join(sorted(DECLARED_OPERATIONS))}.",
                suggested_actions=[
                    "use one of: replace, replace_lines, insert, delete, "
                    "apply_patch"
                ],
            ),
            str(file_path),
        )
    # Collect explicitly-supplied params (None => absent; replace_all is
    # treated as present only when True so the default doesn't trip the
    # matrix).
    params: dict = {}
    if old_string is not None:
        params["old_string"] = old_string
    if new_string is not None:
        params["new_string"] = new_string
    if match_mode is not None:
        params["match_mode"] = match_mode
    if min_similarity is not None:
        params["min_similarity"] = min_similarity
    if similarity_margin is not None:
        params["similarity_margin"] = similarity_margin
    if replace_all:
        params["replace_all"] = True
    if expected_hash is not None:
        params["expected_hash"] = expected_hash
    if start_line is not None:
        params["start_line"] = start_line
    if end_line is not None:
        params["end_line"] = end_line
    if expected_content is not None:
        params["expected_content"] = expected_content
    if content is not None:
        params["content"] = content
    if position is not None:
        params["position"] = position
    if line is not None:
        params["line"] = line
    if anchor is not None:
        params["anchor"] = anchor
    if patch is not None:
        params["patch"] = patch

    # Strict matrix (D2).
    try:
        validate_operation_params(op, params)
    except EditEngineError as e:
        return error_payload(e, str(file_path))

    # insert xor-shape (Phase B pre-validation, kept here for schema truth).
    if op == OPERATION_INSERT:
        try:
            validate_insert_shape(params)
        except EditEngineError as e:
            return error_payload(e, str(file_path))

    # Existence checks.
    if not file_path.exists():
        return error_payload(
            EditEngineError(FILE_NOT_FOUND, f"File does not exist: {path}"),
            str(file_path),
        )
    if not file_path.is_file():
        return error_payload(
            EditEngineError(NOT_A_FILE, f"Not a file: {path}"), str(file_path)
        )

    lock_target, path_lock = _canonical_path_lock(file_path)
    with path_lock:
        try:
            raw = lock_target.read_bytes()
        except Exception as e:
            return error_payload(
                EditEngineError(IO_ERROR, str(e)), str(file_path)
            )

        # expected_hash (D5): sha256 of ORIGINAL raw bytes, case-insensitive.
        if expected_hash is not None:
            actual = hashlib.sha256(raw).hexdigest()
            if actual.lower() != str(expected_hash).strip().lower():
                return error_payload(
                    EditEngineError(
                        STALE_CONTENT,
                        f"expected_hash mismatch: expected "
                        f"{str(expected_hash).strip()}, got {actual}. "
                        "Re-read the file and retry.",
                        file_hash=actual,
                        suggested_actions=[
                            "re-read the file; expected_hash mismatch"
                        ],
                    ),
                    str(file_path),
                )

        try:
            record = FileRecord.from_raw(raw)
        except EditEngineError as e:
            return error_payload(e, str(file_path))

        # ---- replace ----------------------------------------------------
        if op == OPERATION_REPLACE:
            match_mode = params.get("match_mode", "exact")
            replace_all_flag = bool(params.get("replace_all"))
            min_sim = params.get("min_similarity")
            sim_margin = params.get("similarity_margin")
            try:
                outcome = run_replace(
                    record,
                    params["old_string"],
                    params["new_string"],
                    match_mode,
                    replace_all_flag,
                    min_sim,
                    sim_margin,
                )
            except EditEngineError as e:
                e.file_hash = e.file_hash or record.hash_before
                return error_payload(e, str(file_path))

            def _verify_replace(new_text):
                verify_ok = True
                if outcome.strategy_used == "exact":
                    rendered_old = record.render(params["old_string"])
                    rendered_new = record.render(params["new_string"])
                    _oc = record.text.count(rendered_old)
                    net_expected = (
                        _oc - outcome.replacements
                        + (outcome.replacements * rendered_new.count(rendered_old))
                    )
                    if new_text.count(rendered_old) != net_expected:
                        verify_ok = False
                if outcome.rendered_replacement.strip():
                    if outcome.rendered_replacement not in new_text:
                        verify_ok = False
                if not verify_ok:
                    return False, (
                        "VERIFICATION_FAILED: replace verification failed "
                        "(needle count / new_string presence)."
                    )
                return True, ""

            return _commit_edit(
                file_path,
                lock_target,
                record,
                outcome.new_lines,
                redirect=redirect_info,
                op=op,
                strategy_used=outcome.strategy_used,
                lines_added=outcome.lines_added,
                lines_removed=outcome.lines_removed,
                affected_ranges=outcome.affected_ranges,
                matched_ranges=outcome.match_ranges,
                similarity=outcome.similarity,
                indentation_adjusted=outcome.indentation_adjusted,
                replacements=outcome.replacements,
                message=(
                    f"Replaced {outcome.replacements} occurrence(s) in "
                    f"{file_path} ({outcome.strategy_used})."
                ),
                verify=_verify_replace,
            )

        # ---- replace_lines ---------------------------------------------
        if op == OPERATION_REPLACE_LINES:
            try:
                outcome = run_replace_lines(
                    record,
                    params["start_line"],
                    params["end_line"],
                    params["new_string"],
                    params.get("expected_content"),
                )
            except EditEngineError as e:
                e.file_hash = e.file_hash or record.hash_before
                return error_payload(e, str(file_path))
            return _commit_edit(
                file_path,
                lock_target,
                record,
                outcome.new_lines,
                redirect=redirect_info,
                op=op,
                strategy_used="lines",
                lines_added=outcome.lines_added,
                lines_removed=outcome.lines_removed,
                affected_ranges=outcome.affected_ranges,
                matched_ranges=outcome.match_ranges,
                trailing_newline_added=outcome.trailing_newline_added,
                message=f"Replaced lines {params['start_line']}-{params['end_line']} in {file_path}.",
            )

        # ---- delete ----------------------------------------------------
        if op == OPERATION_DELETE:
            try:
                outcome = run_delete(
                    record, params["start_line"], params["end_line"]
                )
            except EditEngineError as e:
                e.file_hash = e.file_hash or record.hash_before
                return error_payload(e, str(file_path))
            return _commit_edit(
                file_path,
                lock_target,
                record,
                outcome.new_lines,
                redirect=redirect_info,
                op=op,
                strategy_used="lines",
                lines_added=outcome.lines_added,
                lines_removed=outcome.lines_removed,
                affected_ranges=outcome.affected_ranges,
                matched_ranges=outcome.match_ranges,
                message=f"Deleted lines {params['start_line']}-{params['end_line']} in {file_path}.",
            )

        # ---- insert ----------------------------------------------------
        if op == OPERATION_INSERT:
            # validate_insert_shape already called above
            try:
                outcome = run_insert(
                    record,
                    params.get("line"),
                    params.get("anchor"),
                    params["position"],
                    params["content"],
                )
            except EditEngineError as e:
                e.file_hash = e.file_hash or record.hash_before
                return error_payload(e, str(file_path))
            return _commit_edit(
                file_path,
                lock_target,
                record,
                outcome.new_lines,
                redirect=redirect_info,
                op=op,
                strategy_used="insert",
                lines_added=outcome.lines_added,
                lines_removed=outcome.lines_removed,
                affected_ranges=outcome.affected_ranges,
                matched_ranges=outcome.match_ranges,
                trailing_newline_added=outcome.trailing_newline_added,
                message=f"Inserted content into {file_path}.",
            )

        # ---- apply_patch ------------------------------------------------
        if op == OPERATION_APPLY_PATCH:
            try:
                patch_outcome = run_apply_patch(
                    record, params["patch"], str(file_path)
                )
            except EditEngineError as e:
                e.file_hash = e.file_hash or record.hash_before
                return error_payload(e, str(file_path))

            def _verify_patch(new_text):
                if not verify_plus_lines(patch_outcome.new_lines, params["patch"]):
                    return False, (
                        "VERIFICATION_FAILED: apply_patch verification failed "
                        "(a '+' line is missing from the result)."
                    )
                return True, ""

            return _commit_edit(
                file_path,
                lock_target,
                record,
                patch_outcome.new_lines,
                redirect=redirect_info,
                op=op,
                strategy_used="patch",
                lines_added=patch_outcome.lines_added,
                lines_removed=patch_outcome.lines_removed,
                affected_ranges=patch_outcome.affected_ranges,
                matched_ranges=patch_outcome.matched_ranges,
                hunks_applied=patch_outcome.hunks_applied,
                patch_offsets=patch_outcome.patch_offsets,
                message=(
                    f"Applied {patch_outcome.hunks_applied} hunk(s) to "
                    f"{file_path}."
                ),
                verify=_verify_patch,
            )

        # Should not reach here.
        return error_payload(
            EditEngineError(INVALID_PARAMS, "Unhandled operation."),
            str(file_path),
        )



def _commit_edit(
    file_path,
    lock_target,
    record,
    new_lines,
    *,
    op,
    strategy_used,
    lines_added,
    lines_removed,
    affected_ranges,
    matched_ranges=None,
    trailing_newline_added=False,
    similarity=None,
    indentation_adjusted=None,
    replacements=None,
    hunks_applied=None,
    patch_offsets=None,
    message="",
    verify=None,
    redirect=None,
) -> str:
    """Shared write/CAS/read-back/verify commit path for all edit_file ops.

    `verify` is an optional callable taking the new text (str) and returning
    (ok: bool, failure_message: str). On failure the original bytes are
    restored and a VERIFICATION_FAILED envelope is returned.

    ``redirect`` (Phase 2 T2.1c) carries the ephemeral-redirect provenance
    ``{from, to, class, manifest_version}`` into the success envelope — the
    design §2.4 requirement that edit_file's structured payload names the
    redirection.
    """
    intended_bytes = record.encode("".join(new_lines))
    try:
        _atomic_write_bytes(lock_target, intended_bytes, cas_expected=record.raw)
    except _StaleContentError:
        return error_payload(
            EditEngineError(
                STALE_CONTENT,
                "STALE_CONTENT: file changed during the edit — re-read and retry",
                file_hash=record.hash_before,
                suggested_actions=["re-read the file and retry the edit"],
            ),
            str(file_path),
        )
    except Exception as e:
        return error_payload(EditEngineError(IO_ERROR, str(e)), str(file_path))

    try:
        on_disk = lock_target.read_bytes()
    except Exception:
        on_disk = b""
    if on_disk != intended_bytes:
        restored = _restore_bytes(lock_target, record.raw)
        return error_payload(
            EditEngineError(
                VERIFICATION_FAILED,
                "VERIFICATION_FAILED: post-write read-back does not match the "
                "intended bytes.",
                file_hash=record.hash_before,
                suggested_actions=["re-read the file and retry the edit"],
            ),
            str(file_path),
            restored=restored,
        )

    new_text = "".join(new_lines)
    if verify is not None:
        ok, vmsg = verify(new_text)
        if not ok:
            restored = _restore_bytes(lock_target, record.raw)
            return error_payload(
                EditEngineError(
                    VERIFICATION_FAILED,
                    vmsg,
                    file_hash=record.hash_before,
                ),
                str(file_path),
                restored=restored,
            )

    hash_after = hashlib.sha256(intended_bytes).hexdigest()
    kwargs = {
        "operation": op,
        "path": str(file_path),
        "strategy_used": strategy_used,
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "affected_ranges": affected_ranges,
        "matched_ranges": matched_ranges if matched_ranges is not None else [],
        "hash_before": record.hash_before,
        "hash_after": hash_after,
        "bom": record.bom,
        "message": message,
    }
    if trailing_newline_added:
        kwargs["trailing_newline_added"] = True
    if similarity is not None:
        kwargs["similarity"] = similarity
    if indentation_adjusted is not None:
        kwargs["indentation_adjusted"] = indentation_adjusted
    if replacements is not None:
        kwargs["replacements"] = replacements
    if hunks_applied is not None:
        kwargs["hunks_applied"] = hunks_applied
    if patch_offsets is not None:
        kwargs["patch_offsets"] = patch_offsets
    if redirect:
        kwargs["redirect"] = redirect
    return success_payload(**kwargs)


def _restore_bytes(target: Path, original: bytes) -> bool:
    """Best-effort atomic restore of ``original`` bytes. Returns True if the
    on-disk bytes equal ``original`` after the attempt."""
    try:
        _atomic_write_bytes(target, original)
        return target.read_bytes() == original
    except Exception:
        try:
            target.write_bytes(original)
            return target.read_bytes() == original
        except Exception:
            return False


edit_file._full_doc_ = """edit_file — flexible, reliable file editing.

CALL SHAPES
===========
Legacy (unchanged behaviour): omit `operation` AND every new parameter
(old_string, new_string, replace_all only). Runs the historical exact
string-match path byte-for-byte (LF folding, read-back verify). The ONE
deliberate exception: an empty old_string returns
"ERROR: old_string must not be empty" and writes nothing.

New (JSON result): any new parameter present, or operation="replace" (etc.).
Returns a compact JSON string (json.dumps, ensure_ascii=False) with stable
key order. Signature stays -> str.

OPERATIONS & PARAMETER MATRIX (D2)
=================================
- replace: old_string, new_string required; optional match_mode
  (exact|normalized|fuzzy, default exact), min_similarity & similarity_margin
  (fuzzy ONLY), replace_all (exact/normalized only), expected_hash.
- replace_lines: start_line, end_line (1-based inclusive), new_string
  (may be empty -> deletes the lines), optional expected_content,
  expected_hash.
- insert: exactly one of line (1-based) | anchor (substring occurring in
  exactly ONE line); position in {before, after} REQUIRED; content REQUIRED
  non-empty; optional expected_hash.
- delete: start_line, end_line; optional expected_hash.
- apply_patch: patch (unified diff text); optional expected_hash.

Forbidden combos -> INVALID_PARAMS (e.g. old_string with apply_patch, patch
with replace, line+anchor both, min_similarity with match_mode != fuzzy,
replace_all with fuzzy, start_line with replace).

MATCHING (replace) — R1/R2
==========================
EOL-adapt the needle: normalize \\r\\n/\\r -> \\n inside old_string/new_string,
then render with the FILE's EOL style (first line that has an EOL, fallback
LF) for exact search and for writing. The file's own bytes are never
rewritten except where the edit touches them.

- exact: count non-overlapping occurrences of the EOL-adapted needle in the
  decoded content (BOM stripped for matching). 0 -> next level (if ceiling
  allows); 1 -> replace; >1 -> replace_all ? replace all : AMBIGUOUS_MATCH.
- normalized: WHOLE-LINE windows. Canonical line = strip leading/trailing
  whitespace + collapse internal whitespace runs to one space. Window size =
  number of needle lines. Window matches iff every canonical line is equal.
  0 -> next level; exactly 1 -> replace (formatting-preserving, D4); >1 ->
  replace_all ? replace all non-overlapping windows left-to-right :
  AMBIGUOUS_MATCH (ambiguity NEVER falls through to fuzzy).
- fuzzy: candidates = line windows of size n-1, n, n+1 (clamped >= 1).
  Score = difflib.SequenceMatcher(None, needle_canon_text,
  window_canon_text).ratio() on canonical lines joined by "\\n". Index
  (canonical line -> line numbers) so only windows touching a needle line
  are scored; hard cap 5000 scored windows -> FUZZY_SCAN_LIMIT. Cluster
  overlapping/adjacent windows of the same block and keep the best per
  cluster. Accept iff best.score >= min_similarity AND (no runner-up cluster
  OR best.score - runner_up.score >= similarity_margin); else AMBIGUOUS_MATCH
  (runner-up within margin) / OLD_STRING_NOT_FOUND (none >= threshold;
  reports best_similarity + best_range). Thresholds are NEVER adjusted by
  the tool. Defaults 0.90 / 0.05; ranges min_similarity in [0.5, 1.0],
  margin in [0, 0.5]; out of range -> INVALID_PARAMS.

Cascade ceiling (R1): exact mode never leaves the exact level; normalized
tries exact then normalized; fuzzy tries exact -> normalized -> fuzzy. A
level that yields candidates (unique OR ambiguous) DECIDES.

FORMATTING PRESERVATION (D4, normalized/fuzzy)
=============================================
Replace the matched ORIGINAL block (lines i..i+n-1 including their original
EOLs) with new_string rendered in the file's EOL style. Re-indent: delta =
matched block's first-line leading whitespace vs old_string's first-line
leading whitespace. If one is a prefix of the other, substitute that prefix
on every new_string line that starts with the needle's indent (relative
indentation preserved) and set indentation_adjusted: true; otherwise leave
new_string as given, indentation_adjusted: false.

LINE MODEL / EOL / ENCODING (D5)
================================
Read BYTES. Detect UTF-8 BOM: strip for decoding, re-emit on write
(bom: true in result). Decode strict UTF-8; failure -> INVALID_ENCODING.
Split into lines keeping ends (\\r\\n, \\n, \\r); EOL style for NEW content
= style of the first line that has an EOL (fallback LF). Untouched lines
are re-emitted byte-for-byte. No-trailing-newline state preserved unless
insert-after-last requires one.

Writes: bytes-exact atomic writer (_atomic_write_bytes: same temp naming/
location, O_EXCL 0o600, mode preserved, fsync, os.replace, dir fsync,
cleanup on BaseException). Lock: every new-engine op runs under
_canonical_path_lock (same RLock as legacy). CAS re-check: immediately
before os.replace, re-read the target bytes; if != originally-read bytes ->
STALE_CONTENT, discard temp, nothing written. expected_hash (any op):
sha256 hex of the ORIGINAL raw file bytes, case-insensitive compare;
mismatch -> STALE_CONTENT.

APPLY_PATCH (D6)
================
Grammar ONLY: optional diff --git a/x b/x and index lines (ignored); exactly
ONE --- a/<path> and ONE +++ b/<path> (reject /dev/null — no create/delete);
hunks @@ -l,s +l,s @@ [section]; body lines ' ' context, '-' delete, '+' add;
\\ No newline at end of file honoured. *** Begin Patch or any V4A/Codex text
-> INVALID_PATCH_FORMAT. Two file pairs -> INVALID_PATCH_FORMAT ("single
target file only"). Header paths (after stripping a/ / b/) must equal the
target path or be a suffix of it.

Validate FULLY before writing: hunk header counts must match the body; every
context/delete line must match the ORIGINAL file lines exactly (EOL-insensitive
line compare; NO whitespace fuzz) at start-1+offset; if the hint position
mismatches, search for an offset within +/-100 lines (unique match of the
hunk's leading context/delete sequence) — offsets allowed, content fuzz
NOT; any failing hunk -> PATCH_CONFLICT (hunk #, first mismatching line,
expected vs found), file untouched. Assemble the new content from the
ORIGINAL lines; hunks must be ascending and non-overlapping.

Report hunks_applied, patch_offsets, lines_added/removed, affected_ranges in
NEW-file coordinates. affected_ranges for a pure-deletion hunk (no output
lines) brackets the deletion point: {start_line: hunk_out_start,
end_line: hunk_out_start + 1} clamped into [1, max(1, new_line_count)]
(top-of-file -> {1,1}; mid -> {k,k+1}; EOF -> {n,n}; empty file -> {1,1});
start <= end always.

apply_patch honours "\\ No newline at end of file" wherever it LEGALLY
appears: after a context or "-" line it asserts the pre-image's last line
has no EOL (validated against the original; else PATCH_CONFLICT) and, when
that line is retained as context with output following, it receives the
file's EOL style so lines are never concatenated; after a "+" line it emits
that line with no terminator. A marker after a line that is not the last of
its image -> INVALID_PATCH_FORMAT. Both markers may appear in one hunk.

VERIFICATION (D7)
=================
After os.replace: re-read bytes; must equal the intended bytes exactly.
Additionally for replace: needle count (EOL-adapted) in the new content ==
old count - replacements + (replacements * new_string.count(old_string)),
and new_string present. For apply_patch: every '+' line present. Any failure -> attempt an atomic restore of the ORIGINAL bytes
(re-verify) and return VERIFICATION_FAILED with restored: true|false. Any
failed op leaves the file byte-identical to before (except externally-caused
STALE_CONTENT, where the external change stays). Unexpected exceptions ->
IO_ERROR with the exception message only.

RESULT ENVELOPE (D8)
====================
Success: success:true, operation, path, strategy_used (exact|normalized|fuzzy|
lines|patch|insert), similarity? (fuzzy), indentation_adjusted? (normalized/fuzzy),
replacements? (replace), hunks_applied? (patch), patch_offsets?,
lines_added, lines_removed, affected_ranges:[{start_line,end_line}] (1-based
NEW-file coords for EVERY operation — the lines the replacement now
occupies; for an empty replacement (deletion) the range brackets the
deletion point per the F2 convention), matched_ranges:[{start_line,end_line}]
(1-based OLD-file coords of what was matched/removed; insert ⇒ [];
replace ⇒ every replaced block under replace_all; apply_patch ⇒ each
hunk's pre-image range with applied offset — old_count>0 ⇒
{L,L+old_count-1}, old_count==0 ⇒ bracket {max(1,L),min(n,L+1)};
replace_lines/delete ⇒ {start_line,end_line}), hash_before, hash_after
(sha256 hex of raw bytes), bom?:true, trailing_newline_added?:true, message.

Error: success:false, error:<CODE>, message, path, match_count?, candidates?,
best_similarity?, best_range?, strategies_tried?, suggested_actions:[...],
file_hash?. Codes: INVALID_PARAMS, INVALID_PATH, FILE_NOT_FOUND, NOT_A_FILE,
INVALID_ENCODING, OLD_STRING_NOT_FOUND, AMBIGUOUS_MATCH, INVALID_LINE_RANGE,
PATCH_CONFLICT, INVALID_PATCH_FORMAT, STALE_CONTENT, FUZZY_SCAN_LIMIT, REFUSED,
VERIFICATION_FAILED, IO_ERROR.

suggested_actions = concrete re-call hints ("re-call with match_mode='normalized'",
"lower min_similarity explicitly (currently 0.90)", "provide complete lines",
"use operation='replace_lines' with start_line/end_line", "re-read the file;
expected_hash mismatch").

PATH RULES
==========
_resolve_within_workdir (unchanged): absolute paths allowed without
containment; relative paths via WorkspaceGuard. Prompt-artifact guard
_check_prompt_artifact_write (unchanged): REFUSED for versioned prompt
artifacts under agents/<name>/*.md.
"""

