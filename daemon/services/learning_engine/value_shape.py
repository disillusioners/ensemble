"""The report's VALUE SHAPE and its SECRET-FREE rule (P2 T2.1, D5.3/D5.17).

PURE DATA MODULE — dormant, import-time-side-effect-free. It touches no
DB, no network and no filesystem.

TWO PRIMITIVES the whole report contract rests on:

1. **THE VALUE RULE (D5.3).** Every value is rendered as
   ``(value, method, coverage, timestamp)`` or as
   ``UNMEASURABLE(<reason>)``. **No section may emit a bare number, and
   no section may emit a zero it did not measure.** An absent section
   renders ``UNMEASURABLE(<reason>)`` IN PLACE — never omitted, because
   an omitted section reads as "not applicable", which is a different
   claim.

2. **THE SECRET-FREE RULE (D5.17).** The report carries NAMES and
   ``sha256[:12]`` prefixes only — no key material, no credential, no
   connection string, no absolute host path outside the declared
   ``data_dir`` root. **The rule is enforced by the WRITER, not by a
   render-time redaction pass:** a filter that can be forgotten by one
   section is a filter that WILL be forgotten. A section that cannot be
   stated without a secret states the FACT of the omission.

A violation NEVER echoes the offending value — the error names the
JSON path and the rule, so a secret cannot reach a transcript through
the error message either.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

#: The four fields of a value block (D5.3).
VALUE_FIELDS: tuple[str, ...] = ("value", "method", "coverage", "timestamp")

#: The rendered form of an unmeasurable section (D5.3).
UNMEASURABLE_TEMPLATE = "UNMEASURABLE(%s)"


class ValueShapeError(ValueError):
    """A payload violates the report's value rule."""


class SecretInPayloadError(ValueError):
    """A payload carries something the secret-free rule forbids.

    The message names the JSON PATH and the RULE — never the offending
    value, so the error itself cannot become the leak.
    """


def unmeasurable(reason: str) -> str:
    """Render an absent section IN PLACE (D5.3)."""
    return UNMEASURABLE_TEMPLATE % reason


def is_value_block(obj: Any) -> bool:
    """True when the object carries the four value fields."""
    return isinstance(obj, dict) and all(f in obj for f in VALUE_FIELDS)


def value_block(
    value: Any,
    method: str,
    coverage: str,
    timestamp: str,
    **extra: Any,
) -> dict[str, Any]:
    """Build a ``(value, method, coverage, timestamp)`` block.

    ``method`` is never empty — a value without a named read site is not
    a value (D5.3). ``extra`` carries the shape's own extra fields (a
    leg's ``reason``, an ineligible bucket's ``vacuity``).
    """
    if not isinstance(method, str) or not method.strip():
        raise ValueShapeError("a value block must name a read site in `method`")
    block: dict[str, Any] = {
        "value": value,
        "method": method,
        "coverage": coverage,
        "timestamp": timestamp,
    }
    block.update(extra)
    return block


def assert_value_shape(payload: Any) -> None:
    """Assert the payload obeys the value rule. Raises ValueShapeError.

    Two rules, both of which can fail:

    * a mapping that carries ANY of the four value fields must carry
      ALL FOUR, and its ``method`` must be a non-empty string;
    * every numeric leaf must sit INSIDE a value block — a bare number
      is a forbidden shape (D5.3).
    """
    _walk_shape(payload, "$", False)


def _walk_shape(node: Any, path: str, inside_value_block: bool) -> None:
    if isinstance(node, dict):
        is_block = is_value_block(node)
        has_any = any(f in node for f in VALUE_FIELDS)
        if has_any and not is_block:
            missing = [f for f in VALUE_FIELDS if f not in node]
            raise ValueShapeError(
                "mapping at %s carries value fields but is missing %s — a value is "
                "rendered as (value, method, coverage, timestamp)" % (path, missing)
            )
        if is_block:
            method = node.get("method")
            if not isinstance(method, str) or not method.strip():
                raise ValueShapeError("value block at %s has no read site in `method`" % path)
        for key, child in node.items():
            _walk_shape(child, "%s.%s" % (path, key), is_block)
        return
    if isinstance(node, list):
        for index, child in enumerate(node):
            _walk_shape(child, "%s[%d]" % (path, index), inside_value_block)
        return
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        if not inside_value_block:
            raise ValueShapeError(
                "bare number at %s — every numeric field is rendered as "
                "(value, method, coverage, timestamp)" % path
            )


