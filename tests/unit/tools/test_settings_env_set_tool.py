"""Unit tests for the ``settings_env_set`` tool (Part 3b) — the agent-facing
env-write surface.

THE GATE ORDER IS THE FENCE (plan §4 Part 3b, council C2-cond-1):
``target_env`` is enum-checked FIRST (before ANY env read), then the
Empress_Lovely_Care flag, then the reason, then the write.

THE FAKE_HOME FENCE (plan R4): every test runs under a ``mktemp -d``
FAKE_HOME with the install-root resolver patched to the fake root, and
an escape guard asserts the resolved env path is INSIDE the fake root
BEFORE any write.

Coverage:
* ``invalid-target-env`` is returned BEFORE any env read (the service is
  patched to raise if it is called at all);
* ``env-marker-absent`` and ``env-self-match`` are refused;
* flag OFF / unreadable ⇒ refusal, and NO file is touched;
* the reason stays required;
* the success path writes the file, reports the honest outcome, and asks
  for the SEPARATE restart verb;
* the registration: the name is in BOTH name sets, the tool is in the
  privileged ``settings`` category, and the privileged-category count is
  UNCHANGED (25).

COUNTER-MUTATION: moving the enum gate AFTER the flag read REDs the
"before any env read" case; dropping ``settings_env_set`` from either
name set REDs the registration case.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import daemon.tools.upgrade_tools as ut
from daemon.services import empress_lovely_care
from daemon.services.env_write_service import ALLOWLIST
from daemon.tools._tool_registry import (
    DYNAMIC_TOOL_NAMES,
    KNOWN_TOOL_NAMES,
    PRIVILEGED_TOOL_CATEGORIES,
)

ALLOWED_KEY = ALLOWLIST[0]
INSTANCE_ID = "inst-settings-env-set-1"


# ── fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _no_ambient_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """The mixed-case env var is outside the conftest prefix scrub — the
    lane fences it per module (plan F1.10/Y6)."""
    monkeypatch.delenv("Empress_Lovely_Care", raising=False)


@pytest.fixture
def fake_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A FAKE install root inside a FAKE_HOME + the resolver patch."""
    home = tmp_path / "fake-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    root = home / "agents-ensemble"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ut, "_resolve_install_dir", lambda self_env: root)
    return root


def _escape_guard(root: Path) -> None:
    """The escape guard — the resolved env path MUST be inside the fake root."""
    resolved = (root / ".env").resolve()
    assert resolved.is_relative_to(root.resolve()), (
        f"ESCAPE GUARD: {resolved} is OUTSIDE the fake install root {root}"
    )


class _AgentRow:
    """A minimal instance row — ``agent_id`` is a STRING (the house shape
    the actor resolver reads)."""

    agent_id = "ari"


def _manager() -> MagicMock:
    """A manager stub whose instance repository yields a string agent id."""
    mgr = MagicMock(name="InstanceManager")
    repo = MagicMock(name="instance_repo")
    repo.get = MagicMock(return_value=_AgentRow())
    mgr._instance_repository = repo
    return mgr


def _tool():
    from daemon.tools.settings_tools import create_settings_tools

    tools = {t.name: t for t in create_settings_tools(_manager(), INSTANCE_ID)}
    return tools["settings_env_set"]


async def _call(**kwargs):
    tool = _tool()
    params = {
        "key": ALLOWED_KEY,
        "value": "/home/nea/ensemble-src",
        "reason": "point the stage tree at the canonical checkout",
        "target_env": "live",
    }
    params.update(kwargs)
    return await tool.ainvoke(params)


def _reason(out: str) -> str | None:
    match = re.search(r"REFUSED — reason=([a-z0-9-]+)", out)
    return match.group(1) if match else None


def _arm(monkeypatch: pytest.MonkeyPatch, source: str = "db") -> None:
    """Arm the flag for the call (the cached state is the read path)."""
    monkeypatch.setattr(
        empress_lovely_care,
        "cached_flag_state",
        lambda: empress_lovely_care.FlagState(True, source, "resolved"),
    )


# ── the gate order ────────────────────────────────────────────────────────


