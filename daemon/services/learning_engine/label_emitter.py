"""The false-dark label EMITTER — a LOOKUP, never a formatter (P2 T2.2).

PURE DATA MODULE — dormant, import-time-side-effect-free.

The emitter is deliberately dumb in one direction and strict in the
other:

* it REFUSES an unregistered label — it RAISES, it COUNTS the refusal,
  and it RENDERS ``LABEL_UNREGISTERED(<text>)``. A free-text label can
  never reach the artifact (D2.2, R2.5);
* it never FORMATS a label — the vocabulary is data, and the emitter is
  a lookup, not a writer.

THE CLOSED SET IS THE **DEFINED** SET (D2.2): the seven census-family
canonical ids are NOT emittable today — their definitions are a routed
research task (AMD-11 / AMD-13(a)) — so the emitter's closed-set
assertion compares against the DEFINED half, never against an empty
one.

G2.3(b) requires a "label grep over the emitter source set": a
``defined=false`` label must appear in NO emitter. The emitter source
set is THIS FILE — and this file names no undefined canonical id (not
even in prose, so a file-level grep over it is clean).
"""

from __future__ import annotations

from typing import Any

from . import labels

#: The rendered form of a refusal. The template mirrors the plan's other
#: two markers (``UNMEASURABLE(<reason>)`` / ``LABEL_UNREGISTERED(<text>)``).
UNREGISTERED_TEMPLATE = "LABEL_UNREGISTERED(%s)"


class UnregisteredLabelError(ValueError):
    """A label outside the closed DEFINED set was offered to the emitter.

    The message is the RENDERED refusal — ``LABEL_UNREGISTERED(<text>)``.
    It carries the offending text because that text is a label NAME (a
    vocabulary term), never key material.
    """

    def __init__(self, label_id: str, rendered: str) -> None:
        super().__init__(rendered)
        self.label_id = label_id
        self.rendered = rendered


class LabelSetError(ValueError):
    """The emitter's vocabulary and the reconciliation table disagree."""


def render_unregistered(label_id: str) -> str:
    """The rendered refusal for an unregistered label."""
    return UNREGISTERED_TEMPLATE % label_id


def _emitter_catalog() -> dict[str, dict[str, Any]]:
    """The emitter's OWN selection of the vocabulary.

    Deliberately a SEPARATE derivation path from
    ``labels.defined_labels()``: this one selects KEEP-verdict rows
    that are NOT marked NOT-EMITTABLE and whose canonical id carries a
    REAL (non-placeholder) definition AND example. Two derivations
    that use DIFFERENT signals (the verdict cell here, the alias
    inheritance + placeholder rule there) — the closed-set assertion
    below is a genuine cross-check between them, not a tautology.
    """
    catalog: dict[str, dict[str, Any]] = {}
    for row in labels.RECONCILIATION_TABLE:
        verdict = (row.get("keep/drop/alias") or "").strip()
        if not verdict.lower().startswith("keep"):
            continue
        if "not emittable" in verdict.lower():
            continue
        if labels.is_placeholder(row.get("definition", "")):
            continue
        if labels.is_placeholder(row.get("example", "")):
            continue
        for cid in labels.expand_canonical_ids(row.get("canonical id", "")):
            catalog[cid] = {
                "id": cid,
                "definition": row["definition"],
                "example": row["example"],
                "evidence": row["provenance"],
                "canonical_id": cid,
                "label": row["label"],
                "verdict": row["keep/drop/alias"],
            }
    return catalog


#: The emitter's catalog — the labels it is allowed to emit.
EMITTER_CATALOG: dict[str, dict[str, Any]] = _emitter_catalog()


class LabelEmitter:
    """Looks a label up in the closed set; REFUSES anything else."""

    def __init__(self) -> None:
        self.refusals = 0
        self.refusal_log: list[str] = []

    def allowed_ids(self) -> tuple[str, ...]:
        """The ids this emitter may emit, sorted."""
        return tuple(sorted(EMITTER_CATALOG))

    def emit(self, label_id: str) -> dict[str, Any]:
        """Emit one label.

        Raises :class:`UnregisteredLabelError` for a label outside the
        closed DEFINED set — the refusal is COUNTED first, so the count
        is durable even when the caller lets the exception escape.
        """
        entry = EMITTER_CATALOG.get(label_id)
        if entry is None:
            self.refusals += 1
            rendered = render_unregistered(label_id)
            self.refusal_log.append(rendered)
            raise UnregisteredLabelError(label_id, rendered)
        return dict(entry)

    def try_emit(self, label_id: str) -> dict[str, Any]:
        """Emit, or RETURN the rendered refusal instead of raising.

        The refusal path a writer uses when it must not raise (P5's
        writer is never-raises by D5.24). The refusal is still COUNTED.
        """
        try:
            return self.emit(label_id)
        except UnregisteredLabelError as exc:
            return {"id": label_id, "refused": exc.rendered}

    def reset_counter(self) -> None:
        """Zero the refusal counter (test hygiene; the log is cleared too)."""
        self.refusals = 0
        self.refusal_log = []


#: The module-level default emitter. A caller that wants its own
#: counter instantiates its own — the default exists so the refusal
#: path is reachable without ceremony.
DEFAULT_EMITTER = LabelEmitter()


def emit_label(label_id: str, emitter: LabelEmitter | None = None) -> dict[str, Any]:
    """Module-level convenience wrapper around :meth:`LabelEmitter.emit`."""
    return (emitter or DEFAULT_EMITTER).emit(label_id)


def assert_closed_set(emitter: LabelEmitter | None = None) -> None:
    """THE CLOSED-SET ASSERTION — the emitter's set IS the DEFINED set.

    Four cross-checks, each of which can fail:

    1. every id the emitter may emit is a canonical id the TABLE knows;
    2. every id the emitter may emit is in the table's DERIVED DEFINED
       set (the two are derived by INDEPENDENT paths — this is the
       substantive check);
    3. every id the table derives as NOT defined is ABSENT from the
       emitter (G2.3(b): "its label appears in NO emitter");
    4. every emitted id carries a real definition and example.
    """
    em = emitter or DEFAULT_EMITTER
    allowed = set(em.allowed_ids())
    table_ids = set(labels.canonical_ids())
    defined = set(labels.defined_ids())

    unknown = sorted(allowed - table_ids)
    if unknown:
        raise LabelSetError("emitter holds ids the reconciliation table does not: %s" % unknown)

    not_defined = sorted(allowed - defined)
    if not_defined:
        raise LabelSetError(
            "emitter holds ids the table derives as NOT defined (they are not "
            "emittable until their definitions land): %s" % not_defined
        )

    missing = sorted(defined - allowed)
    if missing:
        raise LabelSetError(
            "emitter cannot emit ids the table derives as DEFINED: %s" % missing
        )

    for cid in sorted(allowed):
        entry = EMITTER_CATALOG[cid]
        if labels.is_placeholder(entry.get("definition", "")):
            raise LabelSetError("emitter entry %r carries a placeholder definition" % cid)
        if labels.is_placeholder(entry.get("example", "")):
            raise LabelSetError("emitter entry %r carries a placeholder example" % cid)

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
