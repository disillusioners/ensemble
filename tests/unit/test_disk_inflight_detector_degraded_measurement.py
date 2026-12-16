"""NEGATIVE CONTROL — a blind disk-in-flight measurement must never read clean.

Contract under test (2026-12-05, "blindness may never read as health"):
every payload the detector emits carries ``measurement``:

* ``"ok"``      — EXCLUSIVE to a real read (ledger queried AND rows scanned);
* ``"capture"`` — the --dump-fixture path (ledger read, NO census verdict);
* ``"degraded"``— every blind path, with ``disk_pct`` / ``sustained_pct`` /
  ``in_flight`` / ``action_needed`` all NULL (never ``[]`` / ``false`` /
  ``0.0`` — those are the SHAPES of a clean reading and a blind run must
  never wear them).

THE DEGRADED BRANCH'S STANDING — BINDING, and stated VERBATIM so no consumer
may re-derive it loosely:

The degraded branch CANNOT prove in-flight (no ledger, no `token_coverage`) ⇒ degraded = UNKNOWN-in-flight, NOT nothing-in-flight ⇒ IT CAN ONLY SUPPRESS, NEVER AUTHORISE. A named DB is still required to authorise anything.

CONSUMER BRANCH RULE: `measurement == "ok"` authorises; anything else may only suppress.

TWO DIRECTIONS — BOTH required, a one-direction control is vacuous:

* DIRECTION 1 (the blind cannot pass): every early-return site that emits
  without having actually read the dispatch ledger must produce the
  degraded contract above, must keep its scrubbed ``error`` field, and
  (for the pre-connection refusals) must never open a connection (the
  ``calls`` spy stays EMPTY).
* DIRECTION 2 (the instrument still works): a readable ledger MUST be able
  to report a NON-empty ``in_flight`` population with ``measurement: "ok"``
  and a real disk number.  A suite that only asserts the degraded path
  would prove the instrument can never work.

THE ADVERSARIAL CONSUMER (encoded, not narrated): the predicate a disk
sweep actually evaluates before a destructive pass must REFUSE on every
degraded payload.  The bare truthiness predicate
``not payload["in_flight"] and not payload["action_needed"]`` is TRUE on a
degraded payload — because ``not None`` is True in Python.  Null fields
alone do NOT save a truthiness-based consumer; the ``measurement`` token is
what gates it.  That hazard is PINNED below on purpose (do not "fix" the
assertion): it is the reason the token exists.

THE SAME HAZARD HAS A SHELL TWIN: ``jq '.in_flight | length == 0'`` is ALSO
TRUE on a degraded payload — jq's ``length`` of ``null`` is ``0``.  The
Python trap is ``not None``; the jq trap is ``length(null) == 0``.  Both
read a blind payload as an EMPTY population, so neither language's SHAPE
can gate a destructive sweep — only the ``measurement`` token can.

WHAT IS THE CONTROL, EXACTLY (D3 re-label, 2026-12-06):
the five hazard predicates below — ``bare_truthiness_predicate``, the
jq-length consumer and the three naive disk consumers — are DOCUMENTATION
OF THE HAZARD.  They are
NOT the control and must never be counted as one: each of them evaluates
IDENTICALLY on the degraded truth and on the reverted (shape- or token-)
mutant, so none of them can detect the revert it appears to target.  They
document the hazard; they do not catch it.  THE CONTROL is:

  * ``sweep_may_proceed`` — the token gate (``measurement != "ok"`` ⇒
    refuse): the only thing that stops a destructive sweep;
  * the per-site ``_assert_degraded_contract`` NULL assertions — the census
    fields must be NULL on every degraded payload, so a clean SHAPE
    (``[]`` / ``False`` / ``0.0``) fails even when the token is present;
  * the MUTATION leg (``test_the_control_catches_a_shape_revert_and_a_token_lie``)
    — which drives a mutated COPY of the real detector through the SAME
    assertion set and proves the control turns RED on a shape revert and on
    a token lie.

NO REAL DATABASE IS EVER CONTACTED: every DB interaction goes through the
``adapter_factory`` seam with a spy adapter (mirrors
tests/unit/test_disk_inflight_detector.py).  Credentials are scrubbed
per-variable (``env -u POSTGRES_*`` is a silent NO-OP — bash does not glob
env names); the state file lives under ``tmp_path``; no live-shaped path is
ever named.

FENCES ARE NOT TOUCHED: the ``--allow-db`` fence must keep refusing exactly
as before, BEFORE any connection.  This suite changes what the instrument
SAYS about its blindness, never what it is allowed to touch.

THE DISK FIELDS CONTRACT (disk_pct vs disk_pct_measured) — pinned here so a
consumer cannot rehabilitate a blind reading through the disk fields:

* ``disk_pct`` is NULL on EVERY degraded path, INCLUDING the two sites where
  the sampler DID run (S7 post-connect name mismatch, S9 ledger-read
  failure).  The census field never carries a number on a blind reading.
* ``disk_pct_measured`` is an explicitly-named EXTRA key that carries the
  real statvfs number ONLY where the sampler actually ran (S7 and S9).  It is
  NOT a census field, it is not a verdict, and it must NEVER be used to
  decide the gate.  It is ABSENT everywhere the sampler never ran (S1, S2,
  S3, S4, S5a, S5b, S6, S8).
* WHEREVER ``disk_pct_measured`` is present, ``measurement`` is
  ``"degraded"`` and every census field is NULL — the extra key can never
  rehabilitate a payload into a clean read.
* A CONSUMER MUST gate on ``measurement == "ok"`` before reading ANY field as
  a population or a verdict.  The disk-reading naive consumers
  (``naive_disk_or_zero``, ``naive_disk_get_default``,
  ``naive_measured_get_default``) are gated by the SAME ``measurement`` token
  as the census-reading ones.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "maintenance" / "disk_inflight_detector.py"

ALLOWED_DB = "fixture_db"          # the ONLY db name this suite may allow
NOT_ALLOWED_DB = "not_allowed_db"  # a resolved target the fence must refuse
OTHER_SERVER_DB = "server_reports_other_db"  # what a lying SERVER reports

#: credential-shaped variables scrubbed ONE BY ONE (never a glob idiom).
SCRUBBED_KEYS = (
    "DATABASE_URL", "DATABASE_URL_POSTGRES",
    "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB",
    "POSTGRES_USER", "POSTGRES_PASSWORD",
)

#: the CENSUS FIELDS whose degraded value must be NULL — never a clean
#: shape (``[]`` / ``false`` / ``0.0`` are the shapes of a clean reading).
CENSUS_FIELDS = ("disk_pct", "sustained_pct", "in_flight", "action_needed")

#: THE BINDING DEGRADED DOCTRINE — ONE byte-string, carried VERBATIM by
#: EVERY placement: the ari skill, this module's own docstring, this
#: constant, the v1.3.2 capture, the wrapper's NO-DB MODE stderr and the
#: PACKS row.  The doctrine was once found in THREE different byte-strings
#: (the FULL variant, a SHORTENED operative clause and the shortened clause
#: plus a FALSE "verbatim in all four placements" self-claim); the FULL
#: variant is canonical because it carries the REASON (no ledger, no
#: ``token_coverage``) and the UNKNOWN-in-flight equation, and because it is
#: the skill's EXISTING variant (so no new skill revision is cut).
#: A drift in ANY placement must turn the byte-pinning test RED — never
#: pass silently.
DEGRADED_DOCTRINE = (
    "The degraded branch CANNOT prove in-flight (no ledger, no "
    "`token_coverage`) ⇒ degraded = UNKNOWN-in-flight, NOT "
    "nothing-in-flight ⇒ IT CAN ONLY SUPPRESS, NEVER AUTHORISE. A named "
    "DB is still required to authorise anything."
)


def _load_detector():
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_negative_control", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # register BEFORE exec: the dataclass decorator resolves cls.__module__
    # through sys.modules (same idiom as the detector suite).
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


detector = _load_detector()

OWNER_NOW = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)


# ─────────────────────────────────────────────────────────────────────────────
# Spy adapters — NO real DB is ever contacted
# ─────────────────────────────────────────────────────────────────────────────

class _RowAdapter:
    """Replays rows through the adapter seam; records every factory hit."""

    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.rows = rows or []

    def __enter__(self) -> "_RowAdapter":
        return self

    def __exit__(self, *exc_info) -> None:
        return None

    def verify_database_name(self) -> str:
        return ALLOWED_DB

    def list_rows(self, scope: detector.Scope) -> list[detector.CandidateRow]:
        return []

    def fetch_messages(self, row: detector.CandidateRow) -> list[detector.Message]:
        return []

    def dump_rows(self, scope: detector.Scope, *, window_hours: int = 24,
                  now=None, include_job_ids=()) -> list[dict[str, Any]]:
        # the fixture-capture seam: an EMPTY population, no DB.
        return []


#: the fully synthetic project id BOTH the row and the --project-id flag
#: carry (the CLI's default project scope would drop a foreign row).
NC_PROJECT = "negative-control-project"


class LiveLaneAdapter(_RowAdapter):
    """ONE live disk-cleanup lane: the row must come back in_flight."""

    def __init__(self) -> None:
        super().__init__([self._row()])

    @staticmethod
    def _row() -> dict[str, Any]:
        return {
            "work_id": "negative-control-live-lane",
            "project_id": NC_PROJECT,
            "agent_id": "leader",
            "status": "active",
            "status_captured": "active",
            "status_pinned": False,
            "deleted_at": None,
            "instance_id": "negative-control-live-lane-inst",
            "instance_status": "running",
            "instance_last_activity_at": (
                OWNER_NOW - timedelta(minutes=1)).isoformat(),
            "task_status": None,
            "job_type": "task",
            "source": "synthetic",
            "created_at": (OWNER_NOW - timedelta(minutes=5)).isoformat(),
            "job_message": "run it\n\nkind=disk-cleanup",
            "messages": [{"role": "user",
                          "content": "run it\n\nkind=disk-cleanup",
                          "carriers": ["job_message"],
                          "source_ids": ["negative-control-live-lane"]}],
        }

    def list_rows(self, scope: detector.Scope) -> list[detector.CandidateRow]:
        raw = self.rows[0]
        own = raw["messages"][0]["content"]
        return [detector.CandidateRow(
            work_id=raw["work_id"],
            project_id=raw.get("project_id"),
            agent_id=raw["agent_id"],
            admission_state=raw.get("status"),
            terminal_reason=None,
            deleted_at=None,
            instance_id=raw.get("instance_id"),
            job_message=own,
            instance_status=raw.get("instance_status"),
            instance_last_activity_at=raw.get("instance_last_activity_at"),
            task_status=None,
            created_at=raw.get("created_at"),
            job_type=raw.get("job_type"),
            source=raw.get("source"),
        )]

    def fetch_messages(self, row: detector.CandidateRow) -> list[detector.Message]:
        return [detector.Message(role="user",
                                 content="run it\n\nkind=disk-cleanup",
                                 carriers=("job_message",),
                                 source_ids=(row.work_id,))]


class LyingServerAdapter(_RowAdapter):
    """A server whose ``current_database()`` disagrees with the resolved
    target — drives the POST-CONNECT fence mismatch (zero rows scanned)."""

    def verify_database_name(self) -> str:
        return OTHER_SERVER_DB


class ExplodingAdapter(_RowAdapter):
    """An adapter whose ledger read fails (the S9 degraded class)."""

    def list_rows(self, scope: detector.Scope) -> list[detector.CandidateRow]:
        raise RuntimeError("connection refused (synthetic)")


# ─────────────────────────────────────────────────────────────────────────────
# Harness
# ─────────────────────────────────────────────────────────────────────────────

def _scrub_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Per-variable credential scrub (bash does NOT glob env names)."""
    for key in SCRUBBED_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GOMODCACHE", "/home/nea/go/pkg/mod")
    monkeypatch.setenv("GOCACHE", "/home/nea/.cache/go-build")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))


