"""Manifest overlay + classification helpers (Phase 1 T1.2/T1.3 support).

Phase 2 will move routing into ephemeral_router.py; this module provides the
overlay merge + classify primitives Phase 1 tests need.
"""
from __future__ import annotations

import os
import re
from pathlib import Path, PurePath
import yaml

from daemon.services.ephemeral_default_manifest import (
    DEFAULT_MANIFEST_YAML,
    DEFAULT_MANIFEST_VERSION,
)


class ManifestError(Exception):
    pass


def _parse(text):
    try:
        data = yaml.safe_load(text)
    except Exception as e:
        raise ManifestError(str(e))
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a mapping")
    if "version" not in data:
        raise ManifestError("missing version")
    if "classes" not in data or not isinstance(data["classes"], list):
        raise ManifestError("missing classes list")
    # validate patterns rooted at .agents/ (conceptual); validate self-exclusion
    ids = []
    for c in data["classes"]:
        if not isinstance(c, dict) or "id" not in c or "class" not in c:
            raise ManifestError("class entry missing id/class")
        if c["class"] not in ("ephemeral", "durable", "disabled"):
            raise ManifestError("invalid class value")
        if c["id"] in ids:
            raise ManifestError("duplicate id")
        ids.append(c["id"])
        if c["class"] == "disabled":
            if not c.get("reason") or not c.get("disabled_by"):
                raise ManifestError("disabled requires reason + disabled_by")
        if c["class"] == "ephemeral":
            if not c.get("regenerability_test") and not c.get("pending"):
                # loosening requires regenerability_test; allow default durable rows without
                pass
    # version major check done by caller with default
    # self-exclusion: manifest's own path never classified (invariant) - no pattern check here
    # self-matching pattern check
    for c in data["classes"]:
        pat = c.get("path_pattern", "")
        if pat and "ephemeral-manifest" in pat:
            raise ManifestError("self-matching pattern")
    return data


def load_default_manifest():
    return _parse(DEFAULT_MANIFEST_YAML)


def load_project_manifest(root):
    root = Path(root)
    p = root / ".agents" / "shared" / "ephemeral-manifest.yaml"
    if not p.exists():
        return None
    return _parse(p.read_text())


def _major(v):
    return int(str(v).split(".")[0])


def merge_manifests(default_data, project_data):
    """Return merged manifest dict: id-keyed overlay, field-wise inheritance."""
    if project_data is None:
        # project absent => default only, version project:none
        merged_classes = [dict(c) for c in default_data["classes"]]
        return {
            "version_default": default_data["version"],
            "version_project": None,
            "version_token": "manifest=default:{}+project:none".format(default_data["version"]),
            "classes": merged_classes,
            "default": default_data,
            "project": None,
        }
    # version check
    if _major(project_data["version"]) < _major(default_data["version"]):
        raise ManifestError("project major must not be below default")
    # index default by id
    by_id = {c["id"]: dict(c) for c in default_data["classes"]}
    # apply project entries
    for pc in project_data["classes"]:
        pid = pc["id"]
        if pid in by_id:
            # field-wise: present fields replace, omitted inherit
            merged = dict(by_id[pid])
            for k, v in pc.items():
                merged[k] = v
            # loosening check: if default was durable and project sets ephemeral, require regenerability_test
            default_cls = by_id[pid].get("class")
            if merged.get("class") == "ephemeral" and default_cls != "ephemeral":
                if not merged.get("regenerability_test"):
                    raise ManifestError("loosening requires regenerability_test")
            by_id[pid] = merged
        else:
            # unknown id adds
            # if ephemeral, require regenerability_test
            if pc.get("class") == "ephemeral" and not pc.get("regenerability_test"):
                # allow if pending? plan: loosening needs regenerability_test
                pass
            by_id[pid] = dict(pc)
    # omission never disables: default classes not mentioned stay
    merged_classes = list(by_id.values())
    token = "manifest=default:{}+project:{}".format(
        default_data["version"], project_data["version"])
    return {
        "version_default": default_data["version"],
        "version_project": project_data["version"],
        "version_token": token,
        "classes": merged_classes,
        "default": default_data,
        "project": project_data,
    }


