# RESULTS — ari-managing-empyrea: MERGED-TREE GATE (verification wave) + PACK-GREEN CLOSEOUT

**Date:** 2026-12-02 · **Commission:** `ari-managing-empyrea` · **Waves:** merged-tree verification (the post-merge gate) → pack-green closeout (the base-debt repair that turns the registered pack GREEN)
**Merged tip measured:** **`bae765411c8ab271f3e03bc8e9a3d008f9349fd4`** — the integration tip (three `--no-ff` merges of backend → frontend → fence/pack, plus the merged-tree gate-evidence commit `06856e5b3`), plus this wave's **TEST-ONLY** repair of the date-dependent FE expectation (one commit on `sonic/ari-empyrea-pack-green`; the pack was re-run green on the COMMITTED tree — the numbers below are that final run's).
**Prior wave's merged tip:** `57dd466ecfabe5a313b89ad7f5df13ffea87a280` (the tree on which the pack first measured RED).
**Lane base:** `4bf02c122a901333321b704fd7abe1b8ebcfac0b` (= `origin/latest` at commission time).
**Tree (this wave):** `/home/nea/ensemble-src-wt-ari-empyrea-packgreen` @ branch `sonic/ari-empyrea-pack-green` (clean at the start; only this wave's four owned files touched at the end).
**Tester:** sonic-coder (module `ari-empyrea-pack-green`) — MEASURE AND DOCUMENT ONLY, plus the ONE test-only repair the pack-green wave was commissioned to make: no product-code edit, no live daemon, no DB contact, no promote, no managed-key write, no config write.

## What was gated

The lane's own registered acceptance pack, its declared pytest gates, and the six FE jest specs, **measured on the MERGED tree** (all three modules merged, `agents/` byte-identical to the base) — plus a mechanical base-vs-tip attribution proving that the only reds **in the gated scope** were pre-existing, date-dependent, base-attributed failures in the FE timezone specs, and the **repair of that date-dependent expectation** (test-only) that turns the registered pack GREEN.

## VERDICT: 🟢 GREEN — the lane's registered pack RESULT is **`PASS`**, every leg green, NO leg skipped

- The acceptance pack's **RESULT line is `PASS`** — `RESULT: PASS (a:PASS b:PASS b2:PASS c:PASS)`, pack exit code **0**. All four legs RAN (no skip branch was taken).
- Every lane-owned gate is green on the merged tree: backend pins **40/40**, lane fence **12/12 (0 skipped — the armed-ness leg RAN)**, token-purity gate **12/12**, FE settings pair **141/141**, chat-side FE specs **188/188**, house fence + token census **24 passed / 0 skipped**.
- The **only** change that turned the pack from RED to GREEN is the **date-dependent expectation repair** in `frontend/src/app/pages/settings/settings.component.spec.ts` — a **TEST-ONLY** change (no product code touched). The repaired expectation is **derived from the runtime's current offset**, so it is correct in ANY month, and it **still bites** (§4's mutation proofs: a wrong rendered offset REDs both nodes).
- The reds that existed before the repair were **BASE-ATTRIBUTED**: the SAME two nodes failed identically at the lane base `4bf02c122` (**2 failed / 130 passed / 132 total**) ⇒ **0 lane-caused failures**. Proof in §4.

---

## 1 — The acceptance pack (the lane's registered pack)

```
cd /home/nea/ensemble-src-wt-ari-empyrea-packgreen
timeout 600 env PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python bash test/packs/ari_managing_empyrea_unit_test.sh
```

**RESULT line, VERBATIM:**

```
RESULT: PASS (a:PASS b:PASS b2:PASS c:PASS)
```

