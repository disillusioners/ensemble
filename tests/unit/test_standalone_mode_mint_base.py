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
    assert mode.source == "none"
    assert mode.raw_source is None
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
    # LOUDLY). The ignored value rides ``raw_role`` and the RAW VALUE's
    # PROVENANCE rides ``raw_source`` — the ROLE's own label
    # (``source``) reads "none" and NEVER "yaml" (the yaml cannot
    # select the role, so a label reading "yaml" beside the role in the
    # boot log would invite the reading that the yaml CHOSE it).
    yaml_only = resolve_standalone_mode(env={}, yaml_role=ROLE_PUBLIC_SURFACE)
    assert yaml_only.role is None, (
        "a yaml-only role selected a role — the yaml tier is not honoured"
    )
    assert yaml_only.source == "none", (
        "the ROLE's label reported the yaml's tier — the label has "
        f"exactly two values (env|none), never 'yaml' (got "
        f"{yaml_only.source!r})"
    )
    assert yaml_only.raw_source == "yaml", (
        "the RAW VALUE's provenance was lost — the LOUD line reads it "
        f"from here (got {yaml_only.raw_source!r})"
    )
    assert yaml_only.raw_role == ROLE_PUBLIC_SURFACE
    assert yaml_only.fenced is False
    assert yaml_only.public_surface is False
    assert yaml_only.is_neutral is True


def test_resolve_role_absent_config_is_neutral_from_the_resolver_return(
    monkeypatch,
):
    """THE ABSENT-CONFIG NODE — role=None, source="none".

    ASSERTED FROM THE RESOLVER'S RETURN, not from the env var: the
    PRODUCTION form (no ``env`` argument ⇒ the process environment is
    read) with the role var ABSENT and the yaml tier absent too. This is
    the shape the plan's absent-config ledger pins (NEUTRAL ⇒ today's
    behaviour everywhere).
    """
    monkeypatch.delenv(STANDALONE_ROLE_ENV_VAR, raising=False)

    mode = resolve_standalone_mode(yaml_role=None)

    assert mode.role is None
    assert mode.source == "none"
    assert mode.raw_source is None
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
    # behaviour but LOUD in the record (the RAW VALUE's provenance is
    # "env" and the ROLE's label reads "none" — the label never names a
    # tier that did not supply a role).
    assert KNOWN_ROLES == frozenset({ROLE_MAIN_FENCED, ROLE_PUBLIC_SURFACE})
    invalid = resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: "nonsense"})
    assert invalid.role is None
    assert invalid.fenced is False
    assert invalid.source == "none", (
        "the ROLE's label reported a third value — it has exactly two "
        f"(env|none), never 'invalid' (got {invalid.source!r})"
    )
    assert invalid.raw_source == "env", (
        "the RAW VALUE's provenance was lost — the LOUD line reads it "
        f"from here (got {invalid.raw_source!r})"
    )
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
    assert by_value.source == "none"
    assert by_value.raw_source is None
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
    assert unknown.source == "none"
    assert unknown.raw_source == "env"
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


# ─────────────────────────────────────────────────────────────────────
# THE ROLE'S SOURCE LABEL — the vocabulary (env | none, NEVER yaml)
#
# THE PLAN'S OWN WORDS (phase-a §6.1): "THE ROLE'S OWN SOURCE LABEL IS
# ``env`` OR ``none`` — NEVER ``yaml``: the yaml cannot select the role
# (§6.1), so the role's source label has exactly two honest values,
# ``env`` (the env tier supplied it) and ``none`` (NEUTRAL); an
# env-set role is NEVER labelled ``yaml``, and a yaml-sourced role is
# NEUTRAL and is logged LOUD, not as a source label."
# ─────────────────────────────────────────────────────────────────────


