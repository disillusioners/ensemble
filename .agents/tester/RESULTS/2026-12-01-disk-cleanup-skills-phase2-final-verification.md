# FINAL FUNCTIONAL VERIFICATION — Phase 2 disk-safety: disk-sweep registration fence + two cleanup skills

Date: 2026-12-01 (UTC) · Tester instance: 1e8830ca (dispatcher) · Lane `feature/disk-cleanup-skills`
Worktree `/home/nea/ensemble-src-wt-disk-cleanup-skills` · **Tip under test: `c3eb9c004987e3b400d54f8b2a47dcccaaae52eb`** · Base `2a734280b1867a138863760a51577856f2f0d99b`

## Verdict: **PASS-WITH-NOTES** (scoped to tip `c3eb9c004`)

Every load-bearing claim about the fence code, its tests, its mutations and its live behaviour was re-derived and holds. Two things do not hold as stated: (1) the "depth 3 ⇒ 7 FENCE_OK" figure is table-shape-dependent and measures 0 on a root-level registry table (the false-clear is real, but only for *subpaths* of undiscovered repos); (2) the tip PACKS row **re-introduced a citation that commit C had already corrected** — it claims `test_m3_census_linked_worktree_repo_derived` goes "RED when the `gitdir:` walk is removed", and the mutation proves it stays GREEN. The second is documentary (🟠 fix before merge, one-token change on a new commit), not a code defect.

