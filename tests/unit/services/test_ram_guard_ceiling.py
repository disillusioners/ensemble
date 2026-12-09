"""Substrate tier — the per-execution ceiling detector (D2).

The detector is PURE and INJECTABLE — every fixture here is a mocked
``proc_root``; the host is never read.

**The contract (D2, verbatim):**

    ceiling = clamp(RAM_GUARD_CEILING_FRACTION × MemAvailable_at_spawn,
                    RAM_GUARD_CEILING_FLOOR_BYTES,
                    RAM_GUARD_CEILING_HARD_CAP_BYTES)

``MemTotal`` is NEVER an input.  The pins below are the ones the
Emperor named: the ceiling is independent of total RAM, it clamps at the
cap and at the floor, and an unreadable ``MemAvailable`` yields the
STATED floor fallback (never unlimited, never the legacy 0.7 ×
MemTotal).
"""

from __future__ import annotations

import logging

from daemon.services.ram_guard.ceiling import (
    CEILING_SOURCE_EXPLICIT,
    CEILING_SOURCE_FLOOR_FALLBACK,
    CEILING_SOURCE_MEM_AVAILABLE,
    MIB,
    RAM_GUARD_CEILING_FLOOR_BYTES,
    RAM_GUARD_CEILING_FRACTION,
    RAM_GUARD_CEILING_HARD_CAP_BYTES,
    derive_ceiling_bytes,
    resolve_execution_ceiling,
)
from daemon.services.ram_guard.platform.memory_info import (
    read_mem_available_bytes,
    read_mem_total_bytes,
)
from tests.unit.services.ram_guard_fixtures import write_proc_tree

MIB_ = MIB


def build_host(
    tmp_path,
    *,
    mem_total_mib: int | None = 11_952,
    mem_available_mib: int | None = 9_619,
    omit_meminfo: bool = False,
):
    """A mocked host — a ``proc_root`` carrying a meminfo."""
    proc_root = write_proc_tree(
        tmp_path / "proc",
        [],
        mem_total_kb=None if mem_total_mib is None else mem_total_mib * 1024,
        mem_available_kb=(
            None if mem_available_mib is None else mem_available_mib * 1024
        ),
    )
    if omit_meminfo:
        (proc_root / "meminfo").unlink(missing_ok=True)
    return proc_root


# ── The Emperor's pin 1: the ceiling is INDEPENDENT of MemTotal ────────────


def test_the_ceiling_is_independent_of_memtotal(tmp_path):
    """Vary MemTotal, hold MemAvailable ⇒ the SAME ceiling."""
    a = build_host(tmp_path / "a", mem_total_mib=11_952, mem_available_mib=9_619)
    b = build_host(tmp_path / "b", mem_total_mib=256_000, mem_available_mib=9_619)
    resolved_a, source_a = resolve_execution_ceiling(read_mem_available_bytes(a))
    resolved_b, source_b = resolve_execution_ceiling(read_mem_available_bytes(b))
    assert resolved_a == resolved_b
    assert source_a == source_b == CEILING_SOURCE_MEM_AVAILABLE


def test_memtotal_is_never_an_input_to_the_derived_ceiling(tmp_path):
    """The derivation reads MemAvailable and NOTHING else."""
    root = build_host(tmp_path, mem_total_mib=11_952, mem_available_mib=9_619)
    available = read_mem_available_bytes(root)
    assert available == 9_619 * 1024 * 1024
    resolved, _ = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == derive_ceiling_bytes(available)


def test_a_huge_memtotal_cannot_raise_the_ceiling(tmp_path):
    """A 200 GiB host with a small MemAvailable still gets the small cap."""
    root = build_host(tmp_path, mem_total_mib=204_800, mem_available_mib=1_024)
    resolved, _ = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == int(0.50 * 1_024 * MIB)


# ── The Emperor's pin 2: the clamps ────────────────────────────────────────


def test_the_ceiling_is_clamped_at_the_hard_cap(tmp_path):
    """A huge MemAvailable never exceeds the HARD CAP."""
    root = build_host(tmp_path, mem_total_mib=1_000_000, mem_available_mib=1_000_000)
    resolved, source = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == RAM_GUARD_CEILING_HARD_CAP_BYTES == 4 * 1024 * MIB
    assert source == CEILING_SOURCE_MEM_AVAILABLE


