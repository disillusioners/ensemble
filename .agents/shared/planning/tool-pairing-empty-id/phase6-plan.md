# Phase 6 — Staged release (bump → annotated tag → detached stage → stage; NO promote) — **v6 (REVISED IN PLACE)**

**Status:** **v6 (in place) — one-liner hygiene: T6.12/T6.13 reordered (T6.12 now precedes T6.13); T6.13 clause (h) cites `gate-and-release.md` §3.9 items 1–8 (item 5 absent-list, item 8 OFF-state scope). No design change.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Hygiene: T6.12/T6.13 order** — T6.12 (NO-PROMOTE invariant) now precedes T6.13 (release-notes content) in the task table, consistent with their dependencies (both depend on T6.11) | task table rows T6.12/T6.13 | one-liner |
| 2 | **Hygiene: T6.13 cites §3.9 items 1–8** — clause (h) added: the release-notes content is aligned with `gate-and-release.md` §3.9 items 1–8 wholesale (item 5 = what is deliberately absent; item 8 = the OFF-state scope) | T6.13 clause (h) | one-liner |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Canary retry bound in the release notes (W1 note 3)** — T6.13 clause (c): INCONCLUSIVE ⇒ retried **max 3**; after 3 ⇒ the lane is **BLOCKED** (reported to the leader; neither REFUSED nor ACCEPTED) — never recorded as a result | T6.13 clause (c) | W1 note 3 |

## Changelog v4

**No v4 body change in this file.** The v4 delta (BLK-1 L1b + BLK-1b rows M41-M45, BLK-2 T-16 corpus, W1 dropped_stray_ids, W2 disjoint switch ranges, W3 D44, S1 carried-TM uuid4, S2 :548 anchor, S3 sibling field in the OFF column, S4 M16 full condition, the ledger closure) lands in the files named per row in `plan-overview.md` Changelog v4. This file's v3 content is unchanged and is NOT regressed.

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F3 / F4** — the release notes MUST carry the **classifier channel limitation**: the family R1–R4 and the harvest WARN run on the **bare `openai.APIError` channel ONLY**; the **400 channel** (`llm_error_classifier.py:1003`) keeps the four pinned literals byte-unchanged ⇒ **a 400-channel body carrying one of the three NEW literals stays TERMINAL** (no reactive heal); the **`ValueError` 200-body channel** (`:1087-1106`) is **KNOWN NON-COVERED** by both the family and the harvest | T6.13 clause (f) · AC6.13 | F3, F4 |
| 2 | **F18** — the release notes MUST carry the **SC1(iii) partial disclosure**: within-message unique declarations and duplicate-`ToolMessage` blocks are **NOT enforced** on the persisted history; H3 was dropped; the Shape-B double-declaration is only made **LOUD** by family R1, not fixed | T6.13 clause (g) · AC6.13 | F18 |
| 3 | **F15** — the canary result in the release notes distinguishes **ACCEPTED** (with the id shape and status), **REFUSED** (⇒ no release exists) and **INCONCLUSIVE** (⇒ retried, never recorded as a result) | T6.13 clause (c) | F15 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **T6.13 NEW — release notes content**: the two kill-switch names + defaults, the PROVISIONAL/verified-live label per family rule, the U1 canary result, and the two no-hop persistence sites | Operators must be able to read the staged release and know what it claims and what it does not | SC8, U2/U14, U9 |
| 2 | Procedure unchanged (bump → annotated tag at the bump → explicit refspecs → detached stage → build → stage; NO promote) | The release mechanics were never the defect | D33-D38 |


**Objective:** produce a **staged** release for the lane's change and nothing more. The Emperor's ceremony owns the flip: `scripts/upgrade/promote.sh` is named in this plan ONLY as the thing NOT to run.

**Depends on:** Phase 5 (the gate verdict — a `REJECTED` reviewer verdict blocks this phase)
**Owns (files):** `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482`, `tests/test_api.py:227`, `CHANGELOG.md`; `.agents/shared/planning/tool-pairing-empty-id/release-evidence.md` (NEW)

---

## 2. Decisions (this phase's slice)

