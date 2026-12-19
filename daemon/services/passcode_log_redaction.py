"""Passcode log redaction filter (passcode-url-param commission).

The live-view passcode is a bearer secret: whoever reads it in a log line
gains the same access as the customer holding the link. This module owns
the LAST line of defence for it: a :class:`logging.Filter` that scrubs any
``passcode=<value>`` occurrence from a record's rendered message before a
handler formats it.

**What is matched.** A ``passcode`` parameter NAME (case-insensitive, at
a name boundary: preceded by string start, space, ``?``, ``&``, ``=``,
quotes, parentheses, or the percent-encoded query-start ``%3F`` — never
the tail of a longer name like ``notpasscode``) followed by ``=`` or its
percent-encoded form ``%3D``, then the value. The value ends at the
first character that cannot be part of a query value (whitespace, ``&``,
``#``, quotes, angle brackets, ...) so a passcode embedded in a larger
line (``... return_to=%2Fviews%2Fx%3Fpasscode%3Dabc123&raw=1``) is
redacted without eating the rest of the line. Both the raw form the gate
consumes and the URL-quoted form the auth middleware's ``[AuthAudit]``
line emits are therefore covered. Adjacent parameter NAMES that merely
contain the word survive: ``passcode_lock=true`` and
``passcode_grant_ttl=9`` are untouched (the separator must follow the
name immediately).

**What is replaced.** Only the VALUE is replaced, with the fixed token
:data:`REDACTED`; the ``passcode=`` name is kept so an operator can still
see that a passcode was present. A line with no passcode is returned
byte-identical.

**Failure mode.** A filter that raises breaks logging for every record it
touches, so :meth:`PasscodeLogRedactionFilter.filter` never raises: every
scrub step is wrapped, and any unexpected record shape (bytes msg, a
``msg``/``args`` pair whose interpolation throws, non-str args, an
``exc_info`` tuple) degrades to a best-effort scrub or a clean
pass-through.

**Where it is attached.** Handlers, never loggers: a filter on a logger
applies only to records logged *through that logger object*, not to
records propagated up from child loggers. :func:`daemon.logging_setup.install_root_logging`
attaches one shared instance to the handlers it installs (stderr + the
rotating file handler), which is the single wiring point covering both
processes (the main app and the standalone public surface) because both
boot through ``_serve_with_bind_retry``.

Mirrors the handler-level posture of
:mod:`daemon.util.log_redaction_filter` (the KMS scrub); the two filters
are complementary and both may sit on the same handler.
"""

from __future__ import annotations

import logging
import re
from typing import Any

__all__ = [
    "FILTER_NAME",
    "REDACTED",
    "PasscodeLogRedactionFilter",
    "get_passcode_log_redaction_filter",
    "scrub_passcode",
]

#: Fixed token emitted in place of a passcode VALUE. Deliberately short and
#: free of ``=``/``&`` so a re-scrub is idempotent.
REDACTED = "[REDACTED]"

#: Parameter-name boundary: ``passcode`` must not be the tail of a longer
#: name (``notpasscode=`` must NOT match) — a zero-width lookbehind keeps
#: any occurrence preceded by a non-name character (space, ``?``, ``&``,
#: ``=``, quotes, ``(``, ...) — plus the percent-encoded query-start
#: ``%3F`` (whose trailing ``F`` IS a name character, so it needs the
#: explicit alternative). The prefix is NOT consumed: the replacement
#: keeps whatever delimiter precedes the name verbatim.
_NAME_RE = r"(?P<name>(?:(?<![A-Za-z0-9_%])|%3[Ff])(?i:passcode))"

#: Separator: literal ``=`` or the percent-encoded ``%3D`` (also ``%3d``).
_SEP_RE = r"(?P<sep>%3[dD]|=)"

#: Value: everything up to a query-value terminator. Conservative on
#: purpose: a value never contains whitespace, ``&``, ``#``, quotes or
#: angle brackets in any encoding the log lines carry.
_VALUE_RE = r"[^\s&#'\"<>]*"

_PASSCODE_RE = re.compile(_NAME_RE + _SEP_RE + _VALUE_RE)

#: Filter name — used as ``logging.Filter``'s ``name`` attribute and for
#: identity checks during idempotent install (see :mod:`passcode_log_redaction`).
FILTER_NAME = "passcode_log_redaction"

#: Filler used when a record's own rendering cannot be trusted: the raw
#: template with placeholders removed so a secret cannot survive inside it.
_SAFE_TOKEN = "<unformattable>"


