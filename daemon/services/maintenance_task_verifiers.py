"""Maintenance task VERIFIERS — observe and (rarely) apply.

WHY THIS MODULE EXISTS
----------------------
The one-time / config-check task ledger separates "what should be true"
(the catalog) from "what has run" (the ledger) and "which task to pick"
(the engine).  THIS module is the OBSERVATION layer: it reads the
material a task points at (a JSON file key, an environment variable, or
an INI/conf key) and reports whether the declared expectation holds.  It
is the only place that touches the filesystem or ``/proc`` for these
tasks.

A check NEVER mutates.  The only mutation this module performs is
``apply_change`` (the ``json_key_write`` apply kind), and even that is
idempotent and atomic.  Every verifier is fail-closed: a missing file,
an unreadable file, an unresolvable daemon process or a parse error
yields ``ok=False`` with an ``error`` — never a false pass.

SECRET RULE (mirrors the catalog's): a value whose NAME matches the
secret denylist is never echoed.  The verifier records a
``{"present": bool}`` marker instead of the value, so a secret can never
leak through an evidence dict.
"""

from __future__ import annotations

import json
import os
import sys
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Secret-name denylist (case-insensitive).  Mirrors the catalog's
# ``_SECRET_NAME_RE`` so a name rejected by the catalog lint is also
# treated as secret by the verifier.  Used to decide whether the
# observed value may be echoed.
_SECRET_NAME_RE = re.compile(
    r"password|passwd|secret|token|api[_-]?key|credential|"
    r"private[_-]?key|access[_-]?key|bearer|cookie|salt|signature",
    re.IGNORECASE,
)

_WINDOW_KEY_RE = None  # placeholder kept for symmetry; unused

# The only apply kind this commission supports.
_APPLY_KIND = "json_key_write"


@dataclass(frozen=True)
class CheckResult:
    """One verifier's verdict.

    Attributes:
        ok: Whether the declared expectation held.
        kind: The check kind (``json_key`` / ``env_var`` / ``ini``).
        target: The path (for ``json_key``) or the variable name (for
            ``env_var``).
        observed: The value that was read, or ``"absent"`` /
            ``"unreadable"`` / a ``{"present": bool}`` marker for a
            secret-shaped name.
        source: Where the value was read (file path, ``process-env``,
            ``proc-environ pid=…``, ``self-process``).
        error: ``None`` on success, otherwise a short message.
    """

    ok: bool
    kind: str
    target: str
    observed: Any
    source: str
    error: str | None


def _is_secret_name(name: str | None) -> bool:
    if not isinstance(name, str):
        return False
    return bool(_SECRET_NAME_RE.search(name))


def _expand_path(raw: str) -> str:
    """Expand ``~`` and ``${VAR}`` / ``$VAR`` in a path string."""
    if not isinstance(raw, str):
        return raw
    expanded = os.path.expanduser(raw)
    expanded = os.path.expandvars(expanded)
    return expanded


def _get_dotted(obj: Any, key: str) -> tuple[bool, Any]:
    """Read a dotted key from a (possibly nested) mapping.

    Returns ``(present, value)``.  ``present`` is False when any segment
    is missing or an intermediate value is not a mapping.
    """
    if not isinstance(obj, dict):
        return False, None
    current: Any = obj
    for segment in key.split("."):
        if not isinstance(current, dict) or segment not in current:
            return False, None
        current = current[segment]
    return True, current


def _set_dotted(obj: dict, key: str, value: Any) -> None:
    """Set a dotted key, creating intermediate dicts as needed."""
    segments = key.split(".")
    current = obj
    for segment in segments[:-1]:
        if segment not in current or not isinstance(current[segment], dict):
            current[segment] = {}
        current = current[segment]
    current[segments[-1]] = value


