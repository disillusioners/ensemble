#!/usr/bin/env python3
"""G4_matrix.py — GATE G4 probe: the 2x2 blueprint lever matrix.

Phase 1a (Token Cost Optimization — "Blueprint scope-trimming for roles WITHOUT
blueprint_get"). This probe renders the blueprint CONTEXT BLOCK for every
receiver role under the four cells of the lever matrix

    ENSEMBLE_BLUEPRINT_PROGRESSIVE  in {UNSET, "0"}
  x ENSEMBLE_BLUEPRINT_SCOPE_TRIM   in {UNSET, "0"}

and records, per role, the sha256 + char count of the rendered text.

The renderer is the PRODUCTION seam
``daemon.services.context_messages._build_blueprint_block_text`` — the same
entry point the harness measures (``tests/benchmarks/measure_tokens.py``).

INPUTS (identical in every tree — the fixture/corpus are DATA, the tree only
supplies the RENDERER):
  * the COMMITTED REAL 5-blueprint fixture
    ``tests/benchmarks/fixtures/blueprints/real-matched-set.json``
    (sha256 pinned to 1bb0b335... — verified here, AC17);
  * the REAL task-text corpus, entry [0] (``task-01``) — the SAME fixed task
    text the harness hands to the scope seam for ``blueprint_real_set_per_role``
    (``_default_scope_query()`` → ``corpus[0]``).

SAFETY:
  * no DB, no network, no daemon start, no /proc read, no credentials;
  * the import guard FAILS LOUD when ``daemon.services.context_messages``
    resolves outside the tree under test (the venv's editable install points at
    the STALE main checkout);
  * reads only the tree under test + the fixture/corpus paths passed in.

Usage:
  G4_matrix.py --tree <tree> --out <json>
               [--fixture <path>] [--corpus-dir <dir>] [--cell <name>]
               [--skip-cell <name>] [--expect-receivers 51]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

# ── the fixture / corpus pins (from the plan + the committed artefacts) ──────
FIXTURE_SHA256 = "1bb0b335a9ca14749594fdf69901bc1cbe9da7bddf91d743bfbbaa219336d8fd"
FIXTURE_ROWS = 5
CORPUS_MANIFEST_SHA256 = "ff950bf041717cc7c480cd1700a3fc2a9ffb9f6f6b6169279f2e53610498f377"  # ADAPTED: committed manifest at base bc5465541 / tip d09bcac86 (1a corpus re-scrub); round-1 value 53115781...
RECEIVER_OPT_OUT = ("blueprinter", "kb-writer")

PROG_ENV = "ENSEMBLE_BLUEPRINT_PROGRESSIVE"
SCOPE_ENV = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"

#: cell name -> (progressive value, scope value); ``None`` == UNSET.
CELLS: dict[str, tuple[str | None, str | None]] = {
    "C1_prog_unset_scope_unset": (None, None),
    "C2_prog_unset_scope_0": (None, "0"),
    "C3_prog_0_scope_unset": ("0", None),
    "C4_prog_0_scope_0": ("0", "0"),
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def classify_capability(allow) -> str:
    """The harness' classification rule (plan §4.5 rule 7)."""
    if not isinstance(allow, list) or not allow:
        return "capability_ambiguous"
    lowered = {str(item).lower() for item in allow}
    if "blueprint" in lowered or "blueprint_get" in lowered:
        return "tool_bearing"
    return "tool_less"