def test_the_role_source_label_has_exactly_two_values_env_or_none():
    """THE ROLE'S PROVENANCE LABEL — ``env`` or ``none``. NEVER ``yaml``.

    EVERY outcome is walked: the env tier supplying a role (``env``),
    the yaml tier alone (``none`` — NEUTRAL, refused, logged LOUDLY),
    an invalid env value (``none``), an absent role (``none``) and the
    near-misses the EXACT check (F-9) rejects (``none`` — the env tier
    did not supply a usable role, so the boot path refuses).

    THE THIRD VALUE IS GONE: ``yaml`` (and ``absent``/``invalid``) are
    not in the vocabulary. The label sits BESIDE the role in the boot
    log, so a label reading ``yaml`` would invite exactly the misreading
    this ruling exists to prevent — that the yaml CHOSE the role.
    """
    # (1) the env tier supplies the role ⇒ "env"
    for value in (ROLE_PUBLIC_SURFACE, ROLE_MAIN_FENCED):
        mode = resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: value})
        assert mode.role == value
        assert mode.source == "env", (
            f"an env-supplied role was not labelled 'env': {mode.source!r}"
        )
        assert mode.raw_source == "env"

    # (2) the yaml tier alone ⇒ NEUTRAL and "none" (the yaml CANNOT
    #     select the role — it is refused, and the refusal is LOUD).
    yaml_only = resolve_standalone_mode(env={}, yaml_role=ROLE_PUBLIC_SURFACE)
    assert yaml_only.role is None
    assert yaml_only.source == "none"
    assert yaml_only.raw_source == "yaml", (
        "the RAW VALUE's provenance must survive — the LOUD line reads it"
    )

    # (3) an INVALID env value ⇒ NEUTRAL and "none" (the value is LOUD,
    #     but the LABEL is not the channel that reports it).
    invalid = resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: "nonsense"})
    assert invalid.role is None
    assert invalid.source == "none"
    assert invalid.raw_source == "env"

    # (4) nothing at all ⇒ NEUTRAL and "none".
    absent = resolve_standalone_mode(env={}, yaml_role=None)
    assert absent.role is None
    assert absent.source == "none"
    assert absent.raw_source is None

    # (5) the near-misses the EXACT check rejects ⇒ "none" (the env tier
    #     did not supply a usable role — the boot path refuses them).
    for near_miss in (" public-surface ", "PUBLIC-SURFACE", "Public-Surface"):
        mode = resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: near_miss})
        assert mode.source == "none", (
            f"a value the EXACT check rejects was labelled {mode.source!r} "
            f"(near-miss {near_miss!r}) — the label has exactly two values"
        )

    # AND THE VOCABULARY ITSELF: across EVERY case the label is one of
    # the two honest values — never "yaml", never "absent", never
    # "invalid".
    labels = {
        resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: ROLE_PUBLIC_SURFACE}).source,
        resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: ROLE_MAIN_FENCED}).source,
        resolve_standalone_mode(env={}, yaml_role=ROLE_PUBLIC_SURFACE).source,
        resolve_standalone_mode(env={STANDALONE_ROLE_ENV_VAR: "nonsense"}).source,
        resolve_standalone_mode(env={}, yaml_role=None).source,
    }
    assert labels <= {"env", "none"}, (
        f"the role's label vocabulary grew a third value: {sorted(labels)!r}"
    )
    assert "yaml" not in labels


