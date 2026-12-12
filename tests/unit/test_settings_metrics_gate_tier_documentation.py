"""g8 — the metrics gate's PER-REQUEST tier is DOCUMENTED in the registry.

THE FINDING THIS PINS
---------------------

The managed-key registry (``daemon/services/settings_service.py``)
PUBLISHES one resolution ladder for ``limits.metrics_enabled``::

    DB override  >  os.environ[env_var]  >  yaml literal  >  registry default

but the GATE that actually decides the switch
(``daemon/services/metrics_gate.py``) consults a DIFFERENT env name —
``ENSEMBLE_METRICS_ENABLED`` — FIRST, PER REQUEST, and that tier sits
ABOVE the registry's ENTIRE ladder (the gate's own docstring: "The env
tier wins — NO DB touch at all"). The registry's env tier for the same
key is ``LIMITS_METRICS_ENABLED``.

The registry's REPORTED shape cannot express that tier: ``source`` is
fixed to {"db","env","yaml","default"} and ``env_value`` is read from
``spec.env_var``. A reader of the settings response cannot learn from
it which tier actually won.

THIS FILE IS A TEXT/BEHAVIOUR PIN, NOT A FIX (documentation-only lane):

* the spec's description names the CONSULTED name
  (``ENSEMBLE_METRICS_ENABLED``) and states that it outranks the
  registry's ladder;
* the description also names the registry's OWN env var
  (``LIMITS_METRICS_ENABLED``) so the chain stays legible;
* the registry's ladder prose is still present UNCHANGED (the ladder
  stays TRUE for the registry's own chain — the gate's tier is ADDED
  above it, never woven into it);
* the resolver's ladder prose names the gate's tier too;
* NEGATIVE CONTROL: the two names are asserted to be DIFFERENT — the
  test fails if either side is silently rewired (that drift IS the
  finding);
* behaviour pins: the resolver still consults ONLY the registry's own
  name, the reported ``source`` vocabulary is unchanged, and the gate
  still consults its own name FIRST.

REVISION 2 (false surface claim corrected): the pre-revision
description claimed "OFF ⇒ /metrics serves an empty 200 and the
samplers stop ticking" — BOTH halves false for the surfaces they name.
The switch gates exactly TWO applied sites (the metrics listener's
response body and the metrics census sampler's DB work); the served
metrics surface (``daemon/routers/metrics.py``) and the host-gauge
collection are NOT gated by it. The description must state what the
switch actually gates, and the false claim must not come back.

No DB contact (the resolver is called with ``db_overrides=None``), no
network, no live surface.
"""

from __future__ import annotations

from daemon.services import metrics_gate
from daemon.services import settings_service
from daemon.services.settings_service import MANAGED_KEYS, resolve

KEY = "limits.metrics_enabled"
SPEC = MANAGED_KEYS[KEY]

#: The name the GATE consults (per request) — the tier that wins.
GATE_ENV_NAME = "ENSEMBLE_METRICS_ENABLED"

#: The name the REGISTRY consults and reports (this key's env tier).
REGISTRY_ENV_NAME = "LIMITS_METRICS_ENABLED"

#: The registry's own ladder — module docstring form (UNCHANGED).
REGISTRY_LADDER_MODULE = (
    "DB override  >  os.environ[env_var]  >  yaml literal  >  registry default"
)

#: The registry's own ladder — resolver docstring form (UNCHANGED).
REGISTRY_LADDER_RESOLVER = (
    "live DB row  >  os.environ[env_var]  >  snapshot yaml  >  registry default"
)

#: The ladder sentence as published in the spec's description.
REGISTRY_LADDER_IN_DESCRIPTION = (
    "Effective precedence: DB override > env var "
    "LIMITS_METRICS_ENABLED > config.yaml literal > default."
)

#: A hand-built PRISTINE snapshot — NO DB contact (``db_overrides``
#: stays ``None``, so the DB tier is skipped entirely).
SNAPSHOT = {
    KEY: {
        "default": False,
        "env_value": None,
        "yaml_value": None,
    }
}


# ─── the published text: the CONSULTED name is named ────────────────────────