| ID | Decision | Rationale (source) | Rejected alternatives |
|---|---|---|---|
| D33 | The version slot is DERIVED LIVE at cut time and is NEVER reserved | POK `release-03` / `research/gates-release-conventions.md` §2.2 — "the version slot is claimed by cutting the local annotated tag at the merge tip at stage time — never reserved in advance." | Trusting the brief's `v0.32.83` as a reservation |
| D34 | The bump is a POST-TIP commit ON `latest`, and the ANNOTATED tag sits AT that bump (= the tip) | POK `release-01` + POK `landing-02`; `git describe --tags --exact-match HEAD` must equal `$VERSION` (`stage.sh:205-209`) | Tagging at a merge commit while the bump lands later |
| D35 | The version bump touches FIVE files in ONE commit | At HEAD `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482` carry the literal; `tests/test_api.py:227` ASSERTS it; `CHANGELOG.md` carries the entry. `frontend/package.json:3` is `"0.0.0"` | Bumping only `pyproject.toml` |
| D36 | `ENSEMBLE_ROLLBACK_SAFE=1` is passed EXPLICITLY, and only because the tag-to-tag migration delta is EMPTY | When unset, stage.sh derives it by a FULL-HISTORY destructive-DDL grep over `daemon/migrations/versions/*.sql` and EXITS 78 on legacy trees | Letting stage.sh derive it |
| D37 | The 12 GiB disk gate is NOT duplicated and its bypass is NOT pre-authorized | The gate already ships (`stage.sh:249`, `lib.sh:2426`; POK `qa-spa-03`); `ENSEMBLE_STAGE_ALLOW_LOW_DISK=1` is a LOUD OPERATOR decision journaled `headroom_bypassed:true` | Adding a second gate; pre-authorizing the bypass |
| D38 | NO live promote | "staging never touches `current` (that is promote.sh)" (`stage.sh:78`) | Running `promote.sh` |


---

## 3. Tasks

