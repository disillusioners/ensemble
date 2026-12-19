HANDOFF_PATH = .agents/shared/planning/sonic-team/ari-room-seat-recovery/HANDOFF.md
# ABSOLUTE (inside the task worktree before the Close Gate): /home/nea/ensemble-src-wt-ari-room-seat/.agents/shared/planning/sonic-team/ari-room-seat-recovery/HANDOFF.md

Commission: board item `wi-e7a904a6` — "Ari Room seat lost for a LIVE Ari instance (room tools refuse not-a-member after the context compaction; no rejoin path)". Emperor ask (Discord 2026-12-19): "ask the team to fix this, ari instances still need inside the room even restart or upgrade". STAGE ONLY — no live promote.

Base: origin/latest `912fb4c5c6ad7404b4103d82e097caf6f811442d` (v0.32.96).
`origin/latest` MOVED mid-lane to `15666aa71245924d5d36fac8f15ac99ea27929e7` (pok-store-tooling lane landed and TOOK v0.32.97 — tag `be6b91f5f` pushed/immutable). The moved latest was merged in M4's branch (`ea6f6253b`) and the slot re-cut to **v0.32.98** (`d89da232d`).
Integration branch: `sonic/ari-room-stale-seat` · integration tip: `dff569807` · release tag: `v0.32.98` (annotated; pushed at land).
Module branches (all merged `--no-ff`, merge-order slots 1→4):
- M1 `sonic/ari-room-seat-m1-membership` @ `7267c30c3` → merge `bebe9cbb1` (slot 1)
- M2 `sonic/ari-room-seat-m2-context` @ `8de59bcad` → merge `62c7ca619` (slot 2)
- M3 `sonic/ari-room-seat-m3-tools` @ `50b548fe4` → merge `745a2e6d5` (slot 3)
- M4 `sonic/ari-room-seat-m4-release` @ `d89da232d` (original `969edbaf8`; conflict bounce → `ea6f6253b` origin/latest merge + `d89da232d` v0.32.98 re-cut) → merge `dff569807` (slot 4)
Conflict bounce (1): merging the moved `origin/latest` hit ONE conflict — `CHANGELOG.md` (version files auto-merged to the duplicate 0.32.97; `_tool_registry.py` auto-merged clean with both `pok_reslug` and `room_rejoin`). Bounced to M4; resolved in its own branch (pok `## [v0.32.97]` kept verbatim, our entry re-titled `## [v0.32.98]`, 5 version files re-cut to 0.32.98, stale `KNOWN_TOOL_NAMES` pin 282→283). I never hand-resolved a source conflict.
Foreign content disclosed: the moved `origin/latest` brings 41 pok-store-tooling (and prior) files into the branch history — not this lane's authorship. This lane's diff vs origin/latest is 21 files (listed below).

## Files touched across modules

**M1 `ari-seat-m1-membership`** (branch `7267c30c3`, merge `bebe9cbb1`) — 1,147 insertions / 5 files
- `daemon/repositories/room/models.py`
- `daemon/repositories/room/membership.py`
- `daemon/repositories/room/repository.py`
- `daemon/repositories/room/service.py`
- `tests/unit/repositories/test_room_rejoin_membership.py` (NEW, 34 nodes)

**M2 `ari-seat-m2-context`** (branch `8de59bcad`, merge `62c7ca619`)
- `daemon/services/joined_room_context.py`
- `tests/unit/services/test_ari_room_seat_recovery.py` (NEW, 9 nodes)
- `tests/unit/tools/test_instance_auto_join.py` (one fixture line only: `dead-1` seeded `completed` → `terminated`; node count unchanged)