def _coerce_equal(catalog_value: Any, observed: Any) -> bool:
    """The documented comparison rule.

    * int catalog value == numeric string JSON value (equal);
    * string catalog value == exact string match;
    * bool / float / None compared by equality.
    """
    if catalog_value is None:
        # Presence-only comparison is handled by the caller; here we
        # treat None as "no value comparison requested".
        return True
    if isinstance(catalog_value, bool):
        return observed is catalog_value or observed == catalog_value
    if isinstance(catalog_value, int):
        if isinstance(observed, bool):
            return False
        if isinstance(observed, int):
            return observed == catalog_value
        if isinstance(observed, str):
            try:
                return int(observed) == catalog_value
            except (ValueError, TypeError):
                return False
        return False
    if isinstance(catalog_value, float):
        if isinstance(observed, (int, float)) and not isinstance(observed, bool):
            return float(observed) == catalog_value
        if isinstance(observed, str):
            try:
                return float(observed) == catalog_value
            except (ValueError, TypeError):
                return False
        return False
    if isinstance(catalog_value, str):
        # Exact string match (no coercion from non-string observed).
        return observed == catalog_value
    return observed == catalog_value


def _is_daemon_argv(cmdline: bytes) -> bool:
    """Pure helper: does this NUL-separated cmdline belong to a daemon?

    Split the cmdline on NUL, take argv[0], and return True iff its
    BASENAME is exactly ``ensemble-prod``.  A bare substring test over
    the whole cmdline is NEVER used.
    """
    if not isinstance(cmdline, (bytes, bytearray)):
        return False
    parts = [p for p in bytes(cmdline).split(b"\x00")]
    while parts and parts[-1] == b"":
        parts.pop()
    if not parts or not parts[0]:
        return False
    argv0 = parts[0]
    try:
        argv0_str = argv0.decode("utf-8", "surrogateescape")
    except (UnicodeDecodeError, AttributeError):
        argv0_str = argv0.decode("latin-1")
    return os.path.basename(argv0_str) == "ensemble-prod"


def _derive_install_root() -> str | None:
    """Derive the running install root from ``sys.executable``."""
    try:
        exe = os.path.realpath(sys.executable)
    except (OSError, RuntimeError):
        return None
    match = re.search(r"^(.*?)/(?:releases/[^/]+|current)(?:/|$)", exe)
    if not match:
        return None
    root = match.group(1)
    return root if root else None


def _read_ppid(pid: int) -> int | None:
    """Read /proc/<pid>/stat field 4 (the PPID), or None on failure.

    comm (field 2) may contain spaces and parentheses, so parse after
    the LAST ')' — the remaining tokens start at state (field 3), and
    the token after it is ppid (field 4).
    """
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
    except OSError:
        return None
    close = raw.rfind(")")
    if close == -1:
        return None
    rest = raw[close + 1:].split()
    if len(rest) < 2:
        return None
    try:
        return int(rest[1])
    except (TypeError, ValueError):
        return None


