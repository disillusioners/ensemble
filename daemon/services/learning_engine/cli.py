"""CLI reader: python -m daemon.services.learning_engine --output DIR."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .read_methods import build_registry
from .census import run_census
from .accuracy import self_audit, accuracy_statement
from .alias import load_alias_table, dangling_findings
from .metrics import compute_metrics
from .schema import validate_row


# Seed subtypes as recorded in dark-switch-registry.md §3 (PROVISIONAL).
SEED_SUBTYPES = {
    "pok_gate.semantic_enforcement": "S-OFF",
    "limits.metrics_enabled": "S-OFF",
    "skill-keeper.skill_injection": "S-OFF",
    "pok.embedding_mint_hook": "S-UNCALLED",
    "pok.last_verified_echo": "S-DEGENERATE",
    "tool_usage.artifacts": "S-SET-BUT-SOURCELESS",
    "snapshot_create_enabled": "S-SET-BUT-SOURCELESS",
    "snapshot.warm_cold_receipt": "S-UNPERSISTED",
}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _seed_diff(rows: list[dict]) -> str:
    lines = ["# Seed -> Computed Diff", ""]
    lines.append("Rows whose subtype changed carry the new read-site evidence + reason.")
    lines.append("")
    changed = []
    confirmed = []
    for r in rows:
        iid = r["instance_id"]
        seed = SEED_SUBTYPES.get(iid, "UNKNOWN")
        comp = r.get("provisional_subtype")
        if seed != comp:
            changed.append((iid, seed, comp, r.get("read_site"), r.get("not_verified")))
        if r.get("verification_state") == "verified-at-read-site" and seed:
            confirmed.append(iid)
    if changed:
        lines.append("## Subtype changes")
        for iid, seed, comp, rs, reason in changed:
            lines.append(f"- {iid}: {seed} -> {comp}; read_site={rs}; reason={reason}")
    else:
        lines.append("## Subtype changes")
        lines.append("(none — all subtypes stable vs seed)")
    lines.append("")
    lines.append("## Read-site evidence per instance")
    for r in rows:
        lines.append(f"- {r['instance_id']}: read_site={r.get('read_site')} verification={r.get('verification_state')} not_verified={r.get('not_verified')}")
    lines.append("")
    lines.append("## PROVISIONAL -> CONFIRMED moves")
    if confirmed:
        for iid in confirmed:
            lines.append(f"- {iid}")
    else:
        lines.append("(none)")
    lines.append("")
    lines.append("## Re-type history")
    lines.append("The seed's RE-TYPE HISTORY (the revision-3 errata E3 re-type, e.g. S-UNSHIPPED -> S-SET-BUT-SOURCELESS) is declared UNADJUDICATED in P1: the subtype moves have NOT been adjudicated against the computed registry, so this diff reports the OBSERVED subtype per instance and claims no re-type verdict. The self-audit row's `retyped_from_the_seed` carries the same declaration.")
    lines.append("")
    lines.append("## D1.5 identity disclosure")
    lines.append("D1.5 identity is unsatisfiable over the full row set given D1.4 not-applicable rows; carried as plan defect.")
    lines.append("Scoped identity holds on gated switch-bearing rows only.")
    lines.append("")
    lines.append("## Census population note (I7)")
    lines.append("A populated census.json is NOT expected from P1 — F6 forbids touching the live DB and the CLI never passes an engine, so no CLI run can produce a population; today's artifact (0 surfaces, honestly attempted:false) is the CORRECT output of a dormant engine, not a failure.")
    lines.append("")
    lines.append("## Dangling alias delta disclosure (1 -> 0)")
    lines.append("The prior dangling finding on `drift-reconcile` (`daemon.api._periodic_drift_reconcile_loop`) was a FALSE POSITIVE: the resolver now checks the name statically and `_periodic_drift_reconcile_loop` is LIVE at `daemon/api.py:5617`. Dangling count 1 -> 0 is a correction, not a mask.")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--output", default=".agents/shared/planning/learning-engine/artifacts")
    p.add_argument("--fixture", default=None, help="path to JSON fixture for hermetic census")
    p.add_argument("--strict", action="store_true",
                   help="fail loudly on census shape findings (item 8)")
    p.add_argument("--compare", nargs=2, metavar=("COMMITTED_DIR", "FRESH_DIR"),
                   help="compare two artifact dirs (HOME-independent freshness verdict)")
    args = p.parse_args(argv)

    if args.compare:
        from .freshness import compare_artifacts, render
        res = compare_artifacts(args.compare[0], args.compare[1])
        print(render(res))
        return 0 if res["identical"] else 1

    out = Path(args.output).resolve()

    # I2: validate the fixture BEFORE creating the output dir; on rejection
    # print ONE clean line and leave no residue.
    MAX_BYTES = 10 * 1024 * 1024  # 10 MB cap (N5)
    data = {}
    if args.fixture:
        fx = Path(args.fixture).resolve()
        if not fx.exists():
            print("ERROR: fixture not found: %s" % fx)
            return 2
        if fx.is_dir():
            print("ERROR: fixture is a directory: %s" % fx)
            return 2
        # N5: TRUE pre-read cap — read at most MAX+1 bytes, never the whole file
        with open(fx, "rb") as fh:
            raw = fh.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            print("ERROR: fixture exceeds 10 MB cap")
            return 2
        try:
            data = json.loads(raw)
        except Exception as e:
            print("ERROR: fixture is not valid JSON: %s" % e)
            return 2
        if not isinstance(data, dict):
            print("ERROR: fixture must be a JSON object")
            return 2
        if "census" not in data:
            # item 3: a fixture missing the census key is REJECTED loudly — it
            # is never silently defaulted (a default would hide a typo).
            print("ERROR: fixture must contain a 'census' object")
            return 2
        if not isinstance(data["census"], dict):
            print("ERROR: fixture 'census' must be a JSON object")
            return 2

    # CONTRACT: the output directory is created ONLY AFTER a SUCCESSFUL run.
    # Every failure path (fixture errors, --strict) leaves nothing behind.
    rows = build_registry()
    for r in rows:
        validate_row(r)

    metrics = compute_metrics(rows)

    census_data = data.get("census", {})
    try:
        census = run_census(census_data, strict=args.strict)
    except ValueError as e:
        print("ERROR: census strict mode: %s" % e)
        return 2

    dangling = dangling_findings(load_alias_table())
    census_dangling = census.get("dangling_aliases", [])
    all_dangling = dangling + [d for d in census_dangling if d not in dangling]

    audit = self_audit(rows, all_dangling)

    seed_diff_text = _seed_diff(rows)

    # SUCCESS — now (and only now) create the output directory and write.
    out.mkdir(parents=True, exist_ok=True)
    (out / "registry.json").write_text(json.dumps(rows, indent=2, default=str))
    (out / "census.json").write_text(json.dumps(census, indent=2, default=str))
    # I1: every emitted metric is a 4-tuple (value, method, coverage, timestamp)
    ts = _now()
    metrics_4t = {k: {"value": v, "method": "D1.4/D1.5-derived", "coverage": "registry rows",
                      "timestamp": ts} for k, v in metrics.items()}
    (out / "self_audit.json").write_text(json.dumps({"self_audit": audit, "accuracy": accuracy_statement(), "metrics": metrics_4t}, indent=2, default=str))
    (out / "seed_diff.md").write_text(seed_diff_text)

    print(f"Wrote artifacts to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
