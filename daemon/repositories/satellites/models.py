"""The ``satellite_audit_events`` SQLModel table — the satellite ensure ledger (D8).

One row per ensure ACTION (plan §8): the pre-kill ``kill-pending`` write-ahead,
its terminal ``killed`` (or ``port-still-occupied`` / ``unattributable``)
counterpart, the refusal rows, and the start outcomes. The table is CREATED
before the ensure task is scheduled (model registered pre-``create_all`` +
the additive migration for the SQLite path), so the first audit write on a
fresh boot can never be audit-less.

SECRET-FREE BY CONSTRUCTION (D8): the occupant surface stores ``exe``,
``argv0`` and a **sha256 of the raw cmdline** — NEVER the raw argv (a
secrets-bearing command line must not land in the audit table), and never an
environment value.

TIMESTAMPS — ISO-8601 TEXT (the ``notify_audit`` / ``instance_ops_audit`` /
``secrets_audit`` lineage): ``ts`` and ``created_at`` are
``datetime.now(timezone.utc).isoformat()`` strings. Nothing binds a naive
timestamp, so the PG session timezone cannot shift a digit; string comparison
(lexicographic on ISO-8601 UTC) is the ordering predicate.

OUTCOME VOCABULARY (documented here, single source):

* ``left-alone``                      — a LIVING satellite answered; no action.
* ``kill-pending``                    — write-ahead row COMMITTED before ANY signal
                                        (DB failure ⇒ no kill; §8).
* ``killed``                          — the port was freed by the ladder.
* ``no-occupant``                     — the ladder found the holder gone (raced
                                        away between occupancy read and signal).
                                        TWO path-dependent meanings, one
                                        outcome string:
                                        - COLD path (the satellite was NOT
                                          running): a BENIGN pass-through —
                                          nothing was killed, so the run
                                          proceeds to START (INFO level).
                                        - ROLL path (the satellite WAS running
                                          and is being replaced): a LOUD
                                          down-leaving refusal — the old
                                          satellite is gone and the replacement
                                          was NEVER started, so the satellite is
                                          DOWN and UNREPLACED (ERROR level + an
                                          alarm).
* ``refused-occupant``                — the ladder refused to signal (a
                                        legitimacy guard tripped); terminal row.
* ``reverify-failed``                 — the pre-signal re-verify could not
                                        confirm the occupant is still the one
                                        that was classified; nothing signalled.
* ``signal-failed``                   — the ladder could not deliver a signal;
                                        terminal row (no start).
* ``refused-predicate:<code>``        — a pre-probe refusal (refusals.py codes).
* ``refused-predicate:legacy-views-unit-present`` — PRE-CUTOVER guard: the
                                        legacy static ``ensemble-views.service``
                                        is present/enabled on the LIVE host;
                                        refuse before any probe/signal/start
                                        (``refusals.check_legacy_views_unit``).
* ``refused-foreign-deployment``      — the occupant attributes to ANOTHER root
                                        (stricter E12 reading; no signal).
* ``refused-version-unestablished``   — E13: the occupant's release could not be
                                        learned locally (fail safe; kill nothing).
* ``unattributable``                  — resolvable pid, attribution None — killed
                                        under E8(d); this row names it.
* ``port-still-occupied``             — still held after SIGKILL + verify window;
                                        the caller must NOT start.
* ``kill-pending-write-failed``       — the write-ahead ``kill-pending`` row could
                                        NOT be committed, so NO signal followed
                                        (DB failure ⇒ no kill; the run ends here).
* ``started:ok``                      — the transient unit answered health within
                                        the bound AND the DD6 tuple held:
                                        unit ACTIVE + live MainPID + listener +
                                        ``/views/livez`` (the unit half is read
                                        on the same tick as the probe; the
                                        listener/livez half is the probe's own
                                        verdict) AND — on the E13 roll path —
                                        the ``_verify_new_release`` verdict
                                        (``replacement_verified: true``). An
                                        ABSENT ``replacement_verified`` key is
                                        NOT a proof. Any post-start path that
                                        cannot prove the tuple never lands
                                        here: it lands on
                                        ``started:unhealthy-after-bound``
                                        (DD6).
* ``start-pending``                   — DD5 write-ahead committed immediately
                                        BEFORE every start attempt (cold START
                                        and the E13 replace tail alike);
                                        ``detail`` carries ``roll_generation``
                                        (= the ``kill-pending`` row id when the
                                        start follows a kill, ``null`` for a
                                        cold START); terminal rows carry the
                                        same linkage.
* ``start-failed:unit-busy``          — DD3 terminal: the ``already-exists``
                                        collision survived every in-roll bounded
                                        retry (``attempts``, per-attempt
                                        ``collider_state_pre`` and every failed
                                        ``systemd-run`` rc/stderr in ``detail``).
                                        ERROR + alarm.
* ``ensure:exception``                — DD1/M27: a generic ensure FAILURE — the body's
                                        own catch-all commits it (and returns the
                                        result, so the done-callback does NOT
                                        double-write), or the task-boundary
                                        done-callback commits it when the task RAISED.
                                        Exactly one row per failed run; ERROR + alarm.
                                        (``ensure:interrupted`` is reserved for
                                        CANCELLATION.)
* ``started:replacement-unverified``  — ALARM-ONLY vocabulary (never a row
                                        outcome): the E13 re-verify failed
                                        AFTER the unit answered health. The
                                        audit ROW lands
                                        ``started:unhealthy-after-bound`` with
                                        ``replacement_verified: False`` in its
                                        detail (DD6 — an unverified post-start
                                        path is never ``started:ok``); this
                                        string names the alarm raised
                                        alongside it.
* ``started:lost-race``               — DD2 RECLASSIFIED: the colliding unit is a
                                        VERIFIED healthy-serving peer (unit ACTIVE
                                        + live MainPID + listener + livez;
                                        ``peer_verified: true``). A deactivating /
                                        ghost / inactive collider or a raised state
                                        query is NOT benign — it goes to the DD3
                                        in-roll retry instead of ending here.
* ``started:unhealthy-after-bound``   — the post-start bound expired WITHOUT
                                        the DD6 tuple: either the unit was not
                                        ACTIVE / had no live MainPID while the
                                        probe said living, or the E13 re-verify
                                        could not prove the replacement. ERROR
                                        + alarm; the unit is LEFT RUNNING.
* ``start-pending-write-failed``      — ALARM-ONLY vocabulary (never a row
                                        outcome): the DD5 ``start-pending``
                                        write-ahead could NOT be committed.
                                        The start STILL proceeds (a
                                        constructive act is never blocked by an
                                        audit write); the failure is LOUD
                                        (ERROR log + alarm) and rides the
                                        terminal row's detail as
                                        ``start_pending_committed: false``.
                                        This string names the alarm.
* ``started:exited:<code>``           — the unit EXITED inside the wait window.
* ``start-refused:<reason>``          — the start itself failed (polkit / bus /
                                        binary / unit creation) — the deadliest
                                        outcome (occupant killed, replacement not
                                        started); always raises the alarm.
* ``start-refused:unit-fragment-exists`` — a STATIC unit file with our transient
                                        unit's name exists (the "was already
                                        loaded or has a fragment file"
                                        collision with a real ``FragmentPath``);
                                        loud misconfiguration — alarm. The
                                        fragment-less sibling of the same
                                        collision string is ``started:lost-race``,
                                        recorded ONLY when the colliding unit is
                                        verified healthy-serving (peer_verified=true);
                                        ghost/deactivating/unknown cases are transient
                                        (the monitor ACTS), and EVERY terminal outcome
                                        is logged AND audited (one emitter; no silent END).
* ``ensure:interrupted``              — task cancellation between kill and start
                                        (terminal row — no run ends on a bare
                                        ``kill-pending``/``killed``).
* ``reensure:attempt``                — DD9 monitor: ONE re-ensure attempt
                                        (the monitor's own ledger row; the
                                        detail carries ``trigger``, ``attempt``
                                        (n/N) and ``delay_s``).
* ``reensure:recovered``              — DD9 monitor: the re-ensure attempt
                                        ended in a VERIFIED satellite
                                        (``started:ok`` / ``left-alone``) — the
                                        attempt counter + backoff reset.
* ``reensure:exhausted``              — DD9 monitor: the bounded attempt cap
                                        (N) was burned without a verified
                                        satellite — LOUD terminal (ERROR +
                                        alarm); the monitor then cools down
                                        before starting a FRESH cycle.
* ``skipped-gate``                    — an arming gate leg failed; nothing ran.
                                        The operator kill switch (env
                                        ``ENSEMBLE_SATELLITES_ENSURE`` = a false
                                        token) rides this outcome with reason
                                        ``disabled-by-operator`` in ``detail``.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, Integer, Text
from sqlmodel import Field, SQLModel


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── outcome vocabulary (see the module docstring) ──────────────────────────

OUTCOME_LEFT_ALONE = "left-alone"
OUTCOME_KILL_PENDING = "kill-pending"
OUTCOME_KILLED = "killed"
OUTCOME_NO_OCCUPANT = "no-occupant"
OUTCOME_REFUSED_OCCUPANT = "refused-occupant"
OUTCOME_REVERIFY_FAILED = "reverify-failed"
OUTCOME_SIGNAL_FAILED = "signal-failed"
OUTCOME_REFUSED_FOREIGN = "refused-foreign-deployment"
#: PRE-CUTOVER guard (refusals.check_legacy_views_unit): the LEGACY static
#: ``ensemble-views.service`` was present/enabled on the LIVE host — refuse
#: before any probe, signal or start (audited + alarmed).
OUTCOME_REFUSED_LEGACY_VIEWS_UNIT = "refused-predicate:legacy-views-unit-present"
OUTCOME_REFUSED_VERSION_UNESTABLISHED = "refused-version-unestablished"
OUTCOME_UNATTRIBUTABLE = "unattributable"
OUTCOME_PORT_STILL_OCCUPIED = "port-still-occupied"
OUTCOME_KILL_PENDING_WRITE_FAILED = "kill-pending-write-failed"
OUTCOME_STARTED_OK = "started:ok"
OUTCOME_STARTED_LOST_RACE = "started:lost-race"
OUTCOME_STARTED_UNHEALTHY = "started:unhealthy-after-bound"
# DD5 write-ahead: committed immediately BEFORE every start attempt (cold START
# and the E13 replace tail alike); carries ``roll_generation`` in its detail.
OUTCOME_START_PENDING = "start-pending"
# DD3 terminal: the ghost-window collision (``already-exists``) survived every
# in-roll bounded retry — ERROR + alarm (occupant killed, replacement NOT up).
OUTCOME_START_FAILED_UNIT_BUSY = "start-failed:unit-busy"
# DD1 task boundary: the fire-and-forget boot task RAISED (never audited by the
# ensure body itself) — committed by the done-callback; ERROR + alarm.
OUTCOME_ENSURE_EXCEPTION = "ensure:exception"
# The static-unit misconfiguration shape hiding behind the collision string
# (B1): a real FragmentPath under our unit name — loud, unlike lost-race.
OUTCOME_START_REFUSED_UNIT_FRAGMENT = "start-refused:unit-fragment-exists"
# ALARM-ONLY (never a row outcome): the E13 re-verify failed AFTER the unit
# answered health — the audit ROW lands ``started:unhealthy-after-bound`` with
# ``replacement_verified: False`` in its detail (DD6: an unverified post-start
# path is never ``started:ok``); this string names the alarm.
OUTCOME_STARTED_REPLACEMENT_UNVERIFIED = "started:replacement-unverified"
# ALARM-ONLY (never a row outcome): the DD5 ``start-pending`` write-ahead
# could NOT be committed. The start proceeds anyway (loud, not blocking); this
# string names the alarm.
OUTCOME_START_PENDING_WRITE_FAILED = "start-pending-write-failed"
OUTCOME_ENSURE_INTERRUPTED = "ensure:interrupted"
OUTCOME_SKIPPED_GATE = "skipped-gate"
# DD9 — the default-ON re-ensure monitor's rows (one per attempt, one on a
# verified recovery, one LOUD terminal when the bounded cap is burned).
OUTCOME_REENSURE_ATTEMPT = "reensure:attempt"
OUTCOME_REENSURE_RECOVERED = "reensure:recovered"
OUTCOME_REENSURE_EXHAUSTED = "reensure:exhausted"

#: Prefix families (the tail is data: the refusal code / exit code / reason).
REFUSED_PREDICATE_PREFIX = "refused-predicate:"
STARTED_EXITED_PREFIX = "started:exited:"
START_REFUSED_PREFIX = "start-refused:"


class SatelliteAuditEvent(SQLModel, table=True):
    """One audited satellite-ensure action (kill / start / refusal / gate).

    Attributes:
        id: Primary key (UUID4 — the ``notify_audit`` house PK convention).
        ts: ISO-8601 UTC stamp of the action.
        verb: Always ``ensure`` in v1 (the ONE action this ledger records). The
            action a row describes is carried by ``outcome`` — the
            ``kill`` / ``start`` / ``probe`` verb vocabulary is NOT produced.
        outcome: One of the documented vocabulary strings (module docstring).
        declared_port: The manifest row's declared bind port, when known.
        deployment_name: The satellite/deployment name (e.g. ``views``).
        env_name: The kingdom-node identity (``live`` / ``demo`` / ``dev``).
        env_source: ``explicit`` | ``derived`` (how the identity was learned).
        install_root: The kingdom-node's own install root.
        occupant_pid: The occupant pid (never a secret).
        occupant_starttime: Field 22 of ``/proc/<pid>/stat`` — the pid-reuse
            discriminator.
        occupant_exe: ``readlink /proc/<pid>/exe``.
        occupant_argv0: The FIRST NUL-token of the cmdline (argv[0] only).
        occupant_cmdline_sha256: sha256 of the RAW cmdline bytes — NEVER the
            raw argv (secrets risk).
        occupant_cwd: ``readlink /proc/<pid>/cwd``.
        occupant_attribution: The raw attribution from
            ``attribute_install_dir`` (release dir before normalisation).
        occupant_cgroup_leaf: The occupant's cgroup path (user-bus leaf shape
            ``.../user.slice/user-1000.slice/user@1000.service/app.slice/<unit>.service``).
        probe_outcome: The HTTP probe verdict that preceded the action.
        detail: Free-form JSON text (durations, disclosure summaries, signal
            log excerpts). Never secrets.
        actor: Who ran the action (``kingdom-node`` by default).
        created_at: ISO-8601 UTC row-creation stamp.
    """

    __tablename__ = "satellite_audit_events"

    id: str = Field(
        default_factory=_new_uuid,
        sa_column=Column("id", Text, primary_key=True),
    )
    ts: str = Field(
        default_factory=_utc_now_iso,
        sa_column=Column("ts", Text, nullable=False),
    )
    verb: str = Field(sa_column=Column("verb", Text, nullable=False))
    outcome: str = Field(sa_column=Column("outcome", Text, nullable=False))
    declared_port: int | None = Field(
        default=None,
        sa_column=Column("declared_port", Integer, nullable=True),
    )
    deployment_name: str = Field(sa_column=Column("deployment_name", Text, nullable=False))
    env_name: str | None = Field(
        default=None,
        sa_column=Column("env_name", Text, nullable=True),
    )
    env_source: str | None = Field(
        default=None,
        sa_column=Column("env_source", Text, nullable=True),
    )
    install_root: str | None = Field(
        default=None,
        sa_column=Column("install_root", Text, nullable=True),
    )
    occupant_pid: int | None = Field(
        default=None,
        sa_column=Column("occupant_pid", Integer, nullable=True),
    )
    occupant_starttime: int | None = Field(
        default=None,
        sa_column=Column("occupant_starttime", Integer, nullable=True),
    )
    occupant_exe: str | None = Field(
        default=None,
        sa_column=Column("occupant_exe", Text, nullable=True),
    )
    occupant_argv0: str | None = Field(
        default=None,
        sa_column=Column("occupant_argv0", Text, nullable=True),
    )
    occupant_cmdline_sha256: str | None = Field(
        default=None,
        sa_column=Column("occupant_cmdline_sha256", Text, nullable=True),
    )
    occupant_cwd: str | None = Field(
        default=None,
        sa_column=Column("occupant_cwd", Text, nullable=True),
    )
    occupant_attribution: str | None = Field(
        default=None,
        sa_column=Column("occupant_attribution", Text, nullable=True),
    )
    occupant_cgroup_leaf: str | None = Field(
        default=None,
        sa_column=Column("occupant_cgroup_leaf", Text, nullable=True),
    )
    probe_outcome: str | None = Field(
        default=None,
        sa_column=Column("probe_outcome", Text, nullable=True),
    )
    detail: str = Field(
        default="{}",
        sa_column=Column("detail", Text, nullable=False, default="{}"),
    )
    actor: str = Field(
        default="kingdom-node",
        sa_column=Column("actor", Text, nullable=False, default="kingdom-node"),
    )
    created_at: str = Field(
        default_factory=_utc_now_iso,
        sa_column=Column("created_at", Text, nullable=False),
    )


__all__ = [
    "OUTCOME_ENSURE_INTERRUPTED",
    "OUTCOME_KILLED",
    "OUTCOME_KILL_PENDING",
    "OUTCOME_KILL_PENDING_WRITE_FAILED",
    "OUTCOME_LEFT_ALONE",
    "OUTCOME_NO_OCCUPANT",
    "OUTCOME_PORT_STILL_OCCUPIED",
    "OUTCOME_REFUSED_FOREIGN",
    "OUTCOME_REFUSED_LEGACY_VIEWS_UNIT",
    "OUTCOME_REFUSED_OCCUPANT",
    "OUTCOME_REFUSED_VERSION_UNESTABLISHED",
    "OUTCOME_REVERIFY_FAILED",
    "OUTCOME_SIGNAL_FAILED",
    "OUTCOME_SKIPPED_GATE",
    "OUTCOME_STARTED_LOST_RACE",
    "OUTCOME_STARTED_OK",
    "OUTCOME_STARTED_REPLACEMENT_UNVERIFIED",
    "OUTCOME_STARTED_UNHEALTHY",
    "OUTCOME_START_FAILED_UNIT_BUSY",
    "OUTCOME_START_PENDING",
    "OUTCOME_ENSURE_EXCEPTION",
    "OUTCOME_START_PENDING_WRITE_FAILED",
    "OUTCOME_REENSURE_ATTEMPT",
    "OUTCOME_REENSURE_EXHAUSTED",
    "OUTCOME_REENSURE_RECOVERED",
    "OUTCOME_START_REFUSED_UNIT_FRAGMENT",
    "OUTCOME_UNATTRIBUTABLE",
    "REFUSED_PREDICATE_PREFIX",
    "STARTED_EXITED_PREFIX",
    "START_REFUSED_PREFIX",
    "SatelliteAuditEvent",
]
