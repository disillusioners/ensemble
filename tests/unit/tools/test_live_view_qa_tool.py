import asyncio
import importlib
import sys
import types
from pathlib import Path

import pytest

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import ViewPasscodeCipher, ViewPasscodeService
from daemon.tools.live_view_qa import create_live_view_qa_tools
from daemon.tools.views_auth import VIEW_QA_AGENTS, _is_views_authorized

#: The module the tool lazily imports (``daemon/tools/live_view_qa.py``
#: refuses to run when that import fails).
_SERVICE_MODULE_NAME = "daemon.services.live_view_interactive_service"


class FakeInteractiveError(Exception):
    def __init__(self, code, details=None):
        super().__init__(code)
        self.code = code
        self.details = details or {}


class FakeService:
    def __init__(self, engine=None):
        self._views = {}
        self._counter = 0

    def create_view(self, **kw):
        import secrets
        vid = secrets.token_hex(16)
        tok = secrets.token_urlsafe(32)
        self._views[vid] = {"title": kw.get("title"), "questions": [], "token": tok}
        return vid, tok

    def define_questions(self, view_id, questions):
        import secrets
        ids = [secrets.token_hex(16) for _ in questions]
        self._views[view_id]["qids"] = ids
        return ids

    def read_state(self, view_id):
        v = self._views[view_id]
        return {
            "view_id": view_id,
            "title": v.get("title"),
            "creator_agent_id": "ari",
            "questions": [],
            "commit": {"state": "none", "committed_at": None, "answer_set_hash": None},
            "required_total": 0,
            "required_answered": 0,
            "can_commit": False,
        }

    def mark_notified(self, view_id):
        pass

    def rotate_token(self, view_id):
        import secrets
        return secrets.token_urlsafe(32)

    def verify_token(self, view_id, token):
        return True


def _build_fake_service_module() -> types.ModuleType:
    """Build the fake interactive-service module.

    WHY A FAKE AT ALL: the tool lazily imports the interactive service
    module and refuses to run when the import fails ("interactive
    live-view service module unavailable"). On a tree where the service
    module has not landed yet, the fake makes that lazy import resolve
    so the tool's behaviour can be exercised.
    """
    fake_mod = types.ModuleType(_SERVICE_MODULE_NAME)
    fake_mod.LiveViewInteractiveService = FakeService
    fake_mod.LiveViewInteractiveError = FakeInteractiveError
    return fake_mod


@pytest.fixture
def fake_interactive_service_module(monkeypatch):
    """Install the fake module for ONE test — and restore the session.

    ISOLATION REPAIR (2026-12-12): the fake used to be installed at
    MODULE IMPORT time (``sys.modules[...] = fake_mod`` at the top of
    this file) — i.e. at COLLECTION time — so it shadowed the REAL
    ``daemon.services.live_view_interactive_service`` for the WHOLE
    session. Every later importer then got the fake, and the suite's
    verdict depended on the FILE ORDER (tools-first ⇒ the service
    tests ran against the fake and went red).

    ``monkeypatch.setitem`` restores the previous entry at teardown —
    INCLUDING the ABSENT state when the key was absent before — so the
    fake now lives exactly as long as the test that needs it.
    """
    fake_mod = _build_fake_service_module()
    monkeypatch.setitem(sys.modules, _SERVICE_MODULE_NAME, fake_mod)
    return fake_mod


class _ManagerDouble:
    def __init__(self, live_views_service, passcode_service, interactive_service):
        self.live_views_service = live_views_service
        self.view_passcode_service = passcode_service
        self._view_passcode_service = passcode_service
        self.live_view_interactive_service = interactive_service
        self.engine = None


@pytest.fixture
def reports_dir(tmp_path):
    p = tmp_path / "reports"
    p.mkdir()
    return p


@pytest.fixture
def live_views_service(reports_dir):
    cfg = LiveViewsConfig()
    cfg.roots["reports"] = LiveViewsRootConfig(
        type="filesystem", path=str(reports_dir.resolve()), allowed_extensions=["html"]
    )
    return LiveViewsService(config=cfg)


