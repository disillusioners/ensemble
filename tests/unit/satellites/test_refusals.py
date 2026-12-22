"""Unit tests for the pre-probe refusal predicates (D5/E12).

PURE module — no /proc, no HTTP, no processes. Each code is exercised on
its own, plus the three subtleties that matter:

* the metrics leg uses the RESOLVED ``derive_metrics_port`` value (the env
  escape hatch WINS over main+1) — never local "main+1" arithmetic;
* another deployment's port is refused while MY OWN row is excluded;
* an unstable kingdom-node main port (unset / 0 / ephemeral / unresolved
  template) refuses with ``main-port-ephemeral`` (boot-smoke hardening).

Ports here are fenced test values (never 9850/9851/9852).
"""

from __future__ import annotations

from daemon.satellites.refusals import DENY_LIST_PORTS, Refusal, check_preprobe_refusals

# Fenced test ports — deliberately NOT 9850/9851/9852.
MAIN_PORT = 18080
MY_PORT = 19861
OTHER_PORT = 19862


class _Row:
    """Duck-typed deployment row (the refusals module is decoupled)."""

    def __init__(self, name: str, bind_port) -> None:
        self.name = name
        self.bind_port = bind_port


class _Manifest:
    def __init__(self, deployments: dict) -> None:
        self.deployments = deployments


def _check(**overrides) -> Refusal:
    live = overrides.pop("deployment", _Row("live", MY_PORT))
    manifest = overrides.pop(
        "manifest",
        _Manifest({"live": live, "demo": _Row("demo", OTHER_PORT)}),
    )
    kwargs = dict(
        deployment=live,
        manifest=manifest,
        own_main_port=MAIN_PORT,
        metrics_env_value=None,
        main_port_raw=MAIN_PORT,
    )
    kwargs.update(overrides)
    return check_preprobe_refusals(**kwargs)


# ── the clean path ────────────────────────────────────────────────────────


def test_clean_port_is_not_refused():
    result = _check()
    assert isinstance(result, Refusal)
    assert result.refused is False
    assert result.code is None


def test_mapping_form_row_is_supported():
    deployment = {"name": "live", "bind_port": MY_PORT}
    manifest = {"deployments": {"live": deployment, "demo": {"name": "demo", "bind_port": OTHER_PORT}}}
    result = check_preprobe_refusals(
        deployment=deployment,
        manifest=manifest,
        own_main_port=MAIN_PORT,
        main_port_raw=MAIN_PORT,
    )
    assert result.refused is False


# ── each code ─────────────────────────────────────────────────────────────


def test_port_unset():
    result = _check(deployment=_Row("live", None))
    assert result.refused is True
    assert result.code == "refused-predicate:port-unset"


def test_port_invalid_non_int():
    result = _check(deployment=_Row("live", "19861"))
    assert result.refused is True
    assert result.code == "refused-predicate:port-invalid"


def test_port_invalid_out_of_range_high():
    result = _check(deployment=_Row("live", 70000))
    assert result.code == "refused-predicate:port-invalid"


def test_port_invalid_zero():
    result = _check(deployment=_Row("live", 0))
    assert result.code == "refused-predicate:port-invalid"


def test_port_invalid_bool_is_not_a_port():
    result = _check(deployment=_Row("live", True))
    assert result.code == "refused-predicate:port-invalid"


def test_port_below_floor():
    result = _check(deployment=_Row("live", 80))
    assert result.refused is True
    assert result.code == "refused-predicate:port-below-floor"


def test_port_deny_list():
    for port in (5432, 5433, 3306, 6379):
        result = _check(deployment=_Row("live", port))
        assert result.refused is True, port
        assert result.code == "refused-predicate:port-deny-list", port
    # The documented set (22 is below the floor, so it trips that leg first —
    # both are refusals; the floor is the earlier predicate by pin).
    assert 22 in DENY_LIST_PORTS and 5432 in DENY_LIST_PORTS


def test_own_main_listener():
    result = _check(deployment=_Row("live", MAIN_PORT))
    assert result.refused is True
    assert result.code == "refused-predicate:own-main-listener"


