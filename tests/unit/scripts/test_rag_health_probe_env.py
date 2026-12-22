"""``_apply_env`` copies EXACTLY the documented allowlist into ``os.environ``.

WHY (review finding F2): the runner used to copy only the four ``LIGHTRAG_*``
names, so ``SYSTEM_ENCRYPTION_KEY`` never reached ``CredentialManager()`` in
``daemon.services.rag_health_delivery`` (the ari-seat leg could never decrypt
the live Fernet credentials -> always "no bot_token") and the
``ENSEMBLE_NOTIFY_USER_*`` family never reached ``notify_user._resolve_bounds``
(the documented kill-switch was inert).  The fix applies the whole family by
PREFIX and nothing else.

These tests import the runner script by PATH (it is a CLI, not a package).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER = REPO_ROOT / "scripts" / "maintenance" / "rag_health_probe.py"

LIGHTRAG_NAMES = (
    "LIGHTRAG_HOST",
    "LIGHTRAG_API_KEY",
    "LIGHTRAG_WORKSPACE",
    "LIGHTRAG_TIMEOUT",
)

#: The names the fixture scrubs from the AMBIENT environment.
#:
#: The whole ``POSTGRES_*`` family AND ``DATABASE_URL`` — the runner's
#: PRIMARY DSN (the engine builder reads it straight out of the env dict
#: and never exports it).  Scrubbed PER VARIABLE: the ``env -u
#: POSTGRES_*`` glob form is a SILENT NO-OP (bash does not glob env
#: names), so an ambient POSTGRES_HOST would otherwise reach the test and
#: make the "not exported" assertion below false-FAIL.
SCRUBBED_NAMES = (
    "POSTGRES_HOST",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PORT",
    "POSTGRES_PASSWORD",
    "DATABASE_URL",
)


@pytest.fixture(scope="module")
def runner():
    spec = importlib.util.spec_from_file_location("rag_health_probe_under_test", RUNNER)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def clean_env(monkeypatch):
    """No allowlisted name is inherited from the ambient test environment."""
    for name in LIGHTRAG_NAMES + ("SYSTEM_ENCRYPTION_KEY",):
        monkeypatch.delenv(name, raising=False)
    for name in ("ENSEMBLE_NOTIFY_USER_ENABLED", "ENSEMBLE_NOTIFY_USER_CUSTOM_KNOB"):
        monkeypatch.delenv(name, raising=False)
    for name in SCRUBBED_NAMES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def _env_file() -> dict[str, str]:
    return {
        "LIGHTRAG_HOST": "http://rag.invalid:9621",
        "LIGHTRAG_API_KEY": "test-key-not-a-secret",
        "LIGHTRAG_WORKSPACE": "ws",
        "LIGHTRAG_TIMEOUT": "120",
        "SYSTEM_ENCRYPTION_KEY": "test-key-material",
        "ENSEMBLE_NOTIFY_USER_ENABLED": "false",
        "ENSEMBLE_NOTIFY_USER_CUSTOM_KNOB": "7",
        # Not allowlisted: must never be exported by _apply_env.
        "POSTGRES_PASSWORD": "must-not-leak",
        "POSTGRES_HOST": "127.0.0.1",
        "DATABASE_URL": "postgresql://probe:must-not-leak@127.0.0.1:5432/ensemble_dev",
        "UNRELATED_VAR": "nope",
    }


def test_apply_env_exports_lightrag_names(runner, clean_env):
    import os

    runner._apply_env(_env_file())
    for name in LIGHTRAG_NAMES:
        assert os.environ[name] == _env_file()[name], name


def test_apply_env_exports_system_encryption_key(runner, clean_env):
    import os

    runner._apply_env(_env_file())
    assert os.environ["SYSTEM_ENCRYPTION_KEY"] == "test-key-material"


def test_apply_env_exports_the_whole_notify_family_by_prefix(runner, clean_env):
    """A family member NOT hardcoded anywhere is applied too (prefix match)."""
    import os

    runner._apply_env(_env_file())
    assert os.environ["ENSEMBLE_NOTIFY_USER_ENABLED"] == "false"
    assert os.environ["ENSEMBLE_NOTIFY_USER_CUSTOM_KNOB"] == "7"


def test_apply_env_does_not_export_unrelated_vars(runner, clean_env):
    """The env file's values never reach the process environment.

    The assertion is on the VALUE, not on the name's ABSENCE: an ambient
    ``POSTGRES_HOST`` (or ``DATABASE_URL``) in the test environment must
    not false-FAIL here — only the env file's own value being exported
    would be a defect.
    """
    import os

    env = _env_file()
    runner._apply_env(env)
    for name in ("POSTGRES_PASSWORD", "POSTGRES_HOST", "DATABASE_URL"):
        assert os.environ.get(name) != env[name], name
    assert os.environ.get("UNRELATED_VAR") != env["UNRELATED_VAR"]


def test_apply_env_keeps_ambient_as_fallback(runner, clean_env):
    """The env file wins; an ABSENT name leaves the ambient value untouched."""
    import os

    clean_env.setenv("LIGHTRAG_WORKSPACE", "ambient-ws")
    env = _env_file()
    del env["LIGHTRAG_WORKSPACE"]
    runner._apply_env(env)
    assert os.environ["LIGHTRAG_WORKSPACE"] == "ambient-ws"


def test_apply_env_empty_value_does_not_override(runner, clean_env):
    import os

    clean_env.setenv("LIGHTRAG_TIMEOUT", "30")
    env = _env_file()
    env["LIGHTRAG_TIMEOUT"] = ""
    runner._apply_env(env)
    assert os.environ["LIGHTRAG_TIMEOUT"] == "30"


# ---------------------------------------------------------------------------
# The REQUIRED --env-file (the usage contract)
# ---------------------------------------------------------------------------
def test_bare_invocation_without_env_file_exits_2():
    """A bare invocation is a USAGE ERROR: ``--env-file`` is REQUIRED.

    WHY this test exists (the lane's own record claimed "a bare invocation
    exits 2 (test added)" but the reviewer could NOT find it in the tip):
    the CONTRACT is real and must be pinned by a test.

    WHY the contract matters: the runner has NO default env file, and a
    default would be a LIVE-ENV DEFAULT by another name — a proof run
    would silently read the production env (and write the production
    ``notify_audit`` ledger / post to the production ari room).  argparse
    must refuse the invocation BEFORE any file, host or DB is touched.

    The check is a REAL SUBPROCESS: the refusal path is argparse's
    ``SystemExit(2)``, which an in-process call would turn into a raised
    exception rather than an exit status.
    """
    import os
    import subprocess
    import sys

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    proc = subprocess.run(
        [sys.executable, str(RUNNER)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=str(REPO_ROOT),
    )
    assert proc.returncode == 2, (proc.returncode, proc.stderr[-500:])
    assert "--env-file" in proc.stderr, proc.stderr[-500:]
    assert "required" in proc.stderr, proc.stderr[-500:]


def test_bare_invocation_names_the_missing_argument_only():
    """The refusal names ``--env-file`` — not some other flag.

    A usage error that names the WRONG argument is a usage error the
    operator cannot act on, so the message itself is pinned.
    """
    import os
    import subprocess
    import sys

    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    proc = subprocess.run(
        [sys.executable, str(RUNNER)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=str(REPO_ROOT),
    )
    assert proc.returncode == 2, (proc.returncode, proc.stderr[-500:])
    stderr = proc.stderr
    assert "the following arguments are required: --env-file" in stderr, stderr[-500:]


# ---------------------------------------------------------------------------
# The exit-4 projection (a due notice that reached no surface)
# ---------------------------------------------------------------------------
def _receipt(transition, outcomes):
    return {"transition": transition, "delivered": outcomes}


def test_notice_undelivered_when_due_and_no_surface_delivered(runner):
    receipt = _receipt(
        "alert",
        [
            {"surface": "ari-seat", "delivered": False, "captured": False},
            {"surface": "ari-room", "delivered": False, "captured": False},
        ],
    )
    assert runner._notice_undelivered(receipt, capture_only=False) is True


def test_notice_delivered_by_one_surface_is_not_undelivered(runner):
    receipt = _receipt(
        "alert",
        [
            {"surface": "ari-seat", "delivered": True, "captured": False},
            {"surface": "ari-room", "delivered": False, "captured": False},
        ],
    )
    assert runner._notice_undelivered(receipt, capture_only=False) is False


def test_capture_only_always_exits_zero(runner):
    receipt = _receipt(
        "alert",
        [
            {"surface": "ari-seat", "delivered": False, "captured": True},
            {"surface": "ari-room", "delivered": False, "captured": True},
        ],
    )
    assert runner._notice_undelivered(receipt, capture_only=True) is False


def test_no_transition_is_not_undelivered(runner):
    assert runner._notice_undelivered(_receipt("none", []), capture_only=False) is False
