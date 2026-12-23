# ENSEMBLE: the `${...}` ExecStart defect (2026-12-22, cross-lane) — the LIVE two-leg proof.
"""The OPT-IN two-leg LIVE proof for the ``${...}`` ExecStart defect.

**THE DEFECT (proven 2026-12-22).**  systemd 255 applies ExecStart-style
variable expansion to the argv items after ``--`` in
``systemd-run … -- /bin/sh -c <agent command>`` BEFORE ``/bin/sh`` runs:

* **Rule 1** — ``${NAME}`` is replaced from the UNIT environment and is
  **EMPTY** when the name is absent there;
* **Rule 2** — when the name IS present it renders the **UNIT's** value,
  silently different from the shell's;
* ``$$`` → ``$``; a bare ``$NAME`` is never touched; ``${#X}`` is eaten too.

**The FALSE-PASS shape is the dangerous direction.**  The guard
``n=${#X}; [ -n "$n" ]`` renders ``n=""`` ⇒ the guard takes the FALSE path
with ``rc=0`` and **NO ERROR**.  A run that only asserts a shell's output
PASSES with the bug still present — which is exactly why this test reads
the unit's stored ExecStart as well as the shell's view.

**The fix** (module ``brace-m1-escape``): ``escape_execstart_argv()`` in
``daemon/services/ram_guard/platform/systemd_bus.py``, applied in
``linux_cgroup.build_service_argv`` so every ``$`` in the payload after
``--`` becomes ``$$`` (systemd renders ``$$`` back to ``$``; the shell
receives EXACTLY what the agent wrote).  This test therefore depends ONLY
on the PUBLIC seams — ``command_to_argv`` / ``build_service_argv`` (through
``LinuxCgroupEnforcer.arm``) — never on the fix's internals.

**BOTH LEGS, ON THE SAME UNIT.**

* **LEG (a) — THE STORED FORM.**  While the payload is ALIVE the unit's
  ``ExecStart`` is read as systemd HOLDS it (``systemctl show -p ExecStart
  --value`` on the bus the arm reported via ``handle.metadata["bus"]``) and
  the ``systemd-run`` CLIENT's own ``/proc/<pid>/cmdline`` is read too (the
  argv exactly as built, before systemd).  Both must carry the ESCAPED
  forms ``$${X}`` and ``$${#X}`` and NOT a bare ``${X}``.
* **LEG (b) — THE SHELL'S VIEW.**  After the bounded payload exits its
  output FILE (an ABSOLUTE ``tmp_path`` path baked into the command — never
  a ``$OUT`` env var, which would itself be expanded) is read and must show
  the shell received the LITERAL and expanded it with SHELL semantics:

  ===========  ==========================================  ==============
  key          expected (fixed)                            at the PRE-FIX base
  ===========  ==========================================  ==============
  ``a``        ``abc``  (``${X}``, X set INSIDE)           ``""``  (Rule 1)
  ``len``      ``3``    (``${#X}``)                        ``""``  (eaten)
  ``plain``    ``abc``  (``$X`` — POSITIVE CONTROL)        ``abc`` (green at both)
  ``dd``       ``<digits>`` (``$$`` = the PID)             ``$``
  ``h``        ``/tmp/brx-home`` (``${HOME}``)             the UNIT's HOME (Rule 2)
  ``pct``      ``%n`` or the unit name (RECORDED, never asserted — ``%``
               specifiers are NOT part of this fix's contract)
  ``guard``    ``TRUE`` (the false-pass leg)               ``FALSE``, rc=0 — DANGEROUS
  ``cgroup``   the unit's cgroup path (isolation, green at both)
  ===========  ==========================================  ==============

**OPT-IN.**  The module is skipped unless
``ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1`` is set: it mints a REAL transient
unit (``MemoryMax=64M``, a bounded ``sleep`` payload — no hog, no network,
no writes outside its own tmp output file).  The capability probe SKIPS with
its reason when transient units are unavailable.  The tracking id is
module-local (``t-brx-execstart-proof``) ⇒ the unit name, and therefore the
release, can only ever touch THIS leg's unit.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pytest

#: The opt-in switch.
LIVE_ENV = "ENSEMBLE_RAM_GUARD_EXECSTART_LIVE"

#: THIS module's tracking id — the unit name is built from it, so the
#: release can only ever reach this leg's own unit
#: (``ensemble-exec-t-brx-execstart-proof.service``).
TRACKING_ID = "t-brx-execstart-proof"

#: How long the payload stays ALIVE so LEG (a) can read the unit while
#: systemd still HOLDS its ``ExecStart`` (a transient unit is GC'd on exit).
PAYLOAD_ALIVE_SECONDS = 8

#: The unit's cap — the ordinary 64 MiB shape (no hog runs here).
BUDGET_BYTES = 64 * 1024 * 1024

#: The HOME the payload assigns to ITSELF — deliberately DIFFERENT from the
#: unit's forwarded HOME, so LEG (b)'s ``h`` key tells Rule 2 apart from the
#: shell's own value.
IN_COMMAND_HOME = "/tmp/brx-home"

#: The payload's own output file (an ABSOLUTE ``tmp_path`` path baked into
#: the command — a ``$OUT`` env var would itself be expanded by systemd).
OUT_NAME = "execstart-payload.out"

#: The unit's forwarded HOME (the Rule-2 source value).
UNIT_HOME_DIR = "unit-home"

pytestmark = pytest.mark.skipif(
    os.environ.get(LIVE_ENV) != "1",
    reason=(
        "opt-in: set %s=1 to run the LIVE two-leg ExecStart proof (it mints "
        "a real transient unit and reads its stored ExecStart while alive)"
        % LIVE_ENV
    ),
)


# ── the read-only systemctl/bus helpers ────────────────────────────────────


def _systemctl(bus: str, args: List[str]) -> "subprocess.CompletedProcess":
    """READ-ONLY ``systemctl [--user] <args…>`` on ``bus``.

    The bus comes from the HANDLE (``metadata["bus"]``) and the client env
    from the ONE bus helper (``client_env``) — a plain ``systemctl show``
    would read the SYSTEM manager and predate the user-bus default.
    """
    from daemon.services.ram_guard.platform import systemd_bus as _st

    argv = _st.systemctl_argv(bus, *args)
    env = _st.client_env(bus, os.geteuid())
    return subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
        check=False,
        env=env,
    )


def _show_value(bus: str, unit: str, prop: str) -> str:
    """One property's RAW value (``--value``) — the verbatim ExecStart text."""
    completed = _systemctl(bus, ["show", "-p", prop, "--value", unit])
    return completed.stdout.decode("utf-8", "replace").strip()


