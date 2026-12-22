"""Room liveness + revive POLICY — the pure decision layer of the room.

WHAT LIVES HERE (and nothing else)
-----------------------------------
This module is the ONE home of the *decisions* the room delivery
truthfulness work makes:

* the REVIVE WINDOW — how long a TERMINAL seat stays revivable;
* the PER-SEAT ROLLING-HOUR REVIVE BUDGET — how many revives one seat
  may consume inside one rolling hour;
* the KILL-SWITCH — the env flag that turns the revive behaviour off;
* the LIVENESS VOCABULARY — ``live`` / ``sleeping`` / ``gone``;
* the PURE CLASSIFIER — ``(status, age) → liveness``;
* the SHARED OUTCOME + REASON vocabulary — the strings the delivery
  router produces and the room tool renders.

It holds NO I/O: no engine, no session, no DB read, no daemon import.
Every symbol here is importable and callable from a unit test with no
fixtures — that is what makes the three sibling lanes (the interrupt
lanes, the ``[TEAM ROOM]`` block, the room tool) able to agree on ONE
truth about a seat instead of each re-deriving its own.

WHY THE POLICY IS NEEDED (the measured trap)
---------------------------------------------
An ACTIVE membership row means "this instance is a MEMBER of the
room" — it does NOT mean "this seat can be woken right now". On the
live system room the roster and the liveness are two different
questions, and the measured crosstab was:

    completed | active   12 seats
    idle      | active    2 seats
    running   | active    1 seat
    (no instance row) | active  1 seat

Twelve of the fifteen ACTIVE seats were TERMINAL — the between-turns
resting state of a live agent. Status alone therefore CANNOT decide
liveness, and a roster-driven "is this seat alive?" answer bounces
real interrupts (the one observed ``@`` in the room hit a seat that
had been idle for 17 minutes and STILL bounced).

The classifier therefore takes BOTH facts: the instance status AND the
age of the seat's last turn (``instances.last_activity_at`` — the only
measured "last turn ended" field). A TERMINAL seat with a RECENT last
turn is ``sleeping`` (wakeable); a TERMINAL seat with an OLD or
UNKNOWN last turn is ``gone`` (nothing to wake).

THE NUMBERS (measured — do not "tune" them by feel)
----------------------------------------------------
* ``ROOM_REVIVE_WINDOW_SECONDS = 21600`` (6h). The live data: the ONE
  observed ``@`` hit a seat idle for 17 minutes and STILL bounced;
  the same seat was addressed four times over a 4.16h span (target
  ages at post time 0.28h / 1.73h / 2.68h / 4.16h), so a 2h window
  would STILL bounce two of those four. 6h covers 12 of the 15
  completed-target routes (2h covers 10 of 15) while still excluding a
  route target that was 22.9h old at post time (a 24h window would
  revive a seat gone since yesterday).
* ``ROOM_REVIVE_BUDGET_PER_HOUR = 3`` per seat, rolling hour. At most
  four attempts hit one seat in 4h, of which exactly ONE was an ``@``
  (an interrupt) — the budget must not starve a real interrupt.

THE KILL-SWITCH
----------------
``ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED`` — DEFAULT ON. The disable
spellings are ``{0, false, no, off, disabled}`` (the house
``daemon._env_flag.env_flag_enabled`` pattern, copied from
``daemon/services/joined_room_context.py::resolve_working_tags_enabled``).
There is deliberately NO ``daemon/config.py`` flag: the room lanes
already carry their env kill-switches and a config flag would drag the
seal-pinned config module into this commission.

NOTE ON THE FUNCTION NAME: the resolver is spelled
``resolve_room_revoke_enabled`` — the FROZEN contract name (a typo for
"revive" that three sibling lanes are already briefed against). The
ENV VAR it reads is spelled correctly
(``ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED``). Do not "fix" the function
name without re-briefing every consumer.

THE BUDGET IS IN-MEMORY
------------------------
:class:`ReviveBudget` keeps its ledger in process RAM: a daemon
restart RESETS every seat's budget. That is deliberate — the budget is
a RATE LIMIT against a runaway sender, not durable truth; the durable
truth about a seat lives in the room substrate (see the repository's
liveness / pending reads).
"""

from __future__ import annotations

import threading
import time

from daemon.repositories.room.models import TERMINAL_INSTANCE_STATUSES_FOR_ROOMS

