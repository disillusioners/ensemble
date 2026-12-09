"""The observer channel's WRITE half — path resolution, the atomic snapshot
writer, the append-only event writer, the rotation and the secret guard.

The FULL channel contract — the ONE fixed path on the install tree, the cap
and its rationale, the two-generation read order, the volatile-path
rationale, the concurrency mechanism and the Rule C test-seam caveat —
lives in the PACKAGE docstring (``daemon/services/observer_channel/
__init__.py``).  This module is STDLIB-ONLY: it imports NOTHING from
``daemon/``, reads NO settings module and touches NO database.  (An
IN-TREE import still executes ``daemon/__init__.py``, which installs a
logging filter at import time — pre-existing and unrelated; the surface
that needs no daemon is the outside-process READER — see the package
docstring.)

Two rules dominate the implementation:

* **METADATA ONLY.**  Every value that reaches a file is an id, a counter,
  a timestamp, a kind, a marker or an evidence pointer.  An
  env/command-line/payload field is REFUSED, and a value whose SHAPE looks
  like credential material is REFUSED — the guard reports the field path,
  the shape and a sha256 PREFIX, never the value.  **KNOWN LIMITATIONS of
  the shape check:** (1) it inspects STRINGS only — a numeric secret (an
  ``int`` or ``float`` PIN) has no string shape and is NOT detected;
  (2) a SHORT credential (``sk-abc``) is NOT detected — the key-prefix
  shapes require 16+ characters after the prefix; (3) a bare 32-hex
  string is ACCEPTED — it is indistinguishable from a uuid4 hex (see
  :func:`_is_uuid_like`).  Treat this guard as conservative, never as
  complete.
* **NEVER CRASH THE CALLER.**  Every public entry point returns a typed
  result carrying a stable machine-readable reason code.  Exceptions are
  caught broadly at the boundary and converted into that typed failure.

Size rationale (~1513 lines, refreshed 2026-12-09): the write half is ONE
cohesion unit — path resolution, the atomic snapshot writer, the
append-only event writer, the rotation and the secret guard — bound by the
two rules above. The secret guard is consulted from EVERY write site, the
rotation is inseparable from the append (a line must land in exactly one
generation under the lock), and both writers share the one resolution
helper and the typed result envelope. Splitting them would scatter the
single METADATA-ONLY check away from the writes it protects and force the
lock/rotation contract to be re-taught at each boundary. The read half is
ALREADY a separate module (``reader.py``), which is the natural seam; what
remains here is the irreducible write surface, not ambition.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

try:  # pragma: no cover - the house is Linux-only; the fallback keeps the import safe
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# ── The channel's fixed shape ───────────────────────────────────────────────

#: The channel directory's path UNDER the install root — the ONE shared
#: durable-state directory (``.agents/shared/state``).  This is the SAME
#: location the RAM guard's snapshot publisher resolves (``STATE_SUBDIR``
#: in ``daemon/services/ram_guard/publisher.py``): the guard's budget
#: ``state.json`` is a MEMBER of this directory.  ONE directory, TWO
#: members, shared by every writer — there is deliberately NO second
#: channel location.
STATE_SUBDIR = Path(".agents") / "shared" / "state"

#: HISTORICAL NAME — the channel directory name this lane ORIGINALLY
#: used (``<install_root>/data/observer_channel``).  It is NO LONGER part
#: of the resolved path (see :data:`STATE_SUBDIR`); kept only so the
#: package's public surface does not break.
CHANNEL_DIRNAME = "observer_channel"

#: HISTORICAL NAME — the install tree's data directory the channel
#: ORIGINALLY lived under.  NO LONGER part of the resolved path (see
#: :data:`STATE_SUBDIR`); kept only for the public surface.
DATA_DIRNAME = "data"

#: The install tree's release directory — its presence is what makes a
#: directory an INSTALL ROOT, and its subtree is FORBIDDEN to the channel.
RELEASES_DIRNAME = "releases"

#: The snapshot member — atomically replaced, last write wins.
STATE_FILENAME = "state.json"

#: The event member — append-only, fsynced, bounded.
EVENTS_FILENAME = "events.jsonl"

#: The ONE retained rotated generation.  There is never a ``.2``.
ROTATED_EVENTS_FILENAME = "events.jsonl.1"

#: The event cap, in LINES.  Rationale (package docstring): an event is
#: metadata-only (~300 bytes), so 10,000 lines is ~3 MB per generation and
#: the retained set (two generations) stays bounded at ~6 MB — enough to
#: keep every trip and loop termination of a long-lived install, small
#: enough that the channel never becomes a disk problem.  Overridable per
#: channel so a test can force rotation cheaply.
DEFAULT_MAX_EVENT_LINES = 10_000

#: The snapshot size cap (bytes, serialized).
MAX_SNAPSHOT_BYTES = 256 * 1024

#: The snapshot nesting cap (depth).
MAX_SNAPSHOT_DEPTH = 8

#: The generic string cap (snapshot values).
MAX_STRING_CHARS = 4096

#: The age (seconds) after which an orphaned snapshot temp file is swept
#: at channel open.  A temp file YOUNGER than this may be a concurrent
#: writer's in-flight temp and is NEVER touched.
STALE_TEMP_MAX_AGE_SECONDS = 3600

# ── The kind vocabulary ─────────────────────────────────────────────────────

#: The turn-budget trip — the terminator this lane writes.
KIND_TURN_BUDGET_TRIP = "turn_budget_trip"

#: The loop-termination kind — the SIBLING terminator.  It is DEFINED here
#: (and never written by this lane) so the vocabulary is complete: the
#: ``kind`` field is how an operator tells the two terminators apart
#: WITHOUT reading the daemon's logs.
KIND_LOOP_TERMINATION = "loop_termination"

#: The RAM-guard lane's containment kill — the kind its durable
#: containment-kill record carries (the lane's own writer, in this shared
#: channel).
KIND_CONTAINMENT_KILL = "containment_kill"

#: The RAM-guard lane's CORRECTION record — the kill could NOT be issued.
#: It is a kind of its own so the ledger can never read a failed kill as a
#: successful one.  The slug is UNDERSCORED: the kind grammar
#: (``_KIND_RE``) has no hyphen.
KIND_CONTAINMENT_KILL_UNSUCCEEDED = "containment_kill_unsucceeded"

#: Every kind this module knows about.
KNOWN_KINDS: tuple[str, ...] = (
    KIND_TURN_BUDGET_TRIP,
    KIND_LOOP_TERMINATION,
    KIND_CONTAINMENT_KILL,
    KIND_CONTAINMENT_KILL_UNSUCCEEDED,
)

#: The event record's field set — the SCHEMA FLOOR.  The record is an
#: ALLOW-LIST: a key that is not on this list is REFUSED, which is what
#: makes "never accept an env/command-line/payload field" structural
#: rather than a convention.
EVENT_FIELD_NAMES: tuple[str, ...] = (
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
)

# ── The reason codes (stable, machine-readable) ────────────────────────────

REASON_OK = "ok"
REASON_NO_INSTALL_ROOT = "no_install_root"
REASON_VOLATILE_RELEASES = "volatile_releases_path"
REASON_VOLATILE_TMP = "volatile_tmp_path"
REASON_CONFLICTING_PATH_ARGUMENTS = "conflicting_path_arguments"
REASON_INVALID_PATH = "invalid_path"
REASON_FORBIDDEN_FIELD = "forbidden_field"
REASON_UNEXPECTED_FIELD = "unexpected_field"
REASON_CREDENTIAL_SHAPE = "credential_shape"
REASON_INVALID_TYPE = "invalid_field_type"
REASON_VALUE_TOO_LONG = "value_too_long"
REASON_SNAPSHOT_TOO_LARGE = "snapshot_too_large"
REASON_IO_FAILED = "io_failed"

# ── The secret guard's shapes ───────────────────────────────────────────────

#: Key segments that must NEVER appear in a record: they carry an
#: environment, a command line, a payload or a credential.  The
#: credential vocabulary (``token`` / ``key`` / ``secret`` / ``session``
#: / ``bearer`` / ``cmd`` …) is included because a snapshot key NAMED
#: like a secret is treated as a request to store one.
_FORBIDDEN_KEY_SEGMENTS = frozenset(
    {
        "env",
        "environ",
        "environment",
        "envvars",
        "command",
        "commands",
        "commandline",
        "cmdline",
        "cmd",
        "argv",
        "args",
        "kwargs",
        "payload",
        "body",
        "headers",
        "authorization",
        "secret",
        "secrets",
        "credential",
        "credentials",
        "password",
        "passwd",
        "apikey",
        "key",
        "token",
        "bearer",
        "session",
        "cookie",
        "cookies",
        "stdout",
        "stderr",
        "stdin",
        "prompt",
        "instructions",
    }
)

#: A long, opaque, all-hex string (an api key, a session id).
_HEX_TOKEN_RE = re.compile(r"^[0-9a-fA-F]{32,}$")

#: A long, opaque, no-whitespace token (hex, base64url, api keys).
_OPAQUE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{32,}$")

#: A long base64 blob (no whitespace).
_BASE64ISH_RE = re.compile(r"^[A-Za-z0-9+/]{40,}={0,2}$")

#: A JWT (three dot-separated base64url segments).  The FIRST segment
#: must carry the ``eyJ`` marker — a base64url-encoded JSON header always
#: starts with ``{"`` — which is what distinguishes a real JWT from an
#: ordinary dotted module path (``daemon.services.observer_channel``),
#: which must NOT be over-refused.
_JWT_RE = re.compile(r"^eyJ[A-Za-z0-9_\-]{4,}\.[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}$")

#: The AWS ACCESS KEY ID core — the prefix family plus 16 uppercase
#: alphanumeric characters, NO separator (``AKIAIOSFODNN7EXAMPLE`` is
#: AWS's documented example).  A real AWS access key id matches no
#: separator-required shape and sits below the 32-char opaque-token
#: floor, so it needs its own branch in BOTH the anchored and the
#: embedded scans.
_AWS_ACCESS_KEY_ID_CORE = (
    r"(?:AKIA|ASIA|AGPA|AIDA|AROA|AIPA|ANPA|ANVA|ABIA|ACCA)[A-Z0-9]{16}"
)

#: A known key-prefix shape (openai-style, github-style, aws-style…).
#: The AWS ACCESS KEY ID alternative is separator-free (see
#: :data:`_AWS_ACCESS_KEY_ID_CORE`).
_KEY_PREFIX_RE = re.compile(
    r"^(?:sk|pk|rk|api|glpat|xox[baprs]|gh[pousr]|AKIA|ASIA|AIza)[-_][A-Za-z0-9_\-]{16,}$"
    r"|^" + _AWS_ACCESS_KEY_ID_CORE + r"$"
)

#: An authorization header value.
_AUTH_HEADER_RE = re.compile(r"^(?:basic|bearer)\s+\S{8,}$", re.IGNORECASE)

#: An env-assignment fragment (``KEY=value``).
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# ── The secret guard's SUBSTRING scans (a credential EMBEDDED in prose) ─────
#
# An anchored shape only catches a WHOLE-STRING token.  These scans catch
# the same material when it is BURIED inside a longer value (a log line, a
# sentence, a stack trace) — the reviewer-confirmed bypass.  Each pattern
# is bounded by an identifier lookbehind/lookahead so an INTERIOR match
# (``ta|sk-`` inside ``task-``) is NOT a false positive.

#: A known key-prefix (openai/github/aws-style) appearing ANYWHERE, at a
#: real token START (not preceded by an identifier character).  The AWS
#: ACCESS KEY ID alternative is separator-free (see
#: :data:`_AWS_ACCESS_KEY_ID_CORE`).
_SUBSTR_KEY_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:sk|pk|rk|api|glpat|xox[baprs]|gh[pousr]|AKIA|ASIA|AIza)"
    r"[-_][A-Za-z0-9_\-]{16,}"
    r"|(?<![A-Za-z0-9_])" + _AWS_ACCESS_KEY_ID_CORE
)

#: A JWT (a base64url header carrying the ``eyJ`` marker, then two more
#: dot-separated segments) ANYWHERE, bounded by identifier edges.  The
#: ``eyJ`` marker is what distinguishes a real JWT from an ordinary dotted
#: module path (``daemon.services.observer_channel``), which must NOT be
#: over-refused.
_SUBSTR_JWT_RE = re.compile(
    r"(?<![A-Za-z0-9_\-])eyJ[A-Za-z0-9_\-]{4,}\.[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}"
    r"(?![A-Za-z0-9_\-])"
)

#: An authorization-header fragment (``bearer <token>``) ANYWHERE.
_SUBSTR_AUTH_HEADER_RE = re.compile(r"(?<![A-Za-z])(?:basic|bearer)\s+\S{8,}", re.IGNORECASE)

#: An env-assignment fragment (``NAME=value``) ANYWHERE — the NAME is then
#: checked for credential-ISH vocabulary below before refusing, so an
#: ordinary ``level=info`` fragment is not over-refused.
_SUBSTR_ENV_ASSIGN_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_.\-]{0,63})\s*=\s*\S"
)

#: The credential-ISH words: a ``NAME=value`` fragment whose NAME contains
#: one of these (as a whole segment, so ``monkey`` does not hit ``key``)
#: is an env-assignment credential.
_CREDENTIALISH_NAME_WORDS = frozenset(
    {
        "api",
        "key",
        "token",
        "secret",
        "password",
        "passwd",
        "pwd",
        "credential",
        "credentials",
        "cred",
        "auth",
        "authorization",
        "bearer",
        "session",
        "access",
        "private",
        "client",
    }
)

#: A lowercase sha256 digest — a DIGEST is legitimate metadata in this
#: house (the guard itself reports sha256 prefixes), so it is not a
#: credential shape.
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

_UUID_CANONICAL_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_UUID_HEX_RE = re.compile(r"^[0-9a-fA-F]{32}$")
#: The ISO-8601 UTC timestamp shape.
_ISO_UTC_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$"
)

#: A kind slug.
_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

#: An instance id (a uuid, a versioned agent id, a short handle).
_INSTANCE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")

#: A lane name (``developer``, ``developer[v2]``, ``sonic-developer``…).
_LANE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-\[\]]{0,127}$")

#: The volatile roots that are ALWAYS refused (Rule B).
_VOLATILE_ROOTS = (
    Path("/tmp"),
    Path("/var/tmp"),
    Path("/dev/shm"),
)


# ── The typed results ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class ChannelResult:
    """The typed outcome of one channel operation.

    Attributes:
        ok: Whether the operation succeeded.
        reason: The stable machine-readable reason code (``"ok"`` when
            the operation succeeded).
        path: The filesystem path involved ("" when not applicable).
        field_path: The JSON pointer of the offending value ("" when not
            applicable) — e.g. ``"$.evidence"``.
        shape: The shape that tripped the secret guard ("" when not
            applicable) — e.g. ``"opaque-token"``.
        sha256_prefix: The first 12 hex characters of the sha256 of the
            offending VALUE.  The value itself is NEVER returned, logged
            or embedded in the reason.
        detail: A short non-secret detail (an exception TYPE name, a
            candidate root).  Never a value.
        event_id: The appended event's id (empty on failure) — a parent
            report cites the same event by this id.
    """

    ok: bool
    reason: str = REASON_OK
    path: str = ""
    field_path: str = ""
    shape: str = ""
    sha256_prefix: str = ""
    detail: str = ""
    event_id: str = ""

    def __bool__(self) -> bool:
        return self.ok

    def as_dict(self) -> dict[str, Any]:
        """A JSON-safe view of the result (never carries a value)."""
        return {
            "ok": self.ok,
            "reason": self.reason,
            "path": self.path,
            "field_path": self.field_path,
            "shape": self.shape,
            "sha256_prefix": self.sha256_prefix,
            "detail": self.detail,
            "event_id": self.event_id,
        }


@dataclass(frozen=True)
class ChannelResolution:
    """The typed outcome of the channel-path resolution.

    Attributes:
        ok: Whether a usable channel directory was resolved.
        reason: The stable reason code.
        path: The resolved ABSOLUTE channel directory ("" on failure).
        source: How the root was obtained — ``"channel_path"``,
            ``"install_root"``, ``"module_ancestor"`` or
            ``"cwd_ancestor"``.
        detail: A short non-secret detail.
    """

    ok: bool
    reason: str = REASON_OK
    path: str = ""
    source: str = ""
    detail: str = ""


@dataclass(frozen=True)
class _Violation:
    """An internal guard finding (never carries the offending value)."""

    reason: str
    pointer: str
    shape: str
    sha256_prefix: str = ""


# ── Small helpers ───────────────────────────────────────────────────────────


def _sha256_prefix(value: str, length: int = 12) -> str:
    """The first ``length`` hex characters of the sha256 of ``value``.

    The VALUE is never returned, logged or embedded anywhere — only this
    prefix, which lets an operator correlate a refusal with the value
    they know they passed.
    """
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:length]


def _utc_now_iso() -> str:
    """The current instant as ISO-8601 UTC (millisecond precision)."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _is_uuid_like(value: str) -> bool:
    """Whether ``value`` is a uuid, or ENDS with one.

    A uuid is not credential material, and this lane's marker vocabulary
    embeds one (``turn-budget-terminal-<uuid4>``) — both are exempt from
    the opaque/hex token shapes.

    NOTE (the 32-hex KNOWN LIMITATION): because a bare 32-hex string is
    exempted HERE, a real secret that happens to be exactly 32 hex
    characters is ACCEPTED — the two shapes are indistinguishable at
    this layer and the guard chooses not to over-refuse the uuid
    vocabulary.

    The SUFFIX form is deliberately narrow: the tail must be a CANONICAL
    dashed uuid, or a bare 32-hex uuid preceded by a separator.  A loose
    "contains 32 hex characters somewhere" rule would exempt every long
    hex string — i.e. it would defeat the hex-token shape entirely.
    """
    if _UUID_CANONICAL_RE.match(value) or _UUID_HEX_RE.match(value):
        return True
    if len(value) >= 36 and _UUID_CANONICAL_RE.match(value[-36:]):
        return True
    if len(value) >= 33 and _UUID_HEX_RE.match(value[-32:]):
        if value[-33] in "-_.:":
            return True
    return False


