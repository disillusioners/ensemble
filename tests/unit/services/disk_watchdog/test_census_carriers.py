"""ITEM 1 (anomaly 6c7690f6-86bc-4fbf-aefd-db684a970ff7) — the typed-`kind=`
census detector sees the load_skill dispatch shape.

The defect, measured 2026-12-15: ``send_message(load_skill=...)`` appends a
``<meta>{"load_skill": ...}</meta>`` control line AFTER the typed kind token,
so the token was never the final non-empty line and the RULE-3 census returned
None for every load_skill dispatch — and the child dispatch lived in
``message_queue``, the table the census did not read. Rows created after the
legacy boundary (2026-12-01T05:52:43.970991Z) have no fallback, so such lanes
were invisible FOREVER.

The fix, pinned here:

(a)  the transport's trailing ``<meta>…</meta>`` control line is stripped
     before the final-line test — the census parses the text the recipient
     saw. The token must still be the WHOLE final line (anchored): a
     mid-sentence or backticked token does NOT match.
(b)  the census reads BOTH ledgers — ``job_queue_items`` AND
     ``message_queue`` — attributes a child dispatch (``source =
     internal_agent:<parent>``) to the live job row it belongs to, and
     de-duplicates a dispatch mirrored into both tables.
(c)  the REAL 2026-12-15 rows (job ``a8122194…`` + child ``message_queue``
     ``d1519538…``) are detected as ``kind=disk-cleanup``.
(d)  a census that cannot read its sources is LOUD — ``measurement:
     degraded``, never a clean ``[]``.

HERMETIC: no database connection — the engine legs run on the in-memory
SQLite fixture; the real-row legs replay the captured texts from the fixture
JSON.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlmodel import Session

from daemon.repositories.job_queue.models import JobItem
from daemon.repositories.message_queue.models import MessageQueue
from daemon.services.disk_watchdog.fences import (
    CensusClassification,
    classify_census_carriers,
    extract_kind_token,
)
from daemon.services.disk_watchdog.storage import CensusCarrier

from .conftest import watchdog_config

REPO_ROOT = Path(__file__).resolve().parents[4]
REAL_ROWS_FIXTURE = (
    REPO_ROOT / "tests" / "fixtures" / "disk_inflight_detector"
    / "real_rows_20261215.json"
)
CLI_DETECTOR = REPO_ROOT / "scripts" / "maintenance" / "disk_inflight_detector.py"

PARENT_INSTANCE = "45fad377-0bd8-4a8d-a290-0972be921ff0"
CHILD_INSTANCE = "384d868a-6c83-4142-a06c-1c32202a62ae"
CHILD_SOURCE = f"internal_agent:{PARENT_INSTANCE}"

#: The house's idle grace — the census's owner freshness bound.  The house's
#: own constant: ``DEFAULT_IDLE_GRACE_S`` at
#: ``scripts/maintenance/disk_inflight_detector.py:632``.
HOUSE_IDLE_GRACE_S = 6 * 3600


def _fresh_stamp() -> datetime:
    """A FRESH naive-UTC ``last_activity_at`` — NOW minus 1 minute.

    RELATIVE to the real now: the clock is NEVER frozen, so the census's
    own now-based cutoff and the test's cutoff agree without a seam.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)


