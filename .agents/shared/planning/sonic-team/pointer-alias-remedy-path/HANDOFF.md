# HANDOFF — pointer-alias-remedy-path — the operator remedy hint must RESOLVE

- **Task**: `pointer-alias-remedy-path` — the pointer-alias alarm named a remedy path the operator could not run.
- **Base**: `0e71e66a4ccf519e5cade949cc9a2dcb4635a258` (origin/latest at intake).
- **Release tip**: `9077373194e86cce17437106dd913601bb71bde8` — `! New version 0.32.5`. Tag `v0.32.5` (annotated object `702f1db68fce2bce1007bd0f44ae07ba1e20c690`, peeled `^{}` → `907737319`). Pushed: `origin/latest` FF `6b79cc900..907737319`, then the tag by explicit refspec (`git ls-remote --tags origin refs/tags/v0.32.5 refs/tags/v0.32.5^{}` shows BOTH).
- **Staged release**: `v0.32.5` at `/home/nea/agents-ensemble/releases/v0.32.5` — binary sha256 `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad` (4-way: release dir == provenance sidecar `artifact_sha256` == manifest `binary_sha256`; sidecar `git_head=9077373194e8`, `git_dirty=false`; manifest `version=v0.32.5 binary_version=0.32.5`). **NO live promote performed** — the Emperor's ceremony owns the flip. The live daemon is still **v0.32.3** and does NOT carry this fix.
- **Integration owner**: sonic-developer (planning/integration layer). Coders: sonic-coder x2 (M1, M2), one revision cycle + one integration-regression bounce.
- **Knowledge note**: this lane's single `explore()` call **TIMED OUT** (300 s). The re-derivation below is source- and live-host-derived, not KB-derived.

## Files touched across modules

**M1 `pa-remedy-msg`** (branch `feature/pa-remedy-msg` @ `68708a8c7ae57492a004959f0e701ce72b3ac703`, r2)
- `scripts/upgrade/lib.sh`

**M2 `pa-remedy-pack`** (branch `feature/pa-remedy-pack` @ `29bb2a1707b3050ca7d21544ad71e20f8826918d`)
- `tests/packs/pointer_alias_remedy_path_test.sh` (new, mode 755)

