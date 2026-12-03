"""Registry metrics (P1 T1.11, D1.4, D1.5). Read-only derived counts."""

from __future__ import annotations

from typing import Any

# Off/dark states that count toward switches_off_count. "not-applicable"
# (gateless) and "unknown" (unreadable) are deliberately excluded.
OFF_STATES = {"off", "dark"}


def compute_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    instance_count = len(rows)
    switches_off_count = sum(1 for r in rows if r.get("gate_effective_state") in OFF_STATES)
    switches_unverified_count = sum(1 for r in rows if r.get("gate_effective_state") == "unknown")

    gated_rows = [r for r in rows if r.get("has_gate") is True]
    gated_off = sum(1 for r in gated_rows if r.get("gate_effective_state") in OFF_STATES)
    if gated_rows:
        fraction = gated_off / len(gated_rows)
    else:
        fraction = 0.0
    gateless_mechanisms = sum(1 for r in rows if r.get("has_gate") is not True)

    return {
        "instance_count": instance_count,
        "switches_off_count": switches_off_count,
        # I5: explicit scope — this count spans the FULL row set (gated
        # unknown + gateless unknown), consistent with the D1.5 scoped
        # identity which is computed on the gated subset only.
        "switches_unverified_count": switches_unverified_count,
        "switches_unverified_scope": "full row set (gated unknown + gateless unknown); "
                                     "the D1.5 gated-scope identity uses the gated subset only",
        "gated_mechanisms_disabled_fraction": fraction,
        "gateless_mechanisms": gateless_mechanisms,
    }