def load_receivers(agents_dir: Path) -> tuple[dict[str, dict], dict]:
    """The harness' receiver rule: ``agents/*/meta.json`` minus the opt-outs.

    Directories starting with ``_`` are skipped (templates); bracket-named
    dirs (``developer[v2]``) are read LITERALLY.
    """
    roles: dict[str, dict] = {}
    underscore_skipped: list[str] = []
    without_meta: list[str] = []
    for entry in sorted(agents_dir.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.startswith("_"):
            underscore_skipped.append(entry.name)
            continue
        meta_path = entry / "meta.json"
        if not meta_path.exists():
            without_meta.append(entry.name)
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        tools = meta.get("tools")
        if isinstance(tools, dict):
            allow = tools.get("allow")
        elif isinstance(tools, list):
            allow = tools
        else:
            allow = None
        roles[entry.name] = {
            "role": entry.name,
            "tools_allow": list(allow) if isinstance(allow, list) else None,
            "tools_allow_count": len(allow) if isinstance(allow, list) else 0,
            "capability": classify_capability(allow),
        }
    opted_out = sorted(name for name in roles if name in RECEIVER_OPT_OUT)
    for name in opted_out:
        roles.pop(name)
    caps = [info["capability"] for info in roles.values()]
    summary = {
        "agents_dir": str(agents_dir),
        "meta_files_on_disk": len(list(agents_dir.glob("*/meta.json"))),
        "underscore_skipped": underscore_skipped,
        "roles_without_meta": without_meta,
        "opted_out": opted_out,
        "receivers": len(roles),
        "tool_bearing": sorted(n for n, i in roles.items() if i["capability"] == "tool_bearing"),
        "tool_less": sorted(n for n, i in roles.items() if i["capability"] == "tool_less"),
        "capability_ambiguous": sorted(
            n for n, i in roles.items() if i["capability"] == "capability_ambiguous"
        ),
    }
    return roles, summary


def load_fixture(path: Path) -> tuple[list[SimpleNamespace], dict]:
    actual = sha256_file(path)
    if actual != FIXTURE_SHA256:
        raise SystemExit(
            f"FIXTURE INTEGRITY FAILED: {path} sha256 {actual} != pinned {FIXTURE_SHA256}"
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("blueprints") or data.get("rows") or []
    if len(rows) != FIXTURE_ROWS:
        raise SystemExit(f"FIXTURE ROW COUNT FAILED: {len(rows)} != {FIXTURE_ROWS}")
    matched = [
        SimpleNamespace(
            id=row.get("id"),
            slug=row.get("slug"),
            name=row.get("name"),
            kind=row.get("kind"),
            score=float(row.get("matched_score", 0.0)),
            content=row.get("content") or "",
            file_refs=list(row.get("file_refs") or []),
            tags=row.get("tags") or [],
        )
        for row in rows
    ]
    info = {
        "path": str(path),
        "sha256": actual,
        "sha256_verified": True,
        "row_count": len(rows),
        "bytes": path.stat().st_size,
        "names": [m.name for m in matched],
        "kinds": [m.kind for m in matched],
        "scores": [m.score for m in matched],
        "content_chars_total": sum(len(m.content) for m in matched),
    }
    return matched, info


def load_corpus_entry0(corpus_dir: Path) -> tuple[str, dict]:
    """The harness' default scope-seam task text: the manifest's FIRST entry."""
    manifest_path = corpus_dir / "manifest.json"
    m_sha = sha256_file(manifest_path)
    if m_sha != CORPUS_MANIFEST_SHA256:
        raise SystemExit(
            f"CORPUS MANIFEST INTEGRITY FAILED: {m_sha} != pinned {CORPUS_MANIFEST_SHA256}"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get("entries") or []
    if not entries:
        raise SystemExit("CORPUS MANIFEST EMPTY")
    first = entries[0]
    text_path = corpus_dir / str(first.get("file") or "")
    text = text_path.read_text(encoding="utf-8")
    info = {
        "source": f"corpus[0] ({first.get('id')})",
        "file": str(text_path),
        "manifest": str(manifest_path),
        "manifest_sha256": m_sha,
        "sha256": sha256_text(text),
        "chars": len(text),
        "whitespace_tokens": len(text.split()),
        "expected_sha256": first.get("sha256"),
        "expected_chars": first.get("chars"),
        "sha256_matches_manifest": sha256_text(text) == first.get("sha256"),
        "chars_match_manifest": len(text) == first.get("chars"),
    }
    return text, info


def set_cell(prog: str | None, scope: str | None) -> dict[str, str | None]:
    """Apply the cell's env state; return the effective values."""
    for var, value in ((PROG_ENV, prog), (SCOPE_ENV, scope)):
        if value is None:
            os.environ.pop(var, None)
        else:
            os.environ[var] = value
    return {PROG_ENV: os.environ.get(PROG_ENV), SCOPE_ENV: os.environ.get(SCOPE_ENV)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", required=True, help="the tree under test")
    ap.add_argument("--out", required=True, help="output JSON path")
    ap.add_argument("--fixture", required=True, help="committed REAL fixture path")
    ap.add_argument("--corpus-dir", required=True, help="committed corpus directory")
    ap.add_argument("--cell", default=None, help="render ONLY this cell")
    ap.add_argument("--skip-cell", action="append", default=[])
    ap.add_argument("--expect-receivers", type=int, default=51)
    args = ap.parse_args(argv)

    tree = Path(args.tree).resolve()
    sys.path.insert(0, str(tree))

    import daemon.services.context_messages as cm  # noqa: PLC0415

    resolved = Path(cm.__file__).resolve()
    if not resolved.is_relative_to(tree):
        print(
            f"IMPORT GUARD FAILED: daemon.services.context_messages resolved to "
            f"{resolved} which is NOT under the tree under test {tree}",
            file=sys.stderr,
        )
        return 3

    matched, fixture_info = load_fixture(Path(args.fixture).resolve())
    task_text, task_info = load_corpus_entry0(Path(args.corpus_dir).resolve())
    receivers, population = load_receivers(tree / "agents")
    if len(receivers) != args.expect_receivers:
        print(
            f"POPULATION FAILED: {len(receivers)} receivers != expected "
            f"{args.expect_receivers}",
            file=sys.stderr,
        )
        return 4

    # The scoper is 1a-only; the BASE tree does not have it.
    try:
        from daemon.services import _blueprint_scope as scoper  # noqa: PLC0415

        scoper_available = True
    except Exception:  # noqa: BLE001 — pre-1a tree
        scoper = None
        scoper_available = False

    encoder_status: dict = {}
    try:
        from daemon._token_encoder import encoder_status as _es  # noqa: PLC0415

        encoder_status = _es()
    except Exception:  # noqa: BLE001
        encoder_status = {"available": False, "source": "n/a (no daemon._token_encoder)"}

    out_cells: dict[str, dict] = {}
    cell_names = [args.cell] if args.cell else list(CELLS)
    for cell_name in cell_names:
        prog, scope = CELLS[cell_name]
        env_state = set_cell(prog, scope)
        # ENV-AT-CALL-TIME PROOF: the switch readers must reflect the env
        # state we just set (they read os.environ per call, not at import).
        progressive_now = cm.blueprint_progressive_enabled()
        scope_now = (
            cm.blueprint_scope_trim_enabled() if hasattr(cm, "blueprint_scope_trim_enabled") else None
        )
        roles_out: dict[str, dict] = {}
        for role, info in sorted(receivers.items()):
            allow = info["tools_allow"]
            meta = SimpleNamespace(tools=SimpleNamespace(allow=list(allow) if isinstance(allow, list) else None))
            before = dict(getattr(cm, "BLUEPRINT_SCOPE_RULE_COUNTS", {}) or {})
            try:
                text = cm._build_blueprint_block_text(
                    matched, agent_meta=meta, user_query=task_text
                )
                kwarg_accepted = True
            except TypeError as exc:
                if "user_query" not in str(exc):
                    raise
                text = cm._build_blueprint_block_text(matched, agent_meta=meta)
                kwarg_accepted = False
            after = dict(getattr(cm, "BLUEPRINT_SCOPE_RULE_COUNTS", {}) or {})
            delta = {k: after.get(k, 0) - before.get(k, 0) for k in after if after.get(k, 0) - before.get(k, 0)}
            rule = next(iter(delta)) if delta else None
            head_marker = text.split("\n", 1)[0][:120]
            if head_marker.startswith("Matched Project Blueprints: compact index"):
                kind = "compact_index"
            elif head_marker.startswith("Matched Project Blueprints (scoped"):
                kind = "scoped"
            elif head_marker.startswith("Matched Project Blueprints:"):
                kind = "full_verbatim"
            else:
                kind = "unclassified"
            detail = None
            if scoper_available and rule is not None:
                try:
                    full_chars = len(cm._build_blueprint_full_block(matched))
                    outcome = scoper.build_scoped_blueprint_block(
                        matched, task_text, agent_meta=meta, full_block_chars=full_chars
                    )
                    detail = {
                        "rule": outcome.rule,
                        "reason": (outcome.detail or {}).get("reason"),
                        "detail_keys": sorted((outcome.detail or {}).keys()),
                        "tau": (outcome.detail or {}).get("tau"),
                    }
                except Exception as exc:  # noqa: BLE001
                    detail = {"error": type(exc).__name__}
            roles_out[role] = {
                "sha256": sha256_text(text),
                "chars": len(text),
                "kind": kind,
                "head_marker": head_marker,
                "capability": info["capability"],
                "tools_allow_count": info["tools_allow_count"],
                "user_query_kwarg_accepted": kwarg_accepted,
                "fail_open_rule": rule,
                "fail_open_detail": detail,
            }
        out_cells[cell_name] = {
            "env": env_state,
            "progressive_enabled": progressive_now,
            "scope_trim_enabled": scope_now,
            "switch_readers_env_at_call_time": True,
            "roles": roles_out,
        }

    def _head_of(path: Path) -> str:
        import subprocess  # noqa: PLC0415

        try:
            res = subprocess.run(
                ["git", "-C", str(path), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            return res.stdout.strip()
        except Exception:  # noqa: BLE001
            return ""

    payload = {
        "probe": "G4_matrix",
        "tree": str(tree),
        "tree_head": _head_of(tree),
        "context_messages_file": str(resolved),
        "import_guard": "PASS",
        "scoper_available": scoper_available,
        "encoder_status": encoder_status,
        "fixture": fixture_info,
        "task_text": task_info,
        "population": {
            "count": population["receivers"],
            "roles": sorted(receivers),
            "tool_bearing": population["tool_bearing"],
            "tool_less": population["tool_less"],
            "capability_ambiguous": population["capability_ambiguous"],
            "opted_out": population["opted_out"],
            "underscore_skipped": population["underscore_skipped"],
            "roles_without_meta": population["roles_without_meta"],
            "meta_files_on_disk": population["meta_files_on_disk"],
        },
        "cells": out_cells,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8"
    )
    print(f"wrote {out_path} cells={list(out_cells)} receivers={len(receivers)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
