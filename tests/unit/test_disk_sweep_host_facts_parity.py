"""Dual-parse parity + coverage gaps for host facts (sh fence vs Python fences).

THE PARITY RULE. The sh fence (``scripts/maintenance/disk_sweep_fence.sh``)
and the daemon-side parser (``daemon/services/disk_watchdog/fences.py::
_parse_host_facts``) read the SAME facts file and MUST agree - record for
record, status for status. Every case below drives BOTH parsers.

RECORD RULES (the two parsers implement them identically):
  * the file is split on ``\\n`` ONLY - never on a control byte;
  * AT MOST ONE trailing CR is stripped (CRLF). A record that ends in a
    literal ``r`` KEEPS it (the old ``${_hf_line%\\r}`` idiom stripped a
    literal ``r`` and silently truncated every such record);
  * a bare-CR line (a CR and nothing else) is BLANK;
  * a control character (any C0 control except TAB, DEL, NEL, U+2028,
    U+2029) or a glob metacharacter (``*``, ``?``, ``[``) makes the file
    MALFORMED - never a silently narrowed protected set;
  * host keys are SPACE separated - ONE KEY PER TOKEN. A comma is NOT a
    separator: ``nea,mac`` is ONE unknown key => malformed;
  * records are tokenised on ASCII SPACE/TAB ONLY - a UNICODE whitespace
    byte (NBSP, U+2000-U+200A, U+202F, U+205F, U+3000) is PART of the
    token it appears in, never a separator (BOTH parsers use this rule);
  * a NUL byte anywhere in the file makes it MALFORMED (the shell ``read``
    drops a NUL silently, so the file is checked as a whole);
  * the host keys are validated against the WHOLE file, so a host key
    declared AFTER the record that references it (a FORWARD reference) is
    accepted - the key IS declared in the file.

INTERPRETER LEG. The sh fence declares ``#!/bin/sh`` and is exercised under
BOTH ``sh`` AND ``dash`` (the dash leg is skipped when dash is not
installed), so the shebang interpreter is pinned BY TEST rather than by
hand-verification.
"""

from __future__ import annotations

import contextlib
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FENCE = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_fence.sh"
FACTS_DEFAULT = REPO_ROOT / "scripts" / "maintenance" / "disk_sweep_host_facts"

#: The interpreters the sh fence is exercised under. The script declares
#: ``#!/bin/sh``; running it under BOTH ``sh`` AND ``dash`` pins that it is
#: POSIX-sh clean (dash is a STRICTER shell than the shebang's ``sh``), so
#: the shebang interpreter is proven BY TEST instead of by hand-verification.
#: The dash leg is SKIPPED when dash is not installed on the host.
SH_INTERPRETERS = ["sh"] + (["dash"] if shutil.which("dash") else [])


def _run_sh(facts: Path, host: str, interp: str = "sh"):
    r = subprocess.run(
        [interp, str(FENCE), "--print-host-facts", host, "--host-facts", str(facts)],
        capture_output=True, text=True, cwd=str(REPO_ROOT),
    )
    status = ""
    protected = []
    roots = []
    section = None
    for line in r.stdout.splitlines():
        if line.startswith("status="):
            status = line.split("=", 1)[1]
        elif line == "protected:":
            section = "p"
        elif line == "roots:":
            section = "r"
        elif line.startswith("canonical="):
            section = None
        elif section == "p" and line.strip():
            protected.append(line.strip())
        elif section == "r" and line.strip():
            roots.append(line.strip())
    return status, tuple(protected), tuple(roots), r


@contextlib.contextmanager
def _reloaded_fences(monkeypatch, facts: Path, host: str):
    """The fences module, RELOADED under a scoped env - and RESTORED after.

    The module resolves its host facts at IMPORT time, so a test that
    points it at a synthetic file must reload it. Without the restore the
    session's module state leaks (the leak is observable: a stale
    ``_HOST_KEY`` / ``NEVER_RECLAIMABLE`` is left behind for every later
    test in the session). This is the k4a/reclaim fixture pattern.
    """
    import importlib
    from daemon.services.disk_watchdog import fences as fmod

    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST_FACTS", str(facts))
    monkeypatch.setenv("DISK_SWEEP_FENCE_HOST", host)
    importlib.reload(fmod)
    try:
        yield fmod
    finally:
        monkeypatch.undo()
        importlib.reload(fmod)


