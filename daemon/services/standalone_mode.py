"""The STANDALONE ROLE resolver (ENSEMBLE-53, phase A).

This module is the shared, dependency-free vocabulary of the standalone
public-surface split:

* the ROLE MARKER (``main-fenced`` / ``public-surface`` / absent),
* the ROLE DISPATCH (the EXACT env test, and the refusal on a disagreement),
* the FENCE REASON TOKEN the main's refusal envelope carries,
* the MINT-BASE TRIPWIRE (the base-URL flip's loud, non-blocking guard),
* the TRUSTED-FRONT SCHEME RESOLVER (the ``X-Forwarded-Proto`` trust
  anchor) and the TRUSTED-FRONT PROXY-HEADER RESOLVER (uvicorn's
  trusted-proxy list — it drives uvicorn's ``scope["scheme"]`` and
  ``scope["client"]`` rewrites, NOT the per-IP bucket's XFF parse).

WHY A SEPARATE MODULE. Phase B (the main-process fence) MOUNTS the
resolver's outputs; phase A (this module) DEFINES them. A shared
module makes the two artifacts ONE system instead of two parallel
ones: the names below are the API, not an implementation detail.

STATIC IMPORT BAN (AC13). This module imports NOTHING from ``daemon``
— only the standard library. Imported by the app factory and the fenced
router, and must stay importable without dragging the agent plane in.

The three impure surfaces are deliberately tiny and singular:

* :func:`read_role_from_env` — the ONE place that reads the process
  environment (``os.environ`` when no mapping is injected).
* :func:`resolve_standalone_mode` — composes that read with the yaml
  tier; it performs no I/O of its own.
* :func:`evaluate_mint_base` — PURE (no I/O, no logging, never raises).

:func:`resolve_proxy_header_kwargs` reads the environment too — a FOURTH
impure surface by the same discipline: ONE read, no I/O, no logging.

THE ROLE DISPATCH (:func:`resolve_role_dispatch`) is the ONE place the
boot path's role decision is made — PURE, and the reason the daemon and
the wrapper's role guard cannot drift apart. THE ROLE IS HONOURED ONLY
FROM THE ENV TIER: a yaml ``live_views.standalone_role`` is IGNORED
(the resolver honours only the environment) and reported LOUDLY at
boot; the role's source label reads ``env`` or ``none``, NEVER ``yaml``
(the raw value's provenance rides ``raw_source``). Everything else in
this module is a pure function of its arguments.
"""

from __future__ import annotations

import os
from collections.abc import Mapping as _MappingABC
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import urlsplit

# ── the role marker ───────────────────────────────────────────────────

#: The role marker that says "this app REFUSES the public surface and
#: keeps its private lane + the minting tools" — the MAIN's role once
#: standalone mode is configured.
ROLE_MAIN_FENCED = "main-fenced"

#: The role marker that says "this process IS the public surface" — the
#: standalone's role. The standalone serves the public half and NEVER
#: consults ``fenced``: it has nothing to refuse.
ROLE_PUBLIC_SURFACE = "public-surface"

#: The stable token the main's refusal envelope and its WARN log line
#: carry. It is NOT a health-body key (the health body is the five base
#: keys — the token rides the WARN line and the 410's ``reason_token``).
FENCE_REASON_TOKEN = "LIVE_VIEWS_PUBLIC_SURFACE_FENCED"

#: The role's env var. The name is DERIVED from the config prefix
#: (``LiveViewsConfig.model_config.env_prefix == "ENSEMBLE_LIVE_VIEWS_"``
#: + the flat field name ``standalone_role``) — there is no hand-written
#: name to drift.
STANDALONE_ROLE_ENV_VAR = "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE"

#: The known role values. Anything else is NOT a role.
KNOWN_ROLES = frozenset({ROLE_MAIN_FENCED, ROLE_PUBLIC_SURFACE})

#: The LOUD token for the tripwire's stale-flip state: the configured
#: mint base is set but the runtime value disagrees with it.
MINT_BASE_MISMATCH_TOKEN = "LIVE_VIEWS_MINT_BASE_MISMATCH"

#: The LOUD token for the tripwire's unset-mint-base state.
MINT_BASE_UNSET_TOKEN = "LIVE_VIEWS_MINT_BASE_UNSET"


# ── the resolved mode ─────────────────────────────────────────────────


