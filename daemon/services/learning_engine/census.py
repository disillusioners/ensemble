"""Surface census reader (P1 T1.8, T1.9). Read-only."""

from __future__ import annotations

import uuid as _uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .alias import load_alias_table, dangling_findings


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_uuid(v: Any) -> bool:
    try:
        _uuid.UUID(str(v))
        return True
    except Exception:
        return False


SOURCE_KINDS = ("schedule", "job_queue_fire", "engine_job", "daemon_loop", "board_output", "db_view")

SOURCE_ID_SHAPE = {
    "schedule": "uuid",
    "job_queue_fire": "uuid",
    "engine_job": "name",
    "daemon_loop": "module_path",
    "board_output": "uuid",
    "db_view": "view_name",
}

# central-maintenance-weekly-v2 ambiguity (AC9/D1.13): carried unresolved.
CENTRAL_MAINTENANCE_WEEKLY_V2 = {
    "row": "central-maintenance-weekly-v2",
    # item 2: an id LIST holds ids only — the "unknown" sentinel lives in
    # `candidate_reason`, never inside the list.
    "candidate_agent_ids": [],
    "candidate_reason": "not yet adjudicated",
    "resolved": False,
    "reason": "owning agent id not established (8 vs 9 armed disagreement); candidates not yet adjudicated",
}


@dataclass
class Surface:
    source_kind: str
    source_id: str
    alias_job_id: str | None = None
    alias_module_info: str | None = None
    armed_one_shot: bool = False
    recurring: bool = False
    dead: bool = False
    status: str = "unknown"
    extra: dict = field(default_factory=dict)


def classify_census_state(legacy_on: bool, spec_registered: bool, flag_readable: bool) -> str:
    """Truth table (D1.21): two UNKNOWN cells; never 'stopped' for those."""
    if (not legacy_on) and spec_registered:
        return "unknown"
    if spec_registered and (not flag_readable):
        return "unknown"
    if legacy_on and spec_registered and flag_readable:
        return "running"
    # legacy off, spec not registered, flag readable -> stopped (dispatched once)
    if (not legacy_on) and (not spec_registered) and flag_readable:
        return "stopped"
    return "unknown"


def read_schedules(rows: list[dict]) -> list[Surface]:
    # B2(d) gap note: the id chain includes a source_id FALLBACK — the
    # source_configs row id is `id`; `source_id`/`config_id` are tolerated
    # fixture-shape variants so hermetic fixtures need no schema massaging.
    out = []
    for r in rows:
        sid = r.get("id") or r.get("source_id") or r.get("config_id")
        armed = bool(r.get("armed_one_shot") or r.get("one_shot"))
        status = r.get("status", "unknown")
        recurring = bool(r.get("recurring", status == "active"))
        dead = bool(r.get("dead", status == "dead"))
        if status == "stopped" and r.get("trigger_at"):
            armed = True
            recurring = False
        out.append(Surface(source_kind="schedule", source_id=str(sid), armed_one_shot=armed,
                           recurring=recurring, dead=dead, status=status, extra=dict(r)))
    return out


def read_job_queue_fires(rows: list[dict]) -> list[Surface]:
    fires = {}
    for r in rows:
        fid = None
        if isinstance(r.get("dispatch_intent"), dict):
            fid = r["dispatch_intent"].get("fire_id")
        if fid is None:
            fid = r.get("fire_id")
        if fid is None:
            fid = r.get("id")
        fires.setdefault(str(fid), r)
    out = []
    for fid in fires:
        out.append(Surface(source_kind="job_queue_fire", source_id=str(fid), status="fired", recurring=True))
    return out


def read_engine_jobs(rows: list[dict]) -> list[Surface]:
    out = []
    for r in rows:
        jid = r.get("job_id") or r.get("id") or r.get("name")
        out.append(Surface(source_kind="engine_job", source_id=str(jid),
                           status=r.get("status", "registered"), recurring=True))
    return out


def read_daemon_loops(modules: list[str]) -> list[Surface]:
    out = []
    for m in modules:
        out.append(Surface(source_kind="daemon_loop", source_id=str(m), status="running", recurring=True))
    return out


def read_board_outputs(rows: list[dict]) -> list[Surface]:
    out = []
    for r in rows:
        tid = r.get("id") or r.get("task_id")
        out.append(Surface(source_kind="board_output", source_id=str(tid), status="output"))
    return out


def read_db_views(names: list[str]) -> list[Surface]:
    out = []
    for n in names:
        out.append(Surface(source_kind="db_view", source_id=str(n), status="present"))
    return out


