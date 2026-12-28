# HANDOFF — aegis-baseline-row-property

lane: sonic-developer
base (origin/latest at lane start): cffc72735bcda1b9a6b3ebc50b93aad37cf9c144
module commit: 898796df3c3e74f244ed29c9d55dd1f9e1ea105e
integration tip (merge --no-ff): 31f7a967784e5ef7dc7dccea066bc0d4e89318f4
branch: sonic/aegis-baseline-row-property-integration
release: NO tag, NO stage, NO promote, NO version bump (hard fences, honoured)

## Files touched across modules

- module `aegis-baseline-property` (sonic-coder, commit 898796df3):
  - tests/unit/agents/test_aegis_security_family.py
- integration (sonic-developer, merge --no-ff commit 31f7a9677):
  - tests/unit/agents/test_aegis_security_family.py   (merged tree only — no further edit)
  - .agents/shared/planning/sonic-team/aegis-baseline-row-property/HANDOFF.md   (this file)

UNION: exactly ONE source file changed. The corpus (`agents/.prompt-artifacts.sha256`),
`daemon/`, `scripts/`, `CHANGELOG.md` and every version file are BYTE-IDENTICAL to base
(verified: `git diff --exit-code origin/latest HEAD -- agents/` is empty).

## What changed

The stale count-pin is GONE. `TestBaselineArithmetic::test_baseline_row_count_exact`
(asserting `len(baseline_lines) == EXPECTED_BASELINE_ROWS == 249`) is replaced by
`test_baseline_paths_match_derived_versioned_artifacts`.

THE NEW INVARIANT: the SET of paths in `agents/.prompt-artifacts.sha256` must EQUAL the
set of versioned-artifact paths derived at runtime from the tree by
`daemon/tools/prompt_artifacts.py` — the same single source the committed generator
uses. Asserted in BOTH directions (`missing = computed - baseline`,
`extra = baseline - computed`); both diffs are named and sorted in the failure message.
MEMBERSHIP ONLY — no digest assertion is added here.

Why this is the right invariant: the count was a ROSTER artifact, never a property. Every
roster add/retire moved it (221 -> 225 -> 233 -> 237 -> 249 -> 253) and the pin went RED
at 253 with NO behavioural change. Measured at base: computed set == baseline set exactly
(253 paths, 0 missing, 0 extra, 0 digest mismatch) — the corpus was never wrong, only the
pin was.

Implementation notes:
- The module is loaded BY FILE PATH via `importlib.util.spec_from_file_location`, and
  REGISTERED IN `sys.modules` BEFORE `exec_module`. That registration is load-bearing,
  not cargo-cult: `prompt_artifacts.py` declares `@dataclass(frozen=True)
  BaselineCheckResult` under `from __future__ import annotations`, so dataclass
  annotation resolution looks up `sys.modules[cls.__module__]`. MEASURED on this host
  (Python 3.13.15): WITHOUT the registration `exec_module` raises
  `AttributeError: 'NoneType' object has no attribute '__dict__'`; WITH it, it loads.
- The loader is stdlib-only (`importlib.util`), so the file keeps running on bare
  `python3` — no daemon import, no langchain stack, no DB, no network.
- `EXPECTED_BASELINE_ROWS` and its 233-history comment block are removed; the constant
  became dead and nothing imported it (verified: the only other occurrence of the name
  repo-wide is an INDEPENDENT definition in `test/packs/sonic_agent_defs_checks.py:663`,
  not an import).
- The stale module docstring bullet ("exactly-197 rows") is rewritten to describe the
  property.
- The two protected legs — `test_each_new_agent_contributes_exactly_four_rows` and
  `test_no_legacy_artifact_names_on_new_agents` — are BYTE-FOR-BYTE unchanged
  (md5-compared base vs tip: identical).
- Behaviourally the file goes from 555 passed / 1 failed to 556 passed / 0 failed.
  No daemon or runtime behaviour changed — this is a TEST-SIDE change only.

