"""The (g) provenance pin — the ``journal_splice.py`` sha the upgrade guard records.

The hand-back's (g) guard pins the file that DECIDES whether a row lands
(``journal_splice.py`` — the C4 fence + the ceremony-scoped waiver), and it
records that file's sha256 in the arm row's provenance
(``journal_splice.py_sha256=``). Until now NO test asserted that recorded
value against the file on disk: a silent rewrite of the fence file would
change every recorded provenance with nothing red.

``RECORDED_JS_SHA`` is the LANE TIP's sha (this lane's tip is 52 commits
behind ``origin/latest`` — 0.32.139 — and the giter re-syncs at the cut), so
this pin is a deliberate TRIPWIRE: it MUST be re-derived (and re-recorded)
when the tip is re-synced. It is not a frozen constant forever.

Receipt (counts, tree sha): ``.agents/tester/RESULTS/2026-12-23-satellites-roll-repair-cycle4.md``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

#: The sha256 of ``scripts/upgrade/journal_splice.py`` as recorded by the (g)
#: provenance guard — the LANE TIP's value (see the module docstring).
RECORDED_JS_SHA = "cb2c4b12384912b0e35cb3efb406bd7e6f3773db067db6dc852a3a1879f8e838"


def test_the_recorded_journal_splice_sha_matches_the_file_on_disk():
    """(g) The recorded provenance sha == the fence file's actual sha256.

    The guard records ``journal_splice.py_sha256=`` in the arm row so a reader
    can tell WHICH fence version produced the row. Nothing asserted that the
    recorded value still described the file: a silent rewrite of the fence
    would change every recorded provenance with nothing red.
    """
    target = ROOT / "scripts/upgrade/journal_splice.py"
    assert target.is_file(), target
    actual = hashlib.sha256(target.read_bytes()).hexdigest()
    assert actual == RECORDED_JS_SHA, (
        "the recorded (g) provenance sha no longer describes the fence file: "
        f"recorded={RECORDED_JS_SHA} actual={actual} — the fence was rewritten, "
        "so every recorded provenance must be re-derived (and the row's "
        "disclosure re-audited)"
    )