__all__ = [
    "ROOM_REVIVE_WINDOW_SECONDS",
    "ROOM_REVIVE_BUDGET_PER_HOUR",
    "ROOM_REVIVE_BUDGET_WINDOW_SECONDS",
    "ROOM_REVIVE_ENABLED_ENV",
    "LIVENESS_LIVE",
    "LIVENESS_SLEEPING",
    "LIVENESS_GONE",
    "OUTCOME_INJECTED",
    "OUTCOME_REVIVED",
    "OUTCOME_BOUNCED",
    "OUTCOME_ROUTED",
    "REASON_REVIVE_DISABLED",
    "REASON_REVIVE_BUDGET",
    "REASON_REVIVE_SUPERSEDED",
    "REASON_REVIVE_NO_AGE",
    "REASON_ROUTE_HELD",
    "resolve_room_revoke_enabled",
    "classify_member",
    "ReviveBudget",
]


# ── The revive window ─────────────────────────────────────────────────────

#: HOW LONG a TERMINAL seat stays revivable — 6h, in seconds.
#:
#: The window is measured from the seat's LAST TURN END
#: (``instances.last_activity_at``), not from the moment the message
#: was posted: a seat that finished a turn 5h ago is still a seat that
#: was alive an hour ago.
ROOM_REVIVE_WINDOW_SECONDS: int = 21600

#: PER-SEAT revive budget — how many revives one seat may consume
#: inside ONE ROLLING HOUR. Per seat, not per room: a busy room with
#: many seats must not let one seat's revives exhaust the others'.
ROOM_REVIVE_BUDGET_PER_HOUR: int = 3

#: The rolling-hour window the budget is measured over (1h, in
#: seconds). Entries older than this are pruned on every read.
ROOM_REVIVE_BUDGET_WINDOW_SECONDS: int = 3600

#: The kill-switch env var — DEFAULT ON (see the module docstring).
ROOM_REVIVE_ENABLED_ENV = "ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED"

#: The disable spellings (the house ``env_flag_enabled`` shape — the
#: value is compared case- and whitespace-insensitively).
_ROOM_REVIVE_DISABLE_VALUES: frozenset[str] = frozenset(
    {"0", "false", "no", "off", "disabled"}
)


# ── The liveness vocabulary ───────────────────────────────────────────────

#: The seat is LIVE — it can take work right now.
LIVENESS_LIVE = "live"
#: The seat is SLEEPING — it finished a turn (or is paused) but is
#: recent enough to be woken.
LIVENESS_SLEEPING = "sleeping"
#: The seat is GONE — nothing to wake (no row, or a terminal seat whose
#: last turn is too old / unknown).
LIVENESS_GONE = "gone"


# ── The shared outcome + reason vocabulary ────────────────────────────────
#
# The delivery router PRODUCES these strings; the room tool RENDERS
# them. One home, so the two can never spell the same outcome two
# different ways.

#: The post was injected into the addressee's live turn.
OUTCOME_INJECTED = "injected"
#: The post REVIVED a sleeping seat (the new ``@`` behaviour).
OUTCOME_REVIVED = "revived"
#: The post BOUNCED — a durable ``task_proposal`` row was minted
#: instead of a delivery (the EXISTING spelling, kept byte-identical).
OUTCOME_BOUNCED = "proposal"
#: A ``to:`` route was HELD for its addressee (not delivered yet).
OUTCOME_ROUTED = "routed"

#: The revive was refused — the kill-switch is off.
REASON_REVIVE_DISABLED = "revive-disabled"
#: The revive was refused — the seat's rolling-hour budget is spent.
REASON_REVIVE_BUDGET = "revive-budget"
#: The revive was refused — the seat is superseded (its chat binding
#: moved to a successor instance).
REASON_REVIVE_SUPERSEDED = "superseded"
#: The revive was refused — the seat has no measurable last turn, so
#: "is it recent?" cannot be answered (fail-closed on evidence).
REASON_REVIVE_NO_AGE = "no-age"
#: A route was held for its addressee instead of being delivered.
REASON_ROUTE_HELD = "route-held"


def resolve_room_revoke_enabled() -> bool:
    """Is the revive behaviour ON? (the kill-switch)

    Env kill-switch ``ENSEMBLE_ROOM_REVIVE_ON_SEND_ENABLED`` — DEFAULT
    ON. The disable spellings are ``{0, false, no, off, disabled}``;
    an ABSENT or unknown value leaves the feature ON (the house
    ``daemon._env_flag.env_flag_enabled`` policy, copied from
    ``daemon/services/joined_room_context.py::resolve_working_tags_enabled``).

    NOTE: the FUNCTION name is the frozen contract's spelling
    ("revoke" for "revive"); the ENV VAR name is spelled correctly.

    Returns:
        ``True`` when revives are allowed, ``False`` when the switch is
        off.
    """
    from daemon._env_flag import env_flag_enabled

    return env_flag_enabled(
        ROOM_REVIVE_ENABLED_ENV,
        disable_values=_ROOM_REVIVE_DISABLE_VALUES,
    )


