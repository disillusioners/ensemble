# ENSEMBLE-32: platform-fixture rationale — see docs/runbooks/ram-guard-and-unit-bounds.md "Test-platform census"
"""ExecStart metacharacter escaping at the transient-unit seam.

``systemd-run … -- <payload argv>`` hands the payload argv to systemd, which
becomes the transient unit's ``ExecStart=``.  systemd applies ExecStart-style
expansion to that argv BEFORE the payload's ``/bin/sh`` runs (measured on
systemd 255, 2026-12-22): ``$`` is the expansion marker (``$$`` renders one
literal ``$``, ``${NAME}`` is replaced from the UNIT's environment, EMPTY when
absent, a bare ``$NAME`` is left alone).  The builders therefore escape every
payload ``$`` as ``$$`` through :func:`systemd_bus.escape_execstart_argv`.

The live probe leg (``ENSEMBLE_RAM_GUARD_EXECSTART_LIVE=1``) is the EVIDENCE
for the ``%`` decision and the ``;`` / ``$$`` semantics: it mints a REAL
transient unit through ``LinuxCgroupEnforcer().arm()`` and reads the unit's
own ``ExecStart`` plus the payload's output.  It is opt-in only.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

import pytest

from daemon.services.ram_guard.platform import systemd_bus as _st
from daemon.services.ram_guard.platform import linux_cgroup as lc


# ── the helper ─────────────────────────────────────────────────────────────


class TestEscapeHelper:
    def test_every_dollar_is_doubled(self):
        assert _st.escape_execstart_argv(["fix ${VAR} now"]) == ["fix $${VAR} now"]
        assert _st.escape_execstart_argv(["${#X}", "$X", "$$", "a${X}b"]) == [
            "$${#X}",
            "$$X",
            "$$$$",
            "a$${X}b",
        ]

    def test_dollar_free_items_are_byte_identical(self):
        """Positive control: nothing changes when there is nothing to escape."""
        items = ["/bin/sh", "-c", "echo hi", "date +%H", "printf '%s' x"]
        assert _st.escape_execstart_argv(items) == items

    def test_percent_is_not_escaped(self):
        """Measured: systemd does not expand ``%`` specifiers at this seam."""
        assert _st.escape_execstart_argv(["date +%H", "printf '%s'"]) == [
            "date +%H",
            "printf '%s'",
        ]

    def test_returns_a_new_list_and_stringifies(self):
        src = ["$A"]
        out = _st.escape_execstart_argv(src)
        assert out == ["$$A"] and src == ["$A"]
        assert _st.escape_execstart_argv(iter([1])) == ["1"]

    def test_empty(self):
        assert _st.escape_execstart_argv([]) == []


# ── the ram_guard builder (linux_cgroup) ───────────────────────────────────


def _lc_argv(payload, **kwargs):
    return lc.build_service_argv(
        tracking_id="t-esc",
        argv=payload,
        memory_max_bytes=64 * 1024 * 1024,
        **kwargs,
    )


class TestLinuxCgroupBuilder:
    def test_string_command_payload_is_escaped(self):
        cmd = 'echo "${X}" $Y $$'
        argv = _lc_argv(["/bin/sh", "-c", cmd])
        after = argv[argv.index("--") + 1:]
        assert after == ["/bin/sh", "-c", 'echo "$${X}" $$Y $$$$']

    def test_list_command_payload_is_escaped(self):
        argv = _lc_argv(["echo", "a", "${1}", "%s"])
        after = argv[argv.index("--") + 1:]
        assert after == ["echo", "a", "$${1}", "%s"]

    def test_head_flags_are_untouched_including_setenv_values(self):
        """A ``--setenv`` VALUE with ``$`` is NOT ExecStart: never escaped."""
        argv = _lc_argv(
            ["/bin/true"],
            env={"PATH": "/usr/bin:/bin", "HOME": "/home/$USER"},
        )
        sep = argv.index("--")
        head = argv[:sep]
        assert "--setenv=HOME=/home/$USER" in head
        assert "--setenv=PATH=/usr/bin:/bin" in head
        assert not any("$$" in item for item in head)

    def test_dollar_free_argv_unchanged(self):
        argv = _lc_argv(["/bin/true"])
        assert argv[argv.index("--") + 1:] == ["/bin/true"]

    def test_both_buses(self):
        for bus in (_st.BUS_USER, _st.BUS_SYSTEM):
            argv = _lc_argv(["/bin/sh", "-c", "${X}"], bus=bus)
            assert argv[argv.index("--") + 1:] == ["/bin/sh", "-c", "$${X}"]


# ── the upgrade builder (upgrade_journal) ──────────────────────────────────


def _uj():
    from daemon.tools import upgrade_journal as uj

    return uj


class TestUpgradeBuilder:
    def test_inner_argv_is_escaped(self):
        uj = _uj()
        inner = ["bash", "restart.sh", "live", "--reason", "fix ${VAR} now"]
        argv = uj.build_service_argv(
            inner, "r-esc-1", "user", {}, Path("/tmp/x.log")
        )
        assert argv[argv.index("--") + 1:] == [
            "bash",
            "restart.sh",
            "live",
            "--reason",
            "fix $${VAR} now",
        ]

    def test_setenv_value_is_untouched(self):
        uj = _uj()
        argv = uj.build_service_argv(
            ["bash", "x"], "r-esc-2", "user", {"K": "a$b"}, Path("/tmp/x.log")
        )
        sep = argv.index("--")
        assert "--setenv=K=a$b" in argv[:sep]
        assert not any("$$" in item for item in argv[:sep])

    def test_dollar_free_inner_argv_stays_byte_identical(self):
        """The existing survivorship pin's shape: no ``$`` ⇒ no change."""
        uj = _uj()
        for inner in (["promote.sh", "sandbox"], ["restart.sh"], ["x"]):
            argv = uj.build_service_argv(inner, "r-X", "user", {}, Path("/tmp/x"))
            assert argv[argv.index("--") + 1:] == inner

    def test_both_buses(self):
        uj = _uj()
        for bus in (_st.BUS_USER, _st.BUS_SYSTEM):
            argv = uj.build_service_argv(
                ["bash", "-c", "$${X}"], "r-esc-3", bus, {}, Path("/tmp/x")
            )
            assert argv[argv.index("--") + 1:] == ["bash", "-c", "$$$${X}"]

    def test_escaped_exactly_once(self):
        """No caller pre-escapes: one build ⇒ exactly one doubling."""
        uj = _uj()
        argv = uj.build_service_argv(
            ["bash", "-c", "$"], "r-esc-4", "user", {}, Path("/tmp/x")
        )
        assert argv[argv.index("--") + 1:] == ["bash", "-c", "$$"]


