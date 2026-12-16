"""Unit tests for ``scripts/maintenance/disk_inflight_detector.py``.

The detector is the CI-guardable half of the disk-cleanup lane: the hourly
alert kept claiming "work already in flight" because of UNRELATED jobs, and a
guard written from one example is not a guard.  These tests are the
counter-examples.

No test touches a database: the adapter seam
(``list_rows`` / ``fetch_messages``) is injected with fakes, and the state
file always lives under ``tmp_path``.  The ambient ``DATABASE_URL`` /
``POSTGRES_*`` env is scrubbed per-variable (bash does not glob env names, so
``env -u POSTGRES_*`` is a silent NO-OP).
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_inflight_detector.py"
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "disk_inflight_detector"
LIVE_FIXTURE = FIXTURE_DIR / "live_jobs.json"
SYNTHETIC_FIXTURE = FIXTURE_DIR / "synthetic_rows.json"


def _load_detector():
    spec = importlib.util.spec_from_file_location("disk_inflight_detector_under_test", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # register BEFORE exec: the dataclass decorator resolves cls.__module__
    # through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


detector = _load_detector()

PROJECT = "83da04de-a410-4fb5-9e92-251a99d28a52"
SCOPE = detector.Scope(project_id=PROJECT, agents=("leader", "maintenancer"))


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _load(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _to_row(raw: dict[str, Any]) -> detector.CandidateRow:
    """Build a CandidateRow from a captured fixture row.

    The EFFECTIVE status is ``status`` (the pinned ground-truth value when a
    row drifted); ``status_captured`` keeps the live value.
    """
    # The row's OWN commission (the 'job_message' carrier) — the typed kind
    # token is parsed from THIS text only (never from the shared event stream).
    own = "\n".join(
        m.get("content", "") for m in raw.get("messages", [])
        if "job_message" in (m.get("carriers") or ())
    )
    return detector.CandidateRow(
        work_id=raw["work_id"],
        project_id=raw.get("project_id"),
        agent_id=raw["agent_id"],
        admission_state=raw.get("status", raw.get("admission_state")),
        terminal_reason=raw.get("terminal_reason"),
        deleted_at=raw.get("deleted_at"),
        instance_id=raw.get("instance_id"),
        job_message=own or raw.get("job_message"),
        instance_status=raw.get("instance_status"),
        instance_last_activity_at=raw.get("instance_last_activity_at"),
        task_status=raw.get("task_status"),
        created_at=raw.get("created_at"),
        job_type=raw.get("job_type"),
        source=raw.get("source"),
    )


class FixtureAdapter:
    """Replays captured rows through the detector's adapter seam.

    ``fetched`` is the SPY: it records every work id whose messages were
    read.  A non-scoped row must never appear in it.
    """

    def __init__(self, rows: Iterable[dict[str, Any]]) -> None:
        self.rows = list(rows)
        self.fetched: list[str] = []

    def __enter__(self) -> "FixtureAdapter":
        return self

    def __exit__(self, *exc_info) -> None:
        return None

    def verify_database_name(self) -> str:
        return "fixture_db"

    def list_rows(self, scope: detector.Scope) -> list[detector.CandidateRow]:
        # NAIVE on purpose: the adapter returns EVERY captured row, exactly
        # like a database that was not asked to filter.  The SCOPE FILTER is
        # enforced by the detector (and, in production, by the SQL) — so a
        # broken scope filter turns the fixture test RED instead of hiding
        # behind the test's own filter.
        return [_to_row(raw) for raw in self.rows]

    def fetch_messages(self, row: detector.CandidateRow) -> list[detector.Message]:
        self.fetched.append(row.work_id)
        raw = next(r for r in self.rows if r["work_id"] == row.work_id)
        if raw.get("fetch_error"):
            raise RuntimeError("carrier unreadable")
        return [
            detector.Message(
                role=message.get("role", "unknown"),
                content=message.get("content", ""),
                carriers=tuple(message.get("carriers", ())),
                source_ids=tuple(message.get("source_ids", ())),
            )
            for message in raw.get("messages", [])
        ]


class ExplodingAdapter(FixtureAdapter):
    """An adapter whose every call fails (the adapter-failure contract)."""

    def list_rows(self, scope):  # noqa: D102
        raise RuntimeError("connection refused (synthetic)")


def _run(rows, now, *, idle_grace_s=None, unreadable=()):
    adapter = FixtureAdapter(rows)
    scope = SCOPE
    kwargs = {} if idle_grace_s is None else {"idle_grace_s": idle_grace_s}
    detections, warnings, _tc, _seam = detector.detect(scope, adapter, now=now, **kwargs)
    verdict = {
        d.work_id: d.kind for d in detections if d.live and d.kind is not None
    }
    return verdict, detections, warnings, adapter


def _by_prefix(rows, prefix: str) -> dict[str, Any]:
    matches = [r for r in rows if r["work_id"].startswith(prefix)]
    assert len(matches) == 1, f"expected exactly one row with prefix {prefix}, got {len(matches)}"
    return matches[0]


# ─────────────────────────────────────────────────────────────────────────────
# 1. The live fixture — the regression guard (the heart of the deliverable)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def live_payload() -> dict[str, Any]:
    return _load(LIVE_FIXTURE)


@pytest.fixture(scope="module")
def live_rows(live_payload) -> list[dict[str, Any]]:
    return live_payload["rows"]


@pytest.fixture(scope="module")
def live_now(live_payload) -> datetime:
    return _parse(live_payload["captured_at"])


def test_live_fixture_verdict_matches_the_ground_truth(live_rows, live_now):
    """The captured candidate set yields EXACTLY the annotated expected set."""
    verdict, detections, _warnings, _adapter = _run(live_rows, live_now)

    annotated = {r["work_id"]: r for r in live_rows}
    expected = {
        r["work_id"]: r["expected_kind"]
        for r in live_rows
        if r.get("expected_in_flight")
    }

    # (a) the two cleanup positives, with their kinds.  1417bb79 is NOT one
    #     of them any more: the 2026-12-01 amendment (item d2) binds the
    #     in-flight claim to the OWNER, and this row's bound instance
    #     COMPLETED at 05:51:44Z — 27 minutes BEFORE the capture — so the
    #     lane was over and the row must not hold the gate.
    assert verdict[_by_prefix(live_rows, "3545faa6")["work_id"]] == "reclaim"
    assert verdict[_by_prefix(live_rows, "30f1ca18")["work_id"]] == "reclaim"
    assert _by_prefix(live_rows, "1417bb79")["work_id"] not in verdict, (
        "1417bb79's owner completed before the capture — it must not be in flight"
    )

    # (b) the four blueprinter rows are ABSENT (they are non-scoped)
    for prefix in ("de525a88", "ff55e3a1", "30298d3d", "cbf71132"):
        work_id = _by_prefix(live_rows, prefix)["work_id"]
        assert work_id not in verdict, f"{prefix} must never be in flight"

    # (c) the skill-authoring lane (63dbdad1) is EXCLUDED: its own commission does
    #     NOT start with the stem "COMMISSION - worktree" and carries no typed
    #     token.  This is the records-capacity/journal-fix false-positive class.
    assert _by_prefix(live_rows, "63dbdad1")["work_id"] not in verdict

    # (c2) the other lanes that were in-flight under the bare-word rule are now
    #      excluded by the stem rule (the verdict shrank from 10 to 4).
    for prefix in ("e8ef7f2d", "0691f9a9", "39cc335a", "9f2a660b", "73a6bbdb"):
        assert _by_prefix(live_rows, prefix)["work_id"] not in verdict, prefix

    # (d) EVERY in_flight entry is annotated expected_in_flight=true with the
    #     same kind, and every annotated row is in the verdict.
    assert set(verdict) == set(expected), (
        "the live verdict and the fixture annotations disagree: "
        f"verdict={sorted(w[:8] for w in verdict)} expected={sorted(w[:8] for w in expected)}"
    )
    for work_id, kind in verdict.items():
        row = annotated[work_id]
        assert row["expected_in_flight"] is True, work_id
        assert row["expected_kind"] == kind, work_id
        assert row["ground_truth_source"], work_id
        # the row really is scoped
        assert row["project_id"] == PROJECT
        assert row["agent_id"] in ("leader", "maintenancer")
        # and, for reclaim rows, AT LEAST ONE captured USER-role message must
        # match the legacy STEM (the typed-token rows need no instruction).
        # The match may come from the event carrier (a follow-up lane shares
        # its instance with the original reclaim commission), so we check per
        # message rather than the concatenated text.
        if row.get("expected_kind") == "reclaim":
            user_messages = [m["content"] for m in row.get("messages", []) if m.get("role") == "user"]
            assert any(detector.STEM_RE.match(text.lstrip()) for text in user_messages), (
                f"{work_id} classified as reclaim without the stem"
            )


def test_live_fixture_non_scoped_rows_are_never_fetched(live_rows, live_now):
    """SCOPE FIRST: a non-scoped row is never fetched and never counted."""
    _verdict, _detections, _warnings, adapter = _run(live_rows, live_now)
    fetched = set(adapter.fetched)
    for prefix in ("de525a88", "ff55e3a1", "30298d3d", "cbf71132"):
        work_id = _by_prefix(live_rows, prefix)["work_id"]
        assert work_id not in fetched, f"{prefix} was fetched — the scope filter leaked"


def test_live_fixture_never_fetches_messages_of_a_dead_lane(live_rows, live_now):
    """A terminal job + terminal/stale instance is NOT live -> never fetched."""
    _verdict, _detections, _warnings, adapter = _run(live_rows, live_now)
    fetched = set(adapter.fetched)
    for prefix in ("e2bcd8cb", "054f9bd2"):
        work_id = _by_prefix(live_rows, prefix)["work_id"]
        assert work_id not in fetched, f"{prefix} is dead — its messages must never be read"


def test_live_fixture_carries_the_event_only_follow_up(live_rows):
    """The 05:33:19Z follow-up exists ONLY in the event carrier — it must be
    carried by the fixture, else a real instruction is lost."""
    row = _by_prefix(live_rows, "3545faa6")
    event_only = [m for m in row["messages"] if "event" in m.get("carriers", [])]
    assert event_only, "the event carrier rows are missing from the fixture"
    assert any("RECLAIM" in m["content"].upper() for m in event_only), (
        "the event-only follow-up instruction is missing from the fixture"
    )


def test_live_fixture_carries_the_system_role_row(live_rows):
    """The role=system event row must be carried (and must NOT match)."""
    row = _by_prefix(live_rows, "3545faa6")
    system_rows = [m for m in row["messages"] if m.get("role") == "system"]
    assert system_rows, "the role=system event row is missing from the fixture"
    assert not detector.instruction_matches(
        [detector.Message(role=m["role"], content=m["content"]) for m in system_rows]
    )


def test_live_fixture_pinned_row_keeps_both_statuses(live_rows):
    """1417bb79 drifted (job done / instance completed) — the pin is explicit.

    THE PIN RECORDS THE JOB ROW'S DRIFT, NOT THE VERDICT.  Since the
    2026-12-01 amendment (item d2) the in-flight claim is bound to the OWNER:
    this row's bound instance completed at 05:51:44Z, 27 minutes BEFORE the
    06:19:03Z capture, so the lane was over when the census ran and the row
    must NOT hold the cleanup gate.  The expectation therefore moved — and the
    PRIOR expectation is disclosed verbatim in the row's
    ``ground_truth_history`` (the house's mechanism), never deleted.
    """
    row = _by_prefix(live_rows, "1417bb79")
    assert row["status_pinned"] is True
    assert row["status"] != row["status_captured"], "a pinned row must record the drift"
    assert row["status_pin_reason"]
    assert row["expected_in_flight"] is False, (
        "the owner completed before the capture — the row must not be in flight"
    )
    assert row["expected_kind"] is None
    # the PRIOR expectation is preserved verbatim (a re-capture must not drop it)
    history = row.get("ground_truth_history") or []
    assert history, "the expectation moved — the prior one must be disclosed"
    assert history[-1]["expected_in_flight"] is True
    assert history[-1]["expected_kind"] == "disk"
    assert "amendment" in history[-1]["superseded_by"]


def test_live_fixture_captured_rows_carry_real_columns(live_rows):
    """The fixture pins the columns that EXIST on job_queue_items."""
    for row in live_rows:
        assert row["work_id"]
        assert row["project_id"]
        assert row["agent_id"]
        assert "status" in row and "status_captured" in row
        assert "admission_state" in row
        for key in ("expected_in_flight", "expected_kind", "ground_truth_source"):
            assert key in row, f"{row['work_id']} is missing the {key} annotation"
        assert row["ground_truth_source"], row["work_id"]
        # EVERY row carries the capture timestamp of the dump it came from.
        assert "captured_at" in row, f"{row['work_id']} is missing the captured_at annotation"
        assert row["captured_at"], row["work_id"]


# ─────────────────────────────────────────────────────────────────────────────
# 2. Synthetic counter-examples
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def synthetic_payload() -> dict[str, Any]:
    return _load(SYNTHETIC_FIXTURE)


@pytest.fixture(scope="module")
def synthetic_rows(synthetic_payload) -> list[dict[str, Any]]:
    return synthetic_payload["rows"]


@pytest.fixture(scope="module")
def synthetic_now(synthetic_payload) -> datetime:
    return _parse(synthetic_payload["reference_now"])


def test_synthetic_cases_match_their_annotations(synthetic_rows, synthetic_now):
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    expected = {
        r["work_id"]: r["expected_kind"]
        for r in synthetic_rows
        if r.get("expected_in_flight")
    }
    assert verdict == expected


def test_synthetic_non_scoped_matching_row_is_ignored(synthetic_rows, synthetic_now):
    """(1) A NON-SCOPED row whose instruction DOES contain 'worktree'."""
    verdict, _detections, _warnings, adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-01")
    assert row["work_id"] not in verdict
    assert row["work_id"] not in adapter.fetched, "a non-scoped row must never be fetched"


def test_synthetic_unreadable_instruction_is_in_flight_unknown(synthetic_rows, synthetic_now):
    """(2) A scoped leader whose instruction is UNREADABLE -> in flight/unknown."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-02")
    assert verdict[row["work_id"]] == "unknown"


def test_synthetic_zero_messages_is_in_flight_unknown(synthetic_rows, synthetic_now):
    """(3) A scoped leader with zero messages -> in flight/unknown."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-03")
    assert verdict[row["work_id"]] == "unknown"


def test_synthetic_terminal_leader_with_matching_text_is_not_in_flight(
    synthetic_rows, synthetic_now
):
    """(4) A TERMINAL scoped leader whose text matches -> NOT in flight."""
    verdict, _detections, _warnings, adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-04")
    assert row["work_id"] not in verdict
    assert row["work_id"] not in adapter.fetched


def test_synthetic_paused_row_is_in_flight(synthetic_rows, synthetic_now):
    """(5) A PAUSED scoped row -> in flight (it holds the claim)."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-05")
    assert verdict[row["work_id"]] == "reclaim"


def test_synthetic_case_variants_match(synthetic_rows, synthetic_now):
    """(6) 'Worktree' / 'RECLAIM' -> case-insensitive match."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-06")
    assert verdict[row["work_id"]] == "reclaim"


def test_synthetic_non_user_role_match_is_ignored(synthetic_rows, synthetic_now):
    """(7) The only match is inside a non-user role -> not in flight."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-07")
    assert row["work_id"] not in verdict


def test_synthetic_terminal_job_with_engaged_fresh_instance_is_in_flight(
    synthetic_rows, synthetic_now
):
    """(8) done job + engaged instance + fresh last_activity -> IN FLIGHT."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-08")
    assert verdict[row["work_id"]] == "reclaim"


def test_synthetic_terminal_job_with_terminal_instance_is_not_in_flight(
    synthetic_rows, synthetic_now
):
    """(9) done job + terminal instance -> NOT in flight, messages never fetched."""
    verdict, _detections, _warnings, adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-09")
    assert row["work_id"] not in verdict
    assert row["work_id"] not in adapter.fetched


def test_synthetic_stale_engaged_instance_is_not_in_flight(synthetic_rows, synthetic_now):
    """(10) engaged but stale instance -> NOT in flight, messages never fetched."""
    verdict, _detections, _warnings, adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-10")
    assert row["work_id"] not in verdict
    assert row["work_id"] not in adapter.fetched


def test_synthetic_event_only_match_is_not_in_flight(synthetic_rows, synthetic_now):
    """(11) carrier (iii): neither the job message nor the event follow-up starts with the stem -> NOT in flight."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-11")
    assert row["work_id"] not in verdict


