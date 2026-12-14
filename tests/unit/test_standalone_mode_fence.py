"""THE STANDALONE MODE — the FENCE: the resolver's directions, the refusal
router's own envelope, and the tripwire's unit-level legs (ENSEMBLE-53,
phase A, step A16).

THE SPEC IS THE PLAN, NOT THIS FILE:
  ``.agents/shared/planning/live-views-standalone-public-surface/phase-a-standalone-role.md``
    §3.1    the role marker (the three directions)
    §8.4    the mint-base tripwire (the unit-level legs)
    §12 A3  THE REFUSAL ROUTER — the ratified fence shape
    §13.1   this file's place in the test plan
  ``.../plan.md``              A2 (the fence shape: 410 + the three keys +
                               ``no-store`` + a WARN log, EVERY method)
  ``.../phase-b-main-fence.md`` B2 (the mount ORDER is the mechanism),
                               B7 (the mount-level assertions — PHASE B
                               ADDS THEM TO THIS FILE; they are NOT here)

WHAT THIS FILE DOES NOT DO: it does not assert the MAIN's route table.
Phase B owns the mount site (``daemon/api.py``) and adds the mount-level
assertions to THIS file later. Nothing here imports ``daemon.api`` — the
main's route table is the fenced main's business, and the refusal router
is exercised in a BARE ``FastAPI()`` harness (the plan's A3 wording:
"in a bare ``FastAPI()`` harness").

THE ORDER RULE (§13.4) IS HONOURED: the route assertions are RELATIVE
(``max(interactive) < min(catch-all)``-shaped), never ABSOLUTE indexes —
the fence's two declared path shapes may be installed in either order and
the runtime ``/vscode`` insert moves rows around.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.routing import Route

from daemon.routers.live_views_fenced import (
    FENCE_HEADERS,
    FENCE_LOG_MAX_CHARS,
    FENCE_REASON_BODY,
    FENCE_ROUTER_PATHS,
    LiveViewsFenceEndpoint,
    _sanitize_for_log,
    build_fence_routes,
    install_fence,
)
from daemon.services.standalone_mode import (
    DISPATCH_MAIN,
    DISPATCH_PUBLIC_SURFACE,
    DISPATCH_REFUSE,
    FENCE_REASON_TOKEN,
    ROLE_MAIN_FENCED,
    ROLE_PUBLIC_SURFACE,
    STANDALONE_ROLE_ENV_VAR,
    evaluate_mint_base,
    resolve_role_dispatch,
    resolve_standalone_mode,
)

#: THE REFUSAL ENVELOPE — EXACTLY these three keys, in this order
#: (plan.md A2, phase-a §12 A3).
EXPECTED_REFUSAL_BODY = {
    "error": "live_views_public_surface_fenced",
    "reason_token": "LIVE_VIEWS_PUBLIC_SURFACE_FENCED",
    "serving": False,
}

#: EVERY method the refusal must answer (A3: the refusal is
#: METHOD-AGNOSTIC — a method-scoped route returns Starlette's
#: ``Match.PARTIAL`` and the Router KEEPS SCANNING, so a GET-only refusal
#: would let ``POST /views/public/{root}/{rel}`` fall through to the
#: public POST lane).
ALL_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")

#: THE TWO DECLARED PATH SHAPES — the bare one and the subtree (the
#: subtree pattern does NOT match the bare path).
BARE_PATH = "/views/public"
SUBTREE_PATH = "/views/public/board/index.html"
SUBTREE_TRAILING_SLASH = "/views/public/"


@pytest.fixture
def fence_client():
    """A BARE app with the fence installed — no main, no route table."""
    app = FastAPI()
    install_fence(app)
    return TestClient(app, base_url="https://testserver")


# ─────────────────────────────────────────────────────────────────────
# the resolver's three directions
# ─────────────────────────────────────────────────────────────────────


def test_fence_resolver_is_neutral_when_the_role_is_absent():
    """DIRECTION 1 — NEUTRAL (§3.1, AC9).

    Role absent ⇒ today's behaviour everywhere: no fence, no mount
    change, and the mode says so.
    """
    mode = resolve_standalone_mode(env={}, yaml_role=None)

    assert mode.role is None
    assert mode.fenced is False
    assert mode.public_surface is False
    assert mode.is_neutral is True
    assert mode.source == "none", (
        "the ROLE's label must read 'none' for a NEUTRAL resolution — it "
        f"has exactly two values (env|none) (got {mode.source!r})"
    )


def test_fence_resolver_reports_the_main_fenced_direction():
    """DIRECTION 2 — MAIN-FENCED (§3.1, plan.md A2).

    The main refuses the public surface and KEEPS its private lane.
    """
    mode = resolve_standalone_mode(
        env={"ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": ROLE_MAIN_FENCED}
    )

    assert mode.role == ROLE_MAIN_FENCED
    assert mode.fenced is True
    assert mode.public_surface is False
    assert mode.is_neutral is False
    assert mode.source == "env"
    assert mode.raw_role == ROLE_MAIN_FENCED


def test_fence_resolver_reports_the_public_surface_direction():
    """DIRECTION 3 — PUBLIC-SURFACE (§3.1).

    The standalone IS the public surface — it has nothing to refuse.
    """
    mode = resolve_standalone_mode(
        env={"ENSEMBLE_LIVE_VIEWS_STANDALONE_ROLE": ROLE_PUBLIC_SURFACE}
    )

    assert mode.role == ROLE_PUBLIC_SURFACE
    assert mode.fenced is True, (
        "the public-surface role is ALSO fenced by construction — the "
        "fail-closed degradation (the main refuses its own public surface)"
    )
    assert mode.public_surface is True
    assert mode.is_neutral is False
    assert mode.source == "env"


# ─────────────────────────────────────────────────────────────────────
# the role DISPATCH (N4) — the boot path, not the resolver
# ─────────────────────────────────────────────────────────────────────


class _Zero:
    """A benign default: 0 as an int, False as a bool, empty as a list."""

    def __int__(self) -> int:
        return 0

    def __bool__(self) -> bool:
        return False

    def __index__(self) -> int:
        return 0

    def __iter__(self):
        return iter(())

    def __len__(self) -> int:
        return 0


class _Permissive:
    """A config double whose UNKNOWN attributes are a benign zero.

    The main's boot wiring reads a long list of config attributes; this
    double must not break every time one is added.
    """

    def __init__(self, **kwargs) -> None:
        self.__dict__.update(kwargs)

    def __getattr__(self, name):
        return _Zero()


_UNSET = object()

def _dispatch_config(yaml_role: str | None = ROLE_MAIN_FENCED, yaml_raw=_UNSET):
    """The config double the boot dispatch reads — no DB, no network.

    ``yaml_raw`` (round-4) is the YAML tier's RAW role surfaced on a
    dedicated field. Pass ``yaml_raw=None`` explicitly to model a yaml that
    carries NO role (the false-fire regression case).
    """
    if yaml_raw is _UNSET:
        yaml_raw = yaml_role
    return _Permissive(
        daemon=_Permissive(
            host="127.0.0.1",
            port=0,
            graceful_shutdown_timeout_seconds=10,
            bind_retry_max_wait_seconds=1,
        ),
        live_views=_Permissive(
            standalone_role=yaml_role,
            standalone_role_yaml=yaml_raw,
            standalone_bind_host="127.0.0.1",
            standalone_bind_port=9850,
            trusted_front=False,
        ),
        llm=_Permissive(
            reasoning_echo_disabled_models=[],
            streaming=False,
            request_gzip=False,
            request_timeout=610,
        ),
        limits=_Permissive(
            empty_degenerate_reinvoke_cap=0,
            attestation_run_deny_cap=0,
        ),
    )


def _fake_graph_module():
    """The ``daemon.graph`` double — the boot wiring only touches class
    attributes and one helper, so the heavy module is never imported."""
    import types

    class _ThinkingChatOpenAI:
        reasoning_echo_disabled_models: list = []
        default_streaming: bool = False
        default_request_gzip: bool = False
        default_request_timeout: int = 610

    module = types.ModuleType("daemon.graph")
    module.ThinkingChatOpenAI = _ThinkingChatOpenAI
    module.EMPTY_DEGENERATE_REINVINO_CAP = 0
    module.ATTESTATION_RUN_DENY_CAP = 0
    module.install_turn_step_budget_knobs = lambda limits, log=None: (0, "report")
    return module


def _arm_the_boot_dispatch(monkeypatch, yaml_role: str | None):
    """Arm the boot dispatch with every side effect RECORDED, not done.

    No daemon boot, no socket, no DB, no network: the only things that
    actually run are the dispatch itself and the resolver.
    """
    import daemon.__main__ as daemon_main
    from daemon.services import boot_subprocess_sweep
    from daemon.services import release_pointer_check

    calls: dict[str, list] = {
        "served": [],
        "sweeps": [],
        "release_checks": [],
        "warms": [],
        "served_main": [],
    }

    monkeypatch.setattr(daemon_main, "_boot_auth_config_preflight", lambda: None)
    monkeypatch.setattr(
        daemon_main, "load_config", lambda: _dispatch_config(yaml_role)
    )
    monkeypatch.setattr(
        daemon_main,
        "_serve_public_surface",
        lambda config, mode, run_preflight=True: calls["served"].append(mode),
    )
    monkeypatch.setattr(
        daemon_main, "_start_schema_registry_warm", lambda: calls["warms"].append(True)
    )
    monkeypatch.setattr(
        daemon_main,
        "_serve_with_bind_retry",
        lambda *args, **kwargs: calls["served_main"].append(True),
    )
    monkeypatch.setattr(daemon_main, "warn_deprecated_reasoning_echo_env", lambda: None)
    monkeypatch.setattr(
        daemon_main, "warn_deprecated_allowed_models_env", lambda: None
    )
    monkeypatch.setattr(
        daemon_main, "warn_default_allowed_models_applied", lambda: None
    )
    monkeypatch.setattr(
        boot_subprocess_sweep,
        "sweep_stale_subprocesses",
        lambda *args, **kwargs: calls["sweeps"].append(True),
    )
    monkeypatch.setattr(
        release_pointer_check,
        "run_boot_check",
        lambda *args, **kwargs: calls["release_checks"].append(True),
    )
    monkeypatch.setitem(sys.modules, "daemon.graph", _fake_graph_module())
    # The sweep's own guard is pinned EXPLICITLY (never `env -u` — that
    # strips the ambient guard and the sweep would kill LIVE processes).
    monkeypatch.setenv("ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES", "0")
    return calls


def test_role_dispatch_serves_the_public_surface_and_skips_the_main_only_steps(
    monkeypatch, caplog
):
    """N4 — THE ROLE DISPATCH (``daemon/__main__.py``).

    **THE DISPATCH'S BEHAVIOUR, NOT THE RESOLVER'S RETURN.** With the
    ENV tier saying ``public-surface``, the boot must choose the
    STANDALONE app factory and must SKIP every main-only boot step (the
    boot stale-subprocess sweep, the release-pointer check, the
    schema-registry warm). A resolver-only node could not see any of
    that — which is why B1 was invisible to the suite.

    AND THE OTHER DIRECTION — THE B1 FINDING AT THE DISPATCH LEVEL: a
    yaml-only ``public-surface`` (the SHARED install yaml) must NOT
    choose the standalone. The yaml block is applied as pydantic INIT
    KWARGS, and init kwargs BEAT env, so honouring the yaml tier here
    would let ONE yaml line convert the MAIN into the public surface —
    and the operator's env var could not pull it back.
    """
    import daemon.__main__ as daemon_main

    calls = _arm_the_boot_dispatch(monkeypatch, ROLE_MAIN_FENCED)

    # ── LEG 1: the ENV tier says public-surface ──────────────────────
    monkeypatch.setenv(STANDALONE_ROLE_ENV_VAR, ROLE_PUBLIC_SURFACE)
    with caplog.at_level(logging.INFO):
        daemon_main.main(run_preflight=False)

    assert len(calls["served"]) == 1, (
        f"the standalone app factory was not chosen: {calls!r}"
    )
    mode = calls["served"][0]
    assert mode.role == ROLE_PUBLIC_SURFACE
    assert mode.source == "env", (
        "the boot log misreports the role's tier — an env-set role must "
        f"say 'env' (got {mode.source!r})"
    )
    # The main-only boot steps are SKIPPED for the public role.
    assert calls["sweeps"] == [], (
        "the boot stale-subprocess sweep ran on the public role's path"
    )
    assert calls["release_checks"] == [], (
        "the release-pointer boot check ran on the public role's path"
    )
    assert calls["warms"] == [], (
        "the schema-registry warm ran on the public role's path"
    )
    assert calls["served_main"] == [], (
        "the MAIN's serving path ran on the public role's path"
    )

    # ── LEG 2: the YAML tier alone says public-surface ───────────────
    for key in calls:
        calls[key].clear()
    monkeypatch.delenv(STANDALONE_ROLE_ENV_VAR, raising=False)
    with caplog.at_level(logging.INFO):
        daemon_main.main(run_preflight=False)

    assert calls["served"] == [], (
        "a yaml-only role chose the standalone app factory — the yaml "
        "tier must NOT select the role (the install yaml is SHARED by "
        "the main and the standalone)"
    )
    assert calls["served_main"], (
        "the yaml-only case did not take the MAIN's path — the main must "
        "boot as the main"
    )
    # The ignored yaml tier is reported LOUDLY (never silently).
    assert any(
        "it is IGNORED" in record.getMessage() for record in caplog.records
    ), (
        "the ignored yaml tier was not reported LOUDLY: "
        f"{[record.getMessage() for record in caplog.records]}"
    )


def test_role_dispatch_refuses_a_role_marker_the_resolver_and_the_exact_test_disagree(
    monkeypatch,
):
    """F-7 — THE DISPATCH REFUSES INSTEAD OF FALLING THROUGH.

    THE REFUSAL, NOT A FALL-THROUGH: when the env tier's EXACT test and
    the resolver disagree, the process must NOT fall through to the
    main's boot under the public unit (the main's lifespan holds the
    RAM-guard boot sweep, and a hand-started standalone inherits the
    main's cgroup and becomes reapable).

    THE NEAR-MISSES ARE REACHABLE: the exact test is case-sensitive and
    does not trim, so a padded or case-folded value is "public" to the
    (tolerant) resolver and "not public" to the exact test — exactly the
    divergence the wrapper's guard would have refused at launch.
    """
    import daemon.__main__ as daemon_main

    for value in (" public-surface ", "PUBLIC-SURFACE"):
        calls = _arm_the_boot_dispatch(monkeypatch, None)
        monkeypatch.setenv(STANDALONE_ROLE_ENV_VAR, value)

        with pytest.raises(SystemExit) as excinfo:
            daemon_main.main(run_preflight=False)

        assert excinfo.value.code == 78, (
            f"the role dispatch refused with {excinfo.value.code!r}, the "
            "house refusal code is 78 (the wrapper's role guard uses it too)"
        )
        assert calls["served"] == [], (
            "the refusal still served the public surface"
        )
        assert calls["served_main"] == [], (
            "the refusal FELL THROUGH to the main's boot"
        )
        assert calls["sweeps"] == [], (
            "the boot stale-subprocess sweep ran before the refusal — the "
            "sweep's gate is the CONSERVATIVE side (either reading says "
            "public ⇒ the sweep is skipped), because a hand-started "
            "standalone inherits the main's cgroup and becomes reapable"
        )


def test_role_dispatch_decision_table_is_env_only():
    """THE DISPATCH'S DECISION TABLE — THE ENV TIER IS THE ONLY TIER.

    PURE (no boot): the decision the boot path makes, leg by leg.
    """
    public = resolve_role_dispatch(ROLE_PUBLIC_SURFACE, None)
    assert public.decision == DISPATCH_PUBLIC_SURFACE
    assert public.exact_public is True
    assert public.mode.role == ROLE_PUBLIC_SURFACE
    assert public.mode.source == "env"

    # The env tier wins over a CONFLICTING yaml value.
    conflict = resolve_role_dispatch(ROLE_PUBLIC_SURFACE, ROLE_MAIN_FENCED)
    assert conflict.decision == DISPATCH_PUBLIC_SURFACE
    assert conflict.mode.role == ROLE_PUBLIC_SURFACE
    assert conflict.mode.source == "env"

    # The yaml tier alone ⇒ the MAIN (safe), never the public surface.
    # AND THE LABEL READS "none" — NEVER "yaml": the yaml cannot select
    # the role, so a label reading "yaml" beside the role would invite
    # the reading that the yaml CHOSE it. The RAW VALUE's provenance
    # (which tier the refused value came from) rides ``raw_source`` —
    # that is what the LOUD line reads.
    yaml_only = resolve_role_dispatch(None, ROLE_PUBLIC_SURFACE)
    assert yaml_only.decision == DISPATCH_MAIN
    assert yaml_only.mode.role is None
    assert yaml_only.mode.source == "none", (
        "the ROLE's label reported the yaml's tier — it has exactly two "
        f"values (env|none), never 'yaml' (got {yaml_only.mode.source!r})"
    )
    assert yaml_only.mode.raw_source == "yaml", (
        "the RAW VALUE's provenance was lost — the LOUD line reads it "
        f"from here (got {yaml_only.mode.raw_source!r})"
    )

    # Nothing at all ⇒ the MAIN.
    absent = resolve_role_dispatch(None, None)
    assert absent.decision == DISPATCH_MAIN
    assert absent.mode.source == "none"

    # The main-fenced role ⇒ the MAIN (the main refuses its own public
    # surface) — and the yaml tier cannot upgrade it.
    fenced = resolve_role_dispatch(ROLE_MAIN_FENCED, ROLE_PUBLIC_SURFACE)
    assert fenced.decision == DISPATCH_MAIN
    assert fenced.mode.role == ROLE_MAIN_FENCED

    # A near-miss ⇒ the REFUSAL.
    for value in (" public-surface ", "PUBLIC-SURFACE", "Public-Surface"):
        assert resolve_role_dispatch(value, None).decision == DISPATCH_REFUSE

    # F2 selection-neutrality: EVERY cell yields source in {env, none}.
    # The resolver's selection (role/source/raw_role/raw_source) is
    # UNCHANGED; only the read-only ``ignored_yaml_role`` surfacing was
    # added. Re-assert the matrix explicitly.
    _matrix = [
        (ROLE_PUBLIC_SURFACE, None),
        (ROLE_PUBLIC_SURFACE, ROLE_MAIN_FENCED),
        (None, ROLE_PUBLIC_SURFACE),
        (None, None),
        (ROLE_MAIN_FENCED, ROLE_PUBLIC_SURFACE),
    ]
    for env_v, yaml_v in _matrix:
        rd = resolve_role_dispatch(env_v, yaml_v)
        assert rd.mode.source in ("env", "none"), (
            f"source not in {{env,none}}: env={env_v!r} yaml={yaml_v!r} "
            f"-> {rd.mode.source!r}"
        )
        # ignored_yaml_role surfaces the yaml presence independently
        expected_yaml = yaml_v.strip() if isinstance(yaml_v, str) and yaml_v.strip() else (yaml_v if yaml_v is not None else None)
        # _clean strips; None stays None
        if yaml_v is None:
            expected_yaml = None
        else:
            t = str(yaml_v).strip()
            expected_yaml = t if t else None
        assert rd.mode.ignored_yaml_role == expected_yaml, (
            f"ignored_yaml_role mismatch: env={env_v!r} yaml={yaml_v!r} "
            f"got {rd.mode.ignored_yaml_role!r} expected {expected_yaml!r}"
        )


def test_the_loud_line_still_names_the_ignored_yaml_role(monkeypatch, caplog):
    """THE LOUD LINE IS THE ONLY CHANNEL THAT REPORTS THE REFUSAL.

    The ROLE's label stopped saying ``yaml`` (it reads ``env`` or
    ``none``), so the LOUD line is now the ONLY place where the refusal
    of a yaml-sourced role is reported. If the label stops saying
    ``yaml`` AND the LOUD line stops naming the yaml's value, the
    refusal becomes INVISIBLE — the opposite of the ruling.

    So the LOUD line must still fire, still name the yaml's value, and
    still say it was IGNORED. THE BOOT PATH IS THE SEAM (the line lives
    in ``daemon/__main__.py``); the dispatch is armed with every side
    effect RECORDED, not done.
    """
    import daemon.__main__ as daemon_main

    _arm_the_boot_dispatch(monkeypatch, ROLE_PUBLIC_SURFACE)
    monkeypatch.delenv(STANDALONE_ROLE_ENV_VAR, raising=False)

    with caplog.at_level(logging.INFO):
        daemon_main.main(run_preflight=False)

    loud = [
        record.getMessage()
        for record in caplog.records
        if "IGNORED" in record.getMessage()
    ]
    assert loud, (
        "the refused yaml role was not reported LOUDLY — the label no "
        "longer names it, so the LOUD line is the ONLY channel left: "
        f"{[record.getMessage() for record in caplog.records]!r}"
    )
    message = loud[0]
    assert ROLE_PUBLIC_SURFACE in message, (
        f"the LOUD line does not name the ignored yaml value: {message!r}"
    )
    assert STANDALONE_ROLE_ENV_VAR in message, (
        f"the LOUD line does not name the env var: {message!r}"
    )
    assert "NEUTRAL" in message, (
        f"the LOUD line does not state the resolution: {message!r}"
    )

    # F2: env-PRESENT case — the yaml is still ignored and reported LOUDLY,
    # even though the ENV tier also supplied a role. The message names the
    # ignored yaml value and does NOT claim the role resolves to NEUTRAL
    # (it resolves to the ENV's value).
    caplog.clear()
    monkeypatch.setenv(STANDALONE_ROLE_ENV_VAR, ROLE_PUBLIC_SURFACE)
    # re-arm the dispatch double (load_config already patched; env now set)
    with caplog.at_level(logging.INFO):
        daemon_main.main(run_preflight=False)
    loud2 = [
        record.getMessage()
        for record in caplog.records
        if "IGNORED" in record.getMessage()
    ]
    assert loud2, (
        "the refused yaml role was not reported LOUDLY when the env role "
        "was also present: "
        f"{[record.getMessage() for record in caplog.records]!r}"
    )
    message2 = loud2[0]
    assert ROLE_PUBLIC_SURFACE in message2, (
        f"the LOUD line does not name the ignored yaml value: {message2!r}"
    )
    assert STANDALONE_ROLE_ENV_VAR in message2, (
        f"the LOUD line does not name the env var: {message2!r}"
    )
    assert "NEUTRAL" not in message2, (
        f"the LOUD line wrongly claims NEUTRAL in the env-present case: "
        f"{message2!r}"
    )

    # F2 round-4: config-shaped FALSE-FIRE case. The env is present and the
    # yaml carries NOTHING, but the resolved ``standalone_role`` field holds
    # the env's own value (yaml-or-env). The ignored-yaml report must NOT
    # fire. (On the pre-round-4 code, which fed ``standalone_role`` to the
    # resolver as the yaml tier, this case false-fired and named the env's
    # value as an "ignored yaml value".)
    caplog.clear()
    monkeypatch.setenv(STANDALONE_ROLE_ENV_VAR, ROLE_PUBLIC_SURFACE)
    # yaml absent: standalone_role carries the env value (yaml-or-env), raw
    # field is None.
    monkeypatch.setattr(
        daemon_main, "load_config",
        lambda: _dispatch_config(ROLE_PUBLIC_SURFACE, yaml_raw=None),
    )
    with caplog.at_level(logging.INFO):
        daemon_main.main(run_preflight=False)
    false_fire = [
        record.getMessage()
        for record in caplog.records
        if "IGNORED" in record.getMessage()
    ]
    assert not false_fire, (
        "FALSE FIRE: the ignored-yaml report fired although the yaml carries "
        f"nothing: {false_fire!r}"
    )


# ─────────────────────────────────────────────────────────────────────
# the refusal router
# ─────────────────────────────────────────────────────────────────────


def test_fence_refusal_envelope_is_exactly_the_three_keys(fence_client):
    """THE 410 ENVELOPE (plan.md A2, AC8).

    EXACTLY three keys — the error, the reason token and ``serving:
    false`` — and nothing else. The body is byte-stable.
    """
    response = fence_client.get(BARE_PATH)

    assert response.status_code == 410, (
        f"the refusal answered {response.status_code}, the contract is 410"
    )
    body = json.loads(response.content)
    assert body == EXPECTED_REFUSAL_BODY
    assert set(body) == set(EXPECTED_REFUSAL_BODY), (
        f"the refusal envelope carries extra keys: {sorted(body)}"
    )
    assert body["reason_token"] == FENCE_REASON_TOKEN
    assert response.content == FENCE_REASON_BODY


def test_fence_refusal_carries_its_own_headers_and_no_store(fence_client):
    """THE REFUSAL'S OWN HEADERS (plan.md C-b, AC8).

    ``Cache-Control: no-store`` — a cached 410 would outlive the fence —
    plus its own content type and the nosniff header.
    """
    response = fence_client.get(BARE_PATH)

    assert response.status_code == 410
    assert response.headers.get("cache-control") == "no-store"
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("content-type") == "application/json"
    assert FENCE_HEADERS["cache-control"] == "no-store"


def test_fence_refusal_carries_no_page_shaped_csp(fence_client):
    """NO PAGE-SHAPED CSP ON THE 410 (plan.md C-b).

    The page-shaped CSP (``sandbox allow-scripts`` etc.) belongs to the
    HTML pages; a JSON refusal envelope carries none.
    """
    response = fence_client.get(BARE_PATH)

    assert response.status_code == 410
    assert "content-security-policy" not in response.headers, (
        "the refusal carries a Content-Security-Policy — the 410 is not "
        "the page"
    )
    csp = response.headers.get("content-security-policy", "")
    assert "sandbox" not in csp
    assert "allow-scripts" not in csp


def test_fence_refusal_logs_one_warn_line_with_the_token(fence_client, caplog):
    """ONE WARN LINE PER REFUSED REQUEST, CARRYING THE TOKEN (AC8).

    The refusal is LOUD in the log even though the body is a quiet,
    stable envelope.
    """
    with caplog.at_level(logging.WARNING):
        fence_client.get(BARE_PATH)

    warnings = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and "LIVE_VIEWS_PUBLIC_SURFACE_FENCED" in record.getMessage()
    ]
    assert len(warnings) == 1, (
        f"expected exactly ONE WARN line carrying the token, got "
        f"{[record.getMessage() for record in caplog.records]}"
    )
    message = warnings[0].getMessage()
    assert "live_views_public_surface_fenced" in message
    assert BARE_PATH in message
    assert "GET" in message

    # A second refusal logs a second line — one per refused request.
    with caplog.at_level(logging.WARNING):
        fence_client.post(SUBTREE_PATH)
    again = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
        and "LIVE_VIEWS_PUBLIC_SURFACE_FENCED" in record.getMessage()
    ]
    assert len(again) == 2, "the refusal did not log one line per request"


def test_fence_refusal_covers_every_method_on_the_bare_path(fence_client):
    """EVERY METHOD ON THE BARE PATH (A3).

    The bare ``/views/public`` needs its OWN declared shape — the subtree
    pattern does not match it. Every method must answer 410, never 405.
    """
    for method in ALL_METHODS:
        response = fence_client.request(method, BARE_PATH)
        assert response.status_code == 410, (
            f"{method} {BARE_PATH} answered {response.status_code}, the "
            "refusal must be method-agnostic (410, never 405)"
        )


def test_fence_refusal_covers_every_method_on_the_subtree_path(fence_client):
    """EVERY METHOD ON THE SUBTREE PATH (A3).

    ``POST /views/public/{root}/{rel}`` is the request a GET-only refusal
    LOSES (the passcode-verify / write lane) — it must answer 410 too.
    """
    for method in ALL_METHODS:
        response = fence_client.request(method, SUBTREE_PATH)
        assert response.status_code == 410, (
            f"{method} {SUBTREE_PATH} answered {response.status_code}, the "
            "refusal must be method-agnostic (410, never 405)"
        )

    # The trailing-slash shape is inside the subtree.
    response = fence_client.get(SUBTREE_TRAILING_SLASH)
    assert response.status_code == 410, (
        f"the trailing-slash shape answered {response.status_code}"
    )


def test_fence_routes_are_class_endpoints_so_methods_stay_unfiltered():
    """THE ENDPOINT IS A CLASS — MEASURED, NOT ASSUMED (A3).

    Starlette's ``Route.__init__`` rewrites ``methods=None`` to
    ``["GET"]`` for a FUNCTION endpoint ⇒ a function endpoint would answer
    405 on POST. The ``methods=None`` ⇒ ``self.methods = None`` path is
    reachable only for a CLASS (ASGI) endpoint.
    """
    routes = build_fence_routes()

    assert len(routes) == 2
    for route in routes:
        assert isinstance(route, Route)
        assert route.methods is None, (
            f"{route.path} declares methods={route.methods!r} — a "
            "method-scoped route returns Match.PARTIAL and the Router "
            "keeps scanning, so the refusal would lose the other methods"
        )
        assert isinstance(route.endpoint, LiveViewsFenceEndpoint), (
            f"{route.path} does not use the CLASS endpoint — Starlette "
            "rewrites methods=None to ['GET'] for a function endpoint"
        )


def test_fence_declares_both_path_shapes():
    """THE TWO DECLARED PATH SHAPES (A3).

    The refusal DECLARES the namespace itself rather than relying on a
    loose prefix: the bare path AND the subtree (which also covers the
    trailing slash).
    """
    paths = [route.path for route in build_fence_routes()]

    assert set(paths) == set(FENCE_ROUTER_PATHS)
    assert set(paths) == {"/views/public", "/views/public/{path:path}"}
    assert "/views/public/{root_name}/{rel_path:path}" not in paths, (
        "the fence declares the private catch-all's shape — it must "
        "declare its OWN two shapes"
    )


def test_fence_install_places_the_routes_at_the_front_of_the_table():
    """THE MOUNT IS THE MECHANISM — THE REFUSAL GOES FIRST (A2, B2).

    The ORDER is relative (the two refusal rows sit BEFORE any other
    route), never an absolute index: the two shapes may be installed in
    either order and the main's runtime ``/vscode`` insert moves rows.
    """
    app = FastAPI()

    @app.get("/views/public/board/index.html")
    async def _later_route():  # pragma: no cover - never reached
        return {"ok": True}

    installed = install_fence(app)
    paths = [str(getattr(route, "path", "")) for route in app.router.routes]
    fence_paths = [
        str(getattr(route, "path", ""))
        for route in app.router.routes
        if getattr(route, "name", None) == "live_views_public_fenced"
    ]

    assert len(fence_paths) == 2
    assert len(installed) == 2
    assert max(paths.index(path) for path in fence_paths) < paths.index(
        "/views/public/board/index.html"
    ), "the refusal is not mounted BEFORE the public handlers"

    # Installing twice is idempotent — the rows are not doubled.
    install_fence(app)
    again = [
        route
        for route in app.router.routes
        if getattr(route, "name", None) == "live_views_public_fenced"
    ]
    assert len(again) == 2, "the fence installed twice — the rows doubled"


# ─────────────────────────────────────────────────────────────────────
# the tripwire's unit-level legs (the fence-adjacent posture)
# ─────────────────────────────────────────────────────────────────────


def test_fence_routes_are_public_tagged_so_an_anonymous_client_gets_the_410():
    """THE REFUSAL IS DELIBERATELY PUBLIC-TAGGED (A3).

    *"Deliberately public-tagged so an anonymous client gets the 410,
    never an auth redirect"* — the tag is what keeps the refusal out of
    the auth chain's default-deny path.

    AND THE TAG LANDED ON EXACTLY THE TWO FENCE ROUTES: a fence install
    must not widen the app's public tag set (a prefix call would tag
    every route whose template sits under ``/views/public``).

    **THE DECOY IS WHAT MAKES THIS NODE RED-CAPABLE FOR THE PREFIX FORM
    (F-5).** Without a decoy, a bare app carries ONLY the two fence
    routes, so a PREFIX call (``tag_routes_by_path(app,
    prefix="/views/public")``) would tag those same two routes and the
    node would stay GREEN with the widened tagging in place — the
    widening would only be caught indirectly. ⇒ the decoy route (a
    public-namespace route that is NOT a fence route) is installed
    BEFORE ``install_fence(app)`` and must NOT be tagged.
    """
    from daemon.auth.route_meta import AUTH_PUBLIC_ATTR

    app = FastAPI()

    @app.get("/views/public/board/index.html")
    async def _decoy():  # pragma: no cover - never reached
        return {"ok": True}

    install_fence(app)

    fence_routes = [
        route
        for route in app.router.routes
        if getattr(route, "name", None) == "live_views_public_fenced"
    ]
    assert len(fence_routes) == 2
    for route in fence_routes:
        assert getattr(route, AUTH_PUBLIC_ATTR, False) is True, (
            f"{route.path} is not public-tagged — an anonymous client would "
            "be redirected to auth instead of receiving the 410"
        )

    tagged = [
        route
        for route in app.router.routes
        if getattr(route, AUTH_PUBLIC_ATTR, False)
    ]
    assert len(tagged) == 2, (
        "the fence install widened the public tag set: "
        f"{[getattr(r, 'path', '?') for r in tagged]}"
    )

    # THE DECOY — the node's red-capable leg for the prefix form.
    decoys = [
        route
        for route in app.router.routes
        if getattr(route, "path", "") == "/views/public/board/index.html"
    ]
    assert len(decoys) == 1, "the decoy route is missing from the table"
    assert getattr(decoys[0], AUTH_PUBLIC_ATTR, False) is False, (
        "the fence install widened the public tag set to a NON-fence route "
        "— the exact-path tagging must touch ONLY the two fence routes"
    )


def test_fence_refusal_log_line_escapes_control_characters_and_caps_the_path(
    caplog,
):
    """F-10d — THE REFUSAL'S LOG LINE IS SAFE AND BOUNDED.

    THE DECODED PATH IS ATTACKER-CONTROLLED: Starlette decodes the
    percent-escapes before the ASGI scope carries them, so a request for
    ``/views/public/%0a%0dX-Injected:%20yes`` reaches the refusal with
    REAL control characters in ``scope["path"]``. A WARN line carrying
    them can forge journal entries (log injection) — and a refusal is
    UNAUTHENTICATED, so the line is also unbounded log volume.

    ⇒ CONTROL CHARACTERS ARE ESCAPED and the path is CAPPED. The
    request METHOD is attacker-controlled too, so it gets the same
    treatment.
    """
    endpoint = LiveViewsFenceEndpoint()
    sent: list[dict] = []

    async def _send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/views/public/\n\rX-Injected: yes/" + ("a" * 500),
    }

    with caplog.at_level(logging.WARNING):
        asyncio.run(endpoint(scope, _send, _send))

    warnings = [
        record
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ]
    assert len(warnings) == 1, (
        f"expected exactly ONE WARN line, got "
        f"{[record.getMessage() for record in caplog.records]}"
    )
    message = warnings[0].getMessage()

    # NO raw control character survives into the line.
    assert "\n" not in message, f"the log line carries a newline: {message!r}"
    assert "\r" not in message, f"the log line carries a carriage return: {message!r}"
    assert "\\x0a" in message and "\\x0d" in message, (
        f"the control characters are not escaped: {message!r}"
    )
    # The text itself survives (escaped), so the line is still useful.
    assert "X-Injected" in message, f"the path text was dropped: {message!r}"

    # The path is CAPPED — the line is bounded whatever the client sends.
    assert "...(truncated)" in message, (
        f"the refused path was not truncated: {message!r}"
    )
    assert len(message) < FENCE_LOG_MAX_CHARS + 200, (
        f"the log line is unbounded: {len(message)} chars"
    )

    # The method is bounded too (it is attacker-controlled as well).
    assert _sanitize_for_log("G" * 500, limit=32).endswith("...(truncated)")
    assert _sanitize_for_log("GET") == "GET"
    assert _sanitize_for_log(None) == "?"
    assert _sanitize_for_log("a\nb") == "a\\x0ab"


def test_tripwire_is_never_blocking_for_the_fenced_main():
    """THE TRIPWIRE WARNS AND NEVER BLOCKS (§8.4).

    The fenced main's boot must not be refused by the tripwire: it WARNS
    (a loud token in the log) and returns.
    """
    observation = evaluate_mint_base(
        configured_base="https://view.ensem.dev",
        effective_base="https://view.ensem.dev",
        effective_tier="yaml",
        runtime_fallback_base=None,
        auth_enabled=True,
    )

    assert observation.level == "warning"
    assert observation.token == "LIVE_VIEWS_MINT_BASE_MISMATCH"
    # It is a REPORT, not a verdict: there is no blocking flag on it.
    assert not hasattr(observation, "block")
    assert not hasattr(observation, "blocking")


def test_tripwire_never_raises_on_the_fence_path():
    """THE TRIPWIRE NEVER RAISES — ON ANY INPUT (§8.4).

    The fenced main's boot must survive a garbage tripwire input.
    """
    for arguments in (
        (None, None, None, None, None),
        ("", "", "", "", ""),
        (123, 456, 789, 111, 222),
        ([], [], [], [], []),
    ):
        observation = evaluate_mint_base(
            configured_base=arguments[0],
            effective_base=arguments[1],
            effective_tier=arguments[2],
            runtime_fallback_base=arguments[3],
            auth_enabled=arguments[4],
        )
        assert observation is not None
        assert isinstance(observation.message, str)