def _is_path_shaped(value: str) -> bool:
    """Whether ``value`` is PATH-shaped (so a long path is not a token)."""
    return value.startswith(("/", "./", "../", "~/")) or bool(
        re.match(r"^[A-Za-z]:[\\/]", value)
    )


def _credential_shape(value: str) -> Optional[str]:
    """The credential SHAPE of ``value`` (``None`` when it looks harmless).

    Conservative: the guard REFUSES rather than guesses, and the most
    specific shape wins.  The check runs in two stages:

    1. **PADDING (refused outright).**  A metadata-only value never needs
       leading or trailing whitespace, so a padded value — ``value !=
       value.strip()`` — is itself suspicious and is REFUSED as
       ``"padded-value"``.  This is what closes the trailing-space bypass:
       a key-prefixed token with one appended space can no longer slip
       through by failing an anchored match.  Every anchored check below
       also runs on the STRIPPED form (defence in depth).
    2. **SHAPE (anchored + embedded).**  Each anchored pattern catches a
       WHOLE-STRING token; the ``_SUBSTR_*`` patterns catch the same
       material BURIED in a longer value (a log line, a sentence).

    **KNOWN LIMITATIONS — what this check cannot see.**  This is a
    STRING-shape check: (1) an ``int`` or ``float`` secret (a numeric
    PIN, a raw counter used as a capability) has no string shape to match
    and is NOT detected — see :func:`_scan_value`, which passes numbers
    through; (2) a SHORT credential (``sk-abc``) passes — the key-prefix
    shapes require 16+ characters after the prefix; (3) a bare 32-hex
    string passes — it is indistinguishable from a uuid4 hex (see
    :func:`_is_uuid_like`).  The guard is conservative, never complete.
    """
    if not value:
        return None
    stripped = value.strip()
    if stripped != value:
        return "padded-value"
    if not stripped:
        return None
    if _AUTH_HEADER_RE.match(stripped):
        return "auth-header"
    if _KEY_PREFIX_RE.match(stripped):
        return "key-prefix"
    if _JWT_RE.match(stripped):
        return "jwt"
    if _ENV_ASSIGN_RE.match(stripped):
        return "env-assignment"
    if _DIGEST_RE.match(stripped):
        return None  # a sha256 digest is legitimate metadata here
    if _is_uuid_like(stripped):
        return None
    if _HEX_TOKEN_RE.match(stripped):
        return "hex-token"
    if _OPAQUE_TOKEN_RE.match(stripped):
        return "opaque-token"
    if _BASE64ISH_RE.match(stripped) and not _is_path_shaped(stripped):
        return "base64-token"
    # ── Embedded (substring) scans — a credential buried in a longer value.
    if _SUBSTR_AUTH_HEADER_RE.search(stripped):
        return "auth-header-embedded"
    if _SUBSTR_KEY_PREFIX_RE.search(stripped):
        return "key-prefix-embedded"
    if _SUBSTR_JWT_RE.search(stripped):
        return "jwt-embedded"
    for match in _SUBSTR_ENV_ASSIGN_RE.finditer(stripped):
        name = match.group(1)
        if _CREDENTIALISH_NAME_WORDS & _key_segments(name):
            return "env-assignment-embedded"
    return None