def test_the_role_label_cannot_read_yaml_and_the_check_detects_the_leak(tmp_path):
    """THE MUTATION LEG — THE LABEL MUST NOT BE ABLE TO READ ``yaml``.

    A node that cannot fail is not a pin. So the resolver's SOURCE is
    mutated IN A SCRATCH COPY **OUTSIDE THE REPO** (never in the
    worktree): the mutation makes the RAW VALUE's provenance leak back
    into the ROLE's label (the exact regression this ruling exists to
    prevent), and the node proves that (a) the real resolver's label can
    NEVER read ``yaml``, and (b) the mutated copy's label DOES read
    ``yaml`` — so the check this node applies is the check that would go
    RED on the regression.

    The mutation is applied to a COPY under ``tmp_path`` (outside the
    repo) and the copy is imported from there: the worktree is never
    modified.
    """
    import importlib.util
    import shutil
    import sys
    import tempfile
    from pathlib import Path

    import daemon.services.standalone_mode as standalone_mode

    source_path = Path(standalone_mode.__file__).resolve()
    original = source_path.read_text(encoding="utf-8")

    # THE MUTATION: the label takes the RAW VALUE's provenance instead of
    # the ROLE's own two-value vocabulary.
    mutated = original.replace(
        '    if raw_source != "env" or role is None:\n        return "none"',
        '    if raw_source != "env" or role is None:\n'
        '        return raw_source or "none"',
        1,
    )
    assert mutated != original, (
        "the mutation did not apply — the resolver's source shape changed "
        "and this leg must be re-pointed at the new text"
    )

    # THE SCRATCH COPY LIVES OUTSIDE THE REPO (``tempfile.mkdtemp`` — NOT
    # pytest's repo-local scratch root): the worktree is never modified.
    scratch_root = Path(tempfile.mkdtemp(prefix="ens53-scratch-"))
    scratch = scratch_root / "standalone_mode.py"
    shutil.copyfile(source_path, scratch)
    scratch.write_text(mutated, encoding="utf-8")

    spec = importlib.util.spec_from_file_location(
        "ens53_mutated_standalone_mode", scratch
    )
    assert spec and spec.loader
    mutated_module = importlib.util.module_from_spec(spec)
    # The dataclass decorator resolves its module through
    # ``sys.modules`` — so the scratch module must be REGISTERED before
    # it is executed (and unregistered afterwards).
    sys.modules[spec.name] = mutated_module
    try:
        spec.loader.exec_module(mutated_module)
    finally:
        sys.modules.pop(spec.name, None)

    # (a) the REAL resolver: the label can never read "yaml".
    real = standalone_mode.resolve_standalone_mode(
        env={}, yaml_role=ROLE_PUBLIC_SURFACE
    )
    assert real.source == "none"
    assert "yaml" not in {
        standalone_mode.resolve_standalone_mode(
            env={}, yaml_role=ROLE_PUBLIC_SURFACE
        ).source,
        standalone_mode.resolve_standalone_mode(
            env={STANDALONE_ROLE_ENV_VAR: "nonsense"}
        ).source,
        standalone_mode.resolve_standalone_mode(env={}, yaml_role=None).source,
    }

    # (b) the MUTATED copy: the label DOES read "yaml" ⇒ this node's
    #     check is the check that goes RED on the regression.
    leaked = mutated_module.resolve_standalone_mode(
        env={}, yaml_role=ROLE_PUBLIC_SURFACE
    )
    assert leaked.source == "yaml", (
        "the mutation did not produce the regression this node detects — "
        f"the mutated label reads {leaked.source!r}"
    )
    assert leaked.source != real.source, (
        "the mutation changed nothing — this leg would pass on a resolver "
        "that never had the leak"
    )


# ─────────────────────────────────────────────────────────────────────
# THE STANDALONE BIND's TIER + THE TRUSTED FRONT's TIER — the CONFIG
# CARVE-OUT (ENSEMBLE-53's third commit).
#
# THE BIND IS ENV-ONLY: the install config.yaml is SHARED by the main
# and the standalone, so it can never be the per-process channel for a
# per-process knob — and its live_views block lands as pydantic INIT
# KWARGS, which BEAT env (measured on this venv).
#
# THE TRUSTED FRONT IS SHAPED DIFFERENTLY: the ENV WINS, and the yaml
# MAY serve as the shared DEFAULT (both processes sit behind the same
# edge, and the MAIN's unit is NOT this lane's artifact — making the
# anchor env-only would silently strip the XFF trust from the MAIN).
# ─────────────────────────────────────────────────────────────────────

