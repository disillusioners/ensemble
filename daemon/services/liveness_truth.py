"""Pure read-side liveness truth surface (liveness-instrument-truth lane, P1-1/2/3).

# liveness-instrument-truth lane — P1-1: classifier module; NO daemon.repositories.* / daemon.services.* import (LTC-01).

The Q1(b) central-core carve-out, quoted verbatim from phase1-plan.md P1C-8
(binding on this module):

    "Library, not service: the module registers no job, starts no loop, owns no
    timer, and is never listed in `CONTINUITY_JOBS`. Its consumers are."

Every fact is an injected probe.  The module writes nothing, reads no wall
clock (``now`` is injected), opens no connection, and never raises: a probe
that raises is recorded as a fault and the candidate that requires it becomes
ineligible (Rule A).  A graph probe may corroborate positively but never
conclude a negative class (Rule B), and UNKNOWN is never collapsed (Rule C).

The neutral vocabulary lives in the stdlib-only leaf ``daemon.liveness_vocabulary``
(plan-overview §7.1a, VC-5); this module may import ``daemon.constants`` but no
repository or sibling service.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable, Iterable, Mapping, Sequence

from daemon.constants import (
    ALIVE_INSTANCE_STATUSES,
    TERMINAL_INSTANCE_STATUSES,
)
from daemon.liveness_vocabulary import (
    FLAVOR_BUS_OBLIGATION,
    FLAVOR_COMPLETED_LATEST,
    FLAVOR_FAILED_OR_CANCELLED_LATEST,
    FLAVOR_GRAPH_TASK,
    FLAVOR_LIVE_DESCENDANTS,
    FLAVOR_LIVE_TASK_FRESH_HEARTBEAT,
    FLAVOR_MISSION_COMMISSION,
    FLAVOR_NO_CARRIER_RUNNING,
    FLAVOR_REPORT_OBLIGATION,
    REASON_COMPLETED_NOT_LANDED_CHILD,
    UNKNOWN_REASON_NO_CANDIDATE,
    UNKNOWN_REASON_NO_WITNESS_ROWS,
    LivenessClass,
    LivenessVerdict,
)

# liveness-instrument-truth lane — P1-2: the frozen root-probe alias (plan-overview §7.1, Q2).
UserFacingRootProbe = Callable[[str], bool | None]

# liveness-instrument-truth lane — P1-2: canonical husk predicate NAME (P-11, visible not inferred).
NEVER_DISPATCHED_PREDICATE_NAME = "filter_never_dispatched_ids"

# liveness-instrument-truth lane — P1-2: structural chat-source mirror.
# MIRRORS daemon/tools/instance.py:3480 CHAT_SOURCE_TYPES_FOR_ROOT (itself
# frozenset(CHAT_SOURCE_TYPES) imported from SQLModelInstanceRepository at
# daemon/repositories/instance/repository.py:1355).  PIN-5 pins this mirror's
# set-equality against SQLModelInstanceRepository.CHAT_SOURCE_TYPES and
# daemon.tools.upgrade_journal.USER_ORIGIN_CHAT_SOURCE_TYPES (:5426).  The
# import budget forbids importing daemon.tools / daemon.repositories here, so
# the four-member tuple is mirrored locally on purpose.
CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR: frozenset[str] = frozenset(
    {"telegram", "slack", "discord", "whatsapp"}
)

# liveness-instrument-truth lane — P1-2: status vocabulary (plan-overview §8.3 rows 4/5).
CLAIMING_ACTIVE_STATUSES: frozenset[str] = frozenset(
    {"running", "waiting_children", "queued"}
)
PARKING_STATUSES: frozenset[str] = frozenset({"waiting_children", "queued"})
TERMINAL_TASK_STATUSES: frozenset[str] = frozenset(
    {"completed", "failed", "cancelled"}
)

# liveness-instrument-truth lane — P1-rider · C-def: the KNOWN instance-status
# vocabulary.  The canonical enum (``InstanceStatus``,
# daemon/repositories/instance/models.py) is outside this module's import budget
# (LTC-01: no daemon.repositories.* import), so the vocabulary is the canonical
# constants union — ``daemon.constants`` is the repo's documented single
# canonical home for routing-relevant status sets and its members are documented
# as mirroring the enum — plus the ``InstanceStatus.WAITING`` mirror literal,
# the same documented-mirror pattern as ``CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR``
# (whose parity is pinned by PIN-5; the vocabulary's parity against the enum is
# pinned by the rider's vocabulary pin in the classifier pin file).  A non-None
# status OUTSIDE this set is corrupt data: FAULT (UNKNOWN), never silently live
# (the masking direction) and never silently excluded (which would manufacture
# a false STATUS_CLAIM_REFUTED).
KNOWN_INSTANCE_STATUSES: frozenset[str] = (
    TERMINAL_INSTANCE_STATUSES | ALIVE_INSTANCE_STATUSES | frozenset({"waiting"})
)

# liveness-instrument-truth lane — P1-2: live-heartbeat recency window, mirroring
# the watchdog's hang_threshold_seconds default (3600s).  No config knob is added.
_LIVE_HEARTBEAT_THRESHOLD_SECONDS = 3600

# liveness-instrument-truth lane — P1-2: probe names (dotted paths in fault tokens).
_P_INSTANCE = "instance_repository.get"
_P_TREE = "instance_repository.get_tree_ids_permanent"
_P_DESC_GHOSTS = "instance_repository.filter_never_dispatched_ids(descendants)"
_P_DESC_ROW = "instance_repository.get(descendant)"  # liveness-instrument-truth lane — P1-fix · D1
_P_DESC_STATUS = "instance_repository.get(descendant).status"  # liveness-instrument-truth lane — P1-rider · C-def
_P_NEVER = "instance_repository.filter_never_dispatched_ids"
_P_DELIVERY = "task_repository.list_live_delivery_tasks_for_instance"
_P_HEARTBEAT = "task_repository.child_has_recent_live_heartbeat"
_P_GRAPH = "graph_task_probe"
_P_MISSION = "mission_obligation_reader"
_P_BUS = "bus_pending_probe"
_P_REPORT_OBLIGATION = "report_obligation_probe"
_P_FINAL_REPORT = "final_report_probe"
_P_TERMINAL = "task_repository.get_by_instance"
_P_FRESHNESS = "task_repository.freshest_witness_at"
_P_ROOT = "user_facing_root_probe"

# None is a MEANINGFUL value for these probes: a missing root stamp means
# "structural fallback decides", and no witness row means "no-witness-rows".
# liveness-instrument-truth lane — P1-fix · O1: _P_INSTANCE in _NONE_IS_MEANINGFUL
_NONE_IS_MEANINGFUL = frozenset({_P_INSTANCE, _P_ROOT, _P_FRESHNESS})


class _Ledger:
    """The probe ledger: each probe is read through ``_read`` once per scope.

    I7 makes two named direct-call exceptions on the descendant scope:
    ``filter_never_dispatched_ids(descendants)`` and one ``get(descendant)`` per
    descendant row; both record their faults under their own keys
    (``_P_DESC_GHOSTS`` / ``_P_DESC_ROW``) and their witnesses under
    ``*_descendants`` / ``descendant_*``.

    liveness-instrument-truth lane — P1-rider · D1.  The EXACT witness keys the
    I7 descendant scope writes:

    * ``live_descendant_ids`` / ``live_descendant_count`` — the live
      non-ghost descendant set and its size; ``None`` (cannot decide) when the
      arm closed on a fault, never ``0``/``[]`` masquerading as verified.
    * ``never_dispatched_predicate_descendants`` — the canonical predicate
      NAME; written ONLY when the ghosts probe read clean (a faulting probe
      must not leave a witness asserting it ran — A4/O5).
    * ``excluded_terminal`` / ``excluded_ghost`` /
      ``excluded_missing_or_unknown_status`` / ``excluded_row_absent`` — the
      per-reason exclusion counters; ``None`` (not 0) under a
      ``_P_DESC_GHOSTS`` fault because the loop never ran (a freshly-minted 0
      would assert "verified zero excluded" beside a fault token — B2 / POK
      liveness-02); real partial counters persist under a ``_P_DESC_ROW`` or
      ``_P_DESC_STATUS`` fault (the loop ran up to the offending row).
    * ``descendant_fault_probe`` — WHICH probe faulted, set AT each fault
      site (never inferred from ``descendant_fault_id`` — D2); and
      ``descendant_fault_id`` — the offending descendant id, present only for
      the per-row faults (``_P_DESC_ROW`` read fault / ``_P_DESC_STATUS``
      vocabulary fault), absent for the set-level ghosts fault.
    """

    def __init__(self) -> None:
        self.values: dict[str, Any] = {}
        self.faults: dict[str, str] = {}
        self.witnesses: dict[str, Any] = {}
        self.row_missing: bool = False


def _read(
    ledger: _Ledger,
    name: str,
    probe: Callable[..., Any] | None,
    default: Any,
    *args: Any,
) -> Any:
    """Read one probe; convert a raise (or an unreadable None) into a fault token.

    # liveness-instrument-truth lane — P1-2: Rule A — a faulted probe makes the
    # candidate ineligible, never false; the fault token is retained in order.
    """
    if probe is None:
        token = f"probe-fault:{name}"
        ledger.faults[name] = token
        return default
    try:
        value = probe(*args)
    except Exception as exc:  # noqa: BLE001 - every probe fault is data, never an escape
        token = f"probe-fault:{name}:{type(exc).__name__}"
        ledger.faults[name] = token
        return default
    if value is None and name not in _NONE_IS_MEANINGFUL:
        token = f"probe-fault:{name}:NoneValue"
        ledger.faults[name] = token
        return default
    ledger.values[name] = value
    return value


def _eligible(ledger: _Ledger, *required: str) -> bool:
    """A candidate is eligible only when its row exists and no required probe faulted."""
    return not ledger.row_missing and all(name not in ledger.faults for name in required)


def _iso(value: Any) -> str:
    """ISO string for an injected ``now`` (accepts a datetime or a preformatted str)."""
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _freshest_terminal_state(tasks: Any) -> str | None:
    # liveness-instrument-truth lane — P1-fix · R2: remove reader-side tie-break
    """The terminal witness's status from the BOUND source's ordering.

    # liveness-instrument-truth lane — P1-2 (Ruling 2): the deterministic
    # ordering lives in ``task_repository.get_by_instance`` (created_at DESC,
    # id DESC).  This reader no longer re-derives a tie-break — a second
    # ordering implementation comparing stringified timestamps is a drift
    # source.  The first terminal row in source order is the freshest.
    """
    if not tasks:
        return None
    for row in tasks:
        status = getattr(row, "status", None)
        if status in TERMINAL_TASK_STATUSES:
            return status
    return None


def _structural_user_facing_root(row: Any) -> bool:
    """The husk's structural fallback, read from the METADATA JSON column.

    # liveness-instrument-truth lane — P1-2: mirrors daemon/tools/instance.py:3483
    # structurally.  Gate-0 order (RF §9 U-1): the intent stamp decides IF
    # PRESENT; absent => _is_user_facing_root — parent_id empty AND source_type
    # in CHAT_SOURCE_TYPES_FOR_ROOT (instance.py:3480, NOT repository.py:1355's
    # CHAT_SOURCE_TYPES).  The stamp does not exist yet, so this fallback is the
    # live path.  ``source_type`` is NOT a column: it lives in ``instance_metadata``
    # and is fail-closed on a non-``str`` (instance.py:3513-3514, LTC-26).
    """
    if not row:
        return False
    parent_id = getattr(row, "parent_id", None)
    if parent_id is not None and parent_id != "":
        return False
    metadata = getattr(row, "instance_metadata", None) or {}
    source_type = metadata.get("source_type") if isinstance(metadata, dict) else None
    return isinstance(source_type, str) and source_type in CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR


def _root_probe_state(
    row: Any, root_probe: UserFacingRootProbe | None
) -> tuple[str, str | None]:
    """Tri-state root decision -> (witness string, optional fault token).

    # liveness-instrument-truth lane — P1-2: Q2 — True/False authoritative;
    # None => no stamp, structural fallback decides; RAISE => policy_exempt=False,
    # fault token recorded in reasons, CLASS unchanged (LTC-23).
    """
    if root_probe is None:
        return "none", None
    try:
        verdict = root_probe(getattr(row, "instance_id", None))
    except Exception as exc:  # noqa: BLE001 - a failed read proves no exemption
        token = f"probe-fault:{_P_ROOT}:{type(exc).__name__}"
        return f"fault:{token}", token
    if verdict is None:
        return "none", None
    return ("true" if verdict else "false"), None


def _derive_policy_exempt(
    klass: LivenessClass,
    flavor: str | None,
    row: Any,
    root_probe: UserFacingRootProbe | None,
    ledger: _Ledger,
    extra_reasons: list[str],
) -> bool:
    """D7.9 structural derivation (§8.5) — no config knob, no class-level policy."""
    if klass is not LivenessClass.STATUS_CLAIM_REFUTED or flavor != FLAVOR_COMPLETED_LATEST:
        return False
    state, fault_token = _root_probe_state(row, root_probe)
    ledger.witnesses["user_facing_root_probe"] = state
    if fault_token is not None:
        extra_reasons.append(fault_token)
        return False
    if state == "true":
        return True
    if state == "false":
        if bool(getattr(row, "parent_id", None)):  # liveness-instrument-truth lane — P1-fix · O3
            extra_reasons.append(REASON_COMPLETED_NOT_LANDED_CHILD)
        return False
    # "none" => no stamp present => the husk's Gate-0 structural fallback decides.
    if _structural_user_facing_root(row):
        return True
    if bool(getattr(row, "parent_id", None)):  # liveness-instrument-truth lane — P1-fix · O3
        extra_reasons.append(REASON_COMPLETED_NOT_LANDED_CHILD)
    return False


# liveness-instrument-truth lane — P1-2: the frozen signature (plan-overview §7.1).
def classify_instance_liveness(
    *,
    instance_id: str,
    instance_repository: Any,
    task_repository: Any,
    mission_obligation_reader: Callable[[str], bool | None] | None = None,
    graph_task_probe: Callable[[str], bool] | None = None,
    live_delivery_probe: Callable[[str], list[Any] | None] | None = None,
    report_obligation_probe: Callable[[str], bool | None] | None = None,
    final_report_probe: Callable[[str, str], bool | None] | None = None,
    bus_pending_probe: Callable[[str], int | None] | None = None,
    user_facing_root_probe: UserFacingRootProbe | None = None,
    now: datetime | None = None,
) -> LivenessVerdict:
    """Classify one instance into exactly one of the frozen seven classes.

    Deterministic and pure: every fact arrives through an injected probe, the
    first eligible-and-true candidate wins, and a faulted required input makes
    that candidate ineligible (never false).  Never raises.
    """
    ledger = _Ledger()
    if now is not None:
        ledger.witnesses["observed_at"] = _iso(now)

    # liveness-instrument-truth lane — P1-2: the probe ledger (each read once).
    row = _read(ledger, _P_INSTANCE, getattr(instance_repository, "get", None), None, instance_id)
    ledger.row_missing = row is None
    if row is not None:
        ledger.witnesses["instance_status"] = getattr(row, "status", None)

    tree_ids = _read(
        ledger, _P_TREE, getattr(instance_repository, "get_tree_ids_permanent", None),
        [], instance_id,
    )
    if _P_TREE not in ledger.faults:
        ledger.witnesses["tree_size"] = len([d for d in (tree_ids or []) if d != instance_id])  # liveness-instrument-truth lane — P1-fix · O6

    # liveness-instrument-truth lane — P1-fix · C1: classify descendants AFTER
    # enumeration, classifier-side, through the injected instance repository:
    # >=1 live non-ghost descendant.  Excludes TERMINAL_INSTANCE_STATUSES,
    # missing/unknown status, ghosts (via filter_never_dispatched_ids).  A read
    # fault on ANY descendant fails this arm CLOSED (Rule A).  Distinct fault
    # keys for the two sub-probes (D1); derivation witnesses preserved (D2);
    # absent rows counted distinctly, not faulted (D3).
    _live_descendants: list[str] = []
    _excluded_terminal = 0
    _excluded_ghost = 0
    _excluded_missing_or_unknown = 0
    _excluded_row_absent = 0
    _descendant_fault_id: str | None = None
    _descendant_fault_probe: str | None = None  # liveness-instrument-truth lane — P1-rider · D2: set AT each fault site, never inferred
    _desc_faulted = False
    if _P_TREE not in ledger.faults:
        _descendants_all = [d for d in (tree_ids or []) if d != instance_id]
        _ghosts: set[str] = set()
        if _descendants_all:
            _ghosts: set[str] = set()
            try:
                _raw_ghosts = instance_repository.filter_never_dispatched_ids(list(_descendants_all))
            except Exception as _exc:  # noqa: BLE001 - Rule A: fault closes the arm
                ledger.faults[_P_DESC_GHOSTS] = f"probe-fault:{_P_DESC_GHOSTS}:{type(_exc).__name__}"
                _desc_faulted = True
                _descendant_fault_probe = _P_DESC_GHOSTS  # P1-rider · D2
                _descendant_fault_id = None
            else:
                # liveness-instrument-truth lane — P1-rider · B1: a None return is a
                # repository contract breach — cannot-decide, NEVER "verified no
                # ghosts".  The pre-rider ``or []`` coerced None into verified-absent
                # with NO fault: a never-dispatched child with a non-terminal status
                # then counted LIVE => false WAITING_LEGITIMATE (the C1 masking
                # direction).  Fail-closed UNCONDITIONALLY, mirroring _read's
                # NoneValue policy — correct whether or not the repository can
                # return None today.  (In the except arm above, not here, so a
                # raise keeps its own exception-class token.)
                if _raw_ghosts is None:
                    ledger.faults[_P_DESC_GHOSTS] = f"probe-fault:{_P_DESC_GHOSTS}:NoneValue"
                    _desc_faulted = True
                    _descendant_fault_probe = _P_DESC_GHOSTS  # P1-rider · D2
                    _descendant_fault_id = None
                else:
                    _ghosts = set(_raw_ghosts)
        if not _desc_faulted:
            if _P_DESC_GHOSTS not in ledger.faults:
                ledger.witnesses["never_dispatched_predicate_descendants"] = NEVER_DISPATCHED_PREDICATE_NAME
            for _d in _descendants_all:
                try:
                    _drow = instance_repository.get(_d)
                except Exception as _exc:  # noqa: BLE001 - Rule A: fault closes the arm
                    ledger.faults[_P_DESC_ROW] = f"probe-fault:{_P_DESC_ROW}:{type(_exc).__name__}"
                    _desc_faulted = True
                    _descendant_fault_probe = _P_DESC_ROW  # P1-rider · D2
                    _descendant_fault_id = _d
                    _live_descendants = []
                    break
                _dstatus = getattr(_drow, "status", None) if _drow is not None else None
                if _drow is None:
                    _excluded_row_absent += 1
                    continue
                if _dstatus is None:
                    _excluded_missing_or_unknown += 1
                    continue
                # liveness-instrument-truth lane — P1-rider · C-def: a non-None
                # status OUTSIDE the known instance-status vocabulary is corrupt
                # data — a FAULT (arm closed, UNKNOWN), never silently live (the
                # masking direction) and never silently excluded (which would
                # manufacture a false STATUS_CLAIM_REFUTED).  Cannot-decide is
                # the only honest answer; the vocabulary ruling lives on
                # ``KNOWN_INSTANCE_STATUSES``.
                if _dstatus not in KNOWN_INSTANCE_STATUSES:
                    ledger.faults[_P_DESC_STATUS] = (
                        f"probe-fault:{_P_DESC_STATUS}:UnknownStatus:{_dstatus}:{_d}"
                    )
                    _desc_faulted = True
                    _descendant_fault_probe = _P_DESC_STATUS  # P1-rider · D2
                    _descendant_fault_id = _d
                    _live_descendants = []
                    break
                # liveness-instrument-truth lane — P1-rider LEADER RULING:
                # ``paused`` counts LIVE — a paused child is genuinely unfinished
                # work the parent waits on; it is resumable, not terminal (it is
                # in ALIVE_INSTANCE_STATUSES, not TERMINAL_INSTANCE_STATUSES),
                # so it falls through to the live set below.
                if _dstatus in TERMINAL_INSTANCE_STATUSES:
                    _excluded_terminal += 1
                    continue
                if _d in _ghosts:
                    _excluded_ghost += 1
                    continue
                _live_descendants.append(_d)
        if not _desc_faulted:
            ledger.witnesses["live_descendant_ids"] = list(_live_descendants)
            ledger.witnesses["live_descendant_count"] = len(_live_descendants)
            ledger.witnesses["excluded_terminal"] = _excluded_terminal
            ledger.witnesses["excluded_ghost"] = _excluded_ghost
            ledger.witnesses["excluded_missing_or_unknown_status"] = _excluded_missing_or_unknown
            ledger.witnesses["excluded_row_absent"] = _excluded_row_absent
        else:
            ledger.witnesses["live_descendant_ids"] = None
            ledger.witnesses["live_descendant_count"] = None
            ledger.witnesses["descendant_fault_probe"] = _descendant_fault_probe  # P1-rider · D2: the site-determined probe
            # liveness-instrument-truth lane — P1-rider · B2: under a
            # _P_DESC_GHOSTS fault the loop never ran, so the freshly-initialised
            # 0s must NOT be written — that asserts "verified zero ghosts
            # excluded" beside a fault token (the POK liveness-02 0-vs-None
            # anti-pattern).  Under _P_DESC_ROW / _P_DESC_STATUS the loop ran
            # partially, so the real partial counters persist.
            if _descendant_fault_probe == _P_DESC_GHOSTS:
                ledger.witnesses["excluded_terminal"] = None
                ledger.witnesses["excluded_ghost"] = None
                ledger.witnesses["excluded_missing_or_unknown_status"] = None
                ledger.witnesses["excluded_row_absent"] = None
            else:
                ledger.witnesses["excluded_terminal"] = _excluded_terminal
                ledger.witnesses["excluded_ghost"] = _excluded_ghost
                ledger.witnesses["excluded_missing_or_unknown_status"] = _excluded_missing_or_unknown
                ledger.witnesses["excluded_row_absent"] = _excluded_row_absent
            if _descendant_fault_id is not None:
                ledger.witnesses["descendant_fault_id"] = _descendant_fault_id
    live_descendants = _live_descendants

    never_ids = _read(
        ledger, _P_NEVER, getattr(instance_repository, "filter_never_dispatched_ids", None),
        set(), [instance_id],
    )
    if _P_NEVER not in ledger.faults:
        ledger.witnesses["never_dispatched_predicate"] = NEVER_DISPATCHED_PREDICATE_NAME  # liveness-instrument-truth lane — P1-fix · O5

    delivery_probe = (
        live_delivery_probe
        if live_delivery_probe is not None
        else getattr(task_repository, "list_live_delivery_tasks_for_instance", None)
    )
    live = _read(ledger, _P_DELIVERY, delivery_probe, None, instance_id)
    if _P_DELIVERY not in ledger.faults:
        ledger.witnesses["live_delivery_count"] = len(live or [])

    heartbeat = _read(
        ledger, _P_HEARTBEAT, getattr(task_repository, "child_has_recent_live_heartbeat", None),
        None, instance_id, _LIVE_HEARTBEAT_THRESHOLD_SECONDS,
    )
    if _P_HEARTBEAT not in ledger.faults:
        ledger.witnesses["live_heartbeat"] = bool(heartbeat)

    graph = _read(ledger, _P_GRAPH, graph_task_probe, None, instance_id)
    if _P_GRAPH not in ledger.faults:
        ledger.witnesses["graph_task"] = bool(graph)

    mission = _read(ledger, _P_MISSION, mission_obligation_reader, None, instance_id)
    if _P_MISSION not in ledger.faults:
        ledger.witnesses["mission_obligation"] = mission

    bus = _read(ledger, _P_BUS, bus_pending_probe, None, instance_id)
    report_obligation = _read(
        ledger, _P_REPORT_OBLIGATION, report_obligation_probe, None, instance_id
    )

    # I9 is PAIR-scoped: (parent_id, instance_id).  A root has no pair, so I9 is
    # ineligible there — precedence 6 is unreachable for a root, while
    # precedence 5 (which does NOT require I9) stays reachable (LTC-18/TWP-17).
    parent_id = getattr(row, "parent_id", None) if row is not None else None
    final_report = None  # liveness-instrument-truth lane — P1-fix · C2: root no-parent-pair
    if parent_id:
        final_report = _read(
            ledger, _P_FINAL_REPORT, final_report_probe, None, parent_id, instance_id
        )
        if _P_FINAL_REPORT not in ledger.faults:
            ledger.witnesses["final_report_present"] = bool(final_report)

    tasks = _read(
        ledger, _P_TERMINAL, getattr(task_repository, "get_by_instance", None), None, instance_id
    )
    terminal_state = _freshest_terminal_state(tasks) if _P_TERMINAL not in ledger.faults else None

    freshest = _read(
        ledger, _P_FRESHNESS, getattr(task_repository, "freshest_witness_at", None),
        None, instance_id,
    )
    if _P_FRESHNESS not in ledger.faults and freshest is not None:
        ledger.witnesses["freshest_witness_at"] = _iso(freshest)

    # liveness-instrument-truth lane — P1-2: I10 folds I5; a fault in ANY
    # disjunct makes I10 UNKNOWN (never False) and precedence 6 ineligible.
    i10_required = (_P_MISSION, _P_BUS, _P_REPORT_OBLIGATION)
    i10_true = _eligible(ledger, *i10_required) and (
        mission is True
        or (isinstance(bus, int) and bus > 0)
        or report_obligation is True
    )

    status = getattr(row, "status", None) if row is not None else None
    klass = LivenessClass.UNKNOWN
    flavor: str | None = None
    policy_exempt = False
    extra_reasons: list[str] = []

    # liveness-instrument-truth lane — P1-2: precedence 1 — PAUSED (I1).
    if _eligible(ledger, _P_INSTANCE) and status == "paused":
        klass = LivenessClass.PAUSED

    # liveness-instrument-truth lane — P1-2: precedence 2 — NEVER_DISPATCHED (I1 + I6).
    elif _eligible(ledger, _P_INSTANCE, _P_NEVER) and instance_id in (never_ids or set()):
        klass = LivenessClass.NEVER_DISPATCHED

    # liveness-instrument-truth lane — P1-2: precedence 3 — ALIVE_EXECUTING (I1/I2/I3/I8).
    elif _eligible(ledger, _P_INSTANCE, _P_DELIVERY, _P_HEARTBEAT, _P_GRAPH) and (
        graph is True or (len(live or []) >= 1 and heartbeat is True)
    ):
        klass = LivenessClass.ALIVE_EXECUTING
        flavor = FLAVOR_GRAPH_TASK if graph is True else FLAVOR_LIVE_TASK_FRESH_HEARTBEAT

    # liveness-instrument-truth lane — P1-2: precedence 4 — WAITING_LEGITIMATE.
    elif _eligible(ledger, _P_INSTANCE, _P_MISSION, _P_TREE, _P_DESC_GHOSTS, _P_DESC_ROW, *i10_required) and status in PARKING_STATUSES:  # liveness-instrument-truth lane — P1-fix · C1
        if live_descendants or mission is True or i10_true:
            klass = LivenessClass.WAITING_LEGITIMATE
            if live_descendants:
                flavor = FLAVOR_LIVE_DESCENDANTS
            elif mission is True:
                flavor = FLAVOR_MISSION_COMMISSION
            elif isinstance(bus, int) and bus > 0:
                flavor = FLAVOR_BUS_OBLIGATION
            else:
                flavor = FLAVOR_REPORT_OBLIGATION

    # liveness-instrument-truth lane — P1-2: precedence 5 — STATUS_CLAIM_REFUTED.
    # Required inputs are I1, I2, I4(b) ONLY — NOT I9, NOT I8 (B4, unified set).
    elif _eligible(ledger, _P_INSTANCE, _P_DELIVERY, _P_TERMINAL) and (
        status in CLAIMING_ACTIVE_STATUSES
        and len(live or []) == 0
        and terminal_state is not None
    ):
        klass = LivenessClass.STATUS_CLAIM_REFUTED
        flavor = (
            FLAVOR_COMPLETED_LATEST
            if terminal_state == "completed"
            else FLAVOR_FAILED_OR_CANCELLED_LATEST
        )
        policy_exempt = _derive_policy_exempt(
            klass, flavor, row, user_facing_root_probe, ledger, extra_reasons
        )

    # liveness-instrument-truth lane — P1-2: precedence 6 — DELIVERY_CARRIER_ABSENT.
    # I8 False is required here (Rule B: it never concludes alone); I9 is the
    # pair-scoped final-report PRESENCE probe; I10 folds I5 but a fault in ANY
    # arm makes it UNKNOWN => ineligible.  report_obligation_probe is NEVER I9.
    elif _eligible(
        ledger, _P_INSTANCE, _P_DELIVERY, _P_GRAPH, _P_FINAL_REPORT, *i10_required
    ) and (
        status == "running"
        and graph is False
        and len(live or []) == 0
        and bool(parent_id)  # liveness-instrument-truth lane — P1-fix · C2
        and final_report is False
        and i10_true
    ):
        klass = LivenessClass.DELIVERY_CARRIER_ABSENT
        flavor = FLAVOR_NO_CARRIER_RUNNING

    # liveness-instrument-truth lane — P1-2: Rule C — UNKNOWN is never collapsed.
    reasons = list(ledger.faults.values()) + extra_reasons
    unknown_reason: str | None = None
    if klass is LivenessClass.UNKNOWN:
        # liveness-instrument-truth lane — P1-rider · B3: the reason-pick order
        # is faults -> row missing -> freshest-None -> default.  A missing
        # instance row with an honest freshness probe returning None (the
        # production path for a nonexistent id) must report
        # no-candidate-matched — pre-rider the freshest-None branch shadowed
        # the missing-row case because the freshness read of a missing row
        # honestly returns None (no fault).  Real probe faults stay first so
        # they are never hidden behind the structural tokens.
        if ledger.faults:
            unknown_reason = next(iter(ledger.faults.values()))
        elif ledger.row_missing:
            unknown_reason = UNKNOWN_REASON_NO_CANDIDATE
        elif _P_FRESHNESS not in ledger.faults and freshest is None:
            unknown_reason = UNKNOWN_REASON_NO_WITNESS_ROWS
        else:
            unknown_reason = UNKNOWN_REASON_NO_CANDIDATE
        if not reasons:
            reasons.append(unknown_reason)
        policy_exempt = False
        flavor = None

    return LivenessVerdict(
        instance_id=instance_id,
        klass=klass,
        flavor=flavor,
        policy_exempt=policy_exempt,
        reasons=reasons,
        witnesses=ledger.witnesses,
        unknown_reason=unknown_reason,
    )


# liveness-instrument-truth lane — P1-3: the fleet read surface.
def classify_fleet_liveness(
    *, instance_ids: Sequence[str], **probes: Any
) -> list[LivenessVerdict]:
    """One verdict per requested id, IN THE REQUESTED ORDER.

    An id that cannot even be read (no instance row) yields an UNKNOWN verdict
    whose unknown_reason is decided by the B3 pick order — first recorded probe
    fault, else row missing (=> "no-candidate-matched"), else no witness rows
    (=> "no-witness-rows"), else "no-candidate-matched" — it is NEVER dropped.
    """
    return [
        classify_instance_liveness(instance_id=instance_id, **probes)
        for instance_id in instance_ids
    ]


# liveness-instrument-truth lane — P1-3: the non-terminal fleet reader.
def read_non_terminal_instance_ids(
    *, instance_repository: Any, statuses: Iterable[str] | None = None
) -> list[str]:
    """The non-terminal fleet, using the CANONICAL terminal set — no private copy.

    Enumeration is delegated to the repository scan; the terminal classification
    is re-applied here with ``daemon.constants.TERMINAL_INSTANCE_STATUSES`` so a
    private zombie-scan literal can never redefine "terminal" for this surface.
    """
    excluded = TERMINAL_INSTANCE_STATUSES if statuses is None else frozenset(statuses)
    ids = list(instance_repository.find_non_terminal_instance_ids())
    if not ids:
        return []
    observed = instance_repository.get_statuses(ids)
    return [iid for iid in ids if observed.get(iid) not in excluded]


class LivenessDriftSink:
    """Adapt a turn-mirror drift record into a ``LivenessVerdict``.

    # liveness-instrument-truth lane — P1-1: injected-only; no daemon.repositories.*
    # import.  The reconciler never imports this module — the caller that owns
    # the sink wires it.  Read-side only: no status write, no reconciliation, no
    # new service, no loop/timer (Q1(b) carve-out quoted in the module docstring).
    """

    def __init__(
        self,
        *,
        on_verdict: Callable[[LivenessVerdict], None] | None = None,
        task_repository: Any | None = None,
        instance_repository: Any | None = None,
        logger: Any | None = None,
    ) -> None:
        self._on_verdict = on_verdict
        self._task_repository = task_repository
        self._instance_repository = instance_repository
        self._logger = logger
        self._root_failure_emitted: set[tuple[str, str]] = set()

    def _latest_terminal_state(self, instance_id: str) -> str | None:
        """The BOUND-source terminal witness (get_by_instance, created_at DESC, id DESC)."""
        repo = self._task_repository
        if repo is None:
            return None
        try:
            tasks = repo.get_by_instance(instance_id)
        except Exception:  # noqa: BLE001 - an unreadable witness proves nothing
            return None
        return _freshest_terminal_state(tasks)

    def _parent_id(self, drift: Mapping[str, Any]) -> tuple[bool, str | None]:
        """Root evidence -> (proven, parent_id).

        # liveness-instrument-truth lane — P1-1: the first element is `proven`:
        # True => the parent_id value IS evidence (None means EMPTY => a proven
        # ROOT); False => cannot-decide (the read faulted, or no instance repo
        # was injected) => root-ness is NOT proven, so NO observation may fire.
        # A drift record carrying `parent_id` is caller-supplied evidence and
        # counts as proven.
        """
        if "parent_id" in drift:
            return True, drift.get("parent_id")
        if self._instance_repository is None:
            return False, None  # no evidence source => root-ness unproven
        try:
            row = self._instance_repository.get(drift["instance_id"])
        except Exception:  # noqa: BLE001 - no root proof => no observation
            return False, None
        if row is None:  # liveness-instrument-truth lane — P1-fix · C3
            return False, None
        return True, getattr(row, "parent_id", None)

    def _observe_root_failure(self, instance_id: str, drift: dict[str, Any]) -> None:
        """TWP-17: ONE rate-limited, text-free WARNING + a counter in the drift record.

        # liveness-instrument-truth lane — P1-1: read-side observation only —
        # no status write, no reconciliation, no new service.  Rate limit is per
        # (instance_id, kind).
        """
        kind = "root_failure_unlanded"
        key = (instance_id, kind)
        drift[kind] = int(drift.get(kind, 0)) + 1
        if key in self._root_failure_emitted:
            return
        self._root_failure_emitted.add(key)
        if self._logger is not None:
            self._logger.warning("%s %s", kind, str(instance_id)[:8])

    def __call__(self, drift: Mapping[str, Any]) -> LivenessVerdict:
        """Map ``{"instance_id","status","work_id","detected_at"}`` onto a verdict."""
        instance_id = str(drift["instance_id"])
        status = drift.get("status")
        record = dict(drift)  # work on a private copy; write derived keys back to the caller's record

        terminal_state = self._latest_terminal_state(instance_id)
        record["latest_terminal_state"] = terminal_state
        drift["latest_terminal_state"] = terminal_state

        # liveness-instrument-truth lane — P1-1: root-ness must be PROVEN before
        # an observation fires; an unreadable parent_id is UNKNOWN, never a root.
        root_proven, parent_id = self._parent_id(record)
        if root_proven and parent_id is not None:
            record["parent_id"] = parent_id
            drift["parent_id"] = parent_id

        reason = f"turn-mirror drift: instance {instance_id} is {status} without an in-flight task"
        klass = LivenessClass.UNKNOWN
        flavor: str | None = None
        unknown_reason: str | None = UNKNOWN_REASON_NO_CANDIDATE

        if status == "running" and terminal_state is not None:
            klass = LivenessClass.STATUS_CLAIM_REFUTED
            unknown_reason = None
            flavor = (
                FLAVOR_COMPLETED_LATEST
                if terminal_state == "completed"
                else FLAVOR_FAILED_OR_CANCELLED_LATEST
            )

        verdict = LivenessVerdict(
            instance_id=instance_id,
            klass=klass,
            flavor=flavor,
            policy_exempt=False,  # the sink has no root/source_type evidence
            reasons=[reason],
            witnesses={
                "drift_status": status,
                "latest_terminal_state": terminal_state,
                "work_id": drift.get("work_id"),
            },
            unknown_reason=unknown_reason,
        )

        if (
            klass is LivenessClass.STATUS_CLAIM_REFUTED
            and flavor == FLAVOR_FAILED_OR_CANCELLED_LATEST
            and root_proven
            and not parent_id
        ):
            self._observe_root_failure(instance_id, drift)

        if self._on_verdict is not None:
            self._on_verdict(verdict)
        return verdict


__all__ = [
    "UserFacingRootProbe",
    "NEVER_DISPATCHED_PREDICATE_NAME",
    "CHAT_SOURCE_TYPES_FOR_ROOT_MIRROR",
    "CLAIMING_ACTIVE_STATUSES",
    "PARKING_STATUSES",
    "TERMINAL_TASK_STATUSES",
    "classify_instance_liveness",
    "classify_fleet_liveness",
    "read_non_terminal_instance_ids",
    "LivenessDriftSink",
]