def _run_py(facts: Path, host: str, monkeypatch):
    """The daemon-side parse.

    ``monkeypatch`` is a REQUIRED parameter: the daemon resolves its host
    facts from the ENV, so a caller that did not scope that env would read
    an AMBIENT host - never silently.
    """
    with _reloaded_fences(monkeypatch, facts, host) as fmod:
        protected, status = fmod._parse_host_facts(host)
    # roots not exposed by _parse_host_facts; resolve via file read not needed
    return status, tuple(protected), ()


CASES = {
    "aliases": "host nea\nhost Nguyens-MacBook-Air mac\nprotected nea mac /p\n",
    "blanks": "\n\nhost nea\n\nprotected nea /p\n\n",
    "comments": "# top comment\nhost nea\nprotected nea /p\n",
    "crlf": "host nea\r\nprotected nea /p\r\n",
    "duplicate": "host nea\nhost nea\nprotected nea /p\nprotected nea /p\n",
    "spaces_in_path": 'host nea\nprotected nea /path with spaces/x\n',
    "missing_fields": "host nea\nprotected nea\n",
    "multi_token_keys": "host nea\nprotected nea mac /p\n",
    "unknown_key": "host nea\nprotected unknownhost /p\n",
    "inline_hash": "host nea\nprotected nea /p # comment\n",
    # --- FIX ROUND 2 (G1): the "\r" idiom must not truncate a record ------
    # A protected path ENDING IN "r": the old idiom stripped the literal
    # "r", so the protected path lost its last character and the path
    # under it was FENCE_OK (a silently narrowed protected set).
    "r_terminated_protected_path": "host nea\nprotected nea /home/nea/root/docker\n",
    # A host key ENDING IN "r": the old idiom rewrote "host near" into
    # "host nea" - the two parsers then resolved DIFFERENT hosts.
    "r_terminated_host_key": "host near\nprotected near /p\n",
    # A bare-CR line (a CR and nothing else) is BLANK - the documented
    # choice, identical in both parsers.
    "bare_cr_line": "host nea\r\n\r\nprotected nea /p\r\n",
    # --- FIX ROUND 2 (G2): a record this parser cannot evaluate literally
    #     must never NARROW the protected set -> malformed, in BOTH parsers.
    "glob_star": "host nea\nprotected nea /p/*\n",
    "glob_question": "host nea\nprotected nea /p/?.txt\n",
    "glob_bracket": "host nea\nprotected nea /p/[abc]\n",
    "control_vtab": "host nea\nprotected nea /p\x0b\n",
    "control_formfeed": "host nea\nprotected nea /p\x0c\n",
    "control_line_separator": "host nea\nprotected nea /p\u2028\n",
    "control_cr_inside": "host nea\nprotected nea /p\rmore\n",
    "control_double_cr": "host nea\r\r\nprotected nea /p\n",
    # A host key declared AFTER the record that references it (a FORWARD
    # reference): the key IS declared in the file, so both parsers accept
    # it (the keys are validated against the WHOLE file).
    "forward_host_ref": "protected nea /p\nhost nea\n",
    # Host keys are SPACE separated - ONE KEY PER TOKEN: a comma is NOT a
    # separator, so "nea,other" is ONE unknown key => malformed.
    "comma_joined_key": "host nea\nprotected nea,other /p\n",
    # A ROOT record with an unknown host key is malformed in BOTH parsers
    # (the daemon-side parser ignores the root PATHS, never their keys).
    "root_unknown_key": "host nea\nprotected nea /p\nroot unknownhost /r\n",
    # --- POLISH ROUND (N1): the tokeniser is ASCII-ONLY in BOTH parsers ---
    # A UNICODE whitespace byte (here NBSP, U+00A0) inside a protected path.
    # `str.split()` (the daemon side) split on it, the shell side (IFS) did
    # NOT - so the daemon NARROWED the record the shell read literally:
    # "/tmp/a<NBSP>b" became "/tmp/a b" daemon-side, and BOTH parsers said
    # "ok". The two parsers now tokenise on ASCII SP/TAB only, so the byte
    # is PART of the token on BOTH sides and the protected paths match.
    "unicode_nbsp_in_path": "host nea\nprotected nea /tmp/a\u00a0b\n",
    # --- POLISH ROUND (N5): a NUL byte is malformed in BOTH parsers ------
    # The shell `read` DROPS a NUL byte silently, so the record would be
    # tokenised as if the byte were not there (a FALSE CLEAR the daemon
    # side - which rejects \x00 - would never make). The sh side checks
    # the file as a WHOLE for NUL bytes; the daemon side rejects the
    # control byte in the record. Both say malformed.
    "nul_byte_in_record": "host nea\nprotected nea /p\x00x\n",
}


