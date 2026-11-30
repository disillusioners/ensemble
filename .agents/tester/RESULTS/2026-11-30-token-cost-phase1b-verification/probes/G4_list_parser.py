#!/usr/bin/env python3
"""G4_list_parser.py — Phase 1b GATE G4, item 2: the PER-FAMILY disable list.

`ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES` is a LIST-VALUED disable switch parsed by
a SMALL DEDICATED PARSER (`daemon.tools._output_compactor.disabled_families`),
NOT by the boolean helper `env_flag_enabled` (plan §4).

Leg A — parse truth table: UNSET/empty => no family disabled; comma list;
        whitespace; case; duplicates; unknown names (ignored with ONE warn —
        the log record is CAPTURED via a logging handler).
Leg B — SEMANTICS: with the list set to each family in turn, that family's
        output is UNCOMPACTED (byte-identical, no marker) while the other
        families still compact. One representative corpus file per family.

KNOWN CAVEAT (measured, reported): the corpus has NO compacting representative
for grep / ls / ls_find — every one of their files is a STRICT never_worse
no-op (output == input, no marker, even fully enabled; plan §3.3: 31 of the 62
entries are byte-identical no-ops). For those three families the check is
therefore "uncompacted in BOTH states (byte-identical)", not
"uncompacted-when-disabled vs compacted-when-enabled". The compacting
representatives (pytest / pytest_collect / git_diff) carry the
"other families still compact" assertion.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import subprocess
import sys
from pathlib import Path

FAMILY_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES"
GLOBAL_SWITCH = "ENSEMBLE_OUTPUT_COMPACTOR"

PARSE_CASES = [
    ("UNSET", None),
    ("empty string", ""),
    ("whitespace-only", "   "),
    ("pytest_collect", "pytest_collect"),
    ("pytest_collect,git_diff", "pytest_collect,git_diff"),
    ("' pytest , git_diff ' (whitespace)", " pytest , git_diff "),
    ("PYTEST_COLLECT (case)", "PYTEST_COLLECT"),
    ("pytest,pytest (duplicates)", "pytest,pytest"),
    ("bogus (unknown)", "bogus"),
    ("pytest_collect,bogus", "pytest_collect,bogus"),
]


def load_corpus(tree: str) -> list[dict]:
    """The 62 committed corpus entries, in manifest order, sha-verified."""
    base = Path(tree) / "tests" / "benchmarks" / "fixtures" / "output_compactor"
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
                "path": str(p),
                "text": text,
                "sha256": sha,
            }
        )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tree", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    tree = str(Path(args.tree).resolve())
    sys.path.insert(0, tree)

    import daemon.tools._output_compactor as oc  # noqa: PLC0415

    for name, mod in (
        ("daemon.tools._output_compactor", Path(oc.__file__).resolve()),
    ):
        if not str(mod).startswith(tree):
            print(f"IMPORT GUARD FAILED: {name} -> {mod}", file=sys.stderr)
            return 3

    # ── LEG A: the parse truth table ─────────────────────────────────────
    records: list[dict] = []
    all_ok = True
    print("LEG A — parse truth table (disabled_families())")
    for label, raw in PARSE_CASES:
        os.environ.pop(FAMILY_SWITCH, None)
        oc.reset_config()  # re-arm the warn-once bookkeeping for every case
        captured: list[logging.LogRecord] = []

        class _Capture(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:  # noqa: D102
                captured.append(record)

        handler = _Capture(level=logging.WARNING)
        root = logging.getLogger()
        root.addHandler(handler)
        try:
            if raw is not None:
                os.environ[FAMILY_SWITCH] = raw
            resolved = sorted(oc.disabled_families())
        finally:
            root.removeHandler(handler)
        if raw is None:
            expected: list[str] = []
        else:
            tokens = {p.strip().lower() for p in raw.split(",") if p.strip()}
            expected = sorted(t for t in tokens if t in oc.KNOWN_FAMILIES)
        ok = resolved == expected
        all_ok = all_ok and ok
        warn_msgs = [r.getMessage() for r in captured if r.levelno == logging.WARNING]
        records.append(
            {
                "case": label,
                "raw": raw,
                "resolved_disabled_families": resolved,
                "expected": expected,
                "warn_records": len(warn_msgs),
                "warn_messages": warn_msgs,
                "verdict": "PASS" if ok else "FAIL",
            }
        )
        print(f"  {label:<36} -> {str(resolved) if resolved else '{}':<40} warns={len(warn_msgs)}  {records[-1]['verdict']}")
        if warn_msgs:
            for m in warn_msgs:
                print(f"      WARN: {m[:150]}")

    # ── LEG B: semantics — per-family disable vs the other families ──────
    print("\nLEG B — semantics (one representative corpus file per family)")
    corpus = load_corpus(tree)
    families = sorted(oc.KNOWN_FAMILIES)
    reps: dict[str, dict] = {}
    rep_notes: dict[str, str] = {}
    # pick, per family, a representative that COMPACTS when fully enabled;
    # fall back to the first entry when none does (documented caveat).
    for fam in families:
        chosen = None
        for entry in corpus:
            if entry["family"] != fam:
                continue
            os.environ.pop(FAMILY_SWITCH, None)
            oc.reset_config()
            out = oc.compact(entry["text"], family=fam)
            if "compacted:" in out and out != entry["text"]:
                chosen = entry
                break
        if chosen is None:
            chosen = next(e for e in corpus if e["family"] == fam)
            rep_notes[fam] = (
                "NO compacting representative exists on this corpus (every file in this "
                "family is a strict never_worse no-op — output == input, no marker, even "
                "fully enabled); the disable-vs-enabled comparison is byte-identical both ways."
            )
        else:
            rep_notes[fam] = "compacts when enabled (marker + strictly shorter)"
        reps[fam] = chosen
        print(f"  rep {fam:<16} -> {chosen['file'][:60]:<62} [{rep_notes[fam][:60]}]")

    sem_rows = []
    sem_ok = True
    for fam in families:
        os.environ.pop(FAMILY_SWITCH, None)
        os.environ[GLOBAL_SWITCH] = "1"
        os.environ[FAMILY_SWITCH] = fam
        oc.reset_config()
        row = {"disabled_family": fam, "reps": {}}
        row_ok = True
        for other in families:
            entry = reps[other]
            out = oc.compact(entry["text"], family=other)
            unchanged = out == entry["text"]
            has_marker = "compacted:" in out
            if other == fam:
                # the disabled family MUST be uncompacted
                good = unchanged and not has_marker
                role = "disabled (must be uncompacted)"
            else:
                compacts = rep_notes[other].startswith("compacts")
                good = (has_marker and not unchanged) if compacts else (unchanged and not has_marker)
                role = "other (must still compact)" if compacts else "other (no-op family — byte-identical in both states)"
            row["reps"][other] = {
                "role": role,
                "output_equals_input": unchanged,
                "has_marker": has_marker,
                "verdict": "PASS" if good else "FAIL",
            }
            row_ok = row_ok and good
        row["verdict"] = "PASS" if row_ok else "FAIL"
        sem_ok = sem_ok and row_ok
        sem_rows.append(row)
        bad = [o for o, v in row["reps"].items() if v["verdict"] == "FAIL"]
        print(f"  FAMILIES={fam:<16} -> {row['verdict']}" + (f"  offenders={bad}" if bad else ""))

    payload = {
        "probe": "G4_list_parser",
        "tree": tree,
        "tree_head": subprocess.run(
            ["git", "-C", tree, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30
        ).stdout.strip(),
        "known_families": sorted(oc.KNOWN_FAMILIES),
        "parse_cases": records,
        "parse_verdict": "PASS" if all_ok else "FAIL",
        "semantics": {
            "representatives": {f: {"file": reps[f]["file"], "note": rep_notes[f]} for f in families},
            "rows": sem_rows,
            "verdict": "PASS" if sem_ok else "FAIL",
            "caveat": "grep / ls / ls_find have NO compacting representative on the committed "
            "corpus (31 of 62 entries are strict never_worse no-ops); for those families the "
            "disable is byte-identical in both states by construction.",
        },
        "verdict": "PASS" if (all_ok and sem_ok) else "FAIL",
    }
    Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    probe_sha = hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()
    print(f"\nwrote {args.out}  parse={payload['parse_verdict']} semantics={payload['semantics']['verdict']}")
    print(f"probe sha256: {probe_sha}")
    return 0 if payload["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
