"""Ephemeral router (Phase 2 T2.1b — design.md §2.1/§2.2).

Routes `.agents/` writes of EPHEMERAL-class shapes into the `.ephemeral/`
mirror.  The redirect is ACTIVE only under BL-1's ONE activation set —
the SAME predicate the Phase-1 leak gate implements:

  (i)   the ``.agents`` anchor's parent is the REPOSITORY ROOT
        (``git -C <anchor parent> rev-parse --show-toplevel``, cached
        once per anchor-parent per process), AND
  (ii)  that root ``.gitignore`` carries the exact ``/.ephemeral/`` line.

The predicate is NOT re-implemented here: it is imported from
``daemon.services.ephemeral_leak_gate.checkout_is_adopting`` (the gate
OWNS it).  Absent EITHER condition ⇒ NO redirect ⇒ DURABLE (status quo).

Manifest resolution is per-root cached (invalidated by the project
manifest's ``(mtime_ns, size)``) and a BROKEN project layer routes
NOTHING (all durable) — the default layer never rescues routing.

Kill-switch: ``ENSEMBLE_EPHEMERAL_REDIRECT`` — read ONCE at boot from
the PROCESS env (``daemon.config``).  Exactly ``"0"`` ⇒ router OFF;
every other value ⇒ ON (garbage values are ON + a startup ERROR naming
the literal — the parsing table lives in ``daemon.config``).
"""
from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePath

from daemon.services.ephemeral_leak_gate import checkout_is_adopting
from daemon.services.ephemeral_manifest import (
    ManifestError,
    classify_path_detailed,
    load_default_manifest,
    load_manifest_cached,
)

logger = logging.getLogger(__name__)

#: First-segment anchor name (design.md §2.2).
ANCHOR = ".agents"
#: Mirror root name (design.md §2.2 — the mirror rule).
MIRROR_DIR = ".ephemeral"

GIT_TIMEOUT_S = 5.0


# ── the decision ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RouteDecision:
    """The outcome of routing one write path.

    ``original`` is the resolved path the caller asked about; ``final`` is
    the path to actually write (== ``original`` unless redirected);
    ``class_id``/``durability`` carry the manifest verdict (``class_id``
    is None for unmatched/un-anchored paths); ``manifest_token`` is the
    per-root manifest version token; ``reason`` states WHY in one line.
    """

    original: Path
    final: Path
    class_id: str | None
    durability: str
    manifest_token: str
    redirected: bool
    reason: str


# ── repo-root derivation (cached once per anchor-parent per process) ────────


_REPO_ROOT_CACHE: dict[str, str | None] = {}


def _git_repo_root(anchor_parent: str) -> str | None:
    """``git -C <anchor parent> rev-parse --show-toplevel`` (cached).

    Not-a-git-repo (or git failure/timeout) ⇒ None ⇒ no redirect
    (design.md §2.2 — "not-a-git-repo ⇒ no redirect").
    """
    cached = _REPO_ROOT_CACHE.get(anchor_parent)
    if cached is not None or anchor_parent in _REPO_ROOT_CACHE:
        return cached
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=anchor_parent,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
        )
        root = proc.stdout.strip() if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        root = None
    _REPO_ROOT_CACHE[anchor_parent] = root
    return root


def reset_repo_root_cache() -> None:
    """Test seam ONLY (no runtime toggle exists — leader L2)."""
    _REPO_ROOT_CACHE.clear()


# ── the anchor / mirror geometry ────────────────────────────────────────────


def split_anchor(resolved_path) -> tuple[Path, Path] | None:
    """``(anchor_parent, rest_relative)`` for the OUTERMOST ``.agents``.

    ``rest_relative`` is the path's segments after the anchor, relative
    to the anchor's parent.  None when the path carries no anchor.
    """
    p = Path(os.path.realpath(str(resolved_path)))
    parts = p.parts
    try:
        idx = parts.index(ANCHOR)
    except ValueError:
        return None
    anchor_parent = Path(*parts[: idx + 1]).parent
    rest = Path(*parts[idx + 1:]) if len(parts) > idx + 1 else Path("")
    return anchor_parent, rest


def mirror_path_for(resolved_path) -> Path | None:
    """The mirror path ``<anchor parent>/.ephemeral/<rest>`` — or None.

    Manifest-INDEPENDENT (the read side and the COW seed use this); the
    caller decides activation.
    """
    split = split_anchor(resolved_path)
    if split is None:
        return None
    anchor_parent, rest = split
    if str(rest) == "":
        return anchor_parent / MIRROR_DIR
    return anchor_parent / MIRROR_DIR / rest


def _classify_for_root(root: str, resolved_path) -> tuple[str, str | None, bool, str, bool]:
    """``(durability, class_id, pending, token, broken)`` for a ROOT-anchored path.

    A broken project layer routes NOTHING: every path is durable, the
    token names the broken project layer loudly.
    """
    merged, broken, token = load_manifest_cached(root)
    if broken or merged is None:
        return "durable", None, False, token, True
    try:
        durability, class_id, pending = classify_path_detailed(resolved_path, merged)
    except ManifestError:
        # An ambiguous vocabulary must not silently pick a winner: degrade
        # to route-nothing (durable) and surface the token loudly.
        return "durable", None, False, token + " [ambiguous tie: routed durable]", True
    return durability, class_id, pending, token, False


def _redirect_enabled() -> bool:
    """The kill-switch arm (lazy import — the parsing table lives in
    ``daemon.config``; read ONCE per process from the PROCESS env)."""
    try:
        from daemon.config import ephemeral_redirect_enabled

        return ephemeral_redirect_enabled()
    except Exception as exc:  # defensive: never fail a WRITE over the switch
        logger.error(
            "ephemeral_router: kill-switch state unavailable (%s: %s) — "
            "treating the router as ON (the ROUTER is a convenience and "
            "fails open; the LEAK GATE stays enforcing independently)",
            type(exc).__name__,
            exc,
        )
        return True