class TestGateOrder:
    async def test_the_target_env_enum_is_checked_before_any_env_read(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``invalid-target-env`` fires FIRST — the service is patched to
        RAISE if it is reached at all."""
        from daemon.services import env_write_service

        def _boom(*_args, **_kwargs):
            raise AssertionError("the env-write service was reached")

        monkeypatch.setattr(env_write_service, "write_env_key", _boom)
        out = await _call(target_env="not-an-env")
        assert _reason(out) == "invalid-target-env"
        assert not (fake_install / ".env").exists()

    async def test_an_unresolved_self_marker_is_refused(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ut, "_self_env_marker", lambda: None)
        out = await _call()
        assert _reason(out) == "env-marker-absent"
        assert not (fake_install / ".env").exists()

    async def test_a_cross_env_target_is_refused(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        out = await _call(target_env="demo")
        assert _reason(out) == "env-self-match"
        assert not (fake_install / ".env").exists()


# ── the flag gate ─────────────────────────────────────────────────────────


class TestFlagGate:
    async def test_the_flag_off_refuses_and_touches_nothing(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        monkeypatch.setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "default", "resolved"),
        )
        out = await _call()
        assert _reason(out) == "empress-lovely-care-off"
        assert not (fake_install / ".env").exists()

    async def test_an_unreadable_flag_refuses(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        monkeypatch.setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "unreadable", "RuntimeError"),
        )
        out = await _call()
        assert _reason(out) == "empress-lovely-care-unreadable"
        assert not (fake_install / ".env").exists()

    async def test_a_cold_cache_awaits_the_async_read(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A cold cache (``detail == "cold"``) resolves through the async
        per-consult read."""
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        monkeypatch.setattr(
            empress_lovely_care,
            "cached_flag_state",
            lambda: empress_lovely_care.FlagState(False, "unreadable", "cold"),
        )

        async def _armed():
            return empress_lovely_care.FlagState(True, "env", "resolved")

        monkeypatch.setattr(empress_lovely_care, "is_empress_lovely_care_enabled", _armed)
        _escape_guard(fake_install)
        out = await _call()
        assert json.loads(out)["ok"] is True

    async def test_the_reason_is_required(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        _arm(monkeypatch)
        out = await _call(reason="ab")
        assert _reason(out) == "reason-required"
        assert not (fake_install / ".env").exists()


# ── the success path ──────────────────────────────────────────────────────


class TestSuccessPath:
    async def test_the_write_lands_and_the_response_is_honest(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        _arm(monkeypatch)
        _escape_guard(fake_install)
        out = await _call()
        payload = json.loads(out)
        assert payload["ok"] is True
        assert payload["key"] == ALLOWED_KEY
        assert payload["after"] == "/home/nea/ensemble-src"
        assert payload["restart_required"] is True
        assert payload["applies_at"] == "next daemon restart"
        assert payload["live"] is False
        assert "system_restart" in payload["note"]
        # The FIRST sentence of the note is STATUS-CONDITIONAL: a clean
        # write may claim the 0600 atomic rewrite; the landed-but-
        # cleanup-failed write may NOT (that is the exact claim the
        # operator must be able to check).
        assert "rewritten atomically at mode 0600" in payload["note"]
        assert "the write landed" not in payload["note"]
        env_file = fake_install / ".env"
        assert env_file.read_text(encoding="utf-8") == (
            f"{ALLOWED_KEY}=/home/nea/ensemble-src\n"
        )

    async def test_a_cleanup_failed_write_does_not_claim_the_file_was_rewritten(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A write that LANDED but whose post-write chmod/fsync failed is
        NOT a clean success (``env-write-applied-cleanup-failed``): the
        note must NOT claim the 0600 atomic rewrite, and the marker line
        must LEAD the rendered output."""
        from daemon.services import env_write_service
        from daemon.services.env_write_service import EnvWriteOutcome

        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        _arm(monkeypatch)

        def _cleanup_failed(*_args, **_kwargs):
            return EnvWriteOutcome(
                ok=True,
                status=env_write_service.STATUS_APPLIED_CLEANUP_FAILED,
                key=ALLOWED_KEY,
                before=None,
                after="/home/nea/ensemble-src",
                restart_required=True,
                env_path=str(fake_install / ".env"),
                detail="chmod failed after replace",
            )

        monkeypatch.setattr(
            env_write_service, "write_env_key", _cleanup_failed
        )
        out = await _call()
        marker = (
            "NOTE: env-write-applied-cleanup-failed — "
            "chmod failed after replace\n"
        )
        assert out.startswith(marker)
        payload = json.loads(out[len(marker):])
        note = payload["note"]
        # The reviewed wording is quoted in lower case in the review
        # notes; the note's sentence is capitalized — compare the
        # case-insensitively so the assertion pins the WORDING, not the
        # sentence-initial capitalization.
        assert (
            "the write landed; the post-write chmod/fsync failed — "
            "verify the .env mode (expected 0600)"
        ) in note.lower()
        assert "rewritten atomically" not in note
        assert payload["status"] == "env-write-applied-cleanup-failed"
        assert payload["detail"] == "chmod failed after replace"
        assert payload["ok"] is True

    async def test_a_non_allow_listed_key_is_refused_by_the_write_path(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        _arm(monkeypatch)
        out = await _call(key="OPENAI_API_KEY", value="sk-live")
        assert _reason(out) == "env-key-not-allowlisted"
        assert not (fake_install / ".env").exists()

    async def test_the_empress_flag_key_is_refused(
        self, fake_install: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ENSEMBLE_SELF_ENV", "live")
        _arm(monkeypatch)
        out = await _call(key="Empress_Lovely_Care", value="true")
        assert _reason(out) == "env-key-not-allowlisted"
        assert not (fake_install / ".env").exists()


# ── the registration ──────────────────────────────────────────────────────


class TestRegistration:
    def test_the_name_is_in_both_name_sets(self) -> None:
        assert "settings_env_set" in DYNAMIC_TOOL_NAMES
        assert "settings_env_set" in KNOWN_TOOL_NAMES

    def test_the_tool_rides_the_existing_privileged_settings_category(self) -> None:
        from daemon.tools.settings_tools import create_settings_tools

        tools = {t.name: t for t in create_settings_tools(None, INSTANCE_ID)}
        assert "settings_env_set" in tools
        tool = tools["settings_env_set"]
        assert tool._tool_category == "settings"
        assert "settings" in PRIVILEGED_TOOL_CATEGORIES
        assert hasattr(tool, "_full_doc_")

    def test_the_privileged_category_count_is_unchanged(self) -> None:
        """NO new privileged category — the count stays 25."""
        assert len(PRIVILEGED_TOOL_CATEGORIES) == 25