def apply_alias(surfaces: list[Surface]) -> tuple[list[Surface], list[dict]]:
    alias_rows = load_alias_table()
    dangling = dangling_findings(alias_rows)
    mod_to_job = {r.module_info: r.job_id for r in alias_rows}

    by_kind_id = {(s.source_kind, s.source_id): s for s in surfaces}

    merged: list[Surface] = []
    consumed: set = set()
    for ar in alias_rows:
        eng = by_kind_id.get(("engine_job", ar.job_id))
        loop = by_kind_id.get(("daemon_loop", ar.module_info))
        if eng is not None and loop is not None:
            s = Surface(
                source_kind="daemon_loop",
                source_id=loop.source_id,
                alias_job_id=eng.source_id,
                alias_module_info=loop.source_id,
                armed_one_shot=loop.armed_one_shot or eng.armed_one_shot,
                recurring=loop.recurring or eng.recurring,
                dead=loop.dead or eng.dead,
                status=loop.status,
                extra={"merged": True, "engine_job_id": eng.source_id},
            )
            merged.append(s)
            consumed.add(id(eng))
            consumed.add(id(loop))

    remaining = [s for s in surfaces if id(s) not in consumed]
    result = remaining + merged
    return result, dangling


def validate_source_id_shape(kind: str, sid: Any) -> bool:
    """Return True if sid matches SOURCE_ID_SHAPE for kind."""
    import uuid
    shape = SOURCE_ID_SHAPE.get(kind)
    if shape == "uuid":
        try:
            uuid.UUID(str(sid))
            return True
        except Exception:
            return False
    if shape == "name":
        # name must not be a uuid
        try:
            uuid.UUID(str(sid))
            return False
        except Exception:
            return True
    if shape == "module_path":
        return "." in str(sid)
    if shape == "view_name":
        return "." in str(sid)
    return False


def read_source_configs_table(engine=None) -> tuple[list, bool, str]:
    """Attempt a SELECT-only read of source_configs (source_type='scheduler').

    Returns (rows, attempted, reason). If no engine, attempted=False.
    """
    # engine is caller-supplied ONLY (B2-b): no live accessor fallback
    if engine is None:
        return [], False, "no engine available"
    try:
        from sqlalchemy import text
        with engine.connect() as conn:
            res = conn.execute(text("SELECT * FROM source_configs WHERE source_type = 'scheduler'"))
            rows = [dict(r._mapping) for r in res]
        return rows, True, "ok"
    except Exception as e:
        # a MISSING TABLE is not a failed read (item 3): distinct state
        msg = str(e).lower()
        if "does not exist" in msg or "undefinedtable" in msg or "no such table" in msg:
            return [], True, "missing_table: %s" % e
        return [], True, "read_failed: %s" % e


def _rec(state: str, attempted: bool, reason: str = "", rows: int = 0) -> dict:
    """One per-source record: the STATUS LABEL (state) and the WAS-IT-ATTEMPTED
    FACT (attempted) are DISTINCT values (D1: one variable must not carry two
    meanings)."""
    reachable = attempted and state in ("empty", "populated", "fixture")
    return {"state": state, "attempted": attempted, "reachable": reachable,
            "rows": rows, "reason": reason}


