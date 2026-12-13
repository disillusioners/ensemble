"""Unit tests for the ``view_write`` INTERACTIVE-PAGE FENCE.

The generic HTML writer (``view_write``) must never create or overwrite
a path that a REGISTERED interactive Q&A page owns: that page is served
with its OWN CSP under a NORMAL (same-origin) origin, so agent-authored
bytes occupying the same path would be served under that CSP and could
act as the operator. This file is the write-path half of that boundary.

THE MATRIX
----------
* HIT ⇒ the tool REFUSES with the standard ``Error: ...`` envelope
  naming the view id and pointing at ``view_qa_rotate_token``; the
  page on disk is byte-identical, NO passcode row is minted, and the
  interactive view row survives.
* MISS ⇒ the write proceeds (page written, passcode minted).
* SERVICE ABSENT ⇒ the write is REFUSED — a service that is absent at
  write time may be present at serve time, so a possibly-registered
  interactive page cannot be ruled out.
* THE STRICT AUTHORITY RAISES ⇒ the write is REFUSED — "I could not
  look" is NOT "there is nothing there".
* NO STRICT AUTHORITY (no strict lookup, no engine) ⇒ the write is
  REFUSED — an authority that cannot answer may never license a write.
* THE LENIENT LOOKUP IS NEVER THE AUTHORITY: the serve path's
  ``find_view_by_path`` swallows a database failure and reports a
  clean miss, so the fence never consults it. Consulting it first is
  exactly the fail-open arm this fence used to ship: it made the
  strict table-read leg unreachable in production, so a database
  failure at fence time became a clean miss and the write proceeded.

MOCK DISCIPLINE
---------------
The passcode service is the REAL
:class:`daemon.services.view_passcode_service.ViewPasscodeService` on a
REAL SQLite database — so "no passcode row was minted" is a REAL row
count, not a mock's own return value. The live-views service is the
REAL :class:`daemon.services.live_views.LiveViewsService` over a real
tmp_path directory. The interactive service is the REAL
``LiveViewInteractiveService`` (from
``daemon.services.live_view_interactive_service``) over a REAL SQLite
database — the fence's authority is exercised against real rows. The
service doubles below drive the AUTHORITY seam itself (a raising
authority, a missing authority) and pin WHICH lookup the fence uses.

NOTE ON THE SERVICE CONTRACT
----------------------------
The shipped interactive service exposes TWO path lookups with DIFFERENT
contracts, and the distinction is load-bearing:

* ``find_view_by_path`` — the SERVE path's lookup. A database failure
  degrades to "not an interactive view" so the page is served under the
  ordinary root CSP (never a 500, never a stack trace). LENIENT by
  design — and therefore never the fence's authority.
* ``find_view_by_path_strict`` — the same exact-match query, but a
  database failure PROPAGATES. This is the fence's authority.

The fence consults the STRICT lookup when the service exposes it, and
otherwise reads the interactive view TABLE itself through the engine the
service holds (else the manager's shared engine). It NEVER consults the
lenient lookup. Both legs are covered below.

SAFETY FENCE: every path comes from pytest's ``tmp_path`` — no
HOME-derived or live-shaped path is resolved anywhere in this file.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel, Session

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.repositories.live_view_interactive.models import (
    LiveViewInteractiveView,
)
from daemon.services.live_view_interactive_service import (
    LiveViewInteractiveService,
)
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import (
    ViewPasscodeCipher,
    ViewPasscodeService,
)
from daemon.tools.view_write import create_view_write_tools

#: The root the generic writer writes into.
REPORTS_ROOT = "reports"

#: The path the interactive page owns.
QA_REL = "qa.html"


# ─────────────────────────────────────────────────────────────────
# Fixtures — REAL services over REAL storage
# ─────────────────────────────────────────────────────────────────


class _ManagerDouble:
    """A minimal manager double exposing the seams the tool reads.

    ``engine`` is the shared engine the interactive service is built on
    (in production the lifespan wires the interactive service on the
    manager's shared engine — ONE engine for the process). When it is
    ``None`` the interactive service cannot be resolved at all, which
    is the "service absent" leg.
    """

    def __init__(
        self,
        live_views_service,
        passcode_service,
        *,
        engine=None,
        interactive_service=None,
    ):
        self.live_views_service = live_views_service
        self.view_passcode_service = passcode_service
        self._view_passcode_service = passcode_service
        self.engine = engine
        if interactive_service is not None:
            self.live_view_interactive_service = interactive_service


@pytest.fixture
def reports_dir(tmp_path: Path) -> Path:
    """The daemon-global reports directory (a real tmp_path)."""
    path = tmp_path / "reports"
    path.mkdir()
    return path


@pytest.fixture
def live_views_service(reports_dir: Path) -> LiveViewsService:
    """A REAL LiveViewsService with the ``reports`` root registered."""
    cfg = LiveViewsConfig()
    cfg.roots[REPORTS_ROOT] = LiveViewsRootConfig(
        type="filesystem",
        path=str(reports_dir.resolve()),
        allowed_extensions=["html"],
    )
    return LiveViewsService(config=cfg)


@pytest.fixture
def passcode_engine(tmp_path: Path):
    """A REAL SQLite engine with the passcode tables created."""
    db_path = tmp_path / "passcodes.sqlite"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    SQLModel.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def passcode_service(passcode_engine) -> ViewPasscodeService:
    """The REAL passcode service over the REAL database."""
    cipher = ViewPasscodeCipher(
        encryption_key=Fernet.generate_key().decode()
    )
    return ViewPasscodeService(engine=passcode_engine, cipher=cipher)


@pytest.fixture
def interactive_engine(tmp_path: Path):
    """A REAL SQLite engine with the interactive view tables created."""
    db_path = tmp_path / "interactive.sqlite"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    SQLModel.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def manager(
    live_views_service, passcode_service, interactive_engine
) -> _ManagerDouble:
    """The manager double — the interactive service resolves on it.

    The manager carries the shared engine, so the interactive service
    resolves exactly as it does in production (the lazy-import leg of
    ``_resolve_interactive_service``).
    """
    return _ManagerDouble(
        live_views_service, passcode_service, engine=interactive_engine
    )


def _passcode_row_count(passcode_service: ViewPasscodeService) -> int:
    """Count the REAL ``live_view_passcodes`` rows."""
    from daemon.repositories.view_passcodes.models import LiveViewPasscode

    with Session(passcode_service._engine) as session:
        return len(list(session.query(LiveViewPasscode).all()))


def _interactive_row_count(engine) -> int:
    """Count the REAL ``live_view_interactive_views`` rows."""
    with Session(engine) as session:
        return len(list(session.query(LiveViewInteractiveView).all()))


def _call(tool, **kwargs) -> str:
    """Invoke a tool coroutine and return its string result."""
    return asyncio.run(tool.ainvoke(kwargs))


def _tool(manager):
    """Build the REAL ``view_write`` tool for the ari agent."""
    return create_view_write_tools(
        manager, current_instance_id="inst-1", agent_id="ari"
    )[0]


_HTML = "<html><title>Agent</title><body>agent bytes</body></html>"


class _ExplodingService:
    """A strict authority that raises — shared by the raising-arm tests."""

    def find_view_by_path_strict(self, root_name, rel):
        raise RuntimeError("db is down")

    def find_view_by_path(self, root_name, rel):
        return None


# ─────────────────────────────────────────────────────────────────
# HIT — the fence refuses
# ─────────────────────────────────────────────────────────────────


def test_a_registered_interactive_page_is_refused(
    manager, reports_dir: Path, passcode_service, interactive_engine
) -> None:
    """A HIT refuses: no write, no passcode row, the page untouched."""
    service = LiveViewInteractiveService(interactive_engine)
    view_id, _token = service.create_view(
        root_name=REPORTS_ROOT,
        rel_path=QA_REL,
        title="Q&A",
        creator_agent_id="ari",
        creator_instance_id="inst-1",
    )

    # The page the interactive lane published is already on disk.
    page = reports_dir / QA_REL
    page.write_bytes(b"<html><title>Interactive</title></html>")
    before = page.read_bytes()

    out = _call(
        _tool(manager),
        path=QA_REL,
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    # The refusal names the view id and points at the rotate tool.
    assert view_id in out, out
    assert "view_qa_rotate_token" in out, out
    # NOTHING was written and NOTHING was minted.
    assert page.read_bytes() == before
    assert _passcode_row_count(passcode_service) == 0
    # The interactive view row survives the refusal.
    assert _interactive_row_count(interactive_engine) == 1


def test_the_fence_also_fires_without_overwrite(
    manager, reports_dir: Path, passcode_service, interactive_engine
) -> None:
    """The fence fires even when the path carries NO page on disk.

    Without the fence this call would have CREATED an agent-authored
    page at the interactive page's path — the page would then be served
    under the interactive page's CSP.
    """
    LiveViewInteractiveService(interactive_engine).create_view(
        root_name=REPORTS_ROOT,
        rel_path=QA_REL,
        title="Q&A",
        creator_agent_id="ari",
        creator_instance_id="inst-1",
    )

    out = _call(
        _tool(manager), path=QA_REL, html=_HTML, title="Agent page"
    )

    assert out.startswith("Error:"), out
    assert not (reports_dir / QA_REL).exists()
    assert _passcode_row_count(passcode_service) == 0


def test_the_fence_honours_the_services_own_path_lookup(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """The service's OWN STRICT path lookup is honoured.

    ``find_view_by_path_strict`` is the fence's authority whenever the
    service exposes it — the fence honours a service that grows one
    without a code change here. The LENIENT ``find_view_by_path`` is
    NEVER consulted: a lenient lookup (one that swallows a database
    failure and reports a clean miss) can never be the authority.
    """

    class _ViewRow:
        def __init__(self, view_id):
            self.id = view_id

    class _ServiceWithLookup:
        """A service double exposing BOTH lookup contracts."""

        def __init__(self):
            self.calls = []
            self.lenient_calls = []

        def find_view_by_path_strict(self, root_name, rel):
            self.calls.append((root_name, rel))
            return _ViewRow("view-abc123")

        def find_view_by_path(self, root_name, rel):
            self.lenient_calls.append((root_name, rel))
            return None

    service = _ServiceWithLookup()
    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=service,
    )

    out = _call(
        _tool(manager),
        path=QA_REL,
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    assert "view-abc123" in out, out
    assert service.calls == [(REPORTS_ROOT, QA_REL)], service.calls
    # The LENIENT lookup was never consulted — it is not the authority.
    assert service.lenient_calls == [], service.lenient_calls
    assert not (reports_dir / QA_REL).exists()


def test_a_lookup_that_returns_the_id_itself_still_refuses(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """A lookup may hand back the id rather than a row — still a hit."""

    class _IdOnlyService:
        def find_view_by_path_strict(self, root_name, rel):
            return "view-id-only"

        def find_view_by_path(self, root_name, rel):
            return None

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_IdOnlyService(),
    )

    out = _call(
        _tool(manager),
        path=QA_REL,
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    assert "view-id-only" in out, out
    assert not (reports_dir / QA_REL).exists()


# ─────────────────────────────────────────────────────────────────
# MISS / ABSENT / RAISED — the fence proceeds ONLY on a clean MISS
# ─────────────────────────────────────────────────────────────────


def test_a_path_no_interactive_view_owns_is_written(
    manager, reports_dir: Path, passcode_service
) -> None:
    """A MISS proceeds: the page is written and the passcode minted."""
    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert not out.startswith("Error:"), out
    assert "Public URL:" in out, out
    assert (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 1


def test_an_unrelated_interactive_page_does_not_block_its_neighbour(
    manager, reports_dir: Path, passcode_service, interactive_engine
) -> None:
    """The fence is PATH-scoped: a sibling path is unaffected."""
    LiveViewInteractiveService(interactive_engine).create_view(
        root_name=REPORTS_ROOT,
        rel_path="qa.html",
        title="Q&A",
        creator_agent_id="ari",
        creator_instance_id="inst-1",
    )

    out = _call(
        _tool(manager), path="other.html", html=_HTML, title="Other page"
    )

    assert not out.startswith("Error:"), out
    assert (reports_dir / "other.html").exists()


def test_the_write_is_refused_when_the_interactive_service_is_absent(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """SERVICE ABSENT ⇒ the fence is fail-closed and the write is REFUSED.

    A service that is absent at write time may be present at serve time,
    so a possibly-registered interactive page cannot be ruled out.
    """
    manager = _ManagerDouble(live_views_service, passcode_service)

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    assert "interactive live-view service is unavailable" in out, out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_the_write_is_refused_when_the_lookup_raises(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """A RAISED STRICT authority ⇒ the fence is fail-closed (REFUSED).

    The raise happens in the fence's AUTHORITY, so the refusal names
    the exception — the arm is provably exercised, not incidental.
    """

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_ExplodingService(),
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    assert "fence could not be evaluated" in out, out
    # the raised exception is NAMED — the arm really ran
    assert "RuntimeError" in out, out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_the_fence_never_raises(
    live_views_service, passcode_service, reports_dir: Path, caplog
) -> None:
    """A hostile service shape never crashes the tool.

    The hostile service exposes NO strict lookup and holds NO engine,
    and the manager carries no engine either ⇒ there is NO authority
    that could rule out a registered interactive page ⇒ the fence is
    fail-closed and REFUSES. The tool still never raises: the refusal
    is a typed ``Error: ...`` string.
    """

    class _HostileService:
        """No strict lookup and no engine — no authority at all."""

        _engine = None

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_HostileService(),
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    import logging

    caplog.set_level(logging.WARNING)
    _typed = "no strict interactive-view authority is available (the service exposes no strict path lookup and no engine is reachable)"
    assert out == (
        "Error: the interactive-page fence could not be evaluated (" + _typed +
        ") — a possibly-registered interactive page cannot be ruled out. "
        "Nothing was written and no passcode was minted."
    ), out
    assert any("interactive-page fence has no usable authority" in r.message for r in caplog.records)
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


# ─────────────────────────────────────────────────────────────────
# NEW (review-defect fix): canonical alias refusal + fail-closed arms
# ─────────────────────────────────────────────────────────────────


def test_canonical_alias_double_slash_is_refused(
    manager, reports_dir: Path, passcode_service, interactive_engine
) -> None:
    """(i) ``qa//page.html`` vs a registered ``qa/page.html`` ⇒ REFUSED."""
    LiveViewInteractiveService(interactive_engine).create_view(
        root_name=REPORTS_ROOT,
        rel_path="qa/page.html",
        title="Q&A",
        creator_agent_id="ari",
        creator_instance_id="inst-1",
    )
    page = reports_dir / "qa" / "page.html"
    if not page.parent.exists():
        page.parent.mkdir(parents=True, exist_ok=True)
    page.write_bytes(b"<html><title>Interactive</title></html>")
    before = page.read_bytes()

    out = _call(
        _tool(manager),
        path="qa//page.html",
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    assert "canonical" in out.lower(), out
    assert page.read_bytes() == before
    assert _passcode_row_count(passcode_service) == 0


def test_canonical_alias_dot_segment_is_refused(
    manager, reports_dir: Path, passcode_service
) -> None:
    """(ii) ``qa/./page.html`` ⇒ REFUSED."""
    out = _call(
        _tool(manager),
        path="qa/./page.html",
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    assert "canonical" in out.lower(), out
    assert not (reports_dir / "qa" / "page.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_canonical_alias_trailing_slash_is_refused(
    manager, reports_dir: Path, passcode_service
) -> None:
    """(iii) a trailing-slash form ⇒ REFUSED."""
    out = _call(
        _tool(manager),
        path="qa/page.html/",
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    assert "canonical" in out.lower(), out
    assert _passcode_row_count(passcode_service) == 0


def test_canonical_alias_root_dot_segment_is_refused(
    manager, reports_dir: Path, passcode_service
) -> None:
    """(iii-a) ``./page.html`` — the ROOT-level dot segment ⇒ REFUSED.

    The alias family is a fence bypass in every position: the fence
    looks the registered row up by LITERAL string equality, so
    ``./page.html`` would MISS a row registered as ``page.html``. The
    root-level form is the one a caller reaches for most easily (a
    shell-style relative path), so it gets its own case.
    """
    out = _call(
        _tool(manager),
        path="./page.html",
        html=_HTML,
        title="Agent page",
        overwrite=True,
    )

    assert out.startswith("Error:"), out
    assert "canonical" in out.lower(), out
    assert not (reports_dir / "page.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_a_raising_lookup_is_refused_write_not_performed(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """(iv) a RAISING STRICT authority ⇒ REFUSED (write not performed)."""

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_ExplodingService(),
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_an_absent_service_is_refused_write_not_performed(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """(v) an ABSENT service ⇒ REFUSED."""
    manager = _ManagerDouble(live_views_service, passcode_service)

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


# ─────────────────────────────────────────────────────────────────
# THE ARM THAT WAS DEAD (fail-open): the authority must be STRICT.
#
# The fence used to consult the LENIENT lookup FIRST
# (``find_view_by_path``), which swallows a database failure and
# reports a clean miss — so the strict table-read leg sat behind a
# lookup that could never raise and was UNREACHABLE in production. A
# database failure at fence time therefore became "no interactive view
# is registered here" and the write PROCEEDED onto a possibly
# registered page.
#
# These tests pin the invariant that closes it: THE WRITE PROCEEDS IFF
# the authority SUCCESSFULLY and AFFIRMATIVELY reports "no interactive
# view is registered at this path". A lenient answer never licenses a
# write.
# ─────────────────────────────────────────────────────────────────


def test_the_lenient_lookup_is_never_the_authority(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """The LENIENT lookup is never consulted — not even for a MISS."""

    class _LenientOnlyService:
        """Publishes ONLY the lenient lookup — it has no authority."""

        def __init__(self):
            self.lenient_calls = []

        def find_view_by_path(self, root_name, rel):
            self.lenient_calls.append((root_name, rel))
            return None

    service = _LenientOnlyService()
    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=service,
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    # No strict lookup and no engine ⇒ NO authority ⇒ REFUSED.
    assert out.startswith("Error:"), out
    assert "fence could not be evaluated" in out, out
    # ... and the lenient lookup was never even asked.
    assert service.lenient_calls == [], service.lenient_calls
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_a_lenient_miss_plus_a_raising_authority_refuses_the_write(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """THE DEAD ARM: a lenient MISS may not license a write.

    The service answers the LENIENT lookup with a clean miss (the
    shape a database failure used to produce) and the STRICT authority
    RAISES. The fence must REFUSE: "I could not look" is not "there is
    nothing there".

    NON-VACUOUS BY CONSTRUCTION: against the pre-fix tree this fence
    consulted the lenient lookup first, took its clean miss and let
    the write through — so this test goes RED there (the page is
    written and a passcode row is minted).
    """

    class _LenientMissStrictExplode:
        """LENIENT ⇒ clean miss. STRICT ⇒ raises."""

        def find_view_by_path(self, root_name, rel):
            return None

        def find_view_by_path_strict(self, root_name, rel):
            raise RuntimeError("db is down")

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_LenientMissStrictExplode(),
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    assert "fence could not be evaluated" in out, out
    assert "RuntimeError" in out, out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_a_real_database_failure_at_fence_time_refuses_the_write(
    live_views_service, passcode_service, reports_dir: Path, tmp_path: Path, caplog
) -> None:
    """A REAL database failure at fence time ⇒ the write is REFUSED.

    No double in the loop: the manager's engine is a REAL SQLite engine
    whose interactive-view table does NOT exist, so the strict read
    raises ``OperationalError`` — the shape of a degraded database at
    fence time.

    This is the production arm the pre-fix fence could not reach: the
    shipped lenient lookup swallowed exactly this failure and reported
    a clean miss, so the write proceeded onto a possibly registered
    page.
    """

    caplog.set_level(logging.WARNING)
    broken_engine = create_engine(
        f"sqlite:///{tmp_path / 'interactive-broken.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    try:
        manager = _ManagerDouble(
            live_views_service,
            passcode_service,
            engine=broken_engine,
        )

        out = _call(
            _tool(manager),
            path="plain.html",
            html=_HTML,
            title="Plain page",
        )
    finally:
        broken_engine.dispose()

    assert out.startswith("Error:"), out
    assert "fence could not be evaluated" in out, out
    assert "OperationalError" in out, out
    # type-only envelope: no DB/schema text leaks to the agent
    assert "no such table" not in out, out
    assert "live_view_interactive_views" not in out, out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0
    # the daemon log records the cause
    assert any("interactive path lookup raised" in r.message for r in caplog.records)
    assert any("OperationalError" in r.message for r in caplog.records)


def test_the_shipped_service_publishes_both_lookup_contracts(
    interactive_engine,
) -> None:
    """The service contract the fence depends on, pinned.

    * ``find_view_by_path`` — the SERVE path's lookup: a database
      failure degrades to a clean miss (never raises), so the serve
      path keeps its fail-closed-but-alive behaviour.
    * ``find_view_by_path_strict`` — the fence's authority: the same
      query, but a database failure PROPAGATES.
    """
    service = LiveViewInteractiveService(interactive_engine)

    assert callable(service.find_view_by_path)
    assert callable(service.find_view_by_path_strict)

    # A clean miss is a miss for BOTH contracts.
    assert service.find_view_by_path(REPORTS_ROOT, "nothing.html") is None
    assert service.find_view_by_path_strict(REPORTS_ROOT, "nothing.html") is None

    # A registered row is a hit for BOTH contracts.
    view_id, _token = service.create_view(
        root_name=REPORTS_ROOT,
        rel_path=QA_REL,
        title="Q&A",
        creator_agent_id="ari",
        creator_instance_id="inst-1",
    )
    _lenient_row = service.find_view_by_path(REPORTS_ROOT, QA_REL)
    assert _lenient_row is not None and _lenient_row.id == view_id
    _strict_row = service.find_view_by_path_strict(REPORTS_ROOT, QA_REL)
    assert _strict_row is not None and _strict_row.id == view_id

    # The LENIENT contract still degrades a database failure to a miss…
    broken_engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}
    )
    try:
        broken = LiveViewInteractiveService(broken_engine)
        assert broken.find_view_by_path(REPORTS_ROOT, QA_REL) is None
    finally:
        broken_engine.dispose()

    # … while the STRICT contract PROPAGATES it.

    with pytest.raises(OperationalError):
        broken.find_view_by_path_strict(REPORTS_ROOT, QA_REL)


@pytest.mark.parametrize(
    "value",
    [object(), 42, {}],
)
def test_a_strict_double_returning_an_uninterpretable_result_is_refused(
    live_views_service, passcode_service, reports_dir: Path, value
) -> None:
    """C8: a strict lookup returning an uninterpretable result (object(),
    42, {}) is a TYPED refusal (``_FenceAuthorityError`` arm), not a
    generic one — the fence-authored wording is present so the generic
    handler cannot satisfy it by accident.
    """

    class _UninterpretableService:
        def find_view_by_path_strict(self, root_name, rel):
            return value

        def find_view_by_path(self, root_name, rel):
            return None

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_UninterpretableService(),
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    _typed = "the interactive-view lookup returned a result that carries no usable view id"
    assert out == (
        "Error: the interactive-page fence could not be evaluated (" + _typed +
        ") — a possibly-registered interactive page cannot be ruled out. "
        "Nothing was written and no passcode was minted."
    ), out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_strict_and_lenient_lookups_agree_on_row_and_miss(
    interactive_engine,
) -> None:
    """C14: pin the docstring claim — with a row present the strict twin
    and the lenient lookup agree on the same row/id; on a missing path
    both miss.
    """
    service = LiveViewInteractiveService(interactive_engine)

    # missing path: both miss
    assert service.find_view_by_path(REPORTS_ROOT, "nothing.html") is None
    assert service.find_view_by_path_strict(REPORTS_ROOT, "nothing.html") is None

    # row present: both agree on the same row/id
    view_id, _token = service.create_view(
        root_name=REPORTS_ROOT,
        rel_path=QA_REL,
        title="Q&A",
        creator_agent_id="ari",
        creator_instance_id="inst-1",
    )
    lenient = service.find_view_by_path(REPORTS_ROOT, QA_REL)
    strict = service.find_view_by_path_strict(REPORTS_ROOT, QA_REL)
    assert lenient is not None and strict is not None
    assert lenient.id == view_id
    assert strict.id == view_id
    assert lenient.id == strict.id


class _ShapeRow:
    def __init__(self, view_id):
        self.id = view_id


@pytest.mark.parametrize(
    "value,should_raise,expected",
    [
        (None, False, None),
        ("view-xyz", False, "view-xyz"),
        (_ShapeRow("row-id"), False, "row-id"),
        ({"id": "dict-id"}, False, "dict-id"),
        ("", True, None),
        (0, True, None),
        (7, True, None),
        (False, True, None),
        (True, True, None),
        (set(), True, None),
        ({}, True, None),
        ({"id": ""}, True, None),
        ({"id": 5}, True, None),
        (_ShapeRow(5), True, None),
        (_ShapeRow(None), True, None),
        ((), True, None),
        ([], True, None),
        ((None,), True, None),
        ([None], True, None),
        ((None, "x"), True, None),
    ],
)
def test_interpreter_shape_matrix(value, should_raise, expected) -> None:
    """C6: table-driven truth table for ``_interpret_interactive_view``."""
    from daemon.tools.view_write import (
        _FenceAuthorityError,
        _interpret_interactive_view,
    )

    if should_raise:
        if isinstance(value, (tuple, list)) and not value:
            _match = "empty container"
        else:
            _match = "carries no usable view id"
        with pytest.raises(_FenceAuthorityError, match=_match):
            _interpret_interactive_view(value)
    else:
        assert _interpret_interactive_view(value) == expected


def test_c2_unusable_row_id_on_table_read_leg_is_refused(
    live_views_service, passcode_service, reports_dir: Path, tmp_path: Path
) -> None:
    """R1(a) pin for C2: a row whose id is unusable on the fence's OWN
    table-read leg (no strict lookup) is a TYPED refusal — nothing
    written, nothing minted.
    """
    from sqlalchemy import create_engine, event
    from sqlalchemy.pool import NullPool
    from sqlmodel import Session, SQLModel

    from daemon.repositories.live_view_interactive.models import (
        LiveViewInteractiveView,
    )

    engine = create_engine(
        f"sqlite:///{tmp_path / 'c2.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )
    SQLModel.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            session.add(
                LiveViewInteractiveView(
                    id="",
                    root_name=REPORTS_ROOT,
                    rel_path="plain.html",
                    title="Q&A",
                    creator_agent_id="ari",
                    creator_instance_id="inst-1",
                    write_token_hash="x",
                    created_at="2026-01-01T00:00:00+00:00",
                )
            )
            session.commit()

        class _NoStrictService:
            _engine = engine

        manager = _ManagerDouble(
            live_views_service,
            passcode_service,
            interactive_service=_NoStrictService(),
        )

        out = _call(
            _tool(manager), path="plain.html", html=_HTML, title="Plain page"
        )

        _typed = "the interactive-view table row carries no usable view id"
        assert out == (
            "Error: the interactive-page fence could not be evaluated (" + _typed +
            ") — a possibly-registered interactive page cannot be ruled out. "
            "Nothing was written and no passcode was minted."
        ), out
        assert not (reports_dir / "plain.html").exists()
        assert _passcode_row_count(passcode_service) == 0
    finally:
        engine.dispose()


def test_c3_raising_resolver_is_refused(
    live_views_service, passcode_service, reports_dir: Path, monkeypatch
) -> None:
    """R1(b) pin for C3: a RAISING resolver yields a typed refusal that
    names RuntimeError; nothing is written and nothing is minted.
    """
    import daemon.tools.view_write as vw

    def _raise(_manager):
        raise RuntimeError("resolver is down")

    monkeypatch.setattr(vw, "_resolve_interactive_service", _raise)

    manager = _ManagerDouble(live_views_service, passcode_service)
    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert out.startswith("Error:"), out
    assert "RuntimeError" in out, out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0


def test_empty_container_typed_arm_message_is_fence_authored(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """R3 pin: the empty-container typed arm emits the fence-authored
    literal (so interpolating exception content would break it)."""
    class _EmptyContainerService:
        def find_view_by_path_strict(self, root_name, rel):
            return ()

        def find_view_by_path(self, root_name, rel):
            return None

    manager = _ManagerDouble(
        live_views_service, passcode_service, interactive_service=_EmptyContainerService()
    )
    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )
    _typed = "the interactive-view lookup returned an empty container carrying no usable view id"
    assert out == (
        "Error: the interactive-page fence could not be evaluated (" + _typed +
        ") — a possibly-registered interactive page cannot be ruled out. "
        "Nothing was written and no passcode was minted."
    ), out
    assert not (reports_dir / "plain.html").exists()
    assert _passcode_row_count(passcode_service) == 0