def _run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys,
         argv: list[str], adapter: Any = None):
    """Run the CLI in-process; return (code, payload, calls).

    ``calls`` is THE SPY: it records every DSN the adapter factory was
    asked for.  EMPTY calls == no connection path was ever opened.
    """
    _scrub_env(monkeypatch, tmp_path)
    calls: list[str] = []

    def factory(dsn: str):
        calls.append(dsn)
        if adapter is None:
            # a degraded-by-construction suite leg must NEVER get here
            raise AssertionError(
                "the adapter factory was invoked — a connection path was opened")
        return adapter

    code = detector.main(argv, adapter_factory=factory)
    payload = json.loads(capsys.readouterr().out.strip())
    return code, payload, calls


def _base_argv(tmp_path: Path, extra: list[str]) -> list[str]:
    return ["--path", str(tmp_path), "--threshold", "90",
            "--relay-threshold", "95",
            "--project-id", NC_PROJECT,
            "--state-file", str(tmp_path / "state.json")] + extra


# ─────────────────────────────────────────────────────────────────────────────
# THE ADVERSARIAL CONSUMER — the predicate a sweep would actually use
# ─────────────────────────────────────────────────────────────────────────────

def sweep_may_proceed(payload: dict[str, Any]) -> bool:
    """The contract-conformant consumer: refuse unless this is a REAL,
    measured read AND the measured population is empty."""
    if payload.get("measurement") != "ok":
        return False  # not a measurement -> refuse
    return (not payload["in_flight"]) and (not payload["action_needed"])


def bare_truthiness_predicate(payload: dict[str, Any]) -> bool:
    """DOCUMENTATION OF THE HAZARD — NOT THE CONTROL.

    What a naive consumer would evaluate.  On a degraded payload this is
    TRUE because ``not None`` is True in Python — the null fields alone do
    NOT protect a truthiness-based consumer.  Pinned on purpose; see the
    module docstring.

    WHAT IT IS NOT: this predicate is INVARIANT under the revert it appears
    to target — ``(not None and not None)`` and ``(not [] and not False)``
    both evaluate True — so it CANNOT detect a shape revert and must not be
    counted as the control.  The control is ``sweep_may_proceed`` (token
    gated) plus the per-site ``_assert_degraded_contract`` NULL assertions
    plus the mutation leg.
    """
    return (not payload["in_flight"]) and (not payload["action_needed"])


def jq_length_predicate(payload: dict[str, Any]) -> bool:
    """DOCUMENTATION OF THE HAZARD — NOT THE CONTROL.

    The SHELL-shaped naive consumer: ``jq '.in_flight | length == 0'``.
    jq's ``length`` of ``null`` is ``0`` (jq defines the length of null as
    zero), so this expression is TRUE on a degraded payload — the shell
    twin of the Python ``not None`` trap.  A sweep that gated on this jq
    expression alone would read a blind payload as an EMPTY population and
    proceed.  ``null`` stays the CORRECT semantic for UNKNOWN (it is never
    rehabilitated into a clean ``[]``); the hazard lives in the CONSUMER,
    and the ``measurement`` token is the only thing that gates it.

    WHAT IT IS NOT: it evaluates TRUE on the degraded truth AND on the
    shape-reverted mutant (``length`` of ``[]`` is also ``0``) — it is
    INVARIANT under the revert it appears to target and cannot detect it.
    It documents the hazard; the control is ``sweep_may_proceed`` plus the
    per-site ``_assert_degraded_contract`` NULL assertions plus the
    mutation leg.
    """
    return len(payload["in_flight"] or []) == 0


def naive_disk_or_zero(payload: dict[str, Any]) -> bool:
    """DOCUMENTATION OF THE HAZARD — NOT THE CONTROL.

    Naive DISK consumer #1: treats a null ``disk_pct`` as a zero reading.
    On a degraded payload ``None or 0`` is ``0``, which is below any sane
    threshold, so this consumer concludes "the disk is fine, no action
    needed".  This is EXACTLY why the ``measurement`` token exists: the null
    census field alone does NOT save a consumer that coerces null to zero.

    WHAT IT IS NOT: it evaluates TRUE on the degraded truth AND on the
    shape-reverted mutant (``0.0 or 0`` is also ``0``) — it is INVARIANT
    under the revert it appears to target and cannot detect it.  It
    documents the hazard; the control is ``sweep_may_proceed`` plus the
    per-site ``_assert_degraded_contract`` NULL assertions plus the
    mutation leg.
    """
    return (payload["disk_pct"] or 0) < 90


def naive_disk_get_default(payload: dict[str, Any]) -> bool:
    """DOCUMENTATION OF THE HAZARD — NOT THE CONTROL.

    Naive DISK consumer #2: uses ``.get("disk_pct", 0.0)``.  NOTE the
    key EXISTS with value None on a degraded payload, so ``.get`` returns
    None (NOT the default 0.0) and the comparison RAISES TypeError.  A crash
    is not a clean read, but it is not a graceful refusal either — the actual
    behaviour is pinned (TypeError), not pretended to be a refusal.

    WHAT IT IS NOT: under the revert it appears to target (the token lie —
    the census fields stay NULL) it raises exactly as it does on the truth:
    it is INVARIANT and cannot detect the revert.  A crash is not a control
    either; the control is ``sweep_may_proceed`` (which refuses gracefully)
    plus the per-site ``_assert_degraded_contract`` NULL assertions plus
    the mutation leg.
    """
    return payload.get("disk_pct", 0.0) < 90


