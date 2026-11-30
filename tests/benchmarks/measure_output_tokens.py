"""Phase 1b — per-family output-compactor measurement harness (B2, TEST-ONLY).

This is the SINGLE measurement instrument for Phase 1b. It is a NEW sibling of
``measure_tokens.py`` (the 1a harness, which is NOT rewritten). It measures the
committed output corpus in ``tests/benchmarks/fixtures/output_compactor/`` (the
manifest's entries are the count — no hard-coded file count) against
``daemon.tools._output_compactor`` (a LATER task, B4).

Contract (authoritative spec: phase1b-plan.md):
  * §6.1  the adjudicated git-resident selection (see ``selection_assertion_target``)
  * §6.3  scrub classes must be ZERO hits in the stored corpus (AC1)
  * §2    the MUST-SURVIVE marker contract (M4 — the acceptance instrument)
  * §3.1  exactly one ``compacted: N lines -> M`` marker per compacted output (M6)
  * §4    the two switches (M5)
  * §6.4  M1..M6
  * §1.5  EVERY figure is CORPUS-RELATIVE — never a fleet-level claim.

Estimator: tiktoken 0.12.0. Every figure carries BOTH ``cl100k_base`` and
``o200k_base`` and names the estimator.

Output discipline (1a R2 precedent): a NORMAL run writes NOTHING into the repo.
Use ``--output <path>`` / ``--output-dir <dir>`` for a snapshot, and the explicit
``--write-phase1b`` for the two committed receipts. The BASELINE receipt is
IMMUTABLE — overwriting it needs ``--write-phase1b --baseline --force``.

The compactor may be ABSENT at baseline time. ``--baseline`` therefore reports
the BEFORE side + corpus facts only, with an explicit note. ``--current``
REFUSES (non-zero) when the compactor cannot be imported — a vacuous green is
never emitted.

Usage (project venv, from anywhere)::

    <venv>/bin/python \
        tests/benchmarks/measure_output_tokens.py --baseline \
        --output-dir /tmp/p1b
    <venv>/bin/python \
        tests/benchmarks/measure_output_tokens.py --current \
        --output-dir /tmp/p1b --delta-output /tmp/p1b/deltas.json
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import hashlib
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

# Tree root + the shared helpers come from _harness_common (never from env).
# Insert THIS file's directory first: the unit test loads this harness by path
# via importlib, so a bare `import _harness_common` would otherwise miss it.
_HARNESS_DIR = Path(__file__).resolve().parent
if str(_HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(_HARNESS_DIR))
from _harness_common import (  # noqa: E402
    BASES,
    ESTIMATOR_LABEL,
    StalePrefixDerivationError,
    derive_stale_tree_prefixes,
    estimator_stamp,
    relativize_path,
    resolve_tree_root,
    STALE_TREE_PLACEHOLDER,
    strip_absolute_paths,
)

_REPO_ROOT = resolve_tree_root(__file__, levels=2)
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import tiktoken  # noqa: E402  (import after sys.path setup)

_ENCODINGS = {b: tiktoken.get_encoding(b) for b in BASES}
_RUNTIME_TIKTOKEN_VERSION = getattr(tiktoken, "__version__", "unknown")

PLAN_DIR = _REPO_ROOT / ".agents" / "shared" / "planning" / "token-cost-optimization"
BASELINE_RECEIPT = PLAN_DIR / "phase1b_baseline_tokens.json"
CURRENT_RECEIPT = PLAN_DIR / "phase1b_current_tokens.json"

CORPUS_DIR = _REPO_ROOT / "tests" / "benchmarks" / "fixtures" / "output_compactor"
MANIFEST_PATH = CORPUS_DIR / "manifest.json"

COMPACTOR_MODULE = "daemon.tools._output_compactor"
TAIL_TRUNCATE_MODULE = "daemon.tools._tail_truncate"
GLOBAL_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR"
FAMILY_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES"

FAMILIES: tuple[str, ...] = ("git_diff", "grep", "ls", "ls_find", "pytest", "pytest_collect")

# §6.1 AS WRITTEN — retained ONLY as the deviation reference. The leader
# adjudicated (2026-11-30) that this table wrongly included 5 install-root
# `data/evidence` files, which §6.1's own prose / plan f6 / AC1 forbid
# committing. NEVER assert against this table: assert against the rebuild below.
PLAN_61_TABLE: dict[str, Any] = {
    "files": 55,
    "bytes": 2_064_596,
    "tokens_o200k_base": 572_229,
    "per_family": {
        "git_diff": {"files": 4, "bytes": 599_899, "tokens_o200k_base": 152_299},
        "grep": {"files": 12, "bytes": 599_823, "tokens_o200k_base": 211_898},
        "ls": {"files": 1, "bytes": 3_592, "tokens_o200k_base": 1_531},
        "ls_find": {"files": 12, "bytes": 61_407, "tokens_o200k_base": 13_107},
        "pytest": {"files": 17, "bytes": 399_961, "tokens_o200k_base": 99_343},
        "pytest_collect": {"files": 9, "bytes": 399_914, "tokens_o200k_base": 94_051},
    },
}

# The adjudicated GIT-RESIDENT-ONLY selection — the assertion target.
EXPECTED_SELECTION: dict[str, Any] = {
    "files": 62,
    "bytes": 1_667_093,
    "tokens_o200k_base": 433_181,
    "tokens_cl100k_base": 428_297,
    "per_family": {
        "git_diff": {"files": 12, "bytes": 202_224, "tokens_o200k_base": 55_280},
        "grep": {"files": 11, "bytes": 599_995, "tokens_o200k_base": 169_869},
        "ls": {"files": 1, "bytes": 3_592, "tokens_o200k_base": 1_531},
        "ls_find": {"files": 12, "bytes": 61_407, "tokens_o200k_base": 13_107},
        "pytest": {"files": 17, "bytes": 399_961, "tokens_o200k_base": 99_343},
        "pytest_collect": {"files": 9, "bytes": 399_914, "tokens_o200k_base": 94_051},
    },
}
#: Any entry whose ``src`` names an install-root source is a RED (AC1).
INSTALL_ROOT_SRC_MARKERS: tuple[str, ...] = ("data_evidence", "data_reports", "wedge_captures")

# §1.5 / §8 — the initiative's old 65–85 % band is RESTATED PER FAMILY. It is
# never a headline: pytest is partly supported, git is refuted, ls/find has no
# measured basis.
PER_FAMILY_BAND: dict[str, str] = {
    "pytest": "~60-85% (PARTLY SUPPORTED — measured anatomy)",
    "pytest_collect": "~100% of the node-list payload (NO failure signal to lose)",
    "git_diff": "~3% (REFUTED as a headline — the `del` payload IS the diff)",
    "grep": "~4% without a per-file cap (cap default OFF in 1b)",
    "ls": "NO MEASURED BASIS (inventory report, not ls output)",
    "ls_find": "NO MEASURED BASIS (inventory report, not find output)",
}

CAVEAT = (
    "CORPUS-RELATIVE (plan §1.5): a test-runner corpus (62 git-resident files), "
    "NOT a fleet-relative measurement. Per-family only; the old 65-85% headline "
    "is PARTLY SUPPORTED (pytest) / REFUTED (git)."
)
CAVEAT_TAG = "[CORPUS-RELATIVE §1.5]"

# §6.3 scrub classes — re-scanned by the harness, never trusted from prose.
# Patterns are deliberately precise to avoid false positives on sha256 lines,
# long node ids and file:line references. No matched text is ever printed.
SCRUB_PATTERNS: dict[str, re.Pattern[str]] = {
    "ipv4": re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
    "credential_url": re.compile(
        r"\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s/@:]+:[^\s/@]+@[^\s]+"
    ),
    "secret_assignment": re.compile(
        r"(?i)\b(?:api[_-]?key|secret|password|passwd|token|credential|private[_-]?key)\b"
        r"\s*[:=]\s*(?!\s)(?:['\"]?)[A-Za-z0-9_\-+/]{6,}"
    ),
}
# Correction 3 — the 1a-style port classifier. A dotted token whose final
# component is a KNOWN SOURCE-FILE EXTENSION is a file:line anchor, NOT a host.
_SOURCE_EXTS: frozenset[str] = frozenset(
    {
        ".py", ".md", ".json", ".txt", ".sh", ".sql", ".ts", ".js", ".yml",
        ".yaml", ".cfg", ".ini", ".toml", ".log", ".diff", ".tsv", ".out",
        ".jsonl", ".csv", ".rst", ".html", ".css", ".xml", ".lock",
    }
)
_IPV4_LITERAL_RE = re.compile(r"(?:\d{1,3}\.){3}\d{1,3}")
# P1 — number follows a host token (localhost / IPv4 / non-source dotted token).
_HOSTISH_PORT_RE = re.compile(
    r"\b(?P<host>localhost|(?:\d{1,3}\.){3}\d{1,3}|[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+)"
    r":(?P<port>\d{2,5})\b",
    re.IGNORECASE,
)
# P2 — the word `port` immediately precedes the number (incl. `PORT=`, `port **N**`).
_P2_WORD_PORT_RE = re.compile(r"\bport\b\s*[:=]?\s*\*{0,2}\d{2,5}\b", re.IGNORECASE)
# P3 — a parenthesised bare number, scoped to a port context (after `:` or a
# port keyword). A bare `(13)` node count or `range(100)` is NOT a port.
_P3_PAREN_PORT_RE = re.compile(
    r"(?::\s*|\b(?:port|listen|bind|host)\b[^\n]{0,30})\(\d{2,5}\)", re.IGNORECASE
)
# Orphan-host — the host was already replaced by a placeholder.
_ORPHAN_HOST_RE = re.compile(
    r"<[a-z0-9_-]*(?:host|ipv4|port|pg-host)[a-z0-9_-]*>\s*:?\s*\d{2,5}\b",
    re.IGNORECASE,
)


def _host_port_scan(text: str) -> tuple[int, int]:
    """Return ``(port_hits, filtered_source_line_anchors)``.

    P1 classifies each ``host:NNNN`` match: a dotted token ending in a known
    source extension is a file:line anchor and is FILTERED (counted separately,
    never asserted as a port). P2/P3/orphan add their own hits.
    """
    hits = 0
    filtered = 0
    for match in _HOSTISH_PORT_RE.finditer(text):
        host = match.group("host")
        if host.lower() == "localhost" or _IPV4_LITERAL_RE.fullmatch(host):
            hits += 1
            continue
        final_ext = "." + host.rsplit(".", 1)[-1].lower()
        if final_ext in _SOURCE_EXTS:
            filtered += 1  # file:line source anchor — NOT a port
        else:
            hits += 1
    hits += len(_P2_WORD_PORT_RE.findall(text))
    hits += len(_P3_PAREN_PORT_RE.findall(text))
    hits += len(_ORPHAN_HOST_RE.findall(text))
    return hits, filtered


def _host_port_hits(text: str) -> int:
    return _host_port_scan(text)[0]


# Correction 2 — the Emperor's expanded scrub classes. UUID is scanned too.
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
SCRUB_SCANNERS: dict[str, Any] = {
    "ipv4": lambda t: len(SCRUB_PATTERNS["ipv4"].findall(t)),
    "credential_url": lambda t: len(SCRUB_PATTERNS["credential_url"].findall(t)),
    "secret_assignment": lambda t: len(SCRUB_PATTERNS["secret_assignment"].findall(t)),
    # host_port is the FULL P1/P2/P3/orphan classifier above; P2 and orphan are
    # folded in here (they are port classes, not separate raw-regex classes).
    "host_port": _host_port_hits,
    "uuid": lambda t: len(_UUID_RE.findall(t)),
}

MARKER_RE = re.compile(r"^compacted:\s*(\d+)\s+lines\s*->\s*(\d+)\s*$", re.MULTILINE)
EXIT_CODE_RE = re.compile(r"\bEXIT CODE:\s*-?\d+\b")


class IntegrityError(RuntimeError):
    """A committed fixture failed its §6.1 / §6.3 / digest check (AC1)."""


class ImportGuardError(RuntimeError):
    """The measured daemon module did not resolve under the harness tree."""


class CompactorCallError(RuntimeError):
    """The compactor was importable but could not be invoked."""


# ---------------------------------------------------------------------------
# Counting + figure helpers — every figure names the estimator and both bases
# ---------------------------------------------------------------------------


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def token_counts(text: str) -> dict[str, int]:
    # Corpus files legitimately contain literal token strings (e.g. a diff of
    # loader.py quoting `<|endoftext|>`). Count them as ordinary text: the
    # estimator must never refuse to count a committed fixture.
    return {
        b: len(_ENCODINGS[b].encode(text, disallowed_special=())) for b in BASES
    }


def line_counts(text: str) -> dict[str, int]:
    """Both line-count conventions.

    The corpus manifest (B1) uses ``len(text.split(chr(10)))`` == newlines+1;
    Python's ``splitlines()`` counts one fewer for a newline-terminated file.
    The plan §3.1 does not pin which one the B4 marker uses, so acceptance
    accepts either and records which matched.
    """
    return {"splitlines": len(text.splitlines()), "split_newline": len(text.split("\n"))}


def token_figure(text: str) -> dict[str, Any]:
    """A token figure carrying the estimator + basis on the figure itself."""
    return estimator_stamp(tokens=token_counts(text))


def ratio_figure(before: dict[str, int], after: dict[str, int]) -> dict[str, Any]:
    saved: dict[str, float] = {}
    for b in BASES:
        saved[b] = round(100.0 * (before[b] - after[b]) / before[b], 4) if before[b] else 0.0
    return estimator_stamp(pct_saved=saved)


def figure_obj(**kwargs: Any) -> dict[str, Any]:
    """Attach the ONE estimator/basis stamp to an arbitrary figure object."""
    return estimator_stamp(**kwargs)


# ---------------------------------------------------------------------------
# Import guard (the ENVIRONMENT FENCE — binding)
# ---------------------------------------------------------------------------


# M3 — fail closed: a derivation error is RECORDED and refused in main(); it
# never becomes an empty tuple that silently disables the import fence.
_STALE_DERIVATION_ERROR: str | None = None
try:
    STALE_TREE_PREFIXES = derive_stale_tree_prefixes(_REPO_ROOT)
except StalePrefixDerivationError as exc:
    STALE_TREE_PREFIXES = ()
    _STALE_DERIVATION_ERROR = str(exc)


def _resolved_module_file(module_name: str) -> tuple[str, Any]:
    module = importlib.import_module(module_name)
    path = getattr(module, "__file__", None)
    if not path:
        raise ImportGuardError(f"{module_name} has no __file__ (namespace package?)")
    return str(Path(path).resolve()), module


def assert_import_guard(
    expected_prefix: Path, stale_prefixes: tuple[str, ...], include_compactor: bool
) -> dict[str, Any]:
    """Fail LOUDLY unless every measured daemon module resolves under the tree.

    Component-aware via ``Path.is_relative_to`` — a sibling worktree is NOT
    "under" the main checkout just because its name shares the prefix.

    Returns a tree-resolution stamp for the snapshot.
    """
    expected = Path(expected_prefix).resolve()
    stamp: dict[str, Any] = {
        "expected_prefix": str(expected),
        "stale_prefixes": [str(Path(s).resolve()) for s in stale_prefixes],
        "modules": {},
        "passed": False,
    }
    names = [TAIL_TRUNCATE_MODULE]
    if include_compactor:
        names.append(COMPACTOR_MODULE)
    for name in names:
        try:
            resolved, _module = _resolved_module_file(name)
        except ImportError as exc:
            if name == COMPACTOR_MODULE:
                stamp["modules"][name] = {"resolved": None, "status": "absent", "error": str(exc)}
                continue
            raise ImportGuardError(f"cannot import {name}: {exc}") from exc
        path = Path(resolved)
        for stale in stale_prefixes:
            if path.is_relative_to(Path(stale).resolve()):
                raise ImportGuardError(
                    f"{name} resolved to the STALE tree {resolved!r} "
                    f"(stale prefix {stale!r}) — refusing to measure the stale main checkout"
                )
        if not path.is_relative_to(expected):
            raise ImportGuardError(
                f"{name} resolved to {resolved!r}, NOT under the harness tree {str(expected)!r} "
                f"— you are measuring a different tree than the harness you invoked"
            )
        stamp["modules"][name] = {
            "resolved": resolved,
            "sha256": sha256_bytes(path.read_bytes()),
            "status": "ok",
        }
    stamp["passed"] = True
    return stamp


# ---------------------------------------------------------------------------
# Corpus loader — §6.1 selection + per-entry digests + §6.3 scrub rescan (AC1)
# ---------------------------------------------------------------------------


def _check_selection(manifest: dict[str, Any]) -> list[str]:
    """Compare manifest.selection to the §6.1 table EXACTLY. Return mismatches."""
    mismatches: list[str] = []
    selection = manifest.get("selection")
    if not isinstance(selection, dict):
        return ["manifest.selection missing or not an object"]
    for key in ("files", "bytes", "tokens_o200k_base", "tokens_cl100k_base"):
        got = selection.get(key)
        want = EXPECTED_SELECTION[key]
        if got != want:
            mismatches.append(f"selection.{key}: expected {want}, got {got}")
    families = selection.get("per_family")
    if not isinstance(families, dict):
        return mismatches + ["selection.per_family missing or not an object"]
    if set(families) != set(EXPECTED_SELECTION["per_family"]):
        mismatches.append(
            "selection.per_family keys: expected "
            f"{sorted(EXPECTED_SELECTION['per_family'])}, got {sorted(families)}"
        )
    for fam, want in EXPECTED_SELECTION["per_family"].items():
        got = families.get(fam)
        if not isinstance(got, dict):
            mismatches.append(f"selection.per_family.{fam}: missing")
            continue
        for key, expected_val in want.items():
            if got.get(key) != expected_val:
                mismatches.append(
                    f"selection.per_family.{fam}.{key}: expected {expected_val}, got {got.get(key)}"
                )
    # Internal consistency for the fields §6.1 does not pin (cl100k totals).
    o200k_sum = sum(f.get("tokens_o200k_base", 0) for f in families.values())
    files_sum = sum(f.get("files", 0) for f in families.values())
    bytes_sum = sum(f.get("bytes", 0) for f in families.values())
    if o200k_sum != EXPECTED_SELECTION["tokens_o200k_base"]:
        mismatches.append(f"per_family o200k sum {o200k_sum} != table total")
    if files_sum != EXPECTED_SELECTION["files"]:
        mismatches.append(f"per_family files sum {files_sum} != table total")
    if bytes_sum != EXPECTED_SELECTION["bytes"]:
        mismatches.append(f"per_family bytes sum {bytes_sum} != table total")
    cl_sum = sum(f.get("tokens_cl100k_base", 0) for f in families.values())
    if selection.get("tokens_cl100k_base") is not None and cl_sum != selection["tokens_cl100k_base"]:
        mismatches.append(f"per_family cl100k sum {cl_sum} != selection.total cl100k")
    return mismatches


def _git_tracked(source_path: str) -> tuple[bool | None, str]:
    """Read-only ``git ls-files --error-unmatch`` against the harness tree.

    No DB, no network. Returns ``(None, reason)`` when the probe itself fails
    (treated as UNKNOWN, never as a pass); ``(True/False, "")`` otherwise.
    """
    if not source_path:
        return None, "empty source_path"
    try:
        proc = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", source_path],
            cwd=str(_REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"git probe failed: {type(exc).__name__}: {exc}"
    return proc.returncode == 0, ""


def _empty_corpus_facts() -> dict[str, Any]:
    """The EMPTY-leg facts shape — used verbatim when the corpus is absent."""
    return {
        "present": False,
        "path": str(CORPUS_DIR),
        "manifest": str(MANIFEST_PATH),
        "entries": 0,
        "note": "corpus fixture not present yet — BEFORE-side numbers are EMPTY (no fabrication)",
        "selection_mismatches": [],
        "entry_mismatches": [],
        "scrub_hits": {},
        "git_residency": {
            "entries_checked": 0,
            "tracked": 0,
            "untracked": [],
            "probe_unknown": [],
            "install_root_src": [],
            "git_tracked_field_mismatches": [],
            "manifest_git_resident_only": "unknown",
            "failures": [],
        },
        "plan_table_deviation": None,
        "selection_source": "unknown",
    }


def _resolve_manifest(facts: dict[str, Any]) -> dict[str, Any] | None:
    """Load the manifest and record selection / deviation / residency facts.

    Returns None when the corpus is absent (the EMPTY leg — never fabricated).
    """
    if not MANIFEST_PATH.exists():
        return None
    raw = MANIFEST_PATH.read_bytes()
    manifest = json.loads(raw)
    entries_raw = manifest.get("entries")
    if not isinstance(entries_raw, list):
        raise IntegrityError("manifest.entries missing or not a list")
    deviation = manifest.get("plan_table_deviation")
    if not isinstance(deviation, dict):
        # Echo the §6.1 reference table when the manifest omits the block.
        deviation = {
            "plan_table": PLAN_61_TABLE,
            "reason": (
                "§6.1's table included 5 install-root data/evidence files, forbidden by "
                "§6.1 prose / plan f6 / AC1; rebuilt git-resident-only."
            ),
            "leader_repin_requested": True,
            "source": "harness-synthesised (manifest omitted plan_table_deviation)",
        }
    facts.update(
        {
            "present": True,
            "note": "",
            "manifest_sha256": sha256_bytes(raw),
            "manifest_version": manifest.get("version"),
            "selection_mismatches": _check_selection(manifest),
            "plan_table_deviation": deviation,
            "selection_source": manifest.get("selection_source", "unknown"),
            "raw_entries": entries_raw,
        }
    )
    residency = facts["git_residency"]
    manifest_gro = manifest.get("git_resident_only", "unknown")
    residency["manifest_git_resident_only"] = manifest_gro
    if manifest_gro is False:
        residency["failures"].append("manifest.git_resident_only is False")
    return manifest


def _verify_entry_residency(entry: dict[str, Any], eid: str, residency: dict[str, Any]) -> None:
    """AC1 git-residency for ONE entry (read-only ``git ls-files``)."""
    residency["entries_checked"] += 1
    src = str(entry.get("src", "") or "")
    source_path = str(entry.get("source_path", "") or "")
    if any(marker in src for marker in INSTALL_ROOT_SRC_MARKERS):
        residency["install_root_src"].append({"id": eid, "src": src})
        residency["failures"].append(f"{eid}: install-root src {src}")
    tracked, reason = _git_tracked(source_path)
    if tracked is True:
        residency["tracked"] += 1
    elif tracked is False:
        residency["untracked"].append({"id": eid, "source_path": source_path})
        residency["failures"].append(f"{eid}: source_path not git-tracked: {source_path}")
    else:
        residency["probe_unknown"].append({"id": eid, "reason": reason})
    manifest_tracked = entry.get("git_tracked", "unknown")
    if isinstance(manifest_tracked, bool) and tracked is not None and manifest_tracked != tracked:
        residency["git_tracked_field_mismatches"].append(
            {"id": eid, "manifest": manifest_tracked, "git_ls_files": tracked}
        )


def _load_entry_text(
    entry: dict[str, Any],
    eid: str,
    rel: str,
    entry_mismatches: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Read + digest-verify ONE stored entry. None when the file is missing."""
    path = CORPUS_DIR / rel
    if not path.is_file():
        entry_mismatches.append({"id": eid, "file": rel, "problem": "missing file"})
        return None
    data = path.read_bytes()
    text = data.decode("utf-8")
    actual = {
        "sha256": sha256_bytes(data),
        "stored_bytes": len(data),
        "stored_lines": line_counts(text),
        "stored_tokens_o200k_base": token_counts(text)["o200k_base"],
        "stored_tokens_cl100k_base": token_counts(text)["cl100k_base"],
    }
    for key, got in actual.items():
        want = entry.get(key)
        if want is None:
            continue
        if key == "stored_lines":
            # Accept either line-count convention (B1 uses split_newline).
            if want not in got.values():
                entry_mismatches.append(
                    {"id": eid, "file": rel, "field": key, "expected": want, "actual": got}
                )
        elif got != want:
            entry_mismatches.append(
                {"id": eid, "file": rel, "field": key, "expected": want, "actual": got}
            )
    return {
        "id": eid,
        "family": str(entry.get("family", "?")),
        "file": rel,
        "source_path": entry.get("source_path"),
        "text": text,
        "failure_bearing": bool(entry.get("failure_bearing")),
        "truncated": bool(entry.get("truncated")),
        "stored_bytes": actual["stored_bytes"],
        "stored_lines": actual["stored_lines"],
        "tokens": token_counts(text),
        "sha256": actual["sha256"],
    }


