# gate-and-release — tool-pairing-empty-id — **v5 (REVISED IN PLACE)**

Line anchors for every row live in `research/mutation-matrix.md`, which is the SINGLE OWNER of line anchors.

**Status:** **v5 (in place) — the OFF-leg ownership disambiguation (T-14 vs M14/M27), the T-16 corpus coupling note for test_compaction.py, and the canary's INCONCLUSIVE retry bound. No procedure change.**

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **T-14 disambiguation (W3 note N10)** — the five OFF behaviours are asserted by the lane suites' M14/M27 switch tests (which also carry the ON-state non-vacuity leg); **T-14/T5.13 are the GATE legs** that run those suites at `=0` and additionally perform the harvest-WARN presence check — identical wording in `phase5-plan.md` T5.13 | T-14 | W3 note N10 |
| 2 | **T-16 corpus coupling note (W1 note 4)** — `tests/unit/test_compaction.py:5523` imports `validate_and_heal_messages` (behaviour-coupled oracle `:5504-5507`); fine for the differential (byte-identical at base and HEAD ⇒ the coupling cancels in the SET comparison); recorded in the spec | T-16 | W1 note 4 |
| 3 | **§4.7 INCONCLUSIVE retry bound (W1 note 3)** — max 3 attempts; after 3 ⇒ STOP, reported to the leader as **BLOCKED** (neither REFUSED nor ACCEPTED) — identical to `phase0-plan.md` T0.0/AC0.0 and `test-plan.md` §4.7 | §4.7 (the taxonomy table's INCONCLUSIVE row) | W1 note 3 |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a body line in this file or in the file it names.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **BLK-2** — T-16 redefined over the **import-tolerant PRE-EXISTING corpus** (nine files, none importing the new symbols at HEAD); base side = `git-archive` export of `f7149382f` **+ the repo-root `conftest.py`** (POK `base-leg-01`/`base-leg-02`); HEAD side = the worktree with SW1=0/SW2=0; bare-id FAILED/ERROR digests compared as SETS; **NON-VACUITY GUARD: collected-node counts EQUAL and > 0 on both sides**; **PRECONDITION: every corpus file byte-identical at base and HEAD (sha256 recorded)**; expected base-side collection errors: NONE; the expected base RED set is recorded as the base digest; the lane's NEW suites stay OUT and keep T-14's lane-suite-scoped OFF claim | T-16 | BLK-2 |
| 2 | **BLK-1b** — T-15 now requires L1b present and ordered after L1; the (x) re-id AND the (y) drop recorded in `dropped_stray_ids` (NOT `removed_message_ids`); the D3 marker recording the FINAL minted ids; M41–M44 having rows | T-15 | BLK-1b |

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F7** — **T-14** is widened: **all five** OFF behaviours are asserted (probe-clean, no synthetic, no TM move, W4 leaves the falsy id untouched, terminal re-raise) **plus the harvest-WARN presence/absence** (the ungated F29 harvest WARN IS present — the ONE intentional additive diagnostic), and the leg is **lane-suite scoped — no whole-tree OFF identity is claimed**. **T-16 (new) — the base-differential OFF leg is REQUIRED**: the lane suites' bare-id FAILED digest at BASE must be **identical** to the digest at HEAD with SW1=0/SW2=0 (`cmp` rc=0, `comm -13` EMPTY, both `(form, sha256)` recorded) | T-14 · **T-16** | F7 |
| 2 | **F3 / F4 / F18** — §3.9 gains the release-notes items: (6) the **classifier channel limitation** (400 channel byte-unchanged ⇒ a NEW-literal 400 body stays terminal; the `ValueError` 200-body channel known non-covered); (7) the **SC1(iii) partial disclosure**; (8) the **OFF-state scope** (lane-suite scoped; the ungated F29 harvest WARN is the one additive diagnostic) | §3.9 items 6–8 | F3, F4, F18 |
| 3 | **F15** — §4.7 (new) carries the **canary leg spec**: the minimal **`tools` array** whose function name matches the tool_call, and the **verdict taxonomy** ACCEPTED / REFUSED / INCONCLUSIVE with "**only a pairing-body refusal stops the lane**" | §4.7 | F15 |
| 4 | **F10 / F16** — T-10's re-run list now names the rows in the matrix's own casing (**M12A/M12B/M12D** — not M12a/b/d) and adds the v3 rows M30–M40 | T-10 | F10, F16 |
| 5 | **F13** — the leg command (T-4/T-5) carries the **canonical env fence** (per-variable, PG* family, the whole `ENSEMBLE_AUTH_*` family, PORT, `PYTHONDONTWRITEBYTECODE=1`, the LLM overrides — **one line, no `#` inside it**), per `test-plan.md` §4.2 | T-4 · T-5 | F13 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | §2 gains **T-14, the scoped OFF leg**, and T-4/T-5 pin both switches `=1` explicitly | §6.1's gate table asserts what OFF restores; that claim needs a leg, and an ambient `=0` would silently gut the gate | SC8, A-M1 |
| 2 | Reviewer checklist gains the five v2 presence/absence items (`:11736` gate, channel hunk position, move-not-mint, same-object identity, H3/L2/L3 absent) | The v2 blockers must be reviewable as presence/absence | B1, B2, B4, B7, D-A |
| 3 | §3.9 **release-notes content** added: two switch names + defaults, per-rule PROVISIONAL labels, the U1 canary result, the two no-hop sites | Operators must be able to read what the staged release claims | U2/U14, U9 |
| 4 | The slot expectation is unchanged (`v0.32.83` EXPECTED, derived live) | Not a defect | — |

# gate-and-release — tool-pairing-empty-id

Two gates and one staged release. **NO live promote in this plan** — `scripts/upgrade/promote.sh` is named ONLY as the thing NOT to run.

---

## 1. Reviewer gate

### 1.1 Verdict vocabulary (exact)

| Verdict | Meaning |
|---|---|
| `APPROVED` | No blocking findings; the lane may proceed to the tester gate |
| `APPROVED-WITH-CONDITIONS` | Non-blocking conditions attached; each condition must be discharged and recorded before the tester gate's verdict is final |
| `REJECTED` | Blocking findings exist; the lane returns to the owning phase |

**BLOCKING findings FIRST.** The findings list is ordered: blocking findings, then non-blocking, then observations. A review that leads with a summary before the blocking list is malformed.

**Self-verification is insufficient** — an INDEPENDENT verifier re-runs the reviewer's own repair list, and the independent result is authoritative over the reviewer's summary (`.agents/shared/planning/revive-wedge-terminalization/gate-matrix.md` canon, `research/gates-release-conventions.md` §5.1). A "fixed" claim in the review is evidence only if the verifier's own re-run reproduces it.

### 1.2 What the reviewer MUST check (this lane)

1. **Single-ownership**: every hunk in `plan-overview.md` §6 is claimed by exactly one phase; no two rows claim an overlapping range in the same file (assert the RELATION, not the eyeball).
2. **Symbol-creation ordering**: no phase depends on a symbol a later phase creates.
3. **The decision was not re-argued**: the implementation matches `semantics-decision.md` v2 (candidate (c); S1 + S2; **H1** at the commit boundary, **H2 gated**, **H3 absent**; `rewritten_messages`; **provider-shaped `call_`+24hex**; `_tc_id_from_entry` unchanged; **move-not-mint**; the two boot-time switches; the four pinned literals + the normalized family on the **bare-`APIError` channel**).
4. **The kill-switch restores today's blindness EXACTLY** (M14).
5. **The mutation matrix covers every changed guard** (`test-plan.md` §2.1) — a guard without a row is a REJECT-level finding.
6. **The survives-in-place pins are untouched** (`:1217`, both `removed_duplicate_indices == []` pins, the canonical-2013 signature pins, the non-transient pin `:574-577`).
7. **The version-bump set is complete** — five files in one commit (`tests/test_api.py:227` included).
8. **No promote**: the lane's diff and its scripts contain no `promote.sh` invocation.
9. **No proxy/Go file** was touched (the parallel lane owns the origin).

### 1.3 Reviewer artifact

`.agents/reviewer/RESULTS/<lane>-review.md` (NEW — P5 owns). Verdict in the exact vocabulary; BLOCKING first; each finding carries a file:line and a pasteable reproduction.

---

## 2. Tester gate sequence

The tier is chosen BEFORE the run (`.agents/tester/rules/ensure.md` § Gate Tiers): the diff touches `daemon/graph.py` — on the mechanical core-seam path-prefix list — so the tier is **Tier 2 (whole-tree dual-side)**. Escalation is mechanical, never a judgment call.

| Step | Action | Acceptance |
|---|---|---|
| T-1 | Load the recipes: `.agents/tester/skills/failed-digest-equality-gate/failed-digest-equality-gate.md`, `.agents/tester/skills/whole-tree-base-proven-diff/whole-tree-base-proven-diff.md`, `.agents/tester/rules/ensure.md` — deterministic paths, never `skill_search` discovery | Recipes cited in the evidence doc |
| T-2 | Register the lane's packs in `.agents/tester/PACKS.md` (invocation + scope + last-run + status; explicit interpreter; fail loud) | Every lane pack has a row |
| T-3 | Build TWO throwaway DETACHED worktrees (base `f7149382f`, fix = lane tip); per-tree `uv venv --python 3.13` + `uv sync --frozen`; assert the import resolves INSIDE each tree | Both venvs built; in-tree import asserted |
| T-4 | **BASE leg first** — whole-tree, one-line command, explicit timeout, collection ignoring `tests/packs` + `tests/e2e/test_context_injection_hybrid.py`, node list via `grep '::'` | Base digest produced |
| T-5 | **FIX leg** — the IDENTICAL command, at the lane tip, AFTER the base leg finished | Fix digest produced |
| T-6 | Digest both legs: `^(FAILED\|ERROR)`, ` - <msg>` suffix stripped, sorted, BARE-ID form; record `(form, sha256)` for each | Both digests + shas recorded |
| T-7 | Compare: `cmp` (rc=0 ⇒ identical), `comm -13 base head` = **NET-NEW — MUST BE EMPTY**, `comm -23 base head` = FIXED; attribute collected-count deltas with `--collect-only` | Net-new EMPTY (as a SET) |
| T-8 | 3× isolated sequential re-run of the diff nodes only (no `-n`), both sides; classification ladder; `+N/-N` fingerprint for anything genuinely new | No unresolved node |
| T-9 | Stay-GREEN net: the pre-existing files the touched areas cover, identical command both trees, `grep '^(FAILED\|ERROR)'` empty and `cmp` of the sorted PASSED sets rc=0 | Byte-identical |
| T-10 | Re-run the mutation rows covering the CHANGED core seams (M2, M4, M5, **M12A**, **M12B**, M17, **M12D**, M16, M23, M24, M26, **M30**, **M31**, **M32**, **M33**, **M34**, **M35**, **M37**, **M38**, **M39**, **M40**) + any the reviewer names | Each RED for its exact reason; restores byte-identical |
| T-11 | Write `.agents/tester/RESULTS/<lane>-gate.md` with every artifact | Evidence complete |
| T-12 | Teardown: `worktree remove --force`, `worktree prune`, `list \| grep -c <slug>` = 0 | Worktrees gone |
| **T-13** | Pin both switches ON for T-4/T-5 (the leg command carries `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1 ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1`) and record the resolved values | Both resolved values recorded as ON |
| **T-14** | **Scoped OFF leg (v3 — widened)** — the lane's own suites with BOTH switches at `0`: GREEN, and the OFF behaviour demonstrated to match HEAD. **All FIVE OFF behaviours asserted:** (1) **probe-clean** — the probe reports CLEAN on a phantom-only history; (2) **no synthetic** — no synthetic id is minted; (3) **no TM move** — no `ToolMessage` is moved into the adjacent block; (4) **W4 leaves the falsy id untouched**; (5) **terminal re-raise** — a pairing body takes the terminal re-raise (unchanged; the ungated harvest WARN is the one additive diagnostic). **Plus the harvest-WARN presence/absence check:** the ungated F29 harvest WARN **IS** present on the gateway-reject path — the ONE intentional additive diagnostic named in SC8 — and nothing else differs. **Ownership disambiguation (v5, N10):** the five OFF behaviours are asserted by the lane suites' **M14/M27 switch tests** (`test-plan.md` §2 — which also carry the ON-state non-vacuity leg: RED under the mutation AND GREEN when genuinely on); **T-14/T5.13 are the GATE legs** that run those suites at `=0` and ADDITIONALLY perform the harvest-WARN presence check — neither replaces the other. **Scope (binding): this leg is LANE-SUITE SCOPED — no whole-tree OFF identity is claimed** | The five OFF behaviours demonstrated + the harvest-WARN presence/absence |
| **T-16** | **Base-differential OFF leg (v4 — REDEFINED, BLK-2)** over an **import-tolerant PRE-EXISTING corpus**. **Corpus (each file verified at HEAD to import NONE of the new symbols `rewritten_messages` / `_iter_falsy_id_entries` / `tool_pairing_reid` / the switch getters / `dropped_stray_ids`):** `tests/unit/tool_pairing_history/test_full_history_heal.py`, `test_w2_wiring.py`; `tests/unit/tool_pairing_history_gate/test_interleave_pin.py`, `test_idempotence.py`, `test_probe_perf.py`, `test_probe_perf_invalid.py`; `tests/integration/test_tool_pairing_original_symptom.py`, `test_tool_pairing_original_symptom_v2.py`; `tests/unit/test_compaction.py`. **Base side** = a pristine `git-archive` export of base sha `f7149382f` **with the repo-root `conftest.py` copied in** (POK `base-leg-01`: without it the base leg's `tmp_path` lands outside the worktree and tree-local fence refusals vanish ⇒ FALSE net-new reds; POK `base-leg-02`). **HEAD side** = the worktree with `SW1=0` and `SW2=0`. Compare the **bare-id FAILED/ERROR digests as SETS** (`cmp` rc=0, `comm -13 base head` EMPTY). **NON-VACUITY GUARD (binding): equal collected-node counts > 0 on both sides** (`--collect-only` counts must be EQUAL and NON-ZERO) — "A == B == empty" NEVER counts as a pass; an empty verdict block FAILS LOUD (sha256("") is the vacuous-verdict signature). **PRECONDITION (binding): every corpus file is byte-identical at base and HEAD (sha256 recorded per file), which is WHY the lane's additions for F15/F21 were relocated into NEW files (option (i)): `test_full_history_heal.py` and `test_tool_pairing_original_symptom.py` stay UNTOUCHED by this lane.** **Corpus coupling note (v5): `tests/unit/test_compaction.py:5523` imports `validate_and_heal_messages` and its oracle comment at `:5504-5507` couples the file to the heal's behaviour — EXPECTED and fine for the differential (the file is byte-identical at base and HEAD, so the coupling is identical on both sides and cancels in the SET comparison); recorded here per the T-16 spec.** **Expected base-side collection errors: NONE** (all nine files collect at base; any collection error is reported as UNRESOLVED, never silently absorbed). **Expected base RED set:** the pre-existing reds of the base sha over these files, recorded as the base digest — the comparison is SET EQUALITY against the HEAD side, not "zero reds". **The lane's NEW suites stay OUT of the differential** and keep the lane-suite-scoped OFF claim (T-14: five behaviours + harvest WARN) | `cmp` rc=0 · `comm -13` EMPTY · collected counts EQUAL and > 0 · per-file sha256 recorded · base digest recorded **D50 + Y2 exception list (leader ruling, 2026-12-17; COMPLETE per `decisions.md` §11):** any base-vs-HEAD(SW=0) diff attributable SOLELY to one of these
         FIVE is reported per node as the disclosed exception — payload (1) arm-(b) pairing-stub collapse [bug fix] and (2) arm-(a) `_kept_pairing` keeping an
         `invalid_tool_calls`-sourced stub via the both-fields `_channel_ai_tc_ids` (`graph.py:12097`) [benign bug fix]; log (3) the ungated F29 harvest WARN
         [diagnostic] and (4) its redaction body (`llm_error_classifier.py:643`) [diagnostic]; boot (5) the INFO line printing the resolved bool
         (`config.py:11754-11759`) [diagnostic] — plus N4's fail-loud on a MALFORMED SW2 value (boot-resolved; a booted daemon never reaches it).
         ANY OTHER diff is a regression. |
| **T-15** | Reviewer checks the five v2 presence/absence items **plus the v4 guards**: `:11736` admits `invalid_tool_calls`; the channel block sits after usage-limit/transient and before the terminal raise; move-not-mint present; S1 reassigns on the SAME AIMessage (no `model_copy`); **H3/L2/L3 absent**; **L1b present and ordered after L1**; **the (x) re-id and the (y) drop are both implemented, the (y) drop recorded in `dropped_stray_ids` (NOT `removed_message_ids`)**; **the D3 marker records the FINAL minted ids**; **M41–M44 have rows** | Each item confirmed in the verdict |

**Never-manufacture rule:** a leg that could not be executed, a digest that could not be produced, or an unresolved node ⇒ REPORT it as SKIPPED/UNRESOLVED. Never report it as PASS.

---

## 3. Staged release runbook (NO PROMOTE)

### 3.1 The slot is derived LIVE — never reserved

Enumerate, at cut time:
`git tag --list 'v*' --sort=-v:refname` · `git ls-remote --tags origin 'v0.32.*'` · the `releases/` directory · the upgrade journal · `__version__`@HEAD.

**Expected next slot: `v0.32.83` — EXPECTED, not reserved.** "A missing release dir does NOT mean a free slot; the tag namespace is the authority." A pushed-but-never-staged tag CONSUMES its slot — take the free slot ABOVE it; **tag holes are BURNED, not free**. A burned slot is cured by a NEW slot. **Never re-cut a pushed tag.** The front door owns the cut.

### 3.2 The order (canonical)

1. **Integration tip** — the lane's merged commit on `latest`.
2. **Post-tip BUMP commit ON `latest`** — the bump lands on `latest`, not on the branch.
3. **ANNOTATED tag AT THE BUMP** (== the tip). `git describe --tags --exact-match HEAD` must equal `$VERSION` or stage refuses (`scripts/upgrade/stage.sh:205-209`).
4. **Push with EXPLICIT refspecs** — never `--tags`.
5. **DETACHED stage worktree** at the tag.
6. **Build**: `rm -rf dist/ && bash scripts/upgrade/_build_frontend.sh` (the first stage of a freshly cut tag BUILDS — no `--skip-build`).
7. **Stage**: `ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=$VERSION bash scripts/upgrade/stage.sh live`.

### 3.3 Ref contention

Read the CURRENT local `latest` tip before merging. **CLAIM THE REF ON THE BOARD** (lane, target commit, window). **ONE lander at a time.** Immediately before tagging, RE-READ and ASSERT the tip equals this lane's merged commit.

### 3.4 The version-bearing set (derive — verified at HEAD)

| File | Line | Change |
|---|---|---|
| `pyproject.toml` | `:3` | `version = "0.32.82"` → the new version |
| `daemon/__init__.py` | `:3` | `__version__ = "0.32.82"` → the new version |
| `uv.lock` | `:482` | the root package version line → the new version |
| `tests/test_api.py` | `:227` | `assert data["version"] == "0.32.82"` → the new version |
| `CHANGELOG.md` | top | a new entry describing the lane's change |

**ALL FIVE IN ONE COMMIT.** `frontend/package.json` / `frontend/package-lock.json` are NOT bumped — at HEAD `frontend/package.json:3` is `"0.0.0"`, i.e. the FE files do not carry the project version at this base; the recent gate evidence lists them only as a **byte-identical-to-latest** ASSERTION set. Assert them byte-identical to `latest`.

Verification after the bump: `uv sync --frozen` succeeds; `daemon.__version__` prints the new version; a scoped run of `tests/test_api.py` is GREEN; the `uv.lock` diff touches only the root version line.

### 3.5 `ENSEMBLE_ROLLBACK_SAFE=1` is legitimate ONLY under an EMPTY migration delta

When `ENSEMBLE_ROLLBACK_SAFE` is unset, stage.sh derives it by a FULL-HISTORY destructive-DDL grep over `daemon/migrations/versions/*.sql` and EXITS 78 on legacy trees. This lane adds NO migration, so the explicit `=1` is legitimate — and the emptiness must be COMPUTED AND DISCLOSED:

```
PREV=$(git tag --list 'v*' --sort=-v:refname | sed -n '2p')
git diff --name-status "$PREV" "$VERSION" -- 'daemon/migrations/versions/*.sql'
```

The output MUST be empty. Expected receipt state on legacy trees: `rollback_safe=true source=explicit=true … contains_contract_phase=true` — "`contains_contract_phase=true` is EXPECTED"; the receipt line is **stdout-only (not journaled)**.

### 3.6 The 12 GiB disk gate — do NOT add a second gate, do NOT pre-authorize the bypass

The gate already ships at this base: `STAGE_DISK_MIN_AVAIL_BYTES_DEFAULT=12884901888` (`scripts/upgrade/lib.sh:2409`), the resolver `_stage_disk_min_avail_bytes` (`:2411-2424`), the gate `_stage_disk_headroom_gate` (`:2426`), called at stage ENTRY (`scripts/upgrade/stage.sh:249`, then `export STAGE_ROOT_AVAIL_BYTES` at `:250`) — before the freshness guard, before build/frontend work, before the lock, before any mkdir and before any journal write (so a refusal there is side-effect free).

- `ENSEMBLE_STAGE_MIN_AVAIL_BYTES` is **TEST-ONLY**; an invalid value falls back to the 12 GiB default, never a zero-gate.
- The operator escape is **`ENSEMBLE_STAGE_ALLOW_LOW_DISK=1`** — explicit, LOUD, journaled (`STAGE_HEADROOM_BYPASSED=1` → the `staged` row carries `headroom_bypassed:true`).
- **This plan does NOT pre-authorize the bypass.** If the stage exits 78 at the disk gate: report it as a HOLD, with the measured `root_avail_bytes` and the available headroom, and hand the bypass decision to the OPERATOR. Precedent: release slot v0.32.75 was "STAGE HELD at the 12 GiB disk gate (avail ~9.2 GB)".
- **Do NOT add a second stage disk gate** (POK `qa-spa-03`).

### 3.7 The 4-way sha check + the release receipt

```
releases/$VERSION/ensemble-prod  ==  dist/ensemble-prod  ==  manifest.binary_sha256  ==  sidecar artifact_sha256
```

Record: the `staged` journal row (additive `root_avail_bytes`, and `headroom_bypassed:true` only if the operator authorized the bypass); `manifest.json` (six top-level shas + `pipeline_scripts_floor_commit` + per-file maps); the build-provenance sidecar (`git_head` / `git_dirty` / `artifact_sha256` — re-hashed by stage and never trusted); the release-dir layout (`ensemble-prod`, `agents/`, `frontend/dist/`, `launcher.sh` + `launcher_sha256`, `config.yaml`, `scripts/upgrade/*`, `daemon/plugin_subsystem/`, `manifest.json`; **NO plist ever, NO `.env` ever** inside the release dir).

### 3.8 The NO-PROMOTE invariant

- "staging never touches `current` (that is promote.sh)" (`scripts/upgrade/stage.sh:78`). Assert `ls -l $INSTALL_DIR/current` is UNCHANGED before/after.
- The promote shape — **the thing NOT to run**: `ENSEMBLE_UPGRADE_LIVE=1 VERSION=$V bash scripts/upgrade/promote.sh live --f2-verified-closed` (a `live` target requires BOTH the env guard AND the explicit `--f2-verified-closed` operator flag). The staged release waits for the Emperor's ceremony.
- A staged release is not a live release. If the lane is asked to promote, that is a NEW commission with its own ceremony.

---

### 3.9 Release-notes content (v2 — mandatory)

The `CHANGELOG.md` entry and the release evidence MUST carry:

1. **The two kill-switches**, by name, with defaults and boot-time semantics: `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1`, `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1`. State plainly that **a U1 refusal needs a restart, not a flag flip**.
2. **Per-rule provenance** for the classifier family R1–R4: `PROVISIONAL` or `verified-live`, with the verifying live body's `file:line` + timestamp when verified. Cite P0's `U2 capture: NOT OBTAINED` where applicable.
3. **The U1 canary result**: ACCEPTED (id shape, status) or REFUSED (in which case the release does not exist).
4. **The two no-hop persistence sites** — I5 `daemon/graph.py:3919-3928` and the post-compaction pre-heal `:11243-11256` — and that one-dispatch convergence is **conditional** on compaction preserving the phantom's message id (SC4).
5. **What is deliberately absent**: H3 (duplicate-TM keep-first), probe legs L2/L3, Shape-B declaration de-duplication, the third stub text, the Watchover send probe, the B8 fix (pinned, not fixed unless it trips).
6. **The classifier CHANNEL LIMITATION (F3/F4/U24)**: the normalized family R1–R4 and the harvest WARN run on the **bare `openai.APIError` channel ONLY**. The **400 channel** (`daemon/llm_error_classifier.py:1003`) keeps the four pinned literals **byte-unchanged** ⇒ **a 400-channel body carrying one of the three NEW literals stays TERMINAL** (no `ToolPairingInvalidError`, no reactive heal) — a disclosed limitation, a follow-up. The **`ValueError` 200-body channel** (`llm_error_classifier.py:1087-1106`) is **KNOWN NON-COVERED** by both the family and the harvest.
7. **The SC1(iii) PARTIAL DISCLOSURE (F18)**: **within-message unique declarations and duplicate-`ToolMessage` blocks are NOT enforced on the persisted history** — H3 was dropped, and the Shape-B double-declaration is only made **LOUD** by family R1, not fixed.
8. **The OFF-state scope**: the OFF leg is **lane-suite scoped**; **no whole-tree OFF identity is claimed**. The one intentional additive diagnostic under OFF is the **ungated F29 harvest WARN**.

## 4. Evidence artifacts (the lane's deliverables outside the code)

| Artifact | Path | Owner |
|---|---|---|
| Pre-flight note (seam re-verification + base-leg provenance) | `.agents/shared/planning/tool-pairing-empty-id/` | P0 |
| Reviewer verdict | `.agents/reviewer/RESULTS/<lane>-review.md` | P5 |
| Tester gate evidence (both digests with `(form, sha)`, net-new set, fixed set, isolation, stay-GREEN, wall clock) | `.agents/tester/RESULTS/<lane>-gate.md` | P5 |
| Mutation-matrix evidence (one row per mutation id, with the before/after sha256) | `.agents/tester/RESULTS/<lane>-gate.md` | P4 (produced), P5 (recorded) |
| Release evidence (slot derivation, bump, tag, build, stage receipt, 4-way sha, no-promote proof) | `.agents/shared/planning/tool-pairing-empty-id/release-evidence.md` | P6 |

### 4.7 The U1 canary leg (P0's — spec + verdict taxonomy + the STOP rule)

One minimal call through the **dev** proxy config: **a minimal leading user turn (A3 / D48 — the real wire shape; the user-less list is provider-illegal, 400 `upstream_error_code 1214`, structural ⇒ INCONCLUSIVE)**, an assistant message with ONE `tool_call` id `call_<24 lower hex>` + a matching `tool` message with the same `tool_call_id`. **The request MUST declare a minimal `tools` array** whose single function's name matches the tool_call's name — otherwise a gateway that validates tool_call names against the declared `tools` array rejects for an UNRELATED reason and the verdict is a false REFUSED/ACCEPTED: `tools = [{"type":"function","function":{"name":"ping","description":"returns pong","parameters":{"type":"object","properties":{},"additionalProperties":False}}}]`, tool_call `{"id":"call_<24hex>","type":"function","function":{"name":"ping","arguments":"{}"}}`, tool message `{"role":"tool","tool_call_id":"call_<24hex>","content":"pong"}`.

**Verdict taxonomy (exact):**

| Verdict | Condition | Action |
|---|---|---|
| **ACCEPTED** | HTTP **2xx** and no pairing-400 | P1–P6 proceed |
| **REFUSED** | HTTP **400** whose body matches the **pairing family** (the `ToolPairingInvalidError` family strings) | **STOP** — P1–P6 do not start; no strip-mode pre-build; the leader rules on the fallback |
| **INCONCLUSIVE** | **anything else** (a non-400 4xx/5xx, a timeout, a connection error, a malformed response) | **RETRY — never STOP.** Only a pairing-body refusal stops the lane. **Retry bound (v5): max 3 attempts — after 3 INCONCLUSIVE verdicts ⇒ STOP and report to the leader as BLOCKED (a terminal third state: neither REFUSED nor ACCEPTED; P1–P6 do not start until the leader rules)** |

Hygiene: values from the dev env fence only, **never printed** (name + sha256 prefix), no bare `env`, no project data.

## 5. Verbatim constraints that bind this document

- "Never re-cut a pushed tag. A brief's version slot is NOT a reservation … a burned slot is cured by a NEW slot."
- "read the CURRENT local `latest` tip before merging; claim the ref on the BOARD (lane, target commit, window); ONE lander at a time; re-read and ASSERT the tip equals this lane's merged commit immediately before the tag."
- "Never grep POSTGRES_PASSWORD out of a .env into a transcript — the fence grep leaks the DB password in cleartext. Grep only ENSEMBLE_SELF_ENV, POSTGRES_DB, POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER; report secrets as a sha256 prefix."
- "⛔ `env -u POSTGRES_*` silently unsets NOTHING (bash does not glob env names) — scrub env vars one-by-one; never trust that idiom as a prod fence."
- "⛔ A `#` comment inside a backslash-continued command SPLITS it — `env \` + comment ⇒ bare `env` prints the WHOLE ENVIRONMENT (live keys into transcripts). `bash -n` and grep are blind."
- "⛔ Test scripts must NEVER resolve live-shaped paths (HOME-derived install dirs) — fence via mktemp FAKE_HOME + escape guard; 2 live-install deletions 2026-10-12 before this rule."
- "⛔ Frozen-binary boot smokes from daemon-child shells MUST pin `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` explicitly — `env -u` on it strips the ambient guard and the sweep KILLS LIVE processes."
- "origin/latest f7149382f already ships _stage_disk_headroom_gate (12 GiB, exit 78, ENSEMBLE_STAGE_ALLOW_LOW_DISK) in stage.sh+lib.sh … do not add a second stage disk gate."
- "Report anything you could not verify rather than manufacturing a conclusion."
