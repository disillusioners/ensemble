"""Unit tests for the env-write service (Part 3b) — the fence IN the write path.

THE FAKE_HOME FENCE (plan R4 — the house rule after the 2026-10-12 live-install
deletions): EVERY test in this module runs under a ``mktemp -d`` FAKE_HOME and
an escape guard asserts the resolved env path is INSIDE the fake root BEFORE
any write. No test may resolve a live-shaped path.

Coverage:
* the allow-list refusal (every non-allow-listed key);
* the secret-shaped NAME refusal (defense in depth);
* the unresolved-root refusal (install_root is None);
* the containment refusal (a resolved env path OUTSIDE the install root);
* the value-shape refusals;
* MODE PRESERVATION: the post-write mode is 0600 even under umask 022 and even
  when the pre-existing file was 0644; a pre-existing 0600 file STAYS 0600;
* the whole-file rewrite: every untouched line byte-for-byte, a duplicate key
  collapses to one line, an absent key is appended;
* the simulated failure BEFORE the rename: the original is byte-identical and
  no tmp file is left behind;
* the simulated failure AFTER the rename (the target chmod, the directory
  fsync): the NEW content is already in place — the truthful
  ``env-write-applied-cleanup-failed`` outcome with ok=True, restart_required
  True, no tmp left, and the audit still running;
* the audit: the log line + the durable journal event.

COUNTER-MUTATION: widening the allow-list without the secret-name filter
REDs the secret-shaped refusal; dropping the ``os.chmod(tmp, 0o600)`` REDs the
mode pin; dropping the containment check REDs the escape refusal.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from daemon.services import empress_lovely_care
from daemon.services.env_write_service import (
    ALLOWLIST,
    STATUS_APPLIED_CLEANUP_FAILED,
    STATUS_NOT_ALLOWLISTED,
    STATUS_OK,
    STATUS_OUTSIDE_ROOT,
    STATUS_ROOT_UNRESOLVED,
    STATUS_SECRET_SHAPED,
    STATUS_VALUE_INVALID,
    STATUS_WRITE_FAILED,
    write_env_key,
)

ALLOWED_KEY = ALLOWLIST[0]


# ── the FAKE_HOME fixture + the escape guard ──────────────────────────────


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A ``mktemp -d`` FAKE_HOME — the install root lives INSIDE it.

    The root is a fake install root (a tmp dir), never a live-shaped
    ``$HOME/agents-ensemble`` path.
    """
    home = tmp_path / "fake-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.fixture
def install_root(fake_home: Path) -> Path:
    """The fake install root (inside the fake home)."""
    root = fake_home / "agents-ensemble"
    root.mkdir(parents=True, exist_ok=True)
    return root


def assert_inside(root: Path, env_path: Path) -> None:
    """THE ESCAPE GUARD — the resolved env path MUST be inside the root.

    Called BEFORE any write in every test that writes. A resolution that
    escapes the fake root fails the test instead of touching a live-shaped
    path (the 2026-10-12 live-install deletion class).
    """
    resolved_root = root.resolve()
    resolved_env = env_path.resolve()
    assert resolved_env.is_relative_to(resolved_root), (
        f"ESCAPE GUARD: the resolved env path {resolved_env} is OUTSIDE the "
        f"fake install root {resolved_root} — the test must never write there"
    )


def _write(root: Path, *, guard: bool = True, **kwargs) -> object:
    """The write helper — asserts the escape guard BEFORE writing.

    ``guard=False`` is used ONLY by the negative control whose whole
    point is a DELIBERATE escape (the service must refuse it, and the
    test asserts the outside file is untouched).
    """
    env_path = root / ".env"
    if guard:
        assert_inside(root, env_path)
    params = {
        "actor": "ari",
        "instance_id": "inst-test-1",
        "reason": "point the stage tree at the canonical checkout",
        "target_env": "live",
        "install_root": root,
    }
    params.update(kwargs)
    return write_env_key(params.pop("key"), params.pop("value"), **params)


# ── the allow-list ────────────────────────────────────────────────────────