def _scrub_check(loaded: list[dict[str, Any]]) -> dict[str, Any]:
    """§6.3 + corrections 2/3 — rescan the STORED bytes with the CLASSIFIER.

    Counts only; never prints matched text (a hit could itself be a secret).
    """
    scrub_hits: dict[str, dict[str, Any]] = {}
    filtered_anchors = 0
    for cls, scanner in SCRUB_SCANNERS.items():
        hits: list[dict[str, Any]] = []
        for item in loaded:
            for lineno, line in enumerate(item["text"].splitlines(), 1):
                n = scanner(line)
                if cls == "host_port":
                    filtered_anchors += _host_port_scan(line)[1]
                if n:
                    hits.append({"file": item["file"], "line": lineno, "count": n})
        scrub_hits[cls] = {"hit_count": sum(h["count"] for h in hits), "locations": hits[:20]}
    scrub_hits["host_port"]["filtered_source_line_anchors"] = filtered_anchors
    scrub_hits["host_port"]["classifier"] = (
        "P1(host+ext-aware)/P2(word port)/P3(port-context paren)/orphan-host"
    )
    return scrub_hits


def _verify_entry_counts(
    loaded: list[dict[str, Any]],
    per_family_counts: dict[str, int],
    entry_mismatches: list[dict[str, Any]],
) -> None:
    """Per-family file counts + the total must match the assertion target."""
    for fam, want_files in EXPECTED_SELECTION["per_family"].items():
        if per_family_counts.get(fam, 0) != want_files["files"]:
            entry_mismatches.append(
                {
                    "id": f"family:{fam}",
                    "field": "entry_count",
                    "expected": want_files["files"],
                    "actual": per_family_counts.get(fam, 0),
                }
            )
    if len(loaded) != EXPECTED_SELECTION["files"]:
        entry_mismatches.append(
            {
                "id": "corpus",
                "field": "entry_count",
                "expected": EXPECTED_SELECTION["files"],
                "actual": len(loaded),
            }
        )


