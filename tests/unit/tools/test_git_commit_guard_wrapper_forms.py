"""C1 — the intent detector's WRAPPER FORMS (one test per form, each RED-proven).

The lexical detector used to stop at a wrapper's OPTION WORDS, so ordinary
shell forms — including this house's own ``timeout N <cmd>`` convention —
carried a commit intent the guard never saw (code-review C1).  Every form
below is pinned TWICE: the GREEN state (the form IS detected) and the RED
mutation (the form is NOT detected ⇒ the leg goes RED).

The forms: ``timeout`` (+ its duration), ``env -u`` / ``env -i`` / ``env A=1 -u B``,
``nice -n``, ``sudo -u``, ``nohup``, ``bash -lc`` / ``sh -xc`` (short-flag
CLUSTERS), a backslash-newline continuation, a backtick substitution,
``eval`` (quoted and bare), ``xargs``, ``find -exec``, ``parallel``, the
shell-alias ``!`` form, and the nesting cap (3 → 6).
"""

from __future__ import annotations

import importlib.util
import re
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "daemon" / "tools" / "_git_commit_guard.py"


def _load():
    spec = importlib.util.spec_from_file_location("git_commit_guard_under_test_c1", SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mod = _load()

COMMIT = "git commit -m x"

#: (form id, command) — the payload that must be detected in every form.
FORMS = [
    ("timeout", f"timeout 60 {COMMIT}"),
    ("timeout_with_options", f"timeout --signal=TERM --kill-after=5 30 {COMMIT}"),
    ("env_unset", f"env -u FOO {COMMIT}"),
    ("env_ignore", f"env -i {COMMIT}"),
    ("env_mixed", f"env A=1 -u B {COMMIT}"),
    ("nice", f"nice -n 10 {COMMIT}"),
    ("sudo_user", f"sudo -u root {COMMIT}"),
    # NOTE: `nohup` was NEVER a gap (the pre-C1 peel peeled it) — a GREEN
    # regression pin only, with no RED proof.
    ("bash_lc", f'bash -lc "{COMMIT}"'),
    ("sh_xc", f"sh -xc '{COMMIT}'"),
    ("backslash_newline", "timeout 60 git \\\n  commit -m x"),
    ("backtick", f"echo `{COMMIT}`"),
    ("eval_quoted", f'eval "{COMMIT}"'),
    ("eval_bare", f"eval {COMMIT}"),
    ("xargs", f"echo x | xargs {COMMIT}"),
    ("find_exec", f"find . -exec {COMMIT} ;"),
    ("parallel", f"parallel {COMMIT} ::: file"),
]

#: The historical (pre-C1) peel — the mutation for the WRAPPER forms.
OLD_PEEL = (
    "        if word == \"env\":\n"
    "            i += 1\n"
    "            while i < len(words):\n"
    "                w = words[i]\n"
    "                if _ASSIGNMENT_RE.match(w):\n"
    "                    i += 1\n"
    "                    continue\n"
    "                if w in (\"-u\", \"--unset\", \"-C\", \"--chdir\", \"-S\", \"--split-string\"):\n"
    "                    i += 2\n"
    "                    continue\n"
    "                if w.startswith((\"--unset=\", \"--chdir=\", \"--split-string=\")):\n"
    "                    i += 1\n"
    "                    continue\n"
    "                if w in (\"-i\", \"--ignore-environment\", \"--null\", \"-0\"):\n"
    "                    i += 1\n"
    "                    continue\n"
    "                break\n"
    "            continue\n"
)
NEW_PEEL = (
    "        if word == \"env\":\n"
    "            i += 1\n"
    "            while i < len(words) and _ASSIGNMENT_RE.match(words[i]):\n"
    "                i += 1\n"
    "            continue\n"
)
OLD_TIMEOUT = (
    "    \"sudo\", \"doas\", \"command\", \"nohup\", \"time\", \"nice\", \"ionice\", \"stdbuf\",\n"
    "    \"timeout\",\n"
)
NEW_TIMEOUT = (
    "    \"sudo\", \"doas\", \"command\", \"nohup\", \"time\", \"nice\", \"ionice\", \"stdbuf\",\n"
)

OLD_WRAPPER_PEEL = (
    "        if word in COMMAND_WRAPPERS:\n"
    "            spec = _WRAPPER_OPTION_SPECS.get(word)\n"
    "            i += 1\n"
    "            if spec:\n"
    "                value_opts, flag_opts = spec\n"
    "                while i < len(words):\n"
    "                    w = words[i]\n"
    "                    if w == \"--\":\n"
    "                        i += 1\n"
    "                        break\n"
    "                    if w in value_opts:\n"
    "                        i += 2\n"
    "                        continue\n"
    "                    if w in flag_opts:\n"
    "                        i += 1\n"
    "                        continue\n"
    "                    if w.startswith(\"-\") and \"=\" in w:\n"
    "                        i += 1\n"
    "                        continue\n"
    "                    break\n"
    "            continue\n"
)
NEW_WRAPPER_PEEL = (
    "        if word in COMMAND_WRAPPERS:\n"
    "            i += 1\n"
    "            continue\n"
)
OLD_CLUSTER = (
    "                idx = _find_script_flag(rest)\n"
    "                if idx is not None and idx + 1 < len(rest):\n"
    "                    script = rest[idx + 1]\n"
)
NEW_CLUSTER = (
    "                if \"-c\" in rest:\n"
    "                    idx = rest.index(\"-c\")\n"
    "                    if idx + 1 < len(rest):\n"
    "                        script = rest[idx + 1]\n"
)
OLD_SCRIPT_PAYLOADS = (
    "    rest = words[1:]\n"
    "    payloads: list[str] = []\n"
)
NEW_SCRIPT_PAYLOADS = "    return []\n"
OLD_SUBST = "        pending_payloads.extend(_substitution_payloads(str(command or \"\")))\n"
NEW_SUBST = "        pass\n"
OLD_BACKSLASH = (
    "            if text[i + 1] == \"\\n\":\n"
    "                i += 2\n"
    "                continue\n"
)
NEW_BACKSLASH = "            pass\n"
OLD_ALIAS = (
    "                if expanded and expanded[0] == \"git\":\n"
    "                    expanded = expanded[1:]\n"
)
NEW_ALIAS = "                pass\n"

#: The mutation that hides each form (the pre-C1 behaviour).
def _mutate_env_peel(source: str) -> str:
    """The pre-C1 env peel: only ``VAR=value`` assignments were skipped."""
    mutated = source.replace(
        "                if w in (\"-u\", \"--unset\", \"-C\", \"--chdir\", \"-S\", \"--split-string\"):",
        "                if False:",
        1,
    )
    mutated = mutated.replace(
        "                if w in (\"-i\", \"--ignore-environment\", \"--null\", \"-0\"):",
        "                if False:",
        1,
    )
    return mutated


def _mutate_wrapper_peel(source: str) -> str:
    """The pre-C1 wrapper peel: a wrapper's OWN option words were NOT consumed."""
    return re.sub(
        r"        if word_base in COMMAND_WRAPPERS:\n"
        r"(?:            .*\n)+?"
        r"            continue\n",
        "        if word_base in COMMAND_WRAPPERS:\n            i += 1\n            continue\n",
        source,
        count=1,
    )


def _mutate_timeout_peel(source: str) -> str:
    """The pre-C1 timeout handling: the wrapper was unknown, so the DURATION
    and the option words became the command."""
    return re.sub(
        r"        if word_base == \"timeout\":\n(?:            .*\n)+?            continue\n",
        "        if word_base == \"timeout\":\n            i += 1\n            continue\n",
        source,
        count=1,
    )


def _mutate_script_flag(source: str) -> str:
    """The pre-C1 script-flag lookup: an EXACT ``-c`` only (a short-flag
    cluster such as ``-lc`` was missed)."""
    return source.replace(
        "                idx = _find_script_flag(rest)\n"
        "                if idx is not None and idx + 1 < len(rest):\n"
        "                    script = rest[idx + 1]\n",
        "                if \"-c\" in rest:\n"
        "                    idx = rest.index(\"-c\")\n"
        "                    if idx + 1 < len(rest):\n"
        "                        script = rest[idx + 1]\n",
        1,
    )


def _mutate_script_payloads(source: str) -> str:
    """The pre-C1 behaviour: a script-bearing command's payload was never
    extracted (eval / xargs / find -exec / parallel)."""
    return source.replace(
        "    rest = words[1:]\n    payloads: list[str] = []\n",
        "    return []\n",
        1,
    )


def _mutate_substitutions(source: str) -> str:
    """The pre-C1 behaviour: ``$( )`` / backtick payloads were never scanned."""
    return source.replace(
        '        pending_payloads.extend(_substitution_payloads(_masked_for_subs))\n',
        "        pass\n",
        1,
    )


def _mutate_backslash(source: str) -> str:
    """The pre-C1 lexer: a backslash-newline embedded the newline IN the word."""
    return source.replace(
        '            if text[i + 1] == "\\n":\n                i += 2\n                continue\n',
        "",
        1,
    )


def _mutate_alias(source: str) -> str:
    """The pre-C1 alias handling: the history ``!`` form was never stripped."""
    return source.replace(
        '                if expanded and expanded[0] == "git":\n'
        "                    expanded = expanded[1:]\n",
        "                pass\n",
        1,
    )


def _mutate_depth(source: str) -> str:
    """The pre-C1 cap: three levels."""
    return source.replace("_MAX_SCRIPT_DEPTH = 6", "_MAX_SCRIPT_DEPTH = 3", 1)


#: The mutation that hides each form (the pre-C1 behaviour).
MUTATIONS: dict[str, tuple] = {
    "timeout": (_mutate_timeout_peel,),
    "timeout_with_options": (_mutate_timeout_peel,),
    "env_unset": (_mutate_env_peel,),
    "env_ignore": (_mutate_env_peel,),
    "env_mixed": (_mutate_env_peel,),
    "nice": (_mutate_wrapper_peel,),
    "sudo_user": (_mutate_wrapper_peel,),
    "bash_lc": (_mutate_script_flag,),
    "sh_xc": (_mutate_script_flag,),
    "backslash_newline": (_mutate_backslash,),
    "backtick": (_mutate_substitutions,),
    "eval_quoted": (_mutate_script_payloads,),
    "eval_bare": (_mutate_script_payloads,),
    "xargs": (_mutate_script_payloads,),
    "find_exec": (_mutate_script_payloads,),
    "parallel": (_mutate_script_payloads,),
}


def _detects(module, command: str) -> bool:
    intent = module.detect_intent(command)
    return bool(intent.commit_verbs) or any(c.commit_intent for c in intent.calls)


def _load_mutant(mutators, name: str = "git_commit_guard_mutant") -> types.ModuleType:
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    for mutate in mutators:
        mutated = mutate(source)
        assert mutated != source, f"mutation {mutate.__name__} did not apply"
        source = mutated
    module = types.ModuleType(name)
    module.__file__ = str(SCRIPT_PATH)
    sys.modules[name] = module  # the dataclass decorator resolves the module
    exec(compile(source, str(SCRIPT_PATH), "exec"), module.__dict__)
    return module


@pytest.mark.parametrize("form_id,command", FORMS, ids=[f[0] for f in FORMS])
def test_wrapper_form_carries_the_commit_intent(form_id, command):
    """GREEN: the form is detected — the commit verb is visible."""
    intent = mod.detect_intent(command)
    assert intent.calls, f"{form_id}: no git call was detected in {command!r}"
    assert _detects(mod, command), f"{form_id}: the commit intent was not seen in {command!r}"


@pytest.mark.parametrize("form_id,command", FORMS, ids=[f[0] for f in FORMS])
def test_wrapper_form_red_when_its_own_mechanism_is_mutated(form_id, command):
    """RED: with this form's OWN mechanism reverted the form is missed."""
    mutant = _load_mutant(MUTATIONS[form_id])
    assert _detects(mutant, command) is False, (
        f"{form_id}: the mutation no longer hides the commit intent — the RED "
        "proof is stale"
    )


def test_shell_alias_history_form_is_detected():
    """GREEN: ``git -c alias.x='!git commit -m x' x`` — the ``!`` is the
    history marker, not the command word."""
    intent = mod.detect_intent(f"git -c alias.x='!{COMMIT}' x")
    assert intent.calls, "the alias form produced no git call"
    assert any(c.commit_intent for c in intent.calls), (
        "the alias history form hid the commit intent"
    )


def test_red_proof_for_the_alias_history_form():
    """RED: without the ``!`` strip the alias form is seen as ``!git``."""
    mutant = _load_mutant((_mutate_alias,))
    assert _detects(mutant, f"git -c alias.x='!{COMMIT}' x") is False, (
        "the alias mutation no longer hides the commit intent"
    )


def test_script_nesting_cap_is_six():
    """GREEN: the cap was 3 — a bypass at depth 4.  It is 6 now, and the
    scan still happens one level below the cap."""
    assert mod._MAX_SCRIPT_DEPTH == 6
    assert _detects(mod, f'bash -c "{COMMIT}"'), "a one-deep payload was lost"
    # a payload scanned from depth 5 (one below the cap) is still scanned
    intent = mod.detect_intent(f'bash -c "{COMMIT}"', _depth=5)
    assert intent.calls, "a payload one level below the cap was not scanned"
    # at the cap itself the payload is NOT re-lexed (the recursion bound)
    intent = mod.detect_intent(f'bash -c "{COMMIT}"', _depth=6)
    assert not intent.calls, "the cap did not bound the recursion"


def test_red_proof_for_the_nesting_cap():
    """RED: with the cap back at 3, a payload at depth 4 is lost."""
    mutant = _load_mutant((_mutate_depth,))
    intent = mutant.detect_intent(f'bash -c "{COMMIT}"', _depth=4)
    assert not intent.calls, "the depth mutation no longer loses the payload"
