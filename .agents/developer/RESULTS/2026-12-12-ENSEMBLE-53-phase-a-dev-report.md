# ENSEMBLE-53 Phase A — Developer Dev Report

**Plan item:** ENSEMBLE-53 · **Job:** ce89f06a-b321-44ff-8929-7114f0582d48 · **Board:** wi-d4cd7ddc
**Branch:** feature/live-views-standalone-public-surface · **Base:** 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99
**Worktree:** /home/nea/ensemble-src-wt-live-views-standalone-public
**Phase-A commit:** `8d65ef985913331b15a45b341170928c193e1ee5` (parent `df76754df8774d5ffbc9d3fc87459e7110e393e8` — the approved plan set)
**Plan set:** byte-UNCHANGED at df76754df. The seven documents were read as one set and never edited.
**Instances:** de2738cf (runtime) · c53b41a8 (artifacts) · ae588720 (docs + absent-config ledger) · 251e0681 (independent pin/AST review) · 8071e063 (fix lane) · fa14beb5 (tests) · cc6ac669 (commit)

## 1. Status

Phase A (plan steps A1-A17) implemented, independently reviewed, fixed, and tested. 20 files, 6,028 insertions / 38 deletions, ONE local commit. No push, no tag, no merge (the giter owns those).

## 2. Numbers

| measure | value |
|---|---|
| Unit tests | **113 green** — role 32 · mint-base 12 · fence 15 · absent-config pins 54 (per-file counts measured with `--collect-only`; the sum equals the combined passed count) |
| Absent-config pin register | **43 pins** = 3 line + 1 range + 39 token — measured by the register's own parser (`parse_register` / `resolve_pins`), NOT asserted from arithmetic. `--collect-only` on the pins file is **54** test nodes — a different quantity, since the pins are not parametrised. |
| Pin proof across the fix pass | 43/43 byte-present before and after — `LOST: NONE / NEW: NONE` |
| Secret sweep | **CLEAN** — three families (named shapes, 40+ hex, 40+ base64ish, DSN shape); every hit NAME-only, no value ever printed |
| Import freeze | module-scope closure: neither `daemon.api` nor `daemon.manager`; runtime `sys.modules`: both absent |
| Commit modes | wrapper `100755`, unit artifact `100644` |
| Landed bytes | staged sha256 == committed sha256 (`061eb4a2…`); commit message byte-exact against the raw commit object |
| Daemons booted | **NONE.** No port bound by any lane. |

## 3. What was built, per plan step

