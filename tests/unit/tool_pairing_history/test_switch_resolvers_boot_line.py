"""W3 pins — the SW1/SW2 kill-switch resolvers are fail-loud and the boot
INFO line names BOTH env vars with the RESOLVED bools.

Lane: ``feature/tool-pairing-empty-id`` (warnings-fix round).

WHAT IS UNDER TEST
------------------
* ``_resolve_tool_pairing_reid_empty_ids`` (SW1) and
  ``_resolve_tool_pairing_signature_family`` (SW2): absent/empty ⇒
  ``True`` (documented default ON, restart-pending activation); ``0`` /
  ``off`` ⇒ ``False``; an UNRECOGNIZED non-empty value raises
  ``ValueError`` NAMING the knob (the kill-switch convention — boot
  fails loud, never silently defaulted).
* The no-arg cached getters: cold cache resolves ONCE from the env and
  fails loud through the getter too.
* The ``load_config`` boot INFO line (``[ToolPairing]``) is the SINGLE
  owner naming BOTH switch env vars and prints the RESOLVED bools —
  not the raw env string (W3: the SW2 leg previously logged
  ``signature_family_env=<raw>``).

Cache hygiene: the autouse fixture cold-caches both switch slots per
test; ``monkeypatch`` restores the captured pre-test values on teardown
so resolver/getter side effects never leak across tests.
"""

from __future__ import annotations

import logging

import pytest

import daemon.config as config_module
from daemon.config import (
    _resolve_tool_pairing_reid_empty_ids,
    _resolve_tool_pairing_signature_family,
)

SW1 = "ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS"
SW2 = "ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY"


@pytest.fixture(autouse=True)
def _isolate_switch_cache(monkeypatch):
    """Cold-cache the two switch slots per test (teardown restores the
    captured pre-test values)."""
    monkeypatch.setattr(
        config_module, "_TOOL_PAIRING_REID_EMPTY_IDS_ENABLED", None
    )
    monkeypatch.setattr(
        config_module, "_TOOL_PAIRING_SIGNATURE_FAMILY_ENABLED", None
    )


def _write_yaml(tmp_path) -> str:
    """Minimal loadable config.yaml (mirrors the sibling boot-log test
    fixture in ``test_spawn_intelligence_tier.py``)."""
    text = """
llm:
  base_url: "https://api.openai.com/v1"
  api_key: "test-key"
  model: "agentic"

persistence:
  db_path: "./data/instances.db"
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(text)
    return str(config_file)


class TestSwitchResolversFailLoud:
    def test_switch_resolvers_default_on_and_fail_loud(self, monkeypatch):
        """Both switches: absent/empty ⇒ True; ``0``/``off`` ⇒ False; an
        unrecognized non-empty value raises ValueError naming the knob."""
        monkeypatch.delenv(SW1, raising=False)
        monkeypatch.delenv(SW2, raising=False)

        # Absent / empty / whitespace-only ⇒ documented default ON.
        assert _resolve_tool_pairing_reid_empty_ids(None) is True
        assert _resolve_tool_pairing_reid_empty_ids("") is True
        assert _resolve_tool_pairing_reid_empty_ids("   ") is True
        assert _resolve_tool_pairing_signature_family(None) is True
        assert _resolve_tool_pairing_signature_family("") is True

        # Recognized OFF vocabulary.
        assert _resolve_tool_pairing_reid_empty_ids("0") is False
        assert _resolve_tool_pairing_reid_empty_ids("off") is False
        assert _resolve_tool_pairing_signature_family("0") is False
        assert _resolve_tool_pairing_signature_family("off") is False

        # Recognized ON vocabulary.
        assert _resolve_tool_pairing_reid_empty_ids("1") is True
        assert _resolve_tool_pairing_reid_empty_ids("true") is True
        assert _resolve_tool_pairing_signature_family("on") is True

        # Unrecognized non-empty ⇒ fail LOUD, naming the knob.
        for resolver, setting in (
            (_resolve_tool_pairing_reid_empty_ids, SW1),
            (_resolve_tool_pairing_signature_family, SW2),
        ):
            with pytest.raises(ValueError) as exc_info:
                resolver("garbage-value")
            assert setting in str(exc_info.value)

    def test_cold_cache_getter_fails_loud_on_malformed_env(self, monkeypatch):
        """The no-arg cached getter resolves ONCE from the env when cold;
        an unrecognized non-empty value raises through the getter too."""
        monkeypatch.setenv(SW1, "not-a-bool")
        with pytest.raises(ValueError) as exc_info:
            config_module.get_tool_pairing_reid_empty_ids_enabled()
        assert SW1 in str(exc_info.value)

        monkeypatch.setenv(SW2, "maybe")
        with pytest.raises(ValueError) as exc_info:
            config_module.get_tool_pairing_signature_family_enabled()
        assert SW2 in str(exc_info.value)


class TestBootInfoLineNamesBothSwitches:
    def test_load_config_boot_info_names_both_switch_env_vars(
        self, tmp_path, monkeypatch, caplog
    ):
        """The ``load_config`` boot INFO line names BOTH switch env vars
        and prints the RESOLVED bools — not the raw env string (W3)."""
        monkeypatch.delenv(SW1, raising=False)
        monkeypatch.setenv(SW2, "off")
        from daemon.config import load_config

        config_path = _write_yaml(tmp_path)
        with caplog.at_level(logging.INFO, logger="daemon.config"):
            cfg = load_config(config_path=config_path)

        assert cfg is not None
        # The boot install landed: the cached getters carry the RESOLVED
        # values (SW2=off ⇒ False).
        assert config_module.get_tool_pairing_reid_empty_ids_enabled() is True
        assert config_module.get_tool_pairing_signature_family_enabled() is False

        pairing_records = [
            r for r in caplog.records if "[ToolPairing]" in r.getMessage()
        ]
        assert pairing_records, (
            "the [ToolPairing] boot INFO line is missing from load_config"
        )
        msg = pairing_records[-1].getMessage()
        # BOTH env vars named (the single-owner contract).
        assert SW1 in msg
        assert SW2 in msg
        # RESOLVED bools, not the raw env string (W3 fix): the raw env
        # value 'off' must NOT leak through, and the resolved False must.
        assert "reid_empty_ids=True" in msg
        assert "signature_family=False" in msg
        assert "signature_family_env" not in msg
        assert "=off" not in msg