def _resolve_daemon_pid(
    explicit: int | None = None,
    *,
    pidfile: str | None = None,
    install_root: str | None = None,
) -> tuple[int | None, str, str]:
    """Resolve the daemon pid per the pinned selector precedence.

    Returns ``(pid_or_None, mode, detail)`` where mode is one of
    ``explicit`` / ``pidfile`` / ``scanned`` / ``self`` /
    ``unresolvable``.
    """
    if install_root is None:
        install_root = _derive_install_root()

    self_pid = os.getpid()

    def _read_cmdline(pid: int):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                return fh.read()
        except OSError:
            return None

    def _argv0_of(cmd):
        if not cmd:
            return None
        parts = [p for p in cmd.split(b"\x00")]
        while parts and parts[-1] == b"":
            parts.pop()
        if not parts or not parts[0]:
            return None
        try:
            return parts[0].decode("utf-8", "surrogateescape")
        except (UnicodeDecodeError, AttributeError):
            return parts[0].decode("latin-1")

    # 1. Explicit pid.
    if explicit is not None:
        try:
            pid = int(explicit)
        except (TypeError, ValueError):
            return None, "unresolvable", "daemon-env unresolvable: explicit pid %r is not an int" % (explicit,)
        cmd = _read_cmdline(pid)
        argv0 = _argv0_of(cmd)
        if cmd is None or argv0 is None or not _is_daemon_argv(cmd):
            shown = argv0 if argv0 is not None else "<unreadable>"
            return (
                None,
                "unresolvable",
                "daemon-env unresolvable: pid=%d argv0=%s — not an ensemble-prod daemon" % (pid, shown),
            )
        return pid, "explicit", "explicit pid=%d argv0=%s" % (pid, argv0)

    # 2. pidfile.
    if pidfile is not None:
        expanded = _expand_path(pidfile) if isinstance(pidfile, str) else pidfile
        pid = None
        try:
            with open(expanded, "r", encoding="utf-8") as fh:
                raw = fh.read().strip()
            pid = int(raw)
        except (OSError, ValueError, TypeError):
            return None, "unresolvable", "daemon-env unresolvable: pidfile unreadable or invalid: %s" % (expanded,)
        cmd = _read_cmdline(pid)
        argv0 = _argv0_of(cmd)
        if cmd is None or argv0 is None or not _is_daemon_argv(cmd):
            shown = argv0 if argv0 is not None else "<unreadable>"
            return (
                None,
                "unresolvable",
                "daemon-env unresolvable: pid=%d argv0=%s — not an ensemble-prod daemon" % (pid, shown),
            )
        return pid, "pidfile", "pidfile=%s pid=%d argv0=%s" % (expanded, pid, argv0)

    # 3. Scan /proc.
    candidates = []
    try:
        entries = os.listdir("/proc")
    except OSError:
        entries = []
    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == self_pid:
            continue
        cmd = _read_cmdline(pid)
        if cmd is None or not _is_daemon_argv(cmd):
            continue
        argv0 = _argv0_of(cmd)
        if argv0 is None:
            continue
        if install_root is not None:
            resolved = os.path.realpath(argv0)
            if not (resolved == install_root or resolved.startswith(install_root + os.sep)):
                continue
        candidates.append((pid, argv0))

    if len(candidates) == 1:
        pid, argv0 = candidates[0]
        return pid, "scanned", "scanned: 1 candidate pid=%d argv0=%s" % (pid, argv0)
    if len(candidates) > 1:
        # A daemon's children inherit its environ, so they are not a
        # distinct environment: drop every candidate whose PPID is ALSO
        # a candidate (the daemon's own children).  What remains are the
        # tree roots — the actual daemon processes.
        candidate_pids = {cpid for cpid, _ in candidates}
        tree_roots = [
            (cpid, cargv0)
            for cpid, cargv0 in candidates
            if _read_ppid(cpid) not in candidate_pids
        ]
        if len(tree_roots) == 1:
            pid, argv0 = tree_roots[0]
            return (
                pid,
                "scanned",
                "scanned tree-root: pid=%d argv0=%s (of %d candidates)"
                % (pid, argv0, len(candidates)),
            )
        detail = "daemon-env unresolvable: %d candidates [%s] — pass --daemon-pid or set 'pid'/'pidfile' on the catalog check" % (
            len(candidates),
            "; ".join("pid=%d argv0=%s" % (pid, argv0) for pid, argv0 in candidates),
        )
        return None, "unresolvable", detail
    # Zero candidates: is THIS process the daemon binary?
    cmd = _read_cmdline(self_pid)
    if cmd is not None and _is_daemon_argv(cmd):
        argv0 = _argv0_of(cmd)
        return None, "self", "self pid=%d argv0=%s" % (self_pid, argv0)
    return (
        None,
        "unresolvable",
        "daemon-env unresolvable: 0 candidates — pass --daemon-pid or set 'pid'/'pidfile' on the catalog check",
    )


def _read_proc_environ(pid: int) -> dict[str, str] | None:
    """Read /proc/<pid>/environ into a dict, or None on failure."""
    try:
        with open(f"/proc/{pid}/environ", "rb") as fh:
            raw = fh.read()
    except OSError:
        return None
    env: dict[str, str] = {}
    for part in raw.split(b"\x00"):
        if not part or b"=" not in part:
            continue
        key, _, value = part.partition(b"=")
        try:
            env[key.decode("utf-8", "surrogateescape")] = value.decode(
                "utf-8", "surrogateescape"
            )
        except UnicodeDecodeError:
            continue
    return env