class TestAllowList:
    def test_the_allow_list_is_the_policy_constant(self) -> None:
        """The fence reads the POLICY constant — never a second copy."""
        assert ALLOWLIST == empress_lovely_care.ENV_ALLOWLIST
        assert "Empress_Lovely_Care" not in ALLOWLIST

    @pytest.mark.parametrize(
        "key",
        [
            "OPENAI_API_KEY",
            "SYSTEM_ENCRYPTION_KEY",
            "DATABASE_URL",
            "POSTGRES_DSN",
            "Empress_Lovely_Care",
            "SYSTEM_ENCRYPTION_KEY_X",
            "PATH",
            "",
        ],
    )
    def test_a_non_allow_listed_key_is_refused(
        self, install_root: Path, key: str
    ) -> None:
        outcome = _write(install_root, key=key, value="x")
        assert outcome.ok is False
        assert outcome.status == STATUS_NOT_ALLOWLISTED
        assert outcome.restart_required is False
        # Nothing was created.
        assert not (install_root / ".env").exists()

    @pytest.mark.parametrize(
        "key",
        ["OPENAI_API_KEY", "SYSTEM_ENCRYPTION_KEY", "DATABASE_URL", "POSTGRES_DSN"],
    )
    def test_a_secret_shaped_name_is_refused_by_the_name_filter(
        self, install_root: Path, key: str
    ) -> None:
        """Defense in depth — the NAME filter refuses a credential-shaped key.

        These keys are NOT in the allow-list either, so the allow-list
        refusal fires FIRST for them; the name filter is the second line of
        defence and is proved separately below by widening the allow-list.
        """
        outcome = _write(install_root, key=key, value="x")
        assert outcome.ok is False
        assert outcome.status == STATUS_NOT_ALLOWLISTED
        assert not (install_root / ".env").exists()

    def test_the_name_filter_refuses_a_credential_shaped_key_even_if_allow_listed(
        self, install_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """COUNTER-MUTATION target: widen the allow-list to a credential and
        the NAME filter still refuses it."""
        from daemon.services import env_write_service

        monkeypatch.setattr(
            env_write_service, "ALLOWLIST", ("OPENAI_API_KEY", ALLOWED_KEY)
        )
        outcome = _write(install_root, key="OPENAI_API_KEY", value="sk-live-x")
        assert outcome.ok is False
        assert outcome.status == STATUS_SECRET_SHAPED
        assert not (install_root / ".env").exists()

    def test_the_empress_flag_itself_is_never_writable(
        self, install_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``Empress_Lovely_Care`` is OUT of the allow-list (council C2) — and even
        if it were added, the name filter refuses it."""
        from daemon.services import env_write_service

        monkeypatch.setattr(
            env_write_service, "ALLOWLIST", ("Empress_Lovely_Care", ALLOWED_KEY)
        )
        outcome = _write(install_root, key="Empress_Lovely_Care", value="true")
        assert outcome.ok is False
        assert outcome.status == STATUS_SECRET_SHAPED
        assert not (install_root / ".env").exists()


# ── the root + containment fences ─────────────────────────────────────────


class TestContainmentFence:
    def test_an_unresolved_root_is_refused(self, install_root: Path) -> None:
        outcome = _write(install_root, key=ALLOWED_KEY, value="x", install_root=None)
        assert outcome.ok is False
        assert outcome.status == STATUS_ROOT_UNRESOLVED
        assert not (install_root / ".env").exists()

    def test_a_resolved_path_outside_the_install_root_is_refused(
        self, install_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The negative control the plan names: a resolved env path OUTSIDE
        the install root it was handed is REFUSED, never written."""
        outside = tmp_path / "outside" / ".env"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_text("KEEP=1\n", encoding="utf-8")
        # The root handed over resolves to the fake root, but the .env
        # inside it is a SYMLINK to the outside file — the containment
        # check must refuse it.
        link = install_root / ".env"
        link.symlink_to(outside)
        # guard=False: the resolution escapes BY DESIGN here — the
        # service must REFUSE it (the escape guard's own assertion would
        # fire first, which is exactly what it is for).
        outcome = _write(install_root, key=ALLOWED_KEY, value="x", guard=False)
        assert outcome.ok is False
        assert outcome.status == STATUS_OUTSIDE_ROOT
        # The outside file is untouched.
        assert outside.read_text(encoding="utf-8") == "KEEP=1\n"

    def test_a_symlinked_install_root_still_contains_the_env_file(
        self, fake_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A symlinked install root must NOT defeat the containment check:
        both sides are resolved BEFORE the comparison."""
        real_root = fake_home / "real-root"
        real_root.mkdir(parents=True, exist_ok=True)
        linked_root = fake_home / "linked-root"
        linked_root.symlink_to(real_root)
        outcome = _write(linked_root, key=ALLOWED_KEY, value="/tmp/x")
        assert outcome.ok is True, outcome.detail
        assert (real_root / ".env").is_file()
        assert_inside(real_root, real_root / ".env")


# ── the value shape ───────────────────────────────────────────────────────


class TestValueShape:
    @pytest.mark.parametrize(
        "value",
        ["", "a\nb", "a\rb", "a\x00b", " export X", "x ", " x", "export X=1"],
    )
    def test_an_invalid_value_is_refused(
        self, install_root: Path, value: str
    ) -> None:
        outcome = _write(install_root, key=ALLOWED_KEY, value=value)
        assert outcome.ok is False
        assert outcome.status == STATUS_VALUE_INVALID
        assert not (install_root / ".env").exists()


# ── the write + the mode ──────────────────────────────────────────────────


class TestWriteAndMode:
    def test_a_successful_write_reports_the_honest_outcome(
        self, install_root: Path
    ) -> None:
        outcome = _write(install_root, key=ALLOWED_KEY, value="/home/nea/ensemble-src")
        assert outcome.ok is True
        assert outcome.status == STATUS_OK
        assert outcome.before is None
        assert outcome.after == "/home/nea/ensemble-src"
        assert outcome.restart_required is True
        assert outcome.env_path == str((install_root / ".env").resolve())
        assert (install_root / ".env").read_text(encoding="utf-8") == (
            f"{ALLOWED_KEY}=/home/nea/ensemble-src\n"
        )

    def test_the_post_write_mode_is_0600_under_umask_022(
        self, install_root: Path
    ) -> None:
        """MODE PRESERVATION (C2-cond-2): the tmp is created 0600 AND
        explicitly chmod-ed — the umask must not loosen it."""
        old_umask = os.umask(0o022)
        try:
            outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/x")
        finally:
            os.umask(old_umask)
        assert outcome.ok is True
        mode = stat.S_IMODE((install_root / ".env").stat().st_mode)
        assert mode == 0o600, oct(mode)

    def test_a_preexisting_0644_file_is_restored_to_0600(
        self, install_root: Path
    ) -> None:
        """A pre-existing 0644 .env is NOT left at 0644 — the write
        re-asserts 0600 on the target."""
        env_file = install_root / ".env"
        env_file.write_text(f"{ALLOWED_KEY}=old\n", encoding="utf-8")
        os.chmod(env_file, 0o644)
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/x")
        assert outcome.ok is True
        mode = stat.S_IMODE(env_file.stat().st_mode)
        assert mode == 0o600, oct(mode)

    def test_a_preexisting_0600_file_stays_0600(
        self, install_root: Path
    ) -> None:
        env_file = install_root / ".env"
        env_file.write_text(f"{ALLOWED_KEY}=old\n", encoding="utf-8")
        os.chmod(env_file, 0o600)
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/x")
        assert outcome.ok is True
        mode = stat.S_IMODE(env_file.stat().st_mode)
        assert mode == 0o600, oct(mode)


# ── the whole-file rewrite ────────────────────────────────────────────────


class TestWholeFileRewrite:
    def test_every_untouched_line_is_preserved_byte_for_byte(
        self, install_root: Path
    ) -> None:
        env_file = install_root / ".env"
        original = (
            "# a comment\n"
            "FIRST=1\n"
            f"{ALLOWED_KEY}=old\n"
            "LAST=2\n"
            "WITH_SPACES=keep me\n"
        )
        env_file.write_text(original, encoding="utf-8")
        before_lines = original.splitlines(keepends=True)
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        assert outcome.ok is True
        after_lines = env_file.read_text(encoding="utf-8").splitlines(keepends=True)
        assert len(after_lines) == len(before_lines)
        for old_line, new_line in zip(before_lines, after_lines):
            if old_line.startswith(f"{ALLOWED_KEY}="):
                assert new_line == f"{ALLOWED_KEY}=/tmp/new\n"
            else:
                assert new_line == old_line, (old_line, new_line)

    def test_a_duplicate_key_collapses_to_one_line(
        self, install_root: Path
    ) -> None:
        env_file = install_root / ".env"
        env_file.write_text(
            f"{ALLOWED_KEY}=one\nOTHER=keep\n{ALLOWED_KEY}=two\n", encoding="utf-8"
        )
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        assert outcome.ok is True
        lines = env_file.read_text(encoding="utf-8").splitlines()
        assert lines.count(f"{ALLOWED_KEY}=/tmp/new") == 1
        assert "OTHER=keep" in lines
        assert "=one" not in lines and "=two" not in lines

    def test_an_export_prefixed_line_is_replaced(
        self, install_root: Path
    ) -> None:
        env_file = install_root / ".env"
        env_file.write_text(f"export {ALLOWED_KEY}=old\n", encoding="utf-8")
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        assert outcome.ok is True
        text = env_file.read_text(encoding="utf-8")
        assert text == f"{ALLOWED_KEY}=/tmp/new\n"

    def test_an_absent_key_is_appended(self, install_root: Path) -> None:
        env_file = install_root / ".env"
        env_file.write_text("EXISTING=1\n", encoding="utf-8")
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        assert outcome.ok is True
        assert env_file.read_text(encoding="utf-8") == (
            f"EXISTING=1\n{ALLOWED_KEY}=/tmp/new\n"
        )

    def test_the_before_value_is_reported(self, install_root: Path) -> None:
        env_file = install_root / ".env"
        env_file.write_text(f"{ALLOWED_KEY}=old-value\n", encoding="utf-8")
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        assert outcome.before == "old-value"
        assert outcome.after == "/tmp/new"


# ── the failure path ──────────────────────────────────────────────────────


class TestFailureBeforeTheRename:
    def test_a_failed_rename_leaves_the_original_byte_identical(
        self, install_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The simulated failure BEFORE the rename: the target is
        byte-identical and NO tmp file is left behind."""
        env_file = install_root / ".env"
        original = f"{ALLOWED_KEY}=old\nKEEP=1\n"
        env_file.write_text(original, encoding="utf-8")

        def _boom(*_args, **_kwargs):
            raise OSError("simulated rename failure")

        monkeypatch.setattr(os, "replace", _boom)
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        monkeypatch.undo()
        assert outcome.ok is False
        assert outcome.status == STATUS_WRITE_FAILED
        assert env_file.read_text(encoding="utf-8") == original
        leftovers = [p.name for p in install_root.iterdir() if p.name.startswith(".env.tmp.")]
        assert leftovers == [], leftovers


# ── the failure AFTER the rename — the truthful applied-cleanup outcome ───


class TestFailureAfterTheRename:
    """The rename LANDED — the target already carries the new bytes — so a
    post-write chmod/fsync failure must NOT be reported as the byte-identical
    ``env-write-failed``: the truthful outcome is
    ``env-write-applied-cleanup-failed`` with ok=True, and the audit still
    runs because the write happened."""

    def _preexisting_env(self, install_root: Path) -> Path:
        env_file = install_root / ".env"
        env_file.write_text(
            f"{ALLOWED_KEY}=old\nKEEP=1\n", encoding="utf-8"
        )
        return env_file

    def _assert_landed_outcome(
        self,
        outcome: object,
        env_file: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """The shared assertions for BOTH post-rename failure modes."""
        assert outcome.ok is True
        assert outcome.status == STATUS_APPLIED_CLEANUP_FAILED
        assert outcome.restart_required is True
        assert outcome.before == "old"
        assert outcome.after == "/tmp/new"
        assert outcome.env_path == str(env_file.resolve())
        # The detail names the REAL failure type (not a wrapper class).
        assert "OSError" in outcome.detail
        assert "the write landed" in outcome.detail
        # The NEW content is in place — the write landed.
        assert env_file.read_text(encoding="utf-8") == (
            f"{ALLOWED_KEY}=/tmp/new\nKEEP=1\n"
        )
        # No tmp file is left behind.
        leftovers = [
            p.name
            for p in env_file.parent.iterdir()
            if p.name.startswith(".env.tmp.")
        ]
        assert leftovers == [], leftovers
        # The audit STILL runs for a landed write (the standard log line).
        text = "\n".join(r.getMessage() for r in caplog.records)
        assert "[EnvWrite]" in text
        assert f"key={ALLOWED_KEY}" in text
        assert "after=/tmp/new" in text
        # The renamed inode carries the tmp's explicitly-asserted 0600.
        mode = stat.S_IMODE(env_file.stat().st_mode)
        assert mode == 0o600, oct(mode)

    def test_a_failed_target_chmod_reports_the_landed_write(
        self,
        install_root: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Patch the POST-RENAME target ``os.chmod`` (NOT the tmp chmod —
        the tmp's name carries ``.env.tmp.``) to raise."""
        env_file = self._preexisting_env(install_root)
        real_chmod = os.chmod

        def _boom_on_target_chmod(path, mode):
            if ".env.tmp." not in str(path):
                raise OSError("simulated post-rename target chmod failure")
            return real_chmod(path, mode)

        monkeypatch.setattr(os, "chmod", _boom_on_target_chmod)
        with caplog.at_level("WARNING"):
            outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        monkeypatch.undo()
        self._assert_landed_outcome(outcome, env_file, caplog)

    def test_a_failed_directory_fsync_reports_the_landed_write(
        self,
        install_root: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """Patch the DIRECTORY fsync (the fd opened on the target's parent)
        to raise — the tmp file's fsync must NOT be affected."""
        env_file = self._preexisting_env(install_root)
        real_fsync = os.fsync

        def _boom_on_dir_fsync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("simulated directory fsync failure")
            return real_fsync(fd)

        monkeypatch.setattr(os, "fsync", _boom_on_dir_fsync)
        with caplog.at_level("WARNING"):
            outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        monkeypatch.undo()
        self._assert_landed_outcome(outcome, env_file, caplog)

    def test_the_journal_audit_still_runs_for_a_landed_write(
        self,
        install_root: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The durable half of the audit: the journal event is appended even
        when the post-write cleanup failed — the write happened."""
        from daemon.tools import upgrade_journal as uj

        uj.journal_init(install_root)
        uj.ensure_extensions(install_root)
        self._preexisting_env(install_root)
        real_fsync = os.fsync

        def _boom_on_dir_fsync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("simulated directory fsync failure")
            return real_fsync(fd)

        monkeypatch.setattr(os, "fsync", _boom_on_dir_fsync)
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        monkeypatch.undo()
        assert outcome.ok is True
        assert outcome.status == STATUS_APPLIED_CLEANUP_FAILED
        data = uj.journal_read(install_root)
        events = [
            h
            for h in data.get("history", [])
            if h.get("event") == "empress_lovely_care_env_write"
        ]
        assert len(events) == 1
        detail = events[0]["detail"]
        assert f"key={ALLOWED_KEY}" in detail
        assert "after=/tmp/new" in detail


# ── the audit ─────────────────────────────────────────────────────────────


class TestAudit:
    def test_the_log_line_carries_who_what_before_after(
        self, install_root: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level("WARNING"):
            outcome = _write(
                install_root,
                key=ALLOWED_KEY,
                value="/tmp/new",
                actor="ari",
                instance_id="inst-9",
                reason="stage tree relocation",
                target_env="live",
            )
        assert outcome.ok is True
        text = "\n".join(r.getMessage() for r in caplog.records)
        assert "[EnvWrite]" in text
        assert f"key={ALLOWED_KEY}" in text
        assert "before=<absent>" in text
        assert "after=/tmp/new" in text
        assert "agent=ari" in text
        assert "instance=inst-9" in text
        assert "reason=stage tree relocation" in text
        assert "target_env=live" in text

    def test_the_journal_event_is_written(self, install_root: Path) -> None:
        """The durable audit row — the daemon-side journal (the shell lane's
        journal carries no ``empress_lovely_care`` string)."""
        from daemon.tools import upgrade_journal as uj

        uj.journal_init(install_root)
        uj.ensure_extensions(install_root)
        outcome = _write(install_root, key=ALLOWED_KEY, value="/tmp/new")
        assert outcome.ok is True
        data = uj.journal_read(install_root)
        events = [h for h in data.get("history", []) if h.get("event") == "empress_lovely_care_env_write"]
        assert len(events) == 1
        detail = events[0]["detail"]
        assert f"key={ALLOWED_KEY}" in detail
        assert "after=/tmp/new" in detail
        assert "actor=ari" in detail