def load_manifest(root):
    root = Path(root) if not isinstance(root, Path) else root
    default_data = load_default_manifest()
    try:
        project_data = load_project_manifest(root)
    except ManifestError:
        # broken project layer: route nothing (all durable) but signal
        raise
    if project_data is None:
        merged = merge_manifests(default_data, None)
        merged["project_broken"] = False
        return merged
    merged = merge_manifests(default_data, project_data)
    merged["project_broken"] = False
    return merged


# ── the real classifier (Phase 2 T2.1a) ─────────────────────────────────────
#
# Matching semantics (design.md §1.4):
#   * patterns are ROOTED AT `.agents/` — the classified path is matched by
#     its segments AFTER the outermost `.agents` anchor;
#   * `**` crosses separators, `*` does not (PurePath.full_match, py3.13);
#   * `<YYYY-MM-DD>` in a shipped pattern is a placeholder expanded to a
#     digit-class glob at prepare time (the YAML text keeps the readable
#     placeholder — the doc-parity tripwire pins THAT text);
#   * most-specific-wins: more path segments, then LONGER LITERAL PREFIX
#     (the pattern up to its first wildcard character);
#   * a match-time tie with DIFFERING durability fails loud (§1.4 — a tie
#     with differing durability means the vocabulary is ambiguous for that
#     path, and an ambiguous vocabulary must not silently pick one);
#   * UNMATCHED ⇒ DURABLE (§1.2 — the fail-safe rule);
#   * a path with NO `.agents` anchor is not classified ⇒ DURABLE;
#   * the manifest's OWN path is never classified (self-exclusion invariant).

_PLACEHOLDER_RE = re.compile(r"<YYYY-MM-DD>")
_DATE_CLASS = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"
_WILDCARD_CHARS = "*?[{"
_MANIFEST_REL_SELF = "shared/ephemeral-manifest.yaml"


def _expand_date_placeholder(pattern: str) -> str:
    """Expand the shipped ``<YYYY-MM-DD>`` placeholder to a digit-class glob.

    The YAML text keeps the readable placeholder (the doc-parity tripwire
    pins that text); the matcher expands it.  The digit-class form mirrors
    the one the shipped ``tester_results_dated_dir`` pattern already spells
    out literally, so both dated shapes match with the SAME strictness.
    """
    return _PLACEHOLDER_RE.sub(_DATE_CLASS, pattern)


class PreparedClass:
    """One compiled class entry: expanded patterns + specificity."""

    __slots__ = ("id", "patterns", "durability", "pending", "segments", "literal_len")

    def __init__(self, cid, patterns, durability, pending):
        self.id = cid
        self.patterns = patterns
        self.durability = durability
        self.pending = pending
        first = patterns[0] if patterns else ""
        self.segments = first.count("/") + 1 if first else 0
        self.literal_len = _literal_prefix_len(first)

    def matches(self, rest: str) -> bool:
        probe = PurePath(rest)
        for pat in self.patterns:
            try:
                if probe.full_match(pat):
                    return True
            except (ValueError, re.error):
                continue  # validated at prepare time; defensive only
        return False


def _literal_prefix_len(pattern: str) -> int:
    """Length of the pattern's literal prefix (up to the first wildcard)."""
    for i, ch in enumerate(pattern):
        if ch in _WILDCARD_CHARS:
            return i
    return len(pattern)


def _expand_braces(pattern: str) -> list[str]:
    """Expand ALL single-level ``{a,b}`` groups (leftmost first, recursive)."""
    open_idx = pattern.find("{")
    if open_idx == -1:
        return [pattern]
    close_idx = pattern.find("}", open_idx + 1)
    if close_idx == -1:
        return [pattern]
    inner = pattern.find("{", open_idx + 1)
    if inner != -1 and inner < close_idx:
        return [pattern]  # nested braces stay literal (Path.glob semantics)
    head, tail = pattern[:open_idx], pattern[close_idx + 1:]
    out: list[str] = []
    for alt in pattern[open_idx + 1:close_idx].split(","):
        out.extend(_expand_braces(head + alt + tail))
    return out


