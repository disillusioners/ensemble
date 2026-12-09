"""Tests for ``daemon.services.install_audit`` (P3-WP5 fold, arch §7.4).

Pins the documented path-resolution contract:

1. **Preferred** — ``<workdir>/.ephemeral/shared/planning/designer-agent/install-audit.jsonl``.
2. **Fallback** — ``<data_dir>/install-audit.jsonl`` (ENSEMBLE_DATA_DIR
   precedence) when the preferred location is unwritable, logged at
   WARNING and flagged ``fallback_used=True``.

Plus the exact §7.4 record shape, append-only JSONL behavior, and the
never-raises contract. Pure filesystem tests — NO daemon, NO DB.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from daemon.services.install_audit import (
    EVENT_MCP_INSTALL,
    INSTALL_AUDIT_RELATIVE_PATH,
    InstallAuditResult,
    append_install_audit,
    resolve_install_audit_path,
)

@pytest.fixture(autouse=True)
def _adopting_tmp_path(tmp_path):
    """Round-3 N1: make the per-test tmp dir ADOPTING so the install-audit
    lane re-points to the mirror path (the contract the assertions pin).
    A non-adopting checkout keeps the committed `.agents/...` path — pinned
    separately by `test_ephemeral_code_writers.py`."""
    (tmp_path / ".agents").mkdir(exist_ok=True)
    (tmp_path / ".gitignore").write_text("/.ephemeral/\n", encoding="utf-8")
    yield


#: Exact §7.4 field set, in order.
SECTION_74_FIELDS = (
    "ts",
    "event",
    "name",
    "actor",
    "parent",
    "secret_ref",
    "idempotency_key",
    "trace_id",
)


def test_preferred_path_used_when_writable(tmp_path):
    path, is_fallback = resolve_install_audit_path(workdir=tmp_path)
    assert is_fallback is False
    assert path == tmp_path / INSTALL_AUDIT_RELATIVE_PATH
    # The planning tree is created on demand so the first append lands.
    assert path.parent.is_dir()


def test_preferred_append_writes_section74_line(tmp_path):
    result = append_install_audit(
        event=EVENT_MCP_INSTALL,
        name="opendesign",
        actor="worker-instance-1",
        parent="designer-instance-7",
        secret_ref=None,
        idempotency_key="a" * 64,
        trace_id=None,
        workdir=tmp_path,
    )
    assert isinstance(result, InstallAuditResult)
    assert result.written is True
    assert result.fallback_used is False
    assert result.error is None
    assert result.path == str(tmp_path / INSTALL_AUDIT_RELATIVE_PATH)

    lines = (tmp_path / INSTALL_AUDIT_RELATIVE_PATH).read_text().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert tuple(record.keys()) == SECTION_74_FIELDS
    assert record["event"] == "mcp_install"
    assert record["name"] == "opendesign"
    assert record["actor"] == "worker-instance-1"
    assert record["parent"] == "designer-instance-7"
    assert record["secret_ref"] is None
    assert record["idempotency_key"] == "a" * 64
    assert record["trace_id"] is None
    assert record["ts"]  # ISO-8601; writer-stamped
    from datetime import datetime

    datetime.fromisoformat(record["ts"])  # must parse


def test_secret_ref_carries_handle_only(tmp_path):
    """§7.5 handles-not-secrets: the audit lane takes the HANDLE — a
    plaintext value in secret_ref would be a contract breach."""
    append_install_audit(
        event=EVENT_KMS_ISSUE_LIKE(),
        name="opendesign",
        actor="worker-1",
        secret_ref="KMS_HANDLE_abc123",
        workdir=tmp_path,
    )
    content = (tmp_path / INSTALL_AUDIT_RELATIVE_PATH).read_text()
    assert "KMS_HANDLE_abc123" in content


def EVENT_KMS_ISSUE_LIKE():
    from daemon.services.install_audit import EVENT_KMS_ISSUE

    return EVENT_KMS_ISSUE


def test_multiple_appends_are_jsonl(tmp_path):
    for i in range(3):
        append_install_audit(
            event=EVENT_MCP_INSTALL,
            name=f"svc-{i}",
            actor="actor",
            workdir=tmp_path,
        )
    lines = (tmp_path / INSTALL_AUDIT_RELATIVE_PATH).read_text().splitlines()
    assert len(lines) == 3
    assert [json.loads(l)["name"] for l in lines] == ["svc-0", "svc-1", "svc-2"]


def test_fallback_when_preferred_unwritable(tmp_path, monkeypatch, caplog):
    """Make the preferred parent uncreatable: point workdir at a FILE —
    ``mkdir(parents=True)`` under a file path raises OSError regardless
    of uid, so the test never depends on permission bits."""
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("i am a file")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(data_dir))

    with caplog.at_level("WARNING"):
        result = append_install_audit(
            event=EVENT_MCP_INSTALL,
            name="opendesign",
            actor="actor",
            workdir=blocker,  # a file — preferred tree cannot exist under it
        )

    assert result.written is True
    assert result.fallback_used is True
    assert result.path == str(data_dir / "install-audit.jsonl")
    record = json.loads((data_dir / "install-audit.jsonl").read_text().splitlines()[0])
    assert tuple(record.keys()) == SECTION_74_FIELDS
    assert any("fall" in (r.message or "") for r in caplog.records)


def test_data_dir_precedence_chain(tmp_path, monkeypatch):
    blocker = tmp_path / "blocker-file"
    blocker.write_text("x")
    monkeypatch.delenv("ENSEMBLE_DATA_DIR", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "legacy-data"))
    result = append_install_audit(
        event=EVENT_MCP_INSTALL, name="n", actor="a", workdir=blocker
    )
    assert result.path == str(tmp_path / "legacy-data" / "install-audit.jsonl")


def test_never_raises_on_total_failure(tmp_path, monkeypatch):
    """Both lanes unwritable → written=False + error text, NO raise."""
    blocker = tmp_path / "blocker-file"
    blocker.write_text("x")
    # Point the fallback at another file-path too.
    data_file = tmp_path / "data-is-a-file"
    data_file.write_text("y")
    monkeypatch.setenv("ENSEMBLE_DATA_DIR", str(data_file))

    result = append_install_audit(
        event=EVENT_MCP_INSTALL, name="n", actor="a", workdir=blocker
    )
    assert result.written is False
    assert result.error  # reason surfaced, never raised


def test_default_workdir_is_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path, is_fallback = resolve_install_audit_path()
    assert is_fallback is False
    assert path == tmp_path / INSTALL_AUDIT_RELATIVE_PATH


# ── the house-rule fence (nest anomaly ff69c247) ─────────────────────────


def test_fence_redirects_a_repo_cwd_into_a_temp_dir(tmp_path, monkeypatch):
    """A unit test must NEVER resolve the tracked planning-tree audit file.

    ``tests/conftest.py::_fence_install_audit_lane`` is the load-bearing
    guard: it redirects any resolution whose base lands INSIDE the checkout
    into a per-test temp dir. This leg proves the redirect actually engages
    (the resolved path is the test's own ``tmp_path`` fence, not merely
    "somewhere else") and that the tracked file is never touched.

    Before the fence, a unit run from a worktree CWD appended ``kms_issue``
    rows to the TRACKED
    ``.ephemeral/shared/planning/designer-agent/install-audit.jsonl``.
    """
    repo_root = Path(__file__).resolve().parents[2]
    tracked = repo_root / INSTALL_AUDIT_RELATIVE_PATH
    before = tracked.stat().st_mtime_ns if tracked.exists() else None

    # Go through the MODULE attribute (not the module-level import above):
    # the fence patches ``install_audit.resolve_install_audit_path``, which
    # is the exact function ``append_install_audit`` calls — the only write
    # path in production. A direct from-import of the function would pin the
    # pre-fence object and prove nothing.
    import daemon.services.install_audit as install_audit

    monkeypatch.chdir(repo_root)
    path, is_fallback = install_audit.resolve_install_audit_path()
    assert is_fallback is False
    assert path.resolve().is_relative_to(tmp_path.resolve()), (
        f"the install-audit fence did not engage: {path} is not under {tmp_path}"
    )
    assert not path.resolve().is_relative_to(repo_root.resolve())

    result = append_install_audit(
        event=EVENT_MCP_INSTALL, name="fence-probe", actor="unit-test"
    )
    assert result.written is True
    assert Path(result.path).resolve().is_relative_to(tmp_path.resolve())

    after = tracked.stat().st_mtime_ns if tracked.exists() else None
    assert after == before, (
        "a unit test wrote the TRACKED install-audit.jsonl — the fence leaked"
    )


def test_non_adopting_checkout_keeps_committed_path(tmp_path):
    """Round-3 N1: pin the OTHER half — a non-adopting checkout (no
    `.agents/` anchor / no `/.ephemeral/` ignore line) keeps the
    committed `.agents/...` path. Pins BOTH halves of the adoption gate."""
    import shutil
    from daemon.services.install_audit import (
        INSTALL_AUDIT_COMMITTED_RELATIVE_PATH,
        resolve_install_audit_path,
    )

    # The autouse `_adopting_tmp_path` fixture made this dir adopting;
    # undo it to exercise the non-adopting branch.
    shutil.rmtree(tmp_path / ".agents", ignore_errors=True)
    (tmp_path / ".gitignore").unlink(missing_ok=True)

    path, is_fallback = resolve_install_audit_path(workdir=tmp_path)
    assert is_fallback is False
    assert path == tmp_path / INSTALL_AUDIT_COMMITTED_RELATIVE_PATH
