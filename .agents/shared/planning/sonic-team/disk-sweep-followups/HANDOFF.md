# HANDOFF-v2 — disk-sweep-followups

Commission: `disk-sweep-followups` (Ari, front door, 2026-12-06) — "CORRECTED SMALL FOLLOW-UP", superseding cancelled job `7cc5a135`. THREE small items, nothing else.
Base: `origin/latest` @ `917c0bd520a6c880df36acf9b15cca76a8074b07` (re-derived at plan-open: `origin/latest` == `917c0bd52`; the main checkout was DETACHED at `bf4bfde6e` and dirty — read-only object access only, never worked in).
Feature branch: `feature/disk-sweep-followups` · CODE tip `8f61a1744a839cddfffdd33413a7376ca08ca8a7` (the three modules merged) · this HANDOFF is ONE commit on top of the code tip — the BRANCH tip is the commit that carries this file.
Code diff range: `917c0bd52..8f61a1744` · full branch range: `917c0bd52..<branch tip>` (the code range + this HANDOFF commit).
Landing state: **integration branch only.** The merge into `latest` and the push are HELD for sonic-leader (front door's order). No tag, no stage, no promote, no version bump.
Complexity verdict: **low** (no override).

## Files touched across modules

Union of the three module file lists, per-module grouping preserved. No file was touched by two modules — the partition is disjoint by construction, so no merge-order hazard materialised.

- **m1 `dsf-m1-skill-repin`** (slot 1) — `agents/giter/skills-template/worktree-reclaim.md` (ONE line changed: `:458`, numstat 1/1) · `tests/unit/test_worktree_reclaim_skill_pin.py` (NEW, 281 lines)
- **m2 `dsf-m2-tripwire-skip`** (slot 2) — `tests/unit/test_disk_class_budget.py` (numstat +10/−2, confined to `:468-478`)
- **m3 `dsf-m3-packs-scratch`** (slot 3) — `.agents/tester/PACKS.md` (ONE line, numstat 1/1, invocation cell only)
- **integration artifact (this file)** — `.agents/shared/planning/sonic-team/disk-sweep-followups/HANDOFF.md`

## What changed

**Item 1 — the giter skill's detector citation is re-pinned and is now CHECKABLE.**
`agents/giter/skills-template/worktree-reclaim.md:458` cited blob sha256 `7b7951c03592992f3e2a49202a8f97a373e361e91033b3615b97b9c4b3200f73` — STALE — and named **no commit at all**, so the digest named no object and could not be re-derived or checked. It now cites the live pair carried by the wrapper's `:=` defaults (`scripts/maintenance/run_disk_inflight_detector.sh:43-44`) and the wrapper test's constants (`tests/unit/test_run_disk_inflight_detector_wrapper.py:59-60`):

> BEFORE: "The wrapper verifies the pinned git object (cat-file -t == commit; cat-file -e path) and the blob sha256 (7b7951c0…) BEFORE executing"
> AFTER: "The wrapper verifies the pinned git object — pinned commit `00fda63df21fe2df0a99791eebf921cb6635ab82` (cat-file -t == commit; cat-file -e path `scripts/maintenance/disk_inflight_detector.py`) — and the blob sha256 `5193e6dfc0484f7388b5f50d22b0a125cdb149b4b3b1fabe370702d01a4b9f32` of that path at that commit BEFORE executing"

**Before/after evidence (RED-first, then GREEN, then mutation):**
- **RED (pre-edit text):** the new test ran `5 failed, 1 passed` — verbatim: `AssertionError: the giter skill's detector citation must name EXACTLY ONE commit sha (found 0) — a citation with no commit names no object, so its digest cannot be re-derived or checked`. The single passing leg was digest-PRESENCE (the stale digest was present, just unanchored); the staleness itself is what the mutation proves.
- **GREEN (post-edit):** `6 passed`.
- **Commit<->blob binding, independently re-derived at plan-open** (four legs, all equal): `sha256(detector blob @00fda63df)` == `sha256(@917c0bd52)` == `sha256(@917c0bd52^1)` == `sha256(@298441dcc)` == `5193e6df…` ⇒ the pinned COMMIT does carry the pinned BLOB.
- **`:462` is BYTE-IDENTICAL** (sha256 `9913cdb9869d72e673d96c9c8820dab2201a8dc6d0f47986cc0f8f33daa33ece` at both revisions) — the `measurement == "ok"` paragraph and its 17-input truth table (`tests/unit/test_disk_inflight_census_caller_contract.py`, 11 passed) are untouched. No `## ` heading was introduced inside `## Detector invocation`, which is what that contract test splits on.
- **Mutation proof (mutate-then-restore, both restored byte-identical, sha256 `7b3bbe…` re-asserted via `sha256sum -c`):** one hex char of the cited DIGEST flipped → `2 failed, 4 passed` — verbatim: "the giter skill cites blob sha256 6193e6df…, but the detector blob at the commit it names (00fda63df…) hashes to 5193e6df… — the citation is STALE"; one hex char of the cited COMMIT flipped → `4 failed, 2 passed` ("not a commit object in this repository (git cat-file -t: rc=128)" / "does not carry scripts/maintenance/disk_inflight_detector.py").
- **The new test binds the SKILL TEXT, not a second copy of the pin.** It parses the commit and the digest OUT of the citation paragraph (scoped to the `## Detector invocation` section, then the single line mentioning `blob sha256`; standalone 40-hex / 64-hex tokens with look-around guards), then proves them against the local git object db: the commit resolves as type `commit` AND is an ancestor of HEAD; `git cat-file -e <commit>:<path>` succeeds; `sha256(git show <commit>:<path>)` == the cited digest. No wrapper constant is copied into the test. Git access is bytes-mode (a text pipe would normalise newlines and hash something the wrapper never hashed), `cwd=REPO_ROOT`, local object db only.

**Item 2 — the executability drift tripwire now FAILS instead of skipping green.**
`tests/unit/test_disk_class_budget.py:470` held the file's last remaining `pytest.skip` ("policy body does not yet carry the Executability column"). The file's own header (`:8-13`) says the tripwire must FAIL, never SKIP — a skip is a green-looking pass (pytest exits 0 with the leg skipped), exactly the failure mode the tripwire exists to prevent. The 2-line skip block is now a 10-line hard assert whose message names the DISARMED tripwire ("POLICY TRIPWIRE DISARMED, NOT PASSING: … parsed 0 classes … the tripwire is OFF … this leg must FAIL, never SKIP"). Diff = +10/−2, confined to `:468-478`; no other line touched, no reformatting.
- **MEASUREMENT FIRST (the policy-column question):** `mod.parse_policy_executability(POLICY_PATH)` returns **10 classes**, values identical to the code side; the live policy `agents/ari/skills-template/resource-threshold-response.md` (v1.3.2) DOES carry the Executability column — header at `:306`, rows `:308-317`, closed vocabulary at `:149`. ⇒ the skip branch was **UNREACHABLE** and the conversion introduces **NO new red**.
- **Before/after, in isolation:** the node was `1 passed` before and `1 passed` after (it never skipped on the live policy); the whole file is `45 passed, 0 skipped`; together with `tests/unit/test_resource_threshold_response_revision.py` → `69 passed`.
- **Teeth proof (column-less temp policy copy, scratch, uncommitted, removed; the repo file's sha256 unchanged by the proof):** OLD site = **`1 skipped, rc=0`** (the green-looking pass this leg exists to prevent) → NEW site = **`1 failed, rc=1`** with the DISARMED message; the whole NEW file on that same column-less policy = `1 failed, 44 passed, rc=1`.

**Item 3 — the fence pack row no longer pins pytest's basetemp inside the registered worktree.**
`.agents/tester/PACKS.md` row `disk_sweep_fence_unit_test` (line 75) now carries `ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"` in its env list (inserted after `PYTHONDONTWRITEBYTECODE=1`, before `timeout 300`) — a `/tmp` path, i.e. OUTSIDE the repo. Exactly one line changed (numstat 1/1); the Scope / Last run / Status cells are byte-identical; the existing per-variable env scrub (`env -u POSTGRES_DB -u POSTGRES_HOST …`) is untouched. The repo already honours the override (`conftest.py:57-59` `SCRATCH_ROOT_ENV`, `conftest.py:88-93` `_scratch_root()`), so **no harness change was needed or made** — `conftest.py` is out of scope.
- **Why:** the suite reds (21 failures) from ANY registered worktree because the root conftest pins pytest's basetemp INSIDE the registered worktree; the same suite is 83/83 green with an outside-repo scratch root — a harness artefact that trains people to ignore reds.
- **Verification, from a REGISTERED worktree** (the module worktree, row invocation verbatim with `cd <worktree>` substituted): **rc 0 → 83 passed in 38.60 s** (in-pytest wall clock; command wall ~50 s incl. collection; no failed / skipped / deselected).
- **Scratch evidence:** the worktree's `.pytest-scratch` was **absent before AND after** the run, and the conftest session dir `session-20261206T110039-3927163-de32e1` (carrying `.session-pid` = 3927163, plus the per-test basetemp dirs) materialised under the mktemp root `/tmp/tmp.0t25gu2woE` ⇒ the basetemp is provably NOT the registered worktree's `.pytest-scratch`.
- **Re-verified on the MERGED tree** (integration turn, the row's env verbatim): **83 passed in 30.98 s**.

**Integration seam (created by my merge, not by any module):** the three module branches were merged `--no-ff` in slot order (m1 → m2 → m3) into `feature/disk-sweep-followups`. All three merges were conflict-free (`ort` strategy, rc=0) — expected, since the file sets are disjoint. Quick checks between merges, all on the merged tree: pin test + census caller contract `17 passed`; converted file `45 passed`; fence suite with the new PACKS env `83 passed`.

## What is UNTESTED

- **The full `tests/unit` suite was not run** — only the scoped checks named above (the tester owns full execution). The merged tree has not been through the house's shard packs.
- **The new pin test has never run as part of a full-collection run** — it was executed as an explicit path selection. Its behaviour under the repo's loose-unit glob (and under the house's default `addopts = -m 'not integration and not postgres and not slow and not conformance'`) is not exercised.
- **The skill↔wrapper cross-check leg is not exercised by the wrapper's own suite** — it exists only in the new test (see the deviation in Known risks).
- **Item 2's converted assert proves only that the column PARSED non-empty.** A policy that carries the column but is missing one class key still skips that key in the comparison loop (the pre-existing `if k in policy_exec` shape at `:452-457` is unchanged). The new assert does not close that hole.
- **Item 3: the baseline 21-red shape was NOT re-measured** — reproducing it deliberately writes `.pytest-scratch` into a registered worktree. The env var's effect is evidenced instead by the 83/83 runs plus the scratch-path evidence (`.pytest-scratch` absent; session dir under the mktemp root).
- **The PACKS row's `cd <worktree>` placeholder** means the row was exercised with a substituted path (as designed); the literal placeholder form was never executed.
- **No live-system behaviour was exercised**: the detector wrapper was never executed against a live DB, and the skill's invocation advice was not run end-to-end. All item-1 evidence is object-db level (by design — the pin is about the citation, not the invocation).

## Known risks

- **KNOWN RESIDUAL (item 1) — disclosed, NOT fixed, per the commission.** The same `:458` line still says "`$2` = DB name (REQUIRED)", which is now **false**: the wrapper documents an option-shaped `$2` as the no-DB fallback, and a genuinely absent `$2` refuses at rc 2. The text was left exactly as-is. A reader who follows it literally will supply a DB name where none is required.
- **SIBLING VACUOUS GREEN (item 2) — reported, NOT changed, per the commission.** `test_drift_tripwire`'s own `if not policy_exec: pass` branch (`:447-452`) is still a vacuous green: measured `1 passed, rc=0` on the same column-less policy. It is now covered only INDIRECTLY (the sibling leg fails loudly in the same condition) and still passes silently when run in isolation. Same class as the site the commission named; out of scope by name.
- **DEVIATION FROM THE BRIEF (item 1) — flagged for the reviewer/tester.** The module added a 6th leg beyond the commission's binding (skill ↔ git object): a **cross-check against the wrapper's LIVE `:=` defaults**, read at runtime from `scripts/maintenance/run_disk_inflight_detector.sh` (no constant copied). Claims 1-5 alone leave the skill self-consistent-but-wrong when the wrapper is re-pinned — which is how this defect arose. The cost: a future wrapper re-pin turns THIS test RED until the skill is re-pinned. That is an intended tripwire, but it is a new red surface that no other leg owns. The commission's required binding is fully satisfied without it; drop this leg if the reviewer wants the test strictly scoped.
- **PACKS row Status / Last-run cells still carry the pre-change figures** (28.33 s, `2026-12-02 @ 193fa1cc6`) and do not mention the new env var. The commission scoped the edit to the invocation cell only; the re-stamp belongs to the tester.
- **`$(mktemp -d)` roots accumulate under `/tmp`** until reboot / tmp-sweep — the same lifecycle as any manual invocation; the conftest's own retention sweep applies inside them.
- **The 21-red worktree artefact is fixed for the PACK ROW ONLY.** Any other caller invoking `tests/unit/test_disk_sweep_fence.py` directly from a registered worktree without the env var still hits it. `conftest.py` was out of scope and is untouched.
- **PRE-EXISTING, NOT IN SCOPE (observed, not fixed here):** `tests/unit/test_disk_inflight_detector_degraded_measurement.py::test_the_disk_fields_never_read_a_degraded_payload_clean` reds on this host because its fixture carries the live statvfs reading and `/` is at 91 % (≥ the 90 % threshold the naive-consumer hazard assumes) — host-state dependent, unrelated to these three items.
- **PROCESS SEAM — plan-open `explore()` timed out.** The single per-commission knowledge read failed after 300 s (`Agent timed out after 300.0s`, explorer instance `44d22216`, which later terminated). Per the ONE-call bound it was not retried, so **no stored experience was ingested into the module briefs**; they carried the commission's own context plus direct source reads. Anomaly filed (`dd8dde61-6d3e-4652-87f6-ead85352fd53`). The one blind spot this leaves: any trap that exists ONLY in the RAG store and not in the source or the commission is not covered by the briefs.
- **LANDING IS HELD, SO THE CLOSE GATE CANNOT PASS YET.** `origin/latest` is still `917c0bd52`; the feature tip is not an ancestor of it, so G1 fails on every worktree this lane created. Close-Gate receipts (integration turn, measured — G2 clean, G4 unoccupied, G3 ours+unprotected, **G1 fail**):
  - `wt-refuse: path=/home/nea/ensemble-src-wt-dsf-integration branch=feature/disk-sweep-followups tip=8f61a174 guards=G1 reason=tip-not-on-origin/latest-merge-held-by-front-door-order rc=0 kv=none (rows retained for the close at the merge+push turn)`
  - `wt-refuse: path=/home/nea/ensemble-src-wt-dsf-m1-repin branch=dsf/m1-skill-repin tip=a1c682a0 guards=G1 reason=tip-not-on-origin/latest-merge-held-by-front-door-order rc=0 kv=none (rows retained)`
  - `wt-refuse: path=/home/nea/ensemble-src-wt-dsf-m2-tripwire branch=dsf/m2-tripwire-skip tip=bb09f6bb guards=G1 reason=tip-not-on-origin/latest-merge-held-by-front-door-order rc=0 kv=none (rows retained)`
  - `wt-refuse: path=/home/nea/ensemble-src-wt-dsf-m3-packs branch=dsf/m3-packs-scratch tip=3e28c59b guards=G1 reason=tip-not-on-origin/latest-merge-held-by-front-door-order rc=0 kv=none (rows retained)`
  - `registry: before=95 after=95`
  The four trees are left UNTOUCHED (no `--force`, no `git worktree remove`, no `git branch -d`) and their census rows (`wt.claim.dsf-*`, `wt.active.*`) are retained deliberately: they close at the merge+push turn, once the tip is on `origin/latest` and G1 can pass.

## How to verify

On the MERGED tree (`feature/disk-sweep-followups` @ `8f61a1744a839cddfffdd33413a7376ca08ca8a7`). Use an OUTSIDE-repo scratch root (the item-3 lesson applies to every command below).

```bash
cd <worktree-at-8f61a1744>
export ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)"

# ITEM 1 — the skill-text pin (6 nodes) + the census caller contract (11) => 17 passed
/home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_worktree_reclaim_skill_pin.py \
  tests/unit/test_disk_inflight_census_caller_contract.py

# ITEM 2 — the converted drift-tripwire file => 45 passed, 0 skipped
/home/nea/ensemble-src/.venv/bin/python -m pytest -q -p no:cacheprovider \
  tests/unit/test_disk_class_budget.py

# ITEM 3 — the fence pack row, verbatim from .agents/tester/PACKS.md => 83 passed
cd <worktree-at-8f61a1744> && env -u POSTGRES_DB -u POSTGRES_HOST -u POSTGRES_USER \
  -u POSTGRES_PASSWORD -u POSTGRES_PORT -u DATABASE_URL -u DATABASE_URL_POSTGRES \
  -u ENSEMBLE_CONFIG ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 \
  PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT="$(mktemp -d)" timeout 300 \
  /home/nea/ensemble-src/.venv/bin/pytest tests/unit/test_disk_sweep_fence.py \
  --tb=short -q -p no:cacheprovider

# read the re-pinned citation (must name commit 00fda63df… and blob 5193e6df…)
sed -n '458p' agents/giter/skills-template/worktree-reclaim.md

# the binding, proven directly (the computation the wrapper performs):
git show 00fda63df21fe2df0a99791eebf921cb6635ab82:scripts/maintenance/disk_inflight_detector.py | sha256sum
#   => 5193e6dfc0484f7388b5f50d22b0a125cdb149b4b3b1fabe370702d01a4b9f32

# TEETH PROOF (optional, mutate-then-restore): flip ONE hex char of the digest
# cited in the skill -> the pin test MUST go RED ("the citation is STALE");
# restore byte-identical and re-run -> GREEN.
```

Code diff to review: `git diff 917c0bd52..8f61a1744` — 4 files (skill paragraph, new pin test, converted tripwire site, PACKS row). Full branch diff (code + this HANDOFF): `git diff 917c0bd52..<branch tip>` — 5 files.

## Bash-raises used

none. Every command ran inside the default 600 s budget; the fence suite ran under the row's own `timeout 300` (30.98 s in-pytest on the merged tree). No `proc` background job was needed; no command exceeded the default.

## Complexity self-assessment

**low** — the verdict assessed at plan-open (before any dispatch) and unchanged after integration. No override was requested or applied.

Rationale: three small, independent, disjointly-filed edits (one skill paragraph + one new 281-line test file; one skip→assert conversion; one markdown line), each verifiable with local commands well inside the bash budget, with no schema/migration, no live-system interaction, no cross-module coupling, and no tag/stage/promote/version-bump in scope. The heaviest element is item 1's new pin test — a self-contained file that reads the local object db — and its RED-first discipline is what bounds it.

Two facts recorded so the verdict is not read as softer than it is: the plan-open `explore()` TIMED OUT (no stored experience reached the briefs — see Known risks), and the module added a 6th cross-check leg beyond the brief's letter (a deliberate, disclosed deviation, not scope creep I authorised). Neither changed the band; both are disclosed above so the reviewer can judge them on the evidence.
