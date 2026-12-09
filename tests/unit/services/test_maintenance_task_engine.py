"""Engine tests for maintenance_task_engine (fake repo, no DB)."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone

import pytest

from daemon.services import maintenance_task_engine as E


class FakeRepo:
    def __init__(self):
        self.rows = {}  # (task_id, window_key) -> dict
        self._mutating_calls = []
        self.prune_calls = []

    def _key(self, task_id, window_key):
        return (task_id, window_key)

    def get_row(self, task_id, window_key):
        return self.rows.get((task_id, window_key))

    def list_rows(self, task_id=None):
        out = []
        for (tid, wk), r in self.rows.items():
            if task_id is not None and tid != task_id:
                continue
            out.append(dict(r))
        return out

    def upsert(self, **kwargs):
        self._mutating_calls.append(("upsert", kwargs))
        task_id = kwargs["task_id"]
        window_key = kwargs["window_key"]
        existing = self.rows.get((task_id, window_key))
        # mirror repo semantics: None keeps stored
        if existing is None:
            row = {
                "task_id": task_id,
                "window_key": window_key,
                "task_type": kwargs["task_type"],
                "status": kwargs["status"],
                "attempts": kwargs.get("attempts") if kwargs.get("attempts") is not None else 0,
                "first_attempted_at": kwargs.get("first_attempted_at"),
                "last_attempted_at": kwargs.get("last_attempted_at"),
                "completed_at": kwargs.get("completed_at"),
                "last_error": kwargs.get("last_error"),
                "evidence": kwargs.get("evidence"),
                "evidence_json": kwargs.get("evidence"),
                "created_at": kwargs.get("now_iso"),
                "updated_at": kwargs.get("now_iso"),
            }
            self.rows[(task_id, window_key)] = row
        else:
            r = dict(existing)
            r["task_type"] = kwargs["task_type"]
            r["status"] = kwargs["status"]
            if kwargs.get("attempts") is not None:
                r["attempts"] = kwargs["attempts"]
            if kwargs.get("first_attempted_at") is not None:
                r["first_attempted_at"] = kwargs["first_attempted_at"]
            if kwargs.get("last_attempted_at") is not None:
                r["last_attempted_at"] = kwargs["last_attempted_at"]
            if kwargs.get("completed_at") is not None:
                r["completed_at"] = kwargs["completed_at"]
            if kwargs.get("last_error") is not None:
                r["last_error"] = kwargs["last_error"]
            if kwargs.get("evidence") is not None:
                r["evidence"] = kwargs["evidence"]
                r["evidence_json"] = kwargs["evidence"]
            r["updated_at"] = kwargs.get("now_iso")
            self.rows[(task_id, window_key)] = r

    def latest_success(self, task_id):
        cands = [r for (tid, wk), r in self.rows.items() if tid == task_id and r.get("status") == "done" and r.get("completed_at")]
        if not cands:
            return None
        cands.sort(key=lambda r: r.get("completed_at") or "")
        r = cands[-1]
        return dict(r)

    def prune(self, *, keep_windows, now_iso):
        self.prune_calls.append((keep_windows, now_iso))
        return 7

    def count(self):
        return len(self.rows)


def _now():
    return "2026-12-06T00:00:00+00:00"


def _task_json(tmpdir, value="7200000", present=True):
    path = os.path.join(tmpdir, "c.json")
    if present:
        with open(path, "w") as f:
            json.dump({"idleTimeout": value}, f)
    return path


def test_plan_readonly_raises_on_mutation():
    repo = FakeRepo()
    # repo that raises on mutating calls
    class RaisingRepo(FakeRepo):
        def upsert(self, **kw):
            raise RuntimeError("upsert called")
        def prune(self, **kw):
            raise RuntimeError("prune called")
    r = RaisingRepo()
    tasks = [{"id": "t1", "type": "run-once", "checks": [{"kind": "json_key", "path": "/tmp/x", "key": "k", "expected": "v"}]}]
    decisions = E.plan(tasks, r, now_iso=_now())
    assert isinstance(decisions, list)


def test_done_never_reselected():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = _task_json(tmpdir)
    tasks = [{"id": "t1", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    # seed done row
    repo.rows[("t1", "once")] = {"task_id": "t1", "window_key": "once", "task_type": "run-once", "status": "done", "attempts": 1, "completed_at": _now(), "last_error": None, "evidence": {}, "first_attempted_at": _now(), "last_attempted_at": _now(), "created_at": _now(), "updated_at": _now()}
    decisions = E.plan(tasks, repo, now_iso=_now())
    assert decisions[0].selected is False
    assert decisions[0].reason == "verified-done"
    # run() no apply, row untouched
    before = dict(repo.rows[("t1", "once")])
    outcomes = E.run(tasks, repo, now_iso=_now())
    assert repo.rows[("t1", "once")] == before
    # spy: no upsert
    assert not [c for c in repo._mutating_calls if c[0] == "upsert"]


def test_failed_not_done():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "missing.json")  # absent
    tasks = [{"id": "t2", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    outcomes = E.run(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "failed"
    row = repo.get_row("t2", "once")
    assert row["completed_at"] is None
    assert row["last_error"]


def test_failed_checkconfig_not_silenced():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "missing.json")
    tasks = [{"id": "t3", "type": "check-config", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    outcomes = E.run(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "failed"
    # next plan still selects it
    decisions = E.plan(tasks, repo, now_iso=_now())
    assert decisions[0].selected is True


def test_attempts_bound():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "missing.json")
    tasks = [{"id": "t4", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    # failed row with attempts == MAX
    repo.rows[("t4", "once")] = {"task_id": "t4", "window_key": "once", "task_type": "run-once", "status": "failed", "attempts": E.MAX_RUN_ONCE_ATTEMPTS, "completed_at": None, "last_error": "x", "evidence": {}, "first_attempted_at": _now(), "last_attempted_at": _now(), "created_at": _now(), "updated_at": _now()}
    decisions = E.plan(tasks, repo, now_iso=_now())
    assert decisions[0].selected is False
    assert decisions[0].reason == "retry-exhausted"
    assert decisions[0].next_action == "escalate"


def test_verify_first_no_apply():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = _task_json(tmpdir)
    apply_spy = {"n": 0}
    orig_apply = None
    import daemon.services.maintenance_task_verifiers as V
    orig = V.apply_change
    def spy(*a, **k):
        apply_spy["n"] += 1
        return orig(*a, **k)
    V.apply_change = spy
    E.apply_change = spy if hasattr(E, "apply_change") else spy
    # engine imports apply_change lazily from verifiers, so patch there is enough
    tasks = [{"id": "t5", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}],
              "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "999"}}]
    outcomes = E.run(tasks, repo, now_iso=_now())
    V.apply_change = orig
    assert outcomes[0].status == "done"
    assert apply_spy["n"] == 0
    # value unchanged
    with open(path) as f:
        assert json.load(f)["idleTimeout"] == "7200000"


def test_apply_then_verify_success():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "c.json")
    # file missing initially -> check fails -> apply creates it
    tasks = [{"id": "t6", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}],
              "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"}}]
    outcomes = E.run(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "done"
    with open(path) as f:
        assert json.load(f)["idleTimeout"] == "7200000"


def test_apply_then_verify_failure():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "c.json")
    with open(path, "w") as f:
        json.dump({"idleTimeout": "wrong"}, f)
    # apply writes 7200000 but check expected 999 -> still fails
    tasks = [{"id": "t7", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "999"}],
              "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"}}]
    outcomes = E.run(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "failed"


def test_seed_all_pass():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = _task_json(tmpdir)
    tasks = [{"id": "s1", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    outcomes = E.seed(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "done"
    row = repo.get_row("s1", "once")
    assert row["status"] == "done"
    assert row["completed_at"] == _now()


def test_seed_failing():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "missing.json")
    tasks = [{"id": "s2", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    outcomes = E.seed(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "unverified"
    row = repo.get_row("s2", "once")
    assert row["status"] == "unverified"
    assert row["status"] != "done"
    assert row["status"] != "failed"


def test_seed_preserves_done():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "missing.json")
    repo.rows[("s3", "once")] = {"task_id": "s3", "window_key": "once", "task_type": "run-once", "status": "done", "attempts": 1, "completed_at": _now(), "last_error": None, "evidence": {}, "first_attempted_at": _now(), "last_attempted_at": _now(), "created_at": _now(), "updated_at": _now()}
    tasks = [{"id": "s3", "type": "run-once", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    outcomes = E.seed(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "done"
    assert repo.get_row("s3", "once")["status"] == "done"


def test_seed_preserves_failed():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "missing.json")
    repo.rows[("s4", "once")] = {"task_id": "s4", "window_key": "once", "task_type": "run-once", "status": "failed", "attempts": 1, "completed_at": None, "last_error": "x", "evidence": {}, "first_attempted_at": _now(), "last_attempted_at": _now(), "created_at": _now(), "updated_at": _now()}
    tasks = [{"id": "s4", "type": "run-once", "checks": [{"kind": "json_key", "path": os.path.join(tmpdir, "nope.json"), "key": "k", "expected": "v"}]}]
    outcomes = E.seed(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "failed"
    assert repo.get_row("s4", "once")["status"] == "failed"


def test_prune_delegates():
    repo = FakeRepo()
    tasks = []
    ret = E.prune(tasks, repo, now_iso=_now(), keep_windows=5)
    assert ret == 7
    assert repo.prune_calls == [(5, _now())]


def test_check_config_age():
    repo = FakeRepo()
    tmpdir = tempfile.mkdtemp()
    path = _task_json(tmpdir)
    tasks = [{"id": "c1", "type": "check-config", "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}]}]
    # never checked -> selected
    decisions = E.plan(tasks, repo, now_iso=_now())
    assert decisions[0].selected is True
    assert decisions[0].reason == "never-checked"
    # run -> done
    outcomes = E.run(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "done"
    # recently checked -> not selected
    decisions2 = E.plan(tasks, repo, now_iso=_now())
    assert decisions2[0].selected is False
    assert decisions2[0].reason == "checked-recently"


# ── E1: a dry run is a dry run (plan mode mutates NOTHING) ────────────────


def _spy_apply(monkeypatch):
    """Patch the verifiers' apply_change with a spy that counts calls."""
    import daemon.services.maintenance_task_verifiers as V

    calls = []
    orig = V.apply_change

    def spy(*a, **k):
        calls.append((a, k))
        return orig(*a, **k)

    monkeypatch.setattr(V, "apply_change", spy)
    return calls