def load_corpus() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load + verify the committed corpus. A missing corpus is an explicit EMPTY
    leg (never a fabricated number); a PRESENT but drifting corpus is a RED."""
    facts = _empty_corpus_facts()
    if _resolve_manifest(facts) is None:
        return [], facts
    residency = facts["git_residency"]
    entry_mismatches: list[dict[str, Any]] = []
    loaded: list[dict[str, Any]] = []
    per_family_counts: dict[str, int] = {}
    for idx, entry in enumerate(facts.pop("raw_entries")):
        eid = str(entry.get("id", idx))
        family = str(entry.get("family", "?"))
        rel = str(entry.get("file", ""))
        per_family_counts[family] = per_family_counts.get(family, 0) + 1
        _verify_entry_residency(entry, eid, residency)
        item = _load_entry_text(entry, eid, rel, entry_mismatches)
        if item is None:
            continue
        loaded.append(item)
    _verify_entry_counts(loaded, per_family_counts, entry_mismatches)
    facts.update(
        {
            "entries": len(loaded),
            "entry_mismatches": entry_mismatches,
            "scrub_hits": _scrub_check(loaded),
            "per_family_entry_counts": per_family_counts,
            **estimator_stamp(),
        }
    )
    return loaded, facts


# ---------------------------------------------------------------------------
# §2 MUST-SURVIVE marker extraction (machine-driven, per family)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Marker:
    kind: str
    text: str  # the EXACT input line — verbatim comparison, never normalised


def _extract_markers(family: str, text: str) -> list[Marker]:
    """Return every §2 marker PRESENT in the input, verbatim.

    Universal: the bash tool's ``EXIT CODE: {returncode}`` line (§2.6 / AC6).
    A non-zero code is never dropped; extraction does not filter by value.
    """
    markers: list[Marker] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, line: str) -> None:
        key = (kind, line)
        if key not in seen:
            seen.add(key)
            markers.append(Marker(kind, line))

    lines = text.splitlines()
    for line in lines:
        if EXIT_CODE_RE.search(line):
            add("universal:exit_code", line)

    if family == "pytest":
        for i, line in enumerate(lines):
            if "=== FAILURES ===" in line:
                add("pytest:failures_header", line)
            if re.match(r"^_{2,}\s+\S.*\S\s+_{2,}\s*$", line):
                add("pytest:failure_name", line)
            if re.match(r"^\S+\.py:\d+:\s+in\s+\S+", line):
                add("pytest:location", line)
            if re.match(r"^\s*assert\b", line) or re.match(r"^E\s+AssertionError:", line):
                add("pytest:assertion", line)
            if re.match(r"^FAILED\s+\S+", line):
                add("pytest:failed_nodeid", line)
            if re.search(r"\d+\s+failed\b", line) or re.search(r"\d+\s+passed\b.*\bin\b", line):
                add("pytest:counts", line)
            if "short test summary info" in line:
                add("pytest:summary_banner", line)
            if "warnings summary" in line:
                add("pytest:warnings_banner", line)
            if re.match(r"^\s+\S+\.py:\d+:", line) and "Warning" in line:
                add("pytest:warning_entry", line)
            if "Traceback (most recent call last):" in line:
                add("pytest:traceback_header", line)
                for nxt in lines[i + 1 : i + 40]:
                    if re.match(
                        r"^(?:E\s+)?[A-Za-z_]\w*(?:Error|Exception|Failure|Warning|Timeout)\b", nxt
                    ):
                        add("pytest:exception_line", nxt)
                        break
    elif family == "pytest_collect":
        for i, line in enumerate(lines):
            if re.search(r"=+\s*test session starts\s*=+", line):
                add("collect:header", line)
            if re.search(r"\bcollected\s+\d+\s+item", line) or re.search(
                r"\d+\s+tests?\s+collected", line
            ):
                add("collect:final_count", line)
            if (
                "ERROR collecting" in line
                or "=== ERRORS ===" in line
                or re.match(r"^ERROR\s+\S+", line)
            ):
                add("collect:error_block", line)
            if "Traceback (most recent call last):" in line:
                add("collect:traceback", line)
                for nxt in lines[i + 1 : i + 40]:
                    if re.match(
                        r"^(?:E\s+)?[A-Za-z_]\w*(?:Error|Exception|Failure|Warning|Timeout)\b", nxt
                    ):
                        add("collect:exception_line", nxt)
                        break
            if "short test summary info" in line:
                add("collect:error_summary", line)
            if re.match(r"^E\s+", line):
                add("collect:error_detail", line)
    elif family == "git_diff":
        for line in lines:
            if line.startswith("diff --git "):
                add("git:diff_header", line)
            if re.match(r"^index [0-9a-f]{7,}\.\.[0-9a-f]{7,}", line):
                add("git:index", line)
            if re.match(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", line):
                add("git:hunk_header", line)
            if re.match(r"^(?:---|\+\+\+) [ab]/", line):
                add("git:file_header", line)
            if re.match(r"^(?:new file mode|deleted file mode|rename from|rename to)\b", line):
                add("git:mode_rename", line)
            if re.match(r"^(?:fatal|error|warning):", line, re.IGNORECASE):
                add("git:error", line)
    elif family == "grep":
        for line in lines:
            if re.match(r"^Binary file .* matches$", line):
                add("grep:binary", line)
            elif re.match(r"^grep: .*No such file or directory", line):
                add("grep:missing_file", line)
            elif "Permission denied" in line:
                add("grep:permission", line)
            elif re.match(r"^[^:\s][^:]*:\d+:", line):
                add("grep:match_line", line)
            elif re.search(r"\b\d+\s+matches?\b", line):
                add("grep:match_count", line)
    elif family in ("ls", "ls_find"):
        for line in lines:
            if "No such file or directory" in line:
                add("ls:no_such_file", line)
            elif "Permission denied" in line:
                add("ls:permission", line)
            elif re.match(r"^(?:ls|find):\s", line):
                add("ls:error_line", line)
            elif re.match(r"^total \d+\s*$", line):
                add("ls:total", line)
    return markers


def check_markers(markers: list[Marker], output: str) -> list[dict[str, str]]:
    """M4 — every input marker must appear VERBATIM in the output."""
    violations: list[dict[str, str]] = []
    for marker in markers:
        if marker.text not in output:
            violations.append({"kind": marker.kind, "missing_marker": marker.text})
    return violations


# ---------------------------------------------------------------------------
# M3 — behavioural deltas (multiset line diff, kept lines verbatim)
# ---------------------------------------------------------------------------


def _classify_removed(line: str) -> str:
    if re.match(r"^\s*(?:PASSED|FAILED|ERROR)\b", line):
        return "test_status"
    if re.match(r"^\s*\d+%", line) or re.match(r"^\.+$", line.strip()):
        return "progress"
    if re.match(r"^\s*(?:platform|plugins|rootdir|configfile|asyncio|timeout)\b", line):
        return "banner"
    if re.match(r"^[\s+]*\S+\.py::\S+", line) or re.match(r"^\s*\S+\.py::\S+", line):
        return "collect_nodeid"
    if re.match(r"^\s+\S.*", line) and not line.strip().startswith(("+", "-", "@")):
        return "context_or_payload"
    return "other"


def compute_delta(input_text: str, output_text: str) -> dict[str, Any]:
    inp = collections.Counter(input_text.splitlines())
    out = collections.Counter(output_text.splitlines())
    removed = inp - out
    added = out - inp  # marker line + collection summary/hint are legitimate additions
    kinds = collections.Counter()
    for line, count in removed.items():
        kinds[_classify_removed(line)] += count
    return {
        "input_lines": sum(inp.values()),
        "output_lines": sum(out.values()),
        "removed_lines": sum(removed.values()),
        "added_lines": sum(added.values()),
        "removed_kinds": dict(kinds),
        "kept_lines_verbatim": True,  # kept lines are, by construction, exact input lines
        "_removed_detail": [
            {"line": line, "count": count, "kind": _classify_removed(line)}
            for line, count in sorted(removed.items())
        ],
        "_added_detail": [
            {"line": line, "count": count} for line, count in sorted(added.items())
        ],
    }


# ---------------------------------------------------------------------------
# The compactor adapter — LAZY, DEFENSIVE; absent at baseline time
# ---------------------------------------------------------------------------

# Preferred 1b contract (documented so B4 can align):
#   compact(text: str, *, family: str | None = None, command: str | None = None) -> str
# Accepted aliases + positional variants keep the harness usable across the
# small signature drift that a later production task may introduce.
# The B4 compactor contract is FIXED: compact(text, *, family, command). No
# hypothetical-API probing (M7).
_FAMILY_COMMAND = {
    "pytest": "pytest",
    "pytest_collect": "pytest --collect-only -q",
    "git_diff": "git diff",
    "grep": "grep -rn",
    "ls": "ls -la",
    "ls_find": "find .",
}


@contextlib.contextmanager
def _env_state(global_switch: str | None, disabled_families: tuple[str, ...]) -> Iterator[None]:
    """Set the two §4 switches for one call, restoring the ambient env after."""
    saved_global = os.environ.get(GLOBAL_SWITCH)
    saved_families = os.environ.get(FAMILY_SWITCH)
    try:
        if global_switch is None:
            os.environ.pop(GLOBAL_SWITCH, None)
        else:
            os.environ[GLOBAL_SWITCH] = global_switch
        if disabled_families:
            os.environ[FAMILY_SWITCH] = ",".join(disabled_families)
        else:
            os.environ.pop(FAMILY_SWITCH, None)
        yield
    finally:
        for key, value in ((GLOBAL_SWITCH, saved_global), (FAMILY_SWITCH, saved_families)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class CompactorAdapter:
    """Import the B4 compactor's KNOWN entrypoint — no API probing (M7).

    The contract is fixed and small: ``compact(text, *, family=None,
    command=None) -> str`` plus ``reset_config()`` (called once per switch
    state so each M5 state is genuinely exercised). An ImportError -> absent is
    legal ONLY in ``--baseline`` mode; ``main`` refuses a CURRENT run on it.
    Anything else surfaces — a real break is never masked.
    """

    def __init__(self) -> None:
        self.present = False
        self.module: Any = None
        self.func: Callable[..., Any] | None = None
        self.entrypoint: str | None = None
        self.note = "compactor module absent — BEFORE side only (B4 has not landed)"
        self.error: str | None = None
        spec = importlib.util.find_spec(COMPACTOR_MODULE)
        if spec is None:
            return
        try:
            self.module = importlib.import_module(COMPACTOR_MODULE)
        except ImportError as exc:
            # Legal ONLY in --baseline mode; --current refuses (M1).
            self.error = f"import of {COMPACTOR_MODULE} failed: {type(exc).__name__}: {exc}"
            self.note = "compactor import failed — BEFORE side only"
            return
        func = getattr(self.module, "compact", None)
        if not callable(func):
            self.error = f"{COMPACTOR_MODULE}.compact is missing or not callable"
            self.note = "compactor present but no `compact` entrypoint"
            return
        self.func = func
        self.entrypoint = f"{COMPACTOR_MODULE}.compact"
        self.present = True
        self.note = f"compactor active via {self.entrypoint}"

    def _call(self, text: str, family: str) -> Any:
        assert self.func is not None
        return self.func(text, family=family, command=_FAMILY_COMMAND.get(family, family))

    def compact(
        self, text: str, family: str, global_switch: str | None, disabled: tuple[str, ...]
    ) -> str:
        if not self.present:
            raise CompactorCallError(self.note)
        # Some compactor designs cache env at import; call the reset hook if
        # one exists so each M5 switch state is genuinely exercised.
        reset = getattr(self.module, "reset_config", None)
        with _env_state(global_switch, disabled):
            if callable(reset):
                reset()
            try:
                result = self._call(text, family)
            except Exception as exc:
                raise CompactorCallError(
                    f"{self.entrypoint} failed: {type(exc).__name__}: {exc}"
                ) from exc
        if isinstance(result, str):
            return result
        for attr in ("compact_text", "text", "content", "output"):
            value = getattr(result, attr, None)
            if isinstance(value, str):
                return value
        raise CompactorCallError(f"{self.entrypoint} returned a non-string: {type(result).__name__}")


# ---------------------------------------------------------------------------
# M1/M2 — savings + worst case (before side always; after side when compactor is present)
# ---------------------------------------------------------------------------


def _empty_totals() -> dict[str, Any]:
    return {
        **estimator_stamp(),
        "before_tokens": {b: 0 for b in BASES},
        "after_tokens": None,
        "pct_saved": None,
    }


def measure_m1_m2(entries: list[dict[str, Any]], adapter: CompactorAdapter) -> dict[str, Any]:
    per_family: dict[str, dict[str, Any]] = {}
    for family in FAMILIES:
        fam_entries = [e for e in entries if e["family"] == family]
        before = {b: sum(e["tokens"][b] for e in fam_entries) for b in BASES}
        block: dict[str, Any] = {
            "files": len(fam_entries),
            "band_claim": PER_FAMILY_BAND[family],
            "before_tokens": figure_obj(tokens=before),
            "after_tokens": None,
            "savings": None,
            "worst_case": None,
        }
        if fam_entries:
            worst = max(fam_entries, key=lambda e: e["tokens"]["o200k_base"])
            block["worst_case"] = {
                "file": worst["file"],
                "id": worst["id"],
                "before_tokens": figure_obj(tokens=worst["tokens"]),
                "after_tokens": None,
            }
        per_family[family] = block

    total_before = {b: sum(e["tokens"][b] for e in entries) for b in BASES}
    result: dict[str, Any] = {
        **estimator_stamp(),
        "per_family": per_family,
        "corpus_total": {
            "files": len(entries),
            "before_tokens": figure_obj(tokens=total_before),
            "after_tokens": None,
            "savings": None,
        },
        "note": "BEFORE side only — the compactor is absent (B4 not landed)",
    }
    if not adapter.present or not entries:
        return result

    after_by_family: dict[str, dict[str, int]] = {}
    after_total = {b: 0 for b in BASES}
    for entry in entries:
        out = adapter.compact(entry["text"], entry["family"], None, ())
        counts = token_counts(out)
        entry["_after_text"] = out
        after_by_family.setdefault(entry["family"], {b: 0 for b in BASES})
        for b in BASES:
            after_by_family[entry["family"]][b] += counts[b]
            after_total[b] += counts[b]
    for family in FAMILIES:
        fam_entries = [e for e in entries if e["family"] == family]
        before = {b: sum(e["tokens"][b] for e in fam_entries) for b in BASES}
        after = after_by_family.get(family, {b: 0 for b in BASES})
        block = per_family[family]
        block["after_tokens"] = figure_obj(tokens=after)
        block["savings"] = ratio_figure(before, after)
        worst = block.get("worst_case")
        if worst:
            worst_entry = next(
                (e for e in fam_entries if e["file"] == worst["file"]), None
            )
            if worst_entry:
                worst["after_tokens"] = figure_obj(tokens=token_counts(worst_entry["_after_text"]))
    result["corpus_total"]["after_tokens"] = figure_obj(tokens=after_total)
    total_before = {b: sum(e["tokens"][b] for e in entries) for b in BASES}
    result["corpus_total"]["savings"] = ratio_figure(total_before, after_total)
    result["note"] = "BEFORE/AFTER under the default switch state (global ON, no family disabled)"
    return result


# ---------------------------------------------------------------------------
# M3/M4/M5/M6 — current-mode acceptance instrument
# ---------------------------------------------------------------------------


def measure_m3_deltas(entries: list[dict[str, Any]]) -> dict[str, Any]:
    per_file: list[dict[str, Any]] = []
    for entry in entries:
        if "_after_text" not in entry:
            continue
        delta = compute_delta(entry["text"], entry["_after_text"])
        per_file.append(
            {
                "id": entry["id"],
                "family": entry["family"],
                "file": entry["file"],
                "input_lines": delta["input_lines"],
                "output_lines": delta["output_lines"],
                "removed_lines": delta["removed_lines"],
                "added_lines": delta["added_lines"],
                "removed_kinds": delta["removed_kinds"],
            }
        )
    return {
        **estimator_stamp(),
        "files": len(per_file),
        "per_file": per_file,
        "full_delta_written": False,
        "full_delta_path": None,
        "note": "full per-file removed/kept lines go to --delta-output (not the receipt)",
    }



def _m6_check(input_text: str, output_text: str, compacted: bool) -> dict[str, Any]:
    # "compacted" := changed (leader ruling). Count only markers NOT
    # pre-existing in the input, so a corpus that itself contains a compacted
    # output cannot false-positive.
    found = [m for m in MARKER_RE.findall(output_text)]
    input_markers = [m for m in MARKER_RE.findall(input_text)]
    violations: list[str] = []
    marker_count = len(found) - len(input_markers)
    if compacted:
        if marker_count != 1:
            violations.append(f"expected exactly 1 compaction marker, found {marker_count}")
        if found:
            n, m = int(found[0][0]), int(found[0][1])
            body_text = "\n".join(
                line for line in output_text.splitlines() if not MARKER_RE.match(line)
            )
            in_lc = line_counts(input_text)
            body_lc = line_counts(body_text)
            out_lc = line_counts(output_text)
            # §3.1 is ambiguous on two axes: (a) splitlines vs newline+1 line
            # counting, (b) whether M counts the marker line itself. Accept
            # either reading and record which matched (documented ambiguity).
            if n not in in_lc.values():
                violations.append(f"marker N={n} != input line counts {in_lc}")
            allowed_m = set(body_lc.values()) | set(out_lc.values())
            if m not in allowed_m:
                violations.append(
                    f"marker M={m} != body line counts {body_lc} "
                    f"nor total output line counts {out_lc}"
                )
    else:
        if marker_count != 0:
            violations.append(f"uncompacted output carried {marker_count} compaction marker(s)")
    return {
        "marker_count": marker_count,
        "violations": violations,
        "passed": not violations,
    }


def _marker_counts(entries: list[dict[str, Any]]) -> dict[str, Any]:
    by_family: dict[str, collections.Counter[str]] = {}
    total = 0
    for entry in entries:
        marks = _extract_markers(entry["family"], entry["text"])
        fam = by_family.setdefault(entry["family"], collections.Counter())
        fam.update(m.kind for m in marks)
        total += len(marks)
    return {
        "per_family": {f: dict(c) for f, c in sorted(by_family.items())},
        "total_markers": total,
        "note": "counts of §2 markers PRESENT in the input (machine-extracted)",
    }


def measure_switch_states(entries: list[dict[str, Any]], adapter: CompactorAdapter) -> dict[str, Any]:
    """M4/M5/M6 in every switch state; M4 is the acceptance instrument.
    "compacted" := changed (leader ruling): a state's marker is expected only
    when the output actually differs from the input."""
    states: dict[str, Any] = {}
    if not adapter.present:
        return {
            **estimator_stamp(),
            "states": states,
            "marker_extraction": _marker_counts(entries),
            "violations": [],
            "passed": True,
            "note": "compactor absent — M4/M5/M6 cannot run (BEFORE side only)",
        }

    def run_state(label: str, glob: str | None, disabled: tuple[str, ...]) -> dict[str, Any]:
        violations: list[dict[str, Any]] = []
        m6_violations: list[str] = []
        files_compacted = 0
        for entry in entries:
            family = entry["family"]
            expected_compacted = (glob != "0") and family not in disabled
            out = adapter.compact(entry["text"], family, glob, disabled)
            marks = _extract_markers(family, entry["text"])
            for violation in check_markers(marks, out):
                violations.append({"file": entry["file"], "family": family, **violation})
            m6 = _m6_check(entry["text"], out, (out != entry["text"]))
            if m6["marker_count"]:
                files_compacted += 1
            for msg in m6["violations"]:
                m6_violations.append(f"{entry['file']}: {msg}")
            # AC4: with global OFF every input line must be present (raw).
            if not expected_compacted:
                input_lines = collections.Counter(entry["text"].splitlines())
                output_lines = collections.Counter(out.splitlines())
                if input_lines - output_lines:
                    violations.append(
                        {
                            "file": entry["file"],
                            "family": family,
                            "kind": "ac4:raw_lines_lost",
                            "missing_marker": f"{sum((input_lines - output_lines).values())} input lines",
                        }
                    )
        return {
            "global_switch": glob,
            "disabled_families": list(disabled),
            "files_compacted": files_compacted,
            "files": len(entries),
            "m4_violations": violations,
            "m6_violations": m6_violations,
            "passed": not violations and not m6_violations,
        }

    states["global_on"] = run_state("global_on", "1", ())
    states["global_off"] = run_state("global_off", "0", ())
    for family in FAMILIES:
        states[f"disable_{family}"] = run_state(
            f"disable_{family}", "1", (family,)
        )
    all_violations = [
        {"state": name, **v}
        for name, state in states.items()
        for v in state["m4_violations"]
    ]
    return {
        **estimator_stamp(),
        "states": states,
        "marker_extraction": _marker_counts(entries),
        "violations": all_violations,
        "passed": all(not s["m6_violations"] and not s["m4_violations"] for s in states.values()),
        "note": "M4 assertions repeated under global ON/OFF + each per-family disable",
    }


# ---------------------------------------------------------------------------
# Snapshot assembly + printing + atomic writer
# ---------------------------------------------------------------------------


def build_snapshot(mode: str, args: argparse.Namespace) -> dict[str, Any]:
    entries, corpus_facts = load_corpus()
    expected = Path(args.expect_prefix).expanduser().resolve() if args.expect_prefix else _REPO_ROOT
    stale = tuple(args.stale_prefix or ()) + STALE_TREE_PREFIXES
    try:
        stamp = assert_import_guard(expected, stale, include_compactor=(mode == "current"))
    except ImportGuardError as exc:
        raise ImportGuardError(str(exc)) from exc

    adapter = CompactorAdapter() if mode == "current" else CompactorAdapter.__new__(CompactorAdapter)
    if mode == "baseline":
        adapter.present = False
        adapter.note = "baseline mode — the compactor is deliberately not invoked"
        adapter.entrypoint = None
        adapter.error = None

    m1 = measure_m1_m2(entries, adapter)
    snapshot: dict[str, Any] = {
        "schema": "phase1b_output_compactor_tokens_v1",
        "mode": mode,
        "estimator": {
            "library": "tiktoken",
            "version": "0.12.0",
            "runtime_version": _RUNTIME_TIKTOKEN_VERSION,
            "bases": list(BASES),
        },
        "corpus_relative": True,
        "corpus_relative_caveat": CAVEAT,
        "plan_table_deviation": corpus_facts.get("plan_table_deviation"),
        "selection_assertion_target": {
            "basis": "leader-adjudicated git-resident-only rebuild (NOT the §6.1 table)",
            "expected": EXPECTED_SELECTION,
        },
        "tree_resolution": stamp,
        "compactor": {
            "present": adapter.present,
            "entrypoint": adapter.entrypoint,
            "note": adapter.note,
            "error": adapter.error,
        },
        "corpus": corpus_facts,
        "M1_per_family_savings": m1,
        "M2_worst_case": {
            family: m1["per_family"][family]["worst_case"] for family in FAMILIES
        },
        "band": {
            "headline": "NO fleet-level headline — per-family, corpus-relative only",
            "per_family": PER_FAMILY_BAND,
            "corpus_relative_caveat": CAVEAT,
        },
        "plan_ambiguities": [
            "§3.1 does not state whether M in `compacted: N lines -> M` counts the marker "
            "line itself, nor which line-count convention (splitlines vs newline+1) the B4 "
            "compactor uses; M6 accepts both readings/conventions and records the match.",
            "§6.1 pins only o200k_base selection figures; cl100k_base selection figures are "
            "checked for internal consistency (per-family sum == total), not against a pinned table.",
            "The B4 compactor's public entrypoint name/signature is not named in the authoritative "
            "plan; the adapter accepts compact()/compact_output()/compact_command_output() with "
            "family/command kwargs and documents the preferred contract in this file.",
        ],
    }
    if mode == "current":
        snapshot["M3_behavioral_deltas"] = measure_m3_deltas(entries)
        snapshot["M4_M5_M6_switch_states"] = measure_switch_states(entries, adapter)
        # The full per-file removed/kept detail is written only on explicit request.
        snapshot["_delta_details"] = [
            {
                "id": e["id"],
                "family": e["family"],
                "file": e["file"],
                **compute_delta(e["text"], e["_after_text"]),
            }
            for e in entries
            if "_after_text" in e
        ]
    return snapshot


def _fmt_tokens(fig: dict[str, Any] | None) -> str:
    if not fig:
        return "n/a"
    t = fig.get("tokens", fig)
    return f"cl100k={t.get('cl100k_base', '?')} o200k={t.get('o200k_base', '?')}"


def print_summary(snapshot: dict[str, Any], label: str) -> None:
    print(f"=== Phase 1b {label} — estimator {ESTIMATOR_LABEL} (cl100k_base + o200k_base) ===")
    print(f"CAVEAT: {CAVEAT}")
    stamp = snapshot["tree_resolution"]
    for name, info in stamp["modules"].items():
        print(f"tree-resolution stamp: {name} -> {info.get('resolved')} ({info.get('status')})")
    corpus = snapshot["corpus"]
    print(
        f"corpus: present={corpus['present']} entries={corpus['entries']} "
        f"selection_mismatches={len(corpus.get('selection_mismatches', []))} "
        f"entry_mismatches={len(corpus.get('entry_mismatches', []))} {CAVEAT_TAG}"
    )
    for cls, info in corpus.get("scrub_hits", {}).items():
        extra = (
            f" (filtered source-line anchors={info['filtered_source_line_anchors']})"
            if "filtered_source_line_anchors" in info
            else ""
        )
        print(f"scrub {cls}: {info['hit_count']} hits{extra} {CAVEAT_TAG}")
    residency = corpus.get("git_residency", {})
    print(
        f"git-residency: checked={residency.get('entries_checked', 0)} "
        f"tracked={residency.get('tracked', 0)} "
        f"untracked={len(residency.get('untracked', []))} "
        f"install_root_src={len(residency.get('install_root_src', []))} "
        f"manifest_git_resident_only={residency.get('manifest_git_resident_only')} "
        f"failures={len(residency.get('failures', []))} {CAVEAT_TAG}"
    )
    deviation = corpus.get("plan_table_deviation")
    if isinstance(deviation, dict):
        plan_table = deviation.get("plan_section_6_1", deviation.get("plan_table"))
        print(f"plan_table_deviation: §6.1 table={json.dumps(plan_table, sort_keys=True)}")
        print(f"plan_table_deviation: reason={deviation.get('reason')}")
        print(f"plan_table_deviation: leader_repin_requested={deviation.get('leader_repin_requested')}")
    m1 = snapshot["M1_per_family_savings"]
    print(f"M1 per family (tokens {CAVEAT_TAG}):")
    for family in FAMILIES:
        block = m1["per_family"][family]
        print(
            f"  {family:15s} files={block['files']:2d} "
            f"before[{_fmt_tokens(block['before_tokens'])}] "
            f"after[{_fmt_tokens(block.get('after_tokens'))}] "
            f"band={block['band_claim']} {CAVEAT_TAG}"
        )
    print(
        f"  TOTAL files={m1['corpus_total']['files']} "
        f"before[{_fmt_tokens(m1['corpus_total']['before_tokens'])}] "
        f"after[{_fmt_tokens(m1['corpus_total'].get('after_tokens'))}] {CAVEAT_TAG}"
    )
    if snapshot["mode"] == "current":
        comp = snapshot["compactor"]
        print(f"compactor: present={comp['present']} entrypoint={comp['entrypoint']} — {comp['note']}")
        sw = snapshot["M4_M5_M6_switch_states"]
        print(
            f"M4/M5/M6: passed={sw['passed']} violations={len(sw['violations'])} "
            f"states={len(sw['states'])} {CAVEAT_TAG}"
        )
        for name, state in sw["states"].items():
            print(
                f"  {name:20s} compacted={state['files_compacted']}/{state['files']} "
                f"m4={len(state['m4_violations'])} m6={len(state['m6_violations'])} {CAVEAT_TAG}"
            )
    else:
        print(f"compactor: {snapshot['compactor']['note']} — AFTER side is EMPTY (no fabrication)")


def _write_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Atomic, deterministic JSON write (canonical sorted keys, indent=2)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _receipt_snapshot(
    snapshot: dict[str, Any], *, stale_prefixes: tuple[str, ...] | None = None
) -> dict[str, Any]:
    """Strip run-local detail AND every absolute host path (B4 / tidier).

    Known path fields are relativized to the tree root; stale prefixes become
    fixed labels plus a count; then the whole payload is swept for any residual
    absolute host path (defence-in-depth).
    """
    clean = {k: v for k, v in snapshot.items() if not k.startswith("_")}
    stale = STALE_TREE_PREFIXES if stale_prefixes is None else stale_prefixes
    corpus = clean.get("corpus")
    if isinstance(corpus, dict):
        for key in ("path", "manifest"):
            if isinstance(corpus.get(key), str):
                corpus[key] = relativize_path(corpus[key], _REPO_ROOT)
    tree = clean.get("tree_resolution")
    if isinstance(tree, dict):
        if isinstance(tree.get("expected_prefix"), str):
            tree["expected_prefix"] = relativize_path(tree["expected_prefix"], _REPO_ROOT)
        if isinstance(tree.get("stale_prefixes"), list):
            tree["stale_prefix_count"] = len(tree["stale_prefixes"])
            tree["stale_prefixes"] = [STALE_TREE_PLACEHOLDER for _ in tree["stale_prefixes"]]
        for info in (tree.get("modules") or {}).values():
            if isinstance(info, dict) and isinstance(info.get("resolved"), str):
                info["resolved"] = relativize_path(info["resolved"], _REPO_ROOT)
    return strip_absolute_paths(clean, _REPO_ROOT, stale_prefixes=stale)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--baseline", action="store_true", help="BEFORE side + corpus facts only")
    group.add_argument("--current", action="store_true", help="BEFORE/AFTER + M3/M4/M5/M6 + band")
    parser.add_argument("--output", default=None, help="write the snapshot to this exact path")
    parser.add_argument(
        "--output-dir", default=None, help="write <dir>/phase1b_{baseline,current}_tokens.json"
    )
    parser.add_argument(
        "--delta-output", default=None, help="write the full per-file M3 delta JSON to this path"
    )
    parser.add_argument(
        "--write-phase1b",
        action="store_true",
        help="write the committed phase1b receipt (explicit request only)",
    )
    parser.add_argument(
        "--force", action="store_true", help="allow overwriting the IMMUTABLE baseline receipt"
    )
    parser.add_argument("--expect-prefix", default=None, help="import-guard prefix (default: tree root)")
    parser.add_argument(
        "--stale-prefix", action="append", default=None, help="extra stale tree prefix (repeatable)"
    )
    args = parser.parse_args(argv)
    mode = "baseline" if args.baseline else "current"

    # M3 — a failed stale-prefix derivation must REFUSE, never run unfenced.
    if _STALE_DERIVATION_ERROR:
        print(f"STALE-PREFIX DERIVATION FAILED: {_STALE_DERIVATION_ERROR}", file=sys.stderr)
        return 8

    try:
        snapshot = build_snapshot(mode, args)
    except ImportGuardError as exc:
        print(f"IMPORT GUARD FAILED: {exc}", file=sys.stderr)
        return 3
    except IntegrityError as exc:
        print(f"CORPUS INTEGRITY FAILED: {exc}", file=sys.stderr)
        return 4
    except CompactorCallError as exc:
        print(f"COMPACTOR CALL FAILED: {exc}", file=sys.stderr)
        return 4
    except (ValueError, KeyError, OSError) as exc:
        print(f"CORPUS/COMPACTOR DATA FAILED: {exc}", file=sys.stderr)
        return 4
    # Any other exception type is NOT swallowed by a closed ladder — it
    # propagates with its traceback (a real bug must stay visible).

    # M1 — a CURRENT run with an unimportable/absent compactor would otherwise
    # emit a vacuous green (after side = before side, zero violations). REFUSE.
    if mode == "current" and not snapshot["compactor"]["present"]:
        detail = snapshot["compactor"].get("error") or snapshot["compactor"].get("note")
        print(f"CURRENT REFUSED — compactor unavailable: {detail}", file=sys.stderr)
        return 9

    # AC1 is a HARD gate when the corpus is present: any selection/digest/scrub
    # mismatch is RED. A missing corpus is an explicit EMPTY leg, not a failure.
    corpus = snapshot["corpus"]
    if corpus["present"]:
        residency = corpus.get("git_residency", {})
        problems = (
            corpus.get("selection_mismatches", [])
            + corpus.get("entry_mismatches", [])
            + [
                f"scrub:{cls}={info['hit_count']}"
                for cls, info in corpus.get("scrub_hits", {}).items()
                if info["hit_count"]
            ]
            + [f"git_residency:{p}" for p in residency.get("failures", [])]
            + [
                f"git_residency_unknown:{p.get('id')}:{p.get('reason')}"
                for p in residency.get("probe_unknown", [])
            ]
        )
        if problems:
            print(f"AC1 CORPUS INTEGRITY FAILED: {problems[:10]}", file=sys.stderr)
            return 5

    print_summary(snapshot, mode.upper())

    # Resolve output paths. A normal run writes NOTHING into the repo.
    targets: list[Path] = []
    if args.output:
        targets.append(Path(args.output).expanduser().resolve())
    if args.output_dir:
        directory = Path(args.output_dir).expanduser().resolve()
        targets.append(directory / f"phase1b_{mode}_tokens.json")
    if args.write_phase1b:
        receipt = BASELINE_RECEIPT if mode == "baseline" else CURRENT_RECEIPT
        if receipt.name.startswith("phase1b_baseline") and receipt.exists() and not args.force:
            print(
                f"REFUSING to overwrite the IMMUTABLE baseline receipt {receipt} — pass --force",
                file=sys.stderr,
            )
            return 6
        targets.append(receipt)

    payload = _receipt_snapshot(
        snapshot, stale_prefixes=tuple(args.stale_prefix or ()) + STALE_TREE_PREFIXES
    )
    for target in targets:
        _write_atomic(target, payload)
        print(f"snapshot written to {target}")

    if args.delta_output and mode == "current":
        delta_path = Path(args.delta_output).expanduser().resolve()
        details = snapshot.get("_delta_details", [])
        _write_atomic(
            delta_path,
            {
                "schema": "phase1b_m3_deltas_v1",
                **estimator_stamp(),
                "corpus_relative_caveat": CAVEAT,
                "files": len(details),
                "per_file": details,
            },
        )
        snapshot["M3_behavioral_deltas"]["full_delta_written"] = True
        snapshot["M3_behavioral_deltas"]["full_delta_path"] = str(delta_path)
        print(f"full M3 delta written to {delta_path}")
    elif args.delta_output:
        print("--delta-output ignored in baseline mode (no AFTER side)", file=sys.stderr)

    if not targets and not args.delta_output:
        print("no output requested — nothing was written (use --output/--output-dir/--write-phase1b)")

    if mode == "current" and snapshot["compactor"]["present"]:
        if not snapshot["M4_M5_M6_switch_states"]["passed"]:
            print("M4/M5/M6: RED — failure-visibility contract violated", file=sys.stderr)
            return 7
        print("M4/M5/M6: GREEN")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