def test_own_metrics_listener_uses_resolved_value():
    # The env escape hatch (20100) WINS over main+1 (18081): the refusal must
    # fire for the RESOLVED value.
    result = _check(
        deployment=_Row("live", 20100),
        metrics_env_value="20100",
    )
    assert result.refused is True
    assert result.code == "refused-predicate:own-metrics-listener"


def test_metrics_leg_is_not_main_plus_one_arithmetic():
    # main+1 is 18081, but the RESOLVED metrics port is 20100 ⇒ 18081 must NOT
    # be refused (proof that local main+1 arithmetic is not used).
    result = _check(
        deployment=_Row("live", MAIN_PORT + 1),
        metrics_env_value="20100",
    )
    assert result.refused is False


def test_metrics_leg_skipped_when_derivation_returns_none():
    # "0" is not a legal metrics port ⇒ derive_metrics_port -> None ⇒ the leg
    # is SKIPPED; main+1 must not be refused by this leg.
    result = _check(
        deployment=_Row("live", MAIN_PORT + 1),
        metrics_env_value="0",
    )
    assert result.refused is False


def test_other_deployment_port_collision():
    result = _check(
        deployment=_Row("live", OTHER_PORT),
        manifest=_Manifest(
            {
                "live": _Row("live", OTHER_PORT),  # self
                "demo": _Row("demo", OTHER_PORT),  # the collision
            }
        ),
    )
    assert result.refused is True
    assert result.code == "refused-predicate:other-deployment-port"


def test_my_own_row_is_not_another_deployment():
    live = _Row("live", MY_PORT)
    manifest = _Manifest({"live": live, "demo": _Row("demo", OTHER_PORT)})
    result = _check(deployment=live, manifest=manifest)
    assert result.refused is False


def test_main_port_ephemeral_unset():
    result = _check(own_main_port=None, main_port_raw=None)
    assert result.refused is True
    assert result.code == "refused-predicate:main-port-ephemeral"


def test_main_port_ephemeral_zero():
    result = _check(own_main_port=0, main_port_raw=0)
    assert result.code == "refused-predicate:main-port-ephemeral"


def test_main_port_ephemeral_band():
    result = _check(own_main_port=40000, main_port_raw=40000)
    assert result.code == "refused-predicate:main-port-ephemeral"


def test_main_port_unresolved_template_raw():
    result = _check(own_main_port=MAIN_PORT, main_port_raw="${PORT:-8088}")
    assert result.code == "refused-predicate:main-port-ephemeral"


def test_manifest_absent_skips_other_deployment_leg():
    result = _check(manifest=None)
    assert result.refused is False


# ── PRE-CUTOVER: the legacy ensemble-views.service guard ────────────────
from daemon.satellites.refusals import (  # noqa: E402  (section-local by design)
    LEGACY_VIEWS_UNIT_NAME,
    LEGACY_VIEWS_UNIT_PATHS,
    check_legacy_views_unit,
)

LEGACY_CODE = "refused-predicate:legacy-views-unit-present"
_WANTED_MARKER = (
    "/etc/systemd/system/ensemble-main.service.wants/ensemble-views.service"
)


def test_legacy_guard_live_present_refuses_with_code_and_paths():
    result = check_legacy_views_unit(
        self_env="live",
        exists_fn=lambda p: p == _WANTED_MARKER,
        paths=("/etc/systemd/system/ensemble-views.service", _WANTED_MARKER),
    )
    assert result.refused is True
    assert result.code == LEGACY_CODE
    assert LEGACY_VIEWS_UNIT_NAME in result.detail
    assert _WANTED_MARKER in result.detail


def test_legacy_guard_live_absent_not_refused():
    result = check_legacy_views_unit(
        self_env="live", exists_fn=lambda p: False, paths=("/a", "/b")
    )
    assert result.refused is False
    assert result.code is None


def test_legacy_guard_fenced_rig_present_is_not_refused():
    """THE scoping pin: this host is ALSO the live host — the fenced rig must
    never be refused by the legacy guard (it must keep producing started:ok)."""
    result = check_legacy_views_unit(
        self_env="dev-fenced-rig", exists_fn=lambda p: True, paths=("/legacy",)
    )
    assert result.refused is False
    assert result.code is None