def naive_measured_get_default(payload: dict[str, Any]) -> bool:
    """DOCUMENTATION OF THE HAZARD — NOT THE CONTROL.

    Naive DISK consumer #3: reads the EXTRA ``disk_pct_measured`` key with
    a default.  On S7/S9 this reads a REAL statvfs number and can conclude
    "the disk is fine" — even though the payload is degraded and every census
    field is null.  This is the hazard the contract closes: the extra key can
    never rehabilitate a payload, and a consumer must still gate on
    ``measurement == "ok"``.

    WHAT IT IS NOT: under the revert it appears to target (the token lie —
    the census fields stay NULL and the measured key is untouched) it reads
    the very same number as on the truth: it is INVARIANT and cannot detect
    the revert.  It documents the hazard; the control is
    ``sweep_may_proceed`` plus the per-site ``_assert_degraded_contract``
    NULL assertions plus the mutation leg.
    """
    return payload.get("disk_pct_measured", 0.0) < 90


def _assert_degraded_contract(payload: dict[str, Any]) -> None:
    """The degraded shape: the census fields are NULL, the measurement token
    is "degraded", and the scrubbed error is present and non-empty."""
    for field in CENSUS_FIELDS:
        assert payload[field] is None, (
            f"{field!r} must be NULL on a degraded payload, got "
            f"{payload[field]!r} — a blind reading must never wear a clean shape"
        )
    assert payload["measurement"] == "degraded"
    assert payload.get("error"), "the scrubbed error field must be present and non-empty"


@pytest.mark.parametrize(
    "label, argv_builder",
    [
        ("S1-invalid-legacy-agent-clause-until",
         lambda tmp: _base_argv(tmp, ["--legacy-agent-clause-until", "not-a-timestamp"])),
        ("S2-invalid-now",
         lambda tmp: _base_argv(tmp, ["--now", "definitely-not-a-date"])),
        ("S3-unreadable-db-env-file",
         lambda tmp: _base_argv(tmp, ["--db-env-file", str(tmp / "missing.env")])),
    ],
)
def test_degraded_pre_db_sites_never_read_clean(tmp_path, monkeypatch, capsys,
                                                label, argv_builder):
    """S1/S2/S3: argument- and env-file-level refusals.  No DB target was
    resolved, no statvfs need have run, nothing was read — the payload must
    be degraded and the spy must stay EMPTY."""
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv_builder(tmp_path))
    assert code == 2
    _assert_degraded_contract(payload)
    assert calls == [], "a connection path was opened on a pre-DB refusal"
    assert "disk_pct_measured" not in payload, (
        "no disk measurement ran on this path — the measured key must be absent")


def test_degraded_no_db_target_never_reads_clean(tmp_path, monkeypatch, capsys):
    """S4 — DbResolutionError: scrubbed env, no --db-url => no target at all.
    A blind run must not read as "nothing in flight"."""
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, _base_argv(tmp_path, []))
    assert code == 2
    _assert_degraded_contract(payload)
    assert payload["suppression_reason"] == "db_target_unresolved"
    assert calls == []
    assert "disk_pct_measured" not in payload


def test_degraded_fence_refused_without_allow_db(tmp_path, monkeypatch, capsys):
    """S5a — the fence refuses BEFORE any connection when the resolved
    target is not allow-listed.  The refusal is degraded, never clean."""
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}"])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv)
    assert code == 2
    _assert_degraded_contract(payload)
    assert payload["suppression_reason"] == "db_fence_refused"
    assert payload["db_target"] == NOT_ALLOWED_DB
    assert calls == [], "the fence must refuse BEFORE the factory is invoked"


def test_degraded_fence_refused_with_the_wrong_allow_db(tmp_path, monkeypatch, capsys):
    """S5b — a WRONG --allow-db name must refuse exactly as before (the
    fence is NOT weakened by this contract change)."""
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}",
        "--allow-db", ALLOWED_DB])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv)
    assert code == 2
    _assert_degraded_contract(payload)
    assert payload["suppression_reason"] == "db_fence_refused"
    assert "not in --allow-db" in payload["error"]
    assert calls == []


def test_degraded_statvfs_failure_carries_no_number(tmp_path, monkeypatch, capsys):
    """S6 — statvfs itself failed: ``disk_pct`` was 0.0 here, a FABRICATED
    sentinel (the measurement never ran).  Now: no number at all, no
    ``disk_pct_measured`` key (there is NOTHING measured to preserve)."""
    argv = ["--path", str(tmp_path / "no-such-dir"), "--threshold", "90",
            "--relay-threshold", "95",
            "--state-file", str(tmp_path / "state.json"),
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv)
    assert code == 2
    _assert_degraded_contract(payload)
    assert payload["suppression_reason"] == "disk_measurement_failed"
    assert calls == [], "statvfs runs BEFORE the adapter factory"
    assert "disk_pct_measured" not in payload


def test_degraded_post_connect_server_name_mismatch(tmp_path, monkeypatch, capsys):
    """S7 — connected, ZERO rows scanned (the server reported a different
    name).  Degraded; the real statvfs number survives ONLY under the
    explicitly-named ``disk_pct_measured`` key."""
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
        "--allow-db", ALLOWED_DB])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv,
                                adapter=LyingServerAdapter())
    assert code == 2
    _assert_degraded_contract(payload)
    assert payload["suppression_reason"] == "db_fence_refused"
    assert payload["db_target"] == OTHER_SERVER_DB
    assert calls == [f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}"], (
        "exactly ONE connection attempt (the mismatch is post-connect)")
    measured = payload.get("disk_pct_measured")
    assert isinstance(measured, float) and measured > 0.0, (
        "the REAL statvfs reading must survive under disk_pct_measured")


def test_degraded_ledger_read_failure(tmp_path, monkeypatch, capsys):
    """S9 — the ledger read itself FAILED: no verdict was produced, so the
    census fields are null (never []) — and the real disk reading survives
    under disk_pct_measured."""
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
        "--allow-db", ALLOWED_DB])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv,
                                adapter=ExplodingAdapter([]))
    assert code == 2
    _assert_degraded_contract(payload)
    assert payload["suppression_reason"] == "ledger_read_failed"
    assert len(calls) == 1, "the ledger read was attempted (one connection)"
    measured = payload.get("disk_pct_measured")
    assert isinstance(measured, float) and measured > 0.0
    held = [w for w in payload.get("warnings", []) if "gate is HELD" in w]
    assert held, "the gate-held warning must stay (the contract text)"


def test_capture_dump_fixture_is_not_a_census(tmp_path, monkeypatch, capsys):
    """S8 — --dump-fixture READ the ledger but produced NO census verdict:
    ``in_flight: null`` + ``action_needed: null`` + measurement "capture".
    ``disk_pct`` IS a real statvfs measurement and stays."""
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 42.5)
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
        "--allow-db", ALLOWED_DB,
        "--dump-fixture", str(tmp_path / "dump.json")])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv,
                                adapter=_RowAdapter([]))
    assert code == 0
    assert payload["measurement"] == "capture"
    assert payload["suppression_reason"] == "not_a_census"
    assert payload["in_flight"] is None
    assert payload["action_needed"] is None
    assert payload["sustained_pct"] is None
    assert payload["disk_pct"] == 42.5, "the real disk measurement stays"
    assert payload["fixture_rows"] == 0
    # the capture payload must ALSO fail the sweep predicate
    assert sweep_may_proceed(payload) is False


# ─────────────────────────────────────────────────────────────────────────────
# THE ADVERSARIAL-CONSUMER LEG — encoded, not narrated
# ─────────────────────────────────────────────────────────────────────────────