**M3 `ari-seat-m3-tools`** (branch `50b548fe4`, merge `745a2e6d5`)
- `daemon/tools/room.py`
- `daemon/tools/_tool_registry.py`
- `tests/unit/tools/test_room_rejoin.py` (NEW, 20 nodes)
- `tests/unit/tools/test_module_level_inputs_c.py` (HOISTED classes += `RoomRejoinInput`; `TOOL_COUNTS["daemon.tools.room"] = 7`)
- `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (ONLY the `room` entry regenerated; +27 / −0 lines)
- `docs/guidelines/guideline-ari-room.md` (`room_rejoin` row + refusal-token note)

**M4 `ari-seat-m4-release`** (branch `d89da232d`, merge `dff569807`)
- `daemon/__init__.py`, `pyproject.toml`, `uv.lock` (one version line), `tests/test_api.py` (version assert) — 0.32.96 → 0.32.98
- `CHANGELOG.md` — `## [v0.32.98] — 2026-12-19` entry (above pok's verbatim `## [v0.32.97]`)
- `.agents/tester/PACKS.md` — appended `ari_room_seat_recovery_unit_test` registration block (row-leading-text anchor)
- `tests/unit/tools/test_pok_gate_tool_unit.py` — `KNOWN_TOOL_NAMES` count pin 282 → 283 (merged truth: base 281 + `pok_reslug` + `room_rejoin`)

## What changed

**A. Cause fix — reclaim liveness predicate.** `RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS = frozenset({"terminated", "error", "failed"})` + `is_reclaimable_instance_status(status)` (True for those or a missing instance row, `status is None`). A revivable `completed` instance (the between-turns state of a live Ari root — `instance_messaging.py` terminal-revival carve-out) is LIVE and is NOT reclaimed. `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` / `NON_TERMINAL_INSTANCE_STATUSES_FOR_ROOMS` are untouched (enum-partition pins). New `list_reclaimable_member_instance_ids` (membership → repository → service; ACTIVE non-owner rows only, one batched Instance query). `_reclaim_dead_members` now delegates the death decision to it, keeping its per-member try/except + warning.