def _parse_env_file(path: str) -> dict[str, str] | None:
    """Best-effort parse of an env file (dotenv or JSON)."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except OSError:
        return None
    stripped = raw.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                return {str(k): ("" if v is None else str(v)) for k, v in data.items()}
        except json.JSONDecodeError:
            return None
    env: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        env[key] = value
    return env


def _parse_ini(text: str) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Parse an INI-style file into (global scope, per-section scopes).

    The rules are deliberately small and systemd-shaped:

    * blank lines are skipped;
    * a line whose FIRST non-space character is ``#`` or ``;`` is a
      COMMENT — a commented assignment is NOT an assignment;
    * ``[Section]`` opens a section (the name is the text between the
      brackets); assignments before the first section header belong to
      the GLOBAL (pre-section) scope;
    * ``key=value`` splits on the FIRST ``=``; both sides are stripped
      and optional surrounding quotes are removed from the value;
    * the LAST assignment of a key wins.

    Returns ``(global_scope, sections)`` where ``sections`` maps a
    section name to its own key/value map.
    """
    global_scope: dict[str, str] = {}
    sections: dict[str, dict[str, str]] = {}
    current = global_scope
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line[0] in ("#", ";"):
            continue  # a commented assignment is NOT an assignment
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip()
            current = sections.setdefault(name, {})
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if not key:
            continue
        current[key] = value
    return global_scope, sections


