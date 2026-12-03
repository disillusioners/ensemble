"""tests/unit/tools/test_pointer_alias_remedy_path.py

The pointer-alias operator remedy hint must RESOLVE the way a human
operator resolves it -- in EVERY frame the warning can be emitted from --
and the SAME assertions must go RED when the message names a path that
does not resolve.

WHY THIS FILE EXISTS
--------------------
The shipped shell pack (``tests/packs/pointer_alias_remedy_path_test.sh``)
carries this coverage, but ``.agents/tester/PACKS.md`` has NO row for it,
so the pack is NOT gate-verifiable and does not run in the ordinary
pytest lane.  This file is the same coverage in the form the ordinary
pytest lane DOES run: no PACKS.md row, no conflict with the lane that
owns PACKS.md, and it is collected by the default pytest run (the repo's
``addopts`` only excludes integration/postgres/slow/conformance).

THE CONTRACT (the operator's resolution rule, implemented verbatim)
--------------------------------------------------------------------
C1  the warn names the repair tool: the line carries the literal
    ``scripts/upgrade/pointer-alias-repair.sh``
C2  the warn states the ROOT the named path resolves against: the named
    token is ABSOLUTE, OR the line carries a root token (e.g. "from your
    ensemble checkout")
C3  the named path, resolved per C2 the way the OPERATOR would
    (absolute -> as-is; checkout-relative -> against the CHECKOUT ROOT,
    never against the payload root), EXISTS as a regular file
C4  the resolved path IS the repo's repair tool (``os.path.realpath``
    equality)

C1..C4 are ONE function (``resolve_remedy``) returning a structured
result, so a NEGATIVE CONTROL can assert on the SAME checks the
positive cases assert on.  A line violating any of C1..C4 is REJECTED
with a reason -- never silently accepted.

FRAMES (both are real: the staged release payload ships the executor
family -- ``scripts/upgrade/lib.sh`` -- but NOT the repair tool, so a
warn emitted from a payload tree cannot resolve a bare relative path)
  (A) CHECKOUT frame -- the emitting lib.sh sits in a tree that HAS the
      repair tool as its sibling: the hint names an ABSOLUTE path that
      exists by construction.
  (B) PAYLOAD  frame -- the emitting lib.sh sits in a tree WITHOUT it:
      the hint names a CHECKOUT-RELATIVE path plus an explicit root
      statement, so the operator is told WHERE to get the tool.

DISCRIMINATION
--------------
The same contract must FAIL against the PRE-FIX lib.sh (base sha
``0e71e66a4ccf519e5cade949cc9a2dcb4635a258``), whose warn read
``; repair: scripts/upgrade/pointer-alias-repair.sh`` -- bare, with no
root statement, so C2 fails.  The pre-fix lib.sh is fetched with
``git show <sha>:scripts/upgrade/lib.sh`` into a temp file; the working
tree is never checked out over.

CENSUS-BLINDNESS PIN (r2)
-------------------------
``tests/test_executor_family_payload.sh`` builds its invocation regex
from the LITERAL basename only, so the ``$remedy_base`` indirection that
keeps the shipped advisory census-clean ALSO blinds that gate: a future
edit could put the repair tool back into genuine command position
through the variable (``bash "$self_dir/$remedy_base"``) and NO gate
would fire.  This file pins what the gate cannot see: ZERO occurrences
of an invocation token (``bash`` / ``sh`` / ``.`` / ``source`` /
``exec`` / a leading ``./``) in command position whose operand resolves
to the repair tool via the ``$remedy_base`` indirection OR the literal
basename -- and the shipped advisory printf lines must NOT trip that
scan (they are MENTIONS inside a string, not command position).  The
mutation proof is TEXT-ONLY: a mutated copy is read, never sourced.

DEV SEAM
--------
``PA_REMEDY_LIB`` overrides the lib.sh under test (the same seam the
shell pack carries) so the suite can be pointed at a pre-fix copy to
demonstrate the RED.  Unset (the default) => the repo's own
``scripts/upgrade/lib.sh``.
``PA_REMEDY_SCAN_LIB`` overrides ONLY the census-blindness scan's input
(the file is read as TEXT, never sourced), so the invocation assertion
can be shown RED against a mutated copy while every other node stays
green on the real lib.sh.


FENCES
------
``tmp_path`` fixtures only; no live install contact; no network; no
daemon; the install dir is always an explicit fixture (never a
HOME-derived live path); POSTGRES_*/DATABASE_URL/ENSEMBLE_UPGRADE_*
scrubbed from the child env per-variable (never a glob).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# ── anchors ────────────────────────────────────────────────────────────────
REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_LIB = REPO_ROOT / "scripts" / "upgrade" / "lib.sh"
REPO_REPAIR_TOOL = REPO_ROOT / "scripts" / "upgrade" / "pointer-alias-repair.sh"

# DEV SEAM (mirrors tests/packs/pointer_alias_remedy_path_test.sh): the
# lib.sh under test.  Unset => the repo's own lib.sh.
LIB_SH = Path(os.environ["PA_REMEDY_LIB"]) if os.environ.get("PA_REMEDY_LIB") else REPO_LIB

# DEV SEAM (r2): the file the census-blindness scan READS as text (never
# sourced).  Unset => the lib.sh under test.  This is what lets the
# invocation assertion be shown RED against a mutated copy while every
# other node stays green on the real lib.sh.
SCAN_SEAM = "PA_REMEDY_SCAN_LIB"

# The pre-fix lib.sh: the warn named a bare relative path with NO root
# statement, so the operator could not resolve it.
PREFIX_LIB_SHA = "0e71e66a4ccf519e5cade949cc9a2dcb4635a258"

# The mutated remedy basename used by the negative control.
MUTATED_TOOL_NAME = "pointer-alias-repair-DOES-NOT-EXIST.sh"

# The literal the operator must be able to find in the message (C1).
TOOL_LITERAL = "scripts/upgrade/pointer-alias-repair.sh"

# The live install dir -- NEVER a fixture root, never a hint target.
LIVE_INSTALL = "/home/nea/agents-ensemble"

# The path token the message names: the first whitespace-delimited run
# carrying the repair-tool name (mirrors the shell pack's _hint_token).
_TOKEN_RE = re.compile(r"[^\s]*pointer-alias-repair[^\s]*")
_LEAD_STRIP = re.compile(r"^['\"(\[]+")
_TRAIL_STRIP = re.compile(r"['\"),:;]+$")

# A root token in the message: the operator is told WHICH root the
# relative path resolves against.
_ROOT_TOKEN_RE = re.compile(r"checkout|root", re.IGNORECASE)


# ── the resolver: the operator's resolution rule ──────────────────────────
@dataclass
class Resolution:
    """The structured result of the operator's resolution rule.

    ``ok`` is the conjunction of C1..C4 plus the payload-root guard; the
    individual flags let a NEGATIVE CONTROL assert on the SAME checks the
    positive cases assert on (and attribute a rejection to one check).
    """

    ok: bool = False
    named: str = ""
    resolved: str = ""
    warn_line: str = ""
    warn_is_pointer_alias: bool = False
    c1_names_tool: bool = False
    c2_states_root: bool = False
    c3_resolves: bool = False
    c4_is_repo_tool: bool = False
    inside_payload_root: bool = False
    reasons: list[str] = field(default_factory=list)

    @property
    def reason(self) -> str:
        return "; ".join(self.reasons) if self.reasons else "all four contract checks hold"


def _named_token(text: str) -> str:
    """The path token the message names (empty when it names none)."""
    match = _TOKEN_RE.search(text)
    if not match:
        return ""
    token = _LEAD_STRIP.sub("", match.group(0))
    return _TRAIL_STRIP.sub("", token)


def resolve_remedy(
    warn_line: str,
    payload_root: Path | str | None = None,
    checkout_root: Path | str = REPO_ROOT,
) -> Resolution:
    """Resolve the remedy path the way a human operator would.

    C1 the line names the repair tool
    C2 the line states the root the named path resolves against
    C3 the named path, resolved per C2, EXISTS as a regular file
    C4 the resolved path IS the repo's repair tool

    A line violating any of C1..C4 is REJECTED (``ok`` False) with a
    reason -- never silently accepted.  ``payload_root`` (when given)
    adds the guard that the named path must not live inside the staged
    payload tree: an operator handed a path inside the payload has
    nothing to run.
    """
    res = Resolution(warn_line=warn_line)
    checkout = Path(checkout_root)
    res.named = _named_token(warn_line)

    # A line that is not a pointer-alias warn is not a remedy hint.
    res.warn_is_pointer_alias = "pointer alias:" in warn_line
    if not res.warn_is_pointer_alias:
        res.reasons.append("the captured line is not a pointer-alias warn")
        return res

    # C1 -- the message names the repair tool.
    if TOOL_LITERAL in warn_line and res.named:
        res.c1_names_tool = True
    else:
        res.reasons.append(f"the message does not name {TOOL_LITERAL}")

    # C2 -- the message states the root the named path resolves against.
    resolved: Path | None = None
    if res.named.startswith("/"):
        res.c2_states_root = True
        resolved = Path(res.named)
    elif res.named and _ROOT_TOKEN_RE.search(warn_line):
        res.c2_states_root = True
        resolved = checkout / res.named
    else:
        res.reasons.append(
            f"named path '{res.named}' is RELATIVE and the message states no root "
            "(no checkout/root token) -- the operator cannot resolve it"
        )

    if resolved is not None:
        res.resolved = str(resolved)

        # The payload-root guard (lexical: WHERE the operator is told to
        # run it).  C4 below compares realpath (WHAT it points at).
        if payload_root is not None:
            payload_lex = Path(os.path.abspath(payload_root))
            resolved_lex = Path(os.path.abspath(resolved))
            if resolved_lex == payload_lex or payload_lex in resolved_lex.parents:
                res.inside_payload_root = True
                res.reasons.append(
                    f"the named path '{resolved_lex}' lives INSIDE the payload root "
                    f"'{payload_lex}' -- the operator is pointed at the payload"
                )
            elif not res.named.startswith("/") and (payload_lex / res.named).exists():
                res.inside_payload_root = True
                res.reasons.append(
                    f"the named path '{res.named}' resolves INSIDE the payload root "
                    f"'{payload_lex}'"
                )

        # C3 -- the named path EXISTS as a regular file.
        if resolved.is_file():
            res.c3_resolves = True
        else:
            res.reasons.append(f"resolved path '{resolved}' is not an existing regular file")

        # C4 -- the resolved path IS the repo's repair tool.
        if os.path.realpath(resolved) == os.path.realpath(REPO_REPAIR_TOOL):
            res.c4_is_repo_tool = True
        else:
            res.reasons.append(
                f"resolved path '{resolved}' is NOT the repo repair tool "
                f"'{REPO_REPAIR_TOOL}'"
            )
    else:
        res.reasons.append("no resolved path to check (the root statement is missing)")

    res.ok = (
        res.warn_is_pointer_alias
        and res.c1_names_tool
        and res.c2_states_root
        and res.c3_resolves
        and res.c4_is_repo_tool
        and not res.inside_payload_root
    )
    return res


# ── driving the real lib.sh ───────────────────────────────────────────────
def _scrubbed_env() -> dict:
    """The child env, scrubbed per-variable (never a glob)."""
    env = dict(os.environ)
    for var in (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "DATABASE_URL",
        "ENSEMBLE_SELF_ENV",
        "ENSEMBLE_UPGRADE_LIVE",
        "ENSEMBLE_UPGRADE_LOG_FILE",
        "PA_REMEDY_LIB",
    ):
        env.pop(var, None)
    return env


def _bash(script: str, cwd: Path, timeout: int = 10) -> str:
    """Run a bash snippet in a bounded subprocess; return the merged output."""
    proc = subprocess.run(
        ["bash", "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=timeout,
        env=_scrubbed_env(),
        cwd=str(cwd),
    )
    return proc.stdout


def _make_install(root: Path, journal_current: str = "vB") -> Path:
    """A fixture install dir: releases/vA, releases/vB and the journal."""
    install = root / "install"
    (install / "releases" / "vA").mkdir(parents=True, exist_ok=True)
    (install / "releases" / "vB").mkdir(parents=True, exist_ok=True)
    (install / "releases" / "state.json").write_text(
        json.dumps({"current": journal_current, "previous": None, "history": []}) + "\n"
    )
    return install


def _drive_assert_commit(
    lib_path: Path,
    install: Path,
    alias: str = "__ABSENT__",
    journal_current: str = "vB",
) -> str:
    """Source the real lib.sh and call pointer_alias_assert_commit.

    Mirrors the shell pack's run_assert_commit: the whole captured output
    is the frame the operator actually sees.
    """
    q = shlex.quote
    script = "\n".join(
        [
            "set -u",
            f"export INSTALL_DIR={q(str(install))}",
            f"export REPO_ROOT={q(str(REPO_ROOT))}",
            f". {q(str(lib_path))}",
            f"if [ {q(alias)} != {q('__ABSENT__')} ]; then "
            f'ln -sfn {q(alias)} "$INSTALL_DIR/releases/current"; fi',
            f"pointer_alias_assert_commit {q('vB')} {q(journal_current)}",
        ]
    )
    return _bash(script, cwd=install)


def _warn_line(output: str) -> str:
    """The pointer-alias warn line the operator sees (empty if none).

    The ``_warn`` line is preferred (it carries the WARN tag); the journal
    row the helper appends is hyphenated (``pointer-alias:``) and is NOT a
    second copy of the message, so a fallback keeps the lookup honest.
    """
    fallback = ""
    for line in output.splitlines():
        if "pointer alias:" not in line:
            continue
        if "WARN:" in line:
            return line
        if not fallback:
            fallback = line
    return fallback


def _extract_helper_source(lib_path: Path) -> str:
    """Extract ONLY the remedy helper from a lib.sh (the integrator's seam)."""
    proc = subprocess.run(
        ["sed", "-n", "/^_pointer_alias_remedy_hint()/,/^}/p", str(lib_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 0, f"sed extraction failed: {proc.stderr}"
    return proc.stdout


def _drive_extracted_helper(script_path: Path, install: Path) -> str:
    """Source an extracted helper and print the hint it emits."""
    q = shlex.quote
    script = "\n".join(
        [
            "set -u",
            f"export INSTALL_DIR={q(str(install))}",
            f". {q(str(script_path))}",
            "_pointer_alias_remedy_hint",
        ]
    )
    return _bash(script, cwd=install).strip()


def _git_show_file(sha: str, path: str) -> str:
    """``git show <sha>:<path>`` -- the working tree is never checked out."""
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "show", f"{sha}:{path}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 0, f"git show {sha}:{path} failed: {proc.stderr}"
    return proc.stdout


def _synth_warn(remedy_clause: str) -> str:
    """A synthesized pointer-alias warn carrying the given remedy clause."""
    return (
        "pointer alias: releases/current is ABSENT while journal current='vB' "
        "(promoted=vB) — the release pointer is stranded; " + remedy_clause
    )


# ── preconditions on the tree under test ──────────────────────────────────
def test_the_repo_ships_the_repair_tool_and_the_lib_under_test():
    """C4's anchor and the subject must exist before anything is asserted."""
    assert REPO_REPAIR_TOOL.is_file(), "the repo must ship the repair tool (C4 anchor)"
    assert REPO_REPAIR_TOOL.stat().st_mode & 0o111, "the repair tool must be executable"
    assert LIB_SH.is_file(), f"the lib.sh under test must exist: {LIB_SH}"
    assert "_pointer_alias_remedy_hint" in LIB_SH.read_text(), (
        "the lib.sh under test must carry the remedy helper"
    )


# ── case 1: CHECKOUT frame, alias-ABSENT arm ──────────────────────────────
def test_checkout_frame_absent_arm_remedy_resolves(tmp_path):
    """The ABSENT arm's remedy hint resolves as an ABSOLUTE path."""
    install = _make_install(tmp_path)
    output = _drive_assert_commit(LIB_SH, install, alias="__ABSENT__")
    line = _warn_line(output)
    assert line, f"the ABSENT arm did not emit a pointer-alias warn:\n{output}"
    assert "is ABSENT" in line, f"the ABSENT arm did not fire:\n{line}"

    res = resolve_remedy(line)
    assert res.c1_names_tool, res.reason
    assert res.c2_states_root, res.reason
    assert res.c3_resolves, res.reason
    assert res.c4_is_repo_tool, res.reason
    assert res.ok, res.reason

    # Shape A guard: the checkout frame must produce an ABSOLUTE path --
    # otherwise this case proves nothing (a checkout-relative hint here
    # would resolve only by accident of the cwd).
    assert res.named.startswith("/"), (
        f"the checkout frame must name an ABSOLUTE path, got {res.named!r}"
    )
    assert Path(res.resolved).is_file()
    assert os.path.realpath(res.resolved) == os.path.realpath(REPO_REPAIR_TOOL)

    # The hint names the FIXTURE install dir, never the live default.
    assert str(install) in line
    assert LIVE_INSTALL not in line


# ── case 2: CHECKOUT frame, alias-MIS-POINTED arm ─────────────────────────
def test_checkout_frame_mispointed_arm_remedy_resolves(tmp_path):
    """The MIS-POINTED arm's remedy hint resolves too (fixture-proven gap)."""
    install = _make_install(tmp_path)
    output = _drive_assert_commit(LIB_SH, install, alias="vA", journal_current="vB")
    line = _warn_line(output)
    assert line, f"the MIS-POINTED arm did not emit a pointer-alias warn:\n{output}"
    assert "!= journal current 'vB'" in line, f"the MIS-POINTED arm did not fire:\n{line}"

    res = resolve_remedy(line)
    assert res.c1_names_tool, res.reason
    assert res.c2_states_root, res.reason
    assert res.c3_resolves, res.reason
    assert res.c4_is_repo_tool, res.reason
    assert res.ok, res.reason

    assert res.named.startswith("/"), (
        f"the checkout frame must name an ABSOLUTE path, got {res.named!r}"
    )
    assert os.path.realpath(res.resolved) == os.path.realpath(REPO_REPAIR_TOOL)


# ── case 3: PAYLOAD frame ─────────────────────────────────────────────────
def test_payload_frame_remedy_resolves_against_the_checkout_root(tmp_path):
    """The staged-payload frame resolves against the CHECKOUT root."""
    payload = tmp_path / "payload"
    (payload / "scripts" / "upgrade").mkdir(parents=True)
    shutil.copy2(LIB_SH, payload / "scripts" / "upgrade" / "lib.sh")

    # The payload fixture really lacks the repair tool (negative fixture).
    assert not (payload / "scripts" / "upgrade" / "pointer-alias-repair.sh").exists()
    assert not list(payload.rglob("pointer-alias-repair*"))

    install = _make_install(tmp_path)
    output = _drive_assert_commit(payload / "scripts" / "upgrade" / "lib.sh", install, alias="vA")
    line = _warn_line(output)
    assert line, f"the payload frame did not emit a pointer-alias warn:\n{output}"

    res = resolve_remedy(line, payload_root=payload)
    assert res.c1_names_tool, res.reason
    assert res.c2_states_root, res.reason
    assert res.c3_resolves, res.reason
    assert res.c4_is_repo_tool, res.reason
    assert res.ok, res.reason

    # The named path is CHECKOUT-relative and carries the root statement.
    assert not res.named.startswith("/"), (
        f"the payload frame must name a checkout-relative path, got {res.named!r}"
    )
    assert "checkout" in line.lower()

    # It resolves against the CHECKOUT root -- never against the payload root.
    assert res.resolved == str(REPO_ROOT / TOOL_LITERAL)
    assert Path(res.resolved).is_file()
    assert not res.inside_payload_root
    assert not str(res.resolved).startswith(str(payload))


# ── case 4: NEGATIVE CONTROL -- the resolution FAILS LOUDLY ───────────────
def test_negative_control_nonexistent_absolute_path_is_rejected(tmp_path):
    """A named ABSOLUTE path that does not exist must be REJECTED."""
    line = _synth_warn(
        f"repair (operator-run): {tmp_path}/nowhere/scripts/upgrade/pointer-alias-repair.sh "
        f"--install-dir {tmp_path}"
    )
    res = resolve_remedy(line)
    assert not res.ok, "a named path that does not exist must be REJECTED"
    assert res.warn_is_pointer_alias
    assert res.c1_names_tool, "the message itself names the tool"
    assert res.c2_states_root, "the message states an absolute root"
    assert not res.c3_resolves, "the existence check (C3) is the load-bearing one"
    assert not res.c4_is_repo_tool


def test_negative_control_nonexistent_checkout_relative_path_is_rejected(tmp_path):
    """A named CHECKOUT-RELATIVE path that does not exist must be REJECTED."""
    line = _synth_warn(
        "repair (operator-run from your ensemble checkout): elsewhere/"
        "scripts/upgrade/pointer-alias-repair.sh --install-dir " + str(tmp_path)
    )
    res = resolve_remedy(line)
    assert not res.ok, "a named path that does not exist must be REJECTED"
    assert res.warn_is_pointer_alias
    assert res.c1_names_tool, "the message keeps the literal tool name"
    assert res.c2_states_root, "the message states the checkout root"
    assert not res.c3_resolves, "the existence check (C3) is the load-bearing one"


def test_negative_control_path_inside_the_payload_root_is_rejected(tmp_path):
    """A named path that resolves INSIDE the payload root must be REJECTED."""
    payload = tmp_path / "payload"
    (payload / "scripts" / "upgrade").mkdir(parents=True)
    # A symlink to the repo's tool: C1..C4 would ALL hold if the
    # payload-root guard were absent, so the rejection is attributable.
    (payload / "scripts" / "upgrade" / "pointer-alias-repair.sh").symlink_to(REPO_REPAIR_TOOL)

    line = _synth_warn(
        f"repair (operator-run): {payload}/scripts/upgrade/pointer-alias-repair.sh "
        f"--install-dir {tmp_path}"
    )
    res = resolve_remedy(line, payload_root=payload)
    assert res.warn_is_pointer_alias
    assert res.c1_names_tool, "the message names the tool"
    assert res.c2_states_root, "the message states an absolute root"
    assert res.c3_resolves, "the named path exists"
    assert res.c4_is_repo_tool, "the named path points at the repo's repair tool"
    assert res.inside_payload_root, "the named path lives inside the payload root"
    assert not res.ok, "a path inside the payload root must be REJECTED"


def test_negative_control_mutated_lib_sh_is_rejected(tmp_path):
    """A lib.sh whose remedy basename names a non-existent file is REJECTED."""
    mutated = tmp_path / "lib-mutated.sh"
    source = LIB_SH.read_text()
    assert "pointer-alias-repair.sh" in source, "the mutation anchor must exist"
    mutated.write_text(source.replace("pointer-alias-repair.sh", MUTATED_TOOL_NAME))

    # (a) the mutated lib.sh ALONE -- no sibling tool -> the relative shape.
    install_a = _make_install(tmp_path / "a")
    line_a = _warn_line(_drive_assert_commit(mutated, install_a, alias="vA"))
    assert line_a, "the mutated lib.sh must still emit the pointer-alias warn"
    assert MUTATED_TOOL_NAME in line_a
    res_a = resolve_remedy(line_a)
    assert not res_a.ok, "a mutated remedy path must be REJECTED"
    assert not res_a.c1_names_tool, "the literal tool name is gone from the message"
    assert not res_a.c3_resolves, "the mutated path does not exist"

    # (b) the mutated lib.sh WITH the (mutated) tool as its sibling -- the
    #     absolute shape: the path EXISTS, so only C1/C4 can reject it.
    tree = tmp_path / "tree"
    (tree / "scripts" / "upgrade").mkdir(parents=True)
    shutil.copy2(mutated, tree / "scripts" / "upgrade" / "lib.sh")
    (tree / "scripts" / "upgrade" / MUTATED_TOOL_NAME).write_text("#!/bin/sh\nexit 0\n")
    install_b = _make_install(tmp_path / "b")
    line_b = _warn_line(_drive_assert_commit(tree / "scripts" / "upgrade" / "lib.sh", install_b, alias="vA"))
    assert line_b, "the mutated lib.sh must still emit the pointer-alias warn"
    res_b = resolve_remedy(line_b)
    assert not res_b.ok, "a mutated remedy path must be REJECTED"
    assert not res_b.c1_names_tool, "the literal tool name is gone from the message"
    assert not res_b.c4_is_repo_tool, "the mutated path is NOT the repo's repair tool"


def test_negative_control_output_without_a_pointer_alias_warn_is_rejected():
    """The resolver is not vacuous: an unrelated line is REJECTED."""
    res = resolve_remedy("some unrelated upgrade log line")
    assert not res.ok
    assert not res.warn_is_pointer_alias


# ── case 5: DISCRIMINATION -- the pre-fix lib.sh must FAIL the contract ───
def test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver(tmp_path):
    """The PRE-FIX warn (bare relative path, no root statement) is REJECTED."""
    prefix_lib = tmp_path / "prefix-lib.sh"
    prefix_lib.write_text(_git_show_file(PREFIX_LIB_SHA, "scripts/upgrade/lib.sh"))
    assert "pointer-alias-repair.sh" in prefix_lib.read_text()
    assert "_pointer_alias_remedy_hint" not in prefix_lib.read_text(), (
        "the pre-fix lib.sh must NOT carry the helper"
    )

    install = _make_install(tmp_path)
    output = _drive_assert_commit(prefix_lib, install, alias="__ABSENT__")
    line = _warn_line(output)
    assert line, f"the pre-fix lib.sh did not emit a pointer-alias warn:\n{output}"
    assert "repair: scripts/upgrade/pointer-alias-repair.sh" in line, (
        f"the pre-fix warn must carry the bare relative remedy path:\n{line}"
    )

    res = resolve_remedy(line)
    assert res.c1_names_tool, "the pre-fix message does name the tool"
    assert not res.c2_states_root, (
        "the pre-fix message states NO root -- the operator cannot resolve it"
    )
    assert not res.ok, "the pre-fix warn must FAIL the contract"


# ── the helper in isolation: the extraction trap is real and avoided ──────
def test_extracted_helper_emits_an_absolute_path_when_the_tool_is_a_sibling(tmp_path):
    """Shape A, at the helper level: the extracted helper resolves ABSOLUTELY.

    The extracted helper MUST be written into the directory it is meant to
    treat as lib.sh's own directory -- otherwise BASH_SOURCE points at the
    temp file, self_dir becomes the temp dir and the helper SILENTLY
    degrades to the checkout-relative shape (the trap).
    """
    lib_dir = tmp_path / "scripts" / "upgrade"
    lib_dir.mkdir(parents=True)
    extracted = lib_dir / "lib-extracted.sh"
    extracted.write_text(_extract_helper_source(LIB_SH))
    assert "_pointer_alias_remedy_hint()" in extracted.read_text(), (
        "the helper extraction must yield the helper"
    )
    # The repair tool sits BESIDE the extracted helper (as a symlink, so the
    # resolved path is still the repo's tool by realpath).
    (lib_dir / "pointer-alias-repair.sh").symlink_to(REPO_REPAIR_TOOL)

    install = _make_install(tmp_path)
    hint = _drive_extracted_helper(extracted, install)
    assert hint, "the extracted helper must emit a hint"
    assert str(install) in hint, "the hint must name the fixture install dir"

    line = _synth_warn(hint)
    res = resolve_remedy(line)
    assert res.ok, res.reason
    assert res.named.startswith("/"), (
        f"with the tool as a sibling the hint must be ABSOLUTE, got {res.named!r}"
    )
    assert os.path.realpath(res.resolved) == os.path.realpath(REPO_REPAIR_TOOL)


def test_extracted_helper_outside_its_own_directory_degrades_to_the_checkout_shape(tmp_path):
    """The trap, demonstrated: extracted OUTSIDE, the helper degrades.

    This is the failure mode the integrator hit: an extracted helper
    written to a temp file outside the intended directory silently emits
    the checkout-relative shape.  It is asserted here so the Shape-A case
    above can never pass vacuously.
    """
    outside = tmp_path / "trap"
    outside.mkdir()
    extracted = outside / "lib-extracted.sh"
    extracted.write_text(_extract_helper_source(LIB_SH))
    # NOTE: no repair tool beside the extracted helper.

    install = _make_install(tmp_path)
    hint = _drive_extracted_helper(extracted, install)
    assert hint, "the extracted helper must still emit a hint"
    assert "checkout" in hint.lower(), "the degraded hint must state the root"

    res = resolve_remedy(_synth_warn(hint))
    assert res.ok, res.reason
    assert not res.named.startswith("/"), (
        "outside its own directory the helper MUST degrade to a relative path"
    )
    assert res.resolved == str(REPO_ROOT / TOOL_LITERAL)


# ── the census-blindness pin (r2) ──────────────────────────────────────────
# tests/test_executor_family_payload.sh builds its invocation regex from the
# LITERAL basename only (`\$?(SCRIPT_DIR|SELF_DIR|self_dir|_self_dir)/<base>`
# and `<token>[[:space:]]+[^[:space:]]*/?<base>`), so the `$remedy_base`
# indirection that keeps the shipped advisory census-clean ALSO blinds that
# gate: `bash "$self_dir/$remedy_base"` is a NO HIT there.  This file pins
# what the gate cannot see.
_REPAIR_TAIL = r"(?:\$\{?remedy_base\}?|pointer-alias-repair\.sh)"
_BODY = r"(?:[^\"'\s]*/)?" + _REPAIR_TAIL           # optional prefix, then /
_CMD_POS = r"(?:^|[\s;&|({])"                       # line start or after ws/;/&/|/(/{
_INV_TOKEN_FORM = _CMD_POS + r"(?:(?:ba)?sh|\.|source|exec)[ \t]+['\"]?" + _BODY
_INV_DOTSLASH_FORM = _CMD_POS + r"\./['\"]?" + _BODY
_INVOCATION_RE = re.compile(_INV_TOKEN_FORM + "|" + _INV_DOTSLASH_FORM)

# The shapes a future edit could introduce (the reviewer's + the gate's own
# positive controls).  (a)/(b) are the forms the census gate is BLIND to.
_INJECTED_INVOCATION_SHAPES = [
    'bash "$self_dir/$remedy_base"',                # (a) blind to the gate
    'exec "$SCRIPT_DIR/$remedy_base"',              # (b) blind to the gate
    'bash "$self_dir/pointer-alias-repair.sh"',     # (c) literal — the gate catches this one
    '. "$SCRIPT_DIR/pointer-alias-repair.sh"',      # dot-source, literal
    'source "$self_dir/$remedy_base"',              # source, indirection
    './scripts/upgrade/pointer-alias-repair.sh',    # leading ./
]

# Where a future edit would most plausibly put an invocation: inside the
# remedy helper, right after the indirection itself.
_INV_ANCHOR = '    local remedy_base="pointer-alias-repair.sh"\n'


def scan_repair_tool_invocations(text: str) -> list[tuple[int, str]]:
    """Lines where an invocation token sits in command position before a path
    that resolves to the repair tool — via the ``$remedy_base`` indirection
    OR the literal basename.

    Command position = start of line or preceded by whitespace/``;``/``&``/
    ``|``/``(``/``{``.  The operand is an optional quote, a path-ish prefix
    (a dir var such as ``$SCRIPT_DIR``/``$self_dir``, or any non-space run),
    a ``/``, then ``$remedy_base`` / ``${remedy_base}`` or the literal name.
    Unlike the census gate's regex, this one MATCHES the indirection form.
    """
    return [
        (number, line.strip())
        for number, line in enumerate(text.splitlines(), start=1)
        if _INVOCATION_RE.search(line)
    ]


def test_no_invocation_token_in_command_position_targets_the_repair_tool():
    """ZERO invocation tokens reach the repair tool in the REAL lib.sh.

    Mirrors the executor-family census gate's INTENT without its blindness:
    a shipped script must never RUN the excluded repair tool, and the
    ``$remedy_base`` indirection must never become a way to do it.
    """
    scan_lib = Path(os.environ[SCAN_SEAM]) if os.environ.get(SCAN_SEAM) else LIB_SH
    text = scan_lib.read_text()
    hits = scan_repair_tool_invocations(text)
    assert not hits, (
        "a lib.sh line INVOKES the repair tool in command position — the "
        "executor-family census gate is BLIND to the $remedy_base form, so "
        "this is exactly the defect that gate cannot fire on: "
        + "; ".join(f"line {number}: {line}" for number, line in hits)
    )
    # not vacuous: the same scan catches the gate's own positive-control form
    assert scan_repair_tool_invocations('bash "$self_dir/pointer-alias-repair.sh"'), (
        "the invocation scan must catch the literal command-position form"
    )


def test_the_invocation_scan_goes_red_on_each_injected_shape(tmp_path):
    """MUTATION PROOF: each injected shape makes the shipped assertion RED.

    The injection lands inside ``_pointer_alias_remedy_hint``, where a
    future edit would most plausibly put it.  The mutated copy is used as
    TEXT ONLY and is NEVER sourced: an executed
    ``bash "$self_dir/$remedy_base"`` would run the repair tool with its
    built-in default install dir — the LIVE host.
    """
    real = REPO_LIB.read_text()
    assert _INV_ANCHOR in real, (
        "the injection anchor is gone from scripts/upgrade/lib.sh — update "
        "this fixture (the anchor IS the remedy indirection)"
    )
    for injected in _INJECTED_INVOCATION_SHAPES:
        mutated = tmp_path / "mutated-lib.sh"
        mutated.write_text(real.replace(_INV_ANCHOR, _INV_ANCHOR + "    " + injected + "\n", 1))
        hits = scan_repair_tool_invocations(mutated.read_text())
        flagged = [line for _, line in hits]
        assert any(injected in line for line in flagged), (
            f"the scan MUST catch the injected shape {injected!r} — the shipped "
            f"assertion would stay GREEN on a genuine invocation "
            f"(scan found: {flagged})"
        )
    # the same assertion, on the real lib.sh, is GREEN
    assert not scan_repair_tool_invocations(real)


def test_no_line_that_mentions_the_remedy_indirection_trips_the_invocation_scan():
    """The shipped advisory MENTION lines must NOT trip the scan.

    Every lib.sh line carrying the indirection — the two advisory printf
    arms and the sibling-existence guard — is a MENTION inside a string or
    a ``[ -f ]`` operand, not command position.  If one of them trips, the
    regex is wrong: fix the regex, not the assertion.
    """
    text = REPO_LIB.read_text()
    mentions = [
        (number, line)
        for number, line in enumerate(text.splitlines(), start=1)
        if "remedy_base" in line
    ]
    assert mentions, "the lib.sh must still carry the remedy indirection to pin its cleanliness"
    tripped = [
        (number, line.strip()) for number, line in mentions if _INVOCATION_RE.search(line)
    ]
    assert not tripped, f"an advisory MENTION trips the invocation scan: {tripped}"

