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
