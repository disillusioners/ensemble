HANDOFF_PATH = .agents/shared/planning/sonic-team/ari-room-seat-recovery/HANDOFF.md
# RE-DISPATCH #1 (amended HANDOFF-v2). ABSOLUTE while the task worktree lives:
# /home/nea/ensemble-src-wt-ari-room-seat-r1/.agents/shared/planning/sonic-team/ari-room-seat-recovery/HANDOFF.md

Commission: board item `wi-e7a904a6` — Ari Room seat lost for a LIVE Ari instance. STAGE ONLY — no live promote.
One fix attempt (RE-DISPATCH #1, max-1) on the v0.32.98 tip `e52046513`: `REVIEW: NEEDS-REVISION` (reviewer 9481ecee, 3 blocking items + non-blocking) and `TEST: PASS` (tester d2e3dd58, 67 nodes = 34+9+24).
Base for this fix round: origin/latest `a52485e5b83d48cc610845a1901fc899805ed773` (skill-store-consolidation landed on top of `e52046513`; v0.32.98 kept, NO v0.32.99 tag existed — verified free at plan-open and at cut).
Integration branch: `sonic/ari-room-seat-r1` · integration tip: `1ef185c59` · release tag: `v0.32.99` (annotated; pushed at land before the stage).
Module branches (all merged `--no-ff`, slots 1→4):
- F1 `sonic/ari-seat-r1-core` @ `88a1e39c0` → merge `478867f60` (slot 1)
- F2 `sonic/ari-seat-r1-context` @ `4f93ffef4` → merge `c0ee347a5` (slot 2)
- F3 `sonic/ari-seat-r1-tools` @ `ce674a11e` → merge `2376132d7` (slot 3)
- F4 `sonic/ari-seat-r1-release` @ `fde02c753` → merge `1ef185c59` (slot 4)
No conflict; no handover; no override. v0.32.98's tag is pushed/immutable (never re-cut) and its stage tree is superseded-staged (G3 protected, ceremony-lane owned — reported `wt-refuse: guard=G3`, untouched).

## Files touched across modules

**F1 `ari-seat-r1-core`** (`88a1e39c0`, merge `478867f60`)
- `daemon/repositories/room/models.py` (rationale comment/docstring ONLY — no value/behaviour change)
- `daemon/repositories/room/membership.py` (`RoomJoinNotAMemberError`, `rejoin_room_member_in_session(..., allow_insert=False)`, `ROOM_IDLE_SEAT_STALE_SECONDS=6*3600`, `select_stalest_idle_seat_id`)
- `daemon/repositories/room/repository.py` (`rejoin_room(..., allow_insert=False)` + no-row refusal order; `evict_stale_idle_seat`)
- `daemon/repositories/room/service.py` (`rejoin_room(..., allow_insert)`; `evict_stale_idle_seat` under per-room lock)
- `tests/unit/repositories/test_room_rejoin_membership.py` (34 → **50** nodes; adapted 4 admission tests to LEFT-row callers; `TestZombieIdleSeatEviction`; no-row refusal tests)

**F2 `ari-seat-r1-context`** (`4f93ffef4`, merge `c0ee347a5`)
- `daemon/services/joined_room_context.py` (`_reassert_ari_system_room_seat(..., caller_row=None)` → `allow_insert=True`, cap chain reclaim→retry→evict→retry; `_ari_seat_lost_section` escapes the whole `why`; builder passes its `caller_row` — ONE instance-row read/turn)
- `tests/unit/services/test_ari_room_seat_recovery.py` (9 → **11** nodes; corrected liveness rationale; new `test_full_room_of_stale_idle_seats_lets_the_live_ari_regain_a_seat` + `test_seat_lost_why_is_escaped`; the fresh-idle full-room refusal test kept)

**F3 `ari-seat-r1-tools`** (`ce674a11e`, merge `2376132d7`)
- `daemon/tools/room.py` (`MemberNameCollisionError` arm BEFORE `RoomJoinError` → new token `member-name-collision`; accurate base arm (`RoomJoinNotAMemberError` via the base family) + cap text; module docstring + `_full_doc_` aligned)
- `docs/guidelines/guideline-ari-room.md` (`room_rejoin` bullet + §6 token inventory aligned)
- `tests/unit/tools/test_room_rejoin.py` (24 → **28** nodes; collision token; `TestComposedRealService`: no-row refusal through the REAL `RoomChatService` + SQLite, happy LEFT-row rejoin + idempotent second call, collision token leg)

**F4 `ari-seat-r1-release`** (`fde02c753`, merge `1ef185c59`)
- `daemon/__init__.py`, `pyproject.toml`, `uv.lock` (root `ensemble` editable entry only), `tests/test_api.py` — 0.32.98 → **0.32.99**
- `CHANGELOG.md` — `## [v0.32.99] — 2026-12-19` (RE-DISPATCH #1) + in-place corrections to the `## [v0.32.98]` entry
- `.agents/tester/PACKS.md` — `ari-room-seat-recovery-20261219` block: tag v0.32.99; test_room_registration.py marked unchanged/count-driven; 67-node v0.32.98 baseline + pending fresh-tester re-measure

## What changed

1. **`room_rejoin` no longer mints a membership for a no-row caller (blocking #1).** New typed `RoomJoinNotAMemberError(RoomJoinError)`; `RoomRepository.rejoin_room` reads room + member row FIRST: absent/closed room → the existing typed errors; ACTIVE row → unchanged idempotent `rejoined: False` (no validate/write); **no row and `allow_insert=False` (the verb path) → `RoomJoinNotAMemberError` BEFORE admission** (not-a-member regardless of cap/tree); LEFT row or allowed insert → the SAME `validate_room_join` (5 conjuncts) then the three-state upsert. The no-row INSERT now exists ONLY behind the internal `allow_insert=True` opt-in used by `_reassert_ari_system_room_seat` (missing-row live-Ari backstop; spawn auto-join insertion unchanged). The verb catches `MemberNameCollisionError` BEFORE `RoomJoinError` → new token `member-name-collision` (never mis-reported `not-a-member`); the base `RoomJoinError` arm covers the real service's `RoomJoinNotAMemberError` + remaining base family → `not-a-member`. Docs aligned: `room.py` module docstring + `_full_doc_`, `guideline-ari-room.md`, `CHANGELOG`, `PACKS.md`.
2. **Reclaim liveness rationale corrected (blocking #2).** The false "terminated/error/failed are not revivable" claim is gone from `models.py` comments/docstrings, the test docstring, CHANGELOG and this handoff: `instance_messaging.py` revives ALL FOUR terminal statuses (`is_terminal_revival` = completed/terminated/error/failed → RUNNING). The true ground: `completed` is the between-turns resting state of a live Ari root and stays LIVE for seats; `RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS = {terminated, error, failed}` (+ missing instance row) is a seat-economics choice for the non-completed terminal exit states, backstopped by the turn-start re-assert. **BEHAVIOUR UNCHANGED** (`RECLAIMABLE` set, `is_reclaimable_instance_status`, enum partitions, D5 `restore_eligibility` all untouched/pinned).
3. **Zombie `idle` seats: explicit remedy at the cap (blocking #3).** Live-DB fact 2026-12-19: the global Ari room `70212319-32b5-4562-9ce4-de16f96805d7` held 4 long-`idle` child seats. `_reassert_ari_system_room_seat` cap chain (bounded): `RoomJoinMemberCapError` → `_reclaim_dead_members` → retry → still cap → `evict_stale_idle_seat(room_id, exclude_instance_id=caller)` → retry once ONLY when a seat was evicted → log + swallow if still refused. Rule: the SINGLE stalest ACTIVE non-owner seat whose instance EXISTS with status `idle` and a parseable staleness timestamp (`updated_at` else `created_at`) older than **6 h** (`ROOM_IDLE_SEAT_STALE_SECONDS = 6*3600`) is evicted via `leave_room` (ONE content-free `room_leave` event). NEVER eligible: freshly spawned/updated instances (recent timestamp), `running`/`waiting`/`queued`/`paused`/non-idle, the owner, the caller (`exclude_instance_id`), missing/malformed timestamps (fail-closed). SAFE + RECOVERABLE: the evicted Ari's own next turn-start re-assert re-seats it.
4. **Hardening (non-blocking).** `_ari_seat_lost_section` escapes the whole `why` membership-state string via `escape_for_context_block` (as the room id was); ONE instance-row read per turn (builder's `caller_row` passed into the re-assert helper); composed tool→real-`RoomChatService`→SQLite tests cover the no-row refusal and the happy LEFT-row rejoin; record corrections applied (CHANGELOG v0.32.98 amended: `tests/unit/tools/test_room_registration.py` was NOT modified — count-driven via `ROOM_TOOLS`, stayed green unchanged; mutation (iii) leans on it accurately; PACKS tag corrected to v0.32.99; node record 67 = 34+9+24 at v0.32.98).
5. **Release.** Slot cut 0.32.98 → **0.32.99** (5 version files + CHANGELOG); stage-only, no promote; migration delta 0 (no schema change).

## What is UNTESTED

- **Postgres driver path** — all room/rejoin/eviction tests ran on file-backed SQLite (room harness); the batched Instance reads (`select_stalest_idle_seat_id`), PK lookups and IntegrityError classifier were NOT executed on PG.
- **No live daemon / boot / restart / promote / compaction E2E** — the staged v0.32.99 binary is NOT booted; a real Ari turn's `room_post` success after re-assert, the `room_joined` / `room_leave` SSE broadcasts, and the compaction supersede path rely on unit/seam tests only.
- **The full cap chain is not driven end-to-end in one test** — F2 unit-tests it against real SQLite with a full stale-idle room (`test_full_room_of_stale_idle_seats_lets_the_live_ari_regain_a_seat` at 15 stale + owner; the real live room has 6 active rows, not 16). No live-room eviction was performed.
- **No live database contact** — the 4 live zombie `idle` seats remain as-is; this lane never writes live data (the remedy opens seats room for the live Ari re-assert when the cap blocks).
- **The 89-node pack has no post-v0.32.99 tester run yet** — measured locally at the merged tip (89 collected, 89 passed), but the fresh tester re-measures/runs at the new tag (`PACKS.md` records pending re-measure).
- **The composed no-row refusal + collision legs** were verified locally at the merged tip (`143 passed` tools batch incl. the composed node) but not on the deployed service.
- **PG `updated_at` parsing edge**: timestamps written by other subsystems (e.g. legacy rows without `updated_at`) use the `created_at` fallback — pinned in unit tests; live data distribution unverified.

## Known risks

- **Inherited pre-existing reds (NOT caused here):** `tests/unit/tools/test_instance_auto_join.py::test_spawn_site_enumeration` (stale manager.py line pin, fails at base `a52485e5b`), `tests/unit/services/test_context_module_split.py::test_context_messages_is_under_3000_lines` (3370 at base), `tests/unit/tools/test_module_level_inputs_b.py::test_second_build_payloads_match_base_fixture` — reproduced on the untouched base; the lane never fixes them.
- **`room_rejoin` no-row refusal precedes admission** by design: a no-row caller gets `not-a-member` even in a full room or cross-tree (no cap/tree leak); the cap/cross-tree arms therefore only fire for a caller WITH a LEFT row (F1 adapted 4 admission tests to seed LEFT rows).
- **`evict_stale_idle_seat` evicts exactly ONE seat per call** (the stalest); under sustained cap pressure a caller retries next turn. A just-spawned-not-yet-run instance is safe (`created_at`/`updated_at` recent), and a zombie is only eligible after 6 h of no updates; the 6 h threshold is a judgement call (configurable constant, not an env knob).
- **`RoomJoinNotAMemberError` is not re-exported from `daemon/repositories/room/__init__.py`** (outside the module fence); siblings import from `membership`/`repository`.
- **Legacy per-tree reconcile carry still treats `completed` as terminal** (`terminal-instance` skip, pinned in `test_room_system_room_global.py`; unchanged) — backstopped for the global room by the turn-start re-assert (which now also inserts a missing row via the internal `allow_insert=True`).
- **Prompt artifacts** (`agents/ari/*` sealed files) still do not name `room_rejoin` (prompt-approval lane; out of scope) — the verb is discovered via tools / `tool_help` / the seat-lost block.
- **`uv.lock` hand-edited** (one version line, no `uv sync`) per precedent; version-slot perishable — v0.32.99 verified free at cut time; another lane could not re-cut it once pushed (tag cut at land).
- **`ROOM_GUIDELINES_TEXT` untouched** (pinned); `origin/latest` had moved (skill-store-consolidation) and is merged in the base — foreign files are not this lane's authorship.
- **Baseline test counts:** `tests/unit/repositories/test_room_rejoin_membership.py` 50, `tests/unit/services/test_ari_room_seat_recovery.py` 11, `tests/unit/tools/test_room_rejoin.py` 28 = **89** (was 67 at v0.32.98). PACKS.md records the 67 baseline and marks the new count pending fresh-tester re-measure.

## How to verify

On the merged tip `1ef185c59` / tag `v0.32.99` (or the stage tree `/home/nea/ensemble-src-wt-stage-v0.32.99`):

```
cd /home/nea/ensemble-src-wt-ari-room-seat-r1   # or the stage tree
git ls-remote --tags origin 'refs/tags/v0.32.99*'   # annotated object + ^{} peeled (both)
grep -n '0\.32\.99' daemon/__init__.py pyproject.toml tests/test_api.py
env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT ENSEMBLE_SELF_ENV=dev PYTHONPATH=$PWD \
  /home/nea/ensemble-src/.venv/bin/python -m pytest -p no:randomly -q --tb=short \
  tests/unit/repositories/test_room_rejoin_membership.py tests/unit/services/test_ari_room_seat_recovery.py tests/unit/tools/test_room_rejoin.py
# observed at 1ef185c59: 89 passed (50+11+28)
# plus: tests/unit/repositories/test_room_membership.py, test_room_models_and_migration.py, test_room_system_room_global.py (invariant pins);
#       tests/unit/services/test_joined_room_context.py; tests/unit/tools/test_room_registration.py, test_module_level_inputs_c.py, test_room_tools.py (all green)
```

Mutation legs (must go RED):
- **No-row insert reachable from the verb:** drop the `if not allow_insert: raise RoomJoinNotAMemberError` guard in `membership.rejoin_room_member_in_session` (or pass `allow_insert=True` from the tool) ⇒ `TestRejoinAdmissionRefusals::test_no_row_caller_is_refused_not_a_member` + `TestComposedRealService::test_composed_no_row_caller_is_refused_not_a_member_through_the_real_service` RED (the composed test now runs post-F1 via the real service).
- **Zombie eviction disabled:** make `_reassert_ari_system_room_seat`'s `evict_stale_idle_seat` step / `RoomRepository.evict_stale_idle_seat` a no-op ⇒ `test_full_room_of_stale_idle_seats_lets_the_live_ari_regain_a_seat` RED (the Ari stays `left` in a 16-seat stale-idle room); `TestZombieIdleSeatEviction` selection legs RED.
- **Collision mis-report:** move the `except MemberNameCollisionError` arm AFTER `except RoomJoinError` ⇒ `test_room_rejoin.py::test_every_typed_refusal_maps_to_its_token[..member-name-collision]` and `test_composed_member_name_collision_maps_to_its_token` RED.
- **Reclaims the wide terminal set again:** add `completed` to `RECLAIMABLE_INSTANCE_STATUSES_FOR_ROOMS` ⇒ `TestReclaimableStatusPredicate` + `test_reclaim_keeps_a_live_completed_ari_and_drops_the_dead` RED.
- **Stale-idle guard loosened:** treat missing/malformed timestamps or a fresh/fresh-updated instance as eligible ⇒ `TestZombieIdleSeatEviction::test_fresh_idle_is_not_eligible` / `test_malformed_timestamp_is_not_eligible` RED; remove `exclude_instance_id` filtering ⇒ `test_exclude_instance_id_is_skipped` RED.

Stage receipts / sidecar provenance (git_head, git_dirty, artifact_sha256, build_at, build_tool, rollback_safe source) are reported to sonic-leader after the push/tag/stage (this handoff is committed before the push).

## Bash-raises used

none — every command under the default 600 s cap (longest test batch 184 s); FE build + stage ran as background `proc`; one git-guard refusal for an unexpanded `git -C $var` form, worked around with literal paths (no time raise).

## Complexity self-assessment

**medium** — the RE-DISPATCH #1 fix round: 4 bounded modules (membership core; context seam; tool surface/docs; release records) with disjoint files and a frozen API contract; behaviour-preserving rationale correction + one new typed refusal + one new 6 h eviction rule; no schema migration; no handover raised; no override; zero merge conflicts; all sibling-dependent nodes verified at the merged tip (89/89 pack nodes).
