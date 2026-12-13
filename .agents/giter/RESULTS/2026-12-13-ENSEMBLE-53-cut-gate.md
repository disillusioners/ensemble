# ENSEMBLE-53 — CUT GATE: merged-tree citation measurement

**MEASUREMENT ONLY. Nothing was edited, committed, merged, staged, or pushed; no ref was moved; no tag; no worktree created (merge-tree writes objects only). This report is the artifact the packet points at ("the cut-gate measurement report in the giter's RESULTS"). The map below is correct for the T pinned here and for no other commit — see §9.**

- Measured: 2026-12-13, fresh fetch at **12:14:30Z**, report written 12:30Z.
- Lane: ENSEMBLE-53 live-views standalone public surface.
- Branch: `feature/live-views-standalone-public-surface`.

## 1. Target pinned

| Item | Value |
|---|---|
| Fresh fetch | completed 2026-12-13T12:14:30Z (no assumption that an earlier fetch was current) |
| **T = origin/latest** | **`3be491bd29e2b19c78ab9a6b15c8501282900424`** — commit `docs(ram-guard): amend receipt for the repeat merge and its bases`, 2026-12-13 09:57:45 +0000 |
| **Merge base (T, L)** | **`56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`** |
| **L = branch tip** | **`809a0a653a96e02c056773f79169b5de7c76018e`** (remote feature ref == local) |

## 2. Path overlap (path comparison only — not a merge trial)

- Paths changed on the **branch** since the merge base: **38**.
- Paths changed on **origin/latest** since the merge base: **60**.
- **Intersection: 0.** The leg is clean; no path is touched by both sides.
- Notable on latest's side: the **RAM-guard fleet-reservation lane landed** (`daemon/services/ram_guard/{budget,guard,verdict}.py`, `platform/linux_cgroup.py`, its tests and packs), alongside the live-view fix lane's five files and the version-bump carriers (`daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py`, `uv.lock`).

## 3. Merged tree (read-only)

```
git merge-tree --write-tree 809a0a653 3be491bd
→ 2f5e18d0ac2c54c81ddb5208ccaa65de0696502b      rc=0, no conflict output
```

- **Merged tree: `2f5e18d0ac2c54c81ddb5208ccaa65de0696502b`** — **CLEAN merge, no conflicts.**
- The command writes tree objects into the object database only: **no ref moved, no branch created, no worktree created, nothing resolved.**
- Phase-a's §7.1 unit block, the plan set, and the wrapper are untouched by the merge (both sides identical on those paths).

## 4. The merged-tree citations — re-derived set, re-measured

The set was **re-derived from the plan files' own citations** (604 raw citation occurrences extracted from the five plan files at L), then filtered to targets that are BOTH cited AND changed on origin/latest since the merge base. **The resulting set DIFFERS from the delta pass's five-file list**: origin/latest has since changed `daemon/services/ram_guard/budget.py`, `daemon/services/ram_guard/platform/linux_cgroup.py` (the RAM lane landed), `daemon/__init__.py`, `tests/test_api.py`, `pyproject.toml` and `uv.lock`, and those targets are cited by the plan set. Confirmed unchanged from the delta pass: `daemon/services/live_view_interactive_service.py` and `daemon/services/live_view_qa_render.py` carry **ZERO** plan-set citations.

Measurement method per row: the cited address was read on the merged tree; the **anchor text** (quoted below) was located in the same file on the merged tree. PASS = anchor present in the cited range; MOVED = anchor present elsewhere (new address given); FAIL = anchor nowhere in the file (none occurred).

### 4a. The 45 MOVED rows (citation instances)

`citing site` → `cited target` | old address | **new address** | anchor used to re-locate

