"""Ari's ``## Room`` prompt surface must NAME every registered ``room_*`` verb.

The class this proof makes NON-RECURRING: a ``room_*`` verb the daemon
REGISTERS (``daemon.tools.room.ROOM_TOOLS``) that Ari's prompt surface never
names. Ari can only call a verb she was told about, so a missing name is a
LIVE defect, not a doc nit — the recurring shape is "the verb ships in
``daemon/tools/room.py`` while its prompt bullet never reaches
``agents/ari/tools_note.md``".

SCOPE — deliberately narrow. The assertion reads the ``## Room`` SECTION of
``agents/ari/tools_note.md``: from the ``## Room`` heading to the next ``## ``
heading or EOF. A repo-wide census answers a DIFFERENT question ("is the verb
documented SOMEWHERE?") and is explicitly NOT this proof.

The expected set is DERIVED FROM THE IMPORT — never a hard-coded name list —
so the day a ninth ``room_*`` verb registers, this proof goes RED until the
prompt surface catches up.

NON-VACUITY. The proof carries its own mutation matrix over SYNTHETIC
documents (an absent heading, an empty section, a section missing one verb, a
verb named only BEFORE the heading, a complete section), so a green result
means "the surface is complete AND the check can tell a broken surface from a
working one". A green test that cannot distinguish the two is a FAILING test.

Fences: no daemon boot, no DB, no network, no live contact. The repo root is
resolved against THIS file's own location
(``pathlib.Path(__file__).resolve().parents[3]``), never a host path.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import pathlib
import re

import pytest

from daemon.tools.room import ROOM_TOOLS

# ---------------------------------------------------------------------------
# Path constants — resolved against THIS file's own location (never a
# hard-coded host path): tests/unit/agents/<this>.py -> parents[3] == repo root.
# ---------------------------------------------------------------------------
WT = pathlib.Path(__file__).resolve().parents[3]
TOOLS_NOTE = WT / "agents" / "ari" / "tools_note.md"

#: The section heading that opens the room surface in Ari's tool notes.
ROOM_HEADING = "## Room"

#: The concrete verb the SCOPE probe watches: it must never be named BEFORE the
#: ``## Room`` heading (a hit elsewhere in the file would let a repo-wide grep
#: look complete while the SECTION itself stays empty). Fenced by
#: ``test_expected_set_is_derived_from_the_canonical_tuple`` — it must be a
#: REGISTERED verb, or the probe would watch a name nothing ships.
SCOPE_PROBE_VERB = "room_rejoin"

_TOKEN_PATTERNS: dict[str, re.Pattern[str]] = {}


def _token_pattern(name: str) -> re.Pattern[str]:
    """A whole-token pattern for ``name`` (cached).

    The lookarounds keep ``room_join`` from matching inside ``room_rejoin``
    and keep a prose hit (``the room is the one I joined``) from counting as a
    mention of the VERB.
    """
    pattern = _TOKEN_PATTERNS.get(name)
    if pattern is None:
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])")
        _TOKEN_PATTERNS[name] = pattern
    return pattern


def _mentions(text: str, name: str) -> bool:
    """True when ``text`` names ``name`` as a WHOLE token."""
    return _token_pattern(name).search(text) is not None


def _room_heading_index(lines: list[str]) -> int | None:
    """Index of the ``## Room`` heading line, or ``None`` when it is absent."""
    for index, line in enumerate(lines):
        if line.strip() == ROOM_HEADING:
            return index
    return None


def _extract_room_section(text: str) -> str:
    """The body of the ``## Room`` SECTION: heading -> next ``## `` heading / EOF.

    Returns ``""`` when the heading is ABSENT — an absent section is a FAILING
    surface, never an empty-but-valid one. Level-3 headings (``### ...``) stay
    INSIDE the section; only a level-2 heading closes it.
    """
    lines = text.splitlines()
    start = _room_heading_index(lines)
    if start is None:
        return ""
    body: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body)


