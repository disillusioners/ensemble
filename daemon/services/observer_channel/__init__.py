"""``observer_channel`` — the durable, file-first observer channel.

THE CHANNEL: ONE DIRECTORY, TWO MEMBERS
---------------------------------------
The channel lives at ONE fixed path on the INSTALL TREE::

    <install_root>/.agents/shared/state/

``<install_root>`` is the install tree — the directory that CONTAINS a
``releases/`` directory.  It is resolved by walking up from this module
(the module's own ancestors first, then the working directory); if no
such ancestor exists the writer REFUSES with a typed reason instead of
guessing a location.  Every writer shares that ONE path.

THIS IS THE SHARED DIRECTORY: the RAM guard's budget snapshot — its
``state.json`` — is a MEMBER of this same directory (the guard's
publisher resolves the same ``.agents/shared/state`` sub-path).  One
directory, two semantics — a snapshot and an event ledger — shared by
every writer; there is deliberately NO second channel location.  (The
historical ``data/observer_channel`` name is retired: the constants
:data:`CHANNEL_DIRNAME` / :data:`DATA_DIRNAME` survive only as
deprecated public names and are NO LONGER part of the resolved path.)

  ``state.json``    the SNAPSHOT — the current state.  ATOMICALLY
                    REPLACED: a temp file is created in the SAME
                    directory (a rename is only atomic within one
                    filesystem), written, fsynced, ``os.replace``d over
                    the target, and the directory is fsynced afterwards.
                    Last write wins.  A reader NEVER observes a partial
                    file, and a reader of ``state.json`` needs NOTHING
                    from ``events.jsonl``.

  ``events.jsonl``  the EVENTS — APPEND-ONLY, one JSON object per line,
                    appended and fsynced BEFORE the call returns.  Never
                    truncated, never rewritten.  Bounded by a cap; at the
                    cap the file rotates to ``events.jsonl.1`` and a
                    fresh ``events.jsonl`` starts.

THE CAP: 10,000 LINES (:data:`DEFAULT_MAX_EVENT_LINES`)
--------------------------------------------------------
Rationale: an event is METADATA-ONLY (~300 bytes), so 10,000 lines is
~3 MB per generation and the retained set (two generations) stays
bounded at ~6 MB — large enough to keep every trip and loop termination
of a long-lived install, small enough that the channel never becomes a
disk problem.  The cap is a LINE COUNT (not a byte size) because the
reader's unit of work is the EVENT, and it is overridable per channel
(``max_events=``) so a test can force a rotation cheaply; the documented
default applies when it is not overridden.

BOTH GENERATIONS ARE READABLE — OLDEST FIRST
---------------------------------------------
The retained history is the OLDER generation (``events.jsonl.1``) read
FIRST and the current ledger (``events.jsonl``) read SECOND — that order
yields the full retained history in chronological order.  There is
EXACTLY ONE retained generation: a second rotation OVERWRITES
``events.jsonl.1``; there is never an ``events.jsonl.2``.  The reader
helpers (:func:`read_events`, :func:`find_events`) bake that order in.

WHY A VOLATILE PATH IS REFUSED
------------------------------
A file inside ``releases/<v>/`` is SILENTLY DELETED by the release
retention sweep — this house lost a tool-usage digest exactly that way,
so the channel must never live there.  ``/tmp`` (and any other tmpfs) is
volatile by definition: a reboot, a tmpfiles sweep or a container
restart erases it without warning.  Both are REFUSED with a typed
reason; the writer never silently writes somewhere else.

THE CONCURRENCY MECHANISM: AN EXPLICIT ADVISORY LOCK
------------------------------------------------------
Every mutating operation takes ``fcntl.flock(LOCK_EX)`` on the CHANNEL
DIRECTORY's own file descriptor — an EXPLICIT LOCK, not an O_APPEND
approximation — and NO extra lock file is added to the member set.  The
lock serialises the whole append + rotation sequence across THREADS and
across PROCESSES.  The append itself is, in addition, a SINGLE
``os.write`` of one complete line on an ``O_APPEND`` descriptor, so even
a writer that bypassed the lock cannot interleave bytes with ours.  The
snapshot replace is atomic (``os.replace``), so concurrent snapshot
writers leave a complete file behind.

The lock is LOAD-BEARING, not best-effort: a writer that CANNOT take it
(the directory cannot be opened, or ``flock`` fails) REFUSES the
operation with ``io_failed`` — it NEVER proceeds unlocked, because an
unlocked writer racing a rotation can silently lose a fresh line to the
second replace.  Orphaned snapshot temp files (a ``SIGKILL`` between the
temp write and the rename) are reaped BEST-EFFORT at channel open: a
temp-shaped file older than ``writer.STALE_TEMP_MAX_AGE_SECONDS`` (one
hour) is removed; a young in-flight temp is never touched.

RULE C — THE TEST SEAM (READ THIS)
----------------------------------
``install_root`` is an **injection seam**: it exists so a test can build
a FAKE install tree under pytest's ``tmp_path``.  For that seam ONLY,
Rule B (the ``/tmp`` / tmpfs refusal) is RELAXED — a fake tree is by
construction a tmpdir.  Rule A (the ``releases/`` refusal) is ABSOLUTE
and applies to EVERY path, however it was obtained — including an
injected root that sits inside a ``releases/`` subtree, which is always
REFUSED.

**Production callers NEVER pass ``install_root``.**  It is a test/override
seam, not a deployment knob.

METADATA ONLY — NO SECRETS
--------------------------
Neither member ever holds an environment, a command line or a payload.
An event record is an ALLOW-LIST of ids, counters, timestamps, the
marker and an evidence pointer; any other field is REFUSED.  A value
whose SHAPE looks like credential material (a long opaque token, a
key-prefixed string, a JWT, an env assignment) is REFUSED too — whether
it is the WHOLE value or EMBEDDED in a longer one (a credential quoted
inside a log line), and whether or not it is padded with whitespace
(a padded value is itself refused).  A KEY whose own shape is
credential material is refused as well.  The guard reports the FIELD
PATH, the SHAPE and a sha256 PREFIX, never the value.

**KNOWN LIMITATIONS — what the shape check cannot see.**  The shape
check inspects STRINGS.  (1) A numeric secret — an ``int`` or ``float``
value (a numeric PIN, a raw capability counter) — has no string shape
to match and is NOT detected.  (2) A SHORT credential (``sk-abc``) is
NOT detected: the key-prefix shapes require 16+ characters after the
prefix, so a truncated credential slips below them.  (3) A bare
32-hex string is ACCEPTED — it is indistinguishable from a uuid4 hex
(the uuid exemption in ``writer._is_uuid_like``); a real secret that
happens to be exactly 32 hex characters passes.  Treat the guard as
conservative, never as complete.

THE READER NEEDS NO DAEMON
--------------------------
This package is STDLIB-ONLY: it imports nothing from ``daemon/``, reads
no settings module and touches no database.  The READER is the surface
that needs no daemon: an outside process can read both members with the
standard library alone, with no daemon and no daemon config running.
(An IN-TREE import of this package from a daemon checkout still
executes ``daemon/__init__.py``, which installs a logging filter at
import time — pre-existing, and unrelated to this package's own
behaviour.)
"""

