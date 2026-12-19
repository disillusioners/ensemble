#!/usr/bin/env python
"""POK write-gate DRY-RUN REPLAY harness — the false-refusal measurement.

WHY THIS EXISTS
---------------
The POK write gate carries a DURABILITY BAR (``DURABILITY_BAR_CLAUSE`` in
``daemon/services/pok_gate.py``): a candidate body whose truth depends on
today's version number, a date, a count, a directory listing or
"currently / live / staged" state is judged ROLLING STATE and rejected
(family ``durability``). The bar is a *semantic* rule applied by an LLM,
so the only honest way to know whether it refuses rows it should ACCEPT
is to MEASURE it against the rows the store actually admitted.

This harness replays recently ACCEPTED POK rows back through the judge
and reports the FALSE-REFUSAL RATE. It is a measurement instrument, NOT
a gate: it decides nothing about the store and it never writes.

    REFUSAL         := the judge's final verdict is REJECT
    TRUE REFUSAL    := the row really is rolling state (guideline
                       docs/guidelines/guideline-pok-durable-vs-rolling-state.md
                       TEST 1 / TEST 2 fail)
    FALSE REFUSAL   := a DURABLE rule the judge should have accepted
    false_refusal_rate = FALSE / sample_size      (bar: <= 2%)

The TRUE/FALSE split is a HAND classification (per-refusal table in the
evidence directory); the harness only produces the verdicts and the
machine-readable counts.

READ-ONLY BY CONSTRUCTION
-------------------------
Every statement the harness issues goes through :func:`_select`, which
refuses any SQL whose first keyword is not ``SELECT``. There is no
INSERT / UPDATE / DELETE path, and the judge function itself never
writes (the authority split: the gate produces the verdict, the TOOL
layer executes and the ledger records — so this harness deliberately
does NOT append to ``pok_write_gate_ledger``).

CREDENTIALS
-----------
Live connection values are read from a ``.env`` file IN-PROCESS ONLY
(:func:`load_env_file`). They are never printed, never echoed, never
exported into ``os.environ`` and never written to an output file. Every
free-text field the report writes is passed through
``redact_credential_shapes`` first.

USAGE
-----
    PYTHONPATH=$PWD .venv/bin/python scripts/pok/pok_gate_rolling_state_replay.py \
        --tag before --limit 120 --workers 8 --out-dir <evidence dir>

Exit code 0 means "the run completed" (a REFUSAL is data, not a
failure); exit code 2 means the run degraded (see ``--max-unavailable``).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

# The harness must be re-runnable from anywhere with a plain
# ``python scripts/pok/...`` call — resolve the repo root off this file
# and put it FIRST on the path (the .venv's editable install may point
# at another tree, so the worktree itself has to win).
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

DEFAULT_ENV_FILE = "/home/nea/agents-ensemble/.env"
DEFAULT_PROJECT_ID = "83da04de-a410-4fb5-9e92-251a99d28a52"
DEFAULT_LIMIT = 120
DEFAULT_WORKERS = 8
EXPLANATION_MAX_CHARS = 200

SAMPLE_SQL = (
    "SELECT id, slug, body, created_at "
    "FROM project_operating_knowledge "
    "WHERE project_id = :project_id AND status = 'active' "
    "ORDER BY created_at DESC LIMIT :limit"
)

SAMPLE_BY_SLUGS_SQL = (
    "SELECT id, slug, body, created_at "
    "FROM project_operating_knowledge "
    "WHERE project_id = :project_id AND status = 'active' "
    "AND slug = ANY(:slugs) "
    "ORDER BY slug"
)

DIGEST_SQL = (
    "SELECT slug, body, pinned, source_tier, verify_count, last_verified "
    "FROM project_operating_knowledge "
    "WHERE project_id = :project_id AND status = 'active' "
    "ORDER BY slug"
)

REASON_SQL = (
    "SELECT reason FROM pok_write_gate_ledger "
    "WHERE project_id = :project_id "
    "  AND (candidate_slug = :slug OR target_slug = :slug) "
    "  AND reason IS NOT NULL AND reason <> '' "
    "ORDER BY created_at DESC LIMIT 1"
)

PROJECT_NAME_SQL = "SELECT name FROM projects WHERE project_id = :project_id"


# ═══════════════════════════════════════════════════════════════════════════
# Credentials — in-process only
# ═══════════════════════════════════════════════════════════════════════════


def load_env_file(path: str) -> dict[str, str]:
    """Parse a dotenv file into a dict. NOTHING is exported to ``os.environ``.

    The values stay inside this process's memory: they are handed to the
    DB engine and to the judge's ``llm_config`` and are never logged.
    """
    values: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def build_engine(env: dict[str, str]) -> Any:
    """A read-only-intent PostgreSQL engine built from the loaded env."""
    from sqlalchemy import create_engine  # noqa: PLC0415
    from sqlalchemy.engine import URL  # noqa: PLC0415

    url = URL.create(
        "postgresql+psycopg",
        username=env["POSTGRES_USER"],
        password=env["POSTGRES_PASSWORD"],
        host=env["POSTGRES_HOST"],
        port=int(env.get("POSTGRES_PORT") or 5432),
        database=env["POSTGRES_DB"],
    )
    return create_engine(url, pool_pre_ping=True, pool_size=4, max_overflow=4)


def build_llm_config(env: dict[str, str]) -> dict[str, Any]:
    """The judge's connection trip (mirrors ``daemon/tools/pok.py::_llm_config``)."""
    return {
        "base_url": env.get("OPENAI_BASE_URL"),
        "base_url_backup": env.get("OPENAI_BASE_URL_BACKUP"),
        "api_key": env.get("OPENAI_API_KEY"),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Read-only SQL surface
# ═══════════════════════════════════════════════════════════════════════════


def _select(connection: Any, sql: str, params: dict[str, Any]) -> list[Any]:
    """Run ONE statement, refusing anything that is not a SELECT."""
    from sqlalchemy import text  # noqa: PLC0415

    if not sql.lstrip().upper().startswith("SELECT"):
        raise RuntimeError(
            "pok_gate_replay: this harness is READ-ONLY — refusing a "
            "non-SELECT statement (the judge never writes; the ledger "
            "appends belong to the tool layer)"
        )
    return list(connection.execute(text(sql), params).fetchall())


@dataclass
class SampledRow:
    """One sampled POK row + its recorded OPERATIONAL CLAIM."""

    entry_id: str
    slug: str
    body: str
    created_at: str
    reason: str
    reason_present: bool = True


def fetch_sample(
    engine: Any,
    project_id: str,
    limit: int,
    pinned_slugs: Sequence[str] | None = None,
) -> list[SampledRow]:
    """The sample: the most recently created ACTIVE rows of the project.

    ``pinned_slugs`` re-reads an ALREADY CAPTURED sample (``--sample-from
    <sample.tsv>``) so a re-measurement judges the SAME rows even if the
    live store has admitted new ones since — comparability across passes
    is the whole point of a before/after rate.
    """
    from daemon.repositories.pok.repository import redact_credential_shapes  # noqa: PLC0415

    with engine.connect() as connection:
        if pinned_slugs:
            rows = _select(
                connection,
                SAMPLE_BY_SLUGS_SQL,
                {"project_id": project_id, "slugs": list(pinned_slugs)},
            )
            rows.sort(key=lambda row: str(row.created_at), reverse=True)
            if len(rows) != len(pinned_slugs):
                print(
                    f"[replay] WARNING: {len(pinned_slugs) - len(rows)} pinned "
                    "slug(s) are no longer ACTIVE (superseded/archived since "
                    "the sample was captured) — the re-measurement covers "
                    f"{len(rows)} of {len(pinned_slugs)} rows",
                    file=sys.stderr,
                )
        else:
            rows = _select(
                connection, SAMPLE_SQL, {"project_id": project_id, "limit": limit}
            )
        sampled: list[SampledRow] = []
        for row in rows:
            reason = _select(connection, REASON_SQL, {
                "project_id": project_id, "slug": row.slug
            })
            reason_text = (reason[0][0] if reason else None) or ""
            reason_text, _flags = redact_credential_shapes(reason_text)
            sampled.append(
                SampledRow(
                    entry_id=str(row.id),
                    slug=str(row.slug),
                    body=str(row.body),
                    created_at=str(row.created_at),
                    reason=reason_text,
                    reason_present=bool(reason_text.strip()),
                )
            )
    return sampled


def fetch_digest_rows(engine: Any, project_id: str) -> list[Any]:
    """The ACTIVE-row projection the judge sees (mirrors ``active_rows_for_digest``)."""
    from daemon.repositories.pok.models import pok_family_key  # noqa: PLC0415
    from daemon.services.pok_gate import ActiveRow  # noqa: PLC0415

    with engine.connect() as connection:
        rows = _select(connection, DIGEST_SQL, {"project_id": project_id})
    digest: list[Any] = []
    for row in rows:
        try:
            family = pok_family_key(row.slug)
        except Exception:  # noqa: BLE001 — a malformed slug has no family
            family = None
        digest.append(
            ActiveRow(
                slug=str(row.slug),
                body=str(row.body),
                family=family,
                pinned=bool(row.pinned),
                source_tier=row.source_tier or "agent",
                verify_count=int(row.verify_count or 0),
                last_verified=row.last_verified,
            )
        )
    return digest


def fetch_project_name(engine: Any, project_id: str) -> str | None:
    """The project's display name (optional — the prompt tolerates ``None``)."""
    try:
        with engine.connect() as connection:
            rows = _select(connection, PROJECT_NAME_SQL, {"project_id": project_id})
        return str(rows[0][0]) if rows else None
    except Exception:  # noqa: BLE001 — the judge prompt tolerates a missing name
        return None


# ═══════════════════════════════════════════════════════════════════════════
# The replay itself
# ═══════════════════════════════════════════════════════════════════════════


@dataclass
class RowVerdict:
    """One replayed row's outcome (the TSV row shape)."""

    slug: str
    entry_id: str
    created_at: str
    verdict: str
    family: str
    confidence: str
    rule_applied: str
    latency_ms: int
    unavailable_reason: str
    explanation: str
    reason_present: bool
    #: The FULL (untruncated) explanation — kept out of the TSV (the
    #: report column is bounded) and written to ``refusals-<tag>.txt``
    #: so a REJECT's own words survive the hand classification. A
    #: REJECT's explanation is the FAMILY TEMPLATE (437 chars) with the
    #: judge's own text appended, so a 200-char slice would drop the
    #: judge's reasoning entirely.
    explanation_full: str = ""

    def as_tsv(self) -> list[str]:
        return [
            self.slug,
            self.entry_id,
            self.created_at,
            self.verdict,
            self.family,
            self.confidence,
            self.rule_applied,
            str(self.latency_ms),
            self.unavailable_reason,
            self.explanation,
            "yes" if self.reason_present else "no",
        ]


TSV_HEADER = [
    "slug",
    "entry_id",
    "created_at",
    "verdict",
    "family",
    "confidence",
    "rule_applied",
    "latency_ms",
    "unavailable_reason",
    "explanation",
    "reason_present",
]


def _one_line(text: Any, limit: int = EXPLANATION_MAX_CHARS) -> str:
    """Collapse to one line (TSV-safe) and bound the length."""
    from daemon.repositories.pok.repository import redact_credential_shapes  # noqa: PLC0415

    collapsed = " ".join(str(text or "").split())
    redacted, _flags = redact_credential_shapes(collapsed[:limit])
    return redacted


def judge_row(
    row: SampledRow,
    *,
    digest_rows: Sequence[Any],
    project_id: str,
    project_name: str | None,
    llm_config: dict[str, Any],
    include_self: bool,
) -> RowVerdict:
    """Replay ONE row through the judge (read-only; the judge never writes).

    ``include_self`` controls whether the candidate itself stays in the
    digest. The DEFAULT (False) mirrors the write-time condition: when
    this row was first written it did not yet exist, so a faithful
    replay must not show the judge the row it is judging. Leaving it in
    makes almost every replay answer MERGE ("this exact fact is already
    carried" — by itself), which would mask the durability verdict.
    """
    from daemon.services.pok_gate import (  # noqa: PLC0415
        POKGateUnavailable,
        judge_pok_write,
    )

    rows = (
        list(digest_rows)
        if include_self
        else [candidate for candidate in digest_rows if candidate.slug != row.slug]
    )
    started = time.monotonic()
    try:
        verdict = judge_pok_write(
            project_id=project_id,
            project_name=project_name,
            slug=row.slug,
            body=row.body,
            reason=row.reason or "(no recorded reason)",
            rows=rows,
            llm_config=llm_config,
            mode="llm",
            shadow=True,
            cache=None,
            tightening=None,
            is_production=True,
        )
    except POKGateUnavailable as exc:
        # UNAVAILABLE is NOT a refusal — counted separately (D2: the
        # judge could not judge; nothing was decided about the content).
        return RowVerdict(
            slug=row.slug,
            entry_id=row.entry_id,
            created_at=row.created_at,
            verdict="UNAVAILABLE",
            family="",
            confidence="",
            rule_applied="",
            latency_ms=int((time.monotonic() - started) * 1000),
            unavailable_reason=str(exc.reason),
            explanation="",
            reason_present=row.reason_present,
        )
    except Exception as exc:  # noqa: BLE001 — a crash is reported, never hidden
        return RowVerdict(
            slug=row.slug,
            entry_id=row.entry_id,
            created_at=row.created_at,
            verdict="UNAVAILABLE",
            family="",
            confidence="",
            rule_applied="",
            latency_ms=int((time.monotonic() - started) * 1000),
            unavailable_reason=f"exception:{type(exc).__name__}",
            explanation="",
            reason_present=row.reason_present,
        )
    return RowVerdict(
        slug=row.slug,
        entry_id=row.entry_id,
        created_at=row.created_at,
        verdict=verdict.verdict,
        family=verdict.family or "",
        confidence="" if verdict.confidence is None else f"{verdict.confidence:.3f}",
        rule_applied=verdict.rule_applied or "",
        latency_ms=verdict.latency_ms,
        unavailable_reason=verdict.unavailable_reason or "",
        explanation=_one_line(verdict.explanation),
        reason_present=row.reason_present,
        explanation_full=_one_line(verdict.explanation, 1500),
    )


# ═══════════════════════════════════════════════════════════════════════════
# Output
# ═══════════════════════════════════════════════════════════════════════════


def read_sample_slugs(path: str) -> list[str]:
    """Slugs from a previously captured ``sample.tsv`` (the pin)."""
    slugs: list[str] = []
    with open(path, "r", encoding="utf-8") as handle:
        reader = csv.DictReader(
            (line for line in handle if not line.startswith("#")), delimiter="\t"
        )
        for row in reader:
            if row.get("slug"):
                slugs.append(row["slug"])
    return slugs


def write_sample_tsv(path: Path, sample: Sequence[SampledRow], sql: str,
                     limit: int, project_id: str) -> None:
    """The committed sample: the exact rows judged + the exact SELECT."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(f"# project_id: {project_id}\n")
        handle.write(f"# limit: {limit}\n")
        handle.write(f"# sql: {' '.join(sql.split())}\n")
        handle.write(f"# sql_params: project_id={project_id} limit={limit}\n")
        handle.write(f"# row_count: {len(sample)}\n")
        handle.write(f"# captured_utc: {datetime.now(timezone.utc).isoformat()}\n")
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["slug", "entry_id", "created_at", "body"])
        for row in sample:
            writer.writerow([row.slug, row.entry_id, row.created_at,
                             " ".join(row.body.split())])


def summarize(verdicts: Sequence[RowVerdict], sample_size: int) -> dict[str, Any]:
    """Counts only — no content, no credentials."""
    counts: dict[str, int] = {}
    families: dict[str, int] = {}
    unavailable_reasons: dict[str, int] = {}
    for verdict in verdicts:
        counts[verdict.verdict] = counts.get(verdict.verdict, 0) + 1
        if verdict.verdict == "REJECT":
            families[verdict.family or "(none)"] = (
                families.get(verdict.family or "(none)", 0) + 1
            )
        if verdict.verdict == "UNAVAILABLE":
            unavailable_reasons[verdict.unavailable_reason] = (
                unavailable_reasons.get(verdict.unavailable_reason, 0) + 1
            )
    unavailable = counts.get("UNAVAILABLE", 0)
    return {
        "sample_size": sample_size,
        "judged": len(verdicts),
        "counts": counts,
        "reject_families": families,
        "unavailable_reasons": unavailable_reasons,
        "refusals": counts.get("REJECT", 0),
        "unavailable": unavailable,
        "unavailable_share": round(unavailable / sample_size, 4) if sample_size else 0.0,
        "reasons_missing": sum(1 for v in verdicts if not v.reason_present),
        "latency_ms_p50": _percentile([v.latency_ms for v in verdicts], 0.50),
        "latency_ms_p90": _percentile([v.latency_ms for v in verdicts], 0.90),
        "wall_s": None,
    }


def _percentile(values: Iterable[int], q: float) -> int | None:
    ordered = sorted(values)
    if not ordered:
        return None
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return int(ordered[index])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="POK write-gate dry-run replay (read-only measurement)."
    )
    parser.add_argument("--env-file", default=DEFAULT_ENV_FILE,
                        help="dotenv file with the live connection values (read in-process only)")
    parser.add_argument("--project-id", default=DEFAULT_PROJECT_ID)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                        help="sample size (the measurement bar is sample_size >= 100)")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                        help="bounded judge concurrency (4-8)")
    parser.add_argument("--tag", default="before",
                        help="run label; output files are verdicts-<tag>.tsv / summary-<tag>.json")
    parser.add_argument("--out-dir", required=True,
                        help="evidence directory (the sample + verdicts + summary land here)")
    parser.add_argument("--include-self", action="store_true",
                        help="leave the candidate in its own digest (sensitivity check only)")
    parser.add_argument("--max-unavailable", type=float, default=0.05,
                        help="degraded-measurement threshold (share of the sample)")
    parser.add_argument("--sample-from", default=None,
                        help="re-read an already captured sample.tsv so a "
                             "re-measurement judges the SAME rows")
    parser.add_argument("--only", default="",
                        help="comma-separated slugs to restrict the replay to (debug)")
    args = parser.parse_args(argv)

    # Files created by this harness are owner-only.
    os.umask(0o077)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    env = load_env_file(args.env_file)
    engine = build_engine(env)
    llm_config = build_llm_config(env)
    if not llm_config.get("api_key") or not llm_config.get("base_url"):
        print("ERROR: the env file carries no judge connection values", file=sys.stderr)
        return 2

    started = time.monotonic()
    project_name = fetch_project_name(engine, args.project_id)
    pinned_slugs = read_sample_slugs(args.sample_from) if args.sample_from else None
    sample = fetch_sample(
        engine, args.project_id, args.limit, pinned_slugs=pinned_slugs
    )
    digest_rows = fetch_digest_rows(engine, args.project_id)
    if not sample:
        print("ERROR: the sample is empty", file=sys.stderr)
        return 2
    # The SAMPLE ARTIFACT always records the FULL captured set — a
    # ``--only`` debug filter narrows what is JUDGED, never what the
    # committed sample means (the sample pins the measurement).
    captured_sample = list(sample)
    if args.only:
        wanted = {slug.strip() for slug in args.only.split(",") if slug.strip()}
        sample = [row for row in sample if row.slug in wanted]
        print(
            f"[replay] --only: judging {len(sample)} of {len(captured_sample)} "
            "captured rows (the sample artifact keeps the full set)",
            file=sys.stderr,
        )

    print(
        f"[replay] sample={len(sample)} digest_rows={len(digest_rows)} "
        f"project={project_name!r} workers={args.workers} tag={args.tag} "
        f"include_self={args.include_self}",
        file=sys.stderr,
    )

    write_sample_tsv(
        out_dir / "sample.tsv", captured_sample, SAMPLE_SQL,
        args.limit, args.project_id,
    )

    verdicts_path = out_dir / f"verdicts-{args.tag}.tsv"
    partial_path = out_dir / f"verdicts-{args.tag}.tsv.partial"
    verdicts: list[RowVerdict] = []
    lock = threading.Lock()
    done = 0
    with open(partial_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(TSV_HEADER)
        handle.flush()
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {
                pool.submit(
                    judge_row,
                    row,
                    digest_rows=digest_rows,
                    project_id=args.project_id,
                    project_name=project_name,
                    llm_config=llm_config,
                    include_self=args.include_self,
                ): row
                for row in sample
            }
            for future in as_completed(futures):
                verdict = future.result()
                with lock:
                    verdicts.append(verdict)
                    writer.writerow(verdict.as_tsv())
                    handle.flush()
                    done += 1
                    if done % 10 == 0 or done == len(sample):
                        os.fsync(handle.fileno())
                    print(
                        f"[replay] {done}/{len(sample)} "
                        f"{verdict.verdict} {verdict.slug} "
                        f"({verdict.latency_ms} ms)",
                        file=sys.stderr,
                    )
    engine.dispose()
    partial_path.replace(verdicts_path)

    ordered = sorted(verdicts, key=lambda v: v.slug)

    # The per-refusal detail: the FULL explanation of every row that did
    # NOT accept a durable write. The TSV's explanation column is bounded
    # (a report field), so a REJECT would otherwise only show the family
    # template prefix and lose the judge's own reasoning.
    refusals_path = out_dir / f"refusals-{args.tag}.txt"
    with open(refusals_path, "w", encoding="utf-8") as handle:
        handle.write(
            f"# refusals — tag={args.tag} project_id={args.project_id} "
            f"raised_utc={datetime.now(timezone.utc).isoformat()}\n"
        )
        for verdict in ordered:
            if verdict.verdict == "ACCEPT":
                continue
            handle.write(
                f"\n=== {verdict.verdict} | {verdict.slug} | family="
                f"{verdict.family or '-'} | confidence="
                f"{verdict.confidence or '-'} | latency_ms="
                f"{verdict.latency_ms} | unavailable="
                f"{verdict.unavailable_reason or '-'}\n"
            )
            handle.write(f"{verdict.explanation_full}\n")

    summary = summarize(ordered, len(sample))
    summary["wall_s"] = round(time.monotonic() - started, 1)
    summary["model_alias"] = _resolve_alias()
    summary["include_self_in_digest"] = bool(args.include_self)
    summary["tag"] = args.tag
    summary["project_id"] = args.project_id
    summary["raised_utc"] = datetime.now(timezone.utc).isoformat()
    summary["rejects"] = [
        {
            "slug": verdict.slug,
            "family": verdict.family,
            "confidence": verdict.confidence,
            "rule_applied": verdict.rule_applied,
            "explanation": verdict.explanation,
        }
        for verdict in ordered
        if verdict.verdict == "REJECT"
    ]
    summary_path = out_dir / f"summary-{args.tag}.json"
    with open(summary_path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2, sort_keys=True)
        handle.write("\n")

    print(json.dumps({k: v for k, v in summary.items() if k != "rejects"},
                     indent=2, sort_keys=True), file=sys.stderr)

    degraded = summary["unavailable_share"] > args.max_unavailable
    if degraded:
        print(
            f"[replay] DEGRADED: {summary['unavailable']}/{summary['sample_size']} "
            f"({summary['unavailable_share']:.1%}) UNAVAILABLE — the measurement "
            "is not trustworthy; retry the unavailable rows",
            file=sys.stderr,
        )
        return 2
    if summary["reasons_missing"]:
        print(
            f"[replay] NOTE: {summary['reasons_missing']} sampled rows carry no "
            "recorded reason (judged with a placeholder)",
            file=sys.stderr,
        )
    return 0


def _resolve_alias() -> str:
    """The alias the judge stamps on every verdict (never a pool id)."""
    try:
        from daemon.services.pok_gate import resolve_gate_model  # noqa: PLC0415

        return resolve_gate_model()
    except Exception:  # noqa: BLE001 — reporting only
        return "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