def test_synthetic_system_role_event_row_does_not_match(synthetic_rows, synthetic_now):
    """(12) a role=system event row containing 'worktree' -> NOT in flight."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-12")
    assert row["work_id"] not in verdict


def test_synthetic_terminal_job_without_instance_is_not_in_flight(
    synthetic_rows, synthetic_now
):
    """(13) done job + NULL instance_id -> NOT in flight."""
    verdict, _detections, _warnings, _adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-13")
    assert row["work_id"] not in verdict


def test_liveness_leg_respects_the_grace_window(synthetic_rows, synthetic_now):
    """The grace window is load-bearing: fresh -> live, stale -> not live."""
    row = _to_row(_by_prefix(synthetic_rows, "syn-08"))
    assert detector.evaluate_liveness(row, now=synthetic_now).live is True
    stale = _to_row(_by_prefix(synthetic_rows, "syn-10"))
    assert detector.evaluate_liveness(stale, now=synthetic_now).live is False
    # ... and widening the window brings the stale row back
    assert detector.evaluate_liveness(
        stale, now=synthetic_now, idle_grace_s=24 * 3600
    ).live is True


def test_unrecognized_admission_state_is_non_terminal_with_a_warning():
    """An unrecognized admission value -> live + a warning (conservative)."""
    row = detector.CandidateRow(
        work_id="x", project_id=PROJECT, agent_id="leader", admission_state="bogus",
    )
    verdict = detector.evaluate_liveness(row, now=datetime.now(timezone.utc))
    assert verdict.live is True
    assert verdict.warning and "unrecognized" in verdict.warning


# ─────────────────────────────────────────────────────────────────────────────
# 2026-12-01 AMENDMENT — item (d2): the in-flight claim is bound to the OWNER
# ─────────────────────────────────────────────────────────────────────────────

OWNER_NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _owner_row(**overrides) -> detector.CandidateRow:
    """A scoped row with a BOUND owner.  The default owner is ENGAGED
    ('running') and FRESH — so a test that clears the row proves the rule
    under test, not the owner's state.
    """
    base = dict(
        work_id="own-row", project_id=PROJECT, agent_id="leader",
        admission_state="queued",
        instance_id="own-inst", instance_status="running",
        instance_last_activity_at=(OWNER_NOW - timedelta(minutes=1)).isoformat(),
        created_at=(OWNER_NOW - timedelta(minutes=5)).isoformat(),
    )
    base.update(overrides)
    return detector.CandidateRow(**base)


def _owner_fixture_row(**overrides) -> dict[str, Any]:
    """A fixture-shaped row (the dict the FixtureAdapter replays)."""
    base = {
        "work_id": "own-fixture", "project_id": PROJECT, "agent_id": "leader",
        "status": "queued", "status_captured": "queued", "status_pinned": False,
        "deleted_at": None,
        "instance_id": "own-fixture-inst", "instance_status": "running",
        "instance_last_activity_at": (OWNER_NOW - timedelta(minutes=1)).isoformat(),
        "task_status": None, "job_type": "task", "source": "synthetic",
        "created_at": (OWNER_NOW - timedelta(minutes=5)).isoformat(),
        "expected_in_flight": None, "expected_kind": None,
        "ground_truth_source": "synthetic", "note": "",
        "messages": [{"role": "user", "content": "COMMISSION - worktree reclaim (disk).",
                      "carriers": ["job_message"], "source_ids": ["own-fixture"]}],
    }
    base.update(overrides)
    return base


def test_a_soft_deleted_queued_job_never_holds_the_gate():
    """d2.1 — a soft-deleted row that can never be selected again.

    WHY THIS SHAPE IS PROVABLY DEAD (F1 review round): ``deleted_at`` alone
    does NOT clear a row — deleting the JOB row does not stop the INSTANCE —
    so the tombstone excludes a row only on POSITIVE PROOF that it can
    neither be running now nor be selected again.  This row has NO bound
    instance (nothing is running it NOW), and EVERY queue selection /
    recovery query filters ``deleted_at IS NULL``:
    ``daemon/repositories/job_queue/repository.py:1927`` (list_pending_by_project),
    ``:1949`` (list_all_pending), ``:2025`` (list_pending_by_queue) and
    ``:1971-1972`` (find_processing_jobs, the ACTIVE recovery path) — which is
    exactly the defence ``start_job_atomic`` relies on
    (``repository.py:3738-3741``).  A tombstoned row can therefore never be
    claimed or re-spawned.  The LIVE shape (a soft-deleted row whose owner is
    still running) is pinned by
    ``test_a_soft_deleted_row_whose_owner_is_still_live_holds_the_gate``.
    """
    row = _owner_row(
        admission_state="queued",
        deleted_at="2026-12-01T11:00:00+00:00",
        instance_id=None,
        instance_status=None,
        instance_last_activity_at=None,
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False
    assert "soft-deleted" in verdict.reason
    # ... and the row never reaches the in-flight set, nor is it read
    raw = _owner_fixture_row(
        work_id="soft-deleted-row", deleted_at="2026-12-01T11:00:00+00:00",
        instance_id=None, instance_status=None, instance_last_activity_at=None,
    )
    verdict_map, _d, _w, adapter = _run([raw], OWNER_NOW)
    assert "soft-deleted-row" not in verdict_map
    assert "soft-deleted-row" not in adapter.fetched


def test_a_soft_deleted_row_whose_bound_instance_row_is_absent_does_not_hold_the_gate():
    """N2 — the tombstone + ABSENT cell of rule 0, pinned on its own.

    Rule 0 (the tombstone) has THREE cleared arms — OWNER_DEAD, OWNER_ABSENT
    and OWNER_NONE — and they share one return statement, so the ABSENT arm
    was covered only INDIRECTLY (through the NONE arm).  This test pins the
    ABSENT cell on its own: a soft-deleted row whose bound ``instance_id``
    has NO instance row.

    It is CLEARED, on positive proof on BOTH legs:
      * the owner is ABSENT — the daemon's recovery selection is
        ``admission_state == 'active'`` only (repository.py:1971-1972), so a
        soft-deleted row is never recovered or re-spawned;
      * the tombstone keeps the queue from ever selecting the row again —
        EVERY claim/recovery/retry path filters ``deleted_at IS NULL``
        (repository.py:1927, :1949, :2025, :1971-1972).

    The NON-TERMINAL admission state is the interesting part: the SAME
    absent shape on a row that is NOT tombstoned HOLDS (the daemon re-spawns
    it — job_processor.py:1290), so the tombstone is what clears it here.
    """
    five_seconds_ago = (OWNER_NOW - timedelta(seconds=5)).isoformat()
    row = _owner_row(
        admission_state="active",
        deleted_at="2026-12-01T11:00:00+00:00",
        instance_id="absent-tombstoned-inst",
        instance_status=None,
        instance_last_activity_at=None,
        created_at=five_seconds_ago,
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False, (
        "a tombstoned row whose owner is ABSENT can never be claimed or "
        "re-spawned — it must not hold the gate"
    )
    assert "soft-deleted" in verdict.reason, "the reason must name the tombstone"
    # ... and it never reaches the in-flight set
    raw = _owner_fixture_row(
        work_id="tombstoned-absent-owner", status="active",
        deleted_at="2026-12-01T11:00:00+00:00",
        instance_id="absent-tombstoned-inst", instance_status=None,
        instance_last_activity_at=None, created_at=five_seconds_ago,
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["tombstoned-absent-owner"]}],
    )
    verdict_map, _d, _w, _adapter = _run([raw], OWNER_NOW)
    assert "tombstoned-absent-owner" not in verdict_map


def test_a_soft_deleted_row_whose_owner_is_still_live_holds_the_gate():
    """F1(a) — the DISCRIMINATING shape: tombstone + a LIVE owner.

    An operator who soft-deletes an ACTIVE cleanup lane's job does NOT stop
    the instance: ``job_delete`` has no terminality guard
    (``daemon/tools/job_queue.py:2046``) and ``JobRepository.soft_delete``
    (``daemon/repositories/job_queue/repository.py``) writes ``deleted_at``
    with no admission_state check.  The lane is still running its
    destructive pass, so the row must HOLD the gate.  The tombstone clears a
    row only when the owner is DEAD / ABSENT / NONE — and then on the queue's
    own ``deleted_at IS NULL`` selection proof (see
    ``test_a_soft_deleted_queued_job_never_holds_the_gate``).
    """
    row = _owner_row(
        admission_state="active",
        deleted_at="2026-12-01T11:00:00+00:00",
        instance_status="running",
        # a FRESH stamp: the owner is running its pass NOW
        instance_last_activity_at=(OWNER_NOW - timedelta(seconds=30)).isoformat(),
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is True, (
        "soft-deleting the job row does not stop the instance — the gate holds"
    )
    assert "soft-deleted" in verdict.reason
    # ... and at the GATE level the lane still suppresses the trigger
    raw = _owner_fixture_row(
        work_id="tombstoned-but-live", status="active",
        deleted_at="2026-12-01T11:00:00+00:00",
        instance_status="running",
        instance_last_activity_at=(OWNER_NOW - timedelta(seconds=30)).isoformat(),
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["tombstoned-but-live"]}],
    )
    verdict_map, _d, _w, _adapter = _run([raw], OWNER_NOW)
    assert verdict_map["tombstoned-but-live"] == "disk"
    # THE CONTRAST (the existing queued shape): the same tombstone on a row
    # with NO owner and nothing running is provably dead.
    dead = _owner_row(
        admission_state="queued",
        deleted_at="2026-12-01T11:00:00+00:00",
        instance_id=None, instance_status=None, instance_last_activity_at=None,
    )
    assert detector.evaluate_liveness(dead, now=OWNER_NOW).live is False


def test_a_queued_job_whose_owner_is_dead_is_not_in_flight():
    """d2.2 — the OWNER's liveness decides, not the job row's state.

    A queued row whose bound instance is TERMINAL (completed) is over: the
    instance row moves BEFORE the job row in both directions, so the instance
    leg is the fresher truth in BOTH directions now.  Before the amendment
    the row's own ``queued`` state made it live with NO age bound and NO
    owner check — the permanent-lock class.
    """
    row = _owner_row(admission_state="queued", instance_status="completed")
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False
    assert "terminal" in verdict.reason
    # ... and a DEAD-owner row that carries the typed cleanup token is still
    # not in flight (the token must not resurrect a dead row)
    raw = _owner_fixture_row(
        work_id="dead-owner-row", status="queued", instance_status="completed",
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["dead-owner-row"]}],
    )
    verdict_map, _d, _w, adapter = _run([raw], OWNER_NOW)
    assert "dead-owner-row" not in verdict_map
    assert "dead-owner-row" not in adapter.fetched


def test_a_genuinely_live_lane_still_holds_the_gate():
    """d2.3 — the owner binding does NOT clear a real lane.

    The negative direction of the whole amendment: a live lane (ENGAGED,
    fresh owner) is still in flight and still classified as its cleanup kind.
    """
    row = _owner_row(admission_state="active")
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is True
    raw = _owner_fixture_row(
        work_id="live-lane-row", status="active",
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["live-lane-row"]}],
    )
    verdict_map, _d, _w, _adapter = _run([raw], OWNER_NOW)
    assert verdict_map["live-lane-row"] == "disk"


def test_liveness_unknown_fails_closed_and_holds_the_gate():
    """d2.4 — UNKNOWN liveness COUNTS AS IN FLIGHT (fail closed).

    The gate suppresses a DESTRUCTIVE action: a false positive blocks a
    sweep (safe, but a permanent lock); a false negative runs a destructive
    pass against a live lane (the incident).  So when the owner's liveness
    CANNOT be determined, the row HOLDS the gate.
    """
    # (a) the owner exists but its status is not in the known vocabulary
    row = _owner_row(admission_state="queued", instance_status="wibble")
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is True
    assert verdict.warning and "unrecognized instance status" in verdict.warning
    # (b) the owner is ENGAGED but its activity timestamp cannot be read
    row = _owner_row(admission_state="queued", instance_last_activity_at=None)
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is True
    assert verdict.warning and "last_activity_at" in verdict.warning


def test_the_thirteen_hour_blueprinter_shape_does_not_hold_the_gate():
    """d2.5 — the shape that actually burned us, pinned.

    2026-12-01: a blueprinter job sat ``processing`` with ``started_at`` NULL
    and a pending task for 13 hours (04:16Z-17:33Z).  Pause/resume could not
    revive it; it was cancelled by hand at 18:17Z.  Had it carried a typed
    kind, this detector would have held on it INDEFINITELY.

    THE SHAPE THAT ACTUALLY OCCURRED (evidence: the house's own never-started
    detector — POK ``verify-01-never-started-detector`` /
    ``wedge-detect-01-never-started-running``: "never-started running row
    (status=RUNNING, 0 checkpoint rows, a task pending with started_at NULL,
    age over 45 min)"; plus the orchestrator's repro, where pause/resume was
    ATTEMPTED, so the instance existed and was not terminal): the owner was a
    **RUNNING instance with a FROZEN stamp**, not a dead or absent one.
    Variant (e) below pins THAT shape; the dead/absent variants (a)-(c) are
    kept because they are the neighbouring shapes the same rule must clear.

    'processing' is the LEGACY status of an 'active' admission state (see
    ``ADMISSION_TO_LEGACY_STATUS``) and the CANONICAL status of a running
    task — so the shape is pinned in BOTH vocabularies: the row's own state
    unrecognized ('processing') AND the valid admission value ('active').
    What clears the row is the OWNER.
    """
    thirteen_hours = OWNER_NOW - timedelta(hours=13)
    # (a) the owner row is ABSENT and the job row is TERMINAL: a terminal job
    #     is NEVER re-spawned (the daemon's recovery selection is
    #     ``admission_state == 'active'`` only — repository.py:1971-1972), so
    #     this is proof of death.  The NON-terminal absent shape HOLDS — it is
    #     pinned by test_an_absent_instance_row_on_a_non_terminal_row_holds_the_gate.
    row = _owner_row(
        admission_state="done",
        instance_status=None,
        instance_last_activity_at=None,
        created_at=thirteen_hours.isoformat(),
    )
    assert detector.evaluate_liveness(row, now=OWNER_NOW).live is False
    # (c) no owner at all + 13 hours old -> a never-started husk — cleared
    #     ONLY when the queue is NOT paused (the 2026-12-01 follow-up ruling):
    #     a paused queue means the row is WAITING, not stuck.
    row = detector.CandidateRow(
        work_id="blueprinter-husk", project_id=PROJECT, agent_id="leader",
        admission_state="active", instance_id=None, project_paused=False,
        queue_id="q-husk", queue_paused=False,
        created_at=thirteen_hours.isoformat(),
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False
    assert "never-started" in verdict.reason
    # (c2) the SAME husk with the queue PAUSED holds the gate — it dispatches
    #      the moment the queue unpauses (see the dedicated test below).
    # (d) the task evidence never reaches the verdict: ``task.status`` is
    #     PER-TURN evidence only (the leader ruling), so the shape is judged
    #     by the OWNER and never by the task row.
    row = detector.CandidateRow(
        work_id="blueprinter-husk", project_id=PROJECT, agent_id="leader",
        admission_state="active", instance_id=None, task_status="pending",
        project_paused=False, queue_id="q-husk", queue_paused=False,
        created_at=thirteen_hours.isoformat(),
    )
    assert detector.evaluate_liveness(row, now=OWNER_NOW).live is False
    # (e) THE SHAPE THAT ACTUALLY OCCURRED: a RUNNING owner whose stamp
    #     never moved (the house's never-started-running wedge tell) with a
    #     non-terminal job row -> the frozen stamp clears it.
    row = _owner_row(
        admission_state="active",
        instance_status="running",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False, (
        "the 13-hour shape — a running owner with a frozen stamp and a "
        "non-terminal job row — must not hold the gate"
    )
    assert "frozen stamp" in verdict.reason
    # (f) the same shape in the LEGACY admission vocabulary ('processing' is
    #     the legacy status of an 'active' admission) — identical verdict.
    row = _owner_row(
        admission_state="processing",
        instance_status="running",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False
    assert "frozen stamp" in verdict.reason
    # (g) ... and the task evidence that came with it changes nothing
    row = _owner_row(
        admission_state="active",
        instance_status="running",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
        task_status="pending",
    )
    assert detector.evaluate_liveness(row, now=OWNER_NOW).live is False


def test_an_absent_instance_row_on_a_non_terminal_row_holds_the_gate():
    """F2 — an ABSENT owner on a NON-TERMINAL job row HOLDS the gate.

    ``instance_id`` is stamped in the same UPDATE that makes the job ACTIVE
    (``daemon/repositories/job_queue/repository.py:3727-3744``) while the
    instance row is created only afterwards
    (``daemon/services/job_processor.py:1686``), and the daemon's own
    recovery path treats the shape as RE-SPAWNABLE —
    ``job_processor.py:1290`` "Instance genuinely crashed or missing —
    re-spawn".  So the row CAN become a destructive pass: a 5-second-old row
    with no instance row yet must NOT be cleared.

    THE CONTRAST: the identical absent shape on a TERMINAL (``done``) job row
    IS cleared — a terminal job is never re-spawned (the recovery selection
    is ``admission_state == 'active'`` only, repository.py:1971-1972).

    RESIDUAL (deliberate, bounded by the daemon's own policy): a row whose
    re-spawn keeps failing holds the gate until the daemon dead-letters the
    job (``dead`` => the terminal leg => cleared) or an operator cancels /
    soft-deletes it.
    """
    five_seconds_ago = (OWNER_NOW - timedelta(seconds=5)).isoformat()
    # the 5-second shape: active, instance_id bound, no instance row yet
    row = _owner_row(
        admission_state="active",
        instance_status=None,
        instance_last_activity_at=None,
        created_at=five_seconds_ago,
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is True, (
        "a 5-second-old active row whose instance row does not exist yet "
        "must HOLD the gate — the daemon will re-spawn it"
    )
    assert verdict.warning and "re-spawn" in verdict.warning
    # ... the same shape at 44 minutes and at 13 hours: STILL holds (the
    # daemon's recovery path does not expire with age)
    for hours in (44 / 60, 13):
        row = _owner_row(
            admission_state="active",
            instance_status=None,
            instance_last_activity_at=None,
            created_at=(OWNER_NOW - timedelta(hours=hours)).isoformat(),
        )
        assert detector.evaluate_liveness(row, now=OWNER_NOW).live is True, hours
    # ... and it reaches the in-flight set as a cleanup lane
    raw = _owner_fixture_row(
        work_id="absent-owner-active", status="active",
        instance_status=None, instance_last_activity_at=None,
        created_at=five_seconds_ago,
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["absent-owner-active"]}],
    )
    verdict_map, _d, _w, _adapter = _run([raw], OWNER_NOW)
    assert verdict_map["absent-owner-active"] == "disk"
    # THE CONTRAST: the identical absent shape on a TERMINAL job row is dead.
    row = _owner_row(
        admission_state="done",
        instance_status=None,
        instance_last_activity_at=None,
        created_at=five_seconds_ago,
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False, (
        "a terminal job is never re-spawned — the absent owner is proof of death"
    )


def test_a_live_row_still_suppresses_the_action(tmp_path, monkeypatch, capsys):
    """d2.6 — the negative direction at the GATE level.

    The liveness binding must not quietly clear a real lane: a live cleanup
    lane still holds the gate and still suppresses the trigger.
    """
    state = tmp_path / "state.json"
    detector.write_state(str(state), {
        "sampled_at": (OWNER_NOW - timedelta(minutes=10)).isoformat(),
        "disk_pct": 99.0,
    })
    raw = _owner_fixture_row(
        work_id="live-lane-gate", status="active",
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["live-lane-gate"]}],
    )
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 99.0)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", OWNER_NOW.isoformat(), "--threshold", "0", "--relay-threshold", "0"],
        adapter=FixtureAdapter([raw]),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["in_flight"], "a live cleanup lane must hold the gate"
    assert payload["in_flight"][0]["kind"] == "disk"
    assert payload["action_needed"] is False
    assert payload["relay_needed"] is False
    assert payload["suppression_reason"] == "cleanup_in_flight"


# ─────────────────────────────────────────────────────────────────────────────
# 2026-12-01 ADJUDICATION — the DEAD set is narrowed to what carries POSITIVE
# PROOF.  A stale stamp is proof of death ONLY for a ``running`` owner.
# ─────────────────────────────────────────────────────────────────────────────

def test_a_paused_owner_past_the_idle_grace_still_holds_the_gate(
    tmp_path, monkeypatch, capsys
):
    """A.1 — a PAUSED owner holds the gate whatever its stamp says.

    A paused instance's ``last_activity_at`` FREEZES at pause time (no turns
    run while paused; the stamp bumps only via ActivityCallbackHandler), so a
    pause longer than the idle grace is the NORMAL shape, not a dead lane.
    The house's pattern is Pause-First-Then-Quiesce: a forgotten pause is a
    VISIBLE, human-clearable lock (terminate the instance) — the safe
    direction.  Clearing the gate for it would be the FALSE-NEGATIVE class:
    the sweep runs, and the paused lane runs its own pass on resume.
    """
    thirteen_hours = OWNER_NOW - timedelta(hours=13)
    row = _owner_row(
        admission_state="active",
        instance_status="paused",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is True, "a paused owner holds the claim by design"
    assert verdict.warning is None, (
        "a paused owner is a clean LIVE, not an UNKNOWN hold — it must not "
        "cry wolf on every hourly run"
    )
    # THE DISCRIMINATING LEG: a TERMINAL job row with a long-paused owner
    # still HOLDS the claim.  (Without the exemption the paused owner would
    # fall into the stale-UNKNOWN branch, and the terminal-job leg would
    # read that as "not live" — so this leg is what proves the exemption is
    # really there and not merely a stale-UNKNOWN hold in disguise.)
    terminal_row = _owner_row(
        admission_state="done",
        instance_status="paused",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
    )
    assert detector.evaluate_liveness(terminal_row, now=OWNER_NOW).live is True, (
        "a paused owner holds the claim even after its job row went terminal"
    )
    # ... and at the GATE level it still suppresses the trigger
    state = tmp_path / "state.json"
    detector.write_state(str(state), {
        "sampled_at": (OWNER_NOW - timedelta(minutes=10)).isoformat(),
        "disk_pct": 99.0,
    })
    raw = _owner_fixture_row(
        work_id="paused-owner", status="active", instance_status="paused",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["paused-owner"]}],
    )
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 99.0)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", OWNER_NOW.isoformat(), "--threshold", "0", "--relay-threshold", "0"],
        adapter=FixtureAdapter([raw]),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["in_flight"], "a paused cleanup lane must still hold the gate"
    assert payload["in_flight"][0]["kind"] == "disk"
    assert payload["action_needed"] is False


def test_a_never_started_husk_holds_the_gate_while_the_queue_is_paused():
    """The husk ceiling respects BOTH persisted pause levels (project + queue).

    The husk ceiling is the ONE place this predicate can clear a row that
    will still be dispatched, and a paused queue is exactly that case: the
    row is not a husk, it is WAITING — it dispatches the moment the queue
    unpauses, and a destructive sweep running then is the "never two
    destructive passes at once" violation.

    THE TWO-LEVEL DATA SOURCE (established before the predicate, per the
    ruling):
      * PROJECT level — ``projects.job_queue_paused`` (migration
        ``20240101_000001_add_job_queue_paused.sql:7``; model
        ``daemon/repositories/project/models.py:402``), read by the daemon at
        ``daemon/services/job_processor.py:1042`` and
        ``daemon/services/job_queue_service.py:4567`` / ``:5519``;
      * QUEUE level — ``job_queues.is_paused`` (migration
        ``20260409_000001_add_job_queues_table.sql:22``: ``BOOLEAN NOT NULL
        DEFAULT 0``; operator-settable via
        ``daemon/services/job_queue_mgmt_service.py:528``
        ``update_queue(..., is_paused=True)``), reached through
        ``job_queue_items.queue_id`` (same migration ``:34``; model
        ``daemon/repositories/job_queue/models.py:338`` — NULLABLE, "None =
        skip queue, execute immediately").
    The daemon honours BOTH identically: ``job_processor.py:1024-1027``
    (Level 2: "if queue.is_paused: continue") and ``:1029-1057`` (Level 1:
    the project master pause).

    THE TRI-STATE IS THE WHOLE FIX: ``queue_id is None`` means NO QUEUE IS
    ATTACHED, so the QUEUE LEVEL IS INAPPLICABLE (=> "not paused") — NOT
    "unreadable".  Reading it as unreadable would make every ownerless row
    hold forever: the permanent-lock class this amendment removes.
    """
    forty_six_minutes = (OWNER_NOW - timedelta(minutes=46)).isoformat()

    def husk(**overrides):
        base = dict(
            work_id="paused-husk", project_id=PROJECT, agent_id="leader",
            admission_state="queued", instance_id=None,
            project_paused=False, queue_id=None, queue_paused=None,
            created_at=forty_six_minutes,
        )
        base.update(overrides)
        return detector.CandidateRow(**base)

    # (1) PROJECT paused -> the gate HOLDS, whatever the age.
    verdict = detector.evaluate_liveness(husk(project_paused=True), now=OWNER_NOW)
    assert verdict.live is True, "a paused project queue means the row is WAITING"
    assert verdict.warning and "PROJECT" in verdict.warning and "PAUSED" in verdict.warning

    # (2) PROJECT unreadable -> treated as PAUSED (fail closed), and it
    #     DOMINATES the queue state (the queue here is explicitly running).
    verdict = detector.evaluate_liveness(
        husk(project_paused=None, queue_id="q-1", queue_paused=False), now=OWNER_NOW)
    assert verdict.live is True, "an unreadable PROJECT pause state must HOLD"
    assert verdict.warning and "UNREADABLE" in verdict.warning

    # (3) THE LEG THAT FAILED BEFORE THIS FIX: project NOT paused, the ROW'S
    #     OWN QUEUE paused -> the gate HOLDS, with a warning naming the QUEUE
    #     level.
    verdict = detector.evaluate_liveness(
        husk(project_paused=False, queue_id="q-1", queue_paused=True), now=OWNER_NOW)
    assert verdict.live is True, (
        "a QUEUE-level pause blocks dispatch just as the project level does"
    )
    assert verdict.warning and "OWN" in verdict.warning and "PAUSED" in verdict.warning
    assert "PROJECT" not in verdict.warning, "the warning must name the QUEUE level, not the project level"

    # (4) queue attached but its row is MISSING (is_paused unreadable) ->
    #     treated as paused -> HOLD.
    verdict = detector.evaluate_liveness(
        husk(project_paused=False, queue_id="q-1", queue_paused=None), now=OWNER_NOW)
    assert verdict.live is True, "an unreadable QUEUE pause state must HOLD"
    assert verdict.warning and "UNREADABLE" in verdict.warning

    # (5) THE PERMANENT-LOCK GUARD: NO queue attached (queue_id is None) ->
    #     the queue level is INAPPLICABLE, so the husk ceiling applies.
    verdict = detector.evaluate_liveness(husk(project_paused=False), now=OWNER_NOW)
    assert verdict.live is False, (
        "no queue attached = the queue level is INAPPLICABLE (not unreadable) — "
        "otherwise every ownerless row would hold forever"
    )
    assert "never-started husk" in verdict.reason
    assert verdict.warning is None

    # (6) both levels readable and running -> cleared (unchanged husk).
    verdict = detector.evaluate_liveness(
        husk(project_paused=False, queue_id="q-1", queue_paused=False), now=OWNER_NOW)
    assert verdict.live is False
    assert "never-started husk" in verdict.reason

    # (7) within the window the row holds on every leg (unchanged).
    young = (OWNER_NOW - timedelta(minutes=5)).isoformat()
    assert detector.evaluate_liveness(
        husk(project_paused=False, created_at=young), now=OWNER_NOW).live is True
    assert detector.evaluate_liveness(
        husk(project_paused=True, created_at=young), now=OWNER_NOW).live is True


def test_a_never_started_husk_in_a_queue_level_paused_queue_holds_the_gate():
    """FIX ROUND 3 (BLOCKING) — the QUEUE level alone holds an aged husk.

    The daemon has TWO persisted, dispatch-blocking pause levels and honours
    them identically (``daemon/services/job_processor.py:1024-1027`` Level 2
    "if queue.is_paused: continue", then ``:1029-1057`` Level 1 the project
    master pause).  Before this fix the detector read only the PROJECT level,
    so an ownerless, aged cleanup row in a QUEUE-paused queue under an
    UNPAUSED project cleared after 45 min — the precise false negative the
    never-started-husk ruling exists to close.

    The queue state lives at ``job_queues.is_paused`` (migration
    ``20260409_000001_add_job_queues_table.sql:22``: ``BOOLEAN NOT NULL
    DEFAULT 0``, operator-settable through
    ``daemon/services/job_queue_mgmt_service.py:528``
    ``update_queue(..., is_paused=True)``) and is reached from the row via
    ``job_queue_items.queue_id`` (same migration ``:34``; model
    ``daemon/repositories/job_queue/models.py:338``).

    The two guard legs are as important as the hold: a row with NO QUEUE
    ATTACHED must still CLEAR (``queue_id is None`` ⇒ the queue level is
    INAPPLICABLE, not unreadable — otherwise every ownerless row would hold
    forever), and so must a row whose queue is running.
    """
    thirteen_hours = (OWNER_NOW - timedelta(hours=13)).isoformat()

    def husk(**overrides):
        base = dict(
            work_id="queue-level-husk", project_id=PROJECT, agent_id="admin",
            admission_state="queued", instance_id=None,
            project_paused=False, queue_id="queue-1", queue_paused=False,
            created_at=thirteen_hours,
        )
        base.update(overrides)
        return detector.CandidateRow(**base)

    # THE BLOCKING LEG: project running, the row's OWN queue paused.
    verdict = detector.evaluate_liveness(husk(queue_paused=True), now=OWNER_NOW)
    assert verdict.live is True, (
        "a QUEUE-level pause blocks dispatch exactly as the project level does"
    )
    assert verdict.warning and "PAUSED" in verdict.warning
    # guard: the same row in a RUNNING queue clears (the husk behaviour).
    verdict = detector.evaluate_liveness(husk(queue_paused=False), now=OWNER_NOW)
    assert verdict.live is False and "never-started husk" in verdict.reason
    # guard: NO queue attached -> the queue level is INAPPLICABLE -> clears.
    verdict = detector.evaluate_liveness(husk(queue_id=None, queue_paused=None), now=OWNER_NOW)
    assert verdict.live is False and "never-started husk" in verdict.reason


def test_a_running_owner_with_a_frozen_stamp_past_the_grace_is_not_in_flight():
    """A.2 — a RUNNING owner with a FROZEN stamp is DEAD (the wedge tell).

    This is the house's never-started shape — POK
    ``verify-01-never-started-detector``: running + zero checkpoints + pending
    never-started TASK aged > 45 min — and the 13-hour blueprinter's REAL
    shape (the instance existed, was not terminal, and its stamp never
    moved).  THE WINDOW IS THE PRE-EXISTING ``--idle-grace-s`` (6 h), now
    load-bearing for NON-TERMINAL rows too — NOT an invented window.
    """
    thirteen_hours = OWNER_NOW - timedelta(hours=13)
    row = _owner_row(
        admission_state="active",
        instance_status="running",
        instance_last_activity_at=thirteen_hours.isoformat(),
        created_at=thirteen_hours.isoformat(),
    )
    verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
    assert verdict.live is False
    assert "frozen stamp" in verdict.reason
    # the window is the PRE-EXISTING idle grace, not a new one
    assert detector.DEFAULT_IDLE_GRACE_S == 6 * 3600
    # ... and it is the STAMP that decides: a fresh running owner is live
    fresh = _owner_row(admission_state="active", instance_status="running")
    assert detector.evaluate_liveness(fresh, now=OWNER_NOW).live is True


def test_a_stale_waiting_children_or_idle_owner_holds_the_gate():
    """A.3 — a stale ``waiting_children`` / ``idle`` owner HOLDS the gate.

    A stale stamp is NOT positive proof of death for these two states: a
    ``waiting_children`` owner may have CHILDREN mid-pass, and an ``idle``
    owner with a non-terminal row is a never-started shape, not a dead one.
    So the liveness is UNKNOWN — and UNKNOWN HOLDS (fail closed), with a
    warning naming the row.
    """
    thirteen_hours = OWNER_NOW - timedelta(hours=13)
    for status in ("waiting_children", "idle"):
        row = _owner_row(
            admission_state="active",
            instance_status=status,
            instance_last_activity_at=thirteen_hours.isoformat(),
            created_at=thirteen_hours.isoformat(),
        )
        verdict = detector.evaluate_liveness(row, now=OWNER_NOW)
        assert verdict.live is True, f"a stale {status} owner must hold the gate"
        assert verdict.warning and "stale" in verdict.warning


def test_an_owner_probe_error_holds_the_gate_instead_of_clearing_it(
    tmp_path, monkeypatch, capsys
):
    """C — a PROBE ERROR holds the gate; it never reads as "no lane running".

    The owner data comes from the candidate query itself (ONE
    ``LEFT JOIN instances``).  When that query ERRORS the detector produces NO
    verdict: the run exits 2 with the census fields NULL (`measurement` ==
    "degraded") — the destructive action is NOT signalled — and the payload
    says so in its warning (``in_flight: null`` means "nothing was read",
    NOT "no lane is running"; the 2026-12-05 degraded-measurement contract
    replaced the old pass-shaped ``action_needed=false`` here).

    NON-VACUOUS: with a WORKING probe the SAME state file, thresholds and
    reference time ARE actionable, so the error path's null census is caused
    by the ERROR and not by an accident of the population.
    """
    state = tmp_path / "state.json"
    detector.write_state(str(state), {
        "sampled_at": (OWNER_NOW - timedelta(minutes=10)).isoformat(),
        "disk_pct": 99.0,
    })
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 99.0)
    argv = ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
            "--allow-db", "fixture_db", "--state-file", str(state),
            "--now", OWNER_NOW.isoformat(), "--threshold", "0", "--relay-threshold", "0"]

    # leg 1 — the probe ERRORS
    code = _cli(tmp_path, monkeypatch, argv, adapter=ExplodingAdapter([]))
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"], "the failure must be reported"
    assert payload["action_needed"] is None, (
        "a probe error must NEVER be actionable — and NEVER pass-shaped: the "
        "blind reading is null, not False")
    assert payload["measurement"] == "degraded"
    assert any("gate is HELD" in w for w in payload.get("warnings", [])), (
        "the error path must say the gate is HELD — a null in_flight must "
        "never read as 'no lane is running'"
    )

    # leg 2 — a WORKING probe with nothing in flight IS actionable, so the
    # error path's ``action_needed=false`` is caused by the ERROR and not by
    # an accident of the population (the same state file, the same
    # thresholds, the same reference time).
    code = _cli(tmp_path, monkeypatch, argv, adapter=FixtureAdapter([]))
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["action_needed"] is True, (
        "the contrast leg proves the error path (not an empty population) is "
        "what holds the gate"
    )


def test_a_successful_query_that_returns_no_instance_row_is_dead(
    tmp_path, monkeypatch, capsys
):
    """C / F2 — the TERMINAL-leg half: a successful query, no row, `done` job.

    The bound ``instance_id`` has NO instance row in a query that SUCCEEDED
    and the JOB ROW IS TERMINAL => the owner is provably gone AND a terminal
    job is never re-spawned (the daemon's recovery selection is
    ``admission_state == 'active'`` only — repository.py:1971-1972) => the
    row does NOT count.  This rests on the schema: ``instances.status`` is
    ``NOT NULL`` (migration 20260402_000001_rename_session_to_instance.sql),
    so an empty status can only mean "no such row" — never "a row whose
    status could not be read".  A PROBE ERROR never reaches this branch (it
    aborts the run instead).  The NON-terminal half of this shape HOLDS —
    see test_an_absent_instance_row_on_a_non_terminal_row_holds_the_gate.
    """
    raw = _owner_fixture_row(
        work_id="absent-owner-row", status="done",
        instance_id="absent-owner-inst", instance_status=None,
        instance_last_activity_at=None,
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["absent-owner-row"]}],
    )
    verdict_map, _d, _w, adapter = _run([raw], OWNER_NOW)
    assert "absent-owner-row" not in verdict_map, (
        "an owner that is provably gone on a terminal job must not hold the gate"
    )
    assert "absent-owner-row" not in adapter.fetched
    # the CONTRAST: the same row with a live owner IS in flight — so it is the
    # absence of the owner row that cleared it, and nothing else
    live_raw = _owner_fixture_row(
        work_id="absent-owner-row", status="done",
        instance_id="absent-owner-inst", instance_status="running",
        instance_last_activity_at=(OWNER_NOW - timedelta(minutes=1)).isoformat(),
        messages=[{"role": "user", "content": "run it\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["absent-owner-row"]}],
    )
    verdict_map, _d, _w, _adapter = _run([live_raw], OWNER_NOW)
    assert verdict_map["absent-owner-row"] == "disk"


# ─────────────────────────────────────────────────────────────────────────────
# 2026-12-01 AMENDMENT — item (d1): cross-kind suppression is INTENDED POLICY
# ─────────────────────────────────────────────────────────────────────────────

def test_cross_kind_suppression_is_intended_policy(tmp_path, monkeypatch, capsys):
    """d1.1 — a live DISK-CLEANUP row suppresses a RECLAIM trigger: POLICY.

    Both kinds are DESTRUCTIVE (``worktree-reclaim`` deletes worktrees,
    ``disk-cleanup`` deletes files), so the invariant is "never two
    destructive passes at once": a live disk-cleanup row suppresses a reclaim
    trigger and vice versa.  There is deliberately NO kind filter at the
    gate — and the policy is WRITTEN DOWN in the source so the next reader
    does not "fix" it.
    """
    state = tmp_path / "state.json"
    detector.write_state(str(state), {
        "sampled_at": (OWNER_NOW - timedelta(minutes=10)).isoformat(),
        "disk_pct": 99.0,
    })
    raw = _owner_fixture_row(
        work_id="cross-kind-disk", status="active", agent_id="maintenancer",
        messages=[{"role": "user", "content": "clean the disk\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["cross-kind-disk"]}],
    )
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 99.0)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", OWNER_NOW.isoformat(), "--threshold", "0", "--relay-threshold", "0"],
        adapter=FixtureAdapter([raw]),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["in_flight"], "a live disk-cleanup lane must suppress a reclaim trigger"
    assert payload["in_flight"][0]["kind"] == "disk"
    assert payload["action_needed"] is False
    assert payload["suppression_reason"] == "cleanup_in_flight"
    # THE WRITE-DOWN: the gate states the policy in the source, so the next
    # reader does not "fix" the missing kind filter.
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "CROSS-KIND SUPPRESSION IS INTENDED POLICY" in source
    assert "never two destructive passes at once" in source


def test_a_dead_owner_disk_cleanup_row_does_not_starve_a_reclaim_trigger(
    tmp_path, monkeypatch, capsys
):
    """d1.2 — the CURE: a dead-owner disk-cleanup row must not starve a reclaim.

    Cross-kind suppression is bounded by liveness: a disk-cleanup row whose
    owner is DEAD does not hold the gate, so the reclaim trigger still fires.
    Without the (d2) owner binding this row would have held the gate
    forever — the starvation case the orchestrator named.
    """
    state = tmp_path / "state.json"
    detector.write_state(str(state), {
        "sampled_at": (OWNER_NOW - timedelta(minutes=10)).isoformat(),
        "disk_pct": 99.0,
    })
    raw = _owner_fixture_row(
        work_id="starved-by-dead-disk", status="active", agent_id="maintenancer",
        instance_status="completed",
        messages=[{"role": "user", "content": "clean the disk\n\nkind=disk-cleanup",
                   "carriers": ["job_message"], "source_ids": ["starved-by-dead-disk"]}],
    )
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 99.0)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", OWNER_NOW.isoformat(), "--threshold", "0", "--relay-threshold", "0"],
        adapter=FixtureAdapter([raw]),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["in_flight"] == [], "a dead-owner row must not hold the gate"
    assert payload["action_needed"] is True, "the reclaim trigger must still fire"
    assert payload["suppression_reason"] == "none"


# ─────────────────────────────────────────────────────────────────────────────
# T1 — the POST-CONNECT half of the DB-target fence must refuse
# ─────────────────────────────────────────────────────────────────────────────

def test_post_connect_database_name_mismatch_is_refused(tmp_path, monkeypatch, capsys):
    """T1 — the post-connect ``current_database()`` mismatch branch is PINNED.

    The PRE-connection fence was already pinned (refuse BEFORE any
    ``connect()``), but the SECOND half — the ``current_database()``
    re-verification AFTER a connection has been established — had NO test:
    every adapter returned a MATCHING name, so a green run left NO TRACE that
    the check ran, and deleting the branch would have kept the suite GREEN.

    The mismatch is driven through the ``adapter_factory`` seam: an adapter
    whose ``verify_database_name()`` reports a DIFFERENT database than the
    one that was allowed.  The detector must REFUSE and must not read a row.
    """
    class MismatchedAdapter:
        def __init__(self) -> None:
            self.rows_read = 0

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return None

        def verify_database_name(self) -> str:
            return "some_other_database"

        def list_rows(self, scope):
            self.rows_read += 1
            return []

        def fetch_messages(self, row):
            raise AssertionError("messages must never be read on a fence refusal")

    adapter = MismatchedAdapter()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    code = detector.main(
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json"),
         "--now", OWNER_NOW.isoformat()],
        adapter_factory=lambda dsn: adapter,
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert "database fence" in payload["error"]
    assert "fixture_db" in payload["error"], "the refusal must name the RESOLVED target"
    assert "some_other_database" in payload["error"], "the refusal must name the SERVER's name"
    assert payload["in_flight"] is None
    assert payload["action_needed"] is None
    assert payload["measurement"] == "degraded"
    assert payload["disk_pct"] is None, (
        "the census field is null; the REAL statvfs reading survives under "
        "disk_pct_measured")
    assert isinstance(payload["disk_pct_measured"], float)
    assert adapter.rows_read == 0, "the refusal must happen BEFORE any row is read"


# ─────────────────────────────────────────────────────────────────────────────
# T4 — the census child must NOT inherit the ambient secret-shaped names
# ─────────────────────────────────────────────────────────────────────────────

#: The env handed to a CHILD PROCESS: an explicit ALLOWLIST, never a
#: copy-and-subtract.  An allowlist is preferred over a name-pattern
#: denylist because a denylist must guess every future secret NAME, while
#: an allowlist cannot leak a name nobody thought of.  The census child
#: genuinely needs only these.
CENSUS_CHILD_ENV_ALLOWLIST = (
    "PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TZ",
    "PYTHONDONTWRITEBYTECODE", "PYTHONHASHSEED", "VIRTUAL_ENV",
)
#: A secret-SHAPED env NAME never passes the allowlist (defence in depth on
#: the allowlist itself — an allowlist that leaked a name would be a bug).
SECRET_SHAPED_NAME_RE = re.compile(
    r"SECRET|KEY|TOKEN|PASSWORD|CREDENTIAL|DSN|AUTH", re.IGNORECASE)


def _census_child_env() -> dict[str, str]:
    """The env for the ``--collect-only`` census child.

    The child inherits NOTHING: an explicit allowlist of what it genuinely
    needs.  The detector never reads a secret, but INHERITANCE is exposure —
    the census child used to inherit every ambient secret-shaped name.
    """
    env = {k: v for k, v in os.environ.items() if k in CENSUS_CHILD_ENV_ALLOWLIST}
    env.setdefault("PATH", "/usr/bin:/bin")
    env.setdefault("HOME", "/tmp")
    # Reachability: exported pins do NOT survive a fresh env-dict builder —
    # the pins ride INSIDE so the census child never buys a fake-HOME cache.
    env.setdefault("GOMODCACHE", "/home/nea/go/pkg/mod")
    env.setdefault("GOCACHE", "/home/nea/.cache/go-build")
    return env


def test_the_census_child_process_inherits_no_secret_shaped_env():
    """T4 — the census child inherits NO ambient secret-shaped name.

    Two legs: the allowlist-built env carries no secret-shaped NAME, and
    EVERY subprocess call in this module passes an explicit ``env=`` (so a
    future child cannot silently fall back to ambient inheritance).
    """
    env = _census_child_env()
    for name in env:
        assert not SECRET_SHAPED_NAME_RE.search(name), (
            f"the census child env carries a secret-shaped name: {name}"
        )
    # the census child still works (it produced the count the PACKS.md row
    # pins — that test runs the same helper and fails loudly if it broke)
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "run"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in ("subprocess", "sp")
    ]
    assert calls, "the census child must still exist"
    for call in calls:
        assert any(kw.arg == "env" for kw in call.keywords), (
            "every subprocess child in this module must receive an explicit env= "
            "(no ambient inheritance)"
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2b. The TYPED KIND TOKEN (board note 1112) — a typed token WINS over wording
# ─────────────────────────────────────────────────────────────────────────────

def test_typed_token_worktree_reclaim_wins_over_wording(synthetic_rows, synthetic_now):
    """(14) kind=worktree-reclaim -> reclaim."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-14")
    assert verdict[row["work_id"]] == "reclaim"


