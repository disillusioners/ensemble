#!/usr/bin/env python3
"""Sonic pack asset — re-render a PARKED rig view's page as the ANGULAR SHELL.

WHY THIS EXISTS
    tests/e2e/live_view_notify_real_creator.py ``--phase park`` publishes
    every parked view with the TEMPLATE renderer (its ``publish_view`` calls
    the reference harness's ``publish_interactive_view`` which renders
    ``render_interactive_page``). The tester's commission needs the ANGULAR
    SHELL under the same parked rig (same view row, same questions, same
    passcode row, same write token).

    The publish-side renderer seam is ``daemon/tools/live_view_qa.py``
    ``_render_page_for`` — publish AND rotate both go through it, and the
    rotate path re-renders an EXISTING page file with the SAME renderer the
    page was published with. This helper is the rotate path's SHELL branch,
    applied to a parked view: it classifies nothing (it re-renders the page
    file IN PLACE with ``renderer="shell"``), using the view's OWN view_id /
    write_token / title so the served page is byte-equivalent to a
    ``view_qa_publish(renderer="shell")`` page for the same view.

    It writes the page into BOTH reports roots the rig maintains (``data/``
    for MAIN, ``sidecar-data/`` for the public-surface sidecar — the sidecar
    is the origin the browser hits).

FENCES
    * Reads the raw write token from the wave's ``state.json`` and NEVER
      prints it — evidence carries ``sha8`` only (the rig's own discipline).
    * Writes ONLY inside the wave root (the escape guard refuses a wave root
      that does not look like the rig's ``notify-real-creator-XXXXXXXX``).
    * The template page bytes are preserved next to the page (``.template-orig``
      suffix) so the rig's original fixture is recoverable byte-for-byte.

Usage:
    python3 qa_shell_sonic_shellize.py --wt <worktree> --wave <wave_root> \
        --labels A,D [--venv-python <path>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

WAVE_PREFIX = "notify-real-creator-"

#: The in-file python snippet run with the WORKTREE's venv so the render is
#: the worktree's own code (the same fence the reference harness uses for its
#: in-process renders).
_SNIPPET = r"""
import hashlib, json, os, shutil, sys
from pathlib import Path
from daemon.services.live_view_qa_render import render_qa_shell_page

spec = json.loads(os.environ["SHELLIZE_SPEC"])
out = []
for item in spec["views"]:
    page = render_qa_shell_page(
        Path(spec["template_path"]).read_text(encoding="utf-8"),
        view_id=item["view_id"],
        write_token=item["write_token"],
    )
    targets = [Path(p) for p in item["targets"]]
    backed_up = []
    for t in targets:
        t.parent.mkdir(parents=True, exist_ok=True)
        if t.exists():
            bak = t.with_suffix(t.suffix + ".template-orig")
            if not bak.exists():
                shutil.copy2(t, bak)
                backed_up.append(str(bak))
        t.write_text(page, encoding="utf-8")
    out.append({
        "view_id": item["view_id"],
        "token_sha8": hashlib.sha256(item["write_token"].encode()).hexdigest()[:8],
        "page_bytes": len(page.encode("utf-8")),
        "targets": [str(t) for t in targets],
        "template_backups": backed_up,
    })
print(json.dumps(out))
"""


def sha8(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:8]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wt", required=True, help="the tester worktree (repo root)")
    parser.add_argument("--wave", required=True, help="the rig wave root (from park.json)")
    parser.add_argument("--labels", required=True, help="comma-separated view labels, e.g. A,D")
    parser.add_argument("--venv-python", default="", help="defaults to <wt>/.venv/bin/python")
    args = parser.parse_args(argv)

    wt = Path(args.wt).resolve()
    wave = Path(args.wave).resolve()
    if not wave.name.startswith(WAVE_PREFIX):
        print(f"REFUSED: wave root does not look like a rig wave: {wave.name}", file=sys.stderr)
        return 2
    state_path = wave / "state.json"
    if not state_path.is_file():
        print(f"REFUSED: no wave state at {state_path}", file=sys.stderr)
        return 2
    state = json.loads(state_path.read_text(encoding="utf-8"))
    views = state.get("views") or {}
    template_path = wt / "frontend" / "dist" / "frontend" / "browser" / "qa-app" / "index.html"
    if not template_path.is_file():
        print(f"REFUSED: the qa-app shell bundle is not built: {template_path}", file=sys.stderr)
        return 2

    selected = []
    for label in [x.strip() for x in args.labels.split(",") if x.strip()]:
        view = views.get(label)
        if not view:
            print(f"REFUSED: label {label!r} not in the wave views", file=sys.stderr)
            return 2
        rel = view["rel_path"]
        selected.append(
            {
                "view_id": view["view_id"],
                "write_token": view["write_token"],
                "targets": [
                    str(wave / "data" / "reports" / rel),
                    str(wave / "sidecar-data" / "reports" / rel),
                ],
                "label": label,
            }
        )

    venv_python = Path(args.venv_python) if args.venv_python else wt / ".venv" / "bin" / "python"
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(wt),
        "PYTHONDONTWRITEBYTECODE": "1",
        "SHELLIZE_SPEC": json.dumps({"template_path": str(template_path), "views": selected}),
        "SYSTEM_ENCRYPTION_KEY": "unused-render-is-offline",
    }
    proc = subprocess.run(
        [str(venv_python), "-c", _SNIPPET],
        env=env, capture_output=True, text=True, timeout=120, cwd=str(wt),
    )
    if proc.returncode != 0:
        print("shellize failed: " + proc.stderr.strip()[-1500:], file=sys.stderr)
        return 1
    # Evidence: sha8 fingerprints only — never the raw tokens.
    results = json.loads(proc.stdout.strip().splitlines()[-1])
    for row, sel in zip(results, selected):
        row["label"] = sel["label"]
    print(json.dumps({"shellized": results, "wave_root": str(wave)}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
