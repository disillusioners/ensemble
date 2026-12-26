"""Discriminating pin for the shipped sonic_preflight agent set (Addendum C).

The pre-flight gate now applies to the four adaptive copies as well as the
five sonic agents.  This test pins the SHIPPED set so that deleting any one
of the four copies (from config.yaml, from the code default, or from the
runtime fallback literal) turns it RED.  It asserts the whole set, never a
subset, so a stray extra agent would also fail it.
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

from daemon.config import SonicPreflightConfig, load_config
from daemon.services import sonic_preflight as sp

REPO_ROOT = Path(__file__).resolve().parents[3]

EXPECTED_AGENTS = [
    "sonic-leader",
    "sonic-developer",
    "sonic-coder",
    "sonic-reviewer",
    "sonic-tester",
    "adaptive-developer",
    "adaptive-coder",
    "adaptive-tester",
    "adaptive-code-reviewer",
]
EXPECTED_SET = set(EXPECTED_AGENTS)


def _shipped() -> list[str]:
    cfg = load_config(config_path=str(REPO_ROOT / "config.yaml"))
    return list(cfg.sonic_preflight.agents)


def test_shipped_yaml_equals_code_default_in_order() -> None:
    """config.yaml and the daemon/config.py default_factory must agree,
    element for element, in the same order."""
    assert _shipped() == SonicPreflightConfig().agents
    assert _shipped() == EXPECTED_AGENTS


def test_fallback_literal_matches_shipped_set() -> None:
    """The runtime fallback inside is_preflight_agent must stay in sync."""
    src = inspect.getsource(sp.is_preflight_agent)
    m = re.search(
        r'_cfg\(\s*config,\s*"sonic_preflight",\s*"agents",\s*(\[.*?\])',
        src,
        re.S,
    )
    assert m is not None, "could not locate the agents fallback literal"
    fallback = ast.literal_eval(m.group(1))
    assert fallback == EXPECTED_AGENTS


def test_exact_shipped_set() -> None:
    """The set is exactly the nine — all four adaptive copies present,
    adaptive-leader excluded (not a copy; named follow-up)."""
    shipped = _shipped()
    assert len(shipped) == 9
    assert set(shipped) == EXPECTED_SET
    for name in (
        "adaptive-developer",
        "adaptive-coder",
        "adaptive-tester",
        "adaptive-code-reviewer",
    ):
        assert name in shipped
    assert "adaptive-leader" not in shipped