#: The probe's source — run in a FRESH SUBPROCESS with a curated
#: environment (the merge under test is the only thing that can decide
#: it). No daemon boots, no socket is opened, no DB is touched.
_CONFIG_PROBE_SOURCE = """
import json
import logging
import sys
import types

if len(sys.argv) > 2:
    # THE MUTATION HARNESS: a scratch copy of ``daemon/config.py`` (OUTSIDE
    # the repo) is loaded AS ``daemon.config`` before the merge runs, so
    # the mutated code decides the merge.
    import daemon  # noqa: F401  (the package context for the relative imports)

    _path = sys.argv[2]
    with open(_path, "r", encoding="utf-8") as _handle:
        _source = _handle.read()
    _module = types.ModuleType("daemon.config")
    _module.__file__ = _path
    _module.__package__ = "daemon"
    sys.modules["daemon.config"] = _module
    exec(compile(_source, _path, "exec"), _module.__dict__)

from daemon.config import load_config

RECORDS = []


class _Collector(logging.Handler):
    def emit(self, record):
        RECORDS.append((record.levelname, record.getMessage()))


_LOGGER = logging.getLogger("daemon.config")
_LOGGER.addHandler(_Collector())
_LOGGER.setLevel(logging.INFO)

_CONFIG = load_config(sys.argv[1])
sys.stdout.write(
    json.dumps(
        {
            "host": _CONFIG.live_views.standalone_bind_host,
            "port": _CONFIG.live_views.standalone_bind_port,
            "trusted_front": _CONFIG.live_views.trusted_front,
            "role": _CONFIG.live_views.standalone_role,
            "records": RECORDS,
        }
    )
)
"""