def _text_before_room_heading(text: str) -> str:
    """Everything in ``text`` BEFORE the ``## Room`` heading (whole text if absent)."""
    lines = text.splitlines()
    start = _room_heading_index(lines)
    if start is None:
        return text
    return "\n".join(lines[:start])


def _assert_room_surface_complete(text: str) -> None:
    """THE CHECK — every registered ``room_*`` verb is named in the section.

    Shared by the live proof and the mutation matrix, so the matrix exercises
    the very code path the live proof runs. Raises ``AssertionError`` naming
    the missing verbs (or the missing/empty section).
    """
    lines = text.splitlines()
    assert _room_heading_index(lines) is not None, (
        f"agents/ari/tools_note.md: the `{ROOM_HEADING}` heading is ABSENT — "
        "the room verb surface cannot be proven complete"
    )
    section = _extract_room_section(text)
    assert section.strip(), (
        f"agents/ari/tools_note.md: the `{ROOM_HEADING}` section is EMPTY — "
        "the room verb surface cannot be proven complete"
    )
    missing = sorted(name for name in ROOM_TOOLS if not _mentions(section, name))
    assert not missing, (
        "room verbs REGISTERED in daemon.tools.room.ROOM_TOOLS but NOT named in "
        f"the `{ROOM_HEADING}` section of agents/ari/tools_note.md: "
        f"{', '.join(missing)}"
    )


# ---------------------------------------------------------------------------
# Synthetic-document helpers (the mutation matrix's own fixtures)
# ---------------------------------------------------------------------------


def _section_listing(verbs) -> str:
    """A ``## Room`` body that names each verb of ``verbs`` once."""
    return "\n".join(f"- **`{verb}`** does a thing." for verb in verbs)


def _synthetic_doc(section_body: str, *, preamble: str = "") -> str:
    """A tools_note-shaped document with the given ``## Room`` body."""
    chunks: list[str] = []
    if preamble:
        chunks.append(preamble.strip("\n"))
    chunks.append(ROOM_HEADING)
    chunks.append(section_body.strip("\n"))
    return "\n\n".join(chunks) + "\n"


# ---------------------------------------------------------------------------
# The live proof
# ---------------------------------------------------------------------------


def test_room_section_names_every_registered_room_verb():
    """LIVE PROOF — the surface Ari actually reads names EVERY registered verb.

    RED at this branch tip BY DESIGN: ``room_rejoin`` / ``room_join`` land in
    ``agents/ari/tools_note.md`` in a SIBLING module (they are absent here), so
    this proof is the PRE-FIX state and turns GREEN once that sibling merges.
    """
    assert TOOLS_NOTE.is_file(), f"prompt surface not found: {TOOLS_NOTE}"
    _assert_room_surface_complete(TOOLS_NOTE.read_text(encoding="utf-8"))


def test_room_heading_is_unambiguous_in_the_prompt_surface():
    """Exactly ONE ``## Room`` heading — otherwise the section is not decidable."""
    lines = TOOLS_NOTE.read_text(encoding="utf-8").splitlines()
    hits = [index for index, line in enumerate(lines) if line.strip() == ROOM_HEADING]
    assert len(hits) == 1, (
        f"expected exactly one `{ROOM_HEADING}` heading in agents/ari/tools_note.md, "
        f"found {len(hits)} at lines {hits}"
    )


def test_room_verb_mentions_come_from_the_room_section_not_the_whole_file():
    """SCOPE HONESTY — the match comes from the ``## Room`` block.

    ``room_rejoin`` must NOT be named BEFORE the ``## Room`` heading: a hit
    anywhere else in the file would make a repo-wide grep look complete while
    the SECTION itself stays empty.
    """
    text = TOOLS_NOTE.read_text(encoding="utf-8")
    before = _text_before_room_heading(text)
    assert not _mentions(before, SCOPE_PROBE_VERB), (
        f"`{SCOPE_PROBE_VERB}` is named BEFORE the `## Room` heading — the match "
        "would come from outside the section this proof scopes to"
    )
    # The extracted section is a strict PART of the file, never the whole file.
    section = _extract_room_section(text)
    assert section.strip(), "the `## Room` section extracted empty"
    assert len(section) < len(text), (
        "the `## Room` section must be a scoped slice of the file, not the file"
    )


