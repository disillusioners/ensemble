# HANDOFF — promptver-teardown-fix (sonic lane) — release v0.32.17

**Commission** (sonic-leader, 2026-12-04): apply the prompt-version teardown fix, de-hardcode the password, backport the identical change to every active worktree, land it.

**Release vehicle: v0.32.17** — cut from `sonic/promptver-teardown-fix` (merge commit `f019af11d`, `--no-ff` over module commit `a3dffde7a`; base `d9db17884` = `v0.32.16` = `origin/latest` at intake). Push order: `origin latest` FIRST, then the annotated tag; staged from an isolated clean worktree detached at the tag. **NO PROMOTE, NO RESTART, no schedule rows touched** — live `current` remains v0.32.15.

**Integration tip**: this HANDOFF commit (child of `f019af11d`). **Lane worktrees**: `/home/nea/ensemble-src-wt-promptver-fix` (module M1, branch `sonic/promptver-teardown-fix-m1` @ `a3dffde7a`); `/home/nea/ensemble-src-wt-promptver-teardown-fix` (integration, branch `sonic/promptver-teardown-fix`).

## Files touched across modules

- **Module M1 — canonical fix** (`sonic/promptver-teardown-fix-m1` @ `a3dffde7a`, merged `--no-ff` as `f019af11d`): `tests/test_prompt_approval_service.py`, `tests/test_prompt_version_resolution.py`. Byte-exact contract: approval `41a2f647c6658261d8044fbd98afadd3` → `48829c6d24d33d0b0fa17d3ca8e84dff`; resolution `cdade9470de45d98c04e225273d9ed43` → `be2404f801e7b8e230a510cb60f63a64`.
- **Backport B1–B6** — the same two files in **41 of 49 briefed worktrees** (28 branch trees → one pathspec-limited commit each on the tree's own branch; 13 detached trees → working-tree edit only, no commit). 8 briefed trees no longer exist (reclaimed mid-commission — see Contradictions §2). No pushes from the backport modules.
- **Integration (this file)** — authored on the integration branch, pathspec-limited commit.

### Per-tree backport table (49 briefed trees)

Branch-checked-out — committed on the tree's own branch (28):

| tree | class | action | verification |
|---|---|---|---|
| wt-ari-managing-empyrea | feature/ari-managing-empyrea | committed 306cd48c5 | pre 41a2f647/cdade947 → post 48829c6d/be2404f8 (worktree + HEAD blob) |
| wt-ari-nest-room | feature/ari-nest-room | committed 2ff135c74 | ✓✓ |
| wt-corrective-gen-max-plus-one | fix/corrective-gen-max-plus-one | committed bb634ec92 | ✓✓ |
| wt-dec5-closeout | sonic/dec5-closeout-fixes | committed 31baef832 | ✓✓ |
| wt-disk-levers-stage | sonic/disk-levers-stage | committed d5bd2caaa | ✓✓ |
| wt-fix1-ens-db | sonic/fix1-ens-db-returning | committed 58503c077 | ✓✓ |
| wt-fix2-disk-docs | sonic/fix2-disk-cleanup-docs | committed 189c7ef10 | ✓✓ |
| wt-ifg-guard | feature/invoke-frame-guard-ifg-guard | committed b06937229 | ✓✓ |
| wt-ifg-guard-r2 | feature/invoke-frame-guard-ifg-guard-r2 | committed dce36cdbe | ✓✓ |
| wt-invoke-frame-guard | feature/invoke-frame-guard | committed be0df4f36 | ✓✓ |
| wt-learning-engine | feature/learning-engine | committed 69e387c40 | ✓✓ |
| wt-maintainer-disk-skill | mod/disk-levers-maintainer-disk-skill | committed cd9867172 | ✓✓ |
| wt-pa-remedy | feature/pointer-alias-remedy-path | committed cab2b8d12 | ✓✓ |
| wt-pok-gate-cap-mut | sonic/pok-gate-judge-cap-m2 | committed fe0221f93 | ✓✓ |
| wt-pok-gate-cap-src | sonic/pok-gate-judge-cap-m1 | committed 1458cc3a2 | ✓✓ |
| wt-pok-gate-fallback | sonic/pok-gate-heuristic-fallback | committed 06b024424 | ✓✓ |
| wt-pok-gate-judge-cap | sonic/pok-gate-judge-cap | committed 4253253e8 | ✓✓ |
| wt-pok-m1-gate | sonic/pok-gate-fallback-m1 | committed dad553acc | ✓✓ |
| wt-pok-m2-fallback | sonic/pok-gate-fallback-m2 | committed 10005ad96 | ✓✓ |
| wt-pytest-stale-lock | mod/disk-levers-pytest-stale-lock | committed d246226a6 | ✓✓ |
| wt-release-v0.32.11 | release/v0.32.11 | committed 1f8c350e5 | ✓✓ |
| wt-sfw-rail | feature/sfw-pp1-rail-fix | committed 481c111be | ✓✓ |
| wt-skill-delivery-truth | feature/skill-delivery-truth | committed 07a3c1711 | ✓✓ |
| wt-skill-servable | feature/skill-injection-servable-diagnosis | committed 5e4ef58de | ✓✓ |
| wt-snapshot-repair | feature/snapshot-repair-lane | committed c4e5a805f | ✓✓ |
| wt-stage-v0.32.16 | release/v0.32.16 | committed b5aee07e1 | ✓✓ |
| wt-worktree-close-after-merge | feature/stage-tree-lifecycle | committed 47c0ebf6d | ✓✓ |
| wt-xtree-ari-room | feature/cross-tree-ari-room | committed 9652bab8c | ✓✓ |

Detached — working-tree edit only, no commit (13):

| tree | class | action | verification |
|---|---|---|---|
| /home/nea/ensemble-src (main checkout) | detached @ bf4bfde6e | applied-uncommitted | pre → post ✓ (22 unrelated dirty files untouched) |
| wt-ari-room-working-tags | detached @ 0f63e145d | applied-uncommitted | pre → post ✓ |
| wt-diag-corrective | detached @ 8cae66dd7 | applied-uncommitted | pre → post ✓ |
| wt-pok-gate-base | detached @ 01d271f81 | applied-uncommitted | pre → post ✓ |
| wt-rc-tg | detached @ 792413ddc | applied-uncommitted | pre → post ✓ |
| wt-scripts-pin | detached @ d9db17884 | applied-uncommitted | pre → post ✓ |
| wt-sr-item6b | detached @ c56f71d48 | applied-uncommitted | pre → post ✓ |
| wt-sr-item6c | detached @ c56f71d48 | applied-uncommitted | pre → post ✓ |
| wt-stage-v0.32.11 | detached @ ce13f29bb | applied-uncommitted | pre → post ✓ |
| wt-stage-v0.32.12 | detached @ 859a28382 | applied-uncommitted | pre → post ✓ |
| wt-stage-v0.32.13 | detached @ 07c766789 | applied-uncommitted | pre → post ✓ |
| wt-stage-v0.32.15 | detached @ 0f63e145d | applied-uncommitted | pre → post ✓ |
| wt-stage-v3214 | detached @ ab8ab3f19 | applied-uncommitted | pre → post ✓ |

Nonexistent / reclaimed mid-commission (8) — no fix present:

| tree | class | action | verification |
|---|---|---|---|
| wt-sfw-rail-docs | branch feature/sfw-rail-record-fix @ ab33ad3ac | left-nonexistent (worktree reclaimed; branch survives UNPATCHED at pre-md5s) | n/a |
| wt-sfw-rail-src | branch feature/sfw-rail-fix-src @ fa90c2db1 | left-nonexistent (worktree reclaimed; branch survives UNPATCHED at pre-md5s) | n/a |
| wt-gate-base-ed8ab508c | detached | left-nonexistent (reclaimed) | n/a |
| wt-sfw-stage2 | detached | left-nonexistent (reclaimed) | n/a |
| wt-stage-ari-empyrea-v0328 | detached @ 14d07f8e9 | left-nonexistent (reclaimed) | n/a |
| wt-stage-v0325 | detached @ 907737319 | left-nonexistent (reclaimed) | n/a |
| wt-stage-v0326 | detached @ d6f00f736 | left-nonexistent (reclaimed) | n/a |
| wt-stage-v0327 | detached @ 592a406bf | left-nonexistent (reclaimed) | n/a |

## What changed

1. **Approval teardown rebuilt (the defect).** `with create_engine(...) as teardown_admin:` treated a SQLAlchemy `Engine` as a context manager — 2.0.48 defines neither `__enter__` nor `__exit__`, so the `TypeError` fired BEFORE `connect()`, `pg_terminate_backend` and `DROP DATABASE IF EXISTS`, and `except Exception: pass` swallowed it. The DROP was dead code on every invocation since birth commit `07b97295c`; each PG test leaked `ensemble_promptver_test_<8hex>` while the suite stayed green. Now: explicit `teardown_admin = create_engine(url, isolation_level="AUTOCOMMIT")`; `try: with teardown_admin.connect() as conn: <pg_terminate_backend …> <DROP DATABASE IF EXISTS "{scratch_db}">`; `except Exception as exc: raise RuntimeError(… names scratch_db …) from exc`; `finally: teardown_admin.dispose()`. `isolation_level="AUTOCOMMIT"` kept (DROP DATABASE cannot run inside a transaction block); `conn.in_transaction()` semantics untouched.
2. **Password de-hardcoded (both files).** `_PG_PASSWORD = os.environ.get("PG_TEST_PASSWORD", "ensemble_<dev>")` deleted; new `_pg_test_password()` reads the env at USE time (inside the PG fixture) and raises a clear `RuntimeError` when unset; both URL f-strings (admin url + scratch url) call it. `_PG_MAINT_DB` default kept (that `ensemble_dev` is a DB name, not the password). The resolution file's teardown was already Connection-based — untouched.
3. **Behavior deltas (intended).** Scratch DBs are actually dropped now (census 0 → 0 through the full PG legs). A teardown failure surfaces as a pytest ERROR at teardown and names the un-dropped DB — a currently-passing test can become an ERROR; that is the point. PG legs REQUIRE `PG_TEST_PASSWORD` (clear error at fixture use); SQLite legs and collection are unaffected with the var unset.
4. **Backport.** The identical 2-file change (byte-exact, md5-gated pre → post) committed on 28 branches and applied uncommitted on 13 detached trees.

**Test evidence (module M1, produced on the canonical content; the merged tree is byte-identical):**

- **A — PG legs, `PG_TEST_PASSWORD=ensemble_<dev>`:** approval 14 passed / 46 deselected (28.1 s); resolution 25 passed / 54 deselected (61.1 s).
- **B — scratch-DB census before/after A: 0 → 0** (zero leaked).
- **C — SQLite legs, var UNSET:** approval 46 passed (22.1 s); resolution 54 passed (37.6 s); `--collect-only` both files: 60 + 79 = 139 collected.
- **D — error-on-use, var UNSET (`-k postgres`):** 14 errors, all `ERROR at setup`, verbatim `RuntimeError: PG_TEST_PASSWORD is not set — required to run the PostgreSQL legs of this test module (export the password for PG_TEST_USER; the SQLite legs run without it)`.
- **E — teardown-failure injection** (throwaway /tmp pytest plugin wrapping the module's `create_engine` so the teardown maint-DB engine's `connect()` raises): `1 passed, 59 deselected, 1 error` — `ERROR at teardown`, verbatim `RuntimeError: promptver scratch-DB teardown FAILED — database 'ensemble_promptver_test_5c6a8229' was NOT dropped (leaked): injected: teardown maint-DB connect() failed`. Census confirmed the leaked DB (1); it was dropped manually; census → 0. **Why intended:** the old code swallowed exactly this class of failure and leaked silently; the new code makes the leak visible and actionable.

## What is UNTESTED

- Module M1: none within the briefed scope (A–E all executed); full-suite execution belongs to the tester.
- Backport B1–B6: no pytest runs (brief: "No test runs") — correctness rests on byte-exact md5 equivalence to the tested canonical content (pre → post verified on all 41 trees, including committed HEAD blobs; `ast.parse`/`py_compile` clean).
- Integration seam: the merged tree is byte-identical to the tested M1 tree (md5 + 139-test collection verified on the merge commit); A–E were produced in the M1 worktree, not re-run on the merge commit.
- The 8 nonexistent/reclaimed trees carry NO fix; the 2 surviving branches (`feature/sfw-rail-fix-src` @ `fa90c2db1`, `feature/sfw-rail-record-fix` @ `ab33ad3ac`) remain at pre-patch md5s.
- Live-PG teardown failure modes other than the injected connect-failure (e.g. permission-denied DROP) not exercised.
- The v0.32.17 stage (build + assemble) runs after this commit — its evidence (tag refs, payload dir, manifest) lands in the integration report to sonic-leader, not here.

## Known risks

- PG legs now hard-require `PG_TEST_PASSWORD` — any harness invoking them without it ERRORs at setup (intended). The repo-wide `ensemble_<dev>` default still exists at ~20 other sites (Contradictions §7) — those still silently default; follow-up.
- Teardown failures now surface — previously hidden DROP-failure causes become pytest ERRORs.
- 28 branches carry a new test-only commit; owners' future rebases/merges will see it (no production-code impact).
- 13 detached trees carry UNCOMMITTED edits — any checkout/reset/clean there discards them. Includes the main checkout `/home/nea/ensemble-src` (HEAD `bf4bfde6e` unchanged; its 22 unrelated dirty files untouched).
- The edits dirty the historical stage trees (`wt-stage-v0.32.11/12/13/15/v3214`): a future re-stage of those versions from those trees would trip the stage freshness guard's dirty-build refusal (remedy per stage.sh: clean tree or `--allow-stale-stage`).
- The external staleness-reclaim wave is ACTIVE — census changed 49 → 43 during the commission; more trees may vanish; the 2 unpatched branches are the concrete residue.
- v0.32.17 is staged, NOT promoted (directive); live `current` remains v0.32.15.

## How to verify

```bash
# 1. Merged tree content (integration branch)
cd /home/nea/ensemble-src-wt-promptver-teardown-fix
git log --oneline -3                      # <handoff> -> f019af11d (merge) -> a3dffde7a (module)
md5sum tests/test_prompt_approval_service.py tests/test_prompt_version_resolution.py
# 48829c6d24d33d0b0fa17d3ca8e84dff  tests/test_prompt_approval_service.py
# be2404f801e7b8e230a510cb60f63a64  tests/test_prompt_version_resolution.py

# 2. Census BEFORE (expect 0), PG legs, census AFTER (expect 0)
psql postgresql://ensemble:ensemble_<dev>@127.0.0.1/ensemble_dev -Atc \
  "SELECT count(*) FROM pg_database WHERE datname LIKE 'ensemble_promptver_test_%'"
ENSEMBLE_SELF_ENV=dev POSTGRES_DB=ensemble_dev_test_only PG_TEST_PASSWORD=ensemble_<dev> \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/test_prompt_approval_service.py tests/test_prompt_version_resolution.py \
  -k postgres --tb=short -q
psql postgresql://ensemble:ensemble_<dev>@127.0.0.1/ensemble_dev -Atc \
  "SELECT count(*) FROM pg_database WHERE datname LIKE 'ensemble_promptver_test_%'"

# 3. SQLite legs + collection with the var UNSET (must pass / collect)
env -u PG_TEST_PASSWORD ENSEMBLE_SELF_ENV=dev POSTGRES_DB=ensemble_dev_test_only \
  /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/test_prompt_approval_service.py tests/test_prompt_version_resolution.py \
  -k "not postgres" --tb=short -q

# 4. Error-on-use (expect ERROR at setup with the clear message)
env -u PG_TEST_PASSWORD ENSEMBLE_SELF_ENV=dev POSTGRES_DB=ensemble_dev_test_only \
  /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_prompt_approval_service.py \
  -k postgres --tb=line -q

# 5. Release evidence
git ls-remote --tags origin refs/tags/v0.32.17   # BOTH the tag object and the ^{} peeled ref
git ls-remote origin refs/heads/latest           # == integration tip
ls -la /home/nea/agents-ensemble/releases/v0.32.17   # staged payload + manifest.json
```

## Bash-raises used

none — no bash command exceeded the 600 s default; the release stage (PyInstaller build + frontend + assemble) runs as a background `proc`, not a raised blocking call.

## Complexity self-assessment

**medium** — the per-file change is small and mechanical (two test files, +50/−20 and +17/−1); the breadth is wide but uniform and md5-gated (49 briefed trees → 41 patched: 28 branch commits, 13 detached edits); the release cycle is the standard cut/tag/stage. Not high: no production-code change, no schema/service coupling, no conflict bounces, no handover raised.

## Contradictions with the brief (evidence wins)

1. **Worktree census: 49, not 47** — 30 branch-checked-out (not 28) + 19 detached at the plan-open census (2026-12-04T18:31Z). All 49 were briefed.
2. **Mid-commission churn: 8 of 49 trees were reclaimed** by an external staleness-reclaim wave while the coders ran (receipts 2026-12-04T19:28:18–19:28:20Z, `/home/nea/reclaim-archive/staleness-reclaim-20261204T145235Z/`, class=C-floor, dirty_entries=0, unpushed=0; metadata-only archive): `wt-gate-base-ed8ab508c`, `wt-sfw-rail-docs`, `wt-sfw-rail-src`, `wt-sfw-stage2`, `wt-stage-ari-empyrea-v0328`, `wt-stage-v0325`, `wt-stage-v0326`, `wt-stage-v0327`. Not recreated (directive: create NONE). Final coverage 41/49. Two were branch trees whose branches survive UNPATCHED: `feature/sfw-rail-fix-src` @ `fa90c2db1`, `feature/sfw-rail-record-fix` @ `ab33ad3ac` (verified at pre-patch md5s). Restore commands (from the reclaim receipts): `git -C /home/nea/ensemble-src worktree add --detach <path> <sha>` — v0325=`9077373194e86cce17437106dd913601bb71bde8`, v0326=`d6f00f7364de5bf422635502fc5cba7ebdb28af7`, v0327=`592a406bf26e187b308e3608fc8bbeba85cd9117`, ari-empyrea-v0328=`14d07f8e9676e8d796a988c9b647d4bd72689291`.
3. **Main checkout is detached at `bf4bfde6e` (v0.30.9)**, not at `d9db17884` — its two target files still matched the intake md5s, so the mechanical patch applied (working-tree only).
4. **`.smoke/test-fence.sh` does not exist** in the repo (both files' docstrings reference it). Test fences were set via env: `ENSEMBLE_SELF_ENV=dev POSTGRES_DB=ensemble_dev_test_only`.
5. **Plan-open explore() — the ONE knowledge call — timed out at 300 s** and returned no stored experience; POK refused (system-default project). Briefs were built from source only.
6. **Residue (as the leader stated):** live `ensemble_promptver_test_%` count = **0** at intake — the `promptver-drop` lane had already dropped the class (disk free 76.42 GiB). This commission deleted nothing and re-swept nothing; the census stayed 0 → 0 through every test run (the single leak in evidence E was created deliberately by the injection, named by the new error, then dropped).
7. **Wider password census (REPORT ONLY — scope NOT expanded):** the `"ensemble_<dev>"` password default survives at ~20 other python sites — `tests/postgres/conftest.py:73`, `tests/helpers/checkpoint_prune_pg.py:35`, `tests/helpers/nestops_pg_fixtures.py:157`, `tests/integration/test_secrets_v1_basic.py:83`, `tests/postgres/test_report_delivery_recovery_pg.py:171`, `tests/postgres/test_pg_session_utc_frame_pg.py:62`, `tests/postgres/test_metrics_census_pg.py:78`, `tests/postgres/test_attestation_live_descendants_pg_lca.py:92`, `tests/postgres/test_inflight_flag_flip.py:94`, `tests/postgres/test_df4_provenance_closure.py:211`, `tests/postgres/test_premature_completion_regression.py:98`, `tests/postgres/test_premature_completion_edge_cases.py:95`, `tests/postgres/test_source_gc_lock_interleave_pg.py:29`, `tests/job_queue/test_defer_gate_post_settle_window.py:2198`, `tests/test_settings_api.py:89`, `tests/e2e/test_p2_8_list_instances_consumer_pin.py`; plus shell packs (`test/packs/*.sh`, `tests/helpers/soak_gate_pack_common.sh:135,196`, `tests/manual/maintenance_console_smoke.sh:36,42`) and `ensemble:ensemble_<dev>@` literals in 7 source files (`test/pg_skill_schema_check.py`, `test/packs/c2_pg_manager_unit_test.sh`, `test/packs/wanderer_completion_pg_test.sh`, `tests/postgres/test_report_delivery_recovery_pg.py`, `tests/unit/tools/test_dbpool_p2_immutability.py`, `tests/manual_test_pg_roundtrip.py`, `tests/e2e/test_p2_8_list_instances_consumer_pin.py`). The brief's "~12" undercounts; many `ensemble_dev` hits are DB-name references needing triage. Follow-up finding, untouched by this commission.
8. **KV reconcile (B3's note):** the sibling claim row `wt.claim.promptver-backport-b2` (trees: 8) describes b2's OWN tree set (ifg-guard-r2 … pok-gate-fallback) — it does not overlap b3's; no inconsistency, no source impact.

## The diff (files + line numbers)

```diff
diff --git a/tests/test_prompt_approval_service.py b/tests/test_prompt_approval_service.py
index b230be4b1..6b00e75ac 100644
--- a/tests/test_prompt_approval_service.py
+++ b/tests/test_prompt_approval_service.py
@@ -109,12 +109,23 @@ from daemon.services.prompt_version_service import (
 _PG_HOST = os.environ.get("PG_TEST_HOST", "127.0.0.1")
 _PG_PORT = int(os.environ.get("PG_TEST_PORT", "5432"))
 _PG_USER = os.environ.get("PG_TEST_USER", "ensemble")
-_PG_PASSWORD = os.environ.get("PG_TEST_PASSWORD", "ensemble_<dev>")
 _PG_MAINT_DB = os.environ.get("PG_TEST_MAINT_DB", "ensemble_dev")
 _PG_SCRATCH_PREFIX = "ensemble_promptver_test_"
 _PG_FORBIDDEN_DBS = frozenset({"ensemble_prod"})
 
 
+def _pg_test_password() -> str:
+    """PG_TEST_PASSWORD — required for the PG legs (no default literal)."""
+    pw = os.environ.get("PG_TEST_PASSWORD")
+    if not pw:
+        raise RuntimeError(
+            "PG_TEST_PASSWORD is not set — required to run the PostgreSQL "
+            "legs of this test module (export the password for PG_TEST_USER; "
+            "the SQLite legs run without it)"
+        )
+    return pw
+
+
 def _pg_admin_engine():
     """Maintenance engine (AUTOCOMMIT) for CREATE/DROP DATABASE.
 
@@ -133,7 +144,7 @@ def _pg_admin_engine():
     from sqlalchemy.exc import DBAPIError, OperationalError
 
     url = (
-        f"postgresql+psycopg://{_PG_USER}:{_PG_PASSWORD}"
+        f"postgresql+psycopg://{_PG_USER}:{_pg_test_password()}"
         f"@{_PG_HOST}:{_PG_PORT}/{_PG_MAINT_DB}"
     )
     engine = create_engine(
@@ -183,7 +194,7 @@ def _postgres_repo_engine():
     engine = None
     try:
         scratch_url = (
-            f"postgresql+psycopg://{_PG_USER}:{_PG_PASSWORD}"
+            f"postgresql+psycopg://{_PG_USER}:{_pg_test_password()}"
             f"@{_PG_HOST}:{_PG_PORT}/{scratch_db}"
         )
         engine = create_engine(scratch_url, pool_pre_ping=True)
@@ -192,21 +203,29 @@ def _postgres_repo_engine():
     finally:
         if engine is not None:
             engine.dispose()
-        # Tear the scratch DB down (best-effort).
+        # Tear the scratch DB down. The old `with create_engine(...)` was
+        # dead code — Engine is NOT a context manager (TypeError BEFORE the
+        # DROP, swallowed by `except Exception: pass`): every run leaked the
+        # scratch DB. A failure MUST surface and name the un-dropped DB.
+        teardown_admin = create_engine(
+            f"postgresql+psycopg://{_PG_USER}:{_pg_test_password()}"
+            f"@{_PG_HOST}:{_PG_PORT}/{_PG_MAINT_DB}",
+            isolation_level="AUTOCOMMIT",
+        )
         try:
-            with create_engine(
-                f"postgresql+psycopg://{_PG_USER}:{_PG_PASSWORD}"
-                f"@{_PG_HOST}:{_PG_PORT}/{_PG_MAINT_DB}",
-                isolation_level="AUTOCOMMIT",
-            ) as teardown_admin:
-                with teardown_admin.connect() as conn:
-                    conn.execute(text(
-                        f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
-                        f"WHERE datname = '{scratch_db}' AND pid <> pg_backend_pid()"
-                    ))
-                    conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch_db}"'))
-        except Exception:
-            pass
+            with teardown_admin.connect() as conn:
+                conn.execute(text(
+                    f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
+                    f"WHERE datname = '{scratch_db}' AND pid <> pg_backend_pid()"
+                ))
+                conn.execute(text(f'DROP DATABASE IF EXISTS "{scratch_db}"'))
+        except Exception as exc:
+            raise RuntimeError(
+                f"promptver scratch-DB teardown FAILED — database "
+                f"{scratch_db!r} was NOT dropped (leaked): {exc}"
+            ) from exc
+        finally:
+            teardown_admin.dispose()
 
 
 def _sqlite_repo_engine():
diff --git a/tests/test_prompt_version_resolution.py b/tests/test_prompt_version_resolution.py
index a11639bb0..e38e056b4 100644
--- a/tests/test_prompt_version_resolution.py
+++ b/tests/test_prompt_version_resolution.py
@@ -118,7 +118,6 @@ from daemon.repositories.prompt_version.repository import (
 _PG_HOST = os.environ.get("PG_TEST_HOST", "127.0.0.1")
 _PG_PORT = int(os.environ.get("PG_TEST_PORT", "5432"))
 _PG_USER = os.environ.get("PG_TEST_USER", "ensemble")
-_PG_PASSWORD = os.environ.get("PG_TEST_PASSWORD", "ensemble_<dev>")
 _PG_MAINT_DB = os.environ.get("PG_TEST_MAINT_DB", "ensemble_dev")
 _PG_SCRATCH_PREFIX = "ensemble_promptver_test_"
 
@@ -128,6 +127,18 @@ _PG_SCRATCH_PREFIX = "ensemble_promptver_test_"
 _PG_FORBIDDEN_DBS = frozenset({"ensemble_prod"})
 
 
+def _pg_test_password() -> str:
+    """PG_TEST_PASSWORD — required for the PG legs (no default literal)."""
+    pw = os.environ.get("PG_TEST_PASSWORD")
+    if not pw:
+        raise RuntimeError(
+            "PG_TEST_PASSWORD is not set — required to run the PostgreSQL "
+            "legs of this test module (export the password for PG_TEST_USER; "
+            "the SQLite legs run without it)"
+        )
+    return pw
+
+
 def _pg_admin_engine():
     """Maintenance engine (AUTOCOMMIT) for CREATE/DROP DATABASE.
 
@@ -148,7 +159,7 @@ def _pg_admin_engine():
     from sqlalchemy.exc import DBAPIError, OperationalError
 
     url = (
-        f"postgresql+psycopg://{_PG_USER}:{_PG_PASSWORD}"
+        f"postgresql+psycopg://{_PG_USER}:{_pg_test_password()}"
         f"@{_PG_HOST}:{_PG_PORT}/{_PG_MAINT_DB}"
     )
     engine = create_engine(url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
@@ -210,7 +221,7 @@ def _postgres_repo_engine() -> Iterator[tuple[Engine, str]]:
         with admin.connect() as conn:
             conn.execute(text(f'CREATE DATABASE "{scratch_db}"'))
         scratch_url = (
-            f"postgresql+psycopg://{_PG_USER}:{_PG_PASSWORD}"
+            f"postgresql+psycopg://{_PG_USER}:{_pg_test_password()}"
             f"@{_PG_HOST}:{_PG_PORT}/{scratch_db}"
         )
         engine = create_engine(scratch_url, pool_pre_ping=True)
```
