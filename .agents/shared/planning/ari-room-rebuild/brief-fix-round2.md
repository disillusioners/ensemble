# SONIC-MODULE-BRIEF — ari-room-rebuild / FIX ROUND 2 (the commission's ONE fix attempt)

**Base of this round:** `3eb888c17` (the merged lane tip) · **Branch:** `fix/ari-room-round2` (from that tip) ·
**Worktree:** `/home/nea/ensemble-src-wt-ari-room-fix` (absolute; it exists — use it).
**You cannot query the knowledge base.** The design of record is at
`/home/nea/ensemble-src-wt-ari-room-rebuild/.agents/shared/planning/ari-room-rebuild/design.md` + `decisions.md` — read the
sections your items touch (§2.7 for F1; D-ARR-1, D-ARR-4, D-ARR-6, §7 for the mutants).

**YOU DO NOT TOUCH THE HANDOFF OR THE DESIGN/DECISIONS DOCS** — the developer refreshes those. Code + tests only.

## F1 (BLOCKING) — the author-cursor advance must not swallow OTHER seats' unread rows

`daemon/repositories/room/repository.py` `append_message` advances the AUTHOR's own `last_read_seq` to the newly posted seq
(the author-cursor advance). Because that cursor feeds FOUR consumers — the nudge snapshot (`unread = seq > last_read_seq`),
the digest's `_UNREAD_EXCLUDING_SELF_SQL`, the FOR-YOU derivation `_DERIVE_PENDING_FOR_MEMBER_SQL`, and the boot tag
re-derivation `derive_undelivered_tagged` — a member who posts SILENTLY MARKS EVERY OTHER-AUTHORED ROW BELOW THE NEW SEQ AS
READ FOR THEMSELVES: the unread count, the WHO clause, the FOR-YOU rows and the boot recovery of a never-delivered @tag all
lose that seat's message. The substrate's own rule is "under-inclusion would silently drop deliverables".

