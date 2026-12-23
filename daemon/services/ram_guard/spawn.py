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
    REASON_ROOT_FS_SCAN_REFUSED,
    REASON_UNIT_SPAWN_REFUSED,
)

logger = logging.getLogger(__name__)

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
            # ⚠ THE VALUE-DIRECTION CLASS (iteration 003, R5 iii — NAMED
            # here, NOT re-classified).  This host's `xargs --help` (GNU
            # findutils 4.9.0) reads:
            #
            #     -i, --replace[=R]    replace R in INITIAL-ARGS with names
            #
            # The value is OPTIONAL (`[=R]`) and the SHORT twin is `-i`, so
            # `xargs --replace systemd-run …` really runs `systemd-run` —
            # but this table calls `--replace` VALUE-TAKING, so the guard
            # swallows the payload as the flag's value and the command is
            # ALLOWED (measured; the `=`-attached form and `-i` are
            # REFUSED — the same command, three verdicts).  The token is
            # consumed and never returned as a candidate, so the candidate
            # chase never starts: this is the UNKNOWN direction's mirror
            # image, and the chase cannot close it.
            #
            # It is NOT re-classified here because moving this entry MOVES
            # THE ENUMERATED MATRIX (416 -> 400) and the trade is not a pure
            # improvement: 10 flips over 989 commands, of which 4 root-scan
            # rows go REFUSED -> ALLOWED (one detector's coverage traded for
            # the other's), and the class is NOT reported by
            # `tripwire_coverage_flags`.  A dedicated follow-up lane owns
            # the table change.  The full statement, the containment impact
            # and the `RAM_GUARD_EXEC_DENY_UNIT_SPAWN` mitigation (with its
            # user-bus caveat) are in the runbook's residual list.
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
    "sudo": frozenset({"-n", "-H", "-E", "-S", "-b", "-k", "-K", "-s", "-l", "-v", "-i"}),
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
    # `ionice -n` is NOT here: its meaning is VERSION-DEPENDENT — the
    # deployment host's `ionice --help` reads `-n, --classdata` (it takes
    # a class number) while the older util-linux reads `-n, --noautotask`
    # (it takes nothing).  A flag whose value-takingness cannot be
    # established is UNKNOWN, and UNKNOWN is the fail-toward-refusal
    # answer: the token that follows is consumed AND returned as a
    # CANDIDATE, so the payload behind it is still seen.  (As a NO-VALUE
    # flag the class number was read as the COMMAND WORD and the scan
    # STOPPED on it — the payload behind it was never seen.)
    "ionice": frozenset({"--noautotask"}),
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


#: The LONG twin of a wrapper's SHORT flag — the GNU long option that
#: means EXACTLY the same thing (``sudo -n`` IS ``--non-interactive``).
#:
#: **Why the table exists (iteration 005).**  A long option the guard
#: does not know is an UNKNOWN flag: the scanner swallows the token that
#: follows it as a possible flag VALUE and returns it as a bare
#: CANDIDATE — and a candidate is checked as ONE command word, never
#: chased.  So ``sudo --non-interactive su -c 'systemd-run …'`` was
#: ALLOWED while its short-flag twin ``sudo -n su -c '…'`` was REFUSED:
#: the same command, two verdicts.  A long option that IS a twin is
#: classified EXACTLY like its short twin, so the pair can never
#: disagree again — and that is now ENFORCED, not narrated: the
#: long form is spelled HERE and nowhere else, and the disjointness is
#: pinned (``TestTheRunnerLongFormsAreSingleSourced`` in
#: ``tests/unit/services/test_ram_guard_payload_grammar.py``).
#:
#: The table is DERIVED from the guard's OWN tables (the short flags
#: above) — never hand-picked — **except ionice's two entries**
#: (``--classdata`` / ``--ignore``), whose SHORT twins are in NEITHER
#: table BY DESIGN (the next paragraph says why).  The long names are
#: the GNU ones the binaries carry (verified against ``sudo --help``,
#: ``ionice --help``, ``flock --help`` and ``xargs --help`` on the
#: deployment host).
#:
#: A twin whose SHORT flag is in NEITHER table is UNKNOWN on BOTH sides
#: (``ionice --ignore`` / ``ionice -t``): the pair agrees and neither
#: form changes the scanner's behaviour.
WRAPPER_LONG_FLAG_TWINS = {
    "sudo": {
        "--non-interactive": "-n",
        "--set-home": "-H",
        "--preserve-env": "-E",
        "--stdin": "-S",
        "--background": "-b",
        "--reset-timestamp": "-k",
        # `-K` is `--remove-timestamp` and `-k` is `--reset-timestamp`
        # (GNU sudo 1.9.15p5: `sudo --help` lines 30-31) — they are two
        # DIFFERENT options, so the long form must not share the short
        # one (iteration 003, the approver's note N3).
        "--remove-timestamp": "-K",
        "--shell": "-s",
        "--list": "-l",
        "--login": "-i",
        "--validate": "-v",
    },
    "env": {"--null": "-0"},
    "ionice": {"--classdata": "-n", "--ignore": "-t"},
    "taskset": {"--pid": "-p"},
    "flock": {"--timeout": "-w", "--nonblock": "-n"},
    "xargs": {
        "--null": "-0",
        "--exit": "-x",
        "--verbose": "-t",
        "--no-run-if-empty": "-r",
        "--max-lines": "-L",
        "--interactive": "-p",
        "--max-chars": "-s",
        # `--eof` is NOT here: the guard's OWN table already classifies it
        # (as the VALUE-taking `-E` twin), and an explicit entry always
        # wins over a twin.  The pair `-e` / `--eof` is the guard's own
        # pre-existing inconsistency (this host's `xargs --help` reads
        # `-e, --eof` — ONE option that takes a value) — it is NAMED in
        # the runbook's residual section, not silently re-classified:
        # moving `-e` would move the ENUMERATED matrix the lane pins.
    },
}