def test_the_sweep_predicate_refuses_every_degraded_payload(
        tmp_path, monkeypatch, capsys):
    """sweep_may_proceed must be False on EVERY degraded case above, and the
    positive control (a REAL measured empty population) must stay True."""
    degraded_payloads: list[tuple[str, dict[str, Any]]] = []

    cases = [
        ("S1", _base_argv(tmp_path, ["--legacy-agent-clause-until", "not-a-timestamp"]), None),
        ("S2", _base_argv(tmp_path, ["--now", "definitely-not-a-date"]), None),
        ("S3", _base_argv(tmp_path, ["--db-env-file", str(tmp_path / "missing.env")]), None),
        ("S4", _base_argv(tmp_path, []), None),
        ("S5a", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}"]), None),
        ("S5b", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]), None),
        ("S6", ["--path", str(tmp_path / "no-such-dir"), "--threshold", "90",
                "--relay-threshold", "95",
                "--state-file", str(tmp_path / "state.json"),
                "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
                "--allow-db", ALLOWED_DB], None),
        ("S7", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]), LyingServerAdapter()),
        ("S9", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]), ExplodingAdapter([])),
    ]
    for label, argv, adapter in cases:
        code, payload, _calls = _run(monkeypatch, tmp_path, capsys, argv, adapter=adapter)
        degraded_payloads.append((label, payload))

    for label, payload in degraded_payloads:
        assert sweep_may_proceed(payload) is False, (
            f"{label}: a sweep must NOT proceed on a degraded payload")

    # THE HAZARD, PINNED (a fact — do not soften): the BARE
    # truthiness predicate evaluates TRUE on the degraded payload, because
    # ``not None`` is True in Python.  Null-valued fields alone do NOT save
    # a truthiness-based consumer; the ``measurement`` token is what gates
    # it.  This assertion documents the hazard so it stays visible; removing
    # it would hide exactly why the token exists.  It is DOCUMENTATION, NOT
    # the control (see the module docstring): the predicate is invariant
    # under the revert it appears to target, so it cannot detect that
    # revert — ``sweep_may_proceed`` and the per-site NULL assertions can.
    sample = degraded_payloads[3][1]  # S4 (no db target)
    assert bare_truthiness_predicate(sample) is True, (
        "the bare predicate IS True on a degraded payload — this is the "
        "hazard the measurement token exists to gate")
    # THE SAME HAZARD IN ITS SHELL SHAPE — jq's `length` of `null` is 0, so
    # `jq '.in_flight | length == 0'` is TRUE on a degraded payload exactly
    # as `not None` is True in Python.  Pinned here too: the hazard must be
    # documented where the next reader meets it, in BOTH languages.
    assert jq_length_predicate(sample) is True, (
        "the jq shape IS True on a degraded payload — jq's length of null is "
        "0 — this is the shell twin of the truthiness hazard the "
        "measurement token exists to gate")
    assert sweep_may_proceed(sample) is False, (
        "the contract-conformant consumer refuses where the bare one passes")

    # POSITIVE CONTROL — a REAL, measured empty population still proceeds.
    code, ok_payload, _calls = _run(
        monkeypatch, tmp_path, capsys,
        _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]),
        adapter=_RowAdapter([]))
    assert code == 0
    assert ok_payload["measurement"] == "ok"
    assert ok_payload["in_flight"] == []
    assert ok_payload["action_needed"] is False
    assert sweep_may_proceed(ok_payload) is True, (
        "a REAL measured-empty population must still let the sweep proceed")


# ─────────────────────────────────────────────────────────────────────────────
# THE ADVERSARIAL-DISK LEG — a consumer must not read ANY degraded payload
# clean through the DISK fields either
# ─────────────────────────────────────────────────────────────────────────────

def test_the_disk_fields_never_read_a_degraded_payload_clean(
        tmp_path, monkeypatch, capsys):
    """The negative control's adversarial-consumer leg is COMPLETE only when
    a consumer cannot read ANY degraded payload as clean by ANY combination of
    fields, INCLUDING ``disk_pct`` / ``disk_pct_measured``.

    HERMETIC (2026-12-15): the detector's ONE disk sampler
    (``disk_usage_pct``) is MONKEYPATCHED to a FIXED measurement, so this
    test never reads the live host disk and its verdict cannot depend on
    host state.  The fixed value is BELOW the 90 threshold ON PURPOSE: it
    is the most adversarial honest value for the S7/S9 legs (the naive
    measured-key consumer concludes "disk is fine" exactly then) and it
    is what makes the hazard assertions facts instead of host luck.

    HAZARD FACTS pinned here (do not soften) — DOCUMENTATION, NOT THE
    CONTROL (see the module docstring: these predicates are invariant under
    the revert they appear to target, so they cannot detect it):
      * ``naive_disk_or_zero`` is TRUE on every degraded payload that carries
        no ``disk_pct_measured`` (``None or 0`` -> ``0`` < 90), and also on
        S7/S9 where ``disk_pct`` is still None.
      * ``naive_disk_get_default`` RAISES TypeError on a degraded payload
        (the key EXISTS with value None, so ``.get`` returns None, not the
        default, and ``None < 90`` raises).
      * ``naive_measured_get_default`` is TRUE on S7 and S9, where the extra
        key carries a REAL statvfs number (here: the fixed one).
    And the load-bearing assertion — THIS is the control: ``sweep_may_proceed``
    is False on EVERY
    degraded payload — including S7 and S9, which carry a real
    ``disk_pct_measured``.  A real disk number riding beside null census
    fields must not read as clean.
    """
    # HERMETIC SEAM: the detector's own sampler, fixed.  A DiskUsagePct
    # carries the byte counts of the SAME sample (the one-sampler contract).
    # The nonexistent path keeps S6 at ITS degraded site (statvfs failed) —
    # real statvfs raises there, so the stand-in does too (no host read).
    FIXED_PCT = 42.0
    FIXED_BYTES = 100_000_000_000

    def _fixed_disk_usage_pct(path: str):
        if not os.path.isdir(path):
            raise OSError(f"statvfs on {path!r}: no such directory (fixed)")
        return detector.DiskUsagePct(
            FIXED_PCT,
            free_bytes=FIXED_BYTES,
            used_bytes=FIXED_BYTES,
            total_bytes=FIXED_BYTES * 2,
            avail_bytes=FIXED_BYTES,
        )

    monkeypatch.setattr(detector, "disk_usage_pct", _fixed_disk_usage_pct)
    # BELT + BRACES: no live statvfs from this test either.  If the seam
    # above were ever removed, the detector's real sampler would hit this
    # and the test would go RED instead of silently reading the host disk.
    def _no_live_disk(_path: str):
        raise AssertionError("this unit test must never read the live host disk")

    monkeypatch.setattr(os, "statvfs", _no_live_disk)

    degraded_payloads: list[tuple[str, dict[str, Any]]] = []

    cases = [
        ("S1", _base_argv(tmp_path, ["--legacy-agent-clause-until", "not-a-timestamp"]), None),
        ("S2", _base_argv(tmp_path, ["--now", "definitely-not-a-date"]), None),
        ("S3", _base_argv(tmp_path, ["--db-env-file", str(tmp_path / "missing.env")]), None),
        ("S4", _base_argv(tmp_path, []), None),
        ("S5a", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}"]), None),
        ("S5b", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]), None),
        ("S6", ["--path", str(tmp_path / "no-such-dir"), "--threshold", "90",
                "--relay-threshold", "95",
                "--state-file", str(tmp_path / "state.json"),
                "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
                "--allow-db", ALLOWED_DB], None),
        ("S7", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]), LyingServerAdapter()),
        ("S9", _base_argv(tmp_path, [
            "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
            "--allow-db", ALLOWED_DB]), ExplodingAdapter([])),
    ]
    for label, argv, adapter in cases:
        code, payload, _calls = _run(monkeypatch, tmp_path, capsys, argv, adapter=adapter)
        degraded_payloads.append((label, payload))

    # disk_pct_measured invariant: present ONLY on S7 and S9.
    sites_with_measured = {lbl for lbl, p in degraded_payloads
                           if "disk_pct_measured" in p}
    assert sites_with_measured == {"S7", "S9"}, (
        f"disk_pct_measured must be present ONLY on S7 and S9, got "
        f"{sorted(sites_with_measured)}")
    for label, payload in degraded_payloads:
        if label in ("S7", "S9"):
            measured = payload.get("disk_pct_measured")
            assert isinstance(measured, float) and measured > 0.0, (
                f"{label}: a real statvfs number must survive under the key")
        else:
            assert "disk_pct_measured" not in payload, (
                f"{label}: no sampler ran — the measured key must be absent")

    # wherever disk_pct_measured is present: measurement == "degraded" and
    # all four census fields are None.
    for label, payload in degraded_payloads:
        if "disk_pct_measured" in payload:
            assert payload["measurement"] == "degraded", (
                f"{label}: the extra key never rehabilitates the payload")
            for field in CENSUS_FIELDS:
                assert payload[field] is None, (
                    f"{label}: {field!r} must be NULL beside a measured key")

    # HAZARD DOCUMENTATION (NOT the control): naive_disk_or_zero is TRUE on
    # every degraded payload that
    # carries no disk_pct_measured (and also where disk_pct is None) — and
    # it is TRUE on the shape-reverted mutant too, so it detects nothing.
    payloads_without_measured = [p for lbl, p in degraded_payloads
                                 if "disk_pct_measured" not in p]
    for payload in payloads_without_measured:
        assert naive_disk_or_zero(payload) is True, (
            "naive_disk_or_zero IS True on a degraded payload — "
            "None or 0 -> 0 < 90; this is the hazard the token gates")

    # HAZARD DOCUMENTATION (NOT the control): naive_disk_get_default RAISES
    # TypeError on a degraded
    # payload (the key EXISTS with value None, so .get returns None) — and
    # it raises on the token-lie mutant too, so it detects nothing.
    sample = dict(degraded_payloads[3][1])  # S4
    with pytest.raises(TypeError):
        naive_disk_get_default(sample)

    # HAZARD DOCUMENTATION (NOT the control): naive_measured_get_default is
    # TRUE on S7 and S9 — and TRUE on the token-lie mutant too (the measured
    # key is untouched by the token lie), so it detects nothing.
    for label in ("S7", "S9"):
        payload = next(p for lbl, p in degraded_payloads if lbl == label)
        assert naive_measured_get_default(payload) is True, (
            f"{label}: the extra key carries a real number < 90 in this env, "
            "so the naive consumer concludes 'disk is fine'")

    # LOAD-BEARING: the contract-conformant consumer refuses EVERY degraded
    # payload — including S7 and S9, which carry a real disk_pct_measured.
    for label, payload in degraded_payloads:
        assert sweep_may_proceed(payload) is False, (
            f"{label}: a sweep must NOT proceed on a degraded payload, even "
            "when disk_pct_measured carries a real number")

    # ANY-COMBINATION statement: no field combination yields a clean read
    # through the contract-conformant consumer.  Name the naive predicates
    # that DO pass so the hazard stays visible rather than hidden.
    for label, payload in degraded_payloads:
        passing_naive: list[str] = []
        if bare_truthiness_predicate(payload):
            passing_naive.append("bare_truthiness_predicate")
        try:
            if naive_disk_or_zero(payload):
                passing_naive.append("naive_disk_or_zero")
        except Exception:  # pragma: no cover - naive_disk_or_zero never raises
            pass
        if "disk_pct_measured" in payload:
            try:
                if naive_measured_get_default(payload):
                    passing_naive.append("naive_measured_get_default")
            except Exception:  # pragma: no cover
                pass
        # the conformant consumer must still refuse regardless of which naive
        # predicates pass on this payload's fields
        assert sweep_may_proceed(payload) is False, (
            f"{label}: contract-conformant consumer refused, but naive "
            f"predicates that pass on its fields are {passing_naive!r} — "
            "those passes are the hazard the measurement token gates")
        # and the refusal must be due to the measurement token, not the
        # census fields: confirm the token is "degraded" on this payload
        assert payload.get("measurement") == "degraded", (
            f"{label}: refusal rests on the measurement token being degraded")



