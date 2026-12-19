#!/usr/bin/env python3
"""Reversible status-flip consolidation of two skill names in one project.

Dry-run by default; --apply required to mutate. Reads credentials from an
env file (never ambient env), builds the engine via sqlalchemy.engine.URL.create,
and writes only through daemon.services.skill_deactivation / SkillRepository.

Usage:
    python scripts/maintenance/skill_store_consolidate.py \
        --env-file /home/nea/agents-ensemble/.env --expect-db ensemble_prod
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
from daemon.repositories.instance.models import Instance  # noqa: E402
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", default="/home/nea/agents-ensemble/.env")
    ap.add_argument("--expect-db", default="ensemble_prod")
    ap.add_argument("--apply", action="store_true", default=False)
    ap.add_argument("--plan-sha", default=None)
    ap.add_argument("--in-use-window-minutes", type=int, default=30)
    ap.add_argument("--restore-from", default=None)
    ap.add_argument("--receipt-dir", default=None)
    args = ap.parse_args()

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

        # RESTORE mode.
        if args.restore_from:
            receipt_path = Path(args.restore_from)
            if not receipt_path.is_file():
                print(f"ERROR: receipt not found: {receipt_path}", file=sys.stderr)
                return 1
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            before_map = receipt.get("before", {})
            print("=== RESTORE MODE ===")
            print(f"receipt: {receipt_path}")
            for rid in RETIRE_IDS:
                info = before_map.get(rid, {})
                pair = SkillPair(is_active=bool(info.get("is_active", True)),
                                 status=str(info.get("status", "active")))
                updated = restore_skill_pair(skill_repo, rid, pair)
                print(f"  restored {rid}: is_active={pair.is_active} status={pair.status} -> {updated is not None}")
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
        print("\n" + "=" * 80)
        print(f"IN-USE CHECK (window={args.in_use_window_minutes} min)")
        print("=" * 80)
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=args.in_use_window_minutes)
        in_use: Dict[str, Dict[str, int]] = {}
        with Session(engine) as s:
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
                istmt = select(Instance).where(Instance.status.in_(["running", "idle", "waiting_children"]))
                instances = list(s.exec(istmt))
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
                print(f"      live instances (running/idle/waiting_children) referencing id: {live_count}")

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

            # assert post-condition
            ok = True
            for name in TARGET_NAMES:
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
                if not skipped_in_use:
                    active_rows = [r for r in by_name2.get(name, []) if r.is_active]
                    if len(active_rows) != 1 or active_rows[0].id != keep_id:
                        ok = False
                        print(f"  ASSERT FAIL: {name} active row is not the KEEP id {keep_id}", file=sys.stderr)
            if not ok:
                print("  post-condition FAILED", file=sys.stderr)
                return 1
            if skipped_in_use:
                print(f"  post-condition PARTIAL: skipped rows still active (in use): {skipped_in_use}",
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
                "writes_performed": len(flipped),
                "receipt": str(receipt_path),
            }
            print("\n" + json.dumps(out_json, sort_keys=True))
            return 0

        # Dry-run output JSON.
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
