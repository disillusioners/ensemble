"""The ARMING GATE (D2, plan §6) — five legs; any failure ⇒ skipped-gate.

The kingdom-node arms the satellite ensure ONLY when every leg passes. The
result (``GateResult``) is memoised ONCE by the caller (lifespan start). This
module is dependency-light so the gate is unit-testable with injected values
(no real ``/proc``, no frozen binary, no DB).

Kill switch (leg 0, operator): the env var ``ENSEMBLE_SATELLITES_ENSURE`` set
to a false token (``0`` / ``false`` / ``no`` / ``off`` — case-insensitive,
whitespace-trimmed; mirrors ``daemon.config._PROACTIVE_FALSE_BOOLS``) makes
the gate SHORT-CIRCUIT to ``armed=False`` with the single reason
``disabled-by-operator`` BEFORE any other leg (``evaluate_arming_gate``'s
``ensure_switch``). Downstream that is the existing not-armed path: ONE
``skipped-gate`` audit row, no probe, no signal, no unit. Any other value
(including ``1``) and an ABSENT variable leave the gate unchanged.

Five legs (reason code on failure):
  1. **Role** — ``role-public-surface``. The full MAIN role only: a process
     that resolves to ``public-surface`` is the satellite itself and must not
     arm. NEUTRAL / ``main-fenced`` pass. Same resolver the app uses
     (``daemon.services.standalone_mode.read_role_from_env`` / ``resolve_role``),
     ENV-only channel.
  2. **Identity** — ``env-unresolved``. ``_self_env_marker()`` must resolve an
     env (explicit marker OR auto-derive). Auto-derived ``live`` is ACCEPTED;
     ``None`` refuses. Provenance (``explicit`` / ``derived``) is recorded.
  3. **Install layout** — ``install-layout-missing``.
     ``resolve_self_install_dir()`` must have ``current/`` + ``releases/`` (a
     source-tree / dev root refuses).
  4. **Physical identity (C1)** — ``not-frozen`` / ``exe-not-under-releases``.
     ``sys.frozen`` AND ``Path(executable).resolve()`` under
     ``<install_root>/releases/<ver>/ensemble-prod`` (both sides ``.resolve()``).
  5. **Manifest row** — ``manifest-row-missing`` / ``deployment-not-armed``.
     The resolved env must name an ARMED deployment row.

Boot-smoke hardening (extra reasons): ``main-port-ephemeral`` (main port
``None`` / ``0`` / in the ephemeral band ``32768–60999``) and
``exe-not-current-release`` — arming REQUIRES ``<install_root>/current`` to
resolve to ``Path(executable).resolve().parent`` (the exe IS the current
release). If ``current`` exists but resolves to a DIFFERENT release dir, the
process is a STAGED boot-smoke of a not-yet-promoted release that happens to
pass C1 (frozen + under ``releases/``) — it must not arm. A legitimately
promoted live main has ``current -> releases/<ver>`` equal to the exe's
release dir, so it passes. (A missing ``current`` is already refused by leg 3.)

Platform: ``platform-unsupported`` for anything but ``linux`` (macOS kingdom-
nodes skip the whole ensure — fail closed).

Pytest: :func:`resolve_arming_gate` returns ``pytest-default-off`` under a
pytest run — the ambient auto-derive must never arm in tests.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple, Union

from . import manifest as M
from . import version as V
from .manifest import ManifestError, SatelliteManifest

__all__ = [
    "GateResult",
    "evaluate_arming_gate",
    "resolve_arming_gate",
    "REASON_ROLE_PUBLIC_SURFACE",
    "REASON_ENV_UNRESOLVED",
    "REASON_INSTALL_LAYOUT_MISSING",
    "REASON_NOT_FROZEN",
    "REASON_EXE_NOT_UNDER_RELEASES",
    "REASON_MANIFEST_ROW_MISSING",
    "REASON_DEPLOYMENT_NOT_ARMED",
    "REASON_MAIN_PORT_EPHEMERAL",
    "REASON_EXE_NOT_CURRENT_RELEASE",
    "REASON_PYTEST_DEFAULT_OFF",
    "REASON_PLATFORM_UNSUPPORTED",
    "REASON_DISABLED_BY_OPERATOR",
    "ENSURE_SWITCH_ENV",
    "FALSE_SWITCH_TOKENS",
]

#: Reason-code vocabulary (exact strings the audit / tests pin).
REASON_ROLE_PUBLIC_SURFACE = "role-public-surface"
REASON_ENV_UNRESOLVED = "env-unresolved"
REASON_INSTALL_LAYOUT_MISSING = "install-layout-missing"
REASON_NOT_FROZEN = "not-frozen"
REASON_EXE_NOT_UNDER_RELEASES = "exe-not-under-releases"
REASON_MANIFEST_ROW_MISSING = "manifest-row-missing"
REASON_DEPLOYMENT_NOT_ARMED = "deployment-not-armed"
REASON_MAIN_PORT_EPHEMERAL = "main-port-ephemeral"
REASON_EXE_NOT_CURRENT_RELEASE = "exe-not-current-release"
REASON_PYTEST_DEFAULT_OFF = "pytest-default-off"
REASON_PLATFORM_UNSUPPORTED = "platform-unsupported"
#: Kill switch (leg 0): the operator set ``ENSEMBLE_SATELLITES_ENSURE`` to a
#: false token — the gate short-circuits before every other leg.
REASON_DISABLED_BY_OPERATOR = "disabled-by-operator"

#: The operator kill-switch env var (absent ⇒ unchanged behaviour).
ENSURE_SWITCH_ENV = "ENSEMBLE_SATELLITES_ENSURE"

#: The house FALSE tokens (whitespace-trimmed, case-insensitive). Mirrors
#: ``daemon.config._PROACTIVE_FALSE_BOOLS`` — kept as a local frozenset so the
#: gate stays dependency-light (importing ``daemon.config`` pulls pydantic +
#: yaml); ``tests/unit/satellites/test_identity.py`` pins the equality.
FALSE_SWITCH_TOKENS: frozenset[str] = frozenset({"0", "false", "no", "off"})

_EPHEMERAL_LO = 32768
_EPHEMERAL_HI = 60999


@dataclass(frozen=True)
class GateResult:
    """Outcome of the five-leg arming gate."""

    armed: bool
    reasons: Tuple[str, ...]
    env_name: Optional[str]
    env_source: Optional[str]  # "explicit" | "derived" | "none"
    install_root: Optional[str]
    release_dir: Optional[str]
    release_version: Optional[str]
    detail: str


def _resolve_role(role_env: Optional[str]) -> Optional[str]:
    """Resolve the role via the app's resolver (ENV-only channel)."""
    try:
        from daemon.services.standalone_mode import resolve_role as _rr

        return _rr(role_env, None)
    except Exception:  # noqa: BLE001 — fall back to the exact marker compare
        if isinstance(role_env, str):
            v = role_env.strip().lower()
            return v if v in ("public-surface", "main-fenced") else None
        return None


