"""The ``ari``-only body gate for the supersession census (D-46).

The census's read surface (the ``supersession-census`` detector reported
inside the ``instance_health`` payload, daemon/tools/instance_read.py) and
its explicit, audited retire act (``instance_retire``,
daemon/tools/instance_ops.py) both move under ONE new PRIVILEGED tool
category whose holder set is ``ari`` EXACTLY (plan §12.2 / decisions.md
D-46).

TWO LAYERS, BOTH REQUIRED
-------------------------
1. The category is PRIVILEGED, so it never joins the empty-allow
   default-grant universe; an agent reaches it only through an explicit
   ``tools.allow`` entry naming the category or one of its tools.
2. A privileged category alone is NOT sufficient — a LITERAL TOOL NAME
   in an allow list bypasses the category gate entirely. So every body
   ALSO calls this ONE shared module-level helper (the house's two-layer
   rule; the ``daemon/tools/views_auth.py`` / ``daemon/tools/_auth.py``
   precedent).

The set lives in exactly one place so the detector and the act can never
disagree about the audience. Fail-closed: a blank or non-``str``
``agent_id`` is NEVER authorized.
"""

from __future__ import annotations

#: The agents allowed to read the census and operate its retire act.
#: ``ari`` EXACTLY (front-door default; plan §12.2 / D-46).
SUPERSESSION_CENSUS_AGENTS: frozenset[str] = frozenset({"ari"})

#: The category KEY — the tool-category spellings shared by the detector
#: and the act (hyphen family, like ``view-qa`` / ``system-log``).
SUPERSESSION_CENSUS_CATEGORY = "supersession-census"


def _is_supersession_census_authorized(agent_id: str) -> bool:
    """Is this agent allowed the supersession census surface? (ari only)

    ONE shared helper, called by the census detector body AND the retire
    act body. Fail-closed on a blank / non-``str`` agent id.
    """
    if not isinstance(agent_id, str) or not agent_id:
        return False
    return agent_id in SUPERSESSION_CENSUS_AGENTS