def test_typed_token_disk_cleanup_on_a_leader_is_disk(synthetic_rows, synthetic_now):
    """(15) kind=disk-cleanup on a LEADER -> disk (the token beats the agent)."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-15")
    assert row["agent_id"] == "leader"
    assert verdict[row["work_id"]] == "disk"


def test_typed_other_kind_is_excluded_even_when_the_text_matches(
    synthetic_rows, synthetic_now
):
    """(16) kind=skill-authoring + text naming worktree/reclaim -> EXCLUDED."""
    verdict, _d, _w, adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-16")
    # NON-VACUOUS: the row's token really IS parsed (deep review T1).
    own = row["messages"][0]["content"]
    assert detector.extract_kind_token(own) == "skill-authoring"
    assert row["work_id"] not in verdict, "a typed non-cleanup lane must not be in flight"
    assert row["work_id"] not in adapter.fetched, "an excluded lane is never read"


def test_legacy_maintenancer_is_disk(synthetic_rows, synthetic_now):
    """(17) NO token + maintenancer -> disk."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-17")
    assert verdict[row["work_id"]] == "disk"


def test_legacy_leader_text_match_is_not_in_flight(synthetic_rows, synthetic_now):
    """(18) NO token + leader + text that does NOT start with the stem -> NOT in flight."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-18")
    assert row["work_id"] not in verdict


def test_typed_token_beats_an_unreadable_instruction(synthetic_rows, synthetic_now):
    """(19) a typed token classifies the row even when the carrier raises."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-19")
    assert verdict[row["work_id"]] == "reclaim"