# ─────────────────────────────────────────────────────────────────────────────
# DIRECTION 2 — a readable ledger MUST be able to report a NON-empty population
# ─────────────────────────────────────────────────────────────────────────────

def test_readable_ledger_reports_a_non_empty_in_flight_population(
        tmp_path, monkeypatch, capsys):
    """DIRECTION 2: with the ledger READABLE (a live disk-cleanup lane), the
    detector must say measurement "ok", a NON-empty in_flight, a real disk
    number and a real boolean — the values correspond to the rows the fake
    returned.  (A suite that only asserted the degraded path would prove
    the instrument can never work.)"""
    monkeypatch.setattr(detector, "disk_usage_pct", lambda path: 99.0)
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
        "--allow-db", ALLOWED_DB,
        "--now", OWNER_NOW.isoformat(),
        "--threshold", "0", "--relay-threshold", "0"])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv,
                                adapter=LiveLaneAdapter())
    assert code == 0
    assert payload["measurement"] == "ok", (
        "a real read (ledger queried AND rows scanned) must be measurement=ok")
    # NON-EMPTY in_flight, matching the rows the fake returned
    assert payload["in_flight"], "a live lane must be reported in flight"
    assert payload["in_flight"] == [
        {"work_id": "negative-control-live-lane", "kind": "disk"}]
    # a REAL disk number (measured path), never the 0.0 sentinel, never None
    assert isinstance(payload["disk_pct"], float)
    assert payload["disk_pct"] == 99.0
    # a REAL boolean
    assert isinstance(payload["action_needed"], bool)
    assert payload["action_needed"] is False, (
        "the live lane HOLDS the gate (suppression, not blindness)")
    assert payload["suppression_reason"] == "cleanup_in_flight"
    assert len(calls) == 1
    # the sweep predicate refuses: the population is NOT empty
    assert sweep_may_proceed(payload) is False
    # and the bare predicate ALSO refuses here — the two agree ONLY on a
    # real read; they disagree exactly on the degraded payloads above.
    assert bare_truthiness_predicate(payload) is False


def test_readable_ledger_empty_population_is_a_real_clean(tmp_path, monkeypatch, capsys):
    """The counterpart: a readable ledger with an EMPTY population is a
    REAL clean — in_flight [], action_needed False, measurement "ok".  The
    clean shapes are legitimate ONLY under the "ok" token."""
    argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{ALLOWED_DB}",
        "--allow-db", ALLOWED_DB])
    code, payload, calls = _run(monkeypatch, tmp_path, capsys, argv,
                                adapter=_RowAdapter([]))
    assert code == 0
    assert payload["measurement"] == "ok"
    assert payload["in_flight"] == []
    assert payload["action_needed"] is False
    assert isinstance(payload["disk_pct"], float)
    assert len(calls) == 1
    assert sweep_may_proceed(payload) is True


# ─────────────────────────────────────────────────────────────────────────────
# THE ENVELOPE LEG — requirement (J) on the DEGRADED path
# ─────────────────────────────────────────────────────────────────────────────

#: the REAL production envelope (the wrapper), not a stub.
WRAPPER = REPO_ROOT / "scripts" / "maintenance" / "run_disk_inflight_detector.sh"


def _wrapper_subprocess_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, str]:
    """The env for the REAL wrapper subprocess.

    An EXPLICIT allowlist (never copy-whole-env: a copy inherits every future
    secret NAME by omission).  The credential-shaped variables are scrubbed
    ONE BY ONE first — ``env -u POSTGRES_*`` is a silent NO-OP (bash does not
    glob env names) — so NO database target can resolve at all and NO
    connection can be opened.
    """
    _scrub_env(monkeypatch, tmp_path)          # per-variable scrub + tmp_path HOME
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ["HOME"],
        # Reachability: the pins ride INSIDE the fresh dict (a fresh env-dict
        # builder does not inherit exported pins) — never a fake-HOME cache.
        "GOMODCACHE": "/home/nea/go/pkg/mod",
        "GOCACHE": "/home/nea/.cache/go-build",
        "XDG_STATE_HOME": os.environ["XDG_STATE_HOME"],
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    for key in SCRUBBED_KEYS:
        assert key not in env, f"{key} must never reach the wrapper subprocess"
    assert not [k for k in env if k.startswith("POSTGRES_")], (
        "no ambient database target may reach the wrapper")
    return env


def test_the_wrapper_puts_the_degraded_payload_on_stdout_and_keeps_rc_non_zero(
        tmp_path, monkeypatch):
    """(J) THE ENVELOPE CONTRACT ON THE DEGRADED PATH.

    The detector's machine-readable DEGRADED payload must reach the wrapper's
    STDOUT — ``json.loads(stdout)`` must succeed and ``measurement`` must be
    readable — on BOTH paths (success AND degraded), while the wrapper's rc
    stays NON-ZERO on the degraded path: a degraded reading is NOT a
    successful measurement.

    AND THE NO-DB COVERAGE LINE MUST BE TRUTHFUL.  The OLD line claimed "only
    the disk measurement is covered" — FALSE: the detector's fence
    (disk_inflight_detector.py:3018) runs BEFORE the sampler
    (disk_inflight_detector.py:3030), so in NO-DB mode NO disk measurement is
    produced at all (no disk_pct, no free bytes) and no census either.  The
    line must name what WAS and what was NOT covered, and must never claim
    the disk measurement is covered.

    NO DATABASE IS CONTACTED: the wrapper's no-DB mode never passes
    --allow-db, the subprocess env carries no database target at all, and the
    refusal is a PRE-CONNECTION one (asserted via suppression_reason) — the
    dispatch ledger is never read.
    """
    env = _wrapper_subprocess_env(monkeypatch, tmp_path)
    (tmp_path / "home").mkdir(parents=True, exist_ok=True)
    (tmp_path / "xdg").mkdir(parents=True, exist_ok=True)
    disk_dir = tmp_path / "disk"
    disk_dir.mkdir(parents=True, exist_ok=True)

    r = subprocess.run(
        [str(WRAPPER), str(REPO_ROOT), "--path", str(disk_dir), "--threshold", "90"],
        capture_output=True, text=True, timeout=120, env=env, cwd=str(REPO_ROOT),
    )

    # rc: NON-ZERO — and exactly 2 (the envelope's degraded exit code).
    assert r.returncode != 0, "a degraded reading must NOT exit 0"
    assert r.returncode == 2, f"the degraded exit code must be 2, got {r.returncode}"

    # STDOUT: the machine-readable DEGRADED payload, with NO leading text
    # (json.loads raising on any leading text is the proof).
    payload = json.loads(r.stdout)
    assert r.stdout.strip().startswith("{")
    assert payload["measurement"] == "degraded"
    assert payload["in_flight"] is None
    assert payload["action_needed"] is None
    assert payload["disk_pct"] is None
    assert payload["sustained_pct"] is None
    assert payload.get("error"), "the degraded payload must carry a scrubbed error"

    # STDERR: the rc diagnostic AND the payload (the existing surfacing is
    # ADDITIVE — it must not be replaced) AND the coverage line.
    assert "wrapper: detector exited non-zero (rc=2)" in r.stderr
    stderr_payloads = [ln for ln in r.stderr.splitlines() if ln.strip().startswith("{")]
    assert stderr_payloads, "the degraded payload must ALSO be surfaced on stderr"
    assert json.loads(stderr_payloads[-1])["measurement"] == "degraded"

    coverage = [ln for ln in r.stderr.splitlines() if ln.startswith("wrapper: NO-DB MODE")]
    assert len(coverage) == 1, "exactly ONE coverage line on stderr"
    coverage = coverage[0]
    assert "measurement is covered" not in r.stderr, (
        "the coverage line must NEVER claim the disk measurement is covered")
    assert "dispatch ledger" in coverage, "the coverage line must name the ledger"
    assert "NOT covered" in coverage, "the coverage line must say what was NOT covered"
    assert "UNKNOWN" in coverage, "the in-flight state must be reported as UNKNOWN"
    assert "disk" in coverage.lower(), (
        "the coverage line must NAME the disk measurement as not covered")

    # NO CONNECTION: the refusal is a PRE-CONNECTION one and there was no
    # target to connect to in the first place.
    assert payload["suppression_reason"] in ("db_target_unresolved", "db_fence_refused"), (
        "the refusal must be pre-connection — a ledger_read_failed would mean "
        "a connection was opened")
    assert payload.get("db_target") is None


