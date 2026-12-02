# RESULTS — ari-managing-empyrea: MERGED-TREE GATE (verification wave)

**Date:** 2026-12-02 · **Commission:** `ari-managing-empyrea` · **Wave:** merged-tree verification (the post-merge gate)
**Merged tip:** **`57dd466ecfabe5a313b89ad7f5df13ffea87a280`** — the integration tip of three `--no-ff` merges (backend → frontend → fence/pack) on `feature/ari-managing-empyrea`.
**Lane base:** `4bf02c122a901333321b704fd7abe1b8ebcfac0b` (= `origin/latest` at commission time).
**Tree:** `/home/nea/ensemble-src-wt-ari-empyrea-verify` @ branch `sonic/ari-empyrea-verify` (clean at the start and at the end — `git status --porcelain` empty except this wave's own three files).
**Tester:** sonic-coder (module `ari-empyrea-verify`) — MEASURE AND DOCUMENT ONLY: no product-code edit, no live daemon, no DB contact, no promote, no managed-key write, no config write.

## What was gated

The lane's own registered acceptance pack, its five declared pytest gates, and the six FE jest specs, **measured on the MERGED tree** (all three modules merged, `agents/` byte-identical to the base) — plus a mechanical base-vs-tip attribution proving that the only reds **in the gated scope** are pre-existing, date-dependent, base-attributed failures in the FE timezone specs, not lane-caused.

## VERDICT: 🟡 MEASURED — the lane's own surface is GREEN; the acceptance pack's RESULT is **FAIL** on a BASE-ATTRIBUTED, DATE-DEPENDENT FE defect (2 failures), identical on the base commit

- Every lane-owned gate is green on the merged tree: backend pins **40/40**, lane fence **12/12 (0 skipped — the armed-ness leg RAN)**, token-purity gate **12/12**, declared-route scope manifest **7/7**, router class manifest **5/5**, chat-side FE specs **188/188**.
- The acceptance pack's **RESULT line is `FAIL`** — its leg-c (the six FE jest specs) carries **2 failed / 327 passed / 329 total**. Both failures are the hardcoded `America/New_York (UTC-04:00)` expectation in `settings.component.spec.ts`; they reproduce IDENTICALLY at the lane base `4bf02c122` (**2 failed / 130 passed / 132 total**) ⇒ **0 lane-caused failures**. Measured proof in §4.
- **The integrator must know:** the registered pack does NOT go green on this tree, and will not, until the date-dependent FE spec is corrected (a product-code fix this wave is fenced out of). The pack's exit code is **1**.

---

## 1 — The acceptance pack (the lane's registered pack)

```
cd /home/nea/ensemble-src-wt-ari-empyrea-verify
timeout 600 env PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash test/packs/ari_managing_empyrea_unit_test.sh
```

**RESULT line, VERBATIM:**

```
RESULT: FAIL (a:PASS b:PASS b2:PASS c:FAIL)
```

Pack exit code: **1**. No leg SKIPPED — all four legs RAN (the pack's skip branches were not taken).

| Leg | Target | Real result |
|---|---|---|
| **leg a** — backend pins | `tests/unit/routers/test_ari_managing_empyrea.py` | census **40 collected** (collect-only 3.27 s); **40 passed** in 4.07 s → `a:PASS` |
| **leg b** — the lane fence | `tests/unit/test_frontend_lane_agents_fence.py` | census **12 collected**; **12 passed** in 0.81 s → `b:PASS` |
| **leg b2** — token-purity gate | `tests/unit/test_ari_managing_empyrea_token_purity.py` | census **12 collected**; **12 passed** in 1.08 s → `b2:PASS` |
| **leg c** — the six FE jest specs | `settings.component` + `settings.service` + `chat.component` + `chat.chatrooms` + `chat-send-error` + `chat-interface.component` | **Test Suites: 1 failed, 5 passed, 6 total** · **Tests: 2 failed, 327 passed, 329 total** · 16.831 s → `c:FAIL` |

Pack fence self-checked: `daemon.__file__` resolved INSIDE the tree (`/home/nea/ensemble-src-wt-ari-empyrea-verify/daemon/__init__.py`), `FAKE_HOME=/tmp/ari-empyrea-pack-home.za37Y9` (mktemp), `ENSEMBLE_AUTH_ENABLED=false`, `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, per-variable env scrub (never `env -u POSTGRES_*`).

**The 2 leg-c failures, verbatim (both in `src/app/pages/settings/settings.component.spec.ts`):**

1. `Timezone preference (user-timezone-setting) › renders the timezone section with the native picker when Intl.supportedValuesOf is available` — at `settings.component.spec.ts:1511`: `Expected value: "America/New_York (UTC-04:00)"` / `Received array: ["Auto / not set", "Asia/Bangkok (UTC+07:00)", "America/New_York (UTC-05:00)", "UTC (UTC+00:00)"]`
2. `Timezone preference (user-timezone-setting) › uses the API list when the GET /api/settings/timezones response is non-empty` — at `settings.component.spec.ts:1746`: `Expected value: "America/New_York (UTC-04:00)"` / `Received array: ["Auto / not set", "Asia/Ho_Chi_Minh (UTC+07:00)", "Asia/Bangkok (UTC+07:00)", "America/New_York (UTC-05:00)", "UTC (UTC+00:00)"]`

→ attributed in §4. **Not lane-caused.**

## 2 — The pytest gates, individually (so every number is attributable)

Every run: `PYTHONPATH=$PWD`, interpreter `/home/nea/ensemble-src/.venv/bin/python`, `timeout 300`, and the **7 ambient `ENSEMBLE_AUTH_*` vars scrubbed PER VARIABLE** (the host's ambient-auth-env trap: `ENSEMBLE_AUTH_ENABLED`, `ENSEMBLE_AUTH_ISSUER`, `ENSEMBLE_AUTH_CLIENT_ID`, `ENSEMBLE_AUTH_CLIENT_SECRET`, `ENSEMBLE_AUTH_DISCOVERY_URL`, `ENSEMBLE_AUTH_ALLOWED_ORIGINS`, `ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE` — all 7 were confirmed AMBIENT on this host before the runs; `env -u <name>` one-by-one, never a glob).

| # | Command | Real result | rc |
|---|---|---|---|
| a | `pytest tests/unit/routers/test_ari_managing_empyrea.py -q --tb=short` | **40 passed** in 3.26 s | 0 |
| b | `pytest tests/unit/test_frontend_lane_agents_fence.py -q --tb=short -rs` | **12 passed** in 0.98 s — **0 skipped** (no skip line emitted under `-rs`) | 0 |
| c | `pytest tests/unit/test_ari_managing_empyrea_token_purity.py -q --tb=short -rs` | **12 passed** in 1.26 s | 0 |
| d | `pytest tests/unit/test_router_scope_manifest.py -q --tb=short` | **7 passed** in 4.21 s | 0 |
| e | `pytest tests/integration/test_router_class_manifest.py -q --tb=short` | **5 passed** in 6.19 s | 0 |

**The armed-ness leg RAN (not skipped).** Re-run of gate (b) with `-v` to name the nodes — all 12 `PASSED`, including the vacuity guard:

```
tests/unit/test_frontend_lane_agents_fence.py::TestLeg3ArmedNess::test_lane_did_touch_frontend_paths_or_skips_visibly PASSED [ 33%]
```

(The full 12: `TestLeg1HouseFenceOnRealTree` ×1, `TestLeg2LanePinNoAgentsPath` ×2, `TestLeg3ArmedNess` ×1, `TestLeg4NegativeControl` ×8 — every one PASSED, none SKIPPED.) On the pre-merge fence branch this leg was the 1 visible skip (11P/1S); on the merged tree it is green — the merge discharged the fence module's standing obligation.

## 3 — The FE specs (the numbers the front door asked for)

Run from `frontend/` with `CI=1 node_modules/.bin/jest --ci --runInBand` (the worktree's `frontend/node_modules` is a symlink to the working FE overlay; `jest` + `jest-canvas-mock` present).

| Run | Specs | Suites | Tests | Time | rc |
|---|---|---|---|---|---|
| settings | `src/app/pages/settings/settings.component.spec.ts` + `src/app/services/settings.service.spec.ts` | **1 failed, 1 passed, 2 total** | **2 failed, 139 passed, 141 total** | 12.868 s | 1 |
| chat | `chat.component.spec.ts` + `chat.chatrooms.spec.ts` + `chat-send-error.spec.ts` + `chat-interface.component.spec.ts` | **4 passed, 4 total** | **188 passed, 188 total** | 13.902 s | 0 |

Both settings failures are the two timezone nodes named in §1 (base-attributed — §4). The chat-side specs are **fully green**.

## 4 — Base attribution for the 2 DST failures (mechanical, then cleaned up)

Scratch worktree at the lane base, detached, with the FE overlay symlinked in:

```
cd /home/nea/ensemble-src && git worktree add --detach /home/nea/ensemble-src-wt-ari-empyrea-basecheck 4bf02c122a901333321b704fd7abe1b8ebcfac0b
ln -s /home/nea/ensemble-src-wt-ari-empyrea-verify/frontend/node_modules /home/nea/ensemble-src-wt-ari-empyrea-basecheck/frontend/node_modules
cd /home/nea/ensemble-src-wt-ari-empyrea-basecheck/frontend && CI=1 node_modules/.bin/jest --ci --runInBand \
  src/app/pages/settings/settings.component.spec.ts src/app/services/settings.service.spec.ts
```

| Tree | Suites | Tests | Failing test names | rc |
|---|---|---|---|---|
| **BASE** `4bf02c122` | 1 failed, 1 passed, 2 total | **2 failed, 130 passed, 132 total** | `Timezone preference (user-timezone-setting) › renders the timezone section with the native picker when Intl.supportedValuesOf is available` · `Timezone preference (user-timezone-setting) › uses the API list when the GET /api/settings/timezones response is non-empty` | 1 |
| **TIP** `57dd466ec` | 1 failed, 1 passed, 2 total | **2 failed, 139 passed, 141 total** | the SAME two names, same two assertion lines (`:1511`, `:1746`) | 1 |

⇒ **the failing SET is identical base↔tip ⇒ 0 lane-caused failures.** The test-count delta is **+9** (132 → 141) = the lane's FE pins (**6** in `settings.component.spec.ts` + **3** in `settings.service.spec.ts`; enumerated from the lane diff — 6 component nodes: no-row-when-off / row-absent-on-read-failure / exact-text-when-on / no-edit-control / re-read-per-load / never-persisted-client-side; 3 service nodes: GET-returns-`{enabled:true}` / GET-returns-`{enabled:false}` / error-propagation). Every lane-added FE node is GREEN.

**The date mechanism, measured (not asserted):**

```
utc_now      = 2026-12-02T11:53:52.964668+00:00
ny_offset    = -0500 -> EST
dec 2026 ny  = -0500
jul 2026 ny  = -0400
```

The specs hardcode `America/New_York (UTC-04:00)` — that is the **EDT (summer)** offset. On 2026-12-02 New York is **EST = UTC-05:00**, so the literal can only pass between roughly March and November. It is a **DATE-DEPENDENT (DST) pre-existing defect** in the FE timezone specs, base-attributed, and NOT caused by this lane. (Both the base and the tip fail it identically.)

**Cleanup performed:** `cd /home/nea/ensemble-src && git worktree remove /home/nea/ensemble-src-wt-ari-empyrea-basecheck && git worktree prune` — the scratch worktree is gone (`git worktree list | grep -c basecheck` → **0**).

## 5 — The token-purity census (command + output VERBATIM)

**Bare form — expect ZERO hits.** Command:

```
grep -rnP 'ENSEMBLE_ARI_MANAGING_EMPYREA(?!_ENABLED)' daemon/ frontend/src tests/ docs/ .env.example | grep -v node_modules
```

Output (EMPTY — zero lines):

```
```

grep exit code **1** (no match) ⇒ **hit count = 0**. The withdrawn bare-token rename (`1cc12182a`) is fully reverted on the merged tree (`046f46195` restores the leader-ruled suffixed token at all 7 sites).

**Suffixed form — expect 8.** Command:

```
grep -rnP 'ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED' daemon/ tests/ .env.example | grep -v node_modules
```

Output (8 hits):

```
daemon/routers/settings.py:1068:    ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``, re-read PER REQUEST by
daemon/routers/schemas.py:2337:    entirely in ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``
daemon/routers/schemas.py:2351:            "``true`` only when ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED`` is "
daemon/services/ari_managing_empyrea.py:1:"""Ari-managing-Empyrea capability gate — ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``.
daemon/services/ari_managing_empyrea.py:41:ENV_VAR = "ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED"
daemon/services/ari_managing_empyrea.py:64:    snapshot: flipping ``ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED``
tests/unit/test_ari_managing_empyrea_token_purity.py:6:    ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED
.env.example:555:# ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED=1
```

**Hit count = 8** — the **7 backend sites** (`daemon/services/ari_managing_empyrea.py:1,:41,:64`; `daemon/routers/settings.py:1068`; `daemon/routers/schemas.py:2337,:2351`; `.env.example:555`) **+ the fence gate's own authoritative literal** at `tests/unit/test_ari_managing_empyrea_token_purity.py:6`. Exactly as the fence module's registration block predicted.

`.env.example:555` is **COMMENTED** (`# ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED=1` + the explanatory line) ⇒ the shipped default is **OFF** with no active assignment.

*Noise note (honest):* both greps also print `grep: …__pycache__/…pyc: binary file matches` on stderr — 4 notices per command, from the `__pycache__` byte-code artifacts my own pytest runs left in the tree. They are gitignored (`.gitignore:2 __pycache__/`), are the compiled forms of the same files, and add **no** text hits; the census counts above are text hits only.

## 6 — Fence / gate results (incl. whether the armed-ness leg RAN)

| Gate | Result |
|---|---|
| House prompt-artifact baseline (`scripts/protection/generate_prompt_artifact_baseline.py --check --tree .`, run READ-ONLY as leg 1 of the fence) | **PASSED** (fence leg 1 green on the real tree) |
| Lane pin — the lane diff must touch **NO** `agents/` path | **PASSED**. Independently measured on the merged tree: `git diff --name-only 4bf02c122..57dd466ec -- agents/` → **0 lines**; the full 16-file lane delta touches no `agents/` path ⇒ the prompt-artifact baseline stays byte-identical |
| Lane pin — leg 2 routes through the pure detector | **PASSED** |
| **Armed-ness (leg 3)** — the lane diff must contain `frontend/` paths, else a VISIBLE skip | **RAN AND PASSED** (`TestLeg3ArmedNess::test_lane_did_touch_frontend_paths_or_skips_visibly` → `PASSED`) — **not skipped**. The lane delta contains 6 `frontend/` paths |
| Negative control (leg 4, 8 nodes) | **PASSED** (8/8) |
| Token-purity gate (12 nodes) | **12 passed / 0 failed / 0 skipped** on the merged tree (the fence branch's 6 visible skips are gone — the backend-keyed obligations are now ENFORCED) |
| Backend pins (40 nodes) | **40 passed / 0 failed** |
| Declared-route scope manifest (`tests/unit/test_router_scope_manifest.py`) | **7 passed** — the lane's declared-route census bump is consistent |
| Router class manifest (`tests/integration/test_router_class_manifest.py`) | **5 passed** |

## 7 — The literal row's home (named explicitly)

The FE renders the literal text **"Ari is managing Empyrea"** at **`frontend/src/app/pages/settings/settings.component.html:362`** — a **static text node** inside `<span class="ari-managing-empyrea-label">`. **One rendering, no parameterisation, no i18n, no config.** (The string also appears once in the template's explanatory comment at `settings.component.html:349` — a comment, not a rendering site.) The whole section is gated on `@if (ariManagingEmpyreaEnabled())`, so when the flag is off **nothing** of it is rendered (no heading, no row, no greyed-out placeholder); when on, the row is text + the literal value `Enabled` and carries **NO input, NO button, NO toggle, NO form control**.

## 8 — Merge provenance — the module branch shas that were merged

| Module branch | Merged tip sha | Merged by |
|---|---|---|
| `sonic/ari-empyrea-backend` (backend read surface) | **`046f46195ad6a82358dfd5587f4a6c5f30001b94`** | `68faad621376e8b91d79b3c6b2d9259475deebd8` — `merge(ari-managing-empyrea): backend read surface (env-gated GET /api/settings/ari-managing-empyrea)` |
| `sonic/ari-empyrea-frontend` (FE settings plaque row) | **`88765bb6210f74a477f93abb2cb3e4a89cc33504`** | `6cc26d6c9d0354e6049458da734aa96be97abacf` — `merge(ari-managing-empyrea): FE settings plaque row (read-only, server truth per load)` |
| `sonic/ari-empyrea-fence` (lane fence + acceptance pack + token-purity gate) | **`7d5328d1a2e2f488863d77131071472bbfbe5c96`** | `57dd466ecfabe5a313b89ad7f5df13ffea87a280` — `merge(ari-managing-empyrea): lane fence + acceptance pack + token-purity gate` (the merged tip itself) |

The backend branch carries the corrective commit `046f46195` ("restore the leader-ruled capability-flag token (suffixed form)") on top of the withdrawn rename `1cc12182a`; the census in §5 is the proof that the correction landed.

**Lane delta (base → merged tip), 16 files, +1898 / −6:** `.agents/tester/PACKS.md`, `.env.example`, `daemon/routers/schemas.py`, `daemon/routers/settings.py`, `daemon/services/ari_managing_empyrea.py`, `frontend/src/app/pages/settings/settings.component.{html,scss,spec.ts,ts}`, `frontend/src/app/services/settings.service.{spec.ts,ts}`, `test/packs/ari_managing_empyrea_unit_test.sh`, `tests/unit/routers/test_ari_managing_empyrea.py`, `tests/unit/test_ari_managing_empyrea_token_purity.py`, `tests/unit/test_frontend_lane_agents_fence.py`, `tests/unit/test_router_scope_manifest.py`. **No `agents/` path** ⇒ the prompt-artifact baseline is untouched.

## 9 — NOT VERIFIED (explicit)

- **No live daemon boot.** The daemon was never started; the new route was exercised only through the router's in-process test client (auth-off decorator inert), never over HTTP against a running instance.
- **No browser / Playwright / manual exercise** of the settings page. The row's DOM presence/absence was asserted through the Angular TestBed only.
- **No production FE bundle build** (`ng build` / prod bundle / AOT template check) was run — the FE was exercised through **ts-jest** only.
- **The FE row was exercised through MOCKS / `HttpTestingController` only** — no real backend→FE round trip, no live `GET /api/settings/ari-managing-empyrea` response was ever consumed by a browser.
- **No DB contact** (no PostgreSQL, no live daemon settings row): the flag has no DB tier by design, but nothing here proves a live-DB path.
- **No live promote, no staged release, no release tag cut.** v0.32.7 is a CHANGELOG section only; the tag is the developer's.
- **No full-repo test suite run** — only the lane-scoped gates plus the two declared-route/manifest gates. A whole-repo regression sweep was out of this wave's scope.
- **No mutation matrix re-proved.** The fence module's own mutation proofs (house generator RED on an `agents/` commit, the token gate RED on the renamed backend) were NOT re-run here; this wave measured the merged tree as it stands.
- **The env truth was not exercised against a LIVE daemon process** — the per-request re-read property (`os.environ.get` per request, no boot cache) is proven by the backend unit pins and by reading the source, not by a live flip-and-reload observation.
- **The 2 FE timezone failures were NOT fixed** (product code is fenced for this wave). The settings spec remains red on this tree until it is corrected.

## 10 — Hygiene

No live daemon, no DB, no promote, no managed-key write, no live config write. `umask 077`; per-variable env scrubs only (never `env -u POSTGRES_*` — bash does not glob env names); never a bare `env` in a shell. The only writes in the tree are this wave's three owned files (`.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md`, the verdict cell of this lane's own `PACKS.md` registration row, and the `CHANGELOG.md` section). The base-attribution scratch worktree was created and **removed** (`git worktree remove` + `git worktree prune`); `git worktree list` no longer contains it. The tracked tree was otherwise untouched — `git status --porcelain` shows only the three owned paths.

## 11 — Resolved rows / note for the integrator (NOT edited here)

`.agents/tester/PACKS.md` still carries **two rows** in this lane's registration block. This wave filled **only** the placeholder verdict cell of the `ari_managing_empyrea_unit_test` row (the one that read "⏳ pending the merged-tree gate"). The sibling `ari_managing_empyrea_token_purity` row still carries the **fence module's historical verdict** (🔴 "BLOCKS THE MERGE … the backend tip reads a bare env var"), which was measured against the **pre-fix** backend state `1cc12182a`. It is now **stale**: the merged tree measures that gate at **12 passed / 0 failed** (§2c, §5). Updating it is a **doc-hygiene edit to another row** and was outside this wave's write fence — flagging it for the integrator.