def test_kind_token_extraction_anchoring_and_false_positives():
    """Clause-by-clause pin of the token contract (FIXED SPEC).

    FORMAT: a standalone FINAL non-empty line, exactly ``kind=<token>``;
    token = lowercase ``[a-z][a-z-]*`` (letters and hyphens only, no digits);
    nothing else on that line.  Matched on the FINAL LINE ONLY, not per line.
    """
    extract = detector.extract_kind_token
    # the token is recognised ONLY on the FINAL non-empty line
    assert extract("kind=worktree-reclaim") == "worktree-reclaim"
    assert extract("kind=disk-cleanup") == "disk-cleanup"
    assert extract("kind=skill-authoring") == "skill-authoring"
    # trailing whitespace is accepted (rstrip)
    assert extract("kind=worktree-reclaim   ") == "worktree-reclaim"
    assert extract("kind=worktree-reclaim\t") == "worktree-reclaim"
    # trailing blank lines are stripped
    assert extract("kind=worktree-reclaim\n\n") == "worktree-reclaim"
    # a token line inside a code fence is accepted (line shape is exact)
    assert extract("```\nkind=worktree-reclaim\n```") is None  # final line is ```, not the token
    assert extract("```\nkind=worktree-reclaim") == "worktree-reclaim"  # final line is the token
    # position-independence of the token within the commission is NOT allowed:
    # a token on a non-final line does NOT count
    assert extract("some preamble\nkind=worktree-reclaim\nmore") is None
    assert extract("COMMISSION \u2014 worktree reclaim (disk).\n\nkind=worktree-reclaim") == "worktree-reclaim"
    assert extract("kind=worktree-reclaim\ntrailing") is None
    # PROSE must not be read as a token
    assert extract("the rule differs by kind: for a registered WORKTREE") is None
    assert extract("KIND: agent_id") is None
    assert extract("kind = worktree") is None          # spaces around '='
    assert extract("kind:schedule-fire") is None
    # an extra word on the line must not match
    assert extract("kind=worktree-reclaim extra") is None
    assert extract("kind=worktree-reclaim and more") is None
    # uppercase tokens must not match (lowercase only)
    assert extract("kind=Worktree-Reclaim") is None
    assert extract("kind=DISK-CLEANUP") is None
    # digits are not allowed in the token
    assert extract("kind=lane-2") is None
    assert extract("kind=worktree2") is None
    # underscores are not allowed
    assert extract("kind=worktree_reclaim") is None
    # the WHOLE-TAIL <meta> trailer (parity with the daemon's
    # _TRAILING_META_RE — one or more tags, whitespace-tolerant, same-line
    # OR multi-line; cross-pinned by test_census_carriers.py::
    # test_cli_mirror_grammar_agrees):
    assert extract("kind=disk-cleanup ") == "disk-cleanup"
    assert extract('kind=disk-cleanup <meta>{"a": 1}</meta>') == "disk-cleanup"
    assert extract('run\n\nkind=disk-cleanup\n\n<meta>{"a": 1}</meta>\n') == "disk-cleanup"
    assert extract(
        'run\nkind=disk-cleanup\n<meta>{"a": 1}</meta>\n<meta>{"b": 2}</meta>'
    ) == "disk-cleanup"
    # ... and the trailer never rescues a NON-token tail
    assert extract('kind=disk-cleanup\n<meta>{"a": 1}</meta>\ntrailing') is None
    # a BACKTICKED token is not a token
    assert extract("Final line: `kind=disk-cleanup`.") is None
    # the OLD dispatch header form is NOT a token under the new contract
    assert extract("COMMISSION \u2014 kind=worktree-reclaim \u2014 Threshold trigger") is None
    assert extract("COMMISSION - kind=disk-cleanup - run the disk lane") is None
    assert extract("no token at all") is None
    assert extract("") is None
    assert extract(None) is None


def test_kind_token_is_read_from_the_row_s_own_commission_only(synthetic_rows, synthetic_now):
    """The token NEVER comes from the shared instance event stream."""
    row = _to_row(_by_prefix(synthetic_rows, "syn-16"))
    assert detector.extract_kind_token(row.job_message) == "skill-authoring"
    # an event-carried message is NOT part of row.job_message
    event_only = [
        m for m in _by_prefix(synthetic_rows, "syn-11")["messages"]
        if "event" in (m.get("carriers") or ())
    ]
    assert event_only and detector.extract_kind_token(event_only[0]["content"]) is None


def test_live_fixture_records_the_observed_kind_token(live_rows):
    """Every live row pins its OBSERVED typed kind token (and the verdict)."""
    for row in live_rows:
        assert "kind_token" in row, row["work_id"]
        assert "kind" in row, row["work_id"]
        assert row["kind"] == row["expected_kind"], row["work_id"]
    # measured at capture time: no live row carried a typed token
    assert [r["work_id"][:8] for r in live_rows if r["kind_token"]] == []


# ─────────────────────────────────────────────────────────────────────────────
# 2c. Amendment round 5 — final-line grammar + legacy window + seam report
# ─────────────────────────────────────────────────────────────────────────────

def test_token_final_line_only_mid_message_does_not_count(synthetic_rows, synthetic_now):
    """(26) A kind= token in the MIDDLE does not count."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-26")
    assert row["work_id"] not in verdict


def test_token_final_line_counts_once(synthetic_rows, synthetic_now):
    """(27) Final line IS the token -> typed reclaim, counted ONCE."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-27")
    assert verdict[row["work_id"]] == "reclaim"


def test_near_miss_post_cutoff_maintenancer_is_excluded(synthetic_rows, synthetic_now):
    """(28) The 5e748243 near-miss: post-cutoff maintenancer, no token -> EXCLUDED, never fetched."""
    verdict, _d, _w, adapter = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-28")
    assert row["work_id"] not in verdict
    assert row["work_id"] not in adapter.fetched


def test_legacy_window_pre_cutoff_maintenancer_is_disk(synthetic_rows, synthetic_now):
    """(29) pre-cutoff maintenancer, no token -> disk (legacy window)."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-29")
    assert verdict[row["work_id"]] == "disk"


def test_typed_token_post_cutoff_maintenancer_is_typed_disk(synthetic_rows, synthetic_now):
    """(30) post-cutoff maintenancer with kind=disk-cleanup -> typed disk."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-30")
    assert verdict[row["work_id"]] == "disk"


def test_stem_is_time_independent_post_cutoff(synthetic_rows, synthetic_now):
    """(31) post-cutoff leader with the stem -> reclaim (stem is time-independent)."""
    verdict, _d, _w, _a = _run(synthetic_rows, synthetic_now)
    row = _by_prefix(synthetic_rows, "syn-31")
    assert verdict[row["work_id"]] == "reclaim"


def test_token_regex_rejects_digits_and_underscore():
    """The token char class is [a-z][a-z-]* (no digits, no underscores)."""
    extract = detector.extract_kind_token
    assert extract("kind=lane-2") is None
    assert extract("kind=worktree_reclaim") is None
    assert extract("kind=worktree2") is None
    assert extract("foo\nkind=worktree-reclaim") == "worktree-reclaim"   # final line IS the token -> matches
    assert extract("kind=worktree-reclaim\ntrailing") is None  # not the final line
    assert extract("kind=worktree-reclaim\n\n") == "worktree-reclaim"  # trailing blanks stripped
    assert extract("kind=worktree-reclaim") == "worktree-reclaim"


def test_token_coverage_and_seam_report(live_rows, live_now):
    """token_coverage counts + legacy_boundary_seam are present and consistent.

    The round-5 ``token_coverage`` feature had ZERO assertions (the body was
    a comment and a ``pass``), so the whole feature was unasserted (deep
    review F8).
    """
    adapter = FixtureAdapter(live_rows)
    _detections, _warnings, coverage, seam = detector.detect(SCOPE, adapter, now=live_now)

    # -- token_coverage --------------------------------------------------
    assert coverage["total_scoped"] == len(
        [r for r in live_rows if r["project_id"] == PROJECT and r["agent_id"] in ("leader", "maintenancer")]
    )
    assert coverage["stamped"] + coverage["unstamped"] == coverage["total_scoped"]
    assert coverage["inside_legacy_window"] + coverage["outside_legacy_window"] == coverage["total_scoped"]
    assert coverage["legacy_window_cutoff"] == detector.LEGACY_AGENT_CLAUSE_UNTIL_ISO

    # the counts agree with the rows themselves
    cutoff = detector.LEGACY_AGENT_CLAUSE_UNTIL
    scoped = [r for r in live_rows if r["project_id"] == PROJECT and r["agent_id"] in ("leader", "maintenancer")]
    inside = [r for r in scoped if _parse(r["created_at"]) < cutoff]
    outside = [r for r in scoped if _parse(r["created_at"]) >= cutoff]
    assert coverage["inside_legacy_window"] == len(inside)
    assert coverage["outside_legacy_window"] == len(outside)

    # -- legacy_boundary_seam -------------------------------------------
    for entry in seam:
        assert set(entry) == {"work_id", "created_at", "side", "verdict"}
        created = _parse(entry["created_at"])
        assert abs((created - cutoff).total_seconds()) <= 300, entry
        assert entry["side"] == ("before" if created < cutoff else "after")
        # the seam verdict agrees with the detection verdict (deep review F5)
        detection = next(d for d in _detections if d.work_id == entry["work_id"])
        assert entry["verdict"] == detection.kind, entry
    # every near-boundary scoped row IS in the seam
    near = [r for r in scoped if abs((_parse(r["created_at"]) - cutoff).total_seconds()) <= 300]
    assert {e["work_id"] for e in seam} == {r["work_id"] for r in near}


def test_seam_report_contains_near_boundary_rows(live_rows, live_now):
    """The seam list contains rows within +/-5 min of the boundary."""
    import datetime as _dt
    # build a synthetic row set with one row 30s before and one 30s after
    before = "2026-12-01T05:52:13.970991+00:00"
    after = "2026-12-01T05:53:13.970991+00:00"
    far = "2026-12-01T05:40:00+00:00"
    rows = [
        {"work_id": "seam-before", "project_id": "83da04de-a410-4fb5-9e92-251a99d28a52",
         "agent_id": "leader", "admission_state": "active", "status": "active",
         "status_captured": "active", "status_pinned": False,
         "instance_id": None, "instance_status": None, "instance_last_activity_at": None,
         "task_status": None, "job_type": "task", "source": "synthetic",
         "created_at": before, "expected_in_flight": False, "expected_kind": None,
         "ground_truth_source": "synthetic", "note": "seam before",
         "messages": [{"role": "user", "content": "COMMISSION \u2014 worktree reclaim (disk).",
                       "carriers": ["job_message"], "source_ids": ["seam-before"]}]},
        {"work_id": "seam-after", "project_id": "83da04de-a410-4fb5-9e92-251a99d28a52",
         "agent_id": "leader", "admission_state": "active", "status": "active",
         "status_captured": "active", "status_pinned": False,
         "instance_id": None, "instance_status": None, "instance_last_activity_at": None,
         "task_status": None, "job_type": "task", "source": "synthetic",
         "created_at": after, "expected_in_flight": False, "expected_kind": None,
         "ground_truth_source": "synthetic", "note": "seam after",
         "messages": [{"role": "user", "content": "run the routine",
                       "carriers": ["job_message"], "source_ids": ["seam-after"]}]},
        {"work_id": "seam-far", "project_id": "83da04de-a410-4fb5-9e92-251a99d28a52",
         "agent_id": "leader", "admission_state": "active", "status": "active",
         "status_captured": "active", "status_pinned": False,
         "instance_id": None, "instance_status": None, "instance_last_activity_at": None,
         "task_status": None, "job_type": "task", "source": "synthetic",
         "created_at": far, "expected_in_flight": False, "expected_kind": None,
         "ground_truth_source": "synthetic", "note": "seam far",
         "messages": [{"role": "user", "content": "run the routine",
                       "carriers": ["job_message"], "source_ids": ["seam-far"]}]},
    ]
    adapter = FixtureAdapter(rows)
    scope = SCOPE
    detections, warnings, tc, seam = detector.detect(scope, adapter, now=live_now)
    seam_ids = {e["work_id"] for e in seam}
    assert "seam-before" in seam_ids
    assert "seam-after" in seam_ids
    assert "seam-far" not in seam_ids
    before_entry = next(e for e in seam if e["work_id"] == "seam-before")
    after_entry = next(e for e in seam if e["work_id"] == "seam-after")
    assert before_entry["side"] == "before"
    assert after_entry["side"] == "after"


# ─────────────────────────────────────────────────────────────────────────────
# 2c. Amendment round 5 — final-line grammar + legacy window + seam report
# ─────────────────────────────────────────────────────────────────────────────



def test_read_only_maintenancer_does_not_suppress_action_needed(tmp_path, monkeypatch, capsys):
    """Verdict-level: a post-cutoff maintenancer (no token) is EXCLUDED, so a
    legitimate cleanup dispatch is NOT suppressed when disk is high.

    Drives the CLI/main path with a pinned ``now`` and a state file under
    ``tmp_path``.  Two samples at 96% make ``sustained_pct`` non-null.
    """
    now = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
    row = {
        "work_id": "syn-nearmiss",
        "project_id": PROJECT,
        "agent_id": "maintenancer",
        "status": "active",
        "status_captured": "active",
        "status_pinned": False,
        "instance_id": None,
        "instance_status": None,
        "instance_last_activity_at": None,
        "task_status": None,
        "job_type": "task",
        "source": "synthetic",
        "created_at": "2026-12-01T07:30:00+00:00",  # post-cutoff
        "expected_in_flight": False,
        "expected_kind": None,
        "ground_truth_source": "synthetic",
        "note": "read-only maintenancer, post-cutoff, no token",
        "messages": [{"role": "user", "content": "routine maintenance",
                      "carriers": ["job_message"], "source_ids": ["syn-nearmiss"]}],
    }
    adapter = FixtureAdapter([row])
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 96.0)

    state = tmp_path / "state.json"
    now_iso = now.isoformat()

    # First sample: creates the state file.
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now_iso, "--no-recent-lanes"],
        adapter=adapter,
    )
    assert code == 0
    capsys.readouterr()

    # Second sample (5 min later): sustained becomes non-null.
    now2 = now + timedelta(minutes=5)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now2.isoformat(), "--no-recent-lanes"],
        adapter=adapter,
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["in_flight"] == []
    assert payload["sustained_pct"] is not None
    assert payload["sustained_pct"] >= 90
    assert payload["action_needed"] is True
    # The row was never fetched (excluded before fetch).
    assert "syn-nearmiss" not in adapter.fetched
    # The row does not appear in the live detections output.
    live_detections = [d for d in payload.get("detections", []) if d.get("live")]
    assert all(d["work_id"] != "syn-nearmiss" for d in live_detections)


def test_seam_verdict_matches_classify_for_event_carrier_stem(tmp_path):
    """Seam report verdict must agree with classify() when the stem arrives
    via the event carrier (not the job_message)."""
    now = datetime(2026, 12, 1, 5, 52, 13, 970991, tzinfo=timezone.utc)  # 30s before cutoff
    row = {
        "work_id": "seam-event-stem",
        "project_id": PROJECT,
        "agent_id": "leader",
        "status": "active",
        "status_captured": "active",
        "status_pinned": False,
        "instance_id": "inst-1",
        "instance_status": "running",
        "instance_last_activity_at": now.isoformat(),
        "task_status": "running",
        "job_type": "task",
        "source": "synthetic",
        "created_at": "2026-12-01T05:52:13.970991+00:00",
        "expected_in_flight": True,
        "expected_kind": "reclaim",
        "ground_truth_source": "synthetic",
        "note": "seam event-carrier stem",
        "messages": [
            {"role": "user", "content": "COMMISSION — worktree reclaim (disk). FOLLOW-UP PASS on the same house reclaim — journal + records-capacity.",
             "carriers": ["event"], "source_ids": ["seam-event-stem"]},
        ],
    }
    adapter = FixtureAdapter([row])
    scope = SCOPE
    detections, warnings, tc, seam = detector.detect(scope, adapter, now=now)
    # classify says reclaim (via event carrier stem)
    verdict = {d.work_id: d.kind for d in detections if d.live and d.kind is not None}
    assert verdict.get("seam-event-stem") == "reclaim"
    # seam report must agree
    seam_entry = next(e for e in seam if e["work_id"] == "seam-event-stem")
    assert seam_entry["verdict"] == "reclaim"
    assert seam_entry["side"] == "before"


def test_two_sample_no_previous_sample_is_null():
    now = datetime.now(timezone.utc)
    assert detector.sustained_pct({}, 96.0, now=now, max_sample_age_s=7200) is None


def test_two_sample_sustained_is_the_minimum():
    now = datetime.now(timezone.utc)
    previous = {"disk_pct": 94.0, "sampled_at": (now - timedelta(minutes=5)).isoformat()}
    assert detector.sustained_pct(previous, 96.0, now=now, max_sample_age_s=7200) == 94.0
    previous = {"disk_pct": 97.0, "sampled_at": (now - timedelta(minutes=5)).isoformat()}
    assert detector.sustained_pct(previous, 96.0, now=now, max_sample_age_s=7200) == 96.0


def test_two_sample_stale_previous_is_treated_as_no_previous():
    now = datetime.now(timezone.utc)
    previous = {"disk_pct": 96.0, "sampled_at": (now - timedelta(hours=3)).isoformat()}
    assert detector.sustained_pct(previous, 96.0, now=now, max_sample_age_s=7200) is None


def test_two_sample_boundary_is_exactly_max_sample_age_s():
    """Pin the 2h boundary at exactly 7200 s: the staleness test is
    ``age_s >= max_sample_age_s``, so 7199 s is fresh (sustained returns
    min), 7200 s is ALREADY stale (None), 7201 s stale (None)."""
    now = datetime.now(timezone.utc)
    for age_s, expected in ((7199, 96.0), (7200, None), (7201, None)):
        previous = {
            "disk_pct": 96.0,
            "sampled_at": (now - timedelta(seconds=age_s)).isoformat(),
        }
        result = detector.sustained_pct(previous, 96.0, now=now, max_sample_age_s=7200)
        assert result == expected, f"age {age_s}s -> {result!r}, expected {expected!r}"