A1 four flat fields on `LiveViewsConfig` (`standalone_role`, `standalone_bind_host`, `standalone_bind_port`, `trusted_front`), each description stating NEUTRAL + its env var · A2 `daemon/services/standalone_mode.py` (the resolver, the `evaluate_mint_base` tripwire, the trusted-front scheme resolver) · A3 `daemon/routers/live_views_fenced.py` (the prefix-first refusal router, two declared shapes, all-methods 410, public-tagged) · A4 `daemon/standalone_public_app.py` (the slim factory, the reduced health route at the main's path `/views/livez` with `roots` dropped, the `[STARTUP-MANIFEST]` line, the version-parity gate) · A5-A8 `daemon/standalone_public_lifespan.py` (the role-scoped lifespan, the board shim, the manager-free shortname resolver, the enqueue-only queue, `STANDALONE_POOL_SIZE = 5`) · A9 the version-parity gate (503 `stale-version`, alive, loud) · A10 the role dispatch in `daemon/__main__.py` · A11 the guard-table rows · A12 the exec wrapper + unit artifact + both shipping declarations · A13 the tripwire call site + the role-aware boot log · A14 the cause-named tool envelopes (two files) · A15 the new guideline + runbook · A16 three new test files (59 nodes) · A17 the ledger rows 12-15 + seven TOKEN pins + the re-stamp.

## 4. The ten adjudicated items

Each block: WHAT THE PLAN SAYS (file:line, quoted) · WHAT WAS FOUND (the evidence) · THE CHANGE PROPOSED · THE RULING.

### (1) The phase-B mount — APPROVED AS PROPOSED
**PLAN SAYS** `phase-b-main-fence.md:42` (B1): "the live-views include (`:8215`), the interactive include (`:9194`) and **the refusal include** become conditional on the resolved role and on `live_views.enabled`." `phase-b-main-fence.md:43` (B2): "the refusal router **is included FIRST** — before the interactive include (`:8194` …), before the live-views router (`:8215`) and before the SPA catch-all (`:8266`)."
**FOUND** (measured, fastapi 0.133.1 / starlette 0.52.1): `include_router` COPIES plain Starlette Routes (`fastapi/routing.py:1526`) but APPENDS them — a probe put the fence at route indexes **[9,10]**, behind an interactive route already at **[8]**; on the real main it would land behind the live-views include and the SPA catch-all, so first-match-wins resolves to the public handlers and the fence's guarantee is **VOIDED, not degraded**. `install_fence(app)` front-inserts: **[0,1]**. Two further facts the contract needs: Starlette rewrites `methods=None` → `["GET"]` for a *function* endpoint, so the all-methods refusal must be a CLASS (ASGI) endpoint; and the fence routes must be PUBLIC-TAGGED (`tag_routes_by_path`, exact-path form — the prefix form silently widens the public set to 11 route objects / 7 templates) or the main's auth middleware treats them as protected and an anonymous client gets an auth challenge instead of the 410.
**PROPOSED** B1: replace "the refusal include" with "the refusal **INSTALL**", and add that the seam calls `install_fence(app)` — never `app.include_router(...)`. B2: "the refusal router **is INSTALLED FIRST via `install_fence(app)` — never `include_router`, which appends**", plus the two appended sentences (CLASS endpoint; EXACT-path public tag). B7: assert the fence occupies the FIRST route indexes (0 and 1).
**RULING** approved as proposed. The phase-b owner applies it; the reviewer verifies it; a targeted approver re-check (iteration 003) runs on that delta, because the fence IS the security property and phase B is not implemented yet.

### (2) AC13's closure tier — APPROVED
**PLAN SAYS** `phase-a:1057` (AC13), `phase-a:997` (the guard node) and `phase-a:110` all say "transitive static import closure" without naming a tier.
**FOUND** module-scope closure (module-level `ast.Import`/`ast.ImportFrom`, absolute heads): closure sizes 1/2/8/9, neither banned head present. Naive all-AST closure: `daemon.manager` IS present via 11 `if TYPE_CHECKING:` edges and one function-local edge — none execute. Runtime closure: both absent.
**PROPOSED** insert "**transitive MODULE-SCOPE static import closure** (module-level `ast.Import`/`ast.ImportFrom` with absolute heads; `if TYPE_CHECKING:` and function-local edges are EXCLUDED — they never execute)" in all three sites, plus one sentence noting the all-AST divergence.
**RULING** approved. The phase-a owner applies.

### (3) The empty-code strike row — APPROVED AS A RE-WORD, NOT A CODE CHANGE
**PLAN SAYS** `phase-a:845` (§10.4 row 2): "a **MISSING or EMPTY** code consumes **NO STRIKE**", citing `:3020-3032` and "the binding posture: only a real compare attempt consumes a strike". `phase-a:1049` (AC5): "a missing/empty code consumes none". `plan.md:36` (C-c): "a MISSING or EMPTY code consumes NO strike".
**FOUND** `daemon/services/view_passcode_service.py:1287-1307` — `verify()` has no empty-string short-circuit: `""` passes the `isinstance` guard, `codes_match("", plaintext)` is False, `VerifyOutcome.WRONG`, ⇒ one strike. `daemon/routers/live_views.py:3021-3031` — the guard maps only missing/non-string before `verify()`. Measured: `POST code=""` ⇒ one strike and not a 303; no `code` field ⇒ no strike; a non-string `code` ⇒ no strike. The plan's own cited rationale is satisfied by the tree: an empty string IS a real compare attempt.
**PROPOSED** re-word all three sites to "missing or non-string consumes none; EMPTY consumes one", with the citations. The alternative — making the prose true — requires editing the fix-lane-owned `daemon/routers/live_views.py` and changes the MAIN's passcode lane, which §10.4 explicitly does not want.
**RULING** approved as a re-word. The phase-a owner applies it at `phase-a:845`, `phase-a:1049`, `plan.md:36`. The fix lane's router is NOT touched.

### (4) The ExecStart install-root gap — APPROVED
**PLAN SAYS** `plan.md:122` (D-3): "The exec wrapper is an install-root path, not a `current/` path" — the install root is stable.
**FOUND** `Makefile:390-393` runs `scripts/upgrade/executor_family.sh --install $(CURDIR) $(INSTALL_DIR)`, and `executor_family_install()` copies each declared member to `$dst_root/$rel` — i.e. `<INSTALL_DIR>/scripts/systemd/ensemble-views`. Nothing copies the wrapper to `<INSTALL_DIR>/ensemble-views`, so the shipped unit's `ExecStart` pointed at a path that does not exist after an install. D-3's reason is still satisfied by `<INSTALL_DIR>/scripts/…`, which is not re-pointed at promote.
**PROPOSED** one line in the unit artifact: `ExecStart=/home/nea/agents-ensemble/scripts/systemd/ensemble-views`. No installer arm — one install path.
**RULING** approved. THIS IS THE FOLLOW-UP COMMIT. NOTE: phase-a §7.1 quotes the ExecStart line LITERALLY (line 503, and it is the only `ExecStart` mention in the whole plan set), and §7.1's block is byte-identical to the shipped artifact — so the fix must land in BOTH the artifact and the plan, or they diverge again.

### (5) ENSEMBLE_POSTGRES_ENV_OVERRIDE — RULED IN
**PLAN SAYS** the wrapper's allow-list is 14 names.
**FOUND** `daemon/ensemble_config.py:82-90` — `_override_fields()` reads `os.environ.get("ENSEMBLE_POSTGRES_ENV_OVERRIDE", "")` and splits it into the set of FIELD names whose values the environment overrides (`daemon/ensemble_config.py:39-46`). It names fields, not secrets. The credential VALUES already pass the allow-list; omitting the SELECTOR while passing the VALUES is a silent split-brain in exactly the deployment where the operator deliberately set the override.
**PROPOSED** add the name to the allow-list array.
**RULING** IN — the front door explicitly overrode its own recorded "fail-closed default is OUT" and put the reasoning on the record: the knob selects fields, it is neither a secret nor an unexpected knob, and the fail-closed default is right when it keeps secrets and unexpected knobs out of the public process. The phase-a owner aligns the plan's allow-list, 14 names to 15 (16 with the RAM-guard row of item (d)).

### (6) The executor-family release stamp — a MERGE-TIME ACT
**PLAN SAYS** §7.4: "THE LIST IS THE SHIPPED SET — DECLARING == SHIPPING".
**FOUND** the stamp is a commit sha: `PIPELINE_SCRIPTS_REV` (`scripts/upgrade/lib.sh`), read by `stage.sh:1078` and consumed by `executor_family_verify_stamp_coverage` (`executor_family.sh:403-416`, called at `:794` and `stage.sh:1100`), which REFUSES to stage when a declared path is absent at the stamped commit. The file says so itself (`executor_family.sh:159-162`): the family grew ⇒ the stamp must be re-pinned to a commit that contains the grown set; and `stage.sh:1096-1099` names the remedy — re-pin `PIPELINE_SCRIPTS_REV` AND `PIPELINE_SCRIPTS_FLOOR_COMMIT` together.
**RULING** a merge-time act, not the branch tip and not phase A's. The proofs packet is being checked so the step lives in the owner's artifact BEFORE the cut — a mitigation discovered live at the stage gate is the defect class this lane just spent a day on.

### (7) The import footprint — APPROVED AS PROPOSED
**PLAN SAYS** §7.7: the real mechanism for a long-lived service is the unit's own cgroup `MemoryMax`; and the standalone's RSS under the slim lifespan is UNVERIFIED — measure at the first boot.
**FOUND** measured in a clean interpreter (import the four new modules, diff `sys.modules`): **2,480 modules added in total, 590 of them `daemon.*`, 216 `daemon.services.*`, 79 `daemon.tools.*`, 78 `langgraph*`**; `daemon.manager` NOT loaded, `daemon.api` NOT loaded. (An earlier "~700" figure was the `daemon.*` subset, not the total.) The footprint is IMPORT-SIZED and main-sized: `import daemon.services.standalone_mode` executes `daemon/services/__init__.py`, and `daemon/routers/live_views.py` drags the tool registry. Nothing is started — the structural separation holds — but the RSS floor is far closer to the main's 806-830 MiB than to any slim estimate, so `MemoryMax=1600M` was sized against a false premise. Not fixable in phase A: `daemon/services/__init__.py` is tree-wide and the router is fix-lane-owned.
**PROPOSED** no code change in phase A; the tester measures the standalone's RSS at first boot against `MemoryMax=1600M` and the unit is NOT re-sized before that measurement — sizing without measuring is how 1600M got there. The phase-a owner adds a §7.7 note ("import-sized, not lifecycle-sized"). The design question — whether the public process should link the shared router at all — is recorded for the plan owner, not this release.

### (8) LEG 4 — BLOCKED, HELD BY THE FRONT DOOR
The browser-harness leg is BLOCKED: the harness is absent at this commit and its blob identity is unresolved by the front door. Reported as BLOCKED in the commit message and in every report — never as a pass, never as a silent skip.

### (9) The pin re-stamp repeats if the other lane lands first
`EXPECTED_PIN_COUNT` is 43. The prod-fence-libpq-fix lane edits the same two files (`a9b14d262`, `8f242638b`); because the constant is an `==` assertion, 43 must be re-stamped at the shipped tip if that lane lands first.

### (10) The three stale runbooks — TAKEN BY THE FRONT DOOR AS A DOC TASK
`docs/runbooks/live-views.md` (§0's single-edge-rule nginx block pointing at `127.0.0.1:9797`; §9.1's `ensemble-live:9797`) · `docs/runbooks/live-view-passcode-deployment.md` (its one-line contract says the namespace is exactly `PathPrefix /views/public` "in BOTH deployment states" — there is now a THIRD) · `docs/guidelines/guideline-live-views-passcode.md` §2 (State A's `ensemble-live:9797`, timeout 5m). Prose-only, three files, dispatched to a doc-writer. Not phase A's file list.

## 5. The write-fence dependency (ENSEMBLE-54, job cab4adbf)

`daemon/tools/view_write.py` was NOT touched; no fix was duplicated and no defect was absorbed. Phase A does not import or depend on it: the transitive import closure of all four new modules and all 14 runtime modules the standalone constructs returned `hit=False` at module level and on every edge, and `grep -rn "daemon\.tools\|from daemon import tools"` over the new modules returned no hits. But phase A DOES host what the fence protects — the interactive Q&A pages are in the public allow-list — so the standalone serves pages whose overwrite protection against an agent-side write is currently weakened. Phase A neither causes nor worsens it (the writer stays in the main), but after the split the standalone is where a fence miss becomes publicly visible. Neither new document asserts any guarantee resting on it (zero hits for `view_write`, `write-protected`, `cannot overwrite`, `clobber`, `registry`). No phase-A check went red because of it — and the fence is ABSENT at this tip (`git grep find_view_by_path df76754df -- daemon/` has no hits), so it could not have.

## 6. The RAM-guard posture

No daemon was booted by any lane; no port was bound. The RAM guard's boot sweep is host-wide and prefix-only (anomaly d0b04933, 2026-12-12 18:36:11Z — it stopped a sibling commission's live execution four seconds in). It fires when a test boots a daemon with the guard ON while other lanes are executing. Phase A's standalone role cannot run the sweep (it lives in the MAIN's lifespan) and the wrapper refuses to boot unless the role is exactly `public-surface`, but the scoped test runs are in-process, not daemon boots. `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` was carried in every lane's invocation from the first dispatch. Both sweep variables are UNSET ambient on this host, so `=0` is load-bearing, not redundant. The phase-A commit's scoped green check was re-run under BOTH pins with 113 passed, and a journal query over the run window returned zero exec-unit stop/kill events.

