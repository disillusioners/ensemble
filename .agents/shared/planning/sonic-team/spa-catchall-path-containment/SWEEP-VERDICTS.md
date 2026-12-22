# SWEEP-VERDICTS — path-traversal sweep (the SPA catch-all defect class)

**Commission:** `path-traversal-sweep` (merge slot 2, branch `feature/spa-containment-sweep`,
base `097237f4a730043c5752d810817e8efcf5d4dbff`).
**Defect class hunted:** any `<root> / <attacker-controlled>` join feeding `exists()` /
`open()` / `FileResponse` / `read_bytes()` **without** a containment check.

**Ownership fence:** `daemon/api.py` is OWNED BY MODULE 1. It is **read, never edited** by
this module. Every instance inside it is reported below with `path:line` + evidence.

---

## 1. SWEEP METHOD (the coverage claim, made auditable)

Base: `097237f4a730043c5752d810817e8efcf5d4dbff` (worktree `/home/nea/ensemble-src-wt-spa-sweep`).

Textual sweeps (all `git grep`, run in the module worktree):

```
git grep -n "FileResponse" -- '*.py'
git grep -n "\.exists()" -- 'daemon/*.py' 'daemon/**/*.py'
git grep -nE "read_bytes\(\)|read_text\(|open\(" -- 'daemon/*.py' 'daemon/**/*.py'
git grep -nE "Path\([a-z_]*\w*\)\s*/\s*[a-z_]" -- 'daemon/routers/*.py' 'daemon/api.py' 'daemon/middleware/*.py' 'daemon/services/*.py'
git grep -nE "os\.path\.join\(" -- 'daemon/*.py' 'daemon/**/*.py'
git grep -nE "@(router|app)\.(get|post|put|delete|patch|websocket)\(" -- 'daemon/routers/*.py' 'daemon/api.py'
git grep -nE "(path|file|filename|file_path|folder|rel_path|artifact_path)\s*:\s*(str|Optional\[str\])" -- 'daemon/routers/*.py' 'daemon/api.py'
git grep -nE "FastAPI\(|APIRouter\(" -- '*.py'
git grep -lnE "http\.server|BaseHTTPRequestHandler|uvicorn\.run|Flask\(|aiohttp\.web" -- 'scripts/' 'legacy/' 'tools/' 'spike/' '*.py'
```

Structural sweep (AST — the method that actually produced the coverage claim; the script
was written to `/tmp`, NOT committed):

* every function in `daemon/**` whose parameters are joined onto a path (`/` BinOp or
  `os.path.join`) **and** whose body reaches a file sink (`exists` / `open` / `read_bytes` /
  `read_text` / `is_file` / `is_dir` / `stat` / `lstat` / `readlink`) — 39 hits, every one
  triaged below;
* every FastAPI route in `daemon/routers/` + `daemon/api.py` carrying a path-shaped
  parameter — ~120 routes, each read by hand;
* every route body that touches the filesystem at all (`Path(` / `read_*` / `open(` /
  `exists(` / `resolve(` greps over `daemon/routers/*.py`).

Coverage claimed: **`daemon/` in full** (every HTTP route, every service-level file sink
reached from one, every tool seam), plus `scripts/`, `legacy/`, `tools/`, `spike/`,
`test/`, `tests/` for *serving* surfaces only. Non-daemon code that does not serve files
over HTTP is **OUT OF SCOPE** and is named as such in §4.

---

## 2. VERDICT LEDGER — one line per instance examined

### 2.1 `daemon/api.py` — Module 1 owns the file (REPORTED, NOT EDITED)

