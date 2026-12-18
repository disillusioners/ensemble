# HANDOFF — todo-db-persistence (durable per-instance todo store)

Commission: persist the per-instance todo store in the database so it survives a
daemon restart / OOM (user ask, Discord 2026-12-18: "our system todo feature of
instance look like store on memory only, i want improve it using DB (so it survive
restart)").

- Base: `origin/latest` = `96a2d73a149c4946b1ad191459e11676629f1cf4` (v0.32.87)
- Integration branch: `sonic/todo-db-persistence`
- Merge commits (slot order, `--no-ff`, no conflicts): `32a15bc1d` (slot 1 core) · `03684ed6f` (slot 2 http) · `76eb41be1` (slot 3 tools)
- Release vehicle: version bump `0.32.87 -> 0.32.88` (`chore(release): bump version 0.32.87 -> 0.32.88`, 5 version files) ON TOP of this handoff; annotated tag `v0.32.88` on the bump commit; pushed `sonic/todo-db-persistence:latest` then `refs/tags/v0.32.88`; staged from a detached worktree at the tag to `/home/nea/agents-ensemble/releases/v0.32.88` (`rollback_safe=false`, source=explicit; **NO promote** — the ceremony is the user's).
- Staged-release provenance fields (dist sidecar + FE sidecar) are reported to sonic-leader from the stage receipt.

## Files touched across modules

**Module 1 — todo-store-core** (branch `sonic/todo-store-core` @ `3245b787c`; code commit `55e8aa4d7`; pack-registration commit `3245b787c`)
- `daemon/repositories/todo_graph/__init__.py` (NEW)
- `daemon/repositories/todo_graph/models.py` (NEW) — `InstanceTodoGraph` (`instance_todo_graphs`)
- `daemon/repositories/todo_graph/repository.py` (NEW) — `TodoGraphRepository` + `TodoGraphConflictError`
- `daemon/migrations/versions/20261218_120000_create_instance_todo_graphs.sql` (NEW, additive audit DDL)
- `daemon/services/todo_store.py` (NEW) — `PersistentTodoManager` + `TodoStoreError` / `TodoStoreUnavailableError` / `TodoStoreConflictError`
- `daemon/services/todo_manager.py` (ADDITIVE: `install_snapshot` method + docstring paragraph; pure in-memory engine otherwise untouched)
- `daemon/manager.py` (two additive edits: model registered before `create_all`; `_todo_manager = PersistentTodoManager(TodoManager(), TodoGraphRepository(self._engine))`)
- `tests/unit/repositories/test_todo_graph_repository.py` (NEW, 16 nodes)
- `tests/unit/services/test_todo_store_persistence.py` (NEW, 19 nodes)
- `tests/postgres/test_todo_graph_tables_pg.py` (NEW, 6 nodes)
- `test/packs/todo_graph_pg_test.sh` (NEW)
- `.agents/tester/PACKS.md` (one appended registration section, 7 lines)

**Module 2 — todo-http-surface** (branch `sonic/todo-http-surface` @ `50e0a26ab`)
- `daemon/routers/instances.py` — `_todo_call` helper + every `manager._todo_manager` call in the 11 todo endpoints (reads, mutations, SSE re-emits) offloaded
- `daemon/services/instance_lifecycle.py` — terminate clear via `await asyncio.to_thread(...)` (1 line)
- `daemon/models/common.py` — additive `ErrorCodes.TODO_STORE_CONFLICT`
- `tests/test_models.py` — expected-codes list extended
- `tests/unit/routers/test_todo_api.py` — portal-enter + `db_offload.configure(loop=None)` fixture re-arm + new durable/503/409/off-loop tests

**Module 3 — todo-tools-surface** (branch `sonic/todo-tools-surface` @ `6a8b4ac8a`)
- `daemon/tools/todo_tools.py` — module-local `_offload` helper; all 11 tools pass the bound `manager._todo_manager.<op>` through `db_offload.offload`; typed ERROR strings for `TodoStoreUnavailableError` / `TodoStoreConflictError` ahead of the generic branch; every other line unchanged (tool names, docstrings, success strings, SSE, nudge carriers)
- `tests/test_todo_tools.py`, `tests/test_todo_sse.py`, `tests/test_subtask_param_fix.py`, `tests/test_todo_comment_edge_cases.py`, `tests/unit/services/test_room_nudge.py` — seam re-arm fixtures only
- `tests/test_todo_tools_store_failures.py` (NEW, 13 nodes)

**Release vehicle (integrator, after this commit)**
- `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock`, `CHANGELOG.md`

**Not touched:** `agents/**` (zero prompt/seal changes — the tool surface is unchanged), `daemon/services/db_offload.py`, `daemon/services/todo_manager.py` behaviour, `daemon/repositories/factory.py`.

## What changed

The per-instance todo store moves from process-RAM only to a durable DB-backed store. **PostgreSQL/SQLite is the source of truth; the in-memory `TodoGraphManager` becomes a cache.** Tool names, arguments, return strings, SSE payload schema (frozen 7 keys: `id,index,text,status,comment,next_ids,subtasks`) and HTTP success shapes are unchanged.

**Design points settled (each verified against source at the base tip):**

1. **Store shape & keying.** One table `instance_todo_graphs` (additive): `instance_id` TEXT PK, `graph` JSONB (the frozen 7-key node dicts in insertion order — i.e. exactly what `get_all()` returns), `version` INTEGER (CAS counter), `updated_at` TEXT ISO-8601. No FK. Keying is the **owning instance's own row id — unchanged**. Verified at all three call sites: `create_instance_tools(self._manager, instance_id, ...)` in `spawn_instance` (`instance_lifecycle.py:2018`, `str(uuid.uuid4())`) and `_restore_instance` (`:4973`); tools close over `current_instance_id`; HTTP routes key by path `instance_id`.
   - **Quirk disposition (tree-root clobber):** the POK note `todo-store-01-tree-root-scoped` claims the store is keyed by the tree-root `context_key`. That is **not true of the todo store**: the tree-root `context_key` partition belongs to `shared_meta_kv` (`shared_context_metadata.context_key`, `daemon/services/context_messages.py`, `context_tools`) — a different subsystem. No todo tool can clobber another instance's graph; there was nothing to fix, and the new store introduces no cross-owner key so persistence cannot make a clobber durable. Recommended follow-up: leader curates the POK note (the "forbid todo_* tools in child briefs" advice rests on the wrong keying).
2. **Durability semantics.** Committed-before-ack: a mutation is returned to the caller only after the repo's `session.commit()`; on any commit failure the RAM cache for that instance is invalidated (the failed mutation is never visible). Cache-aside rehydration: a cache miss loads the committed row and installs it via `TodoGraphManager.install_snapshot`; no eager preload (instances restore lazily too). Bare `TodoGraphManager()` (no store) still works and is what the existing unit tests construct directly; production wiring always passes the store — **there is no silent memory-only fallback** once a store is configured.
3. **Concurrency.** In-process: one `threading.RLock` per `instance_id` in the wrapper (the inner manager's single `_lock` guards only the fast in-memory ops). Cross-process: optimistic CAS on `version` — first write `INSERT ... ON CONFLICT DO NOTHING` (dialect-aware sqlite/postgres), later writes `UPDATE ... WHERE instance_id = :iid AND version = :expected` + `rowcount == 1`. A lost CAS raises `TodoGraphConflictError`; the wrapper invalidates its cache, reloads the committed graph, and re-applies the **same logical mutation once**; a second consecutive conflict raises `TodoStoreConflictError` (fail loud, never overwrite). No-op calls (invalid status / missing node / rejected edge returning `None`, or `ValueError` validation) commit nothing — the wrapper compares the serialized graph before/after. Semantics: last-write-wins only across mutations that are logically compatible; an incompatible stale write is refused, not merged.
4. **Migration & schema delivery.** Additive only: one new table, one new `.sql` audit file with a unique prefix (`20261218_120000`; dup-prefix guard green), DOWN block drops only the new table, no ALTER/DROP of anything existing. On PostgreSQL the table arrives via `SQLModel.metadata.create_all` at boot (model registered in `daemon/manager.py` before `create_all`; no `_ensure_postgres_columns` mirror needed for a brand-new table). Proven on a real PG boot fixture (`ensemble_test` scratch DB, role `ensemble_dev_app`).
5. **Failure mode.** DB unavailable -> `TodoStoreUnavailableError`; tools return `ERROR: todo store unavailable — ...` and routes return **503 SERVICE_UNAVAILABLE**. CAS lost twice -> `TodoStoreConflictError`; tools return `ERROR: todo store conflict — ...` and routes return **409 TODO_STORE_CONFLICT** (new additive `ErrorCodes` member). Never a silent memory-only pretend-persist.
6. **Event-loop discipline.** Every todo-manager call in the 11 HTTP routes and the 11 tools runs through `daemon.services.db_offload.offload`; the terminate clear uses `asyncio.to_thread`. No sync DB on the loop thread; tests pin the `db-offload*` worker thread name (and a loop-thread control leg gives the probe teeth).

**Terminate semantics:** `terminate_instance` still calls `clear` (best-effort, unchanged try/except); `clear` now DELETES the durable row (idempotent for an absent row), so a terminated instance's store cannot resurrect on restart. Pause path untouched (intentionally retains todos).

**Release facts:** version `0.32.87 -> 0.32.88`; annotated tag `v0.32.88`; `ENSEMBLE_ROLLBACK_SAFE=0` explicit — the migration delta v0.32.87..v0.32.88 is NOT empty (one new migration carrying a DOWN `DROP TABLE` in its audit block), so the stage.sh rule ("only set =1 when the delta is EMPTY") requires 0. `PIPELINE_SCRIPTS_REV` / floor pair unchanged (`873d088e9...`: no `scripts/upgrade` change in this lane).

`daemon/manager.py` overlap note: the in-flight `feature/learning-engine` branch also has unmerged additive commits in `daemon/manager.py`; this lane's edits there are two additive blocks (model import before `create_all`; the `_todo_manager` wiring) — a merge conflict would bounce to the core module coder.

## What is UNTESTED

- **No live daemon boot / no promote / no boot sweep.** The staged release was assembled but never started; runtime behaviour of the frozen binary is unverified in this lane (stage-only commission; the user's ceremony owns the promote).
- **True cross-PROCESS concurrency is not exercised.** The two-writer test is in-process (two `PersistentTodoManager` instances over one engine) plus injected conflict legs (retry-once success, double-conflict -> typed error). The CAS SQL is proven at repository level on SQLite and via the PG functional roundtrip, but two live daemons writing the same row simultaneously did not run.
- **Cross-process cache staleness:** a warm in-process cache does not observe a writer in ANOTHER process until invalidation or reload. Writes are safe (CAS); a read in the second process may be stale. Deployments run one daemon per database, so this is out-of-band, but it is not tested.
- **Terminate clear when the DB is down:** the pre-existing best-effort `try/except` swallows the error (logs a warning), so the durable row survives and could resurrect on restart. Not pinned as a failing leg; it follows the existing terminate contract.
- **Mock-based route/tool tests** use the real wrapper over an in-memory SQLite engine for most new legs; the `db_offload` seam on PostgreSQL was not re-run beyond the PG store test (the seam is loop-level, DB-agnostic).
- **Pre-existing, unrelated reds (identical at base `96a2d73a1`, verified by archive export):** `tests/test_api.py` 11 failed / 36 passed (offload-loop TestClient issue at base); the tool module also observed pre-existing reds in `tests/unit/test_project_manager_agent.py`, `tests/unit/test_skill_keeper_confinement.py`, `tests/unit/test_nest_report_rest_route.py` — none caused by this lane.
- Full-repo suite not run (scoped batteries only, by lane mandate).

## Known risks

- **Single-daemon-per-DB assumption** for read freshness (above). Writes are protected by CAS; reads are cache-served.
- **Per-instance lock dict grows with the instance population** (`_locks` entries are never popped, by design — popping a held lock would dangle). Bounded by the number of instances ever touched since boot; small.
- **A hung DB ties up `db_offload` workers** (shared 6-worker executor). No statement timeout was added; failure mode is fail-loud after the pool/DB timeout. Same property as every other db_offload consumer.
- **SQLite raw-DDL quirk:** `instance_id TEXT PRIMARY KEY` is nullable in raw SQLite DDL (ORM declares `nullable=False` + the repo always binds it; PG PK enforces NOT NULL). Documented, not patched (the `.sql` mirrors the SQLModel column set).
- **`daemon/manager.py` shared-file overlap** with the in-flight `feature/learning-engine` branch (unmerged additive commits there) — additive edits only; any conflict bounces to the owning coder.
- **POK drift:** note `todo-store-01-tree-root-scoped` states a tree-root keying the todo store never had (see Quirk disposition) — leader should curate it so future briefs stop forbidding `todo_*` tools on a false premise.
- **`PACKS.md` was appended** (one 7-line section) — concurrent edits by another lane could conflict at merge.
- **Tool-error text is new** (`ERROR: todo store unavailable — ...` / `ERROR: todo store conflict — ...`): only emitted on a DB failure/conflict, never on the success path; success strings are byte-identical.
- **`rollback_safe=false`** staged (explicit; non-empty migration delta) — rollback from v0.32.88 is gated at the ceremony.

## How to verify

On the integration tip (`sonic/todo-db-persistence`, or the tag tree of `v0.32.88`):

```bash
cd /home/nea/ensemble-src-wt-todo-db
git log --oneline 96a2d73a1..HEAD          # 3 module commits + 3 --no-ff merges (+ handoff + release bump)

# 1) todo focus battery (SQLite, no network, no daemon) — 465 passed at 76eb41be1
PYTHONPATH="$PWD" /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/test_todo_manager.py tests/test_todo_tools.py tests/test_todo_sse.py \
  tests/test_subtask_param_fix.py tests/test_todo_comment_edge_cases.py \
  tests/unit/services/test_room_nudge.py tests/test_todo_tools_store_failures.py \
  tests/unit/routers/test_todo_api.py tests/unit/services/test_todo_store_persistence.py \
  tests/unit/repositories/test_todo_graph_repository.py tests/test_models.py \
  tests/unit/services/test_db_offload_seam.py -q -p no:xdist --tb=short

# 2) real-PG materialization + migration guards (scratch DB ensemble_test; credential from env, never committed)
set -a && . /home/nea/ensemble-src/.env >/dev/null 2>&1 && set +a
PG_TEST_HOST=127.0.0.1 PG_TEST_PORT=5432 PG_TEST_DB=ensemble_test \
PG_TEST_USER=ensemble_dev_app PG_TEST_PASSWORD="$POSTGRES_PASSWORD" PYTHONPATH="$PWD" \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/postgres/test_todo_graph_tables_pg.py \
  tests/migration/test_migration_dup_prefix_guard.py \
  tests/migration/test_migration_comment_semicolon.py \
  --override-ini="addopts=" -m postgres -q
# 6 passed
```

Staged artifact provenance (read the two sidecars after the stage):

```bash
python3 -c "import json;print(json.load(open('/home/nea/ensemble-src-wt-stage-v0.32.88/dist/ensemble-prod.build-provenance.json')))"
python3 -c "import json;print(json.load(open('/home/nea/ensemble-src-wt-stage-v0.32.88/frontend/dist/frontend/browser/index.html.build-provenance.json')))"
ls /home/nea/agents-ensemble/releases/v0.32.88
readlink -f /home/nea/agents-ensemble/current   # must still be releases/v0.32.86/87 — unchanged by this lane
```

## Bash-raises used

none — every foreground command stayed within the default 600 s rule; the long stage build (FE build + PyInstaller + staging) ran as a background process (`proc_run`), not as a raised bash call.

## Complexity self-assessment

**medium** — assessed at plan-open before dispatch (three modules: SQLModel table + repository + durable wrapper + Python wiring; HTTP surface; tool surface; plus tests and a standard stage-only release cut). All three module branches merged `--no-ff` in slot order with zero conflicts; no raised handover, no override, no module failed or was dropped.
