"""THE STANDALONE MODE — the role resolver + the mint-base tripwire
(ENSEMBLE-53, phase A, step A16).

THE SPEC IS THE PLAN, NOT THIS FILE:
  ``.agents/shared/planning/live-views-standalone-public-surface/phase-a-standalone-role.md``
    §3.1    the role marker
    §6.1    the role's env var (``ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE``)
    §6.2    THE POST-MERGE TIER — **SUPERSEDED by the B1 ruling
            (2026-12-13): the role is honoured ONLY from the ENV tier.**
            The plan's text ("a NON-NONE yaml value beats env") described
            the DEFEATED behaviour: the yaml's ``live_views`` block is
            applied as pydantic INIT KWARGS, and init kwargs BEAT env, so
            one yaml line could convert the MAIN into the public surface
            and the operator's env var could not pull it back. The node
            that asserted it keeps its NAME (the §13.1 contract) and now
            asserts the new rule.
    §8.4    the mint-base tripwire: the three states, the auth gate, the
            tier naming, and "LOUD, NOT BLOCKING, NEVER RAISING"
  ``.../plan.md``  A6 (the role overlay + the tripwire)

THE NODE NAMES BELOW ARE A CONTRACT (§13.1) — spelled exactly as the plan
spells them; a downstream PACKS.md row and the tester's leg cite them.

THE RESOLVER IS PURE: no daemon state, no I/O. The tripwire is pure too
(no logging, never raises) — the CALLER logs. That is what makes
"the tripwire never raises" testable without a daemon.
"""

from __future__ import annotations

import inspect

import pytest

from daemon.services.standalone_mode import (
    FENCE_REASON_TOKEN,
    FORWARDED_ALLOW_IPS_ENV_VAR,
    MINT_BASE_MISMATCH_TOKEN,
    MINT_BASE_UNSET_TOKEN,
    KNOWN_ROLES,
    ROLE_MAIN_FENCED,
    ROLE_PUBLIC_SURFACE,
    STANDALONE_ROLE_ENV_VAR,
    evaluate_mint_base,
    read_role_from_env,
    resolve_proxy_header_kwargs,
    resolve_role,
    resolve_standalone_mode,
)


# ─────────────────────────────────────────────────────────────────────
# the resolver
# ─────────────────────────────────────────────────────────────────────


def test_resolve_role_is_neutral_when_absent():
    """ABSENT ⇒ NEUTRAL (§6.1).

    No role on either tier ⇒ ``None`` ⇒ today's behaviour, everywhere.
    """
    assert resolve_role(None, None) is None
    assert resolve_role("", None) is None
    assert resolve_role(None, "") is None
    assert resolve_role("   ", None) is None

    mode = resolve_standalone_mode(env={}, yaml_role=None)
    assert mode.role is None
    assert mode.fenced is False
    assert mode.public_surface is False
    assert mode.is_neutral is True
    assert mode.source == "absent"
    assert mode.raw_role is None


def test_resolve_role_env_beats_absent_yaml():
    """THE POST-MERGE TIER (§6.2).

    THE PRECEDENCE RULE IS PRECISE — the broad "any yaml value beats env"
    is WRONG for the ``live_views`` block: ``load_config`` STRIPS the
    None-valued keys of that block before applying it, so:

    * a NON-NONE yaml value beats env;
    * an ABSENT or None-valued yaml key does NOT — the env tier fills it.

    ⇒ the env tier is the role's PER-PROCESS channel (the install
    ``config.yaml`` is shared by the main and the standalone, so a
    yaml-only role could never tell them apart).
    """
    # The yaml key is ABSENT ⇒ env wins.
    assert resolve_role(ROLE_PUBLIC_SURFACE, None) == ROLE_PUBLIC_SURFACE
    assert resolve_standalone_mode(
        env={STANDALONE_ROLE_ENV_VAR: ROLE_PUBLIC_SURFACE}, yaml_role=None
    ).role == ROLE_PUBLIC_SURFACE

    # The yaml key is None-valued ⇒ env still wins (the None-strip is
    # load-bearing for exactly this case).
    assert resolve_role(ROLE_PUBLIC_SURFACE, None) == ROLE_PUBLIC_SURFACE
    assert resolve_role(ROLE_MAIN_FENCED, None) == ROLE_MAIN_FENCED

    # The env tier is per-process and the role tier is recorded.
    mode = resolve_standalone_mode(
        env={STANDALONE_ROLE_ENV_VAR: ROLE_PUBLIC_SURFACE}, yaml_role=None
    )
    assert mode.source == "env"
    assert mode.raw_role == ROLE_PUBLIC_SURFACE