### Method
Eight read-only workers (2× `test-pack-execution` for suite runs, 6 unspecialised for static/mutation/live-classify work). Every mutation ran in a `/tmp` `git archive` copy; the worktree was `git status --porcelain --untracked-files=all` **empty before and after every worker**. Live fence runs were `classify` only, through the committed blob (`git show <tip>:… | sh -s -- classify <tsv>`). Env scrubbed per variable; `ENSEMBLE_SELF_ENV=dev`; `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; no fetch/push; live install untouched.

| Worker | Instance | Scope | Scratch (left in place) |
|---|---|---|---|
| W1 static | 7624f46c | claims 1, 2, 12, 14 + inventory + receipts | `/tmp/dcs-static.7MswqN` |
| W2 fence suite | e0e291d6 | claim 3 | `/tmp/dcs-fencesuite.5CY8Fe` |
| W3 grammar mutation | fe8912f8 | claim 4 | `/tmp/dcs-grammar.4tq8fC` |
| W4 live classify | e69a49a1 | claims 6, 7, 8-live, 9-live, Dec-5 | `/tmp/dcs-live.3v37xW` |
| W5 receipts+tokens | ab837222 | claims 11, 13 | `/tmp/dcs-receipts.XvIjN3` |
| W6 fence mutations | 2c6b96fc | claims 8-mut, 9, 10 | `/tmp/dcs-fmut.mVxt5T` |
| W7 grammar suite | 8219a02a | claim 5 | `/tmp/dcs-gramsuite.qhjWk0` |
| W8 payload suite | e677f007 | claim 15 + base attribution | `/tmp/dcs-payload.SdoRqX` |

---

## Claims — re-derived

| # | Claim | Verdict | Receipt |
|---|---|---|---|
| 1 | Tip + topology | **CONFIRMED** | HEAD `c3eb9c004…`; `rev-list --count` 5; A→E linear (one parent each); `merge-base HEAD origin/latest` = `2a734280b` (NOT rebased); clean; `branch -r --contains HEAD` empty + `ls-remote --heads origin feature/disk-cleanup-skills` empty (unpushed); `tag --points-at HEAD` empty. **Note:** `origin/latest` itself has advanced to `b8189cd7` (remote-tracking ref == remote). |
| 2 | Fence blob identity | **CONFIRMED** | OID `99d4df72fafd4ee0f0da069cdfe4d1f4506f8ff2`; size 59,182; mode `100755`; sha256 `51bc5ac83adf83984400d0ecefc9001626c0e356284ac985885734b4654b234f` (committed == working tree, 755/59182); `bash -n` rc 0, `dash -n` rc 0; 1421 lines; shebang `#!/bin/sh`. Blob moved at **D** (`b54dceae…`/51,414 B at A=B=C → `99d4df72…`/59,182 B at D=E). |
| 3 | Fence suite 75 passed | **CONFIRMED** | Row invocation verbatim (+`--durations=10`): 75 collected / **75 passed** / 0 failed / 0 skipped / 0 deselected, rc 0, `75 passed in 23.70s` (wall 28.91 s). Slowest `test_m9b_default_roots_are_actually_used` **2.68 s** vs 30 s per-item budget. Second measurement on a scratch archive copy: 75 passed, 25.16 s. `daemon.__file__` resolves under the worktree; the test file imports no `daemon`. |
| 4 | 🔴 Grammar test has teeth | **CONFIRMED** | `tests/unit/test_skill_dispatch_grammar.py` reads the skills via `Path(__file__)…parents[2]` (filesystem; no git, no env; no hardcoded copy of skill text). Baseline 7 passed / 1 skipped. **M1** remove the bare `kind=` lines ⇒ 3 failed (`:111 no bare documented kind= line found`); remove every `kind=` line ⇒ 5 failed. **M2** defective "must carry a typed token" wording ⇒ 5 failed; the **byte-exact commit-A blobs** ⇒ 6 failed / 1 passed / 1 skipped. **M3** grammar regex drift ⇒ 3 failed. Changed value (`kind=decision` / `kind=zzz_bogus`) ⇒ RED. Part 2 proven live by dropping the sibling-branch `disk_inflight_detector.py` into scratch: 8 passed; mutating the real parser's regex ⇒ Part 2 RED. |
| 5 | Grammar suite 7 / 1 | **CONFIRMED** | 8 collected / 7 passed / 1 skipped, rc 0, 0.40 s. Skip reason verbatim: `REAL PARSER ABSENT on this tree: importlib.util.find_spec('disk_inflight_detector') is None and scripts/maintenance/ carries only disk_sweep_fence.sh — Part 1 above is the non-vacuous check on this branch; Part 2 becomes decisive once the sibling branch merges and the real extract_kind_token is importable`. **Merged-tree obligation:** re-run `test_part2_documented_kind_example_matches_the_real_parser`. Nit: the sibling branch is named only generically (never `feature/disk-inflight-detector`). |
| 6 | Registry sweep | **CONFIRMED** | Independent enumeration: 19 `.git` dirs + porcelain ⇒ **96** candidates (19 mains + 77 linked). Two reads: `# candidates=96` · `# refused=96` · `# refused_by_reason: protected_path=0 git_is_file=77 registered_worktree=19 repo_working_tree=0 enumeration_error:*=0` · `# fence_ok=0` · `# repos=19` · **rc 4**. All 96 rows refusals (77 LINKED + 19 REGISTERED); reason sum = refused = rows; repos = independent 19. Count stable at 96 in-window (no movement observed). |
| 7 | Envelope form | **CONFIRMED** | `git show c3eb9c004:scripts/maintenance/disk_sweep_fence.sh \| sh -s -- classify <tsv> --root /home/nea --max-depth 4` ⇒ rc 4 + receipt with `# candidates=` `# refused=` `# refused_by_reason:` `# fence_ok=` `# repos=` **`# sources:`** (colon) `# discovery-timeout=` `# flags:`. Ingest = one absolute path per line, no header; output header `F4_registration\treason\tpath`. |
| 8 | Default `--max-depth` = 4 | **CONFIRMED** (default + mutation) · **"7 FENCE_OK at depth 3" REFUTED on a root-level table** | `MAX_DEPTH=4` at fence:496; help :215 "(default 4)"; no-flag run echoes `--max-depth 4`. Mutation `4→3` (one line) ⇒ `test_d2_default_max_depth_is_four` RED (1F/74P); restore sha-verified. Live: depth 3 ⇒ `# repos=12`, depth 4 ⇒ `# repos=19`, default ⇒ 19. **Measured FENCE_OK at depth 3 = 0** on the registry table — the 7 undiscovered repos' roots are still refused by the discovery-independent clauses (`git_is_file`, `repo_working_tree`; mix shifts `registered_worktree 19→12, repo_working_tree 0→7`). The false-clear was reproduced where it actually lives: `…llm-supervisor-proxy-wt-credgrp/src` ⇒ REFUSED at depth 4, **FENCE_OK at depth 3**. |
| 9 | BOUND vs PRESENT (`# flags:`) | **CONFIRMED** | Live two-root run: `# flags: --root /home/nea --root /home/nea/Code --max-depth 4 --census <file> --repo /home/nea/Code/mcps_client --protected <arg> --protected <4 default>` — every root, depth, census, repo, protected present (default-protected are always listed; `--protected` is additive). Mutation: remove fence:1256–1282 (27 lines, parse-clean) ⇒ **3 RED**: `test_req2_stdout_receipt_summary_matches_rows`, `test_d4_receipt_records_census_and_repo_sources` (`assert len(flags) == 1`), secondary `test_d2_default_max_depth_is_four`. Restore sha-verified. |
| 10 | 12-reason enum, both directions | **CONFIRMED** | Documented (help :256–267) == emitted (`reason="…"`): `ok, protected_path, git_is_file, registered_worktree, repo_working_tree, enumeration_error:{no_repo_set, census_unreadable, census_unresolved, git_missing, not_root_attributed, enumeration_failed, root_discovery_failed}` — `comm` empty both ways. Mutations: +13th enum reason ⇒ RED (`documented but NEVER emitted`); code emits bogus ⇒ RED (`emitted but NOT documented`); −1 documented ⇒ RED. Help-vs-enum audit clean. |
| 11a | census `gitdir:` proof inert; "11 of 12" | **CONFIRMED in substance** · literal "12" **UNVERIFIABLE** | Order: `git -C … rev-parse --git-common-dir` at fence:867 precedes the `gitdir:` fallback at :882–892. Removing the fallback ⇒ exactly **1 RED** (`test_m3_gitdir_fallback_resolves_when_git_C_fails`), 8 other census nodes GREEN incl. `test_m3_census_linked_worktree_repo_derived`. Only **9** census-named nodes exist (1 fallback-served, 1 git-C-served, 7 never reach the `.git`-file branch) — the "12" population is not derivable from any receipt. |
| 11b | trim accounting | **CONFIRMED** (verifiable anchors) | −9 −58 +44 = −23; −23 +3 = −20; 1199 −20 = 1179. Baseline endpoint verified: `5a17fb43d:agents/ari/skills-template/resource-threshold-response.md` = 1199 o200k / 1192 cl100k / 4,617 B; the removed line = 77 tokens exact; +3 gap named (header rewording + pointer refinement, texts present). Intermediate-round figures (−9, 19, +44, 1179) have no git blobs; at frozen states the invocation line is 48/46 and the pointer 40 (grew before A froze). |
| 11c | `"$0"` hits are awk | **CONFIRMED** | 3 hits (fence:310–312), all inside `_normpath`'s awk program (`RS="/"`) — awk's current record; zero hits in shell context. |
| 12 | Forbidden tokens in code: 0 | **CONFIRMED at the guard's scope** (fence code) | List = `test_read_only_by_construction` (test:239–262): whole-word `rm mv cp dd chmod truncate mktemp` + literal `git worktree remove`, `git clean`, `-delete`, `-exec` over the fence's code lines ⇒ **0**. Independent destructive grep over the blob (incl. `mv touch mkdir chmod chown dd tee truncate install unlink shred find -delete rmdir`) ⇒ 0; only git surface is `rev-parse --git-common-dir` (:867) and `worktree list --porcelain` (:951). **Scope caveat:** over the 9 non-test code paths of the diff, whole-word hits are non-zero (rm 89, mv 17, cp 15, chmod 9, mktemp 9; `git worktree remove` 9, `git clean` 2, `-delete` 6) — all pre-existing content of the modified `stage.sh`/`executor_family.sh` or prose in the skill markdown; none is fence code. |
| 13 | Token budget 1173 o200k, 27 under 1,200 | **CONFIRMED at tip** | tiktoken 0.12.0 `o200k_base` (basis of `tests/benchmarks/measure_tokens.py`): `resource-threshold-response.md` = **1173** full-file incl. front-matter (body-only 1154; cl100k 1168). Headroom 27. **The 1,200 cap is defined nowhere in the tree** — it is the commit-A receipt's own prose budget ("Measured 1170 o200k tokens, 30 under the 1200 cap"); the file measures exactly 1170 at A, drifted +3 at D. Other skills (not auto-load): `worktree-reclaim.md` 13,218; `lane-disk-sweep.md` 5,513. |
| 14 | PACKS row: 23 node names, 0 missing | **CONFIRMED** | Lines 1–9: 23 genuine node names, all 23 defined in `tests/unit/test_disk_sweep_fence.py` (**0 missing**); the literal regex yields 25 because of two filepath artifacts (`test_disk_sweep_fence`, `test_skill_dispatch_grammar` from `.py` paths). 75 defs in the file. (Unscoped whole-PACKS counts today: 1472 distinct names / 2879 rows — not the 248/1,311 the developer quoted; irrelevant to the scoped claim.) |
| 15 | Payload suite 115 / 1, pre-existing | **CONFIRMED** | HEAD: `executor family payload tests: 115 passed, 1 failed`, rc 1, 78 s; red = `no scripts/upgrade/ file is missing from the family list` (test:152–160) naming `boot_smoke.sh` + `pointer-alias-repair.sh`. `executor_family_paths()` **byte-identical base↔HEAD** (sha256 `868a3789…`); both files exist at base with identical blob SHAs; daemon mirror `EXECUTOR_FAMILY_PATHS` (`daemon/tools/upgrade_journal.py:3446`) identical and omits both. Executed legs: BASE@BASE **103P/1F** (same red); HEAD@BASE 107P/9F (same red + 8 branch-feature-vs-base reds). Quarantine ledger row `executor-family-1` (QUARANTINE.md:192) covers it but names only `boot_smoke.sh` and cites a stale 85P/1F. |