# ── the router ──────────────────────────────────────────────────────────────


def route_write_path(resolved_path, *, repo_root=None) -> RouteDecision:
    """Route one WRITE path (post-resolve hook entry point).

    Ephemeral-class ``.agents/`` path under a ROOT anchor in an ADOPTING
    checkout ⇒ mirror ``<repo>/.ephemeral/<rest>``.  Everything else —
    durable class, nested anchor, non-adopting checkout, kill-switch off,
    broken manifest — keeps the write exactly where it was aimed.
    """
    original = Path(os.path.realpath(str(resolved_path)))
    split = split_anchor(original)
    if split is None:
        return RouteDecision(
            original=original,
            final=original,
            class_id=None,
            durability="durable",
            manifest_token=_no_anchor_token(),
            redirected=False,
            reason="no .agents anchor — not classified (durable)",
        )
    anchor_parent, rest = split

    # Root-anchor rule (§2.2): the anchor's parent must be the repository
    # root.  The git-derived root is authoritative; ``repo_root`` (when
    # the caller supplies one) is the fallback when git cannot answer.
    git_root = _git_repo_root(str(anchor_parent))
    effective_root = git_root or (str(repo_root) if repo_root is not None else None)
    if effective_root is None or str(anchor_parent) != os.path.realpath(effective_root):
        return RouteDecision(
            original=original,
            final=original,
            class_id=None,
            durability="durable",
            manifest_token=_no_anchor_token(),
            redirected=False,
            reason=(
                "nested .agents anchor — parent is not the repository root "
                "(unmatched ⇒ durable)"
            ),
        )

    if not checkout_is_adopting(effective_root):
        return RouteDecision(
            original=original,
            final=original,
            class_id=None,
            durability="durable",
            manifest_token=_no_anchor_token(),
            redirected=False,
            reason=(
                "non-adopting checkout — root .gitignore lacks the "
                "/.ephemeral/ line (unmatched ⇒ durable)"
            ),
        )

    durability, class_id, _pending, token, broken = _classify_for_root(
        effective_root, original
    )
    if broken:
        return RouteDecision(
            original=original,
            final=original,
            class_id=class_id,
            durability="durable",
            manifest_token=token,
            redirected=False,
            reason="broken project manifest — routing disabled (all durable)",
        )
    if durability != "ephemeral":
        return RouteDecision(
            original=original,
            final=original,
            class_id=class_id,
            durability=durability,
            manifest_token=token,
            redirected=False,
            reason=f"class={class_id or 'unmatched'} is durable — no redirect",
        )

    if not _redirect_enabled():
        return RouteDecision(
            original=original,
            final=original,
            class_id=class_id,
            durability=durability,
            manifest_token=token,
            redirected=False,
            reason=(
                "redirect off (operator acknowledgement via "
                "ENSEMBLE_EPHEMERAL_REDIRECT=0) — writing where aimed"
            ),
        )

    mirror = mirror_path_for(original)
    if mirror is None:  # pragma: no cover - geometry is checked above
        return RouteDecision(
            original=original,
            final=original,
            class_id=class_id,
            durability=durability,
            manifest_token=token,
            redirected=False,
            reason="mirror geometry unavailable — writing where aimed",
        )
    return RouteDecision(
        original=original,
        final=mirror,
        class_id=class_id,
        durability=durability,
        manifest_token=token,
        redirected=True,
        reason=f"class={class_id} is ephemeral — mirrored under .ephemeral/",
    )


def _no_anchor_token() -> str:
    try:
        dv = load_default_manifest().get("version", "?")
        return f"manifest=default:{dv}+project:none"
    except Exception:  # pragma: no cover - defensive
        return "manifest=unavailable"


# ── the read side (T2.3) ────────────────────────────────────────────────────


def shadow_candidate(resolved_path, *, repo_root=None) -> Path | None:
    """The read-side mirror candidate for ``resolved_path``.

    Manifest-INDEPENDENT geometry; ACTIVE only under the SAME BL-1
    predicate (root anchor + adopting checkout).  In a non-adopting
    checkout the read side NEVER consults a mirror (returns None).  The
    kill-switch arms this too: router OFF ⇒ no shadowing (reads are
    byte-identical to the pre-lane behaviour).
    """
    split = split_anchor(resolved_path)
    if split is None:
        return None
    anchor_parent, rest = split
    git_root = _git_repo_root(str(anchor_parent))
    effective_root = git_root or (str(repo_root) if repo_root is not None else None)
    if effective_root is None or str(anchor_parent) != os.path.realpath(effective_root):
        return None
    if not checkout_is_adopting(effective_root):
        return None
    if not _redirect_enabled():
        return None
    return mirror_path_for(resolved_path)


def classify_at(path, *, repo_root=None) -> tuple[str, str | None, bool, str]:
    """Classify with the per-root manifest (durability, class_id, pending, token)."""
    split = split_anchor(path)
    if split is None:
        return "durable", None, False, _no_anchor_token()
    anchor_parent, _rest = split
    git_root = _git_repo_root(str(anchor_parent))
    effective_root = git_root or (str(repo_root) if repo_root is not None else None)
    if effective_root is None:
        merged, _broken, token = None, False, _no_anchor_token()
        durability, class_id, pending = classify_path_detailed(path, load_default_manifest())
        return durability, class_id, pending, token
    durability, class_id, pending, token, _broken = _classify_for_root(
        effective_root, path
    )
    return durability, class_id, pending, token
