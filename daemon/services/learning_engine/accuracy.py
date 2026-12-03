"""Accuracy emitter + self-audit row (P1 T1.10, D1.12, D1.13, D1.20)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .schema import FourTuple


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def self_audit(rows: list[dict[str, Any]], dangling: list[dict] | None = None) -> dict[str, Any]:
    dangling = dangling or []
    instances_total = len(rows)
    verified = sum(1 for r in rows if r.get("verification_state") == "verified-at-read-site")
    inferred = sum(1 for r in rows if r.get("verification_state") == "inferred")
    not_verified = sum(1 for r in rows if r.get("verification_state") == "not-verified")
    # item 5: a bare 0 / [] reads as a MEASURED zero. Neither value has been
    # adjudicated in P1, so publish the explicit not-adjudicated value.
    retyped = "not yet adjudicated (T1.13 diff carries the observed subtype moves)"
    refuted = "not yet adjudicated (no refutation pass has run in P1)"
    gated_rows = [r for r in rows if r.get("has_gate") is True]
    gated_off = sum(1 for r in gated_rows if r.get("gate_effective_state") in ("off", "dark"))
    gated_unverified = sum(1 for r in gated_rows if r.get("gate_effective_state") == "unknown")
    not_applicable = sum(1 for r in rows if r.get("gate_effective_state") == "not-applicable")
    unverified_total = sum(1 for r in rows if r.get("gate_effective_state") == "unknown")
    on_count = sum(1 for r in rows if r.get("gate_effective_state") == "on")
    # D1.11: every COUNT is a 4-tuple (value, method, coverage, timestamp) —
    # a bare integer cannot carry the disagreement.
    ts = _now()
    def _count(value, method, coverage):
        return {"value": value, "method": method, "coverage": coverage, "timestamp": ts}

    audit = {
        "instances_total": _count(instances_total, "row-count", "registry rows"),
        "verified_at_read_site": _count(verified, "row-count", "rows with verification_state=verified-at-read-site"),
        "inferred_only": _count(inferred, "row-count", "rows with verification_state=inferred"),
        "not_verified": _count(not_verified, "row-count", "rows with verification_state=not-verified"),
        "retyped_from_the_seed": retyped,
        "refuted_mechanisms": refuted,
        "dangling_alias_findings": dangling,
        "identity_holds": (instances_total == verified + inferred + not_verified),
        "identity_scope": "full row set (instances_total == verified_at_read_site + inferred_only + not_verified)",
        "d1_5_identity": {
            # scope = gated switch-bearing rows ONLY; within this scope:
            #   off + unverified == gated_total
            "scope": "gated switch-bearing rows",
            "off": gated_off,
            "unverified": gated_unverified,
            "gated_total": len(gated_rows),
            # full row-set decomposition (outside the gated scope):
            "full_row_set": instances_total,
            "not_applicable": not_applicable,
            "gateless_unverified": unverified_total - gated_unverified,
            "on": on_count,
            "identity_holds_on_scope": (len(gated_rows) == gated_off + gated_unverified),
            "full_decomposition": {
                "not_applicable": not_applicable,
                "unverified": unverified_total,
                "off": gated_off,
                "on": on_count,
                "sum": not_applicable + unverified_total + gated_off + on_count,
            },
            "plan_note": "D1.5 identity unsatisfiable over the full row set given D1.4 not-applicable rows; carried as plan defect",
        },
    }
    # identity invariant (python -O safe)
    if instances_total != verified + inferred + not_verified:
        raise ValueError("self-audit identity failed")
    return audit


def accuracy_statement() -> dict[str, Any]:
    """Names all four method disagreements (AC9)."""
    ts = _now()
    disagreements = [
        {
            "label": "schedule rows",
            "values": [58, 65],
            "methods": ["tool-scoped (3 agents)", "direct table read (all agents)"],
            "note": "tool-scoped vs table read gap",
        },
        {
            "label": "armed count",
            "values": [8, 9],
            "methods": ["stack-dump instant", "table read"],
            "note": "central-maintenance-weekly-v2 agent_id unresolved",
        },
        {
            "label": "daemon loops",
            "values": [20, 45],
            "methods": ["stack-dump instant (lower bound)", "code-derived (upper bound)"],
            "note": "stack dump sees only loops running at that instant",
        },
        {
            "label": "central-maintenance-weekly-v2 ambiguity",
            "values": None,
            "methods": ["unresolved"],
            "note": "carried unresolved; candidate agent ids recorded; not assigned",
            "resolved": False,
        },
    ]
    return {
        "timestamp": ts,
        "disagreements": disagreements,
        "counts_are_four_tuples": True,
        "central_maintenance_weekly_v2_unresolved": True,
    }


def four_tuple(value: Any, method: str, coverage: str, timestamp: str | None = None) -> dict[str, Any]:
    return FourTuple(value=value, method=method, coverage=coverage, timestamp=timestamp or _now()).to_dict()
