# SONIC-MODULE-BRIEF — ari-room-rebuild / M5 `pack-integration` (slot 5 of 5 — the LAST module)

**Read first:** `design.md` (§2 the design, §3 the module split, §5 the test strategy) and `decisions.md`
(§7 the named mutants M1–M14), both at `/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/`.
**You cannot query the knowledge base.** Your worktree is the INTEGRATION TIP — every seam from M1–M4 is
already merged and green there; you verify the INTEGRATION, not a piece.

## TASK

1. **The cross-module integration test** — the whole commission's behaviour, exercised end-to-end on the merged
   tree (the consumer acceptance item the Emperor's contract names): an Ari is spawned ⇒ it holds a seat in the
   default channel ⇒ the default channel is SILENT for it (no block, no nudge, no turn-end check) ⇒ an explicit
   `room_read` reads it ⇒ `room_join` on a named channel creates-or-joins a topic channel (audited) ⇒ an `@tag`
   in the default channel STILL interrupts the seat ⇒ the futurer sweep's `deliver_to_room` with a REAL
   `RoomChatService` + `RoomDeliveryService` wakes the tagged live Ari ⇒ the seat inventory lists it ⇒ no Ari
   ever produced a shadow system room.
2. **The two cross-module pins the merges moved** (nobody's file set owned them):
   a. `tests/unit/test_router_scope_manifest.py::TestScopeManifestCage::test_declared_route_count_pinned` —
      128 → 129 (M4's new declared route `GET /rooms/ari-seat-inventory`). Bump the pin with a one-line comment
      naming the route and the lane.
   b. `tests/unit/repositories/test_room_system_room_global.py::test_reconcile_retired_legacy_room_is_filtered_from_the_live_view`
      — its `assert block is not None` (line ~765) relied on the block rendering the DEFAULT channel (the reconcile
      carries the legacy member into the global room, which was the only renderable membership). After M2 the default
      channel is silent by design, so an Ari whose only live membership is the default channel gets NO block.
      Re-point: `assert block is None or legacy not in block.content, block.content` with a comment stating the
      new truth (the render-site belt is "the legacy room never appears"; vacuous when no block renders). Do NOT
      weaken the earlier assertions (the membership stays ACTIVE, the room is CLOSED, the live view filters it,
      the explicit include still lists it).
3. **The pack** `test/packs/ari_room_rebuild_unit_test.sh` (NEW) — the house shape (the template is
   `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh`): the per-variable env scrub (NEVER the
   `env -u POSTGRES_*` glob — a silent no-op), `ENSEMBLE_SELF_ENV=dev` normalised + asserted,
   `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` AND `ENSEMBLE_RAM_GUARD=0` pinned (either sweep, left at default
   from a daemon-child shell, kills live processes), `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH="$PWD"` (the tree
   under test wins over the shared venv's editable install), an IMPORT GUARD pinning `daemon` to the tree under
   test, the pytest scratch root OUTSIDE the worktree, `-p no:cacheprovider -p no:randomly -p no:xdist`, the repo
   addopts kept, the SLICING PROOF (`--collect-only` node count == the declared count — a drifted pack FAILS), the
   VACUOUS-VERDICT GUARD (no summary line / zero passed ⇒ FAIL), the dual timeout (inner 280, caller 300), and
   `RESULT: PASS|FAIL|TIMEOUT` with exit 0/1/124. **Targets** (every NEW suite + every legacy file the lane adapted):
   - `tests/unit/repositories/test_room_default_channel_substrate.py` (M1, 32 nodes)
   - `tests/unit/services/test_ari_room_default_channel_silence.py` (M2, 13 nodes)
   - `tests/unit/tools/test_room_join_verb.py` + `tests/unit/services/test_room_feature_disabled.py` (M3)
   - `tests/unit/routers/test_room_seat_inventory_api.py` (M4, 10 nodes)
   - `tests/unit/services/test_ari_room_rebuild_integration.py` (YOURS)
   - `tests/unit/repositories/test_room_created_broadcast.py` (YOURS, item 5)
   - `tests/unit/services/futurer_sweep/test_delivery.py`, `test_sweep_tick.py` (M4)
   - `tests/unit/services/test_ari_room_seat_recovery.py`, `test_joined_room_for_you.py`, `test_room_nudge.py`,
     `test_joined_room_context.py`, `test_room_delivery.py` (M1/M2/M3 adapted)
   - `tests/unit/tools/test_instance_auto_join.py`, `test_room_tools.py`, `test_room_default_system_room.py`,
     `test_room_rejoin.py`, `test_module_level_inputs_c.py`, `test_pok_gate_tool_unit.py::TestToolRegistration`
     (M2/M3 adapted)
   - `tests/unit/repositories/test_room_repository.py`, `test_room_system_room_global.py` (M1/M5 adapted)
   - `tests/unit/test_router_scope_manifest.py` (M5)
   **MEASURE the serial wall first.** The house convention is a pack under ~240 s wall (the A1 family was SPLIT
   when it measured 247 s). If your target set exceeds that, SPLIT into two packs (`ari_room_rebuild_a_…` =
   substrate + context + the legacy repositories/services pins; `…_b_…` = delivery + tools + consumer + router +
   your integration test), each with its own slicing proof — and register BOTH.
4. **Register** the pack(s) in `.agents/tester/PACKS.md` (the shared registry BOTH teams honour — a registered
   pack is gate-verifiable): one row per pack in the house row format (name · invocation · what it pins ·
   verified-at sha + measured result · status), plus a short registration block in the house style (what the
   block registers / what is pinned / the fences). Record the MEASURED run (node count, wall, pass count, the
   sha you measured at).

## FILES (yours — disjoint from every other module; touch NOTHING else)

- `test/packs/ari_room_rebuild_unit_test.sh` (NEW; or the two split packs)
- `.agents/tester/PACKS.md` (the registration rows)
- `tests/unit/services/test_ari_room_rebuild_integration.py` (NEW)
- `tests/unit/test_router_scope_manifest.py` (the ONE pin bump)
- `tests/unit/repositories/test_room_system_room_global.py` (the ONE re-point)
- `daemon/repositories/room/service.py` — **the ONE narrow source exception** (item 5 below: the `create_room`
  broadcast fix, anomaly cfc83459 — NOTHING else in that file)
- `tests/unit/repositories/test_room_created_broadcast.py` (NEW — pins item 5)

Do NOT touch: any other file under `daemon/**`, `agents/**`, `docs/**`, `scripts/upgrade/**`, `releases/**`,
any other test file, `.agents/shared/planning/**`.

## FENCES

1. **Never** set `Empress_Love` in config, env or a fixture. The sweep's tick may be exercised ONLY through the
   landed test pattern's in-process monkeypatch of `cached_flag_state` (the base `test_sweep_tick.py:81-84`
   shape) — auto-restored, never written anywhere.
5. **The ONE narrow source exception — the `room_created` SSE broadcast (anomaly cfc83459, PRE-EXISTING since
   2026-11-16, surfaced by M3).** `RoomChatService.create_room` (service.py ~:213-234) reads `room.get("room_id")`
   / `room.get("tree_root_id")` / `room.get("owner_instance_id")` off the repository's return value — but
   `RoomRepository.create_room` returns the PAIR `{"room": {...}, "owner_member": {...}}` (repository.py:864-867),
   so every one of those reads is `""` and the `room_created` lifecycle broadcast has carried EMPTY ids since it
   landed. With `room_join` now creating channels (contract §5: "that create is audited") an empty-id broadcast is
   an audit hole on a live path. Fix: read the nested payload — `created_room = created.get("room") or {}` and take
   the three ids from it (same keys, same content-free rule: ids only, NEVER the name). Keep the broadcast
   best-effort (a notifier fault never fails the create). Pin it in
   `tests/unit/repositories/test_room_created_broadcast.py`: a real `RoomChatService.create_room` with a recording
   lifecycle notifier ⇒ the `room_created` event carries the REAL `room_id` / `tree_root_id` / `owner_instance_id`
   and NOT the room name (kills the named mutant **M15 — the broadcast reads the outer pair**: revert the fix and
   the pin goes RED on the empty ids). Do NOT touch anything else in service.py.
2. **Never** narrow a grant; **no** source edit under `daemon/**` EXCEPT the one narrow exception in item 5
   (the `create_room` broadcast fix in `daemon/repositories/room/service.py`, nothing else in that file). If the
   integration test finds any OTHER real defect, STOP and report it with the failing node + the owning module —
   do NOT patch a module's source from here.
3. **No schema change**; no `rm -rf`, no `git clean`, no `--force`; pathspec-limited commits only.
4. **Mutation-meaningful**: every assertion in your integration test names the mutant it kills (the ledger's
   M1–M14); the two pin edits keep the pins' teeth (a bumped count still fails on a 130th route; the re-pointed
   block assertion still fails if the legacy room ever renders).
5. **Net-new reds = 0**: run the pack at your tip; every red is either in the lane's base red set (the five
   PRE-EXISTING base reds: `test_context_module_split::…three_thousand_lines`, the two
   `test_proactive_compaction_ns_trap_fix` lineno pins, `test_anomaly_report_grant_pins::…seal_map_is_zero_stale`,
   `test_instance_auto_join::test_spawn_site_enumeration`) or attributed in your report.

## WORKTREE

- `/home/nea/ensemble-src-wt-ari-room-m5` (absolute; it exists — use it). Branch `feature/ari-room-m5-pack-integration`
  (already created), base = the integration tip with M1–M4 merged.
- Run pytest: `cd /home/nea/ensemble-src-wt-ari-room-m5 && PYTHONPATH=$PWD ./.venv/bin/python -m pytest …`
  (the `.venv` is a symlink to the shared venv).

## MERGE ORDER

- **Slot 5 of 5** — LAST. Commit on your branch only; do NOT merge, push or tag.

## REPORT

Reply to `sonic-developer` with the FROZEN **[sonic-module-report-v2]** shape (MODULE / FILES TOUCHED /
WHAT CHANGED / MIGRATION DELTA / TESTS — the pack's MEASURED run: targets, node count, wall, pass/fail, the sha;
the red set-diff vs the base red set / MUTANTS — the integration test's legs → the named mutants /
CONCERNS — any REAL defect the integration surfaced, with the node + the owning module / COMMIT SHA),
under 60 lines, as plain text (NOT a tool call).
