import asyncio
import sys
import types
from pathlib import Path

import pytest

# Install a fake interactive service module so the lazy import resolves.
fake_mod = types.ModuleType("daemon.services.live_view_interactive_service")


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


fake_mod.LiveViewInteractiveService = FakeService
fake_mod.LiveViewInteractiveError = FakeInteractiveError
sys.modules["daemon.services.live_view_interactive_service"] = fake_mod

from daemon.config import LiveViewsConfig, LiveViewsRootConfig
from daemon.services.live_views import LiveViewsService
from daemon.services.view_passcode_service import ViewPasscodeCipher, ViewPasscodeService
from daemon.tools.live_view_qa import create_live_view_qa_tools
from daemon.tools.views_auth import VIEW_QA_AGENTS, _is_views_authorized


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
def manager(live_views_service, passcode_service):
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