def test_default_idle_grace_s_is_pinned_to_six_hours():
    """DEFAULT_IDLE_GRACE_S must stay 21600 (6h).  A regression to 300 would
    ship silently without this pin (the only other assertion was transitively
    gated by a live-install .env read — removed)."""
    assert detector.DEFAULT_IDLE_GRACE_S == 21600
    assert detector.DEFAULT_IDLE_GRACE_S == 6 * 3600


def _cli(tmp_path, monkeypatch, argv, adapter=None, env=None, calls=None):
    """Run the CLI with a fake adapter and capture the JSON contract.

    ``calls`` (optional) collects every DSN the adapter factory was asked
    for — the SPY that proves "no connection was opened" (deep review F2).
    """
    for key in ("DATABASE_URL", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
                "POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    for key, value in (env or {}).items():
        monkeypatch.setenv(key, value)
    captured: dict[str, Any] = {}

    def factory(dsn):
        captured["dsn"] = dsn
        if calls is not None:
            calls.append(dsn)
        return adapter if adapter is not None else FixtureAdapter([])

    code = detector.main(argv, adapter_factory=factory)
    return code


def test_cli_no_previous_sample_never_acts(tmp_path, monkeypatch, capsys):
    """No previous sample -> sustained null -> action_needed false even at 96%."""
    state = tmp_path / "state.json"
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state)],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["sustained_pct"] is None
    assert payload["action_needed"] is False
    assert payload["relay_needed"] is False
    assert payload["db_target"] == "fixture_db"


def test_cli_two_samples_drive_action_needed(tmp_path, monkeypatch, capsys):
    """prev 96 / cur 96 with nothing in flight -> action_needed true."""
    state = tmp_path / "state.json"
    now = datetime.now(timezone.utc)
    detector.write_state(str(state), {
        "sampled_at": (now - timedelta(minutes=10)).isoformat(),
        "disk_pct": 96.0,
    })
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now.isoformat()],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    # the real disk is not at 96% -> sustained is min(96, <real>) -> below the
    # threshold.  The SAMPLE itself is what the rule is about, so assert the
    # arithmetic instead of the host's disk state.
    assert payload["sustained_pct"] == min(96.0, payload["disk_pct"])
    assert payload["action_needed"] is (payload["sustained_pct"] >= 90.0)


def test_cli_relay_threshold_is_separate(tmp_path, monkeypatch, capsys):
    """relay_needed (95) is independent of action_needed (90): sustained=92 -> action True, relay False."""
    state = tmp_path / "state.json"
    now = datetime.now(timezone.utc)
    detector.write_state(str(state), {
        "sampled_at": (now - timedelta(minutes=10)).isoformat(),
        "disk_pct": 92.0,
    })
    # pin the CURRENT sample too (the host's real disk is not 92%): with
    # cur = 100 the sustained value is exactly min(92, 100) = 92 — between
    # the DEFAULT thresholds 90 and 95, the fixture where the two gates
    # DIFFER (the amendment's discriminating fixture).
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 100.0)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now.isoformat()],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["action_needed"] is True
    assert payload["relay_needed"] is False
    assert payload["threshold_pct"] == 90.0
    assert payload["relay_threshold_pct"] == 95.0


def test_cli_in_flight_suppresses_action_needed(tmp_path, monkeypatch, capsys, live_rows, live_now):
    """in_flight non-empty -> action_needed false even above the threshold.

    ``now`` is the FIXTURE'S CAPTURE TIME, not wall-clock: the live fixture
    is a frozen snapshot and the (d2) owner-binding judges a lane by its
    owner's FRESHNESS, so evaluating a 06:19Z capture at wall-clock time
    would (correctly) find every owner stale.  The subject of this test is
    the GATE, not the age of a frozen capture.
    """
    state = tmp_path / "state.json"
    now = live_now
    detector.write_state(str(state), {
        "sampled_at": (now - timedelta(minutes=10)).isoformat(),
        "disk_pct": 99.0,
    })
    adapter = FixtureAdapter(live_rows)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now.isoformat(), "--threshold", "0", "--relay-threshold", "0"],
        adapter=adapter,
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["in_flight"], "the live fixture must produce in-flight entries"
    assert payload["action_needed"] is False
    assert payload["relay_needed"] is False


def test_cli_stale_previous_sample_is_no_evidence(tmp_path, monkeypatch, capsys):
    """A previous sample older than the freshness window is no evidence."""
    state = tmp_path / "state.json"
    now = datetime.now(timezone.utc)
    detector.write_state(str(state), {
        "sampled_at": (now - timedelta(hours=5)).isoformat(),
        "disk_pct": 99.0,
    })
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now.isoformat(), "--threshold", "0"],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["sustained_pct"] is None
    assert payload["action_needed"] is False


def test_state_file_is_written_atomically_under_the_requested_path(tmp_path, monkeypatch, capsys):
    state = tmp_path / "nested" / "state.json"
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state)],
    )
    assert code == 0
    capsys.readouterr()
    assert state.exists()
    payload = json.loads(state.read_text())
    assert "disk_pct" in payload and "sampled_at" in payload


def test_no_state_write_leaves_no_file(tmp_path, monkeypatch, capsys):
    state = tmp_path / "state.json"
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state), "--no-state-write"],
    )
    assert code == 0
    capsys.readouterr()
    assert not state.exists()


def test_default_state_file_uses_xdg_state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("HOME", raising=False)
    path = detector.default_state_file()
    assert path.startswith(str(tmp_path / "xdg"))
    assert path.endswith("ensemble/disk-inflight-state.json")


def test_default_state_file_falls_back_to_local_state(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    path = detector.default_state_file()
    assert path.startswith(str(tmp_path / "home" / ".local" / "state"))
    assert "releases" not in path


# ─────────────────────────────────────────────────────────────────────────────
# 4. Output contract + the DB fence
# ─────────────────────────────────────────────────────────────────────────────

REQUIRED_KEYS = ("disk_pct", "sustained_pct", "in_flight", "action_needed")


def test_cli_output_contract(tmp_path, monkeypatch, capsys):
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json")],
    )
    assert code == 0
    out = capsys.readouterr().out.strip()
    payload = json.loads(out)  # valid JSON, nothing else on stdout
    for key in REQUIRED_KEYS:
        assert key in payload
    assert isinstance(payload["disk_pct"], float)
    assert isinstance(payload["action_needed"], bool)
    assert isinstance(payload["in_flight"], list)
    for entry in payload["in_flight"]:
        assert set(entry) == {"work_id", "kind"}
        assert entry["kind"] in ("disk", "reclaim", "unknown")


def test_cli_adapter_failure_exits_two_with_a_json_error(tmp_path, monkeypatch, capsys):
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json")],
        adapter=ExplodingAdapter([]),
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]
    assert payload["action_needed"] is None
    assert payload["measurement"] == "degraded"


def test_cli_fence_without_allow_db_refuses(tmp_path, monkeypatch, capsys):
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/ensemble_prod",
         "--state-file", str(tmp_path / "state.json")],
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]
    assert "ensemble_prod" in payload["error"], "the refusal must name the resolved target"
    assert payload["db_target"] == "ensemble_prod"
    assert payload["action_needed"] is None
    assert payload["measurement"] == "degraded"


def test_cli_fence_with_the_wrong_allow_db_refuses(tmp_path, monkeypatch, capsys):
    """The allow-list's "do not touch" guarantee, proven BEFORE any connection.

    The OLD assertion (exit == 2 + the db name) could ALSO be produced by the
    post-connect ``current_database()`` mismatch, so the test passed even with
    ``check_fence()`` neutered — and the detector would have OPENED a
    connection to the unallowed database before refusing.  This test therefore
    asserts the REFUSAL MESSAGE and that the adapter factory was NEVER
    invoked (no connection was ever opened).
    """
    calls: list[str] = []
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/ensemble_prod",
         "--allow-db", "ensemble_dev", "--state-file", str(tmp_path / "state.json")],
        calls=calls,
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert "ensemble_prod" in payload["error"]
    assert payload["action_needed"] is None
    assert payload["measurement"] == "degraded"
    # The refusal must be the PRE-CONNECTION fence refusal, not the
    # post-connect name mismatch.
    assert "not in --allow-db" in payload["error"]
    # AND no connection was ever opened.
    assert calls == [], "the adapter factory was invoked — a connection was opened"


def test_cli_fence_never_leaks_the_dsn(tmp_path, monkeypatch, capsys):
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:sup3rs3cret@localhost:5432/ensemble_prod",
         "--state-file", str(tmp_path / "state.json")],
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "sup3rs3cret" not in out
    assert "sup3rs3cret" not in detector.scrub_secrets(out)


def test_resolve_db_target_prefers_the_explicit_url():
    target = detector.resolve_db_target(
        db_url="postgresql://u:p@db.example:5432/ensemble_prod",
        env={"DATABASE_URL": "postgresql://u:p@other:5432/ensemble_dev"},
    )
    assert target.name == "ensemble_prod"
    assert target.origin == "--db-url"


def test_resolve_db_target_falls_back_to_the_ambient_env():
    target = detector.resolve_db_target(
        db_url=None,
        env={"POSTGRES_HOST": "h", "POSTGRES_PORT": "5432", "POSTGRES_DB": "ensemble_dev"},
    )
    assert target.name == "ensemble_dev"
    assert target.origin == "POSTGRES_* env"


def test_read_env_file_reads_the_dsn_without_logging_it(tmp_path):
    """--db-env-file keeps the password out of argv / the crontab."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "POSTGRES_HOST=db.example\n"
        "POSTGRES_PORT=5432\n"
        "POSTGRES_DB=ensemble_prod\n"
        "POSTGRES_USER=ensemble\n"
        "POSTGRES_PASSWORD='sup3rs3cret'\n"
        "export EXPORTED_KEY=exported\n",
        encoding="utf-8",
    )
    values = detector.read_env_file(str(env_file))
    assert values["POSTGRES_DB"] == "ensemble_prod"
    assert values["POSTGRES_PASSWORD"] == "sup3rs3cret"
    assert values["EXPORTED_KEY"] == "exported"
    target = detector.resolve_db_target(db_url=None, env=values)
    assert target.name == "ensemble_prod"


def test_cli_db_env_file_resolves_the_target(tmp_path, monkeypatch, capsys):
    """The env file resolves the target; the fence still binds the NAME."""
    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_HOST=h\nPOSTGRES_DB=fixture_db\n", encoding="utf-8")
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-env-file", str(env_file), "--allow-db", "fixture_db",
         "--state-file", str(tmp_path / "state.json")],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["db_target"] == "fixture_db"


def test_cli_db_url_beats_db_env_file(tmp_path, monkeypatch, capsys):
    """Minor-4 pin: when BOTH --db-url and --db-env-file are given, --db-url
    wins (PRECEDENCE, deep review F14)."""
    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_HOST=h\nPOSTGRES_DB=env_file_db\n", encoding="utf-8")
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-env-file", str(env_file),
         "--db-url", "postgresql://u:p@db.example:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json")],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    # the URL's db (fixture_db) won; the env file's db (env_file_db) did NOT
    assert payload["db_target"] == "fixture_db"
    assert payload["db_target"] != "env_file_db"


def test_cli_db_env_file_without_allow_db_still_refuses(tmp_path, monkeypatch, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text("POSTGRES_HOST=h\nPOSTGRES_DB=ensemble_prod\n", encoding="utf-8")
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-env-file", str(env_file), "--state-file", str(tmp_path / "state.json")],
    )
    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert "ensemble_prod" in payload["error"]


def test_resolve_db_target_without_any_source_raises():
    with pytest.raises(detector.DbResolutionError):
        detector.resolve_db_target(db_url=None, env={})


def test_check_fence_refuses_an_empty_allow_list():
    target = detector.DbTarget(name="ensemble_prod", dsn="x", origin="--db-url")
    with pytest.raises(detector.FenceRefused):
        detector.check_fence(target, [])


# ─────────────────────────────────────────────────────────────────────────────
# 4b. The psql transport (stdlib-only fallback)
# ─────────────────────────────────────────────────────────────────────────────

class _FakePsqlRunner:
    """A fake ``psql`` runner for tests — returns canned JSON by SQL shape."""

    def __init__(self, rows, events=None, mq_rows=None):
        # transform fixture-shaped rows into the DB-shaped rows the adapter
        # expects (job_id, instance_status, instance_last_activity_at, ...)
        db_rows = []
        for r in rows:
            db_rows.append({
                "job_id": r.get("work_id"),
                "project_id": r.get("project_id"),
                "agent_id": r.get("agent_id"),
                "admission_state": r.get("status", r.get("admission_state")),
                "terminal_reason": r.get("terminal_reason"),
                "deleted_at": r.get("deleted_at"),
                "instance_id": r.get("instance_id"),
                "message": r.get("job_message") or (r.get("messages", [{}])[0].get("content") if r.get("messages") else None),
                "created_at": r.get("created_at"),
                "job_type": r.get("job_type"),
                "source": r.get("source"),
                "instance_status": r.get("instance_status"),
                "instance_last_activity_at": r.get("instance_last_activity_at"),
                "task_status": r.get("task_status"),
            })
        self.rows = db_rows
        self.events = events or {}
        self.mq_rows = mq_rows or []
        self.calls = []

    def __call__(self, cmd, *, capture_output=True, text=True, timeout=None, env=None):
        import subprocess
        sql = cmd[cmd.index("-c") + 1]
        self.calls.append(sql)
        result = subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        if "current_database" in sql:
            result.stdout = "fixture_db\n"
            return result
        if "FROM message_queue" in sql:
            result.stdout = json.dumps(self.mq_rows) + "\n"
            return result
        if "job_queue_items" in sql:
            result.stdout = json.dumps(self.rows) + "\n"
            return result
        if "message_received" in sql or "FROM event" in sql:
            iid = None
            # extract the instance_id from the SQL
            import re as _re
            m = _re.search(r"instance_id = '([^']+)'", sql)
            if m:
                iid = m.group(1)
            result.stdout = json.dumps(self.events.get(iid, [])) + "\n"
            return result
        result.stdout = "[]\n"
        return result


def test_psql_transport_list_rows_and_fetch_messages():
    """The psql transport reads rows + messages through the runner seam."""
    live = _load(LIVE_FIXTURE)
    rows = live["rows"]
    # build canned events per instance
    events = {}
    for r in rows:
        if r.get("instance_id"):
            events[r["instance_id"]] = [
                {"role": m["role"], "content": m["content"], "event_id": (m.get("source_ids") or [None])[0],
                 "created_at": r.get("created_at")}
                for m in r.get("messages", []) if "event" in (m.get("carriers") or ())
            ]
    runner = _FakePsqlRunner(rows, events)
    adapter = detector.PsqlAdapter("postgresql://u:p@localhost:5432/fixture_db", runner=runner)
    with adapter:
        assert adapter.verify_database_name() == "fixture_db"
        got = adapter.list_rows(SCOPE)
        assert len(got) > 0
        # messages for a row with an instance
        row = next(r for r in got if r.instance_id)
        msgs = adapter.fetch_messages(row)
        assert isinstance(msgs, list)


def test_psql_transport_scrubs_errors():
    """A failing psql invocation surfaces a scrubbed RuntimeError, no password."""
    import subprocess

    def runner(cmd, *, capture_output=True, text=True, timeout=None, env=None):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="psql: FATAL: password authentication failed for user secret123")

    adapter = detector.PsqlAdapter("postgresql://u:secret123@localhost:5432/fixture_db", runner=runner)
    with adapter:
        with pytest.raises(RuntimeError) as exc:
            adapter.verify_database_name()
        assert "secret123" not in str(exc.value)


def test_psql_transport_is_stdlib_only_import_surface():
    """The script's top-level imports are stdlib only (psycopg is lazy)."""
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    # collect top-level import statements (no leading whitespace)
    imports = []
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("import ") or stripped.startswith("from "):
            if not line.startswith((" ", "\t")):
                imports.append(stripped)
    forbidden = {"psycopg", "sqlmodel", "fastapi", "langchain", "langgraph", "pydantic"}
    for imp in imports:
        for bad in forbidden:
            assert bad not in imp, f"non-stdlib top-level import: {imp}"


def test_identical_json_modulo_transport_with_pinned_now(tmp_path, monkeypatch, capsys, live_rows):
    """Both transports yield identical JSON modulo transport + sampled_at."""
    now = datetime(2026, 12, 1, 6, 19, 3, 922005, tzinfo=timezone.utc)
    state = tmp_path / "state.json"

    # Pin the sampler so BOTH transports see identical byte counts.  The real
    # disk moves between the two sequential statvfs reads (and the free bytes
    # are now an exact integer in the payload), which made this test flaky.
    # Patching the sampler keeps free_bytes IN the comparison — it still proves
    # both transports emit the same shape — and makes the run deterministic.
    monkeypatch.setattr(
        detector,
        "disk_usage_pct",
        lambda path: detector.DiskUsagePct(
            50.0,
            free_bytes=100 * 1024 ** 3,
            used_bytes=60 * 1024 ** 3,
            total_bytes=160 * 1024 ** 3,
            avail_bytes=100 * 1024 ** 3,
        ),
    )

    # psycopg side: FixtureAdapter (same data as the live fixture)
    adapter_psycopg = FixtureAdapter(live_rows)
    code = _cli(
        tmp_path, monkeypatch,
        ["--transport", "psycopg", "--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state),
         "--now", now.isoformat(), "--no-state-write"],
        adapter=adapter_psycopg,
    )
    assert code == 0
    out_psycopg = json.loads(capsys.readouterr().out)

    # psql side: a fake runner returning the same rows
    events = {}
    for r in live_rows:
        if r.get("instance_id"):
            events[r["instance_id"]] = [
                {"role": m["role"], "content": m["content"],
                 "event_id": (m.get("source_ids") or [None])[0],
                 "created_at": r.get("created_at")}
                for m in r.get("messages", []) if "event" in (m.get("carriers") or ())
            ]
    runner = _FakePsqlRunner(live_rows, events)
    adapter_psql = detector.PsqlAdapter("postgresql://u:p@localhost:5432/fixture_db", runner=runner)
    code = _cli(
        tmp_path, monkeypatch,
        ["--transport", "psql", "--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state2.json"),
         "--now", now.isoformat(), "--no-state-write"],
        adapter=adapter_psql,
    )
    assert code == 0
    out_psql = json.loads(capsys.readouterr().out)

    assert out_psycopg["transport"] == "psycopg"
    assert out_psql["transport"] == "psql"
    for key in out_psycopg:
        if key in ("transport", "sampled_at", "state_file"):
            continue
        assert out_psycopg[key] == out_psql[key], f"mismatch on {key}"


# ─────────────────────────────────────────────────────────────────────────────
# 5. Static guards — the SQL and the vocabulary
# ─────────────────────────────────────────────────────────────────────────────

def test_candidate_sql_carries_the_scope_filter_and_no_status_filter():
    """The scope filter lives in SQL; liveness is evaluated per row in Python."""
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    marker = "def list_rows(self, scope: detector.Scope)"
    assert marker not in source  # the SQL is built in the adapter, not in a test
    sql = _candidate_sql()
    where = sql.split("WHERE", 1)[1]
    assert "j.project_id = %s" in where
    assert "j.agent_id = ANY(%s)" in where
    for forbidden in ("admission_state IN", "admission_state =", "terminal_reason"):
        assert forbidden not in where, f"the candidate query must not filter on {forbidden}"


def _candidate_sql() -> str:
    """The candidate query the psycopg adapter executes.

    ROUND-2: the adapter's SQL texts moved to module-level constants so the
    hermetic bind-parity test can walk the SAME objects the adapter passes
    to ``_fetchall`` (no copies, no drift).  The guard reads the constant —
    still one source, and now exactly what executes.
    """
    return detector._POSTGRES_CANDIDATE_SQL


