#!/usr/bin/env python3
"""G5 driver: run G5_truth_table.py once per (switch, value) cell.

Every cell is an isolated subprocess under the binding FENCE:
  env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER -u POSTGRES_PASSWORD
      -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES -u ENSEMBLE_CONFIG
      [-u <SWITCH> for UNSET cells]
      PYTHONPATH=<tree> ENSEMBLE_SELF_ENV=dev
      ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 PYTHONDONTWRITEBYTECODE=1
      HOME=<FAKE_HOME> GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build <venv python> <worker> ...

Modes:
  run   --tree T --out TSV [--base]   : execute all cells, write TSV
  diff  --head TSV --base TSV        : cell-for-cell identity verdict (6 switches)
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[5]
CANONICAL_PYTHON = Path(os.environ.get("ENSEMBLE_CANONICAL_PYTHON", str(REPO_ROOT.parent / "ensemble-src" / ".venv" / "bin" / "python")))
PY = str(CANONICAL_PYTHON if CANONICAL_PYTHON.exists() else Path(sys.executable))
ENV = "/usr/bin/env"
WORKER = Path(__file__).with_name("G5_truth_table.py")

# (label, raw value) -- 18 cells per switch
VALUES = [
    ("UNSET", "__UNSET__"),
    ("1", "1"),
    ("0", "0"),
    ("false", "false"),
    ("FALSE", "FALSE"),
    ("False", "False"),
    ("no", "no"),
    ("NO", "NO"),
    ("off", "off"),
    ("OFF", "OFF"),
    (" 0 ", " 0 "),
    ("0 ", "0 "),
    (" 0", " 0"),
    ("", ""),
    ("yes", "yes"),
    ("on", "on"),
    ("true", "true"),
    ("2", "2"),
]

# The six Phase-0 switches are the HEAD-vs-BASE comparable set.
PHASE0 = [
    "ENSEMBLE_SLIM_TOOL_DOCSTRINGS",
    "ENSEMBLE_BASH_COMPACT",
    "ENSEMBLE_PROC_LOGS_BOUND",
    "ENSEMBLE_BLUEPRINT_PROGRESSIVE",
    "ENSEMBLE_METADATA_ABSOLUTE_CAP",
    "ENSEMBLE_SKILL_DEDUP_TURN1",
]
SEVENTH = "ENSEMBLE_BLUEPRINT_SCOPE_TRIM"

SCRUB = [
    "POSTGRES_DB",
    "POSTGRES_HOST",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_PORT",
    "DATABASE_URL",
    "DATABASE_URL_POSTGRES",
    "ENSEMBLE_CONFIG",
]


def run_cell(tree: str, switch: str, label: str, raw: str, fake_home: str):
    cmd = [ENV]
    for name in SCRUB:
        cmd += ["-u", name]
    if raw == "__UNSET__":
        cmd += ["-u", switch]
    cmd += [
        f"PYTHONPATH={tree}",
        "ENSEMBLE_SELF_ENV=dev",
        "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0",
        "PYTHONDONTWRITEBYTECODE=1",
        f"HOME={fake_home}",
        "GOMODCACHE=/home/nea/go/pkg/mod",
        "GOCACHE=/home/nea/.cache/go-build",
        PY,
        str(WORKER),
        "--tree", tree,
        "--switch", switch,
        "--value", raw,
    ]
    t0 = time.monotonic()
    p = subprocess.run(cmd, cwd=tree, capture_output=True, text=True, timeout=120)
    secs = time.monotonic() - t0
    result = "ERR"
    files = []
    for line in p.stdout.splitlines():
        if line.startswith("RESULT|"):
            result = line.split("|", 3)[3]
        elif line.startswith("FILE|"):
            files.append(line)
    return result, p.returncode, secs, files, p.stdout, p.stderr


def do_run(args) -> int:
    tree = os.path.realpath(args.tree)
    switches = list(PHASE0) if args.base else list(PHASE0) + [SEVENTH]
    fake_home = args.fake_home
    os.makedirs(fake_home, exist_ok=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n_ok = n_err = 0
    total_secs = 0.0
    with out.open("w", encoding="utf-8") as fh:
        fh.write("#switch\tvalue_label\tbool\trc\truntime_s\n")
        for sw in switches:
            for label, raw in VALUES:
                result, rc, secs, files, stdout, stderr = run_cell(
                    tree, sw, label, raw, fake_home
                )
                total_secs += secs
                if rc == 0 and result in ("True", "False"):
                    n_ok += 1
                else:
                    n_err += 1
                    print(f"CELL_ERR {sw} {label!r} rc={rc} secs={secs:.3f}", file=sys.stderr)
                    print(stdout, file=sys.stderr)
                    print(stderr, file=sys.stderr)
                fh.write(f"{sw}\t{label}\t{result}\t{rc}\t{secs:.4f}\n")
                fh.flush()
    print(
        f"RUN tree={tree} cells={len(switches) * len(VALUES)} "
        f"ok={n_ok} err={n_err} total_s={total_secs:.2f} out={out}"
    )
    return 1 if n_err else 0


def read_tsv(path: str):
    d = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            sw, label, result, rc, secs = line.rstrip("\n").split("\t")
            d[(sw, label)] = (result, int(rc))
    return d


def do_diff(args) -> int:
    head = read_tsv(args.head)
    base = read_tsv(args.base)
    keys = sorted(k for k in head if k[0] in PHASE0)
    mismatches = []
    for k in keys:
        h = head.get(k)
        b = base.get(k)
        if h is None or b is None or h[0] != b[0]:
            mismatches.append((k, h, b))
    print(f"DIFF comparable_cells={len(keys)} mismatches={len(mismatches)}")
    for k, h, b in mismatches:
        print(f"  MISMATCH {k}: HEAD={h} BASE={b}")
    print("VERDICT=" + ("IDENTICAL" if not mismatches else "NOT_IDENTICAL"))
    return 1 if mismatches else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("run")
    r.add_argument("--tree", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--base", action="store_true")
    r.add_argument("--fake-home", required=True)
    r.set_defaults(func=do_run)
    d = sub.add_parser("diff")
    d.add_argument("--head", required=True)
    d.add_argument("--base", required=True)
    d.set_defaults(func=do_diff)
    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