def test_spec_description_names_the_gate_consulted_variable():
    """The published description must name the name that is CONSULTED."""
    assert GATE_ENV_NAME in SPEC.description


def test_spec_description_names_the_registry_own_env_var():
    """The registry's own tier stays legible in the same description."""
    assert REGISTRY_ENV_NAME in SPEC.description


def test_spec_description_keeps_the_registry_ladder_sentence_intact():
    """The registry's ladder text is TRUE and stays verbatim."""
    assert REGISTRY_LADDER_IN_DESCRIPTION in SPEC.description


def test_spec_description_states_the_gate_outranks_the_registry_ladder():
    """The description must say the gate's tier is consulted FIRST and
    OUTRANKS the registry's ladder — not merely 'mirrors' it."""
    lowered = SPEC.description.lower()
    assert "outrank" in lowered, (
        "the description must state that ENSEMBLE_METRICS_ENABLED "
        "outranks the registry's ladder"
    )
    assert "first" in lowered, (
        "the description must state that ENSEMBLE_METRICS_ENABLED is "
        "consulted FIRST (per request)"
    )
    assert "per request" in lowered, (
        "the description must state the gate's tier is consulted per request"
    )


def test_spec_description_documents_the_reporting_limitation():
    """The reader must learn that source/env_value CANNOT express the
    gate's tier — a reader of the settings response cannot learn from
    it which tier actually won."""
    lowered = SPEC.description.lower()
    assert "cannot express" in lowered, (
        "the description must say the reported source/env_value cannot "
        "express the gate's per-request tier"
    )
    assert "source" in lowered and "env_value" in lowered, (
        "the description must name the two reported fields that cannot "
        "express the gate's tier"
    )


# ─── the published text: the registry's own ladder is UNCHANGED ────────────


def test_module_ladder_prose_is_unchanged():
    """The module docstring's ladder stays TRUE and verbatim."""
    assert REGISTRY_LADDER_MODULE in (settings_service.__doc__ or "")


def test_resolver_ladder_prose_is_unchanged():
    """The resolver's ladder stays TRUE and verbatim."""
    assert REGISTRY_LADDER_RESOLVER in (resolve.__doc__ or "")


def test_resolver_ladder_prose_names_the_gate_tier():
    """The resolver's ladder prose must name the gate's tier above it."""
    doc = resolve.__doc__ or ""
    assert GATE_ENV_NAME in doc
    assert "OUTRANKS" in doc
    assert REGISTRY_ENV_NAME in doc


def test_module_prose_documents_the_reporting_limitation():
    """The module prose must state the reporting limitation in prose."""
    doc = settings_service.__doc__ or ""
    lowered = doc.lower()
    assert GATE_ENV_NAME in doc
    assert REGISTRY_ENV_NAME in doc
    assert "cannot express" in lowered, (
        "the module prose must say the reported shape cannot express the "
        "gate's per-request tier"
    )
    assert "env_value" in lowered and "source" in lowered, (
        "the module prose must name the two reported fields that cannot "
        "express the gate's tier"
    )


# ─── NEGATIVE CONTROL: the two names are DIFFERENT ─────────────────────────


def test_the_gate_module_constant_is_the_consulted_name():
    """The gate's own constant is the name the gate consults."""
    assert metrics_gate.ENV_VAR == GATE_ENV_NAME


def test_the_registry_env_var_is_the_registry_name():
    """The registry's env tier for this key is the registry's own name."""
    assert SPEC.env_var == REGISTRY_ENV_NAME


def test_the_two_names_are_different():
    """THE NEGATIVE CONTROL — the drift detector.

    The finding IS that the gate consults one name and the registry
    consults another. If either side is silently rewired to the other's
    name, this fails loud (the fix — making the DOCUMENTED name the
    CONSULTED name — is a BEHAVIOUR change and is NOT this lane's).
    """
    assert metrics_gate.ENV_VAR != SPEC.env_var
    assert GATE_ENV_NAME != REGISTRY_ENV_NAME


# ─── behaviour pins: nothing was rewired ───────────────────────────────────