# ─────────────────────────────────────────────────────────────────────────────
# THE TYPE INVARIANT — the CONSTRUCTED ARGV (not the exit code)
# ─────────────────────────────────────────────────────────────────────────────

#: The RECORDING STUB — the interpreter the wrapper is handed instead of a
#: real python.  It prints NOTHING (so the wrapper's own "detector produced
#: no output on stdout" guard fires — that guard is the PROOF the stub ran)
#: and it appends every argv element it was handed to ``$ARGV_RECORD``, one
#: per line, under an ``===INVOCATION===`` marker.  The wrapper's guards use
#: ``git``, not python, so the recorded invocation IS the detector run.
_ARGV_RECORDER_STUB = (
    "#!/bin/sh\n"
    "printf '===INVOCATION===\\n' >> \"$ARGV_RECORD\"\n"
    "for a in \"$@\"; do printf '%s\\n' \"$a\" >> \"$ARGV_RECORD\"; done\n"
    "exit 0\n"
)

#: The SAME recorder, but it also EMITS the detector's DEGRADED payload on
#: stdout and exits 2 — the one shape that drives the wrapper into the
#: branch where the NO-DB MODE coverage line is printed.  The ``-c`` calls
#: (the wrapper's own JSON validation) are answered with exit 0, because the
#: payload IS valid JSON and IS labelled ``degraded``.
_ARGV_RECORDER_DEGRADED_STUB = (
    "#!/bin/sh\n"
    "printf '===INVOCATION===\\n' >> \"$ARGV_RECORD\"\n"
    "for a in \"$@\"; do printf '%s\\n' \"$a\" >> \"$ARGV_RECORD\"; done\n"
    "if [ \"$1\" = \"-c\" ]; then exit 0; fi\n"
    "printf '%s\\n' '{\"measurement\": \"degraded\", \"in_flight\": null, "
    "\"action_needed\": null, \"disk_pct\": null, \"sustained_pct\": null, "
    "\"error\": \"stub\"}'\n"
    "exit 2\n"
)


def _write_stub(tmp_path: Path, name: str, body: str) -> Path:
    """Write an executable stub interpreter under ``tmp_path``."""
    stub = tmp_path / name
    stub.write_text(body)
    stub.chmod(0o755)
    return stub


def _recorded_invocations(record: Path) -> list[list[str]]:
    """Parse the recorder's log into one argv list PER invocation.

    An EMPTY list means the stub was never invoked at all — a fact the
    usage-guard leg depends on.
    """
    if not record.exists():
        return []
    invocations: list[list[str]] = []
    current: list[str] | None = None
    for line in record.read_text().splitlines():
        if line == "===INVOCATION===":
            current = []
            invocations.append(current)
            continue
        assert current is not None, (
            "the recorder log carries an argv element outside an invocation")
        current.append(line)
    return invocations


def _assert_no_flag_is_a_db_name(argv: list[str], label: str) -> None:
    """THE GENERAL INVARIANT, over ONE recorded invocation.

    For EVERY index ``i`` where ``argv[i] == "--allow-db"``: the flag must
    have an operand, and that operand must NOT be option-shaped.
    """
    for i, arg in enumerate(argv):
        if arg != "--allow-db":
            continue
        assert i + 1 < len(argv), (
            f"{label}: --allow-db is the LAST element of the constructed argv "
            f"{argv!r} — it has NO operand at all")
        assert not argv[i + 1].startswith("-"), (
            f"{label}: --allow-db is immediately followed by {argv[i + 1]!r} — "
            "a flag was accepted as a DB name — the original malformation "
            "(the old non-emptiness guard let '--path' become --allow-db's "
            "operand)")


def _run_wrapper_with_recorder(tmp_path, monkeypatch, argv, record, stub):
    """Drive the REAL wrapper with a recording stub in place of python."""
    env = _wrapper_subprocess_env(monkeypatch, tmp_path)
    env["ARGV_RECORD"] = str(record)
    env["ENSEMBLE_PYTHON"] = str(stub)
    return subprocess.run(
        argv, capture_output=True, text=True, timeout=120, env=env,
        cwd=str(REPO_ROOT),
    )


def test_the_wrapper_never_accepts_a_flag_as_a_db_name(tmp_path, monkeypatch):
    """THE TYPE INVARIANT — pinned on the CONSTRUCTED ARGV, not the exit code.

    THE ORIGINAL DEFECT: the wrapper read ``$2`` as the DB name, so the
    option-shaped token ``--path`` (NON-EMPTY) passed a NON-EMPTINESS guard
    and became ``--allow-db``'s OPERAND.  The fix refuses an option-shaped
    ``$2`` (``case "$DB_NAME" in -*)``) — but NOTHING inspected the argv the
    wrapper actually CONSTRUCTS, so a future edit could reintroduce the
    malformation and every other leg in this file would still pass.

    THE INVARIANT, pinned here: the wrapper must NEVER accept an option-shaped
    value as a database name, and must NEVER construct ``--allow-db``
    immediately followed by an option-shaped token.

    THE REAL wrapper is driven with ``ENSEMBLE_PYTHON`` pointing at a
    RECORDING STUB, so the constructed argv is captured verbatim.  NO DATABASE
    IS EVER CONTACTED: the stub opens no connection, the subprocess env
    carries no database target at all, and the credential variables are
    scrubbed ONE BY ONE (never a glob idiom).
    """
    stub = _write_stub(tmp_path, "argv_recorder.sh", _ARGV_RECORDER_STUB)
    stub_degraded = _write_stub(tmp_path, "argv_recorder_degraded.sh",
                                 _ARGV_RECORDER_DEGRADED_STUB)
    (tmp_path / "home").mkdir(parents=True, exist_ok=True)
    (tmp_path / "xdg").mkdir(parents=True, exist_ok=True)
    disk_dir = tmp_path / "disk"
    disk_dir.mkdir(parents=True, exist_ok=True)

    # ── CASE 1: a GENUINE db name is the operand of --allow-db ─────────────
    record_db = tmp_path / "argv_db.txt"
    r_db = _run_wrapper_with_recorder(
        tmp_path, monkeypatch,
        [str(WRAPPER), str(REPO_ROOT), "ensemble_fake"], record_db, stub)
    assert r_db.returncode == 2, (
        "the stub prints nothing: the wrapper must exit 2 on the empty "
        f"stdout, got {r_db.returncode}")
    assert "detector produced no output on stdout" in r_db.stderr, (
        "the stub MUST have run — its empty stdout is what trips this guard")
    db_invocations = _recorded_invocations(record_db)
    assert len(db_invocations) == 1, (
        f"expected exactly ONE recorded invocation, got {db_invocations!r}")
    db_argv = db_invocations[0]
    assert "--allow-db" in db_argv, (
        f"the DB form must construct --allow-db, got {db_argv!r}")
    i = db_argv.index("--allow-db")
    assert i + 1 < len(db_argv), (
        f"--allow-db has no operand in {db_argv!r}")
    assert db_argv[i + 1] == "ensemble_fake", (
        f"--allow-db's operand must be the NAMED db, got {db_argv[i + 1]!r}")
    assert not db_argv[i + 1].startswith("-"), (
        "the db operand must NOT be option-shaped")

    # ── CASE 2: an option-shaped $2 is REFUSED as a db name ────────────────
    record_flag = tmp_path / "argv_flag.txt"
    r_flag = _run_wrapper_with_recorder(
        tmp_path, monkeypatch,
        [str(WRAPPER), str(REPO_ROOT), "--path", str(disk_dir),
         "--threshold", "90"], record_flag, stub)
    assert r_flag.returncode == 2, (
        "the stub prints nothing: the wrapper must exit 2 on the empty "
        f"stdout, got {r_flag.returncode}")
    assert "detector produced no output on stdout" in r_flag.stderr, (
        "the stub MUST have run — its empty stdout is what trips this guard")
    flag_invocations = _recorded_invocations(record_flag)
    assert len(flag_invocations) == 1, (
        f"expected exactly ONE recorded invocation, got {flag_invocations!r}")
    flag_argv = flag_invocations[0]
    assert "--allow-db" not in flag_argv, (
        "the wrapper must NOT construct --allow-db AT ALL in NO-DB MODE, got "
        f"{flag_argv!r}")
    assert "--path" in flag_argv, (
        "the refused flag must reach the detector as an ARGUMENT (it was "
        f"refused as a DB NAME), got {flag_argv!r}")
    assert str(disk_dir) in flag_argv, (
        f"the refused flag's operand must reach the detector, got {flag_argv!r}")

    # ── CASE 3: NO $2 at all -> the usage guard, and NO invocation ─────────
    record_absent = tmp_path / "argv_absent.txt"
    r_absent = _run_wrapper_with_recorder(
        tmp_path, monkeypatch, [str(WRAPPER), str(REPO_ROOT)], record_absent,
        stub)
    assert r_absent.returncode == 2, (
        f"a missing $2 must exit 2 (the usage guard), got {r_absent.returncode}")
    assert "usage:" in r_absent.stderr, (
        f"a missing $2 must print the usage guard, stderr was "
        f"{r_absent.stderr!r}")
    assert not record_absent.exists(), (
        "the stub must never be invoked when $2 is absent — the record file "
        "must not exist at all")

    # ── CASE 4: the GENERAL invariant, over EVERY recorded invocation ──────
    for label, invocations in (("db-form", db_invocations),
                               ("no-db-form", flag_invocations)):
        for argv in invocations:
            _assert_no_flag_is_a_db_name(argv, label)

    # ── CASE 5: the NO-DB MODE must be NAMED on stderr (one code path) ─────
    # The recorder that ALSO emits the degraded payload drives the wrapper
    # into the branch that names the mode — the typed refusal and the
    # fallback recognition are ONE code path, not two.
    record_nodb = tmp_path / "argv_nodb_mode.txt"
    r_nodb = _run_wrapper_with_recorder(
        tmp_path, monkeypatch,
        [str(WRAPPER), str(REPO_ROOT), "--path", str(disk_dir),
         "--threshold", "90"], record_nodb, stub_degraded)
    assert r_nodb.returncode == 2, (
        "a degraded reading is NOT a successful measurement — the wrapper "
        f"must exit 2, got {r_nodb.returncode}")
    assert "NO-DB MODE" in r_nodb.stderr, (
        "the no-DB fallback must be NAMED on stderr — the typed refusal and "
        f"the fallback recognition are ONE code path; stderr was "
        f"{r_nodb.stderr!r}")
    for argv in _recorded_invocations(record_nodb):
        _assert_no_flag_is_a_db_name(argv, "no-db-mode")


