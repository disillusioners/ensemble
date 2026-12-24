"""The PROVIDER-NEUTRAL, STRING-KEYED riding-block registry (plan §2.2 T4).

THE SEAM
--------

The spine's report phase must not know which providers exist.  It resolves a
riding block BY STRING at RENDER TIME::

    builder = get_riding_block("futurer-sweep")
    content = builder(ctx) if builder is not None else None

and a PROVIDER registers ITSELF when its own module is imported::

    register_riding_block(BLOCK_ID, build_sweep_block)

ONE WAY ONLY: the spine never imports the provider — not at module load,
not ever.  A later provider is a REGISTRATION, not a call-site rewrite.

THE LOOKUP IS LATE-BOUND
------------------------

``get_riding_block`` is called at RENDER time, not at import time, so the
PRE-MERGE WINDOW IS SAFE: before the spine lands, nothing calls it; after the
spine merges, the call resolves.  The ordering dependency (provider-first)
is covered by the late binding, not by an import order.

NO IMPORT-TIME SIDE EFFECT BEYOND THE DICT
-------------------------------------------

This module's ONLY state is ``_MODULE_REGISTRY``.  Importing it writes no
row, starts no timer, touches no file and opens no socket.  (The provider's
own import-time SELF-REGISTRATION is also invisible to a row count — which
is exactly why the M3 dormancy leg asserts the registry's CONTENT, not a
row count; see plan §7.1 M3.)
"""
from __future__ import annotations

from typing import Any, Callable

__all__ = [
    "get_riding_block",
    "register_riding_block",
    "registered_block_ids",
]


#: The registry itself — the module's only state.
_MODULE_REGISTRY: dict[str, Callable[..., Any]] = {}


def _is_same_builder(prior: Any, builder: Any) -> bool:
    """Are these two callables THE SAME builder?

    NEVER A FALSE ACCEPT.  The old comparison (``getattr(prior,
    "__code__", None) == getattr(builder, "__code__", None)``) made ANY
    two callables WITHOUT a code object — two ``functools.partial``
    objects, two callable instances — compare EQUAL (``None == None``),
    so a DIFFERENT builder was silently accepted as "the same builder"
    instead of raising.

    The rules:

    * identity first — the same object is the same builder;
    * a bound method is the same builder only when it is bound to the
      SAME instance (two instances of one class are two builders);
    * a callable that carries NO code object (a ``partial``, a callable
      instance, a builtin) is the same builder ONLY by identity;
    * otherwise the code objects must be the SAME object (a re-imported
      module yields the same code object — the "byte-identical builder"
      case of plan §2.2).
    """
    if prior is builder:
        return True
    prior_self = getattr(prior, "__self__", None)
    builder_self = getattr(builder, "__self__", None)
    if prior_self is not builder_self:
        # Bound to a DIFFERENT instance (or one is bound and the other
        # is not) ⇒ a different builder.
        return False
    prior_code = getattr(prior, "__code__", None)
    builder_code = getattr(builder, "__code__", None)
    if prior_code is None or builder_code is None:
        # No code object on one side ⇒ identity is the ONLY safe answer.
        return False
    return prior_code is builder_code


def register_riding_block(block_id: str, builder: Callable[..., Any]) -> None:
    """Register the builder for one riding-block id.

    IDEMPOTENT: re-registering the same id with the same builder is a
    NO-OP; a DIFFERENT builder for the same id RAISES — two providers
    claiming one id is a wiring bug that must never resolve silently.

    Args:
        block_id: The string id the spine resolves by.
        builder: The callable that produces the block's content.

    Raises:
        ValueError: A different builder is already registered for
            ``block_id``.
    """
    prior = _MODULE_REGISTRY.get(block_id)
    if prior is None:
        _MODULE_REGISTRY[block_id] = builder
        return
    if _is_same_builder(prior, builder):
        return  # same id + same builder -> NO-OP
    raise ValueError(
        "riding block %r is already registered with a DIFFERENT builder" % block_id
    )


def get_riding_block(block_id: str) -> Callable[..., Any] | None:
    """The builder registered for ``block_id``, or None when absent.

    The spine's ONLY entry point into the provider world — a STRING lookup,
    late-bound to render time.
    """
    return _MODULE_REGISTRY.get(block_id)


def registered_block_ids() -> tuple[str, ...]:
    """The registered ids, sorted — a read-only view for the dormancy leg."""
    return tuple(sorted(_MODULE_REGISTRY))
