"""``spawn`` — the tool-facing ADMISSION + ARMING path (the portable core).

Contract: the 2026-12-08 tool-level fix, D1/D2/D3/D6 + addendum 2
(the portability seam).

**This module is the ONLY thing the tool lanes import** (besides the
envelope producer).  It contains no ``systemd``, no ``/proc``, no
process-group and no signal logic — it resolves the platform's
enforcer through the seam and hands the tool an
:class:`ArmedExecution`.

**The order of the gates (fail-closed, D5 + addendum 2 P2).**

1. **The tripwire** — a command whose leading token is ``systemd-run``
   is REFUSED (``unit-spawn-refused``): it would mint its own scope and
   leave the capped cgroup.  This is a tripwire, not a boundary.
2. **The admission** — the per-execution ceiling (D2) and the fleet /
   lane reservation (D3).  A budget refusal happens BEFORE the spawn:
   the command is never started.
3. **The containment** — the platform's enforcer, resolved through the
   seam's registry.  When no enforcer can be armed, the execution is
   REFUSED with the typed envelope naming the missing capability
   (platform + enforcer) — never silently downgraded.

Nothing here can degrade to "no limit": every refusal is typed and
every fallback is STATED.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shlex
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from .platform import (
    MODE_AUTO,
    MODE_REQUIRE,
    MODE_TRACKED,
    resolve_enforcer,
)
from .platform import containment_label
from .platform.base import (
    ArmedExecution,
    Capability,
    MemoryEnforcer,
    MemoryRequest,
)
from .errors import CONTAINMENT_NONE, CONTAINMENT_UNAVAILABLE
from .reasons import (
    OWNERSHIP_ENV_VAR_BY_LANE,
    REASON_BUDGET_EXHAUSTED,
    REASON_CONTAINMENT_UNAVAILABLE,
    REASON_DAEMON_DRAINING,
    REASON_ROOT_FS_SCAN_REFUSED,
    REASON_UNIT_SPAWN_REFUSED,
)

logger = logging.getLogger(__name__)

# ── The DRAIN GATE (2026-12-27) ─────────────────────────────────────────────

#: The envelope's containment label the drain gate acts on.  The
#: platform seam owns the map (``daemon/services/ram_guard/platform/
#: __init__.py``): ``service`` = the transient unit (a SIBLING unit — it
#: survives the daemon's death), ``tracked`` = the sampling lane (the
#: payload is a DIRECT CHILD of the daemon, inside the daemon's cgroup).
#: ``containment_label()`` maps EVERY unknown enforcer name to
#: ``tracked`` — so the gate fails closed on anything it cannot prove is
#: contained elsewhere.
CONTAINMENT_TRACKED = "tracked"

#: The ACTIONABLE alternative the drain refusal carries — what the agent
#: should do instead of the refused command.
DRAIN_REFUSAL_HINT = (
    "The daemon is DRAINING (shutting down): an un-contained execution "
    "would be a DIRECT CHILD of the daemon and could be SIGKILLed "
    "mid-verb by the launcher's cgroup kill, leaving partial state. "
    "Wait for the daemon to come back and re-run the command; a "
    "contained execution (the transient-unit lane) is unaffected."
)


def _drain_armed() -> bool:
    """Is the daemon DRAINING?  (the facade's process-global latch).

    The import is LAZY on purpose: the facade is the package's parent
    module, and a module-level ``from . import ...`` here would couple
    the core's import graph to the facade's initialisation order.
    """
    from . import is_spawn_draining

    return bool(is_spawn_draining())


#: The wrappers that may precede the real command token.  The tripwire
#: looks past them.
TRIPWIRE_TRANSPARENT_TOKENS = frozenset(
    {
        "sudo",
        "nohup",
        "time",
        "nice",
        "exec",
        "env",
        "command",
        "stdbuf",
        "timeout",
        "xargs",
        # ── fix cluster G — the KNOWN EXEC WRAPPERS (the narrowing) ──
        # The tripwire used to treat EVERY unrecognised leading token as a
        # wrapper (an OPEN set).  That is a FALSE-REFUSE generator: an
        # unknown binary followed by a literal `systemd-run` token is a
        # DATA usage (`mysterybin systemd-run`), not an exec.  The set is
        # now CLOSED: the exec wrappers we KNOW are listed here, and an
        # unknown token STOPS the scan.  The residual (a wrapper nobody
        # knows) is an ACCIDENT-GUARD residual, not a boundary — the fence
        # is.
        "setsid",
        "ionice",
        "chrt",
        "taskset",
        "unshare",
        "runuser",
        "busybox",
        "flock",
    }
)

#: The wrappers whose next argument is a BARE NUMBER (a scheduling
#: priority: ``chrt 5 systemd-run true``, ``nice 5 systemd-run true``).
#: Without this the number would be taken for the payload and the scan
#: would stop on it.
WRAPPER_NUMERIC_ARGUMENT_TOKENS = frozenset({"chrt", "nice"})

#: The wrapper flags that TAKE A VALUE.  The value is consumed and NOTHING
#: more — the payload token is never swallowed (fix cluster B, M1).
WRAPPER_VALUE_FLAGS = {
    "sudo": frozenset({"-u", "--user", "-g", "--group"}),
    "env": frozenset({"-u", "--unset", "-C", "--chdir"}),
    "nice": frozenset({"-n", "--adjustment", "-p", "--pid", "-g", "--pgid"}),
    "nohup": frozenset(),
    "stdbuf": frozenset({"-o", "--output", "-e", "--error", "-i", "--input"}),
    "exec": frozenset(),
    "time": frozenset({"-f", "--format", "-o", "--output"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "command": frozenset(),  # `command -p` takes NO value (rows 12-15)
    "setsid": frozenset(),
    "ionice": frozenset({"-c", "--class"}),
    "chrt": frozenset(),
    "taskset": frozenset({"-c", "--cpu-list", "-p", "--pid-list"}),
    "unshare": frozenset(),
    "runuser": frozenset({"-u", "--user", "-g", "--group"}),
    "busybox": frozenset(),
    "flock": frozenset({"-w", "--wait"}),
    "xargs": frozenset(
        {
            "-n",
            "--max-args",
            "-I",
            "--replace",
            "-d",
            "--delimiter",
            "-P",
            "--max-procs",
            "-a",
            "--arg-file",
            "-E",  # the eof STR — `xargs -E END cmd` (rows 12-15)
            "--eof",
        }
    ),
}

#: The wrapper flags that take NO value.  A flag in NEITHER set is
#: UNKNOWN: its value-takingness cannot be established, so the payload's
#: position cannot be trusted — the scan then treats the token after it as
#: a CANDIDATE position as well (fail toward refusal) instead of blindly
#: skipping it.
WRAPPER_NON_VALUE_FLAGS = {
    "sudo": frozenset({"-n", "-H", "-E", "-S", "-b", "-k", "-s", "-l", "-v", "-i"}),
    "env": frozenset({"-i", "--ignore-environment", "-0", "-"}),
    # `command -p` = "use a default PATH" — a FLAG, not a value pair.
    "command": frozenset({"-p", "--default-path", "-v", "-V"}),
    "nice": frozenset(),
    "nohup": frozenset(),
    "stdbuf": frozenset(),
    "exec": frozenset(),
    "time": frozenset({"-v", "--verbose", "-p", "--portability"}),
    "timeout": frozenset(
        {"-v", "--verbose", "--preserve-status", "--foreground", "-z"}
    ),
    "command": frozenset({"-v", "--verbose"}),
    "xargs": frozenset({"-0", "-x", "-t", "-r", "-L", "-p", "-s", "-e"}),
    "setsid": frozenset({"-f", "--fork", "-w", "--wait"}),
    "ionice": frozenset({"-n", "--noautotask"}),
    "chrt": frozenset(),
    "taskset": frozenset(),
    "unshare": frozenset(
        {
            "--fork",
            "--pid",
            "--mount",
            "--user",
            "--net",
            "--uts",
            "--ipc",
            "--cgroup",
            "--map-root-user",
        }
    ),
    "runuser": frozenset({"--"}),
    "busybox": frozenset(),
    "flock": frozenset({"-n", "-x", "-s", "--shared", "--exclusive"}),
}

#: The commands whose ARGUMENTS ARE DATA — they do not execute the next
#: token.  Everything ELSE that is unrecognised is treated as a WRAPPER
#: (fix cluster F1, row 16: the closed allowlist let `setsid`,
#: `ionice`, `chrt`, `taskset`, `unshare`, `runuser`, `su`, `busybox`,
#: `flock`, `script`, `watch`, `parallel` … all bypass the tripwire).
TRIPWIRE_DATA_COMMANDS = frozenset(
    {
        "echo",
        "printf",
        "grep",
        "rg",
        "ag",
        "ack",
        "cat",
        "tac",
        "less",
        "more",
        "ls",
        "ll",
        "find",
        "head",
        "tail",
        "wc",
        "sort",
        "uniq",
        "cut",
        "tr",
        "sed",
        "awk",
        "gawk",
        "test",
        "[",
        "[[",
        "true",
        "false",
        "basename",
        "dirname",
        "readlink",
        "stat",
        "file",
        "diff",
        "which",
        "type",
        "export",
        "local",
        "readonly",
        "unset",
        "shift",
        "cd",
        "pwd",
        "pushd",
        "popd",
    }
)

#: The shell KEYWORDS — the class the tripwire deliberately does NOT chase
#: (fix cluster F1): a keyword can open a nested command context the
#: scan does not model.  They are made VISIBLE instead (the coverage
#: flags), never silently unscanned.
TRIPWIRE_SHELL_KEYWORDS = frozenset(
    {
        "if",
        "then",
        "elif",
        "else",
        "fi",
        "for",
        "while",
        "until",
        "do",
        "done",
        "case",
        "esac",
        "{",
        "}",
        "!",
        "[[",
        "]]",
        "((",
        "))",
        "function",
        "select",
        "in",
    }
)

#: The recursion depth cap for ``-c`` scripts and command substitutions.
TRIPWIRE_MAX_DEPTH = 2

#: A ``timeout`` duration — a bare number, or one with a unit suffix
#: (rows 12-15: ``timeout 5s cmd`` — a digit-only test missed it).
_DURATION_RE = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")

#: The interpreters whose ``-c`` payload is ONE level of nesting deep.
#: ``sh -c "systemd-run ..."`` mints a unit exactly like ``sh -c`` does
#: anything else, so the payload's COMMAND POSITION is inspected too.
TRIPWIRE_INTERPRETER_TOKENS = frozenset(
    {
        "sh",
        "bash",
        "zsh",
        "dash",
        "ksh",
        "python",
        "python3",
        "perl",
        "ruby",
        "node",
    }
)

#: The tripwire's target — a command that mints its OWN scope would
#: leave the capped cgroup.
TRIPWIRE_TOKEN = "systemd-run"


def _shell_tokens(command: str) -> List[str]:
    """A shell command string → its TOKENS, quote-aware.

    **Fix cluster F1 (rows 1-2).**  The old shape split on whitespace and
    the shell separators, so ``bash -c 'cd /tmp; systemd-run ...'`` lost
    its script at the first word (``'cd``) and the quoted payload was
    NEVER scanned — while the LIST form of the same command was refused.
    ``shlex`` keeps a quoted argument as ONE token, so both forms now
    behave identically.  An unparseable string falls back to the
    whitespace split (never a silent pass).
    """
    try:
        return shlex.split(command)
    except ValueError:
        import re

        return [token for token in re.split(r"[\s;&|()]+", command) if token]


def command_tokens(command: Any) -> List[str]:
    """The command's TOKENS — BOTH shapes, one tokeniser.

    **Fix cycle B (C3).**  A shell STRING is split on the shell
    separators; a LIST/TUPLE is an ARGV already — its elements are the
    tokens and are NOT split further (an element may legitimately
    contain a space or a ``;``).
    """
    if isinstance(command, (list, tuple)):
        return [str(item) for item in command]
    return _shell_tokens(str(command))


def _tripwire_basename(token: str) -> str:
    """The token's basename, with the surrounding quotes stripped."""
    return str(token).strip("\"'").rsplit("/", 1)[-1]


def shell_segments(command: str) -> List[str]:
    """Split a shell command into SEGMENTS on the shell separators.

    The separators are ``;``, ``&&``, ``||``, ``|``, ``&`` and newlines.
    A separator inside QUOTES is not a separator (and an escaped one is
    not either) — ``echo "a; b"`` is ONE segment.

    **Why segments (fix cluster E, N1).**  A shell string is ONE argv
    element (``["/bin/sh", "-c", <string>]``) and the SHELL parses the
    separators at run time — so ``echo hi; systemd-run --unit=escape true``
    really does mint its own uncapped sibling unit.  The tripwire must
    therefore examine EVERY segment, not only the first.
    """
    segments: List[str] = []
    current: List[str] = []
    quote: Optional[str] = None
    index = 0
    length = len(command)
    while index < length:
        char = command[index]
        if quote is not None:
            current.append(char)
            if char == "\\" and quote == '"' and index + 1 < length:
                current.append(command[index + 1])
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if char in ("'", '"'):
            quote = char
            current.append(char)
            index += 1
            continue
        if char == "\\" and index + 1 < length:
            current.append(char)
            current.append(command[index + 1])
            index += 2
            continue
        if char in (";", "\n"):
            segments.append("".join(current))
            current = []
            index += 1
            continue
        if char == "|":
            segments.append("".join(current))
            current = []
            index += 2 if command.startswith("||", index) else 1
            continue
        if char == "&":
            segments.append("".join(current))
            current = []
            index += 2 if command.startswith("&&", index) else 1
            continue
        current.append(char)
        index += 1
    segments.append("".join(current))
    return [segment for segment in (part.strip() for part in segments) if segment]


def _substitution_scripts(text: str) -> List[str]:
    """The ``$( … )`` and `` ` … ` `` payloads of a segment.

    Fix cluster F1 (rows 9-11): a payload hidden in a command
    substitution or a backtick is EXECUTED by the shell, so the scan
    must recurse into them.
    """
    found: List[str] = []
    index = 0
    while True:
        start = text.find("$(", index)
        if start < 0:
            break
        depth = 0
        cursor = start + 1
        while cursor < len(text):
            if text[cursor] == "(":
                depth += 1
            elif text[cursor] == ")":
                depth -= 1
                if depth == 0:
                    found.append(text[start + 2 : cursor])
                    break
            cursor += 1
        index = cursor + 1 if cursor > start else start + 2
    for match in re.finditer(r"`([^`]*)`", text):
        found.append(match.group(1))
    return found


def _is_env_assignment(token: str) -> bool:
    return (
        "=" in token
        and not token.startswith("=")
        and "/" not in token
        and not token.startswith("-")
    )


def _skip_wrapper_args_with_positions(tokens: List[str], index: int, base: str) -> tuple:
    """``(next_index, extra_positions)`` — the wrapper's own arguments.

    Returns the POSITIONS (not the tokens) of the tokens that may be a
    hidden command position, so a caller that needs to know what FOLLOWS
    a candidate (the root-scan detector needs the candidate's own argv)
    can look it up.  :func:`_skip_wrapper_args` is the token-returning
    wrapper over this.

    **M1 (fix cluster B).**  A KNOWN value-taking flag consumes its value
    and nothing more (``sudo -u``/``-g``, ``nice -n``, ``timeout
    -s``/``-k``, ``env -u``, ``stdbuf -o``/``-e``, ``xargs
    -n``/``-I``/``-d``/``-P``); ``timeout`` also consumes its positional
    duration.  The PAYLOAD token is never consumed — that bug let
    ``sudo -n systemd-run ...`` through.

    **Fix cluster E (N1).**  A flag in NEITHER grammar is UNKNOWN: its
    value-takingness cannot be established, so the payload's position
    cannot be trusted.  The token after it is consumed (it may be the
    flag's value) **and it is also returned as a CANDIDATE command
    position** — the payload must not be able to hide behind an
    unrecognised flag.
    """
    extra: List[int] = []
    value_flags = WRAPPER_VALUE_FLAGS.get(base, frozenset())
    non_value_flags = WRAPPER_NON_VALUE_FLAGS.get(base, frozenset())
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("-") and token != "-":
            flag = token
            index += 1
            if flag in value_flags:
                if index < len(tokens) and not tokens[index].startswith("-"):
                    index += 1
                continue
            if flag in non_value_flags:
                continue
            # UNKNOWN flag — the token after it may be its value, so it is
            # consumed, and it is ALSO a candidate position.
            if index < len(tokens):
                extra.append(index)
                index += 1
            continue
        if base == "timeout" and _DURATION_RE.match(token):
            index += 1
            continue
        if base in WRAPPER_NUMERIC_ARGUMENT_TOKENS and token.isdigit():
            # `chrt 5 systemd-run true` — the bare number is the PRIORITY,
            # not the payload (fix cluster G).
            index += 1
            continue
        # `env -` — the bare `-` is an OPERAND ("ignore the environment"),
        # not a flag and not the payload (rows 12-15).
        if token == "-" and base in ("env", "nice"):
            index += 1
            continue
        break
    return index, extra


def _skip_wrapper_args(
    tokens: List[str], index: int, base: str
) -> tuple:
    """``(next_index, extra_candidates)`` — never its payload.

    The token-returning view of
    :func:`_skip_wrapper_args_with_positions` (same decisions, same
    order): the token after an UNKNOWN flag is consumed AND returned as
    a CANDIDATE command position.
    """
    next_index, positions = _skip_wrapper_args_with_positions(tokens, index, base)
    return next_index, [tokens[position] for position in positions]


def _interpreter_script(tokens: List[str], index: int) -> Optional[str]:
    """The script of ``<interpreter> <flags> <script>``.

    COMBINED short flags are recognised: ``bash -lc "..."``, ``sh -ec
    "..."`` — a ``c`` anywhere in the cluster means "the next token is a
    command string".
    """
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("-") and token != "-":
            if token in ("-c", "--command"):
                if index + 1 < len(tokens):
                    return tokens[index + 1]
                return None
            if not token.startswith("--") and "c" in token[1:]:
                if index + 1 < len(tokens):
                    return tokens[index + 1]
                return None
            index += 1
            continue
        return None
    return None


def command_segments(command: Any) -> List[List[str]]:
    """The command's SEGMENTS — each a token list.

    A shell STRING is split on the shell separators (``shell_segments``);
    a LIST/TUPLE is ONE segment (its elements are an argv and are not
    split further — an element may legitimately contain a space or a
    ``;``).
    """
    if isinstance(command, (list, tuple)):
        return [[str(item) for item in command]]
    return [_shell_tokens(segment) for segment in shell_segments(str(command))]


def _segment_positions(
    segment_text: str,
    tokens: List[str],
    depth: int = 0,
    unscanned: Optional[set] = None,
) -> List[str]:
    """The command positions of ONE segment (it holds no separators).

    ``unscanned`` accumulates the classes this scan did NOT model (the
    shell keywords, a substitution past the depth cap) so the coverage
    LIMIT is observable rather than silent.
    """
    if unscanned is None:
        unscanned = set()
    positions: List[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if _is_env_assignment(token):
            index += 1
            continue
        base = _tripwire_basename(token)
        positions.append(token)
        if base == TRIPWIRE_TOKEN:
            # The TARGET IS the command position — the scan STOPS here.
            # (Without this the OPEN wrapper set would scan PAST it and
            # allow the very command it must refuse.)
            break
        if base in TRIPWIRE_SHELL_KEYWORDS:
            # NOT chased — made visible.
            unscanned.add("shell-keyword")
            break
        if base in TRIPWIRE_TRANSPARENT_TOKENS:
            index, extra = _skip_wrapper_args(tokens, index + 1, base)
            positions.extend(extra)
            continue
        if base == "eval":
            # `eval '<script>'` — the ARGUMENT is a script (rows 9-11).
            if index + 1 < len(tokens):
                for piece in shell_segments(tokens[index + 1]):
                    positions.extend(
                        _segment_positions(
                            piece, _shell_tokens(piece), depth + 1, unscanned
                        )
                    )
            break
        if base in TRIPWIRE_INTERPRETER_TOKENS and depth < TRIPWIRE_MAX_DEPTH:
            script = _interpreter_script(tokens, index + 1)
            if script:
                for piece in shell_segments(script):
                    positions.extend(
                        _segment_positions(
                            piece, _shell_tokens(piece), depth + 1, unscanned
                        )
                    )
            break
        if base not in TRIPWIRE_DATA_COMMANDS:
            # The wrapper set is CLOSED (fix cluster G — the false-refuse
            # narrowing).  A KNOWN wrapper (TRIPWIRE_TRANSPARENT_TOKENS,
            # handled above) is looked past; an UNRECOGNISED token is NOT
            # assumed to be one: the scan STOPS at it.  `mysterybin
            # systemd-run` is a DATA usage — an ARGUMENT, not an exec —
            # and refusing it was a false refusal with no safety gain.
            # The exec wrappers we know (setsid, ionice, chrt, taskset,
            # unshare, runuser, busybox, flock) are still looked past, and
            # the DATA-COMMAND allowlist keeps the ruling's ALLOW cases
            # (`echo systemd-run`, `grep systemd-run docs.md`) working.
            break
        break
    # The command SUBSTITUTIONS — recursed into (rows 9-11).
    for script in _substitution_scripts(segment_text):
        if depth >= TRIPWIRE_MAX_DEPTH:
            unscanned.add("command-substitution")
            continue
        for piece in shell_segments(script):
            positions.extend(
                _segment_positions(
                    piece, _shell_tokens(piece), depth + 1, unscanned
                )
            )
    return positions


def _scan_positions(command: Any) -> tuple:
    """``(positions, unscanned_classes)`` for a command."""
    unscanned: set = set()
    positions: List[str] = []
    if isinstance(command, (list, tuple)):
        segments = [[str(item) for item in command]]
    else:
        segments = [
            _shell_tokens(segment) for segment in shell_segments(str(command))
        ]
    for tokens in segments:
        text = " ".join(tokens)
        positions.extend(_segment_positions(text, tokens, 0, unscanned))
    return positions, unscanned


def tripwire_coverage_flags(command: Any) -> List[str]:
    """The classes the tripwire did NOT model — VISIBLE, never silent.

    Fix cluster F1: the shell-keyword classes (rows 3-8) and a
    substitution past the depth cap are **deliberately not chased** with
    more grammar; they are reported so the operator can see the coverage
    LIMIT instead of assuming a boundary.
    """
    _positions, unscanned = _scan_positions(command)
    return sorted(unscanned)


def command_positions(command: Any, depth: int = 0) -> List[str]:
    """The tokens that sit in a COMMAND POSITION — PER SHELL SEGMENT.

    **The tripwire keys on POSITION, not on any occurrence** (the
    front-door ruling, fix cycle C1): refusing ``echo systemd-run`` — the
    word as a plain ARGUMENT — is a usability regression with no safety
    gain (agents legitimately grep this codebase for ``systemd-run``).

    **Fix cluster E (N1) — the position is computed PER SEGMENT.**  A
    shell string is one argv element and the SHELL parses the separators
    at run time, so ``echo hi; systemd-run --unit=escape true`` really
    does mint its own uncapped sibling unit.  Examining only the first
    segment re-opened the C3-class bypass; every segment is examined now.

    Within a segment, a command position is:

    * the FIRST token (after any env assignments);
    * the token that FOLLOWS a transparent wrapper chain (``sudo``,
      ``env``, ``nice``, ``nohup``, ``stdbuf``, ``exec``, ``time``,
      ``timeout``, ``command``, ``xargs``), with the wrapper's own flags
      and value-pairs consumed;
    * the token after an UNKNOWN wrapper flag (it may be the flag's
      value — it is checked as a candidate too, so the payload cannot
      hide behind an unrecognised flag);
    * the command positions of a ``-c`` SCRIPT's segments — including
      COMBINED interpreter flags (``bash -lc "..."``, ``sh -ec "..."``),
      to a depth cap of 2.

    Deeper nesting is the documented obfuscation residual — not a claim.
    """
    positions, _unscanned = _scan_positions(command)
    return positions


def command_mints_unit(command: Any) -> str:
    """Does the command mint its OWN unit/scope?  → the offending token.

    **Fix cycle B (C3) — the containment bypass.**  The tripwire used to
    look at the LEADING token of a STRING only.  Both tool lanes accept
    a ``List[str]`` and ``command_to_argv`` passes a list straight
    through, so a LIST whose first element was ``systemd-run`` minted
    its own unit INSIDE the capped unit — a sibling under
    ``/system.slice/`` with no ``MemoryMax``: the payload escaped BOTH
    the cap and the accounting.

    **Fix cycle C1 — the over-strictness is NARROWED.**  The check keys
    on COMMAND POSITION (``command_positions``), not on any occurrence:
    ``echo systemd-run`` and ``grep systemd-run <file>`` are ALLOWED —
    refusing a read-only grep is a usability regression with no safety
    gain — while ``sudo -n systemd-run ...``, ``env -i systemd-run ...``,
    ``xargs systemd-run ...`` and ``sh -c "systemd-run ..."`` are still
    REFUSED.

    **The residual is stated, not hidden.**  This is a TEXT tripwire: an
    obfuscated payload (a variable, a base64 blob, a shell function, a
    deeper ``-c`` nesting) can still smuggle the call past it.  The real
    boundaries are the unit's ``MemoryMax`` (the cap still applies) and
    the opt-in ``InaccessiblePaths`` fence
    (``RAM_GUARD_EXEC_DENY_UNIT_SPAWN``), which denies BOTH bus sockets
    — the SYSTEM bus (``/run/dbus``) AND the USER bus
    (``/run/user/<uid>/bus``).  The tripwire narrows one escape; it is
    not a boundary.
    """
    for token in command_positions(command):
        if _tripwire_basename(token) == TRIPWIRE_TOKEN:
            return token
    return ""


_ROOT_FS_SCAN_TOOLS = frozenset({"grep", "rg", "ag", "find", "du"})

#: The ``du`` SHORT options whose value is a SEPARATE token (never a path).
#:
#: AUDITED against GNU du's own ``--help`` (coreutils) — the shorts that
#: REQUIRE a value are exactly these four, and each is spelled with ``=``
#: in the help text, which is what marks "this option takes an argument":
#:
#:     -B, --block-size=SIZE   scale sizes by SIZE before printing them
#:     -d, --max-depth=N       print the total for a directory ...
#:     -t, --threshold=SIZE    exclude entries smaller than SIZE if positive
#:     -X, --exclude-from=FILE exclude files that match any pattern in FILE
#:
#: GNU ``getopt_long`` accepts the argument EITHER inline (``-d1``,
#: ``--max-depth=1``) OR as the NEXT token (``-d 1``, ``--max-depth 1``)
#: for an option that requires one, so the walker consumes the next token
#: only when the short cluster ENDS on the value-taking letter.
#:
#: Every OTHER short option is a BOOLEAN flag and consumes nothing:
#: ``-0`` null, ``-a`` all, ``-b`` bytes, ``-c`` total, ``-D``
#: dereference-args, ``-H`` (= ``-D``), ``-h`` human-readable, ``-k``,
#: ``-L`` dereference, ``-l`` count-links, ``-m``, ``-P``
#: no-dereference, ``-S`` separate-dirs, ``-s`` summarize, ``-x``
#: one-file-system.
_DU_VALUE_SHORTS = frozenset({"B", "d", "t", "X"})

#: The ``du`` forms that carry an EXPLICIT DEPTH BOUND (the operator
#: ruling, 2026-12-23 — the front door): a ``du`` that names a depth is
#: NOT a full recursive scan, so the ROOT operand is not an offence for
#: it.  The bound is ``-d N`` (the value in the NEXT token), ``-dN``
#: (attached), ``--max-depth N`` (the value in the NEXT token) or
#: ``--max-depth=N`` (attached).
#:
#: **``-x`` / ``--one-file-system`` IS NOT A DEPTH BOUND.**  It bounds
#: the FILESYSTEM, not the DEPTH: ``du -x /`` still walks the whole root
#: filesystem and stays REFUSED.  The house's disk census
#: (``du -x -d1 /``) is allowed because of the ``-d1``, NOT because of
#: the ``-x``.
#:
#: The short letter ``d`` is ALSO a value-taking letter (it is in
#: :data:`_DU_VALUE_SHORTS`), so the two never disagree: the depth bound
#: is detected at the SAME place in the operand walk — the first
#: value-taking letter of the short cluster.  A value-taking letter
#: BEFORE the ``d`` ends that scan (GNU getopt gives the rest of the
#: cluster to it), so ``-Bd1`` is ``-B`` with the value ``d1`` and
#: carries NO depth bound.
_DU_DEPTH_BOUND_LETTER = "d"

#: The ``du`` long option that carries the same EXPLICIT DEPTH BOUND.
_DU_DEPTH_BOUND_LONG = "--max-depth"

#: A DEPTH VALUE is a plain decimal integer (optionally signed).  Anything
#: else (``abc``, ``1_0``, ``0x10``, ``3.5``, an empty value) is NOT a
#: value the guard can read — and a bound the guard cannot read is NO
#: bound (the safe direction: a guard must never be launderable).
_DU_DEPTH_VALUE_RE = re.compile(r"[+-]?[0-9]+")

#: The maximum depth a depth bound may carry and still count as a BOUND.
#:
#: **A BOUND IS A BOUND ONLY IF IT IS SMALL** (the front-door ruling,
#: 2026-12-23 — the last open number).  The cost of a root-filesystem
#: read scales with the entries WITHIN N levels, so a depth bound only
#: keeps the read bounded while N is small.  ``du -d 1000 /`` is an
#: unbounded scan wearing a depth bound as a disguise — exactly the
#: class this tripwire exists to stop — so a bound ABOVE this cap is
#: treated as NO bound at all (the refusal stands).  ``N <= 3`` keeps
#: the read bounded (the root plus three levels) while still covering
#: what a lane legitimately wants at the root; a lane that needs a
#: deeper census must measure a NAMED SUBTREE (not the root
#: filesystem, and therefore not refused at all).
#:
#: **THIS IS A NAMED CONSTANT, NEVER A LITERAL IN A PREDICATE** — a
#: later change to the cap is ONE edit here plus ONE test edit.
ROOT_SCAN_MAX_DEPTH = 3

#: The ``du`` LONG options whose value is a SEPARATE token (never a path).
#:
#: AUDITED against GNU du's own ``--help`` — every entry below is printed
#: with ``=VALUE`` in the help text, i.e. the argument is REQUIRED and may
#: be written either ``--opt=VALUE`` or ``--opt VALUE``:
#:
#:     -B, --block-size=SIZE
#:     -d, --max-depth=N
#:         --exclude=PATTERN
#:     -X, --exclude-from=FILE
#:         --files0-from=F
#:     -t, --threshold=SIZE
#:         --time-style=STYLE
#:
#: **``--time`` IS DELIBERATELY ABSENT (the 🔴 misclassification).**  It is
#: the ONE long option in this family whose argument is OPTIONAL, and GNU
#: spells that by printing it WITHOUT ``=``:
#:
#:         --time            show time of the last modification ...
#:         --time=WORD       show time as WORD instead of modification time
#:
#: An OPTIONAL argument is only ever attached (``--time=WORD``); bare
#: ``--time`` consumes NOTHING.  Listing it as value-consuming made the
#: walker eat the NEXT token — so ``du --time /`` and
#: ``du --max-depth 1 --time /`` swallowed the ``/`` and were ALLOWED while
#: real ``du`` walked the whole filesystem.
#:
#: The BOOLEAN long options are likewise ABSENT: ``--summarize``,
#: ``--one-file-system``, ``--all``, ``--bytes``, ``--apparent-size``,
#: ``--null``, ``--count-links``, ``--separate-dirs``, ``--inodes``,
#: ``--dereference-args``, ``--si``.
_DU_VALUE_LONGS = frozenset(
    {
        "--max-depth",
        "--block-size",
        "--exclude",
        "--exclude-from",
        "--files0-from",
        "--threshold",
        "--time-style",
    }
)

#: ``find`` options that PRECEDE the path operands and take NO argument.
_FIND_LEADING_FLAGS = frozenset({"-H", "-L", "-P"})
#: The grep / rg / ag SHORT options whose value is a SEPARATE token (never
#: a path).  ``e`` — the PATTERN — is handled on its own by the walkers.
_SEARCH_VALUE_SHORTS = {
    "grep": frozenset("fmABCdD"),
    "rg": frozenset("fgjmrtTABCM"),
    "ag": frozenset("G"),
}
#: The grep / rg / ag LONG options whose value is a SEPARATE token.
_SEARCH_VALUE_LONGS = {
    "grep": frozenset(
        {
            "--file",
            "--max-count",
            "--after-context",
            "--before-context",
            "--context",
            "--include",
            "--exclude",
            "--exclude-dir",
            "--directories",
            "--devices",
            "--binary-files",
            "--label",
        }
    ),
    "rg": frozenset(
        {
            "--file",
            "--glob",
            "--type",
            "--type-not",
            "--replace",
            "--threads",
            "--engine",
            "--sort",
            "--ignore-file",
            "--type-add",
            "--type-clear",
            "--max-count",
            "--after-context",
            "--before-context",
            "--context",
            "--path-separator",
            "--context-separator",
            "--fields",
            "--config-path",
            "--max-filesize",
            "--max-columns",
        }
    ),
    "ag": frozenset(
        {
            "--depth",
            "--ignore",
            "--ignore-dir",
            "--file-search-regex",
            "--file-to-parse",
            "--path-to-ignore",
        }
    ),
}


def _root_scan_normalise_root(tok: Any) -> str:
    """The operand as a PATH — ``//``, ``/./`` and a trailing slash are ``/``."""
    text = str(tok).strip().strip("\"'")
    if not text:
        return text
    normalised = os.path.normpath(text)
    # POSIX keeps a leading ``//``; fold it back to the root.
    if normalised.rstrip("/") == "":
        return "/"
    return normalised


def _root_scan_grep_argv(args: List[str]) -> tuple:
    """``(recursive, paths)`` for ONE grep argv.

    GNU grep recurses ONLY on request: ``-r`` / ``-R`` / ``--recursive``
    (``--recursive=no`` turns it off) or ``-d recurse`` /
    ``--directories=recurse``.  Combined short clusters are walked letter
    by letter (``-rl``, ``-Rn``, ``-Er`` recurse); a value-taking letter
    consumes the REST of its cluster (``-er`` is ``-e r`` — the pattern
    ``r``, NOT recursion) or, when it closes the cluster, the NEXT token
    (``-e r``, ``-m 5``).  The PATTERN is the first non-option operand
    unless ``-e`` / ``--regexp`` supplied it; every later non-option
    operand is a path.
    """
    recursive = False
    paths: List[str] = []
    pattern_seen = False
    skip_next = False  # the next token is an option VALUE
    directories_next = False  # ... and that value is -d's ACTION
    for token in args:
        if skip_next:
            skip_next = False
            if directories_next and token in ("recurse", "r"):
                recursive = True
            directories_next = False
            continue
        if token.startswith("--"):
            name, has_value, value = token.partition("=")
            if name == "--recursive":
                recursive = value != "no"
            elif name == "--directories":
                if has_value:
                    recursive = recursive or value in ("recurse", "r")
                else:
                    skip_next = directories_next = True
            elif name == "--regexp":
                pattern_seen = True
                skip_next = not has_value
            elif not has_value and name in _SEARCH_VALUE_LONGS["grep"]:
                skip_next = True
            continue
        if token.startswith("-") and len(token) > 1:
            cluster = token[1:]
            for offset, letter in enumerate(cluster):
                rest = cluster[offset + 1 :]
                if letter in ("r", "R"):
                    recursive = True
                elif letter == "e":
                    pattern_seen = True
                    skip_next = not rest
                    break
                elif letter == "d":
                    if rest:
                        recursive = recursive or rest in ("recurse", "r")
                    else:
                        skip_next = directories_next = True
                    break
                elif letter in _SEARCH_VALUE_SHORTS["grep"]:
                    skip_next = not rest
                    break
            continue
        if not pattern_seen:
            pattern_seen = True
            continue
        paths.append(token)
    return recursive, paths


def _root_scan_search_paths(base: str, args: List[str]) -> List[str]:
    """The SEARCH-ROOT operands of an rg / ag argv.

    The PATTERN is the first non-option operand UNLESS it was supplied
    through ``-e`` / ``--regexp`` (``-e PAT``, ``-ePAT``, ``--regexp PAT``,
    ``--regexp=PAT``); every later non-option operand is a path.  An
    option whose value is a SEPARATE token (``-m 5``, ``--glob '*.py'``)
    consumes that token — it is never mistaken for a path.
    """
    value_shorts = _SEARCH_VALUE_SHORTS.get(base, frozenset())
    value_longs = _SEARCH_VALUE_LONGS.get(base, frozenset())
    paths: List[str] = []
    pattern_seen = False
    skip_next = False
    for token in args:
        if skip_next:
            skip_next = False
            continue
        if token.startswith("--"):
            name, has_value, _value = token.partition("=")
            if name == "--regexp":
                pattern_seen = True
                skip_next = not has_value
            elif not has_value and name in value_longs:
                skip_next = True
            continue
        if token.startswith("-") and len(token) > 1:
            cluster = token[1:]
            for offset, letter in enumerate(cluster):
                if letter == "e" or letter in value_shorts:
                    if letter == "e":
                        pattern_seen = True
                    skip_next = offset + 1 == len(cluster)
                    break
            continue
        if not pattern_seen:
            pattern_seen = True
            continue
        paths.append(token)
    return paths


def _root_scan_path_operands(base: str, args: List[str]) -> List[str]:
    """The SEARCH-ROOT operands of a search tool's argv.

    ``find``: the paths come FIRST — after the leading no-argument
    options (``-H`` / ``-L`` / ``-P``) and the two that take a value
    (``-D`` / ``-O``) — and stop at the expression (``-`` / ``!`` /
    ``(`` / ``)``).  ``grep``: see :func:`_root_scan_grep_argv`.
    ``rg`` / ``ag``: see :func:`_root_scan_search_paths`.
    """
    if base == "find":
        paths: List[str] = []
        index = 0
        while index < len(args):
            token = args[index]
            if token == "--":
                index += 1
                continue
            if token in _FIND_LEADING_FLAGS:
                index += 1
                continue
            if token.startswith("-O") or token.startswith("-D"):
                index += 2 if len(token) == 2 else 1
                continue
            if token.startswith("-") or token in ("!", "(", ")"):
                break
            paths.append(token)
            index += 1
        return paths
    if base == "grep":
        return _root_scan_grep_argv(args)[1]
    if base == "du":
        # The DEPTH BOUND travels with the operands (one walk, one
        # truth) — the caller that needs the flag reads it from
        # :func:`_root_scan_du_paths` directly.
        return _root_scan_du_paths(args)[0]
    return _root_scan_search_paths(base, args)


def _parse_depth_bound(raw: Any) -> Optional[int]:
    """The DEPTH value as an int — ``None`` when it is NOT a usable bound.

    **A bound the guard cannot read is NO bound** (the safe direction —
    a guard must never be launderable): a MISSING value, a NEGATIVE
    value and a NON-INTEGER value are all ``None``.  Only a plain
    decimal integer (optionally signed) is accepted; ``1_0``, ``0x10``
    and ``3.5`` are not integers to ``du`` either.
    """
    if raw is None:
        return None
    text = str(raw).strip()
    if not _DU_DEPTH_VALUE_RE.fullmatch(text):
        return None
    value = int(text)
    if value < 0:
        return None
    return value


def _root_scan_du_paths(args: List[str]) -> tuple:
    """``(paths, depth_bound)`` for ONE ``du`` argv.

    ``du`` takes NO PATTERN and recurses BY DEFAULT, so EVERY non-option
    operand is a path — the ROOT operand alone is the offence (the same
    rule as ``rg`` / ``ag`` / ``find``).  An option whose value is a
    SEPARATE token (``-d 1``, ``--max-depth 1``, ``--exclude PAT``,
    ``--exclude-from FILE``) consumes that token so it is never mistaken
    for a path; an option written ``--max-depth=1`` carries its own value
    and consumes nothing.

    **THE DEPTH BOUND (the operator ruling, 2026-12-23).**  A ``du``
    invocation that carries an EXPLICIT DEPTH BOUND is NOT a full
    recursive scan, so the ROOT operand is not an offence for it.  The
    bound is ``-d N`` (the value in the NEXT token), ``-dN`` (attached),
    ``--max-depth N`` (the value in the NEXT token) or ``--max-depth=N``
    (attached).

    The bound is detected in THIS walk — the SAME token walk that finds
    the operands — so the short-cluster rule is the walker's own: the
    scan ENDS at the FIRST value-taking letter of the cluster (GNU
    getopt gives it the rest of the cluster), so a ``d`` letter counts
    (``-d1``, ``-xd1``) while a value-taking letter BEFORE the ``d``
    ends the scan (``-Bd1`` is ``-B`` with the value ``d1`` and carries
    NO depth bound).

    **``depth_bound`` is the EFFECTIVE bound of the invocation** — the
    MAXIMUM of every depth specification it carries, so a later small
    ``-d`` can never launder an earlier huge one (``-d 1000 -d 1`` is
    the depth 1000).  It is ``None`` when there is no USABLE bound: no
    depth specification at all, a MISSING value, a NEGATIVE value or a
    NON-INTEGER value.  One unusable specification POISONS the whole
    invocation (``-d 1 -d abc`` is ``None``): a bound the guard cannot
    read is never a bound.

    **``-x`` DOES NOT DISCHARGE IT.**  ``-x`` / ``--one-file-system``
    bounds the FILESYSTEM, not the DEPTH: ``du -x /`` still walks the
    whole root filesystem and stays REFUSED.  The house's disk census
    (``du -x -d1 /``) is allowed because of the ``-d1``, NOT because of
    the ``-x``.

    **The ROOT SET STAYS ``/`` ONLY.**  ``/proc`` and ``/sys`` are NOT
    refused (the operator settled it: the port_holder's own
    ``/proc/*/fd`` walk must stay legal), so ``du -sh /proc/1234/fd``
    is ALLOWED.  A TARGETED path is allowed whatever the flags:
    ``du -shx /home/nea/x`` is ALLOWED while ``du -sh /`` is REFUSED —
    the alternative the refusal names is a TARGETED path, not a flag.
    """
    paths: List[str] = []
    depth_bound: Optional[int] = None
    depth_unusable = False
    index = 0
    total = len(args)
    while index < total:
        token = args[index]
        index += 1
        if token.startswith("--"):
            name, has_value, raw_value = token.partition("=")
            if name == _DU_DEPTH_BOUND_LONG:
                # THE DEPTH BOUND — the long form.  The value may be
                # attached (``--max-depth=1``) or the NEXT token
                # (``--max-depth 1``); both spellings are the bound.
                if has_value:
                    raw = raw_value
                else:
                    raw = args[index] if index < total else None
                    if index < total:
                        index += 1
                value = _parse_depth_bound(raw)
                if value is None:
                    depth_unusable = True
                elif depth_bound is None or value > depth_bound:
                    depth_bound = value
                continue
            if not has_value and name in _DU_VALUE_LONGS:
                # The option's value is the NEXT token — it is never a
                # path.
                if index < total:
                    index += 1
            continue
        if token.startswith("-") and len(token) > 1:
            cluster = token[1:]
            for offset, letter in enumerate(cluster):
                if letter in _DU_VALUE_SHORTS:
                    # A value-taking letter takes the REST of the
                    # cluster when it is not the last letter, else the
                    # NEXT token.
                    value_is_next = offset + 1 == len(cluster)
                    if value_is_next and index < total:
                        raw = args[index]
                        index += 1
                    else:
                        raw = None
                    if letter == _DU_DEPTH_BOUND_LETTER:
                        # THE DEPTH BOUND — the short form.  The scan ENDS
                        # at the FIRST value-taking letter (GNU getopt
                        # gives it the rest of the cluster), so a ``d``
                        # AFTER such a letter is that letter's value and
                        # is NOT a depth bound.
                        if not value_is_next:
                            raw = cluster[offset + 1 :]
                        value = _parse_depth_bound(raw)
                        if value is None:
                            depth_unusable = True
                        elif depth_bound is None or value > depth_bound:
                            depth_bound = value
                    break
            continue
        paths.append(token)
    if depth_unusable:
        # ONE unusable specification poisons the invocation (the safe
        # direction): the bound is not a bound.
        depth_bound = None
    return paths, depth_bound


def _root_scan_segment_offends(base: str, args: List[str]) -> bool:
    """Does this search-tool argv name the ROOT as a RECURSIVE search root?

    grep needs an explicit recursion flag; rg / ag / find traverse by
    default (F1 — operator ruling: REFUSE root-wide scans).

    **``du`` is the ONE bounded exception (the operator ruling,
    2026-12-23).**  A ``du`` that carries an EXPLICIT DEPTH BOUND
    (``-d N`` / ``-dN`` / ``--max-depth N`` / ``--max-depth=N``) is not
    a full recursive scan, so its ROOT operand is not an offence.  The
    bound is read from the SAME operand walk (see
    :func:`_root_scan_du_paths`), so the two can never disagree.
    ``-x`` / ``--one-file-system`` is NOT a depth bound and does not
    discharge the refusal.

    **THE BOUND MUST ALSO BE SMALL** (``ROOT_SCAN_MAX_DEPTH``): a bound
    above the cap is NO bound — ``du -d 1000 /`` is an unbounded scan
    wearing a depth bound as a disguise.
    """
    if base == "grep":
        recursive, paths = _root_scan_grep_argv(args)
        if not recursive:
            return False
    elif base == "du":
        paths, depth_bound = _root_scan_du_paths(args)
        if depth_bound is not None and depth_bound <= ROOT_SCAN_MAX_DEPTH:
            # THE DEPTH BOUND — small enough to be a BOUND, so the ROOT
            # operand is not an offence (the house's disk census:
            # ``du -x -d1 /``).
            return False
    else:
        paths = _root_scan_path_operands(base, args)
    return any(_root_scan_normalise_root(t) == "/" for t in paths)


def _segment_root_fs_scan(tokens: List[str], depth: int = 0) -> tuple:
    """``(offending segment text, offending tool)`` — ``('', '')`` if none.

    Recurses into interpreter ``-c`` scripts, ``eval`` arguments and
    command substitutions — the classes the tripwire itself models, to
    the SAME depth cap (``TRIPWIRE_MAX_DEPTH``) — so a root scan hidden
    in those classes is still found.  Classes the tripwire does NOT
    model (shell keywords, nesting past the cap) are NOT chased here
    either: the existing coverage-flag mechanism
    (``tripwire_coverage_flags``) reports them, so they are never
    silently skipped.

    The TOOL is returned alongside the text so the refusal can NAME the
    offending shape and carry the tool's SCOPED ALTERNATIVE (a refusal
    that only says "no" is not actionable).
    """
    i = 0
    n = len(tokens)
    while i < n and _is_env_assignment(tokens[i]):
        i += 1
    # ── THE WRAPPER RUN — and the CANDIDATE positions behind it ──
    # (iteration 002) The unit-spawn scan KEEPS the candidates an
    # UNKNOWN flag hides a payload behind (``positions.extend(extra)``);
    # this scan used to DISCARD them, so a CLUSTERED value flag
    # (``nice -n5``) moved the payload out of the refusal's reach while
    # its SPACE-SEPARATED twin (``nice -n 5``) was refused — the same
    # command, two verdicts.  The candidates are COMMAND positions, so
    # each one is now checked as one (the candidate's own argv is the
    # tokens that FOLLOW it).
    candidates: List[tuple] = []
    while i < n and _tripwire_basename(tokens[i]) in TRIPWIRE_TRANSPARENT_TOKENS:
        base = _tripwire_basename(tokens[i])
        i, extra_positions = _skip_wrapper_args_with_positions(tokens, i + 1, base)
        candidates.extend((position, tokens[position]) for position in extra_positions)
    for position, token in candidates:
        candidate_base = _tripwire_basename(token)
        if candidate_base not in _ROOT_FS_SCAN_TOOLS:
            continue
        if _root_scan_segment_offends(candidate_base, tokens[position + 1 :]):
            return " ".join(tokens), candidate_base
    if i >= n:
        return "", ""
    base = _tripwire_basename(tokens[i])
    # Interpreter -c scripts / eval arguments: recurse into the script's
    # segments.
    if base in TRIPWIRE_INTERPRETER_TOKENS:
        script = _interpreter_script(tokens, i + 1)
    elif base == "eval":
        script = tokens[i + 1] if i + 1 < n else None
    else:
        script = None
    if script and depth < TRIPWIRE_MAX_DEPTH:
        for piece in shell_segments(script):
            off, tool = _segment_root_fs_scan(_shell_tokens(piece), depth + 1)
            if off:
                return off, tool
    # Command substitutions: recurse (EVERY segment class — the
    # interpreter's own arguments included).
    if depth < TRIPWIRE_MAX_DEPTH:
        for substitution in _substitution_scripts(" ".join(tokens)):
            for piece in shell_segments(substitution):
                off, tool = _segment_root_fs_scan(_shell_tokens(piece), depth + 1)
                if off:
                    return off, tool
    if base not in _ROOT_FS_SCAN_TOOLS:
        return "", ""
    if _root_scan_segment_offends(base, tokens[i + 1 :]):
        return " ".join(tokens), base
    return "", ""


#: The SCOPED ALTERNATIVE per tool — what the agent should run INSTEAD.
#: A refusal that only says "no" is not actionable; every refusal names
#: the tool's targeted-path form (``du -shx <path>`` and friends).
_ROOT_FS_SCAN_ALTERNATIVES = {
    "du": "use a TARGETED path instead (e.g. `du -shx <path>`)",
    "grep": "use a TARGETED path instead (e.g. `grep -rl <pattern> <path>`)",
    "rg": "use a TARGETED path instead (e.g. `rg <pattern> <path>`)",
    "ag": "use a TARGETED path instead (e.g. `ag <pattern> <path>`)",
    "find": "use a TARGETED path instead (e.g. `find <path> ...`)",
}

#: The generic alternative — the tool was not named.
_ROOT_FS_SCAN_ALTERNATIVE_DEFAULT = (
    "use a TARGETED path instead (the whole-filesystem root scan is refused)"
)


def _root_scan_alternative(tool: str) -> str:
    """The SCOPED ALTERNATIVE for the offending tool ('' if unknown)."""
    return _ROOT_FS_SCAN_ALTERNATIVES.get(tool, _ROOT_FS_SCAN_ALTERNATIVE_DEFAULT)


def _root_scan_offense(command: Any) -> tuple:
    """``(offending segment text, offending tool)`` — ``('', '')`` if none."""
    for tokens in command_segments(command):
        if not tokens:
            continue
        off, tool = _segment_root_fs_scan(tokens)
        if off:
            return off, tool
    return "", ""


def _root_scan_command(command: Any) -> str:
    """The offending segment of a ROOT-FS-WIDE RECURSIVE SCAN ('' if none)."""
    return _root_scan_offense(command)[0]


command_is_root_fs_scan = _root_scan_command


def describe_capability(capability: Capability) -> str:
    """The capability classification + the platform — the refusal text.

    ``"unavailable: <reason> (platform=<platform>)"`` — the operator
    learns BOTH that the capability is missing AND on which platform.

    **THIS FUNCTION IS LIVE — DO NOT DELETE IT.**  (Determination
    2026-12-22, the carrier's claim was FALSE.)  The carrier's
    verification-round commit message claimed "the stray duplicate
    ``describe_capability`` header is removed"; it was NOT — the carrier
    removed the ALIAS cluster (``command_root_fs_scan`` / ``root_fs_scan``
    / ``is_root_fs_scan`` / ``command_scans_root_fs``) and merely
    DISPLACED this def.  It is still CALLED, at the
    containment-unavailable refusal (below), and its rendering is pinned
    by ``tests/unit/services/test_ram_guard_fix_cycle_c2.py``.  It is NOT
    a duplicate and NOT dead.
    """
    available = bool(getattr(capability, "available", False))
    reason = str(getattr(capability, "reason", "") or "")
    detail = str(getattr(capability, "detail", "") or "")
    classification = "available" if available else "unavailable"
    text = "%s: %s" % (classification, reason) if reason else classification
    if detail:
        text = "%s (platform=%s)" % (text, detail)
    return text


@dataclass
class PreparedSpawn:
    """The outcome of the shared preparation — what the lane must do next."""

    #: The admission succeeded (the execution may be started).
    admitted: bool = False
    #: The typed refusal reason (when not admitted).
    reason: Optional[str] = None
    #: The per-execution ceiling (the unit's ``MemoryMax``).
    ceiling_bytes: int = 0
    #: The ceiling's derivation source.
    ceiling_source: str = ""
    #: The budget block.
    budget: Dict[str, int] = field(default_factory=dict)
    #: The lane key the reservation was taken against.
    lane_key: str = "daemon"
    #: The enforcer's name (``linux-cgroup`` / ``linux-tracked``) — or
    #: the NOTHING-ARMED label on a refusal (``unavailable``).  A refusal
    #: must NEVER read ``tracked``: nothing was armed.
    containment: str = CONTAINMENT_UNAVAILABLE
    #: The platform's enforcer — ``None`` on a refusal.
    enforcer: Optional[MemoryEnforcer] = None
    #: The capability the registry reported.
    capability: Capability = field(default_factory=lambda: Capability(False))
    #: The request the enforcer will execute.
    request: Optional[MemoryRequest] = None
    #: The transient unit's name (the cgroup enforcer only).
    unit: Optional[str] = None
    #: The capability that made the containment unavailable.
    capability_reason: str = ""
    #: The ACTIONABLE alternative for a refusal (the SCOPED ALTERNATIVE
    #: the agent should use instead) — "" when the refusal has none.
    #: The tripwire's root-fs-scan refusal carries the targeted-path form
    #: (``du -shx <path>`` and friends): a refusal that only says "no" is
    #: not actionable.
    refusal_hint: str = ""
    #: The bytes this preparation RESERVED at admission (fix cycle C2).
    #: ``0`` when nothing was reserved (a tripwire refusal, an OFF gate).
    #: (v0.32.49: the PROVISIONAL paper ``min(F, ceiling)`` — the
    #: ledger's paper, never the ceiling itself.)
    reserved_bytes: int = 0
    #: The id the admission's in-flight ledger entry is keyed by
    #: (v0.32.49).  Every release — the lane's finally, the registration
    #: hand-off, the spawn-failure path — pops the entry by THIS id;
    #: amounts are never matched.
    reservation_id: str = ""
    #: The ledger's provisional paper at admission (v0.32.49) — the
    #: envelope's ``reservation_bytes`` carries the fleet's Σ paper from
    #: the budget block; this is THIS admission's own paper.
    reservation_bytes: int = 0
    #: Returns that reservation to the ledger.  ``None`` ⇒ nothing to
    #: return (already returned, or nothing was reserved).
    release_fn: Optional[Callable[[], None]] = None
    #: The number of records holding paper when the admission was
    #: refused (C2's diagnostic) — ``0`` on an admitted spawn.
    holders_total: int = 0
    #: The TOP holders by paper (C2's diagnostic) — ONE rendered token
    #: (``tracking_id:lane:unit:reservation_bytes:measured_bytes:age_s``
    #: per holder, comma-separated, biggest paper first), empty on an
    #: admitted spawn.
    holders: str = ""


def command_to_argv(command: Any) -> List[str]:
    """The command as an ARGV — the shape every enforcer executes.

    A shell string becomes ``["/bin/sh", "-c", command]`` — exactly what
    ``asyncio.create_subprocess_shell`` runs — so the contained and the
    uncontained paths execute the SAME thing.
    """
    if isinstance(command, (list, tuple)):
        return [str(item) for item in command]
    return ["/bin/sh", "-c", str(command)]


def _release_reservation(
    guard,
    *,
    lane_key: str = "daemon",
    reserved_bytes: int = 0,
    reservation_id: str = "",
) -> None:
    """Return an admission's reservation to the guard's ledger.

    NEVER raises into the spawn path: the ledger is the guard's, and a
    failure to return a grant must not turn a typed refusal into a
    crash.  The guard's own method is idempotent per-record; this helper
    is the spawn-side half of fix cycle C2.

    **v0.32.49:** the release is BY RESERVATION ID — the admission's
    in-flight ledger entry pops by its id (amounts are never matched).
    The legacy ``reserved_bytes``/``lane_key`` remain accepted for
    call-site compatibility and are informational only.
    """
    if guard is None:
        return
    rid = str(reservation_id or "")
    if not rid:
        return
    try:
        guard.release_reservation(
            lane_key=lane_key, reserved_bytes=reserved_bytes, reservation_id=rid
        )
    except Exception:  # noqa: BLE001 — never raise into the spawn path
        logger.warning(
            "ram-guard: could not return the reserved %d bytes to the "
            "budget (lane=%s reservation_id=%s) — the ledger may leak "
            "this grant until the TTL net reclaims it",
            int(reserved_bytes or 0),
            lane_key,
            rid,
            exc_info=True,
        )


def release_prepared(prepared: Optional[PreparedSpawn]) -> None:
    """Return a PREPARED spawn's reservation — the spawn-failure path.

    Called when ``arm()`` raised or returned nothing: the reservation was
    taken at admission and the execution never started, so the grant must
    go back BEFORE the caller reports the failure.
    """
    if prepared is None:
        return
    hook = getattr(prepared, "release_fn", None)
    if not callable(hook):
        return
    prepared.release_fn = None  # at most once
    try:
        hook()
    except Exception:  # noqa: BLE001 — never raise into the spawn path
        logger.warning(
            "ram-guard: release_prepared failed (lane=%s) — the ledger may "
            "leak this grant",
            getattr(prepared, "lane_key", "?"),
            exc_info=True,
        )


def _abandon_arm(enforcer: Any, prepared: PreparedSpawn) -> None:
    """The cancel-in-arm cleanup — STOP the minted unit, RETURN the paper.

    **Iteration 002 (the spawn-point cancel).**  A cancellation landing
    INSIDE ``enforcer.arm()`` can arrive AFTER the platform minted its
    unit and BEFORE the handle was returned: the spawn await
    (``create_subprocess_exec``) is cancelled while the transport's pipes
    are still connecting — the fork already happened, the ``systemd-run``
    client already asked the manager for the unit.  CPython's own
    transport cleanup kills the CLIENT on the way out (``transp.close()``),
    but the UNIT it minted is not the client's to lose: the handle never
    reaches the lane, so NOBODY can stop it.  The lane's cancel arm sees
    ``proc is None`` (neither ``proc`` nor ``_armed`` was ever bound) and
    skips its whole cleanup; the lane's ``finally`` then returns the
    LEDGER grant — paper back, payload alive, unaccounted.

    WHAT IS IN HAND at the CancelledError point: NOT a partial handle —
    the unit NAME (``prepared.unit``, set by ``prepare_spawn`` from the
    enforcer's own ``unit_name()`` seam, the same ``build_unit_name``
    the arm mints under), the tracking id and the enforcer.  That is
    everything a UNIT-only handle needs: the cgroup enforcer's
    ``terminate`` / ``release`` read ``handle.unit`` and the bus, never a
    pid.  The handle built here therefore carries ``pid=pgid=0`` and is
    NEVER handed to a pid-bearing enforcer — a tracked preparation has
    ``unit=None`` and takes the no-unit path (asyncio's transport cleanup
    already killed its DIRECT child; that is the direct child ONLY — a
    shell-string payload's GRANDCHILDREN survive it, measured by the
    approver 3/3 probes — so "there is nothing else to stop" is true for
    the child and NOT for its tree).

    ORDER: stop the unit (the kill REQUEST, then the stop CONFIRMATION
    through ``release_armed`` → ``cleanup_unit``), THEN return the ledger
    grant — the paper never comes back before the payload is confirmed
    dead.  NOTHING here may raise past the cleanup: every step swallows
    ``BaseException`` (a second cancellation must not skip the release).

    **THE PAPER IS GATED ON THE STOP CONFIRMATION (approver note 3 — the
    mirror of the C-1 invariant the wait path enforces in ``bash.py``).**
    ``release_armed`` returns the confirmation, and the ledger grant
    (``release_prepared``) is returned ONLY when the stop is CONFIRMED.
    An UNCONFIRMED stop HOLDS the paper: the grant stays in the ledger —
    the payload may still be alive and must stay accounted — until the
    TTL net reclaims it (``INFLIGHT_TTL_S = 5.0``, ``budget.py``), and the
    case is LOGGED with the unit named.  Before the gate the paper came
    back whether or not the stop was confirmed: paper back, payload alive,
    unaccounted — the very shape this function exists to kill.  A NO-UNIT
    (tracked) preparation has nothing to stop; its paper is returned
    unconditionally.

    TWO PRE-EXISTING LIMITS OF THE CONFIRMATION (named, not fixed here):
    (1) the D-Bus in-flight window — if the ``systemd-run`` client's
    ``StartTransientUnit`` is still in flight when the stop runs, the
    unit can START after the stop attempt (the stop lands on a unit the
    manager has not created yet); (2) ``_stop_ok`` (``linux_cgroup.py``)
    treats rc=5 "not loaded" as a SUCCESSFUL stop, so a cancel inside
    ``arm()`` can report a CONFIRMED stop for a unit that has not started
    yet.  Both predate this lane.

    THE LANE PATH, DISCLOSED: the lane's ``finally`` → ``_ram_lane_release``
    returns the ledger grant by ``reservation_id`` UNCONDITIONALLY
    (v0.32.49, LEDGER-FIRST — the register-never-called stranding fix), so
    on the ``bash.py`` / ``proc_tools.py`` path a held paper is returned
    when the lane unwinds; the gate is binding for a direct
    ``arm_prepared`` caller and for the window before the lane's
    ``finally``.  Not changed here.
    """
    unit = str(getattr(prepared, "unit", "") or "")
    # A NO-UNIT (tracked) preparation has nothing to stop — its paper is
    # returned unconditionally.  A unit-bearing preparation is CONFIRMED
    # only by ``release_armed`` (below).
    confirmed = True
    if unit:
        request = getattr(prepared, "request", None)
        abandoned = ArmedExecution(
            kind=str(getattr(enforcer, "name", "") or ""),
            pid=0,
            pgid=0,
            unit=unit,
            tracking_id=str(getattr(request, "tracking_id", "") or ""),
            process=None,
            metadata={
                "lane": str(getattr(request, "lane", "") or ""),
                "instance_id": getattr(request, "instance_id", None),
                "budget_bytes": int(getattr(prepared, "ceiling_bytes", 0) or 0),
                "abandoned_arm": True,
            },
            enforcer=enforcer,
        )
        try:
            terminate_armed(abandoned, force=True)
        except BaseException:  # noqa: BLE001 — the cleanup never raises
            pass
        try:
            # The STOP CONFIRMATION (C1) — the boolean is the gate.
            confirmed = bool(release_armed(abandoned))
        except BaseException:  # noqa: BLE001 — the cleanup never raises
            confirmed = False
        if not confirmed:
            # The paper is HELD: the grant stays in the ledger (accounted)
            # until the TTL net reclaims it.  The payload may still be
            # running — returning the paper here is the mirror image of
            # the stranding bug (paper back, payload alive, unaccounted).
            logger.error(
                "ram-guard: the abandoned arm's unit stop is UNCONFIRMED "
                "(unit=%s, tracking_id=%s) — the payload may still be "
                "running; the ledger grant is HELD until the TTL net "
                "reclaims it",
                unit,
                getattr(request, "tracking_id", None),
            )
            return
    try:
        release_prepared(prepared)
    except BaseException:  # noqa: BLE001 — the cleanup never raises
        logger.warning(
            "ram-guard: the abandoned arm's ledger release failed "
            "(unit=%s) — the grant may leak until the TTL net reclaims it",
            unit,
            exc_info=True,
        )


async def arm_prepared(prepared: PreparedSpawn) -> ArmedExecution:
    """``arm()`` WITH the reservation returned when the arm fails.

    The reservation is taken at admission; if the enforcer cannot launch
    the execution the grant must go back, or the ledger leaks one
    reservation per failed spawn (fix cycle C2).

    **Iteration 002 — the spawn-point cancel.**  ``asyncio.CancelledError``
    derives from ``BaseException``, NOT ``Exception``: the arm-time
    ``except Exception`` below never saw it, so a cancel inside
    ``enforcer.arm()`` skipped the release AND stranded a unit the
    enforcer had already minted.  The cancel has its OWN arm now:
    :func:`_abandon_arm` stops the minted unit and returns the grant,
    then the CancelledError propagates untouched (the caller's cancel
    semantics are preserved — never swallowed, never converted).
    """
    enforcer = prepared.enforcer
    if enforcer is None:
        release_prepared(prepared)
        raise RuntimeError("arm_prepared: the prepared spawn carries no enforcer")
    try:
        armed = await enforcer.arm(prepared.request, prepared.ceiling_bytes)
    except asyncio.CancelledError:
        # The spawn-point cancel: the unit may be minted, the handle was
        # never returned. Stop + release + return the paper, THEN let the
        # cancellation through — the lane's own cancel arm (bash.py /
        # proc_tools.py) sees ``proc is None`` here and correctly skips.
        _abandon_arm(enforcer, prepared)
        raise
    except Exception:
        release_prepared(prepared)
        raise
    if armed is None:
        release_prepared(prepared)
    return armed


def prepare_spawn(
    *,
    guard,
    tracking_id: str,
    instance_id: Optional[str],
    lane: str,
    command: Any,
    workdir: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    extra_env: Optional[Dict[str, str]] = None,
    stdin: Any = None,
    stdout: Any = None,
    stderr: Any = None,
    ceiling_bytes: Optional[int] = None,
) -> PreparedSpawn:
    """The shared preparation — the tripwire, the admission, the enforcer.

    ``guard`` is the :class:`~daemon.services.ram_guard.guard.RamGuard`
    (or ``None`` when the guard is OFF — then the lane spawns directly,
    exactly as before).
    """
    # ── 1. THE TRIPWIRE ──
    # C3 (fix cycle B): BOTH command shapes (a shell STRING and a
    # LIST[str] argv) and EVERY token — a list whose first element was
    # 'systemd-run' minted its own unit inside the capped unit.
    _mints = command_mints_unit(command)
    _flags = tripwire_coverage_flags(command)
    if _mints:
        logger.error(
            "ram-guard: tripwire REFUSED the command (tracking_id=%s "
            "reason=%s) — '%s' would mint its own scope and leave the "
            "capped cgroup%s",
            tracking_id,
            REASON_UNIT_SPAWN_REFUSED,
            _mints,
            (
                " — NOT-MODELLED CLASSES IN THIS COMMAND: " + ", ".join(_flags)
                if _flags
                else ""
            ),
        )
        return PreparedSpawn(
            admitted=False,
            reason=REASON_UNIT_SPAWN_REFUSED,
        )
    _root_scan, _root_scan_tool = _root_scan_offense(command)
    if _root_scan:
        # C-4 — the refusal is LOUD AND NAMEABLE: it names the offending
        # TOOL and carries the SCOPED ALTERNATIVE (a TARGETED path), so
        # the agent can act on it instead of guessing.
        _root_scan_alternative_text = _root_scan_alternative(_root_scan_tool)
        logger.error(
            "ram-guard: tripwire REFUSED the command (tracking_id=%s "
            "reason=%s) — recursive root-filesystem scan: '%s' "
            "(tool=%s) — %s%s",
            tracking_id,
            REASON_ROOT_FS_SCAN_REFUSED,
            _root_scan,
            _root_scan_tool or "unknown",
            _root_scan_alternative_text,
            (
                " — NOT-MODELLED CLASSES IN THIS COMMAND: " + ", ".join(_flags)
                if _flags
                else ""
            ),
        )
        return PreparedSpawn(
            admitted=False,
            reason=REASON_ROOT_FS_SCAN_REFUSED,
            refusal_hint=_root_scan_alternative_text,
        )
    if _flags:
        # The tripwire did NOT model a class in this command (a shell
        # keyword, a substitution past the depth cap).  The command is
        # ALLOWED — but the coverage LIMIT is VISIBLE, not silent.
        logger.warning(
            "ram-guard: the tripwire did NOT model %s in this command "
            "(tracking_id=%s) — it is an ACCIDENT guard, not a boundary; "
            "a payload hidden in that class would not be seen",
            ", ".join(_flags),
            tracking_id,
        )

    if guard is None:
        # The guard is OFF — the lanes spawn directly (the pre-existing
        # behaviour; the guard's OFF posture is a complete no-op).
        #
        # ── THE DRAIN GATE (2026-12-27) ──
        # The daemon is DRAINING (shutting down).  This spawn would be a
        # DIRECT CHILD of the daemon, inside the daemon's cgroup — the
        # launcher's cgroup SIGKILL (70 s) would take it down MID-VERB
        # (the 2026-12-27 promote incident: ``git worktree remove`` died
        # 0.985 s after its spawn — 2,919 tracked files deleted).  The
        # execution is REFUSED BEFORE it starts.
        if _drain_armed():
            logger.error(
                "ram-guard: DRAIN gate REFUSED the spawn "
                "(tracking_id=%s reason=%s) — the daemon is shutting "
                "down; an un-contained execution would be a direct child "
                "of the daemon and could be SIGKILLed mid-verb",
                tracking_id,
                REASON_DAEMON_DRAINING,
            )
            return PreparedSpawn(
                admitted=False,
                reason=REASON_DAEMON_DRAINING,
                containment=CONTAINMENT_NONE,
                refusal_hint=DRAIN_REFUSAL_HINT,
            )
        return PreparedSpawn(admitted=True, containment="none")

    # ── 2. THE ADMISSION ──
    outcome = guard.admit(
        tracking_id=tracking_id,
        instance_id=instance_id,
        lane=lane,
        ceiling_bytes=ceiling_bytes,
    )
    if not outcome.admitted:
        # THE BUDGET REFUSAL — the envelope tells the truth (§5.2):
        # ``containment="none"`` (nothing was armed — "unavailable" is
        # reserved for the enforcer-absent refusal, a different fact),
        # ``ceiling_source="fleet-budget"`` (the refusal's own source —
        # the outcome already carries it) and the budget-truth keys
        # ride the outcome's budget block.
        return PreparedSpawn(
            admitted=False,
            reason=outcome.reason or REASON_BUDGET_EXHAUSTED,
            ceiling_source=outcome.ceiling_source,
            budget=outcome.budget,
            lane_key=outcome.lane_key,
            containment=CONTAINMENT_NONE,
            reservation_id=getattr(outcome, "reservation_id", "") or "",
            # C2 — WHO was holding the fleet when this admission was
            # refused.  The refusal envelope carries them.
            holders_total=int(getattr(outcome, "holders_total", 0) or 0),
            holders=str(getattr(outcome, "holders", "") or ""),
        )

    # ── 3. THE ENFORCER (the platform seam) ──
    mode = getattr(guard, "containment_mode", MODE_REQUIRE)
    enforcer, capability = guard.resolve_enforcer(mode)
    if enforcer is None:
        reason_text = capability.reason or "no enforcer"
        capability_text = describe_capability(capability)
        logger.error(
            "ram-guard: containment UNAVAILABLE (tracking_id=%s reason=%s) "
            "— the execution is REFUSED; no uncontained execution is ever "
            "started",
            tracking_id,
            reason_text,
        )
        # C2 (fix cycle): the admission RESERVED — give it back.  Without
        # this a `containment-unavailable` refusal leaks a grant and the
        # NEXT spawn is refused with `budget-exhausted`, MASKING the real
        # reason.  The release happens BEFORE the refusal is returned so
        # the typed reason survives.  (v0.32.49: the release is by the
        # admission's RESERVATION ID — the in-flight entry pops.)
        _release_reservation(
            guard,
            lane_key=outcome.lane_key,
            reserved_bytes=outcome.reserved_bytes,
            reservation_id=getattr(outcome, "reservation_id", "") or "",
        )
        return PreparedSpawn(
            admitted=False,
            reason=REASON_CONTAINMENT_UNAVAILABLE,
            capability_reason=capability_text,
            capability=capability_text,
            containment=CONTAINMENT_UNAVAILABLE,
            ceiling_source=outcome.ceiling_source,
            budget=outcome.budget,
            lane_key=outcome.lane_key,
        )

    # The LABEL ("service" / "tracked"), NOT the enforcer's name
    # ("linux-cgroup") — the record's ``containment`` is the value the
    # ENVELOPE carries (the pinned set is "", "service", "tracked",
    # "unavailable", "none") and the value the containment-aware
    # liveness/kill branch keys on (fix cycle C1, M2/M4).
    containment = containment_label(getattr(enforcer, "name", "unknown"))

    # ── THE DRAIN GATE (2026-12-27) — the CONTAINED paths ──
    # ``tracked`` = the sampling lane: the payload is spawned with
    # ``create_subprocess_exec`` INSIDE the daemon's cgroup — a DIRECT
    # CHILD of the daemon.  While the daemon is draining, the
    # launcher's cgroup SIGKILL would take it down MID-VERB, so the
    # execution is REFUSED before it starts.
    #
    # ``service`` = the transient unit — a SIBLING unit that SURVIVES
    # the daemon's death; it is NOT refused (the drain does not put it
    # at risk).
    if containment == CONTAINMENT_TRACKED and _drain_armed():
        logger.error(
            "ram-guard: DRAIN gate REFUSED the spawn "
            "(tracking_id=%s reason=%s) — the daemon is shutting down; "
            "the tracked lane's payload would be a direct child of the "
            "daemon and could be SIGKILLed mid-verb",
            tracking_id,
            REASON_DAEMON_DRAINING,
        )
        # The admission RESERVED — give it back (the ledger-first
        # release by the reservation id), exactly as the
        # containment-unavailable refusal does.
        _release_reservation(
            guard,
            lane_key=outcome.lane_key,
            reserved_bytes=outcome.reserved_bytes,
            reservation_id=getattr(outcome, "reservation_id", "") or "",
        )
        return PreparedSpawn(
            admitted=False,
            reason=REASON_DAEMON_DRAINING,
            containment=CONTAINMENT_NONE,
            refusal_hint=DRAIN_REFUSAL_HINT,
            ceiling_source=outcome.ceiling_source,
            budget=outcome.budget,
            lane_key=outcome.lane_key,
            reservation_id=getattr(outcome, "reservation_id", "") or "",
            holders_total=int(getattr(outcome, "holders_total", 0) or 0),
            holders=str(getattr(outcome, "holders", "") or ""),
        )

    request = MemoryRequest(
        argv=command_to_argv(command),
        cwd=workdir,
        env=dict(env or {}),
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        shell=False,
        tracking_id=tracking_id,
        lane=lane,
        instance_id=instance_id,
    )
    prepared = PreparedSpawn(
        admitted=True,
        ceiling_bytes=outcome.ceiling_bytes,
        ceiling_source=outcome.ceiling_source,
        budget=outcome.budget,
        lane_key=outcome.lane_key,
        # The LABEL ("service" / "tracked"), NOT the enforcer's name
        # ("linux-cgroup") — the record's ``containment`` is the value the
        # ENVELOPE carries (the pinned set is "", "service", "tracked",
        # "unavailable", "none") and the value the containment-aware
        # liveness/kill branch keys on (fix cycle C1, M2/M4).
        containment=containment,
        enforcer=enforcer,
        capability=capability,
        request=request,
        reserved_bytes=int(getattr(outcome, "reserved_bytes", 0) or 0),
        reservation_id=getattr(outcome, "reservation_id", "") or "",
        reservation_bytes=int(getattr(outcome, "reserved_bytes", 0) or 0),
        release_fn=(
            lambda: _release_reservation(
                guard,
                lane_key=outcome.lane_key,
                reserved_bytes=outcome.reserved_bytes,
                reservation_id=getattr(outcome, "reservation_id", "") or "",
            )
        ),
    )
    # The unit name comes from the ENFORCER (it owns its naming scheme)
    # — the core never imports a platform implementation.
    unit_namer = getattr(enforcer, "unit_name", None)
    if callable(unit_namer):
        prepared.unit = unit_namer(tracking_id)
    return prepared


def terminate_armed(armed: Optional[ArmedExecution], *, force: bool = True) -> bool:
    """Kill the execution THROUGH the enforcer — never a raw signal.

    The tool lanes never touch a process group or a signal number: the
    enforcer translates ``force`` into its platform's mechanism (the
    cgroup unit kill, the tracked union kill, and later the macOS
    rlimit / the Windows job object).
    """
    if armed is None:
        return False
    enforcer = getattr(armed, "enforcer", None)
    if enforcer is None:
        # C1 (fix cycle): a SILENT False here is what made the
        # production containment inert — the tool returned "timeout"
        # while the payload kept running.  It is LOUD now.
        logger.error(
            "ram-guard: terminate_armed has NO enforcer on the handle "
            "(unit=%s, tracking_id=%s) — the kill was NOT delivered; "
            "the payload may still be running",
            getattr(armed, "unit", None),
            getattr(armed, "tracking_id", None),
        )
        return False
    try:
        return bool(enforcer.terminate(armed, force=force))
    except Exception:  # noqa: BLE001 — the kill never raises into the tool
        logger.warning(
            "ram-guard: enforcer terminate failed (unit=%s)", armed.unit, exc_info=True
        )
        return False


def classify_armed(
    armed: Optional[ArmedExecution], exit_code: Optional[int]
) -> Any:
    """How did the execution end?  Through the enforcer (the proof)."""
    if armed is None:
        return None
    enforcer = getattr(armed, "enforcer", None)
    if enforcer is None:
        # C1 (fix cycle): without this the kernel's cgroup-OOM verdict
        # was never read and the incident record LIED (ram_killed False).
        logger.error(
            "ram-guard: classify_armed has NO enforcer on the handle "
            "(unit=%s, tracking_id=%s) — the verdict is UNPROVABLE",
            getattr(armed, "unit", None),
            getattr(armed, "tracking_id", None),
        )
        return None
    try:
        return enforcer.classify(armed, exit_code)
    except Exception:  # noqa: BLE001 — the verdict never raises into the tool
        return None


def release_armed(armed: Optional[ArmedExecution]) -> bool:
    """Release the execution's resources (the unit cleanup).

    **Returns the STOP CONFIRMATION (C1):** ``True`` iff the unit was
    stopped (its cgroup is empty ⇒ its payload is dead).  The boolean
    was previously DISCARDED here — the platform's ``release`` returned
    ``None`` — so no caller could learn that the contained execution was
    really gone, and the guard's release therefore stayed REFUSED until
    the 25-tick sweep could retire the record.

    ``False`` ⇒ nothing was released (no handle, no enforcer, a failed
    cleanup) — the caller must then treat the execution as still alive.
    """
    if armed is None:
        return False
    enforcer = getattr(armed, "enforcer", None)
    if enforcer is None:
        # C1 (fix cycle): without this every execution leaked a unit row
        # AND its world-readable ExecStart for the daemon's lifetime.
        logger.error(
            "ram-guard: release_armed has NO enforcer on the handle "
            "(unit=%s, tracking_id=%s) — the unit was NOT cleaned up",
            getattr(armed, "unit", None),
            getattr(armed, "tracking_id", None),
        )
        return False
    try:
        return bool(enforcer.release(armed))
    except Exception:  # noqa: BLE001 — the release never raises into the tool
        logger.warning(
            "ram-guard: enforcer release failed (unit=%s)", armed.unit, exc_info=True
        )
        return False


__all__ = [
    "ArmedExecution",
    "PreparedSpawn",
    "arm_prepared",
    "classify_armed",
    "command_is_root_fs_scan",
    "command_mints_unit",
    "command_positions",
    "command_tokens",
    "command_to_argv",
    "release_prepared",
    "prepare_spawn",
    "release_armed",
    "terminate_armed",
]