## What is UNTESTED

1. NO COMMITTED NON-VACUITY PROOF. The M1/M2 mutants were throwaway (built, run,
   discarded) — nothing in the repo permanently proves this leg can FAIL. The room
   commission's house pattern (`tests/unit/agents/test_ari_room_tools_note_completeness.py`)
   carries an in-file NON-VACUITY mutation matrix over synthetic documents; this file does
   NOT. The leg is proven green in the suite and proven failing only by the one-shot
   manual evidence recorded here. RECOMMENDED FOLLOW-UP: an in-file non-vacuity matrix
   (feed a synthetic baseline text through the same comparison helper and assert the
   helper reports the expected diff).
2. The M1/M2 mutant CONFIGURATIONS are not reproducible from the repo alone — a verifier
   must rebuild them. Exact recipes are in `## How to verify`.
3. The `assert not malformed` branch (new surface) is asserted but never mutant-proven.
4. SCOPE OF THE RE-RUN: `tests/unit/agents/` was run in full on BOTH base and merged
   (base 743 passed / 1 failed -> merged 744 passed / 0 failed), and the 5-file
   baseline-pin family was run on both (159 passed, identical 3 pre-existing reds).
   The rest of `tests/` was NOT re-run by this lane. That is low-risk — the change
   touches exactly one test file — but it is stated rather than implied.
5. No live daemon, stage tree, or promote was exercised (hard fences). The change is
   test-side only, so no runtime surface is implicated.

## Known risks

1. BY DESIGN the property stays green when the corpus grows AND the baseline is re-stamped
   (proved by M2). The gate that catches an UNSTAMPED corpus is the generator's
   `--check` (rc=1 on drift) plus this leg's `missing`/`extra` diff (proved by M1). A lane
   that adds an agent dir and re-stamps the baseline in the same commit keeps this leg
   green — which is correct.
2. MEMBERSHIP-ONLY BY RULING: this file will NOT notice a digest change. Digest drift is
   covered by `tests/test_prompt_artifact_baseline.py:113` (`sha256sum -c`), the
   generator's `--check` (modified/missing/added), and the `daemon/api.py` boot WARN. If
   any of those three is removed, this file does not backstop it.
3. `parse_baseline` silently DROPS malformed lines, which would shrink the baseline path
   set. The leg asserts `not malformed` FIRST so that cannot be masked — but that assert
   is new surface which has never been red in this repo's history.
