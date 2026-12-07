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
})

#: Verbs that PRODUCE or PUBLISH a commit (the commit-intent family).
COMMIT_INTENT_VERBS = frozenset({
    "commit", "merge", "cherry-pick", "revert", "rebase", "pull", "am", "push",
})

#: Plumbing verbs that write an object/commit with no reviewable message.
PLUMBING_VERBS = frozenset({"fast-import", "commit-tree"})

#: Verbs that mutate the INDEX (the settled-index rule's family).
INDEX_MUTATING_VERBS = frozenset({
    "add", "rm", "mv", "update-index", "reset",
})

#: Verbs whose incoming range is classified (``git diff --name-status``).
MERGE_RANGE_VERBS = frozenset({"merge", "cherry-pick", "revert", "rebase"})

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
    "--index-info", "--gpg-sign-key", "--strategy-option",
})

_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HEREDOC_WORD_RE = re.compile(r"^<<-?\s*(?:'([A-Za-z_][A-Za-z0-9_]*)'|\"([A-Za-z_][A-Za-z0-9_]*)\"|([A-Za-z_][A-Za-z0-9_]*))$")
_HEREDOC_SCAN_RE = re.compile(
    r"(?:(?<=^)|(?<=[\s;&|()]))<<(-?)[ \t]*"
    r"(?:'([A-Za-z_][A-Za-z0-9_]*)'|\"([A-Za-z_][A-Za-z0-9_]*)\"|([A-Za-z_][A-Za-z0-9_]*))"
    r"[ \t]*(?=\n|$)"
)
_MAX_SCRIPT_DEPTH = 3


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
            cur.append(text[i + 1])
            i += 2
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
    while i < len(words) and _ASSIGNMENT_RE.match(words[i]):
        name, _, value = words[i].partition("=")
        env[name] = value
        i += 1
    return env, words[i:]


def _peel_wrappers(words: list[str]) -> list[str]:
    """Peel transparent wrappers (``sudo``, ``env``, ...) off a segment."""
    i = 0
    while i < len(words):
        word = words[i]
        if word == "env":
            i += 1
            while i < len(words) and _ASSIGNMENT_RE.match(words[i]):
                i += 1
            continue
        if word in COMMAND_WRAPPERS:
            i += 1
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
            subcommand = expanded[0]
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
    while i < n:
        word = args[i]
        if after_ddash:
            paths.append(word)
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
        elif operand is None and subcommand in MERGE_RANGE_VERBS:
            operand = word
        i += 1

    index_mutating = False
    if subcommand in INDEX_MUTATING_VERBS:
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
        words = _peel_wrappers(words)
        if not words:
            continue
        cmd = words[0]

        if cmd == "cd":
            target = words[1] if len(words) > 1 else None
            if target is None or "$" in target:
                unresolvable_cd = True
            else:
                effective_cwd = _join_path(effective_cwd, target)
            continue

        if cmd == "git":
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

        if cmd in SHELL_INTERPRETERS:
            # `bash -c <script>` and a shell reading its script from
            # stdin: the payload is EXECUTED, so it is scanned.
            script = None
            rest = words[1:]
            if "-c" in rest:
                idx = rest.index("-c")
                if idx + 1 < len(rest):
                    script = rest[idx + 1]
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
                if not payload:
                    continue
                if _depth >= _MAX_SCRIPT_DEPTH:
                    # A shell script nested deeper than the cap is not
                    # re-lexed (an unbounded recursion is not a detector).
                    continue
                sub = detect_intent(
                    payload,
                    env=None,
                    input=None,
                    base_cwd=effective_cwd,
                    _depth=_depth + 1,
                )
                # The merged CALLS are re-derived below (commit verbs,
                # index mutation, path classes) — only the lineage is
                # carried here, so nothing is counted twice.
                calls.extend(sub.calls)
                unresolvable_cd = unresolvable_cd or sub.unresolvable_cd
                if sub.cwd:
                    effective_cwd = sub.cwd
            continue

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