### ensure.md (scoped to the change set — Tier 0: scripts + tests + skills markdown + `.agents/`; no core seam touched)
- Critical "no regressions in changed packs": fence pack **PASS** (75/75); grammar pack **PASS** (7/1, skip by design); payload pack **FAIL 1** — pre-existing, ledgered (QUARANTINE.md:192, stale wording).
- `dev.sh` carries `--timeout-graceful-shutdown 10` (`dev.sh:159`) — PASS (static).
- `concurrency_atomic_unit_test`: out of blast radius (no `daemon/` path in the diff).
- No quick fixes applied (read-only verification). No contradictions with ensure.md.

---

## Overstated / understated

**Overstated**
1. "depth 3 ⇒ 7 FENCE_OK" — not on a root-level registry table (0 measured). The true statement: at depth 3 the fence *discovers* 12 of 19 repos and any candidate **inside** a missed repo's working tree false-clears (reproduced on a subpath probe). The fix is right; the number describes a different table shape.
2. "11 of 12" census nodes — the file has 9 census-named nodes; the empirical result is 1 RED / 8 GREEN. The receipt's count is not reproducible.
3. "1,200 cap" — not a committed pin; prose only, unguarded (already drifted 1170 → 1173).
4. "Byte-identical base↔HEAD" for the payload suite — true for `executor_family_paths()` (the leg), not for the test file (+187 lines on this branch) nor the suite count (103 checks at base vs 116 at HEAD).