#: The sha256[:12] prefix D5.17 permits in place of a value.
_SHA_PREFIX_RE = re.compile(r"^[0-9a-f]{12}$")

#: Value shapes that are forbidden outright. The house has paid for a
#: leak twice (a live provider key + an encryption key in a transcript),
#: so the shapes are named rather than guessed at.
#:
#: The scan runs on EVERY string VALUE in the payload (by SHAPE, not
#: only by name) — a credential under a renamed key (``{"notes": …}``)
#: must land the same way a named one does. The vendor shapes reuse the
#: repo's existing regexes (copied verbatim with citations — neither
#: source module is import-pure, so they cannot be imported here):
#: ``daemon/tools/bash.py:291`` (``_SECRET_VALUE_PREFIX_RE`` — the
#: ``ghp_`` / ``xox[baprs]-`` / ``AKIA`` / ``glpat-`` prefix families)
#: and ``daemon/repositories/pok/repository.py:114``
#: (``aws_access_key`` — the full ``AKIA|ASIA`` + 16 body shape). The
#: JWT shape has no repo precedent and is new here.
_SECRET_VALUE_PATTERNS: tuple[tuple[str, "re.Pattern[str]"], ...] = (
    ("provider-key-shape", re.compile(r"\bsk-[A-Za-z0-9_\-]{6,}")),
    # shape from daemon/tools/bash.py:291 (_SECRET_VALUE_PREFIX_RE)
    ("github-token-shape", re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{16,}")),
    # shape from daemon/tools/bash.py:291 (_SECRET_VALUE_PREFIX_RE)
    ("gitlab-token-shape", re.compile(r"(?<![A-Za-z0-9])glpat-[A-Za-z0-9_\-]{14,}")),
    # prefix shape from daemon/tools/bash.py:291 (_SECRET_VALUE_PREFIX_RE)
    ("slack-token-shape", re.compile(r"(?<![A-Za-z0-9])xox[baprs]-[A-Za-z0-9\-]{8,}")),
    # full shape from daemon/repositories/pok/repository.py:114 (aws_access_key)
    ("aws-access-key-shape", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    # JWT (header.payload.signature) — no repo regex exists; new shape.
    # The ``eyJ`` head is base64 of ``{"`` — the signature of a bearer token.
    ("jwt-shape", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{4,}\.[A-Za-z0-9_\-]{8,}")),
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("credential-bearing-uri", re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s:/@]+:[^\s/@]+@")),
    (
        "absolute-host-path",
        re.compile(r"(?<![\w.:])/(?:home|root|usr|var|etc|opt|mnt|srv|tmp|Users|Volumes)(?:/[\w.\-+]+)+"),
    ),
)

#: The GENERIC OPAQUE-TOKEN rule's minimum run length. 32 chosen because
#: every legitimate long artifact in this report is SHORTER or
#: SINGLE-CASE: ``sha256[:12]`` prefixes (12), short commit shas (7–12),
#: UUID segments (≤12), snake_case section/method names (lowercase+_
#: only). 32 is above all of them.
OPAQUE_TOKEN_MIN_LEN = 32

#: The candidate run for the generic opaque-token rule: at least
#: ``OPAQUE_TOKEN_MIN_LEN`` characters from the url-safe base64 alphabet,
#: bounded on both sides so a token does not borrow characters from
#: adjacent prose.
_OPAQUE_TOKEN_RUN_RE = re.compile(
    r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-]{%d,}(?![A-Za-z0-9_\-])" % OPAQUE_TOKEN_MIN_LEN
)


def _opaque_token_hit(text: str) -> str | None:
    """The GENERIC opaque-token hit in ``text``, or None.

    A candidate run qualifies when it mixes ALL THREE character classes
    (upper + lower + digit) — the signature of encoded key material
    (base64/base62 tokens). Every legitimate long run in this report's
    domain is single-case — hex (sha/commit/UUID, lowercase) or
    snake_case prose (lowercase) — so the mixed-class requirement is
    what keeps ``sha256[:12]`` prefixes, full sha256 hex, commit ids and
    UUIDs PASSING while a renamed-key token is refused.
    """
    for match in _OPAQUE_TOKEN_RUN_RE.finditer(text):
        run = match.group(0)
        if (
            any(c.isdigit() for c in run)
            and any(c.isupper() for c in run)
            and any(c.islower() for c in run)
        ):
            return run
    return None


def _sha12(text: str) -> str:
    """The value's ``sha256[:12]`` prefix — the ONLY trace an error carries."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]

#: A mapping key that names a credential. Only the LAST component may be
#: the credential word, and it must be qualified — so ``token_count`` and
#: ``sort_key`` are not credential names.
_CREDENTIAL_TAILS = frozenset(
    {"key", "secret", "password", "passwd", "token", "credential", "credentials"}
)
_CREDENTIAL_QUALIFIERS = frozenset(
    {"api", "secret", "access", "auth", "encryption", "system", "private", "signing", "openai"}
)


def _looks_like_credential_name(key: str) -> bool:
    parts = [p for p in re.split(r"[_\-.]", str(key).lower()) if p]
    if not parts:
        return False
    tail = parts[-1]
    if tail not in _CREDENTIAL_TAILS:
        return False
    if len(parts) == 1:
        return True
    return parts[-2] in _CREDENTIAL_QUALIFIERS


def assert_secret_free(payload: Any) -> None:
    """Assert the payload is secret-free. Raises SecretInPayloadError.

    The check is BY CONSTRUCTION (D5.17), on BOTH halves:

    * BY NAME — a credential-named mapping may hold only a
      ``sha256[:12]`` prefix (or nothing);
    * BY SHAPE — EVERY string value in the payload (in dicts, lists,
      tuples, nested to any depth) is scanned against the known
      key-material shapes and the generic opaque-token rule, so a
      credential under a RENAMED key (``{"notes": …}``) is refused the
      same way a named one is.

    The error names the JSON PATH, the SHAPE CLASS and the value's
    ``sha256[:12]`` prefix — never the value.
    """
    _walk_secrets(payload, "$")


def _walk_secrets(node: Any, path: str) -> None:
    if isinstance(node, dict):
        for key, child in node.items():
            child_path = "%s.%s" % (path, key)
            if _looks_like_credential_name(key) and isinstance(child, str) and child:
                if not _SHA_PREFIX_RE.match(child):
                    raise SecretInPayloadError(
                        "%s names a credential and carries a value — only a "
                        "sha256[:12] prefix is permitted (rule: secret-free by "
                        "construction)" % child_path
                    )
            _walk_secrets(child, child_path)
        return
    if isinstance(node, (list, tuple)):
        for index, child in enumerate(node):
            _walk_secrets(child, "%s[%d]" % (path, index))
        return
    if isinstance(node, str):
        _assert_string_secret_free(node, path)


def _assert_string_secret_free(text: str, path: str) -> None:
    """The VALUE-SHAPE half of the secret-free rule: every string VALUE
    in the payload is scanned by shape, whatever its key is named.

    The error names the PATH, the SHAPE CLASS and ``sha256[:12]`` of the
    offending value — NEVER the value itself.
    """
    for rule, pattern in _SECRET_VALUE_PATTERNS:
        if pattern.search(text):
            raise SecretInPayloadError(
                "%s matches the %s rule (value sha256[:12]=%s) — the report "
                "carries names and sha256[:12] prefixes only"
                % (path, rule, _sha12(text))
            )
    run = _opaque_token_hit(text)
    if run is not None:
        raise SecretInPayloadError(
            "%s carries an opaque token (a %d-character mixed-case run, "
            "value sha256[:12]=%s) — the report carries names and "
            "sha256[:12] prefixes only" % (path, len(run), _sha12(text))
        )

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
