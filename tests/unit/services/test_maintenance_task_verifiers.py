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
    assert (r.error or "").startswith("daemon-env unresolvable")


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


# --- selector precedence pins (caller > check.pid > check.pidfile) ----------


def test_daemon_env_selector_precedence(monkeypatch):
    """run_check resolves EXACTLY one selector, in the pinned order."""
    calls = []

    def fake_resolve(explicit=None, *, pidfile=None, install_root=None):
        calls.append((explicit, pidfile))
        return 99, "explicit", "explicit pid=99"

    monkeypatch.setattr(V, "_resolve_daemon_pid", fake_resolve)
    monkeypatch.setattr(V, "_read_proc_environ", lambda pid: {"OTV_X": "v"})

    base = {"kind": "env_var", "name": "OTV_X", "source": "daemon-env"}
    # caller's daemon_pid wins over BOTH check fields
    V.run_check({**base, "pid": 111, "pidfile": "/tmp/y.pid"}, now_iso="x", daemon_pid=4242)
    assert calls[-1] == (4242, None)
    # check.pid wins over check.pidfile
    V.run_check({**base, "pid": 111, "pidfile": "/tmp/y.pid"}, now_iso="x")
    assert calls[-1] == (111, None)
    # pidfile used only when no pid
    V.run_check({**base, "pidfile": "/tmp/y.pid"}, now_iso="x")
    assert calls[-1] == (None, "/tmp/y.pid")
    # nothing set -> the scan
    V.run_check(dict(base), now_iso="x")
    assert calls[-1] == (None, None)


def test_is_daemon_argv_pins():
    assert V._is_daemon_argv(b"/home/x/current/ensemble-prod\x00") is True
    assert V._is_daemon_argv(b"/home/x/current/ensemble-prod\x00--flag") is True
    assert V._is_daemon_argv(b"/bin/sh\x00-c\x00echo ensemble-prod") is False
    assert V._is_daemon_argv(b"/bin/bash\x00/home/x/launcher.sh") is False
    assert V._is_daemon_argv(b"/tmp/not-ensemble-prod-x\x00") is False


def test_resolver_tree_root_and_rejections(monkeypatch):
    """PPID collapse + the explicit/pidfile rejection pins."""
    import io

    real_open = open

    cmdlines = {
        1: b"/home/a/current/ensemble-prod\x00",
        2: b"/home/a/current/ensemble-prod\x00",  # child of 1
        3: b"/home/b/current/ensemble-prod\x00",
        4: b"/home/b/current/ensemble-prod\x00",  # child of 3
    }

    def fake_open(path, *a, **k):
        if path == "/proc/1/stat":
            return io.StringIO("1 (daemon) S 0 1 1 0 -1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n")
        if path == "/proc/2/stat":
            return io.StringIO("2 (daemon) S 1 1 1 0 -1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n")
        if path == "/proc/3/stat":
            return io.StringIO("3 (daemon) S 0 1 1 0 -1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n")
        if path == "/proc/4/stat":
            return io.StringIO("4 (daemon) S 3 1 1 0 -1 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0\n")
        if str(path).endswith("/cmdline") and any(
            f"/proc/{p}/cmdline" == str(path) for p in cmdlines
        ):
            pid = int(str(path).split("/")[2])
            return io.BytesIO(cmdlines[pid])
        return real_open(path, *a, **k)

    monkeypatch.setattr(V.os, "listdir", lambda p: [str(x) for x in cmdlines] if p == "/proc" else __import__("os").listdir(p))
    monkeypatch.setattr("builtins.open", fake_open)

    # two tree roots survive the PPID collapse -> unresolvable, ALL 4 named
    pid, mode, detail = V._resolve_daemon_pid()
    assert pid is None and mode == "unresolvable"
    for p in (1, 2, 3, 4):
        assert f"pid={p}" in detail

    # install_root isolates one tree; the PPID collapse picks the root
    pid, mode, detail = V._resolve_daemon_pid(install_root="/home/a")
    assert (pid, mode) == (1, "scanned")
    assert "tree-root" in detail


# --- ini checks (fence 3) ---------------------------------------------------


def test_ini_key_present_matches_expected():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("[Journal]\nSystemMaxUse=1G\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "1G"},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == "1G"
    assert r.kind == "ini"
    assert r.source == path


def test_ini_trap_commented_assignment_is_not_an_assignment():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("#SystemMaxUse=\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "1G"},
        now_iso="x",
    )
    assert r.ok is False
    assert r.observed == "absent"


def test_ini_semicolon_comment_is_skipped():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write(";SystemMaxUse=1G\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse"},
        now_iso="x",
    )
    assert r.ok is False
    assert r.observed == "absent"


def test_ini_section_scoping():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("[Journal]\nSystemMaxUse=1G\n[Other]\nSystemMaxUse=2G\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "1G"},
        now_iso="x",
    )
    assert r.ok is True
    # without a section: only the pre-section (global) scope is read
    r2 = V.run_check(
        {"kind": "ini", "path": path, "key": "SystemMaxUse"}, now_iso="x"
    )
    assert r2.ok is False
    assert r2.observed == "absent"


def test_ini_last_assignment_wins():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("[Journal]\nSystemMaxUse=1G\nSystemMaxUse=2G\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "2G"},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == "2G"


def test_ini_quotes_stripped():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write('[Journal]\nSystemMaxUse="1G"\n')
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "1G"},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == "1G"


def test_ini_splits_on_first_equals():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("[Journal]\nSystemMaxUse=a=b\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "a=b"},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == "a=b"


def test_ini_expected_present_false():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("[Journal]\nSystemMaxUse=1G\n")
    # absent key -> ok
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "Missing", "expected_present": False},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == "absent"
    # present key -> not ok
    r2 = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected_present": False},
        now_iso="x",
    )
    assert r2.ok is False


def test_ini_missing_file():
    d = _tmpdir()
    path = os.path.join(d, "nope.conf")
    r = V.run_check({"kind": "ini", "path": path, "key": "k", "expected": "v"}, now_iso="x")
    assert r.ok is False
    assert r.error is not None
    assert "not found" in r.error


def test_ini_secret_named_key_masked():
    d = _tmpdir()
    path = os.path.join(d, "s.conf")
    with open(path, "w") as f:
        f.write("[Section]\nPassword=hunter2\n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Section", "key": "Password", "expected": "hunter2"},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == {"present": True}


def test_ini_global_scope_only():
    d = _tmpdir()
    path = os.path.join(d, "g.conf")
    with open(path, "w") as f:
        f.write("Foo=bar\n[Journal]\nSystemMaxUse=1G\n")
    r = V.run_check({"kind": "ini", "path": path, "key": "Foo", "expected": "bar"}, now_iso="x")
    assert r.ok is True
    r2 = V.run_check({"kind": "ini", "path": path, "key": "Foo", "section": "Journal"}, now_iso="x")
    assert r2.ok is False
    assert r2.observed == "absent"


def test_ini_expected_as_stripped_string():
    d = _tmpdir()
    path = os.path.join(d, "j.conf")
    with open(path, "w") as f:
        f.write("[Journal]\nSystemMaxUse= 1G \n")
    r = V.run_check(
        {"kind": "ini", "path": path, "section": "Journal", "key": "SystemMaxUse", "expected": "1G"},
        now_iso="x",
    )
    assert r.ok is True
    assert r.observed == "1G"
