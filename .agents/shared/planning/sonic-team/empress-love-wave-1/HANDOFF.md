# HANDOFF — Empress_Love wave 1 (Part 1 flag surface + Part 2 ari context block)

Branch `feature/empress-love` · base `ef51adebb9cda908e322f1fb7f4025880d8b2d41` ·
feature commits `b723c2e36` (Part 1) + `0700c2068` (Part 2) · NO push, NO tag, NO promote ·
plan of record `.agents/shared/planning/empress-love/plan.md` (Rev-3) ·
integrator: adaptive-developer · complexity verdict: **medium**.

## Files touched across modules

**Module 1 — `empress-love-flag-surface` (commit `b723c2e36`)**
- NEW `daemon/services/empress_love.py`
- NEW `tests/unit/services/test_empress_love_flag.py`
- NEW `tests/unit/routers/test_settings_empress_auth_off.py`
- EDIT `daemon/services/settings_service.py` (one `MANAGED_KEYS` entry)
- EDIT `daemon/tools/settings_tools.py` (operator-only refusals in `settings_set` / `settings_clear`)
- EDIT `daemon/routers/schemas.py` (`EmpressLoveStatus` + the `empress_love` field + docstring re-scope)
- EDIT `daemon/routers/settings.py` (GET field; auth-off ARM refusal on `PUT /daemon/{key}`)
- EDIT `daemon/services/system_locked_settings.py` (doc-only count + enumeration)
- EDIT `daemon/api.py` (two lifespan hunks: boot re-verify; runtime service bind)
- EDIT `tests/conftest.py` (`"Empress_Love"` in `_TRACKED_ENV_EXACT`)
- EDIT `tests/unit/tools/test_settings_tools.py`
- EDIT `tests/unit/routers/test_ari_managing_empyrea.py`
- EDIT `tests/unit/services/test_system_locked_settings_unit.py`

