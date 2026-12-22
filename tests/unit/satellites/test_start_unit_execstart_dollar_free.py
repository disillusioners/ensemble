"""ExecStart `$`-free tripwire for the satellite start argv (brace-m3 audit).

THE CLASS (proven 2026-12-22): systemd 255 applies ExecStart-style variable
expansion to the argv items a ``systemd-run`` client places AFTER ``--`` —
``${NAME}`` is replaced from the UNIT environment (EMPTY when absent), ``$$``
becomes ``$``, and a bare ``$NAME`` is left alone.  A ``$`` that reaches that
slice from a non-static source therefore MANGLES the payload's argv.

The satellite lane's verdict is NOT-AFFECTED because every element it puts
after ``--`` is static:

* :data:`daemon.satellites.manifest._COMMAND_TEMPLATE` — the literal pair
  ``("{release}/ensemble-prod", "satellite-exec")``;
* ``{release}`` is substituted with the arming gate's release DIRECTORY
  (``daemon/satellites/ensure.py::_execstart_from_manifest``), i.e. a
  filesystem path, never agent text;
* the fenced rig's argv is ``sys.executable -m daemon.satellites.satellite_exec
  --install-dir <dir> --manifest fenced --deployment dev-fenced-rig`` —
  static tokens plus operator paths.

This module PINS that invariant so the verdict cannot rot: if a manifest
command ever gains a ``$`` (a shell-ish token, a template that is not
``{release}``), these tests go red BEFORE the mangling reaches a live unit.

DELIBERATELY NOT PINNED (the honest residual, stated here rather than
asserted): ``daemon/satellites/start_unit.py::_validate_unit_inputs`` only
requires each argv element to be a non-empty string — it does NOT refuse a
``$``.  An install root / release directory that itself carries ``$`` (an
operator-path choice) would still be mangled today; the argv builder's job is
to emit the elements verbatim, not to launder operator paths.
"""

from __future__ import annotations

from daemon.satellites import manifest as M
from daemon.satellites.ensure import _FENCED_TOKEN, _execstart_from_manifest
from daemon.satellites.start_unit import build_systemd_run_argv

#: A plain, `$`-free release directory (the shape the frozen exe resolves to).
RELEASE_DIR = "/opt/ens/releases/0.32.134"

#: Fenced-rig unit token (never a live/env token).
TOKEN = "dev-fenced-rig"


def _tail(argv: list[str]) -> list[str]:
    """The items after the ``--`` separator (the ExecStart-expanded slice)."""
    return argv[argv.index("--") + 1:]


def _assert_dollar_free(parts: tuple[str, ...]) -> None:
    for part in parts:
        assert "$" not in part, (
            f"ExecStart element {part!r} carries '$' — systemd 255 expands "
            "${NAME}/$$ on the post-'--' slice and would mangle it"
        )


def test_manifest_commands_are_dollar_free():
    """Both built manifests carry static, `$`-free command templates."""
    for manifest in (M.load_manifest(), M.fenced_rig_manifest()):
        command = tuple(manifest.command)
        assert command, "manifest command must never be empty"
        _assert_dollar_free(command)
        # The only template token is {release} — anything else is a new,
        # unvetted substitution point.
        for token in command:
            residue = token.replace("{release}", "")
            assert "{" not in residue and "}" not in residue, (
                f"manifest command element {token!r} carries an unexpected "
                "template token (only {release} is substituted)"
            )


def test_execstart_from_manifest_is_dollar_free_and_verbatim():
    """`{release}` materialises to the release dir and rides argv verbatim."""
    for manifest in (M.load_manifest(), M.fenced_rig_manifest()):
        execstart = _execstart_from_manifest(manifest, RELEASE_DIR)
        assert execstart, "materialised execstart must not be empty"
        _assert_dollar_free(execstart)
        assert execstart[0] == f"{RELEASE_DIR}/ensemble-prod"
        assert execstart[-1] == "satellite-exec"

        plan = build_systemd_run_argv(
            env_token=TOKEN,
            execstart=execstart,
            install_dir="/opt/ens",
        )
        # The post-'--' slice is the ExecStart-expanded surface: it must equal
        # the materialised argv byte-for-byte (nothing added, nothing eaten).
        assert _tail(plan.argv) == list(execstart)
        _assert_dollar_free(tuple(_tail(plan.argv)))


def test_fenced_rig_static_tokens_are_dollar_free():
    """The fenced rig's argv is static tokens plus operator paths."""
    assert _FENCED_TOKEN == "dev-fenced-rig"
    _assert_dollar_free(
        (_FENCED_TOKEN, "fenced", "daemon.satellites.satellite_exec", "-m", "--install-dir")
    )
