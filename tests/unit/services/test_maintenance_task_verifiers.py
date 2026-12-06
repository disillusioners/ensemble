"""Verifier tests for maintenance_task_verifiers."""

from __future__ import annotations

import json
import os
import tempfile

from daemon.services import maintenance_task_verifiers as V


def _tmpdir():
    return tempfile.mkdtemp(prefix="otv-")


def test_json_key_missing_file():
    d = _tmpdir()
    path = os.path.join(d, "nope.json")
    r = V.run_check({"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}, now_iso="2026-01-01T00:00:00+00:00")
    assert r.ok is False
    assert r.error is not None


def test_json_key_present():
    d = _tmpdir()
    path = os.path.join(d, "c.json")
    with open(path, "w") as f:
        json.dump({"idleTimeout": "7200000"}, f)
    r = V.run_check({"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}, now_iso="x")
    assert r.ok is True


def test_json_key_expected_present_false_absent():
    d = _tmpdir()
    path = os.path.join(d, "c.json")
    with open(path, "w") as f:
        json.dump({"other": 1}, f)
    r = V.run_check({"kind": "json_key", "path": path, "key": "idleTimeout", "expected_present": False}, now_iso="x")
    assert r.ok is True


def test_json_key_int_coercion():
    d = _tmpdir()
    path = os.path.join(d, "c.json")
    with open(path, "w") as f:
        json.dump({"idleTimeout": 7200000}, f)
    r = V.run_check({"kind": "json_key", "path": path, "key": "idleTimeout", "expected": 7200000}, now_iso="x")
    assert r.ok is True


def test_env_var_process_env_present_absent():
    os.environ["OTV_TEST_VAR"] = "hello"
    try:
        r = V.run_check({"kind": "env_var", "name": "OTV_TEST_VAR", "source": "process-env", "expected": "hello"}, now_iso="x")
        assert r.ok is True
        r2 = V.run_check({"kind": "env_var", "name": "OTV_NOPE_VAR", "source": "process-env", "expected_present": True}, now_iso="x")
        assert r2.ok is False
    finally:
        del os.environ["OTV_TEST_VAR"]


def test_env_var_daemon_env_explicit_pid():
    # Treat the current process as a daemon via the argv helper, so the
    # explicit pid path exercises a successful /proc read.
    orig = V._is_daemon_argv
    V._is_daemon_argv = lambda c: True
    try:
        pid = os.getpid()
        r = V.run_check({"kind": "env_var", "name": "PATH", "source": "daemon-env", "expected_present": True}, now_iso="x", daemon_pid=pid)
        assert r.ok is True
        assert "proc-environ" in r.source or "pid=" in r.source
        assert "(explicit)" in r.source
    finally:
        V._is_daemon_argv = orig


def test_env_var_daemon_env_no_daemon():
    # Force unresolvable by monkeypatching /proc scan: use a pid that doesn't exist and not self-daemon.
    # Pass explicit None and ensure no ensemble-prod process; scanning current process cmdline doesn't contain ensemble-prod.
    r = V.run_check({"kind": "env_var", "name": "FOO", "source": "daemon-env", "expected_present": True}, now_iso="x")
    # In test environment, no ensemble-prod process and this process isn't daemon binary => unresolvable.
    assert r.ok is False
    assert "unresolvable" in (r.error or "")


def test_json_key_write_create_preserve_idempotent():
    d = _tmpdir()
    path = os.path.join(d, "sub", "c.json")
    # create
    ok, src, err = V.apply_change({"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"}, now_iso="x")
    assert ok is True and err is None
    with open(path) as f:
        data = json.load(f)
    assert data == {"idleTimeout": "7200000"}
    # sibling preservation
    with open(path, "w") as f:
        json.dump({"sibling": 42, "idleTimeout": "7200000"}, f)
    ok2, _, _ = V.apply_change({"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"}, now_iso="x")
    assert ok2 is True
    # file content unchanged (idempotent no-op)
    with open(path) as f:
        assert json.load(f) == {"sibling": 42, "idleTimeout": "7200000"}
    # now change value
    ok3, _, _ = V.apply_change({"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "999"}, now_iso="x")
    assert ok3 is True
    with open(path) as f:
        data = json.load(f)
    assert data == {"sibling": 42, "idleTimeout": "999"}


def test_secret_marker():
    d = _tmpdir()
    path = os.path.join(d, "s.json")
    with open(path, "w") as f:
        json.dump({"password": "hunter2"}, f)
    r = V.run_check({"kind": "json_key", "path": path, "key": "password", "expected": "hunter2"}, now_iso="x")
    assert r.ok is True
    assert r.observed == {"present": True}
    # absent case
    path2 = os.path.join(d, "s2.json")
    with open(path2, "w") as f:
        json.dump({"other": 1}, f)
    r2 = V.run_check({"kind": "json_key", "path": path2, "key": "password", "expected_present": True}, now_iso="x")
    assert r2.observed == {"present": False}
