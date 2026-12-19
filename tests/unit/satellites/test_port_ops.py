"""Unit tests for the port occupancy layer (D5): tri-state lookup, identity
pre-check, re-verify, and the SIGTERM→SIGKILL ladder.

EVERYTHING is fixture-driven: an injected tmp ``proc_root`` (no real /proc),
injected ``kill_fn``/``sleep_fn``/``clock`` (no real signals, no real waiting).
The ports are fenced test values (never 9850/9851/9852).
"""

from __future__ import annotations

import hashlib
import shutil
import signal
from pathlib import Path

import pytest

from daemon.satellites.port_ops import (
    classify_occupant,
    is_ours,
    listener_inodes_for_port,
    normalise_attribution_root,
    probe_occupants,
    reverify_occupant,
    terminate_by_port,
)

#: Fenced test port (never 9850/9851/9852).
PORT = 19861
PORT_HEX = f"{PORT:04X}"
INODE_A = "11111"
INODE_B = "22222"
CGROUP_LEAF = (
    "0::/user.slice/user-1000.slice/user@1000.service/app.slice/"
    "ensemble-satellite-views@dev-fenced-rig.service"
)
CGROUP_PATH = CGROUP_LEAF.split("0::", 1)[1]


# ── fixture builders ──────────────────────────────────────────────────────


def _table_text(rows: list[tuple[str, str, str]]) -> str:
    header = (
        "  sl  local_address rem_address   st tx_queue rx_queue "
        "tr tm->when retrnsmt   uid  timeout inode"
    )
    lines = [header]
    for port_hex, state, inode in rows:
        lines.append(
            f"   0: 00000000:{port_hex} 00000000:0000 {state} "
            f"00000000:00000000 00:00000000 00000000  1000        0 {inode} "
            "1 0000000000000000 100 0 0 10 0"
        )
    return "\n".join(lines) + "\n"


def _write_tables(proc_root: Path, tcp_rows=(), tcp6_rows=()) -> None:
    net = proc_root / "net"
    net.mkdir(parents=True, exist_ok=True)
    (net / "tcp").write_text(_table_text(list(tcp_rows)))
    (net / "tcp6").write_text(_table_text(list(tcp6_rows)))


def _stat_text(pid: int, starttime: int, ppid: int = 1) -> str:
    # After the comm field: state ppid ... starttime (post-comm index 19).
    fields = [
        "S", str(ppid), str(pid), str(pid), "0", str(pid), "0",
        "0", "0", "0", "0", "0", "0", "0", "0", "20", "0", "1", "0",
        str(starttime),
    ]
    return f"{pid} (ensemble-prod) " + " ".join(fields) + "\n"


def _make_install(root: Path, release: str = "v1.0.0") -> Path:
    rel = root / "releases" / release
    rel.mkdir(parents=True, exist_ok=True)
    (rel / "launcher.sh").write_text("#!/bin/sh\n")
    binary = rel / "ensemble-prod"
    binary.write_text("")
    return binary


def _add_holder(
    proc_root: Path,
    pid: int,
    inode: str,
    *,
    starttime: int = 5000,
    ppid: int = 1,
    exe_target: Path | None = None,
    cwd_target: Path | None = None,
    cmdline: bytes = b"/opt/x/ensemble-prod\x00satellite-exec\x00",
    cgroup: str = CGROUP_LEAF,
) -> None:
    pid_dir = proc_root / str(pid)
    (pid_dir / "fd").mkdir(parents=True, exist_ok=True)
    (pid_dir / "stat").write_text(_stat_text(pid, starttime, ppid))
    (pid_dir / "cmdline").write_bytes(cmdline)
    (pid_dir / "cgroup").write_text(cgroup + "\n")
    if exe_target is not None:
        (pid_dir / "exe").symlink_to(str(exe_target))
    if cwd_target is not None:
        (pid_dir / "cwd").symlink_to(str(cwd_target))
    (pid_dir / "fd" / "3").symlink_to(f"socket:[{inode}]")