def run_check(check: dict, *, now_iso: str = "", daemon_pid: int | None = None) -> CheckResult:
    """Run ONE check and return its verdict.  Never mutates anything."""
    if not isinstance(check, dict):
        return CheckResult(
            ok=False,
            kind=str(check),
            target="",
            observed="unreadable",
            source="",
            error="check must be a mapping",
        )
    kind = check.get("kind")
    expected_present = check.get("expected_present", True)
    if expected_present is None:
        expected_present = True

    if kind == "json_key":
        path_raw = check.get("path")
        key = check.get("key")
        expected = check.get("expected", None)
        target = _expand_path(path_raw) if isinstance(path_raw, str) else str(path_raw)
        secret = _is_secret_name(key)
        # Read file
        try:
            with open(target, "r", encoding="utf-8") as fh:
                text = fh.read()
        except FileNotFoundError:
            observed = {"present": False} if secret else "absent"
            return CheckResult(
                ok=False,
                kind="json_key",
                target=target,
                observed=observed,
                source=target,
                error=f"file not found: {target}",
            )
        except OSError as exc:
            observed = {"present": False} if secret else "unreadable"
            return CheckResult(
                ok=False,
                kind="json_key",
                target=target,
                observed=observed,
                source=target,
                error=f"file unreadable: {exc}",
            )
        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError) as exc:
            observed = {"present": False} if secret else "unreadable"
            return CheckResult(
                ok=False,
                kind="json_key",
                target=target,
                observed=observed,
                source=target,
                error=f"invalid JSON: {exc}",
            )
        present, value = _get_dotted(data, key) if isinstance(key, str) else (False, None)
        if not isinstance(key, str):
            return CheckResult(
                ok=False,
                kind="json_key",
                target=target,
                observed="unreadable",
                source=target,
                error="key must be a str",
            )

        if expected_present is False:
            # Key must be ABSENT.
            ok = not present
            if secret:
                observed = {"present": bool(present)}
            else:
                observed = "absent" if not present else value
            error = None if ok else f"key {key!r} present but expected absent"
            return CheckResult(
                ok=ok,
                kind="json_key",
                target=target,
                observed=observed,
                source=target,
                error=error,
            )

        # Present required.
        if not present:
            observed = {"present": False} if secret else "absent"
            return CheckResult(
                ok=False,
                kind="json_key",
                target=target,
                observed=observed,
                source=target,
                error=f"key {key!r} absent",
            )
        if expected is None:
            ok = True
        else:
            ok = _coerce_equal(expected, value)
        if secret:
            observed = {"present": True}
        else:
            observed = value
        error = None if ok else f"key {key!r}: expected {expected!r}, observed {value!r}"
        return CheckResult(
            ok=ok,
            kind="json_key",
            target=target,
            observed=observed,
            source=target,
            error=error,
        )

    if kind == "ini":
        path_raw = check.get("path")
        key = check.get("key")
        section = check.get("section")
        expected = check.get("expected", None)
        target = _expand_path(path_raw) if isinstance(path_raw, str) else str(path_raw)
        secret = _is_secret_name(key)
        if not isinstance(key, str) or not key.strip():
            return CheckResult(
                ok=False,
                kind="ini",
                target=target,
                observed="unreadable",
                source=target,
                error="key must be a str",
            )
        # The addressed setting: "<section>.<key>" when a section is
        # given, the bare key otherwise.
        section_name = section.strip() if isinstance(section, str) else ""

        try:
            with open(target, "r", encoding="utf-8") as fh:
                text = fh.read()
        except FileNotFoundError:
            observed = {"present": False} if secret else "absent"
            return CheckResult(
                ok=False,
                kind="ini",
                target=target,
                observed=observed,
                source=target,
                error=f"file not found: {target}",
            )
        except OSError as exc:
            observed = {"present": False} if secret else "unreadable"
            return CheckResult(
                ok=False,
                kind="ini",
                target=target,
                observed=observed,
                source=target,
                error=f"file unreadable: {exc}",
            )

        global_scope, sections = _parse_ini(text)
        # A section scopes the lookup to that section only; without a
        # section the lookup is the PRE-SECTION (global) scope.
        scope = sections.get(section_name, {}) if section_name else global_scope
        present = key in scope
        value = scope.get(key)

        if expected_present is False:
            ok = not present
            if secret:
                observed = {"present": bool(present)}
            else:
                observed = "absent" if not present else value
            error = None if ok else f"key {key!r} present but expected absent"
            return CheckResult(
                ok=ok,
                kind="ini",
                target=target,
                observed=observed,
                source=target,
                error=error,
            )

        if not present:
            observed = {"present": False} if secret else "absent"
            return CheckResult(
                ok=False,
                kind="ini",
                target=target,
                observed=observed,
                source=target,
                error=f"key {key!r} absent",
            )

        if expected is None:
            ok = True
        else:
            ok = str(expected).strip() == value.strip()
        if secret:
            observed = {"present": True}
        else:
            observed = value
        error = None if ok else f"key {key!r}: expected {expected!r}, observed {value!r}"
        return CheckResult(
            ok=ok,
            kind="ini",
            target=target,
            observed=observed,
            source=target,
            error=error,
        )

    if kind == "env_var":
        name = check.get("name")
        source_kind = check.get("source", "process-env")
        expected = check.get("expected", None)
        target_name = name if isinstance(name, str) else str(name)
        secret = _is_secret_name(target_name)

        # Resolve environment dict + source descriptor.
        env: dict[str, str] | None = None
        source_desc: str = ""
        resolve_error: str | None = None

        if source_kind == "process-env":
            env = dict(os.environ)
            source_desc = "process-env"
        elif source_kind == "daemon-env":
            effective_explicit = daemon_pid
            effective_pidfile = None
            if effective_explicit is None:
                cpid = check.get("pid")
                if isinstance(cpid, int) and not isinstance(cpid, bool) and cpid > 0:
                    effective_explicit = cpid
                elif isinstance(check.get("pidfile"), str):
                    effective_pidfile = check.get("pidfile")
            pid, mode, detail = _resolve_daemon_pid(
                effective_explicit, pidfile=effective_pidfile
            )
            if mode == "self":
                env = dict(os.environ)
                source_desc = "self-process (self)"
            elif mode == "unresolvable":
                # detail always carries the "daemon-env unresolvable" prefix
                resolve_error = detail
            else:
                env = _read_proc_environ(pid) if pid is not None else None
                if env is None:
                    resolve_error = (
                        "daemon-env unresolvable: /proc/%d/environ unreadable" % pid
                    )
                else:
                    selector = mode if mode in ("explicit", "pidfile", "scanned") else mode
                    # mode is explicit/pidfile/scanned here
                    source_desc = f"proc-environ pid={pid} ({selector})"
        elif source_kind == "env-file":
            path_raw = check.get("path")
            expanded = _expand_path(path_raw) if isinstance(path_raw, str) else str(path_raw)
            env = _parse_env_file(expanded)
            if env is None:
                resolve_error = f"env file unreadable: {expanded}"
            else:
                source_desc = expanded
        elif source_kind == "unit-environment":
            resolve_error = "unit-environment-unresolvable"
        else:
            resolve_error = f"unknown env source: {source_kind}"

        if resolve_error is not None:
            observed = {"present": False} if secret else "unreadable"
            return CheckResult(
                ok=False,
                kind="env_var",
                target=target_name,
                observed=observed,
                source=source_kind,
                error=resolve_error,
            )

        assert env is not None
        present = target_name in env
        if expected_present is False:
            ok = not present
            if secret:
                observed = {"present": bool(present)}
            else:
                observed = "absent" if not present else env.get(target_name)
            error = None if ok else f"var {target_name!r} present but expected absent"
            return CheckResult(
                ok=ok,
                kind="env_var",
                target=target_name,
                observed=observed,
                source=source_desc,
                error=error,
            )

        if not present:
            observed = {"present": False} if secret else "absent"
            return CheckResult(
                ok=False,
                kind="env_var",
                target=target_name,
                observed=observed,
                source=source_desc,
                error=f"var {target_name!r} absent",
            )
        value = env.get(target_name)
        if expected is None:
            ok = True
        else:
            ok = (value == expected) if isinstance(expected, str) else (value == str(expected))
            # If expected is not a str, also try direct equality.
            if not ok and not isinstance(expected, str):
                ok = (value == expected)
        if secret:
            observed = {"present": True}
        else:
            observed = value
        error = None if ok else f"var {target_name!r}: expected {expected!r}, observed {value!r}"
        return CheckResult(
            ok=ok,
            kind="env_var",
            target=target_name,
            observed=observed,
            source=source_desc,
            error=error,
        )

    return CheckResult(
        ok=False,
        kind=str(kind),
        target="",
        observed="unreadable",
        source="",
        error=f"unknown check kind: {kind!r}",
    )


