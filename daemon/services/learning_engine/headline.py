"""The ARBITRATION HEADLINE block — the report's FIRST line (P2 T2.8).

PURE DATA MODULE — dormant, import-time-side-effect-free.

D2.13: the report's headline IS the arbitration gap, and the report SAYS
OUT LOUD that its own numbers are ambiguous because of it.

The gap: ``plane_workspace_discipline`` is asserted in FOUR carriers and
NOTHING reconciles them — and the seam cannot even detect the
duplication, because there is no content-hash comparison anywhere in
``daemon/services/context_messages.py``.

The anchors are the consolidation map's §1 anchors, re-verified in this
tree: ``POK_METADATA_ALLOWLIST`` is declared at
``daemon/services/context_messages.py:1159`` and
``plane_workspace_discipline`` is a MEMBER at ``:1162``; the shed order
carries it at ``:1187``; ``grep -c 'hashlib\\|sha256'
daemon/services/context_messages.py`` is **0**; and the only cross-block
logic is ``_dedupe_turn1_skills`` (``:2086``) — WITHIN the skills
mechanism only.
"""

from __future__ import annotations

from typing import Any

from .value_shape import value_block

#: The reference the artifact's own numbers carry (G2.11).
HEADLINE_REF = "arbitration-gap"

#: The headline text — the gap, named.
HEADLINE_TEXT = (
    "THE ARBITRATION GAP: `plane_workspace_discipline` is asserted in FOUR "
    "carriers and NOTHING reconciles them — and the seam cannot even detect "
    "the duplication, because there is no content-hash comparison anywhere in "
    "daemon/services/context_messages.py."
)

#: The FOUR carriers (the consolidation map's §1 table).
CARRIERS: tuple[dict[str, str], ...] = (
    {
        "carrier": "the POK store",
        "how_it_reaches_the_turn": (
            "a POK row whose slug/body asserts the discipline, admitted per-view "
            "through admit_view"
        ),
        "anchor": (
            "daemon/services/pok_injection.py:318-329 (admission), rendered by "
            "build_pok_context_message (daemon/services/pok_context.py:71-110)"
        ),
    },
    {
        "carrier": "the project-metadata carrier",
        "how_it_reaches_the_turn": (
            "it is literally in POK_METADATA_ALLOWLIST ⇒ the same fact is DESIGNED "
            "to be injected TWICE in the same turn"
        ),
        "anchor": (
            "daemon/services/context_messages.py:1159-1173; the key is a member at "
            ":1162; it also appears in the shed order at :1187"
        ),
    },
    {
        "carrier": "the critical notes",
        "how_it_reaches_the_turn": (
            "cn 5c1d9535 asserts the same discipline as a critical note"
        ),
        "anchor": (
            "probe finding, relayed (cn id); carrier path "
            "daemon/services/critical_notes_selection_orchestrator.py:151-158 → "
            "daemon/services/context_messages.py:2874-2882"
        ),
    },
    {
        "carrier": "the dispatch system context",
        "how_it_reaches_the_turn": "the front door's own dispatch text carries the rule",
        "anchor": "probe finding, relayed",
    },
)

#: The double-injection fact, stated plainly (G2.11).
DOUBLE_INJECTION_FACT = (
    "the project-metadata carrier is ALLOWLISTED (POK_METADATA_ALLOWLIST, "
    "daemon/services/context_messages.py:1159-1173, member at :1162) ⇒ the same "
    "discipline is DESIGNED to be injected TWICE in the same turn"
)

#: The zero-content-hash proof, stated plainly (G2.11).
NO_CONTENT_HASH_PROOF = (
    "there is NO content-hash comparison at the seam: "
    "grep -c 'hashlib\\|sha256' daemon/services/context_messages.py is 0 — there "
    "is not even a content-hash comparison to DETECT the duplication. The only "
    "cross-block logic is _dedupe_turn1_skills "
    "(daemon/services/context_messages.py:2086), which is WITHIN the skills "
    "mechanism only."
)

#: The second instance of the same gap — so this is not a one-off.
SECOND_INSTANCE = (
    "source-01-never-read-the-checkout is duplicated into skill bodies ⇒ POK's own "
    "admission renders two assertions of the same invariant adjacently with no "
    "merge (POK text is rendered verbatim per entry, "
    "daemon/services/pok_injection.py:620-628)"
)

#: The ambiguity disclaimer the report's own numbers inherit (G2.11).
AMBIGUITY_DISCLAIMER = (
    "EVERY NUMBER IN THIS REPORT IS AMBIGUOUS BECAUSE OF THIS GAP: an "
    "arbitration gap makes every downstream number ambiguous. If the same rule "
    "arrives twice, a 'captured the doctrine' count double-counts, a staleness "
    "verdict can be true in one carrier and false in another in the same turn, "
    "and a reader who edits one carrier has no signal that a second copy still "
    "asserts the old value. This report does not build an arbiter — it STATES "
    "the gap and lets its numbers carry the disclaimer."
)


class HeadlineError(ValueError):
    """The headline block violates its contract."""


def render_headline() -> dict[str, Any]:
    """Render the arbitration headline block — the artifact's FIRST block.

    The block names the four carriers, states the double-injection fact,
    states the zero-content-hash proof and carries the ambiguity
    disclaimer. It is rendered FIRST so a reader who reads only the first
    block learns that the report's numbers are ambiguous.
    """
    block = {
        "ref": HEADLINE_REF,
        "headline": HEADLINE_TEXT,
        "carrier_count": value_block(
            len(CARRIERS),
            "the consolidation map's §1 carrier table (four rows)",
            "the four carriers the gap spans",
            "not a measurement — a table shape",
        ),
        "carriers": [dict(c) for c in CARRIERS],
        "double_injection_fact": DOUBLE_INJECTION_FACT,
        "no_content_hash_proof": NO_CONTENT_HASH_PROOF,
        "second_instance": SECOND_INSTANCE,
        "ambiguity_disclaimer": AMBIGUITY_DISCLAIMER,
    }
    if len(CARRIERS) != 4:
        raise HeadlineError("the headline names FOUR carriers, got %d" % len(CARRIERS))
    return block

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