def classify_member(*, status: str | None, age_seconds: int | None) -> str:
    """Classify one seat's liveness. PURE — no I/O, no clock read.

    Args:
        status: The seat's ``instances.status`` value, or ``None``
            when the instance row is ABSENT.
        age_seconds: The age of the seat's LAST TURN END in seconds
            (``now - instances.last_activity_at``), or ``None`` when
            that field is NULL (the seat never ran a turn).

    Returns:
        One of :data:`LIVENESS_LIVE`, :data:`LIVENESS_SLEEPING`,
        :data:`LIVENESS_GONE`.

    The rules, in order:

    1. ``status is None`` → GONE (fail-closed: no row, nothing to
       wake).
    2. ``status`` in ``TERMINAL_INSTANCE_STATUSES_FOR_ROOMS``
       (``completed`` / ``error`` / ``terminated`` / ``failed``) →
       SLEEPING when ``age_seconds`` is not None AND
       ``age_seconds <= ROOM_REVIVE_WINDOW_SECONDS``; otherwise GONE.
       A TERMINAL seat with an UNKNOWN age is GONE: "is it recent?"
       cannot be answered, and fail-closed on evidence is the house
       posture.
    3. ``status == "paused"`` → SLEEPING (not live — it is not taking
       work — and not gone: the seat is there).
    4. anything else (``running`` / ``waiting`` / ``idle`` / ``queued``
       / ``waiting_children``) → LIVE.
    """
    if status is None:
        return LIVENESS_GONE
    normalized = status.strip().lower() if isinstance(status, str) else status
    if normalized in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
        if (
            age_seconds is not None
            and age_seconds <= ROOM_REVIVE_WINDOW_SECONDS
        ):
            return LIVENESS_SLEEPING
        return LIVENESS_GONE
    if normalized == "paused":
        return LIVENESS_SLEEPING
    return LIVENESS_LIVE


class ReviveBudget:
    """The PER-SEAT rolling-hour revive budget.

    One instance of this class is ONE budget LEDGER: every seat is
    tracked separately, so a chatty room cannot starve a quiet seat.

    The ledger is IN-MEMORY: a daemon restart resets every seat's
    budget. That is deliberate — the budget is a RATE LIMIT against a
    runaway sender, not durable truth (the durable truth about a seat
    lives in the room substrate's liveness / pending reads).

    Args:
        max_per_hour: How many revives one seat may consume inside one
            rolling hour. Defaults to
            :data:`ROOM_REVIVE_BUDGET_PER_HOUR` (3).
    """

    def __init__(self, max_per_hour: int = ROOM_REVIVE_BUDGET_PER_HOUR) -> None:
        self._max_per_hour = int(max_per_hour)
        # seat id -> the epoch seconds of its recorded revives
        self._entries: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    @property
    def max_per_hour(self) -> int:
        """The per-seat ceiling this ledger enforces."""
        return self._max_per_hour

    def _prune(self, instance_id: str, moment: float) -> list[float]:
        """Drop the seat's entries older than the rolling hour.

        Returns the surviving entries (also stored back on the ledger).
        """
        cutoff = moment - float(ROOM_REVIVE_BUDGET_WINDOW_SECONDS)
        kept = [
            stamp
            for stamp in self._entries.get(instance_id, ())
            if stamp > cutoff
        ]
        if kept:
            self._entries[instance_id] = kept
        else:
            self._entries.pop(instance_id, None)
        return kept

    def peek(self, instance_id: str, *, now: float | None = None) -> bool:
        """Would a revive of this seat be ALLOWED right now?

        Read-only: it NEVER records a revive (that is what makes it
        safe to call as a pre-check).

        Args:
            instance_id: The seat's instance id.
            now: The epoch seconds to measure against (test seam);
                defaults to the wall clock.

        Returns:
            ``True`` iff the seat's rolling-hour budget still has room.
        """
        moment = time.time() if now is None else float(now)
        with self._lock:
            return len(self._prune(instance_id, moment)) < self._max_per_hour

    def consume(self, instance_id: str, *, now: float | None = None) -> bool:
        """Consume ONE revive of this seat — ALLOWED or REFUSED.

        Args:
            instance_id: The seat's instance id.
            now: The epoch seconds to measure against (test seam);
                defaults to the wall clock.

        Returns:
            ``True`` when the revive is ALLOWED (and it has been
            RECORDED against the seat's rolling-hour budget); ``False``
            when the budget is spent (nothing is recorded).
        """
        moment = time.time() if now is None else float(now)
        with self._lock:
            kept = self._prune(instance_id, moment)
            if len(kept) >= self._max_per_hour:
                return False
            kept.append(moment)
            self._entries[instance_id] = kept
            return True