#: The RUNNERS' OWN flag grammar (util-linux ``su`` / ``runuser``) — the
#: value-taking and the no-value options, per ``su --help``.
#:
#: It is SEPARATE from :data:`WRAPPER_VALUE_FLAGS` on purpose: the
#: runner set is NOT part of the transparent-wrapper ENUMERATION (the
#: runners are not transparent wrappers — ``su`` is not one at all), so
#: the runner's grammar never moves the enumerated matrix.  It is also
#: the only place where the runner's bare USER word can be told from a
#: flag's value (``runuser root <cmd>`` — the USER word, then the
#: COMMAND).
#:
#: **THE ``runuser`` ASYMMETRY (iteration 003 — the approver's note N4),
#: STATED not unified.**  ``runuser`` IS in
#: :data:`TRIPWIRE_TRANSPARENT_TOKENS` (``su`` is NOT), so ``runuser``
#: carries **TWO** flag grammars: the transparent-wrapper one
#: (:data:`WRAPPER_VALUE_FLAGS` / :data:`WRAPPER_NON_VALUE_FLAGS`) and
#: this runner one.  ``su`` carries only the runner grammar.  The two
#: ``runuser`` grammars agree on every flag they share, so the
#: asymmetry costs no verdict — but a second grammar is a liability in a
#: security-sensitive parser, and only the RUNNER table's twin lookup is
#: pinned.  It is NOT unified here: unifying would move the
#: transparent-wrapper enumeration (the 416-row matrix reads
#: :data:`WRAPPER_VALUE_FLAGS`).
#:
#: The runner's ``-c``/``--command`` is NOT here: its value is a
#: COMMAND STRING, not a plain value — see
#: :func:`_command_string_runner_script`.
#:
#: **THE SHORT FORMS ONLY (iteration 003 — the approver's MUST-FIX 2).**
#: A runner's long option is spelled in :data:`RUNNER_LONG_FLAG_TWINS` and
#: NOWHERE else.  Before this the 17 runner long forms were spelled in
#: BOTH tables (8 for ``su``, 9 for ``runuser``), ``_flag_kind`` consults
#: the canonical tables FIRST, and the twin lookup was therefore DEAD for
#: all 17 — the long form and its short twin agreed only BY COINCIDENCE,
#: and the docstring's promise that they "can never disagree again" was
#: unenforced.  The disjointness is now ENFORCED by a pin (see
#: ``tests/unit/services/test_ram_guard_payload_grammar.py``,
#: ``TestTheRunnerLongFormsAreSingleSourced``), not narrated.
RUNNER_VALUE_FLAGS = {
    "su": frozenset({"-g", "-G", "-w", "-s"}),
    "runuser": frozenset({"-u", "-g", "-G", "-w", "-s"}),
}

RUNNER_NON_VALUE_FLAGS = {
    "su": frozenset({"-m", "-p", "-", "-l", "-f", "-P"}),
    "runuser": frozenset({"-m", "-p", "-", "-l", "-f", "-P"}),
}

#: The runners' long twins of their own short flags — the same
#: equivalence as :data:`WRAPPER_LONG_FLAG_TWINS`, for the runner set.
#:
#: **THE LONG FORMS LIVE HERE AND NOWHERE ELSE (iteration 003).**  The
#: canonical runner tables (:data:`RUNNER_VALUE_FLAGS`,
#: :data:`RUNNER_NON_VALUE_FLAGS`) carry the SHORT forms only, so the two
#: tables cannot hold two spellings of one flag that drift apart — and
#: the twin lookup is LIVE for every entry here (before the reorg the 17
#: long forms were also spelled in the canonical tables, the lookup was
#: DEAD for all of them, and the pairs agreed only by coincidence).
#: The disjointness is ENFORCED by the pin
#: ``TestTheRunnerLongFormsAreSingleSourced`` in
#: ``tests/unit/services/test_ram_guard_payload_grammar.py``.
RUNNER_LONG_FLAG_TWINS = {
    "su": {
        "--group": "-g",
        "--supp-group": "-G",
        "--whitelist-environment": "-w",
        "--shell": "-s",
        "--preserve-environment": "-m",
        "--login": "-l",
        "--fast": "-f",
        "--pty": "-P",
    },
    "runuser": {
        "--user": "-u",
        "--group": "-g",
        "--supp-group": "-G",
        "--whitelist-environment": "-w",
        "--shell": "-s",
        "--preserve-environment": "-m",
        "--login": "-l",
        "--fast": "-f",
        "--pty": "-P",
    },
}

#: The RUNNERS whose ``-c`` payload is a COMMAND STRING — a string
#: interpreted by a shell (as the target user): ``su -c '<cmd>'``,
#: ``runuser -u root -c '<cmd>'``.
#:
#: **This MIRRORS the house's own model.**  The bash lane's
#: ``daemon/tools/_systemctl_guard.py`` carries ``_COMMAND_STRING_RUNNERS
#: = {"su", "runuser"}`` (the pure matcher the bash AND proc lanes share)
#: and recurses into their ``-c`` payload; a guard must not hold two
#: disagreeing notions of "a command that carries a payload".  Before
#: this the tripwire STOPPED at ``su`` (it is not a transparent wrapper)
#: and swallowed ``runuser``'s ``-c`` value as an unknown flag's, so
#: ``su -c 'systemd-run --unit=escape true'`` minted a unit OUTSIDE the
#: capped cgroup unrefused.  getopt accepts the ATTACHED form
#: (``su -c<cmd>``) too, so both forms are read.
TRIPWIRE_COMMAND_STRING_RUNNERS = frozenset({"su", "runuser"})

