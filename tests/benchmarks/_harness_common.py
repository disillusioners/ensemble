"""Shared, host-path-free utilities for the token-cost benchmark harnesses.

Both ``measure_tokens.py`` (Phase 0/1a) and ``measure_output_tokens.py``
(Phase 1b) import this module. It owns the four things that were previously
hand-copied between them:

1. tree-root resolution (from the harness file's own location, never an env var);
2. stale-tree-prefix derivation — **fail-closed** (M3): a structural failure is
   an exception, never an empty tuple that silently disables the fence;
3. the estimator/basis stamp — one helper instead of ~10 hand copies;
4. receipt path relativization + residual absolute-path stripping (B4): a
   committed receipt never carries an absolute host path.

Import discipline: this module is imported BY PATH by both harnesses (the unit
test loads ``measure_output_tokens.py`` via importlib), so it must be
self-contained and importable from the harnesses' own directory.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

TREE_ROOT_PLACEHOLDER = "<tree-root>"
STALE_TREE_PLACEHOLDER = "<stale-tree>"

ESTIMATOR_LABEL = "tiktoken 0.12.0"
BASES: tuple[str, ...] = ("cl100k_base", "o200k_base")


class StalePrefixDerivationError(RuntimeError):
    """The worktree's git metadata could not be read — the fence MUST refuse."""


def resolve_tree_root(harness_file: str | Path, levels: int = 2) -> Path:
    """Resolve the tree root from the harness file, not from the ambient env."""
    return Path(harness_file).resolve().parents[levels]


def derive_stale_tree_prefixes(repo_root: Path) -> tuple[str, ...]:
    """Derive the stale main checkout from THIS worktree's own ``.git`` pointer.

    A worktree's ``.git`` is a FILE containing ``gitdir: <admin path>``; the
    main checkout is three levels up from that admin path. In a plain clone
    ``.git`` is a directory and there is no stale sibling — empty tuple.

    M3 — FAIL CLOSED: any structural failure (unreadable ``.git``, empty or
    malformed pointer, too-shallow admin path, unresolvable path) raises
    ``StalePrefixDerivationError``. The old code returned ``()`` on OSError /
    IndexError, which silently disabled the import fence.
    """
    root = Path(repo_root).resolve()
    marker = root / ".git"
    if not marker.exists():
        return ()  # no git metadata at all — nothing to derive
    if not marker.is_file():
        return ()  # a plain clone's .git DIRECTORY — no stale sibling
    try:
        content = marker.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise StalePrefixDerivationError(
            f"cannot read {marker}: {type(exc).__name__}: {exc} — refusing to run unfenced"
        ) from exc
    if not content.startswith("gitdir:"):
        return ()  # not a worktree pointer
    target = content.split(":", 1)[1].strip()
    if not target:
        raise StalePrefixDerivationError(f"empty gitdir pointer in {marker} — refusing to run unfenced")
    try:
        gitdir = Path(target)
        if not gitdir.is_absolute():
            gitdir = (marker.parent / gitdir).resolve()
        main_checkout = gitdir.parents[2]
        resolved = str(main_checkout.resolve())
    except (OSError, IndexError, ValueError, RuntimeError) as exc:
        raise StalePrefixDerivationError(
            f"malformed gitdir pointer {target!r} in {marker}: "
            f"{type(exc).__name__}: {exc} — refusing to run unfenced"
        ) from exc
    if not resolved or resolved == str(root):
        return ()
    return (resolved,)


def estimator_stamp(**extra: Any) -> dict[str, Any]:
    """The ONE estimator/basis stamp for every figure in a receipt."""
    return {
        "estimator": ESTIMATOR_LABEL,
        "basis": " + ".join(BASES),
        **extra,
    }


def relativize_path(value: str, repo_root: Path) -> str:
    """Absolute path -> repo-relative POSIX string; the root itself -> ``.``."""
    root = Path(repo_root).resolve()
    path = Path(value)
    if not path.is_absolute():
        return value
    try:
        rel = path.resolve().relative_to(root)
    except ValueError:
        return f"{TREE_ROOT_PLACEHOLDER}/{path.name}"
    return "." if str(rel) == "." else rel.as_posix()


def strip_absolute_paths(
    obj: Any,
    repo_root: Path,
    *,
    stale_prefixes: tuple[str, ...] = (),
    placeholder: str = TREE_ROOT_PLACEHOLDER,
) -> Any:
    """Recursively remove absolute host paths from a receipt payload.

    Paths UNDER the repo root become repo-relative; a stale prefix becomes a
    fixed label; any other absolute path keeps only its tail behind the
    placeholder. Numbers/digests are untouched. This is defence-in-depth: the
    writer also relativizes the known path fields explicitly.
    """
    root = str(Path(repo_root).resolve())
    stale = sorted(
        (str(Path(s).resolve()) for s in stale_prefixes),
        key=len,
        reverse=True,
    )
    if isinstance(obj, str):
        text = obj
        if text == root:
            return "."
        if text.startswith(root + os.sep):
            return Path(text).resolve().relative_to(Path(root)).as_posix()
        for prefix in stale:
            if text == prefix:
                return STALE_TREE_PLACEHOLDER
            if text.startswith(prefix + os.sep):
                return STALE_TREE_PLACEHOLDER + text[len(prefix) :]
        # Embedded occurrences (prose, error messages) — longest first.
        text = text.replace(root + os.sep, "")
        text = text.replace(root, placeholder)
        for prefix in stale:
            text = text.replace(prefix + os.sep, STALE_TREE_PLACEHOLDER + "/")
            text = text.replace(prefix, STALE_TREE_PLACEHOLDER)
        if os.path.isabs(text):
            return placeholder + os.sep + text.lstrip(os.sep)
        return text
    if isinstance(obj, dict):
        return {
            key: strip_absolute_paths(value, repo_root, stale_prefixes=stale_prefixes, placeholder=placeholder)
            for key, value in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        return [
            strip_absolute_paths(value, repo_root, stale_prefixes=stale_prefixes, placeholder=placeholder)
            for value in obj
        ]
    return obj
