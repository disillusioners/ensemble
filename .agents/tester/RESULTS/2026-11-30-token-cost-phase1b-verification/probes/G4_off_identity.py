#!/usr/bin/env python3
"""G4_off_identity.py — Phase 1b GATE G4, item 3 + 4: OFF BYTE-IDENTITY.

With ``ENSEMBLE_OUTPUT_COMPACTOR=0`` the compactor must be BYPASSED ENTIRELY:
every captured output must come back exactly as the pre-1b behaviour produced
it. The 62 committed corpus files are pushed through THREE call shapes and the
sha256 of each result is recorded for a byte-for-byte comparison against the
BASE tree (bc5465541 — the Phase-1a merge, i.e. PRE-1b).

Shapes (identical composition on both trees; the HEAD side prepends the 1b
compactor call, which MUST be a no-op when the global switch is OFF):

  (a) bash seam      HEAD: bash._apply_output_compaction(text, None)
                           + bash.compact_bash_output(text)          (bash.py:1849-1851)
                      BASE: compact_bash_output(text)                (bash.py:1825)
  (b) proc_logs seam HEAD: proc_tools._apply_output_compaction(text)
                           + _tail_truncate.tail_truncate(text, max_lines=None)  (proc_tools.py:2798-2799)
                      BASE: tail_truncate(text, max_lines=None)      (proc_tools.py:2772)
  (c) direct call    HEAD: _output_compactor.compact(text)          (OFF => must return the input)
                      BASE: the RAW TEXT ITSELF (the module does not exist at BASE —
                            pre-1b behaviour of a direct call is the identity)

Item 4 is recorded per shape: "compacted:" marker absent + raw presence
(every input line present). For (a)/(b) Phase 0's unconditional head+tail net
may positionally drop lines — that is TODAY's behaviour, identical on both
trees (the byte-identity is the proof); raw presence is therefore asserted
unconditionally only for shape (c), and COUNTED for (a)/(b).

Usage:
  G4_off_identity.py --tree <tree> --mode head --out <json>
  G4_off_identity.py --tree <tree> --mode base --out <json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

GLOBAL_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR"
FAMILY_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES"


def load_corpus(corpus_dir: str) -> list[dict]:
    base = Path(corpus_dir)
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    entries = manifest["entries"]
    assert len(entries) == 62, f"expected 62 corpus entries, got {len(entries)}"
    out = []
    for e in entries:
        p = base / e["file"]
        text = p.read_text(encoding="utf-8")
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        assert sha == e.get("sha256"), f"corpus sha mismatch for {e['file']}"
        out.append(
            {
                "id": e["id"],
                "family": e["family"],
                "file": e["file"],
                "text": text,
                "raw_sha256": sha,
                "raw_lines": len(text.split("\n")),
                "raw_chars": len(text),
            }
        )
    return out


def all_lines_present(output: str, text: str) -> bool:
    """True when every input line appears in the output (raw presence)."""
    out_lines = set(output.split("\n"))
    return all(line in out_lines for line in text.split("\n"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--mode", required=True, choices=("head", "base"))
    ap.add_argument("--out", required=True)
    ap.add_argument(
        "--corpus-dir",
        default=None,
        help="the corpus fixture dir (defaults to <tree>/tests/benchmarks/fixtures/"
        "output_compactor). The BASE tree predates the corpus — the fixture is DATA, so "
        "the BASE leg reads it from the HEAD tree; the tree only supplies the CODE under test.",
    )
    args = ap.parse_args(argv)
    tree = str(Path(args.tree).resolve())
    sys.path.insert(0, tree)

    corpus = load_corpus(
        args.corpus_dir
        or str(Path(tree) / "tests" / "benchmarks" / "fixtures" / "output_compactor")
    )
    rows: list[dict] = []
    head_state = {}

    if args.mode == "head":
        os.environ[GLOBAL_SWITCH] = "0"
        os.environ.pop(FAMILY_SWITCH, None)
        import daemon.tools._output_compactor as oc  # noqa: PLC0415
        import daemon.tools.bash  # noqa: PLC0415,F401
        import daemon.tools.proc_tools  # noqa: PLC0415,F401
        import daemon.tools._tail_truncate as tt  # noqa: PLC0415,F401
        import daemon.services.context_messages  # noqa: PLC0415,F401

        mods = {
            "daemon.tools._output_compactor": Path(oc.__file__).resolve(),
            "daemon.tools.bash": Path(sys.modules["daemon.tools.bash"].__file__).resolve(),
            "daemon.tools.proc_tools": Path(sys.modules["daemon.tools.proc_tools"].__file__).resolve(),
            "daemon.services.context_messages": Path(
                sys.modules["daemon.services.context_messages"].__file__
            ).resolve(),
            "daemon.tools._tail_truncate": Path(tt.__file__).resolve(),
        }
        for name, path in mods.items():
            if not str(path).startswith(tree):
                print(f"IMPORT GUARD FAILED: {name} -> {path}", file=sys.stderr)
                return 3
        head_state = {
            "modules": {k: str(v) for k, v in mods.items()},
            "global_switch": GLOBAL_SWITCH,
            "global_enabled": oc.global_enabled(),
            "disabled_families": sorted(oc.disabled_families()),
            "bash_seam_lines": {
                "_apply_output_compaction": "bash.py:1849",
                "compact_bash_output": "bash.py:1851",
            },
            "proc_seam_lines": {
                "_apply_output_compaction": "proc_tools.py:2798",
                "tail_truncate": "proc_tools.py:2799",
            },
        }
        if head_state["global_enabled"]:
            print("FENCE FAILURE: the compactor is still enabled with the switch at 0", file=sys.stderr)
            return 4

        bm = sys.modules["daemon.tools.bash"]
        pm = sys.modules["daemon.tools.proc_tools"]
        for entry in corpus:
            text = entry["text"]
            a = bm.compact_bash_output(bm._apply_output_compaction(text, None))
            b = tt.tail_truncate(pm._apply_output_compaction(text), max_lines=None)
            c = oc.compact(text)
            rows.append(
                {
                    "id": entry["id"],
                    "family": entry["family"],
                    "file": entry["file"],
                    "raw_sha256": entry["raw_sha256"],
                    "raw_chars": entry["raw_chars"],
                    "raw_lines": entry["raw_lines"],
                    "shape_a_bash_seam_sha256": hashlib.sha256(a.encode("utf-8")).hexdigest(),
                    "shape_b_proc_seam_sha256": hashlib.sha256(b.encode("utf-8")).hexdigest(),
                    "shape_c_direct_sha256": hashlib.sha256(c.encode("utf-8")).hexdigest(),
                    "shape_a_marker": "compacted:" in a,
                    "shape_b_marker": "compacted:" in b,
                    "shape_c_marker": "compacted:" in c,
                    "shape_a_all_lines_present": all_lines_present(a, text),
                    "shape_b_all_lines_present": all_lines_present(b, text),
                    "shape_c_all_lines_present": all_lines_present(c, text),
                    "shape_c_equals_input": c == text,
                }
            )
    else:
        import daemon.tools.bash  # noqa: PLC0415,F401
        import daemon.tools._tail_truncate as tt  # noqa: PLC0415,F401

        bm = sys.modules["daemon.tools.bash"]
        mods = {
            "daemon.tools.bash": Path(bm.__file__ if hasattr(bm, "__file__") else "").resolve()
            if hasattr(bm, "__file__")
            else Path(tree) / "daemon/tools/bash.py",
            "daemon.tools._tail_truncate": Path(tt.__file__).resolve(),
        }
        for name, path in mods.items():
            if not str(path).startswith(tree):
                print(f"IMPORT GUARD FAILED: {name} -> {path}", file=sys.stderr)
                return 3
        head_state = {
            "modules": {k: str(v) for k, v in mods.items()},
            "note": "BASE (bc5465541) — pre-1b: no _output_compactor module exists; shape (c) "
            "reference is the RAW TEXT ITSELF (identity).",
            "base_seam_lines": {"compact_bash_output": "bash.py:1825", "tail_truncate": "proc_tools.py:2772"},
        }
        for entry in corpus:
            text = entry["text"]
            a = bm.compact_bash_output(text)
            b = tt.tail_truncate(text, max_lines=None)
            rows.append(
                {
                    "id": entry["id"],
                    "family": entry["family"],
                    "file": entry["file"],
                    "raw_sha256": entry["raw_sha256"],
                    "shape_a_bash_seam_sha256": hashlib.sha256(a.encode("utf-8")).hexdigest(),
                    "shape_b_proc_seam_sha256": hashlib.sha256(b.encode("utf-8")).hexdigest(),
                    "shape_c_direct_sha256": entry["raw_sha256"],
                }
            )

    payload = {
        "probe": "G4_off_identity",
        "mode": args.mode,
        "tree": tree,
        "tree_head": subprocess.run(
            ["git", "-C", tree, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30
        ).stdout.strip(),
        "state": head_state,
        "corpus_files": len(rows),
        "rows": rows,
    }
    Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(
        f"wrote {args.out}  mode={args.mode} files={len(rows)} "
        f"head={payload['tree_head'][:12]}"
    )
    print(f"probe sha256: {hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
