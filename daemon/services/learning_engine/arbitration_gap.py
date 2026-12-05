"""The ARBITRATION GAP, named with a re-runnable proof of absence (P4 T4.6).

PURE DATA MODULE — dormant, import-time-side-effect-free. It touches no
DB, no network and no filesystem at import time; the two verifiers
(``verify_absence``, ``verify_second_instance``) read the tree the
caller names, ONLY when called.

WHAT THIS MODULE RECORDS (T4.6)
===============================
* the FOUR carriers — imported from ``headline.CARRIERS``, never
  duplicated;
* the two independent injections of ``plane_workspace_discipline``
  (allowlist member + shed order) with their file:line evidence;
* the PROOF OF ABSENCE as a re-runnable checker: the five-file set (the
  plan's NAMED set — D4.11/G4.8, CORRECTED 2026-12-05), the two grep
  patterns verbatim, and the recorded outputs at the plan's base commit
  and at HEAD. The binding assertion is SHAPE — no CODE token in the
  named set matches either pattern; the two recorded hits live in a
  docstring and a comment, and a comment or a string is not code
  (``tokenize`` classifies them);
* the SECOND instance (``source-01-never-read-the-checkout``) with its
  in-tree verification result — RELAYED, because the tree carries no
  hit.

THE MODULE CARRIES THE PLAN'S NAMED SET: D4.11/G4.8 name the five
files so the gate is deterministic, and this module's set is that set —
a count over an unnamed set is not verifiable.
"""

from __future__ import annotations

import io
import pathlib
import tokenize
from typing import Any

from .headline import CARRIERS, DOUBLE_INJECTION_FACT, SECOND_INSTANCE as _HEADLINE_SECOND_INSTANCE

__all__ = [
    "CARRIERS",
    "ARBITRATION_FILE_SET",
    "HASH_ABSENCE_FILE",
    "HASH_ABSENCE_PATTERN",
    "GAP_PATTERN",
    "RECORDED_OUTPUTS",
    "DOUBLE_INJECTION_EVIDENCE",
    "SECOND_INSTANCE",
    "pattern_alternatives",
    "matching_lines",
    "code_token_hits",
    "classify_hits",
    "verify_absence",
    "verify_second_instance",
]

#: The FOUR carriers — the same objects ``headline`` carries (identity,
#: not a copy: one table, one population). Bound by the import above.

#: The five files the proof of absence covers — the plan's NAMED set
#: (D4.11 and G4.8, both "CORRECTED 2026-12-05"). The plan names them
#: so the gate is deterministic; the module carries the SAME set, so a
#: count over an unnamed set never happens.
#:
#: NOTE (plan, 2026-12-05): an earlier same-day correction to "ONE
#: hit" was WITHDRAWN — it ran the grep over a set that omitted
#: ``pok_injection.py``; the TWO hits stand over this named set.
ARBITRATION_FILE_SET: tuple[str, ...] = (
    "daemon/services/context_messages.py",
    "daemon/services/context_block.py",
    "daemon/services/joined_room_context.py",
    "daemon/services/pok_context.py",
    "daemon/services/pok_injection.py",
)

#: The single file the content-hash absence is claimed over (G2.11's
#: headline proof).
HASH_ABSENCE_FILE: str = "daemon/services/context_messages.py"

#: The two grep patterns, VERBATIM (BRE alternation, as recorded) — the
#: pack runs them exactly as written.
HASH_ABSENCE_PATTERN: str = r"hashlib\|sha256"
GAP_PATTERN: str = r"arbitrat\|precedence"

#: Token kinds that are NOT code. A hit inside one of these is prose,
#: and the proof of absence binds on code only.
_CODE_TOKEN_EXCLUDED_KINDS: tuple[str, ...] = (
    "COMMENT",
    "STRING",
    "NL",
    "NEWLINE",
    "INDENT",
    "DEDENT",
    "ENCODING",
    "ENDMARKER",
    "FSTRING_START",
    "FSTRING_MIDDLE",
    "FSTRING_END",
)

