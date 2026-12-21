"""USER-BUS transient-unit start for the satellite (D1/D6 + §15b pivot).

The kingdom-node starts the satellite as a **transient unit on the USER bus**
(``systemd-run --user``), never on the system bus (its grant is being revoked)
and never via the bash tool (the tripwire refuses a leading ``systemd-run``;
this module is called from code).

Pivot facts this module encodes (plan §15b, Phase-0 measurements):

* **NO ``User=`` / ``--uid`` / ``--gid``** — on the user bus those break the
  unit (``216/GROUP``); the user manager runs the unit as the caller (uid 1000).
* **Explicit bus env for the call** — the daemon's env lacks
  ``XDG_RUNTIME_DIR`` and ``DBUS_SESSION_BUS_ADDRESS``; :func:`call_env` sets
  both explicitly (the names are on the ``upgrade_journal`` allow-list) and
  NEVER inherits the daemon's full environment.
* **The FULL designed sandbox/limit list stays in the spec.** The user
  manager SKIPS the mount-namespace sandbox (ACCEPTED BUT NOT ENFORCED:
  ProtectSystem, ProtectHome, PrivateTmp, ProtectKernelTunables,
  ProtectControlGroups, ReadWritePaths) and EXEC-REFUSES four properties
  (218/CAPABILITIES: PrivateDevices, ProtectKernelModules, ProtectKernelLogs,
  CapabilityBoundingSet). The EXEC-REFUSED four are dropped **explicitly at
  the call** and always listed in ``disclosure["dropped_exec_refused"]`` with
  the reason; the not-enforced six are passed and disclosed. Nothing is ever
  silent.
* **No ``--setenv`` for secrets** (D11) — secrets never ride argv or the
  D-Bus-readable ``Environment=`` property; ``satellite-exec`` assembles the
  child env in-process from ``<INSTALL_DIR>/.env``. The ONE exception is the
  non-secret ``--setenv=ENSEMBLE_SELF_ENV=<resolved>`` marker (D11 TOCTOU
  closure: the gate→child identity must not fall back to a manifest default);
  it is the only ``--setenv`` this module ever emits and its absence is
  pinned by tests.
* **No ``--wait``** — ``systemd-run`` returns as soon as the start job is
  queued; the caller polls :func:`query_unit_state` during its bounded
  post-start wait (D6).
* **ExecStart argv encoding** — on systemd 255 the ``ExecStart`` property is
  ``a(sasb)`` = (binary, FULL argv INCLUDING argv[0], ignore-failure); a
  wrong argv encoding silently breaks the command, so ``execstart`` carries
  the complete argv with ``argv[0]`` first.
* ``--collect`` — the unit is unloaded on exit (``LoadState=not-found``);
  live census reads ``/proc/<pid>/cgroup``, not the unit table.

Failure mapping (:func:`classify_start_failure`): ``already-exists`` (the real
systemd 255 client reports a name collision as "Unit … was already loaded or
has a fragment file." — the SAME string covers a benign double-start race AND
a STATIC unit installed under our name), ``polkit-denied``,
``bus-unavailable``, ``binary-missing``, ``exec-refused-218``, ``other``. A
failed start is a first-class outcome (``start-refused:<reason>`` + alarm).
Because one string covers two different facts, the caller disambiguates by
fact, not by string: it reads ``UnitState.fragment_path`` (the
``FragmentPath`` property) — a real fragment ⇒ ``start-refused:unit-fragment-exists``
(loud misconfiguration), no fragment ⇒ ``started:lost-race`` (benign race — recorded ONLY when the colliding unit is verified healthy-serving, peer_verified=true; ghost/deactivating/unknown cases are transient and the monitor ACTS; every terminal outcome is logged AND audited, one emitter, no silent END).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Optional, Sequence

logger = logging.getLogger(__name__)

#: The systemd-run binary (absolute — never resolved through the daemon's PATH).
SYSTEMD_RUN_BIN = "/usr/bin/systemd-run"

#: The systemctl binary (absolute — the state query + reset-failed hygiene).
SYSTEMCTL_BIN = "/usr/bin/systemctl"

#: The transient unit name template (``@<self-env>`` = the post-v1 collision
#: guard — live and demo are co-hosted; the name never changes).
UNIT_TEMPLATE = "ensemble-satellite-views@{env_token}.service"

#: The FULL designed unit-property list (sandbox + limits parity, carried
#: verbatim from ``scripts/systemd/ensemble-views.service``). Keep ALL of them
#: in the spec — the user-bus call drops the EXEC-REFUSED four EXPLICITLY and
#: discloses the not-enforced mount-ns set; nothing is dropped silently.
#: ``{install_data_dir}`` is substituted by the argv builder.
DESIGNED_UNIT_PROPERTIES: tuple[str, ...] = (
    "NoNewPrivileges=yes",
    "ProtectSystem=full",
    "ProtectHome=read-only",
    "ReadWritePaths={install_data_dir}",
    "PrivateTmp=yes",
    "PrivateDevices=yes",
    "ProtectKernelTunables=yes",
    "ProtectKernelModules=yes",
    "ProtectKernelLogs=yes",
    "ProtectControlGroups=yes",
    "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX",
    "RestrictNamespaces=yes",
    "RestrictRealtime=yes",
    "RestrictSUIDSGID=yes",
    "LockPersonality=yes",
    "SystemCallArchitectures=native",
    "CapabilityBoundingSet=",
    "UMask=0077",
    "MemorySwapMax=0",
    "MemoryHigh=1G",
    "MemoryMax=1600M",
    "CPUQuota=200%",
    "TimeoutStopSec=90",
    "StandardOutput=journal",
)

#: Properties the user manager EXEC-REFUSES (218/CAPABILITIES) — dropped at
#: the call, always disclosed.
USER_BUS_EXEC_REFUSED: frozenset[str] = frozenset({
    "PrivateDevices",
    "ProtectKernelModules",
    "ProtectKernelLogs",
    "CapabilityBoundingSet",
})

#: Mount-namespace properties the user manager ACCEPTS but does NOT enforce
#: (Ubuntu ``apparmor_restrict_unprivileged_userns=1``) — passed and disclosed.
USER_BUS_NOT_ENFORCED_MOUNTNS: frozenset[str] = frozenset({
    "ProtectSystem",
    "ProtectHome",
    "PrivateTmp",
    "ProtectKernelTunables",
    "ProtectControlGroups",
    "ReadWritePaths",
})

#: The EXEC-REFUSED disclosure reason (byte-stable for the tests/audit).
EXEC_REFUSED_REASON = "user-bus EXEC-REFUSED 218/CAPABILITIES"

#: The sandbox-gap disclosure reason.
SANDBOX_GAP_REASON = (
    "user transient units (systemd --user) skip the mount-namespace sandbox "
    "(Ubuntu apparmor_restrict_unprivileged_userns=1): the not-enforced six are "
    "passed but NOT enforced; the EXEC-REFUSED four are dropped explicitly, never silently"
)

#: Environment token validation (the ``@<token>`` unit suffix).
_ENV_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

#: Default timeout for a single systemd-run/systemctl invocation (the default
#: runner only — an injected ``run_fn`` controls its own timing).
_DEFAULT_RUN_TIMEOUT_S = 30.0

#: ``run_fn`` contract: (argv, env) -> (returncode, stdout, stderr).
RunFn = Callable[[Sequence[str], Optional[Mapping[str, str]]], Awaitable[tuple[int, str, str]]]

#: The ONE non-secret env marker the start passes to the satellite (D11 TOCTOU
#: closure): the gate-resolved deployment identity, so ``satellite-exec`` never
#: falls back to a manifest default.
SELF_ENV_VAR = "ENSEMBLE_SELF_ENV"


@dataclass
class ArgvPlan:
    """The built ``systemd-run`` argv + the mandatory honest disclosure."""

    argv: list[str]
    disclosure: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StartCall:
    """The result of one ``systemd-run`` invocation.

    ``ok=True`` means the transient unit was CREATED (returncode 0) — it is
    not yet proof the satellite is running; the caller polls
    :func:`query_unit_state` + the health probe during its bounded wait.

    ``unit_state`` is populated ONLY on a timeout (returncode 124 — the start
    job may have been queued before the client timed out): the best-effort
    state read is recorded so the caller can judge the half-finished start.
    When that state shows the unit ACTIVE the call is treated as ``ok=True``
    with ``refused_reason=None`` (the start did land); otherwise the timeout
    keeps ``ok=False`` and today's ``refused_reason`` (``"other"``).
    """

    ok: bool
    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    refused_reason: Optional[str] = None
    unit_state: Optional[UnitState] = None


@dataclass(frozen=True)
class UnitState:
    """A parsed ``systemctl --user show`` snapshot (``--collect`` ⇒ unit unloads
    on exit, so ``found=False`` is the normal post-exit state).

    ``error`` (M20) carries the query-FAILURE detail when the state read
    itself failed (OSError / non-zero systemctl rc) — distinguishing a query
    failure from a genuine "unit not found" (``found=False`` with
    ``error=None``). The decision is unchanged; the failure is surfaced.

    ``fragment_path`` (B1) carries the ``FragmentPath`` property: a non-empty
    path (other than ``/dev/null``) means a UNIT FILE with our name exists on
    disk — the static-unit misconfiguration shape behind the "was already
    loaded or has a fragment file" collision string. Empty / ``/dev/null`` /
    absent ⇒ ``None`` (a transient-only name ⇒ the benign lost race — recorded ONLY when the colliding unit is verified healthy-serving, peer_verified=true; ghost/deactivating/unknown cases are transient and the monitor ACTS).

    ``transient`` (G3, fix round 5) carries the ``Transient`` property, read in
    the SAME ``show --property=…`` call: ``yes`` ⇒ ``True`` (systemd-managed
    transient unit — its FragmentPath is the winner's transient snapshot, NOT a
    static unit file), ``no`` ⇒ ``False``, absent/unknown ⇒ ``None`` (never a
    guess; the caller falls back to the transient-root path rule).
    """

    found: bool
    active_state: Optional[str] = None
    sub_state: Optional[str] = None
    exec_main_status: Optional[int] = None
    main_pid: Optional[int] = None
    error: Optional[str] = None
    fragment_path: Optional[str] = None
    transient: Optional[bool] = None


def _validate_unit_inputs(env_token: str, execstart: Sequence[str], install_dir: str) -> None:
    if not env_token or not isinstance(env_token, str) or not _ENV_TOKEN_RE.match(env_token):
        raise ValueError(f"env_token {env_token!r} is not a valid unit-token (^[A-Za-z0-9][A-Za-z0-9_.-]*$)")
    if not install_dir:
        raise ValueError("install_dir must be a non-empty path")
    if not execstart:
        raise ValueError("execstart must be a non-empty argv (argv[0] included)")
    for part in execstart:
        if not isinstance(part, str) or not part:
            raise ValueError(f"execstart argv element {part!r} must be a non-empty string")


def _validate_self_env(self_env: str) -> None:
    """The ``ENSEMBLE_SELF_ENV`` marker is a bare token — nothing that could
    smuggle a second variable or a whitespace-split argv element."""
    if not isinstance(self_env, str) or not self_env.strip():
        raise ValueError(f"self_env {self_env!r} must be a non-empty string")
    if any(ch.isspace() for ch in self_env) or "=" in self_env:
        raise ValueError(
            f"self_env {self_env!r} must not contain whitespace or '=' "
            "(it is a bare, non-secret deployment token)"
        )


def _resource_overrides(manifest: Any) -> dict[str, str]:
    """Optional per-manifest resource overrides (``resources:`` mapping).

    The frozen design carries the fixed values in
    :data:`DESIGNED_UNIT_PROPERTIES`; when the manifest row exposes a
    ``resources`` mapping (``memory_high`` / ``memory_max`` / ``cpu_quota``)
    those values replace the three defaults. Absent ⇒ designed defaults.
    """
    if manifest is None:
        return {}
    if isinstance(manifest, Mapping):
        resources = manifest.get("resources")
    else:
        resources = getattr(manifest, "resources", None)
    if not isinstance(resources, Mapping):
        return {}
    overrides: dict[str, str] = {}
    for source_key, property_key in (
        ("memory_high", "MemoryHigh"),
        ("memory_max", "MemoryMax"),
        ("cpu_quota", "CPUQuota"),
    ):
        value = resources.get(source_key)
        if value is not None and str(value).strip():
            overrides[property_key] = str(value).strip()
    return overrides


def build_systemd_run_argv(
    *,
    env_token: str,
    execstart: tuple[str, ...],
    install_dir: str,
    manifest: Any = None,
    self_env: Optional[str] = None,
) -> ArgvPlan:
    """Build the USER-bus ``systemd-run`` argv for the satellite unit.

    Shape::

        systemd-run --user --unit=ensemble-satellite-views@<token>.service
            --collect --property=Restart=no
            [--setenv=ENSEMBLE_SELF_ENV=<self_env>]
            -p WorkingDirectory=<install_dir>
            -p <each designed property MINUS the EXEC-REFUSED four>
            -- <execstart...>

    NO ``User=``/``--uid``/``--gid``, NO ``--wait``, and exactly ONE
    ``--setenv`` at most: ``ENSEMBLE_SELF_ENV=<self_env>`` when ``self_env`` is
    given (D11 — non-secret; validated as a bare token: non-empty, no
    whitespace, no ``=``). No other variable ever rides argv.
    """
    _validate_unit_inputs(env_token, execstart, install_dir)
    if self_env is not None:
        _validate_self_env(self_env)
    unit_name = UNIT_TEMPLATE.format(env_token=env_token)
    install_data_dir = os.path.join(install_dir, "data")
    overrides = _resource_overrides(manifest)

    designed: list[str] = []
    for template in DESIGNED_UNIT_PROPERTIES:
        key, _, value = template.partition("=")
        if key in overrides:
            value = overrides[key]
            template = f"{key}={value}"
        designed.append(template.replace("{install_data_dir}", install_data_dir))

    passed: list[str] = []
    dropped: list[dict[str, str]] = []
    for prop in designed:
        key = prop.split("=", 1)[0]
        if key in USER_BUS_EXEC_REFUSED:
            dropped.append(
                {
                    "property": key,
                    "value": prop.split("=", 1)[1] if "=" in prop else "",
                    "reason": EXEC_REFUSED_REASON,
                }
            )
        else:
            passed.append(prop)

    argv: list[str] = [
        SYSTEMD_RUN_BIN,
        "--user",
        f"--unit={unit_name}",
        "--collect",
        "--property=Restart=no",
    ]
    if self_env is not None:
        # D11: the ONE non-secret env marker (TOCTOU closure). Nothing else.
        argv.append(f"--setenv={SELF_ENV_VAR}={self_env}")
    argv.extend(["-p", f"WorkingDirectory={install_dir}"])
    for prop in passed:
        argv.extend(["-p", prop])
    argv.append("--")
    argv.extend(execstart)

    disclosure: dict[str, Any] = {
        "unit_name": unit_name,
        "user_bus": True,
        "designed": designed,
        "dropped_exec_refused": dropped,
        "passed_but_not_enforced_mountns": sorted(
            USER_BUS_NOT_ENFORCED_MOUNTNS
            & {prop.split("=", 1)[0] for prop in passed}
        ),
        # The one non-secret marker passed via --setenv (D11); None when the
        # caller supplied no resolved identity. Never a secret value.
        "self_env": self_env,
        "reason": SANDBOX_GAP_REASON,
    }
    return ArgvPlan(argv=argv, disclosure=disclosure)


def call_env(uid: Optional[int] = None) -> dict[str, str]:
    """The environment for the ``systemd-run``/``systemctl --user`` calls.

    Explicit ``XDG_RUNTIME_DIR`` + ``DBUS_SESSION_BUS_ADDRESS`` (the daemon env
    lacks both) plus ``PATH`` — NEVER the daemon's full environment.
    """
    if uid is None:
        uid = os.getuid()
    return {
        "XDG_RUNTIME_DIR": f"/run/user/{uid}",
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus",
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
    }


def classify_start_failure(returncode: int, stderr: str) -> Optional[str]:
    """Map a failed ``systemd-run`` result to a typed reason (``None`` = ok).

    The unit's own post-start failure (e.g. ExecMainStatus 218/NOTFOUND) is
    NOT visible here — a created unit returns 0; the caller reads it from
    :func:`query_unit_state` during the bounded wait.
    """
    if returncode == 0:
        return None
    text = (stderr or "").lower()
    # B1/S4: the collision shape covers BOTH the systemd1 error NAME
    # ("already exists" / "AlreadyExists") AND the REAL systemd 255 client
    # text, which reports a collision as "Unit ... was already loaded or has a
    # fragment file." — the latter also covers a STATIC unit installed under
    # our name, so the CALLER disambiguates by fact (UnitState.fragment_path),
    # never by string. A bare ``"unit name"`` mention (e.g. "Invalid unit
    # name ...") is NOT the collision — it falls through to ``other``
    # (start-refused + alarm), never a silent no-alarm lost-race.
    if "already exists" in text or "alreadyexists" in text or "was already loaded" in text:
        return "already-exists"
    if any(
        token in text
        for token in (
            "access denied",
            "permission denied",
            "polkit",
            "policykit",
            "not authorized",
            "authentication is required",
        )
    ):
        return "polkit-denied"
    # S3: the bus-unavailable shape is one of these THREE tokens. A bare
    # ``"dbus"`` substring is too loose — an incidental mention (a library
    # mismatch warning, a symbol name in unrelated output) must NOT classify
    # as bus-unavailable; it falls through to ``other``.
    if any(
        token in text
        for token in (
            "failed to connect to bus",
            "org.freedesktop.dbus",
            "dbus-broker",
        )
    ):
        return "bus-unavailable"
    if returncode == 203 or "no such file or directory" in text or "command not found" in text:
        return "binary-missing"
    if returncode == 218 or "capabilities" in text:
        return "exec-refused-218"
    return "other"


async def _default_run(
    argv: Sequence[str],
    env: Optional[Mapping[str, str]] = None,
    timeout_s: float = _DEFAULT_RUN_TIMEOUT_S,
) -> tuple[int, str, str]:
    """Run one subprocess non-blockingly and capture its output."""
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=dict(env) if env is not None else None,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(process.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        try:
            process.kill()
        except ProcessLookupError:  # pragma: no cover - race
            pass
        await process.wait()
        return 124, "", "timeout"
    except asyncio.CancelledError:
        # The ensure was INTERRUPTED (instance stop / cancellation while the
        # ``systemd-run`` client is still running): REAP the client — kill and
        # await it — then re-raise, so no orphaned client outlives the
        # ``ensure:interrupted`` audit.
        try:
            process.kill()
        except ProcessLookupError:  # pragma: no cover - already exited
            pass
        try:
            await process.wait()
        except asyncio.CancelledError:  # pragma: no cover - nested cancel
            pass
        raise
    returncode = process.returncode if process.returncode is not None else -1
    return (
        int(returncode),
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


def _unit_name_from_plan(plan: ArgvPlan) -> Optional[str]:
    """The transient unit name a plan starts (disclosure first, argv fallback)."""
    disclosed = plan.disclosure.get("unit_name")
    if isinstance(disclosed, str) and disclosed:
        return disclosed
    for token in plan.argv:
        if token.startswith("--unit="):
            value = token[len("--unit="):]
            if value:
                return value
    return None


async def _best_effort_unit_state(plan: ArgvPlan, *, run_fn: RunFn) -> Optional[UnitState]:
    """Read the unit state after a timeout; ``None`` when the name is unknown
    or the read itself fails (never raises — best-effort only)."""
    unit_name = _unit_name_from_plan(plan)
    if not unit_name:
        return None
    try:
        return await query_unit_state(unit_name, run_fn=run_fn)
    except Exception:  # pragma: no cover - defensive: best-effort only
        return None


async def systemd_run_user(plan: ArgvPlan, *, run_fn: Optional[RunFn] = None) -> StartCall:
    """Start the transient unit on the USER bus (never the bash tool, never --wait)."""
    runner: RunFn = run_fn if run_fn is not None else _default_run  # type: ignore[assignment]
    env = call_env()
    try:
        returncode, stdout, stderr = await runner(plan.argv, env)
    except FileNotFoundError:
        return StartCall(ok=False, returncode=None, stdout="", stderr="", refused_reason="binary-missing")
    except OSError as exc:
        return StartCall(ok=False, returncode=None, stdout="", stderr=str(exc), refused_reason="other")
    if returncode == 124:
        # Timeout: the start job may have been QUEUED before the client gave
        # up — do not report a plain failure. Read the unit state best-effort
        # (the injected runner serves the query too) and RECORD it on the
        # call. Only a state showing the unit ACTIVE turns this into success
        # (``ok=True`` / ``refused_reason=None``); otherwise the timeout keeps
        # ``ok=False`` and today's classification.
        unit_state = await _best_effort_unit_state(plan, run_fn=runner)
        active = bool(
            unit_state is not None
            and unit_state.found
            and unit_state.active_state == "active"
        )
        return StartCall(
            ok=active,
            returncode=returncode,
            stdout=stdout,
            stderr=stderr,
            refused_reason=None if active else classify_start_failure(returncode, stderr),
            unit_state=unit_state,
        )
    reason = classify_start_failure(returncode, stderr)
    return StartCall(
        ok=(returncode == 0 and reason is None),
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
        refused_reason=reason,
    )


def _int_or_none(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        result = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return result


def _trunc(text: str, limit: int = 200) -> str:
    """Head+tail truncate a blob (stderr) for a warning line: a long blob
    keeps its head AND tail (never a lone front-slice). Newlines are
    flattened so the warning stays one line."""
    text = (text or "").strip().replace("\n", " | ")
    if len(text) <= limit:
        return text
    keep = max(limit - 3, 1)
    head = keep // 2
    tail = keep - head
    return f"{text[:head]}...{text[len(text) - tail:]}"


async def query_unit_state(unit_name: str, *, run_fn: Optional[RunFn] = None) -> UnitState:
    """Read the transient unit's state (``LoadState=not-found`` ⇒ ``found=False``)."""
    argv = [
        SYSTEMCTL_BIN,
        "--user",
        "show",
        "--no-pager",
        "--property=LoadState,ActiveState,SubState,ExecMainStatus,MainPID,FragmentPath,Transient",
        unit_name,
    ]
    runner: RunFn = run_fn if run_fn is not None else _default_run  # type: ignore[assignment]
    try:
        returncode, stdout, stderr = await runner(argv, call_env())
    except (FileNotFoundError, OSError) as exc:
        # M20: a query failure must not be silently conflated with "unit not
        # found" — surface it (warning + UnitState.error) without changing
        # the decision.
        logger.warning(
            "satellites: unit state query failed: unit=%s error=%s",
            unit_name,
            exc,
        )
        return UnitState(found=False, error=f"{type(exc).__name__}: {exc}")
    if returncode != 0:
        error = f"rc={returncode} stderr={_trunc(stderr)}"
        logger.warning(
            "satellites: unit state query failed: unit=%s %s",
            unit_name,
            error,
        )
        return UnitState(found=False, error=error)
    props: dict[str, str] = {}
    for line in stdout.splitlines():
        trimmed = line.strip()
        if "=" not in trimmed:
            continue
        key, _, value = trimmed.partition("=")
        props[key.strip()] = value.strip()
    load_state = props.get("LoadState")
    main_pid = _int_or_none(props.get("MainPID"))
    exec_main_status = _int_or_none(props.get("ExecMainStatus"))
    fragment_raw = (props.get("FragmentPath") or "").strip()
    # B1: a real unit FILE ⇒ a non-empty path other than /dev/null. systemd
    # reports ``/dev/null`` for transient units; absent/empty ⇒ None.
    fragment_path = (
        None if fragment_raw in ("", "/dev/null") else fragment_raw
    )
    # G3 (fix round 5): ``Transient`` rides the SAME show read. yes ⇒ True
    # (the fragment, if any, is the winner's transient snapshot), no ⇒ False,
    # absent/unknown ⇒ None — the caller then falls back to the transient-root
    # path rule and treats any other fragment as static (fail-closed).
    transient_raw = (props.get("Transient") or "").strip().lower()
    transient: Optional[bool] = None
    if transient_raw == "yes":
        transient = True
    elif transient_raw == "no":
        transient = False
    if load_state in (None, "", "not-found"):
        return UnitState(
            found=False,
            active_state=props.get("ActiveState") or None,
            sub_state=props.get("SubState") or None,
            exec_main_status=exec_main_status,
            main_pid=main_pid if main_pid != 0 else None,
            fragment_path=fragment_path,
            transient=transient,
        )
    return UnitState(
        found=True,
        active_state=props.get("ActiveState") or None,
        sub_state=props.get("SubState") or None,
        exec_main_status=exec_main_status,
        main_pid=main_pid if main_pid != 0 else None,
        fragment_path=fragment_path,
        transient=transient,
    )