**Module 2 — `empress-love-context-block` (commit `0700c2068`)**
- NEW `daemon/services/empress_love_context.py`
- NEW `tests/unit/services/test_empress_love_context_block.py`
- NEW `tests/unit/test_persistence_context_kind_empress_love.py`
- EDIT `daemon/services/context_block.py` — **added by the integrator** (the canonical stable-id table row; the plan's file list omitted it)
- EDIT `daemon/services/context_messages.py` (the seam at the refresh branch + the TOP-LEVEL turn-1 site)
- EDIT `daemon/services/instance_messaging.py` — **added by the integrator** (the AM-22 consumer write site; the plan's file list omitted it)
- EDIT `daemon/persistence.py` (one string in the function-local `_CONTEXT_KINDS`)
- EDIT `tests/integration/test_lcancheck_family_separation.py` — **added by the integrator** (the exact-set kinds pin)

## What changed

- **A new managed key** `empress_love.enabled` (DB/ENV-ONLY, `config_path=None`, `default=False`, `requires_restart=False`) bound to the EXACT mixed-case env var `Empress_Love`. Ladder DB > env > default; the env tier is read verbatim (no `EMPRESS_LOVE` alias); bool coercion is strict (`"true"`/`"false"`/`0`/`1` only — `"1"`/`"yes"` are skipped ⇒ OFF).
- **A new flag service** (`daemon/services/empress_love.py`): per-consult read from an in-process L5 cache; invalidated by the settings write path (`register_override_changed_callback`); `reverify_at_boot()` bypasses the cache and sources the boot-apply's published resolution record; fail-closed — an unresolvable state is OFF with ONE content-free `switch_unreadable` row per failure episode; no boot seed (the module never writes the DB tier).
- **Operator-only fences.** The agent `settings_set` / `settings_clear` tools refuse the key BEFORE the service is resolved (`ERROR: REFUSED [EMPRESS_LOVE_OPERATOR_ONLY]`) — the DB settings tier is agent-writable, so this refusal is the trust boundary (ari AND leader). `PUT /daemon/empress_love.enabled` refuses an ARM with 403 `EMPRESS_LOVE_AUTH_OFF_REFUSED` when `auth_config` is absent; DISARM (`value=false`) and DELETE stay allowed.
- **An additive read-only GET field**: `empress_love: {enabled, source}` on `GET /api/settings/ari-managing-empyrea` (declared in `AriManagingEmpyreaResponse`, so it is not stripped).
- **Boot wiring**: `await empress_love.reverify_at_boot()` immediately after `apply_db_settings_overrides(...)` (the boot site has NO manager/engine — the runtime service is wired much later); `empress_love.bind_settings_service(_boot_settings_service)` beside `set_settings_service(...)` so the write path invalidates the cache.
- **The data-driven policy text** lives in `empress_love.py` (`POLICY_BLOCKS` + `render_on_text()` / `render_off_text()`), rendered from the policy constants. Measured: **ON body 1135 bytes, wrapped 1167 bytes, OFF body 83 bytes** (the plan's 1,204/1,236 figure was measured on a different copy of the text and is superseded). The integrator verified the rendered ON text is byte-for-byte the commission's literal.
- **A daemon-injected `[SYSTEM CONTEXT: Empress_Love]` block for ari only** (`daemon/services/empress_love_context.py`): gated on `agent_meta.id == "ari"`; the stable id `empress_love:{instance_id}` is minted through the canonical `_stable_id_for` table (`context_block.py:117/:274/:288`); ON ⇒ the ON block on every assembly (same bytes, same id ⇒ supersedes in place); OFF/unreadable ⇒ no block, EXCEPT the one-line OFF supersede when the instance marker `empress_love_block_state == "on"` — exactly once.
- **The AM-22 delivery-state marker** `empress_love_block_state` ("on"/"off") is written by the CONSUMER (`instance_messaging.py:5959-5986`, inside `if not is_retry:`, after the assemble call and only once the persistent half is confirmed to carry the block) — the builder never writes it. It is a DELIVERY state, never an authorization input.
- **Reachability fix**: the turn-1 seam call sits at the TOP LEVEL of the turn-1 path (`context_messages.py:3203-3216`, outside the `is_system_default` / else project branches) so ari — UNSCOPED, therefore default-project — receives the block on turn 1; the refresh branch keeps its call (that path returns early). Exactly one block per assembly.
- `"empress_love"` added to the function-local `_CONTEXT_KINDS` in `daemon/persistence.py` — **explicitly NOT load-bearing** (the set omits `pok` and the memoir kinds; the block is rebuilt on demand, like the POK block).
- **One pre-existing red CLOSED**: `tests/integration/test_lcancheck_family_separation.py::…::test_stable_id_supported_kinds_are_exactly_five` was red at the clean tip (the ValueError enumerated `supersession_note`; the pin did not) — the pin now lists 9 kinds and is GREEN.

## What is UNTESTED

- **No live-daemon boot.** The two `daemon/api.py` hunks were verified by import + code reading only. The claim that `get_last_applied_resolution()` is populated at the boot call site is READ-DERIVED, not executed.
- **The end-to-end consumer path is untested.** Only the contract between the two halves is proven (seam build ⇒ `empress_love_block_state_in` ⇒ on/off/None); the real `instance_messaging` dispatch writing the marker is NOT driven end-to-end.
- **The marker write on a real engine/thread is untested** — tests use a local SQLite `SettingsService`; the Postgres path and the writer-thread `updated_by` subject resolution are not exercised.
- **The production `db_offload` binding (the daemon loop) is untested** — tests re-bind per test.
- **The OFF-supersede "exactly once"** is proven at the seam+helper level only; a real marker write followed by a later OFF assembly is not driven end-to-end.
- **The placeholder is a strict xfail** (`test_no_authorized_bullet_names_a_refused_verb`): the Part 3 / 3b / 3c gates do NOT exist in this wave, so each AUTHORIZED bullet's named tool is NOT yet backed by a live path. Wave 2 un-xfails it.
- **No live-daemon observation that ari actually receives the block in a real conversation** — the seam is proven at the assembler level with a harness.
- **The flag's DB tier** is exercised only against a local SQLite service; the production binding path (`bind_settings_service` at boot) is not integration-tested.

## Known risks

- **The ON text advertises authorizations that do not exist yet** (promote without a nonce echo; change an allow-listed env key + restart; read the futurer sweep). Those land in waves 3 / 3b / 3c and §9.1 (the Emperor's ratification) is still outstanding. Until then the block promises capabilities the daemon does not honour — the flag must stay OFF.
- **The unreadable state is deliberately NOT cached** (a failed resolve is retried on the next consult, so a transient DB fault cannot pin the flag OFF for the process life). A persistent DB fault means one DB read per consult; the log latch keeps it to one row per episode.
- **The window between the boot re-verify and the runtime service binding reports source `unreadable`** (fail-closed), not `default` — a GET in that window shows `unreadable`.
- **`_read_row_subject()` reaches into `SettingsService._engine` (private)** for the best-effort `updated_by`; a CLEAR deletes the row, so a disarm logs `subject=override-write`.
- **Two stale pins remain for the wave-2/3 integrator**: (a) `tests/test_settings_resolution.py::TestManagedKeysConsistency::test_every_entry_is_consistent` — pre-existing red (red at the clean tip with `46 == 45`; now `47 == 45`), and its exact key-SET pin does not carry `empress_love.enabled`; (b) `tests/unit/test_frontend_lane_agents_fence.py::…::test_lane_diff_touches_no_agents_path` — a FRONTEND-lane fence whose `LANE_BASE` (`4bf02c12`) predates this lane's own wave-0 `agents/` writes (116 `agents/` paths in `4bf02c12..ef51adebb` and 116 in `4bf02c12..0700c2068` — identical; this wave touches 0 `agents/` paths ⇒ the verdict is unchanged by this wave). Re-scoping `LANE_BASE` is a lane-owner call.
- **Name/assertion drift left in place**: the lock-set test is still named `..._the_fourteen_disk_watchdog_keys` while the set holds 15 (the docstring now states 15/15 correctly). Renaming is out of scope.
- **The `_stable_id_for` ValueError enumeration still omits `joined_room`** although that kind is supported — pre-existing inconsistency, left alone.
- **The delivery-state marker lives in `instance_metadata`**; it is a delivery state only — a future reader could mistake it for an authorization input (the code comments say so at the write site).
- **Code-only on the branch**: no push, no tag, no release cut, no promote (per the commission's fences). The wave is not a release.

## How to verify

```
cd /home/nea/ensemble-src-wt-empress-love
git log --oneline ef51adebb..HEAD
git status --porcelain
git status --porcelain --ignored | grep -c '\.pytest-scratch'
env -u Empress_Love -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_RAM_GUARD=0 ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_PYTEST_SCRATCH_ROOT=/home/nea/ensemble-scratch/pytest-empress-love /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:cacheprovider -q -rfE tests/unit/services/test_empress_love_flag.py tests/unit/services/test_empress_love_context_block.py tests/unit/test_persistence_context_kind_empress_love.py tests/unit/routers/test_settings_empress_auth_off.py tests/unit/routers/test_ari_managing_empyrea.py tests/unit/test_ari_managing_empyrea_token_purity.py tests/unit/tools/test_settings_tools.py tests/unit/tools/test_system_tools.py tests/unit/services/test_system_locked_settings_unit.py tests/unit/test_router_scope_manifest.py tests/unit/test_frontend_lane_agents_fence.py tests/unit/agents/test_futurer_agent.py tests/unit/agents/test_ba_agent.py tests/unit/agents/test_front_door_resolved_surface.py tests/unit/test_context_messages.py tests/integration/test_lcancheck_family_separation.py tests/test_daemon_settings_api.py tests/test_settings_resolution.py
```
Expected at the tip: **2 failed, 535 passed, 1 skipped, 1 xfailed** — the two failures are the pre-existing reds named above (net-new reds = 0 against `base-red-ids.txt` ∪ the pre-edit reds measured at the clean tip).

Spot checks (grep the landed tree):
`grep -n empress_love daemon/services/context_block.py` (table row :117, branch :274, enumeration :288) ·
`grep -n EMPRESS_LOVE_OPERATOR_ONLY daemon/tools/settings_tools.py` ·
`grep -n EMPRESS_LOVE_AUTH_OFF_REFUSED daemon/routers/settings.py` ·
`grep -n empress_love daemon/persistence.py` (the `_CONTEXT_KINDS` string) ·
`grep -n empress_love_block_state daemon/services/instance_messaging.py` (the consumer write site).

Import proof: `/home/nea/ensemble-src/.venv/bin/python -c "import daemon; print(daemon.__file__)"` must print a path under `/home/nea/ensemble-src-wt-empress-love/`.

## Bash-raises used

none — every command stayed inside the default ≤600 s budget; the longest was the 18-file verification run at ~34 s.

## Complexity self-assessment

**medium** (the verdict as issued before dispatch; not softened). Rationale: ~21 files but every edit is small, additive and precedented in-tree (the L5 kill-switch cache, the POK block seam, the AM-22 consumer hunk, the managed-key registry); no behavior change on existing paths while the flag is OFF; the load-bearing hazards were measured before dispatch and are listed above.

Plan-premise corrections folded into the work (evidence in the module reports):
1. The locked-key count is **15**, not 14 — the live `SYSTEM_LOCKED_KEYS` and the test's `LOCKED` hand-list hold 15 entries (`limits.disk_watchdog_stage_tree_repo` included); only the test NAME says "fourteen". The docstring now states 47 managed / 15 locked and enumerates all 15.
2. The plan's file list omitted two required files: `daemon/services/instance_messaging.py` (the AM-22 consumer write site) and `daemon/services/context_block.py` (the canonical stable-id table) — plus the exact-set kinds pin. Added by the integrator.
3. The plan's Part 2 call sites (the two POK sites) are PROJECT-gated and cannot reach the UNSCOPED ari on turn 1; the turn-1 seam call was moved to the top level of the turn-1 path.
4. Two pre-existing reds outside the recorded base set (the `test_settings_resolution` census pin and the frontend-lane fence) plus a third that this wave CLOSED (the lcancheck kinds pin).
