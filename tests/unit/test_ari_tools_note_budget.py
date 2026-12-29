"""Budget + doctrine pins for ``agents/ari/tools_note.md`` (btcost M2).

The file is the single biggest prompt block in the fleet — injected into
EVERY ari instance's system prompt as the ``tools`` section, re-paid on
every LLM call. It was compressed 2026-12-21 (49,776 -> 30,001 chars,
12,370 -> 7,566 cl100k tokens): per-tool HOW-TO moved onto the on-demand
``tool_help()`` surface, cross-tool doctrine and gotchas kept.

What this file pins:

1. THE SIZE BUDGET, named and measured. A budget that lives only in prose
   cannot be breached loudly; these caps make a silent re-bloat a RED run.
   The caps carry headroom over the compressed value (a small edit is
   fine) and sit far below the pre-compression 12,370 tokens (a revert is
   not).
2. EVERY SAFETY / DOCTRINE ITEM that must survive compression, asserted as
   DISTINCTIVE SUBSTRINGS (not whole blocks):
   - the mission decision rule (also pinned by
     ``tests/unit/tools/test_mission_watch_prompts.py``),
   - the credential line and the view_write passcode material,
   - the protected-target rules and their refusal tokens,
   - the actor-claim contract (``test_persona_neutrality`` allowlists the
     lore tokens for this FILE only because of that line),
   - the stage-tree ceremony line, the ari-voice notify amendment, the
     provenance-gated restart lane, the nonce ceremony.
3. THE BASELINE FENCE: ``agents/.prompt-artifacts.sha256`` pins this
   file's bytes at the row whose INDEX is derived at runtime from the
   derived versioned-artifact path set (sorted the way the baseline is
   sorted) -- never a hand-pinned number; the row moved 32 -> 44 -> 60
   across two hand re-pins, which is the proof those were never a stable
   contract. The paths stay sorted
   (``test_stage_tree_lifecycle_docs`` pins the row too; this is the
   local, self-contained copy so a drift fails next to the file it
   guards).

MUTATION PROOF (run 2026-12-21 against TEMP copies of the file + baseline;
each leg planted, the matching assertions read, then restored
byte-identically with the live file's sha256 re-checked afterwards):

  leg | planted mutation                                  | result
  ----+---------------------------------------------------+----------------------
  a   | append ~6.7k chars of filler prose                | RED: char budget,
      |                                                   | cl100k budget, baseline
  b   | replace the credential sentence                   | RED: credential-line
      |                                                   | (passcode pin: GREEN)
  c   | strip the protected-target refusal tokens + cap   | RED: protected-refusal,
      |                                                   | provenance-refusal,
      |                                                   | protected-budget
  d   | replace the actor-claim heading + contract line   | RED: actor-claim,
      |                                                   | actor-is-claim
  e   | zero the row-32 digest in the baseline            | RED: baseline row
      |                                                   | (row 32 position: GREEN,
      |                                                   | sorted: GREEN)
  f   | restore everything                                | GREEN (all of the above)

Each leg trips its OWN assertion and leaves the unrelated pins green, so
the legs are not all riding the baseline fence. The live file is never
left modified (the final sha256 matches the committed bytes).
"""

from __future__ import annotations

import hashlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ARI_TOOLS_NOTE = REPO_ROOT / "agents" / "ari" / "tools_note.md"
PROMPT_BASELINE = REPO_ROOT / "agents" / ".prompt-artifacts.sha256"
BASELINE_ENTRY = "agents/ari/tools_note.md"

BASELINE_PROP_PATH = REPO_ROOT / "tests" / "unit" / "_prompt_artifact_baseline_prop.py"

_BASELINE_PROP_MODULE = None
_BASELINE_PROP_ERROR = None


