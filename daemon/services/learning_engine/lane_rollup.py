"""The lane rollup — a recursive CTE over ``instances.parent_id`` (P3 T3.3).

DORMANT, READ-ONLY DATA MODULE. It creates no engine, starts no job and
writes nothing: every function takes an executor the CALLER owns (a
SQLAlchemy ``Session`` / ``Connection`` or a raw DBAPI connection — the
one-shot psycopg connection the pull adapter opens per tick) and only
reads. Nothing here is imported by a boot path until P5 attaches the
engine job that calls it.

THE THREE RULES THE MODULE IS BUILT AROUND
------------------------------------------
* **D3.4 — NEVER THE TRANSIENT HIERARCHY TABLE.** The lineage edge is
  ``instances.parent_id`` (PERMANENT for the child row); the rows of the
  hierarchy-edge table D3.4 forbids are TRANSIENT, so a rollup that
  walks them silently loses every REVIVED child's tokens. This module
  spells that table's name NOWHERE — not even here — because a test
  asserts ZERO references over the source.
* **D3.4 — EVERY ROLLUP ROW IS A LOWER BOUND, NEVER A TOTAL.** M1 covers
  the ELEVEN in-scope LLM-call sites and EXCLUDES nineteen, so every
  value block's ``coverage`` is the literal
  :data:`COVERAGE_LOWER_BOUND`. The literal is applied UNIFORMLY (the
  row count too): a per-block coverage would let one block drift to
  ``complete``.
* **D5.3 — NO ZERO THE MODULE DID NOT MEASURE.** A lane with NO ledger
  rows renders its token value ``UNMEASURABLE(<reason>)`` — never a
  bare ``0`` (a structural zero reported as a store property is the S4
  false-dark shape). What IS measured in that case — the row COUNT — is
  still stated, as a measured count carrying its method. Lane-hours
  (D3.5) is ROUGH and carries its caveat INSIDE the value block.

THE SQL IS PORTABLE SQLITE AND POSTGRESQL
-----------------------------------------
Every statement is ``sqlalchemy.text()`` and uses only ``WITH RECURSIVE``
+ ``UNION`` (never ``UNION ALL``: ``UNION`` de-duplicates ids, which is
what makes a ``parent_id`` cycle TERMINATE instead of recursing forever)
+ plain aggregates — no ``::timestamptz``, no ``EXTRACT(EPOCH …)``, no
``FILTER``. Task durations are summed in PYTHON from the two stamps, so
the same statement serves both backends.

THE M1 SCHEMA CONTRACT (the parallel lane lands the table)
----------------------------------------------------------
``llm_token_ledger(instance_id NULLABLE str, site str, call_ordinal int,
model str NULL, input_tokens int NULL, output_tokens int NULL,
total_tokens int NULL, attempt int, usage_missing bool, created_at)``.
A NULL ``instance_id`` row counts toward the GLOBAL per-site totals and
toward NO lane (the lane CTE joins on ``instance_id``; NULL never
matches). A NULL ``total_tokens`` (``usage_missing``) contributes NOTHING
to a token sum and is COUNTED in ``usage_missing_rows`` — which is one
more reason every token figure is a lower bound.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Mapping

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session
from sqlalchemy.dialects import postgresql, sqlite

from .value_shape import (
    assert_secret_free,
    assert_value_shape,
    unmeasurable,
    value_block,
)

logger = logging.getLogger(__name__)

#: The ledger table this module reads (the M1 contract name).
LEDGER_TABLE = "llm_token_ledger"

#: The lineage edge — ``instances.parent_id``. The forbidden table's name
#: is deliberately NOT spelled anywhere in this module (a source-level
#: test asserts ZERO references to it).
PARENT_EDGE = "instances.parent_id"

#: D3.4 — the coverage literal EVERY rollup value block carries.
COVERAGE_LOWER_BOUND = "LOWER BOUND"

#: D3.4 — the site coverage that makes every figure a lower bound.
SITES_COVERED = 11
SITES_EXCLUDED = 19

#: The method text of every token/row block — the read site is named,
#: and the 11-of-30 coverage is stated in the method itself.
TOKEN_METHOD = (
    "recursive CTE over instances.parent_id (root + descendants) joined to "
    "llm_token_ledger: COUNT(*) / SUM(total_tokens) / COUNT(total_tokens) / "
    "SUM(usage_missing) — covers the {covered} in-scope LLM-call sites, "
    "excludes the {excluded} out-of-scope emission points".format(
        covered=SITES_COVERED, excluded=SITES_EXCLUDED
    )
)

#: The global (all-lane) method — NULL instance_id rows are INCLUDED.
GLOBAL_METHOD = (
    "GROUP BY site over llm_token_ledger: COUNT(*) / COUNT(total_tokens) / "
    "SUM(total_tokens) — every row incl. NULL instance_id; covers the "
    "{covered} in-scope LLM-call sites, excludes the {excluded} "
    "out-of-scope emission points".format(
        covered=SITES_COVERED, excluded=SITES_EXCLUDED
    )
)

#: D3.5 — the lane-hours method and its caveat. The figure is ROUGH and
#: the caveat is PART OF THE VALUE BLOCK, never a footnote (R3.5). The
#: 320 / 6,457 numbers are a PROBE FINDING, RELAYED (phase3-plan.md
#: D3.5) — they describe how SPARSE task timestamps are on the probed
#: host; they are NOT a live measurement made by this module.
LANE_HOURS_METHOD = (
    "sum over task rows of the lane (recursive CTE over "
    "instances.parent_id) of completed_at - started_at, in hours — "
    "a wall-clock SUM (overlapping tasks count twice), computed in "
    "Python from the two stamps"
)
LANE_HOURS_CAVEAT = (
    "ROUGH (D3.5): task timestamps are SPARSE — 320 task rows / 6,457 "
    "instances (probe finding, relayed; not a live measurement by this "
    "module) — so this figure is a lower bound on lane wall-clock, never "
    "a total"
)
LANE_HOURS_FIDELITY = "ROUGH"

#: The reason text of an UNMEASURABLE token value (D5.3).
def _no_ledger_rows_reason(root: str) -> str:
    return (
        "no llm_token_ledger rows for this lane (root {root} + descendants "
        "via instances.parent_id) — M1 records only the 11 in-scope "
        "LLM-call sites, so 0 rows is NOT 0 tokens".format(root=root)
    )


def _no_known_tokens_reason(root: str) -> str:
    return (
        "every llm_token_ledger row of lane {root} has usage_missing "
        "(total_tokens IS NULL) — no token count was recorded".format(root=root)
    )


def _malformed_sum_reason(root: str) -> str:
    return (
        "the SUM(total_tokens) over lane {root} is not an integer — the "
        "value is unknown, never 0".format(root=root)
    )


#: The recursive lane CTE. ``UNION`` (not ``UNION ALL``) de-duplicates
#: ids, so a ``parent_id`` cycle terminates. The base case selects the
#: root ROW (not a literal), so an unknown root yields an EMPTY set and
#: the payload says so instead of inventing a lane.
_LANE_CTE = (
    "WITH RECURSIVE lane(id) AS ("
    " SELECT i.id FROM instances i WHERE i.id = :root"
    " UNION"
    " SELECT c.id FROM instances c JOIN lane ON c.parent_id = lane.id"
    ")"
)

#: Tokens + membership in ONE statement (one snapshot of the table).
_LANE_TOKENS_SQL = text(
    _LANE_CTE
    + " SELECT"
    " (SELECT COUNT(*) FROM lane) AS member_count,"
    " COUNT(*) AS ledger_rows,"
    " COUNT(l.total_tokens) AS known_rows,"
    " SUM(l.total_tokens) AS tokens,"
    " SUM(CASE WHEN l.usage_missing THEN 1 ELSE 0 END) AS usage_missing_rows"
    " FROM llm_token_ledger l"
    " WHERE l.instance_id IN (SELECT id FROM lane)"
)

#: The lane's task rows — the two stamps are summed in Python.
_LANE_TASKS_SQL = text(
    _LANE_CTE
    + " SELECT t.started_at AS started_at, t.completed_at AS completed_at"
    " FROM task t"
    " WHERE t.instance_id IN (SELECT id FROM lane)"
)

#: The global per-site totals — NO instance filter, so NULL instance_id
#: rows are counted here and in no lane (the publish adapter's read).
_GLOBAL_BY_SITE_SQL = text(
    "SELECT site, COUNT(*) AS ledger_rows, COUNT(total_tokens) AS known_rows,"
    " SUM(total_tokens) AS tokens,"
    " SUM(CASE WHEN usage_missing THEN 1 ELSE 0 END) AS usage_missing_rows"
    " FROM llm_token_ledger GROUP BY site"
)

#: Every instance → its lane root, in ONE recursive walk. A root is an
#: instance with NO parent OR with a parent row that no longer exists
#: (an orphan is its own lane — it would otherwise be unreachable from
#: any root and its tokens would vanish from every lane).
_ROOTS_CTE = (
    "WITH RECURSIVE up(id, root) AS ("
    " SELECT i.id, i.id FROM instances i"
    " WHERE i.parent_id IS NULL"
    " OR NOT EXISTS (SELECT 1 FROM instances p WHERE p.id = i.parent_id)"
    " UNION"
    " SELECT c.id, up.root FROM instances c JOIN up ON c.parent_id = up.id"
    ")"
)

_ALL_LANES_TOKENS_SQL = text(
    _ROOTS_CTE
    + " SELECT up.root AS root, COUNT(*) AS ledger_rows,"
    " COUNT(l.total_tokens) AS known_rows, SUM(l.total_tokens) AS tokens,"
    " SUM(CASE WHEN l.usage_missing THEN 1 ELSE 0 END) AS usage_missing_rows"
    " FROM llm_token_ledger l JOIN up ON up.id = l.instance_id"
    " GROUP BY up.root"
)

#: member counts per root — the same walk, counted instead of joined.
_MEMBER_COUNTS_SQL = text(
    _ROOTS_CTE + " SELECT up.root AS root, COUNT(*) AS member_count FROM up GROUP BY up.root"
)

_ALL_LANES_TASKS_SQL = text(
    _ROOTS_CTE
    + " SELECT up.root AS root, t.started_at AS started_at,"
    " t.completed_at AS completed_at"
    " FROM task t JOIN up ON up.id = t.instance_id"
)


# ── the executor bridge ─────────────────────────────────────────────────


def _dialect_for(executor: Any) -> Any:
    """The SQLAlchemy dialect matching a RAW DBAPI connection's driver.

    The pull adapter hands this module the house ONE-SHOT psycopg
    connection (AM-11 — the wiring package never imports a pool), and the
    unit fixtures hand it a raw ``sqlite3`` connection; both are raw
    DBAPI. ``text()``'s ``:name`` placeholders are COMPILED for the
    driver by SQLAlchemy's own compiler (``%(name)s`` for psycopg, ``:name``
    for sqlite) — no hand-written translation.
    """
    module = type(executor).__module__.split(".", 1)[0]
    if module.startswith("psycopg"):
        return postgresql.psycopg.dialect()
    # ``paramstyle="named"``: the pysqlite dialect's DEFAULT is qmark
    # (``?`` + a positional tuple); named keeps ``:root`` + the dict the
    # compiler already produced, so sqlite3 and psycopg take the SAME
    # compiled params shape.
    return sqlite.dialect(paramstyle="named")


def _rows(
    executor: Any,
    stmt: Any,
    params: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run ``stmt`` on ``executor`` and return the rows as plain dicts.

    ``executor`` is a SQLAlchemy ``Session`` / ``Connection`` OR a raw
    DBAPI connection (psycopg, sqlite3). A raw connection's cursor is
    closed here; the CONNECTION is the caller's to close.
    """
    bound = dict(params or {})
    if isinstance(executor, (Session, Connection)):
        result = executor.execute(stmt, bound)
        return [dict(row) for row in result.mappings().all()]
    if not hasattr(executor, "cursor"):
        raise TypeError(
            "lane_rollup expects a SQLAlchemy Session/Connection or a raw "
            "DBAPI connection; got %r" % type(executor).__name__
        )
    compiled = stmt
    if bound:
        # ``TextClause.compile()`` carries ONLY the bind values that were
        # set on the construct — the dict is bound here, not inferred.
        compiled = stmt.bindparams(**bound)
    compiled = compiled.compile(dialect=_dialect_for(executor))
    cursor = executor.cursor()
    try:
        # A statement with NO binds is executed WITHOUT the params
        # argument: Python 3.13's sqlite3 rejects ``execute(sql, None)``
        # ("parameters are of unsupported type") for a parameterless
        # statement, and psycopg3 takes the no-argument form too.
        if compiled.params:
            cursor.execute(compiled.string, compiled.params)
        else:
            cursor.execute(compiled.string)
        columns = [column[0] for column in (cursor.description or ())]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    finally:
        try:
            cursor.close()
        except Exception:  # noqa: BLE001 — a cursor close failure is not fatal
            logger.debug("lane_rollup: cursor close failed", exc_info=True)


