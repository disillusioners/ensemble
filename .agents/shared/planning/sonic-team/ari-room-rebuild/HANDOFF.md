# HANDOFF — ARI ROOM REBUILD (a DEFAULT SILENT channel + defects A–E)

**Commission:** front door `2293e729`, 2026-12-27 · **Lane:** sonic-developer (plan → split → parallel coders → merge → this handoff) ·
**Target release:** v0.33.1 (the cut is NOT this lane's) · **Status:** **STAGE-ONLY — NOT pushed, NOT tagged, NOT staged. HOLD before
push stands** (the front door opens the landing window).
**Base:** `cccfeb0096c5d7cc7a2d825bc7f2c06706529128` (= `origin/latest` at dispatch) · **Tip:** `07528267ac8fed24b4fb6aa9ec07989bf8f8a715` ·
**Branch:** `feature/ari-room-rebuild` · **Worktree:** `/home/nea/ensemble-src-wt-ari-room-rebuild` (LEFT OPEN per the commission) ·
**18 commits** base..tip (6 module merges + 6 docs commits) · **50 files, +10 251 / −280**.
**Design of record:** `.agents/shared/planning/ari-room-rebuild/design.md` + `decisions.md` (D-ARR-1…14, §9 amendments, mutants M1–M15);
the five module briefs sit beside them.
**origin/latest at report time:** `7f6cc0b253e4071c75303bd572fb56bc8a316f6a` — **moved 5 commits past the base** (the v0.33.0 cut
`864b31d91`, the pipeline rev bump, a disk-guard pack, tester/runbook docs). Overlap with this lane: `.agents/tester/PACKS.md` only;
`git merge-tree --write-tree FETCH_HEAD HEAD` ⇒ **rc=0, 0 conflicts** (the landing merges clean).

---

## Files touched across modules

**Lane documentation (developer-authored, committed before any code):** `.agents/shared/planning/ari-room-rebuild/{design.md, decisions.md,
brief-m1.md … brief-m5.md}` + this handoff.

**M1 `substrate` — merged `013e0dafd` (module tip `792622dac`)**
- `daemon/repositories/room/models.py` — `DEFAULT_CHANNEL_NAME`, `ARI_ROOM_JOIN_AGENT_IDS` (moved here), `default_channel_sql_exclusion(alias)` (the ONE SQL spelling, NULL-safe)
- `daemon/repositories/room/membership.py` — the default-channel member-cap exemption; `grant_room_seat_in_session`; `RoomGrantNotEligibleError`
- `daemon/repositories/room/repository.py` — `grant_room_seat`; `nudge_snapshot_for_instance` (default channel excluded, own posts never count, `unread_authors`); `append_message` author-cursor advance; `ari_seat_inventory`
- `daemon/repositories/room/service.py` — the off-loop wrappers (`grant_room_seat`, `ari_seat_inventory`); (M5) the `create_room` broadcast fix
- `daemon/repositories/room/__init__.py` — exports + the lazy leaf re-export (no static repository→services edge)
- `daemon/services/room_feature.py` — **NEW** leaf: `resolve_room_feature_enabled`, `resolve_room_auto_join_enabled`, `is_default_channel`, `ARI_ROOM_NAME`
- tests: `tests/unit/repositories/test_room_default_channel_substrate.py` (NEW, 32); adapted `test_room_repository.py`, `test_room_boot_f1_pin.py`, `test_room_capability_row_pin.py`

**M2 `context-nudge` — merged `781a467ee` (module tip `8004e1c6f`)**
- `daemon/services/joined_room_context.py` — the default channel leaves the per-turn block; the seat-lost section per cause; the auto-join agent-id ladder + outcome stamp in both outcomes; the feature switch; the re-assert simplified (dead-seat reclaim kept, the unreachable cap/evict chain removed); re-exports
- `daemon/services/room_nudge.py` — the WHO clause; the feature switch at the single snapshot read
- tests: `tests/unit/services/test_ari_room_default_channel_silence.py` (NEW, 13; made hermetic in M5b); adapted `test_ari_room_seat_recovery.py`, `test_joined_room_for_you.py`, `test_room_nudge.py`, `tests/unit/tools/test_instance_auto_join.py`

**M3 `delivery-tools` — merged `e6d013b08` (module tip `fe9d2dabd`)**
- `daemon/services/room_delivery.py` — `deliver_system_tagged_post` (append AND route; grants a seatless default-channel target); `route_post` feature gate + non-member-author machinery roster; `_route_roster`
- `daemon/tools/room.py` — `room_join` (the eighth verb); `feature-disabled` refusal in every verb; `room_read` roster bound (25 + total); the silent-channel addressing warning; the `room_rejoin` cap text
- `daemon/tools/_tool_registry.py` — `room_join` in DYNAMIC + KNOWN (286 → 287)
- tests: `tests/unit/tools/test_room_join_verb.py` (NEW, 25), `tests/unit/services/test_room_feature_disabled.py` (NEW, 14); adapted `test_room_delivery.py`, `test_room_tools.py`, `test_room_rejoin.py`, `test_module_level_inputs_c.py` + `fixtures/module_level_inputs_c_base.json` (regenerated), `test_pok_gate_tool_unit.py` (count pin 287)

**M4 `consumer-operator` — merged `65a2fae68` (module tip `963fd4903`)**
- `daemon/services/futurer_sweep/delivery.py`, `sweep.py` — the manager's room + delivery services threaded into `deliver_to_room`; the seam called duck-typed; `DeliveryOutcome.routed` (additive, defaulted)
- `daemon/routers/rooms.py` — `GET /rooms/ari-seat-inventory`
- `docs/guidelines/guideline-ari-room.md` — the two disable keys, the silence, the registration model, the inventory route
- tests: `tests/unit/routers/test_room_seat_inventory_api.py` (NEW, 10); adapted `futurer_sweep/test_delivery.py`, `test_sweep_tick.py`

**M5 `pack-integration` — merged `1f2fac258` (tip `4cdf87954`) + **M5b** merged `07528267a` (tip `afc1c8efc`)**
- `tests/unit/services/test_ari_room_rebuild_integration.py` (NEW, 10 legs), `tests/unit/repositories/test_room_created_broadcast.py` (NEW, 4)
- `test/packs/ari_room_rebuild_{a_substrate_context,b_delivery_tools,c_consumer_integration}_unit_test.sh` (NEW) + `.agents/tester/PACKS.md` (registered)
- re-pointed: `tests/unit/test_router_scope_manifest.py` (128 → 129), `tests/unit/repositories/test_room_system_room_global.py` (the legacy-room block assertion)
- M5b: `tests/unit/services/test_ari_room_default_channel_silence.py` (12 fixed `/tmp` engines → `tmp_path`), pack A's pre-clean belt removed

**Not touched (verified):** no `daemon/migrations/`, no `.sql`, no `agents/**`, no `scripts/upgrade/**`, no `releases/**`; zero
`Empress_Love` sets in `daemon/` or config (the only references are the landed test pattern's in-process monkeypatch + fence text).

## What changed

1. **The default channel** is the ONE global system Ari room (`system_kind='ari_room'` + the nil-UUID sentinel scope), identified by
   the single predicate `is_global_system_room` / `is_default_channel`. Every Ari enters it (spawn auto-join, now reliable: the
   agent id resolves through `get_registry().resolve_to_id()` → raw → the instance row, so an `agents/ari` spawn joins; the outcome
   is stamped in the instance's `ari_room_auto_join` metadata in BOTH outcomes) and is backstopped by the turn-start re-assert and
   the explicit grant.
2. **Silence is enforced in the DELIVERY PATH, server-side** — never a prompt sentence. (a) The per-turn joined-room block skips the
   default channel (no digest, FOR-YOU, roster or guidelines, no budget share). (b) The nudge scan excludes it, so BOTH nudge arms —
   the todo-carrier note and the turn-end completion gate — can never fire for it: **a turn never ends by "checking" it**. (c) A `to:`
   into it is held and the author is told the channel is silent (use `@tag`). (d) It is read ONLY by an explicit `room_read`. The ONE
   deliberate exception is the `@tag` interrupt lane (contract §6), untouched.
3. **The registration model**: a membership row is the only subscription (already structurally true; now pinned). The new verb
   `room_join(channel)` is the Emperor's "register/join manually; create it if it does not exist": the default channel (channel
   omitted or `ari-room`) ⇒ the GRANT path; a named channel ⇒ the ACTIVE non-system room of that name in the caller's own tree
   (LEFT restored, no row admitted), else **CREATED** tree-scoped with `system_kind` NULL by omission — audited by a durable
   `room_join` event carrying `created_channel: true` + the `room_created` broadcast (whose ids are now real — see 10).
   `room_rejoin` keeps its restore-a-LEFT-seat semantics. No Ari can create a shadow system room (asserted).
4. **The grant path** (defect B-i): `grant_room_seat` — three-state (ACTIVE → no-op; LEFT → reactivated; NO ROW → INSERTED, audited
   `granted: true`), the instance row must exist and be an Ari (**agent id read from the ROW, never a claim**), the room ACTIVE, the
   default channel cap-exempt. The seat-lost context now prescribes the right verb per cause (`room_rejoin` for LEFT, `room_join`
   for NO ROW) plus one sentence on what the silence means. The operator census: `GET /rooms/ari-seat-inventory` (seats with the
   delivery lane's ONE liveness classifier + the live Ari without a seat + counts).
5. **The nudge self-echo** (defect A): `unread` counts only OTHER-authored rows; `max_seq` is the other-authored max; `unread_authors`
   names WHO ("1 unread … 1 from c08f1e77"); **a self-post advances the author's own `last_read_seq`** in the same transaction.
6. **The cap** (defect C): the default channel is EXEMPT from `ROOM_MAX_MEMBERS` (every live Ari holds a seat; the measured "no stale
   idle seat is evictable" failure can no longer happen); topic channels keep the cap with an honest refusal; the dead-seat reclaim
   stays for roster hygiene; `room_read`'s roster is bounded to 25 + total.
7. **The disable keys** (defect D), both read at CALL TIME via `daemon/_env_flag.env_flag_enabled` (disable values
   `0/false/no/off/disabled`):
   - `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` (EXISTING, narrow): disables the spawn-time seat grant + the turn-start re-assert. Does NOT
     disable the tool category, the digest, the nudge, the delivery/wake, the `@tag` lane, the explicit `join_room` spawn parameter,
     or `room_join`. An in-process value applies on the next call; an env-FILE edit needs a daemon restart (the process environment
     is fixed at start).
   - `ENSEMBLE_ROOM_FEATURE_ENABLED` (NEW, default ON — the fuller switch the Emperor asked for): everything room-shaped — the context
     block, both nudge arms, every agent-facing room verb (typed `feature-disabled`; **the tools STAY GRANTED — no grant is narrowed**),
     the delivery/wake (`route_post` wakes nobody; boot returns zero counts), the auto-join + re-assert (implied). NOT disabled: the
     durable row (a system producer's append still writes the log), the SSE lifecycle events, the operator inventory route. Same
     restart rule.
8. **The sweep consumer** (the hard constraint): MEASURED — the service-level `append_message` only WRITES the row; `route_post` was
   called from exactly one place (the `room_post` tool), so the sweep's tag reached nobody at post time (and would have reached
   nobody at all once the default channel went silent). The new `RoomDeliveryService.deliver_system_tagged_post` appends AND routes
   through the same lane a hand-written `@name` post uses; the sweep now passes the manager's services and calls it duck-typed. The
   most recent live Ari is WOKEN (injection / enqueue family / the 6 h revive window); fidelity losses are the lane map's own rules
   (paused ⇒ parked; gone ⇒ bounce to the parent). The sweep's four-status vocabulary is unchanged (`routed` is an additive field);
   its board note stays the home of record. **Tested as an acceptance item** (M5's integration leg + M4's wiring tests).
9. **The nest-room plan (2026-12-04) disposition** (defect E, `decisions.md` §6): ADOPT the R-1 cap exemption, the three-state upsert
   (already landed) and M-11's agent-id resolution; SUPERSEDE/REJECT the pinned `room_id` + `NEST_SCOPE_ID` + convener-owner (the landed
   sentinel-scope + partial-unique-index design already gives the guarantee); DEFER the 7-day prune (a seat in a silent channel costs
   no tokens; hygiene, not correctness); REJECT a new ari-only error class (the landed cross-tree conjunct already refuses non-Ari).
10. **A pre-existing defect fixed under one narrow exception** (anomaly `cfc83459`): `RoomChatService.create_room`'s `room_created` SSE
    broadcast read its ids off the repository's OUTER `{room, owner_member}` pair ⇒ empty ids since 2026-11-16. Now the nested payload;
    pinned by `test_room_created_broadcast.py` (mutant M15).
11. **Migration delta: NONE.** No table, column, index or constraint added/altered/dropped — every change is a code-path predicate over
    existing columns. **Down-path = `git revert`** of the 6 module merge commits (nothing to unwind; the grant only ever INSERTS a
    membership row; the inventory is read-only).

## What is UNTESTED

- **Nothing ran against a live daemon** (stage-only; no live room contact, no env write, no restart). The seat-inventory route and
  the sweep's wake are unit/integration-proven through ASGI + service doubles, not against a running process.
- **PostgreSQL is unexercised** (no PG on this host). The new raw-SQL statement shapes — the NULL-safe `NOT (COALESCE(system_kind,'') = …)`
  exclusion in `nudge_snapshot_for_instance` and the author-cursor advance — are SQLite-proven only.
- **The sweep's TICK scheduling** is not re-tested here (the integration test calls `deliver_to_room` directly; the tick is covered by
  the landed `test_sweep_tick.py` via the in-process monkeypatch pattern).
- **The real LangGraph graph task**: the integration test's manager double records the wake (`enqueue_message` / `set_injection`); the
  injection-vs-enqueue branch of the `@tag` lane is covered by M3's/M4's delivery tests, not by a live graph.
- **The (a2) reminder's exact WHO text** is pinned loosely (M2's note); the (a) note's text is pinned.
- **The full unit suite was NOT run** — the 71-file room family + the three packs were. The leader's fresh tester owns the full gate.
- **The `room_revive` sleeping-seat path end-to-end** (a `completed` Ari within 6 h woken by a sweep tag through the real graph) is
  lane-machinery unit-proven, not graph-proven.

## Known risks

- The default channel's **roster is unbounded** (cap exemption) — mitigated by the bounded `room_read` roster (25 + total); the
  per-turn surfaces never render it. Its **log grows forever** (no prune — deferred, §9).
- **The (a2) strong-form tag re-attempt does not cover the default channel** (the whole snapshot is excluded): a default-channel `@tag`
  whose lane injection raced is NOT re-attempted at the recipient's turn end; it stays durable and is visible via `room_read`. Recorded,
  not hidden (D-ARR-12).
- `route_post`'s **non-member-author** path changed from "raise `RoomNotFoundError`" to "machinery roster + `author-not-a-member`
  warning" (required for the seam; previously unreachable in practice; member authors byte-identical).
- `room_join` resolves **ACTIVE rooms only**: a CLOSED room of the requested name reads as not-found ⇒ a NEW channel is created and
  duplicate names within a tree are possible until the closed one's 14-day purge.
- With `ENSEMBLE_ROOM_FEATURE_ENABLED=0` every room verb refuses — an agent relying on `room_read` sees a typed refusal (the operator's
  explicit choice); the sweep's row is still written (the log is not a UI) and its `routed` reads `False`.
- **The 5b coder's unreproduced observation**: the FIRST hermeticity pair (11:27Z) reported green yet left 12 stale `/tmp/silence_*.db`
  files — consistent with a pre-edit module body executing once more (stale bytecode); not reproducible on three verbatim re-runs; the
  current `.pyc` matches the edited source. Flagged, not claimed resolved.
- **Provider instability during the lane** (anomaly `9c6b15b9`): the `coding` pool member `coding2` was degraded at spawn time — M3 and
  M4 ran on the high tier (`agentic`); M2's first turn (on `coding`) ended without a commit and was completed on ONE bounded revive.
  Its self-test was scoped (126 passed); the integration run covered it.
- **Pack wall margins** vs the ~240 s house bound: A 179 s · B 166 s · C 219 s (C is closest; re-split if it grows).
- **Pre-existing reds carried (5, not this lane's)**: `test_context_module_split::…three_thousand_lines`, the two
  `test_proactive_compaction_ns_trap_fix` lineno pins, `test_anomaly_report_grant_pins::…seal_map_is_zero_stale`,
  `test_instance_auto_join::test_spawn_site_enumeration`.
- **Merge-order deviation**: slot 4 (M4) landed before slot 3 (M3) — safe (the seam call is duck-typed and degrades to append-only while
  the seam is absent); recorded.
- `origin/latest` moved 5 commits (the v0.33.0 cut); the dry-run merge is clean; the only shared file is `PACKS.md`.

## How to verify (on the MERGED tree)

```bash
WT=/home/nea/ensemble-src-wt-ari-room-rebuild   # tip 07528267a
cd "$WT"
# 1. the three registered packs (each prints RESULT: PASS|FAIL|TIMEOUT; exit 0/1/124)
timeout 300 bash test/packs/ari_room_rebuild_a_substrate_context_unit_test.sh   # 139 nodes, measured 179 s
timeout 300 bash test/packs/ari_room_rebuild_b_delivery_tools_unit_test.sh      # 168 nodes (+1 deselected base red), 166 s
timeout 300 bash test/packs/ari_room_rebuild_c_consumer_integration_unit_test.sh # 243 nodes, 219 s
# 2. the room family (71 files; the lane's runner + its red set live in /home/nea/ensemble-scratch/pytest-ari-room-rebuild/)
bash /home/nea/ensemble-scratch/pytest-ari-room-rebuild/run_family.sh verify    # expect: 5 failed / 1312 passed / 2 skipped
# 3. the red set-diff (the five reds must be test-id-identical to base.reds)
diff <(sed 's/ - .*//' /home/nea/ensemble-scratch/pytest-ari-room-rebuild/base.reds | sort -u) \
     <(sed 's/ - .*//' /home/nea/ensemble-scratch/pytest-ari-room-rebuild/verify.reds | sort -u)   # empty = net-new reds 0
# 4. the acceptance item on its own (the sweep's tagged live Ari is WOKEN)
PYTHONPATH=$PWD ENSEMBLE_SELF_ENV=dev ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 \
  ./.venv/bin/python -m pytest -p no:cacheprovider -q tests/unit/services/test_ari_room_rebuild_integration.py
```
**Measured at the tip `07528267a`:** room family **5 failed / 1312 passed / 2 skipped** (71 files, 328.85 s); the base at `cccfeb009`
was **5 failed / 1186 passed** (64 files) — the same five test-ids; **net-new reds = 0**. Against the commission's base-red file
(`/home/nea/ensemble-scratch/pytest-empress-love/base-red-set.txt`): the seal-map red IS in it; the other four are NOT in that file but
are PRE-EXISTING at the base sha (measured before any edit — `base.reds`). Packs: A PASS 139 (179.45 s) · B PASS 168 (+1 deselected
base red, 166.02 s) · C PASS 243 (219.40 s). New suites: 108 nodes (32 + 13 + 25 + 14 + 10 + 10 + 4).

**The named mutants and the test that kills each** (every leg measured RED on the named seam revert):
| Mutant | Killed by |
|---|---|
| M1 default channel rendered in the block | `test_ari_room_default_channel_silence.py` (block exclusion) |
| M2 default channel in the nudge scan | `test_room_default_channel_substrate.py::test_the_nudge_scan_excludes_the_default_channel` |
| M3 `unread` counts own posts | `…::test_the_nudge_unread_ignores_the_members_own_post` |
| M3b `max_seq` over ALL rows | `…::test_the_nudge_max_seq_excludes_the_members_own_row` |
| M4 no author-cursor advance | `…::test_the_append_advances_only_the_authors_own_read_cursor` (+ `…_is_monotonic`) |
| M5 cap exemption removed | `…::test_the_default_channel_admits_a_seat_past_the_member_cap` (+ `…topic_room_still_refuses…`) |
| M6 grant INSERT branch removed | `…::test_the_grant_inserts_the_missing_seat_and_audits_it`; `test_room_join_verb.py::test_an_ari_with_no_row_is_granted_a_seat` |
| M7 grant agent guard removed | `…::test_the_grant_refuses_a_non_ari_instance_row` |
| M8 seat-lost collapsed to one verb | `test_ari_room_default_channel_silence.py` (seat-lost per cause) |
| M9 `room_join` create branch removed | `test_room_join_verb.py::test_a_non_existent_channel_is_created_and_audited` |
| M10 create audit removed | same test (the durable `created_channel: true` event) |
| M11 feature-switch verb refusal removed | `test_room_feature_disabled.py::test_every_verb_refuses_feature_disabled_while_off` |
| M12 seam routing removed | `test_room_feature_disabled.py::test_seam_routes_a_tagged_live_seat_through_the_lane_machinery` + M4's sweep wiring + the integration leg |
| M13 inventory route removed | `test_room_seat_inventory_api.py` (4 forms) |
| M14 roster bound removed | `test_room_join_verb.py::test_room_read_roster_is_bounded_to_the_most_recent_rows` |
| M15 broadcast reads the outer pair | `test_room_created_broadcast.py` (4) |
Plus the shadow-room leg (`test_the_reserved_name_routes_to_the_default_channel`) and the route_post switch leg.

## Bash-raises used

**none** — every command ran inside the default 600 s budget (the worktree adds and the 71-file family runs went to `proc`).
Disk directive (front door 09:43Z): closed M1/M2/M3/M4/M5 module trees through the Close Gate (all G2/G1/G3/G4 passed; `branch -d`
succeeded on each — merged); pruned the finished pytest basetemps; **89 % → 85 %**; the lane holds ONE tree now (the integration tree,
left open). Receipts: `wt-close: path=/home/nea/ensemble-src-wt-ari-room-m1 branch=feature/ari-room-m1-substrate tip=792622dac
guards=G2,G1,G3,G4 rc=0 kv=wt.claim.ari-room-m1,wt.active.feature-ari-room-m1-substrate.ari-room-rebuild` · same shape for
`-m2` (tip `8004e1c6f`) · `-m3` (`fe9d2dabd`) · `-m4` (`963fd4903`) · `-m5` (`afc1c8efc`); `registry: before=79 after=73`.

## Complexity self-assessment

**Verdict: HIGH** (assessed after the explore + plan + module split, before any dispatch). Reasons from the plan: 14.4k lines of dense
room substrate (`repository.py` 2751, `joined_room_context.py` 2324, `room_delivery.py` 2110, `tools/room.py` 2155) with
byte-pinned refusal taxonomies and ~15 legacy test files whose expectations the design deliberately moves; a new agent-facing verb that
moves the byte-pinned agent-visible schema fixture and the tool-count pin; a new env switch touching four modules; an operator route
with a scope-manifest pin; a consumer (the futurer sweep) whose delivery contract had to be re-derived and kept additive; five system
producers to enumerate; and a cross-tree seat model (cap exemption + grant) with subtle SQL three-valued-logic traps.
**Proceeded under the Emperor's standing USER OVERRIDE** ("for speed, you should only use sonic team now"), adjudicated in advance by
the leader — the verdict is recorded verbatim here and nothing downgrades it.
**Recorded deviations:** (1) the wave structure — M1 ran alone as the foundation (the other modules import its seams), then M2/M3/M4 in
ONE parallel wave off M1's merge, then M5 on the merged tree (a single first wave would have given three coders unrunnable worktrees);
(2) merge order — slot 4 before slot 3 (safe, duck-typed); (3) model tier — M3/M4 on `agentic` because the `coding` pool was degraded
(anomaly `9c6b15b9`); (4) ONE bounded revive each for M2 (turn ended uncommitted) and M5 (the 5b hermeticity follow-up).

## POK/KB entries (verbatim — sonic-leader writes these; the leader's POK tool is scope-refused)

One `experience()` record written at the moment of learning (the commission's single knowledge write):
> 2026-12-27 ari-room-rebuild lane (sonic-developer, base cccfeb009): two non-obvious room-substrate facts. (1) DELIVERY:
> `RoomChatService.append_message` (daemon/repositories/room/service.py) writes the row and NOTHING ELSE — `RoomDeliveryService.route_post`
> (daemon/services/room_delivery.py) is called from exactly ONE place, the room_post tool — so any SYSTEM producer (futurer sweep,
> rag_health_delivery, disk_watchdog alerts) that appended with tagged_members reached nobody at post time. Rule: a system producer that
> needs to WAKE a seat must go through the new `RoomDeliveryService.deliver_system_tagged_post` (append AND route; grants a seatless
> default-channel Ari target under the ROW guard). (2) SQL THREE-VALUED LOGIC: a WHERE-clause NEGATION over a nullable column silently
> drops every NULL row — `NOT (system_kind = 'ari_room' AND ...)` evaluates NULL for ordinary rooms (system_kind IS NULL) and excludes
> them ALL from the scan; the fix is `COALESCE(system_kind,'')` as in `daemon/repositories/room/models.default_channel_sql_exclusion`.
> Also: the ONE default-channel predicate is `models.is_global_system_room` (sentinel scope + kind) and its SQL spelling must agree —
> a test pins both directions.