def _stale_stamp() -> datetime:
    """A STALE naive-UTC ``last_activity_at`` — NOW minus 7 hours.

    Older than the house's 6 h idle grace, so the owner is NOT fresh.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=7)


def _cfg():
    return watchdog_config()


@pytest.fixture(scope="module")
def real_rows() -> dict:
    """The REAL 2026-12-15 rows, captured READ-ONLY (see the fixture's
    _provenance): job a8122194 (job_queue_items) and child dispatch
    message_queue d1519538."""
    with open(REAL_ROWS_FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


def _row(real_rows: dict, name: str) -> dict:
    matches = [r for r in real_rows["rows"] if r["name"] == name]
    assert len(matches) == 1, name
    return matches[0]


def _message(row: dict) -> str:
    return "\n".join(row["message"])


# ── (a) the grammar: trailing whitespace + the load_skill meta trailer ─────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # (a) trailing whitespace is tolerated (rstrip)
        ("run the lane\nkind=disk-cleanup ", "disk-cleanup"),
        ("run the lane\nkind=disk-cleanup\t", "disk-cleanup"),
        # (a) THE DEFECT SHAPE: the load_skill meta tag on its own final
        # line AFTER the token line — detected.
        (
            'run the lane\nkind=disk-cleanup\n<meta>{"load_skill": '
            '"guarded-tmp-reclaim-lane"}</meta>',
            "disk-cleanup",
        ),
        # the real child dispatch's exact tail: token line, blank line, meta
        (
            'report\n\nkind=disk-cleanup\n\n<meta>{"load_skill": "x"}</meta>\n',
            "disk-cleanup",
        ),
        # a meta block appended on the SAME line as the token is also the
        # transport's trailer, not commission prose
        (
            'kind=disk-cleanup <meta>{"load_skill": "x"}</meta>',
            "disk-cleanup",
        ),
        # (b) a MID-SENTENCE token is NOT a token
        ("COMMISSION — kind=disk-cleanup — run the lane", None),
        ("please run kind=disk-cleanup now", None),
        # (b) a BACKTICKED token is NOT a token (the real parent row's shape:
        # "Final line: `kind=disk-cleanup`.")
        ("REPORT: the manifest path. Final line: `kind=disk-cleanup`.", None),
        ("the token `kind=disk-cleanup` is required", None),
        # (b) the colon form, uppercase, underscores, digits stay refusals
        ("kind: disk-cleanup", None),
        ("kind=Disk-Cleanup", None),
        ("kind=disk_cleanup", None),
        ("kind=lane-2", None),
        # a meta tag quoted mid-prose is NOT a token line either
        ("send_message appends <meta>{\"load_skill\": \"x\"}</meta>", None),
        # a token on a non-final line does not count
        ("kind=disk-cleanup\nthen trailing prose", None),
        ("", None),
        (None, None),
    ],
)
def test_extract_kind_token_grammar_meta_trailer(text, expected):
    assert extract_kind_token(text) == expected


def test_cli_mirror_grammar_agrees():
    """The CLI detector's anchor grammar is the MIRROR of the daemon's —
    the two must classify the load_skill dispatch shape identically.

    Parity covers the WHOLE-TAIL trailer grammar (one or more
    ``<meta>…</meta>`` tags, whitespace-tolerant, same-line OR multi-line)
    and the anchored refusals: the detector replicates the daemon's
    ``_TRAILING_META_RE`` locally because the production envelope runs it
    ALONE from a pinned commit blob (it must stay import-free)."""
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_mirror_pin", CLI_DETECTOR
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    cli_extract = module.extract_kind_token
    for text, expected in [
        ("run the lane\nkind=disk-cleanup ", "disk-cleanup"),
        (
            'run\nkind=disk-cleanup\n<meta>{"load_skill": "x"}</meta>',
            "disk-cleanup",
        ),
        # trailing whitespace on a BARE token line
        ("kind=disk-cleanup ", "disk-cleanup"),
        # the SAME-LINE trailer: the meta tag rides the token's own line
        ('kind=disk-cleanup <meta>{"load_skill": "x"}</meta>', "disk-cleanup"),
        # token line + blank + meta line
        ('run\nkind=disk-cleanup\n\n<meta>{"load_skill": "x"}</meta>\n',
         "disk-cleanup"),
        # token line + TWO CONSECUTIVE meta lines (the whole-tail block)
        (
            'run\nkind=disk-cleanup\n<meta>{"a": 1}</meta>'
            '\n<meta>{"load_skill": "x"}</meta>',
            "disk-cleanup",
        ),
        # the anchored refusals
        ("Final line: `kind=disk-cleanup`.", None),
        ("COMMISSION — kind=disk-cleanup — rest", None),
        ("please run kind=disk-cleanup now", None),
        ("kind=disk-cleanup\nmore prose", None),
    ]:
        assert cli_extract(text) == expected == extract_kind_token(text), text


class _CliFixtureAdapter:
    """A minimal adapter for the CLI detector's ``detect()`` over given rows.

    The CLI's DB layer is psycopg/psql (real-host only); its CLASSIFICATION
    is pure — the adapter seam feeds rows directly (round-2 design note:
    keep the psycopg layer thin, exercise the PURE path in tests).
    """

    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return None

    def list_rows(self, scope):
        return [r for r in self._rows if r.project_id == scope.project_id
                and r.agent_id in scope.agents]

    def fetch_messages(self, row):
        return []


def test_cli_and_daemon_classify_the_real_rows_identically(real_rows):
    """CARRIER-PARITY PIN (round 2, C1): the verbatim 2026-12-15 rows fed
    through BOTH the daemon classifier and the CLI's row→classification
    path produce the SAME verdict — job ``a8122194`` (attributed through its
    child dispatch) and child ``d1519538`` are both ``kind=disk-cleanup``.

    Before C1 the CLI read ``job_queue_items`` only, so on this exact shape
    it returned ``in_flight: []`` while the daemon detected the lane — and
    the CLI is the path that actually gates the reclaim (the wrapper and the
    ari skill act on its output).
    """
    job_row = _row(real_rows, "job_a8122194")
    mq_row = _row(real_rows, "message_queue_d1519538")

    # -- the DAEMON path ---------------------------------------------------
    job = CensusCarrier(
        carrier_id=f"job:{job_row['work_id']}",
        source_table="job_queue_items",
        instance_id=job_row["instance_id"],
        message=_message(job_row),
    )
    child = CensusCarrier(
        carrier_id=f"mq:{mq_row['message_id']}",
        source_table="message_queue",
        instance_id=mq_row["instance_id"],
        message=_message(mq_row),
        parent_instance_id=PARENT_INSTANCE,
    )
    daemon = classify_census_carriers([job, child])
    assert daemon.counts == {"disk-cleanup": 1}
    assert daemon.kind_by_carrier[f"job:{job_row['work_id']}"] == "disk-cleanup"
    assert daemon.kind_by_carrier[f"mq:{mq_row['message_id']}"] == "disk-cleanup"

    # -- the CLI path (attribute_child_dispatches + detect) ----------------
    # N3 (round 5): the live-rows leg uses a *substituted* shape — the real
    # rows are a terminal snapshot (admission_state=done, instance status
    # completed, activity in the past, mq status=completed), which the D1
    # liveness predicate (owner-bound) correctly reads as NOT live, so
    # verbatim replay yields in_flight: [] with measurement: ok.  To exercise
    # the C1 attribution we replay the SAME rows with the liveness inputs
    # substituted to a live shape (admission_state active, instance status
    # running, activity=now, mq status processing) — the typed token and the
    # child attribution are unchanged; only the liveness inputs move.  The
    # honest terminal-snapshot leg is pinned separately below.
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_parity", CLI_DETECTOR
    )
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = cli
    spec.loader.exec_module(cli)

    from datetime import datetime, timezone
    now = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)
    job_row_cli = cli.CandidateRow(
        work_id=job_row["work_id"],
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agent_id=job_row["agent_id"],
        admission_state="active",  # the census-visible (live) state
        instance_id=job_row["instance_id"],
        job_message=_message(job_row),
        instance_status="running",
        instance_last_activity_at=now.isoformat(),
        created_at=job_row["created_at"],
    )
    mq_rows = [{
        "message_id": mq_row["message_id"],
        "instance_id": mq_row["instance_id"],
        "source": CHILD_SOURCE,
        "content": _message(mq_row),
        "status": "processing",
    }]
    attributed = cli.attribute_child_dispatches([job_row_cli], mq_rows)
    assert attributed[0].child_messages == (_message(mq_row),)
    # the anchored grammar still refuses the backticked own text...
    assert cli.extract_kind_token(attributed[0].job_message) is None
    # ...but the CHILD dispatch reaches the CLI now
    assert cli._effective_kind_token(attributed[0]) == "disk-cleanup"
    assert cli.lane_kind(attributed[0]) == "disk"

    scope = cli.Scope(
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agents=("leader", "maintenancer"),
    )
    detections, _warnings, _coverage, _seam = cli.detect(
        scope, _CliFixtureAdapter(attributed), now=now)
    mine = [d for d in detections if d.work_id == job_row["work_id"]]
    assert mine and mine[0].live is True, detections
    assert mine[0].kind == "disk", detections
    assert mine[0].kind_token == "disk-cleanup", detections
    # the verdict the wrapper and the ari skill act on: the lane IS in flight
    in_flight = [d for d in detections if d.live and d.kind is not None]
    assert in_flight, "in_flight must reflect the message_queue carrier"
    assert [d.kind for d in in_flight] == ["disk"]


def test_cli_verbatim_terminal_snapshot_is_not_in_flight(real_rows):
    """N3 (round 5): the HONEST leg.

    Replayed VERBATIM (no substitution), the 2026-12-15 rows are a terminal
    snapshot — the D1 owner-binding predicate reads them as NOT live, so the
    census correctly reports in_flight: [] with measurement: ok.  The
    "BEFORE/AFTER in_flight [] -> [('a8122194','disk')]" pin in the round-2
    report was the SUBSTITUTED shape (see the docstring of the parity test);
    this leg pins the verbatim shape so the substitution cannot be mistaken
    for the raw capture.  The C1 fix does not change this: the attribution
    only matters once the lane is live, and a terminal lane is not one.
    """
    job_row = _row(real_rows, "job_a8122194")
    mq_row = _row(real_rows, "message_queue_d1519538")

    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_terminal_pin", CLI_DETECTOR
    )
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = cli
    spec.loader.exec_module(cli)

    # verbatim: admission_state="done", instance_status="completed",
    # activity in the past, mq status="completed"
    job_row_cli = cli.CandidateRow(
        work_id=job_row["work_id"],
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agent_id=job_row["agent_id"],
        admission_state="done",
        instance_id=job_row["instance_id"],
        job_message=_message(job_row),
        instance_status="completed",
        instance_last_activity_at="2026-12-15T10:30:00+00:00",
        created_at=job_row["created_at"],
    )
    mq_rows = [{
        "message_id": mq_row["message_id"],
        "instance_id": mq_row["instance_id"],
        "source": CHILD_SOURCE,
        "content": _message(mq_row),
        "status": "completed",
    }]
    attributed = cli.attribute_child_dispatches([job_row_cli], mq_rows)
    # attribution still attaches the child text (the attribute step is
    # independent of liveness)...
    assert attributed[0].child_messages == (_message(mq_row),)
    # ...but the anchored grammar refuses the backticked own text, and the
    # lane is NOT live, so the verdict stays empty
    from datetime import datetime, timezone
    now = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)
    scope = cli.Scope(
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agents=("leader", "maintenancer"),
    )
    detections, _w, coverage, _s = cli.detect(
        scope, _CliFixtureAdapter(attributed), now=now)
    in_flight = [d for d in detections if d.live and d.kind is not None]
    assert in_flight == [], (
        "a terminal snapshot must not be in flight: %r" % in_flight)
    # the row's own backticked text is NOT a typed stamp, but its attributed
    # child dispatch IS: detect()'s pre-screen counts the EFFECTIVE lane token
    # (the same value classify() uses), so the row counts as STAMPED.  The
    # terminal verdict is unaffected (liveness decides it, not the token).
    assert coverage["stamped"] == 1
    assert coverage["unstamped"] == 0
    assert coverage["stamped"] + coverage["unstamped"] == coverage["total_scoped"] == 1
    # measurement: the detector's `measurement` token lives on the CLI PAYLOAD
    # (emit sites in main()), not on detect()'s return tuple (detections,
    # warnings, token_coverage, seam) — so it is NOT asserted at this layer.
    # What this layer CAN prove about the honest terminal read: the row was
    # scanned (it produced a detection), and every detection for it is
    # NOT live.
    assert detections, "the terminal row must still be scanned and reported"
    assert all(not d.live for d in detections if d.work_id == job_row["work_id"]), detections


def test_cli_and_daemon_both_report_cleanup_child_across_kinds(real_rows):
    """N1 (round 5): a job whose own token is ABSENT (or
    ``kind=worktree-reclaim``) dispatches children ordered
    ``[worktree-reclaim, disk-cleanup]``.  The daemon counts the
    disk-cleanup child as its OWN destructive pass (counts
    ``disk-cleanup``); the CLI must ALSO report the disk-cleanup carrier
    so a reclaim is never fired while a cleanup child runs.  This is the
    "never two destructive passes at once" invariant the detector exists
    to enforce.

    DIVERGENCE STATED HONESTLY: the daemon counts EACH distinct cleanup
    kind separately (reclaim + disk -> two in-flight entries); the CLI's
    per-row model emits ONE detection per row carrying the highest-priority
    cleanup kind (disk-cleanup outranks worktree-reclaim, and any cleanup
    kind outranks any non-cleanup token).  The CLI therefore UNDER-REPORTS
    the kind set (it reports disk, not disk+reclaim) but never
    UNDER-SUPPRESSES: a single non-empty in_flight suppresses BOTH
    `action_needed` and `relay_needed`.  Full parity on the suppression
    gate; partial parity on the reported kind set, named here.
    """
    job_row = _row(real_rows, "job_a8122194")
    mq_row = _row(real_rows, "message_queue_d1519538")

    # -- the DAEMON path ---------------------------------------------------
    job = CensusCarrier(
        carrier_id="job:n1-multi",
        source_table="job_queue_items",
        instance_id=job_row["instance_id"],
        # own token ABSENT (the backticked shape): the lane's kind must
        # arrive on a child dispatch, and a CLEANUP child must outrank an
        # earlier non-cleanup/other cleanup child
        message="DISK RECLAIM — class-d (`/tmp/tmp.*`), ONE fenced lane.\n"
                "REPORT: ... Final line: `kind=disk-cleanup`.",
    )
    child_reclaim = CensusCarrier(
        carrier_id="mq:n1-reclaim",
        source_table="message_queue",
        instance_id="384d868a-6c83-4142-a06c-1c32202a62ae",
        message="reclaim lane\nkind=worktree-reclaim",
        parent_instance_id=job_row["instance_id"],
    )
    child_disk = CensusCarrier(
        carrier_id="mq:n1-disk",
        source_table="message_queue",
        instance_id="384d868a-6c83-4142-a06c-1c32202a62ae",
        message="cleanup lane\nkind=disk-cleanup\n"
                '<meta>{"load_skill": "guarded-tmp-reclaim-lane"}</meta>',
        parent_instance_id=job_row["instance_id"],
    )
    daemon = classify_census_carriers([job, child_reclaim, child_disk])
    assert "disk-cleanup" in daemon.counts, daemon.counts
    assert daemon.kind_by_carrier["mq:n1-disk"] == "disk-cleanup"

    # -- the CLI path ------------------------------------------------------
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_n1", CLI_DETECTOR)
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = cli
    spec.loader.exec_module(cli)

    from datetime import datetime, timezone
    now = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)
    job_cli = cli.CandidateRow(
        work_id="n1-multi", project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agent_id="maintenancer", admission_state="active",
        instance_id=job_row["instance_id"],
        job_message="DISK RECLAIM — class-d (`/tmp/tmp.*`), ONE fenced lane.\n"
                    "REPORT: ... Final line: `kind=disk-cleanup`.",
        instance_status="running", instance_last_activity_at=now.isoformat(),
        created_at=job_row["created_at"],
        child_messages=(
            "reclaim lane\nkind=worktree-reclaim",
            "cleanup lane\nkind=disk-cleanup\n"
            '<meta>{"load_skill": "guarded-tmp-reclaim-lane"}</meta>',
        ),
    )
    assert cli._effective_kind_token(job_cli) == "disk-cleanup"
    assert cli.lane_kind(job_cli) == "disk"
    scope = cli.Scope(
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agents=("leader", "maintenancer"),
    )
    detections, _w, _c, _s = cli.detect(
        scope, _CliFixtureAdapter([job_cli]), now=now)
    mine = [d for d in detections if d.work_id == "n1-multi"]
    assert mine and mine[0].live is True, detections
    assert mine[0].kind == "disk", detections
    assert mine[0].kind_token == "disk-cleanup", detections
    in_flight = [d for d in detections if d.live and d.kind is not None]
    assert [d.kind for d in in_flight] == ["disk"], in_flight


def test_mq_live_statuses_parity_with_daemon():
    """N5 (round 5): the mq status set has ONE source of truth.

    The CLI cannot import the daemon (that is the tool's design, commit
    fde2bbc2d), so the two modules each carry the tuple — but a parity
    test imports BOTH (in the test process only, never in the CLI) and
    asserts they are byte-identical: same four, same order.  If either
    side gains/loses a status, this test goes red.
    """
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_n5", CLI_DETECTOR)
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = cli
    spec.loader.exec_module(cli)

    from daemon.services.disk_watchdog.storage import MQ_LIVE_STATUSES as daemon_statuses

    assert cli.MQ_LIVE_STATUSES == daemon_statuses
    assert list(cli.MQ_LIVE_STATUSES) == ["pending", "ready", "processing", "retrying"]
    assert list(daemon_statuses) == list(cli.MQ_LIVE_STATUSES)
    # the SQL literals are DERIVED from the tuple (not a second source of truth)
    assert cli._mq_sql_psycopg().count("%s") == len(cli.MQ_LIVE_STATUSES)
    # BOTH transports: the psql IN-list is parsed back out of the SQL text
    # and must equal the tuple (so adding a status reaches BOTH transports
    # or this test goes red)
    import re as _re
    psql_sql = cli._MQ_SQL_PSQL
    match = _re.search(r"m\.status IN \(([^)]*)\)", psql_sql)
    assert match, psql_sql
    literal_list = [s.strip().strip("'") for s in match.group(1).split(",")]
    assert literal_list == list(cli.MQ_LIVE_STATUSES)
    assert literal_list == list(daemon_statuses)
    # and the psycopg transport's placeholder count matches the same tuple
    assert cli._mq_sql_psycopg().count("%s") == len(daemon_statuses)


def test_cli_disk_cleanup_outranks_own_reclaim_token(real_rows):
    """A (round 5): own token ``kind=worktree-reclaim`` + children
    ``[worktree-reclaim, disk-cleanup]``.

    The OWN token being a cleanup kind must NOT short-circuit: the
    disk-cleanup child is a separate destructive pass and the CLI must
    report it, exactly as the daemon's classifier does.  The lane-level
    priority is disk-cleanup > worktree-reclaim across the own token AND
    every child dispatch.
    """
    job_row = _row(real_rows, "job_a8122194")

    # -- the DAEMON path ---------------------------------------------------
    job = CensusCarrier(
        carrier_id="job:n1-own-reclaim",
        source_table="job_queue_items",
        instance_id=job_row["instance_id"],
        message="reclaim lane\nkind=worktree-reclaim",
    )
    child_reclaim = CensusCarrier(
        carrier_id="mq:n1b-reclaim",
        source_table="message_queue",
        instance_id="384d868a-6c83-4142-a06c-1c32202a62ae",
        message="reclaim again\nkind=worktree-reclaim",
        parent_instance_id=job_row["instance_id"],
    )
    child_disk = CensusCarrier(
        carrier_id="mq:n1b-disk",
        source_table="message_queue",
        instance_id="384d868a-6c83-4142-a06c-1c32202a62ae",
        message="cleanup lane\nkind=disk-cleanup\n"
                '<meta>{"load_skill": "guarded-tmp-reclaim-lane"}</meta>',
        parent_instance_id=job_row["instance_id"],
    )
    daemon = classify_census_carriers([job, child_reclaim, child_disk])
    assert "disk-cleanup" in daemon.counts, daemon.counts
    assert daemon.kind_by_carrier["mq:n1b-disk"] == "disk-cleanup"

    # -- the CLI path ------------------------------------------------------
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_n1b", CLI_DETECTOR)
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = cli
    spec.loader.exec_module(cli)

    from datetime import datetime, timezone
    now = datetime(2026, 12, 15, 10, 30, 0, tzinfo=timezone.utc)
    job_cli = cli.CandidateRow(
        work_id="n1-own-reclaim",
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agent_id="maintenancer", admission_state="active",
        instance_id=job_row["instance_id"],
        job_message="reclaim lane\nkind=worktree-reclaim",
        instance_status="running", instance_last_activity_at=now.isoformat(),
        created_at=job_row["created_at"],
        child_messages=(
            "reclaim again\nkind=worktree-reclaim",
            "cleanup lane\nkind=disk-cleanup\n"
            '<meta>{"load_skill": "guarded-tmp-reclaim-lane"}</meta>',
        ),
    )
    assert cli._effective_kind_token(job_cli) == "disk-cleanup"
    assert cli.lane_kind(job_cli) == "disk"
    scope = cli.Scope(
        project_id="83da04de-a410-4fb5-9e92-251a99d28a52",
        agents=("leader", "maintenancer"),
    )
    detections, _w, _c, _s = cli.detect(
        scope, _CliFixtureAdapter([job_cli]), now=now)
    mine = [d for d in detections if d.work_id == "n1-own-reclaim"]
    assert mine and mine[0].live is True, detections
    assert mine[0].kind == "disk", detections
    assert mine[0].kind_token == "disk-cleanup", detections
    in_flight = [d for d in detections if d.live and d.kind is not None]
    assert [d.kind for d in in_flight] == ["disk"], in_flight


def test_cli_dedupes_the_mirrored_dispatch(real_rows):
    """A dispatch mirrored into BOTH ledgers (same instance + identical
    text) is ONE dispatch on the CLI path too — never counted twice."""
    mq_row = _row(real_rows, "message_queue_d1519538")
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_dedupe_pin", CLI_DETECTOR
    )
    assert spec and spec.loader
    cli = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = cli
    spec.loader.exec_module(cli)
    job = cli.CandidateRow(
        work_id="job-1", project_id="p", agent_id="maintenancer",
        admission_state="active", instance_id=PARENT_INSTANCE,
        job_message=_message(mq_row),  # the SAME text as the mq row
    )
    mirror = [{
        "message_id": mq_row["message_id"],
        "instance_id": PARENT_INSTANCE,  # the job row's OWN instance
        "source": None,                  # the front-door enqueue
        "content": _message(mq_row),
        "status": "ready",
    }]
    out = cli.attribute_child_dispatches([job], mirror)
    assert out[0].child_messages == (), "the mirrored dispatch must be dropped"


# ── (b)+(c) the classifier: two ledgers, attribution, de-duplication ───────


def test_child_dispatch_with_meta_trailer_is_attributed_to_its_job_row():
    """The anomaly shape: the job row's own text has NO bare token (the
    token is mid-sentence in backticks) but its CHILD dispatch (message_queue,
    source=internal_agent:<parent>) ends with the token + the meta trailer —
    the job row IS a disk-cleanup lane."""
    job = CensusCarrier(
        carrier_id="job:a8122194-be86",
        source_table="job_queue_items",
        instance_id=PARENT_INSTANCE,
        message=(
            "DISK RECLAIM — class-d (`/tmp/tmp.*`), ONE fenced lane.\n"
            "REPORT: ... the manifest path. Final line: `kind=disk-cleanup`."
        ),
    )
    child = CensusCarrier(
        carrier_id="mq:d1519538-095d",
        source_table="message_queue",
        instance_id=CHILD_INSTANCE,
        message=(
            "DISK RECLAIM — class-d (`/tmp/tmp.*`), ONE fenced lane.\n"
            "kind=disk-cleanup\n"
            '<meta>{"load_skill": "guarded-tmp-reclaim-lane"}</meta>'
        ),
        parent_instance_id=PARENT_INSTANCE,
    )
    got = classify_census_carriers([job, child])
    assert got.counts == {"disk-cleanup": 1}
    assert got.kind_by_carrier["job:a8122194-be86"] == "disk-cleanup"
    assert got.inherited_from["job:a8122194-be86"] == "mq:d1519538-095d"
    # the child is consumed by the attribution: ONE lane, ONE count
    assert got.kind_by_carrier.get("mq:d1519538-095d", "") in ("", "disk-cleanup")
    assert list(got.counts.values()) == [1]


def test_mirrored_dispatch_is_not_counted_twice():
    """The SAME dispatch recorded in both ledgers (same instance + identical
    text) is ONE dispatch."""
    text = "run it\nkind=disk-cleanup"
    job = CensusCarrier(
        carrier_id="job:1", source_table="job_queue_items",
        instance_id=PARENT_INSTANCE, message=text,
    )
    mirror = CensusCarrier(
        carrier_id="mq:1", source_table="message_queue",
        instance_id=PARENT_INSTANCE, message=text,
        parent_instance_id=None,  # the front-door enqueue, not a child dispatch
    )
    got = classify_census_carriers([job, mirror])
    assert got.counts == {"disk-cleanup": 1}


def test_child_of_a_different_kind_counts_separately():
    """A lane's child dispatch of a DIFFERENT kind is a different destructive
    pass and keeps its own count."""
    job = CensusCarrier(
        carrier_id="job:1", source_table="job_queue_items",
        instance_id=PARENT_INSTANCE, message="run it\nkind=disk-cleanup",
    )
    child = CensusCarrier(
        carrier_id="mq:1", source_table="message_queue",
        instance_id=CHILD_INSTANCE, message="reclaim\nkind=worktree-reclaim",
        parent_instance_id=PARENT_INSTANCE,
    )
    got = classify_census_carriers([job, child])
    assert got.counts == {"disk-cleanup": 1, "worktree-reclaim": 1}


def test_no_own_token_two_same_kind_children_count_once():
    """Rule 3 with the inherited lane kind: a job row whose own text carries
    NO token inherits the lane kind from its FIRST kinded child (rule 2);
    every LATER child of the SAME kind is the same lane pass and is
    consumed — one lane, one count per kind."""
    job = CensusCarrier(
        carrier_id="job:1", source_table="job_queue_items",
        instance_id=PARENT_INSTANCE,
        message="DISK RECLAIM — class-d. Final line: `kind=disk-cleanup`.",
    )
    first = CensusCarrier(
        carrier_id="mq:1", source_table="message_queue",
        instance_id=CHILD_INSTANCE, message="run\nkind=disk-cleanup",
        parent_instance_id=PARENT_INSTANCE,
    )
    second = CensusCarrier(
        carrier_id="mq:2", source_table="message_queue",
        instance_id=CHILD_INSTANCE + "-2", message="run\nkind=disk-cleanup",
        parent_instance_id=PARENT_INSTANCE,
    )
    got = classify_census_carriers([job, first, second])
    assert got.counts == {"disk-cleanup": 1}
    assert got.inherited_from["job:1"] == "mq:1"


def test_no_own_token_children_of_two_kinds_each_count_once():
    """A job row without its own token + children of TWO kinds: the lane
    kind comes from the first kinded child; a child of a DIFFERENT kind is
    a genuinely different destructive pass and keeps its own count."""
    job = CensusCarrier(
        carrier_id="job:1", source_table="job_queue_items",
        instance_id=PARENT_INSTANCE, message="DISK RECLAIM — no token here.",
    )
    first = CensusCarrier(
        carrier_id="mq:1", source_table="message_queue",
        instance_id=CHILD_INSTANCE, message="run\nkind=disk-cleanup",
        parent_instance_id=PARENT_INSTANCE,
    )
    second = CensusCarrier(
        carrier_id="mq:2", source_table="message_queue",
        instance_id=CHILD_INSTANCE + "-2",
        message="reclaim\nkind=worktree-reclaim",
        parent_instance_id=PARENT_INSTANCE,
    )
    got = classify_census_carriers([job, first, second])
    assert got.counts == {"disk-cleanup": 1, "worktree-reclaim": 1}


def test_unparented_message_queue_dispatch_counts_on_its_own():
    """A direct send_message dispatch with no live job row still counts."""
    child = CensusCarrier(
        carrier_id="mq:1", source_table="message_queue",
        instance_id=CHILD_INSTANCE,
        message="run\nkind=disk-cleanup\n<meta>{\"load_skill\": \"x\"}</meta>",
        parent_instance_id=PARENT_INSTANCE,  # no live job row for this parent
    )
    got = classify_census_carriers([child])
    assert got.counts == {"disk-cleanup": 1}


# ── (c) the REAL 2026-12-15 rows, verbatim ──────────────────────────────────


def test_real_rows_20261215_both_detected_disk_cleanup(real_rows):
    """The two REAL rows the anomaly names — job a8122194 (job_queue_items)
    and child message_queue d1519538 — are detected as kind=disk-cleanup."""
    job_row = _row(real_rows, "job_a8122194")
    mq_row = _row(real_rows, "message_queue_d1519538")
    job = CensusCarrier(
        carrier_id=f"job:{job_row['work_id']}",
        source_table="job_queue_items",
        instance_id=job_row["instance_id"],
        message=_message(job_row),
    )
    child = CensusCarrier(
        carrier_id=f"mq:{mq_row['message_id']}",
        source_table="message_queue",
        instance_id=mq_row["instance_id"],
        message=_message(mq_row),
        parent_instance_id=PARENT_INSTANCE,
    )
    got = classify_census_carriers([job, child])
    # BOTH rows are detected as kind=disk-cleanup
    assert got.kind_by_carrier[f"job:{job_row['work_id']}"] == "disk-cleanup"
    assert got.kind_by_carrier[f"mq:{mq_row['message_id']}"] == "disk-cleanup"
    assert got.counts == {"disk-cleanup": 1}


def test_real_rows_through_the_engine_census(real_rows, engine):
    """End-to-end on the census read: the real texts inserted as LIVE rows
    (the job row queued, the child dispatch enqueued) are counted."""
    job_row = _row(real_rows, "job_a8122194")
    mq_row = _row(real_rows, "message_queue_d1519538")
    with Session(engine) as session:
        session.add(JobItem(
            job_id="11111111-1111-4111-8111-111111111111",
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=job_row["instance_id"],
            message=_message(job_row),
            admission_state="active",
        ))
        session.add(MessageQueue(
            message_id=mq_row["message_id"],
            instance_id=mq_row["instance_id"],
            content=_message(mq_row),
            source=CHILD_SOURCE,
            status="ready",
        ))
        session.commit()

    from daemon.services.disk_watchdog import storage

    carriers = storage.census_live_kind_rows(engine)
    assert {c.source_table for c in carriers} == {
        "job_queue_items", "message_queue"}
    got = classify_census_carriers(carriers)
    assert got.counts == {"disk-cleanup": 1}

    from daemon.services.disk_watchdog.config import WatchdogConfig
    from daemon.services.disk_watchdog.fences import Fences

    fences = Fences(engine, WatchdogConfig(mount="/", cap_ratio=0.91,
                                           caution_bytes=100, relay_ratio=0.95,
                                           sample_interval_s=60, sustain_s=300,
                                           valid=True, invalid_reason=""))
    counts, error = fences.census_live_by_kind()
    assert error is None
    assert counts == {"disk-cleanup": 1}
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False  # a same-kind lane is in flight → suppressed
    assert view["measurement"] == "ok"
    assert view["same_kind_live"] == 1


# ── (d) degraded state is LOUD — never a clean [] ───────────────────────────


def test_degraded_census_reports_measurement_degraded(engine, monkeypatch):
    """A census that cannot read its sources reports ``measurement:
    degraded`` — never a clean empty count."""
    from daemon.services.disk_watchdog import fences as fences_mod

    fences = fences_mod.Fences(engine, _cfg())

    def _boom(_engine):
        raise RuntimeError("ledger silence")

    monkeypatch.setattr(fences_mod.storage, "census_live_kind_rows", _boom)
    counts, error = fences.census_live_by_kind()
    assert counts == {}
    assert error is not None
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False
    assert view["census"] == "unknown"
    assert view["measurement"] == "degraded"
    assert "ledger silence" in view["error"]
    # and the composite pre-dispatch refusal carries the same loudness
    decision = fences.pre_dispatch("disk-cleanup", live_probe=_boom)
    assert decision.admissible is False
    assert decision.census.get("measurement") == "degraded"


def test_empty_read_is_ok_shaped_only_when_the_read_succeeded(engine):
    """An EMPTY census (no live rows at all) is a real ``ok`` measurement —
    the read succeeded and found nothing; it is never confused with the
    degraded path."""
    from daemon.services.disk_watchdog.fences import Fences

    fences = Fences(engine, _cfg())
    counts, error = fences.census_live_by_kind()
    assert error is None and counts == {}
    ok, view = fences.check_census("disk-cleanup")
    assert ok is True
    assert view["measurement"] == "ok"


# ════════════════════════════════════════════════════════════════════════
# NEW TESTS — census liveness + kind durability (commission: disk-watchdog
# in-flight census liveness + kind durability fix). Appended only.
# ════════════════════════════════════════════════════════════════════════


# ── (a) TERMINAL RECEIPT + LIVE INSTANCE + KIND TOKEN PRESENT ──────────


def test_terminal_receipt_live_instance_counted_as_inflight(engine):
    """(a) a terminal receipt whose instance is still live is counted."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="run the lane\nkind=disk-cleanup",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="running",
            last_activity_at=_fresh_stamp(),  # the house's owner leg is FRESHNESS-BOUNDED
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {"disk-cleanup": 1}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False
    assert view["measurement"] == "ok"
    assert view["same_kind_live"] == 1