**B. Rejoin / re-assert path.**
- `rejoin_room_member_in_session(session, *, room_id, instance_id, base_name=None, role="child", agent_id=None) -> (ChatRoomMember, bool)`: three-state upsert — existing ACTIVE row → `(row, False)`, no write, no event; existing LEFT row → `state=active`, `member_name` KEPT (the registry's UNIQUE spans LEFT rows so keeping it cannot collide), cursors KEPT, `agent_id` filled only if it was None, `joined_at` refreshed, ONE content-free `room_join` Event + registry observation in the caller's txn → `(row, True)`; no row → insert via the existing tier-4 name registry (local 8/12/16 short-id fallback when `base_name` is None) + same event → `(row, True)`. Never creates a room.
- `RoomRepository.rejoin_room(...)`: already-ACTIVE member short-circuits WITHOUT admission (a full room never refuses a member it already holds); otherwise validates through the SAME pinned `validate_room_join` (5 conjuncts — room exists/active, tree scope with the sentinel `ari` waiver, 16-active-member cap, room budget) and then runs the upsert in one transaction (IntegrityError → existing typed classifier).
- `RoomChatService.rejoin_room(...)`: takes the per-room lock, runs the repo call off-loop (`asyncio.to_thread`), broadcasts the content-free `room_joined` lifecycle notification ONLY when `rejoined is True`. Docstring records the fixed lock order (`SYSTEM_ROOM_LOCK_KEY` if the caller holds it, BEFORE the per-room lock; never re-acquire the non-reentrant lock).
- **D5 pin preserved:** `restore_eligibility` is unchanged (LEFT → `eligible False, reason "member_left"`). Explicit rejoin is a DISTINCT, deliberate decision gated by `validate_room_join`; the reasoning is recorded in the module and function docstrings (tests pin both: `test_left_member_is_not_restore_eligible`, `test_rejoin_is_the_distinct_path_back`).
- **Turn-start re-assert:** `_reassert_ari_system_room_seat` called at the start of `build_joined_room_context_message` after the room-service guard, ONLY when the instance row's `agent_id` is in `ARI_ROOM_JOIN_AGENT_IDS` and `resolve_auto_join_enabled()`. Reads the instance row via `SQLModelInstanceRepository(engine=room_service._repo._engine)` (off-loop), resolves the ONE global system room via `find_active_system_room_by_kind` (never creates a room; None → skip), gets the tree root (None → skip), calls `room_service.rejoin_room(...)`; on `RoomJoinMemberCapError` → `_reclaim_dead_members` then retry ONCE; any other `RoomJoinError`/`Exception` is logged, NEVER raised. The per-turn block rebuild covers restart/upgrade AND compaction boundaries.
- **`room_rejoin` verb (7th room tool):** `room_rejoin(room_id: str | None = None)` with module-level `RoomRejoinInput`; `_gate("room_rejoin", ...)` FIRST logic; service guard; `_resolve_default_room_id` (omitted `room_id` resolves the Ari system room for Ari callers only, otherwise refused `default-room-not-available`); `_tree_root_id` via `asyncio.to_thread`; `room_service.rejoin_room(...)`; JSON envelope `{room_id, member_name, state: "active", rejoined: bool}`. Typed refusals: `room-not-found`, `room-closed`, NEW `cross-tree`, NEW `member-cap`, `room-cap`, `not-a-member`; exactly ONE `_internal_error_refusal("room_rejoin")`. `ROOM_TOOLS`/`CATEGORY_DOC`/module docstring/`_full_doc_`/`DYNAMIC_TOOL_NAMES` + `KNOWN_TOOL_NAMES` updated; `module_level_inputs_c_base.json` room payload regenerated.

**C. Prompt-side seat-lost signal.** For an Ari instance that is NOT an active member of an existing global system room (LEFT row OR no row at all), the builder emits a `[TEAM ROOM]`-family seat-lost section under the SAME stable id `joined_room:{instance_id}` (same `context_kind=joined_room`, source `joined_room` — `add_messages` supersedes the stale roster in place). It states the seat is LOST / NOT an active member (distinguishing membership `left` from no-row), says the roster in earlier turns is STALE, and names the recovery verb `room_rejoin` ("omit room_id to target the Ari room"). Appended to other room sections or emitted alone; the roster still renders `active_only=True` so it never presents a left row as active. `None` still returned when neither applies. `ROOM_GUIDELINES_TEXT` untouched (pinned).

**D. Tests / release.** 63 new test nodes in three NEW files (+ the reclaim fixture line + 3 pin-file updates); mutation-meaningful legs listed in How to verify. CHANGELOG `## [v0.32.98] — 2026-12-19`; PACKS.md registration `ari_room_seat_recovery_unit_test`; v0.32.98 slot cut (stage-only, no promote, NO schema migration, migration delta 0).

## What is UNTESTED

- **Postgres driver path:** all new room-membership/rejoin tests ran on file-backed SQLite only (the room harness); the batched `Instance` id/status read, the PK lookup, and the IntegrityError classifier were NOT executed on PG (SQLModel standard SELECTs, no dialect-specific SQL introduced).
- **No live daemon / boot / E2E:** the staged v0.32.98 binary is NOT booted by this lane; no livez/readyz leg; no real Ari-turn check that `room_post` succeeds after the re-assert; the `room_joined` SSE/lifecycle broadcast is asserted at the service seam only (not observed on a live SSE channel); no process-level restart/promote/compaction simulation (the restart boundary is a seeded LEFT row + builder call).
- **Integration seam NOT covered by a single test:** `room_rejoin` (tool verb) → REAL `RoomChatService.rejoin_room` → DB is NOT driven in one test — the tool tests stub the service, and the repo/service tests exercise the real service directly. The two sides agree on the frozen signature by contract, but the composed path is a stated seam gap.
- **Release-lane collision state:** the `test_pok_gate_tool_unit.py` count pin (283) is verified at the merged tip (`87 passed`), not on the release branch alone (a branch carrying only one of `pok_reslug`/`room_rejoin` reads 282 — expected).
- **Cap-refusal leg** (`RoomJoinMemberCapError` → reclaim → retry once) is unit-tested with 16 live seeded rows; not exercised against a genuinely full live room.
- **PACKS.md registered pack not RUN as a pack:** `ari_room_seat_recovery_unit_test` node counts are unmeasured and the pack has not been run by the tester — its three files passed inside the merged-tip runs below but the pack row says "pending tester node-count measure and run at gate".
- **Inherited base reds NOT fixed** (reproduced on the untouched base `912fb4c5c`, outside scope): see Known risks.

## Known risks

- **Inherited pre-existing reds (confirmed at untouched base 912fb4c5c; none caused by this lane; anomalies logged by the coders — `080c832d`, `05d0cc42`, `fe841ecf`):**
  1. `tests/unit/tools/test_instance_auto_join.py::test_spawn_site_enumeration` — stale `daemon/manager.py` line pin (expects 12620/12701/12861; actual 12639/12720/12880; drift pre-dates the lane). This makes the `group_chat_room_a1b_router_service_tool_pins_unit_test` pack's pytest leg FAIL on the merged tree until the pin is re-derived by its owner.
  2. `tests/unit/services/test_context_module_split.py::test_context_messages_is_under_3000_lines` — `context_messages.py` is 3370 lines at base.
  3. `tests/unit/tools/test_module_level_inputs_b.py::test_second_build_payloads_match_base_fixture` — cohort-b fixture drift at base.
- **Legacy per-tree reconcile carry still treats `completed` as terminal** (`_reconcile_legacy_per_tree_ari_rooms` skip reason `terminal-instance` — pinned by `tests/unit/repositories/test_room_system_room_global.py`, deliberately NOT changed). Backstopped for the global room by the turn-start re-assert (a live Ari not active in the global room is re-joined), but a legacy-room `completed` Ari is not carried by the reconcile itself.
- **`rejoin_room` already-active fast path skips admission validation by design** (idempotency; a full room never refuses a member it holds; an ACTIVE member from a foreign tree gets an idempotent success). Flagged by M1 for the reviewer.
- **`room_rejoin` is admit-or-reactivate:** when the caller has no row it inserts a new one through the registry under the SAME `validate_room_join` (cap/tree-scope/room-active) gate — not reactivate-only.
- **Per-turn cost:** every Ari turn start adds 1 indexed instance PK read + up to 2 `find_active_system_room_by_kind` lookups + 1 `get_member` (all off-loop); an active seat short-circuits with no write. `resolve_auto_join_enabled()` OFF disables the re-assert (the seat-lost block still renders).
- **Prompt artifacts not updated:** `agents/ari/tools_note.md` / `workflow.md` are DB-versioned, prompt-sealed artifacts (human-approval lane) and do NOT name `room_rejoin`; the verb is discovered via the tool list / `tool_help` and the seat-lost block. A prompt lane may add it.
- **New refusal tokens** `cross-tree` and `member-cap` are new room-surface vocabulary (documented in the guideline row; no prior consumer pinned them).
- **origin/latest moved mid-lane** (v0.32.97 taken by pok-store-tooling): resolved by M4's merge + slot re-cut to v0.32.98; another concurrent lane could still take v0.32.98 before the tag is pushed — the tag is cut/pushed at land time and never re-cut. `uv.lock` hand-edited one version line (no `uv sync`) per precedent.
- **Module-level fixture rewrite:** `module_level_inputs_c_base.json` was re-serialized whole (json.dumps indent=2 reproduces base byte-for-byte; diff is +27/−0, room entry only).
- **New names are imported from their defining modules** (`daemon.repositories.room.models` / `membership` / `repository` / `service`); `daemon/repositories/room/__init__.py` was NOT edited (outside the module fence) and does not re-export them.

## How to verify

On the merged tip (`dff569807` / tag `v0.32.98`), from a clean worktree at the tag (e.g. the stage tree `/home/nea/ensemble-src-wt-stage-v0.32.98`):

```
cd /home/nea/ensemble-src-wt-stage-v0.32.98
git rev-parse HEAD                                    # == v0.32.98^{commit}
grep -n '^version' pyproject.toml                     # 0.32.98
grep -n '__version__' daemon/__init__.py              # 0.32.98
git ls-remote --tags origin 'refs/tags/v0.32.98*'     # annotated object + ^{} peeled (both)
ls /home/nea/agents-ensemble/releases/v0.32.98/manifest.json   # version/binary_version == 0.32.98

env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD \
  /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:randomly -q --tb=short \
  tests/unit/repositories/test_room_rejoin_membership.py tests/unit/repositories/test_room_membership.py \
  tests/unit/repositories/test_room_models_and_migration.py tests/unit/repositories/test_room_system_room_global.py \
  tests/unit/services/test_ari_room_seat_recovery.py tests/unit/services/test_joined_room_context.py
# observed at merged tip dff569807: 185 passed

env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD \
  /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:randomly -q --tb=short \
  tests/unit/tools/test_room_rejoin.py tests/unit/tools/test_room_registration.py tests/unit/tools/test_module_level_inputs_c.py \
  tests/unit/tools/test_room_tools.py tests/unit/tools/test_room_default_system_room.py tests/unit/tools/test_room_working_tags.py \
  tests/unit/tools/test_room_close.py tests/unit/tools/test_frozen_tool_name_discovery.py tests/unit/tools/test_pok_gate_tool_unit.py \
  tests/test_api.py::test_health_check tests/unit/tools/test_instance_auto_join.py
# observed at merged tip dff569807: 253 passed, 1 failed — the sole failure is the inherited base red
# test_spawn_site_enumeration (see Known risks); re-run `-k "not test_spawn_site_enumeration"` to see 253 green.
```

What to look for (the deliverables):
- **(A) reclaim liveness** — `tests/unit/services/test_ari_room_seat_recovery.py::test_reclaim_keeps_a_live_completed_ari_and_drops_the_dead`, `::test_auto_join_reclaim_no_longer_sweeps_a_live_completed_ari`; `test_room_rejoin_membership.py::TestReclaimableStatusPredicate` (`completed` is live; `terminated/error/failed`/missing-row reclaimable; enum partitions unchanged); `TestListReclaimableMemberInstanceIds` (owner excluded, left rows excluded).
- **(B) rejoin / re-assert** — `test_restart_boundary_reasserts_the_lost_seat_idempotently`, `test_full_room_refuses_the_reassert_without_crashing`, `test_reassert_fault_never_breaks_the_turn`; `test_room_rejoin_membership.py` (`TestRejoinIdempotentWhenActive`, `TestRejoinLeftReactivation`, `TestRejoinInsertIfAbsent`, `TestRejoinAdmissionRefusals`, `TestRejoinCapBoundary`), `TestRestoreEligibilityPinUnchanged`; `test_room_rejoin.py` (verb + registry + schema + refusals + envelope).
- **(C) seat-lost signal** — `test_seat_lost_block_for_a_left_row`, `test_seat_lost_block_for_a_missing_row`, `test_an_active_member_gets_the_normal_block_not_the_seat_lost_signal`, `test_a_left_ari_row_never_yields_no_block`.
- **(D) mutation meaning** — (i) revert the reclaim predicate to include `completed` ⇒ the reclaim legs RED; (ii) make the builder return `None` for a left Ari row (the old stale-roster behavior) ⇒ `test_seat_lost_block_for_a_left_row` / `test_a_left_ari_row_never_yields_no_block` RED; (iii) drop `room_rejoin` from `ROOM_TOOLS` or either registry list ⇒ `test_room_registration.py` / `test_room_rejoin.py` registry legs RED; (iv) drop `room_rejoin` from `KNOWN_TOOL_NAMES` ⇒ `test_pok_gate_tool_unit.py` count pin (283) and the frozen-discovery drift pin RED; (v) drop a `validate_room_join` conjunct in `rejoin_room` ⇒ `TestRejoinAdmissionRefusals` / `TestRejoinCapBoundary` RED.
- **Grep checks:** `grep -n "room_rejoin" daemon/tools/_tool_registry.py` (both lists), `grep -n "RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS\|is_reclaimable_instance_status" daemon/repositories/room/models.py`, `grep -n "room_rejoin" daemon/services/joined_room_context.py` (seat-lost text), `grep -n "rejoin_room" daemon/repositories/room/service.py`.

Stage receipts / tag refs / sidecar provenance fields (git_head, git_dirty, artifact_sha256, build_at, build_tool, FE manifest sha, rollback_safe source) were recorded in the final report to sonic-leader AFTER the push/tag/stage (this handoff was committed before the push).

## Bash-raises used

none — every command stayed under the default 600 s cap (longest: 189.8 s pytest batch). No `ENSEMBLE_UPGRADE_LIVE=1` promote raise consumed; the stage used the documented stage-only live-target guard flag, never promote. No background `proc` needed for the test gates; the stage build runs as background `proc` under the same cap.

## Complexity self-assessment

**medium** — the plan-open verdict. Four bounded modules with disjoint files and a frozen API contract: (1) membership/repository/service rejoin + dead predicate; (2) the joined-room context seam (reclaim rewire, turn-start re-assert, seat-lost block); (3) the 7th room verb + registry + input-schema fixture regeneration + pins; (4) version slot cut + CHANGELOG + PACKS registration. No schema migration, no new subsystem, no new table. The one shared-file collision (the moved origin/latest taking v0.32.97) bounced once to the owning coder and settled in one turn; zero source-conflict hand-resolutions by the developer. No handover was raised and no override applies.