| instance | verdict |
|---|---|
| `daemon/api.py:8801-8803` | **VULNERABLE (the named defect)** — `asset_path = FRONTEND_DIST / path` (path = the raw `{path:path}` catch-all segment) → `asset_path.exists()` → `FileResponse(str(asset_path))`. No `normpath`, no `resolve()`, no containment check. Evidence: the catch-all handler `serve_ui_assets` at `daemon/api.py:8786-8810`; the asset carve-out is only a **prefix deny-list** (`daemon/middleware/auth.py:77` `SPA_CARVE_OUT_PREFIXES = ("api","ws","vscode","views")` + `:458-471` `_is_spa_asset` = NOT startswith ⇒ every other prefix is PUBLIC), so any first segment that EXISTS under `FRONTEND_DIST` (`qa-app`, `icons`, …) reaches the join. **NOT FIXED HERE — Module 1 owns this file (fence).** |
| `daemon/api.py:8519-8521` | SOUND: fixed literal `FRONTEND_DIST / "index.html"` — no attacker input reaches the join. |
| `daemon/api.py:8805-8807` | SOUND: fixed literal `FRONTEND_DIST / "index.html"` — the SPA fallback. |
| `daemon/api.py` (all other file sinks) | SOUND: an exhaustive grep of `daemon/api.py` for `Path(` / `read_bytes` / `read_text` / `open(` / `exists()` / `resolve(` returns ONLY the three `FRONTEND_DIST` sites above (`:188` the `FRONTEND_DIST` constant, `:8519/:8520`, `:8801/:8802`, `:8805/:8806`); `:485` / `:1025` / `:2323` / `:6494` / `:6578` are config + `/proc` paths with no request input. **No other instance exists inside `daemon/api.py`.** |

### 2.2 VULNERABLE → FIXED by this module

| instance | verdict |
|---|---|
| `daemon/routers/agents.py:171` (base) — `agent_dir = agents_dir / agent_id`, fed by `agent_id.exists()` at `:175` and `shutil.move` at `:210` | **VULNERABLE → FIXED.** HTTP-reachable: `DELETE /api/agents/{agent_id}`; `agent_id` is the raw URL segment and was joined onto `agents/` with **no shape filter and no containment check**. Reachability proven: Starlette's `{agent_id}` converter is `[^/]+`, so `..` (and `%2e%2e`, which uvicorn percent-decodes before routing) match the route. **Honest impact:** at base the escaped path reaches `shutil.move`, where `shutil`'s own self-move guard refuses the move → the request ends as a **500**, not a completed relocation (mutation run recorded this verbatim: *"Cannot move a directory … into itself …/agents/_trash/.._…"*). The containment invariant was nevertheless broken (an out-of-root path reached `exists()`/`move`), and the fix restores it with a clean **400**. |
| `daemon/tools/agent_mother.py:421` (base, `agent_read`) — `agent_dir = BASE_DIR / "agents" / agent_name`, fed by `agent_dir.exists()` `:424` and `file_path.read_text()` `:437` | **VULNERABLE → FIXED.** Same class, same missing guard. `agent_name` arrives from the tool caller; `file` is allow-listed but `agent_name` was not, so `agent_name=".."` reads `<install-root>/<allow-listed file>`. The `mother` tool category is held **only** by the privileged `_mother` agent (`agents/_mother/meta.json` → `tools.allow` = `["instance","self","help","mother","knowledge","mcp","context","shared_meta_kv","pok","nest-report"]` — **no `filesystem`, no `bash`**), so for that lane the traversal was a genuine confinement gap (unlike the `filesystem`/`image_tools` seams below, which are documented as no-confine). |
| `daemon/tools/agent_mother.py:491` (base, `agent_modify`) — `agent_dir = BASE_DIR / "agents" / agent_name` → `agent_dir.exists()` `:493` → `file_path.read_text()` `:517` | **VULNERABLE → FIXED** (same guard). |
| `daemon/tools/agent_mother.py:681` (base, `agent_delete`) — `agent_dir = agents_dir / agent_name` → `agent_dir.exists()` `:684` → `shutil.move` `:700` | **VULNERABLE → FIXED** (same guard). |
| `daemon/tools/agent_mother.py:255` (base, `agent_create`) — `new_agent_dir = agents_dir / name` → `.exists()` `:258` → `mkdir` `:319` / `open(... "meta.json", "w")` `:340` | SOUND: the name is validated in place (`name.replace("_","").replace("-","").isalnum()`) before the join — `..` fails `isalnum()`, so the join can only produce a direct child. |
| `daemon/routers/agents.py:78` (base, `create_agent`) — `new_agent_dir = agents_dir / agent_create.id` → `.exists()` `:91` → `mkdir` `:112` | SOUND: the id is validated in place (`agent_create.id.replace("-","").replace("_","").isalnum()`) before the join. |

### 2.3 SOUND — the exact guard is named

