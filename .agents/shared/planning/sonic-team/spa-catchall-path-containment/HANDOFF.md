# HANDOFF - SPA catch-all path containment (commission `spa-catchall-path-containment`)

**Lane:** sonic-developer · **Modules:** 3 (fix / sweep / pack), disjoint file sets, ONE parallel wave
**Base at commission open:** `097237f4a730043c5752d810817e8efcf5d4dbff` (= origin/latest then; it had already moved once from the `d56c1100` quoted in the dispatch)
**Landed fix tip:** `c42a95268b9091604f5fe961a85b2bf657d2f8a2` - **PUSHED to `origin/latest`** (`097237f4a..c42a95268`, explicit refspec `git push origin feature/spa-containment:latest`)
**origin/latest tip after the fix push:** `c42a95268b9091604f5fe961a85b2bf657d2f8a2` (verified: `git rev-parse origin/latest`; `git merge-base --is-ancestor c42a95268 origin/latest` returns 0). This HANDOFF.md is a docs-only commit riding on top of that tip and adds no code.
**Merge chain:** `62dce7131` (fix) -> `ec595192e` (sweep) -> `c42a95268` (pack). ZERO conflicts in all three slots.
**NOT DONE (fenced by the dispatch):** no tag, no stage, no release, no promote, no daemon restart, no systemctl verb, no secret rotated, no .env edit, no firewall change, no live view mutated.

## Files touched across modules

**Module 1 - `spa-containment-fix`** (branch `feature/spa-containment-fix`, commit `3d9cde7eb`)
- `daemon/api.py`

**Module 2 - `path-traversal-sweep`** (branch `feature/spa-containment-sweep`, commit `71d975c33`)
- `daemon/routers/agents.py`
- `daemon/tools/agent_mother.py`
- `tests/unit/test_path_traversal_sweep.py` (new, 29 nodes)
- `.agents/shared/planning/sonic-team/spa-catchall-path-containment/SWEEP-VERDICTS.md` (new, the auditable ledger)

**Module 3 - `spa-containment-pack`** (branch `feature/spa-containment-pack`, commit `2d4ef9502`)
- `test/packs/spa_catchall_path_containment_unit_test.sh` (new, mode 755)
- `tests/unit/test_spa_catchall_path_containment.py` (new, 18 nodes)
- `.agents/tester/PACKS.md` (+10 / -0 lines - no existing row reformatted or reordered)

Union vs base = 8 files. The three modules' file sets are pairwise disjoint.

## What changed

**The named defect is closed.** The SPA catch-all route `@app.get("/{path:path}")` -> `serve_ui_assets(path)` joined the URL segment onto `FRONTEND_DIST` unnormalized. At the base the join was `asset_path = FRONTEND_DIST / path` -> `asset_path.exists()` -> `FileResponse(str(asset_path))` - no normpath, no resolve(), no containment. Because the SPA carve-out in `daemon/middleware/auth.py` (`:77` `SPA_CARVE_OUT_PREFIXES`, `:458-471` `_is_spa_asset`) makes every path that does NOT start with `api`/`ws`/`vscode`/`views` a PUBLIC asset, any `..` in the segment escaped the dist dir and the daemon served arbitrary files, unauthenticated.

