"""Tests for the SHIPPED (repo) live-views mint base (ENSEMBLE-53 D5).

Pins that the shipped ``config.yaml`` now mints the public URL against
``https://view.ensem.dev`` and the authenticated URL against
``https://www.ensem.dev``, and that all four minting tools emit the
expected labeled lines against a REAL passcode service on a tmp SQLite
DB.

SAFETY FENCE: every filesystem path is under pytest's ``tmp_path``; no
HOME-derived or live-shaped path; no network.
"""

from __future__ import annotations

import asyncio
import secrets
from pathlib import Path

import pytest
import yaml
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, event
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import (
    ViewPasscodeCipher,
    ViewPasscodeService,
)
from daemon.tools.board_link import create_board_link_tools
from daemon.tools.live_view_qa import create_live_view_qa_tools
from daemon.tools.live_views import create_live_view_tools
from daemon.tools.view_write import create_view_write_tools

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_block():
    raw = yaml.safe_load((REPO_ROOT / "config.yaml").read_text(encoding="utf-8"))
    return raw["live_views"]


class _FakeInteractive:
    def create_view(self, **kw):
        vid = secrets.token_hex(16)
        tok = "t" * 40
        self._vid = vid
        self._tok = tok
        return vid, tok

    def define_questions(self, view_id, questions):
        return [secrets.token_hex(16) for _ in questions]

    def get_view(self, view_id):
        return None

    def find_view_by_path_strict(self, root_name, rel_path):
        return None

    def list_questions(self, view_id):
        return []

    def read_state(self, view_id):
        return {
            "view_id": view_id,
            "title": "",
            "creator_agent_id": "ari",
            "questions": [],
            "commit": {
                "state": "none",
                "committed_at": None,
                "answer_set_hash": None,
            },
            "required_total": 0,
            "required_answered": 0,
            "can_commit": False,
        }


@pytest.fixture
def live_views_block():
    block = _load_block()
    assert block["external_base_url"] == "https://view.ensem.dev"
    assert block["authenticated_base_url"] == "https://www.ensem.dev"
    return block


@pytest.fixture
def scrubbed_env(monkeypatch):
    for key in list(__import__("os").environ):
        if key.startswith("ENSEMBLE_LIVE_VIEWS_"):
            monkeypatch.delenv(key, raising=False)
    return None


@pytest.fixture
def live_views_service(live_views_block, tmp_path, scrubbed_env):
    cfg = LiveViewsConfig(**live_views_block)
    reports = (tmp_path / "reports").resolve()
    reports.mkdir(parents=True, exist_ok=True)
    cfg.roots["reports"] = LiveViewsRootConfig(
        type="filesystem",
        path=str(reports),
        allowed_extensions=["html"],
    )
    # designer-artifact seed root is project_scoped; keep as seeded.
    return LiveViewsService(config=cfg)


@pytest.fixture
def passcode_engine(tmp_path):
    db_path = tmp_path / "passcodes.sqlite"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, _record):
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
def passcode_service(passcode_engine):
    cipher = ViewPasscodeCipher(encryption_key=Fernet.generate_key().decode())
    return ViewPasscodeService(engine=passcode_engine, cipher=cipher)


@pytest.fixture
def manager(live_views_service, passcode_service, scrubbed_env):
    class _Mgr:
        pass

    m = _Mgr()
    m.live_views_service = live_views_service
    m.view_passcode_service = passcode_service
    m._view_passcode_service = passcode_service
    m.live_view_interactive_service = _FakeInteractive()
    m.engine = passcode_service._engine
    m._engine = passcode_service._engine
    return m


def _call(tool, **kwargs):
    return asyncio.run(tool.ainvoke(kwargs))


def test_shipped_config_block(live_views_block):
    assert live_views_block["external_base_url"] == "https://view.ensem.dev"
    assert live_views_block["authenticated_base_url"] == "https://www.ensem.dev"


def test_board_link(manager):
    tool = create_board_link_tools(
        manager, current_instance_id="inst-1", agent_id="ari"
    )[0]
    out = _call(tool)
    assert not out.startswith("Error:"), out
    lines = out.splitlines()
    assert lines[0] == "Public URL: https://view.ensem.dev/views/public/board/index.html?passcode=" + lines[1].split(": ", 1)[1]
    assert lines[2] == "Authenticated URL: https://www.ensem.dev/views/board/index.html"


