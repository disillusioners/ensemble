"""The STANDALONE ROLE resolver (ENSEMBLE-53, phase A).

This module is the shared, dependency-free vocabulary of the standalone
public-surface split:

* the ROLE MARKER (``main-fenced`` / ``public-surface`` / absent),
* the FENCE REASON TOKEN the main's refusal envelope carries,
* the MINT-BASE TRIPWIRE (the base-URL flip's loud, non-blocking guard),
* the TRUSTED-FRONT SCHEME RESOLVER (the ``X-Forwarded-Proto`` trust
  anchor).

WHY A SEPARATE MODULE. Phase B (the main-process fence) MOUNTS the
resolver's outputs; phase A (this module) DEFINES them. A shared module
is what makes the two artifacts describe ONE system instead of two
parallel ones: the names below are the API, not an implementation
detail.

STATIC IMPORT BAN (AC13). This module imports NOTHING from ``daemon``
— only the standard library. It is imported by the standalone's app
factory and by the fenced router, and it must stay importable without
dragging the agent plane in.

The three impure surfaces are deliberately tiny and singular:

* :func:`read_role_from_env` — the ONE place that reads the process
  environment (``os.environ`` when no mapping is injected).
* :func:`resolve_standalone_mode` — composes that read with the yaml
  tier; it performs no I/O of its own.
* :func:`evaluate_mint_base` — PURE (no I/O, no logging, never raises).

Everything else in this module is a pure function of its arguments.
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
        source: The tier the role came from — ``"absent"`` / ``"env"`` /
            ``"yaml"`` / ``"invalid"``. The tier is on the record so the
            boot log can state WHERE the value came from (the file is
            never the evidence).
        raw_role: The raw (un-normalised) value that was read, or
            ``None``. A non-empty raw value that is not a known role is
            reported as ``source="invalid"`` — the caller logs it LOUD.
    """

    role: str | None = None
    fenced: bool = False
    public_surface: bool = False
    source: str = "absent"
    raw_role: str | None = None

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
) -> tuple[str | None, str]:
    """Pick the role's tier. PURE.

    THE PRECEDENCE RULE (the precise one — the broad "any yaml value
    beats env" is WRONG for this config block): the yaml block is
    applied as init kwargs, and ``load_config`` strips the None-valued
    keys of the ``live_views`` block BEFORE applying it. So for a key in
    that block:

    * a NON-NONE yaml value beats env,
    * an ABSENT or None-valued (or blank) yaml key does NOT — the env
      tier fills it, else the default.

    The env tier is the role's PER-PROCESS channel: the install
    ``config.yaml`` is SHARED by the main and the standalone, so a
    yaml-only role could never tell them apart.
    """
    yaml_clean = _clean(yaml_value)
    if yaml_clean is not None:
        return yaml_clean, "yaml"
    env_clean = _clean(env_value)
    if env_clean is not None:
        return env_clean, "env"
    return None, "absent"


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
    ``ROLE_PUBLIC_SURFACE``) or ``None`` for NEUTRAL. An absent value on
    both tiers, and an unknown value on either tier, resolve to NEUTRAL
    (today's behaviour) — the caller reports an unknown non-empty value
    LOUD via :class:`StandaloneMode`'s ``source`` / ``raw_role``.
    """
    raw, _source = _select_role_tier(env_value, yaml_value)
    return _normalise_role(raw)


def read_role_from_env(env: Mapping[str, str] | None = None) -> str | None:
    """Read the role's raw env value. THE ONE IMPURE READ.

    ``env=None`` reads the process environment (``os.environ``); an
    injected mapping keeps the call pure and is what the tests use.
    Returns the RAW value (or None) — normalisation is
    :func:`resolve_role`'s job.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    try:
        return _clean(source.get(STANDALONE_ROLE_ENV_VAR))
    except Exception:  # pragma: no cover - a broken mapping must not raise
        return None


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
    (the yaml tier).

    ``env`` accepts THREE FORMS, and the form IS the contract:

    * a MAPPING — the production form (``os.environ`` is one): looked up
      under :data:`STANDALONE_ROLE_ENV_VAR`. THE KEYING CONTRACT: the
      mapping MUST be keyed by the ENV VAR NAME, not by the role value —
      the lookup reads ``mapping[STANDALONE_ROLE_ENV_VAR]``, so a
      mapping keyed by the role value itself resolves NEUTRAL;
    * a plain STRING — treated as THE ROLE VALUE ITSELF (the plain
      reading the resolver's unit tests use). It rides the env tier: a
      value that is not a known role resolves NEUTRAL with
      ``source="invalid"`` and the raw string on ``raw_role`` — the SAME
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
        # KEY and silently resolve NEUTRAL).
        env_value = _clean(env)
    else:
        raise TypeError(
            "resolve_standalone_mode(env=...): expected a Mapping keyed "
            f"by {STANDALONE_ROLE_ENV_VAR}, a plain role string, or "
            f"None (the process environment); got {type(env).__name__}"
        )
    # The tier/source bookkeeping stays HERE (the caller's job); the
    # ROLE itself goes through the public pure API :func:`resolve_role`
    # so the two public entry points cannot drift apart.
    raw, source = _select_role_tier(env_value, yaml_role)
    role = resolve_role(env_value, yaml_role)
    if role is None and raw is not None:
        # A non-empty value that is not a role: NEUTRAL for the
        # behaviour, but NOT silent — the tier records the invalid raw.
        source = "invalid"
    return StandaloneMode(
        role=role,
        fenced=role is not None,
        public_surface=(role == ROLE_PUBLIC_SURFACE),
        source=source,
        raw_role=raw,
    )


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
    "FENCE_REASON_TOKEN",
    "KNOWN_ROLES",
    "MINT_BASE_MISMATCH_TOKEN",
    "MINT_BASE_UNSET_TOKEN",
    "MintBaseObservation",
    "ROLE_MAIN_FENCED",
    "ROLE_PUBLIC_SURFACE",
    "STANDALONE_ROLE_ENV_VAR",
    "StandaloneMode",
    "TrustedSchemeDecision",
    "evaluate_mint_base",
    "read_role_from_env",
    "resolve_role",
    "resolve_standalone_mode",
    "resolve_trusted_scheme",
]