#: The recorded outputs (re-measured 2026-12-05 against the plan's
#: NAMED five). Every commit here is IMMUTABLE history, so a recorded
#: command reproduces its recorded count deterministically — the live
#: working tree is deliberately NOT the recorded reference (parallel
#: lanes edit it).
#:
#: The gap hits are TWO, both NON-LOGIC: ``context_messages.py:963``
#: (a docstring line about truncation precedence — the tokenize
#: classification is ``STRING``) and ``pok_injection.py:501`` (a
#: comment about fusion ranking WITHIN one view — the classification is
#: ``COMMENT``). IDENTICAL at the base commit and at both HEAD commits.
RECORDED_OUTPUTS: dict[str, Any] = {
    "measured_at": "2026-12-05",
    "base_commit": "4bf02c122a901333321b704fd7abe1b8ebcfac0b",
    "head_commit": "69e387c40c2c3fc57d9a8945ead46e3ea62f049c",
    "plan_cited_head_commit": "856e9944fca5e8849db7b8b3cdd8bdda8041ef5d",
    "commands": (
        "grep -c 'hashlib\\|sha256' daemon/services/context_messages.py",
        "grep -n 'arbitrat\\|precedence' daemon/services/context_messages.py "
        "daemon/services/context_block.py daemon/services/joined_room_context.py "
        "daemon/services/pok_context.py daemon/services/pok_injection.py",
    ),
    "hashlib_matching_lines": {"base": 0, "head": 0, "plan_cited_head": 0},
    "gap_hit_lines_by_file": {
        "daemon/services/context_messages.py": [963],
        "daemon/services/context_block.py": [],
        "daemon/services/joined_room_context.py": [],
        "daemon/services/pok_context.py": [],
        "daemon/services/pok_injection.py": [501],
    },
    "gap_hit_count": 2,
    "gap_hit_classifications": {
        "daemon/services/context_messages.py": "string (a docstring line)",
        "daemon/services/pok_injection.py": "comment (fusion ranking WITHIN one view)",
    },
    "shape_claim": (
        "both hits are comment/string tokens — NO code token in the named five "
        "matches either pattern (the binding G4.8 assertion; a THIRD hit, or "
        "either hit becoming code, flips the gate RED)"
    ),
}

#: The double injection of ``plane_workspace_discipline`` — the SAME key
#: is a member of the metadata allowlist AND of the shed priority, so it
#: is DESIGNED to reach one turn twice.
DOUBLE_INJECTION_EVIDENCE: dict[str, Any] = {
    "key": "plane_workspace_discipline",
    "allowlist_decl": "daemon/services/context_messages.py:1159-1173 (POK_METADATA_ALLOWLIST)",
    "member_line": 1162,
    "shed_order_decl": "daemon/services/context_messages.py:1179 (_POK_METADATA_SHED_PRIORITY)",
    "shed_order_line": 1187,
    "statement": DOUBLE_INJECTION_FACT,
}

#: The SECOND instance of the gap. The claim is RELAYED (it names a POK
#: slug duplicated into skill bodies; the slug is not verifiable in this
#: tree), and the in-tree verification is recorded beside it.
SECOND_INSTANCE: dict[str, Any] = {
    "id": "source-01-never-read-the-checkout",
    "status": "RELAYED — no in-tree hit at worktree HEAD 856e9944f",
    "claim": _HEADLINE_SECOND_INSTANCE,
    "verification_command": "grep -rn 'source-01-never-read-the-checkout' agents/",
    "verification_result": "0 hits (agents/ scanned recursively, 2026-12-04)",
    "label_rule": (
        "a claim that cannot be measured in the tree is labelled RELAYED and is "
        "never presented as a measurement"
    ),
}


def pattern_alternatives(pattern: str) -> tuple[str, ...]:
    """The pattern's literal alternatives (BRE ``\\|`` split)."""
    return tuple(pattern.split(r"\|"))