| ID | Task | Exact change / action | Touchpoints | Depends on | Risks carried | AC |
|---|---|---|---|---|---|---|
| T6.1 | Merge the lane tip onto `latest` (ONE lander) | Read the CURRENT local `latest` tip before merging; CLAIM THE REF ON THE BOARD (lane, target commit, window) — ONE lander at a time; merge the lane tip; re-read and ASSERT the tip equals this lane's merged commit immediately before tagging | git refs | T5.10 | R11 | AC6.1 |
| T6.2 | Derive the version slot LIVE | Enumerate: `git tag --list 'v*' --sort=-v:refname`; `git ls-remote --tags origin 'v0.32.*'` (remote truth); the `releases/` directory; the upgrade journal; `__version__`@HEAD. EXPECTED next slot: `v0.32.83` — derived, NOT reserved. A burned slot is cured by a NEW slot. Never re-cut a pushed tag | git refs, `releases/`, journal | T6.1 | R11 | AC6.2 |
| T6.3 | Make the post-tip BUMP commit on `latest` | Update `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482` (the root package version line), `tests/test_api.py:227` (the version literal assertion), and add a `CHANGELOG.md` entry describing the lane's change. ALL FIVE in ONE commit. Assert the FE files are byte-identical to `latest` (they do not carry the project version at this base) | F26 | T6.2 | R10 | AC6.3 |
| T6.4 | Verify the bump is consistent | `uv sync --frozen` succeeds against the edited lock; `python -c "import daemon; print(daemon.__version__)"` prints the new version; a scoped run of `tests/test_api.py` is GREEN (this is the leg that would otherwise red on the bump); the `uv.lock` diff touches ONLY the root version line | (verification) | T6.3 | R10 | AC6.4 |
| T6.5 | Cut the ANNOTATED tag AT THE BUMP | The annotated tag sits AT the bump commit (== the tip). Immediately before tagging, re-read and ASSERT the tip equals this lane's merged commit (ref contention). `git describe --tags --exact-match HEAD` must then equal `$VERSION` — otherwise stage refuses (`stage.sh:205-209`). Never re-cut a pushed tag | git refs | T6.4 | R11 | AC6.5 |
| T6.6 | Push with EXPLICIT refspecs | Push the branch and the tag with explicit refspecs — NEVER `--tags` | git refs | T6.5 | — | AC6.6 |
| T6.7 | Assert the EMPTY tag-to-tag migration delta | `PREV=$(git tag --list 'v*' --sort=-v:refname \| sed -n '2p')`; `git diff --name-status "$PREV" "$VERSION" -- 'daemon/migrations/versions/*.sql'` MUST BE EMPTY. Only then is `ENSEMBLE_ROLLBACK_SAFE=1` legitimate; disclose the (empty) delta in the evidence | git | T6.5 | — | AC6.7 |
| T6.8 | Build in a DETACHED stage worktree | Create a DETACHED worktree at the tag; `rm -rf dist/ && bash scripts/upgrade/_build_frontend.sh` (the first stage of a freshly cut tag BUILDS — no `--skip-build`); then stage | stage worktree | T6.6, T6.7 | — | AC6.8 |
| T6.9 | Stage (NO promote) | `ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=$VERSION bash scripts/upgrade/stage.sh live`. Record the exit code. Exit 0 ⇒ staged (or idempotently re-staged). Exit 78 ⇒ a documented refusal — the 12 GiB disk gate is the EXPECTED hold point; report it as a HOLD with the measured `root_avail_bytes`, and do NOT re-run with `ENSEMBLE_STAGE_ALLOW_LOW_DISK=1` on your own authority (that is the OPERATOR's decision, journaled as `headroom_bypassed:true`). Do NOT add a second disk gate | stage worktree | T6.8 | R12 | AC6.9 |
| T6.10 | 4-way sha check | `releases/$VERSION/ensemble-prod` == `dist/ensemble-prod` == `manifest.binary_sha256` == the build-provenance sidecar's `artifact_sha256`. Record all four | release dir | T6.9 | — | AC6.10 |
| T6.11 | Record the stage receipt + evidence | Record: the `staged` journal row (with `root_avail_bytes`, and `headroom_bypassed:true` IF and ONLY IF the operator authorized the bypass), the `manifest.json` six top-level shas + `pipeline_scripts_floor_commit`, the build-provenance sidecar, `rollback_safe=true source=explicit=true` (the receipt line is STDOUT-ONLY, not journaled), `contains_contract_phase=true` being EXPECTED on legacy trees, the release-dir layout, and the absence of any plist and of any `.env` inside the release dir | `release-evidence.md` (NEW) | T6.10 | — | AC6.11 |
| T6.12 | Assert the NO-PROMOTE invariant | Assert `current` is UNCHANGED (`ls -l $INSTALL_DIR/current` before/after) and that no `promote.sh` invocation occurred. The staged release waits for the Emperor's ceremony | release dir | T6.11 | — | AC6.12 |
| T6.13 | **Write the release-notes content (v3)** | The `CHANGELOG.md` entry and `release-evidence.md` MUST carry: (a) the **two** kill-switch names with their defaults (`ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS=1`, `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1`) and the boot-time semantics; (b) the **PROVISIONAL / verified-live** label per family rule (R1–R4) with P0's `U2 capture: NOT OBTAINED` cited where applicable; (c) the **U1 canary result** (ACCEPTED, with the id shape and status; REFUSED ⇒ no release exists; INCONCLUSIVE ⇒ retried **max 3 attempts, then the lane is BLOCKED** — a terminal third state reported to the leader, neither REFUSED nor ACCEPTED — and never recorded as a result); (d) the **two no-hop persistence sites** (I5 `graph.py:3919`, post-compaction pre-heal `:11243`) and the CONDITIONAL nature of one-dispatch convergence; (e) that H3/L2/L3 are absent from this release; **(f) the CLASSIFIER CHANNEL LIMITATION (F3/F4/U24) — the normalized family R1–R4 and the harvest WARN run on the bare-`openai.APIError` channel ONLY: the 400 channel (`llm_error_classifier.py:1003`) keeps the four pinned literals byte-unchanged, so a 400-channel body carrying one of the three NEW literals stays TERMINAL (no reactive heal); the `ValueError` 200-body channel (`:1087-1106`) is KNOWN NON-COVERED by both the family and the harvest**; **(g) the SC1(iii) PARTIAL DISCLOSURE (F18) — within-message unique declarations and duplicate-`ToolMessage` blocks are NOT enforced on the persisted history: H3 was dropped and the Shape-B double-declaration is only made LOUD by family R1, not fixed**; **(h) the release-notes content is aligned with `gate-and-release.md` §3.9 items 1–8 wholesale** — in particular item 5 ("What is deliberately absent": H3/L2/L3, Shape-B de-dup, third stub text, Watchover send probe, B8 fix) and item 8 ("The OFF-state scope": lane-suite scoped, the ungated F29 harvest WARN is the one additive diagnostic); **(i) the harvest redaction BROADENED to hyphen-bearing values (`sk-live-…` pinned) as well as narrowing the false-positive class** | `CHANGELOG.md`, `release-evidence.md` | T6.11 | — | AC6.13 |

---

## 4. Acceptance criteria

| ID | Criterion |
|---|---|
| AC6.1 | The ref was claimed on the board, ONE lander merged, and the tip was re-read and ASSERTED immediately before tagging |
| AC6.2 | The slot was derived LIVE from local tags + origin tags + `releases/` + the journal + `__version__`@HEAD; the chosen slot is recorded with its derivation; no pushed tag was re-cut |
| AC6.3 | `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482`, `tests/test_api.py:227` and a `CHANGELOG.md` entry changed in ONE commit; the FE files are byte-identical to `latest` |
| AC6.4 | `uv sync --frozen` succeeds; `daemon.__version__` prints the new version; `tests/test_api.py` is GREEN; the `uv.lock` diff touches only the root version line |
| AC6.5 | The annotated tag sits AT the bump commit; `git describe --tags --exact-match HEAD` == `$VERSION` |
| AC6.6 | The push used explicit refspecs (no `--tags`) |
| AC6.7 | The tag-to-tag `daemon/migrations/versions/*.sql` delta is EMPTY and disclosed in the evidence |
| AC6.8 | The build ran in a DETACHED stage worktree after `rm -rf dist/` and `bash scripts/upgrade/_build_frontend.sh` |
| AC6.9 | The stage command ran with `ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=$VERSION`; the exit code is recorded; a 78 is reported as a HOLD (never as PASS, never as a self-authorized bypass) |
| AC6.10 | The 4-way sha check is recorded and equal |
| AC6.11 | The evidence doc carries the journal row, the manifest shas, the sidecar, the rollback-safety receipt and the release-dir layout |
| AC6.12 | `current` is unchanged and no promote occurred |
| **AC6.13** | The release notes carry the two switch names + defaults, the per-rule PROVISIONAL labels, the canary result, the two no-hop sites, the H3/L2/L3 absence, **the classifier channel limitation (400 channel byte-unchanged ⇒ a NEW-literal 400 body stays terminal; the `ValueError` 200-body channel known non-covered)**, **and the SC1(iii) partial disclosure (within-message uniqueness / duplicate-TM blocks not enforced on the persisted history; H3 dropped; family R1 makes it loud, not fixed)** |

---

## 5. Tests owned

None. P6 runs one scoped test leg (`tests/test_api.py`) to prove the bump is consistent — it authors nothing.

## 6. Risks carried

- **R11** (wrong/burned slot): derived live, never reserved; never re-cut.
- **R12** (disk gate hold): reported as a HOLD with the measured headroom; the bypass is the operator's call.
- **R10** (version literal): all five files in one commit; the scoped leg proves it.

## 7. Exit evidence (pasteable)

```
git tag --list 'v*' --sort=-v:refname | head -5
git ls-remote --tags origin 'v0.32.*' | tail -5
git describe --tags --exact-match HEAD
git diff --name-status "$(git tag --list 'v*' --sort=-v:refname | sed -n '2p')" "$(git tag --list 'v*' --sort=-v:refname | sed -n '1p')" -- 'daemon/migrations/versions/*.sql'
grep -n "version" pyproject.toml | head -2
grep -n "__version__" daemon/__init__.py
grep -n "0\.32\.8" tests/test_api.py
ls -l "$INSTALL_DIR/current"
sha256sum "releases/$VERSION/ensemble-prod" "dist/ensemble-prod"
```

The `git diff` over the migrations MUST print nothing. The `current` symlink MUST be unchanged.
