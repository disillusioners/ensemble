"""THE REPORT CONTRACT — the ordered spine, the riding blocks, the render (P2 T2.1).

PURE DATA MODULE — dormant, import-time-side-effect-free. It imports
nothing from the daemon's runtime, touches no DB, no network and no
filesystem, and starts nothing.

D2.1: the report contract is an ORDERED SPINE of EIGHT SECTIONS, and
the order is FIXED — (1) the DARK-SWITCH REGISTRY (P1) · (2) the census
with its accuracy statement (P1) · (3) the two mandated signals (P4+P1)
· (4) lane-hours (rough) and tokens (P3) · (5) the false-dark labels
emitted (this phase) · (6) the consolidation map (P1) · (7) the posture
line (this phase) · (8) ``proposed_actions[]`` (this phase + P5).

**THE SPINE IS DATA**, so the renderer (P5) cannot reorder it and the
gates can assert the order. FOUR further blocks RIDE as labelled blocks,
not as spine entries — D2.1's prose says "four" while enumerating
FIVE; the ENUMERATION is carried here verbatim and the count word is
reported as a plan defect (see the phase report).

D5.3: every value is ``(value, method, coverage, timestamp)`` or
``UNMEASURABLE(<reason>)``; an absent section renders IN PLACE, never
omitted. D5.17: the report is SECRET-FREE BY CONSTRUCTION — enforced by
the WRITER (``assert_secret_free``), not by a render-time redaction
pass. D5.10: the artifact's JSON IS the single front-door read, and it
carries BOTH the pending set and the ledger rollup.

THIS MODULE OWNS NO WRITER: it renders an in-memory, JSON-serializable
dict. No file I/O, no HTML, no board landing, no job — those are P5's.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from . import budgets as budgets_module
from . import labels as labels_module
from . import metric_slots as metric_slots_module
from . import posture as posture_module
from . import signals as signals_module
from .headline import HEADLINE_REF, render_headline
from .value_shape import (
    UNMEASURABLE_TEMPLATE,
    VALUE_FIELDS,
    ValueShapeError,
    assert_secret_free,
    assert_value_shape,
    is_value_block,
    unmeasurable,
    value_block,
)

__all__ = [
    "SPINE",
    "SPINE_ORDER",
    "SPINE_SECTION_FIELDS",
    "RIDING_BLOCKS",
    "RIDING_BLOCK_IDS",
    "VALUE_FIELDS",
    "UNMEASURABLE_TEMPLATE",
    "ValueShapeError",
    "RenderShapeError",
    "assert_secret_free",
    "assert_value_shape",
    "is_value_block",
    "unmeasurable",
    "value_block",
    "render",
    "section_ids",
]

#: The fields of a spine section.
SPINE_SECTION_FIELDS: tuple[str, ...] = ("id", "title", "source", "owner")

#: THE SPINE — eight sections, in the FIXED order (D2.1).
SPINE: tuple[dict[str, str], ...] = (
    {
        "id": "dark-switch-registry",
        "title": "the DARK-SWITCH REGISTRY",
        "source": "P1",
        "owner": "P1",
    },
    {
        "id": "census-accuracy",
        "title": "the census with its accuracy statement",
        "source": "P1",
        "owner": "P1",
    },
    {
        "id": "mandated-signals",
        "title": "the two mandated signals",
        "source": "P4+P1",
        "owner": "P2 renders P4's + P1's shapes",
    },
    {
        "id": "lane-hours-and-tokens",
        "title": "lane-hours (rough) and tokens",
        "source": "P3",
        "owner": "P3",
    },
    {
        "id": "false-dark-labels",
        "title": "the false-dark labels emitted",
        "source": "P2",
        "owner": "P2",
    },
    {
        "id": "consolidation-map",
        "title": "the consolidation map",
        "source": "P1",
        "owner": "P1",
    },
    {
        "id": "posture-line",
        "title": "the posture line",
        "source": "P2",
        "owner": "P2",
    },
    {
        "id": "proposed-actions",
        "title": "proposed_actions[]",
        "source": "P2+P5",
        "owner": "P2 + P5",
    },
)

#: The spine order, as ids — the thing the gates assert.
SPINE_ORDER: tuple[str, ...] = tuple(section["id"] for section in SPINE)

#: The RIDING BLOCKS (D2.1). They RIDE as labelled blocks; they are NOT
#: spine entries (a spine section implies a required order the brief did
#: not specify).
RIDING_BLOCKS: tuple[dict[str, str], ...] = (
    {
        "id": "threshold-publish",
        "title": "the threshold publish",
        "source": "P5 D5.23",
        "owner": "P5",
    },
    {
        "id": "six-budget-table",
        "title": "the six-budget delivered-vs-exists table",
        "source": "P2 D2.12",
        "owner": "P2",
    },
    {
        "id": "carrier-enum",
        "title": "the carrier enum",
        "source": "P5 D5.22",
        "owner": "P5 renders P4's enum",
    },
    {
        "id": "d-by-proof-labels",
        "title": "the D-BY-PROOF labels",
        "source": "P2 D2.10",
        "owner": "P2",
    },
    {
        "id": "seven-slots-and-cut-list",
        "title": "the seven slots + cut list",
        "source": "P2 D5.18",
        "owner": "P2",
    },
)

#: The riding blocks' ids, in order.
RIDING_BLOCK_IDS: tuple[str, ...] = tuple(block["id"] for block in RIDING_BLOCKS)

#: The default reason an absent section renders.
DEFAULT_ABSENT_REASON = "the section's owner supplied no content to this render"

#: The exact UNMEASURABLE(...) form a bare-string section content must
#: carry to be accepted (D5.3 renders absent sections IN PLACE).
_UNMEASURABLE_MIN_LEN = len("UNMEASURABLE()")


class RenderShapeError(ValueError):
    """``render()`` received a parameter of the wrong shape.

    ONE clean line naming the parameter — never the raw
    ``TypeError``/``AttributeError`` a silently mis-iterated ``str``
    would produce downstream.
    """


def _require_mapping(name: str, value: Any) -> None:
    """A mapping-or-None parameter: a ``str`` here would be iterated
    into characters (or explode inside ``dict()``) downstream."""
    if value is None:
        return
    if isinstance(value, (str, bytes)) or not isinstance(value, Mapping):
        raise RenderShapeError(
            "render(): %s must be a mapping (or None) — got %s"
            % (name, type(value).__name__)
        )


def _is_unmeasurable_form(text: str) -> bool:
    """True when ``text`` is EXACTLY the ``UNMEASURABLE(<reason>)`` form."""
    return (
        text.startswith("UNMEASURABLE(")
        and text.endswith(")")
        and len(text) >= _UNMEASURABLE_MIN_LEN
    )


def _require_content_shape(content: Any, where: str) -> None:
    """A section's (or riding block's) content is a MAPPING, a list of
    blocks, or a string that is EXACTLY ``UNMEASURABLE(<reason>)``. Any
    other string is a bare-string content — the silent
    mis-serialisation class — and is refused."""
    if isinstance(content, str):
        if not _is_unmeasurable_form(content):
            raise RenderShapeError(
                "render(): %s content is a bare string — content is a mapping "
                "or exactly UNMEASURABLE(<reason>) (D5.3)" % where
            )
        return
    if isinstance(content, bytes):
        raise RenderShapeError(
            "render(): %s content is bytes — content is a mapping or exactly "
            "UNMEASURABLE(<reason>) (D5.3)" % where
        )


def section_ids() -> tuple[str, ...]:
    """The spine's section ids, in order."""
    return SPINE_ORDER


