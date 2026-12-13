# SONIC HANDOFF — tool-usage-digest-weights — PRE-MERGE HARDENING (2026-12-13)

HANDOFF_PATH      = .agents/shared/planning/sonic-team/tool-usage-digest-weights/HANDOFF-hardening.md
ABSOLUTE          = /Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-tool-usage-digest-weights/.agents/shared/planning/sonic-team/tool-usage-digest-weights/HANDOFF-hardening.md
BASE              = 1b4bc9605d105d90bd1db6fb0f60c8efb3c06b99  (fetched origin/feature/tool-usage-digest-weights; origin/latest unmoved at 8990fffde = merge-base)
BRANCH            = feature/tool-usage-digest-weights  (BRANCH-ONLY landing: fast-forward push; NO merge to latest, NO tag, NO stage, NO deploy, NO restart, NO DB write)
CODE TIP          = 9ab94367ef2d32a537632996b897467758a52998  (three merge commits; the branch head is one commit above — this handoff commit)
DIFF RANGE        = 1b4bc9605..<branch head>
MODULES           = weights-disclose2 (slot 1) · weights-verify2 (slot 2)
MERGE ORDER USED  = disclose2 -> verify2 -> verify2 (bounce-3 increment). READER FIRST preserved.
PRIOR HANDOFF     = ./HANDOFF.md (the previous commission's record; its R6 drift lines were corrected by module weights-disclose2)

## Files touched across modules

**weights-disclose2 (slot 1 — digest/reader side; 6 files)**
- `daemon/services/tool_usage_digest.py` — WEIGHT_HEADING (:38), LOADED disclosure (:793-794), R4 heading logic (:1192) + comment, `_load_json_artifact` docstring (:161-168)
- `tests/unit/services/test_tool_usage_digest_weights.py` — R5 real assertion (:236-238), R8 disclosure pins (:329-336), R4 hand-built-rollup leg (:451-508); **node count unchanged 14**
- `tests/unit/services/test_tool_usage_digest_determinism.py` — new-heading pin (:728); **node count unchanged 41**
- `.agents/shared/planning/tool-usage-metrics-p1/proof/before-after.md` — excerpt re-quoted (:267-272)
- `.agents/shared/planning/tool-usage-metrics-p1/proof/negative-control.md` — excerpt + heading table re-quoted (:125-130, :150)
- `.agents/shared/planning/sonic-team/tool-usage-digest-weights/HANDOFF.md` — R6 fixes (:63 mcp names, UNTESTED #4, R8 in What changed, Known risks #6, --verify contract, stage.sh cross-ref)

**weights-verify2 (slot 2 — derivation/artifact side; 7 files)**
- `scripts/gen_tool_usage_weights.py` — module docstring (:27, :58), FORMULA (:89-94), METHOD (:111 six-tools + R8 + stage-scope), `verify_artifact` docstring (:405-409), drift `return 1` (:478)
- `.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json` — regenerated (ONLY `method` + `formula` bytes changed)
- `.agents/shared/planning/tool-usage-metrics-p1/weight-derivation.md` — new §1.1 (:48-54), §3 formula (:83), §6 --verify rationale (:207-216), §7.2 line 128 (:244)
- `scripts/upgrade/stage.sh` — COMMENT-ONLY (:557-560, :570-572)
- `tests/unit/scripts/test_gen_tool_usage_weights.py` — NEW, 11 nodes
- `test/packs/tool_usage_pins_unit_test.sh` — 12 files / 260 nodes (:155, :170, :184)
- `.agents/tester/PACKS.md` — census re-stamp 249 -> 260 (:517)

NOT touched: `daemon/tools/**`, the digest schedule/seeder rows, `scripts/upgrade/stage.sh` executable lines, `architecture-recommendation*.md`, the live install, the DB, `origin/latest`.

## What changed

### R1 — the false rationale that ships (FIXED)
- `--verify` now **exits 1 on DRIFT** (`scripts/gen_tool_usage_weights.py:478`; STRUCTURAL stays 2, OK stays 0). Before: drift printed and returned 0.
- The false rationale ("the artifact is regenerated at build time, so stale is a warning") is gone from `verify_artifact`'s docstring (:405-409), the module docstring (:58) and `weight-derivation.md` §6 (:207-216).
- The stage-scope fact is now stated PLAINLY in three places: the artifact `method` field, `weight-derivation.md` §6, and comment-only notes at `stage.sh:557-560` / `:570-572`: the stage-time drift report (`_stage_tool_usage_artifacts_drift_report`, `stage.sh:579`) runs ONLY `gen_tool_usage_allowlists.py --verify` — it covers the **allow-lists ONLY**; `tool-weights.json` is copied VERBATIM (`stage.sh:557`) and is never re-derived or verified at stage time, so a stale weights artifact ships with no stage-time signal.
- DELIBERATE CHOICE: the alternative limb (make the stage drift report cover weights) was NOT taken. `stage.sh` is the release lane's surface and its hermetic suite `tests/test_tool_usage_artifacts_payload.sh` is environmentally RED at base on macOS (R9), so a stage BEHAVIOUR change could not be proven non-regressive on this host. The disclosure limb is fully verifiable. No executable line in stage.sh changed.

### R3 — the false count in the artifact's own data (FIXED)
- `scripts/gen_tool_usage_weights.py` module docstring `:27` and METHOD `:111` now say **six** tools (5 `agent_*` + `ask_questions`), naming them. The artifact was regenerated so its `method` field carries "six".
- Verified: `git grep -i "three tools"` over the script → nothing.

### R4 — legacy heuristic infers state from a value (FIXED)
- `daemon/services/tool_usage_digest.py:1192` — the last-resort heading now reads:
  `heading = WEIGHT_HEADING if any(f is True for f in flags) else FALLBACK_WEIGHT_HEADING`
  where `flags = [t.get("weight_measured") for t in p["tools"]]`. The rendered VALUE is never consulted. A hand-built row with no marker cannot prove it is measured, so it takes the fallback heading; a row whose REAL weight is 230 with `weight_measured=True` takes the weighted heading.
- The stale comment claiming "the value heuristic is the last resort" was rewritten (:1186-1190).
- Production path (`rollup()`) is unchanged — it always sets the marker.

### R5 — tautological test (FIXED)
- `tests/unit/services/test_tool_usage_digest_weights.py:236-238` — `assert "MALFORMED" in ... or True` replaced by three real assertions: the rollup surfaces the reader's own `rejection_reason` verbatim, and that reason names BOTH the found version (`"7"`) and the required version (`"2"`).
- PROOF OF TEETH (module report, recorded): with the production reason blanked the node goes **RED**; after revert it is **GREEN**. The committed tree never carried the break.

### R6 — doc drift (FIXED)
- `HANDOFF.md:63` — the 237 weight is attributed to `mcp_set_env`, and all five are named: `mcp_rpc_command` 108, `mcp_rpc_connect` 109, `mcp_rpc_disconnect` 49, `mcp_rpc_list_machine` 49, `mcp_set_env` 237.
- `HANDOFF.md` UNTESTED #4 — rewritten: the modules' own proof never called `write_digest()`; the COMMITTED suite DOES exercise it (`tests/unit/tools/test_tool_usage_digest_registration.py`, `tests/unit/services/test_tool_usage_digest_determinism.py::test_file_write_is_byte_identical_modulo_generated_at`); what remains uncovered is `write_digest()` against the REAL committed artifact (hermetic fixtures only).
- `_load_json_artifact` docstring (:161-168) — now states exactly what it does: an unreadable file degrades to `{}`; a READABLE file returns the JSON value it holds (a JSON `null` yields `None`), and the caller's parser is the authority. Docstring only — no behaviour change.
- `weight-derivation.md` §7.2 (:244) — `_artifact_dir()` cited as **line 128** (was 107).
- `PACKS.md` "Last run" cell — module and branch now agree (`weights-verify2` / `feature/tool-weights-verify2`).

### R7 — coverage gap + freshness gate (FIXED)
NEW `tests/unit/scripts/test_gen_tool_usage_weights.py` (**11 nodes**), registered in `test/packs/tool_usage_pins_unit_test.sh` (249 -> **260** nodes, 12 files) and `.agents/tester/PACKS.md`:
- `test_derive_weights_is_deterministic` — two derivations are equal.
- `test_pinned_stamp_rebuild_is_byte_identical` — pinned-stamp rebuild is byte-identical.
- `test_committed_artifact_verify_returns_ok` — **the freshness gate**: the committed artifact verifies OK against a fresh derivation.
- `test_committed_weights_map_equals_fresh_derivation` — the committed weights map EQUALS a fresh `derive_weights()`; a tool-schema change without regeneration turns this RED.
- `test_drifted_artifact_verify_returns_nonzero` — **the negative control**: one changed weight ⇒ `verify_artifact` returns non-zero.
- `test_unweighable_has_exactly_two_family_markers` / `test_unweighable_markers_are_the_two_families` / `test_no_unweighable_key_is_a_tool_name` — unweighable classification.
- `test_static_mcp_rpc_and_plane_sync_carry_weights` — the static tools carry measured weights (`plane_sync_project` unconditional; the four `mcp_rpc_*` guarded by vocabulary membership — see Known risks #7).
- `test_completeness_gate_fail_closed` — a vocabulary name with no measured weight raises.
- `test_artifact_method_and_formula_carry_disclosure` — a future edit that drops CORE/EXAMPLE from the artifact FAILS.

### R8 — disclosure honesty: FOUR PLACES, ONE TRUTH (FIXED)
Canonical CORE (verbatim in all four places):
> The weight is the tool's PROMPT-SCHEMA SIZE in tokens — the size of the JSON schema bytes the provider receives — NOT execution cost. Score = schema weight × calls is a schema-exposure ranking, not a runtime cost ranking.
Canonical EXAMPLE (verbatim in all four places):
> spawn_instance (1365) outranks read_file (88) regardless of what either tool costs to run.

1. **Artifact `method` + `formula`** (`tool-weights.json`) — the two sentences appended to `method`; `formula` gains: `— the tool's PROMPT-SCHEMA SIZE in tokens (the JSON schema bytes sent to the provider); NOT execution cost.`
2. **Digest heading** (`tool_usage_digest.py:38`):
   `### Tools (sorted by prompt-schema tokens × calls 7d, descending — the weight is the PROMPT-SCHEMA SIZE in tokens, NOT execution cost)`
   plus the LOADED disclosure now ENDS with the two CORE/EXAMPLE lines (:793-794). The DEGRADED variants keep their existing "frequency-only, NOT a cost ranking" lines byte-identical.
3. **HANDOFF.md** — CORE + EXAMPLE in "What changed"; Known risks #6 reframed from residual risk to carried truth.
4. **weight-derivation.md** — new §1.1 "What the weight is (and is not)" with both sentences.

## What is UNTESTED

1. **The stage path itself.** No stage/promote/restart was run (zero-deploy). The `stage.sh` change is COMMENT-ONLY and behaviour-neutral by construction, but the real stage path was not exercised; its hermetic suite is environmentally RED at base on macOS (R9, out of scope).
2. **PostgreSQL dialect legs** — 51 pack nodes skipped (14 in the two digest files) because the worktrees carry no `.env` fence. Pre-existing and condition-dependent; the census is condition-independent (260 collected either way).
3. **`write_digest()` against the REAL committed artifact** — the suite uses hermetic fixtures. Unchanged from base.
4. **No frozen-mode run** — no daemon was booted; the staged payload was never read by a real binary.
5. **The proof docs are hand-maintained excerpts, not a regenerated artifact.** The module hand-edited the quoted heading/disclosure lines (the driver regenerates the digest, not the narrative doc). I independently re-ran the proof driver on the MERGED tree and the excerpt block is BYTE-IDENTICAL to the fresh render (`before-after.md:267-272`; `negative-control.md:125-130`). Residual: a future heading change must re-edit those docs again.
6. **The R5 RED proof** was a temporary in-worktree mutation, reverted; only the module report carries the RED run. The committed tree never carried the break.
7. **`test_static_mcp_rpc_and_plane_sync_carry_weights`** guards three of the four `mcp_rpc_*` names behind a vocabulary-membership conditional (see Known risks #7).

## Known risks

1. **MERGE-ORDER HAZARD (inherited, still true for cherry-picks).** A schema-2 artifact read by a PRE-schema-2 flat reader yields a bogus `{schema_version, fallback_weight}` map. NOT reachable intra-commission (both sides already carry schema-2 at the base); disclose-first order was preserved anyway.
2. **The pack census is a hard pin.** Any future test added to the two digest files must re-stamp `PACKS.md` + the pack in the same change. This commission pre-agreed the 14/41 counts so the two modules stayed disjoint and both worktrees green.
3. **`--verify` exit contract changed.** Exit 1 = DRIFT, 2 = STRUCTURAL, 0 = OK. Any caller that treated non-zero as "structural only" must be updated.
4. **The artifact `method` names the pytest freshness gate path.** If that file moves, the method text goes stale; the test pins the disclosure sentences, not the path.
5. **OUT OF SCOPE, unchanged:** R2 (`pok_upsert` 1094 vs 1095; 1-token/0.09% undisclosed deviation on 1 of 283), R9 (payload pack macOS-red at both legs, base-identical), R11 (Close Gate G1 refusals are correct guard behaviour), R12 (evidence stays in the task worktree).
6. **`architecture-recommendation-digest-fix.md` (+ its v1 twin)** still quote the OLD heading — historical design records, deliberately untouched (recorded, not chased).
7. **One conditional test.** `test_static_mcp_rpc_and_plane_sync_carry_weights` asserts the four `mcp_rpc_*` names only if they are in the committed vocabulary; a vocabulary removal would silently skip those three (the vocabulary itself is pinned by other suites).
8. **Three bounce rounds were needed on `weights-verify2`** (stage.sh re-indent; doc formula typo + §7.2 line + PACKS branch; R3 docstring) and one on `weights-disclose2` (stale comment + `_load_json_artifact` docstring + handoff cross-ref). TWO of the R6 legs (§7.2 line number and the `_load_json_artifact` docstring) were OMITTED FROM MY BRIEFS — my planning miss, caught at integration review and fixed by the owning coders. Recorded so the next planner re-checks every R6 sub-item against the brief.

## How to verify

Run from the merged worktree (the worktree has no `.venv`; the pack hard-requires one — symlink the main venv for the pack run, then remove it; ad-hoc pytest uses `PYTHONPATH=$PWD`):

```bash
WT=/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-tool-usage-digest-weights
PY=/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python
cd $WT
PYTHONPATH=$PWD $PY -c "import daemon; print(daemon.__file__)"   # must be UNDER this worktree

# 1. the freshness gate + the negative control
PYTHONPATH=$PWD $PY scripts/gen_tool_usage_weights.py --verify \
  --out .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json
# expect: "verify: OK — the committed artifact matches the fresh derivation (283 weights, 2 unweighable families)" rc=0
# DRIFTED copy (change one weight) -> rc=1, "verify: DRIFT — ..."

# 2. the determinism guarantee
PYTHONPATH=$PWD $PY scripts/gen_tool_usage_weights.py --out /tmp/x.json \
  --generated-at 2026-12-13T01:55:00+00:00 --tree-commit 8990fffde3db0cda96302e9b3ea10e87de84b6c3
cmp /tmp/x.json .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json   # rc=0

# 3. the registered pack (the gate that runs it)
ln -sfn /Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv .venv
bash test/packs/tool_usage_pins_unit_test.sh   # RESULT: PASS, 260 nodes, 209 passed / 51 skipped
rm -f .venv

# 4. the shared-registry guard
PYTHONPATH=$PWD $PY -m pytest -q -p no:randomly tests/unit/test_packs_row_citations.py

# 5. paste checks (R8 — four places, one truth)
$PY -c "import json;print(json.load(open('.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json'))['method'])"
$PY -c "import json;print(json.load(open('.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json'))['formula'])"
grep -n "prompt-schema tokens × calls 7d" daemon/services/tool_usage_digest.py
grep -n "PROMPT-SCHEMA SIZE" .agents/shared/planning/tool-usage-metrics-p1/weight-derivation.md
```

## Bash-raises used

**none.** No command exceeded the default 600 s bound. The longest calls were the pack runs (~12 s) and the derivation checks (~3 s each).

## Complexity self-assessment

**medium** — the same band assessed at plan-open and never softened. Two bounded, file-disjoint modules; no schema change, no DB write, no deploy/tag/stage/restart; the riskiest seam (artifact determinism) was pre-verified at the base (pinned regen `cmp` rc=0, `--verify` rc=0) before dispatch. Residual heaviness was review-side, not change-side: three bounce rounds on the derivation module and one on the digest module, driven by a release-path comment fence, a doc/formula byte-equality fence, and two R6 legs my briefs omitted. All seven findings landed; the integration seams are stated above.
