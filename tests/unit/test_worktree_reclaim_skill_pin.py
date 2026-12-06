"""THE PIN on the giter skill's detector citation — the skill TEXT bound to git.

WHY THIS FILE EXISTS
--------------------
The giter skill (``agents/giter/skills-template/worktree-reclaim.md``) tells
its reader HOW to invoke the in-flight disk detector: through the fail-closed
envelope wrapper, which verifies a PINNED GIT OBJECT (a commit) and the
BLOB SHA256 that commit carries BEFORE it executes anything.

Until this file existed, NOTHING pinned that citation.  The wrapper's own
constants were pinned by the wrapper test, but the SKILL TEXT was free to
drift — and it DID: the section cited a blob sha256 that no longer matched
the commit the wrapper pins, and it named NO COMMIT AT ALL, so a reader
could not even re-derive which object the digest was supposed to belong to.
A stale digest in a skill is not a cosmetic defect: it is a reader being
told "this file is verified against this object" when the object is not the
one the reader will get.

THE BINDING (and the parse it rests on)
----------------------------------------
The source of truth is the SKILL TEXT.  This module deliberately does NOT
hardcode the commit or the digest: copying the wrapper's constants here
would re-create the second source of truth that let the citation rot.  Both
values are PARSED out of the skill text and then PROVEN against the local
git object database.

THE PARSE (the two steps, in order):

  1. SCOPE — the ``## Detector invocation`` section.  The section is taken
     exactly as the sibling census-contract test takes it:
     ``text.split("## Detector invocation", 1)[1].split("\\n## ", 1)[0]``.
     Scoping to the section keeps the many hex strings elsewhere in the
     skill (the reference-run section is full of them) out of reach.

  2. THE CITATION PARAGRAPH — within that section, the ONE line that
     mentions ``blob sha256``.  The line must be unique; if a revision
     splits or duplicates the citation, this fails loudly instead of
     guessing which copy is authoritative.

  3. THE VALUES — inside the citation paragraph, a commit is a standalone
     40-hex token and a blob digest is a standalone 64-hex token
     (look-around guards, so a 40-hex run embedded in a longer hex token
     is not read as a commit).  Each must appear EXACTLY ONCE: two commits
     or two digests would make "the digest named in the skill" ambiguous,
     which is exactly the ambiguity this file exists to remove.

THE CLAIMS
----------
  1. the citation paragraph names EXACTLY ONE commit;
  2. it names EXACTLY ONE blob sha256;
  3. the named commit is a real commit object IN THIS REPOSITORY's history
     (an ancestor of HEAD — a sha that resolves nowhere is not a pin);
  4. the named commit CARRIES the detector path
     (``git cat-file -e <commit>:<path>``);
  5. the detector blob AT that commit hashes to the digest the skill names
     (``sha256(git show <commit>:<path>)``) — the same computation the
     envelope wrapper itself performs before it executes anything;
  6. CROSS-CHECK: the pair the skill cites is the pair the wrapper's LIVE
     defaults name.  This is a CROSS-CHECK, not the binding — the binding
     above is entirely skill-text-driven, proven against git.  It is here
     because claims 1-5 alone would still let the skill drift away from
     the wrapper the moment the wrapper is re-pinned: the skill would stay
     self-consistent, and self-consistent is exactly what the stale
     citation was.  The wrapper's defaults are READ AT RUNTIME from the
     wrapper file; no wrapper constant is copied into this module.

LOCAL GIT OBJECTS ONLY — no network, no database, no credentials, no
subprocess beyond ``git`` read commands against the local object db.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL = REPO_ROOT / "agents" / "giter" / "skills-template" / "worktree-reclaim.md"
WRAPPER = REPO_ROOT / "scripts" / "maintenance" / "run_disk_inflight_detector.sh"

#: The detector's path INSIDE the repository — the file the pin is about.
#: (The COMMIT and the DIGEST are NOT constants here: they are read out of
#: the skill text and proven against the git object db.)
DETECTOR_PATH = "scripts/maintenance/disk_inflight_detector.py"

#: A standalone 40-hex token (a commit sha).  The look-arounds keep a
#: 40-hex run that is part of a LONGER hex token from being read as a
#: commit — that is what makes "exactly one" a meaningful count.
_COMMIT_RE = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{40}(?![0-9A-Za-z])")
#: A standalone 64-hex token (a blob sha256).
_DIGEST_RE = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{64}(?![0-9A-Za-z])")

#: The wrapper's LIVE pin defaults, read at runtime (never copied here).
_WRAPPER_COMMIT_RE = re.compile(r"ENSEMBLE_PINNED_COMMIT_SHA:?=\s*([0-9a-f]{40})")
_WRAPPER_BLOB_RE = re.compile(r"ENSEMBLE_PINNED_BLOB_SHA256:?=\s*([0-9a-f]{64})")

#: The marker that identifies the citation paragraph inside the section.
CITATION_MARKER = "blob sha256"


# ─────────────────────────────────────────────────────────────────────────────
# helpers — all git access is local, and runs with cwd=REPO_ROOT
# ─────────────────────────────────────────────────────────────────────────────

def _git(*args: str) -> subprocess.CompletedProcess:
    """Run a read-only git command with cwd=REPO_ROOT (bytes, not text).

    BYTES, not text: the blob digest is computed over the RAW bytes of the
    object, and a text-mode pipe would silently normalise newlines and
    hash something the wrapper never hashed.
    """
    return subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        timeout=120,
    )


def _detector_section() -> str:
    """The ``## Detector invocation`` section of the giter skill."""
    text = SKILL.read_text(encoding="utf-8")
    assert "## Detector invocation" in text, (
        "the giter skill must carry a '## Detector invocation' section — the "
        "detector citation has nowhere to live without it"
    )
    return text.split("## Detector invocation", 1)[1].split("\n## ", 1)[0]