def _as_int(value: Any) -> int:
    """A COUNT/SUM that is NULL, None or malformed reads as 0 — a count of
    nothing. (A token SUM is handled separately: NULL means UNKNOWN.)"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _parse_stamp(value: Any) -> datetime | None:
    """A ``task.started_at`` / ``completed_at`` as an aware UTC datetime.

    SQLAlchemy hands a ``datetime`` on PG and a STR on SQLite (the
    column is declared TEXT there); both are accepted. An unparseable
    stamp returns ``None`` and its row is COUNTED, never dropped
    silently (see ``irregular_task_rows``).
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    raw = str(value).strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── the payload builder (shared by the per-lane and all-lanes reads) ─────


def _lane_payload(
    *,
    root: str,
    tokens_row: Mapping[str, Any],
    task_rows: list[Mapping[str, Any]],
    timestamp: str,
) -> dict[str, Any]:
    """Build ONE lane's payload: every value a value block (D5.3)."""
    member_count = _as_int(tokens_row.get("member_count"))
    ledger_rows = _as_int(tokens_row.get("ledger_rows"))
    known_rows = _as_int(tokens_row.get("known_rows"))
    usage_missing_rows = _as_int(tokens_row.get("usage_missing_rows"))
    raw_tokens = tokens_row.get("tokens")

    if ledger_rows == 0:
        # D5.3 — nothing was recorded for this lane: NOT 0 tokens.
        token_value: Any = unmeasurable(_no_ledger_rows_reason(root))
        token_reason = _no_ledger_rows_reason(root)
    elif known_rows == 0 or raw_tokens is None:
        # Rows exist but every one is usage_missing: the sum is UNKNOWN.
        token_value = unmeasurable(_no_known_tokens_reason(root))
        token_reason = _no_known_tokens_reason(root)
    else:
        try:
            token_value = int(raw_tokens)
        except (TypeError, ValueError):
            # known_rows > 0 but the SUM is not an integer — the value
            # is UNKNOWN, never 0 (a coerced zero would be a fabricated
            # number reaching the report).
            token_reason = _malformed_sum_reason(root)
            token_value = unmeasurable(token_reason)
        else:
            token_reason = ""

    seconds = 0.0
    completed_rows = 0
    irregular_rows = 0
    for row in task_rows:
        started = _parse_stamp(row.get("started_at"))
        completed = _parse_stamp(row.get("completed_at"))
        if started is None or completed is None:
            irregular_rows += 1
            continue
        elapsed = (completed - started).total_seconds()
        if elapsed < 0:
            # completed BEFORE started — clock skew or a bad write. It is
            # counted, never summed (a negative duration would silently
            # lower the hours).
            irregular_rows += 1
            continue
        completed_rows += 1
        seconds += elapsed

    if completed_rows == 0:
        hours_value: Any = unmeasurable(
            "no task rows with both started_at and completed_at in lane "
            "{root} — nothing to sum".format(root=root)
        )
    else:
        hours_value = round(seconds / 3600.0, 6)

    payload: dict[str, Any] = {
        "lane_root": str(root),
        "member_count": value_block(
            member_count,
            "SELECT COUNT(*) FROM lane — the recursive CTE's root + "
            "descendants over instances.parent_id",
            COVERAGE_LOWER_BOUND,
            timestamp,
        ),
        "ledger_rows": value_block(
            ledger_rows,
            TOKEN_METHOD,
            COVERAGE_LOWER_BOUND,
            timestamp,
        ),
        "known_rows": value_block(
            known_rows,
            "COUNT(l.total_tokens) over the lane's llm_token_ledger rows "
            "(rows whose total_tokens is NOT NULL)",
            COVERAGE_LOWER_BOUND,
            timestamp,
        ),
        "usage_missing_rows": value_block(
            usage_missing_rows,
            "SUM(usage_missing) over the lane's llm_token_ledger rows",
            COVERAGE_LOWER_BOUND,
            timestamp,
        ),
        "tokens": value_block(
            token_value,
            TOKEN_METHOD,
            COVERAGE_LOWER_BOUND,
            timestamp,
            **({"reason": token_reason} if token_reason else {}),
        ),
        "task_rows": value_block(
            completed_rows,
            LANE_HOURS_METHOD,
            COVERAGE_LOWER_BOUND,
            timestamp,
            caveat=LANE_HOURS_CAVEAT,
            fidelity=LANE_HOURS_FIDELITY,
        ),
        "lane_hours": value_block(
            hours_value,
            LANE_HOURS_METHOD,
            COVERAGE_LOWER_BOUND,
            timestamp,
            caveat=LANE_HOURS_CAVEAT,
            fidelity=LANE_HOURS_FIDELITY,
        ),
        "irregular_task_rows": value_block(
            irregular_rows,
            "task rows of the lane with a missing/unparseable stamp or "
            "completed_at < started_at — counted, excluded from the sum",
            COVERAGE_LOWER_BOUND,
            timestamp,
        ),
    }
    # NOTE: the payload carries NO top-level ``timestamp`` key — P2's
    # value rule reads a mapping that holds ANY of the four value fields
    # as a value block, so a bare top-level stamp would make the whole
    # payload a PARTIAL block. Every block carries its own stamp.
    # The payload feeds P2's report, so it obeys P2's two rules by
    # construction — a violation here is a bug in THIS module, raised at
    # the read site rather than rendered downstream.
    assert_value_shape(payload)
    assert_secret_free(payload)
    return payload


