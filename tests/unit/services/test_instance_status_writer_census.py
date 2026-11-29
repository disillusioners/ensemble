"""Seam E / E-1 — instance-status writer census pin (AC-E12)."""

from __future__ import annotations

import pathlib
import re

_ROOT = pathlib.Path(__file__).resolve().parents[3]
_DAEMON = _ROOT / "daemon"


def _collect():
    writers = []
    dead = []
    reads = []
    for p in _DAEMON.rglob("*.py"):
        rel = p.relative_to(_ROOT).as_posix()
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if "InstanceStatus.ERROR" not in line:
                continue
            s = line.strip()
            if rel == "daemon/manager.py" and 17125 <= i <= 17145:
                dead.append((rel, i, s))
            elif re.search(r"status\s*=\s*InstanceStatus\.ERROR", s):
                writers.append((rel, i, s))
            else:
                reads.append((rel, i, s))
    return writers, dead, reads


def test_every_reference_classified():
    writers, dead, reads = _collect()
    total = len(writers) + len(dead) + len(reads)
    # sanity: at least the known refs
    assert total >= 60
    # exact counts pin the census
    assert len(writers) == 5, len(writers)
    assert len(dead) == 1, len(dead)


def test_dead_writer_not_relied_upon():
    # lane's touched files must not cite the dead site as idempotency partner
    for rel in ("daemon/services/error_reporting.py",):
        text = (_ROOT / rel).read_text()
        assert "update_instance" not in text
        assert "1713" not in text


def test_no_unclassified_assignment_shape():
    # A new unconditional writer would add to writers count
    writers, dead, reads = _collect()
    assert len(writers) == 5
