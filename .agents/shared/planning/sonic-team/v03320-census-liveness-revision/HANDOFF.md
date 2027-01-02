# HANDOFF-v2 — v0.33.20 (the census-liveness REVISION — the release vehicle)

- Commission: `v03320-census-liveness-revision` (the re-dispatch after v0.33.18's `REVIEW: NEEDS-REVISION`). **STAGE NOT RUN — PENDING the review + test wave (the operator's leg).**
- Task worktree: `/home/nea/ensemble-src-wt-v03320-cut` · branch `release/v0.33.20-cut` · HANDOFF path (repo-root-relative): `.agents/shared/planning/sonic-team/v03320-census-liveness-revision/HANDOFF.md`.
- Content merge **M2** = `227b3792d623456148a0a6adc0e688a6f3584168` (parents: `3770e756e46a31fa48ea90f8dbac7bf9a0c923c7` = `origin/latest` at merge time, + `ca2869f06e6b66699c5218c6866b938f7e51ee63` = the census-bound fix). M2 is the merge that INTRODUCED this release's content into the trunk lineage.
- Vehicle commit **B** (THE TAG TARGET) = `ed72aea4bcd51cfee631e48b882ca71348f6d0c8` (parents: **M2**, `8a1faec68604061749331b59d5e1a0fcc6f23d9e` = the module chain). `B^1 == M2`, so the shipped CHANGELOG's recipe (`git rev-parse v0.33.20^{commit}^1`) is literally true.
- Annotated tag `v0.33.20`: object `a7f74f727b1943c0032ab312a40b4651302b6cf2`, peel `ed72aea4bcd51cfee631e48b882ca71348f6d0c8` (= B = `origin/latest`).
- Pushed refs (readback): `refs/heads/latest` = `ed72aea4bcd51cfee631e48b882ca71348f6d0c8`; `refs/tags/v0.33.20` = `a7f74f727b1943c0032ab312a40b4651302b6cf2` + peel `ed72aea4bcd51cfee631e48b882ca71348f6d0c8`. Module branches pushed so nothing is worktree-only: `refs/heads/release/v0.33.20-fix` = `ca2869f06e6b66699c5218c6866b938f7e51ee63`, `refs/heads/release/v0.33.20-vehicle` = `c6f2f703c14f82045ebf6cfe8413cfa5aa0253c7`.
- **THE SLOT — 0.33.20, derived live** (the remote carried no `v0.33.20` tag at push time). **v0.33.18 AND v0.33.19 ARE OPERATOR-QUARANTINED** (both carry the census commit `139d5961` with verdict NEEDS-REVISION — unbounded in time + diverging from the house leg; rule 3 binds in EVERY mode, `fences.py:1224`); neither can be promoted. **v0.33.17 (staged, verified, empty migration delta) remains the newest ADMISSIBLE candidate** until v0.33.20 is staged and verified. A pushed tag is NEVER re-cut.

## Files touched across modules

**m1 — v03320-census-bound** (branch `release/v0.33.20-fix`, tip `ca2869f06e6b66699c5218c6866b938f7e51ee63`, 2 files, exclusive):
- `daemon/services/disk_watchdog/storage.py` — the census's liveness-extended population re-aligned with the house's approved owner leg; the mirrored house constants; `_live_instance_statuses` removed.
- `tests/unit/services/disk_watchdog/test_census_carriers.py` — the refreshed liveness fixtures, 13 new mutation-sensitive pins, the house parity pin, and the binding acceptance test.

**m2 — v03320-vehicle-changelog** (branch `release/v0.33.20-vehicle`, tip `c6f2f703c14f82045ebf6cfe8413cfa5aa0253c7`, 7 files, exclusive):
- `daemon/__init__.py`, `pyproject.toml`, `uv.lock`, `tests/test_api.py` — the four version sites 0.33.19 -> 0.33.20.
- `daemon/tools/upgrade_tools.py` (`PIPELINE_SCRIPTS_FLOOR_COMMIT`) + `scripts/upgrade/lib.sh` (`PIPELINE_SCRIPTS_REV`) — the floor PAIR re-pinned TOGETHER to M2.
- `CHANGELOG.md` — the `## [v0.33.20]` entry (+15 lines, additions-only).

**Integration (this lane, one write):** `.agents/shared/planning/sonic-team/v03320-census-liveness-revision/HANDOFF.md` — this file.

## What changed