def test_the_ceiling_is_clamped_at_the_floor(tmp_path):
    """A tiny MemAvailable never drops below the FLOOR."""
    root = build_host(tmp_path, mem_total_mib=64, mem_available_mib=1)
    resolved, source = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == RAM_GUARD_CEILING_FLOOR_BYTES == 256 * MIB
    assert source == CEILING_SOURCE_MEM_AVAILABLE


def test_derive_ceiling_bytes_clamps_both_ends():
    assert derive_ceiling_bytes(0) == RAM_GUARD_CEILING_FLOOR_BYTES
    assert derive_ceiling_bytes(10**15) == RAM_GUARD_CEILING_HARD_CAP_BYTES
    mid = 4 * 1024 * MIB
    assert derive_ceiling_bytes(mid) == int(RAM_GUARD_CEILING_FRACTION * mid)


def test_the_cap_wins_when_the_bounds_are_inverted():
    """A misconfigured cap (below the floor) never grants MORE than the cap.

    The config layer REJECTS the inverted pair at load time (a boot
    abort); the clamp is the belt to that suspenders.
    """
    assert (
        derive_ceiling_bytes(
            10**12, floor_bytes=256 * MIB, hard_cap_bytes=64 * MIB
        )
        == 64 * MIB
    )


# ── The Emperor's pin 3: the STATED floor fallback ─────────────────────────


def test_an_unreadable_meminfo_yields_the_stated_floor_fallback(tmp_path, caplog):
    """MemAvailable unreadable ⇒ the FLOOR + the STATED source + one ERROR."""
    root = build_host(tmp_path, omit_meminfo=True)
    with caplog.at_level(logging.ERROR):
        resolved, source = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == RAM_GUARD_CEILING_FLOOR_BYTES
    assert source == CEILING_SOURCE_FLOOR_FALLBACK
    assert any("floor-fallback" in record.getMessage() for record in caplog.records)


def test_the_fallback_is_never_unlimited_and_never_the_legacy_rule(tmp_path):
    """The fallback is the FLOOR — never 0.7 × MemTotal, never unlimited."""
    root = build_host(
        tmp_path, mem_total_mib=11_952, mem_available_mib=None
    )
    resolved, source = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == RAM_GUARD_CEILING_FLOOR_BYTES
    assert source == CEILING_SOURCE_FLOOR_FALLBACK
    legacy = int(0.7 * 11_952 * MIB)
    assert resolved != legacy


def test_a_non_utf8_meminfo_never_raises(tmp_path):
    """A decode error is UNREADABLE, not an exception."""
    root = build_host(tmp_path)
    (root / "meminfo").write_bytes(b"MemAvailable:  \xff\xfe kB\n")
    resolved, source = resolve_execution_ceiling(read_mem_available_bytes(root))
    assert resolved == RAM_GUARD_CEILING_FLOOR_BYTES
    assert source == CEILING_SOURCE_FLOOR_FALLBACK


# ── The explicit operator knob ─────────────────────────────────────────────


def test_the_explicit_ceiling_overrides_the_derived_value(tmp_path):
    root = build_host(tmp_path)
    resolved, source = resolve_execution_ceiling(root, ceiling_mib=3072)
    assert resolved == 3072 * MIB
    assert source == CEILING_SOURCE_EXPLICIT


def test_the_explicit_ceiling_needs_no_meminfo(tmp_path):
    root = build_host(tmp_path, omit_meminfo=True)
    resolved, source = resolve_execution_ceiling(root, ceiling_mib=3072)
    assert resolved == 3072 * MIB
    assert source == CEILING_SOURCE_EXPLICIT


# ── The diagnostics helper ─────────────────────────────────────────────────


def test_memtotal_is_still_readable_as_a_diagnostic(tmp_path):
    """The operator context still reads MemTotal — it is just not an input."""
    root = build_host(tmp_path, mem_total_mib=11_952)
    assert read_mem_total_bytes(root) == 11_952 * 1024 * 1024