def test_view_link(manager):
    tool = create_live_view_tools(manager, "inst-1")[0]
    out = _call(tool, root_name="designer-artifact", path="foo/bar.html")
    assert not out.startswith("Error:"), out
    # find lines
    pub = [l for l in out.splitlines() if l.startswith("Public URL:")][0]
    auth = [l for l in out.splitlines() if l.startswith("Authenticated URL:")][0]
    assert pub == "Public URL: https://view.ensem.dev/views/public/designer-artifact/foo/bar.html?passcode=" + pub.split("passcode=", 1)[1]
    assert auth == "Authenticated URL: https://www.ensem.dev/views/designer-artifact/foo/bar.html"


def test_view_write(manager):
    tool = create_view_write_tools(
        manager, current_instance_id="inst-1", agent_id="ari"
    )[0]
    out = _call(
        tool,
        path="page.html",
        html="<html><title>x</title></html>",
        title="T",
    )
    assert not out.startswith("Error:"), out
    pub = [l for l in out.splitlines() if l.startswith("Public URL:")][0]
    auth = [l for l in out.splitlines() if l.startswith("Authenticated URL:")][0]
    # rel becomes page.html (already .html)
    assert pub.startswith("Public URL: https://view.ensem.dev/views/public/reports/page.html?passcode=")
    assert auth == "Authenticated URL: https://www.ensem.dev/views/reports/page.html"


def test_view_qa_publish(manager, tmp_path, monkeypatch):
    # The default renderer is `shell`, so the default-path test needs a
    # built shell bundle on disk (hermetic: install a minimal bundle at
    # the same seam the tool tests use instead of relying on a real build).
    from daemon.services import live_views as _lv

    # S2: the built payload carries the boot guard (the L4 pre-S2 check
    # refuses a payload without it) AND the production boot-fallback
    # container as the FIRST element child of <body> (realism: the
    # fixture must not be a toy shape the L3/L4 pins would accept).
    _template = (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="ensemble-view" content="spa-shell">\n'
        "  <title>Q&amp;A</title>\n"
        '  <script nonce="__CSP_NONCE__" data-ens-boot-guard>\n'
        "    var ORIGIN = __VIEWS_ORIGIN__;\n"
        "  </script>\n"
        "</head>\n"
        "<body>\n"
        '  <div id="ens-qa-boot-fallback" data-testid="qa-boot-fallback" hidden>\n'
        '    <h1 data-testid="qa-boot-fallback-title">This Q&amp;A page could not load</h1>\n'
        '    <p data-testid="qa-boot-fallback-body">The interactive view could not be displayed on this host.</p>\n'
        '    <p data-testid="qa-boot-fallback-link-row" hidden>Open the same page on the other host:\n'
        '      <a id="ens-qa-boot-fallback-link" data-testid="qa-boot-fallback-link" rel="noopener noreferrer"></a>\n'
        "      (you will be asked for the passcode again)</p>\n"
        '    <p data-testid="qa-boot-fallback-nolink" hidden>Ask the creator for a link that opens this page on the views origin.</p>\n'
        "  </div>\n"
        '  <qa-root ngCspNonce="__CSP_NONCE__"></qa-root>\n'
        '  <script type="application/json" id="ens-qa-bootstrap" '
        'nonce="__CSP_NONCE__">'
        '{"view_id": __VIEW_ID__, "token": __TOKEN__}</script>\n'
        '  <script src="/views/public/qa-app/entry.js" type="module" '
        'nonce="__CSP_NONCE__"></script>\n'
        "</body>\n"
        "</html>\n"
    )
    payload = tmp_path / "qa-app-bundle"
    payload.mkdir()
    (payload / "index.html").write_text(_template, encoding="utf-8")
    (payload / "entry.js").write_text("console.log('entry');")
    (payload / "entry.css").write_text("/* entry */")
    monkeypatch.setattr(_lv, "qa_app_asset_root_dir", lambda: payload)

    tool = create_live_view_qa_tools(
        manager, current_instance_id="inst-1", agent_id="ari"
    )[0]
    out = _call(
        tool,
        path="qa.html",
        title="T",
        questions=[
            {"text": "q", "type": "text", "required": True, "options": None, "recommended": None}
        ],
    )
    assert not out.startswith("Error:"), out
    pub = [l for l in out.splitlines() if l.startswith("Public URL:")][0]
    assert pub.startswith("Public URL: https://view.ensem.dev/views/public/reports/qa.html?passcode=")
    assert not any(l.startswith("Authenticated URL:") for l in out.splitlines())