def test_expected_set_is_derived_from_the_canonical_tuple():
    """The expected set IS the imported tuple — never a hard-coded name list."""
    assert ROOM_TOOLS, "daemon.tools.room.ROOM_TOOLS is empty"
    assert len(set(ROOM_TOOLS)) == len(ROOM_TOOLS), "duplicate verb name in ROOM_TOOLS"
    assert all(isinstance(name, str) for name in ROOM_TOOLS), "non-string verb name"
    # The scope probe watches a REAL verb — otherwise it watches a name that
    # nothing ships and its green is worth nothing.
    assert SCOPE_PROBE_VERB in ROOM_TOOLS, (
        f"scope probe verb `{SCOPE_PROBE_VERB}` is not a registered room verb"
    )


# ---------------------------------------------------------------------------
# The mutation matrix — the proof must be able to tell a broken surface from
# a working one (a green test that cannot is a FAILING test).
# ---------------------------------------------------------------------------


def test_completeness_check_passes_on_a_complete_section():
    """A section naming EVERY verb passes — the check is not stuck red."""
    _assert_room_surface_complete(_synthetic_doc(_section_listing(ROOM_TOOLS)))


def test_completeness_check_fails_on_an_absent_room_heading():
    """An ABSENT ``## Room`` heading FAILS (and says so)."""
    doc = "# Tool Usage Notes\n\nthere is no room section in this document\n"
    with pytest.raises(AssertionError) as excinfo:
        _assert_room_surface_complete(doc)
    assert "ABSENT" in str(excinfo.value)


def test_completeness_check_fails_on_an_empty_room_section():
    """An EMPTY ``## Room`` section FAILS (and says so)."""
    with pytest.raises(AssertionError) as excinfo:
        _assert_room_surface_complete(_synthetic_doc(""))
    assert "EMPTY" in str(excinfo.value)


def test_every_verb_is_load_bearing():
    """SENSITIVE — dropping ANY ONE verb from the section REDs, naming that verb."""
    for victim in ROOM_TOOLS:
        others = [name for name in ROOM_TOOLS if name != victim]
        doc = _synthetic_doc(_section_listing(others))
        with pytest.raises(AssertionError) as excinfo:
            _assert_room_surface_complete(doc)
        message = str(excinfo.value)
        assert victim in message, (
            f"dropping `{victim}` from the section did not name it in the failure: {message}"
        )
        # ... and names ONLY that verb (no false positives).
        named = [name for name in ROOM_TOOLS if name in message]
        assert named == [victim], f"failure named {named}, expected only [{victim}]"


def test_a_verb_named_only_outside_the_section_does_not_satisfy_the_check():
    """SCOPE HONESTY (machine-checked) — a hit BEFORE the heading is NOT a mention.

    This is the repo-wide-census trap: the verb IS in the file, yet the
    ``## Room`` section does not name it, so the proof must still RED.
    """
    victim = ROOM_TOOLS[-1]
    others = [name for name in ROOM_TOOLS if name != victim]
    preamble = f"## Elsewhere\n\n- **`{victim}`** is named only OUTSIDE the room section.\n"
    doc = _synthetic_doc(_section_listing(others), preamble=preamble)
    assert _mentions(doc, victim), "fixture broken: the verb must appear in the file"
    with pytest.raises(AssertionError) as excinfo:
        _assert_room_surface_complete(doc)
    assert victim in str(excinfo.value)
