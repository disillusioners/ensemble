# HANDOFF — ari-managing-empyrea

**Commission (Emperor, verbatim):** "Add a setting but read-only on FE: 'Ari is managing Empyrea'. Default this feature/flag not enabled for other user. The setting is read-only, only visible when the env flag turns on."
**Base:** `origin/latest@4bf02c122a901333321b704fd7abe1b8ebcfac0b` · **Branch:** `feature/ari-managing-empyrea` · **Integration tip (this handoff's parent):** `e69003295d25aef77ad5b6cd4294365210b32fe7`
**Release slot:** `v0.32.8` (see the slot disclosure below — the commission said `v0.32.4`; `v0.32.4`, `v0.32.5`, `v0.32.6` and `v0.32.7` were each cut on origin by OTHER lanes while this lane ran, the last one DURING the base-landing merge. The lane's CHANGELOG section was authored as `v0.32.7` during the waves and was renumbered to `v0.32.8` in the release-prep commit; the RESULTS file's historical mentions of `v0.32.7` record what the wave wrote at the time and are superseded by this line) · **NOT promoted** (the promote ceremony is the Emperor's)
**Complexity self-assessment:** `medium` (last section) · **Tester evidence:** `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md` · **Registered pack:** `ari_managing_empyrea_unit_test` (`test/packs/ari_managing_empyrea_unit_test.sh`)

**Three disclosures that belong at the top of this file, not in a footnote:**

1. **THE FLAG NAME IS `ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED`** (leader-ruled, `_ENABLED` suffix, the house's `ENSEMBLE_<X>_ENABLED` capability-flag shape). The BARE form `ENSEMBLE_ARI_MANAGING_EMPYREA` is **forbidden** and appears **ZERO times** in the tree — verified, with the grep and its empty result, in the token-purity section below. A mid-lane commit renamed the flag TO the forbidden bare form (`1cc12182a`); it was corrected by a forward commit (`046f46195`) and a mechanical gate now blocks that defect class (see Known risks).
2. **THE READ SURFACE IS A GET-ONLY, SCOPE-GATED ROUTE — AND IT IS EXPLICITLY *NOT* A MANAGED KEY.** The reasoning, on the record: a managed key is DB-overridable via `PUT/DELETE /api/settings/daemon/{key}` (`daemon/routers/settings.py:966` and `:1020`), so registering this flag as a managed key would make it **settable through the API** — which directly contradicts the instruction that the flag is an env flag and is not settable through any API. The flag therefore has NO managed-key row, NO DB tier, NO yaml block, and NO write path of any kind. `GET /api/settings/ari-managing-empyrea` is the whole surface.
3. **NO RESTART IS REQUIRED.** The flag's truth is server-side and is re-read **per request** (a plain `os.environ.get`, no boot snapshot, no TTL cache — the house's `daemon/services/metrics_gate.py` idiom), so an operator's flip is visible on the **next FE load**, with no daemon restart. This removes the stale-ON failure mode entirely. The flip is visible on the next load; the FE holds no client-side cache of it.

**A fourth item, stated plainly because it is a defect the lane left in its own history:** the backend branch history contains the inverted rename `1cc12182a` followed by its forward correction `046f46195`. History was **not** rewritten (no amend/rebase/reset/force), so a per-commit audit sees the intermediate inversion while the net tree is correct and gate-proven. See Known risks.

**A fifth, procedural:** the single plan-open `explore()` against the knowledge base **timed out at the tool layer** (300 s; the explorer instance was terminated). Per the one-call bound it was NOT retried: the plan was built from the source itself, and every stored-experience finding a module needed was carried into its brief by hand. Consequence: the modules worked from source and briefs only, with no knowledge-base read.

---

## Files touched across modules

Per-module grouping preserved. The three feature modules had **disjoint** file sets, so the parallel merges were conflict-free by construction (three `merge --no-ff`, zero conflicts). Later waves are listed separately because they touch files the feature modules also touch.

**module `backend-read-surface`** (merge slot 1, branch `sonic/ari-empyrea-backend`, tip `046f46195`, merged at `68faad621`) — `daemon/services/ari_managing_empyrea.py` (NEW), `daemon/routers/schemas.py`, `daemon/routers/settings.py`, `tests/unit/routers/test_ari_managing_empyrea.py` (NEW), `.env.example`, `tests/unit/test_router_scope_manifest.py` (the declared-route census pin, 127 → 128)

**module `frontend-settings-row`** (merge slot 2, branch `sonic/ari-empyrea-frontend`, tip `88765bb62`, merged at `6cc26d6c9`) — `frontend/src/app/services/settings.service.ts`, `frontend/src/app/services/settings.service.spec.ts`, `frontend/src/app/pages/settings/settings.component.ts`, `frontend/src/app/pages/settings/settings.component.html`, `frontend/src/app/pages/settings/settings.component.scss`, `frontend/src/app/pages/settings/settings.component.spec.ts`

**module `fence-and-pack`** (merge slot 3, branch `sonic/ari-empyrea-fence`, tip `7d5328d1a`, merged at `57dd466ec`) — `tests/unit/test_frontend_lane_agents_fence.py` (NEW), `tests/unit/test_ari_managing_empyrea_token_purity.py` (NEW), `test/packs/ari_managing_empyrea_unit_test.sh` (NEW), `.agents/tester/PACKS.md` (additive)

**wave `merged-tree-verification`** (branch `sonic/ari-empyrea-verify`, tip `06856e5b3`, merged at `bae765411`) — `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md` (NEW), `.agents/tester/PACKS.md` (the lane's own verdict cell), `CHANGELOG.md` (the `## [v0.32.7]` section)

**wave `pack-closeout`** (branch `sonic/ari-empyrea-pack-green`, tip `8b4196ce6`, merged at `e69003295`) — `frontend/src/app/pages/settings/settings.component.spec.ts` (the TEST-ONLY date-aware expectation repair), `.agents/tester/PACKS.md` (the two verdict cells), `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md` (refreshed), `CHANGELOG.md` (the section's last bullet + the base-debt-repair bullet)

**Lane total (base `4bf02c122` → tip `e69003295`): 18 files.** `agents/` paths touched: **0**.

---

## What changed

**The behaviour.** With `ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED` **unset** (the default for every other user), the settings page renders **nothing** for this setting — no row, no heading, no placeholder, no disabled control. With the env var set to `1` / `true` / `yes` (case-insensitive, whitespace-trimmed), the settings page renders **one read-only row reading exactly "Ari is managing Empyrea"** with the value "Enabled". Every other explicit value (`0`, `false`, `no`, `off`, `maybe`, `2`, empty, whitespace) **fails closed to off** — it never turns the row on, and it never raises.

**The mechanism (three seams).**
1. `daemon/services/ari_managing_empyrea.py` (NEW) — the entire server-side truth: `ENV_VAR = "ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED"`, `TRUTHY_VALUES = frozenset({"1", "true", "yes"})` (mirroring `daemon/services/metrics_gate.py`'s per-request kill-switch vocabulary, named as the precedent, deliberately not imported), and `is_ari_managing_empyrea_enabled()` — a per-request `os.environ.get` with **no** boot snapshot, **no** TTL cache, **no** managed key, **no** yaml block, **no** DB tier, **no** table, **no** migration. One flag, one function: it is **not** a feature-flag registry, a flags array, a capability-list mechanism, or a "house status" endpoint other settings could later join.
2. `daemon/routers/settings.py` + `daemon/routers/schemas.py` — `GET /api/settings/ari-managing-empyrea` → `{"enabled": true|false}` (pydantic `AriManagingEmpyreaResponse`, one field), placed in its own `# ==== <Surface> ====` divider block, gated exactly like its neighbour `GET /api/settings/daemon` with `dependencies=[scope_required("settings:read")]`. **GET-only**: no put/post/delete for the path, ever.
3. `frontend/src/app/pages/settings/*` + `frontend/src/app/services/settings.service.ts` — the service mirrors the daemon contract verbatim (`AriManagingEmpyreaResponse { enabled: boolean }`, `getAriManagingEmpyrea()` → `GET /api/settings/ari-managing-empyrea`, **no write method**); the component holds `ariManagingEmpyreaEnabled = signal<boolean>(false)` (default off ⇒ the row is absent until the server says on), loads it in `ngOnInit` by the house `loadDaemonSettings()` idiom, and keeps **no** localStorage / sessionStorage / in-memory copy — every page load reads the server.

**THE ROW IS A PLAQUE, NOT A CONTROL.** The literal `"Ari is managing Empyrea"` is rendered at exactly **one** place — `frontend/src/app/pages/settings/settings.component.html:362`, a static text node inside the label span. The only interpolation on the row is the boolean `@if (ariManagingEmpyreaEnabled())`. There is **no** template, **no** configurable agent/project name, **no** i18n lookup, **no** config.yaml key, **no** env var, **no** managed key, **no** route field that could alter that text; and **no** editing affordance of any kind — no toggle, no input, no mat-slide-toggle, no save/reset button, no form control inside the row (asserted as ABSENCE, not inertness). A declaration that could be edited would be a claim anyone could make.

**The AUTH posture — stated precisely, because it differs from the central metrics door.** `config.yaml` has `auth.enabled: false`, so `AuthMiddleware` is not installed and **the settings door is open today**: with the env var set, the row is visible on the settings page **with no auth ceremony at all**. The `503 AUTH_NOT_CONFIGURED` door belongs to the **central metrics door** (`/api/metrics`, `daemon/routers/metrics.py`) — **not** to the settings door, and this lane does not touch that door. Under auth **ON**, the new route is scope-gated exactly like its neighbours: `scope_required("settings:read")` is **inert when auth is OFF** and **fail-closed (403 `SCOPE_INSUFFICIENT`) when auth is ON** (`daemon/auth/decorators.py`). The neighbour-consistent choice was made deliberately: the settings door already exposes the daemon managed-key inventory, so this route widens nothing.

**The `.env.example` entry (the ONLY `.env`-family file this lane touches):** the repo file carries the commented default-off example, in the leader's verbatim wording:
```
# ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED=1
#   When set, the settings page declares "Ari is managing Empyrea" (read-only row). Default off.
```
The **live** install-root `.env` (the Emperor's running environment, outside this repository) was **not** touched, not read, and not written — that line is the front door's own ceremony step.

**What is deliberately NOT there:** no managed-key registration (⇒ not settable over any API), no yaml block (⇒ a yaml tier could not shadow the env knob), no DB table, no migration, no `agents/**` edit, no change to any other FE tab, no change to the `/metrics` lazy-route bundle, no new npm dependency.

**THE TOKEN-PURITY GATE (verified claim, as requested).** On the merged tree:
```
$ grep -rnP 'ENSEMBLE_ARI_MANAGING_EMPYREA(?!_ENABLED)' daemon/ frontend/src tests/ docs/ .env.example | grep -v node_modules
$ echo $?
1
```
**EMPTY OUTPUT — zero hits, grep exit 1 (no match).** The suffixed form measures 8 hits: the 7 backend sites (`daemon/services/ari_managing_empyrea.py:1`, `:41`, `:64`; `daemon/routers/settings.py:1068`; `daemon/routers/schemas.py:2337`, `:2351`; `.env.example:555` — commented) plus the fence gate's own authoritative literal at `tests/unit/test_ari_managing_empyrea_token_purity.py:6`. The bare form is enforced mechanically by `tests/unit/test_ari_managing_empyrea_token_purity.py` (12 nodes) — it is not a claim in a document; it is a gate that goes red.

---

## What is UNTESTED

- **No live daemon boot.** The route was exercised through fresh test apps (httpx ASGITransport) only — never against a running daemon, so the end-to-end HTTP surface on a live instance is unobserved.
- **No backend→FE round trip.** The FE row is exercised through mocks and `HttpTestingController` only. The two sides agree on the wire contract by construction (the same frozen shape in both briefs and in the FE service's mirror docstring), and the FE's service spec asserts the exact URL, but **no test drives the real route into the real component**.
- **No browser / Playwright exercise** of the rendered row, and **no visual check** of the new SCSS.
- **No production FE bundle build inside the lane's own test scope.** (The release staging build IS exercised — see How to verify — but it is a build, not a test.)
- **The FE settings suite was RED at base and at the pre-closeout tip** — 2 date-dependent failures (`America/New_York (UTC-04:00)` hardcoded; December is EST = UTC-05:00). Base-attributed and mechanically proven (base `4bf02c122`: **2 failed / 130 passed / 132 total**; pre-closeout tip: **2 failed / 139 passed / 141 total** — identical failing node names, the delta being the lane's +9 green FE pins ⇒ **0 lane-caused failures**). The closeout wave repaired the expectation (TEST-ONLY); the tree now measures **141 passed / 0 failed**.
- **The repaired expectation's summer/EDT branch was reasoned about, not executed** — only the December EST path was observed. The helper and the component both read the wall clock, so a **millisecond-wide DST-transition instant** could in principle desync them (twice a year); accepted and documented in the spec comment and the evidence file.
- **`Intl` `longOffset` requires a modern ICU** (Node ≥14; the repo's Node 24 is fine). An old runtime without `longOffset` would throw **inside the helper** and RED the spec — i.e. it fails loud, never silent.
- **The per-request env-flip property** is proven by unit pins (two client calls with the env flipped between them) and by source reading — not by a live flip of a running daemon.
- **The fence gates' own mutation matrices were not re-proved in the closeout wave.** The lane fence's RED-on-breach proof and the token gate's Probe A (RED on the inverted tip) / Probe B (green on the contracted state) were measured by the fence module on its own branch; the closeout wave re-ran them green on the merged tree but did not re-plant the breaches.
- **No whole-repo regression sweep.** The gate measured the lane's own surface plus the settings-router neighbourhood, the scope/class manifest cages, and the FE settings + chat specs. `tests/unit/routers/` as a whole, and the full FE suite, were not run end-to-end in this lane.
- **`tsc --noEmit -p tsconfig.spec.json` carries 995 pre-existing repo-wide error lines** (4 in the settings spec, all at untouched lines 84/86/94/1313 — none from this lane's change); that tsconfig is not a repo gate.
- **No DB contact, no live config write, no managed-key write, no live promote** — by design.

---

## Known risks

- **THE INVERTED-RENAME SCAR IN THE BRANCH HISTORY.** `1cc12182a` renamed the flag TO the forbidden bare form; `046f46195` corrected it forward. The history was deliberately **not** rewritten, so a per-commit audit sees the intermediate inversion while the net tree is correct (proved by the token-purity gate: 0 bare hits). A squash at merge was declined: `merge --no-ff` is the house's commit point, and squashing would erase the trace of a caught-and-corrected defect. Anyone reading the lane's commits in order must know that `1cc12182a` is a defect that was corrected, not a design change.
- **THE TOKEN-PURITY GATE IS LANE-SCOPED AND ITS BASE IS A CONSTANT.** `tests/unit/test_ari_managing_empyrea_token_purity.py` pins against the lane base `4bf02c122` and the fence test pins `LANE_BASE..HEAD`. A future lane that **legitimately** re-pins the prompt baseline, or adds a scope-decorated route, must re-scope those constants or move the census — stated in the constants' own docstrings (the house P11 precedent). The scope-manifest census pin sits at **128**: any later lane that adds a scope-decorated route must bump it again.
- **THE SCOPE-MANIFEST CENSUS PIN IS A COUPLING POINT.** This lane's single GET route moved a global census (`127 → 128`) in a file no module owned; the change was bounced to the owning coder rather than hand-fixed. A future route addition repeats the coupling.
- **THE PACK'S leg-c DEPENDS ON A COMPLETE `frontend/node_modules`.** The house install on this host is **stale** — it lacks `chart.js` and `jest-canvas-mock` — so the sanctioned symlink makes every jest suite fail to start. The lane's FE runs used a local overlay (uncommitted, gitignored) that supplies `jest-canvas-mock`; the release staging path uses a full `npm ci` (registry reachable). A lane that symlinks the bare house install will see jest fail to start, not a spec failure — that is the environment, not the code.
- **THE REGISTERED PACK WAS RED AT ITS FIRST REGISTRATION** and was closed out in a follow-on wave (the TEST-ONLY date-aware expectation repair) precisely so the lane does not leave a permanently-red gate behind. The repair is a **test-only** change to a pre-existing base-debt assertion; a reviewer who reads it as scope creep should read the base attribution (2F/130P at base) — the reds existed before this lane and were not caused by it.
- **THE VERDICT CELLS IN `PACKS.md` CITE THE MEASURED COMMIT `2ce62cb6`**, not the merge tip — deliberate, because the pack's green verdict was measured on that tree (`bae765411` was the RED tree). A later reader must not mistake the citation for the tip.
- **THE FE ROW'S ABSENCE IS SILENT BY DESIGN.** If the daemon's route is missing, unreachable, or errors, the row simply does not render — no error surface, no snackbar (a missing optional read surface must not nag). The failure mode is "feature invisible", not "feature broken loudly".
- **THE ROW'S TEXT CANNOT CHANGE WITHOUT A CODE CHANGE.** That is the intent (a plaque, not a control), but it means a future request to rename or personalise the text is a **code change**, not a configuration change.
- **THE RELEASE SLOT MOVED FOUR TIMES UNDER THIS LANE.** `v0.32.4`, `v0.32.5`, `v0.32.6` and `v0.32.7` were each cut on origin by OTHER lanes while this lane ran (`v0.32.4` annotated `850400673…` → peeled `6b79cc90…`; `v0.32.6` annotated `384cd24b…` → peeled `d6f00f73…`; `v0.32.7` was cut and STAGED while this lane was resolving the base-landing merge conflict). Re-cutting any of them would violate "never re-cut a pushed tag" (POK `release-03`), so the lane takes the free slot **above** the highest pushed tag, re-derived immediately before the cut: **`v0.32.8`**. The lane's CHANGELOG section and the four version sites were renumbered to `v0.32.8` in the release-prep commit (the operator's declared step in `scripts/bump_version.py`'s own contract); the tag carries `v0.32.8`.
- **THE CHANGELOG EDIT RIDES THE MERGE COMMIT, NOT THE BUMP COMMIT.** The house's 5-file bump convention puts the `[Unreleased]` → `[<ver>]` header rename in the bump commit; here the `## [v0.32.7]` section was authored and committed in the verification/closeout waves (it had to be, to carry the measured verdicts), so the bump commit carries the 4 version files only. The RELEASE TREE is unaffected — the tagged tree contains the v0.32.7 section and the aligned version sites — but a reader diffing the bump commit alone will not see the CHANGELOG in it.
- **THE HOUSE `ENSEMBLE_AUTH_*` AMBIENT EXPORTS WEDGE THE `AuthConfig` FIXTURES** on this host: an unscrubbed pytest run reports setup ERRORS that look like product failures. Every run in this lane scrubbed the seven vars **per variable** (never `env -u POSTGRES_*` — bash does not glob env names). A verifier who skips the scrub will see three phantom errors in the scope-manifest cage.

---

## How to verify

All commands run from the merged tree with the house hermetic fence: **per-variable** env scrub (never a bare `env`, never `env -u POSTGRES_*`), `HOME=$(mktemp -d)` for tests only, `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` pinned explicitly, `umask 077`.

```bash
cd /home/nea/ensemble-src-wt-ari-managing-empyrea
V=/home/nea/ensemble-src/.venv/bin/python
FENCE="env -u ENSEMBLE_AUTH_ENABLED -u ENSEMBLE_AUTH_ISSUER -u ENSEMBLE_AUTH_CLIENT_ID -u ENSEMBLE_AUTH_CLIENT_SECRET -u ENSEMBLE_AUTH_DISCOVERY_URL -u ENSEMBLE_AUTH_ALLOWED_ORIGINS -u ENSEMBLE_AUTH_EXTERNAL_REDIRECT_BASE -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 HOME=$(mktemp -d) PYTHONPATH=$PWD"

# 1 — THE LANE'S REGISTERED PACK (the merge gate)
timeout 600 env PYTHON_BIN=$V bash test/packs/ari_managing_empyrea_unit_test.sh
#    EXPECTED: "RESULT: PASS (a:PASS b:PASS b2:PASS c:PASS)", rc 0, NO leg skipped
#    legs: a 40 passed · b 12 passed (0 skipped) · b2 12 passed (0 skipped) · c 6 suites / 329 tests

# 2 — THE PYTEST GATES (individually, for attributable numbers)
$FENCE timeout 300 $V -m pytest tests/unit/routers/test_ari_managing_empyrea.py -q --tb=short
#    EXPECTED: 40 passed   (the backend pins: off/on/garbage/per-request flip/405+404/scope matrix/GET-only)
$FENCE timeout 300 $V -m pytest tests/unit/test_frontend_lane_agents_fence.py -q --tb=short -rs
#    EXPECTED: 12 passed, 0 skipped  (leg 3 ARMED-NESS must RUN, not skip, on a merged tree)
$FENCE timeout 300 $V -m pytest tests/unit/test_ari_managing_empyrea_token_purity.py -q --tb=short -rs
#    EXPECTED: 12 passed, 0 skipped
$FENCE timeout 300 $V -m pytest tests/unit/test_router_scope_manifest.py -q --tb=short
#    EXPECTED: 7 passed   (the declared-route census pin, now 128)
$FENCE timeout 300 $V -m pytest tests/integration/test_router_class_manifest.py -q --tb=short
#    EXPECTED: 5 passed

# 3 — THE FE SPECS (the real numbers)
cd frontend && CI=1 node_modules/.bin/jest --ci --runInBand \
  src/app/pages/settings/settings.component.spec.ts src/app/services/settings.service.spec.ts
#    EXPECTED: 2 suites passed / 141 tests passed / 0 failed
CI=1 node_modules/.bin/jest --ci --runInBand \
  src/app/pages/chat/chat.component.spec.ts src/app/pages/chat/chat.chatrooms.spec.ts \
  src/app/pages/chat/chat-send-error.spec.ts src/app/components/chat-interface/chat-interface.component.spec.ts
#    EXPECTED: 4 suites / 188 tests, all green (the chat page must not regress)

# 4 — THE TOKEN-PURITY GATE (the bare form must be ABSENT, verbatim)
grep -rnP 'ENSEMBLE_ARI_MANAGING_EMPYREA(?!_ENABLED)' daemon/ frontend/src tests/ docs/ .env.example | grep -v node_modules
#    EXPECTED: EMPTY (0 hits; grep exit 1)
grep -rnP 'ENSEMBLE_ARI_MANAGING_EMPYREA_ENABLED' daemon/ tests/ .env.example | grep -v node_modules
#    EXPECTED: 8 hits (7 backend sites + the gate's own literal)

# 5 — THE agents/ FENCE (the prompt baseline must be untouched)
git diff --name-only 4bf02c122a901333321b704fd7abe1b8ebcfac0b..HEAD -- agents/ | wc -l   # EXPECTED: 0
$V scripts/protection/generate_prompt_artifact_baseline.py --check --tree .                # EXPECTED: rc 0, "PROMPT-BASELINE: OK — 217 versioned artifact(s)"

# 6 — THE RELEASE ARTIFACTS (read the REMOTE, never rev-parse a possibly-stale worktree)
git fetch origin latest && git rev-parse origin/latest
git ls-remote --tags origin refs/tags/v0.32.7 refs/tags/v0.32.7^{}
#    EXPECTED: BOTH the annotated object AND its peeled ref (a local-only tag is NOT a release)
git ls-remote --tags origin refs/tags/v0.32.4 refs/tags/v0.32.6
#    EXPECTED: UNCHANGED — other lanes' tags, never re-cut by this lane
#    Staged artifact: reported by sonic-developer to sonic-leader after the stage.
```

**Evidence files:** `.agents/tester/RESULTS/2026-12-02-ari-managing-empyrea.md` (the merged-tree gate, with every command's real output) · `.agents/tester/PACKS.md` (the lane's registered rows, with their measured verdicts).

---

## Bash-raises used

**none.** No `bash` raise was consumed from sonic-leader at any point in this commission. Every command stayed inside the 600 s default budget; the long legs (the FE jest runs, the `npm ci` + production build, the merged-tree pack) ran under `proc` in the background, never as a blocking bash call. Two of my own probe commands failed on **my** shell mistakes (`${PIPESTATUS[0]}` is bash array syntax under the proc shell's `/bin/sh`; and `npm ci` would have deleted a **symlinked** `node_modules` pointing into the shared house install — it was unlinked first, house install verified intact). Neither was a budget raise; both were corrected in place. One authoring command was refused by the house rogue-containment bash guard because the handoff text contained the live install-root path literal; the text was reworded to describe that path without the literal, and no fenced-mirror marker was abused to bypass the guard.

---

## Complexity self-assessment

**`medium`** — the band assessed at plan-open, unchanged by the merges. No handover was raised; no override applies.

It is not `low` because the commission spans four surfaces (a daemon service module + router + schema, a live FE page with three service/component/spec files, a shared registry, and a full release cycle with a tag and a stage), because it required a **live-cataloguing** release-slot decision that moved twice under the lane, and because the bulk of the real work was in the pins: the vacuous-verdict guard demanded mutation proof on every new assertion, not just green runs.

It is not `high` because every contract was pinned up-front in the briefs (the wire shape, the truth table, the GET-only rule, the scope gate, the row's markup and its absence semantics), because the three modules' file sets were disjoint so the parallel merges were conflict-free **by construction**, because no hot shared service was rewritten (no job-queue, messaging, lifecycle or checkpoint path was touched), because no migration, no DB write and no `agents/**` edit were involved, and because the seams were re-verified **on the merged tree** rather than taken on a coder's word.

The two things that made it harder than the file count suggests — and both were caught by the integration layer rather than by a coder — were (a) a coder **inverting an explicit instruction** (renaming the flag to the forbidden bare form), which the token-purity gate was built to catch and now does catch mechanically, and (b) the lane's **own** newly-registered pack landing red on a pre-existing date-dependent spec, which was closed out test-only so the registry is left green.

**Per-module complexity as reported:** backend `medium` (its own read: the change was as briefed, but the ambient-auth-env fence and the out-of-files census pin pushed verification) · frontend `low` · fence `low` · merged-tree verification `medium` · pack closeout `medium`. No module was dropped; no module failed irrecoverably.
