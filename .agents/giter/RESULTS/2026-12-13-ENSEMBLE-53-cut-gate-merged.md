# ENSEMBLE-53 — the citation map REGENERATED against the LANDING tree

**MEASUREMENT ONLY, on the landed integration tree. Landing commit `c06dedc20365baa7d779a55bc9d097a205225a16`
(`merge(ENSEMBLE-53): the live-views standalone public surface - plan set, phase A, the packet and the cut-gate record`),
parents `1fa9a945` + `acc1e822e`, tree `f4ddbc73515e0559b14042c9379bcd3fc0931368`. Measured 2026-12-13.**

**This file does NOT re-stamp the earlier artifact.** `.agents/giter/RESULTS/2026-12-13-ENSEMBLE-53-cut-gate.md`
records what was measured against `T = 3be491bd` and says so; it is left byte-untouched. This file is the map for
the LANDED tree. The plan set's line addresses describe the CODE tip `aa262c6c5`; read them against that tree, or
use this map for `c06dedc2`.

## Method (exactly what was measured)

- Sources: the five plan files read **at `c06dedc20365baa7d779a55bc9d097a205225a16`** (plan.md, phase-a-standalone-role.md, phase-b-main-fence.md, architecture-recommendation.md, proofs-and-release.md).
- At-risk set = every file path cited across those five files **intersected with** `git diff --name-only 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99 c06dedc20365baa7d779a55bc9d097a205225a16` (re-derived, not carried from any prior list).
- Each cited address into an at-risk path was classified against the landing tree **by anchor text**, the anchor taken from the tree the plan describes (code tip `aa262c6c55165a2a858e2ff133b1e39f5cd30736`; fallbacks `56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99`, then `c06dedc20365baa7d779a55bc9d097a205225a16`).
- **PASS** = the anchor block is byte-identical at the same address · **MOVED** = address changed, anchor findable (old → new given) · **FAIL** = the anchor lands nowhere (named).
- PASS rows are counted, not listed (the earlier artifact lists the full 2026-12-13 set); MOVED and FAIL are listed; **six PASS rows carry a VALUE change rather than an address change and are named** below, because a version bump must not be smoothed into a silent PASS.

## Verdict

**PASS 134 / MOVED 48 / FAIL 0**
— of which **6 PASS rows are address-resolved but value-moved** (named below).
Citation instances extracted: 450; into at-risk paths: 182.

## At-risk set (26 paths)

```
daemon/__init__.py
daemon/__main__.py
daemon/config.py
daemon/routers/live_views.py
daemon/services/ram_guard/budget.py
daemon/services/ram_guard/platform/linux_cgroup.py
daemon/services/standalone_mode.py
daemon/services/upgrade_journal_sweep.py
daemon/standalone_public_app.py
daemon/standalone_public_lifespan.py
daemon/tools/_systemctl_guard.py
daemon/tools/board_link.py
daemon/tools/live_view_qa.py
daemon/tools/live_views.py
daemon/tools/view_write.py
docs/guidelines/guideline-absent-config-neutral.md
docs/runbooks/live-view-passcode-deployment.md
docs/runbooks/live-views.md
pyproject.toml
scripts/systemd/ensemble-views
scripts/systemd/ensemble-views.service
scripts/upgrade/executor_family.sh
scripts/upgrade/lib.sh
tests/test_api.py
tests/unit/test_guideline_absent_config_neutral_pins.py
uv.lock
```

## MOVED (29 distinct address changes)