**THE FIX (the caught-up guard).** Advance the author's `last_read_seq` to the new seq **ONLY IF the author was already caught
up** — i.e. the UPDATE carries `AND last_read_seq >= :seq - 1` (nothing unread below the new seq) on top of the existing
monotonic guard (`last_read_seq < :seq`). If the author had unread rows below the new seq, **the cursor does not move** (the
author's own row is already excluded by the self-exclusion predicates in the snapshot and the digest — the advance was never the
thing that made "your own post is not unread" true).
**ALSO REMOVE THE DURABILITY COUPLING**: today the cursor UPDATE rides the post's transaction, so a cursor fault would roll back
the DURABLE post. Make the advance **best-effort and separate**: the post commits first; the cursor advance then runs in its own
transaction/session and a fault there must NEVER fail or roll back the post (log + swallow, like the lane's other best-effort
witnesses). Keep the advance inside the same per-room write lock the append holds (the lock ordering is the house's).
**Record which choice you made** (guard vs dropping the advance) — the developer writes it into `decisions.md` (D-ARR-1) and
`design.md` §2.7; just tell the developer in your report.

### Tests (the substrate file + the mutant)
`tests/unit/repositories/test_room_default_channel_substrate.py` (M1's file — yours this round):
- (a) a CAUGHT-UP author posts ⇒ the author's `last_read_seq` == the new seq and the author still has no self-unread;
- (b) the GAP case: ari-2's row lands at seq 1 and is UNREAD; the author posts seq 2 ⇒ the author's cursor is **UNCHANGED**,
  `unread == 1`, `unread_authors == ["ari-2"]`, and the DIGEST, the FOR-YOU derivation and `derive_undelivered_tagged` still
  SURFACE ari-2's row (read them and assert — the truth this lane exists to restore);
- (c) re-point the existing pin at `test_room_default_channel_substrate.py:514-551` (it currently pins `unread == 0` after the
  member's post — that expectation IS the defect): the truthful expectation is `unread == 1` and `unread_authors == ["ari-2"]`;
- (d) the MUTANT: removing the caught-up guard (the `last_read_seq >= :seq - 1` conjunct) MUST turn (b) RED. Prove it by
  mutating the source, re-running (b), and restoring the source **byte-exact**. Name it in the report as the re-pointed
  **M4** (the ledger's M4 is re-pointed to this guard: "the author-cursor advance without the caught-up guard").
Keep every other assertion in that file intact; do not weaken a pin to make it pass.

## F2 (minor, authz consistency) — the seat census must obey the same breadth knob

`daemon/routers/rooms.py` `GET /rooms/ari-seat-inventory` answers a NEST-WIDE, CROSS-TREE census (every Ari instance id + status
+ liveness) on `instances:read`, but it does NOT consult the knob the room list consults (`_ALLOW_ANCHORLESS_GLOBAL_LIST`, from
`ENSEMBLE_ALLOW_ANCHORLESS_GLOBAL_LIST`; the module's knob-OFF answer for the room list is `404 instance_not_found`).
**Fix:** the inventory route consults the SAME knob and answers with the SAME knob-OFF shape (`404 instance_not_found`) — a
cross-tree global census is exactly the breadth that knob exists to gate. Add a test that flips the module attribute with
`monkeypatch.setattr` (the house's knob pattern) and asserts the knob-OFF refusal, plus the knob-ON answer still working.
Update the route's module docstring to state the knob gate, and add the knob to the operator section of
`docs/guidelines/guideline-ari-room.md` (one line: the census obeys the same anchor-less global-list knob as the room list).
If you conclude that gating would break the documented operator use, do NOT silently diverge: record the divergence in the route
docstring AND in the guideline doc AND say why in your report.

## F3 (minor) — a stale comment

`tests/unit/tools/test_room_join_verb.py:424` still says the `room_created` ids "read EMPTY today — a PRE-EXISTING defect".
That is NO LONGER true: the fix landed (`daemon/repositories/room/service.py` — the `create_room` broadcast now reads the nested
`room` payload) and the real ids are pinned by `tests/unit/repositories/test_room_created_broadcast.py`. Re-word the comment to
the present truth (the ids are real; the pin lives there). Change NOTHING else in that file.

## F5 (new this round, from the full-suite evidence) — the tool-usage bundle freshness gate is LANE-CAUSED

`tests/unit/tools/test_tool_usage_digest_registration.py::test_committed_bundle_equals_generator_output` **PASSES at the base
`cccfeb009`** and is RED at the lane tip: the lane's additive `room_join` under `daemon/tools` staled the committed bundle
`.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (the gate compares the committed artifact against the generator
output AND the provenance hashes over the `agents` / `daemon/tools` git history).
**Fix:** regenerate the artifact with **its own generator** — NEVER hand-edit it:
```
cd /home/nea/ensemble-src-wt-ari-room-fix && PYTHONPATH=$PWD ./.venv/bin/python scripts/gen_tool_usage_allowlists.py \
  --agents-dir agents --out .agents/shared/planning/tool-usage-metrics-p1/allowlists.json
```
then the gate's own `--verify` must pass, and the test must be GREEN. Do NOT edit `scripts/gen_tool_usage_allowlists.py` (the
generator is NOT yours) and do NOT touch anything else under `scripts/`. Commit the regenerated artifact (pathspec-limited) with
the regenerated content ONLY.

## FENCES (unchanged)

no push / no tag / no stage · no live daemon or room contact · no `.env`/secret touch · **never set `Empress_Love`** (the sweep's
tick may be exercised ONLY through the landed test pattern's in-process monkeypatch of `cached_flag_state`) · never `--force`,
never `rm -rf` of a repo tree, never `git clean` · **no** edits under `agents/`, `scripts/upgrade/`, `releases/`,
`daemon/migrations/` · **never narrow any agent's grants** (no `tools.allow` / `resolve_tool_filter` / privileged-category edit) ·
pathspec-limited commits only (never `git add -A`, never `git stash`).

**FILES (yours this round — disjoint; touch NOTHING else)**
- `daemon/repositories/room/repository.py` (F1 — ONLY the author-cursor advance in `append_message`)
- `daemon/repositories/room/service.py` (F5 — only if the regeneration demands it; it should not)
- `daemon/routers/rooms.py` (F2 — the knob gate + the docstring)
- `docs/guidelines/guideline-ari-room.md` (F2 — the knob line only)
- `tests/unit/repositories/test_room_default_channel_substrate.py` (F1's tests + the re-pointed pin)
- `tests/unit/routers/test_room_seat_inventory_api.py` (F2's knob test)
- `tests/unit/tools/test_room_join_verb.py` (F3 — the comment only)
- `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (F5 — the regenerated artifact)
Do NOT touch: `daemon/services/**`, `daemon/tools/room.py`, `daemon/tools/_tool_registry.py`, any other test file, the handoff,
the design/decisions docs, `test/packs/**`, `.agents/tester/PACKS.md`.

## RUN + REPORT

Run (fences: per-variable `POSTGRES_*`/`OPENAI_API_KEY` scrub — NEVER the `env -u POSTGRES_*` glob; `ENSEMBLE_SELF_ENV=dev`;
BOTH sweeps pinned to 0; `PYTHONDONTWRITEBYTECODE=1`; `PYTHONPATH=$PWD`):
`cd /home/nea/ensemble-src-wt-ari-room-fix && PYTHONPATH=$PWD ./.venv/bin/python -m pytest -p no:cacheprovider -q --color=no
tests/unit/repositories/test_room_default_channel_substrate.py tests/unit/routers/test_room_seat_inventory_api.py
tests/unit/tools/test_room_join_verb.py tests/unit/tools/test_tool_usage_digest_registration.py`
plus the room family (the 71-file set) and the three packs (`bash test/packs/ari_room_rebuild_{a,b,c}_*_unit_test.sh`) — report
their RESULT lines and wall times. Use a fresh `mktemp -d` basetemp per run and delete it after (disk is at 90%).
Commit pathspec-limited; report the [sonic-module-report-v2] shape (MODULE / FILES TOUCHED / WHAT CHANGED / MIGRATION DELTA /
TESTS / MUTANTS — F1's guard mutant RED on (b), byte-exact restore proven / CONCERNS / COMMIT SHA), plain text, under 60 lines.
**Do NOT merge, push or tag** — the developer merges the fix branch.
