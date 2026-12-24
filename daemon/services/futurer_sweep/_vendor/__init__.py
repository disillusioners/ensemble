"""The VENDORED contract fixture — the spine's own bytes, kept verbatim.

TWO blobs, taken from the spine branch at ``origin/feature/learning-engine``
(commit ``921dad1533fc9a270eb34a333c6d8a2529be9776``):

* ``report_schema.py``  — the report contract (the SPINE, the RIDING BLOCKS,
  the ``render()`` signature, the content-shape rule);
* ``value_shape.py``    — the VALUE-SHAPE rule and the SECRET-FREE rule.

WHY THE ``.txt`` SUFFIX: the vendored bytes are DATA, not importable
modules.  ``report_schema.py`` does ``from . import budgets`` and friends —
siblings that exist only on the spine branch — so an import of the vendored
copy must fail LOUDLY rather than half-work.  Keeping the blobs out of the
import namespace makes that structural instead of a convention.

The digests are recorded in :mod:`daemon.services.futurer_sweep.contract_pack`
and are re-verified by the M1a PACK-INTEGRITY leg (hermetic: no git, no
network, no ref — it runs in a release tarball, a CI clone and a fresh
clone alike).

NEVER EDIT THESE BY HAND.  Re-vendor from the merged tree with the
re-vendor step named in plan §7.1 M1 (after the spine's L1–L5 land), and
re-stamp ``SOURCE_SHA`` / ``SOURCE_SHA256`` in the same commit.
"""
