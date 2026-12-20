#!/usr/bin/env python3
"""Sonic pack asset — DIRECT API legs against the parked rig (proof item g).

Runs on the SAME parked rig the browser legs run on (real sidecar + real DB
rows), via plain HTTP — no browser. Tokens come from the wave's state.json
parsed INSIDE this process and are NEVER printed (sha8 fingerprints only).

Legs (each records status + body + Retry-After + the notify-lane row counts
AFTER the leg, and each leg's expected shape):
  dedup200       unchanged-set /notify → 200 {"notified": false, "reason":
                 "no_changes_since_last_notify"} — ZERO new rows
  unauthorized   /notify with a WRONG token → 401 {"error": "write_token_invalid"}
                 — ZERO new rows
  cap429         exhaust the per-view cap (max_per_hour=5): 4× (answer+notify
                 200) then one more notify → 429 {"error": "notify_rate_limited"}
                 + Retry-After — ZERO rows for the capped request
  superseded     view C's /notify (creator superseded) → refused, ZERO rows
  terminated     view T's /notify (creator terminated) → 409/4xx
                 {"error": "creator_instance_terminated"} — ZERO rows

Usage:
  python3 qa_shell_sonic_apilegs.py --wt <worktree> --wave <wave_root> \
      --labels A,C,T --out <evidence_dir> [--cap-consumed N]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

WAVE_PREFIX = "notify-real-creator-"


def sha8(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:8]


def post_json(url: str, token: str, payload: dict, timeout: float = 30.0):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "X-View-Write-Token": token},
        method="POST",
    )
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            retry_after = resp.headers.get("Retry-After")
            return resp.status, body, retry_after, round(time.monotonic() - started, 3)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        return exc.code, body, retry_after, round(time.monotonic() - started, 3)


def parse_env_file(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def db_counts(wt: Path, view_id: str, pg: dict) -> dict:
    """Notify-lane row counts for ONE view (the rig's own idempotency prefix)."""
    prefix = f"qa-notify:{view_id}:%"
    snippet = (
        "import json, os, psycopg\n"
        "conn = psycopg.connect(host=os.environ['PG_HOST'], port=os.environ['PG_PORT'], "
        "dbname=os.environ['PG_DB'], user=os.environ['PG_USER'], password=os.environ['PG_PASSWORD'])\n"
        "p = os.environ['PREFIX']\n"
        "v = os.environ['VIEW']\n"
        "out = {}\n"
        "out['job_queue_items'] = conn.execute(\"SELECT COUNT(*) FROM job_queue_items WHERE idempotency_key LIKE '\" + p + \"'\").fetchone()[0]\n"
        "out['task'] = conn.execute(\"SELECT COUNT(*) FROM task WHERE work_id IN (SELECT job_id FROM job_queue_items WHERE idempotency_key LIKE '\" + p + \"')\").fetchone()[0]\n"
        "out['message_queue'] = conn.execute(\"SELECT COUNT(*) FROM message_queue mq JOIN task t ON t.message_id = mq.message_id WHERE t.work_id IN (SELECT job_id FROM job_queue_items WHERE idempotency_key LIKE '\" + p + \"')\").fetchone()[0]\n"
        "out['commits'] = conn.execute(\"SELECT COUNT(*) FROM live_view_interactive_commits WHERE view_id = '\" + v + \"'\").fetchone()[0]\n"
        "print(json.dumps(out))\n"
    )
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PG_HOST": pg["POSTGRES_HOST"],
        "PG_PORT": pg["POSTGRES_PORT"],
        "PG_DB": pg["POSTGRES_DB"],
        "PG_USER": pg["POSTGRES_USER"],
        "PG_PASSWORD": pg["POSTGRES_PASSWORD"],
        "PREFIX": prefix,
        "VIEW": view_id,
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    proc = subprocess.run(
        [str(wt / ".venv" / "bin" / "python"), "-c", snippet],
        env=env, capture_output=True, text=True, timeout=120, cwd=str(wt),
    )
    if proc.returncode != 0:
        return {"_error": proc.stderr.strip()[-400:]}
    return json.loads(proc.stdout.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wt", required=True)
    parser.add_argument("--wave", required=True)
    parser.add_argument("--labels", default="A,C,T")
    parser.add_argument("--out", required=True)
    parser.add_argument("--cap-consumed", type=int, default=1,
                        help="cap slots already consumed for label A (the shell's 200)")
    args = parser.parse_args(argv)

    wt = Path(args.wt).resolve()
    wave = Path(args.wave).resolve()
    if not wave.name.startswith(WAVE_PREFIX):
        print(f"REFUSED: not a rig wave root: {wave.name}", file=sys.stderr)
        return 2
    park = json.loads((wave / "park.json").read_text(encoding="utf-8"))
    state = json.loads((wave / "state.json").read_text(encoding="utf-8"))
    views_state = state.get("views") or {}
    views_park = {v["label"]: v for v in park.get("views", [])}
    sidecar_base = park["sidecar_base"].rstrip("/")
    pg = parse_env_file(wt / ".env")
    missing = [k for k in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD") if not pg.get(k)]
    if missing:
        print(f"REFUSED: WT/.env missing {missing}", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    results: dict = {}
    ok = True

    # ── label A: dedup → unauthorized → cap exhaustion ──────────────
    a = views_state.get("A")
    if a:
        base = f"{sidecar_base}/views/public/interactive/{a['view_id']}"
        token = a["write_token"]

        counts0 = db_counts(wt, a["view_id"], pg)
        # dedup: the set is UNCHANGED since the shell's 200 → dedup answer
        status, body, retry, ms = post_json(f"{base}/notify", token, {"message": "notify-real-creator A"})
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"_raw": body[:300]}
        counts1 = db_counts(wt, a["view_id"], pg)
        dedup_rows_delta = counts1["job_queue_items"] - counts0["job_queue_items"]
        results["dedup200"] = {
            "status": status, "body": parsed, "retry_after": retry, "elapsed_s": ms,
            "rows_after": counts1, "rows_delta": dedup_rows_delta,
            "expected": "200 notified=false reason=no_changes_since_last_notify, zero new rows",
        }
        ok &= status == 200 and parsed.get("notified") is False \
            and parsed.get("reason") == "no_changes_since_last_notify" and dedup_rows_delta == 0

        # unauthorized: a WRONG token
        status, body, retry, ms = post_json(f"{base}/notify", "not-the-real-token-00000000", {"message": "bad token leg"})
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"_raw": body[:300]}
        counts2 = db_counts(wt, a["view_id"], pg)
        results["unauthorized"] = {
            "status": status, "body": parsed, "retry_after": retry,
            "rows_after": counts2,
            "rows_delta": counts2["job_queue_items"] - counts1["job_queue_items"],
            "token_sent_sha8": sha8("not-the-real-token-00000000"),
            "expected": "401 write_token_invalid, zero new rows",
        }
        ok &= status == 401 and parsed.get("error") == "write_token_invalid" \
            and counts2["job_queue_items"] == counts1["job_queue_items"]

        # cap exhaustion: max_per_hour=5; --cap-consumed already burned by the shell
        cap = 5
        consumed = max(0, int(args.cap_consumed))
        cap_evidence = []
        target_successes = cap - consumed
        for i in range(max(0, target_successes)):
            ans_status, ans_body, _r, _ms = post_json(
                f"{base}/answer", token,
                {"question_id": (views_park.get("A", {}).get("question_ids") or [None])[0],
                 "value": f"cap leg answer {i} — {time.time_ns()}"},
            )
            status, body, retry, ms = post_json(f"{base}/notify", token, {"message": f"notify-real-creator A cap {i}"})
            try:
                parsed = json.loads(body)
            except Exception:
                parsed = {"_raw": body[:300]}
            cap_evidence.append({
                "answer_status": ans_status, "notify_status": status,
                "notified": parsed.get("notified"), "reason": parsed.get("reason"),
            })
            time.sleep(0.4)
        # ONE more answer so the final notify is NOT the dedup — the cap
        # itself must refuse it (dedup 200 would be a false pass).
        post_json(
            f"{base}/answer", token,
            {"question_id": (views_park.get("A", {}).get("question_ids") or [None])[0],
             "value": f"cap leg answer final — {time.time_ns()}"},
        )
        status, body, retry, ms = post_json(f"{base}/notify", token, {"message": "notify-real-creator A cap final"})
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"_raw": body[:300]}
        counts3 = db_counts(wt, a["view_id"], pg)
        results["cap429"] = {
            "cap_max_per_hour": cap,
            "consumed_before": consumed,
            "successes_issued": cap_evidence,
            "status": status, "body": parsed, "retry_after": retry, "elapsed_s": ms,
            "rows_after": counts3,
            "expected": "429 notify_rate_limited + Retry-After, rows stay at 5",
        }
        ok &= status == 429 and parsed.get("error") == "notify_rate_limited" \
            and bool(retry) and counts3["job_queue_items"] <= cap

    # ── labels C (superseded) and T (terminated) ────────────────────
    # The required gate fires BEFORE the creator refusal, so each leg first
    # answers the view's required question (commit stays durable — the
    # refusal taxonomy is "commit durable, notified false, dedup not burned");
    # the ZERO-ROWS claim is scoped to the NOTIFY-LANE rows.
    for label, expect in (("C", "superseded"), ("T", "terminated")):
        v = views_state.get(label)
        if not v:
            continue
        base = f"{sidecar_base}/views/public/interactive/{v['view_id']}"
        counts0 = db_counts(wt, v["view_id"], pg)
        ans_status, _ans_body, _r, _ms = post_json(
            f"{base}/answer", v["write_token"],
            {"question_id": (views_park.get(label, {}).get("question_ids") or [None])[0],
             "value": f"{expect} leg answer — {time.time_ns()}"},
        )
        status, body, retry, ms = post_json(
            f"{base}/notify", v["write_token"], {"message": f"notify-real-creator {label}"})
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"_raw": body[:300]}
        counts1 = db_counts(wt, v["view_id"], pg)
        results[label] = {
            "expected": expect,
            "answer_status": ans_status,
            "status": status, "body": parsed, "retry_after": retry, "elapsed_s": ms,
            "rows_after": counts1,
            "notify_rows_delta": counts1["job_queue_items"] - counts0["job_queue_items"],
        }
        if expect == "superseded":
            ok &= status == 503 and parsed.get("error") == "creator_instance_not_found" \
                and parsed.get("creator_instance_status") == "superseded" \
                and counts1["job_queue_items"] == 0
        else:
            ok &= status == 503 and parsed.get("error") == "creator_instance_terminated" \
                and parsed.get("creator_instance_status") == "terminated" \
                and counts1["job_queue_items"] == 0

    evidence = {"labels": args.labels, "cap_consumed_at_start": args.cap_consumed, "legs": results, "all_pass": bool(ok)}
    (out_dir / "apilegs.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps(evidence, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