@pytest.mark.parametrize("interp", SH_INTERPRETERS)
@pytest.mark.parametrize("name,body", list(CASES.items()))
def test_dual_parse_parity(tmp_path, monkeypatch, interp, name, body):
    facts = tmp_path / f"{name}.facts"
    facts.write_bytes(body.encode())
    # normalize CRLF written as bytes already
    for host in ("nea", "mac", "unknownhost"):
        sh_status, sh_prot, sh_roots, sh_r = _run_sh(facts, host, interp)
        py_status, py_prot, _ = _run_py(facts, host, monkeypatch)
        assert sh_status == py_status, (name, host, sh_status, py_status)
        assert sh_prot == py_prot, (name, host, sh_prot, py_prot)
        # The dump's EXIT CODE is the fence's own contract: 0 = the facts
        # resolved, 3 = they did not (the dump still prints the reason).
        assert sh_r.returncode == (0 if sh_status == "ok" else 3), (
            name, host, sh_status, sh_r.returncode, sh_r.stderr,
        )


def test_host_facts_empty_file_refuses_all(tmp_path, monkeypatch):
    facts = tmp_path / "empty.facts"
    facts.write_bytes(b"")
    sh_status, sh_prot, sh_roots, sh_r = _run_sh(facts, "nea")
    assert sh_status != "ok"
    # daemon side
    with _reloaded_fences(monkeypatch, facts, "nea") as fmod:
        protected, status = fmod._parse_host_facts("nea")
    assert status != "ok"


def test_daemon_missing_facts_unresolved(tmp_path, monkeypatch):
    facts = tmp_path / "nope.facts"  # does not exist
    with _reloaded_fences(monkeypatch, facts, "nea") as fmod:
        protected, status = fmod._parse_host_facts("nea")
    assert status == "malformed"  # missing file => malformed in py


def test_daemon_resolves_nea_record(monkeypatch):
    with _reloaded_fences(monkeypatch, FACTS_DEFAULT, "nea") as fmod:
        protected, status = fmod._parse_host_facts("nea")
    assert status == "ok"
    assert len(protected) >= 1


@pytest.mark.parametrize("interp", SH_INTERPRETERS)
def test_negative_control_sibling_not_held_is_fence_ok(tmp_path, interp):
    # (b) negative control: sibling present but NOT held open -> not kept by (b),
    # and not by (a)/(c) -> FENCE_OK
    import subprocess, shutil, os
    root = tmp_path / "root"
    root.mkdir()
    repo = root / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    cand = root / "cs-live"
    cand.mkdir()
    sib = root / "cs-live-qa"
    sib.mkdir()
    # sibling NOT held open (no process)
    cands = root / "cands.txt"
    cands.write_text(str(cand) + "\n")
    facts = tmp_path / "facts"
    facts.write_text("host testhost\nprotected testhost /tmp/protected-dummy\n")
    # no commissions file
    r = subprocess.run(
        [interp, str(FENCE), "--classify", "--candidates", str(cands),
         "--root", str(root), "--host", "testhost", "--host-facts", str(facts)],
        capture_output=True, text=True, cwd=str(REPO_ROOT),
    )
    # should be FENCE_OK (exit 0) since sibling not held and no live commission
    assert r.returncode == 0, r.stderr