**Integration owner (sonic-developer)** — release mechanics + this handoff only, no source logic authored
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` — mechanical version bump `0.32.4 -> 0.32.5` via `scripts/bump_version.py patch` (4-file bump; no `CHANGELOG.md` because the tree has no `[Unreleased]` section).
- `.agents/shared/planning/sonic-team/pointer-alias-remedy-path/HANDOFF.md` (this file).

**Absorbed from `origin/latest` at finalize — NOT authored by this lane** (the tip moved twice; the final absorb is the sched-fire-watch verdict lane): `.agents/shared/planning/disk-cleanup-fence/{README,decisions,history-check,investigation}.md`, `.agents/shared/planning/sonic-team/sched-fire-watch-verdict/HANDOFF.md`, `.agents/tester/PACKS.md`, `CHANGELOG.md`, `daemon/__init__.py`, `daemon/services/job_feedback_observer.py`, `daemon/services/work_notifier.py`, `pyproject.toml`, `tests/e2e/test_sched_fire_watch_pg_out_of_tree.py`, `tests/packs/sched_fire_watch_pg_acceptance.sh`, `tests/packs/sched_fire_watch_verdict_observation.sh`, `tests/test_api.py`, `tests/unit/services/test_zero_watcher_verdict_truthfulness.py`, `uv.lock`.

## What changed

**The re-derivation (the commission's item 1) — the intake REPRODUCES, with one refinement the brief did not state.**

- `pointer_alias_assert_commit` (`scripts/upgrade/lib.sh:5888`) emits two `_warn` lines that named the remedy as the bare checkout-relative path `scripts/upgrade/pointer-alias-repair.sh`: the alias-ABSENT arm (`lib.sh:5902`) and the alias-MIS-POINTED arm (`lib.sh:5907`). It is called from `scripts/upgrade/promote.sh:1225` (commit path, after `journal_set_current "$VERSION"`) and `scripts/upgrade/promote.sh:1472` (auto-rollback path, after `journal_set_current "$PREV"`). The third `_warn` in that function (journal current unreadable) never named a remedy and is unchanged.
- The remedy script EXISTS in the repo (added 2026-11-23, commit `2e36aaa70`) but is **NOT** in `executor_family_paths()` (tip: 17 payload-relative paths, no repair tool). So the staged payload does not ship it.
- **Does the path resolve in each emission context?** (a) *checkout-run promote* — the LIVE frame: tonight's v0.32.3 promote ran `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/lib.sh` (narrative `r-20261202-005122-d2a6`), i.e. a checkout worktree that DOES hold the tool; the bare path resolved only by cwd-luck and the message never stated the root. (b) *payload-run promote* — **NEVER** resolved: the staged payload's `scripts/upgrade/` holds only the 14 executor-family members (verified live on `releases/v0.32.3` and `releases/v0.32.5`), and the payload frame's cwd is not the checkout root. (c) *staged install* — same, the tool is absent.
- **Mirror check (item 3) — PASS.** The warn string occurs ONLY in `scripts/upgrade/lib.sh`, `tests/packs/relcur_flip_moves_alias_test.sh`, `tests/packs/pointer_alias_remedy_path_test.sh` and `.agents/tester/PACKS.md`. `daemon/` has **zero** `pointer_alias` / `pointer-alias` hits; `daemon/services/release_pointer_check.py` names no path (its only mention is a prose comment). The only other `lib.sh` files on disk are archived test assets under `.agents/tester/RESULTS/assets/` that predate this code and do not carry the warn — there is **no daemon/payload source mirror**. The payload ships the **same** `lib.sh` file (not a copy of the source), so a `lib.sh` fix lands in the payload automatically — verified: the staged v0.32.5 payload's `lib.sh` carries the new helper.

**The fix (item 2).** A new helper `_pointer_alias_remedy_hint` in `lib.sh` resolves the remedy **by construction** from the emitting `lib.sh`'s own directory. `lib.sh` is sourced via an ABSOLUTE path (`promote.sh:71` `SCRIPT_DIR`, `promote.sh:123` `. "$SCRIPT_DIR/lib.sh"`), so `${BASH_SOURCE[0]}` is absolute and the sibling check is reliable even when the caller changed PWD. Two shapes, one line each:

- **Shape A — tool PRESENT as a sibling of this lib.sh (the checkout frame):**
  `repair (operator-run): <ABS>/scripts/upgrade/pointer-alias-repair.sh --install-dir <INSTALL_DIR>`
  Absolute, guarded by `-f` so it exists by construction and resolves from ANY cwd.
- **Shape B — tool ABSENT from this tree (the payload frame):**
  `repair (operator-run from your ensemble checkout): scripts/upgrade/pointer-alias-repair.sh --install-dir <INSTALL_DIR> — the repair tool is NOT present in this tree (the staged payload does not ship it)`
  The checkout-relative path plus an explicit root statement, so the operator's next step stays executable.

Both shapes keep the literal substring `scripts/upgrade/pointer-alias-repair.sh` (the registered pack's greps at `relcur_flip_moves_alias_test.sh:92/147` depend on it) and the warn PREFIX up to and including the `;` is byte-unchanged, as are the journal `warn` rows and the loud/never-fatal semantics. The repair tool is **NOT** added to the payload family (out of scope).

**Proof on the REAL artifacts (not fixtures):**
- From the **real staged payload** `/home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade/lib.sh`: emits Shape B, and the tool is genuinely absent there (`ls` -> No such file).
- From the **real live-promote frame** `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/lib.sh` (the stage advanced this pin to my tip): emits Shape A with an absolute path that exists on disk.

**The test (item 4).** New pack `tests/packs/pointer_alias_remedy_path_test.sh` — **4 legs / 33 checks**. It implements the operator's resolution rule verbatim: **C1** the warn names the tool (literal); **C2** the warn states the ROOT (the named token is ABSOLUTE, or the line carries a `checkout` token); **C3** the named path, resolved per C2, **EXISTS as a regular file** (`[ -f "$named" ]` / `[ -f "<checkout-root>/$named" ]`); **C4** the resolved path IS the repo's repair tool (`readlink -f` equality). Legs: L1 checkout frame (both arms, C1..C4 each); L2 payload frame (a fake payload carrying ONLY `scripts/upgrade/lib.sh`, with negative fixture assertions that the tool is really absent, plus "the warn must not name a path inside the payload root"); L3 **NEGATIVE CONTROL** (a mutated remedy path makes the SAME resolution assertion FAIL, in both shapes, with the mutated run still emitting the warn so the rejection is attributable; plus a literal-preserving nonexistent path that C3 alone rejects); L4 self-check (the helper rejects a nonexistent path and a warn-less output). **Negative control proven independently by the integrator**: 23 passed / 10 failed, exit 1, failures landing exactly on C1/C3/C4 across both arms and the payload frame. Against the BASE `lib.sh` the pack is RED 24/9 — it discriminates on resolution, not on a string.

**PACKS.md row — REPORTED, NOT WRITTEN (the tester lane registers it):**
`pointer_alias_remedy_path_test` | `cd $WT && timeout 300 bash tests/packs/pointer_alias_remedy_path_test.sh` | `tests/packs/pointer_alias_remedy_path_test.sh` — 4 legs / 33 checks (L1 checkout frame, both arms, C1..C4; L2 payload frame; L3 negative control; L4 self-check).

## What is UNTESTED

- **The live promote ceremony, end to end** — NOT run (by design; the Emperor's ceremony owns the flip). The flip-mirror, the commit-site assert and the auto-rollback assert are proven only against fixtures.
- **Live enforcement** — the live daemon is still `v0.32.3` and does not carry this fix. It activates only when the Emperor promotes `v0.32.5`. The staged payload (v0.32.5) does carry it.
- **The MIS-POINTED arm on the real payload** — the real-payload emission was captured for the ABSENT arm; the MIS-POINTED arm was proven in fixtures. Both arms share the same helper, so the emitted remedy text is identical by construction, but the two-arm real-payload capture was not run.
- **The negative control ran against a mutated COPY of `lib.sh`** — never against a real regression in the wild.
- **`ENSEMBLE_ROLLBACK_SAFE=1`** rests on a static diff (`git diff v0.32.4..v0.32.5 -- daemon/migrations/versions/` = EMPTY; the tool's heuristic is a whole-tree scan of `daemon/migrations/versions/` that sees historical DROP TABLE/DROP COLUMN already applied before v0.32.5). **No live rollback drill** was performed for v0.32.5.
- **No in-process daemon boot** with the new `lib.sh` — the change lives in the upgrade pipeline, which the daemon itself does not execute.
- **The frontend was rebuilt but not changed** — no FE source was touched by this lane; the FE build/provenance path was exercised only as the stage prerequisite.

## Known risks

- **The executor-family census is now the load-bearing pin for this message.** The FIRST implementation emitted `repair: bash $self_dir/pointer-alias-repair.sh ...`, which matched two invocation shapes pinned by `tests/test_executor_family_payload.sh` assertion (iv) ("no shipped script invokes a NON_SHIPPED sibling") — base 107/0 ALL PASS became 106/1. The shipped shape is an **advisory MENTION** (the basename is held in a variable, so the source carries no dir-var-prefixed path token, and no `bash`/`sh`/`.`/`source`/`exec` token precedes the path). If a future edit re-introduces an invocation-shaped mention, that gate turns RED — it is the pin, not a formality.
- **Shape A's absolute path is host- and worktree-specific.** It is re-derived per emission from the running `lib.sh`'s own directory, so it always names the live location of the code that emitted it; but if that worktree is later moved or removed, a path captured from an old log will be stale. Shape A's presence also depends on the sibling directory being literally `scripts/upgrade` (true for every in-tree layout) — in a hypothetical layout where `lib.sh` sits elsewhere the emitted path would not carry the `scripts/upgrade/pointer-alias-repair.sh` substring.
- **`origin/latest` moved TWICE under this lane** (`0e71e66a4 -> 4bf02c122` docs-only, then `-> 6b79cc900` carrying the sched-fire-watch verdict lane and a `! New version 0.32.4`). The second absorb moved **this lane's release slot from v0.32.4 to v0.32.5** (v0.32.4 was tagged by the other lane). Both absorbs were integrated and the gates were re-run on the integrated tree; the absorbed files are not authored by this lane.
- **The in-flight `feature/upgrade-journal-tearproof` lane also touches `scripts/upgrade/lib.sh` + `promote.sh`.** Its `lib.sh` hunks top out at original line **3752**; this lane's change sits at ~5900 — disjoint by ~2100 lines. `git merge-tree --write-tree feature/pointer-alias-remedy-path feature/upgrade-journal-tearproof` = **rc=0, no conflicts**, so that lane can merge on top of this tip cleanly. Re-verify if either side moves again.
- **The stage mutated two live-host locations** (the sanctioned stage path): `ENSEMBLE_SELF_ENV=live` was written into `/home/nea/agents-ensemble/.env` (never inside the release dir), and the scripts-pin worktree `/home/nea/ensemble-src-wt-scripts-pin` was advanced `T_old=6b79cc900 -> T_new=907737319`. The consequence is direct: **the next live promote emits Shape A** (absolute path into that worktree).
- **Pre-existing red, NOT introduced here, verified byte-identical at base and merged:** `tests/packs/preflight_census_test.sh` — 9 passed / 1 failed ("HEAD census total is 37, want 26"). Also pre-existing at base: `tests/test_release_journal.sh` times out at 900 s and `tests/test_rollback_target.sh` C6 fails (per the relcur-pointer handoff; neither was re-run here).
- **One docs-only HANDOFF commit lands on top of the tag** (this file). The staged artifact stays bound to the **tag** `v0.32.5` (`907737319`), never to the moving branch tip.

## How to verify

```bash
WT=/home/nea/ensemble-src-wt-pa-remedy
cd "$WT"

