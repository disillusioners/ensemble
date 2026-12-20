#!/usr/bin/env python3
"""Sonic pack asset — DB row counts for a parked rig view (never echoes creds).

Reads the wave's ``state.json`` (view ids per label) and the WORKTREE ``.env``
(POSTGRES_*) — both parsed inside this process; the output carries row COUNTS
and hash fingerprints only.

Counted, per view label:
  job_queue_items  — notify-lane rows (idempotency_key LIKE 'qa-notify:<view>:%')
  task             — notify-lane tasks (work_id IN those job ids)
  message_queue    — notify-lane queue rows (message_id joined via task)
  commits          — live_view_interactive_commits rows for the view
  answers          — live_view_interactive_answers rows for the view
  notify_state     — 1 row + the committed/notified hash EQUALITY flags (sha8 only)

Usage:
  python3 qa_shell_sonic_dbcounts.py --wt <worktree> --wave <wave_root> --labels A,D
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

WAVE_PREFIX = "notify-real-creator-"


def sha8(value: str | None) -> str | None:
    if not value:
        return None
    return hashlib.sha256(str(value).encode()).hexdigest()[:8]


_SNIPPET = r"""
import hashlib, json, os
import psycopg

spec = json.loads(os.environ["DBCOUNT_SPEC"])
conn = psycopg.connect(
    host=os.environ["PG_HOST"], port=os.environ["PG_PORT"],
    dbname=os.environ["PG_DB"], user=os.environ["PG_USER"],
    password=os.environ["PG_PASSWORD"],
)
out = {}
for label, view_id in spec["views"].items():
    prefix = "qa-notify:" + view_id + ":%"
    q = lambda sql: conn.execute(sql).fetchone()[0]
    row = {}
    row["job_queue_items"] = q(
        "SELECT COUNT(*) FROM job_queue_items WHERE idempotency_key LIKE '" + prefix + "'")
    row["task"] = q(
        "SELECT COUNT(*) FROM task WHERE work_id IN (SELECT job_id FROM job_queue_items "
        "WHERE idempotency_key LIKE '" + prefix + "')")
    row["message_queue"] = q(
        "SELECT COUNT(*) FROM message_queue mq JOIN task t ON t.message_id = mq.message_id "
        "WHERE t.work_id IN (SELECT job_id FROM job_queue_items "
        "WHERE idempotency_key LIKE '" + prefix + "')")
    row["commits"] = q(
        "SELECT COUNT(*) FROM live_view_interactive_commits WHERE view_id = '" + view_id + "'")
    row["answers"] = q(
        "SELECT COUNT(*) FROM live_view_interactive_answers WHERE view_id = '" + view_id + "'")
    ns = conn.execute(
        "SELECT last_notified_hash, last_notified_at "
        "FROM live_view_interactive_view_notify_state WHERE view_id = '" + view_id + "'").fetchone()
    if ns:
        row["notify_state"] = {
            "last_notified_hash_sha8": hashlib.sha256((ns[0] or "").encode()).hexdigest()[:8] if ns[0] else None,
            "last_notified_at": str(ns[1]) if ns[1] else None,
        }
    else:
        row["notify_state"] = None
    out[label] = {"view_id": view_id, "counts": row}
conn.close()
print(json.dumps(out))
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wt", required=True)
    parser.add_argument("--wave", required=True)
    parser.add_argument("--labels", required=True, help="comma-separated, e.g. A,D")
    args = parser.parse_args(argv)

    wt = Path(args.wt).resolve()
    wave = Path(args.wave).resolve()
    if not wave.name.startswith(WAVE_PREFIX):
        print(f"REFUSED: not a rig wave root: {wave.name}", file=sys.stderr)
        return 2

    env_file = wt / ".env"
    if not env_file.is_file():
        print(f"REFUSED: no WT/.env at {env_file}", file=sys.stderr)
        return 2
    pg = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"):
            pg[key] = value.strip().strip('"').strip("'")
    missing = [k for k in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD") if not pg.get(k)]
    if missing:
        print(f"REFUSED: WT/.env missing {missing}", file=sys.stderr)
        return 2

    state = json.loads((wave / "state.json").read_text(encoding="utf-8"))
    views = state.get("views") or {}
    selected = {}
    for label in [x.strip() for x in args.labels.split(",") if x.strip()]:
        view = views.get(label)
        if not view:
            print(f"REFUSED: label {label!r} not in the wave views", file=sys.stderr)
            return 2
        selected[label] = view["view_id"]

    venv_python = wt / ".venv" / "bin" / "python"
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DBCOUNT_SPEC": json.dumps({"views": selected}),
        "PG_HOST": pg["POSTGRES_HOST"],
        "PG_PORT": pg["POSTGRES_PORT"],
        "PG_DB": pg["POSTGRES_DB"],
        "PG_USER": pg["POSTGRES_USER"],
        "PG_PASSWORD": pg["POSTGRES_PASSWORD"],
    }
    proc = subprocess.run(
        [str(venv_python), "-c", _SNIPPET],
        env=env, capture_output=True, text=True, timeout=120, cwd=str(wt),
    )
    if proc.returncode != 0:
        print("dbcounts failed: " + proc.stderr.strip()[-1200:], file=sys.stderr)
        return 1
    print(proc.stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
