# Harness Traps from the Cross-Tree Ari Room Functional Gate (2026-12-05)

Four traps cost real time in the `feature/cross-tree-ari-room` gate (worktree
`/home/nea/ensemble-src-wt-xtree-ari-room`, HEAD `dd3ec08e0`). All four are reusable; none is specific to rooms.

## 1. A blocking event-stream probe kills a worker silently (the A6 hang)

**Symptom:** a TestClient harness seeded its SQLite DB (1.7 MB at 04:09:53Z) and then went silent for ~1 h with
no output; the turn was unrecoverable and the instance had to be terminated.
**Root cause:** `GET …/events` returns `text/event-stream` — a **long-lived generator**. A plain `client.get()`
blocks forever because the stream never closes. Proven afterwards: even `client.stream(...)` with a status-only
read returns RC=124 under `timeout 10` in an isolated subprocess.
**Fix (the pattern to reuse):** whole harness under `timeout 180`; **10 s per probe**; **status-code-only** on any
event-stream route; **`print(..., flush=True)` per probe** so a hang cannot cost the probes that already answered;
`pkill -f "$TMPM/<harness>.py"` scoped to your own scratch path only.
**Rule:** the 200 event-stream control is a nice-to-have, never a requirement — record it as
`SKIPPED — the generator does not terminate by design`.

## 2. `-q` + `-q` ⇒ `-qq` makes collection gates vacuous

**Symptom:** five exact-count collection gates printed nothing / `0` on a correct tree.
**Root cause:** the plan's pytest lines already carry `-q`; appending a house flag list that also contains `-q`
collapses to `-qq`, which suppresses the summary line **and** `--collect-only` node ids.
**Fix:** keep exactly **one** `-q`. Keep the flawed first run's log and report it as a harness artefact, not a
tree FAIL. (A corpus skill now exists: `pytest-double-q-verbosity-trap`.)

## 3. A long multi-shard leg looks identical to a wedged worker

**Symptom:** the watchdog flagged A7 as "stuck 1h" while it was healthy — a single bash call wrapping seven
~4-min shards (31.8k nodes, 8 shards/leg, two legs).
**Decision procedure that saved the run:** inspect before terminating — `utime+stime` delta of the shard pid over
5 s (non-zero ⇒ progressing), the junit files already written, and the `timeout` guard's remaining budget.
**Fix:** run **one tool call per shard**; never a mega-call that wraps a whole leg.

## 4. An incomplete `git archive` base extraction fabricates hundreds of reds

**Symptom:** the first BASE leg produced ~282 reds in shard 0 that were pure provisioning artefacts.
**Root cause:** the extraction omitted `plugins-convention/` (and, by design, `.agents/`, `plugins/`, `frontend/`,
git metadata) — so 204 base-only reds were "the file this test reads is not in the archive", not product failures.
**Fix:** archive the **whole tree minus only the mandated exclusions**; measure first (105 MiB here, ≪ the 1.5 GB
abort); prove `daemon.__file__` resolves inside the extraction; classify base-only reds by **mechanism**, and
remember a gitless BASE makes git-shelling tests vacuous.

## Bonus: a "pristine tree" witness is only git-visible state

A **foreign, unfenced** pytest session ran inside the lane worktree during the gate (13 rewrite-cache `.pyc` +
`.pytest_cache`, scope = `tests/`-root concurrency modules + `tests/e2e`). Every worker of this gate was fenced
(`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`, isolated `PYTEST_BASETEMP`); the writer was not. Consequence:
**`.pyc` and `.pytest_cache` in a shared worktree are not evidence of anything** — trust `HEAD` + `git status
--porcelain` only. Anomaly `b856babb-e8c2-4825-b6f3-696d2f06d45c`.

## Cross-references
- Results: `RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md` (§6b, §6c, §11) and `RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md` (§4 verdict, §5 staged-verification brief).
- Harness discipline (binding): `.agents/shared/planning/cross-tree-ari-room/component-checklist.md` §8.6.

---

# Addendum — post-replay cycle (2026-12-05, after the 171-commit replay)

Five more traps, all paid for in the post-replay check.

## 5. `PYTEST_BASETEMP` is NOT pytest-native in this repo
**Symptom:** scratch dirs still appeared under `$WT/.pytest-scratch/session-*` even with `PYTEST_BASETEMP="$TMPM/pytest"` exported.
**Fix:** the repo's own mechanism is **`ENSEMBLE_PYTEST_SCRATCH_ROOT`** (`tests/conftest.py:50`) — it pins every session basetemp under your root. Set BOTH; the proof is a control run: `$WT/.pytest-scratch` entries before = after = 4, and the new session dir appears only under `$TMPM`.
**Also:** the *pack* scripts are immutable and carry `--ff`, so they cannot take `-p no:cacheprovider` — redirect the cache instead: `PYTEST_ADDOPTS="-o cache_dir=$TMPM/pytest_cache_<pack>"`.

## 6. A revived worker can wedge BEFORE producing a single tool call
**Symptom:** the watchdog fired at 1 h; the instance's `last_activity_at` equalled the revive timestamp and NO assistant turn followed — 76 min of silence.
**How to tell it apart from trap 3 (a healthy long leg):** a healthy long leg has a live process consuming CPU (check the pid's `utime+stime` delta over 5 s). Zero turns after a revive = a real wedge.
**Fix:** terminate and spawn a SELF-CONTAINED replacement (a revived instance's context is not a reliable substitute for a fresh brief); that is the one re-dispatch allowed.

## 7. The daemon can restart mid-wave and refuse dispatches
**Symptom:** `send_message` → `RuntimeError('Manager is shutting down, cannot accept new messages')`. The instance was spawned but its task never arrived.
**Fix:** retry the send once (it succeeds once the manager is back). If the first send fails, the child exists but is UNDISPATCHED — re-send, do NOT respawn (a respawn wastes a slot and loses the queue position). The same restart clears the todo graph: recreate it.

## 8. A whole-tree leg must be projected, and the re-scope threshold must be explicit
**Symptom:** the worker re-scoped a 31.9k-node whole-tree leg against ensure.md's 90-min *advisory*, when the dispatch's re-scope threshold was >150 min — so a leg that was owed got silently narrowed.
**Fix:** state the threshold in the dispatch AND say which budget governs ("the advisory is not the re-scope trigger"); require the worker to quote the threshold it applied. A re-scoped result is not the whole-tree result — say so in the report.

## 9. A "pristine tree" claim must name its base
**Symptom risk:** after a replay, content base-attributable against the OLD base can look lane-caused against the NEW one.
**Fix:** every attribution states the base sha it was executed against. The cheap companion proof that survives a replay: for each path the lane changed, diff the OLD base against the NEW base — if upstream did not touch it, the lane's content is byte-identical across the replay and the earlier whole-tree result carries over (here: 30 of 33 paths lane-exclusive, exactly 3 overlaps).

## Bonus: orphaned scratch from a wedged worker
A terminated worker can leave a 336 MB base extraction behind. Sweep it: verify no live pid holds it (`readlink /proc/*/cwd`, `/proc/*/fd`), then remove and report the freed bytes. The host hit ENOSPC on 2026-12-05 — every wave must leave `/var/tmp` no dirtier than it found it.