# 1. the new resolution pack (the deliverable's test)
bash tests/packs/pointer_alias_remedy_path_test.sh            # 33 passed, 0 failed

# 2. the registered pack that greps the exact warn family + the remedy substring
bash tests/packs/relcur_flip_moves_alias_test.sh              # 15 passed, 0 failed

# 3. the executor-family census (the gate that caught the first attempt)
bash tests/test_executor_family_payload.sh                    # 107 passed, 0 failed — ALL PASS

# 4. neighbouring pointer-seam packs
bash tests/packs/relcur_repair_idempotent_test.sh             # 9 passed, 0 failed
bash tests/packs/relcur_eviction_refuses_pointer_target_test.sh  # 14 passed, 0 failed

# 5. shell syntax
bash -n scripts/upgrade/lib.sh

# 6. NEGATIVE CONTROL — the pack must go RED when the message names a bad path
mkdir -p /tmp/pa-neg/scripts/upgrade
cp scripts/upgrade/lib.sh /tmp/pa-neg/scripts/upgrade/lib.sh
sed -i 's/pointer-alias-repair\.sh/pointer-alias-repair-GONE.sh/g' /tmp/pa-neg/scripts/upgrade/lib.sh
PA_REMEDY_LIB=/tmp/pa-neg/scripts/upgrade/lib.sh bash tests/packs/pointer_alias_remedy_path_test.sh
# expect: exit 1, "23 passed, 10 failed"