#: The wrappers whose FIRST NON-OPTION OPERAND is DATA and the REST is the
#: command: ``flock <file> <cmd>`` — the lock FILE is not the payload.
#: (Before this the lock file was taken for the command position, so the
#: scan stopped on it and ``flock /tmp/l systemd-run --unit=escape true``
#: was allowed.)  The wrapper's own flags — including the value-taking
#: ``-w``/``--wait``, attached or separated — are consumed first.
TRIPWIRE_OPERAND_PREFIX_WRAPPERS = frozenset({"flock"})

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


#: The four ways a wrapper's OWN flag token can take its value.
#:
#: * ``value-next``     — the value is the NEXT token (``nice -n 5``).
#: * ``value-attached`` — the value is INSIDE the token (``nice -n5``,
#:   ``timeout --signal=9``): nothing more is consumed, so the NEXT token
#:   is the PAYLOAD — never a swallowed candidate.
#: * ``non-value``      — the flag takes no value (``sudo -H``).
#: * ``unknown``        — the flag is in NEITHER grammar: its
#:   value-takingness cannot be established.
_FLAG_VALUE_NEXT = "value-next"
_FLAG_VALUE_ATTACHED = "value-attached"
_FLAG_NON_VALUE = "non-value"
_FLAG_UNKNOWN = "unknown"


def _flag_kind(
    base: str,
    flag: str,
    value_flags: frozenset,
    non_value_flags: frozenset,
    twins: dict,
) -> str:
    """How ``base``'s OWN flag token ``flag`` takes its value.

    **The ATTACHED value (the F1 grammar).**  A short option's value may
    be GLUED to it (``nice -n5``, ``stdbuf -oL``, ``timeout -s9``,
    ``ionice -c3``, ``taskset -c0``, ``xargs -n1``) and a long option's
    value is attached with ``=`` (``timeout --signal=9``).  Such a flag
    takes NOTHING more from the command line: the token that follows it
    is the wrapper's PAYLOAD, not the flag's value.

    Before this the glued form was an UNKNOWN flag, so the scanner
    swallowed the payload as a possible flag VALUE and returned it as a
    bare CANDIDATE — a candidate is checked as ONE command word and is
    never chased as an interpreter, so ``nice -n5 sh -c '…'`` hid the
    whole payload behind the glued value.  The spaced twin
    (``nice -n 5 sh -c '…'``) was refused: the same command, two
    verdicts.

    **The SHORT CLUSTER** (``-n5``, ``-nH``, ``-vk``) is walked letter by
    letter, the GNU way: a value-taking letter swallows the REST of the
    cluster as its value; a no-value letter is stepped over; an
    unrecognised letter makes the WHOLE cluster unknown.

    **The LONG TWIN (iteration 005).**  A long option that is the GNU
    twin of a known SHORT option is classified EXACTLY like that short
    option (``sudo --non-interactive`` IS ``sudo -n``).  Without it the
    long form was an UNKNOWN flag: the payload behind it was swallowed
    as a possible flag VALUE and the command got a different verdict
    from its own short twin.
    """
    if flag in value_flags:
        return _FLAG_VALUE_NEXT
    if flag in non_value_flags:
        return _FLAG_NON_VALUE
    if flag.startswith("--"):
        # A LONG option: the value rides along with an `=` (`--signal=9`).
        name, separator, _value = flag.partition("=")
        if separator:
            return _FLAG_VALUE_ATTACHED
        if name in value_flags:
            return _FLAG_VALUE_NEXT
        if name in non_value_flags:
            return _FLAG_NON_VALUE
        twin = twins.get(name)
        if twin is not None:
            # The long form IS its short twin — the same classification.
            return _flag_kind(base, twin, value_flags, non_value_flags, twins)
        return _FLAG_UNKNOWN
    if len(flag) > 2:
        # A SHORT CLUSTER (`-n5`, `-oL`, `-c3`, `-nH`).
        cluster = flag[1:]
        for offset, letter in enumerate(cluster):
            short = "-" + letter
            if short in value_flags:
                # The REST of the cluster is the attached value; a
                # value-taking letter at the END of the cluster takes the
                # NEXT token instead.
                if offset + 1 == len(cluster):
                    return _FLAG_VALUE_NEXT
                return _FLAG_VALUE_ATTACHED
            if short in non_value_flags:
                continue
            return _FLAG_UNKNOWN
        return _FLAG_NON_VALUE
    return _FLAG_UNKNOWN


def _wrapper_flag_kind(base: str, flag: str) -> str:
    """How the wrapper ``base``'s OWN flag token ``flag`` takes its value.

    The transparent-wrapper grammar (:data:`WRAPPER_VALUE_FLAGS`,
    :data:`WRAPPER_NON_VALUE_FLAGS`) and the long twins
    (:data:`WRAPPER_LONG_FLAG_TWINS`) — the shared view of the grammar.
    """
    return _flag_kind(
        base,
        flag,
        WRAPPER_VALUE_FLAGS.get(base, frozenset()),
        WRAPPER_NON_VALUE_FLAGS.get(base, frozenset()),
        WRAPPER_LONG_FLAG_TWINS.get(base, {}),
    )