# ── (b) TERMINAL RECEIPT + DEAD INSTANCE => NOT counted ────────────────


@pytest.mark.parametrize("dead_status", ["completed", "terminated"])
def test_terminal_receipt_dead_instance_not_counted(engine, dead_status):
    """(b) a terminal receipt whose instance is dead is NOT counted."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="run the lane\nkind=disk-cleanup",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status=dead_status,
            last_activity_at=_fresh_stamp(),  # FRESH: the owner STATUS is what excludes the row
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is True
    assert view["same_kind_live"] == 0


# ── (c) KIND-FILTERING PRESERVED ────────────────────────────────────────


def test_kind_filtering_preserved_two_lanes(engine):
    """(c) a worktree-reclaim lane does not suppress a disk-cleanup lane."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    id1 = str(uuid.uuid4())
    id2 = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=id1, agent_id="maintenancer", agent_dir="/agents/maintenancer",
            instance_id=id1, message="run\nkind=disk-cleanup",
            admission_state="active",
        ))
        session.add(Instance(instance_id=id1, agent_id="maintenancer",
                            agent_dir="/agents/maintenancer", status="running"))
        session.add(JobItem(
            job_id=id2, agent_id="maintenancer", agent_dir="/agents/maintenancer",
            instance_id=id2, message="reclaim\nkind=worktree-reclaim",
            admission_state="active",
        ))
        session.add(Instance(instance_id=id2, agent_id="maintenancer",
                            agent_dir="/agents/maintenancer", status="running"))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {"disk-cleanup": 1, "worktree-reclaim": 1}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False
    assert view["same_kind_live"] == 1
    ok, view = fences.check_census("worktree-reclaim")
    assert ok is False
    assert view["same_kind_live"] == 1
    ok, view = fences.check_census("disk-wipe")
    assert ok is True
    assert view["same_kind_live"] == 0