def _labels_section(timestamp: str) -> dict[str, Any]:
    """Spine section 5 — the false-dark labels emitted, plus the derived
    populations."""
    counts = labels_module.population_counts()
    populations = {
        name: value_block(
            count,
            "the D2.16 reconciliation table (the count is DERIVED from it)",
            "the reconciliation table's %s" % name.replace("_", " "),
            timestamp,
        )
        for name, count in counts.items()
    }
    return {
        "rows": labels_module.as_value_blocks(
            method="the D2.16 reconciliation table (13 rows — the authoritative closed set)",
            timestamp=timestamp,
        ),
        "populations": populations,
        "emitter_refusal_template": "LABEL_UNREGISTERED(%s)",
    }


def _riding_block_content(
    block_id: str,
    *,
    supplied: Mapping[str, Any],
    timestamp: str,
) -> Any:
    """The content of one riding block — the P2-owned ones are built
    here; the rest render UNMEASURABLE IN PLACE."""
    if block_id in supplied:
        return supplied[block_id]
    if block_id == "six-budget-table":
        return budgets_module.render_budgets()
    if block_id == "seven-slots-and-cut-list":
        return metric_slots_module.render_metric_slots()
    if block_id == "d-by-proof-labels":
        return unmeasurable(
            "the D-BY-PROOF labels ride as P4's D4.7 input; P2 owns the "
            "vocabulary, P5 renders the rows"
        )
    return unmeasurable(DEFAULT_ABSENT_REASON)