async def reset_failed_user(unit_name: str, *, run_fn: Optional[RunFn] = None) -> bool:
    """Best-effort ``systemctl --user reset-failed`` before a start (D6)."""
    argv = [SYSTEMCTL_BIN, "--user", "reset-failed", unit_name]
    runner: RunFn = run_fn if run_fn is not None else _default_run  # type: ignore[assignment]
    try:
        returncode, _stdout, stderr = await runner(argv, call_env())
    except (FileNotFoundError, OSError) as exc:
        # M20: surface the failure (warning) — the best-effort decision
        # (return False) is unchanged.
        logger.warning(
            "satellites: reset-failed failed: unit=%s error=%s",
            unit_name,
            exc,
        )
        return False
    if returncode != 0:
        logger.warning(
            "satellites: reset-failed failed: unit=%s rc=%s stderr=%s",
            unit_name,
            returncode,
            _trunc(stderr),
        )
    return returncode == 0


__all__ = [
    "ArgvPlan",
    "DESIGNED_UNIT_PROPERTIES",
    "EXEC_REFUSED_REASON",
    "SANDBOX_GAP_REASON",
    "SELF_ENV_VAR",
    "SYSTEMCTL_BIN",
    "SYSTEMD_RUN_BIN",
    "StartCall",
    "UNIT_TEMPLATE",
    "USER_BUS_EXEC_REFUSED",
    "USER_BUS_NOT_ENFORCED_MOUNTNS",
    "UnitState",
    "build_systemd_run_argv",
    "call_env",
    "classify_start_failure",
    "query_unit_state",
    "reset_failed_user",
    "systemd_run_user",
]