def _runner_flag_kind(base: str, flag: str) -> str:
    """How the runner ``base``'s OWN flag token ``flag`` takes its value.

    The runner grammar (:data:`RUNNER_VALUE_FLAGS`,
    :data:`RUNNER_NON_VALUE_FLAGS`) and the runner's long twins
    (:data:`RUNNER_LONG_FLAG_TWINS`).
    """
    return _flag_kind(
        base,
        flag,
        RUNNER_VALUE_FLAGS.get(base, frozenset()),
        RUNNER_NON_VALUE_FLAGS.get(base, frozenset()),
        RUNNER_LONG_FLAG_TWINS.get(base, {}),
    )


def _skip_wrapper_args_with_positions(tokens: List[str], index: int, base: str) -> tuple:
    """``(next_index, extra_positions)`` — the wrapper's own arguments.

    Returns the POSITIONS (not the tokens) of the tokens that may be a
    hidden command position, so a caller that needs to know what FOLLOWS
    a candidate (the root-scan detector needs the candidate's own argv)
    can look it up.

    **The POSITIONS view is the ONLY view — there is deliberately no
    token-returning twin.**  A caller that only wants the tokens derives
    them (``tokens[position]``); a token-only view silently drops the argv
    that follows a candidate, which is exactly the defect that let a
    candidate hide a payload.  Do not re-add one.

    **M1 (fix cluster B).**  A KNOWN value-taking flag consumes its value
    and nothing more (``sudo -u``/``-g``, ``nice -n``, ``timeout
    -s``/``-k``, ``env -u``, ``stdbuf -o``/``-e``, ``xargs
    -n``/``-I``/``-d``/``-P``); ``timeout`` also consumes its positional
    duration.  The PAYLOAD token is never consumed — that bug let
    ``sudo -n systemd-run ...`` through.

    **The ATTACHED value (F1).**  A value flag whose value is GLUED to it
    (``nice -n5``) or written with an ``=`` (``timeout --signal=9``)
    consumes NOTHING more: the token that follows it is the PAYLOAD.
    :func:`_wrapper_flag_kind` decides which of the four shapes the flag
    is.

    **Fix cluster E (N1).**  A flag in NEITHER grammar is UNKNOWN: its
    value-takingness cannot be established, so the payload's position
    cannot be trusted.  The token after it is consumed (it may be the
    flag's value) **and it is also returned as a CANDIDATE command
    position** — the payload must not be able to hide behind an
    unrecognised flag.  A candidate is CHASED as a payload by the
    detectors (see :func:`_payload_positions`), so it is not merely
    listed as one command word.
    """
    extra: List[int] = []
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("-") and token != "-":
            flag = token
            index += 1
            kind = _wrapper_flag_kind(base, flag)
            if kind == _FLAG_VALUE_NEXT:
                if index < len(tokens) and not tokens[index].startswith("-"):
                    index += 1
                continue
            if kind == _FLAG_VALUE_ATTACHED:
                # THE VALUE IS INSIDE THE FLAG TOKEN (`nice -n5`,
                # `timeout --signal=9`) — nothing more is consumed, so the
                # NEXT token is the PAYLOAD and the recursion that chases
                # a payload applies to it.
                continue
            if kind == _FLAG_NON_VALUE:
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


def _command_string_runner_script(
    tokens: List[str], index: int
) -> Optional[str]:
    """The COMMAND STRING a ``su``/``runuser`` runner carries — or ``None``.

    **Mirrors the house's own model** (``daemon/tools/_systemctl_guard.py``
    ``_COMMAND_STRING_RUNNERS``): the ``-c``/``--command`` value is a
    COMMAND STRING run by a shell as the target user, and getopt accepts
    the ATTACHED form (``su -c<cmd>``) too, so both are read.

    The EFFECTIVE command string is the option's value PLUS the words that
    follow it — the ``=``-form carries only the first word of the command
    line, and the shell sees the whole line.

    A runner WITHOUT a ``-c``/``--command`` carries NO command position
    here: ``su -`` / ``su -l root`` / ``runuser -u root`` open an
    interactive shell and their bare words are a USER, not a command.
    """
    total = len(tokens)
    cursor = index
    while cursor < total:
        token = tokens[cursor]
        if token.startswith("--command=") or token.startswith("--session-command="):
            value = token.split("=", 1)[1]
            if not value:
                return None
            return " ".join([value] + tokens[cursor + 1 :])
        if token.startswith("-c") and not token.startswith("--") and len(token) > 2:
            value = token[2:]
            if not value:
                return None
            return " ".join([value] + tokens[cursor + 1 :])
        if token in ("-c", "--command", "--session-command"):
            if cursor + 1 >= total:
                return None
            return " ".join(tokens[cursor + 1 :])
        cursor += 1
    return None


def _runner_user_option_given(tokens: List[str], index: int) -> bool:
    """Was the runner's user named by an OPTION (``runuser -u root``)?

    When it was, the runner's first operand is NOT a user word — the
    tail after the option's value is the COMMAND.  The ATTACHED forms
    count too (``runuser -u5 …``, ``runuser --user=root …``): the value
    rides inside the flag token, so the option still names the user.
    """
    cursor = index
    while cursor < len(tokens):
        token = tokens[cursor]
        if token.startswith("--"):
            if token.split("=", 1)[0] == "--user":
                return True
            kind = _runner_flag_kind("runuser", token)
            if kind == _FLAG_VALUE_NEXT:
                cursor += 1
            cursor += 1
            continue
        if token.startswith("-") and token != "-":
            # a SHORT flag or a short CLUSTER — `-u`, `-u5`: the user flag
            # with its value glued on.
            if token[1:].startswith("u"):
                return True
            kind = _runner_flag_kind("runuser", token)
            if kind == _FLAG_VALUE_NEXT:
                cursor += 1
            cursor += 1
            continue
        if token == "-":
            cursor += 1
            continue
        return False
    return False