def test_dry_run_withholds_apply_and_records_nothing(monkeypatch):
    """A failing check WITH an apply block: dry run must NOT apply."""
    repo = FakeRepo()
    calls = _spy_apply(monkeypatch)
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "c.json")  # missing -> the check FAILS
    tasks = [{
        "id": "d1", "type": "run-once",
        "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}],
        "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"},
    }]
    outcomes = E.run(tasks, repo, now_iso=_now(), dry_run=True)
    # the apply was NEVER performed
    assert calls == []
    # the filesystem was NOT touched
    assert os.path.exists(path) is False
    # the repo records NO upsert
    assert repo._mutating_calls == []
    assert repo.rows == {}
    # the outcome is honest: not 'done', and it says the apply was withheld
    outcome = outcomes[0]
    assert outcome.status != "done"
    assert outcome.reason == "dry-run"
    assert "apply withheld" in outcome.detail
    assert "check failed" in outcome.detail


def test_dry_run_passing_task_no_apply_no_upsert(monkeypatch):
    """An already-passing task: dry run applies nothing and records nothing."""
    repo = FakeRepo()
    calls = _spy_apply(monkeypatch)
    tmpdir = tempfile.mkdtemp()
    path = _task_json(tmpdir)  # present and correct -> the check PASSES
    tasks = [{
        "id": "d2", "type": "run-once",
        "checks": [{"kind": "json_key", "path": path, "key": "idleTimeout", "expected": "7200000"}],
        "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "999"},
    }]
    outcomes = E.run(tasks, repo, now_iso=_now(), dry_run=True)
    assert calls == []
    assert repo._mutating_calls == []
    assert repo.rows == {}
    outcome = outcomes[0]
    assert outcome.status != "done"
    assert outcome.reason == "dry-run"
    assert "apply withheld" in outcome.detail
    # the file is untouched
    with open(path) as f:
        assert json.load(f)["idleTimeout"] == "7200000"


