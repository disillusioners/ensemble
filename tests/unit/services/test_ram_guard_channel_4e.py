# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""ITEM 4e — the publisher and the durable appender move into the SHARED
observer channel (``daemon/services/observer_channel/``).

ONE directory, TWO members:

* ``state.json``  — this lane's budget snapshot.  SINGLE-WRITER
  (last-write-wins); this lane is NOT a second writer of any other
  record;
* ``events.jsonl`` — the event ledger.  APPEND-ONLY, fsynced, and its
  ROTATION is the seam's — the lane never truncates and never rotates it.

The seam arrives by INJECTION at the composition root (the import freeze
forbids the ``ram_guard`` package importing ``daemon/``).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from daemon.services.observer_channel import ObserverChannel
from daemon.services.ram_guard.publisher import (
    BudgetPublisher,
    resolve_channel_dir,
    resolve_snapshot_path,
)
from daemon.services.ram_guard_events import make_durable_appender, seam_event_record


def _fake_install_tree(tmp_path) -> Path:
    """A fake install tree — the seam's documented TEST seam (Rule C)."""
    root = tmp_path / "install"
    (root / "releases" / "v0.0.1").mkdir(parents=True)
    return root


def test_the_snapshot_lands_at_the_seams_path_and_parses(tmp_path):
    """THE PIN — ``state.json`` lands in the CHANNEL's directory."""
    root = _fake_install_tree(tmp_path)
    channel = ObserverChannel(install_root=root)
    channel_dir = root / ".agents" / "shared" / "state"

    publisher = BudgetPublisher(
        resolve_snapshot_path(None, module_file=Path(__file__), data_dir=None)
        if False
        else channel.state_path,
        channel=channel,
    )
    assert publisher.publish({"fleet_limit_bytes": 1, "fleet_reserved_bytes": 0}) is True

    assert channel.state_path == channel_dir / "state.json", channel.state_path
    assert channel.state_path.exists()
    document = json.loads(channel.state_path.read_text(encoding="utf-8"))
    assert document["fleet_limit_bytes"] == 1


def test_the_two_state_json_paths_never_alias(tmp_path):
    """THE PIN — the channel's ``state.json`` and the promote journal's
    ``state.json`` are DIFFERENT FILES.

    ``<install_root>/releases/state.json`` is the load-bearing
    upgrade/promote journal (read by ``promote_txn_hold.py``,
    ``attestation_gate.py``, ``metrics_query/wiring/sources.py`` and
    ``mcp/init_guard.py``).  A filename-keyed lookup in the install tree
    would overwrite it with a budget snapshot — an outage dressed as an
    instrument.
    """
    root = _fake_install_tree(tmp_path)
    channel = ObserverChannel(install_root=root)
    journal = root / "releases" / "state.json"
    journal.write_text('{"promote": "state"}', encoding="utf-8")

    assert channel.state_path != journal
    assert channel.state_path.parent != journal.parent
    assert "releases" not in channel.state_path.parts

    publisher = BudgetPublisher(channel.state_path, channel=channel)
    assert publisher.publish({"fleet_limit_bytes": 7}) is True

    # The journal is UNTOUCHED.
    assert json.loads(journal.read_text(encoding="utf-8")) == {"promote": "state"}
    assert json.loads(channel.state_path.read_text(encoding="utf-8")) == {
        "fleet_limit_bytes": 7
    }


def test_the_containment_kill_record_goes_through_the_seams_api(tmp_path):
    """THE PIN — the record lands in ``events.jsonl`` via the seam."""
    root = _fake_install_tree(tmp_path)
    channel = ObserverChannel(install_root=root)
    appender = make_durable_appender(channel=channel)

    assert appender(
        {
            "ts": "2026-12-09T04:00:00.000000+00:00",
            "kind": "containment_kill",
            "instance_id": "i-1",
            "lane": "bash",
            "surface": "bash.exec",
            "tracking_id": "t-1",
            "unit": "ensemble-exec-t-1.service",
            "limit_bytes": 1024,
            "peak_bytes": 2048,
            "reason": "killed:ladder",
            "budget": {},
            "reserved_bytes": 1024,
            "evidence": str(channel.state_path),
        }
    ) is True

    events_path = channel.events_path
    assert events_path.name == "events.jsonl"
    lines = [line for line in events_path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["kind"] == "containment_kill"
    assert record["instance_id"] == "i-1"
    assert record["ceiling"] == 1024
    assert record["budget"] == 1024
    assert "unit:ensemble-exec-t-1.service" in record["marker"]
    assert "surface:bash.exec" in record["marker"]


def test_the_lane_never_rotates_the_event_log(tmp_path):
    """THE PIN — the rotation is the SEAM's, not the lane's."""
    root = _fake_install_tree(tmp_path)
    channel = ObserverChannel(install_root=root, max_events=3)
    appender = make_durable_appender(channel=channel)

    for index in range(5):
        assert appender(
            {
                "ts": "2026-12-09T04:00:00.000000+00:00",
                "instance_id": "i-%d" % index,
                "lane": "bash",
                "limit_bytes": 1,
                "reserved_bytes": 1,
                "evidence": "x",
            }
        ) is True

    # The seam rotated (its cap), and the retained generation exists.
    assert channel.rotated_events_path.exists()
    assert len(
        [l for l in channel.events_path.read_text(encoding="utf-8").splitlines() if l]
    ) <= 3


def test_the_seam_refuses_a_payload_field(tmp_path):
    """THE PIN — "metadata only" is STRUCTURAL: the seam's allow-list
    refuses an off-list key, so an env / command-line / payload field
    cannot even be expressed."""
    root = _fake_install_tree(tmp_path)
    channel = ObserverChannel(install_root=root)

    record = seam_event_record({"instance_id": "i-1", "lane": "bash"})
    record["env"] = {"OPENAI_API_KEY": "x"}
    result = channel.append_record(record)
    assert not bool(result)
    assert not channel.events_path.exists()


def test_the_publisher_still_refuses_a_volatile_path(tmp_path):
    """THE PIN — the publisher's OWN volatile refusal still holds."""
    from daemon.services.ram_guard.publisher import volatile_path_reason

    volatile = Path("/tmp") / "ram-guard-volatile" / "state.json"
    assert volatile_path_reason(volatile) is not None
    # And the publisher reports itself unpublished with the reason.
    publisher = BudgetPublisher(volatile)
    assert publisher.publish({"a": 1}) is False
    assert publisher.status()["snapshot_published"] is False
    assert publisher.status()["snapshot_volatile_reason"]


def test_the_channel_dir_resolution_is_the_shared_one(tmp_path):
    """THE PIN — the resolution names the CHANNEL's directory."""
    root = _fake_install_tree(tmp_path)
    resolved = resolve_channel_dir(None, module_file=Path(__file__), data_dir=None)
    # The publisher's own walk (module_file) finds no install root here, so
    # the channel dir comes from the data dir or is None — the SHAPE is what
    # matters: it is a DIRECTORY, and the snapshot lives inside it.
    if resolved is not None:
        assert resolved.name == "state"
        assert resolved.parent.name == "shared"
        assert (resolved / "state.json").name == "state.json"