def render(
    *,
    posture: str = "dormant",
    source_per_signal: Mapping[str, str] | None = None,
    sections: Mapping[str, Any] | None = None,
    staleness: Mapping[str, Any] | None = None,
    capture_admission: Mapping[str, Any] | None = None,
    labels_block: Mapping[str, Any] | None = None,
    riding_block_content: Mapping[str, Any] | None = None,
    proposed_actions: Sequence[Mapping[str, Any]] = (),
    timestamp: str = "",
) -> dict[str, Any]:
    """Render the report artifact — IN MEMORY, as a JSON-serializable dict.

    This is the SMALLEST thing that satisfies the phase's gates without
    becoming P5's writer: there is NO file I/O, no HTML, no board landing
    and no job here. P5's writer calls this function and writes what it
    returns.

    The rendered dict's top-level keys are:

    * ``headline`` — the arbitration headline, the FIRST block (D2.13);
    * ``posture_line`` — the three labelled facts (D5.11);
    * ``sections`` — the EIGHT spine sections, in the FIXED order;
    * ``riding_blocks`` — the riding blocks, keyed by id.

    An absent section renders ``UNMEASURABLE(<reason>)`` IN PLACE — it
    is never omitted (D5.3).

    A parameter of the wrong shape is a LOUD reject (``RenderShapeError``,
    one line naming the parameter) — never a silent mis-serialisation.
    """
    _require_mapping("source_per_signal", source_per_signal)
    _require_mapping("sections", sections)
    _require_mapping("staleness", staleness)
    _require_mapping("capture_admission", capture_admission)
    _require_mapping("labels_block", labels_block)
    _require_mapping("riding_block_content", riding_block_content)
    if isinstance(proposed_actions, (str, bytes)):
        raise RenderShapeError(
            "render(): proposed_actions must be a sequence (list/tuple) of "
            "mappings — got %s; a bare string would be iterated into characters"
            % type(proposed_actions).__name__
        )
    if not isinstance(proposed_actions, (list, tuple)):
        raise RenderShapeError(
            "render(): proposed_actions must be a sequence (list/tuple) of "
            "mappings — got %s" % type(proposed_actions).__name__
        )
    for index, action in enumerate(proposed_actions):
        if not isinstance(action, Mapping):
            raise RenderShapeError(
                "render(): proposed_actions[%d] must be a mapping — got %s"
                % (index, type(action).__name__)
            )

    supplied_sections = dict(sections or {})
    supplied_riding = dict(riding_block_content or {})

    headline = render_headline()
    posture_line = posture_module.render_posture_line(
        posture=posture, source_per_signal=source_per_signal
    )

    # The two mandated signals — section 3 renders P4's + P1's shapes.
    signals_block = signals_module.render_signals(
        staleness=staleness, capture_admission=capture_admission
    )

    defaults = {
        "mandated-signals": signals_block,
        "false-dark-labels": labels_block if labels_block is not None else _labels_section(timestamp),
        "posture-line": posture_line,
        "proposed-actions": list(proposed_actions),
    }

    rendered_sections: list[dict[str, Any]] = []
    for spec in SPINE:
        section_id = spec["id"]
        if section_id in supplied_sections:
            content = supplied_sections[section_id]
        elif section_id in defaults:
            content = defaults[section_id]
        else:
            content = unmeasurable(DEFAULT_ABSENT_REASON)
        _require_content_shape(content, "section %r" % section_id)
        rendered_sections.append(
            {
                "id": section_id,
                "title": spec["title"],
                "source": spec["source"],
                "owner": spec["owner"],
                "content": content,
            }
        )

    rendered_riding: dict[str, dict[str, Any]] = {}
    for spec in RIDING_BLOCKS:
        riding = _riding_block_content(
            spec["id"], supplied=supplied_riding, timestamp=timestamp
        )
        _require_content_shape(riding, "riding block %r" % spec["id"])
        rendered_riding[spec["id"]] = {
            "id": spec["id"],
            "title": spec["title"],
            "source": spec["source"],
            "owner": spec["owner"],
            "content": riding,
        }

    artifact: dict[str, Any] = {
        "headline": headline,
        "posture_line": posture_line,
        "sections": rendered_sections,
        "riding_blocks": rendered_riding,
    }

    # D2.13: the report's own numbers carry a reference to the headline
    # that names the gap they inherit.
    _attach_ambiguity_ref(artifact, HEADLINE_REF)

    # D5.3 + D5.17: the contract is ENFORCED, not documented.
    assert_value_shape(artifact)
    assert_secret_free(artifact)
    return artifact


def _attach_ambiguity_ref(node: Any, ref: str) -> None:
    """Stamp the headline's reference onto every value block.

    The artifact's own numbers inherit the arbitration gap's ambiguity —
    so every value block names the reference that says so.
    """
    if isinstance(node, dict):
        if is_value_block(node):
            node.setdefault("ambiguity_ref", ref)
        for child in node.values():
            _attach_ambiguity_ref(child, ref)
        return
    if isinstance(node, list):
        for child in node:
            _attach_ambiguity_ref(child, ref)

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
