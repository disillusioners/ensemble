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