**THE FIX — the census's owner leg is re-aligned with the house's APPROVED rule 3.** The review's blocking finding on v0.33.18 was that the new population's owner-liveness rule was UNBOUNDED IN TIME and DIVERGED from the house's approved leg for the IDENTICAL population. The census's liveness-extended population now counts a TERMINAL receipt IFF its owner is `paused` (house A1 — a paused instance holds the claim whatever its stamp says, because its stamp freezes at pause time) OR the owner is ENGAGED and FRESH (house A2/A3 — `age(instances.last_activity_at) <= CENSUS_OWNER_IDLE_GRACE_S`, the house's 6 h idle grace). A `waiting`/`queued` owner NEVER counts (house `KNOWN_NON_ENGAGED_INSTANCE_STATES`); a TERMINAL owner never counts; a STALE engaged owner never counts; an engaged owner with NO `last_activity_at` never counts (house leg A: an unreadable owner does not resurrect a terminal row, so UNKNOWN and DEAD collapse to the same verdict here).
- **The house's constants are MIRRORED, not derived:** `CENSUS_ENGAGED_INSTANCE_STATES` (`scripts/maintenance/disk_inflight_detector.py:578`), `CENSUS_PAUSED_INSTANCE_STATE` (`:581`), `CENSUS_NON_ENGAGED_INSTANCE_STATES` (`:588`), `CENSUS_OWNER_IDLE_GRACE_S` = 6*3600 (`:632`). The daemon must not import from `scripts/` — no precedent, and the daemon wheel does not ship `scripts/` — so the constants are mirrored verbatim and a **PARITY PIN** loads the house script via `importlib` and goes RED if the house leg ever moves. The v0.33.18 shape instead derived the owner set from the daemon's canonical mission vocabulary (`_STATUS_CANONICAL_MAP`), which the review ruled divergent: it COUNTED waiting/queued owners, DROPPED paused, and carried NO freshness bound — a wedged or abandoned owner held the census forever, and rule 3 applies in EVERY mode, so a stale holder could seal the reclaim path permanently.
- The predicate lives in the SAME SQL query (INNER JOIN + owner predicate), so the `.limit` bound still applies AFTER the filter — the bounded set is "live lanes", never "the N most recent terminal rows". The census's KIND machinery (`kind_hint`, the frozen grammar, the precedence own-token -> live kinded child -> hint) is UNTOUCHED.
- **One portability catch worth naming:** the existing ISO-string cutoff idiom would have silently matched NOTHING on SQLite (`instances.last_activity_at` is a TIMESTAMP column; a `'T'`-stamped TEXT bind does not compare), so the cutoff is bound back as a naive datetime — correct on both SQLite (the test engine) and PostgreSQL (production).

**THE RELEASE VEHICLE.** The four version sites moved 0.33.19 -> 0.33.20 via the project's single writer `scripts/bump_version.py patch` (commit `a1ba70048`, house message, EXACTLY the 4 version files). The floor PAIR was re-pinned TOGETHER to the SAME sha by the project's single writer `scripts/bump-pipeline-floor.sh 227b3792d623456148a0a6adc0e688a6f3584168` (commit `a247a7287`, EXACTLY the 2 floor files): both `daemon/tools/upgrade_tools.py:5600` and `scripts/upgrade/lib.sh:108` read `227b3792d623456148a0a6adc0e688a6f3584168` — EQUAL to each other, and that sha IS an ancestor of the release commit. **The floor names the MERGE, never the bump: a commit cannot contain its own sha.** The `## [v0.33.20]` CHANGELOG entry was authored in the `## [v0.33.19]` house form (commit `c6f2f703c`, +15 lines, additions-only, the `## [v0.33.19]`/`## [v0.33.18]` entries and the four deep `## [Unreleased]` headings byte-untouched).

**THE MEASURED EVIDENCE + MUTATION PROOF.** The census test file is 60 passed (47 pre-existing + 13 new cases); the whole package `tests/unit/services/disk_watchdog/` is 822 passed / 3 failed (the SAME 3 pre-existing reds as the pristine base); the adjacent host-facts/sweep suites are 40 failed / 139 passed (IDENTICAL to the base). MUTATION PROOF, measured RED and reverted byte-identically: dropping the age predicate -> 4 pins RED; widening the owner set to include waiting/queued -> 4 pins RED; dropping `paused` -> 4 pins RED.

**THE BINDING ACCEPTANCE TEST.** The census's COUNT is re-derived from the SAME carriers it reads, via the census lane's own count SQL (the documented instrument, with the freshness bound expressed portably as a bound cutoff parameter), so the test proves the COUNT and not a proxy — with the bound inside it: a stale `last_activity_at` carrier drops OUT of the count, a paused owner stays IN, waiting/queued are NEVER in.

**THE MEASURED POPULATION (read-only on the live DB, 2027-01-02 11:04Z, `ensemble_prod`, inside an explicit READ ONLY transaction).** The OLD v0.33.18 population and the NEW house-aligned population are **BOTH 225 rows today** — 3 distinct owner instances, owner ages 0.05-0.08 h, ALL 225 rows `job_type='message'` mirror rows; the terminal-receipt population by owner status is completed 8509 / running 223 / error 50 / terminated 44 / waiting_children 2; **ZERO engaged owners are stale today**. So the fix changes NOTHING in today's count and BOUNDS the population IN TIME: the divergence the review found was a FORWARD hazard (a wedged running owner, a stale idle/queued owner, a paused owner). The reviewer had flagged the blast radius as unmeasured at ship time — it is measured now.

**THE MIGRATION DELTA — NOT EMPTY, exactly ONE migration in the v0.33.17 -> v0.33.20 range** (`git diff --name-only 1e24a5f8..<tip> -- daemon/migrations/versions/` = 1): `daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql` — two `ALTER TABLE board_items ADD COLUMN quick_ref_job_id / quick_ref_instance_id TEXT` (nullable, no default, no constraint, no FK, no index) plus a DOWN block that DROPs them; the DOWN block is NEVER executed on the apply path. **The operator's `ENSEMBLE_ROLLBACK_SAFE=1` adjudication carries forward on the SAME EXPAND-ONLY basis (it is NOT an empty-delta rationale, and the empty-delta wording is restated nowhere):** rollback v0.33.20 -> v0.33.17 is compatible because v0.33.17 reads `board_items` via SQLModel `select(BoardItem)` with an explicit column list, its inserts name their columns, both new columns are nullable TEXT with no constraint, and the `schema_migrations` ledger row is inert to the v0.33.17 runner; there are **ZERO positional readers IN CODE** (no `SELECT * FROM board_items` in any code path — the only grep hits are PROSE in the changelog/handoff entries); the PostgreSQL path is the `daemon/manager.py` `_ensure_postgres_columns` `ADD COLUMN IF NOT EXISTS` mirror.

**THE STAGE — PENDING (NOT RUN).** This lane deliberately did NOT stage: the operator's ruling is no stage until the revision passes review AND test. The stage step is the operator's, with:
    ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=v0.33.20 bash scripts/upgrade/stage.sh live
run from a tree detached at `v0.33.20`. **The L1 tip-identity gate requires `HEAD == origin/latest == tag` — so `origin/latest` is deliberately still the tag peel `ed72aea4`, and this HANDOFF commit is NOT pushed to `latest` (it rides `refs/heads/release/v0.33.20-cut` instead); pushing it to `latest` would move the tip past the tag and make the stage refuse `non-tip-tree`.** The expected receipt (the disclosure the operator must relay):
    rollback_safe=true source=explicit=true contains_contract_phase=true known_schema_gen=20270102_120000_add_board_quick_ref_columns.sql — expand-only delta (+2 nullable TEXT cols on board_items); DROP COLUMN tokens are the DOWN block only and never executed on apply; rollback to v0.33.17 verified compatible against its SQLModel column list.
(`contains_contract_phase=true` is EXPECTED: the stage gate's full-history grep matches the DOWN block, so `stage.sh` exits 78 without the explicit `ENSEMBLE_ROLLBACK_SAFE=1` — which is exactly the operator-approved adjudication above.)

**Fences honoured.** NO stage, NO promote, NO arm, NO nonce, NO `.env` write, NO daemon restart, NO DB write (read-only SELECTs only, inside a READ ONLY transaction), NO migration of its own, NO deletion of any release or other lane's tree, NO disk-watchdog trigger, NO hand-edit under `/home/nea/agents-ensemble/releases/`, NO `git add -A`, NO `git stash`, NO force-push, NO `git push --tags`.

## What is UNTESTED

- **THE RELEASE TREE WAS NOT TESTED BY THIS LANE.** The verify wave (review + test) is the LEADER's leg on the new tip, with a FRESH reviewer and a FRESH tester; it had not run when this HANDOFF was authored. The only test runs in this lane are the module's own: the census file 60 passed, the package 822 passed / 3 failed (pre-existing), the adjacent suites 40 failed / 139 passed (identical to base), plus the narrow version-gate self-check on the vehicle module's tree.
- **The `uv sync` leg of the version bump was STUBBED to a no-op** (`/tmp/v03320-nouvstub/uv`, `#!/bin/sh\nexit 0`, placed FIRST on PATH for `scripts/bump_version.py patch`): no network resolve, no `uv lock`, no `.venv` in the module worktree. The writer's own regex performed the ONE `uv.lock` version-line edit — the same shape as the v0.33.17 cut's disclosed precedent. **`uv lock` / `uv sync` were NEVER run against `uv.lock`, so its consistency with a freshly-resolved lock is UNVERIFIED by tooling.**
- **The census fix was NEVER exercised against the live PostgreSQL database or the running daemon** — every leg ran on the in-memory SQLite fixture. The `INNER JOIN instances`, the timestamp comparison and the `status` predicate have never run on PostgreSQL: no query plan, no row count, no latency measurement. The live-DB numbers above come from the integrator's read-only COUNT SQL, not from running the census itself.
- **The census's fix was NOT exercised end-to-end against a live reclaim lane** — no lane was dispatched, and the disk watchdog was NOT triggered at all.
- **The double-carrier shape has no committed test** and the `paused` owner's long-pause case is asserted only at the census layer (house A1); the double-carrier risk is LIVE and measured: all 225 rows of the population are `job_type='message'` mirror rows from only 3 owner instances.
- **The precedence conflict is pinned only at the classifier layer** — the own-token-beats-hint and live-child-beats-hint legs were closed by an AD-HOC check in the census lane (not a committed test).
- **Rule 6's blindness to a tokenless-commission lane is NOT tested and NOT fixed** — by design (the commission forbids touching any gate).
- **The shared venv's editable install points at a STALE tree** (`/home/nea/ensemble-src-wt-empress-lovely-care-merge`) — NOT this release's tree and NOT the trunk. Any test run that does not pin `PYTHONPATH` to the tree under test will import a DIFFERENT tree's code. **The verify wave MUST pin `PYTHONPATH`.**
- **The 3 pre-existing reds in `tests/unit/services/disk_watchdog/` and the 40 in the host-facts/sweep suites were NOT diagnosed** — they are byte-identical on the pristine base (a BASE property, not caused by this cut).
- **The staged artifact does not exist yet** — no binary was built, no FE was rebuilt, no provenance sidecar was written, and no release directory was created for v0.33.20.

## Known risks

- **THE CLI MIRROR WAS NOT MODIFIED — and that is the point.** `scripts/maintenance/disk_inflight_detector.py` IS the reference leg the census now mirrors, so after this fix the two AGREE on the terminal-receipt population (the review's "the two rule-3 implementations disagree in both directions" was a property of the v0.33.18 shape, which this cut removes). **THE RESIDUAL:** the CLI's scope filter (project/agent), its Python-side probe and its UNKNOWN-hold semantics in the NON-TERMINAL leg (B) are NOT shared code with the daemon's SQL predicate — the parity pin pins the CONSTANTS, not the two code paths. A future change to the house leg's probe SEMANTICS (not its constants) would NOT be caught by the pin.
- **A PAUSED OWNER STILL COUNTS FOREVER.** House A1 is deliberate ("paused holds the claim" — a forgotten pause is a VISIBLE, human-clearable lock, the safe direction), and the revision spec requires it. But a paused owner whose stamp froze days ago still holds the census, and rule 3 applies in EVERY mode — so a paused lane can seal the reclaim path until the instance is terminated. This is the house's accepted trade, not an oversight; it is named here so nobody re-litigates it by accident.
- **THE MEASURED POPULATION IS 225 MIRROR ROWS FROM 3 OWNERS.** The census lane's named top risk survives this cut: a `job_type='message'` row is a TRANSPORT receipt, not a lane, yet it satisfies the terminal-receipt predicate whenever its owner is engaged and fresh, so one instance can yield MANY carriers for one mission (`census.counts` can show far more than the number of live missions). The census's `limit=500` can also be crowded by mirror rows. **Unchanged by this cut** (the fix bounds TIME, not the mirror-row shape) and NOT measured against a live dispatch.
- **`uv.lock` was never re-resolved** (the `uv sync` leg was stubbed) — only the `ensemble` package's own version line changed and no dependency changed, so the lock stays consistent by inspection only.
- **The bump commit's message was amended by hand** to the house form (as the brief prescribed); the amend changed ONLY the message and the writer's pre-amend commit is orphaned.
- **The floor pair now names a MERGE commit** (`227b3792d`) — the house rule (the floor names the merge that introduced the content) and the stage's floor/stamp gates accept it, but any tooling that expects a non-merge floor sha should be checked.
- **THE STAGE IS PENDING, so v0.33.20 is NOT yet admissible.** Until it is staged AND verified, **v0.33.17 is the newest admissible candidate**; v0.33.18 and v0.33.19 are QUARANTINED and their release directories are HELD by retention (staged-awaiting-ceremony-no-promoted-descendant) until a version-greater release is PROMOTED.
- **`origin/latest` moved during the lane** (`6db7dae0` -> `3770e756e`, the v0.33.19 vehicle + its handoff). The cut was taken off the ADVANCED trunk (`3770e756e` is M2's first parent), so the advance is merged IN, never rebased; the trunk was re-checked immediately before the push and had NOT moved again. The migration delta was re-measured against the tip this release actually carries.

## How to verify

On the MERGED release tree (`ed72aea4bcd51cfee631e48b882ca71348f6d0c8`; the release tip is named by RECIPE: `git rev-parse v0.33.20^{commit}`), with `PYTHONPATH` PINNED to the tree under test and the house per-variable `POSTGRES_*` scrub (`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT`):

    # the census pins — 60 passed (47 pre-existing + 13 new cases)
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/unit/services/disk_watchdog/test_census_carriers.py -q -p no:cacheprovider
    # the whole disk-watchdog package — 822 passed, 3 failed (the 3 are PRE-EXISTING on the pristine base)
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
    # the version gate
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/test_api.py::test_health_check -q -p no:cacheprovider
    # the release vehicle's invariants
    grep -n '__version__' daemon/__init__.py ; grep -n '^version' pyproject.toml
    grep -n 'version"] ==' tests/test_api.py ; grep -n -A2 'name = "ensemble"' uv.lock | head -4
    grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' daemon/tools/upgrade_tools.py
    grep -n '^PIPELINE_SCRIPTS_REV' scripts/upgrade/lib.sh
    git merge-base --is-ancestor 227b3792d623456148a0a6adc0e688a6f3584168 HEAD && echo "the floor sha is an ancestor"
    git rev-parse 'v0.33.20^{commit}^1'    # must print 227b3792d623456148a0a6adc0e688a6f3584168 (the content merge)
    git rev-parse 'v0.33.20^{commit}'     # must print ed72aea4bcd51cfee631e48b882ca71348f6d0c8 (the tag target)

    # the pushed refs (readback)
    git ls-remote origin refs/heads/latest
    git ls-remote --tags origin refs/tags/v0.33.20 'refs/tags/v0.33.20^{}'
    # the migration delta for this range (must be exactly 1)
    git diff --name-only 1e24a5f873f596128e72e9efc5ba112226c10562 v0.33.20^{commit} -- daemon/migrations/versions/
    # the operator's stage (NOT run by this lane) — from a tree detached at the tag
    ENSEMBLE_UPGRADE_LIVE=1 ENSEMBLE_ROLLBACK_SAFE=1 VERSION=v0.33.20 bash scripts/upgrade/stage.sh live

## Bash-raises used

**none.** Every command in this lane ran under the 600 s default. The two long legs that ran were the module's own pytest sweeps and the live-DB COUNT SQL (inside a READ ONLY transaction with a 90 s statement timeout) — both comfortably inside the default budget; nothing was moved to `proc` and no raise was consumed.

## Complexity self-assessment

**medium** — the verdict assessed at plan-open for this re-dispatch (before any dispatch; no handover override, no softening). The content merge was conflict-free and the change is small (two files, one predicate, one mirrored constant set), but the release path carries real gates (the floor-pair equality + ancestor + executor-family-coverage triple, the prompt-artifact baseline, the plugin-staleness check, the disk headroom floor), the migration delta is NON-EMPTY (one expand-only migration) so the stage's rollback-safe adjudication must be carried forward explicitly, and the review's blocking finding demanded a DIVERGENCE-FREE alignment with a second, separately-implemented house leg — which is why the parity pin and the binding acceptance test are part of the deliverable rather than an extra.
