#!/usr/bin/env python3
"""carrier_scan.py -- READ-ONLY scanner for cl100k special-token literals.

WHY
---
A cl100k special-token literal stored in any text that reaches an agent
breaks the daemon's token estimate: ``tiktoken`` ``encode()`` raises
``ValueError`` on the literal, the compaction hook swallows the error, and
compaction is silently disabled for that instance on every subsequent turn
(the infected text persists in checkpoint history). The condition spreads by
QUOTING: a lane that quotes an infected note becomes a carrier itself.

This script turns "who else carries the token" into a query.

WHAT IT DOES
------------
Scans a fixed inventory of large free-text columns across the daemon schema
and reports, per hit, a fingerprint of the offending literal:

    cl100k_special idx=1 len=13 sha256=3d0c1cf596181258

* ``idx`` is a documented deterministic ordinal: the 0-based position of the
  token in the token set sorted by UTF-8 BYTES ASCENDING (never Python set
  iteration order). For cl100k_base this yields ``endoftext`` at idx 1.
* ``len`` is the literal's byte length; ``sha256`` is the first 16 hex chars
  of ``sha256(literal)``.
* ``byte_offset`` is the 1-based offset, in UTF-8 BYTES, of the first match
  inside the column value -- computed server-side, so the column value never
  crosses the wire.

SAFETY
------
* READ-ONLY, provably: the session is opened with
  ``options=-c default_transaction_read_only=on`` (every transaction, from
  the first statement) and the state is asserted after connect. No write
  statement exists in this program. All values are parameterised.
* NEVER PRINTS THE TOKEN: no rendered line may contain any of the five
  literals, and no rendered line may contain ``<`` or ``>`` (the daemon's
  ``_truncate_error`` helpers strip ``<[^>]+>`` from anything an agent
  reads, so a bracketed fingerprint would render EMPTY -- an unidentified
  hit is worse than no hit). ``--self-test`` proves both properties.
* NEVER PRINTS A CREDENTIAL: connection values come from the daemon
  ``POSTGRES_*`` convention, an ``--env-file``, or ``--dsn``; the target
  summary shows host/port/dbname and a boolean ``user_set`` only.
* MEMORY: detection runs server-side (``strpos``/``replace``/``substr`` in
  SQL); only integers and identifiers are transferred, and hit rows are
  streamed through a server-side cursor. No table is loaded into memory.
* COST: every surface runs a ``count(*)`` plus one hit query, and a table
  with several scanned columns is re-scanned once per column -- roughly two
  full passes per scanned column. On a live production database prefer an
  off-peak window.

EXIT CODES
----------
0  scan completed (hits or not)
2  hits found AND ``--fail-on-hit`` was passed
1  error (bad arguments, connection failure, self-test failure)
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

TOOL_NAME = "carrier_scan"
TOOL_VERSION = 1

# Canonical cl100k_base special-token NAMES. Literals are CONSTRUCTED from
# these; the full literal never appears in this source, and per the output
# contract it must never appear in output either.
_SPECIAL_NAMES: tuple[str, ...] = (
    "endoftext",
    "fim_prefix",
    "fim_middle",
    "fim_suffix",
    "endofprompt",
)

_LITERAL_PREFIX = "<|"
_LITERAL_SUFFIX = "|>"
_SHA_PREFIX_LEN = 16
_MAX_CONTEXT_CHARS = 120


# ---------------------------------------------------------------------------
# Token set derivation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpecialToken:
    name: str
    literal: bytes
    ordinal: int
    sha256_prefix: str

    @property
    def literal_text(self) -> str:
        return self.literal.decode("utf-8")

    @property
    def length(self) -> int:
        return len(self.literal)


def _derive_token_pairs() -> tuple[tuple[tuple[str, bytes], ...], str]:
    """Return ((name, literal_bytes) ..., source). Prefer tiktoken -- the
    real encoding's special-token table -- and fall back to the documented
    builtin cl100k set when tiktoken is absent. This DERIVES the set instead
    of copying an assumed index."""
    try:  # pragma: no cover - depends on environment
        import tiktoken  # type: ignore

        enc = tiktoken.get_encoding("cl100k_base")
        specials = getattr(enc, "_special_tokens", None)
        if isinstance(specials, dict) and specials:
            pairs: list[tuple[str, bytes]] = []
            for key in specials:
                text = str(key)
                if text.startswith(_LITERAL_PREFIX) and text.endswith(_LITERAL_SUFFIX):
                    name = text[len(_LITERAL_PREFIX):-len(_LITERAL_SUFFIX)]
                    literal = text.encode("utf-8")
                else:
                    name = text
                    literal = (_LITERAL_PREFIX + text + _LITERAL_SUFFIX).encode("utf-8")
                pairs.append((name, literal))
            return tuple(pairs), "tiktoken"
    except Exception:
        pass
    return (
        tuple(
            (name, (_LITERAL_PREFIX + name + _LITERAL_SUFFIX).encode("utf-8"))
            for name in _SPECIAL_NAMES
        ),
        "builtin",
    )


def _build_tokens(pairs: Sequence[tuple[str, bytes]]) -> list[SpecialToken]:
    raw = list(pairs)
    # Deterministic ordering: UTF-8 bytes ascending. Distinct literals cannot
    # tie; sort explicitly and never rely on set/dict iteration order.
    raw.sort(key=lambda pair: pair[1])
    tokens: list[SpecialToken] = []
    for ordinal, (name, literal) in enumerate(raw):
        tokens.append(
            SpecialToken(
                name=name,
                literal=literal,
                ordinal=ordinal,
                sha256_prefix=hashlib.sha256(literal).hexdigest()[:_SHA_PREFIX_LEN],
            )
        )
    return tokens


_TOKEN_PAIRS, TOKEN_SET_SOURCE = _derive_token_pairs()
_TOKENS: list[SpecialToken] = _build_tokens(_TOKEN_PAIRS)
TOKENS: list[SpecialToken] = _TOKENS
_TOKEN_NAMES: tuple[str, ...] = tuple(tok.name for tok in TOKENS)


# ---------------------------------------------------------------------------
# Render safety -- the output contract lives here
# ---------------------------------------------------------------------------

_TOKEN_TEXT_SET = tuple(tok.literal_text for tok in TOKENS)


def render_value(value: Any) -> str:
    """Render any dynamic value so it can never:
    (a) contain a token literal, or (b) contain '<' or '>'.
    Angle brackets are HTML-escaped (preserving information); a token
    literal, if one ever appeared in an identifier, is redacted."""
    text = "" if value is None else str(value)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > _MAX_CONTEXT_CHARS:
        text = text[:_MAX_CONTEXT_CHARS] + "..."
    # Escape angle brackets (and '&') so no raw '<'/'>' can survive.
    text = html.escape(text, quote=False)
    for literal in _TOKEN_TEXT_SET:
        if literal in text:
            text = text.replace(literal, "[token-redacted]")
    return text


def _assert_output_safe(text: str, where: str) -> None:
    """Belt and braces: a violation is a defect in THIS program, so fail
    loudly rather than emit a stripped/empty fingerprint."""
    if "<" in text or ">" in text:
        raise RuntimeError(f"output contract violation (angle bracket) at {where}")
    for literal in _TOKEN_TEXT_SET:
        if literal in text:
            raise RuntimeError(f"output contract violation (token literal) at {where}")


def render_hit_line(
    surface: "Surface",
    pk_value: Any,
    contexts: Sequence[Any],
    token: SpecialToken,
    byte_offset: int,
    occurrences: int,
) -> str:
    parts = [f"HIT {surface.table}.{surface.pk}={render_value(pk_value)}"]
    for col, val in zip(surface.context, contexts):
        parts.append(f"{col}={render_value(val)}")
    parts.append(
        f"cl100k_special idx={token.ordinal} len={token.length} "
        f"sha256={token.sha256_prefix} byte_offset={byte_offset} "
        f"occurrences={occurrences}"
    )
    line = " ".join(parts)
    _assert_output_safe(line, f"hit:{surface.label}")
    return line


# ---------------------------------------------------------------------------
# Surface inventory
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Surface:
    label: str
    table: str
    column: str
    pk: str
    context: tuple[str, ...] = ()
    expr: str | None = None  # SQL expression when the column needs a cast
    analogous: bool = False  # True = added beyond the brief's six hypotheses
    note: str = ""


SURFACES: tuple[Surface, ...] = (
    # -- The brief's six hypotheses (all verified against the real schema) --
    Surface("board_notes.text", "board_notes", "text", "id", ("item_id",)),
    Surface("board_items.body_md", "board_items", "body_md", "id"),
    Surface("skills.content", "skills", "content", "id"),
    Surface("project_history.summary", "project_history", "summary", "id"),
    Surface("memoir_episodes.body", "memoir_episodes", "body", "id", ("agent_id",)),
    Surface("job_queue_items.message", "job_queue_items", "message", "job_id"),
    # -- Obviously-analogous large free-text surfaces --
    Surface("board_items.title", "board_items", "title", "id", analogous=True),
    Surface("skills.description", "skills", "description", "id", analogous=True),
    Surface("skill_bank.content", "skill_bank", "content", "id", analogous=True),
    Surface("skill_bank.description", "skill_bank", "description", "id", analogous=True),
    Surface("skill_lineage.content_diff", "skill_lineage", "content_diff", "skill_id",
            ("parent_skill_id",), analogous=True, note="no id column; composite natural key"),
    Surface("project_history.details", "project_history", "details", "id", analogous=True),
    Surface("project_future.summary", "project_future", "summary", "id", analogous=True),
    Surface("project_future.details", "project_future", "details", "id", analogous=True),
    Surface("critical_notes.summary", "critical_notes", "summary", "id", analogous=True,
            note="critical notes are quoted verbatim by agents"),
    Surface("critical_notes.reference", "critical_notes", "reference", "id", analogous=True),
    Surface("critical_notes.detail_ref", "critical_notes", "detail_ref", "id", analogous=True),
    Surface("project_operating_knowledge.body", "project_operating_knowledge", "body", "id",
            analogous=True, note="POK bodies are injected every turn"),
    Surface("project_blueprints.content", "project_blueprints", "content", "id", analogous=True),
    Surface("project_blueprint_revisions.content_snapshot",
            "project_blueprint_revisions", "content_snapshot", "id", analogous=True),
    Surface("prompt_versions.content", "prompt_versions", "content", "version_id", ("agent_id",),
            analogous=True, note="agent prompt bodies"),
    Surface("snapshots.title", "snapshots", "title", "id", analogous=True),
    Surface("snapshots.task_summary", "snapshots", "task_summary", "id", analogous=True),
    # ``digest`` is JSONB on PG (verified), so ::text is a REAL jsonb->text
    # cast -- not a redundant text::text no-op. Same for meta_value below.
    Surface("snapshots.digest", "snapshots", "digest", "id", analogous=True,
            expr="digest::text", note="digest JSONB is injected on warm start; cast to text for strpos"),
    Surface("memoir_persona_versions.body", "memoir_persona_versions", "body", "id",
            ("agent_id",), analogous=True),
    Surface("memoir_syntheses.claim", "memoir_syntheses", "claim", "id", ("agent_id",),
            analogous=True),
    Surface("memoir_star.description", "memoir_star", "description", "id", analogous=True),
    Surface("job_queue_items.result_summary", "job_queue_items", "result_summary", "job_id",
            analogous=True),
    Surface("job_queue_items.error_message", "job_queue_items", "error_message", "job_id",
            analogous=True),
    Surface("dead_letter_items.message", "dead_letter_items", "message", "dlq_id",
            analogous=True),
    Surface("dead_letter_items.error_message", "dead_letter_items", "error_message", "dlq_id",
            analogous=True),
    Surface("room_messages.text", "room_messages", "text", "id", ("room_id",), analogous=True),
    Surface("message_queue.content", "message_queue", "content", "message_id", analogous=True),
    Surface("report_injections.content", "report_injections", "content", "injection_id",
            analogous=True),
    Surface("anomaly_reports.description", "anomaly_reports", "description", "id",
            analogous=True),
    Surface("anomaly_reports.suspected_cause", "anomaly_reports", "suspected_cause", "id",
            analogous=True),
    Surface("anomaly_reports.excerpt", "anomaly_reports", "excerpt", "id", analogous=True),
    Surface("event.data", "event", "data", "id", analogous=True),
    Surface("shared_context_metadata.meta_value", "shared_context_metadata", "meta_value",
            "id", analogous=True, expr="meta_value::text",
            note="JSONB on PG (verified); cast to text for strpos"),
)


# ---------------------------------------------------------------------------
# Server-side detection helpers (shared by --self-test's pure scan helper)
# ---------------------------------------------------------------------------


_MAX_OCCURRENCES_PER_FIELD = 1_000_000


def scan_bytes(data: bytes) -> list[tuple[SpecialToken, int, int]]:
    """Pure byte scan used by --self-test. Returns (token, 1-based byte
    offset of first match, occurrence count), ordered by token ordinal."""
    results: list[tuple[SpecialToken, int, int]] = []
    for token in TOKENS:
        first = data.find(token.literal)
        if first < 0:
            continue
        count = 0
        start = 0
        while count < _MAX_OCCURRENCES_PER_FIELD:
            pos = data.find(token.literal, start)
            if pos < 0:
                break
            count += 1
            start = pos + 1
        results.append((token, first + 1, count))
    return results


# ---------------------------------------------------------------------------
# Connection handling
# ---------------------------------------------------------------------------


def _parse_env_file(path: str) -> dict[str, str]:
    values: dict[str, str] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            if "=" not in line:
                continue
            key, _, val = line.partition("=")
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                val = val[1:-1]
            values[key.strip()] = val
    return values


@dataclass
class Target:
    host: str
    port: str
    dbname: str
    user: str
    password: str = field(repr=False)  # never in a repr/traceback
    dbname_source: str = field(default="env")


def _resolve_target(args: argparse.Namespace) -> tuple[Target, str | None]:
    """Resolve connection settings. Returns (Target, dsn_override)."""
    env: dict[str, str] = {}
    source = "process_env"
    for name in ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                 "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_SSLMODE"):
        val = os.environ.get(name)
        if val:
            env[name] = val
    if args.env_file:
        env.update(_parse_env_file(args.env_file))
        source = f"env_file:{os.path.basename(args.env_file)}"
    target = Target(
        host=env.get("POSTGRES_HOST", ""),
        port=env.get("POSTGRES_PORT", "5432"),
        dbname=env.get("POSTGRES_DB", ""),
        user=env.get("POSTGRES_USER", ""),
        password=env.get("POSTGRES_PASSWORD", ""),
        dbname_source=source,
    )
    return target, args.dsn


def _connect(args: argparse.Namespace):
    try:
        import psycopg  # type: ignore
    except Exception as exc:  # pragma: no cover - environment dependent
        raise SystemExit(
            "ERROR: psycopg is not importable in this interpreter "
            f"({type(exc).__name__}); run with the repo venv python."
        )
    target, dsn = _resolve_target(args)
    options = (
        "-c default_transaction_read_only=on "
        f"-c statement_timeout={int(args.statement_timeout * 1000)} "
        "-c application_name=carrier_scan"
    )
    if dsn:
        conn = psycopg.connect(dsn, options=options)
    else:
        missing = [k for k in ("dbname",) if not getattr(target, k)]
        if missing:
            raise SystemExit(
                "ERROR: no connection configured (set POSTGRES_* in the "
                "environment, or pass --env-file / --dsn)."
            )
        kwargs: dict[str, Any] = {
            "host": target.host or "127.0.0.1",
            "port": target.port or "5432",
            "dbname": target.dbname,
            "options": options,
        }
        if target.user:
            kwargs["user"] = target.user
        if target.password:
            kwargs["password"] = target.password
        sslmode = os.environ.get("POSTGRES_SSLMODE")
        if sslmode:
            kwargs["sslmode"] = sslmode
        conn = psycopg.connect(**kwargs)
    return conn, target


def _target_summary(conn, target: Target, dsn_override: str | None) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute("SHOW default_transaction_read_only")
        dflt = cur.fetchone()[0]
        cur.execute("SHOW transaction_read_only")
        txn = cur.fetchone()[0]
        cur.execute("SELECT current_database(), inet_server_addr()::text, inet_server_port()")
        dbname, addr, port = cur.fetchone()
    if str(dflt).lower() != "on":
        raise SystemExit(
            "ERROR: default_transaction_read_only is not 'on' -- refusing to scan."
        )
    return {
        "host": addr or target.host or "local",
        "port": port or target.port,
        "dbname": dbname,
        "user_set": bool(target.user) or bool(dsn_override),
        "configured_from": "dsn" if dsn_override else target.dbname_source,
        "default_transaction_read_only": dflt,
        "transaction_read_only": txn,
    }


# ---------------------------------------------------------------------------
# Schema introspection + scanning
# ---------------------------------------------------------------------------


def _load_schema(conn) -> set[tuple[str, str]]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema()"
        )
        return {(row[0], row[1]) for row in cur.fetchall()}


#: The ONLY ``Surface.expr`` values permitted. The cast itself is rebuilt from
#: ``sql.Identifier`` + ``::text``; this allow-list is the second fence, so a
#: future inventory edit can never smuggle raw SQL into the composed statement.
_ALLOWED_CAST_EXPRS: frozenset[str] = frozenset({"digest::text", "meta_value::text"})


def _column_expr(surface: Surface):
    """Return a safe SQL column expression. Raw ``expr`` text is never
    interpolated: the allow-list gates the shape, the identifier is quoted."""
    from psycopg import sql  # local import: module must import without psycopg

    if surface.expr is None:
        return sql.Identifier(surface.column)
    if surface.expr not in _ALLOWED_CAST_EXPRS:
        raise RuntimeError(
            f"surface {surface.label}: expr is not allow-listed; refusing to compose SQL"
        )
    base_column = surface.expr.split("::", 1)[0]
    if base_column != surface.column:
        raise RuntimeError(
            f"surface {surface.label}: expr column does not match surface column"
        )
    return sql.SQL("{col}::text").format(col=sql.Identifier(base_column))


def _build_hit_sql(surface: Surface):
    from psycopg import sql  # local import: module must import without psycopg

    col = _column_expr(surface)
    select_parts: list[Any] = [sql.Identifier(surface.pk)]
    select_parts.extend(sql.Identifier(c) for c in surface.context)
    params: list[Any] = []
    for i, token in enumerate(TOKENS):
        literal = token.literal_text
        select_parts.append(
            sql.SQL(
                "CASE WHEN strpos({c}, %s) > 0 "
                "THEN octet_length(substr({c}, 1, strpos({c}, %s) - 1)) + 1 "
                "END AS {a}"
            ).format(c=col, a=sql.Identifier(f"byte_offset_{i}"))
        )
        params.extend([literal, literal])
        select_parts.append(
            sql.SQL(
                "CASE WHEN strpos({c}, %s) > 0 "
                "THEN (char_length({c}) - char_length(replace({c}, %s, ''))) "
                "/ char_length(%s) END AS {a}"
            ).format(c=col, a=sql.Identifier(f"occ_{i}"))
        )
        params.extend([literal, literal, literal])
    where_parts: list[Any] = []
    for token in TOKENS:
        where_parts.append(sql.SQL("strpos({c}, %s) > 0").format(c=col))
        params.append(token.literal_text)
    query = sql.SQL("SELECT {cols} FROM {tbl} WHERE {where}").format(
        cols=sql.SQL(", ").join(select_parts),
        tbl=sql.Identifier(surface.table),
        where=sql.SQL(" OR ").join(where_parts),
    )
    return query, params


def _count_sql(surface: Surface):
    from psycopg import sql

    return sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(surface.table))


def _scan_surface(conn, surface: Surface, schema: set[tuple[str, str]]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "label": surface.label,
        "table": surface.table,
        "column": surface.column,
        "pk": surface.pk,
        "analogous": surface.analogous,
        "note": surface.note,
        "status": "scanned",
        "rows_scanned": None,
        "hits": [],
        "reason": None,
    }
    if (surface.table, surface.pk) not in schema:
        result["status"] = "skipped"
        result["reason"] = "table_or_pk_absent"
        return result
    if (surface.table, surface.column) not in schema:
        result["status"] = "skipped"
        result["reason"] = "column_absent"
        return result
    try:
        with conn.cursor() as cur:
            cur.execute(_count_sql(surface))
            result["rows_scanned"] = int(cur.fetchone()[0])
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        result["status"] = "skipped"
        result["reason"] = f"count_error:{type(exc).__name__}"
        return result

    query, params = _build_hit_sql(surface)
    hits: list[dict[str, Any]] = []
    try:
        with conn.cursor(name="carrier_scan_hits") as cur:
            # psycopg3 sets fetch batching via the attribute, not a kwarg.
            cur.itersize = 200
            cur.execute(query, params)
            n_ctx = len(surface.context)
            for row in cur:
                pk_value = row[0]
                contexts = list(row[1:1 + n_ctx])
                base = 1 + n_ctx
                for i, token in enumerate(TOKENS):
                    offset = row[base + 2 * i]
                    occurrences = row[base + 2 * i + 1]
                    if offset is None:
                        continue
                    hits.append({
                        "pk": {surface.pk: render_value(pk_value)},
                        "context": {
                            col: render_value(val)
                            for col, val in zip(surface.context, contexts)
                        },
                        "cl100k_special": {
                            "ordinal": token.ordinal,
                            "name": token.name,
                            "len": token.length,
                            "sha256_prefix": token.sha256_prefix,
                        },
                        "byte_offset": int(offset),
                        "occurrences": int(occurrences),
                    })
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        result["status"] = "skipped"
        result["reason"] = f"query_error:{type(exc).__name__}"
        return result

    # Deterministic order: pk ascending (as rendered string), then ordinal.
    hits.sort(key=lambda h: (h["pk"][surface.pk], h["cl100k_special"]["ordinal"]))
    result["hits"] = hits
    return result


def run_scan(conn, only: str | None = None) -> dict[str, Any]:
    schema = _load_schema(conn)
    surfaces: list[dict[str, Any]] = []
    selected = [
        s for s in SURFACES if not only or only.lower() in s.label.lower()
    ]
    filtered_out = len(SURFACES) - len(selected)
    for surface in selected:
        try:
            surfaces.append(_scan_surface(conn, surface, schema))
        finally:
            # Release the per-surface read snapshot; never hold a long
            # idle-in-transaction window on a live database.
            conn.rollback()
    scanned = [s for s in surfaces if s["status"] == "scanned"]
    skipped = [s for s in surfaces if s["status"] != "scanned"]
    total_hits = sum(len(s["hits"]) for s in surfaces)
    rows_scanned = sum((s["rows_scanned"] or 0) for s in scanned)
    return {
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
        "read_only": True,
        "tokens": [
            {
                "ordinal": tok.ordinal,
                "name": tok.name,
                "len": tok.length,
                "sha256_prefix": tok.sha256_prefix,
            }
            for tok in TOKENS
        ],
        "token_set_source": TOKEN_SET_SOURCE,
        "scan_cost": (
            "per-surface count(*) plus one hit query; multi-column tables are "
            "re-scanned per column; off-peak recommended for live"
        ),
        "filter": {
            "only": render_value(only) if only else None,
            "surfaces_filtered": filtered_out,
        },
        "surfaces": surfaces,
        "summary": {
            "surfaces_in_inventory": len(SURFACES),
            "surfaces_total": len(surfaces),
            "surfaces_scanned": len(scanned),
            "surfaces_skipped": len(skipped),
            "surfaces_filtered": filtered_out,
            "rows_scanned": rows_scanned,
            "hits": total_hits,
        },
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _render_target_line(report: dict[str, Any]) -> str | None:
    target = report.get("target")
    if not target:
        return None
    return (
        f"target: host={render_value(target['host'])} "
        f"port={render_value(target['port'])} dbname={render_value(target['dbname'])} "
        f"user_set={'yes' if target['user_set'] else 'no'} "
        f"configured_from={render_value(target['configured_from'])}"
    )


def render_human(report: dict[str, Any], header_lines: Sequence[str] = ()) -> str:
    lines: list[str] = []
    lines.append(f"{TOOL_NAME} v{TOOL_VERSION} -- READ-ONLY cl100k special-token carrier scan")
    for extra in header_lines:
        lines.append(extra)
    target_line = _render_target_line(report)
    if target_line:
        lines.append(target_line)
    target_meta = report.get("target") or {}
    if target_meta.get("default_transaction_read_only"):
        lines.append(
            "read_only_session: default_transaction_read_only="
            f"{target_meta['default_transaction_read_only']} "
            f"transaction_read_only={target_meta.get('transaction_read_only')}"
        )
    lines.append(
        f"tokens: source={report['token_set_source']} count={len(report['tokens'])} "
        "order=utf8-bytes-ascending"
    )
    for tok in report["tokens"]:
        lines.append(
            f"  ordinal={tok['ordinal']} name={tok['name']} len={tok['len']} "
            f"sha256={tok['sha256_prefix']}"
        )
    if report.get("scan_cost"):
        lines.append(f"cost_note: {render_value(report['scan_cost'])}")
    filter_meta = report.get("filter") or {}
    if filter_meta.get("only") is not None:
        lines.append(
            f"FILTER only={render_value(filter_meta['only'])} "
            f"surfaces_filtered={filter_meta.get('surfaces_filtered', 0)} "
            f"surfaces_in_inventory="
            f"{report['summary'].get('surfaces_in_inventory', 'UNKNOWN')}"
        )
    for surface in report["surfaces"]:
        lines.append("")
        lines.append(
            f"SURFACE {surface['label']} table={surface['table']} "
            f"column={surface['column']} pk={surface['pk']}"
        )
        if surface["status"] != "scanned":
            lines.append(f"  SKIPPED reason={surface['reason']}")
            continue
        lines.append(f"  rows_scanned={surface['rows_scanned']}")
        lines.append(f"  hits={len(surface['hits'])}")
        for hit in surface["hits"]:
            parts = [f"HIT {surface['table']}.{surface['pk']}="
                     f"{render_value(hit['pk'][surface['pk']])}"]
            for ctx_col, ctx_val in hit["context"].items():
                parts.append(f"{ctx_col}={render_value(ctx_val)}")
            spec = hit["cl100k_special"]
            parts.append(
                f"cl100k_special idx={spec['ordinal']} len={spec['len']} "
                f"sha256={spec['sha256_prefix']} byte_offset={hit['byte_offset']} "
                f"occurrences={hit['occurrences']}"
            )
            line = " ".join(parts)
            _assert_output_safe(line, f"hit:{surface['label']}")
            lines.append(line)
    summary = report["summary"]
    lines.append("")
    lines.append(
        "SUMMARY "
        f"surfaces_in_inventory={summary.get('surfaces_in_inventory')} "
        f"surfaces_total={summary['surfaces_total']} "
        f"surfaces_filtered={summary.get('surfaces_filtered', 0)} "
        f"surfaces_scanned={summary['surfaces_scanned']} "
        f"surfaces_skipped={summary['surfaces_skipped']} "
        f"rows_scanned={summary['rows_scanned']} "
        f"hits={summary['hits']}"
    )
    text = "\n".join(lines)
    _assert_output_safe(text, "human_report")
    return text


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------


def _self_test() -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, bool(ok), detail))

    # 0. Token set shape.
    check("token_count_is_5", len(TOKENS) == 5, f"count={len(TOKENS)}")
    names = [t.name for t in TOKENS]
    check("names_match_cl100k", set(names) == set(_SPECIAL_NAMES), ",".join(names))

    # 1. Ordinal derivation is byte-ascending, deterministic, and endoftext
    #    lands at idx 1 with the expected sha256 prefix.
    by_bytes = sorted(TOKENS, key=lambda t: t.literal)
    check("ordinals_are_byte_ascending",
          [t.ordinal for t in by_bytes] == list(range(len(TOKENS))))
    eot = next(t for t in TOKENS if t.name == "endoftext")
    check("endoftext_ordinal_is_1", eot.ordinal == 1, f"ordinal={eot.ordinal}")
    check("endoftext_len_is_13", eot.length == 13, f"len={eot.length}")
    check("endoftext_sha_prefix",
          eot.sha256_prefix == "3d0c1cf596181258", eot.sha256_prefix)

    # 2. Synthetic payload containing ALL five literals, with known offsets.
    pieces = ["lead:"]
    expected: dict[str, int] = {}
    cursor = len("lead:")
    for tok in TOKENS:
        if tok.name in expected:
            continue
        literal = tok.literal_text
        pieces.append(literal)
        pieces.append("|gap|")
        expected[tok.name] = cursor + 1  # 1-based
        cursor += len(tok.literal) + len(b"|gap|")
    payload = "".join(pieces)
    payload_bytes = payload.encode("utf-8")

    found = scan_bytes(payload_bytes)
    found_names = {tok.name for tok, _off, _cnt in found}
    check("payload_detects_all_five", found_names == set(_SPECIAL_NAMES),
          f"found={len(found_names)}")
    offsets_ok = all(expected[tok.name] == off for tok, off, _cnt in found)
    check("payload_byte_offsets", offsets_ok,
          " ".join(f"{tok.name}={off}" for tok, off, _ in found))
    counts_ok = all(cnt == 1 for _tok, _off, cnt in found)
    check("payload_occurrence_counts", counts_ok)

    # 3. Fingerprint/render path: build a hit line through the real renderer
    #    with a hostile context value, then assert the output contract.
    hostile = "ctx " + payload + " plus <script>alert(1)</script> and > tail"
    surface = Surface("selftest.surface", "selftest_table", "selftest_col", "id", ("ctx_col",))
    rendered_lines: list[str] = []
    render_failures: list[str] = []
    for tok, off, cnt in found:
        try:
            rendered_lines.append(
                render_hit_line(surface, "<pk-1088>", [hostile], tok, off, cnt)
            )
        except RuntimeError as exc:  # output contract violation
            render_failures.append(str(exc))
    check("render_path_completed", not render_failures, "; ".join(render_failures[:2]))
    blob = "\n".join(rendered_lines)
    literals_absent = all(literal not in blob for literal in _TOKEN_TEXT_SET)
    check("render_no_token_literal", literals_absent)
    check("render_no_angle_brackets", "<" not in blob and ">" not in blob)
    check("render_fingerprint_shape",
          all(f"cl100k_special idx={tok.ordinal} len={tok.length} "
              f"sha256={tok.sha256_prefix}" in blob for tok, _o, _c in found))

    # 4. render_value sanitisation of hostile ids.
    sanitized = render_value("<pk-1088> & <b>")
    check("render_value_escapes_angles", "<" not in sanitized and ">" not in sanitized,
          sanitized)

    # 5. If tiktoken is importable, prove the causal chain: encode() raises on
    #    the payload, and the special set matches what we derived.
    try:  # pragma: no cover - environment dependent
        import tiktoken  # type: ignore

        enc = tiktoken.get_encoding("cl100k_base")
        raised = False
        try:
            enc.encode(payload)
        except ValueError:
            raised = True
        check("tiktoken_encode_raises", raised)
        specials = getattr(enc, "_special_tokens", {}) or {}
        check("tiktoken_special_set_matches",
              set(_TOKEN_NAMES) == set(_SPECIAL_NAMES),
              f"tiktoken={len(specials)} derived={sorted(_TOKEN_NAMES)}")
    except ImportError:  # pragma: no cover
        check("tiktoken_available", True, "skipped: tiktoken not importable")

    passed = sum(1 for _n, ok, _d in checks if ok)
    for name, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        suffix = f" ({detail})" if (detail and not ok) else ""
        print(f"SELFTEST {status} {name}{suffix}")
    total = len(checks)
    if passed == total:
        print(f"SELF-TEST PASS checks={total}")
        print("selftest_sample_line: " + render_hit_line(
            surface, "1088", ["ok"], found[0][0], found[0][1], found[0][2]))
        return 0
    print(f"SELF-TEST FAIL passed={passed} total={total}")
    return 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="carrier_scan.py",
        description=(
            "READ-ONLY scan for cl100k special-token carriers in stored text. "
            "Never prints the token literal; never writes."
        ),
    )
    parser.add_argument("--dsn", default=None,
                        help="libpq DSN override (never echoed).")
    parser.add_argument("--env-file", default=None,
                        help="read POSTGRES_* values from this .env file (never echoed).")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text.")
    parser.add_argument("--fail-on-hit", action="store_true",
                        help="exit 2 when any hit is found (CI gate).")
    parser.add_argument("--self-test", action="store_true",
                        help="run the offline self-test and exit.")
    parser.add_argument("--only", default=None,
                        help="scan only surfaces whose label contains this substring.")
    parser.add_argument("--statement-timeout", type=float, default=900.0,
                        help="per-statement timeout seconds (default 900).")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.self_test:
        return _self_test()

    try:
        conn, target = _connect(args)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: connection failed ({type(exc).__name__})")
        return 1
    try:
        with conn:
            summary = _target_summary(conn, target, args.dsn)
            try:
                report = run_scan(conn, only=args.only)
            finally:
                conn.rollback()
            report["target"] = summary
            report["summary"]["hits"] = sum(
                len(s["hits"]) for s in report["surfaces"]
            )
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: scan failed ({type(exc).__name__})")
        return 1
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass

    try:
        if args.json:
            text = json.dumps(report, indent=2, sort_keys=False)
            _assert_output_safe(text, "json_report")
        else:
            text = render_human(report)
    except RuntimeError as exc:  # output contract violation -- fail closed
        print(
            "ERROR: output contract violation; refusing to emit report "
            f"({type(exc).__name__})"
        )
        return 1
    print(text)

    if args.fail_on_hit and report["summary"]["hits"] > 0:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
