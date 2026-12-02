# HANDOFF — pointer-alias-remedy-path — the operator remedy hint must RESOLVE

- **Task**: `pointer-alias-remedy-path` — the pointer-alias alarm named a remedy path the operator could not run.
- **Lanes on this commission.** (1) **r2 developer** (`2929b015`) landed the source fix + the shell pack, pushed, tagged and staged v0.32.5. (2) **verification lane** (`e8542988`, this document) independently re-derived the hypothesis, verified lane (1)'s landed surface, added the gate-verifiable pytest twin, and — in one review-bounce round — corrected a false live-state record in its own handoff and closed a proven census-blindness gap in code.
- **Review**: `REVIEW: NEEDS-REVISION` (`8f41b2d9`) — *docs-only; the CODE verified on all five questions and needs no change*. Both findings are addressed below (one in docs, one in code).
- **Base**: `0e71e66a4ccf519e5cade949cc9a2dcb4635a258` (origin/latest at the fix's intake).
- **Release tip of the fix**: `9077373194e86cce17437106dd913601bb71bde8` — `! New version 0.32.5`. Tag `v0.32.5`, annotated object `702f1db68fce2bce1007bd0f44ae07ba1e20c690`, peeled `9077373194e86cce17437106dd913601bb71bde8`.
- **Staged release — LIVE STATE, CORRECTED (this handoff's prior revision recorded this falsely; see `## Known risks`).** — **no promote BY THIS LANE; v0.32.5 is LIVE as of 2026-12-02T07:19:20Z by the Emperor's own ceremony (run r-20261202-064117-a966; gate+soak green; previous=v0.32.3).** Verified read-only by this lane: `current → releases/v0.32.5`; `releases/current → v0.32.5`; `state.json` `current=v0.32.5`, `previous=v0.32.3`; history row `2026-12-02T07:19:20Z commit | promote v0.32.5 committed (gate+soak green; previous=v0.32.3; verify_elapsed_s=79s)`; `ensemble-prod --version` → **`Ensemble v0.32.5`**; daemon PIDs **1210940 / 1210998** started **07:16:47 / 07:16:48** from `/home/nea/agents-ensemble/current/ensemble-prod`. **The operator-remedy fix is therefore LIVE.** Independently confirmed by the leader on **five surfaces**: `/livez` reports `0.32.5`; the install pointer is `releases/v0.32.5`; `release_info` reads `current=v0.32.5` with `journal-match=yes`; `releases/state.json` reads `current=v0.32.5 previous=v0.32.3`; the daemon PIDs run from that path since 07:16:47.
- **TAG-IMMUTABILITY LINK — why v0.32.5 was never re-cut.** The live daemon was promoted from exactly the **peeled sha `907737319`** (`9077373194e86cce17437106dd913601bb71bde8`) — the same sha the `v0.32.5` tag peels to (annotated `702f1db68fce2bce1007bd0f44ae07ba1e20c690` → peeled `9077373194e86cce17437106dd913601bb71bde8`). Recorded in the live release's own `manifest.json`: `source_commit: 9077373194e8…` and `scripts_pin_commit: 9077373194e8…`, both exactly that peeled sha. **The tag's immutability is what makes the running release IDENTIFIABLE** — which is why it was never re-cut.
- **SUPERSEDED as ceremony candidate by v0.32.6** — tag annotated `384cd24bfb216e453cde085991525fe5e90e37fe` → peeled `d6f00f7364de5bf422635502fc5cba7ebdb28af7` (`! New version 0.32.6`), staged **10:12:49Z** (`manifest version v0.32.6`, `binary_version 0.32.6`, `binary_sha256 57f92d79d634aad6c38969f2…`), cut by the skill-delivery-truth lane. It **descends from this lane's prior tip** and its `scripts/upgrade/lib.sh` is **byte-identical** to this lane's (it carries the fix — 4 `_pointer_alias_remedy_hint` hits). The Emperor's ceremony now promotes from **v0.32.6**.
- **Staged binary (v0.32.5)**: sha256 `e450176f626688ac12a3ec7f2e8ac6368ecb112969cfb5b5849497dbecfd19ad`.
- **This lane's landing shas**: prior round `e82a9649a` (merge) + `4250b3849` (handoff). **This round**: module `4e8997cf2` (parent `d6f00f736`), merge **`dbdb75e42`**, handoff commit on top. All pushed FF with an explicit refspec (`git push origin feature/pointer-alias-remedy-path:latest`); no tag cut, re-cut or moved; no force; no `--tags`.
- **Knowledge note**: this lane's single `explore()` call **TIMED OUT** (300 s) and was NOT retried. The re-derivation is source- and live-host-derived, not KB-derived.

## Files touched across modules

**Lane (1) — the landed fix (NOT authored by this lane)**
- `scripts/upgrade/lib.sh` — fix `d04f2d9a2`, revision `68708a8c7`, merged `7b9f3ecd4` / `9b5bbf951`.
- `tests/packs/pointer_alias_remedy_path_test.sh` (new, mode 755) — merged `57415c78a`.

**Lane (2) — module `pa-remedy-pytest`, r1** (branch `feature/pa-remedy-pytest` @ `0e7d7dcbf`, merged `e82a9649a`)
- `tests/unit/tools/test_pointer_alias_remedy_path.py` (new, 658 lines, 12 nodes).

**Lane (2) — module `pa-remedy-pytest`, r2 (this round)** (@ `4e8997cf2`, parent `d6f00f736`, merged `dbdb75e42`)
- `tests/unit/tools/test_pointer_alias_remedy_path.py` — **+146 lines, 0 deletions**; the 12 r1 nodes are **byte-identical** (pure-addition diff). Three new nodes, 15 total.

**Integration owner (sonic-developer) — release mechanics + this handoff only, no source logic authored**
- `.agents/shared/planning/sonic-team/pointer-alias-remedy-path/HANDOFF.md` (this file).

**Deliberately NOT touched by this lane** (another lane owns them tonight): `.agents/tester/PACKS.md`, `scripts/maintenance/*`, `scripts/upgrade/executor_family.sh`, `daemon/tools/upgrade_journal.py`, `daemon/tools/upgrade_tools.py`, the declared executor-family list, `scripts/upgrade/lib.sh`, `scripts/upgrade/promote.sh`, `scripts/upgrade/pointer-alias-repair.sh`. Verified by `git diff --name-only d6f00f736..HEAD` → **exactly two paths**: this `HANDOFF.md` and `tests/unit/tools/test_pointer_alias_remedy_path.py` (measured at HEAD; the handoff is itself in the range). No version bump, no tag, no stage, no promote.

## What changed

### The re-derivation (commission item 1) — the intake REPRODUCES; the brief's cites are EXACT

`git show 0e71e66a4:scripts/upgrade/lib.sh` lines **5902** (alias-ABSENT arm) and **5907** (alias-MIS-POINTED arm) — the brief's cited line numbers correct to the line — named the remedy as the bare checkout-relative path `scripts/upgrade/pointer-alias-repair.sh`. `pointer_alias_assert_commit` was at `lib.sh:5888` (pre-fix numbering), called from `scripts/upgrade/promote.sh:1225` (commit path) and `:1472` (auto-rollback path). The third `_warn` never named a remedy and is unchanged.

**Resolution per emission context:** *checkout-run promote* — resolved only by **cwd-luck** from a checkout root, the message never stating the root. *payload-run promote* — **NEVER** resolved: `executor_family_paths()` does not list the repair tool (`grep -c 'pointer-alias-repair' scripts/upgrade/executor_family.sh` = 0), so the payload does not ship it. *staged install* — same, absent.

**Payload member count — reconciled, both numbers correct for different scopes** (on the record so the discrepancy is not buried): `releases/v0.32.5/scripts/upgrade/` = **12** regular files (`ls -1 | wc -l` = 12; `find -maxdepth 1 -type f` = 12; subdirs = 0; identical at v0.32.3). `releases/v0.32.5/scripts/` whole subtree = **14** = the 12 + `install-dir-guard.sh` + `stop-ensemble.sh`. Lane (1) counted 14 (subtree scope), this lane 12 (`upgrade/` scope). Load-bearing fact identical in both: `find $P/scripts -name 'pointer-alias-repair*'` = **0**.

### The fix (commission item 2) — landed by lane (1), independently verified by this lane

`_pointer_alias_remedy_hint` (`scripts/upgrade/lib.sh:5894`) resolves the remedy **by construction** from the emitting lib.sh's own directory: `lib.sh` is sourced through an ABSOLUTE path (`promote.sh:71` builds `SCRIPT_DIR`; `:123` sources `$SCRIPT_DIR/lib.sh`), so `${BASH_SOURCE[0]}` is absolute and the sibling check is cwd-independent.

- **Shape A — tool PRESENT as a sibling (checkout frame):** `repair (operator-run): <ABS>/scripts/upgrade/pointer-alias-repair.sh --install-dir <INSTALL_DIR>` — absolute, `-f`-guarded, resolves from ANY cwd.
- **Shape B — tool ABSENT from this tree (payload frame):** `repair (operator-run from your ensemble checkout): scripts/upgrade/pointer-alias-repair.sh --install-dir <INSTALL_DIR> — the repair tool is NOT present in this tree (the staged payload does not ship it)` — checkout-relative plus an explicit root statement.

Both keep the literal substring `scripts/upgrade/pointer-alias-repair.sh` (the registered pack's greps at `tests/packs/relcur_flip_moves_alias_test.sh:92`/`:147` depend on it); the warn PREFIX through the `;` is byte-unchanged; journal `warn` rows and loud/never-fatal semantics untouched; the tool was **NOT** added to the payload family.

**Verified against the REAL artifacts** (this lane's runs): the real staged payload `releases/v0.32.5/scripts/upgrade/lib.sh` emits **Shape B** with the tool genuinely absent (`find` → 0); the real checkout frame emits **Shape A** with an absolute path that exists; the real live-promote frame `/home/nea/ensemble-src-wt-scripts-pin/scripts/upgrade/lib.sh` emits **Shape A**. `INSTALL_DIR` is set by `resolve_env` (`lib.sh:1335`/`:1343`) before `promote.sh:201`; `--install-dir` is accepted at `pointer-alias-repair.sh:20` and its default (`:10`) equals the hint's fallback — the operator's next step is executable as written.

### The mirror check (commission item 3) — PASS, no mirror exists

`grep -rn "pointer_alias\|pointer-alias" daemon/` = **0 hits**. The only `lib.sh` in the tree is `scripts/upgrade/lib.sh`. The warn string occurs only in `scripts/upgrade/lib.sh` (the two arms), the two packs, and `.agents/tester/PACKS.md`. The staged payload ships the **same** `lib.sh` file, so the fix lands in the payload automatically.

### The test (commission item 4) — r1: the gate-verifiable pytest twin

**The gap.** `tests/packs/pointer_alias_remedy_path_test.sh` is **UNREGISTERED** — `.agents/tester/PACKS.md` has **zero** rows for `pointer_alias_remedy_path_test` — and an unregistered pack is **not gate-verifiable**. PACKS.md is contended tonight (5 in-flight branches; `wt-hbfix` staged `M`, `wt-pok-family-strict` worktree ` M`), so this lane could not add the row. **The pytest twin is NOT orphaned**: `tests/unit/tools/` is covered by REGISTERED dir-glob rows — `unit_tools_census` (`PACKS.md:2798`, `pytest tests/unit/tools/`) and the broad tool sweep (`PACKS.md:795`, the whole `tests/unit/tools/` tree) — collected 0-deselected and green. **The row text is recorded in the tester's RESULTS artifact** (`.agents/tester/RESULTS/sonic-pointer-alias-remedy-path-results.md`, untracked in this worktree, never staged by this lane).

**r1** delivered `tests/unit/tools/test_pointer_alias_remedy_path.py`: ONE resolver `resolve_remedy(warn_line, payload_root=None, checkout_root=REPO_ROOT)` encoding the operator's rule — **C1** names the tool, **C2** states the root, **C3** the resolved path EXISTS as a regular file, **C4** it IS the repo repair tool — plus a payload-root guard. Any violation is **REJECTED** with a reason. Cases: both warn arms driven from the REAL lib.sh, the payload frame, **4 negative controls**, the pre-fix discrimination, and the BASH_SOURCE extraction trap.

### The test — r2 (this round): closing the census-blindness gap the reviewer proved

**The gap (reviewer finding 2, reproduced by this lane with a positive control).** `tests/test_executor_family_payload.sh` builds its invocation regex from the **LITERAL basename only**. The `$remedy_base` indirection that keeps the shipped advisory mention census-clean **also blinds the gate**. Rebuilding the gate's exact `_inv_re` and probing:

| Shape | Gate regex |
|---|---|
| `bash "$self_dir/$remedy_base"` | **no-hit — BLIND** |
| `exec "$SCRIPT_DIR/$remedy_base"` | **no-hit — BLIND** |
| `bash "$self_dir/pointer-alias-repair.sh"` (positive control) | **HIT** |
| `. "$SCRIPT_DIR/pointer-alias-repair.sh"` (positive control) | **HIT** |
| shipped advisory `printf … $self_dir/$remedy_base …` | no-hit (correctly clean) |

**The fix — three new nodes (15 total).** (i) `test_no_invocation_token_in_command_position_targets_the_repair_tool` scans the REAL lib.sh for **ZERO** invocation tokens (`bash`/`sh`/`.`/`source`/`exec`/leading `./`) in command position whose operand resolves to the repair tool via **`$remedy_base` OR the literal basename** — mirroring the gate's INTENT without its blindness, with a not-vacuous self-check. (ii) `test_the_invocation_scan_goes_red_on_each_injected_shape` — in-file mutation proof over each injected shape, **text-only by design** (the mutated copy is read, NEVER sourced: an executed `bash "$self_dir/$remedy_base"` would run the repair tool against its built-in default install dir = the LIVE host). (iii) `test_no_line_that_mentions_the_remedy_indirection_trips_the_invocation_scan` — a no-false-positive pin over every real line carrying the indirection. New dev seam `PA_REMEDY_SCAN_LIB` overrides ONLY the scan's text input (read, never sourced).

**Empirical strength — MEASURED, 15 of 22 (this lane re-measured it against the spec lane's mutants).** The committed scan (`_INVOCATION_RE`, `tests/unit/tools/test_pointer_alias_remedy_path.py:694-699`) was applied to the parallel spec lane's **22 pre-built mutant** lib.sh files (`/tmp/pa-assertion-spec/mutants/`, built from the same base `d6f00f736`). It **HITS 15**: `M1`, `M2`, `M3`, `M4`, `NEG-insert-m1`, `E1a`, `E1b`, `E3a`, `E3b`, `E5`, `E8`, `E9`, `E12`, `E13`, `E15`. It **MISSES 7**: `E2-bash-c`, `E4-other-var`, `E6-sh-c`, `E7-continuation`, `E10-eval`, `E11-backtick`, `E14-direct`. So the pin covers the four shapes this commission is about (M1/M2/M4 indirection + M3 literal) and most direct evasions, but it is **NOT** "every invocation shape" and it is **NOT** equivalent to the spec analyzer.

**Correction of the earlier matrix claim (withdrawn).** An earlier revision of this file reported "ALL 22 RED" and concluded the assertion "catches every invocation shape in the spec's proof matrix, evasions included" and was "equivalent on the matrix" to the spec lane's analyzer. **Both statements are WITHDRAWN — they were wrong.** The leader-run 22/22 matrix was measured on **REPLACE-style** mutants (the invocation **replaced** the advisory `printf`). On the 7 shapes the pin misses, that RED came from the **r1 resolution nodes reacting to the removed `printf`** — not from the new pin; the "3–4 failed each" fingerprint (4 on the 15 HIT shapes, 3 on the 7 MISS shapes) is exactly that. With **ADD-style** mutants (invocation inserted, advisory `printf` left intact) the committed pin stays **GREEN** on all 7 — a genuine detection gap in the never-invoked property. See `## Known risks` for the residual.

**Why the STRONGER spec analyzer was not adopted.** The spec lane's analyzer (`/tmp/pa-assertion-spec/pa_scan.py`) is **strictly stronger** — 22/22 proven — but it was **not** adopted, and the reason was the **single-round limit**, **not** equivalence. It remains the available upgrade path for a future lane (its own honest boundaries are the spec lane's to state). Its artifacts stay in `/tmp/pa-assertion-spec/` and are **not in the repo**. Likewise, widening the committed regex to close the 7 gaps is a **future-lane option**, named here and not taken in this docs-only round.

**The tester mutation-proved the blind spot is WORSE than the reviewer's probe** (anomaly `7b574ce4`): of the invocation shapes, only the LITERAL-basename form (M3) is caught by the census gate (**106/1 RED**). The three `$remedy_base` indirection shapes are GREEN under BOTH the census **and** the r1 12-node twin: **M1** `bash "$self_dir/$remedy_base"`, **M2** `exec "$SCRIPT_DIR/$remedy_base"`, **M4** `bash scripts/upgrade/$remedy_base`. The census keys on the literal basename the shipped source deliberately never spells, so it does **NOT** backstop the property. **The r2 assertion must reject ALL of them — and does.**

**Mutation proof — FOUR shapes, this lane's own run** (independent copies built from the real lib.sh and driven via `PA_REMEDY_SCAN_LIB`, read and never sourced):

| Shape | Injected line | Result |
|---|---|---|
| **M1** | `bash "$self_dir/$remedy_base"` | **1 failed / 14 passed** — RED |
| **M2** | `exec "$SCRIPT_DIR/$remedy_base"` | **1 failed / 14 passed** — RED |
| **M4** | `bash scripts/upgrade/$remedy_base` | **1 failed / 14 passed** — RED |
| **M3** (literal, control) | `bash "$self_dir/pointer-alias-repair.sh"` | **1 failed / 14 passed** — RED |
| real lib.sh (control) | — | **15 passed** — GREEN |

The RED is **surgical**: exactly ONE node flips per shape (`test_no_invocation_token_in_command_position_targets_the_repair_tool`), all 14 others stay green; restore (seam unset) → **15 passed**. Re-verified on the final committed tree.

**Negative control (r1, unchanged).** Mutating the remedy basename → **6 failed / 6 passed**, rejecting on C1/C3/C4. **Discrimination:** the suite against the PRE-FIX lib.sh (`0e71e66a4…`) → **6 failed / 6 passed**; the dedicated node pins the reason — *"the pre-fix message states NO root"* (`assert not res.c2_states_root`).

### The landing (commission item 6)

`origin/latest` was re-fetched and re-`rev-parse`d IMMEDIATELY before each push. The tip moved twice under this commission: `4250b3849` → `d6f00f736` (v0.32.6, which descends from this lane's tip), then this round's `dbdb75e42` + the handoff commit. Both worktrees were moved onto the new tip before merging, so no rebase was required and the gates were re-run on the merged tree. Every push was FF-only with an explicit refspec; no `--tags`, no force, no re-cut tag.

## What is UNTESTED

- **Live enforcement** — **no promote BY THIS LANE; v0.32.5 is LIVE as of 2026-12-02T07:19:20Z by the Emperor's own ceremony (run r-20261202-064117-a966; gate+soak green; previous=v0.32.3).** Genuine residue, kept honestly: the ceremony was **not run BY US**, and in the payload frame the hint resolves only in a checkout that **actually carries the repair tool** — the tool first shipped in `v0.31.46` (`2e36aaa70`), is **absent from the main checkout at v0.30.9** (`bf4bfde6e`), and **the live install has no `scripts/` at all** (`/home/nea/agents-ensemble/` holds only `config.yaml`, `current`, `data`, `docs`, `launcher.sh`, `releases`). Shape B tells the operator to go to their checkout; if they have none, there is nothing to run — that is a product decision above this lane.
- **~~The MIS-POINTED arm on the REAL staged payload~~ — CLOSED by the tester lane** (not by this lane): Shape B on `releases/v0.32.5` with the tool genuinely absent; Shape A on the checkout and on the live-promote `wt-scripts-pin` frame; all captured from an unrelated cwd. The tester's RESULTS artifact carries the evidence. This lane's own capture covered the ABSENT arm only.
- **The full default pytest run over `tests/`** was NOT executed — only this file, plus a `--collect-only` of `tests/unit/tools` (6003 tests collected under the DEFAULT addopts). The tester lane owns the full execution.
- **macOS/BSD and pytest-xdist** — not exercised (Linux/bash only).
- **The payload frame is a temp copy of the REAL lib.sh**, not a drive of the staged tree (house fence: no live-host contact in tests). The real staged payloads WERE probed read-only, out-of-band.
- **`ENSEMBLE_ROLLBACK_SAFE=1`** rests on a static diff (`git diff v0.32.4..v0.32.5 -- daemon/migrations/versions/` = EMPTY). **No live rollback drill** was performed.
- **Three additional injected shapes** (dot-source + literal, `source "$self_dir/$remedy_base"`, leading `./scripts/upgrade/pointer-alias-repair.sh`) are proven by the in-file mutation node only, not by separate pytest-level seam runs.
- **The scanner is asserted ONLY against `scripts/upgrade/lib.sh`** (the brief's scope); no repo-wide false-positive sweep was run.
- **The r1 RED demonstrations** (pre-fix lib; mutated remedy basename) were not re-run in r2 — out of that round's scope; the 12 r1 nodes are byte-identical and green in the default run.

## Known risks

- **⚠ A FALSE LIVE-STATE RECORD WAS SHIPPED IN THIS HANDBOOK'S PRIOR REVISION — corrected here.** The previous revision of this file stated *"NO promote performed — the live daemon is still v0.32.3 and does NOT carry this fix."* That was **FALSE at its own commit time** (`4250b3849`, 08:50:47Z): v0.32.5 had been promoted at **07:19:20Z**. Cause: this lane carried lane (1)'s 06:27:40Z header forward **without re-reading live state**. Filed by the reviewer as anomaly `85b2cae0`. **The lesson is procedural and now applied: a live-state claim is re-read from the host at write time, never inherited from another lane's header.** Both sites are corrected in this revision.
- **TAG-IMMUTABILITY LINK (recorded explicitly, as demanded).** The live daemon was promoted from exactly the **peeled sha `907737319`** (`9077373194e86cce17437106dd913601bb71bde8`) — the same sha the `v0.32.5` tag peels to (annotated `702f1db68fce2bce1007bd0f44ae07ba1e20c690` → peeled `9077373194e86cce17437106dd913601bb71bde8`). **The live release is PINNED to the peeled tag sha** — the live `manifest.json` records `source_commit: 9077373194e8…` and `scripts_pin_commit: 9077373194e8…`, both exactly that sha. **The tag's immutability is what makes the running release IDENTIFIABLE, and that is why the tag was never re-cut.** Corollary: this lane's commits land past the tag and never move it.
- **The tip now sits PAST the v0.32.6 tag** (`d6f00f736`): this round adds the r2 merge + this handoff on top. Per POK `stage-01-l1-tip-ahead-of-tag`, a subsequent `stage.sh live` compares HEAD to `refs/remotes/origin/latest` and, when the tip advances past the tag, **refuses with exit 78 (non-tip-tree)**; the sanctioned remedy is a **leader-authorized re-tag at the tip** or a NEW version slot — **never `--allow-stale-stage`**. This lane did not re-tag and did not stage. Note v0.32.6 is already staged and carries the fix, so the ceremony is not blocked by this.
- **The executor-family census gate is BLIND to the `$remedy_base` indirection** — proven above with a positive control, and **no longer the pin** for this message. The pin is now the r2 pytest twin (15 nodes). The gate still catches the LITERAL-basename invocation forms.
- **ACCEPTED RESIDUAL — 7 evasion shapes the pinned scan does not catch (disclosed, NOT closed).** The committed scan HITS 15 of the spec lane's 22 probes and **MISSES 7**: `E2-bash-c`, `E4-other-var`, `E6-sh-c`, `E7-continuation`, `E10-eval`, `E11-backtick`, `E14-direct`. With an **ADD-style** edit (invocation inserted, advisory `printf` intact) those 7 leave the whole suite GREEN. **This is a future-edit-shaped detection gap in the never-invoked property — NOT a present-tree defect:** the shipped tree is scan-clean (**0 findings** on the real `lib.sh`), the pin is not vacuous (it HITs all four shapes this commission targets and 11 further evasions), and nothing today invokes the repair tool. The available closure is the spec lane's analyzer (`/tmp/pa-assertion-spec/pa_scan.py`, 22/22 proven, unadopted — single-round limit) or a widened regex; both are **future-lane options**.
- **CORRECTION (withdrawn claim).** An earlier revision stated that `bash "$remedy_base"` (bare tail, no `/`) was caught by **NEITHER** the census gate **NOR** the r2 regex. **That was wrong:** the r2 regex's prefix group is OPTIONAL (`(?:[^\"'\s]*/)?`), so `bash "$remedy_base"` **HITs** (verified). The true residual is the 7 named shapes above, not the bare tail.
- **The command-position class includes `(`** — a quoted string embedding `( bash $var/<tail>` could false-positive. Today: zero hits on the real lib.sh, and the mention-lines node pins the two printf arms + the guard as clean.
- **The in-file mutation node pins the anchor** `    local remedy_base="pointer-alias-repair.sh"`; if the helper is refactored, that node fails LOUDLY telling the maintainer to update the fixture anchor (intentional, not silent).
- **`PA_REMEDY_SCAN_LIB` / `PA_REMEDY_LIB` are dev seams only this lane uses**; their targets must NEVER be sourced (live-install hazard documented in the test docstrings).
- **Shape A's absolute path is host- and worktree-specific.** Re-derived per emission from the running lib.sh's own directory; a path captured from an old log goes stale if that worktree is moved or removed. Shape A also depends on the sibling directory being literally `scripts/upgrade`.
- **Two implementations of one rule can drift.** The shell pack and the pytest twin both pin the literal `scripts/upgrade/pointer-alias-repair.sh`; if the tool moves inside the tree, BOTH must be re-pointed. The pytest twin is the gate-verifiable one (the pack is unregistered).
- **The pre-fix discrimination node needs the pre-fix object** (`git show 0e71e66a4…:scripts/upgrade/lib.sh`). In a shallow clone without it, it **FAILS LOUDLY** rather than skipping — deliberate, but it makes the file history-sensitive.
- **The pytest twin SOURCES the real lib.sh in a bounded bash subprocess**, and the library appends a journal row to the FIXTURE install dir (`tmp_path`) via `scripts/upgrade/journal_splice.py`. No live dir is touched, but `python3` must be on PATH for that append.
- **Pre-existing red, NOT introduced here:** `tests/packs/preflight_census_test.sh` — 9 passed / 1 failed ("HEAD census total is 37, want 26"). Also pre-existing at base: `tests/test_release_journal.sh` times out at 900 s and `tests/test_rollback_target.sh` C6 fails.
- **The tester's RESULTS artifact is UNTRACKED in this worktree — DECISION: it does NOT ship.** `.agents/tester/RESULTS/sonic-pointer-alias-remedy-path-results.md` is another lane's artifact; this lane never staged it and never will (the whole round's diff is exactly 2 files, verified). **Operational guard:** `_git_dirty_porcelain` (`lib.sh:3946`) treats ANY untracked file as dirty, so **that worktree must never be used as a staging tree while it is dirty** — this lane staged nothing, from anywhere. The file is left in place for the tester lane to land with its PACKS.md row when the contention clears.
- **The main repo directory `/home/nea/ensemble-src` is a detached HEAD 1807 commits behind the tip** (v0.30.9 vs v0.32.6). This lane hit it: its first greps returned ZERO hits there and read as "the code does not exist". Filed as anomaly `fa4b0316-fb5f-4f0e-9029-6b4630657d1a` (cluster `fe146037`). **Always read the tip, never the main dir.**
- **Environment note from the coder lane** (its own anomaly `ac705e65-1789-4771-9dc9-ee6921c2dbba`, not re-filed here): the DEPLOYED bash guard refused a scratch-only command and named a pattern (`unresolved-unit`) that does not exist in the repo's `daemon/tools/bash.py` — the deployed guard may diverge from the repo source. Not this lane's to fix.

## How to verify

```bash
WT=/home/nea/ensemble-src-wt-pa-remedy      # integration worktree (branch feature/pointer-alias-remedy-path)
cd "$WT"

# 1. the pytest twin — 15 passed (12 r1 + 3 r2). NO PACKS.md row needed.
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -v

# 2. the shipped (UNREGISTERED) shell pack — 33 passed, 0 failed
bash tests/packs/pointer_alias_remedy_path_test.sh

# 3. the registered pack that greps the exact warn family + the remedy substring — 15 passed, 0 failed
bash tests/packs/relcur_flip_moves_alias_test.sh

# 4. the executor-family census — 107 passed, 0 failed, ALL PASS
bash tests/test_executor_family_payload.sh

# 5. shell syntax
bash -n scripts/upgrade/lib.sh

# 6. NEGATIVE CONTROL (r1) — the message names a bad path -> RED
mkdir -p /tmp/pa-neg/scripts/upgrade
cp scripts/upgrade/lib.sh /tmp/pa-neg/scripts/upgrade/lib.sh
sed -i 's/pointer-alias-repair\.sh/pointer-alias-repair-GONE.sh/g' /tmp/pa-neg/scripts/upgrade/lib.sh
PA_REMEDY_LIB=/tmp/pa-neg/scripts/upgrade/lib.sh /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -q      # -> 6 failed, 6 passed

# 7. DISCRIMINATION (r1) — RED against the PRE-FIX lib.sh
git show 0e71e66a4ccf519e5cade949cc9a2dcb4635a258:scripts/upgrade/lib.sh > /tmp/pa-prefix-lib.sh
PA_REMEDY_LIB=/tmp/pa-prefix-lib.sh /home/nea/ensemble-src/.venv/bin/python \
  -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -q      # -> 6 failed, 6 passed

# 8. MUTATION PROOF (r2, THE NEW ASSERTION) — each injected shape -> surgical RED (1 failed / 14 passed)
for shape in 'bash "$self_dir/$remedy_base"' 'exec "$SCRIPT_DIR/$remedy_base"' 'bash "$self_dir/pointer-alias-repair.sh"'; do
  sed "s|^    local remedy_base=\"pointer-alias-repair.sh\"|    local remedy_base=\"pointer-alias-repair.sh\"\n    $shape|" \
    scripts/upgrade/lib.sh > /tmp/pa-inject.sh
  PA_REMEDY_SCAN_LIB=/tmp/pa-inject.sh /home/nea/ensemble-src/.venv/bin/python \
    -m pytest tests/unit/tools/test_pointer_alias_remedy_path.py -q    # -> 1 failed, 14 passed
done
#    (the copies are READ by the scan, never sourced — sourcing would run the repair tool
#     against its built-in default install dir = the LIVE host)

# 9. the REAL frames (read-only)
sed -n '/^_pointer_alias_remedy_hint()/,/^}/p' /home/nea/agents-ensemble/releases/v0.32.6/scripts/upgrade/lib.sh > /tmp/pa-real-helper.sh
bash -c 'source /tmp/pa-real-helper.sh; _pointer_alias_remedy_hint; echo'   # -> Shape B (checkout-relative + root statement)
find /home/nea/agents-ensemble/releases/v0.32.6/scripts -name 'pointer-alias-repair*' | wc -l   # -> 0 (tool NOT in the payload)
ls -1 /home/nea/agents-ensemble/releases/v0.32.6/scripts/upgrade | wc -l                     # -> 12

# 10a. TAG-IMMUTABILITY LINK — the live release is PINNED to the peeled tag sha (why the tag was never re-cut)
python3 -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.32.5/manifest.json'));print('source_commit:',m['source_commit']);print('scripts_pin_commit:',m['scripts_pin_commit'])"
#   -> both 9077373194e86cce17437106dd913601bb71bde8 == the sha v0.32.5 peels to (702f1db68 -> 907737319)
#      the tag's immutability is what makes the running release IDENTIFIABLE

# 10. LIVE STATE (read-only — re-read it, do not inherit it)
readlink -f /home/nea/agents-ensemble/current                       # -> .../releases/v0.32.5
readlink -f /home/nea/agents-ensemble/releases/current              # -> .../releases/v0.32.5
/home/nea/agents-ensemble/current/ensemble-prod --version           # -> Ensemble v0.32.5
python3 -c "import json;d=json.load(open('/home/nea/agents-ensemble/releases/state.json'));print(d['current'],d['previous'])"  # -> v0.32.5 v0.32.3

# 11. landing evidence — RE-FETCH FIRST, NEVER TRUST A WRITTEN SHA.
#     The tip was d6f00f736 (v0.32.6) when this round opened; it had already moved twice
#     under this commission (4250b3849 -> d6f00f736) and moved again when this round landed.
#     Read it from the remote at verification time:
git fetch origin latest && git rev-parse origin/latest
git ls-remote --tags origin refs/tags/v0.32.6 refs/tags/v0.32.6^{}
#   -> 384cd24bfb216e453cde085991525fe5e90e37fe  refs/tags/v0.32.6
#      d6f00f7364de5bf422635502fc5cba7ebdb28af7  refs/tags/v0.32.6^{}
git ls-remote --tags origin refs/tags/v0.32.5 refs/tags/v0.32.5^{}
#   -> 702f1db68fce2bce1007bd0f44ae07ba1e20c690  refs/tags/v0.32.5
#      9077373194e86cce17437106dd913601bb71bde8  refs/tags/v0.32.5^{}
```

## Bash-raises used

**None.** No bash raise was consumed by this lane; every command stayed well under the 600 s default. Long operations ran in the background `proc` lane: `proc-2fcb799e` (shell pack), `proc-49f09fb2` (census + relcur), `proc-16170c87` / `proc-9fa2f585` (negative control), `proc-9cc811eb` (pytest GREEN + both RED states), `proc-c4f3dabf` (the 10 gates on the merged tree), `proc-403eaed9` (baseline at the moved tip), `proc-7570cb6a` (r2 mutation proof), `proc-8c2715ba` (r2 gates on the merged tree).

## Complexity self-assessment

**MEDIUM** — the band assessed at plan-open, before dispatch; no handover was raised, so no override applies and the band is not softened.

Basis at plan-open for this lane: the commission's source fix was already landed by lane (1), so the residual code work was **one new test file** (disjoint from every contended path), but the lane still had to (a) re-derive the hypothesis against a tip that moved repeatedly, (b) verify lane (1)'s landed surface against the REAL staged payload and the REAL live-promote frame — including correcting two of the brief's own facts — and (c) run a live-host release lane with a pushed tip and pushed tags.

Post-plan drivers absorbed **without** changing the band: (1) the **stale-checkout trap** (main repo dir 1807 commits behind — first source read returned zero hits); (2) the **extraction trap** (extracting the helper to `/tmp` moves `BASH_SOURCE`, silently degrading Shape A to Shape B); (3) a **payload member-count discrepancy** between lanes (12 vs 14), reconciled by scope rather than buried; (4) the **tip-past-tag position**, a known house hazard with a leader-authorized remedy that is not this lane's to apply; (5) a **review bounce** (`REVIEW: NEEDS-REVISION`, docs-only on the code) that produced one false live-state record — this lane's own error, carried forward from another lane's header without re-reading the host — and one proven census-blindness gap, both fixed in one round (docs + code).

Had this lane been scoped from scratch — including authoring the source fix, the shell pack and the release lane — it would sit at **MEDIUM** as well: two small modules with disjoint file sets, a message-only source change with no schema or migration work and no core-daemon surgery, a bounded live-host read, and a standard release lane. It did NOT reach **high**: no module exceeded one report plus one revision cycle, no conflict needed hand-resolution, no migration or daemon-core surgery was involved, and the release lane completed without a handover.