def _show_props(bus: str, unit: str, *props: str) -> Dict[str, str]:
    """PROPERTY=VALUE pairs, read as systemd reports them (never derived)."""
    args = ["show"]
    for prop in props:
        args.extend(["-p", prop])
    args.append(unit)
    completed = _systemctl(bus, args)
    values: Dict[str, str] = {}
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip()
    return values


def _has_bare(text: str, token: str) -> bool:
    """``token`` occurs in ``text`` NOT as the tail of a ``$$`` escape.

    ``$${X}`` CONTAINS the substring ``${X}`` — the escaped form must not
    read as a bare occurrence, or the fix could never satisfy the leg.  The
    occurrence index points at the token's own ``$``, so the ESCAPE is the
    single character immediately before it.
    """
    index = text.find(token)
    while index != -1:
        if index == 0 or text[index - 1] != "$":
            return True
        index = text.find(token, index + 1)
    return False


# ── the payload ────────────────────────────────────────────────────────────


def _payload_script(out_path: Path) -> str:
    """The ``/bin/sh -c`` script — the argv item AFTER ``--``.

    Every ``${…}`` / ``$$`` / ``$X`` / ``%n`` shape lives INSIDE this one
    string, so it is exposed to systemd's expansion exactly as an agent's
    real command would be.  The payload writes to its own ABSOLUTE file and
    then SLEEPS, so LEG (a) can read the unit while systemd still holds it.
    """
    return "\n".join(
        [
            "exec > " + shlex.quote(str(out_path)) + " 2>&1",
            "X=abc",
            "HOME=" + IN_COMMAND_HOME,
            'echo "a=[${X}]"',
            'echo "len=[${#X}]"',
            'echo "plain=[$X]"',
            'echo "dd=[$$]"',
            'echo "h=[${HOME}]"',
            'echo "pct=[%n]"',
            'n=${#X}; if [ -n "$n" ]; then echo guard=TRUE; else echo guard=FALSE; fi',
            'echo "cgroup=[$(cat /proc/self/cgroup)]"',
            "sleep " + str(PAYLOAD_ALIVE_SECONDS),
        ]
    ) + "\n"