def _key_segments(key: str) -> set[str]:
    """The lower-cased alphanumeric segments of a key name."""
    return {segment for segment in re.split(r"[^a-z0-9]+", key.lower()) if segment}


def _key_is_forbidden(key: str) -> set[str]:
    """The forbidden words a KEY name carries (empty when it is clean).

    A key is refused when EITHER its segments hit
    :data:`_FORBIDDEN_KEY_SEGMENTS` (so ``api_key`` → ``{api, key}`` hits
    ``key``) OR its DE-SEPARATED form is itself a forbidden word (so
    ``API_KEY`` / ``API-KEY`` / ``ApiKey`` all collapse to ``apikey`` and
    hit even when separators were the only structure).
    """
    segments = _key_segments(key)
    hits = set(segments & _FORBIDDEN_KEY_SEGMENTS)
    deseparated = re.sub(r"[^a-z0-9]", "", key.lower())
    if deseparated in _FORBIDDEN_KEY_SEGMENTS:
        hits.add(deseparated)
    return hits


def _scan_value(
    value: Any,
    *,
    pointer: str,
    depth: int = 0,
) -> Optional[_Violation]:
    """The FIRST guard violation in ``value`` (``None`` when clean).

    Recursively rejects: forbidden key segments (env / command line /
    payload), non-JSON types, over-long strings and credential-SHAPED
    strings.
    """
    if depth > MAX_SNAPSHOT_DEPTH:
        return _Violation(REASON_INVALID_TYPE, pointer, "too-deep")
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        # KNOWN LIMITATION (MINOR-1): a string-shape guard cannot see a
        # NUMERIC secret (a numeric PIN, a raw capability counter).  A
        # number has no shape to match, so it is passed through — this
        # guard is conservative, never advertised as complete.
        return None
    if isinstance(value, str):
        if len(value) > MAX_STRING_CHARS:
            return _Violation(
                REASON_VALUE_TOO_LONG, pointer, "oversized-string", _sha256_prefix(value)
            )
        shape = _credential_shape(value)
        if shape:
            return _Violation(
                REASON_CREDENTIAL_SHAPE, pointer, shape, _sha256_prefix(value)
            )
        return None
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            violation = _scan_value(
                item, pointer=f"{pointer}[{index}]", depth=depth + 1
            )
            if violation is not None:
                return violation
        return None
    if isinstance(value, Mapping):
        for raw_key, item in value.items():
            if not isinstance(raw_key, str):
                return _Violation(REASON_INVALID_TYPE, pointer, "non-string-key")
            # MINOR-2: a KEY can itself be the credential.  Test its SHAPE
            # FIRST and, when it trips, report the PARENT pointer — the raw
            # key MUST NOT be echoed into the field path (it IS the value).
            key_shape = _credential_shape(raw_key)
            if key_shape:
                return _Violation(
                    REASON_CREDENTIAL_SHAPE,
                    pointer,
                    "credential-key:" + key_shape,
                    _sha256_prefix(raw_key),
                )
            forbidden = _key_is_forbidden(raw_key)
            if forbidden:
                return _Violation(
                    REASON_FORBIDDEN_FIELD,
                    f"{pointer}.{raw_key}",
                    "forbidden-key:" + ",".join(sorted(forbidden)),
                )
            violation = _scan_value(
                item, pointer=f"{pointer}.{raw_key}", depth=depth + 1
            )
            if violation is not None:
                return violation
        return None
    return _Violation(REASON_INVALID_TYPE, pointer, type(value).__name__)