def _scrub_text(text: str) -> str:
    """Replace every ``passcode=<value>`` value in ``text`` with :data:`REDACTED`."""
    def _sub(match: re.Match[str]) -> str:
        return f"{match.group('name')}{match.group('sep')}{REDACTED}"

    return _PASSCODE_RE.sub(_sub, text)


def _coerce_to_text(value: Any) -> str | None:
    """Best-effort ``str`` of an arbitrary record fragment.

    Returns ``None`` when the value cannot be rendered safely.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", "replace")
    try:
        return str(value)
    except Exception:  # noqa: BLE001 — a hostile __str__ must not break logging
        return None


def scrub_passcode(record: logging.LogRecord) -> bool:
    """Scrub ``record`` in place; return True iff it was mutated.

    Never raises. The mutation contract mirrors the KMS filter
    (:mod:`daemon.util.log_redaction_filter`): on a scrub, ``record.msg``
    becomes the fully-rendered redacted text and ``record.args`` is
    cleared, so every later formatter emits the redacted line as-is
    (``getMessage`` skips re-interpolation when ``args`` is falsy, so a
    stray ``%`` in the rendered text cannot raise). The ``exc_info``
    traceback text is rendered once here and cached on ``record.exc_text``
    — the stdlib formatter reuses that cache, so the render happens
    exactly once, scrubbed.
    """
    try:
        msg = getattr(record, "msg", None)

        # ── 1. Render the message defensively ──────────────────────────
        try:
            rendered = record.getMessage()
        except Exception:  # noqa: BLE001 — bad %-args must not escape
            template = _coerce_to_text(msg)
            if template is None:
                return False
            if getattr(record, "args", None):
                # Drop the placeholders' payload entirely: the template is
                # kept for shape, the args are discarded (they may carry
                # the secret and we cannot interpolate them safely).
                template = template.replace(
                    "%s", _SAFE_TOKEN
                ).replace("%r", _SAFE_TOKEN).replace("%d", _SAFE_TOKEN)
            rendered = template

        if not isinstance(rendered, str):
            rendered = _coerce_to_text(rendered)
            if rendered is None:
                return False

        # ── 2. Scrub the rendered text ──────────────────────────────────
        redacted = _scrub_text(rendered)
        mutated = redacted != rendered

        # ── 3. exc_info: the traceback text can carry the URL too ──────
        exc_info = getattr(record, "exc_info", None)
        if exc_info:
            exc_text = getattr(record, "exc_text", None)
            if not isinstance(exc_text, str):
                try:
                    exc_text = logging.Formatter().formatException(exc_info)
                except Exception:  # noqa: BLE001
                    exc_text = None
            if isinstance(exc_text, str):
                scrubbed_exc = _scrub_text(exc_text)
                if scrubbed_exc != exc_text:
                    mutated = True
                # Cache the scrubbed text — the stdlib formatter reuses
                # ``record.exc_text`` verbatim when present.
                record.exc_text = scrubbed_exc

        if not mutated:
            return False

        record.msg = redacted
        record.args = ()
        return True
    except Exception:  # noqa: BLE001 — the filter NEVER breaks logging
        return False


class PasscodeLogRedactionFilter(logging.Filter):
    """Handler-level filter that removes passcode values from log records.

    Attach to HANDLERS (see :func:`daemon.logging_setup.install_root_logging`),
    never to a logger: logger-level filters do not see records propagated
    from child loggers, so they would silently protect nothing.

    ``filter`` always returns ``True`` (records are never dropped) and
    never raises.
    """

    def __init__(self, name: str = FILTER_NAME) -> None:
        super().__init__(name=name)

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        scrub_passcode(record)
        return True


#: One shared instance per process. The singleton matters for the install
#: path's idempotency check (``filter is installed_filter``) exactly as it
#: does for the KMS filter.
_FILTER_SINGLETON: PasscodeLogRedactionFilter | None = None


def get_passcode_log_redaction_filter() -> PasscodeLogRedactionFilter:
    """Return the process-wide :class:`PasscodeLogRedactionFilter`."""
    global _FILTER_SINGLETON
    if _FILTER_SINGLETON is None:
        _FILTER_SINGLETON = PasscodeLogRedactionFilter()
    return _FILTER_SINGLETON


def reset_for_tests() -> None:
    """Drop the singleton (test-only; production never calls this)."""
    global _FILTER_SINGLETON
    _FILTER_SINGLETON = None