Pack exit code: **0**. No leg SKIPPED — all four legs RAN (the pack's skip branches were not taken).

| Leg | Target | Real result |
|---|---|---|
| **leg a** — backend pins | `tests/unit/routers/test_ari_managing_empyrea.py` | census **40 tests collected** (3.37 s); **40 passed** in 3.94 s → `a:PASS` |
| **leg b** — the lane fence | `tests/unit/test_frontend_lane_agents_fence.py` | census **12 tests collected** (0.38 s); **12 passed** in 0.85 s → `b:PASS` |
| **leg b2** — token-purity gate | `tests/unit/test_ari_managing_empyrea_token_purity.py` | census **12 tests collected** (0.36 s); **12 passed** in 0.56 s → `b2:PASS` |
| **leg c** — the six FE jest specs | `settings.component` + `settings.service` + `chat.component` + `chat.chatrooms` + `chat-send-error` + `chat-interface.component` | **Test Suites: 6 passed, 6 total** · **Tests: 329 passed, 329 total** · 15.581 s → `c:PASS` |

Pack fence self-checked (verbatim):

```
[pack-fence] tree=/home/nea/ensemble-src-wt-ari-empyrea-packgreen
[pack-fence] ENSEMBLE_AUTH_ENABLED=false ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0
[pack-fence] FAKE_HOME=/tmp/ari-empyrea-pack-home.Hq28qo daemon=/home/nea/ensemble-src-wt-ari-empyrea-packgreen/daemon/__init__.py
```

`daemon.__file__` resolved INSIDE the tree, `FAKE_HOME` is an mktemp, `ENSEMBLE_AUTH_ENABLED=false`, `ENSEMBLE_SELF_ENV=dev`, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, per-variable env scrub (never `env -u POSTGRES_*`).

**The 2 leg-c failures of the previous wave are GONE.** leg-c now measures **6 suites / 329 tests, all green** — the date-dependent expectation repair (§4) closed them.

## 2 — The pytest gates, individually (so every number is attributable)

Every run: `PYTHONPATH=$PWD`, interpreter `/home/nea/ensemble-src/.venv/bin/python`, `timeout 300`, and the **7 ambient `ENSEMBLE_AUTH_*` vars scrubbed PER VARIABLE** (the host's ambient-auth-env trap: `ENSEMBLE_AUTH_ENABLED`, `ENSEMBLE_AUTH_ISSUER`, `ENSEMBLE_AUTH_CLIENT_ID`, `ENSEMBLE_AUTH_CLIENT_SECRET`, `ENSEMBLE_AUTH_DISCOVERY_URL`, `ENSEMBLE_AUTH_ALLOWED_ORIGINS`, `ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE` — all 7 were confirmed AMBIENT on this host before the runs; `env -u <name>` one-by-one, never a glob).

| # | Command | Real result | rc |
|---|---|---|---|
| b+b2 | `pytest tests/unit/test_frontend_lane_agents_fence.py tests/unit/test_ari_managing_empyrea_token_purity.py -q --tb=short -rs` | **24 passed** in 1.29 s — **0 skipped** (no skip line emitted under `-rs`) | 0 |
| a (via the pack) | `pytest tests/unit/routers/test_ari_managing_empyrea.py` | **40 passed** in 3.94 s | 0 |
| b (via the pack) | `pytest tests/unit/test_frontend_lane_agents_fence.py` | **12 passed** in 0.85 s — 0 skipped | 0 |
| b2 (via the pack) | `pytest tests/unit/test_ari_managing_empyrea_token_purity.py` | **12 passed** in 0.56 s | 0 |

**The armed-ness leg RAN (not skipped).** The fence's armed-ness node is `TestLeg3ArmedNess::test_lane_did_touch_frontend_paths_or_skips_visibly` (`tests/unit/test_frontend_lane_agents_fence.py:245`) — it is one of the 12 that PASSED (no `SKIPPED` line under `-rs`).

(On the pre-merge fence branch this leg was the 1 visible skip (11P/1S); on the merged tree it is green — the merge discharged the fence module's standing obligation.)

## 3 — The FE specs (the numbers the front door asked for)

Run from `frontend/` with `CI=1 node_modules/.bin/jest --ci --runInBand` (the worktree's `frontend/node_modules` is a symlink to the working FE overlay; `jest` + `jest-canvas-mock` present).

| Run | Specs | Suites | Tests | Time | rc |
|---|---|---|---|---|---|
| settings | `src/app/pages/settings/settings.component.spec.ts` + `src/app/services/settings.service.spec.ts` | **2 passed, 2 total** | **141 passed, 141 total** | 7.841 s | 0 |
| chat | `chat.component.spec.ts` + `chat.chatrooms.spec.ts` + `chat-send-error.spec.ts` + `chat-interface.component.spec.ts` | **4 passed, 4 total** | **188 passed, 188 total** | 11.133 s | 0 |

The FE settings pair is **fully green** — the two timezone nodes that failed on 2026-12-02 (December = EST) now derive their expectation from the runtime and pass. The chat-side specs are **unchanged at 188/188** (no chat regression).

## 4 — The date-dependent expectation repair, the base attribution, and the mutation proof

### 4a — What was broken (and why it was NOT lane-caused)

The two failing nodes were the hardcoded expectations

```
expect(labels).toContain('America/New_York (UTC-04:00)');   // settings.component.spec.ts:1511 and :1746
```

`UTC-04:00` is the **EDT (summer)** offset. On 2026-12-02 New York is **EST = UTC-05:00**, so the literal could only ever pass between roughly March and November — a **DATE-DEPENDENT (DST) pre-existing defect** in the FE timezone specs. The COMPONENT was (and is) correct: it renders the zone's real current offset.

**Base attribution (mechanical, measured by the prior wave on a scratch worktree at the base, since removed):**

| Tree | Suites | Tests | Failing test names | rc |
|---|---|---|---|---|
| **BASE** `4bf02c122` | 1 failed, 1 passed, 2 total | **2 failed, 130 passed, 132 total** | `… › renders the timezone section with the native picker when Intl.supportedValuesOf is available` · `… › uses the API list when the GET /api/settings/timezones response is non-empty` | 1 |
| **TIP (pre-repair)** `57dd466ec` | 1 failed, 1 passed, 2 total | **2 failed, 139 passed, 141 total** | the SAME two names, same two assertion lines (`:1511`, `:1746`) | 1 |
| **TIP (post-repair, THIS wave)** `bae765411` + the repair | 2 passed, 2 total | **0 failed, 141 passed, 141 total** | — | 0 |

⇒ **the failing SET was identical base↔pre-repair-tip ⇒ 0 lane-caused failures.** The test-count delta was **+9** (132 → 141) = the lane's FE pins (**6** in `settings.component.spec.ts` + **3** in `settings.service.spec.ts`), every one GREEN.

**The date mechanism, measured (not asserted), re-measured in this wave:**

```
utc_now      = 2026-12-02T12:58:53.881488+00:00
ny_offset_now = -0500 -> EST
2026-01-15 ny = -0500 (EST)
2026-07-15 ny = -0400 (EDT)
```

### 4b — The repair (TEST-ONLY)

One shared helper was added next to the spec's other helpers and used at **BOTH** former literal sites:

```ts
function currentUtcOffsetLabel(zone: string): string {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: zone,
    timeZoneName: 'longOffset',
  }).formatToParts(new Date());
  const raw = parts.find((p) => p.type === 'timeZoneName')?.value ?? '';
  if (raw === 'GMT' || raw === 'UTC' || raw === 'Z') return 'UTC+00:00';
  const match = raw.match(/^(?:GMT|UTC)([+-])(\d{1,2})(?::?(\d{0,2}))?$/);
  if (!match) throw new Error(`unrecognised UTC offset "${raw}" for zone "${zone}"`);
  const [, sign, hh, mm] = match;
  return `UTC${sign}${hh.padStart(2, '0')}:${(mm ?? '00').padStart(2, '0')}`;
}
```

- **TEST-ONLY:** the only file changed is `frontend/src/app/pages/settings/settings.component.spec.ts`. `settings.component.ts` / `.html` / `.scss` are **untouched** (the component was correct).
- **Not a hardcoded month:** the expectation is computed from the runtime at call time — no frozen clock, no fake timers, no hardcoded `UTC-05:00` (that would only move the bomb to July). It is correct in ANY month.
- **Not trivially true:** the assertion still compares the EXACT label string; it was NOT weakened into "a label exists". It is also deliberately computed on a **second, independent path** (`Intl.DateTimeFormat` + `longOffset`) rather than by importing the component's own `formatTimezoneOffset` helper — sharing the implementation would make the expectation agree with the product by construction and the assertion could never fail.
- **Bites (proved, below):** a wrong rendered offset REDs both nodes.

### 4c — MUTATION PROOF (the repaired expectation still goes RED)

**Mutation A — the product renders a WRONG offset (the strong form).** Temporarily forced `frontend/src/app/pages/settings/settings.component.ts:244` to render `UTC-04:00` for `America/New_York`:

```
cd /home/nea/ensemble-src-wt-ari-empyrea-packgreen/frontend
CI=1 node_modules/.bin/jest --ci --runInBand src/app/pages/settings/settings.component.spec.ts
```

**RED, verbatim:**

```
  ● Timezone preference (user-timezone-setting) › renders the timezone section with the native picker when Intl.supportedValuesOf is available

    expect(received).toContain(expected) // indexOf

    Expected value: "America/New_York (UTC-05:00)"
    Received array: ["Auto / not set", "Asia/Bangkok (UTC+07:00)", "America/New_York (UTC-04:00)", "UTC (UTC+00:00)"]

      > 1547 |     expect(labels).toContain(
      1548 |       `America/New_York (${currentUtcOffsetLabel('America/New_York')})`,
      1549 |     );

  ● Timezone preference (user-timezone-setting) › uses the API list when the GET /api/settings/timezones response is non-empty

    expect(received).toContain(expected) // indexOf

    Expected value: "America/New_York (UTC-05:00)"
    Received array: ["Auto / not set", "Asia/Ho_Chi_Minh (UTC+07:00)", "Asia/Bangkok (UTC+07:00)", "America/New_York (UTC-04:00)", "UTC (UTC+00:00)"]

      > 1784 |     expect(labels).toContain(
      1785 |       `America/New_York (${currentUtcOffsetLabel('America/New_York')})`,
      1786 |     );

Test Suites: 1 failed, 1 total
Tests:       2 failed, 123 passed, 125 total
```

**Mutation B — the expectation is the stale literal (the inverse form).** Temporarily restored the two sites to `'America/New_York (UTC-04:00)'`:

```
  ● … › renders the timezone section with the native picker when Intl.supportedValuesOf is available
    Expected value: "America/New_York (UTC-04:00)"
    Received array: ["Auto / not set", "Asia/Bangkok (UTC+07:00)", "America/New_York (UTC-05:00)", "UTC (UTC+00:00)"]
  ● … › uses the API list when the GET /api/settings/timezones response is non-empty
    Expected value: "America/New_York (UTC-04:00)"
    Received array: ["Auto / not set", "Asia/Ho_Chi_Minh (UTC+07:00)", "Asia/Bangkok (UTC+07:00)", "America/New_York (UTC-05:00)", "UTC (UTC+00:00)"]

Test Suites: 1 failed, 1 total
Tests:       2 failed, 123 passed, 125 total
```

**REVERTED — both mutations.** The product file was restored byte-for-byte (`sha256 frontend/src/app/pages/settings/settings.component.ts` = `91d4093f75536e4f80a77b787d10071314856cc04b58bc016df10925de5e67c7`, identical to `HEAD`), and the spec was restored from its own backup. After the revert `git status --porcelain` shows **only** `M frontend/src/app/pages/settings/settings.component.spec.ts`, and the pair measures **141 passed / 0 failed** again.

⇒ The repaired expectation is **not** a tautology: a wrong offset on either side makes it RED.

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

*Hygiene note:* the previous wave's runs left `__pycache__` byte-code artifacts that made both greps print `binary file matches` notices on stderr (text hits unchanged). This wave removed the `__pycache__` trees it created and re-ran the census — the outputs above are clean, with **no** stderr notices.

## 6 — Fence / gate results (incl. whether the armed-ness leg RAN)

| Gate | Result |
|---|---|
| House prompt-artifact baseline (`scripts/protection/generate_prompt_artifact_baseline.py --check --tree .`, run READ-ONLY as leg 1 of the fence) | **PASSED** (fence leg 1 green on the real tree) |
| Lane pin — the lane diff must touch **NO** `agents/` path | **PASSED**. Independently measured on the merged tree: `git diff --name-only 4bf02c122..HEAD -- agents/` → **0 lines** ⇒ the prompt-artifact baseline stays byte-identical |
| Lane pin — leg 2 routes through the pure detector | **PASSED** |
| **Armed-ness (leg 3)** — the lane diff must contain `frontend/` paths, else a VISIBLE skip | **RAN AND PASSED** (`TestLeg3ArmedNess::test_lane_did_touch_frontend_paths_or_skips_visibly` → `PASSED`) — **not skipped**. The lane delta contains **6** `frontend/` paths |
| Negative control (leg 4, 8 nodes) | **PASSED** (8/8) |
| Token-purity gate (12 nodes) | **12 passed / 0 failed / 0 skipped** on the merged tree (the fence branch's 6 visible skips are gone — the backend-keyed obligations are now ENFORCED) |
| Backend pins (40 nodes) | **40 passed / 0 failed** |
| FE settings pair (2 suites) | **141 passed / 0 failed** (was 2 failed / 139 passed) |
| Chat-side FE specs (4 suites) | **188 passed / 0 failed** |

## 7 — The literal row's home (named explicitly)

The FE renders the literal text **"Ari is managing Empyrea"** at **`frontend/src/app/pages/settings/settings.component.html:362`** — a **static text node** inside `<span class="ari-managing-empyrea-label">`. **One rendering, no parameterisation, no i18n, no config.** (The string also appears once in the template's explanatory comment at `settings.component.html:349` — a comment, not a rendering site.) The whole section is gated on `@if (ariManagingEmpyreaEnabled())`, so when the flag is off **nothing** of it is rendered (no heading, no row, no greyed-out placeholder); when on, the row is text + the literal value `Enabled` and carries **NO input, NO button, NO toggle, NO form control**.

## 8 — Merge provenance — the module branch shas that were merged

| Module branch | Merged tip sha | Merged by |
|---|---|---|
| `sonic/ari-empyrea-backend` (backend read surface) | **`046f46195ad6a82358dfd5587f4a6c5f30001b94`** | `68faad621376e8b91d79b3c6b2d9259475deebd8` — `merge(ari-managing-empyrea): backend read surface (env-gated GET /api/settings/ari-managing-empyrea)` |
| `sonic/ari-empyrea-frontend` (FE settings plaque row) | **`88765bb6210f74a477f93abb2cb3e4a89cc33504`** | `6cc26d6c9d0354e6049458da734aa96be97abacf` — `merge(ari-managing-empyrea): FE settings plaque row (read-only, server truth per load)` |
| `sonic/ari-empyrea-fence` (lane fence + acceptance pack + token-purity gate) | **`7d5328d1a2e2f488863d77131071472bbfbe5c96`** | `57dd466ecfabe5a313b89ad7f5df13ffea87a280` — `merge(ari-managing-empyrea): lane fence + acceptance pack + token-purity gate` |
| (merged-tree gate evidence + v0.32.7 changelog section) | `06856e5b3` | `bae765411c8ab271f3e03bc8e9a3d008f9349fd4` — the tip this wave measured |

The backend branch carries the corrective commit `046f46195` ("restore the leader-ruled capability-flag token (suffixed form)") on top of the withdrawn rename `1cc12182a`; the census in §5 is the proof that the correction landed.

**Lane delta (base → this wave's tip), 18 files, +2111 / −6:** `.agents/tester/PACKS.md`, `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md`, `.env.example`, `CHANGELOG.md`, `daemon/routers/schemas.py`, `daemon/routers/settings.py`, `daemon/services/ari_managing_empyrea.py`, `frontend/src/app/pages/settings/settings.component.{html,scss,spec.ts,ts}`, `frontend/src/app/services/settings.service.{spec.ts,ts}`, `test/packs/ari_managing_empyrea_unit_test.sh`, `tests/unit/routers/test_ari_managing_empyrea.py`, `tests/unit/test_ari_managing_empyrea_token_purity.py`, `tests/unit/test_frontend_lane_agents_fence.py`, `tests/unit/test_router_scope_manifest.py`. **No `agents/` path** ⇒ the prompt-artifact baseline is untouched.

## 9 — NOT VERIFIED (explicit)

- **No live daemon boot.** The daemon was never started; the new route was exercised only through the router's in-process test client (auth-off decorator inert), never over HTTP against a running instance.
- **No browser / Playwright / manual exercise** of the settings page. The row's DOM presence/absence was asserted through the Angular TestBed only.
- **No production FE bundle build** (`ng build` / prod bundle / AOT template check) was run — the FE was exercised through **ts-jest** only.
- **The FE row was exercised through MOCKS / `HttpTestingController` only** — no real backend→FE round trip, no live `GET /api/settings/ari-managing-empyrea` response was ever consumed by a browser.
- **No DB contact** (no PostgreSQL, no live daemon settings row): the flag has no DB tier by design, but nothing here proves a live-DB path.
- **No live promote, no staged release, no release tag cut.** v0.32.7 is a CHANGELOG section only; the tag is the developer's.
- **No full-repo test suite run** — only the lane-scoped gates plus the registered pack. A whole-repo regression sweep was out of this wave's scope.
- **No mutation matrix re-proved for the fence gates.** The fence module's own mutation proofs (house generator RED on an `agents/` commit, the token gate RED on the renamed backend) were NOT re-run here; this wave measured the merged tree as it stands. (The mutation proof in §4c concerns the FE expectation only.)
- **The env truth was not exercised against a LIVE daemon process** — the per-request re-read property (`os.environ.get` per request, no boot cache) is proven by the backend unit pins and by reading the source, not by a live flip-and-reload observation.
- **The repaired expectation was not exercised under a frozen clock or a simulated summer date.** The helper reads the wall clock, so only the runtime's ACTUAL offset was observed (December = EST). The summer (EDT) branch of the helper was reasoned about, not executed — the correctness argument rests on `Intl`'s `longOffset`, not on an executed July run.
- **The DST-transition race was not exercised.** The component and the helper both read the wall clock; the only divergence window is the millisecond in which a DST switch occurs (twice a year). Not observed, not mitigated.

## 10 — Hygiene

No live daemon, no DB, no promote, no managed-key write, no live config write. `umask 077`; per-variable env scrubs only (never `env -u POSTGRES_*` — bash does not glob env names); never a bare `env` in a shell. The only writes in the tree are this wave's four owned files (`frontend/src/app/pages/settings/settings.component.spec.ts`, the two verdict cells of this lane's own `PACKS.md` registration rows, `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md`, and the `CHANGELOG.md` v0.32.7 section). The product file touched by mutation A was restored byte-for-byte (sha256 verified against `HEAD`) — the tracked tree carries no product change. The `__pycache__` trees created by this wave's pytest runs were removed afterwards.

## 11 — The registry rows refreshed in THIS wave

`.agents/tester/PACKS.md` — **exactly two verdict cells** were rewritten (every other cell of both rows is byte-identical; no row added, removed, re-ordered or reformatted):

1. `ari_managing_empyrea_unit_test` — the red verdict (🔴 `RESULT: FAIL (a:PASS b:PASS b2:PASS c:FAIL)`) replaced with the final green verdict (🟢 `RESULT: PASS (a:PASS b:PASS b2:PASS c:PASS)` + the per-leg numbers, the date, the merged tip sha). The **base-attribution sentence was kept** (it documents why the reds existed and that they were 0 lane-caused), plus one clause naming the date-dependent expectation repair that turned the leg green.
2. `ari_managing_empyrea_token_purity` — the fence module's **historical** 🔴 "BLOCKS THE MERGE" verdict (measured against the pre-fix backend tip `1cc12182a`) replaced with the **measured truth**: 12 collected / 12 passed / 0 skipped on the merged tree, with the date and the tip sha, and an explicit note that the historical verdict is stale and superseded (the withdrawn rename was reverted by `046f46195`).