def _runner_operand_index(tokens: List[str], index: int, base: str) -> int:
    """The index of the runner's first OPERAND — its own flags skipped.

    The runner's OWN grammar (:data:`RUNNER_VALUE_FLAGS` /
    :data:`RUNNER_NON_VALUE_FLAGS`) is used, not the transparent
    wrapper's: the runner's ``-s``/``-w``/``-G`` take values of their
    own, and a value swallowed as an UNKNOWN flag's would make the USER
    word look like the COMMAND.
    """
    value_flags = RUNNER_VALUE_FLAGS.get(base, frozenset())
    non_value_flags = RUNNER_NON_VALUE_FLAGS.get(base, frozenset())
    cursor = index
    while cursor < len(tokens):
        token = tokens[cursor]
        if token.startswith("-"):
            kind = _flag_kind(base, token, value_flags, non_value_flags, RUNNER_LONG_FLAG_TWINS.get(base, {}))
            if kind == _FLAG_VALUE_NEXT and cursor + 1 < len(tokens):
                if not tokens[cursor + 1].startswith("-"):
                    cursor += 1
            cursor += 1
            continue
        return cursor
    return cursor


def _runner_tail(tokens: List[str], position: int) -> Optional[List[str]]:
    """The ARGV TAIL a runner carries behind its bare USER word — or ``None``.

    ``runuser root <cmd>`` / ``su root <cmd>``: with NO ``-u``/``--user``
    the runner's first operand is the USER and the TAIL is the command
    line the shell runs (util-linux: ``runuser [options] [-] [<user>
    [<argument>...]]`` — "If -u is not given, fall back to su(1)-
    compatible semantics and execute standard shell"; ``su``: "the
    remaining arguments are passed to the shell").

    The tail is a COMMAND LINE, not one command word: ``su root sh -c
    '…'`` hands that whole line to the shell, so the whole line is the
    payload.

    **The tail is chased as a TOKEN LIST, not re-tokenised.**  The words
    are already known — a quoted script is ONE word (``sh -c 'du -sh /'``
    is three words: ``sh``, ``-c`` and the script) — so re-joining and
    re-splitting the text would lose the script's own arguments.

    ``None`` when the runner carries no such tail: a ``-c`` command
    string, a ``-u``-named user, or no operand at all (``runuser root``).
    """
    base = _tripwire_basename(tokens[position])
    if base not in TRIPWIRE_COMMAND_STRING_RUNNERS:
        return None
    if _command_string_runner_script(tokens, position + 1):
        # the `-c` form carries the command instead
        return None
    if base == "runuser" and _runner_user_option_given(tokens, position + 1):
        # `-u root` names the user — the tail is the COMMAND already
        return None
    operand = _runner_operand_index(tokens, position + 1, base)
    if operand >= len(tokens):
        return None
    tail = tokens[operand + 1 :]
    if not tail:
        return None
    return tail


def _operand_wrapper_command_string(
    tokens: List[str], position: int
) -> Optional[str]:
    """The COMMAND STRING an operand-prefix wrapper carries — or ``None``.

    ``flock [options] -c <command>`` and ``flock [options] <file> -c
    <command>``: the option's value is a COMMAND STRING run by a shell,
    and getopt accepts the ATTACHED form (``flock -c<cmd>``) too.

    The option is read in ITS OWN position — among the wrapper's own
    options, or right after the lock FILE — so an inner interpreter's
    ``-c`` (``flock /tmp/l sh -c '…'``) is never mistaken for the
    wrapper's own.
    """
    base = _tripwire_basename(tokens[position])
    total = len(tokens)
    cursor = position + 1
    while cursor < total:
        token = tokens[cursor]
        if token.startswith("--command="):
            value = token[len("--command=") :]
            if not value:
                return None
            # the house's rule: the option's VALUE plus the words that
            # follow it (the `=`-form carries only the first word of the
            # command line, and the shell sees the whole line).
            return " ".join([value] + tokens[cursor + 1 :])
        if token.startswith("-c") and not token.startswith("--") and len(token) > 2:
            value = token[2:]
            if not value:
                return None
            return " ".join([value] + tokens[cursor + 1 :])
        if token in ("-c", "--command"):
            if cursor + 1 >= total:
                return None
            return " ".join(tokens[cursor + 1 :])
        if token.startswith("-") and token != "-":
            # the wrapper's OWN option — the value-taking ones take a value
            if _wrapper_flag_kind(base, token) == _FLAG_VALUE_NEXT:
                if cursor + 1 < total and not tokens[cursor + 1].startswith("-"):
                    cursor += 1
            cursor += 1
            continue
        break  # the lock FILE — the `-c` may follow it
    # the `flock <file> -c <command>` form — the option sits AFTER the file
    if cursor + 1 < total:
        token = tokens[cursor + 1]
        if token.startswith("--command="):
            value = token[len("--command=") :]
            if not value:
                return None
            return " ".join([value] + tokens[cursor + 2 :])
        if token.startswith("-c") and not token.startswith("--") and len(token) > 2:
            value = token[2:]
            if not value:
                return None
            return " ".join([value] + tokens[cursor + 2 :])
        if token in ("-c", "--command"):
            if cursor + 2 >= total:
                return None
            return " ".join(tokens[cursor + 2 :])
    return None


