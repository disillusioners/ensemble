# Disk-watchdog — mutation re-proof receipts at head (3bdefdd23) + Phase J

Lane: `feature/system-disk-metric-alert`, worktree `/home/nea/ensemble-src-wt-disk-watchdog`.
Env: `.venv/bin/python` (3.14.7), pytest 9.0.2, `PYTHONDONTWRITEBYTECODE=1 -p no:cacheprovider`.

Recipe per leg: copy the target file aside → apply ONE mutant → run the pin set
(`--tb=line`) → **RED required** → restore the copy → sha256 equals the pre-mutant sha →
re-run GREEN. A leg whose mutant stays GREEN is a claim, not a guard.

## Part 1 — H2: the five guards re-proven at head 3bdefdd23 (files unchanged since 1d48783f)

Baseline: `tests/unit/services/disk_watchdog/` 179 passed (pre-J), sources/guard/tools 48 passed.

| # | Guard | Mutated site | Mutant | Pin verdict | Restored sha256 (= `git show 1d48783f:<file>`) |
|---|---|---|---|---|---|
| 1 | rule-6 24 h bar | `fences.py:215` | 24 h → 0 h (bar never holds) | RED | `fences.py` `b1c6c122294e52efbb53880285a8853d2d6d080562df4be87862d1108983059a` |
| 2 | census silence | `fences.py:318` | silence window → 0 (never silent) | RED | `fences.py` `b1c6c122294e52efbb53880285a8853d2d6d080562df4be87862d1108983059a` |
| 3 | D1 cancelled-after-entry | `actuation.py:741` | compensation on the cancelled leg removed | RED | `actuation.py` `161ef31417532a77bb2a5f73cec7a8e82e565e0b72e36c5e4e97a3e175a2dcf8` |
| 4 | M12 scan-unreadable | `service.py:1000` | unreadable scan treated as healthy | RED | `service.py` `a25a455dfe67f2f8f3e3094e930275ae1eacc44bcef07fe8b3eb40aa3ed759c9` |
| 5 | M13 None reservation | `actuation.py:488` | None reservation accepted | RED | `actuation.py` `161ef31417532a77bb2a5f73cec7a8e82e565e0b72e36c5e4e97a3e175a2dcf8` |

Result: **5/5 RED**, every restore byte-identical (shas above = the committed blobs at 1d48783f),
baseline GREEN re-run after restore.

H1 (first-boot backstop) at 1d48783f: `test_h1_backstop_starts_on_first_boot` — MUT-H1 (the
`manager.scheduling_service` seam touch removed from `ensure_backstop_schedule`) ⇒ RED
("the scheduling seam was never touched"); restored GREEN.

## Part 2 — Phase J (B1 + corrections) at this commit

Baseline pre-J: `test_i_pins.py` 10 passed. Post-J: 16 passed (6 new real-row / hardening pins).

| Leg | Mutant | Pins | Verdict | Restored sha256 |
|---|---|---|---|---|
| MUT-B1 | I2 predicate reverted to the IMAGINED shape (`state in {"failed","dead","dead_letter"}` or `done and error_message`) | `test_i2_failed_lane_real_row_voids_anchor_with_real_error`, `test_i2_failed_at_lane_real_row_voids_anchor` | **RED ×2** (the `dead` real row stays green under the mutant — `dead` was in the imagined set; the two `done`-shaped real rows are the discriminating pins) | `service.py` `3ae5b952e68f519331b66f81ef343dc1722a510398f1903ebd398773aa4f9a84` |
| MUT-I1h | permissive `getattr(project,"job_queue_paused",False)` default restored | `test_i1_missing_flag_raises` | **RED** | `service.py` `3ae5b952e68f519331b66f81ef343dc1722a510398f1903ebd398773aa4f9a84` |

Real-row shape used by the pins: `daemon/repositories/job_queue/models.py` `JobItem`
(`admission_state` ∈ queued|active|done|dead; `terminal_reason`, `failed_at`, `instance_id`;
NO error field) and `DeadLetterItem.error_message` by `job_id` — the pins construct these
models directly, never a `SimpleNamespace` stand-in.

Full suites at this commit: see the commit message (disk_watchdog + sources/guard/tools).