def _validate_event_record(record: Mapping[str, Any]) -> Optional[_Violation]:
    """The FIRST violation of an event record (``None`` when it is clean).

    The record is an ALLOW-LIST: every key must be on
    :data:`EVENT_FIELD_NAMES`, so an env / command-line / payload field
    cannot even be expressed.
    """
    if not isinstance(record, Mapping):
        return _Violation(REASON_INVALID_TYPE, "$", "not-a-mapping")
    for key in record:
        if not isinstance(key, str):
            return _Violation(REASON_INVALID_TYPE, "$", "non-string-key")
        if key not in EVENT_FIELD_NAMES:
            # An off-list key that is itself credential-SHAPED must not be
            # echoed into the pointer — report the PARENT path instead.
            key_shape = _credential_shape(key)
            if key_shape:
                return _Violation(
                    REASON_CREDENTIAL_SHAPE,
                    "$",
                    "credential-key:" + key_shape,
                    _sha256_prefix(key),
                )
            forbidden = _key_is_forbidden(key)
            if forbidden:
                return _Violation(
                    REASON_FORBIDDEN_FIELD,
                    f"$.{key}",
                    "forbidden-key:" + ",".join(sorted(forbidden)),
                )
            return _Violation(REASON_UNEXPECTED_FIELD, f"$.{key}", "unexpected-field")
    for key in EVENT_FIELD_NAMES:
        if key not in record:
            return _Violation(REASON_INVALID_TYPE, f"$.{key}", "missing-field")

    ts = record["ts"]
    if not isinstance(ts, str) or not _ISO_UTC_RE.match(ts):
        return _Violation(REASON_INVALID_TYPE, "$.ts", "iso8601-utc")
    kind = record["kind"]
    if not isinstance(kind, str) or not _KIND_RE.match(kind):
        return _Violation(REASON_INVALID_TYPE, "$.kind", "kind-slug")
    event_id = record["event_id"]
    if not isinstance(event_id, str) or not _UUID_HEX_RE.match(event_id):
        return _Violation(REASON_INVALID_TYPE, "$.event_id", "uuid4-hex")
    instance_id = record["instance_id"]
    if not isinstance(instance_id, str) or not _INSTANCE_ID_RE.match(instance_id):
        return _Violation(REASON_INVALID_TYPE, "$.instance_id", "instance-id")
    lane = record["lane"]
    if not isinstance(lane, str) or not _LANE_RE.match(lane):
        return _Violation(REASON_INVALID_TYPE, "$.lane", "lane-name")
    for key in ("steps_used", "budget", "ceiling"):
        number = record[key]
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            return _Violation(REASON_INVALID_TYPE, f"$.{key}", "non-negative-int")
    marker = record["marker"]
    if not isinstance(marker, str) or not marker or len(marker) > 256:
        return _Violation(REASON_INVALID_TYPE, "$.marker", "marker-string")
    evidence = record["evidence"]
    if not isinstance(evidence, str) or not evidence or len(evidence) > 512:
        return _Violation(REASON_INVALID_TYPE, "$.evidence", "evidence-ref")

    for key, value in record.items():
        if not isinstance(value, str):
            continue
        shape = _credential_shape(value)
        if shape:
            return _Violation(
                REASON_CREDENTIAL_SHAPE, f"$.{key}", shape, _sha256_prefix(value)
            )
    return None