def _operand_wrapper_tail(tokens: List[str], position: int) -> Optional[List[str]]:
    """The ARGV an operand-prefix wrapper carries behind its FILE — or ``None``.

    ``flock <file> <cmd>``: the FIRST operand is the lock FILE (DATA)
    and the REST is the command.  ``None`` when there is no command
    behind the file.
    """
    base = _tripwire_basename(tokens[position])
    index, _extra = _skip_wrapper_args_with_positions(tokens, position + 1, base)
    if index >= len(tokens):
        return None
    tail = tokens[index + 1 :]
    if not tail:
        return None
    return tail


def _argv_views(tail: List[str]) -> List[tuple]:
    """The VIEWS of an ARGV tail — the argv AND the shell's words.

    **Both are needed, and neither alone is enough.**

    * the ARGV keeps a quoted script's BOUNDARIES: ``sh -c 'du -sh /'`` is
      three words — ``sh``, ``-c`` and the script — and the script's own
      arguments survive only in this view;
    * the SHELL'S WORDS split a command line that was quoted as one blob:
      ``runuser root 'systemd-run --unit=x'`` is ONE word to the runner
      but THREE words to the shell, and the tripwire keys on the words.

    The second view is added only when it DIFFERS from the first.
    """
    views = [(" ".join(tail), list(tail))]
    words = _shell_tokens(" ".join(tail))
    if words and len(words) != len(tail):
        views.append((" ".join(words), list(words)))
    return views


def _payload_context(tokens: List[str], position: int) -> tuple:
    """``(script, argv)`` — the payload a COMMAND position carries.

    * ``script`` — a COMMAND STRING: an interpreter's ``-c`` script, an
      ``eval``'s argument, a RUNNER's ``-c`` value, a ``flock -c`` value.
    * ``argv`` — an ARGV TAIL (a TOKEN LIST): ``runuser <user> <cmd…>``,
      ``flock <file> <cmd…>``.

    ONE view for BOTH detectors — the unit-spawn detector and the
    root-scan detector must not hold two disagreeing notions of "a
    command that carries a payload".
    """
    base = _tripwire_basename(tokens[position])
    if base in TRIPWIRE_INTERPRETER_TOKENS:
        return (_interpreter_script(tokens, position + 1), None)
    if base == "eval":
        return (tokens[position + 1] if position + 1 < len(tokens) else None, None)
    if base in TRIPWIRE_COMMAND_STRING_RUNNERS:
        script = _command_string_runner_script(tokens, position + 1)
        if script:
            return (script, None)
        return (None, _runner_tail(tokens, position))
    if base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS:
        script = _operand_wrapper_command_string(tokens, position)
        if script:
            return (script, None)
        return (None, _operand_wrapper_tail(tokens, position))
    return (None, None)