## 7. Deviations from the plan — explicit

1. The plan's `methods=None` mechanism is wrong for a function endpoint (Starlette rewrites it to `["GET"]`); the fence ships as a CLASS (ASGI) endpoint and all-methods 410 was measured on 7 methods × 5 paths.
2. `install_fence(app)`, not `include_router` — FastAPI appends; the order is the mechanism.
3. `trusted_front` absent ⇒ pure pass-through — the plan self-contradicts (§6.1 row 4 and §11.5's headline vs §11.5's implementation paragraph); the ABSENT=NEUTRAL majority reading was taken, matching ledger row 15.
4. The tripwire's CALL site is in the lifespan (the fallback is populated there); the FUNCTION stays in the app module as A13 specifies.
5. The manifest is emitted once, by the lifespan (§3.5); the health-state precedence order is the implementer's (the plan lists states, not an order).
6. The `reports` / `maintenance-reports` roots are not injected (their helpers live in `daemon/api.py`, which AC13 forbids importing) — FAIL-CLOSED, and no CSP downgrade: the sandbox CSP rides the ROUTER keyed on the root name.
7. The wrapper gained a fail-closed role guard and unit-owned markers that beat the shared `.env` — both added beyond the plan, both fail-closed.
8. `resolve_standalone_mode(env=None)` means "read the process environment" — the dispatch's premise was factually wrong (the production call site passes no `env` argument); making `None` mean "absent" would have stopped the standalone ever booting as `public-surface`.
9. The empty-code strike is split into two nodes — a ruling, not a workaround.
10. Em-dash, not hyphen, in the A14 envelope strings (the plan's form).
11. The scratch root uses `tempfile.mkdtemp`, not pytest's `tmp_path` — this repo points pytest's tmp dir INSIDE the worktree, and the fixture asserts the fence.
12. `daemon/tools/upgrade_journal.py` was touched (+2) beyond the plan's named files — REQUIRED: it holds `EXECUTOR_FAMILY_PATHS`, the daemon mirror that `tests/test_executor_family_payload.sh:845` requires byte-for-byte equal to the shell list.

## 8. Proof legs

LEG 1 is phase B's (the `daemon/api.py` mount). Phase A supplies the SURFACE for LEGs 2, 3, 5, 6, 7 and the served set for LEG 8; the live-port halves need the operator's unit install and the bind, and are the ceremony's. LEG 4 is BLOCKED. Within the lane: the route inventory equals the public half and every negative family is absent; the health matrix matches §5.3 key-for-key on all six states; no CORS header on any public response; the cookie inventory is exactly `{view_grant}`; the import ban holds on both instruments; the manifest names exactly the started services; the fence answers 410 on every method on both path shapes with its own headers and no page CSP; the allow-list's drift detector is green; the enqueue-only queue enqueues without claiming.

## 9. F-8 — THE ENV-VS-YAML PRECEDENCE MEASUREMENT (role AND bind)

**MEASURED, NOT ASSUMED.** In-process pydantic-settings probe. **No daemon boot, no network, no live DB, no worktree mutation.** Tree under measurement: `/home/nea/ensemble-src-wt-live-views-standalone-public` at `8d65ef985`, its own venv interpreter (`.venv/bin/python`), its own tree. **Versions measured against: pydantic 2.12.5 · pydantic-settings 2.13.1 · fastapi 0.133.1 · starlette 0.52.1.** The yaml tier is the tree's REAL `config.yaml` with a `live_views:` block appended; the env tier is one sentinel env var per field; every scenario ran in a FRESH SUBPROCESS (no module-cache or `os.environ` carry-over between scenarios).

**THE FILE UNDER MEASUREMENT:** `daemon/config.py` sha256 `0e3605f309762b19afefa352cde4526ec5b736e05420b5f8796aa1a763040268` (git blob `dc9597f8b629d643690c604a65979574d33526cb`) — byte-identical before and after the run.

### 9.1 The per-field table — a NON-NONE yaml value AND an env var BOTH present

| field | yaml value | env value | which tier won | evidence |
|---|---|---|---|---|
| `standalone_role` | `yaml-role-main-fenced` | `env-role-public-surface` | **YAML** | `load_config(...)` → `config.live_views.standalone_role == "yaml-role-main-fenced"` |
| `standalone_bind_host` | `yaml-host-203.0.113.9` | `env-host-198.51.100.7` | **YAML** | `config.live_views.standalone_bind_host == "yaml-host-203.0.113.9"` |
| `standalone_bind_port` | `19822` | `19911` | **YAML** | `config.live_views.standalone_bind_port == 19822` |
| `trusted_front` | `false` | `true` | **YAML** | `config.live_views.trusted_front is False` — `False` is NOT `None`, so the None-strip does NOT remove it |

**⇒ THE PLAN'S §6.2 RULE IS CONFIRMED, PER FIELD:** a **NON-NONE** yaml value beats the env var; an **ABSENT or None-valued** yaml key does **not** — the env tier (else the default) fills it.

### 9.2 The mechanism — why the yaml tier wins

`daemon/config.py:10777-10781` copies the yaml `live_views:` block and **strips the None-valued keys**; `:10789` assigns it as `config_dict["live_views"]`; `:10929` runs `config = Config(**config_dict)`; `:8775` declares `live_views: LiveViewsConfig = Field(default_factory=LiveViewsConfig)`; `:6368` sets `model_config = SettingsConfigDict(env_prefix="ENSEMBLE_LIVE_VIEWS_")`. The block therefore lands on the sub-model as **INIT KWARGS**, and pydantic-settings' source order puts **init kwargs ABOVE env** ⇒ a non-None yaml value wins the env var. (The four fields are declared at `:6396`, `:6411`, `:6423`, `:6434`.)

### 9.3 The variant matrix — same probe, same tree

| yaml `live_views:` block | env present | `standalone_role` | `standalone_bind_host` | `standalone_bind_port` | `trusted_front` |
|---|---|---|---|---|---|
| all four NON-NONE | yes | YAML | YAML | YAML | YAML |
| all four `null` | yes | **ENV** | **ENV** | **ENV** | **ENV** |
| block ABSENT | yes | **ENV** | **ENV** | **ENV** | **ENV** |
| PARTIAL (`bind_port` + `trusted_front`) | yes | **ENV** | **ENV** | YAML | YAML |
| bind only (`bind_host` + `bind_port`) | yes | **ENV** | YAML | YAML | **ENV** |
| all four NON-NONE | no | YAML | YAML | YAML | YAML |
| blank `''` — the two string fields | yes | YAML (`""`) | YAML (`""`) | — | — |
| blank `''` — `bind_port`, `trusted_front` | yes | **THE CONFIG LOAD ABORTS** — pydantic `ValidationError` (`int_parsing` / `bool_parsing`) | | | |
| `trusted_front: 'false'` (string form) | yes (env `true`) | — | — | — | YAML → `False` |

**Row 7 IS A DIVERGENCE FROM THE PLAN'S WORDING.** §6.2 says an "ABSENT or None-valued" yaml key falls back to the env tier, and the RESOLVER's pure `_clean` does treat a blank as absent — but at the CONFIG layer a blank is not `None`, so it is NOT stripped: for the two string fields the config layer HOLDS `""` (yaml beats env), and for the two TYPED fields the whole config load **FAILS** (the daemon refuses to boot on `live_views.standalone_bind_port: ''`). A blank yaml value is a hard failure at this layer, not an env fallback.

### 9.4 The cross-check — direct construction

| check | construction | env present | result |
|---|---|---|---|
| C1 | `LiveViewsConfig(**yaml_values)` | yes | **yaml wins** |
| C2 | `LiveViewsConfig()` | yes | **env wins** |
| C3 | `Config(live_views={**yaml_values})` | yes | **yaml wins** (the mechanism of 9.2) |
| C4 | `Config(live_views={**yaml_values})` | no | yaml wins |

### 9.5 THE BIND VERDICT — **THE BIND KEYS ARE YAML-WINNABLE. THIS IS B1's CLASS, FOR THE BIND.**

**Stated plainly: `standalone_bind_host` and `standalone_bind_port` are yaml-winnable.** One line in the SHARED install `config.yaml` —

```yaml
live_views:
  standalone_bind_port: 8088
```

— points the standalone's bind at the MAIN's port, and the unit's `Environment=ENSEMBLE_LIVE_VIEWS_STANDALONE_BIND_PORT=9850` **LOSES**: the env var never gets a vote, because the yaml value arrives as an init kwarg and init kwargs beat env.

**THE CONSEQUENCE, TRACED TO THE CODE:**

1. `daemon/__main__.py` — the two lines `host = config.live_views.standalone_bind_host or config.daemon.host` and `port = config.live_views.standalone_bind_port or config.daemon.port` (`:695-696` at `8d65ef985`; `:700-701` and `:767-768` after the sibling's dispatch change landed — the TEXT is the stable anchor, the line numbers have already drifted once). The bind is read **straight off the MERGED config value**, and its fallback is literally the MAIN's bind.
2. **There is no resolver tier for the bind.** `grep -n "standalone_bind" daemon/services/standalone_mode.py` → **zero hits**. The role has `resolve_standalone_mode`; the bind has NOTHING. The sibling lane's env-only ruling therefore **does not cover the bind** — it closes the role's hazard at the resolver layer and leaves the bind reading the yaml-winnable merged value.
3. The plan itself asked for exactly what is missing: §6.2's conclusion 3 — "the role (and **the bind**) must be per-process and **read after the yaml merge**" — and §6.2's closing line: "**THE TIER IS APPLIED TO THE ROLE AND THE BIND ONLY**". The role's post-merge tier EXISTS (the resolver); **the bind's post-merge tier DOES NOT EXIST in the tree.**
4. Two processes cannot share a port ⇒ the standalone's bind lands on the main's port, or the bind-retry loop (`_serve_with_bind_retry(...)`, defined at `daemon/__main__.py:436` at `8d65ef985`) spins against a port the main already owns.

**THE THIRD FIELD IN THE SAME CLASS — `trusted_front`.** It is yaml-winnable too, and because `False` is not `None`, a shared yaml `trusted_front: false` **silently DEFEATS** an operator's `ENSEMBLE_LIVE_VIEWS_TRUSTED_FRONT=true`. The direction is the opposite of the bind's hazard (the tightening knob is defeated, not the loosening one), but the class is identical: a shared yaml beats the per-process env var.

**NOT FIXED HERE.** A sibling lane owns the resolver and the dispatch; this section is measurement + record. The in-tree PRECEDENT for the remedy shape is the `max_media_bytes` carve-out (`daemon/config.py:10748-10761`): it resolves env > yaml > default **inside `load_config`, before the block is injected**, precisely so that "the init-kwarg-beats-env inversion cannot occur". The same shape, applied to the bind keys, is the in-tree way to make the bind per-process.

### 9.6 THE ROLE — THE CONFIG LAYER AND THE RESOLVER LAYER ARE DIFFERENT LAYERS

**This measurement is of the CONFIG LAYER** (`load_config` → `config.live_views.<field>`). It is **UNAFFECTED** by the sibling lane's in-flight change to the ROLE's tier, because that change is in the RESOLVER (`daemon/services/standalone_mode.py`), one layer downstream.

**THE IN-FLIGHT CHANGE HAD NOT LANDED IN THE WORKING TREE AT MEASUREMENT TIME.** `daemon/services/standalone_mode.py` sha256 `3cb8cf507c18ec83c8213bd22eb93830d4f373c0127f973bb7b0d346a41f6375` — **byte-identical before and after the whole run** (git blob `6cb52db0e0e60dd6188cd1d25d9f886becc78fd7`, i.e. still at `8d65ef985`). The resolver readings below are therefore the PRE-CHANGE behaviour, taken at that blob:

| resolver call (pre-change, blob `6cb52db0`) | env | yaml | result |
|---|---|---|---|
| `_select_role_tier(env, yaml)` | `main-fenced` | `public-surface` | `('public-surface', 'yaml')` — **YAML wins** |
| `resolve_role(env, yaml)` | `main-fenced` | `public-surface` | `public-surface` — **YAML wins** |
| `resolve_standalone_mode(yaml_role=...)` | `main-fenced` | `public-surface` | `role='public-surface' source='yaml'` — **YAML wins** |

After the sibling's env-only ruling lands, that resolver layer resolves a yaml-sourced role to NEUTRAL — which closes the ROLE hazard at the resolver. **It does not change 9.1** (the config layer still hands the yaml value to the resolver) and **it does not touch the BIND at all** (9.5).

**CONFIRMED AFTER THE FACT:** the sibling's env-only resolver change landed in the working tree AFTER this measurement completed (`daemon/services/standalone_mode.py` now returns `(None, yaml_clean, "yaml")` for a yaml-only role — the role resolves to NEUTRAL and the ignored value rides the record for a loud report). `daemon/config.py` — the file this section measured — is **byte-unchanged** by that change (sha256 `0e3605f309762b19afefa352cde4526ec5b736e05420b5f8796aa1a763040268`), so 9.1-9.5 stand verbatim. Re-checked after that landing: `grep -n "standalone_bind" daemon/services/standalone_mode.py` → **still zero hits** (no bind resolver tier was added), and the bind is still read off the merged config value ⇒ **§9.5's finding is NOT covered by the sibling's landed fix.**
