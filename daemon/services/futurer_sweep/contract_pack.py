"""The VENDORED CONTRACT PACK — pure data, STDLIB ONLY, no daemon imports.

The spine's report contract does not exist in this tree (the learning-engine
branch is unmerged).  A provider that renders against a contract nobody can
read is a provider that rots silently, so the contract is VENDORED here:
the spine's own bytes (in :mod:`daemon.services.futurer_sweep._vendor`) plus
the facts this provider is graded against.

WHAT IS VENDORED
----------------

* ``SPINE_ORDER`` — the eight spine section ids, in the spine's FIXED order;
* ``RIDING_BLOCK_IDS`` — the five riding-block ids, in the spine's order;
* ``VALUE_FIELDS`` — the four fields of a value block;
* ``RENDER_SIGNATURE`` — the keyword-only parameters of the spine's
  ``render()``;
* ``SOURCE_SHA`` — the spine commit the facts were taken from;
* ``SOURCE_SHA256`` — the content digest of the vendored facts (see below);
* ``VENDORED_FIXTURE`` — the two branch blobs and their sha256.

``SOURCE_SHA256`` IS NOT THE COMMIT'S DIGEST.  It is the sha256 of the
CANONICAL JSON of the vendored facts::

    {"RIDING_BLOCK_IDS": [...], "SPINE_ORDER": [...], "VALUE_FIELDS": [...]}

so a change to any vendored fact is detectable WITHOUT git, WITHOUT the
ref and WITHOUT the network — the same hermetic guarantee the M1a
PACK-INTEGRITY leg gives the fixture bytes themselves.

THE SELF-REFERENCE GUARD (plan §7.1 M1)
----------------------------------------

``RIDING_BLOCK_IDS`` MUST NOT contain this provider's own ``BLOCK_ID``.
After the spine merges, ``futurer-sweep`` becomes a SPINE-owned block and
the provider registers ITSELF by id (plan §2.2 T4).  If the vendored list
carried the provider's own id, the M2 guard ("refuse a block id the pack
lacks") would invert and the provider would refuse to emit its own block.
The guard is a test: ``assert BLOCK_ID not in RIDING_BLOCK_IDS``.

PURE DATA, STDLIB ONLY
----------------------

No daemon import, no DB, no network, no filesystem WRITE.  Reading the
vendored fixture bytes is a stdlib ``pathlib`` read relative to THIS
module — the bytes are shipped IN the package, so the read is hermetic.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

__all__ = [
    "BLOCK_ID",
    "FIXTURE_BLOBS",
    "RENDER_SIGNATURE",
    "RIDING_BLOCK_IDS",
    "SOURCE_SHA",
    "SOURCE_SHA256",
    "SPINE_ORDER",
    "VALUE_FIELDS",
    "VENDORED_FIXTURE",
    "canonical_json",
    "fixture_bytes",
    "fixture_path",
    "fixture_sha256",
    "vendored_facts",
    "vendored_facts_sha256",
]


#: THIS provider's own riding-block id.  The spine resolves it BY STRING at
#: render time (``get_riding_block("futurer-sweep")``); the spine NEVER
#: imports the provider.
BLOCK_ID = "futurer-sweep"

#: The spine commit the vendored facts and bytes were taken from.
SOURCE_SHA = "921dad1533fc9a270eb34a333c6d8a2529be9776"

#: The spine's EIGHT spine sections, in the FIXED order (D2.1).
SPINE_ORDER: tuple[str, ...] = (
    "dark-switch-registry",
    "census-accuracy",
    "mandated-signals",
    "lane-hours-and-tokens",
    "false-dark-labels",
    "consolidation-map",
    "posture-line",
    "proposed-actions",
)

#: The spine's FIVE riding blocks, in order (D2.1).
#:
#: ⚠️ THE PROVIDER'S OWN ``BLOCK_ID`` IS DELIBERATELY ABSENT — the
#: self-reference guard above.  The spine adds it in leg L1 when it merges.
RIDING_BLOCK_IDS: tuple[str, ...] = (
    "threshold-publish",
    "six-budget-table",
    "carrier-enum",
    "d-by-proof-labels",
    "seven-slots-and-cut-list",
)

#: The four fields of a value block (D5.3).
VALUE_FIELDS: tuple[str, ...] = ("value", "method", "coverage", "timestamp")

#: The keyword-only parameters of the spine's ``render()``.
RENDER_SIGNATURE: tuple[str, ...] = (
    "posture",
    "source_per_signal",
    "sections",
    "staleness",
    "capture_admission",
    "labels_block",
    "riding_block_content",
    "proposed_actions",
    "timestamp",
)

#: The two branch blobs this pack depends on: repo path -> sha256 of the
#: vendored bytes.  BOTH are watched (M1's scope is both blobs) so a
#: secret-pattern change in ``value_shape.py`` cannot pass silently.
VENDORED_FIXTURE: dict[str, str] = {
    "daemon/services/learning_engine/report_schema.py": (
        "0002cca49b132372072bbe98b9797da34f3c9d6068e6ab6418c2e04b713f12f3"
    ),
    "daemon/services/learning_engine/value_shape.py": (
        "d9a0a84a4d1cdf829859f7f5042ea418be1a91eb29d95288cbebfe5b3be1f3d9"
    ),
}

#: The vendored fixture files, relative to this module's package directory.
#: The ``.txt`` suffix keeps the bytes OUT of the import namespace — the
#: blobs are DATA here, not importable modules.
FIXTURE_BLOBS: dict[str, str] = {
    "daemon/services/learning_engine/report_schema.py": "report_schema.py.txt",
    "daemon/services/learning_engine/value_shape.py": "value_shape.py.txt",
}

_VENDOR_DIR = Path(__file__).resolve().parent / "_vendor"


def canonical_json(value: Any) -> str:
    """The canonical JSON form used for every digest in this package.

    Sorted keys, no insignificant whitespace, UTF-8 text preserved.  The
    same predicate the digest contract uses everywhere (plan §5.1 D1).
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def vendored_facts() -> dict[str, Any]:
    """The vendored FACTS — the payload ``SOURCE_SHA256`` digests."""
    return {
        "RIDING_BLOCK_IDS": list(RIDING_BLOCK_IDS),
        "SPINE_ORDER": list(SPINE_ORDER),
        "VALUE_FIELDS": list(VALUE_FIELDS),
    }


def vendored_facts_sha256() -> str:
    """The sha256 of the canonical JSON of the vendored facts."""
    return hashlib.sha256(canonical_json(vendored_facts()).encode("utf-8")).hexdigest()


#: The content digest of the vendored facts (see the module docstring).
SOURCE_SHA256 = vendored_facts_sha256()


def fixture_path(repo_path: str) -> Path:
    """The on-disk path of the vendored fixture for ``repo_path``."""
    try:
        name = FIXTURE_BLOBS[repo_path]
    except KeyError as exc:  # pragma: no cover — a programming error
        raise KeyError("no vendored fixture for %r" % repo_path) from exc
    return _VENDOR_DIR / name


def fixture_bytes(repo_path: str) -> bytes:
    """The vendored fixture BYTES for ``repo_path`` — read from the package."""
    return fixture_path(repo_path).read_bytes()


def fixture_sha256(repo_path: str) -> str:
    """The sha256 of the vendored fixture BYTES for ``repo_path``."""
    return hashlib.sha256(fixture_bytes(repo_path)).hexdigest()