def test_dry_run_no_checks_is_not_done(monkeypatch):
    """Dry run + a task with no checks: nothing applied, nothing 'done'."""
    repo = FakeRepo()
    calls = _spy_apply(monkeypatch)
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "c.json")
    tasks = [{
        "id": "d3", "type": "run-once",
        "checks": [],
        "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"},
    }]
    outcomes = E.run(tasks, repo, now_iso=_now(), dry_run=True)
    assert calls == []
    assert repo._mutating_calls == []
    outcome = outcomes[0]
    assert outcome.status != "done"
    assert outcome.reason == "dry-run"
    assert "no checks" in outcome.detail


# ── E2: a task with NO checks is never 'done' (nothing was verified) ──────


def test_run_task_with_no_checks_is_not_done(monkeypatch):
    """Zero checks -> nothing verified -> never 'done'."""
    repo = FakeRepo()
    calls = _spy_apply(monkeypatch)
    tmpdir = tempfile.mkdtemp()
    path = os.path.join(tmpdir, "c.json")
    tasks = [{
        "id": "n1", "type": "run-once",
        "checks": [],
        "apply": {"kind": "json_key_write", "path": path, "key": "idleTimeout", "value": "7200000"},
    }]
    outcomes = E.run(tasks, repo, now_iso=_now())
    outcome = outcomes[0]
    assert outcome.status != "done"
    assert outcome.status == "failed"
    assert "no checks" in outcome.detail
    # no apply was attempted: there was nothing to prove broken
    assert calls == []
    assert os.path.exists(path) is False
    # the recorded row is NOT done
    row = repo.get_row("n1", "once")
    assert row is not None
    assert row["status"] != "done"
    assert row["status"] == "failed"
    assert row["completed_at"] is None
    assert "no checks" in row["last_error"]


