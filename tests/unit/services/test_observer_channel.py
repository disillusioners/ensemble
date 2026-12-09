"""Unit tests for the observer channel (the durable snapshot + event ledger).

The channel is the durable, file-first surface a TERMINATION writes into:
``state.json`` is the RAM-guard-style budget snapshot (atomically
replaced, last write wins) and ``events.jsonl`` is the append-only event
ledger (fsynced before the call returns, bounded by a cap, ONE retained
generation).

These tests pin the channel's own contract:

* the atomic replace (temp in the SAME directory, rename, directory
  fsync — and never a partial file for a reader),
* the append-only ledger (one JSON object per line, fsynced, never
  truncated, and never perturbing the snapshot),
* the rotation (ONE generation, never a ``.2``, the cap overridable),
* the install-root resolution and its REFUSALS (no install root, a
  ``releases/`` subtree, ``/tmp`` / tmpfs),
* the secret guard (a forbidden field, an unknown field, a
  credential-SHAPED value — refused, with the path + shape + a sha256
  prefix and NEVER the value),
* the concurrency (two writers appending at once do not corrupt either
  member),
* the reader helpers (state alone, both generations oldest-first, find
  by ``kind``).

EVERY test uses a tmp dir — the real install tree is never touched, and
no DB, network or daemon process is involved.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest

import daemon.services.observer_channel as observer_channel_package
from daemon.services.observer_channel import (
    DEFAULT_MAX_EVENT_LINES,
    KIND_LOOP_TERMINATION,
    KIND_TURN_BUDGET_TRIP,
    KIND_CONTAINMENT_KILL,
    KIND_CONTAINMENT_KILL_UNSUCCEEDED,
    KNOWN_KINDS,
    REASON_CONFLICTING_PATH_ARGUMENTS,
    REASON_CREDENTIAL_SHAPE,
    REASON_FORBIDDEN_FIELD,
    REASON_IO_FAILED,
    REASON_NO_INSTALL_ROOT,
    REASON_UNEXPECTED_FIELD,
    REASON_VOLATILE_RELEASES,
    REASON_VOLATILE_TMP,
    STATE_SUBDIR,
    ObserverChannel,
    find_events,
    read_channel,
    read_events,
    read_snapshot,
    resolve_channel_dir,
)
from daemon.services.observer_channel import writer as writer_module

# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_install(tmp_path: Path) -> Path:
    """A FAKE install tree: a root that CONTAINS a ``releases/`` dir."""
    root = tmp_path / "install"
    (root / "releases" / "v0.0.1").mkdir(parents=True)
    return root


@pytest.fixture
def channel(fake_install: Path) -> ObserverChannel:
    """A channel on the fake install tree (the Rule C test seam)."""
    return ObserverChannel(install_root=fake_install)


@pytest.fixture
def small_channel(fake_install: Path) -> ObserverChannel:
    """A channel whose cap is tiny, so a rotation is cheap."""
    return ObserverChannel(install_root=fake_install, max_events=3)


@pytest.fixture
def volatile_root() -> Path:
    """A fake tree UNDER ``/tmp`` — for the Rule B refusal legs."""
    root = Path(tempfile.mkdtemp(prefix="observer-channel-volatile-", dir="/tmp"))
    (root / "releases" / "v0.0.1").mkdir(parents=True)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _event_kwargs(**overrides):
    """A valid event's keyword arguments (the schema floor)."""
    kwargs = {
        "kind": KIND_TURN_BUDGET_TRIP,
        "instance_id": "inst-0001",
        "lane": "developer",
        "steps_used": 42,
        "budget": 2100,
        "ceiling": 300,
        "marker": "turn-budget-terminal-" + uuid.uuid4().hex,
        "evidence": "/home/nea/agents-ensemble/.agents/shared/state/state.json",
    }
    kwargs.update(overrides)
    return kwargs


# ── Behaviour 1 — the snapshot is replaced atomically ───────────────────────


class TestAtomicSnapshot:
    def test_snapshot_is_written_and_read_back(self, channel: ObserverChannel):
        result = channel.write_snapshot({"steps_used": 7, "budget": 2100})
        assert result.ok, result.as_dict()
        assert result.reason == "ok"
        snapshot = read_snapshot(channel.channel_dir)
        assert snapshot == {"steps_used": 7, "budget": 2100}

    def test_snapshot_replace_leaves_no_temp_file(self, channel: ObserverChannel):
        channel.write_snapshot({"steps_used": 1})
        channel.write_snapshot({"steps_used": 2})
        leftovers = [
            name
            for name in (p.name for p in channel.channel_dir.iterdir())
            if name.startswith(".state.json.tmp-")
        ]
        assert leftovers == []

    def test_temp_file_is_created_in_the_targets_own_directory(
        self, channel: ObserverChannel, monkeypatch
    ):
        seen: list[tuple[Path, Path]] = []
        original = writer_module._replace

        def spy(source, target):
            seen.append((Path(source), Path(target)))
            original(source, target)

        monkeypatch.setattr(writer_module, "_replace", spy)
        channel.write_snapshot({"steps_used": 3})
        assert seen, "the atomic replace never happened"
        source, target = seen[-1]
        assert source.parent == target.parent
        assert source.parent == channel.channel_dir
        assert target.name == "state.json"
        assert source.name.startswith(".state.json.tmp-")

    def test_directory_is_fsynced_after_the_rename(
        self, channel: ObserverChannel, monkeypatch
    ):
        observed: list[tuple[str, str | None]] = []
        original = writer_module._fsync_dir

        def spy(directory):
            target = channel.state_path
            content = target.read_text() if target and target.exists() else None
            observed.append((str(directory), content))
            original(directory)

        monkeypatch.setattr(writer_module, "_fsync_dir", spy)
        channel.write_snapshot({"steps_used": 11})
        assert observed, "the directory was never fsynced"
        directory, content_at_fsync = observed[-1]
        assert Path(directory) == channel.channel_dir
        # The rename already happened when the directory was fsynced —
        # a reader at that instant sees the NEW content, never a mix.
        assert content_at_fsync is not None
        assert json.loads(content_at_fsync) == {"steps_used": 11}

    def test_snapshot_replaces_the_previous_content_entirely(self, channel: ObserverChannel):
        channel.write_snapshot({"steps_used": 1, "extra": "x" * 100})
        channel.write_snapshot({"steps_used": 2})
        snapshot = read_snapshot(channel.channel_dir)
        assert snapshot == {"steps_used": 2}

    def test_the_file_fsync_precedes_the_rename(
        self, channel: ObserverChannel, monkeypatch
    ):
        """The write order is file-fsync THEN os.replace, never the reverse.

        The directory-fsync half is pinned above; this pins the OTHER half:
        the temp FILE's bytes are fsynced to stable storage BEFORE the
        rename swaps it in.  A rename of an unfsynced file is durable in
        the directory entry but may hold a zero-length or torn body after
        a crash — exactly the gap this ordering closes.
        """
        timeline: list[str] = []

        real_replace = writer_module._replace

        def replace_spy(source, target):
            timeline.append("replace")
            real_replace(source, target)

        real_fsync = writer_module.os.fsync

        def fsync_spy(fd):
            try:
                is_dir = stat.S_ISDIR(os.fstat(fd).st_mode)
            except OSError:  # pragma: no cover - defensive
                is_dir = False
            timeline.append("fsync:dir" if is_dir else "fsync:file")
            real_fsync(fd)

        monkeypatch.setattr(writer_module, "_replace", replace_spy)
        monkeypatch.setattr(writer_module.os, "fsync", fsync_spy)
        result = channel.write_snapshot({"steps_used": 21})
        assert result.ok, result.as_dict()

        # Exactly one file fsync, then the rename, then the directory fsync.
        assert timeline == ["fsync:file", "replace", "fsync:dir"], timeline