def _has_install_layout(root: Optional[Path]) -> bool:
    if root is None:
        return False
    try:
        return root.is_dir() and (root / "current").is_dir() and (root / "releases").is_dir()
    except OSError:  # pragma: no cover - defensive
        return False


def _exe_under_releases(exe: Path, install_root: Optional[Path]) -> bool:
    """True iff ``exe`` is exactly ``<install_root>/releases/<ver>/ensemble-prod``."""
    try:
        resolved = exe.resolve()
    except OSError:  # pragma: no cover
        return False
    if resolved.name != "ensemble-prod":
        return False
    if resolved.parent.parent.name != "releases":
        return False
    if install_root is None:
        return False
    try:
        return resolved.parent.parent.parent == install_root.resolve()
    except OSError:  # pragma: no cover
        return False


def _normalise_env_source(
    env_marker: Optional[str], env_source: Optional[str]
) -> Optional[str]:
    if env_marker is None:
        return "none"
    if env_source == "explicit":
        return "explicit"
    if env_source == "derived":
        return "derived"
    return env_source


def _ensure_switch_disabled(ensure_switch: Optional[str]) -> bool:
    """True iff the kill switch carries an explicit FALSE token.

    Absent / empty / any non-false value (including ``1``) ⇒ NOT disabled.
    """
    if ensure_switch is None:
        return False
    token = str(ensure_switch).strip().lower()
    if not token:
        return False
    return token in FALSE_SWITCH_TOKENS