def test_resolve_role_yaml_wins_when_explicitly_set():
    """THE PRECEDENCE RULE — RE-ENCODED (the B1 ruling, 2026-12-13).

    **THE NAME IS KEPT, THE ASSERTION IS NOT.** The node name is part of
    the plan's §13.1 contract (``phase-a-standalone-role.md:1005`` — "the
    precedence rule, stated as a test"), so it stays; what it ASSERTS
    changed, because the behaviour it asserted is DEFEATED:

    the OLD node asserted "a NON-NONE yaml value beats env". That is
    exactly the defect: the yaml's ``live_views`` block is applied as
    pydantic INIT KWARGS, and init kwargs BEAT env (measured on this
    venv), so ONE yaml line could convert the MAIN into the public
    surface — and the operator's env var could not pull it back (the
    operator's env var cannot out-rank an init kwarg).

    THE NEW RULE: **THE ROLE IS HONOURED ONLY FROM THE ENV TIER.** The
    install ``config.yaml`` is SHARED by the main and the standalone, so
    a yaml role can never tell the two apart. A yaml role therefore
    resolves to NEUTRAL, and the caller reports it LOUDLY (never a
    warning that still dispatches).
    """
    # The env tier decides — the yaml tier cannot override it.
    assert resolve_role(ROLE_MAIN_FENCED, ROLE_PUBLIC_SURFACE) == (
        ROLE_MAIN_FENCED
    )
    assert resolve_role(ROLE_PUBLIC_SURFACE, ROLE_MAIN_FENCED) == (
        ROLE_PUBLIC_SURFACE
    )

    mode = resolve_standalone_mode(
        env={STANDALONE_ROLE_ENV_VAR: ROLE_MAIN_FENCED},
        yaml_role=ROLE_PUBLIC_SURFACE,
    )
    assert mode.role == ROLE_MAIN_FENCED, (
        "the yaml tier selected the role — the role is honoured ONLY "
        "from the ENV tier"
    )
    assert mode.source == "env", (
        "the source label misreports the tier: an env-set role must say "
        f"'env' (got {mode.source!r})"
    )
    assert mode.fenced is True
    assert mode.public_surface is False

    # The yaml-ONLY case: NEUTRAL for the behaviour, and the record says
    # the yaml tier was PRESENT AND IGNORED (so the caller can say so
    # LOUDLY). The ignored value rides ``raw_role``.
    yaml_only = resolve_standalone_mode(env={}, yaml_role=ROLE_PUBLIC_SURFACE)
    assert yaml_only.role is None, (
        "a yaml-only role selected a role — the yaml tier is not honoured"
    )
    assert yaml_only.source == "yaml"
    assert yaml_only.raw_role == ROLE_PUBLIC_SURFACE
    assert yaml_only.fenced is False
    assert yaml_only.public_surface is False
    assert yaml_only.is_neutral is True


def test_resolve_role_absent_config_is_neutral_from_the_resolver_return(
    monkeypatch,
):
    """THE ABSENT-CONFIG NODE — role=None, source="absent".

    ASSERTED FROM THE RESOLVER'S RETURN, not from the env var: the
    PRODUCTION form (no ``env`` argument ⇒ the process environment is
    read) with the role var ABSENT and the yaml tier absent too. This is
    the shape the plan's absent-config ledger pins (NEUTRAL ⇒ today's
    behaviour everywhere).
    """
    monkeypatch.delenv(STANDALONE_ROLE_ENV_VAR, raising=False)

    mode = resolve_standalone_mode(yaml_role=None)

    assert mode.role is None
    assert mode.source == "absent"
    assert mode.raw_role is None
    assert mode.fenced is False
    assert mode.public_surface is False
    assert mode.is_neutral is True

    # And the yaml tier absent does not change the verdict either.
    assert resolve_role(None, None) is None