4. OUT-OF-SCOPE CENSUS — REPORTED, NOT FIXED (per the commission's fence). The same
   brittleness class still lives elsewhere:
   a. `test/packs/sonic_agent_defs_checks.py:663` — its OWN independent
      `EXPECTED_BASELINE_ROWS = 249` (used at :1109, :1128, :1136-1137, :1961-1965)
      against a shipped 253. Same roster-artifact count pin; RED at base; will re-break at
      the next corpus add/retire. A SEPARATE DEFINITION, not an import of the removed
      constant — untouched by this lane. Recommend a follow-up module.
   b. `tests/unit/test_ari_tools_note_budget.py:78` — `BASELINE_ROW = 44` POSITIONAL pin;
      RED at base (the `agents/ari/tools_note.md` row has moved to row 60).
   c. `tests/unit/test_stage_tree_lifecycle_docs.py:60` — `BASELINE_ROW = 44` POSITIONAL
      pin; RED at base (row 60).
   d. CORRECTION to the brief's census: `tests/unit/agents/test_ba_agent.py:37` was listed
      as carrying "221 rows" — it now says "253 rows" and is GREEN. Already resolved; no
      action.
   e. CORRECTION to the brief's census: `tests/unit/test_frontend_lane_agents_fence.py:15`
      was listed as a count pin — that file is ALREADY PROPERTY-SHAPED (":191-192",
      "Self-consistency, not a hard pin: the reported artifact count must equal the
      committed baseline's line count"); it runs the generator `--check` as a subprocess
      and asserts rc=0 + the `PROMPT-BASELINE: OK` token. Its one red
      (`test_lane_diff_touches_no_agents_path`) is a DIFFERENT class (a lane diff touching
      an agents/ path) and is PRE-EXISTING.
   f. POSITIONAL pins are the same brittleness class as count-pins (row position is
      f(roster), exactly like row count). Two live instances (4b, 4c) are red at base.
      Recommend a follow-up module converting them from row-index to path-lookup.
5. MERGE RISK — none materialised. `merge --no-ff` was CLEAN (ort strategy, zero
   conflicts): the module touched exactly one file and no other module touched it. No
   conflict was hand-resolved by the developer. The only integration seam is "the merged
   tree still satisfies the property", re-verified below (Gates 1-3).
6. The property is DERIVED from `daemon/tools/prompt_artifacts.py`, so it is not an
   independent second implementation of the artifact rule — it is a consistency check
   between the committed manifest and the generator's own derivation. That is deliberate:
   an independent re-derivation would be a second source of truth, which is precisely the
   failure mode being removed.

## How to verify

On the MERGED tree (`<venv>` = `/home/nea/ensemble-src/.venv/bin/python`; pytest is only in
that venv — bare `/usr/bin/python3` has no pytest):

- the leg:
  `PYTHONDONTWRITEBYTECODE=1 <venv> -m pytest "tests/unit/agents/test_aegis_security_family.py::TestBaselineArithmetic" -v -p no:cacheprovider`
  -> expect 12 passed (at base: 1 failed / 11 passed).
- the whole file:
  `PYTHONDONTWRITEBYTECODE=1 <venv> -m pytest tests/unit/agents/test_aegis_security_family.py -q -p no:cacheprovider --timeout=120`
  -> expect 556 passed, 0 failed (at base: 555 passed, 1 failed).
- the whole directory:
  `PYTHONDONTWRITEBYTECODE=1 <venv> -m pytest tests/unit/agents/ -q -p no:cacheprovider --timeout=180`
  -> expect 744 passed, 0 failed (at base: 743 passed, 1 failed).
- the seal (read-only):
  `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .`
  -> expect `PROMPT-BASELINE: OK — 253 versioned artifact(s) match`, rc=0.
- corpus untouched:
  `git diff origin/latest..HEAD --stat -- agents/` -> expect EMPTY.
- the dead constant is gone:
  `grep -c EXPECTED_BASELINE_ROWS tests/unit/agents/test_aegis_security_family.py` -> expect 0.
- M1 RED (rebuild; THROWAWAY): delete ONE row from `agents/.prompt-artifacts.sha256`
  -> the leg MUST FAIL naming the missing path (observed:
  `MISSING from baseline (in tree, not stamped): ['agents/aegis/soul.md']`).
  Restore: `git checkout -- agents/.prompt-artifacts.sha256`.
- M2 GREEN (rebuild; THROWAWAY): `mkdir -p agents/<probe>` + write
  `soul.md`/`rule.md`/`workflow.md`/`tools_note.md`, then
  `python3 scripts/protection/generate_prompt_artifact_baseline.py` (bare invocation =
  generate mode; there is NO `--generate` flag) -> the leg MUST stay GREEN with NO test
  edit, and the whole file stays 556 passed. Observed: baseline 253 -> 257, 556 passed.
  Restore: `rm -rf agents/<probe>` + `git checkout -- agents/.prompt-artifacts.sha256`.

## Bash-raises used

none. Every command ran inside the default <=600 s budget; the longest were the three
whole-directory pytest sweeps at ~95-103 s. No raise was requested from sonic-leader.

## Complexity self-assessment

`low` — the ORIGINAL verdict, carried unchanged and NOT softened. One module, one source
file, one leg replaced, no daemon or runtime surface touched, no corpus change, one clean
merge. No handover was raised, so there is no override to attribute.