@dataclass(frozen=True)
class StandaloneMode:
    """The resolved standalone mode — frozen, so it cannot drift.

    Attributes:
        role: The normalised role (``ROLE_MAIN_FENCED`` /
            ``ROLE_PUBLIC_SURFACE``) or ``None`` for NEUTRAL (absent).
        fenced: True when a role is configured. ``fenced`` means "this
            app does NOT serve the public surface" — so the MAIN in the
            ``public-surface`` role is ALSO fenced (a fail-closed
            degradation: the main refuses its own public surface).
            The standalone never consults this flag.
        public_surface: True only for ``ROLE_PUBLIC_SURFACE``.
        source: THE ROLE'S PROVENANCE — ``"env"`` (the ENV tier supplied
            the role) or ``"none"`` (NEUTRAL — no role was selected).
            **EXACTLY TWO VALUES, NEVER ``"yaml"``** (the plan's own
            words, phase-a §6.1: "THE ROLE'S OWN SOURCE LABEL IS ``env``
            OR ``none`` — NEVER ``yaml``"). The yaml cannot SELECT the
            role, so a label reading ``yaml`` would invite exactly the
            misreading this ruling exists to prevent — that the yaml
            CHOSE the role. The REFUSAL of a yaml value is reported by
            the LOUD line that names the yaml's value and says it was
            IGNORED (it reads ``raw_source`` / ``raw_role``); it is not
            the source label's job.
        raw_role: The raw (un-normalised) value that was read, or
            ``None``. A non-empty raw value that is not a known role is
            reported LOUD (the caller reads ``raw_source`` to know WHICH
            tier the value came from).
        raw_source: THE RAW VALUE'S PROVENANCE — ``"env"`` (the env tier
            supplied the value that rides ``raw_role``), ``"yaml"`` (the
            yaml tier supplied it and it was PRESENT AND IGNORED) or
            ``None`` (no value was read). **THIS IS WHERE THE THIRD
            VALUE OF THE TIER SELECTION WENT**: the label that used to
            read ``yaml`` now lives here, so the LOUD line keeps working
            after the label stopped saying ``yaml``.
    """

    role: str | None = None
    fenced: bool = False
    public_surface: bool = False
    source: str = "none"
    raw_role: str | None = None
    raw_source: str | None = None
    # READ-ONLY surfacing of the yaml tier's presence, INDEPENDENT of the
    # tier selection (F2). The selection logic (``_select_role_tier``) is
    # unchanged: ``role``/``source``/``raw_role``/``raw_source`` keep their
    # existing semantics. This field carries the yaml's cleaned value whenever
    # the yaml tier carried one — even when the env tier also supplied a
    # role (where the selection discards the yaml and ``raw_source`` reads
    # ``"env"``). It exists so the boot path can report the ignored yaml
    # LOUDLY in that case. ``None`` means the yaml tier carried no value.
    ignored_yaml_role: str | None = None

    @property
    def is_neutral(self) -> bool:
        """True when no role is configured (today's behaviour, unchanged)."""
        return self.role is None