def _payload_positions(
    tokens: List[str],
    position: int,
    depth: int,
    unscanned: Optional[set] = None,
) -> List[str]:
    """The positions a PAYLOAD CANDIDATE contributes — CHASED, not listed.

    **The F1 closure (the candidate half).**  A candidate that follows an
    UNKNOWN wrapper flag is a COMMAND position, so it may be an
    interpreter (``sh -c '…'``) or an ``eval`` — and the payload hidden
    behind it must be chased EXACTLY like a payload that follows a KNOWN
    wrapper.  Listing the candidate as one command word was the defect:
    the script behind it was never tokenised, so the mint (or the root
    scan) inside it was never seen.

    **Iteration 005 — the chase covers EVERY payload class.**  The
    candidate is chased through the shared :func:`_payload_context`, so
    the RUNNER's command string (``su -c '…'``) and the LOCK FILE's
    command (``flock <file> <cmd>``, ``flock -c '…'``) are chased too —
    the same classes the detectors chase when the payload follows a
    KNOWN wrapper.  Before this the chase covered the interpreters and
    the ``eval`` only, so ``nice --unknown su -c '…'`` hid the payload
    behind the candidate.

    The candidate's own argv is the tokens that FOLLOW it, the same view
    the root-scan detector takes for a candidate.
    """
    positions: List[str] = []
    if depth >= TRIPWIRE_MAX_DEPTH:
        # The depth cap is the tripwire's documented GLOBAL limit — the
        # chase stops there, exactly like every other recursion does.
        return positions
    script, argv = _payload_context(tokens, position)
    if script:
        for piece in shell_segments(script):
            positions.extend(
                _segment_positions(piece, _shell_tokens(piece), depth + 1, unscanned)
            )
        return positions
    if argv:
        # an ARGV tail — chased in BOTH views (the argv and the shell's
        # words): the argv keeps a quoted script's boundaries, the
        # shell's words split a quoted command line.
        for text, words in _argv_views(argv):
            positions.extend(
                _segment_positions(text, words, depth + 1, unscanned)
            )
    return positions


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
        if base in TRIPWIRE_COMMAND_STRING_RUNNERS:
            # `su -c '<cmd>'` / `runuser -u root -c '<cmd>'` — the payload is
            # a COMMAND STRING run by a shell: recurse into it (the bash
            # lane's `_systemctl_guard` does the same for the same runners).
            script = (
                _command_string_runner_script(tokens, index + 1)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )
            if script:
                for piece in shell_segments(script):
                    positions.extend(
                        _segment_positions(
                            piece, _shell_tokens(piece), depth + 1, unscanned
                        )
                    )
                break
            # NO `-c`: the runner's TAIL is an ARGV — ``runuser root
            # systemd-run …`` (the bare USER word, then the COMMAND) —
            # so the USER word is consumed and the COMMAND is scanned as
            # a command position.  (``su`` is not a transparent wrapper,
            # so its tail stops the scan below — but the runner's OWN
            # branch has already consumed the USER word by then.)
            if depth < TRIPWIRE_MAX_DEPTH:
                tail = _runner_tail(tokens, index)
                if tail:
                    for text, words in _argv_views(tail):
                        positions.extend(
                            _segment_positions(
                                text, words, depth + 1, unscanned
                            )
                        )
                    break
            # NO tail at all: FALL THROUGH, so the runner's command
            # position is scanned exactly as it was before this branch
            # existed.
        if base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS:
            # `flock -c '<cmd>'` / `flock <file> -c '<cmd>'` — the option's
            # value is a COMMAND STRING run by a shell: recurse into it.
            script = (
                _operand_wrapper_command_string(tokens, index)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )
            if script:
                for piece in shell_segments(script):
                    positions.extend(
                        _segment_positions(
                            piece, _shell_tokens(piece), depth + 1, unscanned
                        )
                    )
                break
            # NO `-c`: the lock FILE is the first operand and the REST is
            # the command — handled by the transparent branch below.
        if base in TRIPWIRE_TRANSPARENT_TOKENS:
            index, extra_positions = _skip_wrapper_args_with_positions(
                tokens, index + 1, base
            )
            positions.extend(tokens[position] for position in extra_positions)
            # A CANDIDATE behind an UNKNOWN flag is a PAYLOAD position: it
            # is CHASED (interpreter / `eval` / substitution) so the
            # payload cannot hide behind an unrecognised flag.
            for position in extra_positions:
                positions.extend(
                    _payload_positions(tokens, position, depth, unscanned)
                )
            if (
                base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
                and index < len(tokens)
                and not tokens[index].startswith("-")
            ):
                # `flock <file> <cmd>` — the FIRST operand is the lock FILE
                # and the REST is the command: the file is NOT the payload.
                # It is STILL CHECKED as a command position, though: a TEXT
                # tripwire cannot know what a file is named, and the house
                # pins `flock -n systemd-run true` as refused (the file's
                # name is the only thing that can be a mint there).
                operand = tokens[index]
                positions.append(operand)
                positions.extend(
                    _payload_positions(tokens, index, depth, unscanned)
                )
                index += 1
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
        return _root_scan_du_paths(args)
    return _root_scan_search_paths(base, args)


def _root_scan_du_paths(args: List[str]) -> List[str]:
    """The PATH operands of a ``du`` argv.

    ``du`` takes NO PATTERN and recurses BY DEFAULT, so EVERY non-option
    operand is a path — the ROOT operand alone is the offence (the same
    rule as ``rg`` / ``ag`` / ``find``).  An option whose value is a
    SEPARATE token (``-d 1``, ``--max-depth 1``, ``--exclude PAT``,
    ``--exclude-from FILE``) consumes that token so it is never mistaken
    for a path; an option written ``--max-depth=1`` carries its own value
    and consumes nothing.

    **The ROOT SET STAYS ``/`` ONLY.**  ``/proc`` and ``/sys`` are NOT
    refused (the operator settled it: the port_holder's own
    ``/proc/*/fd`` walk must stay legal), so ``du -sh /proc/1234/fd``
    is ALLOWED.  A TARGETED path is allowed whatever the flags:
    ``du -shx /home/nea/x`` is ALLOWED while ``du -sh /`` is REFUSED —
    the alternative the refusal names is a TARGETED path, not a flag.
    """
    paths: List[str] = []
    skip_next = False
    for token in args:
        if skip_next:
            skip_next = False
            continue
        if token.startswith("--"):
            name, has_value, _value = token.partition("=")
            if not has_value and name in _DU_VALUE_LONGS:
                skip_next = True
            continue
        if token.startswith("-") and len(token) > 1:
            cluster = token[1:]
            for offset, letter in enumerate(cluster):
                if letter in _DU_VALUE_SHORTS:
                    # ``-d 1`` (the value is the NEXT token) or ``-d1``
                    # (the value is inside this token).
                    skip_next = offset + 1 == len(cluster)
                    break
            continue
        paths.append(token)
    return paths


def _root_scan_segment_offends(base: str, args: List[str]) -> bool:
    """Does this search-tool argv name the ROOT as a RECURSIVE search root?

    grep needs an explicit recursion flag; rg / ag / find traverse by
    default (F1 — operator ruling: REFUSE root-wide scans).
    """
    if base == "grep":
        recursive, paths = _root_scan_grep_argv(args)
        if not recursive:
            return False
    else:
        paths = _root_scan_path_operands(base, args)
    return any(_root_scan_normalise_root(t) == "/" for t in paths)