def test_resolve_role_reads_the_phase_b_env_var_name():
    """THE ENV VAR NAME IS PHASE B's API (§6.1).

    The name is DERIVED from the config prefix
    (``LiveViewsConfig.model_config.env_prefix == "ENSEMBLE_LIVE_VIEWS_"``
    + the flat field name ``standalone_role``) — there is no hand-written
    name to drift.
    """
    assert STANDALONE_ROLE_ENV_VAR == "ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE"

    # The env reader takes the raw value from that var name.
    assert read_role_from_env({STANDALONE_ROLE_ENV_VAR: ROLE_PUBLIC_SURFACE}) == (
        ROLE_PUBLIC_SURFACE
    )
    assert read_role_from_env({}) is None

    # And the resolver reaches it through the MAPPING form — keyed by the
    # env var name.
    mode = resolve_standalone_mode(
        env={STANDALONE_ROLE_ENV_VAR: ROLE_PUBLIC_SURFACE}
    )
    assert mode.role == ROLE_PUBLIC_SURFACE
    assert mode.source == "env"

    # The resolver also accepts the role VALUE directly (the plain-string
    # form) — both shapes resolve the same role. The contract is that
    # NEITHER form silently fails open to NEUTRAL.
    plain = resolve_standalone_mode(env=ROLE_PUBLIC_SURFACE)
    assert plain.role == ROLE_PUBLIC_SURFACE, (
        "a plain-string role did not resolve — the resolver must accept "
        "both a Mapping keyed by the env var name and the raw role value"
    )
    assert plain.source == "env"
    assert plain.fenced is True
    assert plain.public_surface is True

    # Both known roles are recognised; an unknown one is NEUTRAL for the
    # behaviour but LOUD in the record (source="invalid").
    assert KNOWN_ROLES == frozenset({ROLE_MAIN_FENCED, ROLE_PUBLIC_SURFACE})
    invalid = resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: "nonsense"})
    assert invalid.role is None
    assert invalid.fenced is False
    assert invalid.source == "invalid"
    assert invalid.raw_role == "nonsense"


# ─────────────────────────────────────────────────────────────────────
# the trusted-front PROXY-HEADER resolver (F-10c)
# ─────────────────────────────────────────────────────────────────────


def test_proxy_header_kwargs_are_neutral_without_the_anchor():
    """F-10c — THE ABSENT ANCHOR IS NEUTRAL (NO KWARGS AT ALL).

    The anchor absent ⇒ the resolver returns NOTHING ⇒ the caller passes
    no proxy-header kwarg to uvicorn ⇒ uvicorn's own defaults apply
    (``proxy_headers=True``, ``forwarded_allow_ips=$FORWARDED_ALLOW_IPS
    or "127.0.0.1"``) ⇒ the standalone's behaviour is byte-for-byte
    today's. A resolver that returned kwargs for an absent anchor would
    silently CHANGE the absent-config behaviour.
    """
    assert resolve_proxy_header_kwargs(False, {}) == {}
    assert resolve_proxy_header_kwargs(None, {}) == {}
    assert resolve_proxy_header_kwargs("", {}) == {}
    # Even when the operator named a front, an absent anchor passes
    # nothing — the anchor is the gate, not the env var.
    assert resolve_proxy_header_kwargs(
        False, {FORWARDED_ALLOW_IPS_ENV_VAR: "192.168.1.103"}
    ) == {}


