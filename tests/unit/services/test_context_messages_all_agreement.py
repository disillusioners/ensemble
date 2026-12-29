"""The ``__all__`` of ``context_messages`` must AGREE with the module.

THE DEFECT THIS FILE GUARDS
---------------------------
``daemon/services/context_messages.py`` exports an explicit
:data:`__all__`.  At the trunk base, one entry of that list read
``"reset_auto_load_dropped_totals"`` (PLURAL) while the module imports
and defines only ``reset_auto_load_dropped_total`` (SINGULAR — the
name in ``daemon/services/skill_injection_metrics.py``).  The
consequence is not cosmetic: ``from
daemon.services.context_messages import *`` raises ``AttributeError``
(module 'daemon.services.context_messages' has no attribute
'reset_auto_load_dropped_totals') — the star-import of a hot-path
module was simply broken, and nothing in the tree noticed.

WHAT THIS FILE PINS
-------------------
ONE direction only:

    every name listed in ``context_messages.__all__`` EXISTS as an
    attribute of the module.

That is exactly the property ``import *`` needs, and it is the
property that was violated.

THE REVERSE DIRECTION IS NOT PINNED (and does NOT hold)
---------------------------------------------------------
``__all__`` is an EXPORT list.  It is allowed to OMIT public names.
The measured shape of this module at the time of writing is 59
exported names against 113 public module attributes, so a
"every public name is in ``__all__``" assertion would be FALSE for
this module and would be a wrong contract to encode.  This file
therefore does NOT assert it.  The measured gap is recorded here so
the next reader does not mistake the omission for an oversight.

THE MUTATION LEG
----------------
A guard nobody ever broke is a guard nobody can trust.  The always-on
leg below plants the original typo in a SCRATCH COPY of the production
source (the production file is never opened for writing) and asserts
the check goes RED, exactly like the split-pin discipline used by
``tests/unit/services/test_context_module_split.py``.
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path
from types import ModuleType

import pytest

from daemon.services import context_messages
from daemon.services import skill_injection_metrics
from daemon.services import skill_load_head_guard

REPO_ROOT = Path(__file__).resolve().parents[3]

CONTEXT_MESSAGES = REPO_ROOT / "daemon" / "services" / "context_messages.py"
SKILL_LOAD_HEAD_GUARD = REPO_ROOT / "daemon" / "services" / "skill_load_head_guard.py"

#: The ORIGINAL typo (PLURAL) — the name the module never had.
TYPO_NAME = "reset_auto_load_dropped_totals"

#: The CORRECT name (SINGULAR) — the one the module imports and the
#: one ``skill_injection_metrics`` defines.
CORRECT_NAME = "reset_auto_load_dropped_total"

#: The SOURCE-level anchors: a name inside an ``__all__`` list is
#: written as ``"name",`` — a double quote, the name, a double quote, a
#: comma.  They are spelled by CONCATENATION (not an f-string) so the
#: comma can never slip inside the quotes.
_ANCHOR_CORRECT = '"' + CORRECT_NAME + '",'
_ANCHOR_TYPO = '"' + TYPO_NAME + '",'


# ── the pure checks ─────────────────────────────────────────────────────


def _missing_all_names(names: list[str], module: ModuleType) -> list[str]:
    """The exported names that do NOT exist on the module.

    Pure over its arguments so the mutation leg can drive it with a
    scratch name list without touching the live module.
    """
    return [name for name in names if not hasattr(module, name)]


def _all_names_from_source(source: str) -> list[str]:
    """The ``__all__`` literal as written in a SOURCE FILE.

    Read from the AST (not from a runtime import) so the mutation leg
    can hand it the bytes of a scratch copy.
    """
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__all__":
                value = ast.literal_eval(node.value)
                assert isinstance(value, list)
                return value
    raise AssertionError("no module-level __all__ assignment found")


def _all_span(source: str) -> tuple[int, int]:
    """The 1-based (start, end) LINE RANGE of the ``__all__`` assignment.

    The mutation leg replaces inside this range only, so the anchor is
    the ``__all__`` BLOCK (not a bare string that may legitimately
    occur elsewhere) — an unrelated future edit elsewhere in the file
    can never make the leg mis-anchor.
    """
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__all__":
                return int(node.lineno), int(node.end_lineno)
    raise AssertionError("no module-level __all__ assignment found")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ── the pins ────────────────────────────────────────────────────────────


def test_every_all_entry_exists_as_a_module_attribute() -> None:
    """THE GUARD — every exported name resolves on the module.

    This is the whole list (59 names at the time of writing), not just
    the entry that was repaired: a single-name spot check would leave
    the NEXT typo free to land.
    """
    missing = _missing_all_names(list(context_messages.__all__), context_messages)
    assert not missing, (
        "context_messages.__all__ names attributes the module does not "
        f"have: {missing!r} — `from daemon.services.context_messages "
        "import *` raises AttributeError on the first of them"
    )
    # the list is not vacuously empty, and not a one-name list either
    assert len(context_messages.__all__) >= 10


def test_star_import_binds_every_exported_name() -> None:
    """THE DEFECT CLASS — ``import *`` must not raise.

    The star-import is the thing that actually broke; the attribute
    check above is the cheap proxy.  This leg exercises the real
    statement, so a future failure mode that the proxy would miss
    (e.g. a name that resolves but is not exportable) still reds here.
    """
    namespace: dict[str, object] = {}
    exec("from daemon.services.context_messages import *", namespace)  # noqa: S102
    for name in context_messages.__all__:
        assert name in namespace, f"{name} was not bound by the star-import"


def test_the_auto_load_dropped_reset_is_exported_under_its_defined_name() -> None:
    """The REPAIRED entry — singular, and the very same object.

    ``context_messages`` re-exports the metric module's reset helper;
    the exported name must be the name that helper is DEFINED under.
    """
    assert CORRECT_NAME in context_messages.__all__
    assert TYPO_NAME not in context_messages.__all__
    assert (
        getattr(context_messages, CORRECT_NAME)
        is skill_injection_metrics.reset_auto_load_dropped_total
    )


# ── the MUTATION LEG (the guard must have TEETH) ────────────────────────


def test_the_all_agreement_guard_reds_when_a_name_is_misspelled() -> None:
    """MUTATION LEG — the original typo MUST red the guard.

    The mutation is planted in a SCRATCH COPY of the production source:
    the production file is never opened for writing, so an interruption
    can never leave a broken tree behind.
    """
    before = _sha256(CONTEXT_MESSAGES)
    source = CONTEXT_MESSAGES.read_text(encoding="utf-8")

    # the typo is planted INSIDE the __all__ BLOCK only (the anchor is
    # the block, not a bare string that may occur elsewhere)
    start, end = _all_span(source)
    lines = source.splitlines(keepends=True)
    block = "".join(lines[start - 1 : end])
    assert block.count(_ANCHOR_CORRECT) == 1, (
        "the mutation anchor is not unique inside the __all__ block of "
        f"context_messages.py ({block.count(_ANCHOR_CORRECT)})"
    )
    broken_block = block.replace(_ANCHOR_CORRECT, _ANCHOR_TYPO, 1)
    broken_source = (
        "".join(lines[: start - 1]) + broken_block + "".join(lines[end:])
    )
    broken_names = _all_names_from_source(broken_source)
    assert TYPO_NAME in broken_names

    missing = _missing_all_names(broken_names, context_messages)
    assert missing == [TYPO_NAME], (
        f"the guard did not catch the planted typo (missing={missing!r})"
    )

    # the production file was never written
    assert _sha256(CONTEXT_MESSAGES) == before


def test_the_production_source_does_not_carry_the_typo() -> None:
    """The typo must not be back in the production source.

    Cheap belt-and-braces: the AST-level name list and the runtime
    attribute check must agree on the REPAIRED name.
    """
    names = _all_names_from_source(CONTEXT_MESSAGES.read_text(encoding="utf-8"))
    assert TYPO_NAME not in names
    assert CORRECT_NAME in names
    assert names == list(context_messages.__all__), (
        "the source-level __all__ and the runtime __all__ disagree"
    )



# ── skill_load_head_guard coverage ──────────────────────────────────────


def test_every_all_entry_exists_as_a_module_attribute_skill_load_head_guard() -> None:
    """GUARD — every exported name of skill_load_head_guard resolves.

    Mirrors the context_messages guard: one direction only, every name
    in ``__all__`` must exist as an attribute of the module.
    """
    missing = _missing_all_names(
        list(skill_load_head_guard.__all__), skill_load_head_guard
    )
    assert not missing, (
        "skill_load_head_guard.__all__ names attributes the module does not "
        f"have: {missing!r} — `from daemon.services.skill_load_head_guard "
        "import *` raises AttributeError on the first of them"
    )
    assert len(skill_load_head_guard.__all__) >= 10


def test_star_import_binds_every_exported_name_skill_load_head_guard() -> None:
    """STAR-IMPORT BINDING — ``import *`` binds every exported name."""
    namespace: dict[str, object] = {}
    exec(  # noqa: S102
        "from daemon.services.skill_load_head_guard import *", namespace
    )
    for name in skill_load_head_guard.__all__:
        assert name in namespace, f"{name} was not bound by the star-import"


def test_the_two_typo_names_are_not_exported() -> None:
    """The two typo names must NOT be in skill_load_head_guard.__all__."""
    assert "DESTRUCTIVE_CAPABILITY_DELEGATING" not in skill_load_head_guard.__all__
    assert "DESTRUCTIVE_CAPABILITY_EXECUTES" not in skill_load_head_guard.__all__


def test_the_production_source_does_not_carry_the_typo_skill_load_head_guard() -> None:
    """The two typo names must not be in the production source __all__."""
    names = _all_names_from_source(SKILL_LOAD_HEAD_GUARD.read_text(encoding="utf-8"))
    assert "DESTRUCTIVE_CAPABILITY_DELEGATING" not in names
    assert "DESTRUCTIVE_CAPABILITY_EXECUTES" not in names
    assert names == list(skill_load_head_guard.__all__), (
        "the source-level __all__ and the runtime __all__ disagree"
    )

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