| # | Citing site(s) | Cited target | Old | **New** | Anchor text |
|---|---|---|---|---|---|
| 1 | phase-a:238 | daemon/routers/live_views.py | :2171-2174 | **:2372** | `manager = getattr(request.app.state, "manager", None)` |
| 2 | phase-a:348 | daemon/routers/live_views.py | :2171-2174 | **:2372** | same anchor |
| 3 | phase-a:356 | daemon/routers/live_views.py | :2171-2174 | **:2372** | same anchor |
| 4 | arch:45 | daemon/routers/live_views.py | :2171-2174 | **:2372** | same anchor |
| 5 | phase-a:268 | daemon/routers/live_views.py | :2261 (and :2301 for the router prefix) | **:2462** (prefix **:2502**) | `def build_router() -> APIRouter`; `router = APIRouter(prefix="/views", tags=["live_views"])` |
| 6 | phase-a:342 | daemon/routers/live_views.py | :1442 | **:269** (same pattern also at :1626) | `live_views_service = getattr(` |
| 7 | phase-a:410 | daemon/routers/live_views.py | :1663-1669 | **:1848** | `"x-forwarded-proto"` |
| 8 | arch:334 | daemon/routers/live_views.py | :1663-1669 | **:1848** | same anchor |
| 9 | phase-a:883 | daemon/tools/view_write.py | :368 | **:599** | `if not service.enabled():` / `return _error("live-views subsystem is disabled")` |
| 10 | phase-a:884 | daemon/tools/live_view_qa.py | :334 | **:370** | `if not live_views_service.enabled():` |
| 11 | phase-a:936 | daemon/routers/live_views.py | :901 | **:1086** | `if request.cookies.get("view_grant"):` |
| 12 | phase-a:949 | daemon/routers/live_views.py | :3020 | **:3221** | `presented = form.get("code")` |
| 13 | proofs:68 | daemon/routers/live_views.py | :3020-3032 | **:3221** | same anchor |
| 14 | phase-a:983 | daemon/routers/live_views.py | :3287 | **:3488** | `@router.post("/public/{root_name}/{rel_path:path}")` |
| 15 | phase-a:1050 | daemon/routers/live_views.py | :3287 | **:3488** | same anchor |
| 16 | phase-b:43 | daemon/routers/live_views.py | :3287 | **:3488** | same anchor |
| 17 | arch:238 | daemon/routers/live_views.py | :3287 | **:3488** | same anchor |
| 18 | phase-a:985 | daemon/routers/live_views.py | :1560 | **:1745** | `def _same_host_origin_check` |
| 19 | arch:240 | daemon/routers/live_views.py | :1560 | **:1745** | same anchor |
| 20 | phase-a:990 | daemon/routers/live_views.py | :1653-1669 | **:1838** | `def _is_https_request` |
| 21 | arch:241 | daemon/routers/live_views.py | :1653 | **:1838** | same anchor |
| 22 | proofs:263 | daemon/routers/live_views.py | :1653-1673 | **:1838** | same anchor |
| 23 | phase-b:14 | daemon/routers/live_views.py | :3275 | **:3476** | `@router.get("/public/{root_name}/{rel_path:path}")` |
| 24 | phase-b:48 | daemon/routers/live_views.py | :3275 | **:3476** | same anchor |
| 25 | arch:79 | daemon/routers/live_views.py | :3275 | **:3476** | same anchor |
| 26 | proofs:202 | daemon/routers/live_views.py | :3275 | **:3476** | same anchor |
| 27 | arch:83 | daemon/routers/live_views.py | :2303 | **:2504** | `@router.get(_MERMAID_ASSET_URL_PATH)` |
| 28 | arch:86 | daemon/tools/live_view_qa.py | :302 | **:313** | `async def view_qa_publish` |
| 29 | arch:196 | daemon/tools/live_view_qa.py | :468 | **:522** | `public_url = live_views_service.build_public_url` |
| 30 | arch:206 | daemon/routers/live_views.py | :2371 | **:2572** (same pattern also :2754, :3369) | `if service is None or not service.enabled():` |
| 31 | arch:244 | daemon/routers/live_views.py | :1034 | **:1219** | `def _client_ip_for_bucket` |
| 32 | arch:249 | daemon/routers/live_views.py | :1034 | **:1219** | same anchor |
| 33 | arch:232 | daemon/routers/live_views.py | :1034-1063 | **:1219** | same anchor |
| 34 | proofs:272 | daemon/routers/live_views.py | :1034-1063 | **:1219** | same anchor |
| 35 | phase-a:665 | daemon/routers/live_views.py | :1034-1063 | **:1219** | same anchor |
| 36 | phase-a:1020 | daemon/routers/live_views.py | :1034-1063 | **:1219** | same anchor |
| 37 | plan:38 | daemon/routers/live_views.py | :1034-1063 | **:1219** | same anchor |
| 38 | proofs:282 | daemon/routers/live_views.py | :1034 | **:1219** | same anchor |
| 39 | arch:297 | daemon/routers/live_views.py | :3224-3250 | **:3426** | `def get_public_board` (board-index route region) |
| 40 | proofs:68 | daemon/routers/live_views.py | :1793 | **:1978** | `def _grant_cookie_path` |
| 41 | proofs:156 | daemon/routers/live_views.py | :1793 | **:1978** | same anchor |
| 42 | plan:38 | daemon/routers/live_views.py | :1771-1790 | **:1956** (cited use site :2880 → **:3081**) | `def _secure_context_satisfied` |
| 43 | phase-a:721 | daemon/services/ram_guard/budget.py | :288 | **:318** | `class BudgetLedger` |
| 44 | proofs:191 | daemon/services/ram_guard/budget.py | :288-313 | **:318** (class region) | `class BudgetLedger` |
| 45 | phase-a:735 | daemon/services/ram_guard/platform/linux_cgroup.py | :727-745 | **:839** | `def list_exec_units` (secondary: `UNIT_PREFIX = "ensemble-exec-"` still **:112**; `boot_sweep` cited :753-790 now **:865**) |