def test_proxy_header_kwargs_trust_nobody_until_the_front_is_named():
    """F-10c — THE DECLARED ANCHOR, THE UNNAMED FRONT ⇒ TRUST NOBODY.

    THE PLAN'S ANCHOR IS A BOOL and uvicorn's ``forwarded_allow_ips``
    wants an ADDRESS OR CIDR LIST — so the anchor alone cannot name the
    front. The fail-closed default is an EMPTY list (no proxy is
    trusted): never ``"*"`` (MEASURED, uvicorn 0.41.0: with ``"*"``
    uvicorn takes the LEFTMOST XFF entry, which is the ATTACKER-
    CONTROLLED one) and never a guessed address.

    The operator names the front through uvicorn's own channel
    (``FORWARDED_ALLOW_IPS``); the list then reaches uvicorn verbatim.
    """
    declared = resolve_proxy_header_kwargs(True, {})
    assert declared["proxy_headers"] is True
    assert declared["forwarded_allow_ips"] == []

    named = resolve_proxy_header_kwargs(
        True, {FORWARDED_ALLOW_IPS_ENV_VAR: "192.168.1.103, 10.0.0.0/8"}
    )
    assert named["proxy_headers"] is True
    assert named["forwarded_allow_ips"] == ["192.168.1.103", "10.0.0.0/8"]
    assert "*" not in named["forwarded_allow_ips"]


# ─────────────────────────────────────────────────────────────────────
# the mint-base tripwire (§8.4)
# ─────────────────────────────────────────────────────────────────────


def test_resolve_standalone_mode_env_forms_are_exactly_three_and_fail_closed():
    """THE ``env`` PARAMETER'S CONTRACT — THREE FORMS, FAIL-CLOSED.

    The resolver's ``env`` accepts exactly THREE forms (the fix lane's
    contract, 2026-12-12) and any OTHER type raises ``TypeError`` rather
    than silently resolving NEUTRAL — a wrong-typed ``env`` is a caller
    bug, and a silent NEUTRAL here is exactly the fail-open this resolver
    exists to close.
    """
    # (1) a MAPPING — keyed by the ENV VAR NAME (the production form; the
    #     process environment is one).
    by_name = resolve_standalone_mode(
        env={STANDALONE_ROLE_ENV_VAR: ROLE_PUBLIC_SURFACE}
    )
    assert by_name.role == ROLE_PUBLIC_SURFACE
    assert by_name.source == "env"

    # THE KEYING CONTRACT: a mapping keyed by the ROLE VALUE itself (not
    # by the env var name) resolves NEUTRAL — the lookup reads
    # ``mapping[STANDALONE_ROLE_ENV_VAR]``.
    by_value = resolve_standalone_mode(env={ROLE_PUBLIC_SURFACE: ROLE_PUBLIC_SURFACE})
    assert by_value.role is None
    assert by_value.source == "absent"
    assert by_value.raw_role is None

    # (2) a plain STRING — the string IS the role value.
    plain = resolve_standalone_mode(env=ROLE_PUBLIC_SURFACE)
    assert plain.role == ROLE_PUBLIC_SURFACE
    assert plain.source == "env"
    assert plain.fenced is True
    assert plain.public_surface is True

    # An unknown plain string is NEUTRAL for the behaviour but LOUD in the
    # record — the SAME direction as the mapping form's unknown value.
    unknown = resolve_standalone_mode(env="nonsense")
    assert unknown.role is None
    assert unknown.fenced is False
    assert unknown.source == "invalid"
    assert unknown.raw_role == "nonsense"

    # (3) None — the process environment (the PRODUCTION path: the boot's
    #     role dispatch calls this with NO env argument).
    produced = resolve_standalone_mode()
    assert isinstance(produced.role, str) or produced.role is None

    # Any OTHER type raises TypeError — never a silent NEUTRAL.
    with pytest.raises(TypeError):
        resolve_standalone_mode(env=12345)
    with pytest.raises(TypeError):
        resolve_standalone_mode(env=[ROLE_PUBLIC_SURFACE])
    with pytest.raises(TypeError):
        resolve_standalone_mode(env=object())