| instance | guard |
|---|---|
| `daemon/services/live_views.py:1523` `_resolve_under_root` | **Layered guard:** (1) shape filter `is_well_formed_rel_path` (`daemon/services/live_views.py:458` — rejects `..` segments, control chars, leading `/`, backslashes); (2) **resolved-vs-resolved containment** — `root_dir.resolve()` + `(root_dir / rel_path).resolve()` then `candidate.relative_to(root_resolved)` → `TraversalError` → uniform 404; (3) extension allow-list; (4) per-root filename allow-list; (5) regular-file check. |
| `daemon/routers/live_views.py:3628-3641` (route-level gate) | `is_well_formed_root_name` + `is_reserved_root_name` + `is_well_formed_rel_path` — every syntactic refusal collapses to the uniform 404 *before* the service resolution. |
| `daemon/routers/live_views.py:3122-3130` | `FileResponse(path=resolved.on_disk_path)` where `resolved` came from `_resolve_under_root` (above); the media lane adds an fd-pinned `O_NOFOLLOW` preflight (`_media_preflight`). |
| `daemon/routers/live_views.py:4909-4917` | same shape (the private lane) — `resolved.on_disk_path` only. |
| `daemon/services/live_view_interactive_service.py:1085` | `Path(path).read_bytes()` where `path` is `target.on_disk_path` from `live_views_service.resolve_for_instance(...)` → i.e. the `_resolve_under_root` result. |
| `daemon/services/live_views.py:1887` | `asset_path.read_bytes()` — `asset_path` is `_vendored_mermaid_asset_path()`, a **fixed vendored path** (no request input); the bytes are additionally SHA-256-pinned against `SHA256SUMS`. |
| `daemon/tools/view_write.py:670-685` | **resolved-vs-resolved containment** — `root_resolved = reports_root.resolve()`; `target = (root_resolved / rel).resolve()`; `target.relative_to(root_resolved)` → `ValueError` → refusal (plus the `is_well_formed_rel_path` shape filter at `:636` and the canonical-path check at `:659`). |
| `daemon/services/workspace_guard.py` (`WorkspaceGuard`) | `resolve_strict` → `_normed_contains(base, target)` → `Path(os.path.normcase(str(target.resolve()))).relative_to(Path(os.path.normcase(str(base.resolve()))))` — **TRUE containment** (a `relative_to` component check, NOT a prefix deny-list) and it is applied to **absolute** paths too (unlike `resolve()`). |
| `daemon/routers/workspace.py:75` / `:92` / `:125` / `:157` | `guard.resolve_strict(path)` (403 on refusal) before any filesystem access. The diff route additionally re-derives `relative_path = str(target.relative_to(guard.workdir))` before handing it to `GitDiffService`. |
| `daemon/routers/projects.py:381` | `guard.resolve_strict(project.main_directory)` (403 on refusal). |
| `daemon/routers/vscode_proxy.py:635` | `guard.resolve_strict(folder)` against every project's `main_directory` (403 on refusal). |
| `daemon/services/git_diff_service.py:83` | `working_file = self.workdir / relative_path` — `relative_path` is the `relative_to`-derived value from the workspace router (above); the service is only ever called with that. |
| `daemon/routers/wedge_capture.py:377` + `:390-397` | `CAPTURE_ID_PATTERN.match(capture_id)` (strict id shape) **and** `resolved = capture_dir.resolve()` / `root_resolved = root.resolve()` → `root_resolved not in resolved.parents` → 404. |
| `daemon/tools/wedge_capture.py:230-247` | `CAPTURE_ID_PATTERN.match(capture_id)` + `(root / capture_id).resolve()` → `resolved_root not in capture_dir.parents` → refusal. |
| `daemon/routers/maintenance_reports.py:190-207` `_contained_path` | `os.path.realpath(root)` vs `os.path.realpath(root / filename)` + `candidate_real.startswith(root_real + os.sep)` — **realpath containment**, and the filename is built from a `RUN_ID_PATTERN`-validated run id (never caller input). |
| `daemon/routers/tmp_images.py:192` `_normalize_image_id` | strict `^[a-f0-9]{32}$` regex (rejects `/`, `\`, `..`, unicode, control chars) BEFORE the store join; the store's `_blob_path` (`daemon/services/tmp_image_store.py:799`) then joins that id under the store dir. |
| `daemon/services/tmp_image_bridge.py:98` / `daemon/services/tmp_image_cleanup_service.py:458,470,533` | the id / sidecar name comes from the store's own `iterdir()` listing or from the 32-hex-gated router. |
| `daemon/services/context_tools.py:225` `read_context_file` | shape filter (no `/`, `\`, no `..` segment, `.md`-only) **and** resolved-vs-resolved containment (`(context_dir / filename).resolve()` → `canonical_dir not in target.parents`). |
| `daemon/registry.py:1426` `find_skill` | `if '/' in skill_name or '\\' in skill_name or '..' in skill_name: return []` — the shape filter runs BEFORE `self._agents_dir / "_prompt_system" / "innate-skills" / skill_name / "skill.md"`. |
| `daemon/repositories/prompt_version/repository.py:4027` / `:4254` | `agent_dir = agents_root_path / agent_id` — the artifact filename comes from the fixed `_artifact_to_filename(artifact)` map (never a request string) and `agent_id` is a registry-resolved agent, not a request parameter. |
| `daemon/routers/prompts.py:867` / `:889` | `_require_path_param(...)` + a DB-backed effective/selection view — no filesystem join on the request string. |
| `daemon/routers/custom_agents.py:446` / `:469` | DB-backed lifecycle service — no filesystem join on the request string. |
| `daemon/routers/skills.py:892` / `daemon/routers/skill_bank.py:136` | DB-backed (`SkillStoreService`) — no filesystem join on the request string. |
| `daemon/routers/blueprints.py:356` / `:472` / `:814` / `:868` | DB-backed (`manager._blueprint_repo`) — the id never reaches a filesystem join. |
| `daemon/routers/instances.py`, `messages.py`, `mappings.py`, `mcp_kb_keys.py`, `mcp_servers.py`, `memoir.py`, `schedules.py`, `sources.py`, `webhooks.py`, `jobs*.py`, `work.py`, `missions.py`, `maintenance.py`, `recovery.py`, `queues.py`, `settings.py`, `metrics.py`, `nest_reports.py`, `rooms.py`, `tool_usage.py`, `database.py`, `dlq.py`, `engine.py`, `answer_helper.py`, `blueprints.py`, `plane.py`, `auth.py`, `mcps_gateway*.py` | **DB-backed only** — the ~90 remaining FastAPI routes carry ids that are resolved against a repository row. A grep of every router for `Path(` / `read_bytes` / `read_text` / `open(` / `exists(` / `resolve(` returns files in ONLY SIX routers — `agents.py`, `live_views.py`, `maintenance_reports.py`, `projects.py`, `wedge_capture.py`, `workspace.py` (all listed above) — plus `tmp_images.py` via `store.open_with_meta` (the 32-hex-gated store). The `Path(...)` hits in `memoir.py` / `prompts.py` are FastAPI's *path-parameter marker*, not `pathlib.Path`; the `resolve(...)` hit in `missions.py:349` is a DB resolver. |
| `daemon/routers/tmp_images.py:448` (DELETE) | same 32-hex gate as the GET lane. |
| `daemon/routers/snapshots.py:309`, `daemon/routers/resources.py:1136` | DB-backed read projections — no filesystem join. |
| `daemon/routers/live_view_interactive.py:1532` (embed) | `_VIEW_ID_RE.fullmatch(view_id)` (128-bit hex) + ordinal/index bounds; the bytes come from the DB. |
| `daemon/routers/vscode_proxy.py:1213` (websocket) | the `{path:path}` segment is forwarded to the **local upstream VS Code server**, not joined onto a local root — no daemon-side file read. |
| `daemon/routers/mcps_gateway.py:390` | `path` is the *router mount* path (a build-time constant), not a request parameter. |
| `daemon/services/metrics_listener.py:378` | the stdlib HTTP listener serves ONLY the Prometheus exposition text — no filesystem join. |
| `daemon/services/tool_usage_digest.py:117` | `_load_json_artifact("tool-weights.json")` — a hard-coded literal name. |
| `daemon/tools/upgrade_journal.py:3181` / `daemon/tools/upgrade_tools.py:1086` | `_lock_read_file(lock, "heartbeat"/"owner"/"run_id")` / `_cat("heartbeat")` — hard-coded literal names. |
| `daemon/tools/inner_soul.py:613` | `filename` comes from `memories_dir.iterdir()` (`f.name`) — a directory-listing name is always a single segment. |
| `daemon/services/ephemeral_bash.py:188` `_relocate` | the repo-relative path is daemon-computed (the caller supplies a repo-relative mirror pair, not a URL segment) and the move is bounded by the ephemeral anchor. |
| `daemon/services/rollback_target_chain.py:158` / `:169` | the version string is checked against the installed-release set (a closed vocabulary), not an open path. |
| `daemon/plugin_subsystem/opendesign/generate.py:203` `_read_prompt_file` | `relpath` is a hard-coded literal of the compose chain; the root is the vendored prompts tree. |
| `daemon/plugin_subsystem/sync_runner.py:370` | the target class is resolved from the operator-configured plugin set. |
| `daemon/services/capability_resolver.py:1134` | `rel_path` comes from the project-tree walk the lint performs, not from a request. |
| `daemon/services/observer_channel/*`, `daemon/services/ram_guard/*`, `daemon/services/disk_watchdog/*`, `daemon/satellites/*` | `/proc` and `/sys` paths built from **kernel-supplied** pids/cgroups — no request input. |
| `daemon/services/port_ownership.py:480`, `daemon/services/ephemeral_leak_gate.py:348` | operator/daemon-computed paths (claim files, leak-gate candidates) — no request input. |

### 2.4 OUT OF SCOPE — and why

| instance | why |
|---|---|
| `daemon/tools/filesystem.py:920` `_resolve_within_workdir` | **Absolute paths SKIP the boundary check BY DESIGN — and it stays that way.** It is the *agent tool seam* (`daemon/tools/filesystem.py:920-975`), documented as such ("For absolute paths the boundary check is intentionally skipped UNLESS the caller opted into a declared read scope"), and the scoped-read path uses `_resolve_within_scope` (`daemon/tools/filesystem.py:1037-1041`, `_resolve_search_root` at `:990-1046`) which closes the bypass for scoped agents. **HTTP-reachability check (the brief's question): NONE.** The call sites are `read_file` / `read_dir` / `write_file` / `edit_file` (`daemon/tools/filesystem.py:1417`, `:1562`, `:2265`, `:2756`) — agent tool invocations. The ONLY import of `daemon.tools.filesystem` from a router / `daemon/api.py` / a service is `daemon/services/ephemeral_bash.py:282`, which imports `_canonical_path_lock` (a **lock** helper — `os.path.realpath` + a per-path `RLock`, NO boundary decision) and whose own caller is the bash **tool** (`daemon/tools/bash.py:169`), not a route. No FastAPI route and no service reachable from one calls `_resolve_within_workdir` with a request-supplied path. |
| `daemon/tools/image_tools.py:279-333` `_validate_local_path` | **The anchor is explicitly "never a boundary"** (docstring: *"Reads ANY local path the daemon host can read — there is deliberately no directory confinement"*). `resolve(strict=True)` + regular-file check settle the path; the confinement decision is deliberately absent. **HTTP-reachability check: NONE** — `daemon/tools/image_tools.py` is imported only by `daemon/tools/compare_tools.py:811` and `daemon/tools/instance.py:298` (both TOOL modules); the `daemon/routers/tmp_images.py:219` and `daemon/services/tmp_image_*.py` hits are comments/mirrors, not calls. The tool is agent-invoked. The `tmp-images` HTTP lane is separately gated by the 32-hex id (§2.3). |
| `daemon/services/skill_include_resolver.py:387` `_resolve_source` | The `name` comes from a **repo skill template's** YAML `include:` frontmatter (agent/operator-authored repo content), resolved at **boot seeding** (`daemon/services/skill_seed_service.py:394`) — **not an HTTP request parameter**, and no HTTP route reaches it. Noted as a defense-in-depth residual (an `include:` value with `..` would read outside `agents/_prompt_system/innate-skills/`), but it grants no capability the author of that file did not already have. |
| `daemon/tools/agent_mother.py` other seams (`agent_list`, `agent_create`) | `agent_list` enumerates the root it is given; `agent_create` validates the name in place (§2.2). |
| `daemon/tools/wedge_capture.py`, `daemon/tools/upgrade_*`, `daemon/tools/inner_soul.py` | Agent-tool seams whose inputs are closed vocabularies or directory-listing names (§2.3) — no request-shaped path reaches a root join. |
| `scripts/`, `legacy/`, `tools/`, `spike/`, `test/`, `tests/`, `.agents/`, `frontend/` | **Non-daemon code that does not serve files over HTTP** — explicitly OUT OF SCOPE for fixes (stated here rather than silently skipped). The one exception checked: `git grep -lnE "http\.server\|BaseHTTPRequestHandler\|uvicorn\.run\|Flask\|aiohttp\.web"` over those trees returns only **test harnesses and mocks** (`tests/browser/serve_qa_fixture.py`, `test/packs/*_mock_*.py`, `spike/vscode_ws_spike.py`, `.agents/tester/RESULTS/assets/**` scripts, `test/drills/p21_stub_daemon.py`) — none of them is a production serving surface, and none is reachable from the daemon. `legacy/daemon/` contains no `FileResponse`/`APIRouter` and no `Path(`-based file op at all. |
| `daemon/standalone_public_app.py` | A separate public app; its only route is the health probe (`:646`) — it reads no files and joins no request path onto a root. |
| `daemon/api.py` (whole file) | Module 1 owns it — read-only here by fence (§2.1). |

---

## 3. THE FIX (minimal, behaviour-preserving)

Both fixed sites get the **same two-layer guard**, matching the house pattern
(`daemon/services/live_views.py:1523`, `daemon/tools/view_write.py:670`):

1. **shape filter BEFORE the join** — the id must be ONE path segment: no path separator,
   no `..` segment, no control char, neither dot form (`.` / `..`);
2. **resolved-vs-resolved containment AFTER the join** — `root.resolve()` and
   `target.resolve()` must satisfy `target.relative_to(root)` (and `target != root`), so a
   symlink inside the root cannot escape it either. Any `OSError` / `ValueError` ⇒ refusal.

Behaviour preserved: every legitimate agent id (including `approver[v2]`, `_mother`,
`sacrificial`) still resolves exactly as before; the pre-existing verdicts are unchanged —
**404** for a missing agent, **400** for an internal (`_`-prefixed) agent, **200** for a
real delete (pinned by the new test AND by the pre-existing
`tests/test_prompt_preserved_exceptions.py` + `tests/test_agents_api.py` delete rows).

New verdicts on malformed input only: **400 `Invalid agent ID`** (router) / **`success:
False, "Invalid agent name: …"`** (tools). At base those inputs produced a **500**
(`shutil`'s self-move refusal) — i.e. the fix replaces a crash-shaped response with a clean
refusal.

## 4. SELF-TEST

**New:** `tests/unit/test_path_traversal_sweep.py` — **29 nodes, all PASS**.

Mutation-proven: with the two guards in `daemon/routers/agents.py` disabled (shape filter +
containment check → `pass`), the three route tests go **RED** (the escaped path reaches
`shutil.move`: *"Cannot move a directory … into itself …/agents/_trash/.._…"*), and they go
GREEN again with the fix restored. The test drives the ASGI app with a **raw request target**
(`/agents/%2e%2e`) and percent-decodes it exactly as uvicorn does before routing, because
httpx/Starlette's `TestClient` normalises dot segments while building the URL and would
otherwise hide the traversal.

**Regression scope run (final code):**

| suite | result |
|---|---|
| `tests/unit/test_path_traversal_sweep.py` | **29 PASS** (new) |
| `tests/test_prompt_preserved_exceptions.py` | PASS (pins the `_trash` move + the prompt-guard bypass for BOTH fixed sites) |
| `tests/test_agent_modify_rewire.py` | PASS (the `agent_mother.agent_modify` DB-submission rewire) |
| `tests/test_agents_api.py` | the DELETE rows PASS; 2 rows FAIL **pre-existing** |
| `tests/test_prompt_artifact_guards.py` | 1 row FAIL **pre-existing** |
| `tests/unit/routers/` (whole dir, 1652 rows) | 67 rows FAIL **pre-existing** (1585 PASS) |

**Pre-existing failures — verified by re-running with the BASE files restored, so they are
NOT caused by this change:**

* `tests/test_agents_api.py::test_list_agents_success` and `::test_list_agents_empty_directory`
  — the registry is a module-level singleton built from the REAL `agents/` dir, so the
  assertions (`len(agents) == 1` / `== []`) see 54 entries. (The fixture patches
  `agents_module.BASE_DIR`, which the registry does not read.)
* `tests/test_prompt_artifact_guards.py::TestWriteFileGuard::test_nested_workdir_dotdot_escape_attempt_refused`
  — expects the string `ERROR: REFUSED` but the daemon answers
  `ERROR: Path escapes workdir boundary: …` (a message-shape drift in
  `daemon/tools/filesystem.py`, untouched by this module).
* `tests/unit/routers/test_work_router.py` + `tests/unit/routers/test_slash_commands_router.py`
  — 42 failures with the BASE files restored as well. Neither file imports
  `daemon.routers.agents` or `daemon.tools.agent_mother`.