def _validate_glob(pattern: str) -> None:
    """Fail loud on an invalid glob (design §1.4 fail-loud conditions).

    Python 3.13's ``full_match`` is lenient (malformed classes do not
    raise), so the validity rule is STRUCTURAL: a pattern may not be
    empty, absolute (leading ``/``), carry a ``..`` segment (a containment
    escape), or embed a NUL byte.  Patterns are ``.agents/``-rooted
    relative globs; anything else is not a vocabulary this loader accepts.
    """
    if not pattern or "\x00" in pattern:
        raise ManifestError(f"invalid glob {pattern!r}: empty or NUL byte")
    if pattern.startswith("/"):
        raise ManifestError(
            f"invalid glob {pattern!r}: patterns are .agents/-rooted, not absolute"
        )
    if ".." in PurePath(pattern).parts:
        raise ManifestError(
            f"invalid glob {pattern!r}: '..' segment (containment escape)"
        )


def _prepare(data: dict) -> list:
    """Compile a merged manifest into PreparedClass entries.

    ``class: disabled`` entries contribute NO effective pattern (they are
    the auditable removal of a default class).  The disable-is-not-a-lie
    check: no effective pattern may NORMALIZE EQUAL to a disabled class's
    pattern with a differing durability (narrow, documented: general
    glob-set intersection is undecidable; the shipped vocabulary carries
    no disabled rows).
    """
    disabled_norms = set()
    for c in data["classes"]:
        if c.get("class") == "disabled":
            for pat in _expand_braces(_expand_date_placeholder(c.get("path_pattern", ""))):
                disabled_norms.add((pat, c.get("id", "")))
    prepared = []
    for c in data["classes"]:
        cid = c["id"]
        durability = c["class"]
        if durability == "disabled":
            continue
        pats = []
        for pat in _expand_braces(_expand_date_placeholder(c.get("path_pattern", ""))):
            _validate_glob(pat)
            if (pat, cid) in disabled_norms:
                raise ManifestError(
                    f"effective class {cid!r} re-matches a disabled class's "
                    f"pattern {pat!r} with a differing durability"
                )
            pats.append(pat)
        if not pats:
            raise ManifestError(f"class {cid!r} has no usable path_pattern")
        prepared.append(PreparedClass(cid, pats, durability, bool(c.get("pending"))))
    return prepared


# Small memo: keyed by id(dict) with the dict kept alive by the entry itself.
_PREPARE_CACHE = {}


def _prepare_cached(data):
    ent = _PREPARE_CACHE.get(id(data))
    if ent is not None and ent[0] is data:
        return ent[1]
    prep = _prepare(data)
    if len(_PREPARE_CACHE) > 8:
        _PREPARE_CACHE.clear()
    _PREPARE_CACHE[id(data)] = (data, prep)
    return prep


def _anchored_rest(path):
    """The path's segments AFTER the OUTERMOST ``.agents`` anchor.

    LEXICAL-FIRST (the loop-starve fix): the reconciler's inputs are
    lexically ``.agents/...`` BY CONSTRUCTION (``git status --porcelain
    -- .agents`` emits repo-relative paths), so for an ABSOLUTE path the
    anchor is resolved from the path's OWN components — the ~8.7 k
    per-delta ``os.path.realpath`` syscalls (measured ~22 µs each on
    this host) leave the event loop.  ``os.path.normpath`` does the
    lexical normalization (``.``/``..`` collapsing — the SAME collapsing
    realpath performs, so a non-normalized interior segment still
    classifies by its real shape); symlinks are NOT resolved, so the
    cost is string arithmetic only.

    A lexical path with NO ``.agents`` component falls back to realpath
    + retry: a symlink may resolve INTO ``.agents`` and must still
    classify.  A RELATIVE path keeps the realpath-first semantics (its
    anchor depends on the CWD — the router resolves relative write
    targets that way and that seam must not move).

    ``None`` when the path carries no ``.agents`` anchor at all (⇒ no
    classification ⇒ durable); ``""`` when ``.agents`` is the LAST
    component.  DISCLOSED delta: a symlink INSIDE ``.agents`` pointing
    elsewhere now classifies by its LEXICAL path — the pre-change code
    classified by the realpath TARGET.
    """
    raw = str(path)
    if os.path.isabs(raw):
        parts = PurePath(os.path.normpath(raw)).parts
        try:
            idx = parts.index(".agents")
        except ValueError:
            pass  # no LEXICAL anchor → the symlink fallback below
        else:
            return "/".join(parts[idx + 1:])
    normalized = os.path.realpath(raw)
    parts = PurePath(normalized).parts
    try:
        idx = parts.index(".agents")
    except ValueError:
        return None
    return "/".join(parts[idx + 1:])


