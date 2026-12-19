"""``satellite-exec`` release-internal entry (D11, D12).

Usage::

    python -m daemon.satellites.satellite_exec \\
        --install-dir DIR [--deployment NAME] [--manifest design|fenced]

Builds the child environment from ``<INSTALL_DIR>/.env`` via the house
loader + allow-list + precedence (unit-owned values from the manifest ROW
only), then execs the satellite ONCE with an environment built solely from
``env_allow ∪ env_unit_owned`` (W6). No supervisor loop, no retry ladder.

Manifest selection:
  * ``--manifest design`` (default) → :func:`manifest.load_manifest` — the
    PRODUCTION manifest (live armed). This is the ExecStart the kingdom-node
    launches.
  * ``--manifest fenced`` → :func:`manifest.fenced_rig_manifest` — the only
    manifest the rig may arm (``dev-fenced-rig`` @ 127.0.0.1:19872).

Deployment selection (v1 arms LIVE only): ``--deployment`` if given, else the
``ENSEMBLE_SELF_ENV`` marker if set, else the manifest's default
(``live`` for design, ``dev-fenced-rig`` for fenced).

Keeps the ``.env``-beside-the-binary refusal (wrapper F-1).

Exit codes mirror the wrapper: 78 = refuse, 75 = boot tempfail (propagated
from the child), 0 = clean.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Optional

from . import env_assembly as EA
from . import manifest as M
from .manifest import SatelliteManifest

_ROLE_GUARD_VALUE = "public-surface"


def _resolve_install_dir(cli_value: Optional[str] = None) -> str:
    if cli_value:
        return os.path.abspath(cli_value)
    env = os.environ.get("ENSEMBLE_INSTALL_DIR")
    if env:
        return os.path.abspath(env)
    return os.path.abspath(os.getcwd())


def _load_manifest(kind: str) -> SatelliteManifest:
    if kind == "fenced":
        return M.fenced_rig_manifest()
    if kind == "design":
        return M.load_manifest()
    raise ValueError(f"unknown manifest kind {kind!r}")


def _resolve_deployment_name(
    manifest: SatelliteManifest, cli_value: Optional[str], manifest_kind: str
) -> str:
    if cli_value:
        return cli_value
    env_marker = os.environ.get("ENSEMBLE_SELF_ENV", "").strip()
    if env_marker:
        return env_marker
    if manifest_kind == "fenced":
        return M.FENCED_DEPLOYMENT_NAME
    return M.LIVE_DEPLOYMENT_NAME


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="satellite-exec")
    parser.add_argument("--install-dir", default=None)
    parser.add_argument("--deployment", default=None)
    parser.add_argument("--manifest", choices=("design", "fenced"), default="design")
    args = parser.parse_args(argv)

    install_dir = _resolve_install_dir(args.install_dir)

    try:
        manifest = _load_manifest(args.manifest)
    except Exception as exc:  # noqa: BLE001 — a bad manifest is a refusal
        print(f"satellite-exec: FATAL: manifest load failed: {exc}", file=sys.stderr)
        return 78

    deployment_name = _resolve_deployment_name(manifest, args.deployment, args.manifest)

    # .env-beside-the-binary refusal (wrapper F-1): the frozen entry
    # (run_app.py) loads a .env from the executable's own directory AFTER
    # exec, which would restore every key the allow-list dropped. Refuse
    # any layout where that .env exists.
    binary_dir = os.path.dirname(os.path.realpath(sys.executable))
    if os.path.exists(os.path.join(binary_dir, ".env")):
        print(
            f"satellite-exec: FATAL: a .env exists beside the binary "
            f"({os.path.join(binary_dir, '.env')}) — refusing (exit 78)",
            file=sys.stderr,
        )
        return 78

    # Build the child env (never mutates os.environ).
    try:
        child_env = EA.assemble_child_env(install_dir, manifest, deployment_name)
    except (EA.SatellitesEnvAssemblyError, M.ManifestError) as exc:
        print(f"satellite-exec: FATAL: {exc}", file=sys.stderr)
        return 78

    # Role guard — fail closed (mirrors wrapper).
    role = child_env.get("ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE", "")
    if role != _ROLE_GUARD_VALUE:
        print(
            f"satellite-exec: FATAL: role={role!r} is not "
            f"{_ROLE_GUARD_VALUE!r} — refusing (exit 78)",
            file=sys.stderr,
        )
        return 78

    # cd into install dir so config.yaml / .env resolve (wrapper does this).
    try:
        os.chdir(install_dir)
    except OSError as exc:
        print(f"satellite-exec: FATAL: cannot cd to {install_dir}: {exc}", file=sys.stderr)
        return 78

    # Exec the satellite ONCE. env is built solely from env_allow ∪
    # env_unit_owned (no inheritance). os.execve replaces this process image.
    cmd = [sys.executable, "-m", "daemon"]
    try:
        os.execve(sys.executable, cmd, child_env)
    except OSError as exc:
        print(f"satellite-exec: FATAL: exec failed: {exc}", file=sys.stderr)
        return 78
    return 0  # unreachable


if __name__ == "__main__":
    sys.exit(main())
