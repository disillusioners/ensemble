# HANDOFF — disk-watchdog v2.1 (owner-tap attribution legs, clean deleted-open output, room-relay state-change throttle)

- Commission: disk-watchdog v2.1 (requirements A/B/C/D/E)
- Base: `origin/latest` at plan-open = `168f79f9dd90ec0d03f90ad899d81ce135cf4584` (the commission stated `e2d75af42` / v0.32.110; `origin/latest` had advanced by the satellites-cutover-prep merge — `e2d75af42` is an ancestor)
- Integration branch: `feature/disk-watchdog-v21` — tip `215a98753cb578e730965b570a51cc8ac63c1b3c`
- Module branches (merge order, all `merge --no-ff`, zero conflicts):
  1. `feature/dw21-spawn-hints` @ `1231f7883` (merged `8df8c7ded`, follow-up re-merged into `215a98753`)
  2. `feature/dw21-owner-tap-legs` @ `3ff3aacdd` (merge `7d3d21bfe`)
  3. `feature/dw21-deleted-open` @ `7e1e5b3b0` (merge `7c25f69a2`)
  4. `feature/dw21-room-throttle` @ `ed59dc33c` (merge `6ce1a696d`)
  5. `feature/dw21-docs` @ `66b8b0300` (merge `f5e3f7bc6`)
- Fence honored: NO stage, NO bump, NO tag, NO promote, NO restart, NO live config change. Merged + pushed to `origin/latest` only.

## Files touched across modules

### dw21-spawn-hints (slot 1)
- `daemon/repositories/bash_spawn/path_hints.py` (NEW) — `extract_path_hints(command, cwd)`, `parse_hints`, `load_recent_hints(engine, manager=None, limit=1000)`
- `daemon/repositories/bash_spawn/models.py` — `BashSpawnPathHint` sibling model (`__tablename__ = "bash_spawn_path_hints"`)
- `daemon/repositories/bash_spawn/repository.py` — `insert_open_row(..., path_hints=, cwd=)`, `list_recent_hints`, `prune_hints_older_than` (called from `prune_reaped_older_than`)
- `daemon/repositories/bash_spawn/__init__.py` — exports
- `daemon/migrations/versions/20261220_120000_create_bash_spawn_path_hints.sql` (NEW, additive, UP/DOWN)
- `daemon/manager.py` — late-import registration of `BashSpawnPathHint` beside `BashSpawnRecord` in the metadata block (one import + one assert)
- `daemon/tools/bash.py` — durable-stamp call site only: local import of `extract_path_hints`, `extract_path_hints(command, workdir)` → `path_hints=`, `cwd=`
- `tests/repositories/test_bash_spawn_path_hints.py` (NEW)

### dw21-owner-tap-legs (slot 2)
- `daemon/services/disk_watchdog/owner_tap.py` — three legs in `attribute()` (`holder-cgroup` → `spawn-path-hint` → `spawn-cwd`), `_spawn_window`, `_hint_rows`, `_hint_matches`, `_hint_instance`, `_spawn_cwd_instance`; dead `_spawn_event_instance`/`spawn-cmdline` retired; `run_owner_tap` result gains `legs` counts
- `tests/unit/services/disk_watchdog/test_owner_tap.py` — OT2 re-pointed at hint rows
- `tests/unit/services/disk_watchdog/test_owner_tap_attribution_legs.py` (NEW)

### dw21-deleted-open (slot 3)
- `daemon/services/disk_watchdog/deleted_open.py` — per-pid holder dedup (max-bytes fd, `fd_count`), sort/top_n after dedup, zero-entry `[]` from `format_deleted_open_lines`, `×N fds` rendering, UNAVAILABLE/None preserved
- `tests/unit/services/disk_watchdog/test_deleted_open.py`

### dw21-room-throttle (slot 4)
- `daemon/services/disk_watchdog/alerts.py` — `ROOM_DIGEST_INTERVAL_S = 1800.0`, `ROOM_STATE_CAP = 64`, `AlertOutcome.room_decision`, `emit(..., room_key=, room_state=, room_mute=)` gate (`_reserve_room`/`_undo_room`/`_trim_room_map`), `payload["room_decision"]` on a copy
- `daemon/services/disk_watchdog/service.py` — `_alert_once(..., room_key=, room_state=, room_mute=)`; per-site room keys; `_owner_tap_room_state`; deleted-open empty-lines skip + threshold mute; NEW `_maybe_alert_level_transition(verdict)` called from `_on_sample`
- `tests/unit/services/disk_watchdog/test_room_throttle.py` (NEW)