### 4b. The 8 PASS rows

| # | Citing site(s) | Cited target | Address | Anchor found in range |
|---|---|---|---|---|
| P1 | arch:40 | daemon/routers/live_views.py | :138-141 | `from fastapi import APIRouter, Request` |
| P2 | arch:126 | daemon/__init__.py | :3 | `__version__ = "0.32.71"` |
| P3 | proofs:94 | daemon/__init__.py | :3 | same |
| P4 | proofs:136 | daemon/__init__.py | :3 | same |
| P5 | proofs:136 | pyproject.toml | :3 | `version = "0.32.71"` |
| P6 | proofs:136 | tests/test_api.py | :227 | `assert data["version"] == "0.32.71"` |
| P7 | proofs:136 | uv.lock | :481-482 | `name = "ensemble"` / `version = "0.32.71"` |
| P8 | phase-a:1050 | uv.lock | :2244-2245 | `name = "starlette"` / `version = "0.52.1"` |

**Not a citation:** proofs:136's `uv.lock:99-109` is a **refutation**, not a citation — the line reads "**NOT `uv.lock:99-109`, which is the aiosqlite/altgraph block**", and the merged tree's :99-109 is indeed the altgraph wheel. Not counted.

## 5. The approver's five (off-by-a-few-lines but resolving)

| Citation | Result on the merged tree | Evidence |
|---|---|---|
| `uvicorn/middleware/proxy_headers.py:34` | **RESOLVES** | `if client_host in self.trusted_hosts:` — installed uvicorn 0.41.0 (locked); dependency file, not part of the repo tree |
| `starlette/routing.py:733-747` | **RESOLVES** | the Router scan loop with the PARTIAL-match handling — starlette 0.52.1 (locked at `uv.lock:2244-2245`) |
| `scripts/systemd/ensemble-views:287-288` | **RESOLVES** | the allow-list emission block ("(d) emit the allow-listed names — the `.env` value wins …") |
| `daemon/config.py:10748-10754` | **RESOLVES** | the `compaction.model` precedence comment |
| `daemon/api.py:8274-8282` | **RESOLVES** | the 404 `JSONResponse` block for `api`/`ws`/`vscode`/`views` |

## 6. The plan-set pins (confirmed, not assumed)

**Plan files are NOT merge targets**: `git diff L..2f5e18d0 -- .agents/shared/planning/live-views-standalone-public-surface/` is **empty** — the five plan files are byte-identical on the merged tree.