def evaluate_arming_gate(
    frozen: bool = False,
    executable: str = "",
    role_env: Optional[str] = None,
    env_marker: Optional[str] = None,
    env_source: Optional[str] = None,
    install_dir: Union[str, Path, None] = None,
    manifest: Optional[SatelliteManifest] = None,
    main_port: Optional[int] = None,
    platform: str = "linux",
    ensure_switch: Optional[str] = None,
) -> GateResult:
    """Evaluate all five legs from INJECTED values (pure; no I/O beyond stat).

    Every argument is injectable so each leg is unit-testable. Reasons
    accumulate (all failures are reported, not just the first).

    ``ensure_switch`` is the operator kill switch (the raw
    ``ENSEMBLE_SATELLITES_ENSURE`` value). A FALSE token short-circuits the
    gate to :data:`REASON_DISABLED_BY_OPERATOR` BEFORE any other leg — no
    reason from any leg is reported alongside it.
    """
    # --- leg 0: operator kill switch (SHORT-CIRCUIT) ----------------------
    if _ensure_switch_disabled(ensure_switch):
        return GateResult(
            armed=False,
            reasons=(REASON_DISABLED_BY_OPERATOR,),
            env_name=env_marker,
            env_source=_normalise_env_source(env_marker, env_source),
            install_root=None,
            release_dir=None,
            release_version=None,
            detail="skipped-gate: " + REASON_DISABLED_BY_OPERATOR,
        )

    reasons: list[str] = []

    install_root: Optional[Path] = None
    if install_dir is not None:
        try:
            install_root = Path(install_dir).resolve()
        except OSError:  # pragma: no cover
            install_root = None

    # --- platform ---------------------------------------------------------
    if platform != "linux":
        reasons.append(REASON_PLATFORM_UNSUPPORTED)

    # --- leg 1: role ------------------------------------------------------
    if _resolve_role(role_env) == "public-surface":
        reasons.append(REASON_ROLE_PUBLIC_SURFACE)

    # --- leg 2: identity --------------------------------------------------
    if env_marker is None:
        reasons.append(REASON_ENV_UNRESOLVED)

    # --- leg 3: install layout -------------------------------------------
    if not _has_install_layout(install_root):
        reasons.append(REASON_INSTALL_LAYOUT_MISSING)

    # --- leg 4: physical identity (C1) -----------------------------------
    release_dir: Optional[str] = None
    release_version: Optional[str] = None
    exe_path = Path(executable) if executable else None
    if exe_path is not None:
        try:
            release_version = V.read_exe_release(str(exe_path.resolve()))
        except OSError:  # pragma: no cover
            release_version = None
        if release_version is not None:
            try:
                release_dir = str(exe_path.resolve().parent)
            except OSError:  # pragma: no cover
                release_dir = None
    if not frozen:
        reasons.append(REASON_NOT_FROZEN)
    elif exe_path is None or not _exe_under_releases(exe_path, install_root):
        reasons.append(REASON_EXE_NOT_UNDER_RELEASES)

    # --- leg 5: manifest row present AND armed ---------------------------
    if manifest is None:
        reasons.append(REASON_MANIFEST_ROW_MISSING)
    else:
        try:
            M.resolve_armed_deployment(manifest, env_marker)
        except ManifestError as exc:
            # M6: classify on the TYPED reason attached at the manifest raise
            # sites — never on a message prefix (messages are human detail).
            if exc.reason == REASON_DEPLOYMENT_NOT_ARMED:
                reasons.append(REASON_DEPLOYMENT_NOT_ARMED)
            else:
                reasons.append(REASON_MANIFEST_ROW_MISSING)
        except Exception:  # noqa: BLE001
            # FAIL CLOSED: a resolver exception that is not a typed
            # ManifestError (duck-typed / broken manifest) cannot PROVE the
            # row is armed → refuse like a missing row; never raise from the
            # gate (the typed-ManifestError classification above is unchanged).
            reasons.append(REASON_MANIFEST_ROW_MISSING)

    # --- boot-smoke hardening --------------------------------------------
    if main_port is None or main_port == 0 or (_EPHEMERAL_LO <= main_port <= _EPHEMERAL_HI):
        reasons.append(REASON_MAIN_PORT_EPHEMERAL)

    if install_root is not None and exe_path is not None:
        try:
            current = install_root / "current"
            # Arming REQUIRES the exe to be the CURRENT release. If `current`
            # exists but resolves to a DIFFERENT release dir, this is a staged
            # boot-smoke of a not-yet-promoted release → refuse. A legitimately
            # promoted live main has current -> releases/<ver> == exe.parent.
            # A missing `current` is already refused by leg 3 — do not
            # double-report it here.
            if current.exists() and current.resolve() != exe_path.resolve().parent:
                reasons.append(REASON_EXE_NOT_CURRENT_RELEASE)
        except OSError:
            # M1 FAIL CLOSED: an unreadable `current` (EACCES / ELOOP / …)
            # cannot PROVE the exe is the current release — refuse like every
            # sibling leg instead of silently passing the hardening check.
            reasons.append(REASON_EXE_NOT_CURRENT_RELEASE)

    armed = not reasons
    gs_env_source = _normalise_env_source(env_marker, env_source)
    detail = (
        "armed"
        if armed
        else "skipped-gate: " + ", ".join(reasons)
    )
    return GateResult(
        armed=armed,
        reasons=tuple(reasons),
        env_name=env_marker,
        env_source=gs_env_source,
        install_root=str(install_root) if install_root is not None else None,
        release_dir=release_dir,
        release_version=release_version,
        detail=detail,
    )