def test_the_registry_env_tier_reads_only_the_registry_name(monkeypatch):
    """The registry's env tier is driven by ``LIMITS_METRICS_ENABLED``."""
    monkeypatch.setenv(REGISTRY_ENV_NAME, "true")
    monkeypatch.setenv(GATE_ENV_NAME, "0")
    result = resolve(KEY, SNAPSHOT)
    assert result["source"] == "env"
    assert result["value"] is True
    assert result["env_value"] is True


def test_the_gate_name_does_not_move_the_registry_report(monkeypatch):
    """THE CAPABILITY GAP, pinned: the gate's variable does NOT appear
    in the registry's report — the registry cannot express that tier."""
    monkeypatch.delenv(REGISTRY_ENV_NAME, raising=False)
    monkeypatch.setenv(GATE_ENV_NAME, "1")
    result = resolve(KEY, SNAPSHOT)
    assert result["source"] == "default"
    assert result["value"] is False
    assert result["env_value"] is None


def test_the_reported_source_vocabulary_is_unchanged(monkeypatch):
    """``source`` stays fixed to {"db","env","yaml","default"} — the
    gate's per-request tier has NO vocabulary of its own."""
    monkeypatch.delenv(REGISTRY_ENV_NAME, raising=False)
    monkeypatch.setenv(GATE_ENV_NAME, "1")
    sources = set()
    for overrides in (None, {}, {KEY: True}):
        sources.add(resolve(KEY, SNAPSHOT, db_overrides=overrides)["source"])
    assert sources <= {"db", "env", "yaml", "default"}
    assert "db" in sources  # the DB tier still renders


def test_the_gate_still_consults_its_own_name_first(monkeypatch):
    """The gate's behaviour is unchanged: its name wins, per request."""
    monkeypatch.setenv(GATE_ENV_NAME, "1")
    metrics_gate.set_managed_metrics_enabled(False)
    try:
        assert metrics_gate.metrics_enabled() is True
    finally:
        metrics_gate.set_managed_metrics_enabled(False)
        metrics_gate.reset_for_tests()


def test_the_gate_reports_its_deferral_against_the_same_name(monkeypatch):
    """The gate's one-shot receipt names the same variable."""
    assert GATE_ENV_NAME in metrics_gate.DEFER_LOG_MESSAGE


def test_the_registry_bool_parser_and_the_gate_truthy_set_disagree(monkeypatch):
    """The two tiers' VALUE VOCABULARIES differ too — pinned so the
    divergence cannot change silently. A raw '1' is ON for the gate but
    is SKIPPED (invalid tier ⇒ lower tier active) by the registry."""
    monkeypatch.setenv(REGISTRY_ENV_NAME, "1")
    monkeypatch.setenv(GATE_ENV_NAME, "1")
    assert resolve(KEY, SNAPSHOT)["source"] == "default"
    assert metrics_gate.env_explicit_enabled() is True


# ─── the FALSE surface claim must NOT come back ────────────────────────────
#
# The pre-revision description said "OFF ⇒ /metrics serves an empty 200
# and the samplers stop ticking." BOTH halves are false for the
# surfaces they name: daemon/routers/metrics.py renders render_metrics()
# and NEVER reads the switch (the served surface does not empty), and
# the host-gauge samplers keep running with the switch OFF (only the
# census sampler's DB work stops). These pins keep the correction in.


def test_spec_description_does_not_claim_the_served_surface_empties():
    """The exact false claim about the SERVED surface must stay out."""
    lowered = SPEC.description.lower()
    assert "/metrics serves an empty 200" not in lowered
    assert "serves an empty 200" not in lowered


def test_spec_description_does_not_claim_the_samplers_stop():
    """The exact false claim about the SAMPLERS must stay out."""
    lowered = SPEC.description.lower()
    assert "samplers stop ticking" not in lowered
    assert "the samplers stop" not in lowered