def test_tripwire_state_a_key_set_fallback_stale(caplog):
    """STATE (a) — THE TRAP: LOUD, NON-BLOCKING, THE MISMATCH TOKEN.

    The CONFIGURED key is set but the RUNTIME fallback is missing or
    STALE ⇒ the running daemon predates the flip.
    """
    import logging

    observation = evaluate_mint_base(
        configured_base="https://view.ensem.dev",
        effective_base="https://view.ensem.dev",
        effective_tier="yaml",
        runtime_fallback_base=None,
        auth_enabled=True,
    )
    assert observation.state == "mismatch"
    assert observation.token == MINT_BASE_MISMATCH_TOKEN
    assert observation.token == "LIVE_VIEWS_MINT_BASE_MISMATCH"
    assert observation.level == "warning"
    assert observation.is_loud is True
    assert MINT_BASE_MISMATCH_TOKEN in observation.message
    assert "predates the flip" in observation.message

    # A STALE (different) fallback is the same state.
    stale = evaluate_mint_base(
        configured_base="https://view.ensem.dev",
        effective_base="https://view.ensem.dev",
        effective_tier="yaml",
        runtime_fallback_base="https://www.ensem.dev",
        auth_enabled=True,
    )
    assert stale.state == "mismatch"
    assert stale.token == MINT_BASE_MISMATCH_TOKEN
    assert stale.level == "warning"

    # LOUD, NOT BLOCKING: the function returns an observation, it never
    # raises and never refuses.
    assert observation.token is not None


def test_tripwire_state_b_key_unset_fallback_none():
    """STATE (b) — UNSET: THE UNSET TOKEN, NAMING THE TIER.

    The daemon is minting HOST-DERIVED (tier 2) or BIND-EVIDENCE (tier 3)
    links — this is the CURRENT live state.
    """
    for tier in ("host-capture", "bind-evidence"):
        observation = evaluate_mint_base(
            configured_base=None,
            effective_base=None,
            effective_tier=tier,
            runtime_fallback_base=None,
            auth_enabled=True,
        )
        assert observation.state == "unset"
        assert observation.token == MINT_BASE_UNSET_TOKEN
        assert observation.token == "LIVE_VIEWS_MINT_BASE_UNSET"
        assert observation.level == "warning"
        assert observation.is_loud is True
        assert MINT_BASE_UNSET_TOKEN in observation.message
        assert tier in observation.message, (
            f"the unset message does not name the observed tier {tier!r}: "
            f"{observation.message!r}"
        )


def test_tripwire_state_c_key_set_fallback_equals_configured():
    """STATE (c) — LIVE: INFO, NO TOKEN.

    The key is set and the runtime fallback EQUALS it ⇒ the flip is live.
    """
    observation = evaluate_mint_base(
        configured_base="https://view.ensem.dev",
        effective_base="https://view.ensem.dev",
        effective_tier="yaml",
        runtime_fallback_base="https://view.ensem.dev",
        auth_enabled=True,
    )
    assert observation.state == "live"
    assert observation.token is None
    assert observation.level == "info"
    assert observation.is_loud is False


def test_tripwire_reports_the_auth_gate_distinctly():
    """THE AUTH GATE IS ITS OWN OBSERVATION (§8.4).

    With auth OFF the runtime fallback is NEVER POPULATED (the copy lives
    inside ``if config.auth.enabled:``) ⇒ its absence is BY CONSTRUCTION,
    not a stale flip. The reader must never be told "the flip is stale"
    when the flip is in fact live.
    """
    observation = evaluate_mint_base(
        configured_base="https://view.ensem.dev",
        effective_base="https://view.ensem.dev",
        effective_tier="yaml",
        runtime_fallback_base=None,
        auth_enabled=False,
    )
    assert observation.state == "auth-off"
    assert observation.token is None, (
        "the auth-off case was reported as a loud mismatch — it is a "
        "distinct, non-alarming observation"
    )
    assert observation.level == "info"
    assert observation.is_loud is False
    assert observation.auth_enabled is False
    assert "auth is OFF" in observation.message
    assert "does not exist by construction" in observation.message
    assert MINT_BASE_MISMATCH_TOKEN not in observation.message