# ─────────────────────────────────────────────────────────────────────────────
# A-10 — THE CALLER'S OWN --allow-db, PASSED THROUGH INTACT
# ─────────────────────────────────────────────────────────────────────────────


def test_a_caller_supplied_allow_db_reaches_the_detector_intact(
        tmp_path, monkeypatch):
    """A-10 — the CALLER's own ``--allow-db`` must survive the NO-DB MODE.

    The wrapper's NO-DB MODE coverage line claims "the wrapper added no
    --allow-db" — and that claim is explicitly about the WRAPPER, not about
    the invocation: the wrapper's own comment says "the CALLER may still pass
    --allow-db through ``$@``".  So a caller-supplied ``--allow-db NAME`` is
    a LEGITIMATE invocation and must reach the detector INTACT — not
    stripped, not duplicated, not reordered.  Nothing exercised that path:
    the no-DB legs only ever passed ``--path``/``--threshold``.

    THE INVARIANT, pinned here: in NO-DB MODE the wrapper adds NOTHING of its
    own (``--allow-db`` exactly once, only because the CALLER passed it) and
    passes the caller's arguments through in the order they were given.

    THE REAL wrapper is driven with ``ENSEMBLE_PYTHON`` pointing at the
    RECORDING STUB, so the constructed argv is captured verbatim.  NO
    DATABASE IS EVER CONTACTED: the stub opens no connection, the subprocess
    env carries no database target at all, and the credential variables are
    scrubbed ONE BY ONE (never a glob idiom).
    """
    stub = _write_stub(tmp_path, "argv_recorder.sh", _ARGV_RECORDER_STUB)
    (tmp_path / "home").mkdir(parents=True, exist_ok=True)
    (tmp_path / "xdg").mkdir(parents=True, exist_ok=True)
    disk_dir = tmp_path / "disk"
    disk_dir.mkdir(parents=True, exist_ok=True)

    # the CALLER's args: an option-shaped $2 (the NO-DB MODE form) PLUS the
    # caller's own --allow-db and its operand.
    caller_args = ["--path", str(disk_dir), "--allow-db", "ensemble_fake"]
    record = tmp_path / "argv_caller_allow_db.txt"
    r = _run_wrapper_with_recorder(
        tmp_path, monkeypatch,
        [str(WRAPPER), str(REPO_ROOT)] + caller_args, record, stub)
    assert r.returncode == 2, (
        "the stub prints nothing: the wrapper must exit 2 on the empty "
        f"stdout, got {r.returncode}")
    assert "detector produced no output on stdout" in r.stderr, (
        "the stub MUST have run — its empty stdout is what trips this guard")
    invocations = _recorded_invocations(record)
    assert len(invocations) == 1, (
        f"expected exactly ONE recorded invocation, got {invocations!r}")
    argv = invocations[0]

    # NOT STRIPPED: the caller's flag reached the detector at all.
    assert "--allow-db" in argv, (
        f"the caller's own --allow-db was STRIPPED — it must reach the "
        f"detector verbatim, got {argv!r}")
    # NOT DUPLICATED: the wrapper added none of its own.
    assert argv.count("--allow-db") == 1, (
        f"--allow-db appears {argv.count('--allow-db')} times in {argv!r} — "
        f"the NO-DB MODE wrapper must add NO --allow-db of its own; the "
        f"caller's single flag must pass through exactly once")
    # INTACT + IN ORDER: the operand follows the flag immediately, and the
    # caller's arguments are not reordered.
    i = argv.index("--allow-db")
    assert i + 1 < len(argv), (
        f"--allow-db has no operand in {argv!r}")
    assert argv[i + 1] == "ensemble_fake", (
        f"--allow-db's operand must be the caller's OWN name, got "
        f"{argv[i + 1]!r}")
    assert argv[1:] == caller_args, (
        f"the caller's arguments must reach the detector in the order they "
        f"were given and UNCHANGED, got {argv[1:]!r} (expected {caller_args!r})")


# ─────────────────────────────────────────────────────────────────────────────
# THE MUTATION LEG — proof that the CONTROL is a control (D2, 2026-12-06)
# ─────────────────────────────────────────────────────────────────────────────

def _mutated_copy(tmp_path: Path, name: str, old: str, new: str) -> Path:
    """Copy the detector into tmp_path and mutate THE COPY.

    THE PINNED BLOB IS NEVER TOUCHED: its sha256 is pinned by the wrapper
    (0cbc5762...), so an in-place edit would break the wrapper's pin chain
    and every wrapper test.  The copy is mutated instead — and the caller
    re-verifies the original's sha256 afterwards.

    The anchor MUST be unique: an ambiguous anchor would mutate a DIFFERENT
    emit site and make the proof vacuous, so the match count is ASSERTED,
    not assumed.
    """
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    assert source.count(old) == 1, (
        f"the mutation anchor must match EXACTLY ONCE in the detector source "
        f"(matched {source.count(old)} times) — an ambiguous anchor could "
        "mutate the wrong emit site and make this proof vacuous")
    mutated = source.replace(old, new)
    assert mutated != source, "the mutation changed nothing"
    target = tmp_path / name
    target.write_text(mutated, encoding="utf-8")
    return target