# ── The path resolution ─────────────────────────────────────────────────────


def _ancestor_with_releases(start: Path) -> Optional[Path]:
    """The nearest ancestor of ``start`` that CONTAINS a ``releases/`` dir.

    This is what makes a directory an INSTALL ROOT.  ``None`` when no
    such ancestor exists.
    """
    for ancestor in (start, *start.parents):
        try:
            if (ancestor / RELEASES_DIRNAME).is_dir():
                return ancestor
        except OSError:
            continue
    return None


def _tmpfs_mount_points(mounts_path: Path = Path("/proc/mounts")) -> tuple[Path, ...]:
    """The tmpfs/ramfs mount points (empty when the table is unreadable)."""
    try:
        raw = mounts_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    points: list[Path] = []
    for line in raw.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        fstype = parts[2]
        if fstype not in ("tmpfs", "ramfs"):
            continue
        mount_point = parts[1].replace("\\040", " ").replace("\\011", "\t")
        points.append(Path(mount_point))
    return tuple(points)


def _is_volatile_tmp(path: Path) -> bool:
    """Whether ``path`` sits under ``/tmp`` (or any other tmpfs).

    Rule B: a volatile path is REFUSED.  ``/tmp`` is volatile by
    definition — a reboot or a tmpfiles sweep erases it without warning.
    """
    for root in _VOLATILE_ROOTS:
        try:
            if path == root or root in path.parents:
                return True
        except OSError:  # pragma: no cover - defensive
            continue
    for mount in _tmpfs_mount_points():
        try:
            if path == mount or mount in path.parents:
                return True
        except OSError:  # pragma: no cover - defensive
            continue
    return False


def _check_channel_path(
    path: Path,
    *,
    source: str,
    allow_tmp: bool,
) -> ChannelResolution:
    """Apply Rule A (absolute) and Rule B to a candidate channel dir.

    Args:
        path: The candidate channel directory (already resolved).
        source: How the candidate was obtained.
        allow_tmp: Whether Rule B is relaxed for this candidate — TRUE
            for the ``install_root`` test seam ONLY (Rule C).
    """
    if RELEASES_DIRNAME in path.parts:
        return ChannelResolution(
            ok=False,
            reason=REASON_VOLATILE_RELEASES,
            path=str(path),
            source=source,
            detail=(
                "the channel directory is inside a releases/ subtree — a file "
                "under releases/<v>/ is silently deleted by the retention sweep"
            ),
        )
    if not allow_tmp and _is_volatile_tmp(path):
        return ChannelResolution(
            ok=False,
            reason=REASON_VOLATILE_TMP,
            path=str(path),
            source=source,
            detail=(
                "the channel directory is under /tmp or another tmpfs — the "
                "path is volatile and must never hold durable evidence"
            ),
        )
    return ChannelResolution(ok=True, reason=REASON_OK, path=str(path), source=source)