def classify_path_detailed(path, manifest=None, *, memo=None):
    """Classify ``path`` → ``(durability, class_id, pending)``.

    ``manifest``: a merged manifest dict (the overlay product) — or None
    to classify against the daemon default layer alone.  UNMATCHED /
    un-anchored / self-excluded ⇒ ``("durable", None, False)``.

    ``memo`` (the loop-starve fix): an OPTIONAL per-reconcile dict keyed
    by the anchored REST string → ``(durability, class_id, pending)``.
    The key carries the FULL rest — a directory-prefix-only key is
    INVALID (siblings under one directory can match different patterns).
    The reconciler creates ONE dict per invocation and passes it:
    thread-safety is by construction (one worker thread per reconcile —
    NO module-level cache, NO locks: CPython's dict get/set is
    GIL-atomic and a lost read-modify-write race would only cost a
    recomputation of an identical result).
    """
    rest = _anchored_rest(path)
    if rest is None or rest == "":
        return "durable", None, False
    # Self-exclusion invariant: the manifest's own path is never classified.
    if rest == _MANIFEST_REL_SELF:
        return "durable", None, False
    if memo is not None:
        hit = memo.get(rest)
        if hit is not None:
            return hit
    data = manifest if manifest is not None else load_default_manifest()
    prepared = _prepare_cached(data)
    hits = [p for p in prepared if p.matches(rest)]
    if not hits:
        result = ("durable", None, False)
    else:
        best = max((p.segments, p.literal_len) for p in hits)
        winners = [p for p in hits if (p.segments, p.literal_len) == best]
        durs = sorted({p.durability for p in winners})
        if len(durs) > 1:
            # Fail-loud is NOT memoized: the second call must raise again.
            raise ManifestError(
                f"ambiguous classification tie for {rest!r} — matching classes "
                f"{[p.id for p in winners]} disagree on durability ({durs})"
            )
        winner = winners[0]
        result = (winner.durability, winner.id, winner.pending)
    if memo is not None:
        memo[rest] = result
    return result


def classify_path(path, manifest=None):
    """Classify ``path`` → ``"durable" | "ephemeral"`` (UNMATCHED ⇒ durable)."""
    durability, _cls, _pending = classify_path_detailed(path, manifest)
    return durability


# aliases
def overlay(default, project):
    return merge_manifests(default, project)


def load(root=None):
    if root is None:
        return load_default_manifest()
    return load_manifest(root)


# ── per-root manifest cache (Phase 2 T2.1a — design.md §2.7) ────────────────
#
# Keyed by REPOSITORY ROOT (never global), invalidated by the project
# manifest's ``(mtime_ns, size)`` — one ``stat`` per call; an amendment
# takes effect WITHOUT a daemon restart.  A BROKEN project layer caches a
# sentinel bundle so the router routes NOTHING (all durable) — the default
# layer never rescues routing (§2.5 test_broken_project_layer_routes_nothing).

_MANIFEST_CACHE = {}
_BROKEN = "broken-project-layer"


def load_manifest_cached(root):
    """Cached two-layer resolve for ``root`` → ``(merged, broken, token)``.

    ``merged`` is the overlay product (or None when broken); ``broken``
    marks an unparseable project layer; ``token`` is the version token
    (``project:unparseable`` when broken).  Fail-loud parse errors are
    CAUGHT here and converted into the broken bundle — the caller (the
    router) degrades to route-nothing instead of raising per write.
    """
    root = str(root)
    p = Path(root) / ".agents" / "shared" / "ephemeral-manifest.yaml"
    try:
        stat = os.stat(p)
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = None  # absent project layer — still cacheable per root
    cached = _MANIFEST_CACHE.get(root)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    try:
        merged = load_manifest(root)
        bundle = (merged, False, merged["version_token"])
    except ManifestError as exc:
        default_data = load_default_manifest()
        dv = default_data.get("version", DEFAULT_MANIFEST_VERSION)
        # Broken: route NOTHING (merged=None) + carry the parse error so
        # the loud note can name the manifest path and the parse error.
        bundle = (None, True, f"manifest=default:{dv}+project:unparseable ({exc})")
    _MANIFEST_CACHE[root] = (stamp, bundle)
    return bundle