def _load_module(path: Path, name: str):
    """Load a detector MODULE (the real one or a mutant) through the SAME
    importlib seam this suite already uses.

    The module is registered in ``sys.modules`` BEFORE ``exec_module`` — the
    dataclass decorator resolves ``cls.__module__`` through ``sys.modules``,
    so an unregistered module would fail to define its dataclasses.
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run_module(module, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys,
                argv: list[str], adapter: Any = None):
    """Run a detector MODULE in-process; return (code, payload, calls).

    Same contract as ``_run`` — but the module is a PARAMETER, so the SAME
    harness drives the real implementation and the mutants.
    """
    _scrub_env(monkeypatch, tmp_path)
    calls: list[str] = []

    def factory(dsn: str):
        calls.append(dsn)
        if adapter is None:
            raise AssertionError(
                "the adapter factory was invoked — a connection path was opened")
        return adapter

    code = module.main(argv, adapter_factory=factory)
    payload = json.loads(capsys.readouterr().out.strip())
    return code, payload, calls


def test_the_control_catches_a_shape_revert_and_a_token_lie(
        tmp_path, monkeypatch, capsys):
    """D2 — THE MUTATION PROOF, PERMANENT AND CI-GUARDED.

    The commission's requirement (d) demanded a mutation proof.  It was done
    ONCE, BY HAND, and was therefore neither reproducible nor guarded by CI.
    This leg makes it permanent WITHOUT touching the pinned blob: the
    detector is COPIED into ``tmp_path``, THE COPY is mutated, the mutant is
    loaded through the SAME importlib seam this suite already uses, and it is
    driven through the SAME assertion set as the real implementation.

    TWO REVERTS, TWO DIFFERENT CONTROLS:

    * MUTANT A — SHAPE REVERT at ONE degraded emit site (S1, the invalid
      ``--legacy-agent-clause-until`` site): the old pass-shaped literals
      (``"in_flight": []``, ``"action_needed": False``) come back while
      ``"measurement": "degraded"`` STAYS.  The token is PRESENT, so the
      token alone would not notice — the per-site NULL assertions
      (``_assert_degraded_contract``) must catch it.
    * MUTANT B — TOKEN LIE at ONE blind emit site (S5a, the fence refusal):
      ``"measurement": "ok"`` while every census field stays NULL.  This is
      the lie that would let a destructive sweep proceed — the token-gated
      consumer (``sweep_may_proceed``) returns TRUE on it — so the control
      must catch it.

    AND THE TRUTH: the REAL implementation still passes the very same
    assertion set, so this test cannot pass by asserting that everything
    raises.
    """
    # ── MUTANT A: shape revert, token KEPT ─────────────────────────────────
    shape_argv = _base_argv(tmp_path, ["--legacy-agent-clause-until", "not-a-timestamp"])
    shape_path = _mutated_copy(
        tmp_path, "disk_inflight_detector_mutant_shape.py",
        old=(
            '        emit({"disk_pct": None, "sustained_pct": None, "in_flight": None, "action_needed": None,\n'
            '              "measurement": "degraded",\n'
            '              "error": f"invalid --legacy-agent-clause-until value: {args.legacy_agent_clause_until!r}",\n'
        ),
        new=(
            '        emit({"disk_pct": None, "sustained_pct": None, "in_flight": [], "action_needed": False,\n'
            '              "measurement": "degraded",\n'
            '              "error": f"invalid --legacy-agent-clause-until value: {args.legacy_agent_clause_until!r}",\n'
        ),
    )
    shape_module = _load_module(shape_path, "disk_inflight_detector_mutant_shape")
    shape_code, shape_payload, shape_calls = _run_module(
        shape_module, monkeypatch, tmp_path, capsys, shape_argv)

    assert shape_code == 2
    assert shape_calls == [], "a pre-target refusal must not open a connection"
    # the mutation TOOK effect (non-vacuity):
    assert shape_payload["in_flight"] == [], "the shape revert did not apply"
    assert shape_payload["action_needed"] is False, "the shape revert did not apply"
    # and the TOKEN IS STILL THERE — so the shape control, not the token, is
    # what catches this revert:
    assert shape_payload["measurement"] == "degraded", (
        "the shape revert must KEEP the token — otherwise this leg would "
        "prove nothing about the shape control")
    # THE CONTROL CATCHES IT:
    with pytest.raises(AssertionError):
        _assert_degraded_contract(shape_payload)

    # ── MUTANT B: token lie, census fields still NULL ───────────────────────
    token_argv = _base_argv(tmp_path, [
        "--db-url", f"postgresql://u:p@127.0.0.1:1/{NOT_ALLOWED_DB}"])
    token_path = _mutated_copy(
        tmp_path, "disk_inflight_detector_mutant_token.py",
        old=(
            '              "measurement": "degraded",\n'
            '              "error": str(exc), "db_target": target.name or None,\n'
            '              "suppression_reason": "db_fence_refused"})\n'
        ),
        new=(
            '              "measurement": "ok",\n'
            '              "error": str(exc), "db_target": target.name or None,\n'
            '              "suppression_reason": "db_fence_refused"})\n'
        ),
    )
    token_module = _load_module(token_path, "disk_inflight_detector_mutant_token")
    token_code, token_payload, token_calls = _run_module(
        token_module, monkeypatch, tmp_path, capsys, token_argv)

    assert token_code == 2
    assert token_calls == [], "the fence refusal must happen before any connection"
    # the mutation TOOK effect (non-vacuity): the lie, with null census fields
    assert token_payload["measurement"] == "ok", "the token lie did not apply"
    assert token_payload["in_flight"] is None
    assert token_payload["action_needed"] is None
    assert token_payload["disk_pct"] is None
    # THE HAZARD, PROVEN: the token-gated consumer WOULD let a destructive
    # sweep proceed on a payload where nothing was ever read:
    assert sweep_may_proceed(token_payload) is True, (
        "the token lie is the hazard this whole suite exists to close — the "
        "gate must OPEN on the mutant, otherwise the mutation proves nothing")
    # ... AND THE CONTROL CATCHES IT:
    with pytest.raises(AssertionError):
        assert token_payload["measurement"] == "degraded"
    with pytest.raises(AssertionError):
        _assert_degraded_contract(token_payload)

    # ── AND THE TRUTH: the REAL implementation passes the SAME set ──────────
    real_code, real_shape_payload, real_shape_calls = _run_module(
        detector, monkeypatch, tmp_path, capsys, shape_argv)
    assert real_code == 2
    assert real_shape_calls == []
    _assert_degraded_contract(real_shape_payload)  # must NOT raise
    assert real_shape_payload["measurement"] == "degraded"
    assert sweep_may_proceed(real_shape_payload) is False

    real_code, real_token_payload, real_token_calls = _run_module(
        detector, monkeypatch, tmp_path, capsys, token_argv)
    assert real_code == 2
    assert real_token_calls == []
    _assert_degraded_contract(real_token_payload)  # must NOT raise
    assert real_token_payload["measurement"] == "degraded"
    assert sweep_may_proceed(real_token_payload) is False

    # ── THE PINNED BLOB IS UNTOUCHED ────────────────────────────────────────
    digest = hashlib.sha256(SCRIPT_PATH.read_bytes()).hexdigest()
    assert digest == "0cbc5762d236fce593df2ff64dfbc5a484ef33b55894237fca00edf8335ad38c", (
        f"the detector blob was modified ({digest}) — the mutation must happen "
        "on the COPY, never on the pinned original")


# ─────────────────────────────────────────────────────────────────────────────
# THE BYTE-PINNING LEG — ONE doctrine, ONE byte-string, in EVERY placement
# ─────────────────────────────────────────────────────────────────────────────


def test_the_degraded_doctrine_is_byte_identical_in_every_placement():
    """A drift in ANY placement of the doctrine must turn this RED.

    The doctrine was found in THREE different byte-strings across its
    placements: the FULL variant (the ari skill, this module's own
    docstring and the v1.3.2 capture), a SHORTENED operative clause in the
    wrapper's NO-DB MODE stderr, and the shortened clause PLUS a FALSE
    "verbatim in all four placements" self-claim in the PACKS row.  The
    FULL variant is canonical — it carries the REASON (no ledger, no
    ``token_coverage``) and the UNKNOWN-in-flight equation, and it is the
    skill's EXISTING variant, so unifying on it cuts no new revision.

    The assertions are EXACT SUBSTRING checks: no whitespace folding, no
    case folding, no normalisation of any kind.  Byte-exact or nothing.
    """
    skill = (REPO_ROOT / "agents" / "ari" / "skills-template" /
             "resource-threshold-response.md")
    capture = (REPO_ROOT / "tests" / "fixtures" / "resource_threshold_response" /
               "v1.3.2.md")
    packs = REPO_ROOT / ".agents" / "tester" / "PACKS.md"

    placements = (
        ("the ari skill", skill),
        ("the wrapper's NO-DB MODE stderr", WRAPPER),
        ("the PACKS row", packs),
        ("the v1.3.2 capture", capture),
    )
    for label, path in placements:
        text = path.read_text(encoding="utf-8")
        assert DEGRADED_DOCTRINE in text, (
            f"the degraded doctrine DRIFTED in {label} ({path}) — the "
            f"canonical byte-string is missing there. The doctrine must be "
            f"byte-identical in EVERY placement:\n{DEGRADED_DOCTRINE}")

    # SELF-CHECK: this module's own docstring must carry the SAME bytes as
    # the constant, so the prose and the pin can never drift apart.
    assert DEGRADED_DOCTRINE in (__doc__ or ""), (
        "the degraded doctrine DRIFTED in this module's own docstring — the "
        "constant and the prose must agree:\n" + DEGRADED_DOCTRINE)