def resolve_channel_dir(
    *,
    install_root: Optional[str | Path] = None,
    channel_path: Optional[str | Path] = None,
    module_root: Optional[str | Path] = None,
    cwd: Optional[str | Path] = None,
) -> ChannelResolution:
    """Resolve the ONE channel directory (typed — never raises).

    The resolution order:

    1. ``channel_path`` — an EXPLICIT path.  Rule A and Rule B both
       apply (it is never a test seam).
    2. ``install_root`` — the **TEST/OVERRIDE SEAM** (Rule C).  The
       channel directory is ``<install_root>/.agents/shared/state/`` —
       the ONE shared durable-state directory (the RAM guard's budget
       snapshot is a member of the same directory).  Rule B is RELAXED
       for this seam only; Rule A is absolute.
       **Production callers NEVER pass this parameter.**
    3. The MODULE ancestor — the nearest ancestor of this module that
       contains a ``releases/`` directory (the install tree).
    4. The CWD ancestor — the same search, rooted at the working
       directory.

    If no candidate is found the resolution REFUSES with
    :data:`REASON_NO_INSTALL_ROOT` — the writer never silently writes
    somewhere else.

    A candidate that VIOLATES Rule A or Rule B is a REFUSAL, not a
    fall-through: the resolution stops at that candidate (a volatile
    candidate is a misconfiguration, and silently continuing would hide
    it).

    Args:
        install_root: The TEST/OVERRIDE SEAM (see above).
        channel_path: An explicit channel directory.
        module_root: A test seam for the module-ancestor search (the
            default is this module's own directory).
        cwd: A test seam for the cwd-ancestor search (the default is the
            process working directory).

    Returns:
        The typed resolution.
    """
    if install_root is not None and channel_path is not None:
        return ChannelResolution(
            ok=False,
            reason=REASON_CONFLICTING_PATH_ARGUMENTS,
            detail="install_root and channel_path are mutually exclusive",
        )

    try:
        if channel_path is not None:
            candidate = Path(channel_path).expanduser().resolve()
            return _check_channel_path(candidate, source="channel_path", allow_tmp=False)

        if install_root is not None:
            root = Path(install_root).expanduser().resolve()
            candidate = root / STATE_SUBDIR
            # Rule A is checked FIRST and is absolute — an injected root
            # that sits inside a releases/ subtree is refused even though
            # the seam relaxes Rule B.
            checked = _check_channel_path(candidate, source="install_root", allow_tmp=True)
            if not checked.ok:
                return checked
            if not (root / RELEASES_DIRNAME).is_dir():
                return ChannelResolution(
                    ok=False,
                    reason=REASON_NO_INSTALL_ROOT,
                    path=str(candidate),
                    source="install_root",
                    detail=(
                        "the injected install_root does not look like an install "
                        "tree (no releases/ directory)"
                    ),
                )
            return checked

        module_start = (
            Path(module_root).expanduser().resolve()
            if module_root is not None
            else Path(__file__).resolve().parent
        )
        cwd_start = (
            Path(cwd).expanduser().resolve() if cwd is not None else Path.cwd().resolve()
        )
        for source, start in (
            ("module_ancestor", module_start),
            ("cwd_ancestor", cwd_start),
        ):
            root = _ancestor_with_releases(start)
            if root is None:
                continue
            candidate = root / STATE_SUBDIR
            return _check_channel_path(candidate, source=source, allow_tmp=False)

        return ChannelResolution(
            ok=False,
            reason=REASON_NO_INSTALL_ROOT,
            detail=(
                "no ancestor of the module or the working directory contains a "
                "releases/ directory — refusing to guess a channel location"
            ),
        )
    except Exception as exc:  # never crash the caller at the boundary
        logger.error(
            "observer_channel: channel-path resolution FAILED: %s",
            type(exc).__name__,
            extra={"event": "observer_channel.resolution_failed"},
        )
        return ChannelResolution(
            ok=False,
            reason=REASON_INVALID_PATH,
            detail=f"resolution failed: {type(exc).__name__}",
        )


# ── The durable write primitives ────────────────────────────────────────────


def _fsync_fd(fd: int) -> None:
    """fsync a file descriptor (the seam the tests spy on)."""
    os.fsync(fd)


#: The temp-file shape ``_atomic_write_bytes`` creates:
#: ``.<member>.tmp-<32 hex>`` — the ONLY shape the stale-temp reaper
#: removes (``events.jsonl`` / ``state.json`` / a rotated generation
#: never match).
_STALE_TEMP_RE = re.compile(r"^\..+\.tmp-[0-9a-f]{32}$")


def _fsync_dir(directory: Path) -> bool:
    """fsync a DIRECTORY so a rename/creation is durable.

    Best-effort: a filesystem that refuses a directory fsync does not
    fail the write.
    """
    try:
        dir_fd = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return False
    try:
        os.fsync(dir_fd)
        return True
    except OSError:
        return False
    finally:
        os.close(dir_fd)


def _replace(source: Path, target: Path) -> None:
    """The ATOMIC rename seam (``os.replace`` — the tests spy on this)."""
    os.replace(source, target)


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """Replace ``target`` with ``data`` ATOMICALLY.

    The temp file is created in the TARGET'S OWN DIRECTORY (a rename is
    only atomic within one filesystem), written, fsynced, then
    ``os.replace``d over the target; the directory is fsynced afterwards
    so the swap itself is durable.  A reader therefore NEVER observes a
    partial file — it sees either the old content or the new one.
    """
    tmp_path = target.parent / f".{target.name}.tmp-{uuid.uuid4().hex}"
    fd: Optional[int] = None
    try:
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            fd = None
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(tmp_path, target)
        tmp_path = None  # type: ignore[assignment]
        _fsync_dir(target.parent)
    except BaseException:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _append_line(path: Path, line: bytes) -> None:
    """Append ONE complete line to ``path`` and fsync it.

    The append is a SINGLE ``os.write`` on an ``O_APPEND`` descriptor, so
    a concurrent writer's bytes can never interleave with ours; the
    fsync happens BEFORE the call returns.
    """
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        written = os.write(fd, line)
        while written < len(line):  # pragma: no cover - a partial write is not expected
            written += os.write(fd, line[written:])
        _fsync_fd(fd)
    finally:
        os.close(fd)


def _count_lines(path: Path) -> int:
    """The number of newline-terminated lines in ``path`` (0 when absent)."""
    try:
        with open(path, "rb") as handle:
            total = 0
            for chunk in iter(lambda: handle.read(65536), b""):
                total += chunk.count(b"\n")
            return total
    except FileNotFoundError:
        return 0
    except OSError:
        return 0


# ── The channel ─────────────────────────────────────────────────────────────