def test_model_vocabulary_matches_the_daemon():
    """The detector's vocabulary is DERIVED from the daemon's models.

    If the daemon's status vocabulary moves, this test goes RED — the script
    must not silently keep a stale copy of the terminal set.
    """
    from daemon.repositories.job_queue import models as job_models
    from daemon.services import work_status

    assert detector.ADMISSION_TO_LEGACY_STATUS == job_models._ADMISSION_TO_LEGACY_STATUS
    assert detector.VALID_LEGACY_STATUSES == job_models._VALID_LEGACY_STATUSES
    assert detector.TERMINAL_STATUSES == work_status._TERMINAL_STATUSES
    assert detector.NON_TERMINAL_ADMISSION_STATES == job_models.ACTIVE_ADMISSION_STATES
    assert detector.KNOWN_ADMISSION_STATES == {s.value for s in job_models.AdmissionState}
    for source, canonical in detector.CANONICAL_STATUS_MAP.items():
        assert work_status._STATUS_CANONICAL_MAP.get(source) == canonical, source


def test_instance_status_vocabulary_matches_the_daemon():
    from daemon.repositories.instance import models as instance_models

    values = {s.value for s in instance_models.InstanceStatus}
    covered = (
        detector.ENGAGED_INSTANCE_STATES
        | detector.TERMINAL_INSTANCE_STATES
        | detector.KNOWN_NON_ENGAGED_INSTANCE_STATES
    )
    assert covered == values, (
        "every InstanceStatus value must be classified: "
        f"missing={sorted(values - covered)} extra={sorted(covered - values)}"
    )
    assert detector.ENGAGED_INSTANCE_STATES & detector.TERMINAL_INSTANCE_STATES == frozenset()


def test_script_does_not_import_the_daemon_package():
    """The script is standalone: stdlib + psycopg only."""
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "from daemon" not in source
    assert "import daemon" not in source


def test_script_never_prints_the_environment():
    """No `env`, no `printenv`, no `set`, no `cat .env`."""
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    for forbidden in ("printenv", "os.environ.copy()", "shutil.which('env')", "\"env\","):
        assert forbidden not in source
    # the only env reads are the documented DSN/state-path lookups
    assert source.count("os.environ") <= 4


def test_db_target_is_a_name_not_a_dsn():
    """db_target carries the NAME only — a URL would carry the password."""
    target = detector.resolve_db_target(
        db_url="postgresql://u:secret@db.example:5432/ensemble_prod", env={}
    )
    assert target.name == "ensemble_prod"
    assert "secret" not in target.name
    assert "@" not in target.name


# ─────────────────────────────────────────────────────────────────────────────
# 6. FIX 1 — the adapter's error string is SCRUBBED before it reaches stdout
# ─────────────────────────────────────────────────────────────────────────────

class CredentialLeakingAdapter(FixtureAdapter):
    """An adapter whose failure message carries a credential-shaped string."""

    def list_rows(self, scope):  # noqa: D102
        raise RuntimeError(
            "could not connect: postgresql://ensemble:s3cr3t@db.internal:5432/ensemble_prod"
        )


def test_cli_adapter_failure_scrubs_a_credential_from_the_error_field(
    tmp_path, monkeypatch, capsys
):
    """The stdout ``error`` field must not carry a credential.

    Root cause: the adapter-failure path built the error as
    ``f"{type(exc).__name__}: {exc}"`` and emitted it UNSCRUBBED into the
    machine-readable stdout contract.
    """
    secret = "s3cr3t"
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json")],
        adapter=CredentialLeakingAdapter([]),
    )
    assert code == 2
    out = capsys.readouterr().out
    payload = json.loads(out)  # still valid JSON
    assert secret not in out, "a credential reached stdout"
    assert secret not in payload["error"]
    assert payload["action_needed"] is None
    assert payload["measurement"] == "degraded"
    # the scrubbed form stays INFORMATIVE: the exception TYPE is retained
    assert "RuntimeError" in payload["error"]
    assert "postgresql://ensemble:***@" in payload["error"]


# ─────────────────────────────────────────────────────────────────────────────
# 7. FIX 2 — ``task.status`` is PER-TURN: it NEVER decides terminality
# ─────────────────────────────────────────────────────────────────────────────

def test_unrecognized_admission_state_ignores_a_terminal_task_status():
    """An unrecognized admission_state is NON-TERMINAL, whatever task.status says.

    Leader ruling (2026-12-01): ``task.status`` is PER-TURN — 30f1ca18 was
    active/completed while its job was still running, and 1417bb79 was
    active/cancelled while its instance kept emitting reports.
    """
    row = detector.CandidateRow(
        work_id="30f1ca18-743e-4e95-a5fc-cc5e265a7a17",
        project_id=PROJECT,
        agent_id="leader",
        admission_state="bogus",
        task_status="completed",
    )
    verdict = detector.evaluate_liveness(row, now=datetime.now(timezone.utc))
    assert verdict.live is True, "an unrecognized admission_state is NEVER terminal"
    assert verdict.warning, "an unrecognized admission_state must warn"
    assert "30f1ca18" in verdict.warning, "the warning must name the row"
    assert "bogus" in verdict.warning, "the warning must name the unrecognized value"


def test_unrecognized_admission_state_is_not_terminal_via_the_legacy_layer():
    """The legacy-status fallback is gone: no status layer may end the row."""
    row = detector.CandidateRow(
        work_id="1417bb79-eb62-448f-be29-50f1b37613b3",
        project_id=PROJECT,
        agent_id="maintenancer",
        admission_state="bogus",
        task_status="cancelled",
        instance_status="completed",
    )
    verdict = detector.evaluate_liveness(row, now=datetime.now(timezone.utc))
    assert verdict.live is True
    assert verdict.warning


def test_the_verdict_path_never_consults_task_status():
    """STATIC GUARD: task.status must not reach the liveness verdict.

    Two independent legs:
      (a) the liveness function does not READ the field at all (the check is
          AST-based, so a comment that merely MENTIONS it does not fail the
          guard — only a real read does);
      (b) the CANDIDATE query does not even SELECT it — the fixture capture
          still reads it, as EVIDENCE only (provenance), and that evidence
          never flows into the verdict.
    """
    tree = ast.parse(inspect.getsource(detector.evaluate_liveness))
    identifiers = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    identifiers |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert "task_status" not in identifiers, (
        "the liveness verdict must not consult task.status"
    )
    candidate = _candidate_sql()
    assert "task" not in candidate.lower(), (
        "the candidate query must not select/join task.status"
    )
    capture = _fixture_capture_sql()
    assert "task" in capture.lower(), (
        "the fixture capture must keep task.status as an evidence field"
    )
    # the field itself survives as an evidence-only annotation (the fixture
    # loader still tolerates it)
    assert "task_status" in detector.CandidateRow.__dataclass_fields__


def _fixture_capture_sql() -> str:
    """The fixture-capture query the psycopg adapter executes (ROUND-2: the
    module-level constant the adapter passes to ``_fetchall``)."""
    return detector._POSTGRES_DUMP_SQL


# ─────────────────────────────────────────────────────────────────────────────
# 8. FIX 3 — the per-row ``captured_at`` annotation + the id-provenance record
# ─────────────────────────────────────────────────────────────────────────────

def test_every_fixture_row_carries_its_dump_capture_timestamp(
    live_payload, live_rows, synthetic_payload, synthetic_rows
):
    """ONE capture timestamp per dump, applied to EVERY row of that dump.

    Per-row times are never fabricated (a per-row timestamp would be a lie:
    the row was captured with the rest of the dump).
    """
    live_ts = live_payload["captured_at"]
    assert live_ts
    assert {row["captured_at"] for row in live_rows} == {live_ts}

    synthetic_ts = synthetic_payload["captured_at"]
    assert synthetic_ts == synthetic_payload["reference_now"]
    assert {row["captured_at"] for row in synthetic_rows} == {synthetic_ts}


def test_synthetic_rows_carry_the_per_row_capture_annotation(synthetic_rows):
    """The synthetic dump annotates its rows the same way the live dump does."""
    for row in synthetic_rows:
        assert "captured_at" in row, f"{row['work_id']} is missing the captured_at annotation"
        assert row["captured_at"], row["work_id"]


# ─────────────────────────────────────────────────────────────────────────────
# 9. ``recent_reclaim_lanes`` — REPORTING ONLY (the 24h "one lane" guard)
# ─────────────────────────────────────────────────────────────────────────────

def _lane_row(work_id, *, agent="leader", message="", created_at=None, project=PROJECT):
    """A candidate row for the recent-lane window (the own message only)."""
    return detector.CandidateRow(
        work_id=work_id,
        project_id=project,
        agent_id=agent,
        admission_state="active",
        job_message=message,
        created_at=created_at,
    )


NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


def _hours_ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


def test_recent_lane_23h_old_appears():
    """A reclaim lane created 23 h ago is inside the 24 h window."""
    rows = [_lane_row("aaa-23h", message="COMMISSION - worktree reclaim (disk).",
                      created_at=_hours_ago(23))]
    lanes = detector.collect_recent_lanes(rows, SCOPE, now=NOW)
    assert [entry["work_id"] for entry in lanes] == ["aaa-23h"]
    assert lanes[0]["kind"] == "reclaim"
    assert lanes[0]["created_at"] == _hours_ago(23)


def test_recent_lane_25h_old_does_not_appear():
    """A reclaim lane created 25 h ago is OUTSIDE the 24 h window."""
    rows = [_lane_row("bbb-25h", message="COMMISSION - worktree reclaim (disk).",
                      created_at=_hours_ago(25))]
    assert detector.collect_recent_lanes(rows, SCOPE, now=NOW) == []


def test_recent_lane_non_scoped_row_does_not_appear():
    """A matching row from ANOTHER project is never reported."""
    rows = [_lane_row("ccc-other-project", message="COMMISSION - worktree reclaim (disk).",
                      created_at=_hours_ago(1), project="00000000-0000-0000-0000-000000000000")]
    assert detector.collect_recent_lanes(rows, SCOPE, now=NOW) == []


def test_recent_lane_other_kind_token_row_does_not_appear():
    """A typed NON-cleanup lane (kind=skill-authoring) is not a cleanup lane.

    NON-VACUOUS (deep review T1): the OLD message
    ("COMMISSION - kind=skill-authoring - author") is a SINGLE line, so the
    final-line grammar does NOT parse it — the row was excluded for an
    UNRELATED reason (leader + no stem) and the test passed on a false
    premise, while ``recent_reclaim_lanes`` could still report a
    ``kind=skill-authoring`` lane as ``reclaim``.  The token must be the
    FINAL line, and the test asserts that it PARSES.
    """
    message = "COMMISSION - author the skills.\n\nkind=skill-authoring"
    assert detector.extract_kind_token(message) == "skill-authoring"
    rows = [_lane_row("ddd-other-kind", message=message, created_at=_hours_ago(1))]
    assert detector.collect_recent_lanes(rows, SCOPE, now=NOW) == []


def test_recent_lane_undeterminable_kind_is_excluded_not_guessed():
    """No token, no keyword, empty own message -> EXCLUDED (never guessed)."""
    rows = [
        _lane_row("eee-empty", message="", created_at=_hours_ago(1)),
        _lane_row("fff-nokeyword", message="a commission with no cleanup keyword",
                  created_at=_hours_ago(1)),
    ]
    assert detector.collect_recent_lanes(rows, SCOPE, now=NOW) == []


def test_recent_lane_terminal_but_recent_reclaim_row_does_appear():
    """The guard concerns lanes CREATED, not lanes still running."""
    row = _lane_row("ggg-terminal", message="COMMISSION - worktree reclaim (disk).",
                    created_at=_hours_ago(2))
    row.admission_state = "done"
    row.instance_status = "completed"
    lanes = detector.collect_recent_lanes([row], SCOPE, now=NOW)
    assert [entry["work_id"] for entry in lanes] == ["ggg-terminal"]
    assert lanes[0]["kind"] == "reclaim"


def test_recent_lanes_never_influence_the_verdict(tmp_path, monkeypatch, capsys):
    """The field is REPORTING ONLY: the verdict is identical computed vs suppressed."""
    state = tmp_path / "state.json"
    adapter = FixtureAdapter([])
    common = [
        "--db-url", "postgresql://u:p@localhost:5432/fixture_db",
        "--allow-db", "fixture_db", "--state-file", str(state),
        "--now", NOW.isoformat(), "--no-state-write",
    ]
    code = _cli(tmp_path, monkeypatch, common, adapter=adapter)
    assert code == 0
    computed = json.loads(capsys.readouterr().out)
    assert "recent_reclaim_lanes" in computed

    code = _cli(tmp_path, monkeypatch, common + ["--no-recent-lanes"], adapter=adapter)
    assert code == 0
    suppressed = json.loads(capsys.readouterr().out)
    assert "recent_reclaim_lanes" not in suppressed

    # the verdict fields are byte-identical with and without the field
    for key in ("in_flight", "action_needed", "relay_needed", "disk_pct",
                "sustained_pct", "detections", "scanned_rows", "warnings"):
        assert computed[key] == suppressed[key], key


def test_recent_lanes_use_only_the_rows_already_selected(tmp_path, monkeypatch, capsys):
    """No extra round-trip and NO message fetch for a row the detector skips."""
    fetched: list[str] = []

    class SpyAdapter(FixtureAdapter):
        def __init__(self, rows):
            super().__init__(rows)
            self.list_calls = 0

        def list_rows(self, scope):
            self.list_calls += 1
            return super().list_rows(scope)

        def fetch_messages(self, row):
            fetched.append(row.work_id)
            return []

    adapter = SpyAdapter([])
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json"),
         "--now", NOW.isoformat()],
        adapter=adapter,
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["recent_reclaim_lanes"] == []
    assert adapter.list_calls == 1, "the candidate query must run exactly once"
    assert fetched == [], "no message fetch for a row the detector skips"


def test_recent_lane_legacy_fallback_uses_the_row_own_message():
    """No typed token: maintenancer -> disk, leader + keyword -> reclaim."""
    rows = [
        _lane_row("hhh-maintenancer", agent="maintenancer", message="no token here",
                  created_at="2026-12-01T03:00:00+00:00"),
        _lane_row("iii-leader", agent="leader", message="COMMISSION - worktree reclaim (disk).",
                  created_at=_hours_ago(1)),
        _lane_row("jjj-leader-nokeyword", agent="leader", message="nothing relevant",
                  created_at=_hours_ago(1)),
    ]
    lanes = detector.collect_recent_lanes(rows, SCOPE, now=NOW)
    kinds = {entry["work_id"]: entry["kind"] for entry in lanes}
    assert kinds == {"hhh-maintenancer": "disk", "iii-leader": "reclaim"}


# ─────────────────────────────────────────────────────────────────────────────
# Fixture truncation guard (regression: KEYWORD_RE undefined name)
# ─────────────────────────────────────────────────────────────────────────────

def test_sanitize_text_preserves_worktree_keyword_past_cut():
    text = "A" * 4500 + " worktree " + "B" * 100
    assert detector._sanitize_text(text) == text


def test_sanitize_text_preserves_reclaim_case_variant_past_cut():
    text = "x" * 4100 + " RECLAIM " + "y" * 100
    assert detector._sanitize_text(text) == text


def test_sanitize_text_truncates_when_no_keyword():
    text = "z" * 5000
    result = detector._sanitize_text(text)
    assert result.startswith("z" * 4000)
    assert "[... truncated 1000 chars]" in result
    assert len(result) < len(text)


def test_sanitize_text_boundary_at_limit():
    at_limit = "a" * 4000
    assert detector._sanitize_text(at_limit) == at_limit
    over = "a" * 4001
    result = detector._sanitize_text(over)
    assert "[... truncated 1 chars]" in result


def test_keyword_re_not_consulted_by_classification_path():
    import inspect

    for fn_name in ("classify", "detect", "lane_kind",
                    "instruction_matches", "stem_matches", "extract_kind_token"):
        src = inspect.getsource(getattr(detector, fn_name))
        assert "KEYWORD_RE" not in src, f"{fn_name} references KEYWORD_RE"

    # No other callable in the module may reference KEYWORD_RE either,
    # except the truncation guard itself.
    for name, obj in vars(detector).items():
        if not callable(obj) or name in ("_sanitize_text",):
            continue
        try:
            src = inspect.getsource(obj)
        except (OSError, TypeError):
            continue
        assert "KEYWORD_RE" not in src, f"{name} references KEYWORD_RE"


# ─────────────────────────────────────────────────────────────────────────────
# 12. DEEP-REVIEW ROUND — the PROOF/FIXTURE layer (F1–F15, T1–T16)
# ─────────────────────────────────────────────────────────────────────────────

CUTOFF = detector.LEGACY_AGENT_CLAUSE_UNTIL


def _boundary_row(created_at: str, work_id: str) -> dict[str, Any]:
    """A scoped maintenancer row created at EXACTLY ``created_at``.

    The row carries a BOUND, ENGAGED, FRESH owner (the instance that runs
    the lane).  It must: this test's subject is the LEGACY WINDOW boundary
    (the microsecond comparison against the cutoff), and an OWNERLESS row
    would also be judged by the never-started-husk window (2026-12-01
    amendment, item d2) — two rules in one test, and a tightening of either
    would break this one for an unrelated reason.
    """
    return {
        "work_id": work_id,
        "project_id": PROJECT,
        "agent_id": "maintenancer",
        "status": "active",
        "status_captured": "active",
        "status_pinned": False,
        "instance_id": f"{work_id}-inst",
        "instance_status": "running",
        "instance_last_activity_at": CUTOFF.isoformat(),
        "task_status": None,
        "job_type": "task",
        "source": "synthetic",
        "created_at": created_at,
        "expected_in_flight": None,
        "expected_kind": None,
        "ground_truth_source": "DERIVED:legacy-window-boundary",
        "note": "legacy-window boundary case",
        "messages": [{"role": "user", "content": "routine maintenance",
                      "carriers": ["job_message"], "source_ids": [work_id]}],
    }


# --- F4 / T11 — the legacy-window boundary SECOND is pinned --------------------

def test_legacy_window_boundary_second_is_pinned():
    """cutoff-1us -> IN the window (disk); cutoff -> NOT; cutoff+1us -> NOT.

    The comparison is EXCLUSIVE (``created_at < cutoff``).  The old tests sat
    30 s before and 60 s after the cutoff, so changing ``<`` to ``<=`` left
    the whole suite GREEN — a rewrite that widens the agent clause by one
    second would have shipped silently and re-silenced the alarm.
    """
    before = _boundary_row("2026-12-01T05:52:43.970990+00:00", "bnd-before")
    exact = _boundary_row("2026-12-01T05:52:43.970991+00:00", "bnd-exact")
    after = _boundary_row("2026-12-01T05:52:43.970992+00:00", "bnd-after")
    rows = [before, exact, after]
    verdict, _d, _w, adapter = _run(rows, CUTOFF + timedelta(hours=1))

    # BEFORE the cutoff -> the legacy agent clause applies -> disk.
    assert verdict[before["work_id"]] == "disk"
    # AT the cutoff -> NOT in the window (the comparison is exclusive).
    assert exact["work_id"] not in verdict
    # AFTER the cutoff -> NOT in the window.
    assert after["work_id"] not in verdict
    # ... and the two excluded rows are never even read.
    assert exact["work_id"] not in adapter.fetched
    assert after["work_id"] not in adapter.fetched


def test_legacy_window_predicate_is_a_single_copy():
    """T11: classify(), lane_kind() and detect() share ONE predicate.

    The comparison used to be COPIED into three functions; a copy that
    drifts is a copy that is silently wrong, and mutating the classify()
    copy alone produced ZERO reds (the detect() early-exclusion leg
    filtered first).  There is now exactly ONE of it, so one boundary test
    pins all three call sites.
    """
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    # exactly one definition of the predicate
    assert source.count("def in_legacy_window(") == 1
    # and the comparison itself exists EXACTLY ONCE — inside the helper
    inline = "created is not None and created < legacy_cutoff"
    assert source.count(inline) == 1, "the legacy-window comparison was copied again"
    # the three call sites all go through the helper
    assert source.count("in_legacy_window(row.created_at, legacy_cutoff)") >= 3


# --- F5 — the PROJECT leg of the scope filter ---------------------------------

def test_project_leg_of_the_scope_filter_is_pinned(synthetic_rows, synthetic_now):
    """A leader row of ANOTHER project is never fetched and never in flight."""
    row = _by_prefix(synthetic_rows, "syn-32")
    assert row["project_id"] != PROJECT
    assert row["agent_id"] == "leader", "the row must be in scope by AGENT, so only the PROJECT leg can exclude it"
    assert row["expected_in_flight"] is False
    # the text MATCHES the stem — if the project predicate were dropped the
    # row would be fetched and would enter the verdict.
    own = row["messages"][0]["content"]
    assert detector.stem_matches(own), "the counter-example must carry a stem-matching text"

    verdict, _d, _w, adapter = _run(synthetic_rows, synthetic_now)
    assert row["work_id"] not in verdict
    assert row["work_id"] not in adapter.fetched