`daemon/api.py` now resolves and contains the candidate (`_resolve_spa_asset` at `daemon/api.py:191`, called at `:8849`):
1. the api/ws/vscode/views skip-list stays FIRST and byte-identical (404 `{"error": "Not found"}`);
2. an UNSAFE path shape is refused - a `..` segment (split on BOTH `/` and `\`), any backslash character, an absolute path (leading `/` or a drive prefix) -> 404 `{"error": "Asset not found"}`;
3. `root = FRONTEND_DIST.resolve()` is resolved ONCE PER REQUEST FROM THE MODULE GLOBAL (never an import-time constant), `candidate = (FRONTEND_DIST / path).resolve()`, and the candidate is served ONLY IF `candidate.is_relative_to(root)` AND `candidate.is_file()`; a resolve error is a refusal;
4. a candidate that resolves to a DIRECTORY is refused (404) - it used to raise a 500 out of FileResponse;
5. an in-dist miss still falls through to the SPA fallback `index.html` (unchanged);
6. a symlink inside the dist pointing outside resolves outside the resolved root and is refused.

**The sweep found four MORE instances of the same class and fixed all four** (the dispatch said: do not fix only the one named):
- `daemon/routers/agents.py:171` (base) `delete_agent` - `DELETE /api/agents/{agent_id}` joined the raw URL segment onto `agents/`. HTTP-reachable; base impact was a crash-shaped 500 (shutil's own self-move guard), now a clean 400.
- `daemon/tools/agent_mother.py:421` (base) `agent_read` - `agent_name` joined onto `agents/`, then `file_path.read_text()` on an allow-listed file. This was a genuine CONFINEMENT gap: the `mother` tool category is held only by the privileged `_mother` agent, whose `tools.allow` carries NEITHER `filesystem` NOR `bash`.
- `daemon/tools/agent_mother.py:491` (base) `agent_modify` - same class.
- `daemon/tools/agent_mother.py:681` (base) `agent_delete` - same class, reached `shutil.move`.

Each fix is the same two-layer house pattern: a shape filter BEFORE the join (one path segment, no separator, no `..`, no control char, neither dot form) plus resolved-vs-resolved containment AFTER the join (`target.relative_to(root)` AND `target != root`, so a symlink inside the root cannot escape it).

**Does the fix need a migration or config change?** NO. No schema, no migration, no configuration key, no new dependency, no npm package, no env var.

**Does it change any response shape a client depends on?** NO for the SPA route - the served-asset responses are unchanged, the skip-list 404 body stays exactly `{"error": "Not found"}`, and the containment 404 uses the route's EXISTING shape `{"error": "Asset not found"}`. The ONE deliberate behaviour change is on the OTHER two fixed surfaces: a malformed agent id / agent name now answers 400 (`{"detail":{"code":"INVALID_REQUEST",…}}` on the router, `{"success": false, "error": "Invalid agent name: ..."}` on the tool) where the base answered a crash-shaped 500. That is the fix, not a regression, but it IS client-visible and is called out here deliberately.

## What is UNTESTED

- The pack does NOT drive a real request through uvicorn. The URL-boundary leg (`test_n2b_percent_encoded_url_boundary_is_refused`) uses the ASGI TestClient OUTSIDE its `with` block so no lifespan runs - no server, no socket, no uvicorn.
- The pack does NOT exercise FileResponse STREAMING of a large asset; every served asset in the fixture is small.
- `is_file()` is not pinned INDEPENDENTLY: the directory guard refuses first, so removing `is_file()` turns the SPA-fallback POSITIVE control red, which the counter-mutation matrix forbids. The containment is proven; that one boolean is covered only transitively.
- The backslash handling is proven as a STRING check on POSIX. It was not exercised on a Windows path semantics run.
- The `escape` symlink leg depends on `os.symlink` being available on the host (verified on this Linux dev host).
- The sweep's coverage claim is AUDITED-BY-READ, not machine-proved for the whole repo: M2 ran a textual sweep plus an AST sweep (39 path-join-to-file-sink functions, ~120 routes read by hand) and every FastAPI route that touches the filesystem. The AST script was written to /tmp and NOT committed, so the coverage claim is not itself re-runnable from the repo.
- NO LIVE VERIFICATION OF ANY KIND was performed by this commission: no live daemon request, no live dist traversal, no live DB. The live daemon was treated as READ-ONLY. The read-only security lane already running against the live daemon (tester 0d43401b-5ea1-4f8d-89a7-febb91a7d2bc) was NOT duplicated and NOT interfered with.
- The 67 pre-existing failures M2 reports across `tests/unit/routers/` and the 2 in `tests/test_agents_api.py` were re-run by M2 against base files restored, so they are NOT caused by this change. I independently reproduced the 2 agent-list failures on the integrated tip (23 passed / 2 failed in `tests/test_prompt_preserved_exceptions.py` + `tests/test_agents_api.py`); they assert `len(agents) == 1` against the REAL 54-agent registry because the fixture patches a `BASE_DIR` the registry does not read. My diff touches `delete_agent`, not `list_agents`.

## Known risks

- **THE LIVE DAEMON IS STILL VULNERABLE.** This commission landed CODE on `origin/latest`; it did NOT promote. The live tree `/home/nea/ensemble-src` still carries the unnormalized join at `daemon/api.py:8566` (`asset_path = FRONTEND_DIST / path`) and contains ZERO occurrences of `_resolve_spa_asset` (verified by read-only grep on the live tree at `96d0771de`, branch `maint/reattach-20261222T064816Z`). Note the line-number difference the dispatch should reconcile: `:8566` is the LIVE tree, `:8801` is origin/latest at commission open - the dispatch's original `:8551`/`:8566` coordinates are the LIVE tree's, not origin/latest's. The exposure stays open until a promote carries `c42a95268`.
- **THE EXPOSURE WAS PRACTICALLY REACHABLE, not theoretical.** The traversal needs a first URL segment that names an EXISTING directory under `frontend/dist/frontend/browser/`; the live dist HAS `icons/` (verified by directory listing). So `GET /icons/../../../../etc/hostname` resolves on the live host. The reachable set is any file the daemon's process user can read.
- The three remote branches carrying unmerged `daemon/api.py` changes (origin/feature/learning-engine, origin/feature/llm-retry-resilience, origin/fix/boot-purge-predicate-failclosed) were NOT merged by this commission - they are other lanes' work. origin/latest was re-fetched immediately before the push and had NOT moved (`097237f4a`), so the merge was unnecessary; the overlap is confined to disjoint regions of `daemon/api.py` (0 matches for serve_ui_assets / FRONTEND_DIST in all three).
- The router fix changes a malformed-input response from 500 to 400. Any client asserting the 500 shape would see a change; the 500 was shutil's self-move refusal, not a contract.
- `daemon/api.py` is a hot file in this repo - six other lanes carry pending `daemon/api.py` deltas. The fix is 56 insertions / 3 deletions in one file, in one route plus one new module-level helper.
- The pack binds to the helper seam name `_resolve_spa_asset`. If a later refactor inlines the containment into `serve_ui_assets`, the mutation legs fail LOUDLY (never skip) and must be re-pointed.
- The pack's default `PYTHON_BIN` is `$WT/.venv/bin/python` (house convention). A fresh worktree with no `.venv` fails LOUDLY with `FATAL: python interpreter not found` - set `PYTHON_BIN` or create the venv. This is the loudness contract working, not a defect.
- The counter-mutation matrix is in-memory (monkeypatch / source overlay). It proves the pack DETECTS the defect; it is not a substitute for a deployed-daemon probe.

## How to verify

On a checkout of the landed tip (`c42a95268b9091604f5fe961a85b2bf657d2f8a2`):

    # 1. the registered pack - expect 18 passed, RESULT: PASS
    cd <WT> && PYTHON_BIN=<venv>/bin/python timeout 300 bash test/packs/spa_catchall_path_containment_unit_test.sh

    # 2. the sweep's own suite - expect 29 passed
    cd <WT> && env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT \
      ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONPATH="$PWD" \
      <venv>/bin/python -m pytest tests/unit/test_path_traversal_sweep.py -q -p no:cacheprovider

    # 3. the mutation proof - revert the containment, expect RED, restore, expect GREEN
    git diff 097237f4a730043c5752d810817e8efcf5d4dbff 3d9cde7eb698224e090174f23a0786cb50e98861 -- daemon/api.py > /tmp/m1_fix.patch
    git apply -R /tmp/m1_fix.patch    # daemon/api.py:8801 is back to `asset_path = FRONTEND_DIST / path`
    PYTHON_BIN=<venv>/bin/python timeout 300 bash test/packs/spa_catchall_path_containment_unit_test.sh   # expect 13 failed, 5 passed, RESULT: FAIL, exit 1
    git apply /tmp/m1_fix.patch       # restore
    PYTHON_BIN=<venv>/bin/python timeout 300 bash test/packs/spa_catchall_path_containment_unit_test.sh   # expect 18 passed, RESULT: PASS, exit 0
    git status --porcelain            # expect EMPTY

**Mutation proof - exact leg names.** RED (13) with the containment reverted: `test_n1_traversal_outside_secret_is_refused`, `test_n1b_traversal_sibling_etc_hostname_form_is_refused`, `test_n1c_in_dist_dotdot_segment_is_refused_by_shape`, `test_n2_decoded_separator_form_is_refused`, `test_n2b_percent_encoded_url_boundary_is_refused`, `test_n3_backslash_form_is_refused`, `test_n4_directory_is_refused`, `test_n5_symlink_escape_is_refused`, `test_n6_absolute_path_form_is_refused`, `test_m1_unresolved_join_turns_n1_n2_n5_red`, `test_m2_dotdot_rejection_removed_turns_n1c_red`, `test_m3_directory_guard_removed_turns_n4_red`, `test_m4_containment_removed_turns_n5_red`. GREEN under that mutation (5 - the positive controls): `test_p1_real_asset_served_exact_bytes`, `test_p2_index_html_served`, `test_p3_spa_fallback_serves_index`, `test_p4_skip_list_unchanged`, `test_n7_dotdot_inside_a_name_is_not_over_rejected`. Restored: **18 passed, RESULT: PASS**. Base sensitivity: on the UNFIXED base the pack is **13 failed / 5 passed** - the negatives are red BY DESIGN at base (the defect is present), the positives are green.

**The pack** is `spa_catchall_path_containment_unit_test` (`test/packs/spa_catchall_path_containment_unit_test.sh` + `tests/unit/test_spa_catchall_path_containment.py`).
**The PACKS.md row** is the new fenced block `<!-- spa-catchall-path-containment-20261222-begin -->` / `<!-- spa-catchall-path-containment-20261222-end -->` at the TOP of `.agents/tester/PACKS.md` (NEWEST-FIRST), lines 1-10, with header `## SPA CATCH-ALL PATH CONTAINMENT - lane feature/spa-containment-pack (base 097237f4a; ...)`, a `>` paragraph beginning "What this block registers.", and the table `Pack / leg | Invocation | Scope | Last run | Status` whose single row is `spa_catchall_path_containment_unit_test`. The pack is HERMETIC: no daemon boot, no live DB, no network, no systemctl, no $HOME-derived live path; per-variable env scrub (never `env -u POSTGRES_*`, which is a silent no-op in bash); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` and `ENSEMBLE_RAM_GUARD=0` pinned; `PYTHONPATH="$PWD"`; `PYTHON_BIN` overridable; a missing target and a zero-pass run both exit 1 with a RESULT: FAIL line (never a silent pass).

## Bash-raises used

NONE. Every command ran inside the default 600 s cap; no raise was requested from sonic-leader and none was needed. The heaviest single command was the pack run (~10 s) and the pytest legs (~5 s).

## Complexity self-assessment

**MEDIUM** - the verdict rendered before dispatch, and it was NOT softened afterwards. Why it is not LOW: the fix lands in a hot core file (`daemon/api.py`) that six other lanes carry pending deltas on, and the commit is pushed straight to `origin/latest` with no release vehicle. Why it is not HIGH: the change is surgical in shape (one route plus one new module-level helper), there is no migration, no schema, no config, no new dependency, no cross-service contract change and no live-system mutation, every module fits one coder turn, and the three file partitions are provably disjoint (zero merge conflicts across all three slots). The one genuinely unbounded element - what the sweep might find - was contained by the verdict-ledger framing and by excluding `daemon/api.py` from the sweep module, and it in fact found four further vulnerable instances, all in the same class and all fixed in the same tip.

**Knowledge-note gap carried honestly:** the plan-open `explore()` timed out twice; under the EXPLORE-RETRY GATE that is ONE logical call, so I fell back to `pok_query` and carried that gap into the plan. The stored experience that reached the briefs came from POK (the standing `9797-03-proxy-is-not-the-perimeter` fact - the daemon's endpoint is the host LAN address and cluster pods reach it UNPROXIED, so containment must live in the daemon, not at an edge) plus the critical-note fences. A healthy explore might have surfaced additional sweep guidance that did not reach the briefs.

---

## THE FRONT DOOR'S ASSESSMENT: DOES THE FIX ALONE CLOSE THE EXPOSURE?

**NO. The fix alone does NOT close the exposure. It closes the CODE defect; the EXPOSURE remains open on the live daemon until a promote, and the data already read stays read.**

**What the fix DOES close:** the defect itself, in `origin/latest`, at `c42a95268b9091604f5fe961a85b2bf657d2f8a2`. The unnormalized join is gone from the source of truth. The sweep found the same class in four more places and those are closed too.

**What the fix does NOT close (each needs a separate, authorised action - this commission did none of them):**
1. **THE LIVE DAEMON IS STILL VULNERABLE.** No promote is authorised here, so the running daemon still serves arbitrary files. The exposure stays open until a promote carries `c42a95268`. The live tree confirms it: `daemon/api.py:8566` still holds `asset_path = FRONTEND_DIST / path`, and `_resolve_spa_asset` appears 0 times. Until that promote happens, the practical mitigation is at the EDGE, not in the daemon.
2. **ROTATE THE SECRET VALUES THAT WERE READABLE DURING THE EXPOSURE WINDOW.** The traversal could read any file the daemon's process user can read - the live `.env` was among them. Rotation candidates (names only; no value was read or printed by this commission): `OPENAI_API_KEY`, `SYSTEM_ENCRYPTION_KEY`, `PLANE_MCP_API_KEY`, and the `db_connections` Fernet credentials (`ensemble_dev`, `ensemble_prod`, `pg18_rancher_local`). **COUPLING - do not rotate `SYSTEM_ENCRYPTION_KEY` alone:** every `db_connections` Fernet credential must be re-encrypted under the new key, or the external-conn registry breaks. **SECOND COUPLING:** the OD daemon keeps a PHYSICAL copy of `OPENAI_API_KEY` at `~/.config/opendesign-daemon/env`; the ensemble `.env` rotation does NOT propagate there - that file must be updated and the unit restarted. (This commission rotated nothing and edited no `.env`.)
3. **ROTATE THE PUBLISHED Q&A PAGE WRITE TOKENS.** The interactive Q&A pages live under the served tree; their write tokens were readable through the same traversal. A token read is a token the attacker may hold - patching the path does not un-issue it.
4. **EDGE / LAN MITIGATION UNTIL THE PROMOTE.** The daemon sits behind a headless Service whose endpoint is the host LAN address, so cluster pods reach it UNPROXIED; a fronting proxy is NOT the daemon's perimeter. Until the fixed build is promoted, the reachable-surface reduction has to come from the cluster/network side - and the same reasoning says the mitigation is a SPEED measure, not a substitute for the promote.
5. **THE EXPOSURE WINDOW ITSELF.** The window runs from the deploy of the live build that carries the defect until the promote that carries `c42a95268`. The exact start needs the front door's deploy ledger for the live build (the repo's live tree is on `maint/reattach-20261222T064816Z` at `96d0771de`); I did not derive it and did not guess it.

**Recommended order:** promote `c42a95268` (closes 1) -> rotate the readable secret set in the coupled groups above (2) -> rotate the Q&A write tokens (3) -> confirm the live `daemon/api.py` no longer contains the unnormalized join -> keep the edge mitigation only as belt-and-braces (4).