def test_seed_task_with_no_checks_is_not_done():
    """Zero checks -> the seed registers 'unverified', never 'done'."""
    repo = FakeRepo()
    tasks = [{"id": "n2", "type": "run-once", "checks": []}]
    outcomes = E.seed(tasks, repo, now_iso=_now())
    outcome = outcomes[0]
    assert outcome.status != "done"
    assert outcome.status == "unverified"
    assert "no checks" in outcome.detail
    row = repo.get_row("n2", "once")
    assert row is not None
    assert row["status"] != "done"
    assert row["status"] == "unverified"
    assert row["completed_at"] is None
    assert "no checks" in row["last_error"]


def test_check_task_with_no_checks_is_not_done():
    """Zero checks -> the single-task check reports 'failed', never 'done'."""
    outcome = E.check_task({"id": "n3", "type": "run-once", "checks": []}, now_iso=_now())
    assert outcome.status != "done"
    assert outcome.status == "failed"
    assert "no checks" in outcome.detail


def test_seed_never_downgrades_done_even_with_no_checks():
    """The never-downgrade rule still holds for a zero-check task."""
    repo = FakeRepo()
    repo.rows[("n4", "once")] = {
        "task_id": "n4", "window_key": "once", "task_type": "run-once", "status": "done",
        "attempts": 1, "completed_at": _now(), "last_error": None, "evidence": {},
        "first_attempted_at": _now(), "last_attempted_at": _now(),
        "created_at": _now(), "updated_at": _now(),
    }
    tasks = [{"id": "n4", "type": "run-once", "checks": []}]
    outcomes = E.seed(tasks, repo, now_iso=_now())
    assert outcomes[0].status == "done"
    assert repo.get_row("n4", "once")["status"] == "done"