class _Clock:
    """A deterministic clock: time advances only when sleep_fn is awaited."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, delta: float) -> None:
        self.now += delta


def _occupied(tmp_path: Path):
    """An 'ours' occupant on PORT + its install root, plus the probe result."""
    proc = tmp_path / "proc"
    install = tmp_path / "install"
    binary = _make_install(install)
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [])
    _add_holder(proc, 4242, INODE_A, starttime=5000, exe_target=binary)
    occupancy = probe_occupants(proc, port=PORT)
    assert occupancy.tables_state == "ok"
    assert occupancy.holders, occupancy.detail
    return proc, install, occupancy


# ── tri-state inode lookup ────────────────────────────────────────────────


def test_listener_inodes_ok_wildcard_and_dual_stack(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [(PORT_HEX, "0A", INODE_B)])
    lookup = listener_inodes_for_port(proc, port=PORT)
    assert lookup.state == "ok"
    assert lookup.inodes == frozenset({INODE_A, INODE_B})


def test_listener_inodes_ignores_non_listen_and_other_ports(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(
        proc,
        [
            (PORT_HEX, "01", INODE_A),  # ESTABLISHED — not a listener
            ("1389", "0A", INODE_B),  # port 5001 — not MY port
        ],
        [],
    )
    lookup = listener_inodes_for_port(proc, port=PORT)
    assert lookup.state == "ok"
    assert lookup.inodes == frozenset()


def test_listener_inodes_ok_empty_tables(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [], [])
    lookup = listener_inodes_for_port(proc, port=PORT)
    assert lookup.state == "ok"
    assert lookup.inodes == frozenset()


def test_listener_inodes_unreadable_when_tcp_missing(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [], [])  # both exist
    (proc / "net" / "tcp").unlink()  # tcp gone, tcp6 present
    lookup = listener_inodes_for_port(proc, port=PORT)
    assert lookup.state == "unreadable"


def test_listener_inodes_unreadable_when_tcp6_missing(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [], [])
    (proc / "net" / "tcp6").unlink()
    lookup = listener_inodes_for_port(proc, port=PORT)
    assert lookup.state == "unreadable"


def test_listener_inodes_unreadable_when_headerless(tmp_path):
    proc = tmp_path / "proc"
    net = proc / "net"
    net.mkdir(parents=True)
    (net / "tcp").write_text("garbage without a header\n")
    (net / "tcp6").write_text(_table_text([]))
    lookup = listener_inodes_for_port(proc, port=PORT)
    assert lookup.state == "unreadable"


def test_listener_inodes_unreadable_when_net_dir_absent(tmp_path):
    lookup = listener_inodes_for_port(tmp_path / "nope", port=PORT)
    assert lookup.state == "unreadable"


# ── occupancy probe + attribution ────────────────────────────────────────


def test_probe_resolves_our_holder(tmp_path):
    proc, install, occupancy = _occupied(tmp_path)
    assert len(occupancy.holders) == 1
    snapshot = occupancy.holders[0]
    assert snapshot.pid == 4242
    assert snapshot.starttime == 5000
    assert snapshot.inode == INODE_A
    assert snapshot.attribution_raw is not None
    assert Path(snapshot.attribution_raw).name == "v1.0.0"
    assert snapshot.attribution_root_normalised == str(Path(install).resolve())
    assert snapshot.cgroup_leaf == CGROUP_PATH
    raw_cmdline = b"/opt/x/ensemble-prod\x00satellite-exec\x00"
    assert snapshot.cmdline_sha256 == hashlib.sha256(raw_cmdline).hexdigest()
    assert snapshot.argv0 == "/opt/x/ensemble-prod"
    assert classify_occupant(snapshot, install) == "ours"


def test_probe_foreign_holder(tmp_path):
    proc = tmp_path / "proc"
    foreign_binary = _make_install(tmp_path / "other-install", release="v9.9.9")
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [])
    _add_holder(proc, 4242, INODE_A, exe_target=foreign_binary)
    occupancy = probe_occupants(proc, port=PORT)
    assert len(occupancy.holders) == 1
    snapshot = occupancy.holders[0]
    assert classify_occupant(snapshot, tmp_path / "install") == "foreign"


def test_probe_unattributable_holder(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [])
    _add_holder(proc, 4242, INODE_A)  # no exe, no cwd
    occupancy = probe_occupants(proc, port=PORT)
    snapshot = occupancy.holders[0]
    assert snapshot.attribution_raw is None
    assert snapshot.attribution_root_normalised is None
    assert classify_occupant(snapshot, tmp_path / "install") == "unattributable"


def test_probe_holders_unresolvable(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [(PORT_HEX, "0A", "99999")], [])  # inode with no holder pid
    occupancy = probe_occupants(proc, port=PORT)
    assert occupancy.tables_state == "ok"
    assert occupancy.holders == ()
    assert occupancy.holders_unresolvable is True
    assert occupancy.unresolved_inodes == frozenset({"99999"})
    assert occupancy.inode_holders == {}


def test_probe_dual_stack_one_pid_maps_both_inodes(tmp_path):
    """One pid holding two LISTEN inodes (dual-stack) ⇒ BOTH mapped.

    ``find_listener_holders`` breaks after the first inode match per pid, so
    the snapshot is reported with ONE inode; per-inode accounting must still
    map both to the pid and resolve nothing as unresolved.
    """
    proc = tmp_path / "proc"
    install = tmp_path / "install"
    binary = _make_install(install)
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [(PORT_HEX, "0A", INODE_B)])
    _add_holder(proc, 4242, INODE_A, exe_target=binary)
    (proc / "4242" / "fd" / "4").symlink_to(f"socket:[{INODE_B}]")
    occupancy = probe_occupants(proc, port=PORT)
    assert occupancy.tables_state == "ok"
    assert occupancy.inode_holders == {INODE_A: 4242, INODE_B: 4242}
    assert occupancy.unresolved_inodes == frozenset()
    assert occupancy.holders_unresolvable is False
    assert len(occupancy.holders) == 1
    snapshot = occupancy.holders[0]
    assert set(snapshot.inodes) == {INODE_A, INODE_B}
    # Compat: ``inode`` stays the FIRST of ``inodes``.
    assert snapshot.inode == snapshot.inodes[0]


def test_probe_two_inodes_one_resolvable_flags_other(tmp_path):
    proc = tmp_path / "proc"
    install = tmp_path / "install"
    binary = _make_install(install)
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [(PORT_HEX, "0A", INODE_B)])
    _add_holder(proc, 4242, INODE_A, exe_target=binary)  # INODE_B has no pid
    occupancy = probe_occupants(proc, port=PORT)
    assert occupancy.inode_holders == {INODE_A: 4242}
    assert occupancy.unresolved_inodes == frozenset({INODE_B})
    assert occupancy.holders_unresolvable is True
    assert INODE_B in occupancy.detail


async def test_ladder_refuses_unresolved_inode_without_signal(tmp_path):
    proc = tmp_path / "proc"
    install = tmp_path / "install"
    binary = _make_install(install)
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [(PORT_HEX, "0A", INODE_B)])
    _add_holder(proc, 4242, INODE_A, exe_target=binary)  # INODE_B invisible
    occupancy = probe_occupants(proc, port=PORT)
    assert occupancy.unresolved_inodes == frozenset({INODE_B})
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        kill_fn=lambda pid, sig: calls.append((pid, sig)),
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=install,
    )
    assert result.outcome == "refused-occupant"
    assert calls == []
    assert result.signal_log == []
    assert INODE_B in result.detail


def test_probe_tables_unreadable(tmp_path):
    occupancy = probe_occupants(tmp_path / "no-proc", port=PORT)
    assert occupancy.tables_state == "unreadable"


# ── normalisation + containment ──────────────────────────────────────────


def test_normalise_release_dir_to_install_root(tmp_path):
    install = tmp_path / "install"
    binary = _make_install(install)
    release_dir = binary.parent
    assert normalise_attribution_root(str(release_dir)) == str(install.resolve())


def test_normalise_non_release_path_as_is(tmp_path):
    plain = tmp_path / "somewhere"
    plain.mkdir()
    assert normalise_attribution_root(str(plain)) == str(plain.resolve())
    assert normalise_attribution_root(None) is None
    assert normalise_attribution_root("<unreadable>") is None


def test_is_ours_containment(tmp_path):
    install = tmp_path / "install"
    install.mkdir()
    sub = install / "releases" / "v1"
    sub.mkdir(parents=True)
    other = tmp_path / "other"
    other.mkdir()
    assert is_ours(str(sub), install) is True
    assert is_ours(str(other), install) is False
    assert is_ours(None, install) is False
    assert is_ours(str(install), None) is False


# ── re-verify (W1a) ──────────────────────────────────────────────────────


def test_reverify_ok(tmp_path):
    proc, _install, occupancy = _occupied(tmp_path)
    assert reverify_occupant(occupancy.holders[0], proc_root=proc, port=PORT) is True


def test_reverify_detects_starttime_change(tmp_path):
    proc, _install, occupancy = _occupied(tmp_path)
    (proc / "4242" / "stat").write_text(_stat_text(4242, 6000))  # pid reuse
    assert reverify_occupant(occupancy.holders[0], proc_root=proc, port=PORT) is False


def test_reverify_detects_released_inode(tmp_path):
    proc, _install, occupancy = _occupied(tmp_path)
    (proc / "4242" / "fd" / "3").unlink()  # socket released, process alive
    assert reverify_occupant(occupancy.holders[0], proc_root=proc, port=PORT) is False


def test_reverify_detects_dead_pid(tmp_path):
    proc, _install, occupancy = _occupied(tmp_path)
    shutil.rmtree(proc / "4242")  # process gone
    assert reverify_occupant(occupancy.holders[0], proc_root=proc, port=PORT) is False


# ── the ladder (injected kill/sleep/clock) ───────────────────────────────


async def test_ladder_term_kills(tmp_path):
    proc, install, occupancy = _occupied(tmp_path)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if sig == signal.SIGTERM:
            _write_tables(proc, [], [])
            shutil.rmtree(proc / str(pid))

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        grace_s=10.0,
        verify_s=5.0,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=install,
    )
    assert result.outcome == "killed"
    assert [sig for _pid, sig in calls] == [signal.SIGTERM]


async def test_ladder_term_timeout_then_kill(tmp_path):
    proc, install, occupancy = _occupied(tmp_path)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if sig == signal.SIGKILL:
            _write_tables(proc, [], [])
            shutil.rmtree(proc / str(pid))

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        grace_s=10.0,
        verify_s=5.0,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=install,
    )
    assert result.outcome == "killed"
    assert [sig for _pid, sig in calls] == [signal.SIGTERM, signal.SIGKILL]


async def test_ladder_still_occupied(tmp_path):
    proc, install, occupancy = _occupied(tmp_path)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))  # never frees the port

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        grace_s=10.0,
        verify_s=5.0,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=install,
    )
    assert result.outcome == "port-still-occupied"
    assert [sig for _pid, sig in calls] == [signal.SIGTERM, signal.SIGKILL]


async def test_ladder_reverify_failed_sends_no_signal(tmp_path):
    proc, install, occupancy = _occupied(tmp_path)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))

    # The occupant changed identity between probe and ladder (pid reuse).
    (proc / "4242" / "stat").write_text(_stat_text(4242, 6000))

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        grace_s=10.0,
        verify_s=5.0,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=install,
    )
    assert result.outcome == "reverify-failed"
    assert calls == []


async def test_ladder_refuses_foreign_before_signal(tmp_path):
    proc = tmp_path / "proc"
    foreign_binary = _make_install(tmp_path / "foreign-install", release="v9.9.9")
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [])
    _add_holder(proc, 4242, INODE_A, exe_target=foreign_binary)
    occupancy = probe_occupants(proc, port=PORT)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=tmp_path / "our-install",
    )
    assert result.outcome == "refused-occupant"
    assert calls == []


async def test_ladder_refuses_unresolvable_before_signal(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [(PORT_HEX, "0A", "99999")], [])
    occupancy = probe_occupants(proc, port=PORT)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=tmp_path,
    )
    assert result.outcome == "refused-occupant"
    assert calls == []


async def test_ladder_refuses_unreadable_tables(tmp_path):
    occupancy = probe_occupants(tmp_path / "no-proc", port=PORT)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=tmp_path / "no-proc",
        kill_fn=lambda pid, sig: calls.append((pid, sig)),
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=tmp_path,
    )
    assert result.outcome == "refused-occupant"
    assert calls == []


async def test_ladder_kills_unattributable_under_e8d(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A)], [])
    _add_holder(proc, 4242, INODE_A)  # attribution None
    occupancy = probe_occupants(proc, port=PORT)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if sig == signal.SIGTERM:
            _write_tables(proc, [], [])
            shutil.rmtree(proc / str(pid))

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=tmp_path / "install",
    )
    assert result.outcome == "killed"
    assert [sig for _pid, sig in calls] == [signal.SIGTERM]


async def test_ladder_no_occupant(tmp_path):
    proc = tmp_path / "proc"
    _write_tables(proc, [], [])
    occupancy = probe_occupants(proc, port=PORT)
    clock = _Clock()
    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        kill_fn=lambda pid, sig: pytest.fail("must not signal"),
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=tmp_path,
    )
    assert result.outcome == "no-occupant"


async def test_ladder_multiple_holders_deterministic_order(tmp_path):
    proc = tmp_path / "proc"
    install = tmp_path / "install"
    binary = _make_install(install)
    inode_by_pid = {4242: INODE_A, 4243: INODE_B}
    _write_tables(proc, [(PORT_HEX, "0A", INODE_A), (PORT_HEX, "0A", INODE_B)], [])
    for pid, inode in inode_by_pid.items():
        _add_holder(proc, pid, inode, exe_target=binary)
    occupancy = probe_occupants(proc, port=PORT)
    assert [h.pid for h in occupancy.holders] == [4242, 4243]
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    def kill(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if sig == signal.SIGTERM:
            shutil.rmtree(proc / str(pid))
            del inode_by_pid[pid]
            _write_tables(proc, [(PORT_HEX, "0A", inode) for inode in inode_by_pid.values()], [])

    result = await terminate_by_port(
        occupancy,
        port=PORT,
        proc_root=proc,
        kill_fn=kill,
        sleep_fn=clock.sleep,
        clock=clock,
        self_install_root=install,
    )
    assert result.outcome == "killed"
    assert calls == [(4242, signal.SIGTERM), (4243, signal.SIGTERM)]


async def test_ladder_refuses_non_integer_port_without_signal(tmp_path):
    """M8: an un-coercible ``port`` mirrors the siblings' typed-refusal
    posture — ``refused-occupant`` with an empty signal log, never a raw
    ``int()`` exception."""
    _proc, install, occupancy = _occupied(tmp_path)
    clock = _Clock()
    calls: list[tuple[int, int]] = []

    for bad_port in ("not-a-port", None, object()):
        result = await terminate_by_port(
            occupancy,
            port=bad_port,
            proc_root=_proc,
            kill_fn=lambda pid, sig: calls.append((pid, sig)),
            sleep_fn=clock.sleep,
            clock=clock,
            self_install_root=install,
        )
        assert result.outcome == "refused-occupant"
        assert "not an integer port" in result.detail
        assert result.signal_log == [{"step": "guard", "result": "port-invalid"}]
        assert calls == []
