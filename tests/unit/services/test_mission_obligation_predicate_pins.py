"""Mission-obligation predicate pins (MOP-01…MOP-10) — Phase 1, task P1-9c.

The ONE shared mission-obligation primitive lives in
``daemon/services/mission_record_reads.py`` (``MissionObligation`` +
``read_mission_obligation`` + ``anchor_has_unsettled_commission``). This
file pins its contract with TEN named pins, each with the THREE-LEG
evidence discipline (plan-overview §10):

* **head-GREEN** — GREEN at the lane head;
* **base-RED** — the HEAD test file copied onto base ``3b71dd0c3`` in a
  REAL git worktree, run with ``PYTHONPATH=<base>`` ⇒ RED (the symbol does
  not exist at base, so every behavioural pin is a PER-TEST RED, not a
  collection-time crash);
* **mutation** — in a throwaway copy AT HEAD, mutate ONLY the
  discriminating behaviour ⇒ the pin goes RED (a mutation that does NOT
  flip the pin is a FAIL — the pin would be vacuous).

Import provenance (AUTHORITATIVE — plan-overview §10, the base-leg step):
this file asserts, AT COLLECTION TIME and BEFORE importing anything from
``daemon.services.*``, that the ``daemon`` package itself resolves under
the repo root derived from THIS FILE'S OWN path, and it prints the
resolved ``__file__`` of every module under test. A base-RED receipt
without that line is INVALID.

Determinism (binding): the fixtures are hermetic in-memory SQLite
(``StaticPool``), the rows are BACKDATED (never a wall-clock read, never a
sleep), the mode ladder is controlled by patching the name the module
actually calls, and NO test touches the network, the live DB or the real
clock.

LANE MARKER: the daemon-side hunks of this lane carry
``# liveness-instrument-truth lane — P1-8: ...`` (this file is P1-9c).
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, Session

# ── COLLECTION-TIME IMPORT PROVENANCE (base-leg rule — see the module
#    docstring). The ``daemon`` PACKAGE is resolved and asserted BEFORE
#    any ``daemon.services.*`` import, so a wrong-tree import fails
#    collection instead of faking a base leg.
_REPO_ROOT = Path(__file__).resolve().parents[3]

import daemon as _daemon  # noqa: E402

assert Path(_daemon.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: daemon={_daemon.__file__} is not under {_REPO_ROOT}"
)

import daemon.services.child_reports as _cr  # noqa: E402

assert Path(_cr.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_cr.__file__} is not under {_REPO_ROOT}"
)

# The module under test EXISTS at base (only its NEW symbols do not) — the
# module import at module scope is fine; the NEW symbols are accessed
# LAZILY inside each test so the base leg is a per-test behavioural RED.
import daemon.services.mission_record_reads as _mrr  # noqa: E402

assert Path(_mrr.__file__).resolve().is_relative_to(_REPO_ROOT), (
    f"wrong-tree import: {_mrr.__file__} is not under {_REPO_ROOT}"
)

print(
    f"IMPORT_PROVENANCE child_reports={_cr.__file__} repo_root={_REPO_ROOT}"
)
print(
    f"IMPORT_PROVENANCE mission_record_reads={_mrr.__file__} repo_root={_REPO_ROOT}"
)
print(f"IMPORT_PROVENANCE daemon_package={_daemon.__file__} repo_root={_REPO_ROOT}")

from daemon.repositories.mission_record.models import (  # noqa: E402
    CommissionState,
    MissionCommission,
    MissionRecord,
    MissionStatus,
)
from daemon.repositories.mission_record.repository import (  # noqa: E402
    MissionRecordRepository,
)
from daemon.services.mission_record_reads import MISSION_READ_UNKNOWN  # noqa: E402

# ── Fixtures ───────────────────────────────────────────────────────────────

ANCHOR = "aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa"
WORKER = "bbbbbbbb-2222-4222-8222-bbbbbbbbbbbb"
COMMISSIONER = "cccccccc-3333-4333-8333-cccccccccccc"

#: Backdated stamps — the rows never depend on the wall clock.
EPOCH_A = "2026-01-01T00:00:00Z"
EPOCH_B = "2026-01-02T00:00:00Z"
COMMISSION_A = "2026-01-01T00:05:00Z"
COMMISSION_B = "2026-01-02T00:05:00Z"


@pytest.fixture
def engine():
    """A hermetic in-memory SQLite engine carrying ONLY the two
    mission-record tables (``SQLModel.metadata.create_all`` scoped to the
    mission tables)."""
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(
        eng,
        tables=[MissionRecord.__table__, MissionCommission.__table__],
    )
    yield eng
    eng.dispose()


def _force_enforce(monkeypatch) -> None:
    """Arm the mode ladder for the module under test.

    The ladder's owner is ``mission_record_service``; this module IMPORTS
    the helper, so the name the module actually CALLS is the module global
    ``mission_record_reads.mission_records_enforce_enabled`` — that is the
    seam patched here (the ladder itself is never re-implemented).
    """
    monkeypatch.setattr(_mrr, "mission_records_enforce_enabled", lambda: True)


def _seed_epoch(
    engine,
    *,
    mission_id: str,
    status: str = MissionStatus.OPEN.value,
    epoch_seq: int = 1,
    created_at: str = EPOCH_A,
) -> None:
    with Session(engine) as session:
        session.add(
            MissionRecord(
                mission_id=mission_id,
                anchor_instance_id=ANCHOR,
                epoch_seq=epoch_seq,
                founding_source="user_api",
                status=status,
                created_at=created_at,
            )
        )
        session.commit()


def _seed_commission(
    engine,
    *,
    mission_id: str,
    advisory: bool = False,
    state: str = CommissionState.OUTSTANDING.value,
    created_at: str = COMMISSION_A,
) -> None:
    with Session(engine) as session:
        session.add(
            MissionCommission(
                mission_id=mission_id,
                commissioner_instance_id=COMMISSIONER,
                worker_instance_id=WORKER,
                lane="send_message",
                state=state,
                advisory_backfill=advisory,
                created_at=created_at,
            )
        )
        session.commit()


def _row_count(engine, sql: str, **params) -> int:
    with engine.connect() as conn:
        return int(conn.execute(text(sql), params).scalar_one())


def _definition_sites(tree_root: Path, symbol_name: str) -> list[str]:
    """Every ``daemon/`` source file that DEFINES ``symbol_name``.

    AST-level (not a grep): a definition is a ``def``/``async def`` whose
    name matches — so a mere *call* of the symbol never counts.
    """
    hits: list[str] = []
    for path in sorted((tree_root / "daemon").rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):  # pragma: no cover — defensive
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == symbol_name
            ):
                hits.append(str(path.relative_to(tree_root)))
                break
    return hits


def _reader():
    """Resolve the NEW reader symbol LAZILY.

    At base (``3b71dd0c3``) the symbol does not exist ⇒ the
    ``AttributeError`` IS the base-RED (a per-test behavioural RED, never a
    collection-time crash).
    """
    return _mrr.read_mission_obligation


def _predicate():
    """Resolve the NEW predicate symbol LAZILY (see :func:`_reader`)."""
    return _mrr.anchor_has_unsettled_commission


# ── MOP-01 — exactly ONE definition of the obligation fact ────────────────


def test_mop_01_exactly_one_definition_of_the_obligation_fact():
    """MOP-01 — exactly ONE definition of the obligation fact.

    A source-level count over the repo: the obligation READER and the
    boolean PREDICATE are each defined exactly once in ``daemon/``. A second
    reader (a fork) makes the count 2 ⇒ RED.
    """
    readers = _definition_sites(_REPO_ROOT, "read_mission_obligation")
    predicates = _definition_sites(_REPO_ROOT, "anchor_has_unsettled_commission")
    print(f"MOP01 readers={readers} predicates={predicates}")
    assert len(readers) == 1, (
        f"the obligation fact must have exactly ONE reader definition; found {readers}"
    )
    assert len(predicates) == 1, (
        f"the obligation fact must have exactly ONE predicate definition; "
        f"found {predicates}"
    )


# ── MOP-02 — the ladder INACTIVE yields a REAL False ──────────────────────


def test_mop_02_inactive_ladder_yields_a_real_false_not_unknown(
    engine, monkeypatch
):
    """MOP-02 — the ladder being INACTIVE yields a REAL ``False``.

    The feature is OFF, not UNKNOWN: ``unsettled is False`` (never
    ``None``), ``source == "inactive"``, ``count == 0`` — and the predicate
    returns ``False`` (not ``None``).
    """
    monkeypatch.setattr(_mrr, "mission_records_enforce_enabled", lambda: False)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.unsettled is False, (
        f"inactive must be a REAL False, got {obligation.unsettled!r}"
    )
    assert obligation.source == "inactive"
    assert obligation.count == 0
    assert _predicate()(engine, ANCHOR) is False


# ── MOP-03 — a non-advisory outstanding commission COUNTS ──────────────────


def test_mop_03_non_advisory_outstanding_commission_counts(engine, monkeypatch):
    """MOP-03 — an outstanding NON-advisory commission ⇒ ``unsettled is True``
    and ``count > 0``."""
    _seed_epoch(engine, mission_id="mop03-mission")
    _seed_commission(engine, mission_id="mop03-mission", advisory=False)
    _force_enforce(monkeypatch)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.count == 1
    assert obligation.count > 0
    assert obligation.unsettled is True
    assert obligation.source == "enforce"
    assert _predicate()(engine, ANCHOR) is True


# ── MOP-04 — an ADVISORY commission does NOT count ─────────────────────────


def test_mop_04_advisory_outstanding_commission_does_not_count(
    engine, monkeypatch
):
    """MOP-04 — an outstanding ADVISORY commission does NOT count.

    The advisory exclusion is INHERITED from
    ``count_outstanding_commissions_for_anchor`` (default
    ``include_advisory=False``) — not re-implemented here.
    """
    _seed_epoch(engine, mission_id="mop04-mission")
    _seed_commission(engine, mission_id="mop04-mission", advisory=True)
    # NON-VACUITY: the advisory row really is there.
    assert (
        _row_count(
            engine,
            "SELECT COUNT(*) FROM mission_commissions "
            "WHERE mission_id=:m AND advisory_backfill = 1",
            m="mop04-mission",
        )
        == 1
    )
    _force_enforce(monkeypatch)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.count == 0, (
        f"an advisory commission must not count; got {obligation.count}"
    )
    assert obligation.unsettled is False
    assert _predicate()(engine, ANCHOR) is False


# ── MOP-05 — a SUPERSEDED-epoch commission STILL counts ────────────────────


def test_mop_05_superseded_epoch_commission_still_counts(engine, monkeypatch):
    """MOP-05 — a commission on a SUPERSEDED epoch still counts.

    The CROSS-EPOCH hold is INHERITED (the count spans the anchor's OPEN
    **and** SUPERSEDED epochs) — not re-implemented here.
    """
    _seed_epoch(
        engine,
        mission_id="mop05-old",
        status=MissionStatus.SUPERSEDED.value,
        epoch_seq=1,
        created_at=EPOCH_A,
    )
    _seed_epoch(
        engine,
        mission_id="mop05-new",
        status=MissionStatus.OPEN.value,
        epoch_seq=2,
        created_at=EPOCH_B,
    )
    _seed_commission(
        engine, mission_id="mop05-old", advisory=False, created_at=COMMISSION_A
    )
    # NON-VACUITY: the holding epoch really is superseded.
    assert (
        _row_count(
            engine,
            "SELECT COUNT(*) FROM mission_records "
            "WHERE mission_id=:m AND status = 'superseded'",
            m="mop05-old",
        )
        == 1
    )
    _force_enforce(monkeypatch)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.count == 1, (
        f"a superseded-epoch commission must still hold; got {obligation.count}"
    )
    assert obligation.unsettled is True
    assert _predicate()(engine, ANCHOR) is True


# ── MOP-06 — a read FAULT ⇒ UNKNOWN (never 0) ─────────────────────────────


def test_mop_06_read_fault_is_unknown_never_zero(engine, monkeypatch):
    """MOP-06 — a read FAULT ⇒ ``count == MISSION_READ_UNKNOWN`` (-1) and
    ``unsettled is None`` — NEVER a ``0`` (a failed read must not masquerade
    as a quiet mission)."""
    _seed_epoch(engine, mission_id="mop06-mission")
    _seed_commission(engine, mission_id="mop06-mission", advisory=False)
    _force_enforce(monkeypatch)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("mission-record read fault (simulated)")

    monkeypatch.setattr(
        MissionRecordRepository,
        "count_outstanding_commissions_for_anchor",
        _boom,
    )
    obligation = _reader()(engine, ANCHOR)
    assert obligation.count == MISSION_READ_UNKNOWN
    assert obligation.count == -1
    assert obligation.unsettled is None, (
        f"a faulted read must be UNKNOWN (None), got {obligation.unsettled!r}"
    )
    assert obligation.source == "enforce"


# ── MOP-07 — the predicate returns the ``unsettled`` field VERBATIM ────────


def test_mop_07_predicate_returns_unsettled_verbatim(engine, monkeypatch):
    """MOP-07 — ``anchor_has_unsettled_commission`` returns the
    ``unsettled`` field VERBATIM: ``True`` / ``False`` / ``None``.

    On the fault path that is ``None`` — NEVER ``False`` (the predicate must
    not coerce UNKNOWN into "settled").
    """
    _force_enforce(monkeypatch)

    # (a) outstanding ⇒ True
    _seed_epoch(engine, mission_id="mop07-out")
    _seed_commission(engine, mission_id="mop07-out", advisory=False)
    assert _predicate()(engine, ANCHOR) is True

    # (b) quiet ⇒ False
    quiet_anchor = "dddddddd-4444-4444-8444-dddddddddddd"
    _seed_quiet_epoch(engine, quiet_anchor)
    assert _predicate()(engine, quiet_anchor) is False

    # (c) faulted ⇒ None (never False)
    def _boom(*_args, **_kwargs):
        raise RuntimeError("mission-record read fault (simulated)")

    monkeypatch.setattr(
        MissionRecordRepository,
        "count_outstanding_commissions_for_anchor",
        _boom,
    )
    assert _predicate()(engine, quiet_anchor) is None


def _seed_quiet_epoch(engine, anchor: str) -> None:
    """An anchor with an epoch and NO commission rows (the settled case)."""
    with Session(engine) as session:
        session.add(
            MissionRecord(
                mission_id=f"quiet-{anchor[:8]}",
                anchor_instance_id=anchor,
                epoch_seq=1,
                founding_source="user_api",
                status=MissionStatus.OPEN.value,
                created_at=EPOCH_A,
            )
        )
        session.commit()


# ── MOP-08 — the advisory-INCLUSIVE reader is NOT used ─────────────────────


def test_mop_08_advisory_inclusive_worker_reader_is_not_used(engine, monkeypatch):
    """MOP-08 — the ADVISORY-INCLUSIVE reader
    ``find_outstanding_commission_for_worker`` is NOT used by the shared
    predicate.

    Asserted SOURCE-LEVEL (the shared predicate's implementation never
    references it) AND BEHAVIOURALLY (an advisory row does not count).
    """
    reader_src = inspect.getsource(_reader())
    predicate_src = inspect.getsource(_predicate())
    assert "find_outstanding_commission_for_worker" not in reader_src
    assert "find_outstanding_commission_for_worker" not in predicate_src

    _seed_epoch(engine, mission_id="mop08-mission")
    _seed_commission(engine, mission_id="mop08-mission", advisory=True)
    _force_enforce(monkeypatch)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.count == 0, (
        "the advisory-inclusive worker reader must not influence the shared fact"
    )
    assert obligation.unsettled is False


# ── MOP-09 — PARITY with the gate's legacy count ──────────────────────────


def test_mop_09_parity_with_the_gate_legacy_count(engine, monkeypatch):
    """MOP-09 — the shared predicate's count EQUALS the gate's legacy count
    for the same fixture (the gate's reader and the shared primitive agree).

    The fixture carries one non-advisory AND one advisory outstanding
    commission, so a fork (e.g. an advisory-inclusive read) shows up as a
    divergence.
    """
    _seed_epoch(engine, mission_id="mop09-mission")
    _seed_commission(
        engine, mission_id="mop09-mission", advisory=False, created_at=COMMISSION_A
    )
    _seed_commission(
        engine, mission_id="mop09-mission", advisory=True, created_at=COMMISSION_B
    )
    _force_enforce(monkeypatch)
    legacy_count = _mrr.count_outstanding_commissions(engine, ANCHOR)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.count == legacy_count, (
        f"parity broken: shared={obligation.count} legacy={legacy_count}"
    )
    assert legacy_count == 1
    assert obligation.count == 1


# ── MOP-10 — the ladder is consulted BEFORE any row read ──────────────────


def test_mop_10_ladder_is_consulted_before_any_row_read(engine, monkeypatch):
    """MOP-10 — the mode ladder's decision is consulted BEFORE any row read.

    With the ladder off, the commission query is NEVER performed: the
    module's own ``count_outstanding_commissions`` is patched to raise if
    it is called, and it must not be.
    """
    monkeypatch.setattr(_mrr, "mission_records_enforce_enabled", lambda: False)

    def _explode(*_args, **_kwargs):
        raise AssertionError(
            "the commission query ran BEFORE the mode-ladder gate was consulted"
        )

    monkeypatch.setattr(_mrr, "count_outstanding_commissions", _explode)
    obligation = _reader()(engine, ANCHOR)
    assert obligation.source == "inactive"
    assert obligation.count == 0
    assert obligation.unsettled is False
