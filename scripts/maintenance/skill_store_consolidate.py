#!/usr/bin/env python3
"""Reversible status-flip consolidation of two skill names in one project.

Dry-run by default; --apply is required to mutate ANYTHING (both the forward
flips and --restore-from). Reads credentials from an env file (never ambient
env), builds the engine via sqlalchemy.engine.URL.create, and writes only
through daemon.services.skill_deactivation / SkillRepository.

Restore contract (--restore-from <receipt> --apply):
  * the receipt must carry this script's PLAN_SHA and PROJECT_ID;
  * it must be a real receipt (no `no_op: true`, non-empty `planned_flips`)
    with a `before` entry holding is_active+status for EVERY RETIRE id -- a
    missing or malformed entry is REFUSED, never defaulted to active;
  * each row must currently be retired (the canonical after-state) or already
    carry the receipt's pair (no-op); any other state is drift and REFUSES.
  Receipt-level refusals happen BEFORE any DB connection is made.

A post-apply re-run (nothing left to flip) is a no-op: it writes NO receipt
(the JSON says `no_op: true`), so a later restore can never silently no-op.

Usage:
    python scripts/maintenance/skill_store_consolidate.py \
        --env-file /home/nea/agents-ensemble/.env --expect-db ensemble_prod
    python scripts/maintenance/skill_store_consolidate.py \
        --env-file ... --expect-db ensemble_prod --apply --plan-sha <sha>
    python scripts/maintenance/skill_store_consolidate.py \
        --env-file ... --expect-db ensemble_prod --restore-from <receipt> --apply

Exit codes:
    0  ok ........... dry-run, apply complete, restore complete, or no-op
    1  unexpected ... unhandled error, post-condition FAIL, flip error
    2  refusal ...... drift / db mismatch / plan-sha mismatch / receipt
                       mismatch, unreadable or missing / restore without --apply
    3  in-use ....... apply skipped EVERY planned flip (rows in use); nothing written
    4  partial ...... apply flipped some rows but at least one planned row was
                       skipped as in-use (that name's post-condition is PARTIAL)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Canonical PG builder reference (read its signature; we mirror its
# URL.create + echo=False pattern because credentials come from --env-file,
# not from EnsembleConfig / ambient env).
from daemon.repositories.factory import (  # noqa: E402
    create_postgres_engine,
    create_skill_repository,
)
from daemon.repositories.skill.repository import (  # noqa: E402
    SkillRepository,
    SkillUsageRepository,
)
from daemon.repositories.skill.models import Skill, SkillUsageRecord  # noqa: E402
from daemon.repositories.instance.models import Instance, InstanceStatus  # noqa: E402
from daemon.constants import TERMINAL_INSTANCE_STATUSES  # noqa: E402
from daemon.services.skill_deactivation import (  # noqa: E402
    SkillPair,
    deactivate_skill,
    restore_skill_pair,
    resolve_data_dir,
)
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import URL  # noqa: E402
from sqlmodel import Session  # noqa: E402
from sqlmodel import select  # noqa: E402

PROJECT_ID = "71931ae0-0f25-5fbf-853b-2a78cc978d7e"
TARGET_NAMES = {"lane-disk-sweep", "resource-threshold-response"}

RETIRE_EXPECTED: List[Dict[str, Any]] = [
    {"id": "d225377c-8610-41cc-bb37-d1aeafe07199", "name": "lane-disk-sweep",
     "generation": 6, "status": "active", "is_active": True, "ab_test_group": None},
    {"id": "8e6a7ed3-ac4a-4ff4-9bc5-3e3c5aef662d", "name": "lane-disk-sweep",
     "generation": 4, "status": "active", "is_active": True, "ab_test_group": None},
    {"id": "b4a5cb52-a7b8-4896-99b6-1697b3e8ee8f", "name": "lane-disk-sweep",
     "generation": 0, "status": "active", "is_active": True, "ab_test_group": None},
    {"id": "9cfc9aae-ba25-4d40-b49c-d1e5d024be36", "name": "resource-threshold-response",
     "generation": 2, "status": "ab_testing", "is_active": True,
     "ab_test_group": "665386f0-3888-4e35-9166-82ec5492c2c8"},
    {"id": "9775d939-5abd-4140-b27d-2554e908a046", "name": "resource-threshold-response",
     "generation": 3, "status": "ab_testing", "is_active": True,
     "ab_test_group": "665386f0-3888-4e35-9166-82ec5492c2c8"},
]

KEEP_EXPECTED: List[Dict[str, Any]] = [
    {"id": "8fe0215c-597e-4880-b3ab-63a1ea75062c", "name": "lane-disk-sweep",
     "generation": 8, "status": "active", "is_active": True, "ab_test_group": None},
    {"id": "1a005702-6c49-4e65-98a6-d6ae33e24154", "name": "resource-threshold-response",
     "generation": 0, "status": "active", "is_active": True, "ab_test_group": None},
]

RETIRE_IDS = [r["id"] for r in RETIRE_EXPECTED]
KEEP_IDS = [r["id"] for r in KEEP_EXPECTED]

# Canonical plan (incl. expected before-values) for plan sha.
PLAN_OBJ = {
    "project_id": PROJECT_ID,
    "target_names": sorted(TARGET_NAMES),
    "retire": RETIRE_EXPECTED,
    "keep": KEEP_EXPECTED,
    "actions": [{"skill_id": rid, "op": "deactivate_skill"} for rid in RETIRE_IDS],
    "post_condition": "exactly one is_active=true row per name in project, and it is the KEEP id",
}
PLAN_CANONICAL = json.dumps(PLAN_OBJ, sort_keys=True, separators=(",", ":"))
PLAN_SHA = hashlib.sha256(PLAN_CANONICAL.encode("utf-8")).hexdigest()


def parse_env_file(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        out[key] = val
    return out


def parse_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    t = s.strip()
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(t)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def parse_version(content: Optional[str]) -> str:
    if not content:
        return "<none>"
    for line in content.splitlines()[:40]:
        m = re.match(r"\s*version:\s*(.+?)\s*$", line, re.IGNORECASE)
        if m:
            return m.group(1).strip().strip("\"'")
    m = re.search(r"(?m)^\s*version:\s*(.+?)\s*$", content, re.IGNORECASE)
    return m.group(1).strip().strip("\"'") if m else "<none>"


def fmt_null(v: Any) -> str:
    return "<NULL>" if v is None else str(v)


def live_instance_statuses() -> List[str]:
    """The non-terminal instance statuses, derived from ``InstanceStatus``.

    A row is "live" (its in-memory skill ids count as in-use) unless its
    status is terminal. The enum is the source of truth; the terminal
    members come from ``daemon.constants.TERMINAL_INSTANCE_STATUSES`` so a
    new status is live by default (fail-safe: never silently dropped).
    """
    terminal = {getattr(s, "value", None) or str(s)
                for s in TERMINAL_INSTANCE_STATUSES}
    return sorted(m.value for m in InstanceStatus if m.value not in terminal)


def validate_restore_receipt(receipt: Any, retire_ids: List[str],
                             plan_sha: str, project_id: str) -> List[str]:
    """Return the refusal reasons for a restore receipt (empty == OK).

    Pure: no DB, no printing. Each RETIRE id must have a usable ``before``
    entry -- defaulting a missing entry to active would recreate the very
    duplicate condition this consolidation removes.
    """
    reasons: List[str] = []
    if not isinstance(receipt, dict):
        return ["receipt is not a JSON object"]
    if receipt.get("no_op"):
        reasons.append("receipt is a no-op receipt (no_op: true) -- nothing was flipped")
    if receipt.get("plan_sha") != plan_sha:
        reasons.append(f"receipt plan_sha {receipt.get('plan_sha')!r} != PLAN_SHA {plan_sha!r}")
    if receipt.get("project_id") != project_id:
        reasons.append(f"receipt project_id {receipt.get('project_id')!r} != PROJECT_ID {project_id!r}")
    if not receipt.get("planned_flips"):
        reasons.append("receipt planned_flips is empty -- nothing was flipped")
    before_map = receipt.get("before")
    if not isinstance(before_map, dict):
        before_map = {}
        reasons.append("receipt has no `before` map")
    for rid in retire_ids:
        info = before_map.get(rid)
        if not isinstance(info, dict):
            reasons.append(f"{rid}: no `before` entry in receipt")
            continue
        if not isinstance(info.get("is_active"), bool):
            reasons.append(f"{rid}: `before.is_active` missing or not a bool")
        if not isinstance(info.get("status"), str) or not info.get("status").strip():
            reasons.append(f"{rid}: `before.status` missing or not a non-empty string")
    return reasons


def row_to_dict(row: Skill) -> Dict[str, Any]:
    content = row.content or ""
    return {
        "id": row.id,
        "name": row.name,
        "project_id": row.project_id,
        "version": parse_version(content),
        "generation": row.generation,
        "status": row.status,
        "is_active": bool(row.is_active),
        "ab_test_group": row.ab_test_group,
        "lineage_origin": row.lineage_origin,
        "source_skill_bank_id": row.source_skill_bank_id,
        "category": row.category,
        "auto_load": bool(row.auto_load),
        "total_selections": row.total_selections,
        "total_applied": row.total_applied,
        "total_completions": row.total_completions,
        "total_fallbacks": row.total_fallbacks,
        "consecutive_failures": row.consecutive_failures,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "last_used_at": row.last_used_at,
        "content_length": len(content),
        "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
    }


def print_row(r: Dict[str, Any]) -> None:
    print(f"  id={r['id']}")
    print(f"    name={r['name']}  project_id={r['project_id']}")
    print(f"    version={r['version']}  generation={r['generation']}")
    print(f"    status={r['status']}  is_active={r['is_active']}  ab_test_group={fmt_null(r['ab_test_group'])}")
    print(f"    lineage_origin={r['lineage_origin']}  source_skill_bank_id={fmt_null(r['source_skill_bank_id'])}")
    print(f"    category={r['category']}  auto_load={r['auto_load']}")
    print(f"    counters: sel={r['total_selections']} applied={r['total_applied']} "
          f"completions={r['total_completions']} fallbacks={r['total_fallbacks']} "
          f"consec_fail={r['consecutive_failures']}")
    print(f"    created_at={r['created_at']}  updated_at={r['updated_at']}  last_used_at={fmt_null(r['last_used_at'])}")
    print(f"    content: len={r['content_length']} sha256={r['content_sha256']}")


def is_retired(row: Optional[Skill]) -> bool:
    """True when the row already carries the canonical after-state pair."""
    return row is not None and row.status == "inactive" and not bool(row.is_active)


def drift_check(row: Optional[Skill], exp: Dict[str, Any],
                allow_retired: bool = False) -> List[str]:
    diffs: List[str] = []
    if row is None:
        diffs.append(f"{exp['id']}: row NOT FOUND")
        return diffs
    # A RETIRE row may already carry the after-state (idempotent re-run);
    # every other field must still match the expected before-values.
    retired = allow_retired and is_retired(row)
    checks = [
        ("project_id", row.project_id, PROJECT_ID),
        ("name", row.name, exp["name"]),
        ("generation", row.generation, exp["generation"]),
    ]
    if not retired:
        checks.append(("status", row.status, exp["status"]))
        checks.append(("is_active", bool(row.is_active), bool(exp["is_active"])))
    checks.append(("ab_test_group", row.ab_test_group, exp["ab_test_group"]))
    for field, got, want in checks:
        if got != want:
            diffs.append(f"{exp['id']}: {field} expected={want!r} got={got!r}")
    return diffs


def in_worktree(path: Path) -> bool:
    try:
        wt = REPO_ROOT.resolve()
        p = path.resolve()
        return p == wt or wt in p.parents
    except Exception:
        return False


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Reversible status-flip consolidation of two skill names in one project. "
                    "Dry-run by default; --apply is required to mutate (flips AND restore).",
        epilog="exit codes: 0 ok (incl. no-op) | 1 unexpected | 2 refusal (drift/db/"
               "plan-sha/receipt mismatch, restore without --apply) | 3 in-use (nothing "
               "written) | 4 partial (some rows skipped as in-use).",
    )
    ap.add_argument("--env-file", default="/home/nea/agents-ensemble/.env")
    ap.add_argument("--expect-db", default="ensemble_prod")
    ap.add_argument("--apply", action="store_true", default=False,
                    help="mutate: perform the planned flips, or the restore. Required for "
                         "both; without it the script only reads.")
    ap.add_argument("--plan-sha", default=None,
                    help=f"required with --apply for flips; must equal {PLAN_SHA}")
    ap.add_argument("--in-use-window-minutes", type=int, default=30)
    ap.add_argument("--restore-from", default=None,
                    help="receipt path; with --apply, restores each RETIRE id to the "
                         "receipt's `before` (is_active, status). The receipt must carry "
                         "this script's plan_sha and project_id.")
    ap.add_argument("--receipt-dir", default=None)
    args = ap.parse_args()

    # RESTORE receipt validation happens BEFORE any DB connection: a bad
    # receipt must refuse without touching the store.
    restore_receipt: Optional[Dict[str, Any]] = None
    if args.restore_from:
        if not args.apply:
            print("ERROR: --restore-from mutates the store; --apply is required "
                  "(refusing before any DB connection)", file=sys.stderr)
            return 2
        receipt_path = Path(args.restore_from)
        if not receipt_path.is_file():
            print(f"ERROR: receipt not found: {receipt_path}", file=sys.stderr)
            return 2
        try:
            restore_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"ERROR: cannot read receipt {receipt_path}: {type(e).__name__}: {e}",
                  file=sys.stderr)
            return 2
        reasons = validate_restore_receipt(restore_receipt, RETIRE_IDS, PLAN_SHA, PROJECT_ID)
        if reasons:
            print("ERROR: receipt REFUSED -- refusing to restore:", file=sys.stderr)
            for reason in reasons:
                print(f"  {reason}", file=sys.stderr)
            return 2
        print("restore receipt: OK (plan_sha + project_id + before-entries match)")

    # Parse credentials from file only.
    env_path = Path(args.env_file)
    if not env_path.is_file():
        print(f"ERROR: env file not found: {env_path}", file=sys.stderr)
        return 1
    env = parse_env_file(env_path)
    required = ["POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER",
                "POSTGRES_PASSWORD", "POSTGRES_DB"]
    missing = [k for k in required if k not in env or env[k] == ""]
    # PASSWORD may legitimately be empty? require presence only for others
    missing = [k for k in required if k not in env]
    if missing:
        print(f"ERROR: missing keys in env file: {missing}", file=sys.stderr)
        return 1
    host = env["POSTGRES_HOST"]
    port = int(env["POSTGRES_PORT"])
    user = env["POSTGRES_USER"]
    password = env["POSTGRES_PASSWORD"]
    db = env["POSTGRES_DB"]

    url = URL.create(
        drivername="postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=port,
        database=db,
        query={"connect_timeout": "30"},
    )
    engine = create_engine(url, echo=False)

    try:
        # DB name guard.
        with Session(engine) as s:
            actual_db = s.execute(text("SELECT current_database()")).scalar()
        if actual_db != args.expect_db:
            print(f"ERROR: db mismatch: expected {args.expect_db!r} got {actual_db!r}", file=sys.stderr)
            return 2

        skill_repo = create_skill_repository(engine=engine, create_tables=False)
        usage_repo = SkillUsageRepository(engine)

        # RESTORE mode (--apply already required; receipt already validated).
        if restore_receipt is not None:
            before_map = restore_receipt["before"]
            print("=== RESTORE MODE ===")
            print(f"receipt: {args.restore_from}")
            restored: List[str] = []
            for rid in RETIRE_IDS:
                info = before_map[rid]
                pair = SkillPair(is_active=bool(info["is_active"]),
                                 status=str(info["status"]))
                row = skill_repo.get(rid)
                if row is None:
                    print(f"ERROR: {rid}: row NOT FOUND -- refusing", file=sys.stderr)
                    return 2
                current = SkillPair(is_active=bool(row.is_active), status=str(row.status))
                if current == pair:
                    print(f"  {rid}: already {pair.is_active}/{pair.status} -- no-op")
                    continue
                if not is_retired(row):
                    print(f"ERROR: {rid}: drift -- current is {current.is_active}/"
                          f"{current.status}, not the retired after-state; refusing "
                          f"(receipt wants {pair.is_active}/{pair.status})", file=sys.stderr)
                    return 2
                updated = restore_skill_pair(skill_repo, rid, pair)
                if updated is None:
                    print(f"ERROR: {rid}: restore returned None", file=sys.stderr)
                    return 1
                restored.append(rid)
                print(f"  restored {rid}: is_active={pair.is_active} status={pair.status} -> OK")
            print("\n" + json.dumps({"mode": "restore", "receipt": args.restore_from,
                                     "restored": restored}, sort_keys=True))
            return 0

        # BEFORE-state.
        print("=" * 80)
        print("BEFORE STATE (project=%s)" % PROJECT_ID)
        print("=" * 80)
        items, total = skill_repo.list(project_id=PROJECT_ID, active_only=False, limit=100000)
        target_rows = [r for r in items if r.name in TARGET_NAMES]
        # group by name
        by_name: Dict[str, List[Skill]] = {}
        for r in target_rows:
            by_name.setdefault(r.name, []).append(r)
        before_dicts: Dict[str, Dict[str, Any]] = {}
        for name in sorted(TARGET_NAMES):
            print(f"\n--- name={name} ({len(by_name.get(name, []))} rows) ---")
            for r in sorted(by_name.get(name, []), key=lambda x: (x.generation, x.id)):
                d = row_to_dict(r)
                before_dicts[r.id] = d
                print_row(d)
        print(f"\n(total project rows={total}, target-name rows={len(target_rows)})")

        # Drift guard.
        print("\n" + "=" * 80)
        print("DRIFT GUARD")
        print("=" * 80)
        all_expected = RETIRE_EXPECTED + KEEP_EXPECTED
        retire_id_set = set(RETIRE_IDS)
        diffs: List[str] = []
        for exp in all_expected:
            row = skill_repo.get(exp["id"])
            diffs.extend(drift_check(row, exp, allow_retired=exp["id"] in retire_id_set))
        # also ensure project_id on rows (already in drift_check)
        if diffs:
            print("DRIFT DETECTED — refusing to proceed:")
            for d in diffs:
                print(f"  {d}")
            return 2
        print("  all RETIRE/KEEP rows match expected values: OK")

        # Current-state partition for RETIRE rows (idempotent re-run support).
        already_retired: List[str] = []
        planned_flips: List[str] = []
        for exp in RETIRE_EXPECTED:
            if is_retired(skill_repo.get(exp["id"])):
                already_retired.append(exp["id"])
            else:
                planned_flips.append(exp["id"])

        # Planned flips.
        print("\n" + "=" * 80)
        print("PLANNED FLIPS")
        print("=" * 80)
        for exp in RETIRE_EXPECTED:
            print(f"  {exp['id']}  {exp['name']}  gen={exp['generation']}")
            if exp["id"] in already_retired:
                print("      already retired — no-op")
                continue
            print(f"      status: {exp['status']} -> inactive")
            print(f"      is_active: True -> False")
            print(f"      ab_test_group: {fmt_null(exp['ab_test_group'])} -> unchanged")
        for exp in KEEP_EXPECTED:
            print(f"  {exp['id']}  {exp['name']}  gen={exp['generation']}  no-op (keep)")
        print("\n  post-condition to assert on apply:")
        print("    exactly one is_active=true row per name in the project,")
        print("    and it is the KEEP id.")

        # In-use check.
        live_statuses = live_instance_statuses()
        print("\n" + "=" * 80)
        print(f"IN-USE CHECK (window={args.in_use_window_minutes} min)")
        print(f"  live instance statuses (non-terminal, derived from InstanceStatus): {live_statuses}")
        print("=" * 80)
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=args.in_use_window_minutes)
        in_use: Dict[str, Dict[str, int]] = {}
        with Session(engine) as s:
            # One query: every non-terminal instance; reused for every RETIRE id.
            istmt = select(Instance).where(Instance.status.in_(live_statuses))
            instances = list(s.exec(istmt))
            for exp in RETIRE_EXPECTED:
                rid = exp["id"]
                # usage records
                stmt = select(SkillUsageRecord).where(SkillUsageRecord.skill_id == rid)
                usage_rows = list(s.exec(stmt))
                recent_usage = [u for u in usage_rows
                                if parse_iso(u.created_at) is not None
                                and parse_iso(u.created_at) >= cutoff]
                # live instances
                live_count = 0
                for inst in instances:
                    md = inst.instance_metadata or {}
                    ids = md.get("last_injected_skill_ids")
                    if isinstance(ids, list):
                        if rid in ids:
                            live_count += 1
                    elif ids == rid:
                        live_count += 1
                in_use[rid] = {
                    "usage_recent": len(recent_usage),
                    "usage_total": len(usage_rows),
                    "live_instances": live_count,
                }
                print(f"  {rid}  ({exp['name']} gen={exp['generation']})")
                print(f"      skill_usage_records: total={len(usage_rows)} recent_in_window={len(recent_usage)}")
                print(f"      live instances ({'/'.join(live_statuses)}) referencing id: {live_count}")

        # Restore procedure.
        print("\n" + "=" * 80)
        print("RESTORE PROCEDURE (verbatim inverse)")
        print("=" * 80)
        for exp in RETIRE_EXPECTED:
            rid = exp["id"]
            b = before_dicts[rid]
            print(f"  restore_skill_pair(skill_repo, \"{rid}\", "
                  f"SkillPair(is_active={b['is_active']}, status=\"{b['status']}\"))")
        print("  NOTE: updated_at WILL change on any service-layer flip and on any restore.")
        print("        Restorability is defined on status/is_active/ab_test_group only.")

        print("\n" + "=" * 80)
        print("RETIRE VOCABULARY DECISION")
        print("=" * 80)
        print("  The store has no status='superseded' rows and no sanctioned skill writer emits it.")
        print("  retire = status='inactive' + is_active=false via deactivate_skill.")
        print("  ab_test_group is NOT modified (recorded before/after to prove it).")

        # Apply gate.
        if args.apply:
            if args.plan_sha != PLAN_SHA:
                print(f"ERROR: plan-sha mismatch: expected {PLAN_SHA} got {args.plan_sha}", file=sys.stderr)
                return 2
            # in-use skip (per-row, never all-or-nothing)
            skipped_in_use = [rid for rid, info in in_use.items()
                              if info["usage_recent"] > 0 or info["live_instances"] > 0]
            for rid in skipped_in_use:
                print(f"IN-USE SKIP: {rid} — NOT retired (in use)")

            to_flip = [rid for rid in planned_flips if rid not in skipped_in_use]

            # No-op re-run: nothing left to flip -> write NO receipt. A receipt
            # here would carry before=(already retired) and make a later restore
            # a silent no-op.
            if not to_flip:
                print("\n  no_op: true (planned_flips empty after in-use skips) — no receipt written")
                verdict = "IN_USE" if skipped_in_use else "NO_OP"
                code = 3 if skipped_in_use else 0
                out_json = {
                    "mode": "apply",
                    "db": args.expect_db,
                    "plan_sha": PLAN_SHA,
                    "retire": RETIRE_IDS,
                    "keep": KEEP_IDS,
                    "in_use": in_use,
                    "planned_flips": planned_flips,
                    "already_retired": already_retired,
                    "skipped_in_use": skipped_in_use,
                    "writes_performed": 0,
                    "no_op": True,
                    "verdict": verdict,
                    "exit_code": code,
                    "receipt": None,
                }
                print("\n" + json.dumps(out_json, sort_keys=True))
                return code

            # receipt dir guard
            receipt_dir = Path(args.receipt_dir) if args.receipt_dir else resolve_data_dir()
            if in_worktree(receipt_dir):
                print(f"ERROR: receipt dir inside git worktree refused: {receipt_dir}", file=sys.stderr)
                return 2
            receipt_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            receipt_path = receipt_dir / f"skill_store_consolidation_receipt_{ts}.json"

            receipt = {
                "plan_sha": PLAN_SHA,
                "project_id": PROJECT_ID,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "before": {rid: {"is_active": before_dicts[rid]["is_active"],
                                 "status": before_dicts[rid]["status"],
                                 "ab_test_group": before_dicts[rid]["ab_test_group"],
                                 "generation": before_dicts[rid]["generation"],
                                 "name": before_dicts[rid]["name"]}
                           for rid in RETIRE_IDS},
                "full_before_rows": before_dicts,
                "retire": RETIRE_IDS,
                "keep": KEEP_IDS,
                "planned_flips": planned_flips,
                "already_retired": already_retired,
                "skipped_in_use": skipped_in_use,
                "no_op": False,
            }
            # write-ahead (atomic)
            fd, tmp = tempfile.mkstemp(dir=str(receipt_dir))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(receipt, f, indent=2, sort_keys=True)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, receipt_path)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            print(f"\n  wrote receipt: {receipt_path}")

            # flip (skip in-use rows and already-retired no-ops)
            flipped: List[str] = []
            try:
                for rid in RETIRE_IDS:
                    if rid in skipped_in_use:
                        continue
                    if rid in already_retired:
                        print(f"  skip {rid}: already retired — no-op")
                        continue
                    updated = deactivate_skill(skill_repo, rid)
                    if updated is None:
                        raise RuntimeError(f"deactivate returned None for {rid}")
                    flipped.append(rid)
                    print(f"  flipped {rid}: OK")
            except Exception as e:
                print(f"ERROR during flip: {e}", file=sys.stderr)
                print(f"  flipped so far: {flipped}", file=sys.stderr)
                print("  restore commands:", file=sys.stderr)
                for rid in flipped:
                    b = before_dicts[rid]
                    print(f"    restore_skill_pair(skill_repo, \"{rid}\", "
                          f"SkillPair(is_active={b['is_active']}, status=\"{b['status']}\"))", file=sys.stderr)
                return 1

            # AFTER-state
            print("\n" + "=" * 80)
            print("AFTER STATE")
            print("=" * 80)
            items2, total2 = skill_repo.list(project_id=PROJECT_ID, active_only=False, limit=100000)
            target_rows2 = [r for r in items2 if r.name in TARGET_NAMES]
            by_name2: Dict[str, List[Skill]] = {}
            for r in target_rows2:
                by_name2.setdefault(r.name, []).append(r)
            for name in sorted(TARGET_NAMES):
                print(f"\n--- name={name} ({len(by_name2.get(name, []))} rows) ---")
                for r in sorted(by_name2.get(name, []), key=lambda x: (x.generation, x.id)):
                    print_row(row_to_dict(r))

            # assert post-condition, PER NAME: a name with a skipped (in-use)
            # row gets the PARTIAL verdict; every other name must still assert
            # exactly-one-active == KEEP.
            ok = True
            partial_names: List[str] = []
            skipped_name_by_id = {next(e["name"] for e in RETIRE_EXPECTED if e["id"] == rid): rid
                                  for rid in skipped_in_use}
            for name in sorted(TARGET_NAMES):
                keep_id = next(k["id"] for k in KEEP_EXPECTED if k["name"] == name)
                keep_row = next((r for r in by_name2.get(name, []) if r.id == keep_id), None)
                if keep_row is None or not keep_row.is_active or keep_row.status != "active":
                    ok = False
                    print(f"  ASSERT FAIL: {name} KEEP row {keep_id} is not active/active", file=sys.stderr)
                for rid in flipped:
                    row = next((r for r in by_name2.get(name, []) if r.id == rid), None)
                    if row is not None and (row.is_active or row.status != "inactive"):
                        ok = False
                        print(f"  ASSERT FAIL: flipped row {rid} not inactive/false", file=sys.stderr)
                if name in skipped_name_by_id:
                    partial_names.append(name)
                    print(f"  post-condition PARTIAL: {name} still has an in-use active row "
                          f"({skipped_name_by_id[name]})", file=sys.stderr)
                    continue
                active_rows = [r for r in by_name2.get(name, []) if r.is_active]
                if len(active_rows) != 1 or active_rows[0].id != keep_id:
                    ok = False
                    print(f"  ASSERT FAIL: {name} active rows are not exactly [KEEP {keep_id}]: "
                          f"{[r.id for r in active_rows]}", file=sys.stderr)
            if not ok:
                print("  post-condition FAILED", file=sys.stderr)
                return 1
            if partial_names:
                print(f"\n  post-condition PARTIAL for names {partial_names}: "
                      f"skipped rows still active (in use): {skipped_in_use} -> exit 4",
                      file=sys.stderr)
            else:
                print("\n  post-condition: OK")

            out_json = {
                "mode": "apply",
                "db": args.expect_db,
                "plan_sha": PLAN_SHA,
                "retire": RETIRE_IDS,
                "keep": KEEP_IDS,
                "in_use": in_use,
                "planned_flips": planned_flips,
                "already_retired": already_retired,
                "skipped_in_use": skipped_in_use,
                "partial_names": partial_names,
                "writes_performed": len(flipped),
                "no_op": False,
                "verdict": "PARTIAL" if partial_names else "OK",
                "exit_code": 4 if partial_names else 0,
                "receipt": str(receipt_path),
            }
            print("\n" + json.dumps(out_json, sort_keys=True))
            return 4 if partial_names else 0

        # Dry-run output JSON.
        no_op = not planned_flips
        out_json = {
            "mode": "dry-run",
            "db": args.expect_db,
            "plan_sha": PLAN_SHA,
            "retire": RETIRE_IDS,
            "keep": KEEP_IDS,
            "in_use": in_use,
            "planned_flips": planned_flips,
            "already_retired": already_retired,
            "writes_performed": 0,
            "no_op": no_op,
            "verdict": "NO_OP" if no_op else "PLANNED",
        }
        print("\n" + json.dumps(out_json, sort_keys=True))
        return 0
    except Exception as e:
        # Never print a traceback containing the URL; print type+msg only.
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        try:
            engine.dispose()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