class ObserverChannel:
    """The durable observer channel: a snapshot plus an event ledger.

    The channel is USABLE with no daemon config and no daemon process
    running — every path and every budget is an ARGUMENT.

    Args:
        install_root: The **TEST/OVERRIDE SEAM** (Rule C) — see
            :func:`resolve_channel_dir`.  Production callers never pass it.
        channel_path: An explicit channel directory (Rule A and Rule B
            both apply).
        module_root: A test seam for the module-ancestor search.
        cwd: A test seam for the cwd-ancestor search.
        max_events: The event cap in LINES (the documented default is
            :data:`DEFAULT_MAX_EVENT_LINES`).
    """

    def __init__(
        self,
        *,
        install_root: Optional[str | Path] = None,
        channel_path: Optional[str | Path] = None,
        module_root: Optional[str | Path] = None,
        cwd: Optional[str | Path] = None,
        max_events: int = DEFAULT_MAX_EVENT_LINES,
    ) -> None:
        self._resolution = resolve_channel_dir(
            install_root=install_root,
            channel_path=channel_path,
            module_root=module_root,
            cwd=cwd,
        )
        try:
            self._max_events = max(1, int(max_events))
        except (TypeError, ValueError):
            self._max_events = DEFAULT_MAX_EVENT_LINES

    # ── the shape ───────────────────────────────────────────────────────────

    @property
    def resolution(self) -> ChannelResolution:
        """The typed resolution this channel was built with."""
        return self._resolution

    @property
    def ok(self) -> bool:
        """Whether the channel directory was resolved."""
        return self._resolution.ok

    @property
    def max_events(self) -> int:
        """The event cap in LINES."""
        return self._max_events

    @property
    def channel_dir(self) -> Optional[Path]:
        """The resolved channel directory (``None`` when unresolved)."""
        if not self._resolution.ok:
            return None
        return Path(self._resolution.path)

    @property
    def state_path(self) -> Optional[Path]:
        """The snapshot member's path (``None`` when unresolved)."""
        directory = self.channel_dir
        return None if directory is None else directory / STATE_FILENAME

    @property
    def events_path(self) -> Optional[Path]:
        """The event member's path (``None`` when unresolved)."""
        directory = self.channel_dir
        return None if directory is None else directory / EVENTS_FILENAME

    @property
    def rotated_events_path(self) -> Optional[Path]:
        """The ONE retained rotated generation's path."""
        directory = self.channel_dir
        return None if directory is None else directory / ROTATED_EVENTS_FILENAME

    # ── the internals ───────────────────────────────────────────────────────

    def _unavailable(self) -> ChannelResult:
        """The typed failure every operation returns when unresolved."""
        logger.warning(
            "observer_channel: refusing to write — channel unavailable (%s)",
            self._resolution.reason,
            extra={"event": "observer_channel.channel_unavailable"},
        )
        return ChannelResult(
            ok=False,
            reason=self._resolution.reason,
            path=self._resolution.path,
            detail=self._resolution.detail,
        )

    def _ensure_dir(self) -> None:
        """Create the channel directory — EVERY missing ancestor at 0700.

        ``mkdir(parents=True, mode=0o700)`` applies the mode to the LEAF
        only; the intermediate ancestors would inherit the umask default.
        The channel holds durable evidence, so each missing ancestor is
        created explicitly at 0700 (an existing ancestor is never
        touched).  This is also the channel-open point: the best-effort
        stale-temp reaper runs here.
        """
        directory = self.channel_dir
        if directory is None:  # pragma: no cover - guarded by the caller
            raise OSError("the channel directory is unresolved")
        missing: list[Path] = []
        cursor = directory
        while not cursor.exists():
            missing.append(cursor)
            parent = cursor.parent
            if parent == cursor:  # pragma: no cover - the filesystem root
                break
            cursor = parent
        for path in reversed(missing):
            try:
                path.mkdir(mode=0o700)
            except FileExistsError:  # pragma: no cover - a concurrent creator won
                pass
        self._sweep_stale_temp_files()

    def _sweep_stale_temp_files(self) -> None:
        """BEST-EFFORT reaper for orphaned snapshot temp files (never raises).

        A ``SIGKILL`` between the temp write and the ``os.replace``
        orphans a ``.<member>.tmp-<32-hex>`` file.  At channel open this
        sweep removes temp-SHAPED files (:data:`_STALE_TEMP_RE`) older
        than :data:`STALE_TEMP_MAX_AGE_SECONDS`; a YOUNG in-flight temp
        may belong to a concurrent writer and is NEVER touched.  Every
        failure is swallowed — the sweep must never break a write.
        """
        directory = self.channel_dir
        if directory is None:  # pragma: no cover - guarded by the caller
            return
        try:
            now = time.time()
            for entry in directory.iterdir():
                if not _STALE_TEMP_RE.match(entry.name):
                    continue
                try:
                    age = now - entry.stat().st_mtime
                except OSError:  # pragma: no cover - vanished mid-sweep
                    continue
                if age < STALE_TEMP_MAX_AGE_SECONDS:
                    continue
                try:
                    entry.unlink(missing_ok=True)
                except OSError:  # pragma: no cover - best effort
                    continue
        except OSError:  # pragma: no cover - best effort
            return

    @contextlib.contextmanager
    def _lock(self) -> Iterator[bool]:
        """The channel's EXCLUSIVE advisory lock — LOAD-BEARING.

        The lock is an ``fcntl.flock(LOCK_EX)`` on the CHANNEL DIRECTORY's
        own descriptor — no extra lock file is added to the member set,
        and the lock serialises the append + rotation sequence across
        threads AND across processes.

        Yields:
            ``True`` when the lock was ACQUIRED; ``False`` when it could
            not be (no resolved directory, no ``fcntl``, the directory
            cannot be opened, or ``flock`` fails).  The caller must
            REFUSE the operation on ``False`` — a best-effort lock would
            let two writers rotate at once and silently lose a fresh
            line to the second ``os.replace``.
        """
        directory = self.channel_dir
        if directory is None or fcntl is None:
            logger.warning(
                "observer_channel: advisory lock unavailable (%s) — "
                "refusing to write unlocked",
                "no channel directory" if directory is None else "no fcntl",
                extra={"event": "observer_channel.lock_unavailable"},
            )
            yield False
            return
        try:
            dir_fd = os.open(str(directory), os.O_RDONLY)
        except OSError as exc:
            logger.warning(
                "observer_channel: advisory lock unavailable (%s) — "
                "refusing to write unlocked",
                type(exc).__name__,
                extra={"event": "observer_channel.lock_unavailable"},
            )
            yield False
            return
        acquired = False
        try:
            try:
                fcntl.flock(dir_fd, fcntl.LOCK_EX)
                acquired = True
            except OSError as exc:
                logger.warning(
                    "observer_channel: advisory lock unavailable (%s) — "
                    "refusing to write unlocked",
                    type(exc).__name__,
                    extra={"event": "observer_channel.lock_unavailable"},
                )
            yield acquired
        finally:
            if acquired:
                try:
                    fcntl.flock(dir_fd, fcntl.LOCK_UN)
                except OSError:  # pragma: no cover - defensive
                    pass
            os.close(dir_fd)

    def _rotate_if_needed(self, events_path: Path) -> bool:
        """Rotate the ledger when it reached the cap (ONE generation only).

        The current ledger becomes ``events.jsonl.1`` — overwriting the
        previous generation, so there is NEVER a ``events.jsonl.2`` — and
        a fresh ``events.jsonl`` starts.
        """
        if _count_lines(events_path) < self._max_events:
            return False
        rotated = events_path.parent / ROTATED_EVENTS_FILENAME
        _replace(events_path, rotated)
        _fsync_dir(events_path.parent)
        logger.info(
            "observer_channel: rotated the event ledger at the cap (%d lines)",
            self._max_events,
            extra={"event": "observer_channel.events_rotated"},
        )
        return True

    # ── the public surface ─────────────────────────────────────────────────

    def write_snapshot(self, payload: Mapping[str, Any]) -> ChannelResult:
        """Replace the snapshot member atomically.

        The payload is METADATA ONLY: a forbidden key segment (env /
        command line / payload) or a credential-SHAPED value is REFUSED
        with the field path, the shape and a sha256 prefix — never the
        value.

        Returns:
            The typed result.
        """
        if not self._resolution.ok:
            return self._unavailable()

        if not isinstance(payload, Mapping):
            return ChannelResult(
                ok=False,
                reason=REASON_INVALID_TYPE,
                path=self._resolution.path,
                field_path="$",
                shape="not-a-mapping",
            )

        violation = _scan_value(payload, pointer="$")
        if violation is not None:
            logger.warning(
                "observer_channel: snapshot REFUSED (%s at %s, shape=%s)",
                violation.reason,
                violation.pointer,
                violation.shape,
                extra={"event": "observer_channel.snapshot_refused"},
            )
            return ChannelResult(
                ok=False,
                reason=violation.reason,
                path=self._resolution.path,
                field_path=violation.pointer,
                shape=violation.shape,
                sha256_prefix=violation.sha256_prefix,
            )

        try:
            # `default=str` is deliberately ABSENT: the guard already
            # proved every value JSON-safe, so a fallback stringifier could
            # only ever leak an object's repr.
            data = json.dumps(
                payload, sort_keys=True, indent=2, ensure_ascii=True
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            return ChannelResult(
                ok=False,
                reason=REASON_INVALID_TYPE,
                path=self._resolution.path,
                detail=f"payload is not serializable: {type(exc).__name__}",
            )
        if len(data) > MAX_SNAPSHOT_BYTES:
            return ChannelResult(
                ok=False,
                reason=REASON_SNAPSHOT_TOO_LARGE,
                path=self._resolution.path,
                detail=f"snapshot exceeds {MAX_SNAPSHOT_BYTES} bytes",
            )

        state_path = self.state_path
        if state_path is None:  # pragma: no cover - guarded by the resolution check
            return self._unavailable()
        try:
            self._ensure_dir()
            with self._lock() as locked:
                if not locked:
                    # The lock is LOAD-BEARING: an unlocked snapshot write
                    # would race a concurrent replace — refuse instead.
                    return ChannelResult(
                        ok=False,
                        reason=REASON_IO_FAILED,
                        path=str(state_path),
                        detail=(
                            "the advisory lock is unavailable — refusing "
                            "to write the snapshot unlocked"
                        ),
                    )
                _atomic_write_bytes(state_path, data)
        except Exception as exc:
            logger.error(
                "observer_channel: snapshot write FAILED: %s",
                type(exc).__name__,
                extra={"event": "observer_channel.snapshot_io_failed"},
            )
            return ChannelResult(
                ok=False,
                reason=REASON_IO_FAILED,
                path=str(state_path),
                detail=f"write failed: {type(exc).__name__}",
            )

        logger.debug(
            "observer_channel: snapshot replaced (%d bytes)",
            len(data),
            extra={"event": "observer_channel.snapshot_written"},
        )
        return ChannelResult(ok=True, reason=REASON_OK, path=str(state_path))

    def append_record(self, record: Mapping[str, Any]) -> ChannelResult:
        """Append ONE validated event record to the ledger.

        The record is validated against the event ALLOW-LIST before
        anything is written; an unknown field (and therefore any
        env / command-line / payload field) is REFUSED.

        Returns:
            The typed result — on success ``event_id`` carries the id a
            parent report can cite.
        """
        if not self._resolution.ok:
            return self._unavailable()

        violation = _validate_event_record(record)
        if violation is not None:
            logger.warning(
                "observer_channel: event REFUSED (%s at %s, shape=%s)",
                violation.reason,
                violation.pointer,
                violation.shape,
                extra={"event": "observer_channel.event_refused"},
            )
            return ChannelResult(
                ok=False,
                reason=violation.reason,
                path=self._resolution.path,
                field_path=violation.pointer,
                shape=violation.shape,
                sha256_prefix=violation.sha256_prefix,
            )

        events_path = self.events_path
        if events_path is None:  # pragma: no cover - guarded by the resolution check
            return self._unavailable()
        try:
            line = (
                json.dumps(
                    record, sort_keys=True, ensure_ascii=True, separators=(",", ":")
                )
                + "\n"
            ).encode("utf-8")
            self._ensure_dir()
            with self._lock() as locked:
                if not locked:
                    # The lock is LOAD-BEARING: an unlocked writer racing a
                    # rotation can silently LOSE a fresh line (the second
                    # os.replace moves a file already holding it) — refuse.
                    return ChannelResult(
                        ok=False,
                        reason=REASON_IO_FAILED,
                        path=str(events_path),
                        detail=(
                            "the advisory lock is unavailable — refusing "
                            "to append unlocked"
                        ),
                    )
                self._rotate_if_needed(events_path)
                _append_line(events_path, line)
                _fsync_dir(events_path.parent)
        except Exception as exc:
            logger.error(
                "observer_channel: event append FAILED: %s",
                type(exc).__name__,
                extra={"event": "observer_channel.event_io_failed"},
            )
            return ChannelResult(
                ok=False,
                reason=REASON_IO_FAILED,
                path=str(events_path),
                detail=f"append failed: {type(exc).__name__}",
            )

        event_id = str(record.get("event_id") or "")
        logger.info(
            "observer_channel: event appended (kind=%s, event_id=%s)",
            record.get("kind"),
            event_id,
            extra={"event": "observer_channel.event_appended"},
        )
        return ChannelResult(
            ok=True, reason=REASON_OK, path=str(events_path), event_id=event_id
        )

    def append_event(
        self,
        *,
        kind: str,
        instance_id: str,
        lane: str,
        steps_used: int,
        budget: int,
        ceiling: int,
        marker: str,
        evidence: str,
        event_id: Optional[str] = None,
        ts: Optional[str] = None,
    ) -> ChannelResult:
        """Build the event record and append it.

        The record carries the schema floor: ``ts`` (ISO-8601 UTC),
        ``kind``, ``event_id`` (uuid4 hex), ``instance_id``, ``lane``,
        ``steps_used``, ``budget``, ``ceiling``, ``marker`` and
        ``evidence`` (a path-or-ref).

        Returns:
            The typed result — on success ``event_id`` carries the id a
            parent report can cite.
        """
        try:
            counters = {
                "steps_used": int(steps_used),
                "budget": int(budget),
                "ceiling": int(ceiling),
            }
        except (TypeError, ValueError) as exc:
            return ChannelResult(
                ok=False,
                reason=REASON_INVALID_TYPE,
                path=self._resolution.path,
                field_path="$.steps_used",
                shape=f"non-int:{type(exc).__name__}",
            )
        record = {
            "ts": ts or _utc_now_iso(),
            "kind": kind,
            "event_id": event_id or uuid.uuid4().hex,
            "instance_id": instance_id,
            "lane": lane,
            "marker": marker,
            "evidence": evidence,
            **counters,
        }
        return self.append_record(record)
