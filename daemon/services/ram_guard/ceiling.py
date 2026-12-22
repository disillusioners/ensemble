"""``ceiling`` — the per-execution ceiling detector (D2).

Contract: the 2026-12-08 tool-level fix, decision D2 (leader-ratified
from the investigation + the Maintenancer's Dec-7 forensics).

**The resolution contract (D2, verbatim):**

    ceiling = clamp(RAM_GUARD_CEILING_FRACTION × MemAvailable_at_spawn,
                    RAM_GUARD_CEILING_FLOOR_BYTES,
                    RAM_GUARD_CEILING_HARD_CAP_BYTES)

**Why ``MemAvailable`` and NOT ``MemTotal`` (the D2 rationale).**
The legacy derivation was ``max(64 MiB, int(0.7 × MemTotal_bytes))``
resolved ONCE AT BOOT.  On the Dec-7 host (``MemTotal`` 11.67 GiB) that
is **8,773,462,835 B = 8.171 GiB = 70 % of the machine** — the guard's
trigger point sat so close to the host's total that the daemon's own
operator memo already recorded it as *"fires at-or-after daemon death —
a disaster line and witness"*.  Two defects, both fixed here:

1. **The wrong input.**  ``MemTotal`` is the machine's WORST case, not
   its CURRENT state; it never shrinks when the host fills.  The kernel
   already publishes the right answer — ``MemAvailable`` is "how much
   can I still allocate before reclaim starts hurting" (it accounts for
   page cache and reclaimable slab).  **``MemTotal`` is NEVER an input
   to the derived ceiling.**
2. **The wrong time.**  A boot-time snapshot is stale within minutes on
   a busy host.  The ceiling is now derived **AT SPAWN**, per execution.

**The measured justification for the defaults** (4 GiB hard cap):
the house sweep convention is ``-n 4``; the measured worst case is
4 workers × 768 MiB + a controller ≈ **3.1–3.2 GiB**, so a 4 GiB cap
admits it with headroom, while a 16-worker fleet (≥ 10 GiB) is blocked
far below the host's death line.  4 GiB is **34 %** of this 11.67 GiB
host (versus 70 % today).

**The fail-closed input rule (D5).**  ``MemAvailable`` unreadable ⇒ the
ceiling falls back to the **FLOOR** with ``ceiling_source =
"floor-fallback"`` — never the legacy 0.7 × MemTotal, never unlimited,
never absent.  The caller emits an ERROR event for that fallback.

**PORTABLE CORE (addendum 2).**  This module reads NOTHING: the
available-memory figure is an INPUT, supplied by the platform seam
(:meth:`MemoryInfo.available_bytes`).  The module therefore contains no
``/proc`` path, no ``platform`` call and no mechanism — it is the
DERIVATION, and a derivation is portable.

**Pure + injectable** (the §4.1 discipline): the available-memory
figure is an argument; unit tests never touch the host.
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ── Module constants (D2) ────────────────────────────────────────────────────

#: The default fraction of ``MemAvailable`` one execution may hold.
RAM_GUARD_CEILING_FRACTION = 0.50

#: The per-execution FLOOR (256 MiB) — also the STATED fallback when
#: ``MemAvailable`` is unreadable.
RAM_GUARD_CEILING_FLOOR_BYTES = 268435456

#: The per-execution HARD CAP (4 GiB) — caps the DERIVED ceiling (0.50 × ``MemAvailable``-at-spawn,
#: floor 256 MiB, re-derived per spawn); the EXPLICIT ``RAM_GUARD_CEILING_MIB`` path is NOT clamped to it (it returns ``ceiling_mib * MIB`` directly, ceiling.py:137-143).
RAM_GUARD_CEILING_HARD_CAP_BYTES = 4294967296

#: The ceiling sources (D2).
CEILING_SOURCE_MEM_AVAILABLE = "mem-available"
CEILING_SOURCE_FLOOR_FALLBACK = "floor-fallback"
CEILING_SOURCE_EXPLICIT = "explicit"

#: Bytes per MiB.
MIB = 1024 * 1024


class CeilingDetectionError(RuntimeError):
    """The available memory could not be detected."""


def clamp(value: int, low: int, high: int) -> int:
    """``min(high, max(low, value))``.

    When the bounds are INVERTED (a cap below the floor) the **cap**
    wins: it is the more restrictive of the two, and a grant above the
    operator's absolute ceiling is the failure mode that matters.  The
    config layer rejects the inverted pair at load time (a boot abort,
    never a silent clamp) — this is the belt to that suspenders.
    """
    return min(int(high), max(int(low), int(value)))


def derive_ceiling_bytes(
    mem_available_bytes: int,
    *,
    fraction: float = RAM_GUARD_CEILING_FRACTION,
    floor_bytes: int = RAM_GUARD_CEILING_FLOOR_BYTES,
    hard_cap_bytes: int = RAM_GUARD_CEILING_HARD_CAP_BYTES,
) -> int:
    """``clamp(fraction × MemAvailable, floor, hard_cap)`` — the D2 derive.

    ``hard_cap_bytes`` caps the DERIVED value this function returns — never
    exceeded on the derived path, on a 200 GiB host or a 1 GiB host (the
    deliberate change from the legacy "never upper-capped" rule, which handed
    one execution 70 % of a 12 GiB host).  The EXPLICIT knob path bypasses this function (NOT clamped).
    """
    raw = int(float(fraction) * int(mem_available_bytes))
    return clamp(raw, int(floor_bytes), int(hard_cap_bytes))


def resolve_execution_ceiling(
    available_bytes: Optional[int],
    *,
    fraction: float = RAM_GUARD_CEILING_FRACTION,
    floor_bytes: int = RAM_GUARD_CEILING_FLOOR_BYTES,
    hard_cap_bytes: int = RAM_GUARD_CEILING_HARD_CAP_BYTES,
    ceiling_mib: Optional[int] = None,
    ceiling_bytes: Optional[int] = None,
) -> tuple[int, str]:
    """The AT-SPAWN resolution → ``(ceiling_bytes, ceiling_source)``.

    NEVER raises — a failed detector must not disarm or kill the daemon.

    * an EXPLICIT ``ceiling_mib`` (the operator knob) overrides the
      derived value entirely and reports ``"explicit"``;
    * ``available_bytes is None`` (the platform cannot answer) ⇒ the
      **FLOOR** with ``"floor-fallback"`` (the STATED fallback — never
      unlimited, never the legacy 0.7 × MemTotal).  ONE ERROR-level log
      line is emitted;
    * otherwise ⇒ ``derive_ceiling_bytes`` with ``"mem-available"``.

    The available-memory figure is supplied by the PLATFORM seam
    (:meth:`MemoryInfo.available_bytes`) — this function reads nothing.
    """
    if ceiling_mib is not None:
        return int(ceiling_mib) * MIB, CEILING_SOURCE_EXPLICIT
    if ceiling_bytes is not None:
        # The EXPLICIT byte ceiling — the injected/operator override.  It
        # is NOT clamped to the floor: an explicit ceiling is a stated
        # request (the test seam asks for a deliberately tiny ceiling).
        return int(ceiling_bytes), CEILING_SOURCE_EXPLICIT
    if available_bytes is None:
        logger.error(
            "ram-guard: the platform cannot report the available memory — "
            "falling back to the per-execution FLOOR %d bytes "
            "(ceiling_source=floor-fallback); this is a REDUCED ceiling, "
            "never an unlimited one",
            int(floor_bytes),
        )
        return int(floor_bytes), CEILING_SOURCE_FLOOR_FALLBACK
    return (
        derive_ceiling_bytes(
            int(available_bytes),
            fraction=fraction,
            floor_bytes=floor_bytes,
            hard_cap_bytes=hard_cap_bytes,
        ),
        CEILING_SOURCE_MEM_AVAILABLE,
    )


__all__ = [
    "CEILING_SOURCE_EXPLICIT",
    "CEILING_SOURCE_FLOOR_FALLBACK",
    "CEILING_SOURCE_MEM_AVAILABLE",
    "MIB",
    "RAM_GUARD_CEILING_FLOOR_BYTES",
    "RAM_GUARD_CEILING_FRACTION",
    "RAM_GUARD_CEILING_HARD_CAP_BYTES",
    "CeilingDetectionError",
    "clamp",
    "derive_ceiling_bytes",
    "resolve_execution_ceiling",
]
