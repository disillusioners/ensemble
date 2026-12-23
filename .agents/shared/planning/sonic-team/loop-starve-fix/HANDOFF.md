HANDOFF_PATH = .agents/shared/planning/sonic-team/loop-starve-fix/HANDOFF.md

# HANDOFF-v2 — LIVE EVENT-LOOP STARVATION FIX (PART A) + READINESS LOOP-LAG ADVISORY (ARM NOTHING) + PART B (PLAN ONLY) + HOUSE RELEASE CUT v0.32.135

- **Commission:** live event-loop starvation fix — PART A implement + readiness advisory (advisory only, arm nothing) + PART B plan-only + house release cut (stage, NO promote).
- **Lane:** sonic-developer. **Repo:** /home/nea/ensemble-src. **Task worktree:** /home/nea/ensemble-src-wt-loop-starve, branch `sonic/loop-starve-fix`.
- **Lane base:** `0e941e678` (= origin/latest = tag v0.32.134 at dispatch). **Integration tip:** the handoff commit itself (this file's commit) — `git rev-parse HEAD`; it is the tip that carries the release tag `v0.32.135`.
- **Landed sibling base:** the sibling lane's `origin/latest` moved to `0268723849` under this lane; it was landed as merge `12edcb514` (27 files, FULLY DISJOINT from this lane's files — rag-health-probe engine migration / event-registry / maintenance-jobs) and the gates were re-run on the landed tip.
- **Release slot:** `v0.32.135` — re-derived LIVE twice (`git ls-remote --tags origin 'refs/tags/v0.32.13*'`): v0.32.134 is the highest published tag, `refs/tags/v0.32.135` is ABSENT, so `.135` was the next genuinely free slot. No slot was forced and no pushed tag was re-cut.
- **Complexity verdict:** MEDIUM (two behavioural modules with disjoint file sets + one docs module + one mechanical release vehicle; additive-only advisory; no schema/migration; no live-state mutation).
- **Tag placement (DISCLOSED DEVIATION):** the commission said "the annotated tag at the bump commit". The tag is placed at the INTEGRATION TIP (this handoff commit), NOT at the bump commit `beaadcb91`: the stage's L1 tip-identity guard (`scripts/upgrade/lib.sh:5870` `_tip_sha` + `stage.sh:261` `HEAD_SHA` + `_verify_tip_identity`) requires the staging tree's HEAD == `origin/latest` WITH the tag at HEAD, so a tag below the tip cannot be staged without the `--allow-stale-stage` override (which the house forbids on the normal path). The bump commit `beaadcb91` is an ANCESTOR of the tag.

## Files touched across modules

**Module A — `reconcile-offload`** (branch `sonic/A-reconcile-offload` @ `dfb5612b9`; merged `--no-ff` as `652bafaba`):
- `daemon/tools/bash.py` (+54/−2)
- `daemon/services/ephemeral_bash.py` (+66/−1)
- `daemon/services/ephemeral_manifest.py` (+79/−4)
- `tests/unit/tools/test_ephemeral_reconcile_offload.py` (NEW, 414 lines, 37 tests)
- `tests/unit/tools/measure_ephemeral_reconcile_cost.py` (NEW, 225 lines, standalone harness — no `test_` prefix)

**Module R — `readiness-loop-advisory`** (branch `sonic/R-readiness-loop-advisory` @ `d7328305e`; merged `--no-ff` as `b2ad41446`):
- `daemon/services/readiness.py` (+316)
- `daemon/api.py` (+113)
- `daemon/services/wedge_capture/watchdog.py` (+39/−1)
- `tests/unit/services/test_readiness_loop_advisory.py` (NEW, 525 lines)

**Module B — `part-b-token-count-plan`** (branch `sonic/B-part-b-plan` @ `48f7dde0f`; merged `--no-ff` as `7e761230d`):
- `.agents/shared/planning/sonic-team/loop-starve-fix/part-b-token-count-offload-plan.md` (NEW, 696 lines, 9 sections)

**Module C — `release-bump` (house 5-file vehicle)** (branch `sonic/C-release-bump` @ `beaadcb91`; merged `--no-ff` as `a99bce09c`):
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (own-package version line only — the diff is EXACTLY ONE hunk), `CHANGELOG.md`