def matching_lines(text: str, pattern: str) -> list[int]:
    """1-based numbers of the lines matching the pattern.

    Substring semantics over the pattern's alternatives — the same
    lines ``grep -n`` lists for these recorded patterns.
    """
    alternatives = pattern_alternatives(pattern)
    hits: list[int] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if any(alt in line for alt in alternatives):
            hits.append(number)
    return hits


def classify_hits(text: str, pattern: str) -> list[dict[str, str]]:
    """Classify every matching token as code, comment or string.

    The tokenize-based shape checker: a hit in a COMMENT or a
    string-ish token is prose; only a CODE-token hit breaks the proof
    of absence.
    """
    alternatives = pattern_alternatives(pattern)
    classified: list[dict[str, str]] = []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        kind = tokenize.tok_name[tok.type]
        if kind in ("NL", "NEWLINE", "INDENT", "DEDENT", "ENCODING", "ENDMARKER"):
            continue
        if kind not in _CODE_TOKEN_EXCLUDED_KINDS and any(
            alt in tok.string for alt in alternatives
        ):
            classified.append({"line": str(tok.start[0]), "token": tok.string, "kind": "code"})
        elif kind == "COMMENT" and any(alt in tok.string for alt in alternatives):
            classified.append({"line": str(tok.start[0]), "token": tok.string, "kind": "comment"})
        elif kind in ("STRING", "FSTRING_MIDDLE") and any(
            alt in tok.string for alt in alternatives
        ):
            classified.append({"line": str(tok.start[0]), "token": tok.string, "kind": "string"})
    return classified


def code_token_hits(text: str, pattern: str) -> list[dict[str, str]]:
    """Only the CODE-token hits — the shape the proof of absence binds on."""
    return [hit for hit in classify_hits(text, pattern) if hit["kind"] == "code"]


def verify_absence(tree_root: Any) -> dict[str, Any]:
    """Re-run the proof of absence against a tree root (call-time only).

    Returns, per file, the raw matching lines for both patterns and the
    code-token hits; the caller compares the raw counts against
    ``RECORDED_OUTPUTS`` and asserts the code-token hits are empty.
    """
    root = pathlib.Path(tree_root)
    per_file: dict[str, Any] = {}
    code_hits_total = 0
    for rel in ARBITRATION_FILE_SET:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        entry: dict[str, Any] = {
            "hashlib_lines": matching_lines(text, HASH_ABSENCE_PATTERN),
            "gap_lines": matching_lines(text, GAP_PATTERN),
            "gap_code_token_hits": code_token_hits(text, GAP_PATTERN),
        }
        code_hits_total += len(entry["gap_code_token_hits"])
        per_file[rel] = entry
    cm_text = (root / HASH_ABSENCE_FILE).read_text(encoding="utf-8")
    hash_code_hits = code_token_hits(cm_text, HASH_ABSENCE_PATTERN)
    code_hits_total += len(hash_code_hits)
    return {
        "per_file": per_file,
        "hash_code_token_hits": hash_code_hits,
        "code_token_hits_total": code_hits_total,
        "shape_holds": code_hits_total == 0,
    }


def verify_second_instance(tree_root: Any) -> list[str]:
    """Scan ``agents/`` under the root for the second instance's slug.

    Returns the relative paths of hits — an empty list means the claim
    stays RELAYED (nothing in the tree carries it).
    """
    root = pathlib.Path(tree_root)
    if not (root / "agents").is_dir():
        return []
    hits: list[str] = []
    needle = SECOND_INSTANCE["id"]
    for path in sorted((root / "agents").rglob("*")):
        if not path.is_file():
            continue
        try:
            if needle in path.read_text(encoding="utf-8", errors="replace"):
                hits.append(str(path.relative_to(root)))
        except OSError:
            continue
    return hits

if __name__ == "__main__":  # pragma: no cover - a pure data module, never a script
    import sys
    print("usage: import daemon.services.learning_engine — a pure data module, not a script", file=sys.stderr); sys.exit(2)