**Defect found (not in the developer's residual list) — 🟠 important**
- **Tip PACKS row regressed commit C's citation correction.** `.agents/tester/PACKS.md:8` at `c3eb9c004` says `test_m3_census_linked_worktree_repo_derived` — "RED when the `gitdir:` walk is removed". Mutation (W5, scratch copy, fallback :882–892 removed) shows that node **stays GREEN**; only `test_m3_gitdir_fallback_resolves_when_git_C_fails` goes RED. Commit C (`91e624bc4`) had the row citing the correct node (verified by `git show 91e624bc4:.agents/tester/PACKS.md`); commit E's re-stamp to D re-introduced the pre-C wording. Class: re-stamping a row from an older revision drops later corrections. Suggested fix: new commit F, one-token edit (`test_m3_census_linked_worktree_repo_derived` → `test_m3_gitdir_fallback_resolves_when_git_C_fails` in that clause). The node name itself is still valid for its "23 names" membership, so claim 14 is unaffected.

**Residuals the developer declares — anything understated?**
- Refusal set bounded by discovery / linked worktree of a missed repo / protected 8 vs 4 / unbounded stage-time family walk / payload integrity recorded not re-verified / flat `make install` ships no payload / lexical normalisation unpinned / census-walk `break` has no dedicated RED — none contradicted by this run. Additions from this run:
  - Discovery blind spot observed: `find` is permission-denied on `/home/nea/.install-snapshots` (the fence treats the root as ok and does not fail it) — anything inside is invisible to discovery; same class as "bounded by discovery", worth naming explicitly.
  - A stray `/home/nea/.cache/uv/sdists-v9/.git` (non-registry) exists under `/home/nea`; the fence refuses it fail-closed (`git_is_file`).
  - `--protected` is additive — no flag disables the default-protected set (behaviour, not a defect; the flags line always lists them).
  - Grammar test Part 1's `GRAMMAR` is a second copy of the parser anchor (drift hazard until merge; Part 2 decides on merge). Part 2 run alone is vacuous when extraction is empty — Part 1's `assert lines` is the only non-emptiness guard; add `assert lines` inside Part 2 on the merged tree.
  - The grammar file has no standalone PACKS row (scope-cell note only; deliberate per the row) — no per-pack timeout/runtime record.

**Dec-5 operational facts (re-measured)**
- `--root /home/nea --root /home/nea/Code --max-depth 4`: independent Code enumeration = 14 `.git` dirs, all already inside the `/home/nea` set; fence `# repos=19`, candidates 96; set-diff independent−fence **0 misses**, fence−independent **0 phantoms**.
- Registry count did **not** move during this verification (96 → 96, byte-identical tables). The "47→48" figure is **ensemble-src's linked-worktree count** (49 porcelain entries = 1 main + 48 `ensemble-src-wt-*`), not repos/candidates; the branch's own worktree (registered 2026-12-01T05:52:11Z) is the event that moved it 47→48 and candidates 95→96.

---

## Could not verify (stated plainly)
- The literal "12" population behind "11 of 12" (see 11a).
- Intermediate-round token figures (−9, pointer 19, +44, endpoint 1179) — no git blobs exist for them.
- The depth-3 "7 FENCE_OK" as a property of the developer's original table — only reproducible on a subpath-shaped table.
- The quarantine row's historical 3-leg refs (`6257d50f1`, `2a0e69b37`) were not re-executed; attribution here uses the current base `2a734280b`.

## Action needed
- [ ] 🟠 Commit F on the lane: restore the C citation in the PACKS row (one token). Do not amend/rebase E.
- [ ] On the MERGED tree: run `tests/unit/test_skill_dispatch_grammar.py` with the detector present — `test_part2_documented_kind_example_matches_the_real_parser` is decisive there (merge-gate obligation).
- [ ] Consider pinning the 1,200 o200k auto-load cap (test or convention) or stating it as prose-only.
- [ ] Refresh QUARANTINE.md:192 `executor-family-1` to name `pointer-alias-repair.sh` and the current base figure (103P/1F).
- [ ] Optional nits: name `feature/disk-inflight-detector` in the skip reason; `assert lines` inside Part 2; `origin/latest` has moved to `b8189cd7` — re-check merge-base before merge.

## Artifact note
This file and `LESSONS/2026-12-01-packs-row-restamp-drops-corrections.md` are **untracked** files written into the worktree **after** every clean-tree check in this report (all eight workers reported `git status --porcelain --untracked-files=all` empty at their end). Nothing was committed (read-only mandate). Commit them with the lane's docs or move them before the merge gate's clean-tree check.