@pytest.fixture
def passcode_engine(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool
    from sqlmodel import SQLModel
    db = tmp_path / "pc.sqlite"
    eng = create_engine(f"sqlite:///{db}", connect_args={"check_same_thread": False}, poolclass=NullPool)
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture
def passcode_service(passcode_engine):
    from cryptography.fernet import Fernet
    cipher = ViewPasscodeCipher(encryption_key=Fernet.generate_key().decode())
    return ViewPasscodeService(engine=passcode_engine, cipher=cipher)


@pytest.fixture
def manager(live_views_service, passcode_service, fake_interactive_service_module):
    """The manager double — WITH the fake module installed for this test.

    The fake module is a DEPENDENCY of this fixture: every test that
    drives the tool needs the tool's lazy import to resolve, and the
    fixture's teardown restores the session (the fake never outlives
    the test that needed it).
    """
    return _ManagerDouble(live_views_service, passcode_service, FakeService())


def _call(tool, **kwargs):
    return asyncio.run(tool.ainvoke(kwargs))


def test_gate_refuses_non_ari(manager):
    tools = create_live_view_qa_tools(manager, current_instance_id="i", agent_id="worker")
    t = tools[0]
    res = _call(t, path="q.html", title="t", questions=[{"text": "q", "type": "text", "required": True, "options": None, "recommended": None}], overwrite=False)
    assert res.startswith("Error:")
    assert not (manager.live_views_service.root_path("reports") / "q.html").exists()


def test_malformed_path_refused(manager):
    tools = create_live_view_qa_tools(manager, current_instance_id="i", agent_id="ari")
    t = tools[0]
    res = _call(t, path="../x.html", title="t", questions=[{"text": "q", "type": "text", "required": True, "options": None, "recommended": None}])
    assert res.startswith("Error:")


def test_malformed_question_refused(manager):
    tools = create_live_view_qa_tools(manager, current_instance_id="i", agent_id="ari")
    t = tools[0]
    res = _call(t, path="q.html", title="t", questions=[{"text": "q", "type": "bogus", "required": True, "options": None, "recommended": None}])
    assert res.startswith("Error:")


def test_happy_path(manager):
    tools = create_live_view_qa_tools(manager, current_instance_id="i", agent_id="ari")
    t = tools[0]
    qs = [{"text": "Pick one", "type": "single", "required": True, "options": ["a", "b"], "recommended": "a"}]
    res = _call(t, path="q.html", title="t", questions=qs)
    assert "Public URL:" in res
    assert "Passcode:" in res
    assert "View ID:" in res
    assert "Questions:" in res
    assert "Title:" in res


def test_second_publish_without_overwrite_refused(manager):
    tools = create_live_view_qa_tools(manager, current_instance_id="i", agent_id="ari")
    t = tools[0]
    qs = [{"text": "Pick one", "type": "single", "required": True, "options": ["a", "b"], "recommended": "a"}]
    _call(t, path="q2.html", title="t", questions=qs)
    res = _call(t, path="q2.html", title="t", questions=qs)
    assert res.startswith("Error:")


def test_recommended_not_in_options_tool_refused(manager):
    tools = create_live_view_qa_tools(manager, current_instance_id="i", agent_id="ari")
    t = tools[0]
    qs = [{"text": "Pick one", "type": "single", "required": True, "options": ["a", "b"], "recommended": "z"}]
    res = _call(t, path="q3.html", title="t", questions=qs)
    assert res.startswith("Error:")


# ─────────────────────────────────────────────────────────────────
# ISOLATION PROOFS — the fake must never outlive its test
# ─────────────────────────────────────────────────────────────────


def test_the_session_carries_the_real_service_module():
    """PROOF: the collection-time fake install is GONE.

    Importing the interactive service module must yield the REAL
    module — never the fake. This test runs OUTSIDE the fake
    fixture's window (it does NOT request ``manager``), so it
    observes the true session state; under the old module-level
    install it failed, because the fake was still in ``sys.modules``.
    """
    try:
        module = importlib.import_module(_SERVICE_MODULE_NAME)
    except ImportError:
        pytest.skip(
            "the real interactive service module is absent on this tree"
        )
    assert getattr(module, "LiveViewInteractiveService", None) is not (
        FakeService
    )
    assert sys.modules[_SERVICE_MODULE_NAME] is module


def test_the_fake_install_is_restored_after_its_test(monkeypatch):
    """PROOF (order-independent): the install mechanism restores the
    previous ``sys.modules`` entry — INCLUDING the ABSENT state when
    the key was absent before.

    Drives the exact mechanism the fixture uses (a ``monkeypatch``
    install) and proves the teardown restores the session, so the
    fake cannot survive into the next test.
    """
    sentinel = object()
    was_present = _SERVICE_MODULE_NAME in sys.modules
    original = sys.modules.get(_SERVICE_MODULE_NAME)
    monkeypatch.delitem(sys.modules, _SERVICE_MODULE_NAME, raising=False)
    monkeypatch.setitem(sys.modules, _SERVICE_MODULE_NAME, sentinel)
    assert sys.modules[_SERVICE_MODULE_NAME] is sentinel
    monkeypatch.undo()
    if was_present:
        assert sys.modules.get(_SERVICE_MODULE_NAME) is original
    else:
        assert _SERVICE_MODULE_NAME not in sys.modules