def _root_fs_scan_at(tokens: List[str], position: int, depth: int) -> tuple:
    """``(offending segment text, offending tool)`` for a COMMAND position.

    The position's own tool is checked and the payload it carries is
    CHASED — an interpreter's ``-c``, an ``eval``'s argument, a RUNNER's
    ``-c`` command string, a ``flock -c`` command string and an ARGV
    tail (``flock <file> <cmd>``, ``runuser <user> <cmd>``).

    **Iteration 005.**  The candidate chase goes through THIS helper, so
    a candidate behind an UNKNOWN flag is chased through EXACTLY the same
    classes a payload that follows a KNOWN wrapper is chased through —
    the runners and the lock file included.
    """
    base = _tripwire_basename(tokens[position])
    if base in _ROOT_FS_SCAN_TOOLS:
        if _root_scan_segment_offends(base, tokens[position + 1 :]):
            return " ".join(tokens), base
        return "", ""
    if depth >= TRIPWIRE_MAX_DEPTH:
        # the depth cap is the detector's documented GLOBAL limit
        return "", ""
    script, argv = _payload_context(tokens, position)
    if script:
        for piece in shell_segments(script):
            off, tool = _segment_root_fs_scan(_shell_tokens(piece), depth + 1)
            if off:
                return off, tool
        return "", ""
    if argv:
        # an ARGV tail — chased in BOTH views (the argv and the shell's
        # words).
        for _text, words in _argv_views(argv):
            off, tool = _segment_root_fs_scan(words, depth + 1)
            if off:
                return off, tool
        return "", ""
    return "", ""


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
        wrapper_index = i
        if (
            base in TRIPWIRE_COMMAND_STRING_RUNNERS
            and _command_string_runner_script(tokens, i + 1)
        ):
            # The runner carries a `-c` COMMAND STRING — handled on the main
            # path below.  WITHOUT one its tail is an ARGV and the wrapper
            # run continues, so its command position is still scanned.
            break
        if base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS:
            # `flock -c '<cmd>'` — the option's value is a COMMAND STRING
            # run by a shell: recurse into it, exactly like the runner's
            # `-c` is chased on the main path below.
            script = (
                _operand_wrapper_command_string(tokens, wrapper_index)
                if depth < TRIPWIRE_MAX_DEPTH
                else None
            )
            if script:
                for piece in shell_segments(script):
                    off, tool = _segment_root_fs_scan(
                        _shell_tokens(piece), depth + 1
                    )
                    if off:
                        return off, tool
                break
        i, extra_positions = _skip_wrapper_args_with_positions(tokens, i + 1, base)
        candidates.extend((position, tokens[position]) for position in extra_positions)
        if base in TRIPWIRE_COMMAND_STRING_RUNNERS:
            # `runuser root <cmd>` — the bare USER word is consumed and the
            # COMMAND LINE behind it is chased (the main path below does
            # the same for a runner that is not behind a wrapper).
            tail = _runner_tail(tokens, wrapper_index)
            if tail:
                for _text, words in _argv_views(tail):
                    off, tool = _segment_root_fs_scan(words, depth + 1)
                    if off:
                        return off, tool
                break
        if (
            base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS
            and i < n
            and not tokens[i].startswith("-")
        ):
            # `flock <file> <cmd>` — the FIRST operand is the lock FILE and
            # the REST is the command.  The file is STILL CHECKED as a
            # command position (a text tripwire cannot know what a file is
            # named), and the scan continues past it to the command.
            operand_base = _tripwire_basename(tokens[i])
            if operand_base in _ROOT_FS_SCAN_TOOLS:
                if _root_scan_segment_offends(operand_base, tokens[i + 1 :]):
                    return " ".join(tokens), operand_base
            else:
                if operand_base in TRIPWIRE_INTERPRETER_TOKENS:
                    operand_script = _interpreter_script(tokens, i + 1)
                elif operand_base == "eval":
                    operand_script = tokens[i + 1] if i + 1 < n else None
                else:
                    operand_script = None
                if operand_script and depth < TRIPWIRE_MAX_DEPTH:
                    for piece in shell_segments(operand_script):
                        off, tool = _segment_root_fs_scan(
                            _shell_tokens(piece), depth + 1
                        )
                        if off:
                            return off, tool
            i += 1
    for position, token in candidates:
        # A candidate is a PAYLOAD position: CHASE it — through the SAME
        # classes a payload that follows a KNOWN wrapper is chased through
        # (the interpreters, the `eval`, the RUNNERS' command string and
        # the LOCK FILE's command).  The F1 closure — a candidate is
        # chased, not merely listed as one command word.
        off, tool = _root_fs_scan_at(tokens, position, depth)
        if off:
            return off, tool
    if i >= n:
        return "", ""
    base = _tripwire_basename(tokens[i])
    # Interpreter -c scripts / eval arguments / a `su`/`runuser` command
    # string / a `flock -c` command string: recurse into the script's
    # segments.
    if base in TRIPWIRE_INTERPRETER_TOKENS:
        script = _interpreter_script(tokens, i + 1)
    elif base == "eval":
        script = tokens[i + 1] if i + 1 < n else None
    elif base in TRIPWIRE_COMMAND_STRING_RUNNERS:
        script = _command_string_runner_script(tokens, i + 1)
    elif base in TRIPWIRE_OPERAND_PREFIX_WRAPPERS:
        script = _operand_wrapper_command_string(tokens, i)
    else:
        script = None
    if script and depth < TRIPWIRE_MAX_DEPTH:
        for piece in shell_segments(script):
            off, tool = _segment_root_fs_scan(_shell_tokens(piece), depth + 1)
            if off:
                return off, tool
    if base in TRIPWIRE_COMMAND_STRING_RUNNERS and not script:
        # `runuser root <cmd>` / `su root <cmd>` — the bare USER word is
        # consumed and the COMMAND LINE behind it is chased.
        tail = _runner_tail(tokens, i)
        if tail:
            for _text, words in _argv_views(tail):
                off, tool = _segment_root_fs_scan(words, depth + 1)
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
        containment=containment_label(getattr(enforcer, "name", "unknown")),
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