def _clean(value: Any) -> str | None:
    """Return a stripped string, or None for absent/blank values."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _select_role_tier(
    env_value: Any, yaml_value: Any
) -> tuple[str | None, str | None, str | None]:
    """Pick the role's tier. PURE.

    THE RULE (ruled 2026-12-13, the B1 finding): **THE ROLE IS HONOURED
    ONLY FROM THE ENV TIER.** The install ``config.yaml`` is SHARED by
    the main and the standalone, so a yaml-sourced role could never tell
    them apart — and because the yaml's ``live_views`` block is applied
    as pydantic INIT KWARGS (which BEAT env, measured on this venv), a
    single yaml line could convert the MAIN into the public surface and
    the operator's env var could not pull it back.

    ⇒ A YAML ROLE RESOLVES TO NEUTRAL, and the caller reports it LOUDLY
    (never a warning that still dispatches).

    Returns ``(role_candidate, ignored_raw, raw_source)`` — the THIRD
    element is **THE RAW VALUE'S PROVENANCE** (the ROLE's provenance is
    the record's ``source``, computed by :func:`_role_source_label`):

    * ``(env_clean, None, "env")`` — the ENV tier supplied the value;
    * ``(None, yaml_clean, "yaml")`` — the yaml tier's value is IGNORED:
      the role is NEUTRAL, and the ignored value rides the record so the
      caller can name it LOUDLY;
    * ``(None, None, None)`` — neither tier carries a value.
    """
    env_clean = _clean(env_value)
    if env_clean is not None:
        return env_clean, None, "env"
    yaml_clean = _clean(yaml_value)
    if yaml_clean is not None:
        return None, yaml_clean, "yaml"
    return None, None, None


def _role_source_label(
    *, role: str | None, raw_env: Any, raw_source: str | None
) -> str:
    """THE ROLE'S PROVENANCE LABEL — ``"env"`` or ``"none"``. PURE.

    **THE LABEL HAS EXACTLY TWO VALUES** (the plan's own words, phase-a
    §6.1): ``env`` (the ENV tier supplied the role) and ``none``
    (NEUTRAL — no role was selected). It NEVER reads ``yaml`` — the yaml
    cannot select the role, so a label reading ``yaml`` beside the role
    in the boot log invites exactly the misreading this ruling exists to
    prevent: that the yaml CHOSE the role. The refusal of a yaml value is
    reported by the LOUD line (it names the yaml's value and says it was
    IGNORED), never by the label.

    ``none`` covers EVERY non-env outcome:

    * no env value at all;
    * a yaml-only value (IGNORED, NEUTRAL, logged LOUDLY);
    * an INVALID env value (a non-empty value that is not a known role);
    * a padded or case-folded env value THE EXACT CHECK REJECTS — the
      exact test (F-9) compares the RAW bytes against the marker, so
      ``" public-surface "`` and ``"PUBLIC-SURFACE"`` are NOT the marker
      and the boot path REFUSES them (the dispatch's second rule). The
      env tier did not supply a usable role, so the label says ``none``.
    """
    if raw_source != "env" or role is None:
        return "none"
    if role == ROLE_PUBLIC_SURFACE:
        # The EXACT check (F-9): the RAW bytes, not the trimmed ones.
        raw_text = raw_env if isinstance(raw_env, str) else str(raw_env)
        if raw_text != ROLE_PUBLIC_SURFACE:
            return "none"
    return "env"


def _normalise_role(raw: Any) -> str | None:
    """Map a raw tier value onto a known role, or None (NEUTRAL)."""
    text = _clean(raw)
    if text is None:
        return None
    lowered = text.lower()
    if lowered in KNOWN_ROLES:
        return lowered
    return None


def resolve_role(env_value: Any, yaml_value: Any) -> str | None:
    """Resolve the role from the two tiers. PURE — no I/O, no logging.

    Returns the normalised role (``ROLE_MAIN_FENCED`` /
    ``ROLE_PUBLIC_SURFACE``) or ``None`` for NEUTRAL. The ENV tier is
    the ONLY tier that is honoured (B1): a yaml-only value resolves
    NEUTRAL, an absent value on both tiers resolves NEUTRAL, and an
    unknown value on the ENV tier resolves NEUTRAL (today's behaviour) —
    the caller reports an unknown non-empty value LOUD via
    :class:`StandaloneMode`'s ``raw_source`` / ``raw_role`` (the ROLE's
    own label, ``source``, stays ``env`` or ``none``).
    """
    candidate, _ignored, _source = _select_role_tier(env_value, yaml_value)
    return _normalise_role(candidate)


def read_role_from_env(env: Mapping[str, str] | None = None) -> str | None:
    """Read the role's raw env value. THE ONE IMPURE READ.

    ``env=None`` reads the process environment (``os.environ``); an
    injected mapping keeps the call pure and is what the tests use.

    THE VALUE IS RAW — NOT STRIPPED, NOT CASE-FOLDED. The EXACT check
    (F-9) compares the bytes the operator wrote against the marker (the
    wrapper's role guard does exactly the same), so the reader must not
    launder the value before the comparison. The stripping lives in the
    tier selection (:func:`_clean`), not in the read.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    try:
        value = source.get(STANDALONE_ROLE_ENV_VAR)
    except Exception:  # pragma: no cover - a broken mapping must not raise
        return None
    if value is None:
        return None
    return value if isinstance(value, str) else str(value)


def resolve_standalone_mode(
    env: Mapping[str, str] | str | None = None,
    yaml_role: Any = None,
) -> StandaloneMode:
    """Resolve the standalone mode for this process.

    The environment read is confined to :func:`read_role_from_env` —
    this function performs no I/O of its own beyond that delegated read
    and is therefore unit-testable with an injected mapping (no daemon
    state).

    ``yaml_role`` is the post-merge ``live_views.standalone_role`` value
    (the yaml tier). THE YAML TIER IS NOT HONOURED FOR THE ROLE (B1):
    the install ``config.yaml`` is SHARED by the main and the
    standalone, so a yaml value can never tell the two apart. A yaml
    value therefore resolves the role to NEUTRAL and is reported as
    ``raw_source="yaml"`` (with the ignored value on ``raw_role``) so
    the caller can say so LOUDLY. The ROLE's OWN LABEL
    (:attr:`StandaloneMode.source`) reads ``env`` or ``none`` — NEVER
    ``yaml``: the yaml cannot select the role, so the label must not
    invite the reading that it did.

    ``env`` accepts THREE FORMS, and the form IS the contract:

    * a MAPPING — the production form (``os.environ`` is one): looked up
      under :data:`STANDALONE_ROLE_ENV_VAR`. THE KEYING CONTRACT: the
      mapping MUST be keyed by the ENV VAR NAME, not by the role value —
      the lookup reads ``mapping[STANDALONE_ROLE_ENV_VAR]``, so a
      mapping keyed by the role value itself resolves NEUTRAL;
    * a plain STRING — treated as THE ROLE VALUE ITSELF (the plain
      reading the resolver's unit tests use). It rides the env tier: a
      value that is not a known role resolves NEUTRAL with
      ``raw_source="env"`` and the raw string on ``raw_role`` — the SAME
      direction as the mapping form's unknown value, never a crash and
      never a silent pass-through;
    * ``None`` (the DEFAULT) — the process environment is read. This is
      the PRODUCTION path and it is load-bearing: the boot's role
      dispatch (``daemon/__main__.py``) calls this function with NO
      ``env`` argument, so the default form must keep reading
      ``os.environ``.

    Any other type raises ``TypeError`` rather than silently resolving
    NEUTRAL — a wrong-typed ``env`` is a caller bug, and a silent
    NEUTRAL here is exactly the fail-open this resolver exists to close.
    """
    if env is None or isinstance(env, _MappingABC):
        # None ⇒ the process environment (read_role_from_env's own
        # contract); a Mapping ⇒ the injected form, keyed by the env var
        # name.
        env_value = read_role_from_env(env)
    elif isinstance(env, str):
        # The plain reading: the string IS the role value — do NOT hand
        # it to read_role_from_env (which would look the value up AS A
        # KEY and silently resolve NEUTRAL). The value is kept RAW (not
        # stripped): the EXACT check (F-9) compares the bytes the
        # operator wrote against the marker, so the label must see them.
        env_value = env
    else:
        raise TypeError(
            "resolve_standalone_mode(env=...): expected a Mapping keyed "
            f"by {STANDALONE_ROLE_ENV_VAR}, a plain role string, or "
            f"None (the process environment); got {type(env).__name__}"
        )
    # The tier/source bookkeeping stays HERE (the caller's job); the
    # ROLE itself goes through the public pure API :func:`resolve_role`
    # so the two public entry points cannot drift apart.
    candidate, ignored, raw_source = _select_role_tier(env_value, yaml_role)
    role = resolve_role(env_value, yaml_role)
    # The ROLE's provenance — "env" or "none", NEVER "yaml".
    source = _role_source_label(
        role=role, raw_env=env_value, raw_source=raw_source
    )
    # The raw that rides the record is the one the tier actually READ:
    # the env value when the env tier decided, the IGNORED yaml value
    # when the yaml tier was present (so the caller can name it LOUDLY).
    raw = candidate if raw_source == "env" else ignored
    # F2: surface the yaml tier's presence INDEPENDENTLY of the selection.
    # ``_clean`` is the same normalisation the tier selection uses; this is
    # read-only surfacing, it does NOT alter ``role``/``source``/``raw_role``/
    # ``raw_source`` or the tier-selection logic.
    yaml_clean = _clean(yaml_role)
    return StandaloneMode(
        role=role,
        fenced=role is not None,
        public_surface=(role == ROLE_PUBLIC_SURFACE),
        source=source,
        raw_role=raw,
        raw_source=raw_source,
        ignored_yaml_role=yaml_clean,
    )


# ── the role DISPATCH ──────────────────────────────────────────────────

#: The dispatch's decisions — the vocabulary the boot path speaks.
DISPATCH_PUBLIC_SURFACE = "public-surface"
DISPATCH_MAIN = "main"
DISPATCH_REFUSE = "refuse"


@dataclass(frozen=True)
class RoleDispatch:
    """THE ROLE DISPATCH'S VERDICT — frozen, so it cannot drift.

    Attributes:
        decision: ``DISPATCH_PUBLIC_SURFACE`` (serve the public
            surface), ``DISPATCH_MAIN`` (the main's path) or
            ``DISPATCH_REFUSE`` (the two tiers DISAGREE ⇒ the process
            must refuse, never fall through to the main's boot under
            the public unit).
        mode: the resolved :class:`StandaloneMode` — the record.
        raw_env_role: the RAW env value (or None) — the exact check's
            input.
        exact_public: True when the RAW env value IS the public role
            marker, byte for byte (F-9's exact test).
        reason: a short, stable token for the boot log.
    """

    decision: str
    mode: StandaloneMode
    raw_env_role: str | None = None
    exact_public: bool = False
    reason: str = ""


def resolve_role_dispatch(
    env_role_raw: str | None,
    yaml_role: Any = None,
) -> RoleDispatch:
    """THE ROLE DISPATCH — PURE. THE ONE place the decision is made.

    THE THREE RULES (B1 + F-7 + F-9):

    1. **THE ROLE IS HONOURED ONLY FROM THE ENV TIER.** The install
       ``config.yaml`` is SHARED by the main and the standalone, so a
       yaml role can never tell the two apart — and the yaml block is
       applied as pydantic INIT KWARGS, which BEAT env. A yaml role
       therefore resolves NEUTRAL: the main boots as the main (safe) and
       the standalone's wrapper guard refuses (fail-closed).
    2. **THE ENV TEST IS EXACT** — the RAW value is compared byte for
       byte against ``"public-surface"`` (case-sensitive, no trimming,
       no pattern), exactly like the wrapper's role guard, so the daemon
       and the wrapper can never disagree about which process this is.
    3. **A DISAGREEMENT REFUSES.** If the exact env test and the
       resolver disagree (a padded or case-folded value, a resolver
       change, …), the process REFUSES. It NEVER falls through to the
       main's boot under the public unit: the main's lifespan holds the
       RAM-guard boot sweep, and a hand-started standalone inherits the
       main's cgroup and becomes reapable.
    """
    mode = resolve_standalone_mode(env=env_role_raw or "", yaml_role=yaml_role)
    exact_public = env_role_raw == ROLE_PUBLIC_SURFACE

    if exact_public and mode.role != ROLE_PUBLIC_SURFACE:
        return RoleDispatch(
            DISPATCH_REFUSE,
            mode,
            env_role_raw,
            exact_public,
            "env-tier-says-public-resolver-disagrees",
        )
    if mode.role == ROLE_PUBLIC_SURFACE and not exact_public:
        return RoleDispatch(
            DISPATCH_REFUSE,
            mode,
            env_role_raw,
            exact_public,
            "resolver-says-public-env-tier-is-not-exact",
        )
    if mode.role == ROLE_PUBLIC_SURFACE:
        return RoleDispatch(
            DISPATCH_PUBLIC_SURFACE,
            mode,
            env_role_raw,
            exact_public,
            "env-tier-public",
        )
    return RoleDispatch(
        DISPATCH_MAIN,
        mode,
        env_role_raw,
        exact_public,
        "no-public-role",
    )


# ── the trusted-front PROXY-HEADER wiring (F-10c) ─────────────────────

#: The env var uvicorn reads its trusted-proxy list from — uvicorn's OWN
#: channel (``uvicorn.config.Config.__init__``:
#: ``os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")``).
FORWARDED_ALLOW_IPS_ENV_VAR = "FORWARDED_ALLOW_IPS"


def resolve_proxy_header_kwargs(
    trusted_front: Any,
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """THE STANDALONE'S uvicorn PROXY-HEADER KWARGS — PURE.

    THE ABSENT ANCHOR IS NEUTRAL: the anchor absent ⇒ **NO KWARGS** ⇒
    uvicorn's own defaults apply (``proxy_headers=True`` and
    ``forwarded_allow_ips=$FORWARDED_ALLOW_IPS or "127.0.0.1"``) ⇒ the
    standalone's behaviour is byte-for-byte today's.

    THE DECLARED ANCHOR: an operator-declared trusted front sits in
    front of this process ⇒ uvicorn's proxy headers are enabled
    EXPLICITLY and the trusted-proxy list is the operator's
    ``FORWARDED_ALLOW_IPS`` value (uvicorn's own channel — the plan's
    anchor is a BOOL and cannot carry an address).

    AN EMPTY LIST TRUSTS NOBODY. That is the fail-closed default: the
    anchor alone cannot name the front, and ``"*"`` is forbidden —
    MEASURED (uvicorn 0.41.0, ``_TrustedHosts.get_trusted_client_host``):
    ``"*"`` makes uvicorn take the LEFTMOST XFF entry, which is the
    ATTACKER-CONTROLLED one, so the per-IP bucket's key would become
    attacker-chosen. No address is ever guessed here.
    """
    if not bool(trusted_front):
        return {}
    source: Mapping[str, str] = os.environ if environ is None else environ
    try:
        raw = source.get(FORWARDED_ALLOW_IPS_ENV_VAR) or ""
    except Exception:  # pragma: no cover - a broken mapping must not raise
        raw = ""
    allowed = [part.strip() for part in str(raw).split(",") if part.strip()]
    return {"proxy_headers": True, "forwarded_allow_ips": allowed}


# ── the mint-base tripwire ────────────────────────────────────────────


@dataclass(frozen=True)
class MintBaseObservation:
    """What the tripwire OBSERVED. Frozen — it is a report, not a knob.

    Attributes:
        state: One of ``"live"`` / ``"mismatch"`` / ``"unset"`` /
            ``"auth-off"`` / ``"unknown"``.
        token: The LOUD token (``LIVE_VIEWS_MINT_BASE_MISMATCH`` /
            ``LIVE_VIEWS_MINT_BASE_UNSET``) or ``None``.
        level: ``"info"`` or ``"warning"`` — the LOG level the caller
            should use. The tripwire never blocks and never raises.
        message: The human-readable observation. It NAMES the tier it
            observed, so the reader can tell which state they are in.
        observed_tier: The tier the effective mint base came from.
        auth_enabled: The auth gate that was observed.
        configured_base: The CONFIGURED value that was compared.
        runtime_fallback_base: The RUNTIME value that was compared.
    """

    state: str
    token: str | None
    level: str
    message: str
    observed_tier: str | None
    auth_enabled: bool
    configured_base: str | None
    runtime_fallback_base: str | None

    @property
    def is_loud(self) -> bool:
        """True when the observation warrants a LOUD (warning) log."""
        return self.level == "warning"


def evaluate_mint_base(
    *,
    configured_base: Any,
    effective_base: Any,
    effective_tier: Any,
    runtime_fallback_base: Any,
    auth_enabled: Any,
) -> MintBaseObservation:
    """Evaluate the base-URL flip's tripwire. PURE — never raises.

    THE RUNTIME READ, NOT THE FILE. ``configured_base`` is the value the
    RUNNING process holds (``config.live_views.external_base_url``), and
    ``runtime_fallback_base`` is the post-restart runtime value
    (``config.auth.live_view_external_base_url_fallback``). A tripwire
    that read the install-root ``config.yaml`` would read the NEW value
    and call the flip applied while the running daemon still holds the
    OLD one.

    THE THREE STATES (plus the AUTH GATE):

    (a) the configured key is SET but the runtime fallback is missing or
        STALE (different value) ⇒ LOUD ``LIVE_VIEWS_MINT_BASE_MISMATCH``
        — the running daemon predates the flip.
    (b) the key is UNSET and the runtime fallback is absent ⇒ LOUD
        ``LIVE_VIEWS_MINT_BASE_UNSET`` — the daemon is minting
        host-derived (tier 2) or bind-evidence (tier 3) links. The
        message names the observed tier.
    (c) the key is SET and the runtime fallback EQUALS it ⇒ INFO (the
        flip is live).

    THE AUTH GATE, REPORTED DISTINCTLY: the runtime fallback is
    populated ONLY when auth is ON (``daemon/api.py`` copies it inside
    ``if config.auth.enabled:``), so with auth OFF the fallback's
    absence is BY CONSTRUCTION — that is NOT a stale flip. The auth-off
    case therefore gets its own non-alarming observation.

    There is NO FILE PATH in this signature: the runtime values are
    ARGUMENTS (that is what makes the "never raises" property and the
    unit test possible).
    """
    try:
        return _evaluate_mint_base(
            configured_base=configured_base,
            effective_base=effective_base,
            effective_tier=effective_tier,
            runtime_fallback_base=runtime_fallback_base,
            auth_enabled=auth_enabled,
        )
    except Exception as exc:  # pragma: no cover - the never-raises guard
        return MintBaseObservation(
            state="unknown",
            token=None,
            level="info",
            message=(
                "mint-base tripwire could not evaluate "
                f"({type(exc).__name__}: {exc})"
            ),
            observed_tier=_clean(effective_tier),
            auth_enabled=bool(auth_enabled),
            configured_base=_clean(configured_base),
            runtime_fallback_base=_clean(runtime_fallback_base),
        )


def _evaluate_mint_base(
    *,
    configured_base: Any,
    effective_base: Any,
    effective_tier: Any,
    runtime_fallback_base: Any,
    auth_enabled: Any,
) -> MintBaseObservation:
    configured = _clean(configured_base)
    fallback = _clean(runtime_fallback_base)
    tier = _clean(effective_tier)
    auth_on = bool(auth_enabled)

    if configured is not None:
        if fallback is not None and fallback == configured:
            # (c) LIVE — the flip is applied and the runtime agrees.
            return MintBaseObservation(
                state="live",
                token=None,
                level="info",
                message=(
                    "the mint base is live: the configured and the "
                    f"runtime values agree (tier={tier or 'unknown'})"
                ),
                observed_tier=tier,
                auth_enabled=auth_on,
                configured_base=configured,
                runtime_fallback_base=fallback,
            )
        if not auth_on:
            # The AUTH GATE: with auth OFF the auth-chain tier-2
            # fallback does not exist by construction ⇒ the mint base is
            # the tier-1 operator override and IS applied. NOT a stale
            # flip — a distinct, non-alarming observation.
            return MintBaseObservation(
                state="auth-off",
                token=None,
                level="info",
                message=(
                    "auth is OFF: the auth-chain tier-2 fallback does not "
                    "exist by construction; the mint base is the tier-1 "
                    f"operator override and IS applied (tier={tier or 'unknown'})"
                ),
                observed_tier=tier,
                auth_enabled=auth_on,
                configured_base=configured,
                runtime_fallback_base=fallback,
            )
        # (a) THE TRAP — the running daemon predates the flip.
        return MintBaseObservation(
            state="mismatch",
            token=MINT_BASE_MISMATCH_TOKEN,
            level="warning",
            message=(
                f"{MINT_BASE_MISMATCH_TOKEN}: the configured mint base is "
                "set but the auth-chain tier-2 fallback is stale or "
                "missing — the running daemon predates the flip (a main "
                "restart is required for the flip to take effect)"
            ),
            observed_tier=tier,
            auth_enabled=auth_on,
            configured_base=configured,
            runtime_fallback_base=fallback,
        )

    # The configured key is UNSET.
    if fallback is not None:
        # A runtime fallback with no configured key is a divergence of
        # the same family (the runtime disagrees with the config).
        return MintBaseObservation(
            state="mismatch",
            token=MINT_BASE_MISMATCH_TOKEN,
            level="warning",
            message=(
                f"{MINT_BASE_MISMATCH_TOKEN}: the runtime mint base is set "
                "but the configured key is unset — the running daemon and "
                "its config disagree"
            ),
            observed_tier=tier,
            auth_enabled=auth_on,
            configured_base=configured,
            runtime_fallback_base=fallback,
        )
    # (b) UNSET — the daemon mints host-derived (tier 2) or
    # bind-evidence (tier 3) links.
    return MintBaseObservation(
        state="unset",
        token=MINT_BASE_UNSET_TOKEN,
        level="warning",
        message=(
            f"{MINT_BASE_UNSET_TOKEN}: live_views.external_base_url is "
            "unset — the daemon is minting links from the "
            f"{tier or 'host-capture'} tier, not from an operator-"
            "declared base"
        ),
        observed_tier=tier,
        auth_enabled=auth_on,
        configured_base=configured,
        runtime_fallback_base=fallback,
    )


# ── the trusted-front scheme resolver ─────────────────────────────────


@dataclass(frozen=True)
class TrustedSchemeDecision:
    """The scheme the request should be treated as. Frozen.

    Attributes:
        enabled: True when the caller MUST normalise the request's
            forwarded-scheme inputs. False means "leave the request
            exactly as it arrived" — the ABSENT-ANCHOR NEUTRAL posture.
        trusted_scheme: ``"http"`` or ``"https"`` — the scheme the
            downstream code should believe.
        source: Where the trusted scheme came from — ``"forwarded"`` (a
            well-formed ``X-Forwarded-Proto`` from a DECLARED front),
            ``"front"`` (the declared front's own scheme), ``"socket"``
            (the ASGI scope's scheme) or ``"untrusted"``.
        strip_forwarded_proto: True when the client-supplied
            ``x-forwarded-proto`` header must be removed from the scope
            (it is only removed when a front is DECLARED — the absent
            anchor keeps today's blind read byte-for-byte).
    """

    enabled: bool
    trusted_scheme: str
    source: str
    strip_forwarded_proto: bool


def resolve_trusted_scheme(
    *,
    anchor_declared: Any,
    declared_front: Any,
    scope_scheme: Any,
    forwarded_proto: Any,
) -> TrustedSchemeDecision:
    """Resolve the trusted request scheme. PURE — no I/O, no logging.

    THE HOUSE PATTERN (the "C-2c" chain of
    ``daemon/middleware/auth.py::_effective_request_scheme``): trust
    ``X-Forwarded-Proto`` ONLY when an operator-declared front exists;
    otherwise treat a client-supplied XFP as UNTRUSTED.

    THE ABSENT ANCHOR IS NEUTRAL, NOT STRICTER. With
    ``anchor_declared`` false (the default — ``live_views.trusted_front``
    absent), the decision is ``enabled=False``: the caller must NOT
    touch the request, so the forwarded-scheme chain behaves EXACTLY as
    it does today (the blind read). That keeps the standalone's cookie
    semantics byte-identical to the main's on the day of the cut — the
    anchor is a knob that is safe to declare LATER.

    With the anchor declared:

    * a well-formed ``X-Forwarded-Proto`` (the FIRST hop of a comma
      list) from the DECLARED front is trusted (``source="forwarded"``);
    * otherwise the declared front's own scheme is the trusted fallback
      (``source="front"``) — the BaseURLResolver tier-1 semantics;
    * with no declared front at all, the XFP is untrusted and the
      ASGI scope's scheme stands (``source="untrusted"``).

    In every anchored case the client-supplied header is stripped from
    the scope, so the downstream code reads the trusted scheme only.
    """
    socket_scheme = (_clean(scope_scheme) or "http").lower()

    if not bool(anchor_declared):
        # ABSENT = NEUTRAL: the blind read survives, untouched.
        return TrustedSchemeDecision(
            enabled=False,
            trusted_scheme=socket_scheme,
            source="untrusted",
            strip_forwarded_proto=False,
        )

    front = _clean(declared_front)
    front_scheme = ""
    if front:
        try:
            front_scheme = (urlsplit(front).scheme or "").lower()
        except Exception:  # pragma: no cover - urlsplit is total
            front_scheme = ""

    xfp = ""
    if forwarded_proto:
        xfp = str(forwarded_proto).split(",")[0].strip().lower()

    if front and front_scheme in ("http", "https"):
        if xfp in ("http", "https"):
            return TrustedSchemeDecision(
                enabled=True,
                trusted_scheme=xfp,
                source="forwarded",
                strip_forwarded_proto=True,
            )
        return TrustedSchemeDecision(
            enabled=True,
            trusted_scheme=front_scheme,
            source="front",
            strip_forwarded_proto=True,
        )

    # A front is declared but carries no usable scheme (or none was
    # declared at all): the client XFP is UNTRUSTED.
    return TrustedSchemeDecision(
        enabled=True,
        trusted_scheme=socket_scheme,
        source="untrusted",
        strip_forwarded_proto=True,
    )


__all__ = [
    "DISPATCH_MAIN",
    "DISPATCH_PUBLIC_SURFACE",
    "DISPATCH_REFUSE",
    "FENCE_REASON_TOKEN",
    "FORWARDED_ALLOW_IPS_ENV_VAR",
    "KNOWN_ROLES",
    "MINT_BASE_MISMATCH_TOKEN",
    "MINT_BASE_UNSET_TOKEN",
    "MintBaseObservation",
    "ROLE_MAIN_FENCED",
    "ROLE_PUBLIC_SURFACE",
    "RoleDispatch",
    "STANDALONE_ROLE_ENV_VAR",
    "StandaloneMode",
    "TrustedSchemeDecision",
    "evaluate_mint_base",
    "read_role_from_env",
    "resolve_proxy_header_kwargs",
    "resolve_role",
    "resolve_role_dispatch",
    "resolve_standalone_mode",
    "resolve_trusted_scheme",
]
