# HANDOFF — pointer-alias-remedy-path — the operator remedy hint must RESOLVE

- **Task**: `pointer-alias-remedy-path` — the pointer-alias alarm named a remedy path the operator could not run.
- **Two lanes on this commission.** (1) **r2 developer** (instance `2929b015`) landed the source fix + the shell pack, pushed, tagged and staged v0.32.5. (2) **second developer / verification lane** (instance `e8542988`, this document) independently re-derived the hypothesis against the true tip, verified every claim of the shipped wave, and closed the one gate-verifiability gap left open (the shipped pack is UNREGISTERED). Lane (1)'s own verification wave (reviewer `3ae3c39b`, tester `ca7a1be5`) is queued behind a host-wide scheduler backlog, so lane (2)'s cross-check is the independent confirmation on record.
- **Base**: `0e71e66a4ccf519e5cade949cc9a2dcb4635a258` (origin/latest at the fix's intake).
- **Release tip (unchanged by this lane)**: `9077373194e86cce17437106dd913601bb71bde8` — `! New version 0.32.5`. Tag `v0.32.5`, annotated object `702f1db68fce2bce1007bd0f44ae07ba1e20c690`, peeled `9077373194e86cce17437106dd913601bb71bde8` (remote truth: `git ls-remote --tags origin refs/tags/v0.32.5 refs/tags/v0.32.5^{}` shows BOTH).
- **Staged release (unchanged by this lane)**: `v0.32.5` at `/home/nea/agents-ensemble/releases/v0.32.5`, binary sha256 `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad`. **NO promote performed** — the Emperor's ceremony owns the flip. The live daemon is still **v0.32.3** and does NOT carry this fix.
- **This lane's landing sha**: `e82a9649ac90edc2e239fb15574f5dc6278dbf03` — `merge(sonic): M1 pa-remedy-pytest — the pointer-alias remedy hint resolves, gate-verifiably` (parents: `0433b5b1f…` origin/latest base + `0e7d7dcbf…` module tip). Pushed FF with an explicit refspec: `git push origin feature/pointer-alias-remedy-path:latest` → `0433b5b1f..e82a9649a`. Remote truth after the push: `git ls-remote origin refs/heads/latest` = `e82a9649ac90edc2e239fb15574f5dc6278dbf03`. No tag was cut, re-cut or moved; remote tag count unchanged at 493; no force, no `--tags`.
- **Knowledge note**: this lane's single `explore()` call **TIMED OUT** (300 s) and was NOT retried. The re-derivation below is source- and live-host-derived, not KB-derived.

## Files touched across modules

**Lane (1) — the landed fix (NOT authored by this lane)**
- `scripts/upgrade/lib.sh` — fix `d04f2d9a2`, revision `68708a8c7`, merged `7b9f3ecd4` / `9b5bbf951`.
- `tests/packs/pointer_alias_remedy_path_test.sh` (new, mode 755) — pack lane `ad8e96638` / `2e89c492a` / `29bb2a170`, merged `57415c78a`.

**Lane (2) — this lane's module M1 `pa-remedy-pytest`** (branch `feature/pa-remedy-pytest` @ `0e7d7dcbf91e1378013e03def9b8ae20a1bc7265`)
- `tests/unit/tools/test_pointer_alias_remedy_path.py` (new, 658 lines, 12 pytest nodes).

**Integration owner (sonic-developer) — release mechanics + this handoff only, no source logic authored**
- `.agents/shared/planning/sonic-team/pointer-alias-remedy-path/HANDOFF.md` (this file).

**Deliberately NOT touched by this lane (another lane owns them tonight)**: `.agents/tester/PACKS.md`, `scripts/maintenance/*`, `scripts/upgrade/executor_family.sh`, `daemon/tools/upgrade_journal.py`, `daemon/tools/upgrade_tools.py`, the declared executor-family list, `scripts/upgrade/lib.sh`, `scripts/upgrade/promote.sh`, `scripts/upgrade/pointer-alias-repair.sh`. Verified empty: `git diff 0433b5b1f..e82a9649a --stat -- scripts/ daemon/ pyproject.toml uv.lock` and `-- .agents/tester/PACKS.md` are both empty. No version bump, no tag, no stage (the leader ruled that a re-stage would put a second ceremony candidate in front of the Emperor).

## What changed

### The re-derivation (commission item 1) — the intake REPRODUCES, and the brief's cites are EXACT

The brief's hypothesis is confirmed verbatim, at the pre-fix tree. `git show 0e71e66a4:scripts/upgrade/lib.sh` line **5902** (alias-ABSENT arm) and line **5907** (alias-MIS-POINTED arm) — the brief's cited line numbers are correct to the line — named the remedy as the bare checkout-relative path `scripts/upgrade/pointer-alias-repair.sh`:

```
5902:  _warn "… the release pointer is stranded; repair: scripts/upgrade/pointer-alias-repair.sh"
5907:  _warn "… the release pointer is mis-pointed; repair: scripts/upgrade/pointer-alias-repair.sh"
```

`pointer_alias_assert_commit` was defined at `lib.sh:5888` (pre-fix numbering) and is called from `scripts/upgrade/promote.sh:1225` (commit path) and `promote.sh:1472` (auto-rollback path). The third `_warn` in that function (journal current unreadable) never named a remedy and is unchanged.

**Did the path resolve in each emission context?**
- *checkout-run promote* — resolved only by **cwd-luck** from a checkout root; the message never stated the root.
- *payload-run promote* — **NEVER** resolved. The staged payload's `scripts/upgrade/` holds only the executor-family members; `executor_family_paths()` in `scripts/upgrade/executor_family.sh` does not list the repair tool (`grep -c 'pointer-alias-repair' scripts/upgrade/executor_family.sh` = 0), so the payload does not ship it.
- *staged install* — same, the tool is absent.

**Payload member count — reconciled, both numbers correct for different scopes** (this is on the record so the discrepancy is not buried):
- `releases/v0.32.5/scripts/upgrade/` = **12** regular files (`ls -1 | wc -l` = 12; `find -maxdepth 1 -type f` = 12; subdirectories = 0). Identical at `releases/v0.32.3` (12).
- `releases/v0.32.5/scripts/` whole subtree = **14** regular files = the 12 above + `install-dir-guard.sh` + `stop-ensemble.sh`.
- The r2 developer counted **14** (the `scripts/` subtree scope); this lane counted **12** (`scripts/upgrade/` scope). The load-bearing fact is identical in both scopes: `find $P/scripts -name 'pointer-alias-repair*'` = **0** — the repair tool is NOT among them, in either scope.

### The fix (commission item 2) — landed by lane (1), independently verified by this lane

A helper `_pointer_alias_remedy_hint` (`scripts/upgrade/lib.sh:5894` at the tip) resolves the remedy **by construction** from the emitting lib.sh's own directory: `lib.sh` is sourced through an ABSOLUTE path (`promote.sh:123`), so `${BASH_SOURCE[0]}` is absolute and the sibling check is cwd-independent. Two shapes:

- **Shape A — tool PRESENT as a sibling (the checkout frame):** `repair (operator-run): <ABS>/scripts/upgrade/pointer-alias-repair.sh --install-dir <INSTALL_DIR>` — absolute, guarded by `-f`, so it exists by construction and resolves from ANY cwd.
- **Shape B — tool ABSENT from this tree (the payload frame):** `repair (operator-run from your ensemble checkout): scripts/upgrade/pointer-alias-repair.sh --install-dir <INSTALL_DIR> — the repair tool is NOT present in this tree (the staged payload does not ship it)` — the checkout-relative path plus an explicit root statement.

Both shapes keep the literal substring `scripts/upgrade/pointer-alias-repair.sh` (the registered pack's greps at `tests/packs/relcur_flip_moves_alias_test.sh:92` and `:147` depend on it) and the warn PREFIX up to and including the `;` is byte-unchanged. The journal `warn` rows and the loud/never-fatal semantics are untouched. The repair tool was **NOT** added to the payload family (out of scope).

**Verified against the REAL artifacts, not fixtures** (this lane's own runs):
- From the **real staged payload** `/home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade/lib.sh`: emits **Shape B**; the tool is genuinely absent there (`ls` → No such file; `find` → 0).
- From the **real checkout frame** (`<worktree>/scripts/upgrade/lib.sh`): emits **Shape A** with an absolute path that exists on disk.
- From the **real live-promote frame** `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/lib.sh` (the stage advanced that pin to the release tip): emits **Shape A** → `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/pointer-alias-repair.sh`.
- `--install-dir` is genuinely accepted by the tool (`pointer-alias-repair.sh` parses `--install-dir DIR`), and the hint's fallback `${INSTALL_DIR:-/home/nea/agents-ensemble}` equals the tool's own default `INSTALL="/home/nea/agents-ensemble"` — the operator's next step is executable as written.

### The mirror check (commission item 3) — PASS, no mirror exists

`grep -rn "pointer_alias\|pointer-alias" daemon/` = **0 hits**. The only `lib.sh` in the tree is `scripts/upgrade/lib.sh` (`find . -name lib.sh -path '*upgrade*'` → 1). The warn string occurs only in `scripts/upgrade/lib.sh` (the two arms), the two packs, and `.agents/tester/PACKS.md`. `daemon/services/release_pointer_check.py` names no path. The staged payload ships the **same** `lib.sh` file (not a copy of the source), so the fix lands in the payload automatically — verified: the staged v0.32.5 payload's `lib.sh` carries the helper.

### The test (commission item 4) — this lane's module closes the gate-verifiability gap

**The gap.** The shipped pack `tests/packs/pointer_alias_remedy_path_test.sh` is **UNREGISTERED**: `.agents/tester/PACKS.md` has **zero** rows for `pointer_alias_remedy_path_test`. An unregistered pack is **not gate-verifiable**, and PACKS.md is contended tonight by 5 in-flight branches, so this lane could not add the row. The commission's preferred form — a pytest unit test needing no PACKS.md row — had not been delivered.

**M1 `pa-remedy-pytest`** delivers it: `tests/unit/tools/test_pointer_alias_remedy_path.py`, 658 lines, **12 nodes**. It implements the OPERATOR's resolution rule as **ONE** reusable resolver `resolve_remedy(warn_line, payload_root=None, checkout_root=REPO_ROOT)` returning a structured `Resolution`:
- **C1** the line names the repair tool (literal `scripts/upgrade/pointer-alias-repair.sh`);
- **C2** the line states the root the named path resolves against (absolute, OR a checkout/root token);
- **C3** the named path, resolved per C2 the way the operator would (checkout-relative → the CHECKOUT root, never the payload root), EXISTS as a regular file;
- **C4** the resolved path IS the repo's repair tool (realpath equality);
- plus a payload-root guard (lexical — WHERE the operator is told to run it; C4 is realpath — WHAT it points at).

Any violation is **REJECTED** with a reason, never silently accepted. Cases: the CHECKOUT frame's ABSENT arm and MIS-POINTED arm (both driven from the REAL lib.sh), the PAYLOAD frame (real lib.sh in a tree without the tool), **4 negative controls** (non-existent absolute path, non-existent checkout-relative path, a path INSIDE the payload root, a mutated lib.sh basename), the pre-fix discrimination, and a pair that pins the **extraction trap** (helper extracted inside vs outside its own directory).

**Negative control** — the test goes RED when the message names a path that does not resolve, in-file and self-contained: mutating the remedy basename in a copy of lib.sh → **6 failed / 6 passed**, with the resolver rejecting on C1, C3 and C4. **Discrimination** — the same suite against the PRE-FIX lib.sh (`0e71e66a4…`, whose warn is the bare relative path with no root statement) → **6 failed / 6 passed**; the dedicated node `test_pre_fix_lib_sh_warn_is_rejected_by_the_resolver` pins the exact reason: *"the pre-fix message states NO root — the operator cannot resolve it"* (`assert not res.c2_states_root`).

### The landing (commission item 6)

`origin/latest` was re-fetched and re-`rev-parse`d IMMEDIATELY before the push: `0433b5b1f10279e46d13db222e38022ff3c0551d` — **unchanged** since the merge, so the gates stood and no rebase/re-run was required. FF check: `origin/latest` is an ancestor of the integration tip. Push was FF-only with an explicit refspec; no `--tags`, no force, no re-cut tag.

## What is UNTESTED

- **The live promote ceremony, end to end** — NOT run (by design; the Emperor's ceremony owns the flip). The flip-mirror, the commit-site assert and the auto-rollback assert are proven only against fixtures.
- **Live enforcement** — the live daemon is still **v0.32.3** and does not carry this fix. It activates only when the Emperor promotes `v0.32.5`. The staged payload (v0.32.5) does carry it.
- **The MIS-POINTED arm on the REAL staged payload** — the real-payload emission was captured for the ABSENT arm only; the MIS-POINTED arm is proven in fixtures (and in the new pytest twin, in a temp payload frame). Both arms share the helper, so the emitted remedy text is identical by construction, but the two-arm real-payload capture was not run.
- **The full default pytest run over `tests/`** was NOT executed — only this file, plus a `--collect-only` of `tests/unit/tools` (6003 tests collected under the DEFAULT addopts). The tester lane owns the full execution.
- **macOS/BSD** — not exercised (Linux/bash only). Not exercised under pytest-xdist.
- **The payload frame is a temp copy of the REAL lib.sh**, not a drive of the staged tree at `/home/nea/agents-ensemble/releases/v0.32.5` (house fence: no live-host contact in tests). The real staged payload WAS probed read-only, out-of-band, by this lane.
- **`ENSEMBLE_ROLLBACK_SAFE=1`** rests on a static diff (`git diff v0.32.4..v0.32.5 -- daemon/migrations/versions/` = EMPTY). **No live rollback drill** was performed for v0.32.5.
- **No in-process daemon boot** with the new lib.sh — the change lives in the upgrade pipeline, which the daemon itself does not execute.

## Known risks

- **The tip now sits 2 commits PAST the v0.32.5 tag** (`0433b5b1f` the prior handoff commit, then this lane's merge `e82a9649a`; the tag stays on `907737319`). Per POK `stage-01-l1-tip-ahead-of-tag`, a subsequent `stage.sh live` compares HEAD to `refs/remotes/origin/latest` and, when the tip advances past the tag, **refuses with exit 78 (non-tip-tree)**; the sanctioned remedy is a **leader-authorized re-tag at the tip** — **never `--allow-stale-stage`**. This lane did not re-tag and did not stage (leader-ruled: no second ceremony candidate).
- **The executor-family census is the load-bearing pin for the message.** The first implementation emitted `repair: bash $self_dir/pointer-alias-repair.sh …`, which matched two invocation shapes pinned by `tests/test_executor_family_payload.sh` assertion (iv) — base 107/0 ALL PASS became 106/1. The shipped shape is an **advisory mention** (the basename is held in a variable, so the source carries no dir-var-prefixed path token, and no `bash`/`sh`/`.`/`source`/`exec` token precedes the path). If a future edit re-introduces an invocation-shaped mention, that gate turns RED — it is the pin, not a formality.
- **Shape A's absolute path is host- and worktree-specific.** It is re-derived per emission from the running lib.sh's own directory, so it always names the live location of the code that emitted it; but a path captured from an old log goes stale if that worktree is moved or removed. Shape A also depends on the sibling directory being literally `scripts/upgrade` (true for every in-tree layout).
- **Two implementations of one rule can drift.** The shell pack and the new pytest twin both pin the literal `scripts/upgrade/pointer-alias-repair.sh`; if the tool ever moves inside the tree, BOTH must be re-pointed. The pytest twin is the gate-verifiable one (the pack is unregistered).
- **The pre-fix discrimination node needs the pre-fix object** (`git show 0e71e66a4…:scripts/upgrade/lib.sh`). In a shallow clone without that object it **FAILS LOUDLY** rather than skipping — deliberate, but it makes the file history-sensitive.
- **The pytest twin SOURCES the real lib.sh in a bounded bash subprocess**, and the library appends a journal row to the FIXTURE install dir (`tmp_path`) via `scripts/upgrade/journal_splice.py`. No live dir is touched, but `python3` must be on PATH for that append (not for the assertions).
- **`origin/latest` moved TWICE under lane (1)** (`0e71e66a4 -> 4bf02c122` docs-only, then `-> 6b79cc900` carrying the sched-fire-watch verdict lane and a `! New version 0.32.4`), which moved lane (1)'s release slot from v0.32.4 to v0.32.5. It did **not** move under this lane — the tip was `0433b5b1f` at merge, at push, and after.
- **Pre-existing red, NOT introduced here, byte-identical at base and merged:** `tests/packs/preflight_census_test.sh` — 9 passed / 1 failed ("HEAD census total is 37, want 26"). Also pre-existing at base: `tests/test_release_journal.sh` times out at 900 s and `tests/test_rollback_target.sh` C6 fails.
- **The main repo directory `/home/nea/ensemble-src` is a detached HEAD 1807 commits behind the tip** (v0.30.9 vs v0.32.5). This lane hit it: the first greps for `pointer_alias_assert_commit` returned ZERO hits there and read as "the code does not exist", when in fact the fixed code exists only at the tip. Filed as anomaly `fa4b0316-fb5f-4f0e-9029-6b4630657d1a` (cluster `fe146037`). **Always read the tip, never the main dir.**
- **Environment note from the coder lane** (its own anomaly `ac705e65-1789-4771-9dc9-ee6921c2dbba`, not re-filed here): the DEPLOYED bash guard refused a scratch-only command and named a pattern (`unresolved-unit`) that does not exist in the repo's `daemon/tools/bash.py` — the deployed guard may diverge from the repo source. Not this lane's to fix.

## How to verify

```bash
WT=/home/nea/ensemble-src-wt-pa-remedy      # integration worktree (branch feature/pointer-alias-remedy-path)
cd "$WT"

# 1. THIS LANE'S pytest twin — 12 passed (the gate-verifiable form; NO PACKS.md row needed)
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -v
#   -> 12 passed in 2.88s

# 2. the shipped (UNREGISTERED) shell pack — 33 passed, 0 failed
bash tests/packs/pointer_alias_remedy_path_test.sh

# 3. the registered pack that greps the exact warn family + the remedy substring — 15 passed, 0 failed
bash tests/packs/relcur_flip_moves_alias_test.sh

# 4. the executor-family census (the gate that caught the first attempt) — 107 passed, 0 failed, ALL PASS
bash tests/test_executor_family_payload.sh

# 5. shell syntax
bash -n scripts/upgrade/lib.sh

# 6. NEGATIVE CONTROL — must go RED when the message names a bad path
mkdir -p /tmp/pa-neg/scripts/upgrade
cp scripts/upgrade/lib.sh /tmp/pa-neg/scripts/upgrade/lib.sh
sed -i 's/pointer-alias-repair\.sh/pointer-alias-repair-GONE.sh/g' /tmp/pa-neg/scripts/upgrade/lib.sh
PA_REMEDY_LIB=/tmp/pa-neg/scripts/upgrade/lib.sh /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -q
#   -> expect exit 1, "6 failed, 6 passed"

# 7. DISCRIMINATION — the same suite RED against the PRE-FIX lib.sh
git show 0e71e66a4ccf519e5cade949cc9a2dcb4635a258:scripts/upgrade/lib.sh > /tmp/pa-prefix-lib.sh
PA_REMEDY_LIB=/tmp/pa-prefix-lib.sh /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -q
#   -> expect exit 1, "6 failed, 6 passed"

# 8. the REAL frames (read-only)
sed -n '/^_pointer_alias_remedy_hint()/,/^}/p' /home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade/lib.sh > /tmp/pa-real-helper.sh
bash -c 'source /tmp/pa-real-helper.sh; _pointer_alias_remedy_hint; echo'   # -> Shape B (checkout-relative + root statement)
ls /home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade/pointer-alias-repair.sh   # must be ABSENT
ls -1 /home/nea/agents-ensemble/releases/v0.32.5/scripts/upgrade | wc -l             # -> 12
sha256sum /home/nea/agents-ensemble/releases/v0.32.5/ensemble-prod                     # -> e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad

# 9. landing evidence
git ls-remote origin refs/heads/latest                    # -> e82a9649ac90edc2e239fb15574f5dc6278dbf03
git ls-remote --tags origin refs/tags/v0.32.5 refs/tags/v0.32.5^{}
#   -> 702f1db68fce2bce1007bd0f44ae07ba1e20c690  refs/tags/v0.32.5
#      9077373194e86cce17437106dd913601bb71bde8  refs/tags/v0.32.5^{}
git log --oneline -3 e82a9649a
```

## Bash-raises used

**None.** No bash raise was consumed by this lane; every command stayed well under the 600 s default. Long operations ran in the background `proc` lane instead of a blocking bash call: `proc-2fcb799e` (the shell pack), `proc-49f09fb2` (executor-family census + relcur pack), `proc-16170c87` / `proc-9fa2f585` (negative control), `proc-9cc811eb` (pytest GREEN + both RED states), `proc-c4f3dabf` (the 10 gates on the merged tree).

## Complexity self-assessment

**MEDIUM** — the band assessed at plan-open, before dispatch; no handover was raised, so no override applies and the band is not softened.

Basis at plan-open for this lane: the commission's source fix was already landed by lane (1), so the residual code work was **one new test file** (disjoint from every contended path), but the lane still had to (a) re-derive the hypothesis against a tip that had moved twice, (b) verify lane (1)'s landed surface against the REAL staged payload and the REAL live-promote frame — including correcting two of the brief's own facts — and (c) run a live-host release lane with a pushed tip and a pushed tag.

Post-plan drivers absorbed **without** changing the band: (1) the **stale-checkout trap** — the main repo directory is a detached HEAD 1807 commits behind, which made the first source read return zero hits and read as "does not reproduce"; (2) the **extraction trap** — extracting the helper to `/tmp` moves `BASH_SOURCE` and silently degrades Shape A to Shape B, which would have made the checkout-frame case vacuous; both traps are now pinned by tests and disclosed above; (3) a **payload member-count discrepancy** between lanes (12 vs 14), reconciled by scope rather than buried; (4) the **tip-past-tag position** — a known house hazard with a leader-authorized remedy that is not this lane's to apply.

Had this lane been scoped from scratch — including authoring the source fix, the shell pack and the release lane — it would sit at **MEDIUM** as well: two small modules with disjoint file sets, a message-only source change with no schema or migration work and no core-daemon surgery, a bounded live-host read for the re-derivation, and a standard release lane. It did NOT reach **high**: no module exceeded one report plus one revision cycle, no conflict needed hand-resolution, no migration or daemon-core surgery was involved, and the release lane completed without a handover.