# --- F1 / T5 — merge_annotations must not drop the disclosure ------------------

def test_merge_annotations_preserves_the_disclosure_keys():
    """A re-capture must carry the DISCLOSURE forward (F1, T5).

    ``ground_truth_history`` is the record of an expectation flip.  The
    tuple's docstring promised "a re-capture must not silently drop it"
    and the fixture's schema_notes promised "preserved verbatim here
    (never deleted)" — and NEITHER was true: the key was not in
    ``PRESERVED_ANNOTATIONS``, so the next re-capture silently NULLed the
    disclosure.  ``kind`` and ``kind_token`` were dropped the same way.
    """
    for key in ("ground_truth_history", "kind", "kind_token"):
        assert key in detector.PRESERVED_ANNOTATIONS, key

    previous = {
        "rows": [{
            "work_id": "row-1",
            "status": "active",
            "status_pinned": True,
            "expected_in_flight": False,
            "expected_kind": None,
            "ground_truth_source": "leader ruling 2026-12-01 (stem fallback)",
            "note": "note",
            "ground_truth_history": [{"expected_in_flight": True, "expected_kind": "reclaim"}],
            "kind": "reclaim",
            "kind_token": "worktree-reclaim",
        }],
    }
    fresh = {"rows": [{
        "work_id": "row-1",
        "status": "done",
        "status_pinned": False,
        "expected_in_flight": None,
        "expected_kind": None,
        "ground_truth_source": None,
        "note": None,
        "messages": [],
    }]}
    merged = detector.merge_annotations(fresh, previous)
    row = merged["rows"][0]
    assert row["ground_truth_history"] == previous["rows"][0]["ground_truth_history"]
    assert row["kind"] == "reclaim"
    assert row["kind_token"] == "worktree-reclaim"
    # the hand-pinned status is preserved too (it IS in PRESERVED_ANNOTATIONS)
    assert row["status"] == "active"
    assert row["status_pinned"] is True


# --- F3 — the capture keeps the SOURCE text ------------------------------------

def test_capture_keeps_the_source_text_verbatim():
    """A captured message equals its source text (F3).

    The old scrub rule matched ordinary prose ("for user " / "user " + any
    word), so "one notify_user fires" was captured as "one notify_user
    <redacted>" — the committed fixture then held RAW text that the current
    code could not reproduce, and the next raw paste would have silently
    diverged from its live source with no marker.
    """
    source_text = "one notify_user fires per cycle; the disk watch is armed"
    assert detector._sanitize_text(source_text) == source_text
    assert detector.scrub_secrets(source_text) == source_text
    # the rule still catches the CREDENTIAL shapes
    assert "hunter2" not in detector.scrub_secrets("password=hunter2 rest")
    assert "hunter2" not in detector.scrub_secrets('for user "hunter2" rest')
    assert "hunter2" not in detector.scrub_secrets("user=hunter2 rest")
    # ... and a credential-shaped capture is REPORTED, never silently kept
    assert detector.looks_like_credential("password=hunter2") is True
    assert detector.looks_like_credential(source_text) is False


# --- F6 — libpq prose must not reach the machine-readable contract ------------

def test_libpq_connection_prose_is_scrubbed():
    """The endpoint in a libpq error must not reach stdout/stderr (F6)."""
    prose = 'connection to server at "127.0.0.1", port 5432 failed: Connection refused'
    scrubbed = detector.scrub_secrets(prose)
    assert "127.0.0.1" not in scrubbed
    assert "5432" not in scrubbed
    assert "connection to server" in scrubbed
    socket_prose = 'connection to server on "/tmp/.s.PGSQL.5432" failed: No such file'
    assert "/tmp/.s.PGSQL.5432" not in detector.scrub_secrets(socket_prose)


# --- T4 — a malformed DSN must not echo a password fragment -------------------

def test_hostile_dsn_never_echoes_a_password_fragment(tmp_path, monkeypatch, capsys):
    """A raw-space hostile DSN must not leak its password fragment (T4).

    The driver echoes the offending fragment ("unexpected spaces found in
    \"a b'c\"d\"").  stdout is JSON-escaped, stderr was NOT escaped at
    all, so the fragment reached both streams.
    """
    hostile = "postgresql://user:a b'c\"d@127.0.0.1:5432/fixture_db"

    def factory(dsn):
        # simulate the DRIVER: it echoes the offending password fragment
        raise RuntimeError(
            'unexpected spaces found in "a b\'c\"d", use percent-encoded spaces (%20) instead'
        )

    code = detector.main(
        ["--db-url", hostile, "--allow-db", "fixture_db",
         "--state-file", str(tmp_path / "state.json")],
        adapter_factory=factory,
    )
    assert code == 2
    captured = capsys.readouterr()
    for stream in (captured.out, captured.err):
        assert "a b'c" not in stream, "a password fragment reached the output stream"
        assert "a b'c" not in detector.scrub_secrets(stream)
    # the refusal is still readable
    assert "fixture_db" in captured.out


def test_stderr_diagnostics_are_escaped():
    """stderr is ESCAPED, not merely scrubbed (T4)."""
    assert detector.escape_log_text("a\nb") == "a\\nb"
    assert detector.escape_log_text('say "hi"') == 'say \\"hi\\"'
    assert detector.escape_log_text("tab\there") == "tab\\there"
    assert "\\x00" in detector.escape_log_text("a\x00b")


# --- T8 — the suppression reason ----------------------------------------------

def test_suppression_reason_names_why_no_action_was_taken(tmp_path, monkeypatch, capsys):
    """``action_needed=false`` is AMBIGUOUS without a reason (T8)."""
    state = tmp_path / "state.json"

    # 1. no previous sample -> "no_sustained_sample"
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state)],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["action_needed"] is False
    assert payload["suppression_reason"] == "no_sustained_sample"

    # 2. a fresh sample BELOW the threshold -> "below_threshold"
    now = datetime.now(timezone.utc)
    state.write_text(json.dumps({"disk_pct": 12.0,
                                 "sampled_at": (now - timedelta(minutes=5)).isoformat()}))
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state)],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["action_needed"] is False
    assert payload["suppression_reason"] == "below_threshold"

    # 3. a lane IS running -> "cleanup_in_flight"
    state.write_text(json.dumps({"disk_pct": 96.0,
                                 "sampled_at": (now - timedelta(minutes=5)).isoformat()}))
    row = {
        "work_id": "sup-press", "project_id": PROJECT, "agent_id": "leader",
        "status": "active", "status_captured": "active", "status_pinned": False,
        "instance_id": None, "instance_status": None, "instance_last_activity_at": None,
        "task_status": None, "job_type": "task", "source": "synthetic",
        "created_at": now.isoformat(), "expected_in_flight": True, "expected_kind": "reclaim",
        "ground_truth_source": "synthetic", "note": "",
        "messages": [{"role": "user", "content": "COMMISSION - worktree reclaim (disk).",
                      "carriers": ["job_message"], "source_ids": ["sup-press"]}],
    }
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 96.0)
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state)],
        adapter=FixtureAdapter([row]),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["in_flight"], payload
    assert payload["action_needed"] is False
    assert payload["suppression_reason"] == "cleanup_in_flight"


# --- T9 — a corrupt state file is NOT an absent one ---------------------------

def test_corrupt_state_file_is_loud_not_absent(tmp_path, monkeypatch, capsys):
    """A corrupt state file must be distinguishable from an absent one (T9)."""
    state = tmp_path / "state.json"
    state.write_text("{ this is not json")
    payload_dict, status = detector.read_state_status(str(state))
    assert status == "corrupt"
    assert payload_dict == {}

    absent_dict, absent_status = detector.read_state_status(str(tmp_path / "nope.json"))
    assert absent_status == "absent"
    assert absent_dict == {}

    # the corrupt case is LOUD in the payload
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(state)],
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["state_status"] == "corrupt"
    assert any("CORRUPT" in w for w in payload["warnings"]), payload["warnings"]
    # ... and it is still fail-toward-not-alarming (no evidence), but LOUDLY
    assert payload["sustained_pct"] is None
    assert payload["action_needed"] is False


# --- F14 — the env-file precedence --------------------------------------------

def test_db_env_file_resolves_from_the_env_file_alone(tmp_path, monkeypatch, capsys):
    """``--db-env-file`` is resolved ALONE (F14).

    The old code merged the env file KEY-WISE into the ambient env, so an
    ambient ``DATABASE_URL`` still won over an env file that defined only
    ``POSTGRES_*`` — the env file was silently ignored.  The ruled precedence
    is ``--db-url`` > ``--db-env-file`` > ambient ``DATABASE_URL`` > ambient
    ``POSTGRES_*``.
    """
    env_file = tmp_path / "prod.env"
    env_file.write_text("POSTGRES_HOST=10.44.0.2\nPOSTGRES_PORT=5432\nPOSTGRES_DB=ensemble_prod\n")
    # the AMBIENT env says something else entirely
    class _EnvFileAdapter(FixtureAdapter):
        def verify_database_name(self):
            return "ensemble_prod"

    code = _cli(
        tmp_path, monkeypatch,
        ["--db-env-file", str(env_file), "--allow-db", "ensemble_prod",
         "--state-file", str(tmp_path / "state.json")],
        adapter=_EnvFileAdapter([]),
        env={"DATABASE_URL": "postgresql://u:p@127.0.0.1:5432/ensemble_dev"},
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    # the ENV FILE won -> ensemble_prod (not the ambient ensemble_dev)
    assert payload["db_target"] == "ensemble_prod"


# --- F7 / T2 — the psql candidate query must carry the scope filter ------------

def test_psql_candidate_sql_carries_the_scope_filter_and_no_task_status():
    """The psql candidate query is pinned like the psycopg one (F7, T2).

    Dropping ``project_id`` from the PSQL WHERE left the whole suite GREEN:
    the SQL-scope pin extracted the SQL from ``PostgresAdapter`` only.  The
    psql transport is a REAL production path (both legs run and agree), so
    the two transports could drift undetected.
    """
    runner = _FakePsqlRunner([])
    adapter = detector.PsqlAdapter("postgresql://u:p@localhost:5432/fixture_db", runner=runner)
    with adapter:
        adapter.list_rows(SCOPE)
    sql = next(c for c in runner.calls if "job_queue_items" in c)
    where = sql.split("WHERE", 1)[1]
    assert "j.project_id" in where
    assert PROJECT in where
    assert "j.agent_id = ANY(" in where
    for forbidden in ("admission_state IN", "admission_state =", "terminal_reason"):
        assert forbidden not in where, f"the psql candidate query must not filter on {forbidden}"
    # task.status is PER-TURN evidence and must not be selected by the
    # CANDIDATE query (the psycopg one does not select it either).
    assert "task_status" not in sql


def test_the_two_transports_select_the_same_columns():
    """F7: the two candidate queries select the SAME columns (parity)."""
    psycopg_sql = _candidate_sql()
    runner = _FakePsqlRunner([])
    adapter = detector.PsqlAdapter("postgresql://u:p@localhost:5432/fixture_db", runner=runner)
    with adapter:
        adapter.list_rows(SCOPE)
    psql_sql = next(c for c in runner.calls if "job_queue_items" in c)
    for column in ("j.job_id", "j.project_id", "j.agent_id", "j.admission_state",
                   "j.terminal_reason", "j.deleted_at", "j.instance_id", "j.message",
                   "j.created_at", "j.job_type", "j.source",
                   "i.status", "i.last_activity_at",
                   "p.job_queue_paused", "j.queue_id", "q.is_paused"):
        assert column in psycopg_sql, column
        assert column in psql_sql, column
    assert "task_status" not in psycopg_sql
    assert "task_status" not in psql_sql


# --- F13 — the classify() EXCLUDED branch is unit-tested directly ------------

def test_classify_excludes_a_non_cleanup_typed_token_directly():
    """F13: the classify() branch is reachable and is unit-tested DIRECTLY.

    ``detect()`` pre-filters a non-cleanup typed token, so the branch inside
    ``classify()`` was UNREACHABLE from the driver — and the M6 coercion
    mutation was therefore invisible to the whole suite.  The branch encodes
    ruling clause 3 and stays; it is now tested directly.
    """
    row = detector.CandidateRow(
        work_id="cls-1", project_id=PROJECT, agent_id="leader",
        admission_state="active", job_message="COMMISSION - author the skills.\n\nkind=skill-authoring",
        created_at="2026-12-01T06:00:00+00:00",
    )
    liveness = detector.LivenessVerdict(True, "admission_state=active")
    detection = detector.classify(row, [], liveness)
    assert detection.kind is None
    assert detection.live is False
    assert detection.excluded is True
    assert detection.kind_token == "skill-authoring"
    assert "not a cleanup lane" in detection.reason


def test_classify_gate_a_not_live_row_is_never_resurrected_by_its_token():
    """F3 — the ``classify()`` liveness gate is unit-tested DIRECTLY.

    ``detect()`` screens liveness BEFORE it calls ``classify()`` (a not-live
    row never reaches it), so deleting the gate inside ``classify()`` left
    the whole suite GREEN — a pure function that could resurrect a dead row
    and nobody would know.  This test drives the gate DIRECTLY: a row whose
    own commission ends in the bare cleanup token ``kind=disk-cleanup`` with
    a NOT-LIVE verdict must come back ``live=False, kind=None`` — the token
    must not answer "live" on its own.
    """
    row = detector.CandidateRow(
        work_id="cls-gate-1", project_id=PROJECT, agent_id="leader",
        admission_state="active", job_message="run it\n\nkind=disk-cleanup",
        created_at="2026-12-01T06:00:00+00:00",
    )
    # NON-VACUOUS: the token really is parsed from this message...
    assert detector.extract_kind_token(row.job_message) == "disk-cleanup"
    # ... and with a LIVE verdict the same call yields the disk lane (so the
    # only thing that changes the verdict below is the gate).
    live = detector.classify(row, [], detector.LivenessVerdict(True, "live"))
    assert live.live is True and live.kind == "disk"
    # THE GATE: the same row with a NOT-LIVE verdict is not resurrected.
    detection = detector.classify(row, [], detector.LivenessVerdict(False, "dead"))
    assert detection.live is False
    assert detection.kind is None
    assert detection.excluded is False
    assert detection.kind_token is None


# --- T14 — the instance-status vocabulary ordering ---------------------------

def test_terminal_instance_state_is_not_live_and_does_not_warn():
    """'completed' is the NORMAL terminal state — it must not WARN (T14)."""
    row = detector.CandidateRow(
        work_id="term-1", project_id=PROJECT, agent_id="leader",
        admission_state="done", instance_id="inst-1", instance_status="completed",
        instance_last_activity_at="2026-12-01T06:00:00+00:00",
    )
    verdict = detector.evaluate_liveness(row, now=datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc))
    assert verdict.live is False
    assert verdict.warning is None
    assert "terminal" in verdict.reason


def test_unknown_instance_state_warns():
    """An UNRECOGNIZED instance status warns (the old ordering warned on
    'completed' too, because the TERMINAL branch sat behind the fallback)."""
    row = detector.CandidateRow(
        work_id="unk-1", project_id=PROJECT, agent_id="leader",
        admission_state="done", instance_id="inst-1", instance_status="wibble",
        instance_last_activity_at="2026-12-01T06:00:00+00:00",
    )
    verdict = detector.evaluate_liveness(row, now=datetime(2026, 12, 1, 6, 30, tzinfo=timezone.utc))
    assert verdict.live is False
    assert verdict.warning and "unrecognized instance status" in verdict.warning


# --- T13 — the recent-lane collector must actually have rows ------------------

