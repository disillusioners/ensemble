"""Registration proof for the ``disk-watchdog`` tool category
(system disk metric + alert / disk-watchdog commission, 2026-12-13).

Static verification that the three tools are registered and granted —
mirrors ``tests/unit/test_scheduling_registration.py`` (five legs,
adapted to the non-privileged category + the ari-only runtime gate):

1. the three names are in DYNAMIC_TOOL_NAMES and KNOWN_TOOL_NAMES;
2. CATEGORY_MODULES maps the category to the tool module and the
   decorator registry resolves exactly the three tools;
3. the category is NOT privileged (the read-only status surface is for
   EVERY agent; the ONE act tool is ari-only via the RUNTIME gate);
4. ari's ``tools.allow`` carries the category (the run_now holder);
5. the bidirectional source/known drift pin holds for the new module
   (its three @tool functions are discoverable from CATEGORY_MODULES).
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

CATEGORY = "disk-watchdog"
TOOL_NAMES = (
    "disk_watchdog_status",
    "disk_watchdog_watch",
    "disk_watchdog_run_now",
)


class TestRegistryEntries:
    def test_names_in_dynamic_and_known_universes(self) -> None:
        from daemon.tools._tool_registry import (
            DYNAMIC_TOOL_NAMES,
            KNOWN_TOOL_NAMES,
        )

        for name in TOOL_NAMES:
            assert name in DYNAMIC_TOOL_NAMES, f"{name} missing from DYNAMIC"
            assert name in KNOWN_TOOL_NAMES, f"{name} missing from KNOWN"

    def test_category_modules_entry(self) -> None:
        from daemon.tools._tool_registry import CATEGORY_MODULES

        assert CATEGORY_MODULES.get(CATEGORY) == "daemon.tools.disk_watchdog"

    def test_not_privileged(self) -> None:
        from daemon.tools._tool_registry import PRIVILEGED_TOOL_CATEGORIES

        assert CATEGORY not in PRIVILEGED_TOOL_CATEGORIES, (
            "the status surface is for EVERY agent — the category must "
            "stay default-open; the ari-only restriction is the RUNTIME "
            "layer-3 gate in disk_watchdog_run_now"
        )

    def test_decorator_registry_resolves_exactly_three_tools(self) -> None:
        """The production scan order: the factory-built tools scanned
        into ``_tool_metadata`` resolve the category with exactly the
        three names."""
        from daemon.tools._tool_registry import (
            list_tools_by_category,
            scan_tools_for_full_docs,
        )
        from daemon.tools.disk_watchdog import create_disk_watchdog_tools

        built = create_disk_watchdog_tools(
            current_instance_id="inst-reg-1", agent_id="ari"
        )
        scan_tools_for_full_docs(built)
        resolved = dict(list_tools_by_category()).get(CATEGORY, [])
        assert set(resolved) == set(TOOL_NAMES), (
            f"category {CATEGORY!r} resolved {resolved!r}"
        )

    def test_source_discovery_finds_the_three_tools(self) -> None:
        from daemon.tools._tool_registry import discover_source_only_tool_names

        discovered = discover_source_only_tool_names()
        for name in TOOL_NAMES:
            assert name in discovered, (
                f"{name} not discoverable from CATEGORY_MODULES source — "
                "the bidirectional drift pin would RED"
            )


class TestAgentGrant:
    def test_ari_carries_the_category(self) -> None:
        meta = json.loads((REPO_ROOT / "agents/ari/meta.json").read_text())
        allow = (meta.get("tools") or {}).get("allow") or []
        assert CATEGORY in allow, (
            "ari is the disk_watchdog_run_now holder (layer-3 ari-only "
            "gate) — the category must be granted in its meta.json"
        )

    def test_grant_is_once(self) -> None:
        meta = json.loads((REPO_ROOT / "agents/ari/meta.json").read_text())
        allow = (meta.get("tools") or {}).get("allow") or []
        assert allow.count(CATEGORY) == 1

    def test_ari_nest_report_tail_pin_still_holds(self) -> None:
        """The disk-watchdog grant is an append at the END — the
        pok-before-nest-report adjacency and the documented trailing
        tail are untouched.

        RE-POINT 2027-01-01 (the op-instruments cut's ari metrics-read
        grant): the metrics-read category was APPENDED after
        disk-watchdog, so disk-watchdog is now the SECOND-to-last entry
        and metrics-read the last — the trailing-append discipline this
        pin protects is unchanged."""
        meta = json.loads((REPO_ROOT / "agents/ari/meta.json").read_text())
        allow = (meta.get("tools") or {}).get("allow") or []
        assert allow[allow.index("pok") + 1] == "nest-report"
        assert allow[-2] == CATEGORY
        assert allow[-1] == "metrics-read"