# ── the public reads ─────────────────────────────────────────────────────


def compute_lane_rollup(
    session: Any,
    root_instance_id: str,
    *,
    timestamp: str | None = None,
) -> dict[str, Any]:
    """One lane's rollup — the root instance + every descendant.

    ``root_instance_id`` is the LANE ROOT (an ancestor instance). The
    lineage is walked ONLY through ``instances.parent_id`` (D3.4).
    """
    if root_instance_id is None or not str(root_instance_id):
        raise ValueError("root_instance_id is required")
    stamp = timestamp or _now_iso()
    root = str(root_instance_id)
    token_rows = _rows(session, _LANE_TOKENS_SQL, {"root": root})
    tokens_row = token_rows[0] if token_rows else {}
    task_rows = _rows(session, _LANE_TASKS_SQL, {"root": root})
    return _lane_payload(
        root=root,
        tokens_row=tokens_row,
        task_rows=task_rows,
        timestamp=stamp,
    )


def global_tokens_by_site(session: Any) -> dict[str, dict[str, Any]]:
    """The GLOBAL per-site ledger totals — every row, NULL instance_id
    included (those rows belong to no lane).

    Returns ``{site: {ledger_rows, known_rows, tokens, usage_missing_rows}}``
    for the sites that HAVE rows. ``tokens`` is ``None`` when every row of
    the site is ``usage_missing``. A site with NO rows is ABSENT from the
    mapping — absent ≠ zero (D5.3); the publish adapter never invents a
    ``0`` for it.
    """
    out: dict[str, dict[str, Any]] = {}
    for row in _rows(session, _GLOBAL_BY_SITE_SQL):
        site = row.get("site")
        # A SUM that is not an integer (a malformed driver value) is
        # UNKNOWN — never ``0``. Only a real NULL (no known rows) and a
        # real integer pass; anything else is reported as unknown.
        raw_tokens = row.get("tokens")
        tokens: int | None
        if raw_tokens is None:
            tokens = None
        else:
            try:
                tokens = int(raw_tokens)
            except (TypeError, ValueError):
                tokens = None
        out[str(site)] = {
            "ledger_rows": _as_int(row.get("ledger_rows")),
            "known_rows": _as_int(row.get("known_rows")),
            "tokens": tokens,
            "usage_missing_rows": _as_int(row.get("usage_missing_rows")),
        }
    return out