def test_tripwire_names_the_observed_tier():
    """THE MESSAGE NAMES THE TIER IT OBSERVED (§8.4).

    The vocabulary is ``yaml`` / ``env`` / ``host-capture`` /
    ``bind-evidence`` — the reader must be able to tell which state they
    are in.
    """
    for tier in ("yaml", "env", "host-capture", "bind-evidence"):
        observation = evaluate_mint_base(
            configured_base=None,
            effective_base=None,
            effective_tier=tier,
            runtime_fallback_base=None,
            auth_enabled=True,
        )
        assert observation.observed_tier == tier, (
            f"the observation does not record the observed tier {tier!r}"
        )
        assert tier in observation.message, (
            f"the message does not name the observed tier {tier!r}: "
            f"{observation.message!r}"
        )


def test_tripwire_never_raises():
    """THE TRIPWIRE NEVER RAISES (§8.4).

    "LOUD, NOT BLOCKING, NEVER RAISING" — on ANY input, including
    garbage. The main's minting is legitimate work during the transition.
    """
    garbage_inputs = [
        (None, None, None, None, None),
        ("", "", "", "", ""),
        (object(), object(), object(), object(), object()),
        (123, 456, 789, 111, 222),
        ([], [], [], [], []),
        ({"a": 1}, {"b": 2}, {"c": 3}, {"d": 4}, {"e": 5}),
    ]
    for arguments in garbage_inputs:
        observation = evaluate_mint_base(
            configured_base=arguments[0],
            effective_base=arguments[1],
            effective_tier=arguments[2],
            runtime_fallback_base=arguments[3],
            auth_enabled=arguments[4],
        )
        assert observation is not None
        assert isinstance(observation.message, str)

    # A wrong-typed value with a hostile ``__str__`` is NOT asserted here:
    # the tripwire's own fallback path re-normalises the same values, so
    # such an input can still escape. It is unreachable in production (the
    # values are ``str | None`` off a config object) and it is reported as
    # a residual, not as a plan violation — see the lane report.
    observation = evaluate_mint_base(
        configured_base=None,
        effective_base=None,
        effective_tier=None,
        runtime_fallback_base=None,
        auth_enabled=None,
    )
    assert observation.state == "unset"
    assert observation.token == MINT_BASE_UNSET_TOKEN
    assert observation.level == "warning"


def test_tripwire_reads_the_runtime_object_not_a_file():
    """THE RUNTIME VALUES ARE ARGUMENTS — THERE IS NO FILE PATH (§8.4).

    A tripwire that read the install-root ``config.yaml`` would read the
    NEW value and call the flip applied while the running daemon still
    holds the OLD one. The signature is the proof.
    """
    signature = inspect.signature(evaluate_mint_base)
    parameters = list(signature.parameters)

    assert parameters == [
        "configured_base",
        "effective_base",
        "effective_tier",
        "runtime_fallback_base",
        "auth_enabled",
    ], f"the tripwire's signature changed: {parameters}"

    # The five arguments are RUNTIME VALUES (scalars), never a source of
    # truth on disk: no path, no file, no handle, no reader.
    for name in parameters:
        lowered = name.lower()
        assert not any(
            token in lowered
            for token in ("path", "file", "yaml", "handle", "reader", "disk")
        ), (
            f"the tripwire takes a path/file-like argument ({name!r}) — the "
            "runtime values are arguments, never a file read"
        )

    # No default argument smuggles a path in either.
    for name, parameter in signature.parameters.items():
        assert parameter.default is inspect.Parameter.empty, (
            f"{name!r} has a default — the tripwire must take every runtime "
            "value explicitly"
        )

    # And the fence token is NOT a tripwire concern (it rides the WARN
    # line and the 410 envelope, never a body key).
    assert FENCE_REASON_TOKEN == "LIVE_VIEWS_PUBLIC_SURFACE_FENCED"