def test_legacy_guard_non_live_envs_never_refuse():
    for env in ("demo", "dev", None, "DEV-FENCED-RIG"):
        result = check_legacy_views_unit(self_env=env, exists_fn=lambda p: True)
        assert result.refused is False, env


def test_legacy_guard_uses_injected_paths_and_exists_fn(tmp_path):
    """No dependence on the real filesystem beyond ``tmp_path``: presence is
    honoured by an injected ``exists_fn`` and by the real default one over
    INJECTED paths."""
    present = tmp_path / "ensemble-views.service"
    present.write_text("")
    assert (
        check_legacy_views_unit(self_env="live", paths=(str(present),)).code
        == LEGACY_CODE
    )
    assert (
        check_legacy_views_unit(
            self_env="live", paths=(str(tmp_path / "nope"),)
        ).refused
        is False
    )


def test_legacy_guard_default_paths_cover_unit_dirs_and_markers():
    assert "/etc/systemd/system/ensemble-views.service" in LEGACY_VIEWS_UNIT_PATHS
    assert "/run/systemd/system/ensemble-views.service" in LEGACY_VIEWS_UNIT_PATHS
    assert "/usr/lib/systemd/system/ensemble-views.service" in LEGACY_VIEWS_UNIT_PATHS
    assert "/lib/systemd/system/ensemble-views.service" in LEGACY_VIEWS_UNIT_PATHS
    assert '/etc/systemd/user/ensemble-views.service' in LEGACY_VIEWS_UNIT_PATHS
    assert "/run/systemd/user/ensemble-views.service" in LEGACY_VIEWS_UNIT_PATHS
    assert any(
        ".config/systemd/user/ensemble-views.service" in p
        for p in LEGACY_VIEWS_UNIT_PATHS
    )
    assert _WANTED_MARKER in LEGACY_VIEWS_UNIT_PATHS
    assert (
        "/etc/systemd/system/multi-user.target.wants/ensemble-views.service"
        in LEGACY_VIEWS_UNIT_PATHS
    )


# ── VOCABULARY CLOSURE (approver iteration 002, blocker 3) ────────────────
# The closed refusal vocabulary must be closed over the WHOLE
# `refused-predicate:*` surface the ENSURE path can emit — and the emitted set
# is DERIVED FROM THE CODE (the ensure module's own emit sites + the refusal
# module's `_refuse(...)` call sites), NEVER a hardcoded list. A NEW
# undeclared emit site in either module turns this pin RED.
import ast

_MISSING = object()