| # | Cited target | Old address | New address | Citing site(s) | Anchor used |
|---|---|---|---|---|---|
| 1 | `daemon/routers/live_views.py` | 1771-1790 | **1956-1975** | plan.md:38 | `def _secure_context_satisfied(request: Request) -> bool:` |
| 2 | `daemon/routers/live_views.py` | 1034-1063 | **1219-1248** | plan.md:38, phase-a-standalone-role.md:665, phase-a-standalone-role.md:1020, architecture-recommendation.md:232, proofs-and-release.md:272 | `def _client_ip_for_bucket(request: Request) -> str:` |
| 3 | `daemon/routers/live_views.py` | 2171-2174 | **2372-2375** | phase-a-standalone-role.md:238, phase-a-standalone-role.md:348, phase-a-standalone-role.md:356, architecture-recommendation.md:45 | `manager = getattr(request.app.state, "manager", None)` |
| 4 | `daemon/routers/live_views.py` | 2261 | **2462** | phase-a-standalone-role.md:268 | `def build_router() -> APIRouter:` |
| 5 | `daemon/routers/live_views.py` | 1442 | **270** | phase-a-standalone-role.md:342 | `request.app.state, "live_views_service", None` |
| 6 | `daemon/routers/live_views.py` | 1663-1669 | **1848-1854** | phase-a-standalone-role.md:410, architecture-recommendation.md:334 | `"x-forwarded-proto"` |
| 7 | `daemon/services/ram_guard/budget.py` | 288 | **318** | phase-a-standalone-role.md:721 | `class BudgetLedger:` |
| 8 | `daemon/services/ram_guard/platform/linux_cgroup.py` | 727-745 | **839-857** | phase-a-standalone-role.md:735 | `def list_exec_units(` |
| 9 | `daemon/tools/view_write.py` | 368 | **599** | phase-a-standalone-role.md:883 | `if not service.enabled():` |
| 10 | `daemon/tools/live_view_qa.py` | 334 | **370** | phase-a-standalone-role.md:884 | `if not live_views_service.enabled():` |
| 11 | `daemon/routers/live_views.py` | 901 | **1086** | phase-a-standalone-role.md:936 | `if request.cookies.get("view_grant"):` |
| 12 | `daemon/routers/live_views.py` | 3020 | **3221** | phase-a-standalone-role.md:949 | `presented = form.get("code")` |
| 13 | `daemon/routers/live_views.py` | 3287 | **3488** | phase-a-standalone-role.md:983, phase-a-standalone-role.md:1050, phase-b-main-fence.md:43, architecture-recommendation.md:238 | `@router.post("/public/{root_name}/{rel_path:path}")` |
| 14 | `daemon/routers/live_views.py` | 1560 | **1745** | phase-a-standalone-role.md:985, architecture-recommendation.md:240 | `def _same_host_origin_check(request: Request) -> bool:` |
| 15 | `daemon/routers/live_views.py` | 1653-1669 | **1838-1854** | phase-a-standalone-role.md:990 | `def _is_https_request(request: Request) -> bool:` |
| 16 | `daemon/routers/live_views.py` | 3275 | **3476** | phase-b-main-fence.md:14, phase-b-main-fence.md:48, architecture-recommendation.md:79, proofs-and-release.md:202 | `@router.get("/public/{root_name}/{rel_path:path}")` |
| 17 | `scripts/upgrade/lib.sh` | 9464 | **9703** | architecture-recommendation.md:39, architecture-recommendation.md:166 | `_run_bounded "$SCOPE_START_BUDGET_S" -- "$SYSTEMCTL_BIN" start "$ENSEMBLE_RESTART_UNIT" 2>"$_sc_errfile"` |
| 18 | `daemon/routers/live_views.py` | 2303 | **2504** | architecture-recommendation.md:83 | `@router.get(_MERMAID_ASSET_URL_PATH)` |
| 19 | `daemon/tools/live_view_qa.py` | 302 | **313** | architecture-recommendation.md:86 | `async def view_qa_publish(` |
| 20 | `daemon/tools/live_view_qa.py` | 468 | **522** | architecture-recommendation.md:196 | `public_url = live_views_service.build_public_url(REPORTS_ROOT_NAME, rel)` |
| 21 | `daemon/routers/live_views.py` | 2371 | **2572** | architecture-recommendation.md:206 | `if service is None or not service.enabled():` |
| 22 | `daemon/routers/live_views.py` | 1653 | **1838** | architecture-recommendation.md:241 | `def _is_https_request(request: Request) -> bool:` |
| 23 | `daemon/routers/live_views.py` | 1034 | **1219** | architecture-recommendation.md:244, architecture-recommendation.md:249, proofs-and-release.md:282 | `def _client_ip_for_bucket(request: Request) -> str:` |
| 24 | `daemon/routers/live_views.py` | 3224-3250 | **3425-3451** | architecture-recommendation.md:297 | `@router.get("/public/board/index.html")` |
| 25 | `daemon/routers/live_views.py` | 3020-3032 | **3221-3233** | proofs-and-release.md:68 | `presented = form.get("code")` |
| 26 | `daemon/routers/live_views.py` | 1793 | **1978** | proofs-and-release.md:68, proofs-and-release.md:156 | `def _grant_cookie_path(root_name: str, rel_path: str) -> str:` |
| 27 | `daemon/services/ram_guard/budget.py` | 288-313 | **318-343** | proofs-and-release.md:191 | `class BudgetLedger:` |
| 28 | `daemon/routers/live_views.py` | 1653-1673 | **1838-1858** | proofs-and-release.md:263 | `def _is_https_request(request: Request) -> bool:` |
| 29 | `scripts/upgrade/lib.sh` | 7258-7269 | **7497-7508** | proofs-and-release.md:285 | `launcher_swap() {` |

## FAIL (0)

**NONE — every cited address into an at-risk path lands on the landing tree.**

## PASS rows carrying a VALUE change (6), named

| # | Cited target | Address | Citing site | Value the plan pinned | Value on the landing tree |
|---|---|---|---|---|---|
| 1 | `daemon/__init__.py` | 3 | architecture-recommendation.md:126 | `__version__ = "0.32.68"` | `__version__ = "0.32.72"` |
| 2 | `daemon/__init__.py` | 3 | proofs-and-release.md:94 | `__version__ = "0.32.68"` | `__version__ = "0.32.72"` |
| 3 | `pyproject.toml` | 3 | proofs-and-release.md:136 | `version = "0.32.68"` | `version = "0.32.72"` |
| 4 | `daemon/__init__.py` | 3 | proofs-and-release.md:136 | `__version__ = "0.32.68"` | `__version__ = "0.32.72"` |
| 5 | `tests/test_api.py` | 227 | proofs-and-release.md:136 | `assert data["version"] == "0.32.68"` | `assert data["version"] == "0.32.72"` |
| 6 | `uv.lock` | 481-482 | proofs-and-release.md:136 | `version = "0.32.68"` | `version = "0.32.72"` |

These six are address-PASS: the cited line still carries the same field (`__version__` / `version` / the version assertion / the `uv.lock`
name+version pair). Only the quoted version moved, because the landing tree is `v0.32.72` (T bumped `0.32.71 -> 0.32.72`) while the plan
pinned the branch's `0.32.68`. The plan's statement is historical (true at `aa262c6c5`); the address is live. Nothing is re-written.

## Rule for phase B

At phase B, the target is re-fetched and this map is **regenerated against whatever latest is then**. A map is correct only for the
commit it was measured against: the first cut gate measured `T = 3be491bd` (FAIL 0, MOVED 45 instances); `T` then advanced to
`1fa9a945` and the landing tree `c06dedc2` set these addresses. Addresses move; the anchors are the durable part.