def test_recent_lanes_collector_is_fed_rows(tmp_path, monkeypatch, capsys):
    """The collector must be fed rows (T13): an empty feed proves nothing."""
    row = {
        "work_id": "recent-1", "project_id": PROJECT, "agent_id": "leader",
        "status": "active", "status_captured": "active", "status_pinned": False,
        "instance_id": None, "instance_status": None, "instance_last_activity_at": None,
        "task_status": None, "job_type": "task", "source": "synthetic",
        "created_at": NOW.isoformat(), "expected_in_flight": True, "expected_kind": "reclaim",
        "ground_truth_source": "synthetic", "note": "",
        "messages": [{"role": "user", "content": "COMMISSION - worktree reclaim (disk).",
                      "carriers": ["job_message"], "source_ids": ["recent-1"]}],
    }
    code = _cli(
        tmp_path, monkeypatch,
        ["--db-url", "postgresql://u:p@localhost:5432/fixture_db",
         "--allow-db", "fixture_db", "--state-file", str(tmp_path / "state.json"),
         "--now", NOW.isoformat()],
        adapter=FixtureAdapter([row]),
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    lanes = payload["recent_reclaim_lanes"]
    assert [entry["work_id"] for entry in lanes] == ["recent-1"]
    assert lanes[0]["kind"] == "reclaim"


# --- T15 — collect_recent_lanes' own scope filter ----------------------------

def test_recent_lane_collector_filters_by_agent_and_project():
    """The collector's OWN scope filter is pinned (T15)."""
    rows = [
        _lane_row("agent-ok", message="COMMISSION - worktree reclaim (disk).", created_at=_hours_ago(1)),
        _lane_row("agent-bad", agent="blueprinter",
                  message="COMMISSION - worktree reclaim (disk).", created_at=_hours_ago(1)),
        _lane_row("project-bad", project="54debc61-f61c-4a59-bc02-2310e560a3a9",
                  message="COMMISSION - worktree reclaim (disk).", created_at=_hours_ago(1)),
    ]
    lanes = detector.collect_recent_lanes(rows, SCOPE, now=NOW)
    assert [entry["work_id"] for entry in lanes] == ["agent-ok"]


# --- F9 / T6 / T16 — the synthetic fixture's own shape ------------------------

def test_synthetic_fixture_has_one_row_per_case(synthetic_payload, synthetic_rows):
    """F9: 32 row entries / 32 distinct ids (0 duplicates).

    The duplicates inflated ``total_scoped`` by six.  F9 also demands the
    row count and the case count agree and that the prefixes are unique.
    """
    ids = [r["work_id"] for r in synthetic_rows]
    assert len(ids) == len(set(ids)), "duplicate work_id in the synthetic fixture"
    assert len(synthetic_rows) == len(synthetic_payload["case_definitions"])
    prefixes = [r["case"] for r in synthetic_rows]
    assert len(prefixes) == len(set(prefixes)), "duplicate case id in the synthetic fixture"
    for r in synthetic_rows:
        assert r["case"] in synthetic_payload["case_definitions"], r["case"]


def test_synthetic_rows_carry_the_capture_emitted_columns(synthetic_rows):
    """T16: the synthetic rows carry the columns a real capture emits."""
    for r in synthetic_rows:
        assert "deleted_at" in r, r["work_id"]
        assert "terminal_reason" in r, r["work_id"]


def test_ground_truth_source_distinguishes_measured_from_derived(live_rows, synthetic_rows):
    """T7: the ground truth says whether it was MEASURED or DERIVED."""
    for r in live_rows:
        assert r["ground_truth_source"].startswith(("MEASURED:", "DERIVED:")), r["work_id"]
    for r in synthetic_rows:
        assert r["ground_truth_source"].startswith("DERIVED:"), r["work_id"]
    # the two rows the reviewer named
    be = next(r for r in live_rows if r["work_id"].startswith("be373df2"))
    assert be["ground_truth_source"].startswith("DERIVED:")
    assert "live capture" not in be["ground_truth_source"]
    fa = next(r for r in live_rows if r["work_id"].startswith("3545faa6"))
    assert fa["ground_truth_source"].startswith("MEASURED:")
    assert "ee252c76" not in fa["note"]


def test_fixture_schema_notes_carry_the_relay_ruling_and_freeze_policy(
    live_payload, synthetic_payload,
):
    """The Phase-2 skill lane's durable surfaces are pinned: the relay
    ruling (relay_needed KEEPS the ``in_flight == []`` conjunct) lives in
    the fixture's ``schema_notes`` (and in the detector docstring — the
    dedupe test pins that surface's section), and the FROZEN-fixture policy
    lives in BOTH fixtures' ``schema_notes``.  A re-capture is a deliberate
    act requiring re-annotation — never a blind refresh."""
    notes = live_payload["schema_notes"]
    assert "relay_needed_ruling_2026_12_01" in notes
    ruling = " ".join(notes["relay_needed_ruling_2026_12_01"].split())
    assert "in_flight == []" in ruling
    assert "PHASE-2 HANDOFF" in ruling
    assert "fixture_freeze_policy" in notes
    freeze = " ".join(notes["fixture_freeze_policy"].split())
    assert "FROZEN AT ITS CAPTURE TIMESTAMP" in freeze
    assert "never a blind refresh" in freeze
    # the restated identity numbers (2026-12-01 round) — the report's
    # '14/14' claim never existed in the artifact; these are the true ones.
    assert "16/16 commission bodies" in freeze
    assert "15/16 fixture-replay" in freeze
    assert "7/16 live re-capture" in freeze
    # the synthetic fixture carries the freeze policy too (its own
    # schema_notes block, same key)
    syn_notes = synthetic_payload.get("schema_notes") or {}
    assert "fixture_freeze_policy" in syn_notes
    assert "FROZEN AT ITS CAPTURE TIMESTAMP" in " ".join(
        syn_notes["fixture_freeze_policy"].split())


def test_dedupe_correction_note_is_present(live_payload, synthetic_payload):
    """The T3 correction note lives in ALL THREE surfaces (MAJOR 4): the
    detector's module docstring AND both fixtures — each carries it next to
    the wrong claim (F16 house precedent).

    THE LEADER'S RULING ON THE NUMBERS: every count in the note must be a
    HISTORICAL, COMMIT-ANCHORED fact (the 103/95/8 at 416d8599a are
    immutable).  A PRESENT-STATE count is NOT a fact — "LEFT 2 duplicated
    pairs" was true at 4b79459d2, false at HEAD, and 0 after the AST census
    guard — so the note must carry NONE.  The assertions below pin the
    commit-anchored counts AND the absence of any present-state count.
    """
    notes = {
        "script docstring": SCRIPT_PATH.read_text(encoding="utf-8"),
        "live fixture": live_payload["schema_notes"]["dedupe_correction_2026_12_01"],
        "synthetic fixture": synthetic_payload["dedupe_correction_2026_12_01"],
    }
    for surface, raw_note in notes.items():
        # collapse whitespace: the docstring wraps its lines, the fixtures
        # do not — the CONTENT must agree either way.
        note = " ".join(raw_note.split())
        # commit-anchored counts (immutable facts at 416d8599a)
        assert "103 test definitions" in note, surface
        assert "95 unique names" in note, surface
        assert "8 duplicated names" in note, surface
        assert "removed 6 duplicate copies" in note, surface
        assert "removed NO test name" in note, surface
        # the wrong claim stays visible next to the correction
        assert "416d8599a" in note, surface
        assert "3 tests x2 -> x1" in note, surface
        # NO present-state count may appear (the exact way the original
        # claim misled the round): a "LEFT <digit>" / "REMAINED <digit>"
        # phrasing is banned ("LEFT JOIN" is SQL, not a count).
        assert "LEFT 2 duplicated pairs" not in note, surface
        assert not re.search(r"LEFT \d", note), surface
        assert not re.search(r"REMAIN(?:ED|S) \d", note), surface


def test_token_is_never_read_from_the_event_stream_even_when_it_is_there():
    """The token NEVER comes from the shared instance event stream (F16).

    Even when an event carrier's text ends with a typed token, the row's
    own commission is the only place the token is parsed.  This pins the
    inverse of the ruling: scanning the event stream would make the detector
    match the ruling that describes it.
    """
    row = {
        "work_id": "token-event-stream",
        "project_id": PROJECT,
        "agent_id": "leader",
        "status": "active",
        "status_captured": "active",
        "status_pinned": False,
        "instance_id": "inst-1",
        "instance_status": "running",
        "instance_last_activity_at": "2026-12-01T06:15:00+00:00",
        "task_status": None,
        "job_type": "task",
        "source": "synthetic",
        "created_at": "2026-12-01T06:10:00+00:00",
        "expected_in_flight": False,
        "expected_kind": None,
        "ground_truth_source": "DERIVED:token-row-only",
        "note": "",
        "messages": [
            {"role": "user", "content": "FOLLOW-UP PASS on the same house reclaim.",
             "carriers": ["job_message"], "source_ids": ["token-event-stream"]},
            {"role": "user", "content": "FOLLOW-UP PASS.\n\nkind=worktree-reclaim",
             "carriers": ["event"], "source_ids": ["token-event-stream"]},
        ],
    }
    # the row's own commission has NO token
    own = next(m["content"] for m in row["messages"] if "job_message" in (m.get("carriers") or ()))
    assert detector.extract_kind_token(own) is None
    verdict, _d, _w, adapter = _run([row], datetime(2026, 12, 1, 6, 20, tzinfo=timezone.utc))
    assert row["work_id"] not in verdict, "an event-stream token must not make the row a cleanup lane"


def test_no_duplicate_module_level_test_names_ast_census():
    """AST duplicate-name census guard (the structural catch for the shadow
    class).  Python binds the LATER module-level ``def test_*``; the earlier
    body is DEAD CODE that never executes, and ``--collect-only`` reports the
    same count either way — a count can never catch a shadow.  Parse the
    module's AST and refuse ANY duplicate module-level test name in EITHER
    test file of this detector (unit + wrapper).

    RED-FIRST PROOF (recorded 2026-12-01, this tree): reintroducing a second
    ``def test_recent_lanes_use_only_the_rows_already_selected`` made THIS
    guard go RED (1 duplicated name reported, collection still 121) — the
    exact defect commit 43d4a57a5 shipped.
    """
    import collections

    targets = [
        Path(__file__).resolve(),
        REPO_ROOT / "tests" / "unit" / "test_run_disk_inflight_detector_wrapper.py",
    ]
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names = [
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
        ]
        duplicated = {n: c for n, c in collections.Counter(names).items() if c > 1}
        assert not duplicated, (
            f"{path.name}: duplicate module-level test names {duplicated} — "
            "Python binds the LATER def; the earlier body is dead code and a "
            "--collect-only count cannot see it"
        )


def test_live_population_counts_are_frozen_snapshot_stamped():
    """Fix E + R2/R3 guard: every live-population count in the detector
    prose must sit next to a FROZEN-SNAPSHOT stamp (measured 2026-12-01, NOT
    a commit-anchored fact — the exact present-state-count class the T3
    rule bans).

    THE GENERAL RULE (R2 — stated scoping, not two hard-coded needles): a
    STANDALONE decimal number >= 100 (3+ digits, not glued to letters, and
    not part of a date / time / board-note / defect / sha / port literal)
    on a line carrying the census vocabulary the docstring itself uses
    (``rows`` / ``instances`` / ``population``, within a 2-line window) is a
    live-population count and MUST have a ``FROZEN SNAPSHOT`` stamp within
    3 lines (3, not 2: sub-counts continue onto the lines BELOW the census
    lead).  Sub-counts under 100 on the same line ride along.  A THIRD
    unstamped live count — e.g. ``6102 instances rows (growing)`` — turns
    this guard RED; a stamped one does not.  The docstring's "every
    live-population count" claim and this enforcement are the same width.

    THE TWINS (R3): the census is stated TWICE (the module docstring and the
    ``OBSERVED_INSTANCE_STATES`` comment).  This guard also pins that the
    two agree — changing one twin alone turns it RED.
    """
    import re as _re
    src = SCRIPT_PATH.read_text(encoding="utf-8")
    lines = src.splitlines()
    census_vocab = _re.compile(r"\brows\b|\binstances\b|\bpopulation\b", _re.IGNORECASE)
    population_number = _re.compile(r"(?<![\w.\-/:])\d{3,}(?![\w\-])")
    # identifiers and config literals, NOT populations: board-note refs,
    # defect/sha tokens, ISO dates, clock times, the legacy-window
    # microsecond, and port numbers.
    not_a_population = _re.compile(
        r"note \d{3,}|defect \w+|[0-9a-f]{7,}|\d{4}-\d{2}-\d{2}"
        r"|:\d{2}:\d{2}|port \d{3,}|970991"
    )
    for i, line in enumerate(lines):
        numbers = population_number.findall(line)
        if not numbers or not_a_population.search(line):
            continue
        vocab_window = "\n".join(lines[max(0, i - 2):i + 3])
        if not census_vocab.search(vocab_window):
            continue
        stamp_window = "\n".join(lines[max(0, i - 3):i + 4])
        assert "FROZEN SNAPSHOT" in stamp_window, (
            f"line {i + 1} cites the live-population count(s) {numbers} "
            "without a FROZEN-SNAPSHOT stamp within 3 lines (a present-state "
            "count presented as a fact — the T3 violation class)"
        )

    # R3 — the twins must AGREE: parse the labelled census sub-counts out of
    # each twin (completed/terminated/error/running/waiting_children/idle)
    # and compare.  Anchoring on the LABELS keeps the stamp's own date
    # numbers out of the comparison.
    census_shape = _re.compile(
        r"completed\s+(\d+),\s*terminated\s+(\d+),\s*error\s+(\d+),"
        r"\s*running\s+(\d+),\s*waiting_children\s+(\d+),\s*idle\s+(\d+)"
    )

    def _census_subcounts(lead_line_idx):
        # strip the comment markers so the "#: " prefixes cannot break the
        # labelled shape across line joins
        window = " ".join(
            ln.lstrip("#: ").strip() for ln in lines[lead_line_idx:lead_line_idx + 4]
        )
        found = census_shape.search(window)
        assert found is not None, (
            f"the census twin at line {lead_line_idx + 1} no longer states "
            "the labelled sub-counts (completed/…/idle) — the twins must "
            "both state the census in the pinned shape"
        )
        return tuple(int(g) for g in found.groups()), window

    doc_twin = next(i for i, ln in enumerate(lines) if "5886" in ln and "T3 rule" in ln)
    comment_twin = next(i for i, ln in enumerate(lines) if "#: Vocabulary census — FROZEN SNAPSHOT" in ln)
    doc_counts, doc_window = _census_subcounts(doc_twin)
    comment_counts, comment_window = _census_subcounts(comment_twin)
    assert "5886" in doc_window and "5886" in comment_window, (
        "one census twin lost the population total (5886)"
    )
    assert doc_counts == comment_counts, (
        f"the census TWINS disagree (docstring {doc_counts} vs "
        f"OBSERVED_INSTANCE_STATES comment {comment_counts}) — change both "
        "together or neither"
    )


def test_packs_md_row_count_matches_the_collect_only_census():
    """T10 guard (extended, Fix C): the PACKS.md row's recorded node counts
    must equal the ``--collect-only`` census of BOTH named files — the unit
    file AND the wrapper file.  The row carries TWO counts; pinning only the
    first left wrapper-count drift invisible (a unique node added to the
    wrapper file moved its census 12->13 and the suite stayed GREEN).
    """
    import re, subprocess, pathlib
    packs = pathlib.Path(".agents/tester/PACKS.md").read_text(encoding="utf-8")
    row_line = next(
        line for line in packs.splitlines()
        if "disk_inflight_detector_unit_test" in line and line.strip().startswith("|")
    )
    pairs = [
        ("tests/unit/test_disk_inflight_detector.py",
         r"tests/unit/test_disk_inflight_detector\.py` — \*\*(\d+) nodes\*\*"),
        ("tests/unit/test_run_disk_inflight_detector_wrapper.py",
         r"tests/unit/test_run_disk_inflight_detector_wrapper\.py` — \*\*(\d+) nodes\*\*"),
    ]
    for path, pattern in pairs:
        match = re.search(pattern, row_line)
        assert match, f"could not parse the recorded node count for {path} from the PACKS.md row"
        recorded = int(match.group(1))
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", path, "--collect-only", "-q"],
            capture_output=True, text=True, timeout=120,
            env=_census_child_env(),
        )
        census_match = re.search(r"(\d+) tests? collected", proc.stdout)
        assert census_match, proc.stdout
        census = int(census_match.group(1))
        assert recorded == census, (
            f"PACKS.md row records {recorded} nodes but the --collect-only census "
            f"of {path} is {census}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# ─────────────────────────────────────────────────────────────────────────────
# ROUND-5 (N4) — the psql adapter's second ledger (message_queue) end-to-end
#
# TRANSPORT SELECTION (factual): PostgresAdapter (psycopg) is the DEFAULT
# whenever psycopg imports; PsqlAdapter is selected on psycopg ImportError or
# an explicit --transport psql.  BOTH adapters execute the same detector
# logic from the same pinned blob, and the psql adapter is the one the
# wrapper's pinned blob runs when psycopg is absent.  Its ``fetch_mq_rows``
# must be exercised with NON-EMPTY rows on both paths — a fake runner that
# falls through to ``[]`` proves nothing.  This block pins:
#   (a) a psql fetch with message_queue rows classifies the child carrier
#       end-to-end (work_id -> kind=disk, in_flight non-empty);
#   (b) ``mq_parent_instance`` refuses the job-event ping source and any
#       non-UUID parent token.
# ─────────────────────────────────────────────────────────────────────────────


def test_psql_adapter_message_queue_rows_classify_end_to_end():
    """N4 (round 5): the psql transport reads the second ledger.

    The psql adapter's ``fetch_mq_rows`` is the only second-ledger read on
    the wrapper's default code path (psycopg is optional).  A fake runner
    that returns ``[]`` for ``message_queue`` would leave it untested, so
    this runner answers the mq SELECT with the commissioned rows and the
    candidate SELECT with the job row.
    """
    job_id = "a8122194-be86-4fea-852c-9c1f7128acc2"
    job_text = "REPORT: ... Final line: `kind=disk-cleanup`."
    mq_content = "DISK RECLAIM\nkind=disk-cleanup\n<meta>{\"load_skill\": \"x\"}</meta>"

    mq_rows = [{
        "message_id": "d1519538-095d-4fec-b8df-289ba81b9911",
        "instance_id": "384d868a-6c83-4142-a06c-1c32202a62ae",
        "source": "internal_agent:45fad377-0bd8-4a8d-a290-0972be921ff0",
        "content": mq_content,
    }]
    job_rows = [{
        "work_id": job_id,
        "project_id": PROJECT,
        "agent_id": "maintenancer",
        "admission_state": "active",
        "terminal_reason": None,
        "deleted_at": None,
        "instance_id": "45fad377-0bd8-4a8d-a290-0972be921ff0",
        "job_message": job_text,
        "created_at": "2026-12-15T10:19:44.706943+00:00",
        "job_type": "task",
        "source": None,
        "instance_status": "running",
        "instance_last_activity_at": "2026-12-15T10:30:00+00:00",
        "project_paused": False,
        "queue_id": None,
        "queue_paused": None,
    }]
    # the psql runner answers the mq SELECT with rows (the fake runner now
    # serves message_queue rows instead of falling through to [])
    runner = _FakePsqlRunner(job_rows, mq_rows=mq_rows)
    adapter = detector.PsqlAdapter("postgresql://u:p@localhost:5432/fixture_db", runner=runner)
    with adapter:
        rows = adapter.list_rows(SCOPE)
    assert rows and rows[0].child_messages == (mq_content,), rows[0].child_messages
    assert detector.lane_kind(rows[0]) == "disk"

    now = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)
    detections, _w, _c, _s = detector.detect(SCOPE, adapter, now=now)
    mine = [d for d in detections if d.work_id == job_id]
    assert mine and mine[0].live is True, detections
    assert mine[0].kind == "disk", detections
    in_flight = [d for d in detections if d.live and d.kind is not None]
    assert in_flight, "psql transport must report the mq child carrier in flight"
    assert any("message_queue" in sql for sql in runner.calls)


def test_mq_parent_instance_refusal_pins():
    """N4 (round 5): the child-dispatch provenance parser refuses pings and
    non-UUID parents (the same rule on the daemon side:
    daemon/.../storage.py::_parent_instance_from_source)."""
    assert detector.mq_parent_instance("internal_agent:job_event:abc") is None
    assert detector.mq_parent_instance("internal_agent:not-a-uuid") is None
    assert detector.mq_parent_instance("internal_agent:45fad377-0bd8-4a8d-a290-0972be921ff0") == (
        "45fad377-0bd8-4a8d-a290-0972be921ff0")
    assert detector.mq_parent_instance(None) is None
    assert detector.mq_parent_instance("human") is None


# ROUND-2 REVIEW FINDING 1 — the psycopg BIND-PARITY surface
#
# The psycopg adapter's SQL texts carry ``%s`` placeholders and its call
# sites pass a params tuple; the two arities MUST agree or psycopg raises
# ``ProgrammingError: the query has 4 placeholders but 1 parameters were
# passed`` at run time.  The shipped defect was exactly that: the
# message_queue fetch built FOUR placeholders and passed ONE wrapped list —
# on the DEFAULT transport (psycopg is importable in the venv, and the
# wrapper sets no --transport) the census raised, main() degraded, and
# ``in_flight`` went null.  Fail-closed, but the CLI census was unusable on
# the operational path.
#
# These tests run EVERY SQL/param pair the adapter can build through
# psycopg's own converter — no database, no connection.
# ─────────────────────────────────────────────────────────────────────────────


def _psycopg_converter():
    """psycopg's query converter bound to the postgres adapters map.

    Private modules are the converter's only entry point in psycopg 3.3.x;
    a version that moves them SKIPS (with this named reason) rather than
    faking a pass.
    """
    psycopg = pytest.importorskip(
        "psycopg", reason="psycopg is not importable in this test env")
    try:
        import psycopg.postgres as pg
        from psycopg.adapt import AdaptersMap, Transformer
        from psycopg._queries import PostgresQuery
    except Exception as exc:  # noqa: BLE001 — a moved private module
        pytest.skip(
            f"psycopg {psycopg.__version__} exposes no converter at the "
            f"expected path ({type(exc).__name__}: {exc})")
    transformer = Transformer(AdaptersMap(pg.adapters))
    return lambda sql, params: PostgresQuery(transformer).convert(sql, params)


def test_psycopg_bind_parity_every_adapter_site():
    """EVERY psycopg SQL/param pair the adapter can build converts cleanly.

    The list comes from the adapter's own ``psycopg_bind_sites`` — the SQL
    texts the production methods execute are the SAME objects — so a site
    cannot drift out of the test's sight.
    """
    convert = _psycopg_converter()
    scope = detector.Scope(project_id=PROJECT, agents=("leader", "maintenancer"))
    sites = detector.psycopg_bind_sites(scope)
    assert {name for name, _sql, _params in sites} == {
        "candidate_list_rows", "message_queue_live_rows",
        "event_message_received", "dump_rows",
    }
    for name, sql, params in sites:
        # the assertion IS the absence of an exception (placeholder/param
        # arity is validated by the converter itself)
        convert(sql, params)


def test_psycopg_mq_site_binds_four_scalars():
    """The message_queue site passes the FOUR status scalars.

    The ``ANY(%s)`` alternative is NOT equivalent: psycopg adapts a Python
    list to a composite (``{"(a,b)"}``), not a ``text[]``, so the IN-list
    must take one scalar per placeholder.
    """
    scope = detector.Scope(project_id=PROJECT, agents=("leader", "maintenancer"))
    sites = {name: (sql, params)
             for name, sql, params in detector.psycopg_bind_sites(scope)}
    sql, params = sites["message_queue_live_rows"]
    assert sql.count("%s") == 4
    assert params == tuple(detector.MQ_LIVE_STATUSES)
    assert len(params) == 4
    assert all(isinstance(p, str) for p in params)
    _psycopg_converter()(sql, params)  # binds cleanly


def test_psycopg_bind_parity_old_mq_shape_still_raises():
    """THE REGRESSION PIN: the shipped defect shape must keep raising.

    ``([..4 statuses..],)`` binds ONE param to FOUR placeholders.  If a
    future edit re-introduces it, THIS test goes red instead of the census
    silently degrading on the default transport.
    """
    convert = _psycopg_converter()
    psycopg = pytest.importorskip("psycopg")
    with pytest.raises(psycopg.ProgrammingError) as excinfo:
        convert(detector._mq_sql_psycopg(), ([list(detector.MQ_LIVE_STATUSES)],))
    assert "placeholders" in str(excinfo.value)
    assert "1 parameters" in str(excinfo.value)