### dw21-docs (slot 5)
- `docs/runbooks/disk-watchdog.md` — §4 room-relay rule, §5 attribution legs, §5b clean deleted-open output, §10 evidence surfaces
- `docs/guidelines/guideline-disk-watchdog-trigger-matrix.md` — §2.5 room-relay decision, §4 rules (legs + retired leg + throttle), §5/§6 pointers

### Integration
- `.agents/shared/planning/sonic-team/disk-watchdog-v21/HANDOFF.md` (this file)

## What changed

**A. Owner-tap attribution that works after the creator exits.**
- Root cause (verified at base): `owner_tap.py:506-528` matched `path not in command_sanitized`, but `daemon/tools/bash.py::_sanitize_command_for_registry` keeps only argv[0] for string commands (POK `forensics-04`) — the leg could never fire; finished leftovers were unattributable by construction (live: entries=14, notices_sent=0, unattributed=14).
- NEW sibling table `bash_spawn_path_hints` (one row per bash spawn with hints/cwd, `tracking_id` named-unique, `created_at` indexed, JSON `path_hints`, JSONBType precedent), written in the SAME Session/commit as the spawn row (`insert_open_row(..., path_hints=, cwd=)`); brand-new table ⇒ PG via `create_all` (model registered in `daemon/manager.py`), SQLite via the additive migration `20261220_120000`; NO `_ensure_postgres_columns` mirror (house convention); hint rows pruned by `prune_hints_older_than` from `prune_reaped_older_than`.
- Privacy fence in `extract_path_hints`: whitespace tokens (string form; list-form items split on whitespace too — follow-up after the integration quick-check found `sh -c` list-form scripts yielded nothing), quote strip, env-assignment tokens DROPPED (`NAME=value` — never env values), strict `/tmp/` prefix (bare `/tmp` and `normpath` escapes rejected), tokens >256 chars dropped (not truncated), dedupe, cap 16; `cwd` kept only when absolute+normalized under `/tmp/` (a cwd outside /tmp can never attribute and stays out of the record). Never reads file contents; raw command never logged.
- `attribute()` legs in order, first match (rows newest-first) wins: (a) `holder-cgroup` (unchanged); (b) `spawn-path-hint` — hint equals the entry, is a parent of it, or is inside it, and the spawn's `created_at` is inside the entry's creation window (mtime − 24 h … mtime + 1 h); (c) `spawn-cwd` — the recorded cwd IS the entry or is inside it (`_inside(cwd, entry)` — per the commission's "cwd lies under the entry"; the brief's literal expression was inverted and was corrected by the owning coder), inside the same window.
- `run_owner_tap` result gains `legs` = `{holder-cgroup, spawn-path-hint, spawn-cwd, unattributed}` counting every scanned entry by evidence. Rate limit unchanged (one notice per owner per 6 h, durable notice ledger); NOTIFY-ONLY unchanged (never deletes, never kills). Unattributable BY DESIGN: no live holder AND no recorded hint/cwd naming it (entries predating v2.1, non-bash-tool creators, commands that never named the path, paths outside /tmp).

