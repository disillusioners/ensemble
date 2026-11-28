# Lesson: P11 sanctioned-lane marker — a manager.py hunk without a marker triple-reds three pins

Date: 2026-11-28 · Lane: `fix/scheduled-fire-supervisor-receipt` @ `de0a07b19` · Gate: `.agents/tester/RESULTS/2026-11-28-scheduled-fire-supervisor-receipt-code-gate-head-leg.md`

## What happened
The lane's `daemon/manager.py` edit (redrive_attempts → `INTEGER NOT NULL DEFAULT 0`, migration-comment rename; commits `3535a7730`, `1cafcc2c2`) produced ONE hunk carrying none of the 9 `SANCTIONED_LANE_MARKERS` tokens. `tests/unit/repositories/test_source_gc_repository.py::TestP11BootNoBehaviorChange` has three lane pins (decision / memoir / group-chat) that are the SAME assertion over the SAME helper `_manager_hunks_missing_sanctioned_marker(span)` with `span = rev-list --first-parent --merges -1 HEAD` → `84124b57..HEAD`. One unmarked hunk ⇒ three simultaneous reds. At base the span is empty ⇒ 0 offenders ⇒ pass.

## Diagnostic pattern that worked (read-only, no worktree)
Import the test class and feed it `git diff BASE..<commit>` text through its OWN helper — reproduces each pin's verdict at base and HEAD without checkout or mutation. Distinguish branch-introduced (0 @base → N @HEAD) from upstream-red (identical N @base, @HEAD, @origin/latest).

## Traps
- The frontend tree-level pin (`FRONTEND_UI_LANE_SANCTIONED_BASE=858a85e31`, fixed base) is UPSTREAM-RED since `bd86f6aa7` (68 hunks / 15 paths, present at `origin/latest`); the merge-relative span variant is vacuously clean when the branch has no frontend change. Don't attribute this one to the lane; don't "fix" it in a lane.
- Worker follow-ups after a COMPLETED→revive `send_message` wedged (status running, zero activity) — for one-line follow-ups prefer spawning a fresh worker over reviving.

## Fix (leader-owned; not applied in the read-only gate)
Preferred: add a lane-own token (e.g. `scheduled-fire-supervisor`) to `SANCTIONED_LANE_MARKERS` and tag the hunk with it. Avoid borrowing another lane's token (false attribution — the test file itself forbids the courtesy cross-mention shape at `:1001-:1008`).

## Rule for every lane touching `daemon/manager.py`
Before requesting the code gate, run `pytest tests/unit/repositories/test_source_gc_repository.py -k TestP11BootNoBehaviorChange -q` and confirm the only red is the known upstream frontend tree-level pin.
