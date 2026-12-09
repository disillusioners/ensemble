"""PURE intent detection for agent-issued git commands (ephemeral-split Phase 1).

NO I/O lives in this module.  It lexes a command into EXECUTION-POSITION
segments and reports what the command WOULD do.  The I/O half (index
verification + manifest resolution) lives in
``daemon/services/ephemeral_leak_gate.py`` — design.md §3.4 mandates the
two-part split:

    (i)  pure intent detection (no I/O, unit-testable) — this module;
    (ii) the I/O check (index + manifest classification) —
         ``daemon/services/ephemeral_leak_gate.py``.

Detection discipline (design.md §3.4: "Intent detection must be
structural, never a raw substring test"): a git verb is detected only in
an EXECUTION POSITION.  A prose mention, a quoted argument, a shell
comment or a heredoc body that is DATA never triggers.  This is the
2026-11-18 triple-outage discipline of ``daemon/tools/_systemctl_guard.py``.

Nothing here touches the filesystem, the network or a subprocess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

__all__ = [
    "GitCall",
    "GitIntent",
    "detect_intent",
    "is_commit_intent",
    "COMMIT_INTENT_VERBS",
    "PLUMBING_VERBS",
    "INERT_SUBCOMMANDS",
]


# ── vocabulary ──────────────────────────────────────────────────────────────

#: Interpreters whose stdin/-c payload is a SCRIPT (executed), not data.
SHELL_INTERPRETERS = frozenset({
    "sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "busybox",
})

#: Transparent wrappers peeled before the command word is read.
COMMAND_WRAPPERS = frozenset({
    "sudo", "doas", "command", "nohup", "time", "nice", "ionice", "stdbuf",
    "timeout", "busybox", "builtin",
})

#: Verbs that PRODUCE or PUBLISH a commit (the commit-intent family).
COMMIT_INTENT_VERBS = frozenset({
    "commit", "merge", "cherry-pick", "revert", "rebase", "pull", "am", "push",
})

#: Plumbing verbs that write an object/commit with no reviewable message.
PLUMBING_VERBS = frozenset({"fast-import", "commit-tree"})

#: B2/B3 — the ASSIGNMENT-BEARING-BUILTIN CLASS.  Any builtin whose
#: non-flag words carry ``NAME=value`` assignments that are applied to the
#: process environment.  ``export`` is the POSIX spelling; ``declare`` /
#: ``typeset`` are the bash/ksh spellings (``typeset`` IS ``declare``);
#: ``local`` and ``readonly`` both accept ``NAME=value`` words (and both
#: can export via ``-x``).  ``let`` is ARITHMETIC, not assignment-bearing —
#: it is NOT in the class (``let GIT_INDEX_FILE=x`` does not set env).
#: The class is checked WITH OR WITHOUT flags (``-x``, ``-g``); ``-p`` is
#: EXCLUDED — with it the builtin only PRINTS and never assigns.
ASSIGNMENT_BEARING_BUILTINS = frozenset({
    "export", "declare", "typeset", "local", "readonly",
})

#: The four repository-redirect keys (hole 13 + X1 + the env -S family).
_REDIRECT_KEYS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY")

#: Verbs that mutate the INDEX (the settled-index rule's family).
#: ``update-index`` and ``read-tree`` are here for the SAME reason as
#: ``add``: they stage paths, and a staged `.ephemeral/` path is a leak
#: even when no commit verb is in the same command (tester F2).
INDEX_MUTATING_VERBS = frozenset({
    "add", "rm", "mv", "update-index", "reset", "read-tree",
})

#: Verbs whose incoming range is classified (``git diff --name-status``).
MERGE_RANGE_VERBS = frozenset({"merge", "cherry-pick", "revert", "rebase"})

#: Commands whose ARGUMENTS ARE EXECUTED — a script, a command line, or a
#: payload the shell runs on the agent's behalf.  A commit intent hidden in
#: one of these is still a commit intent: the payload is re-lexed and scanned
#: (design.md §2.8(a) names ``bash -c``, ``sh -c``, ``eval``, ``xargs``,
#: ``find -exec`` and ``parallel`` as wrappers to peel).
SCRIPT_BEARING_COMMANDS = frozenset({
    "bash", "sh", "zsh", "ksh", "dash", "ash", "eval", "exec",
    "xargs", "parallel", "find", "watch",
})

#: ``timeout``'s duration operand (a number with an optional unit suffix).
_DURATION_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?[smhd]?$")

#: Each transparent wrapper's OWN option words: (options taking a VALUE,
#: options standing alone).  A wrapper's options are consumed so the
#: COMMAND WORD is reached — ``timeout 60 git commit`` and ``env -u FOO git
#: commit`` must both reduce to ``git commit``.
_WRAPPER_OPTION_SPECS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "env": (
        frozenset({"-u", "--unset", "-C", "--chdir", "-S", "--split-string"}),
        frozenset({"-i", "--ignore-environment", "--null", "-0"}),
    ),
    "timeout": (
        frozenset({"-s", "--signal", "-k", "--kill-after"}),
        frozenset({"--foreground", "--preserve-status", "--verbose"}),
    ),
    "busybox": (frozenset(), frozenset()),
    "nice": (frozenset({"-n", "--adjustment"}), frozenset()),
    "ionice": (frozenset({"-c", "-n", "-p"}), frozenset()),
    "stdbuf": (frozenset({"-i", "-o", "-e"}), frozenset()),
    "sudo": (
        frozenset({
            "-u", "--user", "-g", "--group", "-p", "--prompt", "-C", "--close-from",
            "-D", "--chdir", "-r", "--role", "-t", "--type",
        }),
        frozenset({"-E", "-H", "-K", "-k", "-n", "-N", "-S", "-s", "-b", "-i", "-l", "-v"}),
    ),
    "doas": (frozenset({"-u", "-C"}), frozenset({"-n", "-L"})),
    "nohup": (frozenset(), frozenset()),
    "command": (frozenset(), frozenset({"-p"})),
    "time": (frozenset(), frozenset({"-p"})),
    # B2/B3: ``builtin export GIT_INDEX_FILE=...`` runs the BUILTIN — the
    # wrapper itself takes no options (``builtin`` names no -p).
    "builtin": (frozenset(), frozenset()),
}

#: Read-only verbs — the inert allowlist.  A command built ONLY from
#: these pays nothing (no index check, no timing cost).
INERT_SUBCOMMANDS = frozenset({
    "status", "log", "diff", "show", "ls-files", "ls-tree", "rev-parse",
    "cat-file", "describe", "blame", "grep", "branch", "remote", "fetch",
    "config", "shortlog", "whatchanged", "diff-tree", "diff-index",
    "ls-remote", "check-ignore", "check-attr", "var", "help", "annotate",
    "reflog", "count-objects", "verify-commit", "verify-tag", "name-rev",
})

#: Flags that consume the FOLLOWING argument (never a path).
_VALUE_FLAGS = frozenset({
    "-m", "--message", "-F", "--file", "--author", "--date", "--cleanup",
    "--trailer", "-s", "--strategy", "-X", "--strategy-option", "-S",
    "--gpg-sign", "-t", "--template", "--onto", "--exec", "--rebase-merges",
    "--source", "--conflict", "--orphan", "--branch", "-b", "-u",
    "--set-upstream", "--repo", "--receive-pack", "--push-option", "-o",
    "--into-name", "--pathspec-from-file", "--exclude", "--include",
    "--directory", "--whitespace", "--index-version", "--chmod",
    "--index-info", "--gpg-sign-key", "--strategy-option", "--prefix",
})

_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HEREDOC_WORD_RE = re.compile(r"^<<-?\s*(?:'([A-Za-z_][A-Za-z0-9_]*)'|\"([A-Za-z_][A-Za-z0-9_]*)\"|([A-Za-z_][A-Za-z0-9_]*))$")
_HEREDOC_SCAN_RE = re.compile(
    r"(?:(?<=^)|(?<=[\s;&|()]))<<(-?)[ \t]*"
    r"(?:'([A-Za-z_][A-Za-z0-9_]*)'|\"([A-Za-z_][A-Za-z0-9_]*)\"|([A-Za-z_][A-Za-z0-9_]*))"
    r"[ \t]*(?=\n|$)"
)
#: The nesting cap for re-lexed script payloads (a shell inside a shell).
#: Raised 3 → 6 by C1: the house's own `bash -lc` wrappers nest deeper than
#: three, and a cap that is hit too early is a BYPASS, not a limit.
_MAX_SCRIPT_DEPTH = 6


# ── data shapes ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class GitCall:
    """One ``git`` invocation found in an EXECUTION position."""

    subcommand: str
    args: tuple[str, ...] = ()
    cwd: str | None = None
    git_dir: str | None = None
    work_tree: str | None = None
    index_file: str | None = None
    paths: tuple[str, ...] = ()
    flags: frozenset[str] = frozenset()
    operand: str | None = None
    index_mutating: bool = False
    commit_intent: bool = False
    force: bool = False
    commit_all: bool = False
    commit_only: bool = False
    amend: bool = False
    message_from_stdin: bool = False


@dataclass(frozen=True)
class GitIntent:
    """The aggregate intent of one command (string form or argv form)."""

    calls: tuple[GitCall, ...] = ()
    commit_verbs: tuple[str, ...] = ()
    index_mutating: bool = False
    plumbing: bool = False
    is_pull: bool = False
    env_redirect: bool = False
    cwd: str | None = None
    unresolvable_cd: bool = False
    ephemeral_paths: tuple[str, ...] = ()
    agents_paths: tuple[str, ...] = ()
    force_add_ephemeral: bool = False
    add_under_agents: bool = False
    inert_only: bool = False

    @property
    def has_git(self) -> bool:
        return bool(self.calls)

    @property
    def has_commit_intent(self) -> bool:
        return bool(self.commit_verbs)


# ── lexing ──────────────────────────────────────────────────────────────────


def _lex(text: str) -> list[list[str]]:
    """Split a command string into EXECUTION-POSITION segments of words.

    Quote-aware (single/double), comment-aware (``#`` at a word start),
    separator-aware (``;``, ``&``, ``|``, newline, ``()``).  A quoted
    string is ONE word: its content is never re-lexed, so
    ``echo 'git commit -m x'`` yields ``["echo", "git commit -m x"]`` —
    the command word is ``echo``, never ``git``.
    """
    segments: list[list[str]] = []
    words: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(text)

    def end_word() -> None:
        if cur:
            words.append("".join(cur))
            cur.clear()

    def end_segment() -> None:
        nonlocal words
        end_word()
        if words:
            segments.append(list(words))
            words = []

    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            # A backslash-newline is a LINE CONTINUATION: it emits NOTHING
            # (C1) — the next line's word continues the current command.
            if text[i + 1] == "\n":
                i += 2
                continue
            if text[i + 1] == "\r" and i + 2 < n and text[i + 2] == "\n":
                i += 3
                continue
            cur.append(text[i + 1])
            i += 2
            continue
        if ch == "$" and not cur and text[i:i + 2] == "$(":
            # NEW-C1: a command substitution is ONE word (``$(which git)``),
            # exactly as the shell treats it — the lexer's whitespace split
            # used to tear it into ``$(which`` + ``git)``.
            depth = 0
            j = i + 1
            while j < n:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if j < n:
                cur.append(text[i:j + 1])
                i = j + 1
                continue
        if ch == "`" and not cur:
            # NEW-C1: a backtick substitution is ONE word (``\`which git\```).
            j = text.find("`", i + 1)
            if j < 0:
                cur.append(text[i:])
                i = n
            else:
                cur.append(text[i:j + 1])
                i = j + 1
            continue
        if ch == "'":
            j = text.find("'", i + 1)
            if j < 0:
                cur.append(text[i + 1:])
                i = n
            else:
                cur.append(text[i + 1:j])
                i = j + 1
            continue
        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n and text[i] != '"':
                c2 = text[i]
                if c2 == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                buf.append(c2)
                i += 1
            cur.append("".join(buf))
            i = i + 1 if i < n else n
            continue
        if ch == "#" and not cur:
            # A comment runs to the end of the line — never scanned.
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch in " \t\r":
            end_word()
            i += 1
            continue
        if ch == "\n" or ch in ";&|()":
            end_segment()
            i += 1
            continue
        cur.append(ch)
        i += 1
    end_segment()
    return segments


def _heredoc_bodies(text: str) -> dict[str, str]:
    """Map heredoc delimiter -> body text (DATA unless a shell runs it)."""
    bodies: dict[str, str] = {}
    for m in _HEREDOC_SCAN_RE.finditer(text):
        delim = m.group(2) or m.group(3) or m.group(4)
        if not delim or delim in bodies:
            continue
        nl = text.find("\n", m.end())
        if nl < 0:
            continue
        body_start = nl + 1
        pos = body_start
        end = len(text)
        strip = bool(m.group(1))
        while pos <= len(text):
            line_end = text.find("\n", pos)
            if line_end < 0:
                line_end = len(text)
            line = text[pos:line_end]
            if (line.strip() if strip else line) == delim:
                end = pos
                break
            pos = line_end + 1
        bodies[delim] = text[body_start:end]
    return bodies


def _mask_heredoc_bodies(text: str, bodies: dict[str, str]) -> str:
    """Blank out heredoc bodies so the lexer never sees them as commands."""
    if not bodies:
        return text
    masked = text
    for delim, body in bodies.items():
        if not body:
            continue
        # The body is the text between the operator's line and the
        # delimiter line; blank it while keeping the line structure.
        idx = masked.find(body)
        if idx < 0:
            continue
        masked = masked[:idx] + ("\n" * body.count("\n")) + masked[idx + len(body):]
    return masked


# ── argument parsing ────────────────────────────────────────────────────────


def _split_assignments(words: list[str]) -> tuple[dict[str, str], list[str]]:
    """Peel leading ``VAR=value`` assignments off a segment."""
    env: dict[str, str] = {}
    i = 0
    while i < len(words):
        if words[i] == "--":
            # FINAL-FIX BLOCKER 2: GNU env keeps applying NAME=VALUE after
            # '--', so the terminator does NOT stop the peel (it is
            # consumed) — the assignments after it are still assignments.
            i += 1
            continue
        if _ASSIGNMENT_RE.match(words[i]):
            name, _, value = words[i].partition("=")
            env[name] = value
            i += 1
            continue
        break
    return env, words[i:]


def _env_split_string(words: list[str]) -> tuple[list[str], list[str]] | None:
    """Split an ``env -S`` / ``--split-string`` invocation.

    Returns ``(split_words, remaining_words)`` — the words the split string
    contributes and the words ``env`` appends after it — or ``None`` when
    the segment is not an ``env -S`` invocation.

    ``env -S GIT_INDEX_FILE=altidx git commit -m z`` runs the command
    ``GIT_INDEX_FILE=altidx git commit -m z`` (the split string REPLACES
    the command line and the remaining argv is appended).  The assignment
    inside the split string is a repository redirect (X1/env-S), so the
    words must be INLINED into the command — a payload scan alone never
    sees the command word.
    """
    if not words or words[0] != "env":
        return None
    i = 1
    value: str | None = None
    while i < len(words):
        w = words[i]
        if w in ("-S", "--split-string"):
            if i + 1 < len(words):
                value = words[i + 1]
                i += 2
                continue
            break
        if w.startswith("--split-string="):
            value = w.split("=", 1)[1]
            i += 1
            continue
        if _ASSIGNMENT_RE.match(w) or w in ("-u", "--unset", "-C", "--chdir"):
            i += 2 if w in ("-u", "--unset", "-C", "--chdir") else 1
            continue
        if w in ("-i", "--ignore-environment", "--null", "-0"):
            i += 1
            continue
        break
    if value is None:
        return None
    split_words = [w for seg in _lex(str(value)) for w in seg]
    return split_words, list(words[i:])


def _basename(word: str) -> str:
    """The command word's basename (``/usr/bin/git`` -> ``git``)."""
    return str(word or "").rsplit("/", 1)[-1]


def _first_word_substitution(word: str) -> str | None:
    """The payload of a FIRST-word command substitution.

    ``$(which git) commit -m z`` — the shell expands the substitution to
    the git binary's path, so the invocation IS git.  Returns the payload
    (``which git``) or None when the word is not a substitution.

    The match does not require the word to END with the closing paren (a
    balanced scan finds it); whether the RESULT is exactly the binary is
    decided by :func:`_substitution_result_is_git`.
    """
    text = str(word or "")
    if text.startswith("$("):
        depth = 0
        for j, ch in enumerate(text[1:], start=1):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[2:j] if len(text) > 3 else None
        return None
    if text.startswith("`") and text.endswith("`") and len(text) >= 3:
        return text[1:-1]
    return None


def _substitution_result_is_git(word: str, payload: str) -> bool:
    """True when the substitution's EXPANDED RESULT is the git binary.

    The shell concatenates the expansion with whatever follows it in the
    word, so the result is ``<expansion><suffix>``:

    * no suffix — the result is the expansion itself; it is the binary
      when the payload names ``git`` (``$(which git)``);
    * the suffix is EXACTLY ``git`` — the expansion is a directory-ish
      path (``$(echo /usr/bin/)git``) and the result IS the binary;
    * any other suffix (``$(which git)-wrapper``) — the result is a
      DIFFERENT binary and is NOT a git invocation.
    """
    text = str(word or "")
    if text.startswith("$("):
        depth = 0
        end = -1
        for j, ch in enumerate(text[1:], start=1):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = j
                    break
        if end < 0:
            return False
        suffix = text[end + 1:]
    elif text.startswith("`") and text.endswith("`"):
        suffix = ""
    else:
        return False
    if not suffix:
        return _payload_names_git(payload)
    return _basename(suffix) == "git" and bool(suffix)


def _payload_names_git(payload: str) -> bool:
    """True when the substitution's payload names the git binary.

    ``which git`` / ``command -v git`` / ``type -P git`` / ``/usr/bin/git``
    all resolve to the binary; the payload is scanned for a token whose
    BASENAME is ``git``.
    """
    for token in re.split(r"[\s;|&]+", str(payload or "")):
        token = token.strip("\"'")
        if token and _basename(token) == "git":
            return True
    return False


def _env_assignments(words: list[str]) -> dict[str, str]:
    """The ``VAR=value`` assignments the ``env`` wrapper carries.

    ``env GIT_INDEX_FILE=x git commit -m z`` — the assignment lives INSIDE
    the env wrapper, so the leading-assignment reader never saw it and the
    redirect was invisible (the round-4 C2 addition).
    """
    out: dict[str, str] = {}
    if not words or _basename(words[0]) != "env":
        return out
    i = 1
    while i < len(words):
        w = words[i]
        # FINAL FIX: GNU env still applies NAME=VALUE assignments AFTER
        # '--' (measured: `env -- FOO=bar bash -c 'echo $FOO'` => bar), so
        # the assignments after the terminator are CONTINUED, not dropped.
        if w == "--":
            i += 1
            continue
        if _ASSIGNMENT_RE.match(w):
            name, _, value = w.partition("=")
            out[name] = value
            i += 1
            continue
        if w in ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"):
            i += 2
            continue
        if w.startswith(("--unset=", "--chdir=", "--split-string=")):
            i += 1
            continue
        if (
            len(w) > 2
            and w[0] == "-"
            and w[1] in ("u", "C", "S")
            and not w.startswith("--")
        ):
            i += 1
            continue
        if w in ("-i", "--ignore-environment", "--null", "-0"):
            i += 1
            continue
        break
    return out


def _find_script_flag(rest: list[str]) -> int | None:
    """The index of the SCRIPT flag (``-c`` / ``--command``) in ``rest``.

    A SHORT-FLAG CLUSTER counts: ``bash -lc`` and ``sh -xc`` run a script
    exactly like ``bash -c`` — the cluster's ``c`` is the script flag (C1).
    """
    for i, w in enumerate(rest):
        if w in ("-c", "--command"):
            return i
        if w.startswith("-") and not w.startswith("--") and len(w) > 1 and "c" in w[1:]:
            return i
    return None


def _skip_xargs_options(rest: list[str]) -> int:
    """The index of the COMMAND in ``rest`` (xargs' own options skipped)."""
    value_opts = {
        "-n", "--max-args", "-I", "--replace", "-d", "--delimiter",
        "-P", "--max-procs", "-L", "--max-lines", "-a", "--arg-file",
        "-E", "--eof",
    }
    i = 0
    while i < len(rest):
        w = rest[i]
        if w in value_opts:
            i += 2
            continue
        if w.startswith("--") and "=" in w:
            i += 1
            continue
        if w.startswith("-") and len(w) > 1:
            i += 1
            continue
        break
    return i


def _script_payloads(words: list[str], cmd: str) -> list[str]:
    """The EXECUTED payload(s) of a script-bearing command word.

    ``eval``/``exec``/``xargs``/``find -exec``/``parallel``/``watch`` all
    RUN something on the agent's behalf — the payload is re-lexed and
    scanned, so a commit intent hidden in one of them is still detected
    (C1).  A shell's payload is handled by the caller (``-c`` + cluster).
    """
    rest = words[1:]
    payloads: list[str] = []
    if cmd in ("eval", "exec", "parallel", "watch"):
        if rest:
            payloads.append(" ".join(rest))
        return payloads
    if cmd == "xargs":
        idx = _skip_xargs_options(rest)
        if idx < len(rest):
            payloads.append(" ".join(rest[idx:]))
        return payloads
    if cmd == "find":
        for i, w in enumerate(rest):
            if w in ("-exec", "-execdir"):
                cut: list[str] = []
                for t in rest[i + 1:]:
                    if t in (";", "+"):
                        break
                    cut.append(t)
                if cut:
                    payloads.append(" ".join(cut))
                break
        return payloads
    return payloads


def _substitution_payloads(text: str) -> list[str]:
    """The EXECUTED payloads of ``$( )`` and backtick substitutions.

    A substitution RUNS its content — but only when it is NOT inside a
    single-quoted string (single quotes make the body DATA).  Heredoc
    bodies are already blanked by the caller.
    """
    out: list[str] = []
    i = 0
    n = len(text)
    in_single = False
    while i < n:
        ch = text[i]
        if ch == "'" and not in_single:
            # skip the whole single-quoted string (it is data)
            j = text.find("'", i + 1)
            if j < 0:
                break
            i = j + 1
            continue
        if ch == "`":
            j = text.find("`", i + 1)
            if j < 0:
                break
            out.append(text[i + 1:j])
            i = j + 1
            continue
        if ch == "$" and i + 1 < n and text[i + 1] == "(":
            depth = 0
            j = i + 1
            while j < n:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            out.append(text[i + 2:j])
            i = j + 1
            continue
        i += 1
    return out


def _peel_wrappers(words: list[str]) -> list[str]:
    """Peel transparent wrappers (``sudo``, ``env``, ``timeout``, ...) off a segment.

    A wrapper's OWN option words are consumed — the wrapper's options are not
    the command, and stopping at them let ``timeout 60 git commit -m x`` and
    ``env -u FOO git commit -m x`` sail past the guard entirely (C1).  The
    peel consumes:

      * ``env`` — ``-u VAR`` / ``--unset=VAR`` / ``-i`` / ``-C DIR`` /
        ``-S STR`` and ``VAR=value`` assignments;
      * ``timeout`` — its options (``-s``/``-k``/``--signal=``…) and the
        DURATION operand;
      * ``nice -n N`` / ``ionice -c N`` / ``stdbuf -o0`` / ``sudo -u USER``
        / ``doas -u USER`` — their own option words;
      * ``nohup`` / ``command`` / ``time`` — no options.

    The peel stops at the first word that is not a wrapper (or a wrapper's
    option) — the COMMAND WORD is then analysed as usual.
    """
    i = 0
    while i < len(words):
        word = words[i]
        # NEW-C1: the wrapper names are matched by BASENAME too
        # (``/usr/bin/env -- git commit`` is the same wrapper).
        word_base = _basename(word)
        if word_base == "env":
            i += 1
            while i < len(words):
                w = words[i]
                # NEW-C3: ``--`` is the TERMINATOR — everything after it is
                # the command (``env -- git commit -m x``).
                if w == "--":
                    i += 1
                    break
                if _ASSIGNMENT_RE.match(w):
                    i += 1
                    continue
                if w in ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"):
                    i += 2
                    continue
                if w.startswith(("--unset=", "--chdir=", "--split-string=")):
                    i += 1
                    continue
                # NEW-C3: the ATTACHED short forms (``-uFOO``, ``-CDIR``,
                # ``-SSTR``) carry their value inside the option word.
                if (
                    len(w) > 2
                    and w[0] == "-"
                    and w[1] in ("u", "C", "S")
                    and not w.startswith("--")
                ):
                    i += 1
                    continue
                if w in ("-i", "--ignore-environment", "--null", "-0"):
                    i += 1
                    continue
                break
            continue
        if word_base == "timeout":
            i += 1
            while i < len(words) and words[i].startswith("-"):
                w = words[i]
                if w in ("-s", "--signal", "-k", "--kill-after"):
                    i += 2
                    continue
                if w.startswith(("--signal=", "--kill-after=")):
                    i += 1
                    continue
                i += 1
            if i < len(words) and _DURATION_RE.match(words[i]):
                i += 1  # the duration operand
            continue
        if word_base in COMMAND_WRAPPERS:
            spec = _WRAPPER_OPTION_SPECS.get(word_base)
            i += 1
            if spec:
                value_opts, flag_opts = spec
                while i < len(words):
                    w = words[i]
                    if w == "--":
                        i += 1
                        break
                    if w in value_opts:
                        i += 2
                        continue
                    if w in flag_opts:
                        i += 1
                        continue
                    attached = False
                    for opt in value_opts:
                        if (len(opt) == 2 and opt.startswith("-") and not opt.startswith("--")
                                and w.startswith(opt) and len(w) > len(opt)):
                            attached = True
                            break
                    if attached:
                        i += 1
                        continue
                    if w.startswith("-") and "=" in w:
                        i += 1
                        continue
                    break
            continue
        break
    return words[i:]


def _record_alias(aliases: dict[str, str], spec: str) -> None:
    """Record a ``-c alias.NAME=COMMAND`` config override."""
    name, _, command = spec.partition("=")
    if not name.startswith("alias.") or not command:
        return
    aliases[name[len("alias."):]] = command


def _parse_git_args(args: list[str], base_cwd: str | None) -> tuple[GitCall | None, dict[str, str]]:
    """Parse the words after ``git`` into a :class:`GitCall`.

    Returns ``(call, aliases)``.  ``call`` is ``None`` when the words do
    not name a git subcommand (``git`` alone, ``git --version``).
    """
    git_dir = work_tree = index_file = None
    cd_dir: str | None = None
    aliases: dict[str, str] = {}
    i = 0
    n = len(args)
    while i < n:
        word = args[i]
        if word == "-C":
            if i + 1 < n:
                cd_dir = args[i + 1]
                i += 2
                continue
            i += 1
            continue
        if word.startswith("-C") and len(word) > 2:
            cd_dir = word[2:]
            i += 1
            continue
        if word == "--git-dir":
            if i + 1 < n:
                git_dir = args[i + 1]
                i += 2
                continue
            i += 1
            continue
        if word.startswith("--git-dir="):
            git_dir = word.split("=", 1)[1]
            i += 1
            continue
        if word == "--work-tree":
            if i + 1 < n:
                work_tree = args[i + 1]
                i += 2
                continue
            i += 1
            continue
        if word.startswith("--work-tree="):
            work_tree = word.split("=", 1)[1]
            i += 1
            continue
        if word == "--namespace" or word == "--exec-path":
            i += 2
            continue
        if word == "-c":
            if i + 1 < n:
                _record_alias(aliases, args[i + 1])
                i += 2
                continue
            i += 1
            continue
        if word.startswith("-c") and len(word) > 2:
            _record_alias(aliases, word[2:])
            i += 1
            continue
        if word.startswith("-"):
            i += 1
            continue
        break
    if i >= n:
        return None, aliases

    subcommand = args[i]
    rest = list(args[i + 1:])
    if subcommand in aliases:
        expanded = aliases[subcommand].split()
        if expanded:
            # A shell alias whose body starts with `!` is the HISTORY form
            # (`alias.x='!git commit -m x'`) — the `!` is not the command
            # word, it is the history-expansion marker (C1).
            head = expanded[0]
            if head.startswith("!"):
                head = head[1:]
                expanded = ([head] if head else []) + expanded[1:]
                # A history-style alias body is a FULL command line
                # (`alias.x='!git commit -m x'`) — the leading `git` is
                # implied by the alias invocation, so it is dropped (C1).
                if expanded and expanded[0] == "git":
                    expanded = expanded[1:]
            subcommand = expanded[0] if expanded else head
            rest = expanded[1:] + rest

    call = _analyze_subcommand(subcommand, rest)
    call = replace(
        call,
        git_dir=git_dir,
        work_tree=work_tree,
        index_file=index_file,
        cwd=_join_path(base_cwd, cd_dir) if cd_dir else base_cwd,
    )
    return call, aliases


def _analyze_subcommand(subcommand: str, args: list[str]) -> GitCall:
    """Classify one git subcommand invocation."""
    flags: set[str] = set()
    paths: list[str] = []
    operand: str | None = None
    force = False
    commit_all = False
    commit_only = False
    amend = False
    message_from_stdin = False
    after_ddash = False

    i = 0
    n = len(args)
    ddash_paths = False
    while i < n:
        word = args[i]
        if after_ddash:
            paths.append(word)
            ddash_paths = True
            i += 1
            continue
        if word == "--":
            after_ddash = True
            i += 1
            continue
        if word.startswith("-") and word != "-":
            flags.add(word)
            if word in ("-f", "--force"):
                force = True
            elif word in ("-a", "--all", "--include"):
                commit_all = True
            elif word in ("-o", "--only"):
                commit_only = True
                if i + 1 < n and not args[i + 1].startswith("-"):
                    paths.append(args[i + 1])
                    i += 2
                    continue
            elif word == "--amend":
                amend = True
            elif word in ("-F", "--file"):
                if i + 1 < n:
                    if args[i + 1] == "-":
                        message_from_stdin = True
                    i += 2
                    continue
            if word.startswith("--prefix="):
                # `git read-tree --prefix=<dir>` — the prefix IS a path (F2)
                if subcommand == "read-tree":
                    paths.append(word.split("=", 1)[1])
                i += 1
                continue
            if subcommand == "read-tree" and (word == "--prefix" or word.startswith("--prefix=")):
                val = word.split("=", 1)[1] if "=" in word else (args[i + 1] if i + 1 < n else None)
                if val is not None:
                    paths.append(val)
                i += 2 if "=" not in word else 1
                continue
            if subcommand == "update-index" and (word == "--cacheinfo" or word.startswith("--cacheinfo=")):
                if "=" in word:
                    val = word.split("=", 1)[1]
                    parts = val.split(",")
                    if len(parts) >= 3:
                        paths.append(parts[-1])
                    i += 1
                else:
                    # space form: mode sha path  OR  mode,sha,path
                    if i + 1 < n:
                        nxt = args[i + 1]
                        if "," in nxt:
                            parts = nxt.split(",")
                            if len(parts) >= 3:
                                paths.append(parts[-1])
                            i += 2
                        else:
                            # mode sha path (three operands)
                            if i + 4 <= n:
                                paths.append(args[i + 3])  # the path is 3rd
                            i += 4
                            continue
                continue
            if word in _VALUE_FLAGS and i + 1 < n:
                i += 2
                continue
            i += 1
            continue
        # a bare word: a path, or the operand
        if subcommand == "commit":
            paths.append(word)
        elif subcommand in ("add", "rm", "mv"):
            paths.append(word)
        elif subcommand == "update-index" and "--add" in flags:
            # `git update-index --add <path>` stages the path (F2)
            paths.append(word)
        elif subcommand == "read-tree":
            # `git read-tree --prefix <dir>` / `--prefix=<dir>` writes the
            # tree under <dir> (A17 space form).
            pass
        elif operand is None and subcommand in MERGE_RANGE_VERBS:
            operand = word
        i += 1

    # I5: `git commit -- <path>` commits THAT path — the delta to verify is
    # the pathspec, so the call is a pathspec commit (like `-o`).
    if subcommand == "commit" and ddash_paths:
        commit_only = True

    index_mutating = False
    if subcommand == "add" and (flags & {"--dry-run", "-n"}):
        # F8/over-refusal ruling: `git add --dry-run .ephemeral/x` stages
        # NOTHING — it is INERT, so it must not be refused (and it must
        # not contribute its paths as staged paths).
        index_mutating = False
        paths = []
    elif subcommand in INDEX_MUTATING_VERBS:
        index_mutating = True
    elif subcommand == "restore":
        index_mutating = "--staged" in flags
    elif subcommand == "checkout":
        index_mutating = "--" in args
    elif subcommand == "apply":
        index_mutating = bool(flags & {"--index", "--cached"})

    return GitCall(
        subcommand=subcommand,
        args=tuple(args),
        paths=tuple(paths),
        flags=frozenset(flags),
        operand=operand,
        index_mutating=index_mutating,
        commit_intent=subcommand in COMMIT_INTENT_VERBS or subcommand in PLUMBING_VERBS,
        force=force,
        commit_all=commit_all,
        commit_only=commit_only,
        amend=amend,
        message_from_stdin=message_from_stdin,
    )


def _join_path(base: str | None, target: str | None) -> str | None:
    """Join ``target`` onto ``base`` (absolute targets win)."""
    if not target:
        return base
    if target.startswith("/") or target.startswith("~"):
        return target
    if not base:
        return target
    return base.rstrip("/") + "/" + target


# ── path classification (string level — no filesystem) ───────────────────────


def _first_segment(path: str) -> str:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/")
    return normalized.split("/", 1)[0]


def _is_ephemeral_path(path: str) -> bool:
    return _first_segment(path) == ".ephemeral"


def _is_agents_path(path: str) -> bool:
    return _first_segment(path) == ".agents"


# ── the detector ────────────────────────────────────────────────────────────


def detect_intent(
    command,
    *,
    cwd: str | None = None,
    env=None,
    input=None,
    workdir: str | None = None,
    base_cwd: str | None = None,
    _depth: int = 0,
) -> GitIntent:
    """Detect the git intent of ``command`` — PURE (no I/O).

    Args:
        command: A shell command string, or an argv list (the bash
            tool's argv form — parsed as ONE invocation, no shell lexing).
        cwd: The tool call's cwd (fallback for the base directory).
        env: The tool call's env overlay — a ``GIT_*`` entry is a
            repository redirect (hole 13) and is reported, never followed.
        input: The tool call's stdin payload.  It is DATA unless a shell
            interpreter consumes it as its script.
        workdir: The tool call's workdir (wins over ``cwd``).
        base_cwd: The directory relative paths resolve against.

    Returns:
        A :class:`GitIntent`.
    """
    base = base_cwd or workdir or cwd
    env_redirect = False
    if isinstance(env, dict):
        env_redirect = any(
            key in env for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
        )

    calls: list[GitCall] = []
    ephemeral: list[str] = []
    agents: list[str] = []
    pending_payloads: list[str] = []
    commit_verbs: list[str] = []
    index_mutating = False
    plumbing = False
    is_pull = False
    force_add_ephemeral = False
    add_under_agents = False
    unresolvable_cd = False
    effective_cwd = base
    consumed_input = False

    if isinstance(command, (list, tuple)):
        segments = [[str(x) for x in command]]
        bodies: dict[str, str] = {}
    else:
        raw = str(command or "")
        bodies = _heredoc_bodies(raw)
        # The heredoc BODY is data — blank it before lexing so its lines
        # are never mistaken for commands.  It is scanned separately, and
        # only when a shell interpreter consumes it as its script.
        segments = _lex(_mask_heredoc_bodies(raw, bodies))

    for segment in segments:
        seg_env, words = _split_assignments(list(segment))
        # C2-ADDITION: the env WRAPPER's own assignments are part of the
        # command's environment (``env GIT_INDEX_FILE=x git commit``) —
        # they were invisible to the leading-assignment reader.
        _env_assigns = _env_assignments(words)
        if _env_assigns:
            seg_env.update(_env_assigns)
        # X1: an in-string GIT_* redirect (``GIT_INDEX_FILE=altidx git …``)
        # is a repository redirect exactly like the tool-call env overlay —
        # refuse it, never follow it.  (Hole 13 covers the overlay only.)
        if any(k in seg_env for k in (
            "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
            "GIT_OBJECT_DIRECTORY",
        )):
            env_redirect = True
        # env -S / --split-string: the split string REPLACES the command
        # line (the remaining argv is appended) — INLINE its words so the
        # command word and any leading GIT_* assignment are seen (X1/env-S).
        _split = _env_split_string(words)
        if _split is not None:
            _split_words, _rest = _split
            words = _split_words + _rest
            _a, words = _split_assignments(words)
            seg_env.update(_a)
            if any(
                k in seg_env for k in (
                    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                    "GIT_OBJECT_DIRECTORY",
                )
            ):
                env_redirect = True
        words = _peel_wrappers(words)
        # FINAL FIX: the peel can leave a leading ``VAR=value`` word (the
        # env branch consumes its own assignments but the shell would still
        # apply them) — peel it into the env set and re-test the redirect.
        _post, words = _split_assignments(words)
        if _post:
            seg_env.update(_post)
            if any(
                k in _post for k in (
                    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
                    "GIT_OBJECT_DIRECTORY",
                )
            ):
                env_redirect = True
        if not words:
            continue
        cmd = words[0]
        # B2/B3: the ASSIGNMENT-BEARING-BUILTIN CLASS — ``export`` was the
        # only modelled builtin; ``declare``/``typeset``/``local``/
        # ``readonly`` carry NAME=value words with or without flags
        # (``-x``, ``-g``) and apply them to the process environment, so
        # ``bash -c 'declare -x GIT_INDEX_FILE=<alt>; git commit -m z'``
        # was a tree-wipe hole.  ``-p`` EXCLUDES the builtin from the
        # class (with it the builtin only prints, never assigns).
        if _basename(cmd) in ASSIGNMENT_BEARING_BUILTINS:
            _print_only = any(
                w == "-p"
                or (w.startswith("-") and not w.startswith("--") and "p" in w[1:])
                for w in words[1:]
            )
            if not _print_only:
                for w in words[1:]:
                    if w.startswith("-"):
                        continue  # a flag word, never an assignment
                    if _ASSIGNMENT_RE.match(w):
                        name, _, value = w.partition("=")
                        seg_env[name] = value
            if any(k in seg_env for k in _REDIRECT_KEYS):
                env_redirect = True
        # NEW-C1: the command word is matched by BASENAME — an absolute
        # path (``/usr/bin/git commit -m z``) is the same invocation.
        cmd_base = _basename(cmd)
        # NEW-C1: a FIRST word that is a command substitution naming the
        # git binary (``$(which git) commit -m z``) IS a git invocation —
        # the shell expands it to the binary's path.
        _subst = _first_word_substitution(cmd)
        if _subst is not None and _substitution_result_is_git(cmd, _subst):
            cmd = "git"
            cmd_base = "git"

        if cmd == "cd":
            target = words[1] if len(words) > 1 else None
            if target is None or "$" in target:
                unresolvable_cd = True
            else:
                effective_cwd = _join_path(effective_cwd, target)
            continue

        if cmd_base == "git":
            call, _aliases = _parse_git_args(words[1:], effective_cwd)
            if call is None:
                continue
            if seg_env.get("GIT_DIR"):
                call = replace(call, git_dir=seg_env["GIT_DIR"])
            if seg_env.get("GIT_WORK_TREE"):
                call = replace(call, work_tree=seg_env["GIT_WORK_TREE"])
            if seg_env.get("GIT_INDEX_FILE"):
                call = replace(call, index_file=seg_env["GIT_INDEX_FILE"])
            calls.append(call)
            if call.cwd:
                effective_cwd = call.cwd
            continue

        if cmd_base in SHELL_INTERPRETERS or cmd_base in SCRIPT_BEARING_COMMANDS:
            # `bash -c <script>` (and a shell reading its script from
            # stdin) plus the script-bearing commands (`eval`, `xargs`,
            # `find -exec`, `parallel`, …): the payload is EXECUTED, so it
            # is scanned (C1).
            script = None
            rest = words[1:]
            if cmd_base in SHELL_INTERPRETERS:
                idx = _find_script_flag(rest)
                if idx is not None and idx + 1 < len(rest):
                    script = rest[idx + 1]
            else:
                for payload in _script_payloads(words, cmd_base):
                    pending_payloads.append(payload)
            heredoc_script = None
            for word in words[1:]:
                m = _HEREDOC_WORD_RE.match(word)
                if m and bodies:
                    delim = m.group(1) or m.group(2) or m.group(3)
                    if delim in bodies:
                        heredoc_script = bodies[delim]
                        break
            stdin_script = None
            if script is None and input is not None and not consumed_input:
                stdin_script = str(input)
                consumed_input = True
            for payload in (script, heredoc_script, stdin_script):
                if payload:
                    pending_payloads.append(payload)
            continue

    # The EXECUTED payloads of the raw text: ``$( )`` and backticks (C1).
    if isinstance(command, (list, tuple)):
        pass
    else:
        _masked_for_subs = _mask_heredoc_bodies(str(command or ""), bodies) if isinstance(command, str) else str(command or "")
        pending_payloads.extend(_substitution_payloads(_masked_for_subs))

    for payload in pending_payloads:
        if not payload:
            continue
        if _depth >= _MAX_SCRIPT_DEPTH:
            # A shell script nested deeper than the cap is not re-lexed (an
            # unbounded recursion is not a detector).  The cap is 6 (C1) —
            # the house's own `bash -lc` wrappers nest deeper than three.
            continue
        sub = detect_intent(
            payload,
            env=None,
            input=None,
            base_cwd=effective_cwd,
            _depth=_depth + 1,
        )
        # The merged CALLS are re-derived below (commit verbs, index
        # mutation, path classes) — only the lineage is carried here, so
        # nothing is counted twice.
        calls.extend(sub.calls)
        unresolvable_cd = unresolvable_cd or sub.unresolvable_cd
        # X1/env-S: a redirect discovered inside a re-lexed payload (an
        # `env -S` assignment string) MUST propagate to the parent — the
        # payload's own detection is otherwise lost.
        env_redirect = env_redirect or sub.env_redirect
        if sub.cwd:
            effective_cwd = sub.cwd

    for call in calls:
        if call.commit_intent:
            commit_verbs.append(call.subcommand)
            if call.subcommand in PLUMBING_VERBS:
                plumbing = True
            if call.subcommand == "pull":
                is_pull = True
        if call.index_mutating:
            index_mutating = True
        for path in call.paths:
            if _is_ephemeral_path(path):
                ephemeral.append(path)
                if call.subcommand == "add" and call.force:
                    force_add_ephemeral = True
            elif _is_agents_path(path):
                agents.append(path)
                if call.subcommand == "add":
                    add_under_agents = True

    inert_only = bool(calls) and all(
        call.subcommand in INERT_SUBCOMMANDS for call in calls
    )

    return GitIntent(
        calls=tuple(calls),
        commit_verbs=tuple(commit_verbs),
        index_mutating=index_mutating,
        plumbing=plumbing,
        is_pull=is_pull,
        env_redirect=env_redirect,
        cwd=effective_cwd,
        unresolvable_cd=unresolvable_cd,
        ephemeral_paths=tuple(dict.fromkeys(ephemeral)),
        agents_paths=tuple(dict.fromkeys(agents)),
        force_add_ephemeral=force_add_ephemeral,
        add_under_agents=add_under_agents,
        inert_only=inert_only,
    )


def is_commit_intent(text) -> bool:
    """True when ``text`` carries a git commit intent in an execution position."""
    return detect_intent(text).has_commit_intent
