"""Manifest / data layer for the SATELLITES satellite (D3, plan §6).

This is the release-versioned satellite manifest (Phase 1, USER-BUS pivot).
It replaces the Phase-0 prototype's single fenced row with the full design
manifest:

* the **21 allow-list NAMES** (the wrapper's ``ALLOWED_ENV_NAMES``);
* the **8 unit-owned NAMES** (the wrapper's 6 ``UNIT_OWNED_ENV_NAMES`` plus
  ``MALLOC_ARENA_MAX`` and ``FORWARDED_ALLOW_IPS``);
* a ``deployments:`` map (``live`` / ``demo`` / ``dev``) — the ONLY port the
  kingdom-node may touch is the port in ITS OWN row (E11 / E12);
* an ``armed_deployments`` selector — **v1 arms LIVE only** (C3 option (a)):
  ``demo`` / ``dev`` rows exist purely as refusal-table data, so a non-live
  king can never start or kill on 9851 / 9852.

TWO CONSTRUCTORS, ONE SCHEMA
----------------------------
* :func:`load_manifest` — the PRODUCTION manifest. It DOES carry the live
  row (``192.168.1.151:9850``, ``https://view.ensem.dev``, the five proxy
  IPs) because the design requires it — this is the manifest the kingdom-node
  reads at its own start.
* :func:`fenced_rig_manifest` — the ONLY manifest the rig / tests may arm:
  a single armed row ``dev-fenced-rig`` on ``127.0.0.1:19872`` (Phase-0
  values). Nothing in the tests resolves ``live`` as armed.

UNIT-OWNED VALUES COME FROM THE ROW, NOT THE AMBIENT ENVIRONMENT
---------------------------------------------------------------
Each :class:`DeploymentRow` carries its own ``unit_owned`` ``{name: value}``
map. Per the Phase-0 finding (env-assembly-proof.md), the assembly MUST take
unit-owned VALUES from the manifest row ONLY — never from the manager's
ambient ``os.environ`` (a stray ambient ``ENSEMBLE_LIVE_VIEWS_*`` must not
retarget the satellite). ``env_unit_owned_names`` on the manifest is the
NAMES-only union used by the W6 self-assertion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

__all__ = [
    # names / values
    "ALLOWED_ENV_NAMES",
    "ALLOWED_ENV_SET",
    "UNIT_OWNED_NAMES",
    "UNIT_OWNED_SET",
    "MANIFEST_UNIT_OWNED_EXTRA",
    "ALL_UNIT_OWNED",
    "ALL_UNIT_OWNED_SET",
    "REQUIRED_UNIT_OWNED",
    "W6_ALLOWED_UNION",
    # fenced-rig constants (legacy imports kept importable)
    "FENCED_DEPLOYMENT_NAME",
    "FENCED_BIND_HOST",
    "FENCED_BIND_PORT",
    "FENCED_EXTERNAL_BASE_URL",
    "FENCED_FORWARDED_ALLOW_IPS",
    "FENCED_UNIT_OWNED_VALUES",
    "FENCED_DEPLOYMENT",
    # live-row design values
    "LIVE_DEPLOYMENT_NAME",
    "LIVE_BIND_HOST",
    "LIVE_BIND_PORT",
    "LIVE_EXTERNAL_BASE_URL",
    "LIVE_FORWARDED_ALLOW_IPS",
    # dataclasses / errors
    "DeploymentRow",
    "HealthParams",
    "SatelliteManifest",
    "ManifestError",
    # functions
    "parse_manifest",
    "load_manifest",
    "fenced_rig_manifest",
    "resolve_deployment",
    "resolve_armed_deployment",
    "is_allowed_name",
    "is_unit_owned_name",
]

# ---------------------------------------------------------------------------
# The 21 allow-list NAMES (wrapper scripts/systemd/ensemble-views:137-157).
# PORT, HOST = the MAIN's non-secret bind pair for the satellite's main probe; added 2026-12-22.
# ---------------------------------------------------------------------------
ALLOWED_ENV_NAMES: Tuple[str, ...] = (
    "SYSTEM_ENCRYPTION_KEY",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "ENSEMBLE_POSTGRES_ENV_OVERRIDE",
    "PORT",
    "HOST",
    "PATH",
    "HOME",
    "LANG",
    "MALLOC_ARENA_MAX",
    "FORWARDED_ALLOW_IPS",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT",
    "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT",
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES",
    "ENSEMBLE_RAM_GUARD",
    "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
)

ALLOWED_ENV_SET: frozenset[str] = frozenset(ALLOWED_ENV_NAMES)

# ---------------------------------------------------------------------------
# The 6 wrapper unit-owned NAMES (wrapper:178-186).
# ---------------------------------------------------------------------------
UNIT_OWNED_NAMES: Tuple[str, ...] = (
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT",
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES",
    "ENSEMBLE_RAM_GUARD",
    "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL",
)

UNIT_OWNED_SET: frozenset[str] = frozenset(UNIT_OWNED_NAMES)

# The manifest also treats these as unit-owned (values live in the manifest
# row, not in .env): MALLOC_ARENA_MAX (default-only) and FORWARDED_ALLOW_IPS.
MANIFEST_UNIT_OWNED_EXTRA: Tuple[str, ...] = ("MALLOC_ARENA_MAX", "FORWARDED_ALLOW_IPS")

ALL_UNIT_OWNED: Tuple[str, ...] = UNIT_OWNED_NAMES + MANIFEST_UNIT_OWNED_EXTRA

ALL_UNIT_OWNED_SET: frozenset[str] = frozenset(ALL_UNIT_OWNED)

# The unit-owned names a deployment row MUST carry for assembly to proceed
# (M3): every unit-owned name except MALLOC_ARENA_MAX, which stays
# default-only ("2" when the row does not carry it). A required name missing
# from the row is a LOUD SatellitesEnvAssemblyError in env_assembly — never a
# silent ambient os.environ pick.
REQUIRED_UNIT_OWNED: frozenset[str] = ALL_UNIT_OWNED_SET - {"MALLOC_ARENA_MAX"}

# Union used by the W6 self-assertion (unit-owned ⊆ allow-list ⇒ equal today).
W6_ALLOWED_UNION: frozenset[str] = ALLOWED_ENV_SET | ALL_UNIT_OWNED_SET

# ---------------------------------------------------------------------------
# Fenced rig values (NOT the live values) — the only row the rig may arm.
# ---------------------------------------------------------------------------
FENCED_DEPLOYMENT_NAME: str = "dev-fenced-rig"
FENCED_BIND_HOST: str = "127.0.0.1"
FENCED_BIND_PORT: int = 19872
FENCED_EXTERNAL_BASE_URL: str = f"http://{FENCED_BIND_HOST}:{FENCED_BIND_PORT}"
FENCED_FORWARDED_ALLOW_IPS: str = "127.0.0.1"

# Unit-owned VALUES for the fenced rig (the manifest row).
FENCED_UNIT_OWNED_VALUES: Dict[str, str] = {
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": "public-surface",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": FENCED_BIND_HOST,
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": str(FENCED_BIND_PORT),
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
    "ENSEMBLE_RAM_GUARD": "0",
    "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL": FENCED_EXTERNAL_BASE_URL,
    "MALLOC_ARENA_MAX": "2",
    "FORWARDED_ALLOW_IPS": FENCED_FORWARDED_ALLOW_IPS,
}

# ---------------------------------------------------------------------------
# LIVE row design values (plan §6 / runbook ensemble-views-standalone.md).
# ---------------------------------------------------------------------------
LIVE_DEPLOYMENT_NAME: str = "live"
LIVE_BIND_HOST: str = "192.168.1.151"
LIVE_BIND_PORT: int = 9850
LIVE_EXTERNAL_BASE_URL: str = "https://view.ensem.dev"
# The five Envoy node IPs (runbook :162-166 / :238). NEVER '*'.
LIVE_FORWARDED_ALLOW_IPS: str = (
    "192.168.1.101,192.168.1.102,192.168.1.103,192.168.1.104,192.168.1.105"
)

_LIVE_UNIT_OWNED_VALUES: Dict[str, str] = {
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": "public-surface",
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": LIVE_BIND_HOST,
    "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": str(LIVE_BIND_PORT),
    "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
    "ENSEMBLE_RAM_GUARD": "0",
    "ENSEMBLE_LIVE_VIEWS_EXTERNAL_BASE_URL": LIVE_EXTERNAL_BASE_URL,
    "MALLOC_ARENA_MAX": "2",
    "FORWARDED_ALLOW_IPS": LIVE_FORWARDED_ALLOW_IPS,
}

# Demo / dev are refusal-table data only in v1 (never armed). Their bind
# addresses are placeholders; only their PORTS participate in the pre-check.
_DEMO_BIND_HOST: str = "192.168.1.151"
_DEMO_BIND_PORT: int = 9851
_DEV_BIND_HOST: str = "127.0.0.1"
_DEV_BIND_PORT: int = 9852


class ManifestError(Exception):
    """Raised on a strict-parse failure or an unresolvable deployment row.

    ``reason`` is an optional TYPED classification code so callers can branch
    on the code instead of the message prefix (M6). At the resolution raise
    sites: ``"manifest-row-missing"`` (no row) / ``"deployment-not-armed"``
    (row present, not armed) / ``"deployment-missing"`` (unknown row). At
    parse time: ``"env-unit-owned-incomplete"`` (``env_unit_owned`` omits an
    ``ALL_UNIT_OWNED`` name). Messages are UNCHANGED and remain the audit
    detail; other parse failures carry ``reason=None``.
    """

    def __init__(self, message: str, *, reason: Optional[str] = None):
        super().__init__(message)
        self.reason = reason


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class DeploymentRow:
    """One row of the manifest ``deployments:`` map."""

    name: str
    bind_host: str
    bind_port: int
    armed: bool = False
    #: Unit-owned VALUES for this deployment (name -> value). Assembly takes
    #: unit-owned values from here ONLY (never ambient os.environ).
    unit_owned: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class HealthParams:
    """The manifest ``health:`` block (plan §2 / D4)."""

    path: str = "/views/livez"
    timeout_s: float = 2.0
    attempts: int = 3
    gap_s: float = 1.0
    poll_interval_s: float = 1.0
    post_start_wait_s: float = 60.0


@dataclass(frozen=True)
class SatelliteManifest:
    """The full parsed satellite manifest."""

    name: str
    kind: str
    command: Tuple[str, ...]
    role: str
    deployments: Dict[str, DeploymentRow]
    armed_deployments: Tuple[str, ...]
    health: HealthParams
    env_allow: Tuple[str, ...]
    env_unit_owned_names: Tuple[str, ...]
    resources: Dict[str, str]


# ---------------------------------------------------------------------------
# Strict parse
# ---------------------------------------------------------------------------
def _is_int(value: Any) -> bool:
    # bool is a subclass of int — reject it explicitly.
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_str(value: Any, key: str) -> str:
    if not isinstance(value, str) or value == "":
        raise ManifestError(f"manifest key {key!r} must be a non-empty string")
    return value


def _parse_deployment_row(name: str, raw: Any) -> DeploymentRow:
    if not isinstance(raw, Mapping):
        raise ManifestError(f"deployment {name!r} must be a mapping")
    allowed = {"bind_host", "bind_port", "armed", "unit_owned"}
    unknown = set(raw.keys()) - allowed
    if unknown:
        raise ManifestError(
            f"deployment {name!r} carries unknown key(s): {sorted(unknown)}"
        )
    if "bind_host" not in raw:
        raise ManifestError(f"deployment {name!r} missing required key 'bind_host'")
    if "bind_port" not in raw:
        raise ManifestError(f"deployment {name!r} missing required key 'bind_port'")
    bind_host = _require_str(raw["bind_host"], f"deployments.{name}.bind_host")
    bind_port = raw["bind_port"]
    if not _is_int(bind_port):
        raise ManifestError(f"deployment {name!r} bind_port must be an integer")
    if not (1 <= bind_port <= 65535):
        raise ManifestError(
            f"deployment {name!r} bind_port {bind_port} outside 1..65535"
        )
    armed = raw.get("armed", False)
    if not isinstance(armed, bool):
        raise ManifestError(f"deployment {name!r} 'armed' must be a boolean")
    unit_owned_raw = raw.get("unit_owned", {})
    if not isinstance(unit_owned_raw, Mapping):
        raise ManifestError(f"deployment {name!r} 'unit_owned' must be a mapping")
    unit_owned: Dict[str, str] = {}
    for k, v in unit_owned_raw.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ManifestError(
                f"deployment {name!r} unit_owned entries must be str->str"
            )
        unit_owned[k] = v
    return DeploymentRow(
        name=name,
        bind_host=bind_host,
        bind_port=bind_port,
        armed=armed,
        unit_owned=unit_owned,
    )


def _parse_health(raw: Any) -> HealthParams:
    if raw is None:
        return HealthParams()
    if not isinstance(raw, Mapping):
        raise ManifestError("manifest 'health' must be a mapping")
    allowed = {
        "path",
        "timeout_s",
        "attempts",
        "gap_s",
        "poll_interval_s",
        "post_start_wait_s",
    }
    unknown = set(raw.keys()) - allowed
    if unknown:
        raise ManifestError(f"health carries unknown key(s): {sorted(unknown)}")
    path = raw.get("path", "/views/livez")
    path = _require_str(path, "health.path")
    attempts = raw.get("attempts", 3)
    if not _is_int(attempts) or attempts < 1:
        raise ManifestError("health.attempts must be a positive integer")
    numeric = {}
    for key, default in (
        ("timeout_s", 2.0),
        ("gap_s", 1.0),
        ("poll_interval_s", 1.0),
        ("post_start_wait_s", 60.0),
    ):
        val = raw.get(key, default)
        if not _is_number(val) or val < 0:
            raise ManifestError(f"health.{key} must be a non-negative number")
        numeric[key] = float(val)
    return HealthParams(
        path=path,
        attempts=attempts,
        timeout_s=numeric["timeout_s"],
        gap_s=numeric["gap_s"],
        poll_interval_s=numeric["poll_interval_s"],
        post_start_wait_s=numeric["post_start_wait_s"],
    )


def _parse_env_unit_owned_names(raw: Any) -> Tuple[str, ...]:
    """Accept either a NAMES list or a name->value mapping (design YAML)."""
    if isinstance(raw, Mapping):
        names = list(raw.keys())
    elif isinstance(raw, (list, tuple)):
        names = list(raw)
    else:
        raise ManifestError("manifest 'env_unit_owned' must be a list or mapping")
    out: List[str] = []
    for n in names:
        if not isinstance(n, str) or n == "":
            raise ManifestError("env_unit_owned names must be non-empty strings")
        out.append(n)
    return tuple(out)


def parse_manifest(data: Any) -> SatelliteManifest:
    """Strictly parse a manifest mapping into a :class:`SatelliteManifest`.

    Refuses (``ManifestError``): a non-mapping root, an unknown or missing
    top-level key, a non-int port, a port outside ``1..65535``, any wrong
    type, an ``armed_deployments`` entry that names no deployment row, or an
    unknown health-deployment key.
    """
    if not isinstance(data, Mapping):
        raise ManifestError("manifest root must be a mapping")
    allowed = {
        "name",
        "kind",
        "command",
        "role",
        "deployments",
        "armed_deployments",
        "health",
        "env_allow",
        "env_unit_owned",
        "resources",
    }
    unknown = set(data.keys()) - allowed
    if unknown:
        raise ManifestError(f"manifest carries unknown key(s): {sorted(unknown)}")
    required = {
        "name",
        "kind",
        "command",
        "role",
        "deployments",
        "armed_deployments",
        "env_allow",
        "env_unit_owned",
    }
    missing = required - set(data.keys())
    if missing:
        raise ManifestError(f"manifest missing required key(s): {sorted(missing)}")

    name = _require_str(data["name"], "name")
    kind = _require_str(data["kind"], "kind")
    role = _require_str(data["role"], "role")

    cmd_raw = data["command"]
    if not isinstance(cmd_raw, (list, tuple)) or not cmd_raw:
        raise ManifestError("manifest 'command' must be a non-empty list of strings")
    command = tuple(_require_str(c, "command[]") for c in cmd_raw)

    dep_raw = data["deployments"]
    if not isinstance(dep_raw, Mapping) or not dep_raw:
        raise ManifestError("manifest 'deployments' must be a non-empty mapping")
    deployments: Dict[str, DeploymentRow] = {}
    for dep_name, dep_row in dep_raw.items():
        if not isinstance(dep_name, str) or dep_name == "":
            raise ManifestError("deployment names must be non-empty strings")
        deployments[dep_name] = _parse_deployment_row(dep_name, dep_row)

    armed_raw = data["armed_deployments"]
    if not isinstance(armed_raw, (list, tuple)):
        raise ManifestError("manifest 'armed_deployments' must be a list of strings")
    armed_deployments: List[str] = []
    for a in armed_raw:
        a = _require_str(a, "armed_deployments[]")
        if a not in deployments:
            raise ManifestError(
                f"armed_deployments names unknown deployment {a!r}"
            )
        armed_deployments.append(a)

    env_allow_raw = data["env_allow"]
    if not isinstance(env_allow_raw, (list, tuple)):
        raise ManifestError("manifest 'env_allow' must be a list of strings")
    env_allow = tuple(_require_str(n, "env_allow[]") for n in env_allow_raw)

    env_unit_owned_names = _parse_env_unit_owned_names(data["env_unit_owned"])
    # Row-only invariant pin: env_assembly iterates the MANIFEST-DECLARED
    # names, so a manifest omitting one silently reopens the ambient path for
    # that name. Refuse at parse time: env_unit_owned ⊇ ALL_UNIT_OWNED.
    missing_unit_owned = ALL_UNIT_OWNED_SET - set(env_unit_owned_names)
    if missing_unit_owned:
        raise ManifestError(
            "env-unit-owned-incomplete: manifest 'env_unit_owned' omits "
            f"unit-owned name(s) {sorted(missing_unit_owned)}",
            reason="env-unit-owned-incomplete",
        )

    health = _parse_health(data.get("health"))

    resources_raw = data.get("resources", {})
    if not isinstance(resources_raw, Mapping):
        raise ManifestError("manifest 'resources' must be a mapping")
    resources: Dict[str, str] = {}
    for k, v in resources_raw.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ManifestError("manifest 'resources' entries must be str->str")
        resources[k] = v

    return SatelliteManifest(
        name=name,
        kind=kind,
        command=command,
        role=role,
        deployments=deployments,
        armed_deployments=tuple(armed_deployments),
        health=health,
        env_allow=env_allow,
        env_unit_owned_names=env_unit_owned_names,
        resources=resources,
    )


# ---------------------------------------------------------------------------
# Constructors
# ---------------------------------------------------------------------------
_COMMAND_TEMPLATE: Tuple[str, ...] = ("{release}/ensemble-prod", "satellite-exec")
_RESOURCES: Dict[str, str] = {
    "memory_high": "1G",
    "memory_max": "1600M",
    "cpu_quota": "200%",
}


def _base_manifest_data(deployments: Dict[str, Any], armed: List[str]) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "name": "views",
        "kind": "satellite-node",
        "command": list(_COMMAND_TEMPLATE),
        "role": "public-surface",
        "deployments": deployments,
        "armed_deployments": armed,
        "health": {
            "path": "/views/livez",
            "timeout_s": 2.0,
            "attempts": 3,
            "gap_s": 1.0,
            "poll_interval_s": 1.0,
            "post_start_wait_s": 60.0,
        },
        "env_allow": list(ALLOWED_ENV_NAMES),
        "env_unit_owned": list(ALL_UNIT_OWNED),
        "resources": dict(_RESOURCES),
    }
    # Both built manifests (design + fenced) must satisfy the parse-time
    # superset pin by construction: env_unit_owned ⊇ ALL_UNIT_OWNED.
    assert ALL_UNIT_OWNED_SET.issubset(set(data["env_unit_owned"]))
    return data


def load_manifest() -> SatelliteManifest:
    """The PRODUCTION manifest: live (armed) + demo/dev as refusal-table data.

    ``armed_deployments == ("live",)`` — v1 arms LIVE only (C3 option (a)).
    The live row carries the design's live values (bind ``192.168.1.151:9850``,
    ``https://view.ensem.dev``, the five proxy IPs). Tests MUST use
    :func:`fenced_rig_manifest`, never this one, for anything that arms.
    """
    data = _base_manifest_data(
        deployments={
            LIVE_DEPLOYMENT_NAME: {
                "bind_host": LIVE_BIND_HOST,
                "bind_port": LIVE_BIND_PORT,
                "armed": True,
                "unit_owned": dict(_LIVE_UNIT_OWNED_VALUES),
            },
            "demo": {
                "bind_host": _DEMO_BIND_HOST,
                "bind_port": _DEMO_BIND_PORT,
                "armed": False,
                "unit_owned": {},
            },
            "dev": {
                "bind_host": _DEV_BIND_HOST,
                "bind_port": _DEV_BIND_PORT,
                "armed": False,
                "unit_owned": {},
            },
        },
        armed=[LIVE_DEPLOYMENT_NAME],
    )
    return parse_manifest(data)


def fenced_rig_manifest() -> SatelliteManifest:
    """The ONLY manifest the rig / tests may arm: ``dev-fenced-rig`` @ 19872."""
    data = _base_manifest_data(
        deployments={
            FENCED_DEPLOYMENT_NAME: {
                "bind_host": FENCED_BIND_HOST,
                "bind_port": FENCED_BIND_PORT,
                "armed": True,
                "unit_owned": dict(FENCED_UNIT_OWNED_VALUES),
            },
        },
        armed=[FENCED_DEPLOYMENT_NAME],
    )
    return parse_manifest(data)


# Legacy module-level fenced row (importable; mirrors fenced_rig_manifest).
FENCED_DEPLOYMENT: DeploymentRow = DeploymentRow(
    name=FENCED_DEPLOYMENT_NAME,
    bind_host=FENCED_BIND_HOST,
    bind_port=FENCED_BIND_PORT,
    armed=True,
    unit_owned=dict(FENCED_UNIT_OWNED_VALUES),
)


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------
def resolve_deployment(manifest: SatelliteManifest, name: str) -> DeploymentRow:
    """Resolve a deployment row by name; unknown ⇒ :class:`ManifestError`."""
    row = manifest.deployments.get(name)
    if row is None:
        raise ManifestError(
            f"unknown deployment {name!r}; known: {sorted(manifest.deployments)}",
            reason="deployment-missing",
        )
    return row


def resolve_armed_deployment(
    manifest: SatelliteManifest, env_name: Optional[str]
) -> DeploymentRow:
    """Resolve an ARMED deployment row; absent OR not armed ⇒ ManifestError.

    Reason-coded so the arming gate can classify the refusal:
    ``manifest-row-missing`` (no row) vs ``deployment-not-armed`` (row present
    but not in ``armed_deployments``).
    """
    if env_name is None:
        raise ManifestError(
            "manifest-row-missing: no env name supplied",
            reason="manifest-row-missing",
        )
    row = manifest.deployments.get(env_name)
    if row is None:
        raise ManifestError(
            f"manifest-row-missing: no deployment row {env_name!r} "
            f"(known: {sorted(manifest.deployments)})",
            reason="manifest-row-missing",
        )
    if env_name not in manifest.armed_deployments:
        raise ManifestError(
            f"deployment-not-armed: {env_name!r} is not an armed deployment "
            f"(armed: {list(manifest.armed_deployments)})",
            reason="deployment-not-armed",
        )
    return row


def is_allowed_name(name: str) -> bool:
    return name in ALLOWED_ENV_SET


def is_unit_owned_name(name: str) -> bool:
    return name in ALL_UNIT_OWNED_SET