# --- daemon_pid forwarding + selector precedence pins (F1 fix round 2) ------


def _spy_run_check(monkeypatch, seen_pids):
    """Patch the verifier's run_check (the module the engine lazily
    imports it from) with a spy that always passes."""
    from types import SimpleNamespace

    import daemon.services.maintenance_task_verifiers as V

    def fake_run_check(check, *, now_iso="", daemon_pid=None):
        seen_pids.append(daemon_pid)
        return SimpleNamespace(
            ok=True, kind=check.get("kind"), target="", observed="",
            source="", error=None,
        )

    monkeypatch.setattr(V, "run_check", fake_run_check)


def test_run_forwards_daemon_pid_to_every_check(monkeypatch):
    seen = []
    _spy_run_check(monkeypatch, seen)
    repo = FakeRepo()
    tasks = [{
        "id": "t-pid-run", "type": "run-once",
        "checks": [
            {"kind": "json_key", "path": "/tmp/x", "key": "k"},
            {"kind": "env_var", "name": "FOO", "source": "daemon-env"},
        ],
    }]
    outcomes = E.run(tasks, repo, now_iso=_now(), daemon_pid=4242)
    assert seen == [4242, 4242], "run must forward daemon_pid to EVERY run_check"
    assert outcomes[0].status == "done"


def test_seed_forwards_daemon_pid_to_every_check(monkeypatch):
    seen = []
    _spy_run_check(monkeypatch, seen)
    repo = FakeRepo()
    tasks = [{
        "id": "t-pid-seed", "type": "check-config",
        "checks": [
            {"kind": "json_key", "path": "/tmp/x", "key": "k"},
            {"kind": "env_var", "name": "FOO", "source": "daemon-env"},
        ],
    }]
    outcomes = E.seed(tasks, repo, now_iso=_now(), daemon_pid=4242)
    assert seen == [4242, 4242], "seed must forward daemon_pid to EVERY run_check"
    assert outcomes[0].status == "done"


def test_check_pid_honoured_when_caller_passes_none(monkeypatch):
    """Precedence caller > check.pid > check.pidfile, end to end: with
    daemon_pid=None the check's own `pid` reaches the resolver."""
    import daemon.services.maintenance_task_verifiers as V

    seen_explicit = []

    def fake_resolve(explicit=None, *, pidfile=None, install_root=None):
        seen_explicit.append(explicit)
        return 7, "explicit", "explicit pid=7"

    monkeypatch.setattr(V, "_resolve_daemon_pid", fake_resolve)
    monkeypatch.setattr(V, "_read_proc_environ", lambda pid: {"FOO": "bar"})
    repo = FakeRepo()
    tasks = [{
        "id": "t-pid-precedence", "type": "run-once",
        "checks": [{"kind": "env_var", "name": "FOO", "source": "daemon-env", "pid": 111}],
    }]

    # daemon_pid=None -> the check's pid is honoured
    outcomes = E.run(tasks, repo, now_iso=_now(), daemon_pid=None)
    assert seen_explicit == [111]
    assert outcomes[0].status == "done"
    assert "(explicit)" in outcomes[0].evidence["checks"][0]["source"]

    # an explicit caller pid still wins over the check's pid
    seen_explicit.clear()
    E.run(tasks, FakeRepo(), now_iso=_now(), daemon_pid=4242)
    assert seen_explicit == [4242]