**Landed sibling base (not this lane's work):** merge `12edcb514` — 27 files (rag-health-probe engine migration, event-registry, maintenance-jobs, tester packs/docs). Disjoint from every file above; no conflict in any merge.

**Union:** 14 lane files (A 5, R 4, B 1, C 5 — 13 distinct paths + the handoff) + 27 sibling-base files.

## What changed

**A — the ephemeral-bash post-call reconciler no longer runs on the event loop.** `daemon/tools/bash.py` gained `_ephemeral_post_call_reconcile_offloop()`: the SAME sync function (`_ephemeral_post_call_reconcile`) now runs in a default-executor worker thread (`asyncio.to_thread`) at ALL THREE call sites — the success arm (:2198), the plain-timeout arm (:2171) and the RAM-breach-coincident-timeout arm (:2152). The RAM-breach arm is included because that arm still needs the reconcile's SIDE EFFECTS (relocation / unstage), not merely its note. Never-raises survives the await: a worker exception is caught, logged and yields `None`; `CancelledError` propagates untouched. With the seat switch OFF the SYNC path runs inline — today's behaviour, byte-identical.
- **Own kill switch:** `ENSEMBLE_EPHEMERAL_RECONCILE_OFFLOOP`, read at CALL TIME (no restart), default ON, disabled iff the stripped+lowercased value is in {`0`,`false`,`no`,`off`}; helper `reconcile_offload_enabled()` in `daemon/services/ephemeral_bash.py`. It is INDEPENDENT of the reconciler's own `ENSEMBLE_EPHEMERAL_REDIRECT=0` switch, so the offload can be reverted without disabling reconciliation.
- **Cheaper:** `daemon/services/ephemeral_manifest.py::_anchored_rest` is now LEXICAL-FIRST for absolute paths (`os.path.normpath` + component scan — no `realpath`), so the ~8.7 k per-delta `os.path.realpath` calls leave the loop; the realpath fallback is retained for a lexical path with no `.agents` component (a symlink may resolve INTO `.agents`) and for RELATIVE paths (the router resolves relative write targets against the CWD — that seam must not move).
- **Memo:** `classify_path_detailed(path, manifest=None, *, memo=None)` — an optional per-reconcile dict keyed by the FULL anchored rest (a directory-prefix-only key is invalid: siblings can match different patterns). No module-level cache, no locks (one worker thread per reconcile; CPython dict ops are GIL-atomic and a lost race only costs a recompute).
- **Pathspec UNCHANGED:** `git status --porcelain -uall -z -- .agents` stays as-is. A narrower static spec cannot be proven equivalent to the dynamic per-project manifest layer (project patterns are arbitrary under `.agents`), so it was DROPPED rather than guessed — recorded at `_porcelain_delta`.
- **Golden pin:** the tool-result CONTENT is byte-identical with the seat ON vs OFF (leak ⇒ `[ephemeral-reconciled]` present in both; durable write and unarmed command ⇒ no note in both). Pins also cover: reconcile executes OFF the main thread when ON / ON it when OFF, worker failure ⇒ `None`, `CancelledError` propagation, symlink-INTO-`.agents` still classifies, memo hit/sibling-key/ambiguous-tie-not-memoized.
- **MEASURED (fenced mktemp fixture, 8,721 untracked DURABLE `.agents` paths, 1 warm + 5 runs):**

| | BASE | FIX |
|---|---|---|
| `os.path.realpath` calls per reconcile | 8,721 | **0** |
| classify calls per reconcile | 8,721 | 8,721 |
| memo hits (5 runs) | 0 | **0** |
| `git status` median | 0.0390 s | 0.0412 s |
| reconcile wall median | 6.4812 s | **5.6800 s** |
| delta / note / files intact | 8,721 / None / 8,721 ✔ | 8,721 / None / 8,721 ✔ |

- **REFUTATION OF THE COMMISSION'S COST MODEL (measured, not assumed).** The commission put the reconcile at ~0.55 s idle / ~1.1–1.7 s in situ with the realpaths dominant. On this host the measured reconcile is **6.48 s**, and the dominant cost is the **MANIFEST MATCHER** (50 prepared classes × a PurePath rebuild + `full_match` ≈ 600 µs/path: matcher 333 µs + PurePath ~225 µs + realpath 22 µs) — NOT the realpaths. The mandated "cheap" legs therefore remove 8,721 realpaths but only ~0.80 s (−12 %) of wall time; ~5.6 s of matcher cost remains. The OFF-LOAD is the decisive lever (it moves the whole ~6.5 s off the loop). The next lever (one PurePath per classify + a compiled-pattern cache) was deliberately NOT taken — it is outside the binding design / minimal-diff scope — and is flagged for a follow-up commission.

**R — an ADVISORY-ONLY event-loop lag surface on readiness (NOTHING ARMED).** `daemon/services/readiness.py` + `daemon/api.py` + `daemon/services/wedge_capture/watchdog.py`: `/readyz` gains an ADDITIVE `detail.loop_lag` block (subject `event_loop`) carrying the lag histogram (samples / max / p95 / `loop_unresponsive_s`), the refresher's own drift, and the band. The OFF-state body stays byte-identical; `status`, `components` and `reasons` are untouched; `ready` is never influenced.
- **Bands (load-bearing):** ADVISORY at p95 ≥ 1.0 s. FAIL-CANDIDATE (REPORTED, NEVER ARMED) when `loop_unresponsive_s` ≥ 5.0 s at refresh, OR the histogram max ≥ 5.0 s in TWO consecutive refreshes (≥ 20 s persistence at the 10 s cadence), OR the served composite's age reached 3× the refresh interval. The 5 s line is the wedge trigger's own line — the point where every 1 s-class probe starts lying.
- **NOTHING IS ARMED:** the block carries `fail_armed: false` and `arming: "deferred-separate-step"`. Arming the readiness FAILURE before the loop fix lands would hold readyz red continuously and block every promote — INCLUDING the promote that carries the fix. Arming is a separate, later, explicit step.
- **The advisory reports the LOOP, not the component:** 11/18 captures showed `ready:true` WITH `stale:true` (`composite_age_s` 22–42.5 s against a 10 s refresher) and readyz went red 3× FOR THE WRONG REASON ("database: SELECT 1 probe timed out"; "checkpoint_saver aget_tuple timed out after 1.0 s") — 1 s probes STARVED by the stall, blamed on the components. The advisory names the event loop as the subject and states the starvation-artifact caveat; the readiness budget (a hardcoded 1.0 s literal) was deliberately NOT touched.
- **Absence contract:** no probe ⇒ NO BLOCK (never a fake healthy zero); zero samples ⇒ band `unknown`; the persistence streak resets on an absent probe.

**B — PART B IS A PLAN DOCUMENT ONLY (no code, no slot).** `.agents/shared/planning/sonic-team/loop-starve-fix/part-b-token-count-offload-plan.md` (696 lines, 9 sections): 16 on-loop estimate passes enumerated with file:line; the per-message token memo (content-hash keyed, aggregate-cap guard, `encode_ordinary` preserved, never `encode`); 9 invariants (never under-estimate — CLE prevention; `ENSEMBLE_TOKEN_COUNT_EXACT=1` byte-identical; the 95 %/80 % gate ratios untouched; named degradations still firing EARLY; dedup/anti-refire stamp semantics unchanged); the soak shape (≥ 130 min at fleet-like load, 4 arms, 8 pass criteria, 8 abort conditions); and the kill-switch story (existing `LOOP_OFFLOAD_ENABLED=0` + `ENSEMBLE_TOKEN_COUNT_EXACT=1` untouched; a proposed dedicated `ENSEMBLE_TOKEN_MEMO_ENABLED`). Slot position: **AFTER Part A** lands and soaks; B is its own later commission with its own soak. The plan's numbers (147 of 5,823 off-loop estimates exceeded the 2.0 s deadline with byte-bound over-estimates of 1.4–1.9 M "tokens" against a 700 k window, gate firing EARLY; `compact_state` entered 205× in 130 min) are cited as given from the investigation.
- **REFUTATION carried from the plan:** the commission's mechanism "reuse the hook's off-loop `payload_tokens` for the dedup predicate" would MOVE the dedup decision — the hook measures the LLM-bound channel (`full_messages`, a superset) while the engine measures the CHECKPOINT channel. The plan reaches the same −3 on-loop passes byte-identically INSIDE the engine (the partition is a disjoint 2-way split, so the obs numerator equals the dedup total exactly) and reuses the hook's number observability-only. This trade should be an explicit ruling, not an accident.

**C — the house release vehicle.** 5-file bump `0.32.134 → 0.32.135` via `scripts/bump_version.py patch` (`uv sync` ran clean); `uv.lock` diff = EXACTLY ONE hunk; `pyproject.toml` / `daemon/__init__.py` / `tests/test_api.py` all read `0.32.135`; CHANGELOG: a new empty `## [Unreleased] — 2026-12-22` on top, the previous `## [Unreleased] — 2026-12-21` renamed to `## [v0.32.135] — 2026-12-22` with its S2 body byte-identical (sha256 prefix `854b474d11cdea00` at base and at the bump), and this release's three `###` sections appended under it.

## What is UNTESTED

- **LIVE behaviour is UNTESTED in this lane** (no daemon restart, no promote, no service-manager write). The running daemon stays at v0.32.114 and keeps starving until the ceremony promotes v0.32.135. The offload's effect on the live loop is therefore UNPROVEN here — it needs a post-promote soak.
- **The advisory was never observed on a real daemon** (in-process refresher driver + hand-built composites only). No real event-loop wedge was induced; every fail band was exercised with injected snapshots; the advisory WARNING has no caplog emission pin. The advisory also CANNOT observe a wedge from its own refresher (the same starved loop) — it reports post-unblock evidence (histogram + drift) and does not claim otherwise.
- **The stage receipts** (the 4-way sha values, the sidecar fields, the FE manifest sha, the migrations-empty census) are produced AFTER this commit — see "How to verify" for the exact commands, the identity fields and where the receipts are recorded.
- **The full `tests/unit` tree was NOT run by this lane** (the Tier-2 whole-tree gate belongs to the tester); this lane ran the blast-radius suites only.
- **Two PRE-EXISTING REDs, neither caused by this lane, both base-attributable:**
  - `tests/unit/test_wedge_capture_boot_record.py::TestA18HybridStatic::test_the_site_count_is_unchanged_vs_the_base_revision` — 31 `[BOOT_CONTINUE]` sites vs the pinned 30. **VERIFIED RED AT BASE `0e941e678` by this lane** (not a claim), and the counted file `daemon/services/auto_continue_boot_pass.py` has ZERO diff on R's branch; the site came in with an ancestor that never re-pinned.
  - 4 failures in the `test_bash_spawn_reaper*` family (the boot-sweep leg + PID-recycling env-verify under the mandated `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pin) — base-attributable per the module's own base-source-restoration re-run (identical 4 failures with the base sources restored in place); this lane's independent base re-run was refused by the host RAM ceiling, so that one is coder-verified only.
- **The measure harness ran on ONE host and ONE fixture shape** (N=5, DURABLE-shaped paths). The ephemeral-shaped path shape (which adds the relocation work) was not measured; the live fleet's real mix is neither.
- **Part B's feasibility is argued from code, not measured** — no soak, no benchmark, no parity harness (all deferred to the Part B implementation commission).

## Known risks

- **NEW RISK (not in the commission's blast-radius list): the offload uses the SHARED default executor, and the readiness DB / checkpoint-saver probes also run via `asyncio.to_thread` with a 1 s budget.** With ~9 concurrent reconciles each occupying a worker for ~6.5 s, that pool can be starved — which would produce exactly the "readyz red for the wrong reason" symptom the new advisory exists to explain. The mitigation (a DEDICATED bounded executor for the reconcile, like the durable-stamp lane's own) is named but NOT shipped: the commission explicitly accepted the +1 default-executor thread per concurrent reconcile. **Highest-value follow-up.**
- **The tool-result TIMING changes.** The note now waits for the off-loop reconcile (~5.7 s median on the measured fixture). The CONTENT is byte-identical (pinned); the latency is not. Any turn that issues a write-ish command carrying a `.agents` token now waits that long for the tool result.
- **~5.6 s of manifest-matcher cost per reconcile remains** (off the loop, but it occupies the worker thread and the CPU). The next lever — one PurePath per classify plus a compiled-pattern cache — is a separate commission.
- **The memo is a NO-OP on the real delta shape** (0 hits: 8,721 DISTINCT rests). It is implemented and pinned, but it buys nothing on this workload — the commission's "cheap" leg is a PARTIAL win and the off-load is the decisive one.
- **The lexical-first anchor changes one exotic case:** a symlink INSIDE `.agents` pointing elsewhere now classifies by its LEXICAL path (pre-change: the realpath TARGET). Pinned and disclosed.
- **The relative-path seam was deliberately left on realpath-first** (the router resolves relative write targets against the CWD) — a relative-path caller pays the old cost.
- **Slot race.** The slot was re-derived live twice (`.135` free both times) and re-derived again immediately before the tag push; a concurrent lane could still take it in that window. Nothing was pushed before the re-derivation and no pushed tag was re-cut — if the slot is taken, the house answer is a re-cut at the next free slot, never a forced tag.
- **The sibling base moved under this lane** (origin/latest → `0268723849`): landed as merge `12edcb514` and the gates were re-run green on the landed tip. A SECOND sibling push between the tag push and the stage would make the stage's L1 refuse — the house-blessed outcome (the slot is burned, not silently mis-staged).
- **Merge/integration hazards:** all four module merges and the sibling-base merge were conflict-free (disjoint partition); the integrator performed NO conflict resolution.
- **The release carries one docs-only commit above the bump** (the tag is at this handoff commit, not at the bump commit — see the header for the L1 reason).

## How to verify

On the merged tree (= the tag `v0.32.135` = this handoff commit):
```
cd /home/nea/ensemble-src-wt-loop-starve
git describe --tags --exact-match HEAD            # => v0.32.135
grep -m1 '^version' pyproject.toml                 # => version = "0.32.135"
grep -m1 '__version__' daemon/__init__.py          # => __version__ = "0.32.135"
grep -m1 'version"\] ==' tests/test_api.py         # => assert data["version"] == "0.32.135"
git diff --stat 0e941e678..HEAD -- uv.lock         # => 1 file changed, 1 insertion(+), 1 deletion(-)
```
```
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD timeout 500 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_ephemeral_reconcile_offload.py tests/unit/services/test_readiness_loop_advisory.py tests/unit/tools/test_ephemeral_bash_reconciler.py tests/unit/tools/test_ephemeral_bash_tripwire.py tests/unit/tools/test_ephemeral_kill_switch.py tests/unit/services/test_ephemeral_router.py tests/unit/test_readiness_mcp_independence.py tests/unit/test_wedge_capture_sampler.py tests/unit/test_auth_readiness_field.py tests/unit/services/test_readiness_queue_age_render.py -q -p no:cacheprovider
# => 198 passed   (run on the landed tip 12edcb514 + this handoff commit)
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT -u ENSEMBLE_SELF_ENV ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD timeout 200 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_api.py -q -p no:cacheprovider -k health_check
# => 1 passed, 46 deselected
```
Kill-switch proofs (no restart needed): `ENSEMBLE_EPHEMERAL_RECONCILE_OFFLOOP=0` => the reconcile runs inline again (the pre-fix seat); `ENSEMBLE_EPHEMERAL_REDIRECT=0` => the reconciler is off entirely — the two switches are INDEPENDENT.

**STAGED ARTIFACT — identity + the 4-way verification contract.**
- **Tag:** `v0.32.135` (annotated), target = the integration tip = this handoff commit; the peeled sha (`git rev-parse v0.32.135^{}`) is that same commit, and `origin/latest` is that same commit after the push. The remote evidence: `git ls-remote --tags origin refs/tags/v0.32.135` must show BOTH the annotated object AND the `^{}` peeled ref.
- **Payload:** `/home/nea/agents-ensemble/releases/v0.32.135/`; the stage tree is `/home/nea/ensemble-src-wt-stage-v0.32.135` (detached at the tag, `dist/` and `frontend/dist/` removed before the build, the FE built by `scripts/upgrade/_build_frontend.sh`). The stage tree is CEREMONY-OWNED — this lane LEAVES it in place (the ceremony lane closes it after the promote).
- **4-way verification (RECOMPUTE the shas — the build-time sidecar is the independent witness):** (1) the sha256 of the staged binary `releases/v0.32.135/ensemble-prod` vs the sha recorded in `releases/v0.32.135/manifest.json`; (2) that same staged binary's sha256 vs `artifact_sha256` in the build-time sidecar `<stage-tree>/dist/ensemble-prod.build-provenance.json`; (3) the sha256 of the staged FE entry vs `artifact_sha256` in `<stage-tree>/frontend/dist/frontend/browser/index.html.build-provenance.json` (+ its `frontend_manifest` sha); (4) both sidecars' `git_head` == the tag's commit, `git_dirty` == false, `build_tool`/`build_at` recorded, and the migration census EMPTY (no new `daemon/migrations/versions/*.sql` vs the previous release tag).
- **Where the receipts live (and why they are not inside this commit):** this commit MUST BE the tagged commit — the stage's L1 guard validates the tree against `origin/latest` with the tag at HEAD — so the stage's measured receipts cannot exist inside it. They are recorded (a) in the release report to sonic-leader, and (b) in the handoff ADDENDUM commit, which is pushed to the feature branch `sonic/loop-starve-fix` and NOT to `origin/latest` (so the tag stays == the integration tip). The addendum's sha is named in the release report.
- **Promote command (the Emperor's ceremony — NOT executed by this lane):**
```
cd /home/nea/ensemble-src-wt-scripts-pin && ENSEMBLE_UPGRADE_LIVE=1 VERSION=v0.32.135 bash scripts/upgrade/promote.sh live --f2-verified-closed
```
- **Preconditions for that ceremony:** (i) the 3-factor nonce attestation (user-confirmed + genuine-user-turn + nonce match) — the Emperor's alone; (ii) the staged payload carries `rollback_safe=true source=explicit=true` and `contains_contract_phase=true` (an EXPLICIT adjudication — disclose the tag-to-tag migration delta at the ceremony); (iii) the 4-way verification above green and both provenance sidecars bound to the tag's commit; (iv) `releases/current` still points at the pre-promote release (this lane performed NO flip); (v) the advisory's arming stays DEFERRED — v0.32.135 ships the advisory SURFACE only, never the readiness failure; (vi) the two pre-existing REDs above are known to the Tier-2 owner before the promote.

## Bash-raises used

none — every blocking command stayed under the 600 s default (the longest were the merged-tree pytest runs at ~17–21 s; the stage's build ran as a BACKGROUND process, not a blocking bash call). Two TOOLING notes (not raises): (1) the bash surface refused a legitimate `git worktree add <new-path>` with `git_root_unverified` (it probes the not-yet-created path as a repo root) — worked around with the `git -C <repo> worktree add …` form; (2) the host's fleet RAM ceiling (`budget-exhausted`, plus one `mem-available` kill of an in-flight command) intermittently refused bash/proc calls for this lane and for two of the three coders — several commands were retried; nothing was half-applied, and the one killed command's side effect (a base-source restore in module A's worktree) was re-verified clean afterwards.

## Complexity self-assessment

MEDIUM. Two behavioural modules with DISJOINT file sets (A: 5 files incl. 2 new test/harness files; R: 4 files incl. 1 new test file), one docs module (B), one mechanical 5-file release vehicle (C), plus a landed sibling base disjoint from all of them. Each module fitted a single coder turn; all five merges were conflict-free; the gates re-ran green on the landed tip. Not raised to HIGH: no schema/migration, no cross-module coupling, no live-state mutation, and every module claim is provable in a pure unit suite. The lane's real complexity was environmental rather than structural — the host RAM ceiling intermittently refused execution, and the commission's cost model was REFUTED by measurement (the reconcile is ~6.5 s, and the manifest matcher dominates the realpaths by ~27x) — so the shipped fix's decisive lever is the OFF-LOAD, while the matcher's remaining ~5.6 s and the shared-default-executor coupling with the readiness probes are named follow-ups rather than silent debts.

## STAGE RECEIPTS (measured after the stage — addendum commit, docs-only)

**ORDER DISCLOSURE.** This addendum is a DOCS-ONLY commit ABOVE the release tag. The tag had to sit AT the integration tip when the stage ran (the stage's L1 tip-identity guard, `scripts/upgrade/lib.sh:6494`, is called only by `scripts/upgrade/stage.sh:263`), so the stage's measured receipts could not exist inside the tagged commit. The promote path carries NO tag-vs-latest check (verified: `promote.sh` has no `origin/latest` / tip / tag-identity guard), so the release's identity — the tag, the staged payload and both provenance sidecars, all bound to `git_head` `6bc4bde7…` — is unaffected. `origin/latest` now carries this one docs commit above the tag.

**ARTIFACT IDENTITY.**
- Tag: `v0.32.135` — annotated tag object `075086ccdf2fd61d8840c6986c9cdc02d076a559`; PEELED sha `6bc4bde7df61302ae4b6484d183d117ef7c67ecd` (both refs confirmed by `git ls-remote --tags origin 'refs/tags/v0.32.135*'`).
- `origin/latest` at stage time = `6bc4bde7df61302ae4b6484d183d117ef7c67ecd` = the same commit = the tag's target (the stage tree was detached at the tag; `git describe --tags --exact-match HEAD` → `v0.32.135`).
- Staged payload: `/home/nea/agents-ensemble/releases/v0.32.135/`; stage tree `/home/nea/agents-ensemble/ensemble-src-wt-stage-v0.32.135` (detached at the tag; `dist/` + `frontend/dist/` removed before the build; FE built by `scripts/upgrade/_build_frontend.sh`); both provenance sidecars present in the stage tree.

**4-WAY VERIFICATION (RECOMPUTED — the build-time sidecar is the independent witness):**

| leg | value | cross-check |
|---|---|---|
| (1) staged binary sha256 | `25591c84e2439d9243f3c0a4acb846567c8381f470075d5392be0582dd7acd51` | == `manifest.json:binary_sha256` == build-time sidecar `artifact_sha256` ✔ |
| (2) staged FE entry sha256 | `3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071` | == FE sidecar `artifact_sha256` ✔ |
| (3) sidecar provenance | binary: `git_head` `6bc4bde7df61…`, `git_dirty` **false**, `build_at` `2026-12-22T22:43:20Z`, `build_tool` `pyinstaller:ensemble.spec`; FE: `git_head` `6bc4bde7df61…`, `git_dirty` **false**, `build_at` `2026-12-22T22:40:22Z`, `build_tool` `npm run build:frontend` | both bind to the tag's commit ✔ |
| (4) migration census | EMPTY — `git diff --name-only v0.32.134 v0.32.135 -- daemon/migrations/versions/` prints nothing | the stage's own line: `rollback_safe=true source=explicit=true known_schema_gen=20261221_000001_add_live_view_interactive_view_renderer.sql contains_contract_phase=true` ✔ |

**MANIFEST TREE SHAS (releases/v0.32.135/manifest.json):** `agents_tree_sha256` `dd68da1f43bfadabe4a29d6c8d2de90546a55ae180b8234cd1dd9a842dbde8b8` · `frontend_tree_sha256` `173135f5c2513dcafdafcbbba9d3acea2067b0ba50eeffbfa3ae936369208c6d` · `plugins_tree_sha256` `4715cf64dad62d209c91206c560e475d7fa4cec8f67f6182ffbcd21b723685a7` · `scripts_tree_sha256` `8655df4033c202fc78f55ec515cfbb18f93baf2d30bcadb54d490f87536092c6` · `guidelines_tree_sha256` `15e8face54ac847f447bd2e009f7fa5accd0a7425e6bb267866c082b8f2d26cb` · `tool_usage_artifacts_tree_sha256` `367fa218d2929b0a694a49bdce38fba92826c9bc08af001976eef1b7b33b0b73` · `daemon_slice_tree_sha256` `a2ebafe64147db03422cd363591b448eb8e8ec8849a6319691ab183eace3c601` · `launcher_sha256` `ced63de37915185c5c3be5a386991ae470d61471cb799ee3030c8abd79fd32c6` · `config_sha256` `00826036d907289b47e2b64e7c83707728a1ac320f502c302518d3a910f48808`.

**STAGE RECEIPT LINE (stage.sh stdout, rc=0):** `staged release v0.32.135 at /home/nea/agents-ensemble/releases/v0.32.135 (rollback_safe=true source=explicit=true known_schema_gen=20261221_000001_add_live_view_interactive_view_renderer.sql contains_contract_phase=true) — NO flip performed (promote.sh owns current)`. Also: PROMPT-BASELINE OK (221 versioned artifacts match `.prompt-artifacts.sha256`); plugin-staleness entry-check PASS; the executor-family floor/stamp/coverage validated (`PIPELINE_SCRIPTS_FLOOR_COMMIT`/`PIPELINE_SCRIPTS_REV` = `31f2a63b3537c25799427042f6dc74383d40ae38`, an ancestor of the built tree); the `ENSEMBLE_SELF_ENV=live` marker staged into the install `.env` (NEVER inside the release dir); the stage ADVANCED the scripts-pin to `6bc4bde7…` (expected stage machinery — the pinned checkout is now at the release source).

**CORRECTION to "What is UNTESTED" (measured at stage time):** that section says the running daemon "stays at v0.32.114". MEASURED: `readlink /home/nea/agents-ensemble/current` → **`releases/v0.32.131`** — the live release pointer is v0.32.131, not v0.32.114. The correction is recorded here rather than silently amended; the promise this release makes (the live daemon keeps its current release until the ceremony promotes v0.32.135) is unaffected.

**NO FLIP:** `releases/current` was NOT touched by this lane — `promote.sh` owns it.
