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
* SERVICE ABSENT ⇒ the write proceeds (a service that owns no rows
  cannot own the path; the serving path is fail-closed on its own).
* LOOKUP RAISES ⇒ the write proceeds (the fence skips itself).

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
database — the fence's table-read leg is exercised
against real rows. One test drives the service's OWN
``find_view_by_path`` seam through a double (that method does not exist
on the shipped service — see the note below).

NOTE ON THE SERVICE CONTRACT
----------------------------
The interactive service at this commit exposes NO ``find_view_by_path``
method (it offers ``create_view`` / ``get_view`` / ``discard_view`` /
``rotate_token`` / ... — a path lookup does not exist). The fence
therefore PREFERS the service's own lookup when it is present and falls
back to reading the interactive view TABLE through the engine the
service holds. Both legs are covered below.

SAFETY FENCE: every path comes from pytest's ``tmp_path`` — no
HOME-derived or live-shaped path is resolved anywhere in this file.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event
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
    """A service that exposes ``find_view_by_path`` is honoured.

    The shipped service has no such method — this leg pins the
    contract so a service that grows it is used WITHOUT a code change
    here.
    """

    class _ServiceWithLookup:
        """A service double exposing the ``find_view_by_path`` seam."""

        def __init__(self):
            self.calls = []

        def find_view_by_path(self, root_name, rel):
            self.calls.append((root_name, rel))
            return _ViewRow("view-abc123")

    class _ViewRow:
        def __init__(self, view_id):
            self.id = view_id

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
    assert not (reports_dir / QA_REL).exists()


def test_a_lookup_that_returns_the_id_itself_still_refuses(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """A lookup may hand back the id rather than a row — still a hit."""

    class _IdOnlyService:
        def find_view_by_path(self, root_name, rel):
            return "view-id-only"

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
# MISS / ABSENT / RAISED — the fence steps aside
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
    """A RAISED lookup ⇒ the fence is fail-closed and the write is REFUSED."""

    class _ExplodingService:
        def find_view_by_path(self, root_name, rel):
            raise RuntimeError("db is down")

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
    assert not (reports_dir / "plain.html").exists()


def test_the_fence_never_raises(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """A hostile service shape never crashes the tool."""

    class _HostileService:
        """No ``find_view_by_path`` and no engine — nothing to look up."""

        _engine = None

    manager = _ManagerDouble(
        live_views_service,
        passcode_service,
        interactive_service=_HostileService(),
    )

    out = _call(
        _tool(manager), path="plain.html", html=_HTML, title="Plain page"
    )

    assert not out.startswith("Error:"), out
    assert (reports_dir / "plain.html").exists()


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


def test_a_raising_lookup_is_refused_write_not_performed(
    live_views_service, passcode_service, reports_dir: Path
) -> None:
    """(iv) a RAISING lookup ⇒ REFUSED (write not performed)."""

    class _ExplodingService:
        def find_view_by_path(self, root_name, rel):
            raise RuntimeError("db is down")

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