def _pytest_active() -> bool:
    return ("PYTEST_CURRENT_TEST" in os.environ) or ("pytest" in sys.modules)


def _platform_name() -> str:
    if sys.platform.startswith("linux"):
        return "linux"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return sys.platform


def resolve_arming_gate(
    manifest: SatelliteManifest,
    *,
    main_port: Optional[int] = None,
    platform: Optional[str] = None,
) -> GateResult:
    """Collect the REAL values and evaluate the gate.

    Under a pytest run this returns ``pytest-default-off`` (the ambient
    auto-derive must never arm in tests). In production it reads the marker,
    install root, frozen flag, role and the operator kill switch
    (``ENSEMBLE_SATELLITES_ENSURE``) from the live daemon and delegates to
    :func:`evaluate_arming_gate`.
    """
    if _pytest_active():
        return GateResult(
            armed=False,
            reasons=(REASON_PYTEST_DEFAULT_OFF,),
            env_name=None,
            env_source=None,
            install_root=None,
            release_dir=None,
            release_version=None,
            detail="skipped-gate: pytest detected → default-off",
        )

    env_marker: Optional[str] = None
    env_source = "none"
    try:
        from daemon.tools.upgrade_tools import _self_env_marker, _self_env_source

        env_marker = _self_env_marker()
        raw_source = _self_env_source()
        if env_marker is None:
            env_source = "none"
        elif raw_source == "explicit":
            env_source = "explicit"
        else:
            env_source = "derived"
    except Exception:  # noqa: BLE001 — never raise from the gate
        env_marker, env_source = None, "none"

    role_env: Optional[str] = None
    try:
        from daemon.services.standalone_mode import read_role_from_env

        role_env = read_role_from_env()
    except Exception:  # noqa: BLE001
        role_env = os.environ.get("ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE")

    install_dir = None
    try:
        from daemon.services.port_ownership import resolve_self_install_dir

        install_dir = resolve_self_install_dir()
    except Exception:  # noqa: BLE001
        install_dir = None

    return evaluate_arming_gate(
        frozen=bool(getattr(sys, "frozen", False)),
        executable=sys.executable,
        role_env=role_env,
        env_marker=env_marker,
        env_source=env_source,
        install_dir=install_dir,
        manifest=manifest,
        main_port=main_port,
        platform=platform if platform is not None else _platform_name(),
        ensure_switch=os.environ.get(ENSURE_SWITCH_ENV),
    )