**B. Clean deleted-open output.**
- `scan_deleted_open`: one holder per PID (`bytes` = max over its fds, `path` = the max-bytes fd's path, `fd_count`); FD-count stats (`deleted_open_bytes`, `sized_entries`, `count_only_entries`, `lower_bound`) unchanged; sort + `top_n` after dedup; deterministic fd ordering (numeric sort, not listdir order).
- `format_deleted_open_lines`: zero entries ⇒ `[]` (a measured zero is silence, never "0.0 B across 0 entries"); UNAVAILABLE line and `total is None` unchanged (never a false 0); holder lines append `×N fds` when `fd_count > 1`.
- `service._emit_deleted_open`: when `lines` is empty, records nothing and returns (no placeholder text, no alert row for a measured zero).

**C. Room relay posts on STATE CHANGE only.**
- `Alerter.emit(room_key=, room_state=, room_mute=)`: per-key token (state) in an in-memory map (cap 64, oldest dropped), one global digest clock per Alerter. Decision vocabulary `posted | digest | skipped | muted | failed | unavailable` (new `AlertOutcome.room_decision`); `posted` on first sight or token change; `digest` (`"[digest] " + body`) at most ONCE per `ROOM_DIGEST_INTERVAL_S = 1800` s globally while a state persists; `skipped` otherwise; a failed/unavailable post UNDOES the reservation so the next identical emission retries; `room_mute` posts nothing.
- Rows (`payload["room_decision"]` on a copy), anomaly ledger, watcher fan-out and board cards keep recording EVERY emission — no data loss; only the room leg is throttled.
- Per-site keys: fence refusal = `decision.reason_text` (same reason suppressed, changed reason posted); dispatch = `lane_ref`; settled = `lane_ref:outcome`; dispatch refused = `refused_reason`; critical notice = `notified_at or "skipped"`; deleted-open = muted at/below threshold, `"above:" + sha1(sorted (pid, bytes))[:16]` above it (UNAVAILABLE estimate left unmuted — said once, re-said on error change); owner-tap = sha1 over sorted `path:outcome` pairs + counts; health/failure sites = `room_key="health"`.
- NEW `_maybe_alert_level_transition(verdict)` in `_on_sample` (first observation records only): emits a transition alert on level change (`none → cap → critical → back`, level vocabulary of the evaluator), `state="resolved"` on the way back, `room_key="verdict"`, `room_state=<new level>`.
- Unchanged: the 14 locked settings, the trigger matrix (manual always bypasses; timer keeps the 24 h rule; the 95% metric event runs right away), one-lane-in-flight, every fail-closed refusal, dispatch decisions/fences/backoff, K4(a) (no subprocess in package code).

**E. Docs.** Runbook and trigger-matrix guideline updated to the above; the retired command-line leg's literal name is absent; no knob table rows changed ("no new knob was added"; `ROOM_DIGEST_INTERVAL_S` is a code constant in `alerts.py`).

## What is UNTESTED

- **PostgreSQL leg not run** (no PG in this lane): the new table's `create_all` path, the extended `insert_open_row`, `prune_hints_older_than` and the migration are verified on SQLite only. Analysis of `tests/postgres/test_bash_spawn_repository_pg.py` says unaffected (`_insert` passes no hints ⇒ no hint row; the PG engine drop_all+create_all covers full metadata; the autouse truncate enumerates metadata; `prune_reaped_older_than`'s new DELETE is a clean no-op there) — NOT executed.
- **Live daemon behaviour** (no boot/restart/live-config per the fence): the 600 s scan cadence, the room throttle under a real persistent breach, and the "restart re-posts a persistent state once" caveat were not observed live.
- **Real room service `append_message` under the `[digest] ` prefix** — exercised via a recording fake only.
- **Concurrency** — the Alerter reservation/undo under a lock is unit-tested; truly simultaneous emits from different threads were not stress-tested.
- **Leg (a) holder-cgroup** — covered by the existing unit tests; the merged-tree fixture run used an empty `proc_root` (legs b/c focused).
- **Real multi-fd `/proc` dedup** — exercised via fake proc trees only.
- **Pre-existing reds reported by the M1 coder on this base** (NOT this lane's files): `tests/unit/services/test_bash_spawn_reaper.py` ×3 (`refused:start-time-gate`), `tests/unit/services/test_bash_spawn_reaper_boot.py::test_m5` (`refused:env-mismatch`), an anomaly-report census pin (121 vs 164 at base) — reported as anomalies `943bc677` / `c57bbef8`; they were not re-verified at base (no stash/checkout permitted).
- **Extractor inherent limit** — no shell parsing: a multi-word env value `FOO="a /tmp/x"` can leave a non-leading word as a hint; a list-form single path containing a space yields its first segment. Documented in the module docstring.
- **The M1↔M2 seam fixture run** was executed by the developer on the merged tree (see "How to verify"), not by a unit test in either module.

## Known risks

- A persistent identical state still produces ONE `[digest]` room line per 30 min (by design, global across keys) — the flood collapses from ~1 line per scan/site to at most 1 digest line per 30 min.
- A flapping verdict (cap↔none within the window) posts every transition by design (state compared to the last posted state).
- The Alerter gate is in-memory: a daemon restart may re-post a persistent state once. `daemon/api.py` boot-time one-shot Alerter instances are outside the throttle (fresh Alerter per report ⇒ first emission posts) — unchanged behavior, out of this lane's files.
- Hint-row atomicity: a hint-row insert failure aborts the spawn row too (same transaction); at the bash tool the whole stamp is fail-open (logged, tool result unchanged).
- `daemon/tools/bash.py` does a local import of the path-hints module at first spawn (executes the bash_spawn package `__init__` / sqlmodel chain at runtime, not at module import time).
- Hint rows accumulate one per spawn-with-hints/cwd; bounded by the 30-day prune (called from the reaped-row retention prune) — an un-reaped open row's hint row is pruned by age regardless.
- `bash_spawn_path_hints` is keyed by `tracking_id` (unique); a duplicate tracking_id is a unique violation that would fail the spawn row anyway.
- Integration note: the brief for leg (c) carried an inverted expression (`_inside(entry_path, row.cwd)`); the owning coder implemented `_inside(row.cwd, entry_path)` per the commission ("cwd lies under the entry"). The fixture's case H (cwd = parent of entry) pins that a parent cwd does NOT attribute.
- Docs state the behavior; any drift between docs and code after a future edit is not gate-enforced.

## How to verify

On the merged tree (`feature/disk-watchdog-v21` @ `215a98753`), from the worktree root with
`PY=/home/nea/ensemble-src/.venv/bin/python` (read-only) and
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0 PYTHONDONTWRITEBYTECODE=1 env -u ENSEMBLE_BASH_TRACKING_ID`:

```
$PY -m pytest tests/unit/services/disk_watchdog/ tests/repositories/test_bash_spawn_path_hints.py \
    tests/repositories/test_bash_spawn_repository.py tests/tools/test_bash_spawn_stamp.py \
    tests/unit/test_memoir_schema_contract.py -q -p no:cacheprovider
# recorded on 215a98753: 652 passed
```

- `env -u ENSEMBLE_BASH_TRACKING_ID` is required: an ambient tracking id reddens 2 stamp tests (POK `testharness-01`).
- Import smoke: `$PY -c "import daemon.manager; from daemon.repositories.bash_spawn.models import BashSpawnPathHint; from sqlmodel import SQLModel; print(BashSpawnPathHint.__tablename__ in SQLModel.metadata.tables)"` → `True`.
- Extractor fence spot-check:
  `$PY -c "from daemon.repositories.bash_spawn.path_hints import extract_path_hints as e; print(e(['/bin/sh','-c','cat /tmp/list.txt'])); print(e(['env','FOO=/tmp/secret.csv','tar','cf','/tmp/out.tar'])); print(e(['sh','-c','cat /tmp/../etc/passwd /var/tmp/x'])); print(e(['bash','-c','echo OPENAI_API_KEY=sk-live; cp /tmp/a /tmp/b']))"`
  → `(['/tmp/list.txt'], None)` / `(['/tmp/out.tar'], None)` / `([], None)` / `(['/tmp/a', '/tmp/b'], None)`.
- Docs sanity: `grep -n "spawn-cmdline" docs/runbooks/disk-watchdog.md docs/guidelines/guideline-disk-watchdog-trigger-matrix.md` → no match.

### Fixture attribution run (developer quick-check on the merged tree, tip `215a98753`)

In-memory SQLite with the real `BashSpawnRecord`/`BashSpawnPathHint`/`DiskWatchdogNotice` tables, rows written through the real `BashSpawnRepository.insert_open_row(..., path_hints=, cwd=)`, entries created in a self-cleaning scratch root, `scan_tmp_entries(1, tmp_root=…)` + `attribute(entry, engine, None, proc_root=<empty>)` (leg (a) disabled for the table):

| entry | expected leg | observed instance | observed evidence |
|---|---|---|---|
| `A.bin` (hint names the entry) | (b) spawn-path-hint | `inst-A` | `spawn-path-hint` |
| `B/` (hint names `B/sub/out.csv`, a child) | (b) spawn-path-hint | `inst-B` | `spawn-path-hint` |
| `C/` (cwd `C/work`, under the entry) | (c) spawn-cwd | `inst-C` | `spawn-cwd` |
| `D.bin` (hint row 25 h before the entry's mtime) | — outside window | — | unattributed |
| `E.bin` (hint names an unrelated path) | — | — | unattributed |
| `F/` (cwd row newer; hint row older) | (b) wins by precedence | `inst-F-hint` | `spawn-path-hint` |
| `G.bin` (two matching hint rows) | (b) most recent wins | `inst-G-new` | `spawn-path-hint` |
| `H/` (cwd = PARENT of the entry) | — leg (c) needs cwd inside | — | unattributed |

`run_owner_tap` on the same fixture: run #1 `legs = {holder-cgroup: 0, spawn-path-hint: 4, spawn-cwd: 1, unattributed: 3}`, `notices_sent = 5`; run #2 (same owners, < 6 h) `notices_sent = 0`, 5 entries `rate-limited`, total enqueue calls still 5 (rate limit unchanged). All 8/8 row expectations matched.

**Unattributable by design:** an entry with no live holder AND no recorded hint naming it/its parent/a child AND no recorded cwd inside it — entries predating this feature, creators other than the bash tool, commands that never named the path (or named it outside `/tmp`). They are listed for the human and never guessed.

## Bash-raises used

none — every command ran under the 600 s default (longest 83 s); no raise was needed for merges or checks.

## Complexity self-assessment

**medium** (the verdict raised at plan-open before any dispatch; no handover override). Additive sibling table + additive migration; a contained in-memory relay gate in `alerts.py` with per-site keys in `service.py`; two attribution legs over an additive read API; docs. No change to the fourteen locked settings, the trigger matrix, fences, dispatch decisions, one-lane-in-flight or any fail-closed refusal; no stage/tag/bump/restart. Five modules, disjoint files, merged in slot order with zero conflicts.