# ── the MODEL round-trip (a model, NOT the proof) ──────────────────────────
#
# This is a faithful-but-tiny MODEL of systemd 255's ExecStart expansion as
# measured on this host.  It is NOT the proof (the live probe is): it pins
# the INVARIANT "escape ⇒ the shell sees the original bytes" against the
# measured rules, so a regression in the helper is caught without a unit.


def _model_systemd_expand(text: str, unit_env: dict) -> str:
    """Model: ``$$``→``$``; ``${NAME}``→unit-env else ``""``; ``$NAME`` as-is."""
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch != "$":
            out.append(ch)
            i += 1
            continue
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if nxt == "$":
            out.append("$")
            i += 2
            continue
        if nxt == "{":
            end = text.find("}", i + 2)
            if end == -1:
                out.append(ch)
                i += 1
                continue
            name = text[i + 2:end]
            # ${NAME:-default} and friends pass through (measured).
            if any(op in name for op in (":-", ":", "#", "%", "/")):
                out.append(text[i:end + 1])
            else:
                out.append(str(unit_env.get(name, "")))
            i = end + 1
            continue
        out.append(ch)  # a bare $NAME is never touched
        i += 1
    return "".join(out)


class TestModelRoundTrip:
    """Clearly labelled as a MODEL, not the proof (see the live probe)."""

    @pytest.mark.parametrize(
        "payload",
        ["${X}", "${#X}", "$X", "$$", "a${X}b", "fix ${VAR} now", "date +%H"],
    )
    def test_escape_then_model_expand_reproduces_the_original(self, payload):
        unit_env = {"X": "unit-value"}  # a DIFFERENT value than the shell's
        escaped = _st.escape_execstart_argv([payload])[0]
        assert _model_systemd_expand(escaped, unit_env) == payload

    def test_the_model_shows_the_UNESCAPED_damage(self):
        """Why the escape exists: without it ${X} renders the UNIT's value."""
        unit_env = {"X": "unit-value"}
        assert _model_systemd_expand("${X}", unit_env) == "unit-value"
        assert _model_systemd_expand("${MISSING}", unit_env) == ""
        assert _model_systemd_expand("$X", unit_env) == "$X"
        assert _model_systemd_expand("$$", unit_env) == "$"