# 7. the REAL frames (read-only)
grep -n "repair (operator-run" /home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade/lib.sh
ls /home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade/pointer-alias-repair.sh  # must be ABSENT
sha256sum /home/nea/agents-ensemble/releases/v0.32.5/ensemble-prod   # e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad

# 8. release identity
git ls-remote --tags origin refs/tags/v0.32.5 refs/tags/v0.32.5^{}   # annotated object + peeled ref
git -C "$WT" rev-parse v0.32.5^{}                                    # 907737319...
```

## Bash-raises used

**None.** No bash raise was consumed by this lane. Every long operation ran in the background `proc` lane instead of a blocking bash call: `proc-32d0680d` (version bump + `uv sync`), `proc-ea122677` (`npm ci` + frontend build + FE provenance sidecar), `proc-471273f4` (stage attempt 1 — refused by the `rollback_safe` guard), `proc-e4a019c4` (stage attempt 2 — staged). Blocking bash calls stayed well under the 600 s default.

## Complexity self-assessment

**MEDIUM** — the band assessed at plan-open, before dispatch; no handover was raised, therefore no override applies and the band is not softened. Basis at plan-open: two small modules with **disjoint** file sets (one source file, one new test file), a message-only source change with no schema/migration work and no core-daemon surgery, a bounded live-host read for the re-derivation, and a standard release lane.

Post-plan drivers absorbed **without** changing the band: (1) an **integration regression** caught by the executor-family census (r1 106/1) and bounced back to the owning coder for one revision cycle in one file — the shipped shape is census-clean and resolution-proven; (2) `origin/latest` moving **twice** under the lane (one docs-only absorb; one absorb carrying a foreign lane's `v0.32.4` bump, which moved this lane's release slot to `v0.32.5`) with the gates re-run on the integrated tree; (3) a **stage-time refusal** by the `rollback_safe` guard, resolved by proving the migration delta `v0.32.4..v0.32.5` is empty and making the explicit choice the tool itself demanded; (4) a slot collision with the sched-fire-watch lane's `v0.32.4`.

Had this lane been re-scoped from scratch, the census-interaction + double-tip-move + slot-collision handling would push it toward `high`; the shipped outcome stayed inside `medium` because every conflict was resolved by the owning coder in its own file set, no module exceeded one report plus one revision cycle, and the release lane completed without a handover.