_LINE_RE = re.compile(r"^([a-z]+)=\[(.*)\]$")
_FLAG_RE = re.compile(r"^(guard)=(TRUE|FALSE)$")


def _parse_payload(text: str) -> Dict[str, str]:
    """``key=[value]`` lines plus the ``guard=TRUE|FALSE`` flag line."""
    values: Dict[str, str] = {}
    for line in text.splitlines():
        match = _LINE_RE.match(line.strip())
        if match:
            values[match.group(1)] = match.group(2)
            continue
        match = _FLAG_RE.match(line.strip())
        if match:
            values[match.group(1)] = match.group(2)
    return values


def _request(*, argv: List[str], cwd: str, unit_home: str):
    """The enforcer's request — the ALLOW-LIST env subset only.

    The unit's ``Environment=`` property is world-readable, so the request
    never carries the daemon's environment.  ``HOME`` is the UNIT's value
    (deliberately different from the payload's own assignment) — the Rule-2
    discriminator.
    """
    from daemon.services.ram_guard.platform.base import MemoryRequest

    return MemoryRequest(
        argv=list(argv),
        cwd=cwd,
        env={
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": unit_home,
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        },
        stdin=None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        shell=False,
        tracking_id=TRACKING_ID,
        lane="bash",
        instance_id="i-brx-execstart",
    )


# ── the capability (a CLEAN SKIP, never a failure) ─────────────────────────


def test_the_transient_unit_capability_is_present_or_the_test_skips_cleanly():
    """The capability probe — a skip with its REASON, never a failure."""
    from daemon.services.ram_guard.platform.linux_cgroup import probe_capability

    capability = probe_capability()
    if not capability.available:
        pytest.skip(
            "the transient-unit capability is absent (%s) — the ExecStart "
            "two-leg proof is skipped, NOT failed" % capability.reason
        )
    assert capability.available is True