# ── the live probe (opt-in) ────────────────────────────────────────────────

#: The opt-in switch for the live probe leg.
LIVE_ENV = "ENSEMBLE_RAM_GUARD_EXECSTART_LIVE"

#: The probe unit's cap — 64 MiB, the house probe shape.
PROBE_MEMORY_MAX_BYTES = 64 * 1024 * 1024

_live_only = pytest.mark.skipif(
    os.environ.get(LIVE_ENV) != "1",
    reason=(
        "opt-in: set %s=1 to mint a REAL transient unit and read its "
        "ExecStart (the evidence for the %% decision)" % LIVE_ENV
    ),
)


def _execstart_value(unit: str, bus: str) -> str:
    """The unit's OWN ``ExecStart`` value, verbatim (READ-ONLY show)."""
    argv = _st.systemctl_argv(bus, "show", "-p", "ExecStart", "--value", unit)
    completed = subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_st.client_env(bus),
        timeout=20,
        check=False,
    )
    return completed.stdout.decode("utf-8", "replace").strip()


async def _probe(label: str, payload_argv, tmp_path) -> None:
    """Mint ONE unit running ``payload_argv``; print ExecStart + output verbatim."""
    from daemon.services.ram_guard.platform.base import MemoryRequest
    from daemon.services.ram_guard.platform.linux_cgroup import probe_capability

    capability = probe_capability()
    if not capability.available:
        pytest.skip(
            "the containment capability is absent (%s) — the live probe is "
            "skipped, NOT failed" % capability.reason
        )

    enforcer = lc.LinuxCgroupEnforcer()
    request = MemoryRequest(
        argv=list(payload_argv),
        cwd=str(tmp_path),
        tracking_id="t-execstart-probe",
    )
    handle = await enforcer.arm(request, PROBE_MEMORY_MAX_BYTES)
    try:
        bus = str((handle.metadata or {}).get("bus") or _st.BUS_USER)
        execstart = _execstart_value(handle.unit, bus)
        out, _ = await asyncio.wait_for(handle.process.communicate(), timeout=60)
        print("\n[PROBE %s] ExecStart verbatim: %s" % (label, execstart))
        print(
            "[PROBE %s] shell output verbatim: %s"
            % (label, out.decode("utf-8", "replace").strip())
        )
    finally:
        try:
            enforcer.release(handle)
        except Exception:  # noqa: BLE001 — the cleanup never breaks the probe
            pass


@_live_only
@pytest.mark.asyncio
async def test_probe_execstart_metacharacter_semantics(tmp_path):
    """MEASURE ``%`` / ``;`` / ``$$`` at the ExecStart seam (opt-in).

    (a) ``%`` specifiers: ``%n`` / ``%h`` / ``%%``;
    (b) ``;`` survival: ``'a;b'`` quoted in the string form, and one argv
        item in the list form;
    (c) ``$$`` → shell PID semantics (a NUMBER when it reaches the shell);
    plus ``$HOME`` (bare) vs ``${HOME}`` (brace) as the control pair.
    """
    await _probe(
        "string-command",
        [
            "/bin/sh",
            "-c",
            "echo pct_n=[%n] pct_h=[%h] pct_pct=[%%] sc=['a;b'] "
            "pid=[$$] home=[$HOME] brace=[${HOME}]; sleep 5",
        ],
        tmp_path,
    )
    await _probe(
        "list-argv",
        ["/bin/echo", "list_sc=[a;b]", "list_pct=[%n]", "list_pid=[$$]"],
        tmp_path,
    )