def rollup_all_lanes(session: Any, *, timestamp: str | None = None) -> dict[str, dict[str, Any]]:
    """Every lane that has ANY ledger row, keyed by lane root id.

    ONE recursive walk maps every instance to its root (an instance whose
    parent row is gone is its own root), so this is two statements
    regardless of how many lanes exist. A root with NO ledger row is not
    in the result — the per-lane read :func:`compute_lane_rollup` is the
    surface that renders an unmeasured lane IN PLACE.
    """
    stamp = timestamp or _now_iso()
    tokens_by_root: dict[str, dict[str, Any]] = {}
    for row in _rows(session, _ALL_LANES_TOKENS_SQL):
        root = str(row.get("root"))
        tokens_by_root[root] = {
            "member_count": None,
            "ledger_rows": row.get("ledger_rows"),
            "known_rows": row.get("known_rows"),
            "tokens": row.get("tokens"),
            "usage_missing_rows": row.get("usage_missing_rows"),
        }
    tasks_by_root: dict[str, list[dict[str, Any]]] = {root: [] for root in tokens_by_root}
    for row in _rows(session, _ALL_LANES_TASKS_SQL):
        root = str(row.get("root"))
        tasks_by_root.setdefault(root, []).append(dict(row))
    # The member count is per-lane; the all-lanes CTE does not carry it.
    members_by_root = _member_counts_by_root(session)
    out: dict[str, dict[str, Any]] = {}
    for root, tokens_row in tokens_by_root.items():
        tokens_row = dict(tokens_row)
        tokens_row["member_count"] = members_by_root.get(root, 0)
        out[root] = _lane_payload(
            root=root,
            tokens_row=tokens_row,
            task_rows=tasks_by_root.get(root, []),
            timestamp=stamp,
        )
    return out


def _member_counts_by_root(session: Any) -> dict[str, int]:
    return {
        str(row.get("root")): _as_int(row.get("member_count"))
        for row in _rows(session, _MEMBER_COUNTS_SQL)
    }


__all__ = [
    "COVERAGE_LOWER_BOUND",
    "GLOBAL_METHOD",
    "LANE_HOURS_CAVEAT",
    "LANE_HOURS_FIDELITY",
    "LANE_HOURS_METHOD",
    "LEDGER_TABLE",
    "PARENT_EDGE",
    "SITES_COVERED",
    "SITES_EXCLUDED",
    "TOKEN_METHOD",
    "compute_lane_rollup",
    "global_tokens_by_site",
    "rollup_all_lanes",
]