def run_census(data: dict[str, Any] = None, engine=None, strict: bool = False) -> dict[str, Any]:
    data = data or {}
    ts = _now()
    surfaces: list[Surface] = []
    source_status: dict[str, dict[str, Any]] = {}

    # schedules
    # D1: the STATUS LABEL (state) and the WAS-IT-ATTEMPTED FACT (attempted)
    # are DISTINCT fields of one record; the surfaces-append block is driven
    # by `attempted` (+ rows in hand), NEVER by key presence.
    #   no_engine     -> attempted=False  (no engine / no data)
    #   missing_table -> attempted=True, reachable=False (the TABLE is absent)
    #   read_failed   -> attempted=True, reachable=False (the read errored)
    #   empty         -> attempted=True,  reachable=True,  rows=0
    #   populated     -> attempted=True,  reachable=True,  rows=N
    #   fixture       -> attempted=True,  reachable=True,  rows=N (injected)
    sched_rows = data.get("schedules")
    if sched_rows is not None:
        rec = _rec("fixture", True, "fixture rows supplied", len(sched_rows))
    elif engine is None:
        rec = _rec("no_engine", False, "no engine / no data provided")
    else:
        read_rows, att, reason = read_source_configs_table(engine)
        if not att:
            rec = _rec("no_engine", False, reason)
        elif reason.startswith("missing_table"):
            rec = _rec("missing_table", True, reason)
        elif reason != "ok":
            rec = _rec("read_failed", True, reason)
        else:
            sched_rows = read_rows
            rec = _rec("empty" if not read_rows else "populated", True, "ok", len(read_rows))
    if rec["attempted"] and sched_rows:
        s = read_schedules(sched_rows)
        surfaces += s
        rec["rows"] = len(s)
    source_status["schedule"] = rec

    # job queue fires
    jq_rows = data.get("job_queue_items")
    if jq_rows is None:
        source_status["job_queue_fire"] = _rec("no_engine", False, "no data provided")
    else:
        s = read_job_queue_fires(jq_rows)
        surfaces += s
        source_status["job_queue_fire"] = _rec("fixture", True, "fixture rows supplied", len(s))

    # engine jobs
    eng_rows = data.get("engine_jobs")
    if eng_rows is None:
        source_status["engine_job"] = _rec("no_engine", False, "no data provided")
    else:
        s = read_engine_jobs(eng_rows)
        surfaces += s
        source_status["engine_job"] = _rec("fixture", True, "fixture rows supplied", len(s))

    # daemon loops
    loops = data.get("daemon_loops")
    if loops is None:
        source_status["daemon_loop"] = _rec("no_engine", False, "no data provided")
    else:
        s = read_daemon_loops(loops)
        surfaces += s
        source_status["daemon_loop"] = _rec("fixture", True, "fixture rows supplied", len(s))

    # board outputs
    board_rows = data.get("board_outputs")
    if board_rows is None:
        source_status["board_output"] = _rec("no_engine", False, "no data provided")
    else:
        s = read_board_outputs(board_rows)
        surfaces += s
        source_status["board_output"] = _rec("fixture", True, "fixture rows supplied", len(s))

    # db views
    # N3 — two DISTINCT facts, never conflated:
    #   * db_view_present=None  -> the VIEW WAS NOT PROVIDED to this census run:
    #     attempted=False, reachable=False; this is NOT a RED finding (the
    #     census does not fabricate a "present" surface from absence of data).
    #   * db_view_present=False -> the view WAS checked and IS MISSING from
    #     the DB: this is a RED finding (missing_view_red=True +
    #     missing_view_finding) per §4.2 ("a missing view = RED, not zero").
    db_view_present = data.get("db_view_present", None)
    db_view_names = data.get("db_views", [])
    if db_view_present is None:
        source_status["db_view"] = _rec("no_engine", False, "not provided (not fabricated)")
    elif db_view_present is False:
        source_status["db_view"] = _rec("missing_table", True, "MISSING VIEW (RED)")
    else:
        s = read_db_views(db_view_names)
        surfaces += s
        source_status["db_view"] = {"attempted": True, "reachable": True, "rows": len(s)}

    merged_surfaces, dangling = apply_alias(surfaces)

    seen = set()
    deduped = []
    for s in merged_surfaces:
        key = (s.source_kind, s.source_id)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(s)

    shape_findings = []
    for s in deduped:
        if not validate_source_id_shape(s.source_kind, s.source_id):
            shape_findings.append({"source_kind": s.source_kind, "source_id": s.source_id, "reason": "shape mismatch"})
    if strict and shape_findings:
        raise ValueError("shape findings under strict mode: %r" % shape_findings)

    armed_count = sum(1 for s in deduped if s.armed_one_shot)
    recurring_count = sum(1 for s in deduped if s.recurring)
    dead_count = sum(1 for s in deduped if s.dead)

    by_kind: dict[str, int] = {}
    for s in deduped:
        by_kind[s.source_kind] = by_kind.get(s.source_kind, 0) + 1

    total_surfaces = len(deduped)

    # item 2: the population count carries ITS STATE — "not_measured" when no
    # source was measured, so a 0 is never a bare, unlabelled zero.
    population_state = "measured" if any(r.get("attempted") for r in source_status.values()) else "not_measured"
    counts = {
        "total_surfaces": {"value": total_surfaces, "method": "R8-direct-table",
                           "coverage": "provided sources only", "timestamp": ts,
                           "state": population_state},
        "armed_one_shot": {"value": armed_count, "method": "R8-classifier", "coverage": "schedules with one-shot trigger", "timestamp": ts},
        "recurring": {"value": recurring_count, "method": "R8-classifier", "coverage": "recurring surfaces", "timestamp": ts},
        "dead": {"value": dead_count, "method": "R8-classifier", "coverage": "dead surfaces", "timestamp": ts},
        "by_kind": {k: {"value": v, "method": "R8-direct-table", "coverage": k, "timestamp": ts} for k, v in by_kind.items()},
    }

    missing_view_finding = None
    if db_view_present is False:
        missing_view_finding = {"view": "public.dump_lane_heartbeat", "status": "RED", "reason": "missing view"}

    return {
        "timestamp": ts,
        "surfaces": [s.__dict__ for s in deduped],
        "counts": counts,
        "source_status": source_status,
        "dangling_aliases": dangling,
        "missing_view_red": db_view_present is False,
        "missing_view_finding": missing_view_finding,
        "shape_findings": shape_findings,
        "central_maintenance_weekly_v2": CENTRAL_MAINTENANCE_WEEKLY_V2,
    }