from __future__ import annotations

from .reader import find_events, read_channel, read_events, read_snapshot
from .writer import (
    CHANNEL_DIRNAME,
    DATA_DIRNAME,
    DEFAULT_MAX_EVENT_LINES,
    EVENT_FIELD_NAMES,
    EVENTS_FILENAME,
    KIND_LOOP_TERMINATION,
    KIND_TURN_BUDGET_TRIP,
    KIND_CONTAINMENT_KILL,
    KIND_CONTAINMENT_KILL_UNSUCCEEDED,
    KNOWN_KINDS,
    MAX_SNAPSHOT_BYTES,
    MAX_SNAPSHOT_DEPTH,
    MAX_STRING_CHARS,
    REASON_CONFLICTING_PATH_ARGUMENTS,
    REASON_CREDENTIAL_SHAPE,
    REASON_FORBIDDEN_FIELD,
    REASON_IO_FAILED,
    REASON_NO_INSTALL_ROOT,
    REASON_OK,
    REASON_UNEXPECTED_FIELD,
    REASON_VOLATILE_RELEASES,
    REASON_VOLATILE_TMP,
    RELEASES_DIRNAME,
    ROTATED_EVENTS_FILENAME,
    STATE_FILENAME,
    STATE_SUBDIR,
    STALE_TEMP_MAX_AGE_SECONDS,
    ChannelResolution,
    ChannelResult,
    ObserverChannel,
    resolve_channel_dir,
)

__all__ = [
    "CHANNEL_DIRNAME",
    "ChannelResolution",
    "ChannelResult",
    "DATA_DIRNAME",
    "DEFAULT_MAX_EVENT_LINES",
    "EVENT_FIELD_NAMES",
    "EVENTS_FILENAME",
    "KIND_LOOP_TERMINATION",
    "KIND_TURN_BUDGET_TRIP",
    "KIND_CONTAINMENT_KILL",
    "KIND_CONTAINMENT_KILL_UNSUCCEEDED",
    "KNOWN_KINDS",
    "MAX_SNAPSHOT_BYTES",
    "MAX_SNAPSHOT_DEPTH",
    "MAX_STRING_CHARS",
    "ObserverChannel",
    "REASON_CONFLICTING_PATH_ARGUMENTS",
    "REASON_CREDENTIAL_SHAPE",
    "REASON_FORBIDDEN_FIELD",
    "REASON_IO_FAILED",
    "REASON_NO_INSTALL_ROOT",
    "REASON_OK",
    "REASON_UNEXPECTED_FIELD",
    "REASON_VOLATILE_RELEASES",
    "REASON_VOLATILE_TMP",
    "RELEASES_DIRNAME",
    "ROTATED_EVENTS_FILENAME",
    "STATE_FILENAME",
    "STATE_SUBDIR",
    "STALE_TEMP_MAX_AGE_SECONDS",
    "find_events",
    "read_channel",
    "read_events",
    "read_snapshot",
    "resolve_channel_dir",
]