def _citation_paragraph() -> str:
    """THE CITATION PARAGRAPH — the one line that names the pinned digest."""
    section = _detector_section()
    lines = [ln for ln in section.splitlines() if CITATION_MARKER in ln]
    assert len(lines) == 1, (
        "the Detector invocation section must carry EXACTLY ONE line naming "
        "the pinned blob sha256 (found %d) — an ambiguous citation cannot be "
        "pinned, and a missing one is the defect this file exists to catch"
        % len(lines)
    )
    return lines[0]


def _named_commit() -> str:
    """The commit named in the skill's citation paragraph."""
    found = _COMMIT_RE.findall(_citation_paragraph())
    assert len(found) == 1, (
        "the giter skill's detector citation must name EXACTLY ONE commit sha "
        "(found %d) — a citation with no commit names no object, so its "
        "digest cannot be re-derived or checked" % len(found)
    )
    return found[0]


def _named_digest() -> str:
    """The blob sha256 named in the skill's citation paragraph."""
    found = _DIGEST_RE.findall(_citation_paragraph())
    assert len(found) == 1, (
        "the giter skill's detector citation must name EXACTLY ONE blob "
        "sha256 (found %d)" % len(found)
    )
    return found[0]


def _wrapper_pin() -> tuple[str, str]:
    """The wrapper's LIVE pin defaults, read from the wrapper file."""
    text = WRAPPER.read_text(encoding="utf-8")
    commit = _WRAPPER_COMMIT_RE.search(text)
    digest = _WRAPPER_BLOB_RE.search(text)
    assert commit is not None and digest is not None, (
        "could not read the wrapper's live pin defaults out of %s — if the "
        "wrapper's pin format changed, the cross-check below must be "
        "re-pointed at it (a silent skip here would leave the skill free to "
        "drift away from the wrapper again)" % WRAPPER.name
    )
    return commit.group(1), digest.group(1)


# ─────────────────────────────────────────────────────────────────────────────
# the claims
# ─────────────────────────────────────────────────────────────────────────────

def test_the_citation_names_exactly_one_commit():
    """CLAIM 1 — the citation paragraph names ONE commit.

    Without a named commit the digest is a free-floating hex string: the
    reader cannot tell which object it belongs to, and nothing can check
    it.  This is the shape the stale citation had (a digest, no commit).
    """
    assert _named_commit()


