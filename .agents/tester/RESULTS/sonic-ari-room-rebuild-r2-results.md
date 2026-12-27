> **ROUND-2 RE-VERIFY RECORD — this supersedes the round-1 record.**
> The round-1 record `.agents/tester/RESULTS/sonic-ari-room-rebuild-results.md` (the round-1 tester's `TEST: FAIL` on
> `3eb888c17`, naming the one lane-caught red `test_tool_usage_digest_registration::test_committed_bundle_equals_generator_output`,
> since fixed by F5) stays on the branch **UNEDITED** as the historical round-1 verdict; THIS file is the round-2 verdict.
> **Verified tip measured here:** `0008a46f9` (the round-2 code tip is `1b692482f`).
> **Landing merge commit:** the commit that carries this file — the merge of `origin/latest` `7f6cc0b25` into
> `feature/ari-room-rebuild` (resolve it with `git log --merges -1 --format=%H`); the re-verify runs on that merged sha.
> The verdict below is this tester's own, measured on the tip named above.

# Sonic tester — LEG A (room + acceptance + sensitivity) — Ari Room rebuild RE-VERIFY, fix round 2

- **Front door:** 2293e729 (2026-12-27) · **Lane:** sonic-tester leg A (narrow scope: LEGS 1–5)
- **Tree under test:** `/home/nea/ensemble-src-wt-ari-room-rebuild` @ `0008a46f9bc1ef624cd36ae935b4b38ab5f70681`
  (code tip `1b692482f97f9896768029fd357085ddc8e9f3ce` + docs commit) — branch `feature/ari-room-rebuild`, CLEAN at intake
- **Handoff:** `.agents/shared/planning/sonic-team/ari-room-rebuild/HANDOFF.md`
- **Test env pins (every invocation):** `PYTHONPATH=$PWD`, `ENSEMBLE_SELF_ENV=dev`,
  `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`, `ENSEMBLE_RAM_GUARD=0`, `PYTHONDONTWRITEBYTECODE=1`,
  per-variable `env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT`
  (never the glob form — bash does not glob env names in `env -u`), `-p no:cacheprovider`,
  `--basetemp` under `/home/nea/ensemble-scratch`
- **Python:** `/home/nea/ensemble-src-wt-ari-room-rebuild/.venv/bin/python` (3.13.15)

## LEG 1 — the three registered packs at the tip

| Pack | RESULT line (verbatim) | pytest summary | wall |
|---|---|---|---|
| `ari_room_rebuild_a_substrate_context_unit_test.sh` | `RESULT: PASS` (rc=0) | `142 passed in 185.39s (0:03:05)` — slicing proof `OK (142 nodes collected, expected 142)` | 198 s |
| `ari_room_rebuild_b_delivery_tools_unit_test.sh` | `RESULT: PASS` (rc=0) | `168 passed, 1 deselected in 149.02s (0:02:29)` — slicing proof `OK (168 nodes collected, expected 168)` | 163 s |
| `ari_room_rebuild_c_consumer_integration_unit_test.sh` | `RESULT: PASS` (rc=0) | `244 passed in 235.64s (0:03:55)` — slicing proof `OK (244 nodes collected, expected 244)` | 255 s |

Pack C's wall is inflated vs the handoff's 217.85 s by host contention (the fleet was at its RAM ceiling
during 17:39–17:43Z); it stayed under the 300 s dual-layer bound.

## LEG 3 — sensitivity mutants (throwaway tree at the tip, reverted between mutants)

Mutant tree: `git -C /home/nea/ensemble-src worktree add --detach /home/nea/ensemble-scratch/ari-room-r2-mut 0008a46f9bc1ef624cd36ae935b4b38ab5f70681`
(the venv's editable `.pth` points at a stale path, so `PYTHONPATH` alone resolves `daemon` — the mutant tree's
code is what runs).

| Mutant | Site changed | RED node ids |
|---|---|---|
| (a) F1 GUARD — remove `AND last_read_seq >= :seq - 1` | `daemon/repositories/room/repository.py:786` (`_AUTHOR_CURSOR_ADVANCE_SQL`) | `test_room_default_channel_substrate.py::test_the_gapped_author_cursor_does_not_advance_and_the_row_stays_unread`; `…::test_the_nudge_max_seq_excludes_the_members_own_row`; `test_room_repository.py::test_rederivation_predicate_and_owner_inclusion` |
| (b) F1 DROP — the post-commit author-cursor advance is a no-op | `daemon/repositories/room/repository.py:800-806` (`_advance_author_read_cursor_in_session` → `return False`) | `…::test_the_caught_up_author_cursor_advances_to_the_posted_seq`; `…::test_the_append_advances_only_the_authors_own_read_cursor` |
| (c) M3 — the nudge unread count counts the member's own posts | `daemon/repositories/room/repository.py:3074` (`elif row.author_iid == instance_id:` branch added) | `…::test_the_nudge_unread_ignores_the_members_own_post`; `…::test_the_nudge_max_seq_excludes_the_members_own_row`; `…::test_the_gapped_author_cursor_does_not_advance_and_the_row_stays_unread` |
| (d) M11 — the feature-switch verb refusal removed | `daemon/tools/room.py:417-424` (`_feature_disabled_refusal` → `return None`) | `test_room_feature_disabled.py::TestEveryVerbRefuses::test_every_verb_refuses_feature_disabled_while_off`; `…::test_the_refusal_touches_no_service_seam`; `…::test_the_switch_is_read_at_call_time`; `…::TestTheToolSurface::test_room_post_with_the_feature_off_never_appends`; `…::TestTheToolSurface::test_room_join_with_the_feature_off_grants_nothing` |
| (e) M12 — the seam routing removed from `deliver_system_tagged_post` | `daemon/services/room_delivery.py:2531` (`route_post` call → empty routing) | `test_ari_room_rebuild_integration.py::test_the_sweep_delivery_wakes_the_tagged_live_ari` |
| (f) OWN CHOICE (NOT in the handoff mutant table) — the F2 breadth-knob gate removed from the seat-inventory census route | `daemon/routers/rooms.py:660-666` (the `404 instance_not_found` gate) | `test_room_seat_inventory_api.py::test_the_census_obeys_the_same_breadth_knob_as_the_room_list` |

Every mutant went RED; none stayed green. Restore was byte-exact after every mutant
(`daemon/repositories/room/repository.py` → sha256 `22845cd0131f97b23d055dd8a7b42a8162b462965c8efc46493e2499d14328dd`,
the same hash the handoff records for its own F1 restore).

Harness note: the FIRST (c) attempt edited the wrong span and produced an `IndentationError` (a harness defect,
not a product one) — the run was a collection error, not a green run, and (c) was re-run with a surgical
`elif` edit that leaves M3b's `max_seq`/`unread_authors` semantics untouched.

## LEG 2 / 4 / 5 / 6 — fleet-RAM blocked (see the report body)

From 17:39:44Z to the end of the run, every `bash.exec` and `proc.exec` was REFUSED pre-execution with
`code=ram_limit_exceeded`, `reason=budget-exhausted` (`fleet_limit_bytes` ~2.6–3.2 GB vs
`fleet_measured_bytes` ~6.8 GB; three OTHER lanes' `ensemble-exec-proc-*` units hold ~2.0–2.4 GB each).
Anomaly `32cae5a4-04d2-4924-9b7d-b34bda5a6dd5` records it. LEG 2 (family + set-diff), LEG 4 (positive
control), LEG 5 (acceptance item) and LEG 6 (worktree close + basetemp clean) were queued in
`/tmp/sonic-r2-rest.sh` and could not be admitted.