# ── the two-leg proof, ON THE SAME UNIT ────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.timeout(240)
async def test_the_payload_after_the_dash_survives_systemd_execstart_expansion(
    tmp_path: Path,
) -> None:
    """LEG (a) the STORED form + LEG (b) the SHELL's view, on ONE unit."""
    from daemon.services.ram_guard.platform import linux_cgroup as _lc
    from daemon.services.ram_guard.platform.linux_cgroup import (
        LinuxCgroupEnforcer,
        build_unit_name,
        probe_capability,
    )
    from daemon.services.ram_guard.spawn import command_to_argv

    capability = probe_capability()
    if not capability.available:
        pytest.skip(
            "the transient-unit capability is absent (%s) — the ExecStart "
            "two-leg proof is skipped, NOT failed" % capability.reason
        )

    unit_home = str(tmp_path / UNIT_HOME_DIR)
    out_path = tmp_path / OUT_NAME
    command = _payload_script(out_path)
    # The PUBLIC seam the tool lanes use: a shell STRING becomes
    # ``["/bin/sh", "-c", command]`` — exactly the shape systemd mangles.
    argv = command_to_argv(command)
    assert argv[:2] == ["/bin/sh", "-c"], argv
    assert argv[2:] == [command], "command_to_argv must not rewrite the script"

    enforcer = LinuxCgroupEnforcer()
    request = _request(argv=argv, cwd=str(tmp_path), unit_home=unit_home)
    handle = await enforcer.arm(request, BUDGET_BYTES)
    unit = handle.unit or ""
    bus = str((handle.metadata or {}).get("bus") or "")

    record: Dict[str, str] = {}
    client_text = ""
    exec_start = ""
    payload_out = ""
    payload_text = ""
    client_stdout = ""
    try:
        # ── the handle's own facts ──
        assert unit, "the execution must be contained in a unit"
        assert unit == build_unit_name(TRACKING_ID), (unit, TRACKING_ID)
        assert bus, "the handle must record the bus the unit was minted on"
        # WHICH implementation ran — the import-path proof a scratch-patched
        # discrimination run needs (it is printed with the record).
        record["module_file"] = str(getattr(_lc, "__file__", ""))

        # ── wait for the payload to be ALIVE (the unit's MainPID) ──
        props: Dict[str, str] = {}
        main_pid = 0
        for _ in range(120):
            props = _show_props(
                bus, unit, "MainPID", "ControlGroup", "LoadState", "ActiveState"
            )
            main_pid = int(props.get("MainPID", "0") or 0)
            if main_pid:
                break
            await asyncio.sleep(0.1)
        record["main_pid"] = str(main_pid)
        record["control_group"] = props.get("ControlGroup", "")
        record["load_state"] = props.get("LoadState", "")
        record["active_state"] = props.get("ActiveState", "")

        # ── LEG (a) — the STORED form, read WHILE the payload is alive ──
        if main_pid:
            exec_start = _show_value(bus, unit, "ExecStart")
            client_argv = Path("/proc/%d/cmdline" % handle.pid).read_bytes()
            client_text = " ".join(
                part.decode("utf-8", "replace")
                for part in client_argv.split(b"\x00")
                if part
            )

        # ── the payload's exit (bounded by its own sleep) ──
        stdout, _stderr = await asyncio.wait_for(
            handle.process.communicate(), timeout=PAYLOAD_ALIVE_SECONDS + 40
        )
        record["client_rc"] = str(handle.process.returncode)
        client_stdout = (stdout or b"").decode("utf-8", "replace").strip()

        # ── LEG (b) — the SHELL's view, from its OWN output FILE ──
        payload_out = str(out_path)
        payload_text = (
            out_path.read_text(encoding="utf-8", errors="replace")
            if out_path.exists()
            else ""
        )
        record.update(_parse_payload(payload_text))
    finally:
        try:
            enforcer.release(handle)
        except Exception:  # noqa: BLE001 — the cleanup never breaks the leg
            pass

    # ── the record (printed WHOLE: a red leg must still read as numbers) ──
    print("\n=== brace-execstart two-leg record ===")
    print("tracking_id   : %s" % TRACKING_ID)
    print("unit          : %s" % unit)
    print("bus           : %s" % bus)
    print("capability    : %s" % capability.describe())
    print("unit_env_HOME : %s" % unit_home)
    print("in_cmd_HOME   : %s" % IN_COMMAND_HOME)
    print("out_file      : %s" % payload_out)
    print("module        : %s" % record.get("module_file", ""))
    print("--- LEG (a) stored form -------------------------------------")
    print("ExecStart     : %s" % exec_start)
    print("client argv   : %s" % client_text)
    print("--- LEG (b) shell view --------------------------------------")
    for key in (
        "a",
        "len",
        "plain",
        "dd",
        "h",
        "pct",
        "guard",
        "cgroup",
        "main_pid",
        "control_group",
        "load_state",
        "active_state",
        "client_rc",
    ):
        print("%-13s : %r" % (key, record.get(key, "")))
    print("--- payload output file (verbatim) --------------------------")
    print(payload_text.rstrip() or "<EMPTY/ABSENT>")
    print("--- systemd-run client output -------------------------------")
    print(client_stdout or "<EMPTY>")
    print("=== end record ==============================================")

    # ── LEG (a) — systemd must HOLD the escaped form (and the client too) ──
    assert exec_start, (
        "LEG (a): the unit's ExecStart was not readable while the payload was "
        "alive (MainPID=%r load=%r) — the alive window is %ss"
        % (record.get("main_pid"), record.get("load_state"), PAYLOAD_ALIVE_SECONDS)
    )
    assert "$${X}" in exec_start, (
        "LEG (a): the unit's stored ExecStart does NOT carry the escaped "
        "$${X} form — systemd holds the raw ${X} and will eat it. ExecStart=%r"
        % exec_start
    )
    assert "$${#X}" in exec_start, (
        "LEG (a): the unit's stored ExecStart does NOT carry the escaped "
        "$${#X} form (${#X} is eaten too). ExecStart=%r" % exec_start
    )
    assert not _has_bare(exec_start, "${X}"), (
        "LEG (a): a BARE ${X} survives in the unit's stored ExecStart — "
        "systemd expands it from the UNIT env. ExecStart=%r" % exec_start
    )
    assert not _has_bare(exec_start, "${#X}"), (
        "LEG (a): a BARE ${#X} survives in the unit's stored ExecStart. "
        "ExecStart=%r" % exec_start
    )
    assert client_text, "LEG (a): the systemd-run client's cmdline was unreadable"
    assert "$${X}" in client_text, (
        "LEG (a): the client's own argv does NOT carry $$ — the payload was "
        "handed to systemd unescaped. client argv=%r" % client_text
    )
    assert "$${#X}" in client_text, (
        "LEG (a): the client's own argv does NOT carry the escaped $${#X}. "
        "client argv=%r" % client_text
    )
    assert not _has_bare(client_text, "${X}"), (
        "LEG (a): the client's own argv still carries a BARE ${X}. "
        "client argv=%r" % client_text
    )
    assert not _has_bare(client_text, "${#X}"), (
        "LEG (a): the client's own argv still carries a BARE ${#X}. "
        "client argv=%r" % client_text
    )

    # ── LEG (b) — the shell received the literal and expanded it itself ──
    assert payload_text, (
        "LEG (b): the payload wrote NO output file (%s) — client rc=%r "
        "client output=%r" % (payload_out, record.get("client_rc"), client_stdout)
    )
    assert record.get("plain") == "abc", (
        "LEG (b) POSITIVE CONTROL: a bare $X must reach the shell untouched "
        "and expand to abc at base AND at the fix — got %r (record=%r)"
        % (record.get("plain"), record)
    )
    assert record.get("a") == "abc", (
        "LEG (b): the shell did not receive the literal ${X} (Rule 1 — the "
        "value is empty ⇒ systemd ate it). got %r (record=%r)"
        % (record.get("a"), record)
    )
    assert record.get("len") == "3", (
        "LEG (b): ${#X} did not reach the shell (it is eaten too). got %r "
        "(record=%r)" % (record.get("len"), record)
    )
    assert record.get("dd", "").isdigit(), (
        "LEG (b): $$ did not reach the shell as a shell PID (systemd "
        "rendered $$ to $). got %r (record=%r)"
        % (record.get("dd"), record)
    )
    assert record.get("h") == IN_COMMAND_HOME, (
        "LEG (b): ${HOME} rendered the UNIT's HOME instead of the shell's own "
        "assignment (Rule 2). expected %r got %r (record=%r)"
        % (IN_COMMAND_HOME, record.get("h"), record)
    )
    assert record.get("guard") == "TRUE", (
        "LEG (b) FALSE-PASS: the guard n=${#X}; [ -n \"$n\" ] took the FALSE "
        "path with rc=%r and no error (the DANGEROUS shape — the defect is "
        "still present). record=%r" % (record.get("client_rc"), record)
    )
    # `%` specifiers are OUTSIDE this fix's contract — RECORDED, never
    # asserted: a change there is a finding for the next lane, not a red.
    assert record.get("pct"), (
        "LEG (b): the %%n leg produced nothing at all — the payload never "
        "reached it (record=%r)" % (record,)
    )
    # Isolation is ASSERTED, never assumed: the payload's own /proc says it
    # lived in THIS unit's cgroup.
    assert unit in record.get("cgroup", ""), (
        "LEG (b): the payload did not run inside the unit's cgroup: cgroup=%r "
        "unit=%r control_group=%r"
        % (record.get("cgroup"), unit, record.get("control_group"))
    )