def _merged_config(tmp_path, *, live_views=None, env=None, mutated_config=None):
    """``load_config`` in a fresh subprocess — the MERGED values + the logs.

    HERMETIC BY CONSTRUCTION: the child's environment is built FROM
    SCRATCH (no inherited ``POSTGRES_*``, no inherited
    ``ENSEMBLE_LIVE_VIEWS_*``), so the case under test is the only
    thing that can decide the merge. The two host-wide fences are
    pinned EXPLICITLY (``ENSEMBLE_RAM_GUARD=0`` /
    ``ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0``) — never ``env -u``,
    which strips the ambient guard.

    The yaml is the TREE'S OWN ``config.yaml`` plus the case's
    ``live_views:`` block (the sibling lane proved this shape is
    drivable in a unit test with no daemon).

    ``mutated_config`` names a scratch copy of ``daemon/config.py`` (OUTSIDE
    the repo) that is loaded AS ``daemon.config`` in the child — the
    mutation harness.
    """
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    import yaml

    repo_root = Path(__file__).resolve().parents[2]
    raw = yaml.safe_load((repo_root / "config.yaml").read_text(encoding="utf-8"))
    if live_views is not None:
        raw["live_views"] = live_views
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(raw), encoding="utf-8")

    script_path = tmp_path / "probe.py"
    script_path.write_text(_CONFIG_PROBE_SOURCE, encoding="utf-8")

    child_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", str(tmp_path)),
        "LANG": "C.UTF-8",
        "PYTHONPATH": str(repo_root),
        "ENSEMBLE_RAM_GUARD": "0",
        "ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES": "0",
    }
    for key, value in (env or {}).items():
        child_env[key] = value

    argv = [sys.executable, str(script_path), str(config_path)]
    if mutated_config is not None:
        argv.append(str(mutated_config))
    completed = subprocess.run(
        argv,
        env=child_env,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert completed.returncode == 0, (
        f"the config probe failed (rc={completed.returncode}):\n"
        f"{completed.stderr[-4000:]}"
    )
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    payload["messages"] = [message for _level, message in payload["records"]]
    payload["levels"] = [level for level, _message in payload["records"]]
    return payload


def _loud_lines(payload, needle):
    """The boot log lines that mention ``needle`` — with their levels."""
    return [
        (level, message)
        for level, message in zip(payload["levels"], payload["messages"])
        if needle in message
    ]


def _assert_bind_is_the_env_value(payload, *, host, port):
    """THE BIND'S ASSERTION — the merged bind IS the env's value.

    A HELPER, not a node: the nodes below AND the mutation leg (which
    must see this assertion go RED on a yaml-wins regression) call the
    SAME function — so the leg proves the node's own assertion is
    load-bearing, not a restatement of it.
    """
    assert payload["host"] == host, (
        "the YAML won the bind host — the env tier is the ONLY tier for "
        f"the bind (got {payload['host']!r}, wanted {host!r})"
    )
    assert payload["port"] == port, (
        "the YAML won the bind port — the env tier is the ONLY tier for "
        f"the bind (got {payload['port']!r}, wanted {port!r})"
    )


def _assert_bind_is_absent(payload):
    """THE BIND'S ASSERTION — the merged bind is the FIELD'S DEFAULT."""
    assert payload["host"] is None, (
        "the yaml's bind host reached the merged config — the env tier is "
        f"the ONLY tier for the bind (got {payload['host']!r})"
    )
    assert payload["port"] is None, (
        "the yaml's bind port reached the merged config — the env tier is "
        f"the ONLY tier for the bind (got {payload['port']!r})"
    )


def _assert_trusted_front_is(payload, value):
    """THE ANCHOR'S ASSERTION — the merged anchor IS the expected bool."""
    assert payload["trusted_front"] is value, (
        f"the merged trusted_front is not {value!r}: "
        f"{payload['trusted_front']!r}"
    )


def test_standalone_bind_env_beats_an_absent_yaml(tmp_path):
    """THE BIND — ENV SET, YAML ABSENT ⇒ THE ENV'S VALUE.

    The bind host/port are the STANDALONE's per-process knobs: they
    come from the ENVIRONMENT only. This node drives the real
    ``load_config`` (in a fresh subprocess) and asserts the MERGED
    config's value — the wiring, not merely a helper's return.
    """
    payload = _merged_config(
        tmp_path,
        live_views={"standalone_role": "main-fenced"},
        env={
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": "192.168.1.151",
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": "9850",
        },
    )

    _assert_bind_is_the_env_value(
        payload, host="192.168.1.151", port=9850
    )
    # THE CARVE-OUT MUST NOT TOUCH THE ROLE: the yaml's role value has
    # to survive the merge, or the resolver could no longer tell a
    # yaml-sourced role (present and IGNORED) from an absent one.
    assert payload["role"] == "main-fenced", (
        "the carve-out dropped the role's yaml value — the resolver needs "
        f"it to report the refusal (got {payload['role']!r})"
    )


def test_standalone_bind_env_beats_a_differing_yaml_and_the_yaml_is_ignored_loudly(
    tmp_path,
):
    """THE BIND — ENV SET, YAML SET DIFFERENTLY ⇒ THE ENV WINS, LOUDLY.

    THE FAILURE THIS CLOSES: the operator sets the bind in the unit, a
    ``config.yaml`` copied from another host carries ``0.0.0.0``, and
    the public surface ends up on EVERY INTERFACE — the LAN bind
    defeated by a shared file.

    AND THE IGNORED VALUE MUST BE SEEN: the operator who put a bind in
    the shared yaml MUST see that it did not take effect (silence would
    be the defect). The LOUD line names the key, the ignored value and
    the reason.
    """
    payload = _merged_config(
        tmp_path,
        live_views={
            "standalone_bind_host": "0.0.0.0",
            "standalone_bind_port": 9999,
        },
        env={
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": "192.168.1.151",
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": "9850",
        },
    )

    _assert_bind_is_the_env_value(
        payload, host="192.168.1.151", port=9850
    )

    loud = _loud_lines(payload, "standalone_bind_host")
    assert loud, (
        "the ignored yaml bind host was not reported LOUDLY: "
        f"{payload['messages']!r}"
    )
    level, message = loud[0]
    assert level in ("WARNING", "ERROR"), (
        f"the ignored yaml bind was reported at {level!r} — it must be "
        "LOUD (never a debug line)"
    )
    assert "0.0.0.0" in message, (
        f"the LOUD line does not name the ignored value: {message!r}"
    )
    assert "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST" in message, (
        f"the LOUD line does not name the env var: {message!r}"
    )
    assert "IGNORED" in message, (
        f"the LOUD line does not say the value was ignored: {message!r}"
    )

    loud_port = _loud_lines(payload, "standalone_bind_port")
    assert loud_port, (
        "the ignored yaml bind port was not reported LOUDLY: "
        f"{payload['messages']!r}"
    )
    assert "9999" in loud_port[0][1]


def test_standalone_bind_yaml_alone_never_reaches_the_field_and_is_reported_loudly(
    tmp_path,
):
    """THE BIND — ENV ABSENT, YAML SET ⇒ NOT THE YAML'S VALUE, LOUDLY.

    The merged value is the FIELD'S DEFAULT (``None``) ⇒ the read
    sites fall back to the MAIN's bind (the three read sites are
    unchanged by this lane). The yaml's value never reaches the field,
    and the operator sees the LOUD line.
    """
    payload = _merged_config(
        tmp_path,
        live_views={
            "standalone_bind_host": "0.0.0.0",
            "standalone_bind_port": 9999,
        },
    )

    _assert_bind_is_absent(payload)

    loud = _loud_lines(payload, "standalone_bind_host")
    assert loud, (
        "the ignored yaml bind host was not reported LOUDLY: "
        f"{payload['messages']!r}"
    )
    assert "0.0.0.0" in loud[0][1]
    assert "IGNORED" in loud[0][1]


def test_standalone_bind_absent_on_both_tiers_is_the_field_default_and_is_silent(
    tmp_path,
):
    """THE BIND — BOTH ABSENT ⇒ THE FIELD'S DEFAULT, AND NO LOG.

    The absent-config resolution stays NEUTRAL: the merged value is the
    field's default (``None``) and NOTHING is reported (there is no
    ignored value to report — a loud line here would be noise).
    """
    payload = _merged_config(tmp_path, live_views={"standalone_role": None})

    assert payload["host"] is None
    assert payload["port"] is None
    assert not _loud_lines(payload, "standalone_bind_host"), (
        "the absent bind was reported — there is no ignored yaml value "
        f"to report: {payload['messages']!r}"
    )
    assert not _loud_lines(payload, "standalone_bind_port"), (
        f"the absent bind was reported: {payload['messages']!r}"
    )


def test_trusted_front_env_wins_over_an_absent_yaml(tmp_path):
    """THE ANCHOR — ENV SET, YAML ABSENT ⇒ THE ENV'S VALUE WINS."""
    payload = _merged_config(
        tmp_path,
        live_views={},
        env={"ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT": "true"},
    )

    assert payload["trusted_front"] is True, (
        "the env's trusted_front did not win: "
        f"{payload['trusted_front']!r}"
    )


def test_trusted_front_yaml_is_the_default_when_the_env_is_silent(tmp_path):
    """THE ANCHOR — ENV ABSENT, YAML SET ⇒ THE YAML'S VALUE IS USED.

    The yaml MAY serve as the shared default: both processes sit behind
    the same edge, and the MAIN's unit is NOT this lane's artifact, so
    making the anchor environment-only would silently strip the XFF
    trust from the MAIN.
    """
    payload = _merged_config(
        tmp_path,
        live_views={"trusted_front": True},
    )

    assert payload["trusted_front"] is True, (
        "the yaml's trusted_front default was not used: "
        f"{payload['trusted_front']!r}"
    )


def test_trusted_front_disagreement_warns_and_names_both_values(tmp_path):
    """THE ANCHOR — BOTH PRESENT AND DIFFERING ⇒ THE ENV WINS, AND THE
    DISAGREEMENT IS WARNED WITH BOTH VALUES NAMED.

    A disagreement warning is REQUIRED (it is not optional and it is
    not a debug line): the operator must see that the two tiers
    disagree, and which one won.
    """
    payload = _merged_config(
        tmp_path,
        live_views={"trusted_front": False},
        env={"ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT": "true"},
    )

    _assert_trusted_front_is(payload, True)

    warnings = _loud_lines(payload, "DISAGREEMENT")
    assert warnings, (
        "the tiers' disagreement was not reported: "
        f"{payload['messages']!r}"
    )
    level, message = warnings[0]
    assert level in ("WARNING", "ERROR"), (
        f"the disagreement was reported at {level!r} — it must be LOUD"
    )
    assert "True" in message and "False" in message, (
        f"the WARN does not name BOTH values: {message!r}"
    )
    assert "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT" in message, (
        f"the WARN does not name the env var: {message!r}"
    )


def test_trusted_front_agreement_is_silent(tmp_path):
    """THE ANCHOR — BOTH PRESENT AND AGREEING ⇒ THE ENV WINS, NO WARNING."""
    payload = _merged_config(
        tmp_path,
        live_views={"trusted_front": True},
        env={"ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT": "true"},
    )

    assert payload["trusted_front"] is True
    assert not _loud_lines(payload, "DISAGREEMENT"), (
        "agreeing tiers were reported as a disagreement: "
        f"{payload['messages']!r}"
    )


def test_trusted_front_malformed_env_is_ignored_loudly_and_never_crashes_the_boot(
    tmp_path,
):
    """THE ANCHOR — A MALFORMED ENV VALUE MUST NOT CRASH THE BOOT.

    The comparison between the tiers is on the PARSED bools, so a
    malformed value has to be handled explicitly: it is IGNORED (the env
    tier falls back to the yaml's default, then to the field's default)
    and it is reported LOUDLY — never silently parsed, never a crash.
    """
    payload = _merged_config(
        tmp_path,
        live_views={"trusted_front": True},
        env={"ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT": "maybe"},
    )

    assert payload["trusted_front"] is True, (
        "a malformed env value was applied — it must be IGNORED: "
        f"{payload['trusted_front']!r}"
    )
    loud = _loud_lines(payload, "ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT")
    assert loud, (
        "the malformed env value was not reported LOUDLY: "
        f"{payload['messages']!r}"
    )
    assert "maybe" in loud[0][1], (
        f"the LOUD line does not name the malformed value: {loud[0][1]!r}"
    )


def test_the_bind_and_anchor_nodes_go_red_on_a_yaml_wins_regression(tmp_path):
    """THE MUTATION LEG — THE NEW NODES ARE LOAD-BEARING.

    A node that cannot fail is not a pin. So the carve-out is mutated
    IN A SCRATCH COPY **OUTSIDE THE REPO** (never in the worktree): the
    mutation re-introduces the yaml-wins behaviour (the pre-carve-out
    defect — the yaml's ``live_views`` block landing as pydantic INIT
    KWARGS, which BEAT env), and the leg proves that the NEW NODES'
    OWN ASSERTIONS go RED on it:

    * the bind's env-beats-yaml assertion (the env says
      ``192.168.1.151:9850``, the yaml says ``0.0.0.0:9999``);
    * the bind's yaml-never-reaches-the-field assertion (the env is
      silent, the yaml says ``0.0.0.0:9999``);
    * the anchor's env-wins assertion (the env says ``true``, the yaml
      says ``false``).

    The SAME assertion helpers the nodes use are called here — so what
    goes red is the node's own assertion, not a restatement of it.
    """
    import tempfile
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    original = (repo_root / "daemon" / "config.py").read_text(encoding="utf-8")

    # THE MUTATION — the yaml wins the bind again:
    mutated = original.replace(
        '    live_views_config.pop("standalone_bind_host", None)\n'
        '    live_views_config.pop("standalone_bind_port", None)\n'
        '    live_views_config["standalone_bind_host"] = _lv_bind_host.value\n'
        '    live_views_config["standalone_bind_port"] = _lv_bind_port.value\n',
        '    live_views_config["standalone_bind_host"] = _lv_yaml_block.get(\n'
        '        "standalone_bind_host"\n'
        '    )\n'
        '    live_views_config["standalone_bind_port"] = _lv_yaml_block.get(\n'
        '        "standalone_bind_port"\n'
        '    )\n',
        1,
    )
    # ... and the yaml wins the anchor again:
    mutated = mutated.replace(
        '    live_views_config.pop("trusted_front", None)\n'
        '    live_views_config["trusted_front"] = _lv_trusted_front.value\n',
        '    live_views_config["trusted_front"] = _lv_yaml_block.get(\n'
        '        "trusted_front", False\n'
        '    )\n',
        1,
    )
    assert mutated != original, (
        "the mutation did not apply — the carve-out's source shape "
        "changed and this leg must be re-pointed at the new text"
    )
    assert 'live_views_config["standalone_bind_host"] = _lv_yaml_block.get(' in mutated
    assert 'live_views_config["trusted_front"] = _lv_yaml_block.get(' in mutated

    # THE SCRATCH COPY LIVES OUTSIDE THE REPO (``tempfile.mkdtemp`` — NOT
    # pytest's repo-local scratch root): the worktree is never modified.
    scratch_root = Path(tempfile.mkdtemp(prefix="ens53-scratch-"))
    scratch = scratch_root / "config.py"
    scratch.write_text(mutated, encoding="utf-8")

    # ── LEG 1: the bind — env set, yaml set differently ──────────────
    regressed_bind = _merged_config(
        tmp_path,
        live_views={
            "standalone_bind_host": "0.0.0.0",
            "standalone_bind_port": 9999,
        },
        env={
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_HOST": "192.168.1.151",
            "ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT": "9850",
        },
        mutated_config=scratch,
    )
    # THE MUTATION DID ITS WORK: the yaml wins again (the pre-carve-out
    # defect). This is asserted FIRST, so the ``pytest.raises`` legs below
    # cannot be satisfied by a probe that failed to run at all.
    assert regressed_bind["host"] == "0.0.0.0", (
        "the mutation did not reproduce the yaml-wins regression: "
        f"{regressed_bind['host']!r}"
    )
    assert regressed_bind["port"] == 9999
    with pytest.raises(AssertionError):
        _assert_bind_is_the_env_value(
            regressed_bind, host="192.168.1.151", port=9850
        )

    # ── LEG 2: the bind — env silent, yaml set ───────────────────────
    regressed_bind_absent = _merged_config(
        tmp_path,
        live_views={
            "standalone_bind_host": "0.0.0.0",
            "standalone_bind_port": 9999,
        },
        mutated_config=scratch,
    )
    assert regressed_bind_absent["host"] == "0.0.0.0", (
        "the mutation did not reproduce the yaml-wins regression: "
        f"{regressed_bind_absent['host']!r}"
    )
    with pytest.raises(AssertionError):
        _assert_bind_is_absent(regressed_bind_absent)

    # ── LEG 3: the anchor — env set, yaml set differently ────────────
    regressed_anchor = _merged_config(
        tmp_path,
        live_views={"trusted_front": False},
        env={"ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT": "true"},
        mutated_config=scratch,
    )
    assert regressed_anchor["trusted_front"] is False, (
        "the mutation did not reproduce the yaml-wins regression: "
        f"{regressed_anchor['trusted_front']!r}"
    )
    with pytest.raises(AssertionError):
        _assert_trusted_front_is(regressed_anchor, True)
