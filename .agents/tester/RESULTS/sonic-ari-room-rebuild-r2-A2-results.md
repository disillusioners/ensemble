> **ROUND-2 RE-VERIFY RECORD — this supersedes the round-1 record.**
> The round-1 record `.agents/tester/RESULTS/sonic-ari-room-rebuild-results.md` (the round-1 tester's `TEST: FAIL` on
> `3eb888c17`, naming the one lane-caught red `test_tool_usage_digest_registration::test_committed_bundle_equals_generator_output`,
> since fixed by F5) stays on the branch **UNEDITED** as the historical round-1 verdict; THIS file is the round-2 verdict.
> **Verified tip measured here:** `0008a46f9` (the round-2 code tip is `1b692482f`).
> **Landing merge commit:** the commit that carries this file — the merge of `origin/latest` `7f6cc0b25` into
> `feature/ari-room-rebuild` (resolve it with `git log --merges -1 --format=%H`); the re-verify runs on that merged sha.
> The verdict below is this tester's own, measured on the tip named above.

# sonic-tester (A2) — Ari Room rebuild RE-VERIFY, fix round 2

tip 0008a46f9bc1ef624cd36ae935b4b38ab5f70681 (code tip 1b692482f) — worktree
/home/nea/ensemble-src-wt-ari-room-rebuild — VERDICT: TEST: PASS

LEG 1 family set-diff
  HEAD=1b692482f97f9896768029fd357085ddc8e9f3ce
  5 failed, 1315 passed, 2 skipped, 17 warnings in 323.58s (0:05:23)
  SET-DIFF-EMPTY

LEG 2 acceptance item — tests/unit/services/test_ari_room_rebuild_integration.py
  10 passed in 17.41s (also 10 passed in 18.05s on the first invocation)
  test_the_spawn_seats_the_ari_in_the_default_channel PASSED
  test_the_default_channel_is_silent_for_the_seated_ari PASSED
  test_an_explicit_room_read_reads_the_default_channel PASSED
  test_the_explicit_grant_seats_an_ari_that_holds_no_row PASSED
  test_room_join_creates_or_joins_a_topic_channel_and_audits_it PASSED
  test_a_topic_channel_is_not_silent_and_the_own_post_is_not_unread PASSED
  test_an_at_tag_in_the_default_channel_still_interrupts_the_seat PASSED
  test_the_sweep_delivery_wakes_the_tagged_live_ari PASSED
  test_the_seat_inventory_lists_the_seat PASSED
  test_no_ari_ever_produced_a_shadow_system_room PASSED

LEG 3 sensitivity (F1 only) — mutant tree /home/nea/ensemble-scratch/ari-room-r2-mut2 @ 0008a46f9
  sha256 BEFORE 22845cd0131f97b23d055dd8a7b42a8162b462965c8efc46493e2499d14328dd
  GUARD (dropped " AND last_read_seq >= :seq - 1"): 3 failed, 94 passed in 68.59s
    FAILED tests/unit/repositories/test_room_default_channel_substrate.py::test_the_gapped_author_cursor_does_not_advance_and_the_row_stays_unread
    FAILED tests/unit/repositories/test_room_default_channel_substrate.py::test_the_nudge_max_seq_excludes_the_members_own_row
    FAILED tests/unit/repositories/test_room_repository.py::test_rederivation_predicate_and_owner_inclusion
  DROP (post-commit best-effort author-cursor advance = no-op): 3 failed, 94 passed in 67.16s
    FAILED tests/unit/repositories/test_room_default_channel_substrate.py::test_the_append_advances_only_the_authors_own_read_cursor
    FAILED tests/unit/repositories/test_room_default_channel_substrate.py::test_the_caught_up_author_cursor_advances_to_the_posted_seq
    FAILED tests/unit/repositories/test_room_repository.py::test_rederivation_predicate_and_owner_inclusion
  sha256 AFTER  22845cd0131f97b23d055dd8a7b42a8162b462965c8efc46493e2499d14328dd
  git status --porcelain: empty

LEG 4 positive control (unmutated worktree, same two files)
  97 passed in 68.27s (0:01:08)

LEG 5 cleanup
  git -C /home/nea/ensemble-src worktree remove /home/nea/ensemble-scratch/ari-room-r2-mut2 -> WORKTREE-REMOVED
  /dev/sda1 230G 191G 40G 83% /

COVERAGE NOTE (discrepancy, not a defect)
  The dispatch expected the F1 gap semantics among the 10 acceptance legs. It is NOT:
  the acceptance file pins M1/M2/M3 (default-channel silence, own-post-not-unread),
  the at-tag interrupt, the sweep wake and the seat inventory. F1's gap pin lives one
  level down, in tests/unit/repositories/test_room_default_channel_substrate.py —
  test_the_gapped_author_cursor_does_not_advance_and_the_row_stays_unread — which is
  exactly the leg the GUARD mutant turned RED (and the DROP mutant's own-post legs).
  F1 gap semantics IS covered and mutation-proven; it is simply pinned in the
  substrate file, matching .agents/shared/planning/ari-room-rebuild/brief-fix-round2.md
  ("tests/unit/repositories/test_room_default_channel_substrate.py (F1's tests + the
  re-pointed pin)").

not-verifiables
  - no live daemon / no live room contact (fence): the sweep wake is proven against
    the in-process service world, not a running daemon.
  - no RESULTS file in the worktree: the dispatch fenced that tree read-only, so the
    evidence lives here + in round2/mutants-A2.txt.
  - RAM guard: bash was refused twice (fleet budget held by the dead testers' exec
    units); free after 2 wait cycles, no leg lost.

scratch trees created/removed
  created: /home/nea/ensemble-scratch/ari-room-r2-mut2 (git worktree, detached @ 0008a46f9) — REMOVED
  evidence: /home/nea/ensemble-scratch/pytest-ari-room-rebuild/round2/{mutants-A2.txt,leg2-A2.txt}
            /home/nea/ensemble-scratch/pytest-ari-room-rebuild/bt-a2-mut/{guard.out,drop.out,guard.ids,drop.ids}