| Pin | Result | Evidence |
|---|---|---|
| `architecture-recommendation.md:70` (cited by plan.md:34 and :120) | **RESOLVES** | "**The handlers do not exist in the fenced main.**" |
| `architecture-recommendation.md:307` (cited by proofs:128) | **RESOLVES** | all quoted fragments present: `FINDING FOR THE OWNING LANE` · `public-path-scope.txt` · `in this directory` · `currently heads` · `view.ensem.dev` · `192.168.1.151:9797` · `names the` · `main` · `port, not 9850` (checked as surviving substrings — the quote spans markdown formatting) |
| `phase-a-standalone-role.md:696` | **RESOLVES** | the CONSEQUENCE clause with the START-if-DOWN obligation |
| `phase-a-standalone-role.md:1030` | **RESOLVES** | "THE MAIN STILL DOES, AND CLOSING IT ON THE MAIN IS THE PRIVATISATION'S JOB, NOT THIS RELEASE'S." |
| `phase-a-standalone-role.md:1064` | **RESOLVES** | the A17 row (the absent-config ledger + the pin re-stamp) |

## 7. The three findings that changed the analysis

1. **The delta pass's at-risk set was INCOMPLETE for this T.** It named five files; origin/latest has since changed (and the plan set cites) **two RAM-guard files** and **four version carriers**. The RAM lane's landing moved two citations: `daemon/services/ram_guard/budget.py` `class BudgetLedger` **:288 → :318**, and `daemon/services/ram_guard/platform/linux_cgroup.py` `def list_exec_units` **:727 → :839** (`UNIT_PREFIX` unchanged at :112; `boot_sweep` now :865). **The plan's claim at those sites was re-verified TRUE on the merged tree**: `budget.py` carries no persistence code (no file/JSON/sqlite/fsync paths), and no `BudgetLedger.reset()` caller exists anywhere in `daemon/` — the ledger is still in-memory-only, exactly as phase-a:721 and proofs:191 assert.
2. **`view_write.py`'s anchor drifted again.** The delta pass re-based it to `:511` at its own T (`8990fffde`); the view-write lane then landed (+224/−81) and the anchor `if not service.enabled():` now sits at **:599**. Re-measuring rather than transferring the delta pass's anchors was the correct method; `routers/live_views.py` (3765 lines) and `tools/live_view_qa.py` (755 lines) were byte-identical between the delta pass's T and this one, so their anchors transferred unchanged.
3. **VERDICT: FAIL 0 / MOVED 45 / PASS 8** (53 citation instances). **No citation lands nowhere.** The 45 MOVED are the W2 re-base class: address stale, target findable at the reported new line, anchor text preserving intent. Also noted: the delta pass's "PASS (note)" for `phase-a:268 → routers:2261` is better classified **MOVED** — the citation's own claim is `def build_router` at :2261, and that definition is now at **:2462** (the cited line carries a mermaid-asset branch instead).

## 8. Method, honestly stated

- Citations were extracted mechanically (regex over `path:line` / `path:start-end`) from the five plan files **as committed at L**, then filtered to targets changed on origin/latest since the merge base.
- Each row's anchor was taken from the citation's own claim (the delta pass supplied anchors for most rows; every one was re-checked against the merged tree rather than trusted). Where an anchor pattern occurs more than once in a file (noted inline: routers :1442, :2371), the first/intended occurrence from the delta pass's anchor list was taken and the alternates listed.
- Every row above was measured in this session on tree `2f5e18d0…`. **No row needed to be marked "not restated".**
- Two counting notes: my earlier ad-hoc count of `on/off` in the plan set differed from the giter's committed-blob gate result (3 occurrences in 2 sites, all refutations); the citation counts above are from the scripted extraction, not recollection.

## 9. Regeneration rule (binding)

**This map is correct for T = `3be491bd29e2b19c78ab9a6b15c8501282900424` and for no other commit.** origin/latest moves; at the merge the target is re-fetched fresh and this map is **regenerated** against the then-current T (the merged tree is rebuilt with `git merge-tree --write-tree L T`, and every citation is re-located by anchor text on that tree). A citation map is only ever as current as the T it was measured against.