def _resolve_obj(node: ast.AST, ns: dict):
    """Resolve a small AST expression to a value (or _MISSING). Only Name and
    Attribute chains are supported — no calls, no arithmetic."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return ns.get(node.id, _MISSING)
    if isinstance(node, ast.Attribute):
        base = _resolve_obj(node.value, ns)
        if base is _MISSING:
            return _MISSING
        try:
            return getattr(base, node.attr)
        except Exception:
            return _MISSING
    return _MISSING


def _emitted_refused_predicate_tails() -> set[str]:
    """Every ``refused-predicate:<tail>`` the ensure path can emit — DERIVED from the code.

    Sources (both scanned; nothing hardcoded):
     * ``daemon/satellites/ensure.py`` — the codes the CALLER constructs itself
       (f-strings over ``REFUSED_PREDICATE_PREFIX`` plus constants it references
       whose value is a ``refused-predicate:*`` code);
     * ``daemon/satellites/refusals.py`` — the codes the refusal module can
       produce (every ``_refuse("<tail>", ...)`` call site), which the ensure
       path audits verbatim via its refusal / legacy seams.
    """
    import daemon.repositories.satellites.models as M
    from daemon.satellites import ensure as EN
    from daemon.satellites import refusals as RF

    tails: set[str] = set()

    # ── refusals.py: every `_refuse("<tail>", ...)` call site ───────────
    refusals_src = open(RF.__file__).read()
    rt = ast.parse(refusals_src)
    for node in ast.walk(rt):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_refuse":
            first = node.args[0] if node.args else None
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                tails.add(first.value)

    # ── ensure.py: its own emit sites ────────────────────────────────────
    ensure_src = open(EN.__file__).read()
    et = ast.parse(ensure_src)
    # namespace used to resolve names/attributes found in the ensure module:
    # REFUSED_PREDICATE_PREFIX, RF.UNCLASSIFIED_PREDICATE, models constants...
    ns: dict = {
        "REFUSED_PREDICATE_PREFIX": M.REFUSED_PREDICATE_PREFIX,
        "RF": RF,
        "M": M,
    }
    for k, v in vars(M).items():
        if isinstance(v, str):
            ns[k] = v
    for k, v in vars(RF).items():
        if isinstance(v, str):
            ns[k] = v

    # (a) plain string constants in ensure.py starting with the prefix
    for node in ast.walk(et):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.startswith("refused-predicate:")
            and node.value != "refused-predicate:"
        ):
            tails.add(node.value[len("refused-predicate:"):])

    # (b) f-strings that build a refused-predicate code
    for node in ast.walk(et):
        if isinstance(node, ast.JoinedStr):
            parts: list[str] = []
            ok = True
            for v in node.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
                elif isinstance(v, ast.FormattedValue):
                    val = _resolve_obj(v.value, ns)
                    if isinstance(val, str):
                        parts.append(val)
                    else:
                        ok = False
                        break
                else:
                    ok = False
                    break
            if ok:
                rendered = "".join(parts)
                if rendered.startswith("refused-predicate:") and rendered != "refused-predicate:":
                    tails.add(rendered[len("refused-predicate:"):])

    # (c) names/attributes in ensure.py that resolve to a refused-predicate code
    for node in ast.walk(et):
        if isinstance(node, (ast.Name, ast.Attribute)):
            val = _resolve_obj(node, ns)
            if (
                isinstance(val, str)
                and val.startswith("refused-predicate:")
                and val != "refused-predicate:"
            ):
                tails.add(val[len("refused-predicate:"):])

    return tails


def test_refused_predicate_vocabulary_is_closed_over_the_emitted_codes():
    """P3 (iteration 002, blocker 3): the CLOSED refusal vocabulary must cover
    every ``refused-predicate:*`` code the ensure module can emit — and the
    emitted set is DERIVED FROM THE CODE (the ensure module's own emit sites +
    the refusal module's ``_refuse(...)`` call sites), never a hardcoded list.

    Blocker 3 (the approver-iteration-002 fix) added the two runtime-READ
    occupancy tails (``occupant-tables-unreadable`` /
    ``occupant-unresolvable``) to ``refusals.PREDICATE_TAILS`` so the docstring's
    closure claim becomes TRUE. Without that fix this pin is RED.
    """
    import daemon.repositories.satellites.models as M
    from daemon.satellites import monitor as MO
    from daemon.satellites import refusals as RF

    derived = _emitted_refused_predicate_tails()
    # the derivation must not be vacuous — it must have found real emit sites
    assert derived, "the derivation found no refused-predicate emit site"
    assert any(t.startswith("occupant-") for t in derived), (
        "the derivation missed the ensure module's occupancy emit sites: " + repr(sorted(derived))
    )
    assert any(t.startswith("port-") for t in derived), (
        "the derivation missed the refusal module's port legs: " + repr(sorted(derived))
    )

    declared = set(RF.PREDICATE_TAILS)
    transient = set(MO.TRANSIENT_PREDICATE_TAILS)

    # (a) the union coverage the brief specifies:
    #     refusals.PREDICATE_TAILS ∪ monitor.TRANSIENT_PREDICATE_TAILS ⊇ emitted
    assert derived <= declared | transient, (
        "undeclared emitted tail(s): " + repr(sorted(derived - (declared | transient)))
    )

    # (b) the closure claim refusals.py's docstring makes (this is what blocker 3
    #     broke and what the fix restores): every emitted code is a member of
    #     the CLOSED list itself, so the transient set is a partition of it.
    assert derived <= declared, (
        "emitted tail(s) not in the CLOSED list: "
        + repr(sorted(derived - declared))
    )
    assert transient <= declared, (
        "the monitor's transient set is not a subset of the closed list: "
        + repr(sorted(transient - declared))
    )
