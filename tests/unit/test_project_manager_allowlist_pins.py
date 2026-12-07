"""Pin PM's plane_* grant shape: ``plane_create_project`` present exactly once, 29 plane verbs total.

Pins ``agents/project-manager/meta.json`` ``tools.allow`` after the PM
domain-completion change (task wi-dacd9111): ``plane_create_project`` was
added ALONGSIDE the A' 28-verb keep-set (28 → 29 plane_* verbs) so PM can
create the Plane project a work item belongs to (PM could previously create
a work item but NOT its parent project — the v0.28.7 narrowing dropped the
whole project family). The keep-set ARTIFACT itself is unchanged.

Two assertions, both deliberate:

* ``count("plane_create_project") == 1`` uses the ARRAY COUNT, not
  membership: a duplicate array entry is still valid JSON and would pass a
  ``"plane_create_project" in allow`` check while corrupting the grant
  semantics (double-granted verb). Counting catches the duplicate.
* ``plane_*`` total == 29 encodes the 28 → 29 movement itself: silently
  dropping a keep-set verb (29 → 28) or ADDING an unreviewed extra verb
  (29 → 30) both turn this pin RED.

SCOPE — this pin detects ADD / REMOVE / DUPLICATE only. A SWAP (one granted
verb replaced by another, so the count stays at 29) is NOT caught here: the
total is unchanged and ``plane_create_project`` is still present. Swap
detection lives in the census pin
(``tests/unit/tools/test_plane_agent_surface_census.py`` —
``test_b_the_grant_is_exactly_the_keep_set``), which compares PM's grant
against the exact expected verb set.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
META_PATH = REPO_ROOT / "agents" / "project-manager" / "meta.json"

EXPECTED_PLANE_VERB_COUNT = 29


def _load_allow() -> list[str]:
    meta = json.loads(META_PATH.read_text(encoding="utf-8"))
    return meta["tools"]["allow"]


def test_plane_create_project_present_exactly_once() -> None:
    """``plane_create_project`` occurs EXACTLY ONCE in tools.allow."""
    allow = _load_allow()
    assert allow.count("plane_create_project") == 1, (
        "plane_create_project must occur exactly once in "
        f"tools.allow (PM domain completion, wi-dacd9111); "
        f"found {allow.count('plane_create_project')} occurrences"
    )


def test_plane_verb_count_is_exactly_29() -> None:
    """tools.allow holds EXACTLY 29 plane_* entries (28-verb keep-set + 1)."""
    allow = _load_allow()
    plane_verbs = [e for e in allow if e.startswith("plane_")]
    assert len(plane_verbs) == EXPECTED_PLANE_VERB_COUNT, (
        f"PM plane_* grant must be exactly {EXPECTED_PLANE_VERB_COUNT} "
        f"verbs (28-verb keep-set + plane_create_project); found "
        f"{len(plane_verbs)}: {sorted(plane_verbs)}"
    )
