"""The env-write path — an allow-listed, audited operational env write.

Part 3b of the Empress_Love lane: the ONE place where an agent-facing
tool may change an operational environment key. The fence lives HERE, in
the write path — not in the prompt, not in the tool's gate alone.

THE ALLOW-LIST IS CLOSED. ``ALLOWLIST`` is
:data:`daemon.services.empress_love.ENV_ALLOWLIST` (the policy
constant — the single source for the policy text AND for this fence).
Every other key is refused with ``env-key-not-allowlisted``. The
Empress_Love arm variable itself is OUTSIDE the allow-list (council
C2): a flag that can arm itself is not a flag.

DEFENSE IN DEPTH. Even an allow-listed key is refused when its NAME
looks secret-shaped (``SECRET|TOKEN|KEY|PASSWORD|DSN|DATABASE_URL|
Empress_Love``). The allow-list is closed by construction, so this
never fires today — it exists so that a FUTURE widening of the
allow-list cannot silently open a credential.

THE CONTAINMENT FENCE (the 2026-10-12 live-install house rule). The
resolved env path MUST be inside the install root the caller handed
over. Both the env path and the root are ``.resolve()``-d BEFORE the
containment check — a symlinked install root would otherwise defeat
it — and the env file must resolve to exactly ``<root>/.env`` (a
symlinked ``.env`` resolves elsewhere ⇒ refused). A resolution that
escapes the root is REFUSED, never written.

MODE PRESERVATION (council C2-cond-2). The write is atomic, but NOT
``upgrade_journal._write_bytes_durably``: that helper opens its tmp
with the process umask and renames over the target with NO mode
preservation, which would loosen a 0600 ``.env`` to 0644 — and that
file carries live keys. Here the tmp is created ``O_EXCL`` at 0600,
explicitly ``chmod``-ed to 0600 (umask-independent), renamed, and the
target's mode is re-asserted at 0600 after the rename. The directory
is fsynced. On ANY failure BEFORE the rename the tmp is unlinked and
the target is byte-identical.

THE WHOLE FILE is rewritten: every other line is preserved
byte-for-byte (order included), the first line matching ``KEY=`` (or
``export KEY=``) is replaced, later duplicate lines of the same key
are dropped, and a missing key is appended.

THE AUDIT is durable: one log line plus a ``journal_history_append``
event in the daemon-side journal (the shell lane's journal carries no
``empress_love`` string, so the daemon-side journal is the audit
trail). The audit NEVER raises — a lost audit row must not undo or
fail a completed write.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from daemon.services import empress_love

logger = logging.getLogger(__name__)


#: The closed set of operational env keys the Empress may change. Sourced
#: from the policy constants (the single source for the policy text AND
#: this fence) — never a second, drifting copy.
ALLOWLIST: tuple[str, ...] = tuple(empress_love.ENV_ALLOWLIST)

#: Defense in depth: a key whose NAME looks secret-shaped is refused even
#: if it were allow-listed. Matched against the KEY NAME (never the
#: value). ``(?i)`` — case-insensitive, so ``empress_love`` is caught too.
SECRET_NAME_RE = re.compile(
    r"(?i)(SECRET|TOKEN|KEY|PASSWORD|DSN|DATABASE_URL|Empress_Love)"
)

# ── the outcome vocabulary (closed set) ─────────────────────────────────────
STATUS_OK = "ok"
STATUS_NOT_ALLOWLISTED = "env-key-not-allowlisted"
STATUS_SECRET_SHAPED = "env-key-secret-shaped"
STATUS_ROOT_UNRESOLVED = "env-root-unresolved"
STATUS_OUTSIDE_ROOT = "env-path-outside-install-root"
STATUS_VALUE_INVALID = "env-value-invalid"
STATUS_WRITE_FAILED = "env-write-failed"


@dataclass(frozen=True)
class EnvWriteOutcome:
    """The result of one env-write attempt — a VALUE, never a handle.

    ``status`` is one of the ``STATUS_*`` constants. On a refusal
    ``ok`` is False and ``env_path`` names the file that was NOT
    touched (the caller can prove it). ``before`` is the previous
    value (``None`` when the key was absent). ``restart_required`` is
    True only for a completed write — an operational env key is read
    from the process environment at use time, so it needs a restart to
    take effect.
    """

    ok: bool
    status: str
    key: str
    before: str | None
    after: str | None
    restart_required: bool
    env_path: str | None
    detail: str


def _validate_value(value: object) -> tuple[bool, str]:
    """Validate the value shape — ONE line, no NUL, no ``export`` trick.

    The value is written VERBATIM after ``=``; it is never quoted and
    never interpreted. A leading/trailing whitespace is refused (the
    ``.env`` parsers do not trim, so it would be a silent trap); an
    ``export `` prefix is refused (it would smuggle a second
    assignment past a naive reader).
    """
    if not isinstance(value, str) or not value:
        return False, "value must be a non-empty string"
    if "\n" in value or "\r" in value:
        return False, "value must be a single line (no newline)"
    if "\x00" in value:
        return False, "value must not contain NUL"
    if value != value.strip():
        return False, "value must not carry leading/trailing whitespace"
    if value.lower().startswith("export "):
        return False, "value must not start with 'export '"
    return True, value


def _key_line_pattern(key: str) -> re.Pattern[bytes]:
    """The byte pattern for a ``KEY=`` / ``export KEY=`` line."""
    return re.compile(
        rb"^(?:export[ \t]+)?" + re.escape(key.encode("utf-8")) + rb"="
    )


def _decode_value(body: bytes) -> str:
    """The value carried by one env line (after the first ``=``)."""
    match = re.match(rb"^(?:export[ \t]+)?[^=]*=", body)
    if match is None:
        return ""
    return body[match.end():].decode("utf-8", errors="replace")


def _line_ending(line: bytes) -> bytes:
    """The line ending carried by a raw line (b"" when there is none)."""
    if line.endswith(b"\r\n"):
        return b"\r\n"
    if line.endswith(b"\n"):
        return b"\n"
    if line.endswith(b"\r"):
        return b"\r"
    return b""


def _rewrite_env_bytes(
    original: bytes, key: str, value: str
) -> tuple[bytes, str | None]:
    """Rewrite the whole file: replace the key, keep every other line.

    Returns ``(new_bytes, before_value)``. The first matching line is
    replaced (keeping ITS line ending); later duplicates of the same
    key are DROPPED (a duplicated key is a parsing hazard); a missing
    key is appended on its own line.
    """
    pattern = _key_line_pattern(key)
    prefix = key.encode("utf-8") + b"="
    payload = value.encode("utf-8")
    lines = original.splitlines(keepends=True)
    out: list[bytes] = []
    before: str | None = None
    replaced = False
    for line in lines:
        body = line.rstrip(b"\r\n")
        if pattern.match(body):
            if not replaced:
                before = _decode_value(body)
                out.append(prefix + payload + _line_ending(line))
                replaced = True
            # A later duplicate of the same key is dropped (one key, one
            # line — the shape every .env reader expects).
            continue
        out.append(line)
    if not replaced:
        if out and not out[-1].endswith(b"\n"):
            # The last line had no terminator — terminate it before
            # appending, so the new key is its own line.
            out.append(b"\n")
        out.append(prefix + payload + b"\n")
    return b"".join(out), before


def _atomic_write_0600(target: Path, payload: bytes, tmp: Path) -> None:
    """Write ``payload`` to ``target`` atomically, at mode 0600.

    The tmp lives in the SAME directory (so ``os.replace`` is a
    same-filesystem rename) and is created ``O_EXCL`` at 0600 — the
    mode is then re-asserted explicitly (umask-independent) and the
    TARGET's mode is re-asserted after the rename. The directory is
    fsynced so the rename is durable.

    Raises on any failure — the caller unlinks the tmp and leaves the
    target byte-identical.
    """
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        offset = 0
        while offset < len(payload):
            offset += os.write(fd, payload[offset:])
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(str(tmp), 0o600)
    os.replace(str(tmp), str(target))
    os.chmod(str(target), 0o600)
    dir_fd = os.open(str(target.parent), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _journal_audit(
    install_root: Path,
    key: str,
    before: str | None,
    after: str,
    actor: str,
    instance_id: str,
    reason: str,
    target_env: str,
) -> None:
    """Append the durable audit event — NEVER raises.

    The shell lane's journal carries no ``empress_love`` string (the
    attestation note there is hardcoded), so the DAEMON-side journal is
    the audit trail for an env write.
    """
    detail = (
        f"key={key} before={before if before is not None else '<absent>'} "
        f"after={after} actor={actor} instance={instance_id} "
        f"reason={reason} target_env={target_env}"
    )
    try:
        from daemon.tools import upgrade_journal as uj

        uj.journal_history_append(install_root, "empress_love_env_write", detail)
    except Exception as exc:  # noqa: BLE001 — the audit never breaks the write
        logger.warning(
            "[EnvWrite] journal audit FAILED (%s) — the write itself stands; "
            "the daemon-side journal row is missing",
            type(exc).__name__,
        )


def write_env_key(
    key: str,
    value: str,
    *,
    actor: str,
    instance_id: str,
    reason: str,
    target_env: str,
    install_root: Path | str | None,
) -> EnvWriteOutcome:
    """Write ONE allow-listed operational env key — atomically, audited.

    The gate order is the fence: (1) the allow-list, (2) the
    secret-shaped name, (3) the install root, (4) the containment
    check, (5) the value shape, (6) the atomic write, (7) the audit.

    Never raises: every failure is a typed outcome.
    """

    def _refuse(
        status: str,
        detail: str,
        *,
        before: str | None = None,
        env_path: str | None = None,
    ) -> EnvWriteOutcome:
        return EnvWriteOutcome(
            ok=False,
            status=status,
            key=key,
            before=before,
            after=None,
            restart_required=False,
            env_path=env_path,
            detail=detail,
        )

    # (1) the allow-list — FIRST, before any filesystem work.
    if key not in ALLOWLIST:
        return _refuse(
            STATUS_NOT_ALLOWLISTED,
            f"key {key!r} is not allow-listed (allow-list: "
            f"{', '.join(ALLOWLIST)}); the fence lives in the write path, "
            "not in the prompt",
        )
    # (2) defense in depth — a secret-shaped NAME is never written.
    if SECRET_NAME_RE.search(key):
        return _refuse(
            STATUS_SECRET_SHAPED,
            f"key {key!r} has a secret-shaped name — refused by the "
            "defense-in-depth name filter",
        )
    # (3) the install root — mirror the restart tool's `install_dir is
    # None` refusal: without a resolved root there is no write target.
    if install_root is None:
        return _refuse(
            STATUS_ROOT_UNRESOLVED,
            "no install root resolved for this environment — refusing "
            "before any path math (the env file lives at <install_root>/.env)",
        )
    # (4) the containment fence — BOTH sides resolved BEFORE the check.
    try:
        root = Path(install_root).resolve()
        env_file = root / ".env"
        resolved = (Path(install_root) / ".env").resolve()
    except OSError as exc:
        return _refuse(
            STATUS_OUTSIDE_ROOT,
            f"the env path could not be resolved ({type(exc).__name__}) — "
            "refusing before any write",
        )
    if resolved != env_file or not resolved.is_relative_to(root):
        return _refuse(
            STATUS_OUTSIDE_ROOT,
            f"the resolved env path {resolved} is not <install_root>/.env "
            f"({env_file}) inside the install root {root} — refusing "
            "(a symlinked .env or a symlinked root must not defeat the "
            "containment check)",
            env_path=str(env_file),
        )
    # (5) the value shape.
    value_ok, value_detail = _validate_value(value)
    if not value_ok:
        return _refuse(STATUS_VALUE_INVALID, value_detail, env_path=str(env_file))
    # (6) the atomic write — the WHOLE file, every other line preserved.
    try:
        original = env_file.read_bytes() if env_file.exists() else b""
    except OSError as exc:
        return _refuse(
            STATUS_WRITE_FAILED,
            f"the env file could not be read ({type(exc).__name__}) — "
            "nothing was written",
            env_path=str(env_file),
        )
    payload, before = _rewrite_env_bytes(original, key, value)
    tmp = env_file.with_name(
        f".env.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
    )
    try:
        _atomic_write_0600(env_file, payload, tmp)
    except Exception as exc:  # noqa: BLE001 — every failure is typed
        try:
            os.unlink(str(tmp))
        except OSError:
            pass
        return _refuse(
            STATUS_WRITE_FAILED,
            f"the atomic write failed ({type(exc).__name__}) — the target "
            "file is byte-identical and no tmp file is left behind",
            before=before,
            env_path=str(env_file),
        )
    # (7) the audit — one log line + one durable journal event.
    logger.warning(
        "[EnvWrite] key=%s before=%s after=%s agent=%s instance=%s "
        "reason=%s target_env=%s",
        key,
        before if before is not None else "<absent>",
        value,
        actor,
        instance_id,
        reason,
        target_env,
    )
    _journal_audit(root, key, before, value, actor, instance_id, reason, target_env)
    return EnvWriteOutcome(
        ok=True,
        status=STATUS_OK,
        key=key,
        before=before,
        after=value,
        restart_required=True,
        env_path=str(env_file),
        detail="written",
    )


__all__ = [
    "ALLOWLIST",
    "EnvWriteOutcome",
    "SECRET_NAME_RE",
    "STATUS_NOT_ALLOWLISTED",
    "STATUS_OK",
    "STATUS_OUTSIDE_ROOT",
    "STATUS_ROOT_UNRESOLVED",
    "STATUS_SECRET_SHAPED",
    "STATUS_VALUE_INVALID",
    "STATUS_WRITE_FAILED",
    "write_env_key",
]
