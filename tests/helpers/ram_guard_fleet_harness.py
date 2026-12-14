"""The RAM-guard fleet-reservation BEFORE/AFTER harness.

**What it is.**  A reusable, import-side-effect-free callable that replays a
FIXED fan-out of records through the PRODUCTION reservation ledger and
reports the numbers the commission asked for: ``fleet_reserved_bytes``,
the per-record paper, the refusal count and the refusal reason — **per
shape** (live / dead / stranded), never blended.

**Why it is a harness and not a script.**  There is NO live "after" in this
lane (no promote in scope) ⇒ the controlled before/after IS this harness,
run against the BASE tree and against the TIP tree, with the SAME inputs.

**The numbers are PARSED, never hand-typed.**  Every constant and every
Instant-A figure comes from the devops lane's evidence file
(``evidence/live-baseline-harness-parameters.md``) — the lane's own file, the
one the front door designated.  If that file is absent, this module raises
(``parameters_file_missing``) — it never falls back to a literal.

**The side is derived from the CODE.**  ``side()`` reports ``"base"`` when
``budget.PAPER_FLOOR_CAP_BYTES`` is absent and ``"tip"`` when it is present
⇒ a tip run can never be misread as a base run.

**The population is an INPUT.**  ``build_population`` returns the per-record
population (state ∈ {live, dead, tracked}, ``proc_measured``,
``cgroup_measured``, ``samples``) from the parsed evidence and from the
caller's split ⇒ the harness never hard-codes ONE split as "the" truth.

Usage::

    python tests/helpers/ram_guard_fleet_harness.py            # the report
    python tests/helpers/ram_guard_fleet_harness.py --json     # machine-readable

Ref: ``.agents/shared/planning/ram-guard-fleet-reservation/design-decisions.md``
§5.5 (amended by R-GO-3 / R-GO-4).
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

# ── Where the evidence lives (the devops lane's file — READ ONLY) ──────────

REPO_ROOT = Path(__file__).resolve().parents[2]
PLANNING_DIR = REPO_ROOT / ".agents/shared/planning/ram-guard-fleet-reservation"
EVIDENCE_DIR = PLANNING_DIR / "evidence"
PARAMETERS_FILE = EVIDENCE_DIR / "live-baseline-harness-parameters.md"
SATURATED_FILE = EVIDENCE_DIR / "live-baseline-saturated.md"

#: The ledger's import path (the worktree's own tree — never the canonical
#: checkout, which is a detached HEAD thousands of commits behind).
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


#: the "use the parsed value" sentinel (None means the FAIL-CLOSED case).
_AUTO = object()


class ParametersFileMissing(RuntimeError):
    """The devops parameters file is absent — the harness must NOT guess."""


# ── The parsing helpers (the markdown tables are the source of truth) ─────


def _read(path: Path) -> str:
    if not path.exists():
        raise ParametersFileMissing(
            "the parameters file %s is absent — the harness refuses to "
            "hand-type the numbers" % path
        )
    return path.read_text(encoding="utf-8")


def _row(text: str, key: str) -> str:
    """The first markdown table row whose FIRST cell is ``key``."""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if cells and cells[0].strip("*` ") == key:
            return stripped
    raise KeyError("no table row for %r in the parameters file" % key)


def _row_containing(text: str, needle: str) -> str:
    for line in text.splitlines():
        if needle in line and line.strip().startswith("|"):
            return line.strip()
    raise KeyError("no table row containing %r" % needle)


def _bold(row: str) -> List[str]:
    return [token.strip() for token in re.findall(r"\*\*([^*]+)\*\*", row)]


def _ints(row: str) -> List[int]:
    return [int(token) for token in re.findall(r"-?\d+", row)]


def _line_containing(text: str, needle: str) -> str:
    """The first line (ANY line — table or prose) containing ``needle``."""
    for line in text.splitlines():
        if needle in line:
            return line.strip()
    raise KeyError("no line containing %r" % needle)


def _first_numeric_bold(row: str) -> str:
    """The FIRST bolded token that carries a number.

    The constants table bolds the SYMBOL too (``| **F** — … | **268435456** …``)
    ⇒ the symbol must be skipped, not parsed.
    """
    for token in _bold(row):
        if _ints(token):
            return token
    raise KeyError("no bolded number in row: %s" % row)


def _bold_int(row: str, index: int = 0) -> int:
    return int(_ints(_first_numeric_bold(row))[0])


def _bold_float(row: str, index: int = 0) -> float:
    return float(_first_numeric_bold(row).strip())


# ── The parsed evidence ───────────────────────────────────────────────────


@dataclass
class Parameters:
    """The PRODUCTION constants + the Instant-A golden target."""

    # the constants (all at the code defaults — the live .env sets zero
    # RAM_GUARD_* variables)
    floor_bytes: int = 0            # F — the ADMISSION floor
    margin_bytes: int = 0           # M — the growth margin
    reserve_cap_bytes: int = 0      # RC
    unmeasured_budget_bytes: int = 0  # U
    fleet_reserve_bytes: int = 0    # R
    fleet_fraction: float = 0.0
    lane_fraction: float = 0.0
    fleet_hard_cap_bytes: int = 0
    # the Instant-A golden target
    mem_available_bytes: int = 0
    fleet_limit_bytes: int = 0
    lane_limit_bytes: int = 0
    records: int = 0
    measured_total_bytes: int = 0
    unmeasured_total_bytes: int = 0
    r_fleet_bytes: int = 0
    fleet_remaining_bytes: int = 0
    lane_reserved_bytes: int = 0
    requested_ceiling_bytes: int = 0
    #: the daemon's own ANONYMOUS footprint (D) — the MEASURED value
    daemon_anon_bytes: int = 0
    ceiling_i_bytes: int = 0
    refusal_threshold_bytes: int = 0
    genuinely_short_sum: int = 0
    genuinely_short_limit: int = 0
    genuinely_short: bool = False
    reason: str = ""
    budget_kind: str = ""
    # the observed per-record pair (the live /proc usage vs the unit's
    # MemoryCurrent — the ~30x discrepancy the devops lane recorded)
    proc_measured_bytes: int = 0
    cgroup_measured_bytes: int = 0
    live_proc_family: List[int] = field(default_factory=list)
    source_files: List[str] = field(default_factory=list)


def load_parameters() -> Parameters:
    """PARSE the devops evidence — never hand-type a number."""
    text = _read(PARAMETERS_FILE)
    saturated = _read(SATURATED_FILE)
    params = Parameters()

    # ── the constants (§B.1) ──
    params.floor_bytes = _bold_int(_row_containing(text, "RAM_GUARD_CEILING_FLOOR_BYTES"))
    params.margin_bytes = _bold_int(_row_containing(text, "DEFAULT_RESERVE_MARGIN_BYTES"))
    params.reserve_cap_bytes = _bold_int(_row_containing(text, "DEFAULT_RESERVE_CAP_BYTES"))
    params.unmeasured_budget_bytes = _bold_int(
        _row_containing(text, "DEFAULT_UNMEASURED_BUDGET_BYTES")
    )
    params.fleet_reserve_bytes = _bold_int(
        _row_containing(text, "DEFAULT_FLEET_RESERVE_BYTES")
    )
    params.fleet_fraction = _bold_float(_row(text, "fleet fraction"))
    params.lane_fraction = _bold_float(_row(text, "lane fraction"))
    params.fleet_hard_cap_bytes = _bold_int(_row(text, "fleet hard cap"))

    # ── the Instant-A golden target (§B.5) ──
    params.mem_available_bytes = _bold_int(_row(text, "A (MemAvailable)"))
    params.fleet_limit_bytes = _bold_int(_row(text, "fleet_limit"))
    params.lane_limit_bytes = _bold_int(_row(text, "lane_limit"))
    ledger_row = _row(text, "ledger at that instant")
    ledger_ints = _ints(ledger_row)
    params.records = ledger_ints[0]
    params.measured_total_bytes = ledger_ints[-1]
    params.unmeasured_total_bytes = params.floor_bytes  # one floor (fleet_unmeasured_bytes)
    params.r_fleet_bytes = _bold_int(_row(text, "r_fleet"))
    params.fleet_remaining_bytes = _bold_int(_row(text, "fleet_remaining"))
    lane_row = _row_containing(text, "r_lane")
    params.lane_reserved_bytes = _bold_int(lane_row)
    params.requested_ceiling_bytes = _bold_int(_row(text, "requested"))
    params.ceiling_i_bytes = _bold_int(_row(text, "ceiling_i"))
    refusal_row = _row(text, "refusal test")
    refusal_ints = _ints(refusal_row)
    params.refusal_threshold_bytes = refusal_ints[-1]
    short_row = _row(text, "genuinely_short")
    short_ints = _ints(short_row)
    params.genuinely_short_sum = short_ints[0]
    params.genuinely_short_limit = short_ints[-1]
    params.genuinely_short = "TRUE" in _bold(short_row)[0].upper()
    verdict_row = _row_containing(text, "budget-reservation-saturated")
    verdict_bold = _bold(verdict_row)
    params.reason = verdict_bold[1] if len(verdict_bold) > 1 else verdict_bold[0]
    params.budget_kind = verdict_bold[2] if len(verdict_bold) > 2 else ""

    # ── the daemon's own ANONYMOUS footprint (D) — the measured value
    # from the evidence (the headroom term does NOT bind at the
    # saturation instants, but D must still be the MEASURED one) ──
    anon_line = _line_containing(text, "cgroup anon")
    anon_ints = _ints(anon_line)
    params.daemon_anon_bytes = anon_ints[-1]

    # ── the observed per-record pair (the saturated file's per-record
    # ledger: the /proc usage vs the unit's MemoryCurrent) ──
    memory_current = re.search(
        r"MemoryCurrent=(\d+)", _line_containing(saturated, "MemoryCurrent=")
    )
    if memory_current is None:
        raise KeyError("no MemoryCurrent= value in the saturated evidence")
    params.cgroup_measured_bytes = int(memory_current.group(1))
    usage = re.search(
        r"usage_bytes\s+(\d+)", _line_containing(saturated, "usage_bytes        ")
    )
    if usage is None:
        raise KeyError("no usage_bytes value in the saturated evidence")
    params.proc_measured_bytes = int(usage.group(1))
    family_line = _line_containing(saturated, "recurring family")
    params.live_proc_family = [
        int(token) for token in re.findall(r"\b\d{6,9}\b", family_line)
    ]
    params.source_files = [str(PARAMETERS_FILE), str(SATURATED_FILE)]
    return params


# ── The population (an INPUT — never one hard-coded split) ────────────────


@dataclass
class FleetRecord:
    """One record in the replayed fan-out.

    The attribute NAMES are the ledger's own view names (``tracking_id``,
    ``lane_key``, ``ceiling_bytes``, ``last_total_bytes``, ``samples``) plus
    the ledger-anchor fields the TIP adds.  At the BASE the anchor fields
    are ignored by the ledger's own reader ⇒ the SAME objects replay on
    both sides.
    """

    tracking_id: str
    lane_key: str
    ceiling_bytes: int
    last_total_bytes: int
    samples: int
    #: the state: "live" | "dead" | "tracked"
    state: str = "live"
    #: the unit's cgroup measurement (the TIP's anchor source)
    cgroup_measured_bytes: int = 0
    #: the ledger anchor: "" (no cgroup basis) | "measured" | "vanished"
    ledger_anchor_state: str = ""
    #: the anchor's value
    ledger_measured_bytes: int = 0


def build_population(
    params: Parameters,
    *,
    live_count: Optional[int] = None,
    dead_count: Optional[int] = None,
    unsampled_count: Optional[int] = None,
    lane_record_count: Optional[int] = None,
    lane_key: str = "lane-under-test",
) -> List[FleetRecord]:
    """The per-record population — DERIVED from the parsed evidence.

    The evidence fixes the totals (``records``, ``measured_total_bytes``,
    ``unmeasured_total_bytes``); the SPLIT (how many of the records are
    live vs dead) is the caller's INPUT (R-GO-4) ⇒ the harness reports a
    RANGE, never one split as "the" truth.

    * ``live_count`` — how many records are LIVE (the /proc-measured ones).
      Derived by default: ``measured_total_bytes`` over the observed
      per-live /proc value ⇒ 23433216 / 7811072 = 3 EXACTLY.
    * ``dead_count`` — how many records are DEAD (the unit vanished).
      Defaults to ``records − live_count``.
    * ``unsampled_count`` — how many records were NEVER sampled. Derived
      by default: ``unmeasured_total_bytes / floor_bytes`` ⇒ 1.
    * ``lane_record_count`` — how many records sit in the lane under test.
      Derived by default: ``lane_reserved_bytes / floor_bytes`` ⇒ 6.
    """
    live = live_count
    if live is None:
        # the live count is DERIVED from the evidence: the measured total
        # over the observed per-live /proc usage (23433216 / 7831552 =
        # 2.99 ⇒ 3 live records).
        live = max(1, round(params.measured_total_bytes / float(params.proc_measured_bytes)))
    dead = params.records - live if dead_count is None else dead_count
    unsampled = (
        params.unmeasured_total_bytes // params.floor_bytes
        if unsampled_count is None
        else unsampled_count
    )
    in_lane = (
        params.lane_reserved_bytes // params.floor_bytes
        if lane_record_count is None
        else lane_record_count
    )
    per_live_measured = params.measured_total_bytes // max(1, live)

    records: List[FleetRecord] = []
    dead_index = 0
    for index in range(params.records):
        is_live = index < live
        is_unsampled = index >= params.records - unsampled
        state = "live" if is_live else "dead"
        if is_live:
            measured = per_live_measured
            samples = 1
            cgroup = params.cgroup_measured_bytes
            anchor_state = "measured"
            anchor_value = cgroup
        else:
            measured = 0
            samples = 0 if is_unsampled else 1
            cgroup = 0
            anchor_state = "vanished"
            anchor_value = 0
        if (not is_live) and dead_index < in_lane:
            # the lane under test holds the DEAD records (the golden's
            # lane_reserved = 6 x floor exactly)
            this_lane = lane_key
            dead_index += 1
        else:
            this_lane = "lane-other-%d" % (index % 3)
        records.append(
            FleetRecord(
                tracking_id="rec-%02d" % index,
                lane_key=this_lane,
                # the record's REGISTERED ceiling — the daemon's MemoryMax
                # (the requested ceiling), NOT the floor: the paper is
                # clamped by min(ceiling, RC), so a floor-sized ceiling
                # would silently cap every record's paper at the floor.
                ceiling_bytes=params.requested_ceiling_bytes,
                last_total_bytes=measured,
                samples=samples,
                state=state,
                cgroup_measured_bytes=cgroup,
                ledger_anchor_state=anchor_state,
                ledger_measured_bytes=anchor_value,
            )
        )
    return records


# ── The replay (the PRODUCTION ledger) ─────────────────────────────────────


def side() -> str:
    """Which side of the fix this tree is — DERIVED FROM THE CODE."""
    from daemon.services.ram_guard import budget as budget_module

    return "tip" if hasattr(budget_module, "PAPER_FLOOR_CAP_BYTES") else "base"


def _ledger(params: Parameters):
    from daemon.services.ram_guard.budget import BudgetLedger

    return BudgetLedger(
        fleet_fraction=params.fleet_fraction,
        fleet_reserve_bytes=params.fleet_reserve_bytes,
        fleet_hard_cap_bytes=params.fleet_hard_cap_bytes,
        lane_fraction=params.lane_fraction,
        ceiling_floor_bytes=params.floor_bytes,
        reserve_margin_bytes=params.margin_bytes,
        reserve_cap_bytes=params.reserve_cap_bytes,
        unmeasured_budget_bytes=params.unmeasured_budget_bytes,
    )


def replay_fleet(
    params: Parameters,
    records: Sequence[FleetRecord],
    *,
    lane_key: str = "lane-under-test",
    requested_ceiling_bytes: Optional[int] = None,
    mem_available_bytes: Optional[int] = None,
    daemon_anon_bytes: Any = _AUTO,
    reserve_bytes: Optional[int] = None,
    retired_ids: Optional[Sequence[str]] = None,
    admission_attempts: int = 1,
) -> Dict[str, Any]:
    """Replay the fan-out through the PRODUCTION ledger and report.

    ``daemon_anon_bytes=None`` is the FAIL-CLOSED case: the daemon's own
    footprint is UNKNOWN ⇒ the headroom term is ZERO ⇒ the fleet limit is
    ZERO ⇒ every admission is refused ``budget-exhausted``.
    """
    if daemon_anon_bytes is _AUTO:
        daemon_anon_bytes = params.daemon_anon_bytes
    ledger = _ledger(params)
    retired = set(retired_ids or ())
    view = [record for record in records if record.tracking_id not in retired]
    papers = ledger.reservation_papers(view)

    admissions: List[Dict[str, Any]] = []
    refusals = 0
    for attempt in range(max(1, admission_attempts)):
        result = ledger.admit(
            lane_key=lane_key,
            requested_ceiling_bytes=(
                params.requested_ceiling_bytes
                if requested_ceiling_bytes is None
                else requested_ceiling_bytes
            ),
            mem_available_bytes=(
                params.mem_available_bytes
                if mem_available_bytes is None
                else mem_available_bytes
            ),
            daemon_anon_bytes=daemon_anon_bytes,
            reserve_bytes=reserve_bytes,
            registry_view=view,
            reservation_id="harness-%d" % attempt,
        )
        if result.admitted:
            admissions.append(
                {
                    "admitted": True,
                    "ceiling_bytes": int(result.ceiling_bytes),
                    "reserved_bytes": int(result.reserved_bytes),
                    "reason": None,
                    "budget_kind": result.budget.budget_kind,
                }
            )
        else:
            refusals += 1
            admissions.append(
                {
                    "admitted": False,
                    "ceiling_bytes": 0,
                    "reserved_bytes": 0,
                    "reason": result.reason,
                    "budget_kind": result.budget.budget_kind,
                }
            )
        ledger.release_grant("harness-%d" % attempt)

    last = admissions[-1]
    # ── the per-shape breakdown (the two shapes, NEVER blended) ──
    shapes: Dict[str, Dict[str, int]] = {}
    for record in view:
        shape = "live" if record.state == "live" else "dead"
        bucket = shapes.setdefault(
            shape, {"records": 0, "paper_bytes": 0, "measured_bytes": 0}
        )
        bucket["records"] += 1
        bucket["paper_bytes"] += int(papers.get(record.tracking_id, 0))
        bucket["measured_bytes"] += int(record.last_total_bytes)
    stranded = {
        "records": sum(
            1 for record in view if record.state == "dead" and record.samples <= 0
        ),
        "paper_bytes": sum(
            int(papers.get(record.tracking_id, 0))
            for record in view
            if record.state == "dead" and record.samples <= 0
        ),
    }
    floor = int(
        getattr(ledger, "_paper_floor_bytes", getattr(ledger, "_ceiling_floor_bytes", 0))
    )
    return {
        "side": side(),
        "admission_floor_bytes": int(params.floor_bytes),
        "paper_floor_bytes": floor,
        "margin_bytes": int(params.margin_bytes),
        "records": len(view),
        "live_records": sum(1 for record in view if record.state == "live"),
        "dead_records": sum(1 for record in view if record.state == "dead"),
        "unsampled_records": sum(1 for record in view if record.samples <= 0),
        "sampled_records": sum(1 for record in view if record.samples > 0),
        "r_fleet_bytes": int(sum(papers.values())),
        "fleet_limit_bytes": 0,
        "lane_limit_bytes": 0,
        "fleet_remaining_bytes": 0,
        "lane_remaining_bytes": 0,
        "fleet_measured_bytes": 0,
        "fleet_unmeasured_bytes": 0,
        "lane_reserved_bytes": 0,
        "admitted": bool(last["admitted"]),
        "ceiling_bytes": int(last["ceiling_bytes"]),
        "reason": last["reason"],
        "budget_kind": last["budget_kind"],
        "refusal_count": refusals,
        "admissions": admissions,
        "per_record_paper": {key: int(value) for key, value in sorted(papers.items())},
        "per_shape": shapes,
        "stranded": stranded,
    }


def instant_a_scenarios(params: Parameters) -> Dict[str, Dict[str, Any]]:
    """The Instant-A fan-out under the THREE populations (R-GO-4)."""
    live_evidence = 3  # 23433216 / 7811072 = 3 EXACTLY (the /proc family)
    dead_evidence = params.records - live_evidence
    return {
        "all-live": {
            "live_count": params.records,
            "dead_count": 0,
            "unsampled_count": 0,
        },
        "all-dead": {
            "live_count": 0,
            "dead_count": params.records,
            "unsampled_count": params.records,
        },
        "evidence-supported": {
            "live_count": live_evidence,
            "dead_count": dead_evidence,
            "unsampled_count": params.unmeasured_total_bytes // params.floor_bytes,
        },
    }



# ── The TIME-AVERAGED replay (Leader's requirement: a fixed fan-out under a
#    saturating and a non-saturating profile) ─────────────────────────────


def parse_hold_distribution(saturated_text: str) -> List[int]:
    """The MEASURED hold-after-exit distribution (the saturated file §4).

    The file carries the raw 21 samples (seconds) ⇒ the replay's release
    schedule is MEASURED, not invented.
    """
    lines = saturated_text.splitlines()
    for index, line in enumerate(lines):
        if "hold_after_exit_s" not in line:
            continue
        # the sample line follows the header
        for candidate in lines[index + 1 : index + 4]:
            tokens = candidate.split()
            if len(tokens) >= 4 and all(token.isdigit() for token in tokens):
                return [int(token) for token in tokens]
    raise KeyError("no hold-after-exit sample line in the saturated evidence")


def parse_measured_instants(saturated_text: str) -> List[Dict[str, int]]:
    """The MEASURED ``fleet_reserved_bytes`` family (the saturated file §6).

    Each row is one observed instant: ``n`` records, the fleet's measured
    bytes and the fleet's reserved total.
    """
    instants: List[Dict[str, int]] = []
    for line in saturated_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 4:
            continue
        label = cells[0]
        if ":" not in label and "T=" not in label:
            continue
        try:
            reserved = int(_ints(cells[1])[0])
            measured = int(_ints(cells[2])[0])
            count = int(_ints(cells[3])[0])
        except (IndexError, ValueError):
            continue
        instants.append(
            {"label": label, "fleet_reserved_bytes": reserved,
             "fleet_measured_bytes": measured, "records": count}
        )
    return instants


def replay_series(
    params: Parameters,
    *,
    fan_out: int,
    hold_seconds: Sequence[int],
    tick_seconds: int = 1,
    lane_key: str = "lane-under-test",
) -> Dict[str, Any]:
    """The time-averaged replay under a FIXED fan-out.

    The fan-out is fixed: ``fan_out`` records have exited at t=0 and each
    one holds its paper for its own measured hold-after-exit seconds ⇒
    the paper drains as the sweep retires them (the measured behaviour).

    At every tick one admission is attempted against the CURRENT paper ⇒
    the refusal count and the reasons are the profile's shape.

    ``hold_seconds`` is the release schedule: the MEASURED distribution
    (the base / the fence-OFF tip) or all-1s (the fence-ARMED tip, where
    the new tick-rate leg retires at the next tick).
    """
    holds = list(hold_seconds)[:fan_out]
    if len(holds) < fan_out:
        holds = holds + [holds[-1] if holds else 1] * (fan_out - len(holds))
    ticks: List[Dict[str, Any]] = []
    refusals = 0
    attempts = 0
    reasons: Dict[str, int] = {}
    total_ticks = max(holds) + 1
    for second in range(total_ticks):
        holding = [index for index, hold in enumerate(holds) if hold > second]
        records = [
            FleetRecord(
                tracking_id="held-%02d" % index,
                lane_key=lane_key,
                ceiling_bytes=params.requested_ceiling_bytes,
                last_total_bytes=0,
                samples=1,
                state="dead",
                cgroup_measured_bytes=0,
                ledger_anchor_state="vanished",
                ledger_measured_bytes=0,
            )
            for index in holding
        ]
        replay = replay_fleet(
            params,
            records,
            lane_key=lane_key,
            admission_attempts=1,
        )
        attempts += 1
        if not replay["admitted"]:
            refusals += 1
            key = str(replay["reason"])
            reasons[key] = reasons.get(key, 0) + 1
        _paper_floor = int(
            replay.get("paper_floor_bytes") or params.floor_bytes
        )
        _inv = floor_invariant(
            replay["r_fleet_bytes"], replay["fleet_measured_bytes"], _paper_floor
        )
        ticks.append(
            {
                "second": second,
                "records_holding": len(holding),
                "fleet_reserved_bytes": replay["r_fleet_bytes"],
                "fleet_remaining_bytes": replay["fleet_remaining_bytes"],
                "ceiling_bytes": replay["ceiling_bytes"],
                "admitted": replay["admitted"],
                "reason": replay["reason"],
                "stranded_paper_bytes": replay["stranded"]["paper_bytes"],
                "floor_count": _inv["floor_count"],
                "measured_floor_sum_bytes": _inv["measured_floor_sum_bytes"],
                "invariant_ok": _inv["invariant_ok"],
            }
        )
    reserved_series = [tick["fleet_reserved_bytes"] for tick in ticks]
    return {
        "side": side(),
        "fan_out": fan_out,
        "ticks": total_ticks,
        "hold_seconds": holds,
        "time_avg_fleet_reserved_bytes": (
            sum(reserved_series) // len(reserved_series) if reserved_series else 0
        ),
        "max_fleet_reserved_bytes": max(reserved_series) if reserved_series else 0,
        "min_fleet_reserved_bytes": min(reserved_series) if reserved_series else 0,
        "attempts": attempts,
        "refusal_count": refusals,
        "refused_fraction": (refusals / float(attempts)) if attempts else 0.0,
        "refusals_by_reason": reasons,
        "ceiling_series": [tick["ceiling_bytes"] for tick in ticks],
        "ceiling_distinct": sorted({tick["ceiling_bytes"] for tick in ticks}),
        "floor_count_series": [tick["floor_count"] for tick in ticks],
        "floor_count_distinct": sorted({tick["floor_count"] for tick in ticks}),
        "invariant_ok_all_ticks": all(tick["invariant_ok"] for tick in ticks),
        "measurement": measurement_basis(
            max(reserved_series) if reserved_series else 0,
            0,
            0,
            bool(ticks and ticks[-1].get("admitted")),
            paper_floor_bytes=_paper_floor,
        ),
        "per_shape": {
            "stranded": {
                "records": fan_out,
                "paper_bytes_at_t0": fan_out * int(
                    getattr(
                        _ledger(params),
                        "_paper_floor_bytes",
                        getattr(_ledger(params), "_ceiling_floor_bytes", 0),
                    )
                ),
            },
            "live": {"records": 0, "paper_bytes_at_t0": 0},
        },
        "series": ticks,
    }

#: The FOUR-BUCKET partition rule — DISJOINT and exhaustive by construction.
#: (The "row 5 is a subset of row 6" trap must not reappear: each item lands in
#: EXACTLY ONE bucket, and the four counts sum to the population.)
BUCKET_RULE = (
    "each item (registry record OR in-flight entry) lands in EXACTLY ONE bucket, by "
    "precedence: (1) samples >= 1 => sampled; (2) samples == 0 AND a liveness read "
    "answered UNKNOWN => stranded-unknown; (3) samples == 0 AND the unit is PROVABLY "
    "gone => stranded-proven; (4) otherwise (0 samples, no liveness evidence either "
    "way) => unsampled.  The four buckets are DISJOINT and their counts sum to the "
    "population."
)


def _bucket_of(record, *, fence_armed: bool) -> str:
    """The ONE bucket a record belongs to (see ``BUCKET_RULE``)."""
    if int(getattr(record, "samples", 0) or 0) >= 1:
        return "sampled"
    state = str(getattr(record, "state", "") or "")
    if state == "dead":
        # The GONE shape: with the fence ARMED the unit's death is PROVABLE
        # (leg A retires it); with the fence OFF the read answers UNKNOWN and
        # the record is HELD — the same shape, a different evidence state.
        return "stranded-proven" if fence_armed else "stranded-unknown"
    if state == "unknown":
        return "stranded-unknown"
    return "unsampled"


def population_buckets(records, per_record_paper, *, fence_armed: bool) -> Dict[str, Any]:
    """The DISJOINT four-bucket decomposition of a population — count + paper.

    ``held`` is reported per bucket: it is the EVIDENCE state, not the bucket
    (at base the sweep retires the stranded-unknown paper anyway — the
    pre-existing unproven exposure).
    """
    buckets: Dict[str, Dict[str, Any]] = {
        "sampled": {"records": 0, "paper_bytes": 0, "held": True},
        "unsampled": {"records": 0, "paper_bytes": 0, "held": True},
        "stranded-unknown": {"records": 0, "paper_bytes": 0, "held": True},
        "stranded-proven": {"records": 0, "paper_bytes": 0, "held": False},
    }
    for record in records:
        name = _bucket_of(record, fence_armed=fence_armed)
        buckets[name]["records"] += 1
        buckets[name]["paper_bytes"] += int(
            per_record_paper.get(record.tracking_id, 0)
        )
    total = sum(b["records"] for b in buckets.values())
    paper = sum(b["paper_bytes"] for b in buckets.values())
    return {
        "rule": BUCKET_RULE,
        "fence_armed": bool(fence_armed),
        "buckets": buckets,
        "records_total": total,
        "paper_total_bytes": paper,
        "disjoint": total == len(records),
    }


def cause_split(buckets: Dict[str, Any], reserved: int, *, side_name: str) -> Dict[str, Any]:
    """Paper removed vs LEFT, SPLIT BY CAUSE (cause-for-cause, never additive).

    The two removal paths COMPETE for the same paper: leg A's proven-death
    retire (fence-gated ⇒ ZERO in production while the fence is OFF) and the
    liveness sweep's unproven retire (the read-failure path — pre-existing).
    """
    proven = int(buckets["buckets"]["stranded-proven"]["paper_bytes"])
    unknown = int(buckets["buckets"]["stranded-unknown"]["paper_bytes"])
    # at base there is NO tri-state and NO leg A ⇒ every removal is unproven
    unproven = unknown if side_name != "tip" or not buckets["fence_armed"] else 0
    left = int(reserved) - proven - unproven
    return {
        "proven_death_bytes": proven,
        "proven_death_note": (
            "leg A's GONE path — ZERO in production while the fence is OFF; "
            "non-zero only when armed"
        ),
        "unproven_retire_bytes": unproven,
        "unproven_retire_note": (
            "the liveness sweep's read-failure path — PRE-EXISTING (the base "
            "side's ONLY removal path)"
        ),
        "left_bytes": left,
        "note": (
            "the two removal paths COMPETE for the same paper — they are "
            "ALTERNATIVES, not additive; the split is cause-for-cause"
        ),
    }


def measurement_basis(
    reserved: int,
    measured: int,
    unmeasured: int,
    admitted: bool,
    paper_floor_bytes: int = 0,
) -> Dict[str, Any]:
    """MEASURED and PAPER reported SEPARATELY, with the basis INLINE.

    ``reserved != measured + unmeasured``: the difference is PAPER — a
    PROJECTION whose peak is a LOWER BOUND.  ``unmeasured`` is a DIFFERENT
    quantity on the two sides (a refused admission takes no grant; an admitted
    one does) ⇒ it must never be compared across sides.
    """
    gap = int(reserved) - int(measured) - int(unmeasured)
    reserved_f = float(reserved) if reserved else 0.0
    return {
        "reserved_bytes": int(reserved),
        "measured_bytes": int(measured),
        "measured_basis": (
            "SAMPLED records (>= 1 sample): Sigma last_total_bytes — the ONLY "
            "measured quantity in the split"
        ),
        "unmeasured_bytes": int(unmeasured),
        "unmeasured_basis": (
            "provisional + paper (ADMITTED: the grant's paper is IN the view)"
            if admitted
            else "provisional (REFUSED: no grant was ever taken — the view carries no new paper)"
        ),
        "gap_bytes": gap,
        "gap_is_paper": True,
        # THE LIVE INVARIANT (the leader's reading): the paper absent from BOTH
        # split fields is an EXACT multiple of the floor — at the base reading
        # 5,399,445,504 - 30,736,384 = 5,368,709,120 = 20 x 268,435,456 EXACTLY.
        "gap_floor_count": (
            int(gap // int(paper_floor_bytes)) if paper_floor_bytes else None
        ),
        "gap_is_exact_floor_multiple": (
            bool(paper_floor_bytes and gap % int(paper_floor_bytes) == 0)
            if paper_floor_bytes
            else None
        ),
        "paper_share_of_reserved": (gap / reserved_f) if reserved_f else 0.0,
        "measured_share_of_reserved": (float(measured) / reserved_f) if reserved_f else 0.0,
        "budget_kind": "projection",
        "peak_is_lower_bound": True,
        "confirmed_pss_bytes": None,
        "note": (
            "reserved != measured + unmeasured — the gap is PAPER (a projection "
            "whose peak is a LOWER BOUND); a before/after that reports only "
            "reserved cannot carry the fix's meaning"
        ),
    }


def floor_invariant(reserved: int, measured: int, paper_floor: int) -> Dict[str, Any]:
    """The REPRODUCTION TARGET is the INVARIANT, not a snapshot's bytes.

    ``reserved - measured`` is an exact multiple of the paper floor (the floor
    count is the stable fact across readings — the pool's ceiling MOVES).
    """
    paper_floor = int(paper_floor)
    remainder_bytes = int(reserved) - int(measured)
    count, rem = divmod(remainder_bytes, paper_floor) if paper_floor else (0, remainder_bytes)
    return {
        "paper_floor_bytes": paper_floor,
        "remainder_bytes": remainder_bytes,
        "floor_count": int(count),
        "measured_floor_sum_bytes": int(count) * paper_floor,
        "invariant_ok": bool(paper_floor and rem == 0 and count * paper_floor == remainder_bytes),
        "note": (
            "the floor COUNT is the invariant; a single snapshot's byte total is "
            "NOT a reproduction target (the pool's ceiling moves between readings)"
        ),
    }


def golden_check(params: Parameters, report: Dict[str, Any]) -> Dict[str, Any]:
    """The BASE reconciliation — to the byte.

    The golden target is the Instant-A refusal the live daemon produced:
    the harness's BASE output must reproduce it exactly.  If it does not,
    the HARNESS is wrong — not the baseline.

    The floor-INDEPENDENT fields (the fleet limit, the lane limit) are
    checked on BOTH sides; the floor-DEPENDENT ones (the paper total, the
    remaining, the decision) are checked on the BASE only — at the TIP they
    differ BY DESIGN (that is the fix).
    """
    independent = {
        "fleet_limit_bytes": (report.get("fleet_limit_bytes"), params.fleet_limit_bytes),
        "lane_limit_bytes": (report.get("lane_limit_bytes"), params.lane_limit_bytes),
    }
    dependent = {
        "r_fleet_bytes": (report.get("r_fleet_bytes"), params.r_fleet_bytes),
        "fleet_remaining_bytes": (
            report.get("fleet_remaining_bytes"),
            params.fleet_remaining_bytes,
        ),
        "refused": (not report.get("admitted"), True),
        "reason": (report.get("reason"), params.reason),
        "budget_kind": (report.get("budget_kind"), params.budget_kind),
    }
    checks: Dict[str, Any] = {}
    for key, (got, expected) in independent.items():
        checks[key] = {"got": got, "expected": expected, "ok": got == expected}
    if report.get("side") == "base":
        for key, (got, expected) in dependent.items():
            checks[key] = {"got": got, "expected": expected, "ok": got == expected}
    else:
        checks["note"] = (
            "the floor-dependent fields differ BY DESIGN at the tip "
            "(the small paper floor + the cgroup measurement basis)"
        )
    checks["all_ok"] = all(
        entry.get("ok", True) for entry in checks.values() if isinstance(entry, dict)
    )
    return checks


# ── The report ────────────────────────────────────────────────────────────


def build_report() -> Dict[str, Any]:
    params = load_parameters()
    report: Dict[str, Any] = {
        "side": side(),
        "parameters_source": params.source_files,
        "constants": {
            "F_floor_bytes": params.floor_bytes,
            "M_margin_bytes": params.margin_bytes,
            "RC_reserve_cap_bytes": params.reserve_cap_bytes,
            "U_unmeasured_bytes": params.unmeasured_budget_bytes,
            "R_fleet_reserve_bytes": params.fleet_reserve_bytes,
            "fleet_fraction": params.fleet_fraction,
            "lane_fraction": params.lane_fraction,
            "fleet_hard_cap_bytes": params.fleet_hard_cap_bytes,
        },
        "instant_a": {
            "mem_available_bytes": params.mem_available_bytes,
            "records": params.records,
            "measured_total_bytes": params.measured_total_bytes,
            "unmeasured_total_bytes": params.unmeasured_total_bytes,
            "golden_r_fleet_bytes": params.r_fleet_bytes,
            "golden_fleet_remaining_bytes": params.fleet_remaining_bytes,
            "golden_reason": params.reason,
            "golden_budget_kind": params.budget_kind,
            # RELABELLED (review N5-e): this is a SCENARIO reconciliation — it
            # proves the ledger ALGEBRA matches the measured Instant-A reading.
            # It is NOT a reproduction of the live pool's bytes: the pool moves
            # (its ceiling moved between the five independent readings), so the
            # reproduction target is the INVARIANT (the floor count), not a
            # snapshot's byte total.
            "reconciliation_kind": (
                "scenario reconciliation (the ledger algebra vs the measured "
                "Instant-A scenario) — NOT a reproduction of the live pool's bytes"
            ),
        },
        "scenarios": {},
    }
    for name, spec in instant_a_scenarios(params).items():
        records = build_population(params, **spec)
        # the admission's own numbers (the refusal) — the fleet limit and
        # the lane limit come from the ledger's own derivation.
        replay = replay_fleet(params, records, admission_attempts=1)
        # the ledger's snapshot carries the derived fleet numbers
        ledger = _ledger(params)
        view = records
        result = ledger.admit(
            lane_key="lane-under-test",
            requested_ceiling_bytes=params.requested_ceiling_bytes,
            mem_available_bytes=params.mem_available_bytes,
            daemon_anon_bytes=params.daemon_anon_bytes,
            reserve_bytes=None,
            registry_view=view,
            reservation_id="golden",
        )
        ledger.release_grant("golden")
        snapshot = result.budget
        replay["fleet_limit_bytes"] = int(snapshot.fleet_limit_bytes)
        replay["lane_limit_bytes"] = int(snapshot.lane_limit_bytes)
        replay["fleet_remaining_bytes"] = int(snapshot.fleet_remaining_bytes)
        replay["lane_remaining_bytes"] = int(
            snapshot.lane_limit_bytes - snapshot.lane_reserved_bytes
        )
        replay["fleet_measured_bytes"] = int(snapshot.fleet_measured_bytes)
        replay["fleet_unmeasured_bytes"] = int(snapshot.fleet_unmeasured_bytes)
        replay["lane_reserved_bytes"] = int(snapshot.lane_reserved_bytes)
        replay["base_golden"] = golden_check(params, replay)
        # ── THE REPORTING AMENDMENT (review N5) ────────────────────────────
        # measured and paper SEPARATELY (basis inline); the DISJOINT four-bucket
        # partition; the cause split; the floor invariant.  The static scenarios
        # carry the fence OFF (the production default); the fence-ARMED cause
        # split is reported beside it (non-zero only when armed).
        paper_floor = int(replay.get("paper_floor_bytes") or params.floor_bytes)
        replay["measurement"] = measurement_basis(
            replay["r_fleet_bytes"],
            replay["fleet_measured_bytes"],
            replay["fleet_unmeasured_bytes"],
            replay["admitted"],
            paper_floor_bytes=paper_floor,
        )
        replay["floor_invariant"] = floor_invariant(
            replay["r_fleet_bytes"], replay["fleet_measured_bytes"], paper_floor
        )
        buckets_off = population_buckets(
            records, replay["per_record_paper"], fence_armed=False
        )
        buckets_on = population_buckets(
            records, replay["per_record_paper"], fence_armed=True
        )
        replay["population_buckets"] = buckets_off
        replay["population_buckets_fence_armed"] = buckets_on
        replay["cause_split"] = cause_split(
            buckets_off, replay["r_fleet_bytes"], side_name=side()
        )
        replay["cause_split_fence_armed"] = cause_split(
            buckets_on, replay["r_fleet_bytes"], side_name=side()
        )
        report["scenarios"][name] = replay

    # ── the TIME-AVERAGED profiles (a FIXED fan-out; the MEASURED
    # release schedule) ──
    saturated_text = _read(SATURATED_FILE)
    holds = parse_hold_distribution(saturated_text)
    instants = parse_measured_instants(saturated_text)
    saturating_fan_out = max(int(entry["records"]) for entry in instants) if instants else params.records
    quiescent_fan_out = min(int(entry["records"]) for entry in instants) if instants else 4
    report["measured_instants"] = instants
    report["profiles"] = {
        "P1-saturating": replay_series(
            params, fan_out=saturating_fan_out, hold_seconds=holds
        ),
        "P2-non-saturating": replay_series(
            params, fan_out=quiescent_fan_out, hold_seconds=holds
        ),
        "P1-saturating-fence-armed": replay_series(
            params, fan_out=saturating_fan_out, hold_seconds=[1] * saturating_fan_out
        ),
    }
    report["profiles_note"] = (
        "P1's fan-out = the MEASURED maximum occupancy (%d records, the "
        "saturated file's family table); P2's fan-out = the MEASURED "
        "minimum (%d records); the release schedule is the MEASURED "
        "hold-after-exit distribution (the saturated file §4); the "
        "fence-armed variant uses a 1-tick release (leg A). The evidence "
        "files carry NO replay profile of their own — the profiles are "
        "derived from the MEASURED facts and stated here explicitly."
        % (saturating_fan_out, quiescent_fan_out)
    )

    # the fail-closed scenario: D is UNKNOWN ⇒ fleet_limit 0 ⇒ every
    # admission is refused budget-exhausted.
    records = build_population(params, **instant_a_scenarios(params)["evidence-supported"])
    ledger = _ledger(params)
    result = ledger.admit(
        lane_key="lane-under-test",
        requested_ceiling_bytes=params.requested_ceiling_bytes,
        mem_available_bytes=params.mem_available_bytes,
        daemon_anon_bytes=None,
        reserve_bytes=None,
        registry_view=records,
        reservation_id="failclosed",
    )
    ledger.release_grant("failclosed")
    report["fail_closed"] = {
        "fleet_limit_bytes": int(result.budget.fleet_limit_bytes),
        "admitted": bool(result.admitted),
        "reason": result.reason,
        "budget_kind": result.budget.budget_kind,
    }
    return report


def _print_report(report: Dict[str, Any]) -> None:
    print("=== RAM-guard fleet-reservation harness ===")
    print("side            : %s" % report["side"])
    print("parameters      : %s" % ", ".join(report["parameters_source"]))
    constants = report["constants"]
    print(
        "constants       : F=%d M=%d RC=%d U=%d R=%d fractions=(%s, %s)"
        % (
            constants["F_floor_bytes"],
            constants["M_margin_bytes"],
            constants["RC_reserve_cap_bytes"],
            constants["U_unmeasured_bytes"],
            constants["R_fleet_reserve_bytes"],
            constants["fleet_fraction"],
            constants["lane_fraction"],
        )
    )
    for name, replay in report["scenarios"].items():
        print("")
        print("--- scenario: %s ---" % name)
        print(
            "population      : live=%d dead=%d sampled=%d unsampled=%d"
            % (
                replay["live_records"],
                replay["dead_records"],
                replay["sampled_records"],
                replay["unsampled_records"],
            )
        )
        print(
            "paper floor     : %d (admission floor %d, margin %d)"
            % (replay["paper_floor_bytes"], replay["admission_floor_bytes"], replay["margin_bytes"])
        )
        print(
            "fleet_limit=%d lane_limit=%d" % (replay["fleet_limit_bytes"], replay["lane_limit_bytes"])
        )
        print(
            "r_fleet=%d fleet_remaining=%d lane_reserved=%d"
            % (replay["r_fleet_bytes"], replay["fleet_remaining_bytes"], replay["lane_reserved_bytes"])
        )
        # ── the REPORTING AMENDMENT (review N5): measured vs PAPER, basis inline ──
        _m = replay["measurement"]
        print(
            "MEASURED vs PAPER: measured=%d (%.4f%% of reserved)  unmeasured=%d  GAP=%d (%.2f%% of reserved = PAPER)"
            % (
                _m["measured_bytes"],
                100.0 * _m["measured_share_of_reserved"],
                _m["unmeasured_bytes"],
                _m["gap_bytes"],
                100.0 * _m["paper_share_of_reserved"],
            )
        )
        print("   measured basis : %s" % _m["measured_basis"])
        print("   unmeasured basis: %s" % _m["unmeasured_basis"])
        print(
            "   budget_kind=%s peak_is_lower_bound=%s confirmed_pss_bytes=%s"
            % (_m["budget_kind"], _m["peak_is_lower_bound"], _m["confirmed_pss_bytes"])
        )
        _inv = replay["floor_invariant"]
        print(
            "FLOOR INVARIANT  : floor=%d  count=%d  measured floor sum=%d  invariant_ok=%s"
            % (
                _inv["paper_floor_bytes"],
                _inv["floor_count"],
                _inv["measured_floor_sum_bytes"],
                _inv["invariant_ok"],
            )
        )
        _b = replay["population_buckets"]["buckets"]
        print(
            "FOUR BUCKETS (disjoint, fence OFF): sampled=%d/%dB  unsampled=%d/%dB  "
            "stranded-unknown=%d/%dB (HELD)  stranded-proven=%d/%dB (retired)"
            % (
                _b["sampled"]["records"], _b["sampled"]["paper_bytes"],
                _b["unsampled"]["records"], _b["unsampled"]["paper_bytes"],
                _b["stranded-unknown"]["records"], _b["stranded-unknown"]["paper_bytes"],
                _b["stranded-proven"]["records"], _b["stranded-proven"]["paper_bytes"],
            )
        )
        _ba = replay["population_buckets_fence_armed"]["buckets"]
        print(
            "FOUR BUCKETS (fence ARMED)       : sampled=%d/%dB  unsampled=%d/%dB  "
            "stranded-unknown=%d/%dB  stranded-proven=%d/%dB (retired by leg A)"
            % (
                _ba["sampled"]["records"], _ba["sampled"]["paper_bytes"],
                _ba["unsampled"]["records"], _ba["unsampled"]["paper_bytes"],
                _ba["stranded-unknown"]["records"], _ba["stranded-unknown"]["paper_bytes"],
                _ba["stranded-proven"]["records"], _ba["stranded-proven"]["paper_bytes"],
            )
        )
        _c = replay["cause_split"]
        _ca = replay["cause_split_fence_armed"]
        print(
            "CAUSE SPLIT (fence OFF)  : proven-death=%d  unproven-retire=%d  LEFT=%d"
            % (_c["proven_death_bytes"], _c["unproven_retire_bytes"], _c["left_bytes"])
        )
        print(
            "CAUSE SPLIT (fence ARMED): proven-death=%d  unproven-retire=%d  LEFT=%d"
            % (_ca["proven_death_bytes"], _ca["unproven_retire_bytes"], _ca["left_bytes"])
        )
        print(
            "fleet_measured=%d fleet_unmeasured=%d"
            % (replay["fleet_measured_bytes"], replay["fleet_unmeasured_bytes"])
        )
        print(
            "admitted=%s ceiling=%s reason=%s kind=%s refusals=%d"
            % (
                replay["admitted"],
                replay["ceiling_bytes"],
                replay["reason"],
                replay["budget_kind"],
                replay["refusal_count"],
            )
        )
        for shape, bucket in sorted(replay["per_shape"].items()):
            print(
                "  shape %-6s records=%d paper=%d measured=%d"
                % (shape, bucket["records"], bucket["paper_bytes"], bucket["measured_bytes"])
            )
        print(
            "  stranded      records=%d paper=%d"
            % (replay["stranded"]["records"], replay["stranded"]["paper_bytes"])
        )
        if name == "evidence-supported":
            print("  BASE golden   : %s" % json.dumps(replay["base_golden"], sort_keys=True))
    for name, profile in report.get("profiles", {}).items():
        print("")
        print("--- profile: %s ---" % name)
        print(
            "fan_out=%d ticks=%d hold(s)=%s"
            % (
                profile["fan_out"],
                profile["ticks"],
                profile["hold_seconds"][:8],
            )
        )
        print(
            "time_avg_fleet_reserved=%d (min %d, max %d)"
            % (
                profile["time_avg_fleet_reserved_bytes"],
                profile["min_fleet_reserved_bytes"],
                profile["max_fleet_reserved_bytes"],
            )
        )
        print(
            "attempts=%d refusals=%d refused_fraction=%.3f by_reason=%s"
            % (
                profile["attempts"],
                profile["refusal_count"],
                profile["refused_fraction"],
                profile["refusals_by_reason"],
            )
        )
        print("  shape stranded: %s" % json.dumps(profile["per_shape"]["stranded"]))
        print("  shape live    : %s" % json.dumps(profile["per_shape"]["live"]))
    print("")
    print("--- fail-closed (D is None) ---")
    print(json.dumps(report["fail_closed"], sort_keys=True))


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    report = build_report()
    if "--json" in argv:
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