# ── (d) CLASSIFICATION RAISES => degraded => refuse ─────────────────────


def test_classification_raises_still_degraded(engine, monkeypatch):
    """(d) a census whose classification raises is still unknown/degraded."""
    import daemon.services.disk_watchdog.fences as fences_mod

    fences = fences_mod.Fences(engine, _cfg())

    def _boom_classify(carriers):
        raise RuntimeError("classify boom")

    monkeypatch.setattr(fences_mod, "classify_census_carriers", _boom_classify)
    counts, error = fences.census_live_by_kind()
    assert counts == {}
    assert error is not None
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False
    assert view["census"] == "unknown"
    assert view["measurement"] == "degraded"
    decision = fences.pre_dispatch("disk-cleanup")
    assert decision.admissible is False
    assert decision.census.get("measurement") == "degraded"


# ── (e) THE MEASURED CASE ───────────────────────────────────────────────


def test_measured_case_consumed_child_carries_kind(engine):
    """(e1) consumed child carries the kind for an active lane.

    FRAMING (the missing fence): the kind-durability half of this
    commission is NOT "load-bearing hardening" — it is THE MISSING FENCE.
    Rule 3 AND rule 6 are BOTH blind to a dispatched reclaim lane whose
    commission carried no token: ``latest_reclaim_lane_anchor`` requires
    ``admission_state IN ('done','dead')`` AND ``message LIKE '%kind=%'``,
    and the watchdog's own anchor table's newest row is 2026-12-25 because
    an ari-dispatched lane writes no anchor. A lane whose own message
    carries no token but whose consumed child does must still be NAMED by
    the census, or rule 3 and rule 6 both miss it.
    """
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    child_instance_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="DISK RECLAIM — class-d, ONE fenced lane. Report the manifest path.",
            admission_state="active",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="running",
        ))
        session.add(MessageQueue(
            message_id=msg_id,
            instance_id=child_instance_id,
            content="run the lane\nkind=disk-cleanup",
            source=f"internal_agent:{lane_id}",
            status="completed",
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {"disk-cleanup": 1}
    job_carriers = [c for c in carriers if c.source_table == "job_queue_items"]
    assert len(job_carriers) == 1
    assert got.kind_by_carrier.get(job_carriers[0].carrier_id) == "disk-cleanup"

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False
    assert view["same_kind_live"] == 1
    assert view["measurement"] == "ok"


def test_measured_case_terminal_live_carryforward(engine):
    """(e2) terminal receipt + live instance + consumed child carries kind."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    child_instance_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="DISK RECLAIM — class-d, ONE fenced lane. Report the manifest path.",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="running",
            last_activity_at=_fresh_stamp(),  # the house's owner leg is FRESHNESS-BOUNDED
        ))
        session.add(MessageQueue(
            message_id=msg_id,
            instance_id=child_instance_id,
            content="run the lane\nkind=disk-cleanup",
            source=f"internal_agent:{lane_id}",
            status="completed",
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {"disk-cleanup": 1}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False


def test_measured_case_terminal_dead_not_counted(engine):
    """(e3) terminal receipt + dead instance + consumed child => NOT counted."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    child_instance_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="DISK RECLAIM — class-d, ONE fenced lane. Report the manifest path.",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="completed",
            last_activity_at=_fresh_stamp(),  # FRESH: the owner STATUS is what excludes the row
        ))
        session.add(MessageQueue(
            message_id=msg_id,
            instance_id=child_instance_id,
            content="run the lane\nkind=disk-cleanup",
            source=f"internal_agent:{lane_id}",
            status="completed",
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is True


# ── ADDED TEST 1 — THE BACKSTOP'S EXACT SHAPE ───────────────────────────


def test_backstop_shape_a_consumed_receipt_lane_is_still_named(engine):
    """A dispatch whose final line carries ``kind=disk-cleanup`` and whose
    receipt has since been CONSUMED is STILL COUNTED as an in-flight lane
    of that kind — the census must be able to name a lane whose receipt
    is gone.

    FRAMING (the missing fence): the kind-durability half of this
    commission is NOT "load-bearing hardening" — it is THE MISSING FENCE.
    Rule 3 AND rule 6 are BOTH blind to a dispatched reclaim lane whose
    commission carried no token: ``latest_reclaim_lane_anchor`` requires
    ``admission_state IN ('done','dead')`` AND ``message LIKE '%kind=%'``,
    and the watchdog's own anchor table's newest row is 2026-12-25 because
    an ari-dispatched lane writes no anchor. A lane whose receipt is
    consumed (terminal) but whose instance is still live must therefore
    still be NAMED by the census, or rule 3 and rule 6 both miss it.
    """
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    child_instance_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="DISK RECLAIM — class-d, ONE fenced lane. Report the manifest path.",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="running",
            last_activity_at=_fresh_stamp(),  # the house's owner leg is FRESHNESS-BOUNDED
        ))
        session.add(MessageQueue(
            message_id=msg_id,
            instance_id=child_instance_id,
            content="run the lane\nkind=disk-cleanup",
            source=f"internal_agent:{lane_id}",
            status="completed",
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {"disk-cleanup": 1}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is False
    assert view["same_kind_live"] == 1
    assert view["measurement"] == "ok"


def test_backstop_shape_a_same_lane_with_dead_instance_is_not_counted(engine):
    """Negative twin: the same consumed-receipt lane with a DEAD instance
    is NOT counted (a census that counts dead rows is a watchdog that
    never dispatches again)."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    child_instance_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="DISK RECLAIM — class-d, ONE fenced lane. Report the manifest path.",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="completed",
            last_activity_at=_fresh_stamp(),  # FRESH: the owner STATUS is what excludes the row
        ))
        session.add(MessageQueue(
            message_id=msg_id,
            instance_id=child_instance_id,
            content="run the lane\nkind=disk-cleanup",
            source=f"internal_agent:{lane_id}",
            status="completed",
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    got = classify_census_carriers(carriers)
    assert got.counts == {}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is True


# ── ADDED TEST 2 — MUTANT-SENSITIVE NEGATIVE ────────────────────────────


@pytest.mark.parametrize(
    "bad_text",
    [
        # (i) MID-TEXT: token appears mid-sentence, not on its own final line
        "run the lane\nplease use kind=disk-cleanup for this pass",
        # (ii) BACKTICKED: token wrapped in backticks on the final line
        "the final line: `kind=disk-cleanup`.",
        # (iii) AMENDMENT FINAL: final non-empty line is an amendment, not the token
        "kind=disk-cleanup\nAMENDMENT: use worktree-reclaim instead",
    ],
)
def test_consumed_child_nonfinal_token_does_not_name_lane(engine, bad_text):
    """A consumed child whose text mentions ``kind=disk-cleanup`` but NOT on
    its final non-empty line MUST NOT name the lane."""
    import uuid

    from sqlmodel import Session

    from daemon.repositories.instance.models import Instance
    from daemon.repositories.job_queue.models import JobItem
    from daemon.repositories.message_queue.models import MessageQueue
    from daemon.services.disk_watchdog import storage
    from daemon.services.disk_watchdog.fences import Fences, classify_census_carriers

    lane_id = str(uuid.uuid4())
    child_instance_id = str(uuid.uuid4())
    msg_id = str(uuid.uuid4())
    with Session(engine) as session:
        session.add(JobItem(
            job_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=lane_id,
            message="DISK RECLAIM — class-d, ONE fenced lane. Report the manifest path.",
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=lane_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status="running",
            last_activity_at=_fresh_stamp(),  # the house's owner leg is FRESHNESS-BOUNDED
        ))
        session.add(MessageQueue(
            message_id=msg_id,
            instance_id=child_instance_id,
            content=bad_text,
            source=f"internal_agent:{lane_id}",
            status="completed",
        ))
        session.commit()

    carriers = storage.census_live_kind_rows(engine)
    assert any(c.source_table == "job_queue_items" for c in carriers)
    got = classify_census_carriers(carriers)
    assert got.counts == {}

    fences = Fences(engine, _cfg())
    ok, view = fences.check_census("disk-cleanup")
    assert ok is True


# ════════════════════════════════════════════════════════════════════════
# v0.33.20 — THE CENSUS OWNER LEG, RE-ALIGNED WITH THE HOUSE'S APPROVED
# RULE 3.
#
# THE REVIEW'S BLOCKING FINDING: the v0.33.18 liveness-extended population
# used an owner-liveness rule that was UNBOUNDED IN TIME and DIVERGED from
# the house's approved leg for the IDENTICAL population ("a TERMINAL job row
# whose owner is still engaged").  The house's leg is
# ``scripts/maintenance/disk_inflight_detector.py`` (rule 3): the owner set is
# the house's ENGAGED set {running, waiting_children, idle, paused} and the
# owner's freshness is BOUNDED by the house's 6 h idle grace.
#
# THE PINS BELOW make that bound and the ENGAGED / non-engaged split
# MUTATION-SENSITIVE: a waiting/queued owner MUST NOT count, a paused owner
# MUST count (house A1 — even with a STALE stamp), a stale
# ``last_activity_at`` MUST NOT count, and an engaged owner with NO
# ``last_activity_at`` MUST NOT count (house UNKNOWN -> leg A does not
# resurrect a TERMINAL row).
# ════════════════════════════════════════════════════════════════════════


def _seed_terminal_receipt(
    engine,
    *,
    instance_id,
    owner_status,
    last_activity_at,
    message,
):
    """Seed ONE TERMINAL job receipt whose owner instance carries
    ``owner_status`` and ``last_activity_at``.

    The receipt is ``admission_state='done'`` (a TERMINAL receipt) — the
    liveness-extended population's own shape.
    """
    from daemon.repositories.instance.models import Instance

    with Session(engine) as session:
        session.add(JobItem(
            job_id=instance_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            instance_id=instance_id,
            message=message,
            admission_state="done",
        ))
        session.add(Instance(
            instance_id=instance_id,
            agent_id="maintenancer",
            agent_dir="/agents/maintenancer",
            status=owner_status,
            last_activity_at=last_activity_at,
        ))
        session.commit()
    return instance_id


#: THE CENSUS LANE'S DOCUMENTED COUNT INSTRUMENT — the shape published in
#: ``.agents/shared/planning/sonic-team/watchdog-census-liveness/HANDOFF.md``
#: ("``SELECT job_type, count(*) FROM job_queue_items j JOIN instances i ON
#: i.instance_id = j.instance_id WHERE ...``"), UPDATED to the house-aligned
#: population and expressed PORTABLY: the freshness bound is a BOUND
#: PARAMETER (the test engine is SQLite, so NOT ``now() - interval``).
#:
#: THE STATUS LISTS AND THE GRACE ARE WRITTEN OUT INDEPENDENTLY of the
#: production constants on purpose: an instrument that READ ``storage``'s
#: mirrored constants would agree with a broken census and would prove
#: NOTHING.
CENSUS_COUNT_INSTRUMENT_SQL = """
SELECT count(*)
  FROM job_queue_items j
  JOIN instances i ON i.instance_id = j.instance_id
 WHERE j.admission_state IN ('done', 'dead')
   AND j.deleted_at IS NULL
   AND (
         i.status IN ('paused')
      OR (   i.status IN ('running', 'waiting_children', 'idle')
          AND i.last_activity_at IS NOT NULL
          AND i.last_activity_at >= :cutoff )
       )
"""


def test_census_owner_constants_match_the_house_leg():
    """THE PARITY PIN — the daemon's mirrored owner constants EQUAL the
    house's own constants.

    The house script is IMPORTABLE (stdlib-only imports, an
    ``if __name__ == "__main__"`` guard), so the pin loads it from the path
    RELATIVE TO THIS FILE (it works from any cwd) and compares.  If the
    house's approved leg ever moves — a status added to the ENGAGED set, the
    idle grace changed, a state moved between the engaged and the
    non-engaged set — this pin goes RED.  THAT IS THE POINT.
    """
    spec = importlib.util.spec_from_file_location(
        "disk_inflight_detector_owner_leg_pin", CLI_DETECTOR
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    from daemon.services.disk_watchdog import storage

    # the ENGAGED set
    assert set(storage.CENSUS_ENGAGED_INSTANCE_STATES) == set(
        module.ENGAGED_INSTANCE_STATES
    )
    # the idle grace
    assert storage.CENSUS_OWNER_IDLE_GRACE_S == module.DEFAULT_IDLE_GRACE_S
    # the known NON-ENGAGED states
    assert set(storage.CENSUS_NON_ENGAGED_INSTANCE_STATES) == set(
        module.KNOWN_NON_ENGAGED_INSTANCE_STATES
    )
    # the house's non-engaged set is DISJOINT from the mirrored engaged set
    assert not (
        set(module.KNOWN_NON_ENGAGED_INSTANCE_STATES)
        & set(storage.CENSUS_ENGAGED_INSTANCE_STATES)
    )
    # the paused special case
    assert storage.CENSUS_PAUSED_INSTANCE_STATE == module.INSTANCE_STATUS_PAUSED
    # the DERIVED split covers the ENGAGED set exactly: the freshness-bound
    # states plus the A1 (paused) branch, with no overlap between them.
    assert (
        set(storage.CENSUS_FRESH_ENGAGED_INSTANCE_STATES)
        | set(storage.CENSUS_PAUSED_INSTANCE_STATES)
        == set(storage.CENSUS_ENGAGED_INSTANCE_STATES)
    )
    assert not (
        set(storage.CENSUS_FRESH_ENGAGED_INSTANCE_STATES)
        & set(storage.CENSUS_PAUSED_INSTANCE_STATES)
    )


@pytest.mark.parametrize("engaged_status", ["running", "waiting_children", "idle"])
def test_census_fresh_engaged_owner_counts(engine, engaged_status):
    """A FRESH engaged owner (running / waiting_children / idle) COUNTS."""
    import uuid

    from daemon.services.disk_watchdog import storage

    lane_id = _seed_terminal_receipt(
        engine,
        instance_id=str(uuid.uuid4()),
        owner_status=engaged_status,
        last_activity_at=_fresh_stamp(),
        message="run the lane\nkind=disk-cleanup",
    )

    carriers = storage.census_live_kind_rows(engine)
    assert [c.instance_id for c in carriers] == [lane_id]


@pytest.mark.parametrize("non_engaged_status", ["waiting", "queued"])
def test_census_non_engaged_owner_never_counts(engine, non_engaged_status):
    """A waiting / queued owner NEVER counts (the house's KNOWN NON-ENGAGED
    states — not engaged, so not a live lane)."""
    import uuid

    from daemon.services.disk_watchdog import storage

    _seed_terminal_receipt(
        engine,
        instance_id=str(uuid.uuid4()),
        owner_status=non_engaged_status,
        last_activity_at=_fresh_stamp(),
        message="run the lane\nkind=disk-cleanup",
    )

    carriers = storage.census_live_kind_rows(engine)
    assert carriers == []


@pytest.mark.parametrize("stamp", ["fresh", "stale"])
def test_census_paused_owner_counts_whatever_the_stamp(engine, stamp):
    """House A1: a PAUSED owner holds the claim WHATEVER the stamp says.

    A paused instance's ``last_activity_at`` FREEZES at pause time (no
    turns run while paused), so a pause longer than the idle grace is the
    NORMAL shape — the census must still read the lane as live.
    """
    import uuid

    from daemon.services.disk_watchdog import storage

    last_activity = _fresh_stamp() if stamp == "fresh" else _stale_stamp()
    lane_id = _seed_terminal_receipt(
        engine,
        instance_id=str(uuid.uuid4()),
        owner_status="paused",
        last_activity_at=last_activity,
        message="run the lane\nkind=disk-cleanup",
    )

    carriers = storage.census_live_kind_rows(engine)
    assert [c.instance_id for c in carriers] == [lane_id]


@pytest.mark.parametrize("engaged_status", ["running", "waiting_children", "idle"])
def test_census_stale_engaged_owner_never_counts(engine, engaged_status):
    """A STALE engaged owner NEVER counts (the house's 6 h idle grace)."""
    import uuid

    from daemon.services.disk_watchdog import storage

    _seed_terminal_receipt(
        engine,
        instance_id=str(uuid.uuid4()),
        owner_status=engaged_status,
        last_activity_at=_stale_stamp(),
        message="run the lane\nkind=disk-cleanup",
    )

    carriers = storage.census_live_kind_rows(engine)
    assert carriers == []


def test_census_null_last_activity_owner_never_counts(engine):
    """An engaged owner with NO ``last_activity_at`` NEVER counts.

    The house's probe returns UNKNOWN for that shape, and an UNKNOWN owner
    does NOT resurrect a TERMINAL row (house leg A) — so the row does not
    count.
    """
    import uuid

    from daemon.services.disk_watchdog import storage

    _seed_terminal_receipt(
        engine,
        instance_id=str(uuid.uuid4()),
        owner_status="running",
        last_activity_at=None,
        message="run the lane\nkind=disk-cleanup",
    )

    carriers = storage.census_live_kind_rows(engine)
    assert carriers == []


def test_census_count_equals_the_handoff_count_instrument(engine):
    """THE BINDING ACCEPTANCE TEST (operator-ruled, v0.33.20).

    THE CENSUS'S COUNT MUST BE RE-DERIVED FROM THE SAME CARRIERS IT READS:
    the expectation comes from the census lane's OWN count instrument (the
    HANDOFF's ``SELECT ... count(*)`` shape, updated to the house-aligned
    population), run over the SAME seeded rows — NOT from a hand-computed
    constant and NOT from a Python re-implementation of the predicate.

    The fixture is a MIXED population: a FRESH engaged owner, a STALE
    owner, a PAUSED owner (fresh AND stale — house A1), a waiting owner and
    a queued owner, each with its own TERMINAL job-receipt row.  The
    stamps are RELATIVE to the real now (fresh = now - 1 minute, stale =
    now - 7 hours), so the census's own now-based cutoff and the test's
    cutoff agree; the clock is NEVER frozen.
    """
    import uuid

    from sqlalchemy import DateTime, bindparam, text

    from daemon.services.disk_watchdog import storage

    fresh = _fresh_stamp()
    stale = _stale_stamp()

    owners = [
        # (marker, owner status, last_activity_at, counts?)
        ("fresh-running", "running", fresh, True),
        ("stale-running", "running", stale, False),
        ("paused-fresh", "paused", fresh, True),
        ("paused-stale", "paused", stale, True),
        ("waiting", "waiting", fresh, False),
        ("queued", "queued", fresh, False),
    ]
    for marker, owner_status, stamp, _counts in owners:
        _seed_terminal_receipt(
            engine,
            instance_id=str(uuid.uuid4()),
            owner_status=owner_status,
            last_activity_at=stamp,
            message=f"owner={marker}\nrun the lane\nkind=disk-cleanup",
        )

    # the census — the carriers it returns over the seeded rows
    carriers = storage.census_live_kind_rows(engine)
    # every carrier here is a TERMINAL-receipt carrier (the fixture seeds
    # no receipt-alive job row and no live message_queue row), so the
    # census's COUNT is directly comparable with the instrument's.
    assert all(c.source_table == "job_queue_items" for c in carriers)
    present = {c.message.splitlines()[0] for c in carriers}

    # the INSTRUMENT — the census lane's own count SQL, over the SAME rows.
    # The cutoff is a BOUND PARAMETER (portable: the test engine is SQLite,
    # so NOT ``now() - interval``).
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
        seconds=HOUSE_IDLE_GRACE_S
    )
    with Session(engine) as session:
        # the cutoff is bound as a TYPED timestamp parameter: the raw text
        # of the instrument is the HANDOFF's SQL shape, and the typed bind
        # keeps the SQLite engine on SQLAlchemy's own datetime formatter
        # (an untyped datetime parameter would fall back to sqlite3's
        # deprecated default adapter).
        instrument_count = session.exec(
            text(CENSUS_COUNT_INSTRUMENT_SQL).bindparams(
                bindparam("cutoff", type_=DateTime)
            ),
            params={"cutoff": cutoff},
        ).one()[0]

    # the census's COUNT EQUALS the count the instrument returns
    assert len(carriers) == instrument_count
    # ... and the instrument is not vacuous (a broken JOIN would make both
    # sides zero and the equality above would hold trivially)
    assert instrument_count > 0

    # ... and the bound's COMPOSITION, THROUGH THE SAME INSTRUMENT: the
    # STALE carrier is ABSENT, the paused owner IS present, and the
    # waiting / queued owners are NEVER present.
    assert "owner=fresh-running" in present
    assert "owner=stale-running" not in present
    assert "owner=paused-fresh" in present
    assert "owner=paused-stale" in present
    assert "owner=waiting" not in present
    assert "owner=queued" not in present
