# `negatives-cap-dedup` — racy `job_locks` count after the 429 (flaky 1F/3P, not quarantined)

Date: 2026-12-19 · Lane `fix/sidecar-notify-live-creator-refused` · `tests/e2e/live_view_notify_delivery_e2e.py` (cap scenario ~`:3528`)

## Observation (untouched worktree @ `e8ad743af`, `--sidecar-port 19850`)
Run 1 FAIL: `negcap 6th wrote rows: before={job_queue_items 5, message_queue 5, task 5, job_locks 0} after={job_queue_items 5, message_queue 5, task 5, job_locks 1}` — the 6th notify itself returned the correct 429 (`creator_signal: capped`, `Retry-After: 3595`). Retry budget 3× (no code change): PASS / PASS / PASS (107 / 107 / 110 s), with `job_locks` 1→1, 0→0, 0→0 and the dedup repeat reached (`no_changes_since_last_notify`). Classification: flaky by definition (≥1 pass and ≥1 fail), low rate (1F/3P).

## Mechanism
The five accepted notifies are real lane rows that MAIN's worker pool starts processing immediately; `job_locks` is held while a job runs. The scenario counts `job_locks` right after the 429 — a lock acquired by the worker between the before/after counts looks like "the 6th wrote rows". The assertion is comparing the wrong signal: the 429 must not add lane ROWS (`job_queue_items`, `message_queue`, `task`), but `job_locks` is worker activity on pre-existing rows.

## Decision
Not quarantined: auto-skipping a real-boot cap/dedup control costs more coverage than a 1-in-4 count race. Recommended test-code fix (≤ 20 lines, lane-owned): compare row deltas for `job_queue_items/message_queue/task` only, or snapshot `job_locks` per job id (the 429 has no job id), or wait for lane quiescence before counting.