def _baseline_prop():
    """Load the shared helper BY FILE PATH, REGISTERED in sys.modules.

    REGISTRATION-RATIONALE-POINTER: the true reason for registering THIS helper
    in sys.modules is stated ONCE, in tests/unit/_prompt_artifact_baseline_prop.py
    (the REGISTRATION-RATIONALE-CANONICAL block in that file's module docstring).
    Do not restate it here: a copy is how the false version spread.
    """
    global _BASELINE_PROP_MODULE, _BASELINE_PROP_ERROR
    if _BASELINE_PROP_MODULE is not None:
        return _BASELINE_PROP_MODULE
    try:
        spec = importlib.util.spec_from_file_location(
            "_prompt_artifact_baseline_prop_under_test", BASELINE_PROP_PATH
        )
        assert spec is not None and spec.loader is not None, (
            f"cannot load the baseline property helper at {BASELINE_PROP_PATH}"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _BASELINE_PROP_MODULE = module
        return module
    except Exception as exc:  # merge-order guard
        _BASELINE_PROP_ERROR = exc
        raise


try:
    _BASELINE_PROP = _baseline_prop()
    BASELINE_MUTATION_CASES = tuple(_BASELINE_PROP.MUTATION_CASES)
except Exception as exc:  # pragma: no cover - merge-order guard
    _BASELINE_PROP = None
    BASELINE_MUTATION_CASES = ()
    _BASELINE_PROP_ERROR = exc


def _require_baseline_prop():
    if _BASELINE_PROP is None:
        raise AssertionError(
            "tests/unit/_prompt_artifact_baseline_prop.py is not loadable in this "
            "tree - the shared baseline-property helper (module bpp-helper) must "
            f"merge BEFORE this branch; loader error: {_BASELINE_PROP_ERROR!r}"
        )
    return _BASELINE_PROP


class _HelperUnavailableCase:
    case_id = "helper-unavailable"
    expected_field = "missing"

    def run(self):
        _require_baseline_prop()
        raise AssertionError("unreachable: the shared helper loaded after all")


BASELINE_MATRIX_CASES = BASELINE_MUTATION_CASES or (_HelperUnavailableCase(),)

# The row position is NO LONGER a hand-pinned literal: it is derived
# at runtime from the derived versioned-artifact path set (sorted the way
# the baseline is sorted). See ``_require_baseline_prop`` below for the
# shared helper that supplies that derived set.

# ── the named size budget ─────────────────────────────────────────────────
# Compressed value 2026-12-21: 30,001 chars / 7,566 cl100k tokens.
# Pre-compression: 49,776 chars / 12,370 cl100k tokens.
# Headroom ~10% over the compressed value; a revert blows BOTH caps.
MAX_CHARS = 33_000
MAX_CL100K_TOKENS = 8_300


def _encoder():
    """The house estimator's encoder (``daemon/loader.py`` cl100k_base)."""
    import tiktoken

    return tiktoken.get_encoding("cl100k_base")


def _read(path: Path | None = None) -> str:
    # Resolve at CALL time (never a default-arg binding) so a test can
    # re-point ARI_TOOLS_NOTE at a mutated copy.
    target = ARI_TOOLS_NOTE if path is None else path
    return target.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Collapse whitespace so a re-wrapped sentence keeps its pin."""
    return re.sub(r"\s+", " ", text)


# ── 1. the size budget ───────────────────────────────────────────────────


def test_tools_note_is_within_the_named_char_budget() -> None:
    size = len(_read())
    assert size <= MAX_CHARS, (
        f"agents/ari/tools_note.md is {size} chars, over the {MAX_CHARS} "
        f"char budget (btcost M2). Per-tool HOW-TO belongs in the tool's "
        f"own doc (tool_help), not in this always-injected block."
    )


def test_tools_note_is_within_the_named_cl100k_budget() -> None:
    tokens = len(_encoder().encode(_read()))
    assert tokens <= MAX_CL100K_TOKENS, (
        f"agents/ari/tools_note.md is {tokens} cl100k tokens, over the "
        f"{MAX_CL100K_TOKENS} token budget (btcost M2) — this block is "
        f"re-paid on EVERY ari LLM call."
    )


# ── 2. the safety / doctrine items that must survive ─────────────────────
#
# Each entry: (label, literal that must be present). The literals are the
# DISTINCTIVE core of each rule, not the whole paragraph, so compressing
# the prose around them keeps the pin valid while deleting the rule REDs.

REQUIRED = [
    # mission decision rule (ALSO pinned by test_mission_watch_prompts)
    ("mission-wait-rule", "wait on MISSIONS, not receipts"),
    ("await-timeout-snapshot", "SNAPSHOT, not an error"),
    ("watch-first-signal", "The FIRST `[JOB_EVENT]` after the watch is the signal"),
    ("watch-echo", "later\nevents on the same mission's other receipts are echoes"),
    # credential hygiene
    ("credential-line", "credentials never\nenter my context"),
    # view_write / board_link passcode material
    ("passcode", "`Passcode`"),
    ("generation", "`Generation`"),
    ("locked", "`Locked`"),
    ("authenticated-url", "`Authenticated URL`"),
    ("refresh-revokes", "mints a NEW passcode and revokes outstanding grants"),
    ("board-link-refresh", "the ONLY recovery after 10 wrong attempts lock the row"),
    ("script-execution", "SCRIPT EXECUTION STAYS ON"),
    # protected targets
    ("protected-targets", "Protected targets (user-facing chat sessions, the leader"),
    ("protected-refusal", "protected-target-confirmation-required"),
    ("provenance-refusal", "no-user-provenance"),
    ("protected-budget", "1 per 24h for protected"),
    # actor-claim contract
    ("actor-claim", "The actor claim"),
    ("actor-is-claim", "The actor is a CLAIM I state, never a\n  derivation from tone"),
    # the ari-only job-gate exemption
    ("gate-exemption", "front-door tier (user-confirmed 2026-10-25)"),
    # stage-tree ceremony
    ("stage-tree-gate", "Stage-Tree Close Gate S1-S6"),
    ("stage-tree-void", "VOID-BY-ABSENCE"),
    ("stage-tree-order", "RECEIPT FIRST, SIDECARS SECOND"),
    ("stage-tree-never", "Never --force, never rm -rf, never git clean"),
    # actor-tool confirmation lanes
    ("upgrade-nonce", "CONFIRM-XXXXXXXX"),
    ("upgrade-ttl", "480min (8h)"),
    ("restart-provenance", "GENUINE-USER PROVENANCE"),
    # notify-user amendment
    ("ari-voice", "ari-voice, 2026-10-25"),
    ("notify-bounds", "6\n  per rolling hour"),
    # self-alarm
    ("self-alarm-floor", "30 minutes or more"),
    ("self-alarm-late", "lateness_cap_seconds"),
    ("self-alarm-board", "promise the board, never an\n  automatic ping"),
    # board
    ("board-global", "ONE GLOBAL\nnamespace"),
    ("board-no-ownership", "No ownership semantics"),
    # memoir
    ("memoir-caps", "12 pins, a 4,000-token zone"),
    ("memoir-k-refused", "is REFUSED, never\n  silently reduced"),
]


@pytest.mark.parametrize("label,literal", REQUIRED, ids=[r[0] for r in REQUIRED])
def test_required_doctrine_survives(label: str, literal: str) -> None:
    content = _flat(_read())
    assert _flat(literal) in content, (
        f"doctrine item '{label}' is GONE from agents/ari/tools_note.md "
        f"(expected substring: {literal!r}). It was compressed away, not "
        f"moved on demand."
    )


def test_no_markdown_link_tokens() -> None:
    """A bare ``*.md`` token in tools_note is a pointer into the repo tree
    the model cannot follow from the prompt; the on-demand surfaces are
    named as TOOLS (tool_help, skill_view, ...), never as file paths."""
    hits = re.findall(r"[A-Za-z0-9_./-]+\.md\b", _read())
    assert not hits, f"tools_note carries bare .md path token(s): {sorted(set(hits))}"


def test_no_code_fences() -> None:
    """Fenced blocks were the per-tool HOW-TO payloads; a new fence means
    how-to is creeping back into the always-injected block."""
    fences = [ln for ln in _read().splitlines() if ln.startswith("```")]
    assert not fences, f"tools_note carries {len(fences)} code fence(s) again"


# ── 3. the baseline fence ────────────────────────────────────────────────


def test_baseline_row_pins_the_current_bytes() -> None:
    rows = PROMPT_BASELINE.read_text(encoding="utf-8").splitlines()
    hits = [(no, row) for no, row in enumerate(rows, start=1) if row.endswith(f"  {BASELINE_ENTRY}")]
    assert len(hits) == 1, f"expected exactly ONE baseline row for {BASELINE_ENTRY}"
    line_no, row = hits[0]
    pinned = row.split("  ", 1)[0]
    actual = hashlib.sha256(ARI_TOOLS_NOTE.read_bytes()).hexdigest()
    assert pinned == actual, (
        f"{BASELINE_ENTRY} bytes changed but the baseline row was not "
        f"re-pinned (row {line_no}: {pinned} != {actual})"
    )


def test_baseline_row_position_is_stable() -> None:
    # The expected position is derived from the RUNTIME-DERIVED path set
    # (sorted the way the baseline is sorted) -- NEVER from the baseline
    # itself, otherwise the assertion is tautological.
    prop = _require_baseline_prop()
    derived_paths = prop.derived_versioned_paths()
    derived_index = derived_paths.index(BASELINE_ENTRY)  # 0-based
    rows = PROMPT_BASELINE.read_text(encoding="utf-8").splitlines()
    assert rows[derived_index].endswith(f"  {BASELINE_ENTRY}"), (
        f"the {BASELINE_ENTRY} row moved off its derived position "
        f"(row {derived_index + 1} is now {rows[derived_index]!r})"
    )


def test_baseline_paths_are_sorted() -> None:
    rows = PROMPT_BASELINE.read_text(encoding="utf-8").splitlines()
    paths = [row.split("  ", 1)[1] for row in rows if "  " in row]
    assert paths == sorted(paths), "baseline paths are no longer sorted"


# ---------------------------------------------------------------------------
# The baseline row-position property's NON-VACUITY matrix (committed).
# ---------------------------------------------------------------------------


class TestBaselineRowPositionMutationMatrix:
    """Committed mutation matrix over the shared helper's synthetic cases.

    Each synthetic mutation must RED its own diff leg; the
    ``baseline-rows-reordered`` case is the one that bites this row-position
    property (ORDER agreement between baseline and derived tree).
    """

    @pytest.mark.parametrize(
        "case",
        BASELINE_MATRIX_CASES,
        ids=[case.case_id for case in BASELINE_MATRIX_CASES],
    )
    def test_mutation_case_fires_its_own_leg(self, case) -> None:
        diff = case.run()
        detected = getattr(diff, case.expected_field)
        assert detected, (
            f"VACUOUS LEG: the baseline comparison did not detect the "
            f"{case.case_id!r} mutation - expected a NON-EMPTY "
            f"{case.expected_field!r} diff, got missing={list(diff.missing)} "
            f"extra={list(diff.extra)} malformed={list(diff.malformed)} "
            f"misordered={list(diff.misordered)}"
        )