def test_spec_description_states_what_the_switch_gates():
    """The description MUST state what the switch actually gates: the
    metrics listener's response body and the census sampler's DB work —
    and that the served surface and the host-gauge collection are NOT
    gated by it."""
    lowered = SPEC.description.lower()
    assert "listener" in lowered, (
        "the description must name the metrics listener's response body "
        "as a gated applied site"
    )
    assert "census" in lowered, (
        "the description must name the census sampler's DB work as a "
        "gated applied site"
    )
    assert "host-gauge" in lowered, (
        "the description must say the host-gauge collection is NOT gated"
    )
    assert "not gated" in lowered
    assert "daemon/routers/metrics.py" in SPEC.description, (
        "the description must name the served surface that never reads "
        "the switch"
    )


def test_module_prose_states_what_the_switch_gates():
    """The module prose carries the same correction."""
    doc = settings_service.__doc__ or ""
    lowered = doc.lower()
    assert "listener" in lowered
    assert "census" in lowered
    assert "host-gauge" in lowered
    assert "daemon/routers/metrics.py" in doc


def test_module_live_status_is_structural_not_a_stale_claim():
    """The capability gap is stated STRUCTURALLY (true whatever the
    live env holds); the live reading survives only as a DATED
    PARENTHETICAL — update the date consciously, never silently."""
    doc = settings_service.__doc__ or ""
    lowered = doc.lower()
    assert "whatever the live" in lowered, (
        "the capability gap must be stated structurally, not tied to "
        "one day's reading"
    )
    assert "2026-12-12" in doc, (
        "the dated reading is kept as a parenthetical — update it "
        "consciously if it is re-measured"
    )
    assert "there is no live mismatch today" not in lowered, (
        "the stale absolute form of the live claim must stay out"
    )


# ─── the CONFIG surface (daemon/config.py LimitsConfig.metrics_enabled) ────
#
# The SAME false claim was published a second time on the config
# surface (the Field description). The config Field must carry the SAME
# correction: name the two gated applied sites, and say the served
# surface and the host-gauge collection are NOT gated.


def _config_field_description() -> str:
    from daemon.config import LimitsConfig

    return LimitsConfig.model_fields["metrics_enabled"].description or ""


def _limits_config_class_source() -> str:
    import inspect

    from daemon.config import LimitsConfig

    return inspect.getsource(LimitsConfig)


def test_config_field_description_does_not_claim_the_served_surface_empties():
    """The exact false claim about the SERVED surface must stay out of
    the config Field description too."""
    lowered = _config_field_description().lower()
    assert "/metrics serves an empty 200" not in lowered
    assert "serves an empty 200" not in lowered


def test_config_field_description_does_not_claim_the_samplers_stop():
    """The exact false claim about the SAMPLERS must stay out of the
    config Field description too."""
    lowered = _config_field_description().lower()
    assert "samplers stop ticking" not in lowered
    assert "the samplers stop" not in lowered


def test_config_field_description_states_what_the_switch_gates():
    """The config Field MUST name the two gated applied sites and say
    the served surface + host-gauge collection are NOT gated."""
    description = _config_field_description()
    lowered = description.lower()
    assert "listener" in lowered
    assert "census" in lowered
    assert "host-gauge" in lowered
    assert "not gated" in lowered
    assert "daemon/routers/metrics.py" in description


def test_config_field_description_keeps_the_true_parts():
    """Per-request (no restart); the registry's env var is named, and
    the gate's consulted name outranks the chain."""
    lowered = _config_field_description().lower()
    assert "per request" in lowered
    assert "no restart" in lowered
    assert "limits_metrics_enabled" in lowered
    assert "ensemble_metrics_enabled" in lowered
    assert "outrank" in lowered


def test_config_field_shape_is_unchanged():
    """Description-only revision: the Field's default, type and env
    name are untouched (no behaviour change slipped in)."""
    from daemon.config import LimitsConfig

    field = LimitsConfig.model_fields["metrics_enabled"]
    assert field.default is False
    assert field.annotation is bool
    spec = MANAGED_KEYS[KEY]
    assert spec.env_var == REGISTRY_ENV_NAME  # env_prefix="LIMITS_"


def test_config_comment_block_is_consistent():
    """The comment block above the Field carries the same applied-sites
    statement (kept consistent with the corrected description)."""
    source = _limits_config_class_source()
    lowered = source.lower()
    assert "not gated by it" in lowered
    assert "host-gauge" in lowered
    assert "daemon/routers/metrics.py" in source