# ── Behaviour 2 — the ledger is append-only and fsynced ────────────────────


class TestAppendOnlyLedger:
    def test_event_append_writes_one_json_object_per_line(self, channel: ObserverChannel):
        for index in range(3):
            result = channel.append_event(**_event_kwargs(steps_used=index))
            assert result.ok, result.as_dict()
            assert result.event_id and len(result.event_id) == 32

        raw = channel.events_path.read_text(encoding="utf-8")
        lines = [line for line in raw.splitlines() if line.strip()]
        assert len(lines) == 3
        records = [json.loads(line) for line in lines]
        assert [r["steps_used"] for r in records] == [0, 1, 2]
        for record in records:
            assert set(record) >= {
                "ts",
                "kind",
                "event_id",
                "instance_id",
                "lane",
                "steps_used",
                "budget",
                "ceiling",
                "marker",
                "evidence",
            }
            assert record["kind"] == KIND_TURN_BUDGET_TRIP
            assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", record["ts"])
            assert re.match(r"^[0-9a-f]{32}$", record["event_id"])

    def test_append_fsyncs_before_returning(self, channel: ObserverChannel, monkeypatch):
        calls: list[int] = []
        original = writer_module._fsync_fd

        def spy(fd):
            calls.append(fd)
            original(fd)

        monkeypatch.setattr(writer_module, "_fsync_fd", spy)
        result = channel.append_event(**_event_kwargs())
        assert result.ok
        assert calls, "the append returned without an fsync"

    def test_append_never_truncates_an_existing_file(self, channel: ObserverChannel):
        channel.events_path.parent.mkdir(parents=True, exist_ok=True)
        channel.events_path.write_text('{"sentinel": true}\n', encoding="utf-8")
        result = channel.append_event(**_event_kwargs())
        assert result.ok
        lines = [
            line
            for line in channel.events_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 2
        assert json.loads(lines[0]) == {"sentinel": True}
        assert json.loads(lines[1])["kind"] == KIND_TURN_BUDGET_TRIP

    def test_appending_events_does_not_perturb_the_snapshot(self, channel: ObserverChannel):
        channel.write_snapshot({"steps_used": 5})
        before = channel.state_path.read_bytes()
        channel.append_event(**_event_kwargs())
        assert channel.state_path.read_bytes() == before

    def test_appending_events_does_not_perturb_the_snapshot_in_reverse_order(
        self, channel: ObserverChannel
    ):
        channel.append_event(**_event_kwargs())
        channel.write_snapshot({"steps_used": 6})
        assert read_snapshot(channel.channel_dir) == {"steps_used": 6}
        assert len(read_events(channel.channel_dir)) == 1


# ── Behaviour 3 — the rotation keeps exactly ONE generation ─────────────────


class TestRotation:
    def test_rotation_moves_the_ledger_and_starts_fresh(self, small_channel: ObserverChannel):
        for index in range(4):
            assert small_channel.append_event(**_event_kwargs(steps_used=index)).ok
        rotated = small_channel.rotated_events_path
        current = small_channel.events_path
        assert rotated.exists() and current.exists()
        assert len(rotated.read_text().splitlines()) == 3
        assert len(current.read_text().splitlines()) == 1

    def test_rotation_never_creates_a_second_generation(self, small_channel: ObserverChannel):
        for index in range(12):
            assert small_channel.append_event(**_event_kwargs(steps_used=index)).ok
        names = sorted(p.name for p in small_channel.channel_dir.iterdir())
        assert names == ["events.jsonl", "events.jsonl.1"]
        assert not any(name.endswith(".2") for name in names)

    def test_second_rotation_overwrites_the_previous_generation(
        self, small_channel: ObserverChannel
    ):
        for index in range(9):
            assert small_channel.append_event(**_event_kwargs(steps_used=index)).ok
        rotated = small_channel.rotated_events_path
        # The retained generation holds ONE generation's worth of events —
        # it is overwritten, never accumulated.
        assert len(rotated.read_text().splitlines()) == 3
        assert len(small_channel.events_path.read_text().splitlines()) == 3

    def test_the_documented_default_cap_applies_when_not_overridden(
        self, channel: ObserverChannel
    ):
        assert DEFAULT_MAX_EVENT_LINES == 10_000
        assert channel.max_events == DEFAULT_MAX_EVENT_LINES

    def test_the_cap_is_overridable_so_a_test_can_force_rotation(
        self, fake_install: Path
    ):
        forced = ObserverChannel(install_root=fake_install, max_events=1)
        assert forced.max_events == 1
        assert forced.append_event(**_event_kwargs()).ok
        assert forced.append_event(**_event_kwargs()).ok
        assert forced.rotated_events_path.exists()


# ── Behaviour 4 — the install-root resolution ───────────────────────────────


class TestInstallRootResolution:
    def test_injected_fake_root_is_allowed(self, fake_install: Path):
        resolution = resolve_channel_dir(install_root=fake_install)
        assert resolution.ok, resolution
        assert resolution.source == "install_root"
        assert resolution.path == str(fake_install / STATE_SUBDIR)

    def test_resolution_refuses_when_no_install_root_exists(self, tmp_path: Path):
        empty = tmp_path / "no-releases"
        empty.mkdir()
        resolution = resolve_channel_dir(module_root=empty, cwd=empty)
        assert not resolution.ok
        assert resolution.reason == REASON_NO_INSTALL_ROOT
        assert resolution.path == ""

    def test_writer_refuses_to_write_without_an_install_root(self, tmp_path: Path):
        empty = tmp_path / "no-releases"
        empty.mkdir()
        channel = ObserverChannel(module_root=empty, cwd=empty)
        assert not channel.ok
        result = channel.write_snapshot({"steps_used": 1})
        assert not result.ok
        assert result.reason == REASON_NO_INSTALL_ROOT
        assert channel.events_path is None

    def test_conflicting_path_arguments_are_refused(self, fake_install: Path, tmp_path: Path):
        resolution = resolve_channel_dir(
            install_root=fake_install, channel_path=tmp_path / "explicit"
        )
        assert not resolution.ok
        assert resolution.reason == REASON_CONFLICTING_PATH_ARGUMENTS

    def test_an_injected_root_must_look_like_an_install_tree(self, tmp_path: Path):
        resolution = resolve_channel_dir(install_root=tmp_path / "not-an-install")
        assert not resolution.ok
        assert resolution.reason == REASON_NO_INSTALL_ROOT


# ── Behaviour 5 — the volatile-path refusal ─────────────────────────────────


class TestVolatilePathRefusal:
    def test_automatic_derivation_under_tmp_is_refused(self, volatile_root: Path):
        module_root = volatile_root / "daemon" / "services" / "observer_channel"
        module_root.mkdir(parents=True)
        resolution = resolve_channel_dir(module_root=module_root, cwd=volatile_root)
        assert not resolution.ok
        assert resolution.reason == REASON_VOLATILE_TMP

    def test_automatic_derivation_inside_releases_is_refused(self, volatile_root: Path):
        nested = volatile_root / "releases" / "v1" / "releases" / "v2"
        module_root = nested / "daemon" / "services" / "observer_channel"
        module_root.mkdir(parents=True)
        resolution = resolve_channel_dir(module_root=module_root, cwd=volatile_root)
        assert not resolution.ok
        assert resolution.reason == REASON_VOLATILE_RELEASES

    def test_injected_root_inside_releases_is_refused(self, tmp_path: Path):
        inside = tmp_path / "releases" / "v0.32.40"
        (inside / "releases" / "v0.32.39").mkdir(parents=True)
        resolution = resolve_channel_dir(install_root=inside)
        assert not resolution.ok
        assert resolution.reason == REASON_VOLATILE_RELEASES

    def test_explicit_channel_path_under_tmp_is_refused(self, tmp_path: Path):
        target = Path(tempfile.mkdtemp(prefix="observer-channel-explicit-", dir="/tmp"))
        try:
            resolution = resolve_channel_dir(channel_path=target)
            assert not resolution.ok
            assert resolution.reason == REASON_VOLATILE_TMP
            # REFUSED, never silently written somewhere else.
            assert list(target.iterdir()) == []
        finally:
            shutil.rmtree(target, ignore_errors=True)

    def test_a_refused_channel_writes_nothing(self, tmp_path: Path):
        inside = tmp_path / "releases" / "v0.32.40"
        (inside / "releases").mkdir(parents=True)
        channel = ObserverChannel(install_root=inside)
        result = channel.write_snapshot({"steps_used": 1})
        assert not result.ok
        assert result.reason == REASON_VOLATILE_RELEASES
        assert not (inside / STATE_SUBDIR).exists()


# ── Behaviour 6 — no secrets ────────────────────────────────────────────────


class TestNoSecrets:
    def test_a_credential_shaped_value_is_refused(self, channel: ObserverChannel):
        secret = "sk-" + "a1b2c3d4" * 6
        result = channel.append_event(**_event_kwargs(evidence=secret))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.evidence"
        assert result.shape
        assert result.sha256_prefix and len(result.sha256_prefix) == 12
        # The VALUE is never echoed anywhere in the result.
        assert secret not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_an_opaque_token_value_is_refused(self, channel: ObserverChannel):
        result = channel.append_event(**_event_kwargs(lane="a" * 40))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.lane"

    def test_an_env_field_is_refused_in_the_snapshot(self, channel: ObserverChannel):
        result = channel.write_snapshot({"env": {"PATH": "/usr/bin"}})
        assert not result.ok
        assert result.reason == REASON_FORBIDDEN_FIELD
        assert result.field_path == "$.env"
        assert not channel.state_path.exists()

    def test_a_command_line_field_is_refused_in_the_snapshot(self, channel: ObserverChannel):
        result = channel.write_snapshot({"command_line": "rm -rf /"})
        assert not result.ok
        assert result.reason == REASON_FORBIDDEN_FIELD

    def test_a_payload_field_is_refused_in_the_snapshot(self, channel: ObserverChannel):
        result = channel.write_snapshot({"payload": {"body": "secret"}})
        assert not result.ok
        assert result.reason == REASON_FORBIDDEN_FIELD
        assert result.field_path == "$.payload"

    def test_a_nested_credential_value_is_refused_in_the_snapshot(
        self, channel: ObserverChannel
    ):
        result = channel.write_snapshot({"note": "z" * 48})
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.note"

    def test_an_unknown_event_field_is_refused(self, channel: ObserverChannel):
        record = {
            "ts": "2026-12-08T00:00:00.000Z",
            "kind": KIND_TURN_BUDGET_TRIP,
            "event_id": uuid.uuid4().hex,
            "instance_id": "inst-0001",
            "lane": "developer",
            "steps_used": 1,
            "budget": 2,
            "ceiling": 3,
            "marker": "m",
            "evidence": "/tmp/x",
            "surprise": "value",
        }
        result = channel.append_record(record)
        assert not result.ok
        assert result.reason == REASON_UNEXPECTED_FIELD
        assert result.field_path == "$.surprise"
        assert not channel.events_path.exists()

    def test_an_env_field_in_an_event_record_is_refused(self, channel: ObserverChannel):
        record = {
            "ts": "2026-12-08T00:00:00.000Z",
            "kind": KIND_TURN_BUDGET_TRIP,
            "event_id": uuid.uuid4().hex,
            "instance_id": "inst-0001",
            "lane": "developer",
            "steps_used": 1,
            "budget": 2,
            "ceiling": 3,
            "marker": "m",
            "evidence": "/tmp/x",
            "env": {"PATH": "/usr/bin"},
        }
        result = channel.append_record(record)
        assert not result.ok
        assert result.reason == REASON_FORBIDDEN_FIELD
        assert result.field_path == "$.env"

    def test_the_marker_vocabulary_is_not_mistaken_for_a_credential(
        self, channel: ObserverChannel
    ):
        result = channel.append_event(
            **_event_kwargs(marker="turn-budget-terminal-" + uuid.uuid4().hex)
        )
        assert result.ok, result.as_dict()

    def test_a_uuid_shaped_instance_id_is_accepted(self, channel: ObserverChannel):
        result = channel.append_event(**_event_kwargs(instance_id=str(uuid.uuid4())))
        assert result.ok, result.as_dict()


class TestNoSecretsWhitespace:
    """MAJOR-1 — a padded value must not smuggle a credential past the guard."""

    def test_a_trailing_space_does_not_smuggle_a_key_prefixed_token(
        self, channel: ObserverChannel
    ):
        secret_token = "sk-" + "a1b2c3d4" * 6
        result = channel.append_event(**_event_kwargs(evidence=secret_token + " "))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.evidence"
        # The VALUE is never echoed anywhere in the result.
        assert secret_token not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_a_leading_space_does_not_smuggle_a_key_prefixed_token(
        self, channel: ObserverChannel
    ):
        secret_token = "sk-" + "a1b2c3d4" * 6
        result = channel.append_event(**_event_kwargs(evidence=" " + secret_token))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert secret_token not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_a_trailing_space_does_not_smuggle_a_token_into_the_snapshot(
        self, channel: ObserverChannel
    ):
        secret_token = "sk-" + "a1b2c3d4" * 6
        result = channel.write_snapshot({"note": secret_token + " "})
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.note"
        assert secret_token not in json.dumps(result.as_dict())
        assert not channel.state_path.exists()

    def test_a_harmless_value_padded_with_whitespace_is_still_refused(
        self, channel: ObserverChannel
    ):
        # The refused policy: ANY padded value is suspicious in a
        # metadata-only channel, so it is refused regardless of its shape.
        result = channel.write_snapshot({"note": "  harmless  "})
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.note"
        assert not channel.state_path.exists()


class TestNoSecretsEmbedded:
    """MAJOR-2 — a credential EMBEDDED in a longer value must be refused."""

    def test_a_key_prefixed_token_embedded_in_prose_is_refused(
        self, channel: ObserverChannel
    ):
        secret_token = "sk-" + "a1b2c3d4" * 6
        result = channel.append_event(
            **_event_kwargs(evidence="see failed " + secret_token + " here")
        )
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.evidence"
        assert secret_token not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_a_jwt_embedded_in_prose_is_refused(self, channel: ObserverChannel):
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlfDEyMw"
        result = channel.write_snapshot({"note": "captured " + jwt + " from wire"})
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.note"
        assert jwt not in json.dumps(result.as_dict())
        assert not channel.state_path.exists()

    def test_an_env_assignment_embedded_in_a_value_is_refused(
        self, channel: ObserverChannel
    ):
        result = channel.write_snapshot(
            {"note": "dump: OPENAI_API_KEY=abc123def and more"}
        )
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.note"
        assert "abc123def" not in json.dumps(result.as_dict())
        assert not channel.state_path.exists()

    def test_an_auth_header_embedded_in_a_value_is_refused(
        self, channel: ObserverChannel
    ):
        result = channel.write_snapshot(
            {"note": "header was Bearer abcdefghijklmnop."}
        )
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.note"
        assert "abcdefghijklmnop" not in json.dumps(result.as_dict())
        assert not channel.state_path.exists()

    def test_a_harmless_substring_is_not_mistaken_for_a_key_prefix(
        self, channel: ObserverChannel
    ):
        # "task-..." contains "sk-" only as an INTERIOR substring; the
        # key-prefix scan is anchored to a real token START via a
        # lookbehind, so this legitimate metadata must still be accepted.
        result = channel.append_event(
            **_event_kwargs(evidence="/var/log/task-scheduler-a1b2c3d4.log")
        )
        assert result.ok, result.as_dict()


class TestNoSecretsKeyNames:
    """MAJOR-3 — the canonical secret key names must be refused (snapshot)."""

    @pytest.mark.parametrize(
        "key",
        ["token", "api_key", "API_KEY", "API-KEY", "cmd", "key", "access_token", "session", "bearer"],
    )
    def test_canonical_secret_key_names_are_refused(
        self, channel: ObserverChannel, key: str
    ):
        result = channel.write_snapshot({key: "harmless-value"})
        assert not result.ok
        assert result.reason == REASON_FORBIDDEN_FIELD
        assert result.field_path == "$." + key
        assert not channel.state_path.exists()

    def test_camel_case_and_uppercase_variants_collapse_to_the_same_segment(
        self, channel: ObserverChannel
    ):
        for key in ("apiKey", "ApiKey", "API.KEY", "Api-Key", "apiKey"):
            result = channel.write_snapshot({key: "harmless-value"})
            assert not result.ok, key
            assert result.reason == REASON_FORBIDDEN_FIELD, key


class TestNoSecretsCredentialKey:
    """MINOR-2 — a credential-SHAPED KEY must not be serialized to disk."""

    def test_a_credential_shaped_key_is_refused(self, channel: ObserverChannel):
        secret_key = "sk-" + "a1b2c3d4" * 6
        result = channel.write_snapshot({secret_key: "x"})
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        # The POINTER must not echo the secret key — only the parent path.
        assert secret_key not in result.field_path
        assert secret_key not in json.dumps(result.as_dict())
        assert result.shape
        assert result.sha256_prefix and len(result.sha256_prefix) == 12
        assert not channel.state_path.exists()

    def test_a_credential_shaped_key_is_refused_in_an_event_record(
        self, channel: ObserverChannel
    ):
        secret_key = "sk-" + "a1b2c3d4" * 6
        record = {
            "ts": "2026-12-08T00:00:00.000Z",
            "kind": KIND_TURN_BUDGET_TRIP,
            "event_id": uuid.uuid4().hex,
            "instance_id": "inst-0001",
            "lane": "developer",
            "steps_used": 1,
            "budget": 2,
            "ceiling": 3,
            "marker": "m",
            "evidence": "/tmp/x",
            secret_key: "x",
        }
        result = channel.append_record(record)
        assert not result.ok
        assert secret_key not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()


class TestNoSecretsNumericLimitation:
    """MINOR-1 — numeric secrets are a DOCUMENTED limitation, not a claim."""

    def test_a_numeric_secret_is_accepted_and_the_limitation_is_documented(
        self, channel: ObserverChannel
    ):
        # A string-shape guard cannot see an int/float secret (a PIN).
        # This test pins the ACCEPTANCE so the limitation is explicit and
        # cannot silently change without a reader noticing.
        result = channel.write_snapshot({"pin": 1234})
        assert result.ok, result.as_dict()
        assert read_snapshot(channel.channel_dir) == {"pin": 1234}
        # The limitation is documented next to the guard.
        package_doc = observer_channel_package.__doc__ or ""
        writer_doc = writer_module.__doc__ or ""
        assert "numeric" in package_doc.lower()
        assert "numeric" in writer_doc.lower()

    def test_the_short_credential_and_32hex_limitations_are_documented(self):
        # FIX 7c/7d — the KNOWN-LIMITATION block must name BOTH the bare
        # 32-hex acceptance (indistinguishable from a uuid4 hex) and the
        # short-credential acceptance (the prefix shapes need 16+ chars
        # after the prefix, so ``sk-abc`` passes).
        package_doc = (observer_channel_package.__doc__ or "").lower()
        writer_doc = (writer_module.__doc__ or "").lower()
        assert "32-hex" in package_doc
        assert "32-hex" in writer_doc
        assert "short credential" in package_doc
        assert "short credential" in writer_doc


class TestNoSecretsVocabulary:
    """ACCEPTANCE 3 — the stricter guard must not over-refuse the vocabulary."""

    def test_the_accepted_vocabulary_still_passes(self, channel: ObserverChannel):
        # uuid4-hex instance id, the marker, an ISO-8601-UTC ts and a
        # path-like evidence all still pass the tightened guard.
        result = channel.append_event(
            **_event_kwargs(
                instance_id=uuid.uuid4().hex,
                marker="turn-budget-terminal-" + uuid.uuid4().hex,
                ts="2026-12-08T00:00:00.000Z",
                evidence="/home/nea/agents-ensemble/.agents/shared/state/state.json",
            )
        )
        assert result.ok, result.as_dict()

    def test_a_snapshot_of_ids_counters_and_a_path_still_passes(
        self, channel: ObserverChannel
    ):
        result = channel.write_snapshot(
            {
                "instance_id": uuid.uuid4().hex,
                "lane": "developer[v2]",
                "steps_used": 168,
                "budget": 2100,
                "ceiling": 300,
                "evidence": "/home/nea/agents-ensemble/.agents/shared/state/events.jsonl",
                "event_id": uuid.uuid4().hex,
            }
        )
        assert result.ok, result.as_dict()


class TestAwsAccessKeyIds:
    """FIX 1 (D-B5-1) — an AWS ACCESS KEY ID carries NO separator.

    ``AKIA`` + 16 uppercase alphanumeric characters (20 chars total)
    used to match NO shape: the key-prefix patterns required a ``[-_]``
    separator after the prefix and the id sat below the 32-char
    opaque-token floor — so a REAL AWS key id landed verbatim in
    ``events.jsonl`` / ``state.json``.  (``AKIAIOSFODNN7EXAMPLE`` is
    AWS's own documented example key — safe as a literal fixture.)
    """

    def test_the_aws_shape_is_detected(self):
        assert writer_module._credential_shape("AKIAIOSFODNN7EXAMPLE") is not None

    def test_aws_access_key_id_evidence_is_refused(self, channel: ObserverChannel):
        key = "AKIAIOSFODNN7EXAMPLE"
        result = channel.append_event(**_event_kwargs(evidence=key))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.evidence"
        assert result.shape
        assert result.sha256_prefix and len(result.sha256_prefix) == 12
        # The VALUE is never echoed anywhere in the result.
        assert key not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_aws_access_key_id_instance_id_is_refused(self, channel: ObserverChannel):
        key = "AKIAIOSFODNN7EXAMPLE"
        result = channel.append_event(**_event_kwargs(instance_id=key))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert result.field_path == "$.instance_id"
        assert key not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_asia_prefixed_key_is_refused(self, channel: ObserverChannel):
        result = channel.append_event(
            **_event_kwargs(evidence="ASIAIOSFODNN7EXAMPLE")
        )
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert not channel.events_path.exists()

    def test_aws_key_embedded_in_prose_is_refused(self, channel: ObserverChannel):
        key = "AKIAIOSFODNN7EXAMPLE"
        result = channel.append_event(
            **_event_kwargs(evidence="dumped " + key + " mid-log")
        )
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert key not in json.dumps(result.as_dict())
        assert not channel.events_path.exists()

    def test_a_non_aws_uppercase_id_is_still_accepted(self, channel: ObserverChannel):
        # Over-refusal guard: ONLY the AWS prefix family trips — an
        # ordinary 20-char uppercase id with a non-AWS head passes.
        result = channel.append_event(
            **_event_kwargs(instance_id="XYZCIOSFODNN7EXAMPLE")
        )
        assert result.ok, result.as_dict()


class TestDottedModulePathNotJwt:
    """FIX 2 (D-B5-2) — a dotted module path is NOT a JWT.

    The anchored JWT shape used to accept ANY 3-segment dotted
    identifier with segments >= 6 chars (so
    ``daemon.services.observer_channel`` was refused while
    ``daemon.graph.agent_node`` passed — segment-length-dependent).
    The shape now requires the ``eyJ`` marker, mirroring the embedded
    scan.
    """

    def test_the_packages_own_dotted_name_is_accepted(self, channel: ObserverChannel):
        assert writer_module._credential_shape("daemon.services.observer_channel") is None
        result = channel.append_event(
            **_event_kwargs(evidence="daemon.services.observer_channel")
        )
        assert result.ok, result.as_dict()

    def test_a_shorter_segment_dotted_path_is_accepted(self, channel: ObserverChannel):
        result = channel.append_event(
            **_event_kwargs(evidence="daemon.graph.agent_node")
        )
        assert result.ok, result.as_dict()

    def test_a_real_jwt_is_still_refused(self, channel: ObserverChannel):
        jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlfDEyMw"
        result = channel.append_event(**_event_kwargs(evidence=jwt))
        assert not result.ok
        assert result.reason == REASON_CREDENTIAL_SHAPE
        assert not channel.events_path.exists()


# ── Behaviour 7 — concurrency ───────────────────────────────────────────────


class TestConcurrency:
    def test_concurrent_appends_do_not_corrupt_the_ledger(self, fake_install: Path):
        first = ObserverChannel(install_root=fake_install)
        second = ObserverChannel(install_root=fake_install)
        failures: list[str] = []

        def writer(channel: ObserverChannel, index: int) -> None:
            try:
                for step in range(25):
                    result = channel.append_event(
                        **_event_kwargs(steps_used=step, instance_id=f"inst-{index}")
                    )
                    if not result.ok:
                        failures.append(result.reason)
            except Exception as exc:  # pragma: no cover - a failure is a failure
                failures.append(repr(exc))

        threads = []
        for index in range(8):
            channel = first if index % 2 == 0 else second
            threads.append(threading.Thread(target=writer, args=(channel, index)))
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)

        assert failures == []
        lines = [
            line
            for line in first.events_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 200
        records = [json.loads(line) for line in lines]
        assert len({record["event_id"] for record in records}) == 200

    def test_concurrent_snapshot_writes_leave_a_complete_file(self, fake_install: Path):
        channel = ObserverChannel(install_root=fake_install)
        failures: list[str] = []

        def writer(index: int) -> None:
            try:
                result = channel.write_snapshot({"writer": index})
                if not result.ok:
                    failures.append(result.reason)
            except Exception as exc:  # pragma: no cover
                failures.append(repr(exc))

        threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)

        assert failures == []
        snapshot = read_snapshot(channel.channel_dir)
        assert isinstance(snapshot, dict)
        assert snapshot["writer"] in range(8)

    def test_concurrent_appends_from_two_processes_do_not_corrupt_the_ledger(
        self, fake_install: Path
    ):
        """The advisory lock is CROSS-PROCESS — prove it, do not assert it.

        Two separate interpreters append to the same channel at the same
        time; the ledger must end up with every line intact and every
        event id unique.
        """
        child = (
            "import sys, uuid\n"
            "from daemon.services.observer_channel import ObserverChannel\n"
            "root, tag, count = sys.argv[1], sys.argv[2], int(sys.argv[3])\n"
            "channel = ObserverChannel(install_root=root)\n"
            "for index in range(count):\n"
            "    result = channel.append_event(\n"
            "        kind='turn_budget_trip',\n"
            "        instance_id='inst-' + tag,\n"
            "        lane='developer',\n"
            "        steps_used=index,\n"
            "        budget=100,\n"
            "        ceiling=300,\n"
            "        marker='turn-budget-terminal-' + uuid.uuid4().hex,\n"
            "        evidence='/tmp/evidence/' + tag,\n"
            "    )\n"
            "    assert result.ok, result.as_dict()\n"
        )
        channel = ObserverChannel(install_root=fake_install)
        processes = [
            subprocess.Popen(
                [sys.executable, "-c", child, str(fake_install), tag, "20"],
                cwd=str(Path(__file__).resolve().parents[3]),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for tag in ("alpha", "beta")
        ]
        for process in processes:
            stdout, stderr = process.communicate(timeout=180)
            assert process.returncode == 0, stderr.decode("utf-8", "replace")

        lines = [
            line
            for line in channel.events_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 40
        records = [json.loads(line) for line in lines]
        assert len({record["event_id"] for record in records}) == 40


# ── Behaviour 8 — the outside reader ────────────────────────────────────────


class TestReader:
    def test_state_can_be_read_alone(self, channel: ObserverChannel):
        channel.write_snapshot({"steps_used": 99})
        assert read_snapshot(channel.channel_dir) == {"steps_used": 99}

    def test_a_missing_snapshot_reads_as_none(self, channel: ObserverChannel):
        assert read_snapshot(channel.channel_dir) is None

    def test_both_generations_are_read_oldest_first(self, small_channel: ObserverChannel):
        for index in range(7):
            assert small_channel.append_event(**_event_kwargs(steps_used=index)).ok
        events = read_events(small_channel.channel_dir)
        steps = [event["steps_used"] for event in events]
        # The retained history is chronological: the rotated generation
        # (older) first, then the current ledger (newer).
        assert steps == sorted(steps)
        assert steps == [3, 4, 5, 6]

    def test_the_rotated_generation_can_be_excluded(self, small_channel: ObserverChannel):
        for index in range(5):
            assert small_channel.append_event(**_event_kwargs(steps_used=index)).ok
        current_only = read_events(small_channel.channel_dir, include_rotated=False)
        assert [event["steps_used"] for event in current_only] == [3, 4]

    def test_events_can_be_found_by_kind(self, channel: ObserverChannel):
        assert channel.append_event(**_event_kwargs(kind=KIND_TURN_BUDGET_TRIP)).ok
        assert channel.append_event(**_event_kwargs(kind=KIND_LOOP_TERMINATION)).ok
        assert channel.append_event(**_event_kwargs(kind=KIND_LOOP_TERMINATION)).ok
        trips = find_events(channel.channel_dir, KIND_TURN_BUDGET_TRIP)
        loops = find_events(channel.channel_dir, KIND_LOOP_TERMINATION)
        assert len(trips) == 1
        assert len(loops) == 2

    def test_the_reader_needs_nothing_from_the_daemon(self, channel: ObserverChannel):
        channel.write_snapshot({"steps_used": 1})
        channel.append_event(**_event_kwargs())
        payload = read_channel(channel.channel_dir)
        assert payload["state"] == {"steps_used": 1}
        assert len(payload["events"]) == 1

    def test_the_package_imports_nothing_from_daemon(self):
        package_dir = Path(writer_module.__file__).resolve().parent
        pattern = re.compile(r"^\s*(?:from\s+daemon[\s.]|import\s+daemon\b)", re.MULTILINE)
        for path in sorted(package_dir.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            assert not pattern.search(source), f"{path.name} imports from daemon/"


# ── The vocabulary + the typed boundary ─────────────────────────────────────


class TestVocabularyAndBoundary:
    def test_the_kind_constants_are_the_documented_vocabulary(self):
        assert KIND_TURN_BUDGET_TRIP == "turn_budget_trip"
        assert KIND_LOOP_TERMINATION == "loop_termination"
        # The vocabulary GREW: the RAM-guard lane writes two kinds into the
        # shared channel (`containment_kill` and its CORRECTION kind), so
        # an operator enumerating the kinds must see them (fix cluster G).
        assert set(KNOWN_KINDS) == {
            KIND_TURN_BUDGET_TRIP,
            KIND_LOOP_TERMINATION,
            KIND_CONTAINMENT_KILL,
            KIND_CONTAINMENT_KILL_UNSUCCEEDED,
        }

    def test_the_two_terminators_are_distinguishable_without_the_logs(
        self, channel: ObserverChannel
    ):
        channel.append_event(**_event_kwargs(kind=KIND_TURN_BUDGET_TRIP))
        channel.append_event(**_event_kwargs(kind=KIND_LOOP_TERMINATION))
        kinds = {event["kind"] for event in read_events(channel.channel_dir)}
        assert kinds == {KIND_TURN_BUDGET_TRIP, KIND_LOOP_TERMINATION}

    def test_the_public_boundary_never_raises(self, tmp_path: Path):
        empty = tmp_path / "no-releases"
        empty.mkdir()
        channel = ObserverChannel(module_root=empty, cwd=empty)
        snapshot = channel.write_snapshot({"steps_used": 1})
        event = channel.append_event(**_event_kwargs())
        assert not snapshot.ok and not event.ok
        assert snapshot.reason and event.reason
        assert isinstance(snapshot.as_dict(), dict)

    def test_a_non_mapping_snapshot_is_refused(self, channel: ObserverChannel):
        result = channel.write_snapshot(["not", "a", "mapping"])
        assert not result.ok
        assert result.reason == "invalid_field_type"
        assert not channel.state_path.exists()

    def test_a_non_integer_counter_never_raises(self, channel: ObserverChannel):
        result = channel.append_event(**_event_kwargs(steps_used="not-a-number"))
        assert not result.ok
        assert result.reason == "invalid_field_type"
        assert not channel.events_path.exists()


class _FlockUnavailable:
    """A stub ``fcntl`` whose ``flock`` ALWAYS fails (the lock is gone).

    Keeps the ``LOCK_EX`` / ``LOCK_UN`` attributes the writer module
    reads, so the stub is a drop-in replacement for the real module.
    """

    LOCK_EX = fcntl.LOCK_EX
    LOCK_UN = fcntl.LOCK_UN

    @staticmethod
    def flock(fd, op):
        raise OSError("flock unavailable (test stub)")


class TestLockRefusal:
    """FIX 5 (D-B6-1) — the lock is LOAD-BEARING: no lock, no write.

    The old best-effort lock let two writers at the cap BOTH rotate; the
    second ``os.replace`` then moved a file already holding the first
    writer's fresh line — silently LOSING it.  A writer that cannot take
    the lock must REFUSE with ``io_failed`` and never proceed unlocked.
    """

    def test_lock_failure_refuses_the_append_and_never_rotates_or_loses_an_event(
        self, small_channel: ObserverChannel, monkeypatch
    ):
        # Fill the ledger to the cap so the NEXT append would ROTATE
        # (_rotate_if_needed fires on the append that crosses the cap).
        for index in range(3):
            assert small_channel.append_event(**_event_kwargs(steps_used=index)).ok
        events_path = small_channel.events_path
        assert events_path is not None
        assert len(events_path.read_text(encoding="utf-8").splitlines()) == 3
        assert not small_channel.rotated_events_path.exists()

        # Break the lock: every flock fails from here on.
        monkeypatch.setattr(writer_module, "fcntl", _FlockUnavailable)

        result = small_channel.append_event(**_event_kwargs(steps_used=99))

        # REFUSED with the typed reason — and it does NOT raise.
        assert not result.ok
        assert result.reason == REASON_IO_FAILED

        # The events written BEFORE the lock broke are NOT lost, and the
        # writer never proceeded UNLOCKED: nothing new was appended.
        lines = [
            line
            for line in events_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(lines) == 3
        assert json.loads(lines[-1])["steps_used"] == 2

        # NO rotation happened: events.jsonl.1 does NOT exist.
        assert not small_channel.rotated_events_path.exists()

    def test_lock_failure_refuses_the_snapshot(self, channel: ObserverChannel, monkeypatch):
        # write_snapshot takes the SAME lock — it must refuse the same way.
        assert channel.write_snapshot({"steps_used": 1}).ok
        before = channel.state_path.read_bytes()

        monkeypatch.setattr(writer_module, "fcntl", _FlockUnavailable)

        result = channel.write_snapshot({"steps_used": 2})
        assert not result.ok
        assert result.reason == REASON_IO_FAILED
        # Nothing was written unlocked: the snapshot is untouched.
        assert channel.state_path.read_bytes() == before


class TestStaleTempReaper:
    """FIX 7e — orphaned snapshot temps are reaped BEST-EFFORT at open.

    A ``SIGKILL`` between ``os.open`` and ``os.replace`` orphans a
    ``.state.json.tmp-<32-hex>`` file; the sweep removes temp-SHAPED
    files older than the max age and NEVER touches a young in-flight
    temp (which may belong to a concurrent writer) or a live member.
    """

    def test_only_stale_temp_files_are_swept_at_channel_open(self, channel: ObserverChannel):
        directory = channel.channel_dir
        assert directory is not None
        directory.mkdir(parents=True, exist_ok=True)
        stale = directory / (".state.json.tmp-" + uuid.uuid4().hex)
        stale.write_bytes(b"orphaned by a SIGKILL")
        fresh = directory / (".state.json.tmp-" + uuid.uuid4().hex)
        fresh.write_bytes(b"a concurrent writer's in-flight temp")
        old = time.time() - 2 * 3600
        os.utime(stale, (old, old))

        # The public write triggers channel open (_ensure_dir -> sweep).
        result = channel.write_snapshot({"steps_used": 1})
        assert result.ok, result.as_dict()

        assert not stale.exists(), "the stale orphan was not reaped"
        assert fresh.exists(), "a YOUNG in-flight temp was touched"
        assert channel.state_path.exists()

    def test_the_sweep_never_touches_the_live_members(self, channel: ObserverChannel):
        channel.write_snapshot({"steps_used": 1})
        channel.append_event(**_event_kwargs())
        directory = channel.channel_dir
        assert directory is not None
        # A second channel open must not eat the live members.
        channel.write_snapshot({"steps_used": 2})
        assert channel.state_path.exists()
        assert (directory / "events.jsonl").exists()
        assert not (directory / "events.jsonl.1").exists()


class TestEnsureDirModes:
    """FIX 7f — EVERY missing ancestor is created 0700, not just the leaf.

    ``mkdir(parents=True, mode=0o700)`` applies the mode to the LEAF
    only; the intermediate ancestors between the install root and the
    channel directory would inherit the umask default.  The test walks
    the ancestor chain BELOW the install root, so it holds wherever the
    channel resolves.
    """

    def test_every_missing_ancestor_is_created_0700(self, fake_install: Path):
        channel = ObserverChannel(install_root=fake_install)
        directory = channel.channel_dir
        assert directory is not None
        # The ancestor chain BELOW the install root, deepest first.
        ancestors = []
        cursor = directory
        while fake_install in cursor.parents:
            ancestors.append(cursor)
            cursor = cursor.parent
        assert ancestors, "the channel must live BELOW the install root"
        assert all(not ancestor.exists() for ancestor in ancestors)

        assert channel.write_snapshot({"steps_used": 1}).ok

        for ancestor in ancestors:
            assert ancestor.is_dir(), ancestor
            assert ancestor.stat().st_mode & 0o777 == 0o700, ancestor


class TestSharedStateDirResolution:
    """FIX 6 — the channel lives in the SHARED state directory.

    The ruled contract: ONE directory on the install tree — NOT a
    release dir, NOT /tmp — ONE fixed path, shared by EVERY writer,
    whose members are ``state.json`` (the RAM guard's budget snapshot)
    and ``events.jsonl``.  The historical ``data/observer_channel``
    location would have forked the channel into TWO directories.
    """

    def test_the_production_shaped_resolution_lands_in_the_shared_state_dir(
        self, fake_install: Path
    ):
        resolution = resolve_channel_dir(install_root=fake_install)
        assert resolution.ok, resolution
        expected = fake_install / ".agents" / "shared" / "state"
        assert Path(resolution.path) == expected
        # NOT under data/ — the historical location is retired.
        assert "data" not in Path(resolution.path).parts

        # The MEMBERS land in that directory, not somewhere else.
        channel = ObserverChannel(install_root=fake_install)
        assert channel.write_snapshot({"steps_used": 1}).ok
        assert channel.append_event(**_event_kwargs()).ok
        assert (expected / "state.json").exists()
        assert (expected / "events.jsonl").exists()

        # The exported constant carries the live sub-path (the same
        # sub-path the RAM guard's publisher resolves).
        from daemon.services.observer_channel import STATE_SUBDIR

        assert STATE_SUBDIR == Path(".agents") / "shared" / "state"

    def test_the_package_docstring_claims_reader_only_no_daemon(self):
        # FIX 7g — "needs no daemon" is a READER claim.  The in-tree
        # import executes daemon/__init__.py (which installs a logging
        # filter at import time — pre-existing), so the package must not
        # claim import-level daemon-free usability.
        package_doc = observer_channel_package.__doc__ or ""
        writer_doc = writer_module.__doc__ or ""
        assert "READER NEEDS NO DAEMON" in package_doc
        assert "fully usable with no daemon config running" not in package_doc
        assert "fully usable with no daemon config" not in writer_doc