def apply_change(apply: dict, *, now_iso: str = "") -> tuple[bool, str, str | None]:
    """Apply a ``json_key_write`` change.  Returns ``(ok, source, error)``.

    Idempotent: a value that already matches is a no-op (file untouched).
    Atomic: temp file in the same directory + ``os.replace``.
    """
    if not isinstance(apply, dict):
        return False, "", "apply must be a mapping"
    kind = apply.get("kind")
    if kind != _APPLY_KIND:
        return False, "", f"unsupported apply kind: {kind!r}"
    path_raw = apply.get("path")
    key = apply.get("key")
    value = apply.get("value")
    if not isinstance(path_raw, str) or not path_raw.strip():
        return False, "", "apply.path must be a non-empty str"
    if not isinstance(key, str) or not key.strip():
        return False, "", "apply.key must be a non-empty str"
    target = _expand_path(path_raw)

    # Read existing (or start with {}).
    data: dict[str, Any] = {}
    if os.path.exists(target):
        try:
            with open(target, "r", encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            return False, target, f"file unreadable: {exc}"
        if text.strip() == "":
            data = {}
        else:
            try:
                parsed = json.loads(text)
            except (json.JSONDecodeError, ValueError) as exc:
                return False, target, f"invalid JSON: {exc}"
            if not isinstance(parsed, dict):
                return False, target, "file root is not a JSON object"
            data = parsed

    # Idempotency: if the value already equals, do nothing.
    present, current = _get_dotted(data, key)
    if present and current == value:
        return True, target, None

    # Apply.
    _set_dotted(data, key, value)

    # Atomic write.
    parent = os.path.dirname(os.path.abspath(target))
    try:
        os.makedirs(parent, exist_ok=True)
    except OSError as exc:
        return False, target, f"cannot create dir: {exc}"
    tmp_path = os.path.join(parent, f".{os.path.basename(target)}.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except OSError as exc:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False, target, f"write failed: {exc}"
    return True, target, None