def test_the_citation_names_exactly_one_blob_digest():
    """CLAIM 2 — the citation paragraph names ONE blob sha256."""
    assert _named_digest()


def test_the_named_commit_is_a_commit_object_in_this_repository():
    """CLAIM 3 — the named commit resolves, in THIS repository, as a commit.

    Two gates: the object must EXIST and be of type ``commit`` (a sha that
    resolves nowhere, or to a tree, is not a pin), and it must be an
    ANCESTOR of HEAD (an object that exists in the object db but is not in
    our history would let the skill cite a foreign object).
    """
    commit = _named_commit()
    probe = _git("cat-file", "-t", commit)
    assert probe.returncode == 0 and probe.stdout.decode().strip() == "commit", (
        "the commit named in the giter skill (%s) is not a commit object in "
        "this repository (git cat-file -t: rc=%s, out=%r)"
        % (commit, probe.returncode, probe.stdout.decode().strip())
    )
    ancestry = _git("merge-base", "--is-ancestor", commit, "HEAD")
    assert ancestry.returncode == 0, (
        "the commit named in the giter skill (%s) is not an ancestor of HEAD "
        "— it must be reachable in this repository's history" % commit
    )


def test_the_named_commit_carries_the_detector_path():
    """CLAIM 4 — the named commit CARRIES the detector file.

    The wrapper's own guard (b) is exactly this: the pinned commit must
    carry the pinned path, or the envelope refuses before executing.
    """
    commit = _named_commit()
    probe = _git("cat-file", "-e", "%s:%s" % (commit, DETECTOR_PATH))
    assert probe.returncode == 0, (
        "the commit named in the giter skill (%s) does not carry %s — the "
        "wrapper's own guard (b) refuses that combination, so the skill "
        "must not cite it" % (commit, DETECTOR_PATH)
    )


def test_the_named_digest_is_the_detector_blob_at_the_named_commit():
    """CLAIM 5 — the cited digest IS the detector blob AT the cited commit.

    This is the binding itself, and it is the same computation the
    envelope wrapper performs before it executes anything:
    ``sha256(git show <commit>:<path>)``.  A digest that is stale, or that
    belongs to some other file, or to some other commit, goes RED here.
    """
    commit = _named_commit()
    digest = _named_digest()
    blob = _git("show", "%s:%s" % (commit, DETECTOR_PATH))
    assert blob.returncode == 0, (
        "could not read %s at the commit named in the giter skill (%s)"
        % (DETECTOR_PATH, commit)
    )
    actual = hashlib.sha256(blob.stdout).hexdigest()
    assert actual == digest, (
        "the giter skill cites blob sha256 %s, but the detector blob at the "
        "commit it names (%s) hashes to %s — the citation is STALE"
        % (digest, commit, actual)
    )


def test_the_cited_pair_is_the_wrappers_live_pin():
    """CLAIM 6 — CROSS-CHECK: the skill cites the pair the wrapper pins.

    The binding above (claims 1-5) proves the skill is self-consistent
    with git.  Self-consistent is NOT the same as correct: when the
    wrapper is re-pinned, a skill that still cites the old commit stays
    GREEN under claims 1-5 while telling its reader the wrong object is
    verified.  That is precisely how the citation went stale the first
    time, so the pair is checked against the wrapper's LIVE defaults —
    read at runtime, never copied into this module.
    """
    commit = _named_commit()
    digest = _named_digest()
    wrapper_commit, wrapper_digest = _wrapper_pin()
    assert commit == wrapper_commit, (
        "the giter skill cites commit %s, but the envelope wrapper pins %s — "
        "re-pin the skill's citation to the wrapper's commit"
        % (commit, wrapper_commit)
    )
    assert digest == wrapper_digest, (
        "the giter skill cites blob sha256 %s, but the envelope wrapper pins "
        "%s — re-pin the skill's citation to the wrapper's blob digest"
        % (digest, wrapper_digest)
    )
