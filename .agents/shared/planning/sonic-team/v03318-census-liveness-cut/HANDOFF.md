# HANDOFF-v2 — v0.33.18 (the disk-watchdog census-liveness cut — the release vehicle)

- Commission: `v03318-census-liveness-cut` (leader: sonic-leader 7d885c61). STANDARD PATH. STAGE-ONLY, NO PROMOTE.
- Task worktree: `/home/nea/ensemble-src-wt-v03318-cut` · branch `release/v0.33.18-cut` · HANDOFF path (repo-root-relative): `.agents/shared/planning/sonic-team/v03318-census-liveness-cut/HANDOFF.md`.
- Content merge **M** = `fd26b10328fc3f8319274c1eab032de01f885ee2` (parents: `d8d5217e0a4fdbe5e7d4ac7beed3ad9677a0874a` = `origin/latest` at merge time, + `0fc272c81fd04f2f5fddcb9795e8d63ae4b4971a` = `origin/fix/watchdog-census-liveness`). M is the merge that INTRODUCED this release's content into the trunk lineage.
- Vehicle commit **B** (THE TAG TARGET) = `a61a4e3f51f55964f42ab2005442fa09baee39ae` (parents: **M**, `6a1c6b29e6b268167887176c22ce7cd94aaffe9a` = the module chain). `B^1 == M`, so the shipped CHANGELOG's recipe (`git rev-parse v0.33.18^{commit}^1`) is literally true.
- Annotated tag `v0.33.18`: object `c0d8a140138cefafd444bed86620c5bd80239410`, peel `a61a4e3f51f55964f42ab2005442fa09baee39ae` (= B = `origin/latest`).
- Pushed refs (readback): `refs/heads/latest` = `a61a4e3f51f55964f42ab2005442fa09baee39ae`; `refs/tags/v0.33.18` = `c0d8a140138cefafd444bed86620c5bd80239410` + peel `a61a4e3f51f55964f42ab2005442fa09baee39ae`. Module branches pushed so nothing is worktree-only: `refs/heads/release/v0.33.18-vehicle` = `a364733e7bbb25859fc6c8e6e961bd9e4d059419`, `refs/heads/release/v0.33.18-changelog` = `9d7b8241191a1bf0a7d8ab8eb74c721b2cdebd98`.
- Staged release: `/home/nea/agents-ensemble/releases/v0.33.18` (`source_commit` = `a61a4e3f51f55964f42ab2005442fa09baee39ae`, `binary_version` 0.33.18, `staged_at` 2027-01-02T10:25:29Z, 183 MB). `releases/state.json` `current` is STILL `v0.33.16` — no flip was performed.

## Files touched across modules

**m1 — v03318-vehicle-core** (branch `release/v0.33.18-vehicle`, tip `a364733e7`, 6 files, exclusive):
- `daemon/__init__.py` — `__version__` 0.33.17 -> 0.33.18
- `pyproject.toml` — `version` 0.33.17 -> 0.33.18
- `uv.lock` — the `name = "ensemble"` entry's ONE version line 0.33.17 -> 0.33.18
- `tests/test_api.py` — the version gate assertion 0.33.17 -> 0.33.18
- `daemon/tools/upgrade_tools.py` — `PIPELINE_SCRIPTS_FLOOR_COMMIT` -> `fd26b10328fc3f8319274c1eab032de01f885ee2`
- `scripts/upgrade/lib.sh` — `PIPELINE_SCRIPTS_REV` -> `fd26b10328fc3f8319274c1eab032de01f885ee2`

**m2 — v03318-changelog** (branch `release/v0.33.18-changelog`, tip `9d7b82411`, 1 file, exclusive):
- `CHANGELOG.md` — the new `## [v0.33.18] — 2027-01-02 — …` entry, +11 lines, additions-only, placed immediately above the `## [v0.33.17]` entry.

**Integration (this lane, one write):**
- `.agents/shared/planning/sonic-team/v03318-census-liveness-cut/HANDOFF.md` — this file.

**Carried IN by the content merge M (not authored by this lane's modules, but shipped in this release):**
- `daemon/services/disk_watchdog/storage.py`, `daemon/services/disk_watchdog/fences.py`, `tests/unit/services/disk_watchdog/test_census_carriers.py`, `.agents/shared/planning/sonic-team/watchdog-census-liveness/HANDOFF.md` (the census fix, from `origin/fix/watchdog-census-liveness`).
- The board-quick-ref modules already merged on the trunk (`d8d5217e0` and its ancestors) ride along.

## What changed

**The release vehicle (this lane's work).** The four version sites moved 0.33.17 -> 0.33.18, written by the project's single writer `scripts/bump_version.py patch` (commit `74b5a502e34c7ccda80f95dcc5d6b9bfdc0f3571`, house message `chore(release vehicle): the v0.33.18 bump - the four version sites 0.33.17 -> 0.33.18`; the bump commit contains EXACTLY the 4 version files). The floor PAIR was re-pinned TOGETHER to the SAME sha by the project's single writer `scripts/bump-pipeline-floor.sh fd26b10328fc3f8319274c1eab032de01f885ee2` (commit `a364733e7bbb25859fc6c8e6e961bd9e4d059419`, EXACTLY the 2 floor files): `daemon/tools/upgrade_tools.py:5600 PIPELINE_SCRIPTS_FLOOR_COMMIT` and `scripts/upgrade/lib.sh:108 PIPELINE_SCRIPTS_REV` both read `fd26b10328fc3f8319274c1eab032de01f885ee2` — EQUAL to each other, and that sha IS an ancestor of the release commit. **The floor names the MERGE, never the bump: a commit cannot contain its own sha.** The `## [v0.33.18]` CHANGELOG entry was authored in the `## [v0.33.17]` house form (commit `9d7b8241191a1bf0a7d8ab8eb74c721b2cdebd98`).

**The content (the census cut).** The disk-watchdog rule-3 in-flight census now reads a lane whose job receipt closed while its mission is still live (the liveness extension: a `job_queue_items` row already TERMINAL whose linked `instances` row is still LIVE is a live carrier; the liveness vocabulary is DERIVED from the daemon's own `_STATUS_CANONICAL_MAP`, the filter rides in the SAME query via INNER JOIN and the bound is applied AFTER it), and it still NAMES a lane whose `kind=` token rode a CONSUMED child dispatch (the kind carry-forward: the storage read resolves the kind from the consumed children by the SAME frozen grammar on the child's own final non-empty line — the EARLIEST kinded child wins — and attaches it as `kind_hint`; the classifier consumes it at LOWEST precedence, own token -> live kinded child -> hint; the consumed child is a NAME SOURCE ONLY, never a countable carrier). Query-only: no migration, no schema change, no new dependency, no config/env change, and NO gate, mode, anchor window, streak cap, evaluator or executor path was altered. Full detail and the measured mutation proofs: `.agents/shared/planning/sonic-team/watchdog-census-liveness/HANDOFF.md`.

**The stage (measured).** Stage receipt, verbatim from `stage.sh live`:

    upgrade-stage[live]: staged release v0.33.18 at /home/nea/agents-ensemble/releases/v0.33.18 (rollback_safe=true source=explicit=true known_schema_gen=20270102_120000_add_board_quick_ref_columns.sql contains_contract_phase=true) — NO flip performed (promote.sh owns current)

    rollback_safe=true source=explicit=true contains_contract_phase=true known_schema_gen=20270102_120000_add_board_quick_ref_columns.sql — expand-only delta (+2 nullable TEXT cols on board_items); DROP COLUMN tokens are the DOWN block only and never executed on apply; rollback to v0.33.17 verified compatible against its SQLModel column list.

**ENSEMBLE_ROLLBACK_SAFE=1 — OPERATOR-APPROVED ADJUDICATION (not a derived default).** Basis: EXPAND-ONLY delta. The v0.33.17 -> v0.33.18 delta carries exactly ONE migration (`daemon/migrations/versions/20270102_120000_add_board_quick_ref_columns.sql`): two `ALTER TABLE board_items ADD COLUMN ... TEXT` (nullable, no default, no constraint, no FK) plus a DOWN that drops them. Zero positional readers (no `SELECT * FROM board_items` at `origin/latest`); the PG path is the `daemon/manager.py _ensure_postgres_columns` `ADD COLUMN IF NOT EXISTS` mirror. The older binary ignores the two unused nullable columns, so rollback v0.33.18 -> v0.33.17 is safe. **NOT the v0.33.17 "empty delta" rationale — the delta is NOT empty** (1 migration in `1e24a5f8..origin/latest`; 0 on the census branch, whose files are `fences.py` + `storage.py` + tests + HANDOFF). Operator verification corroborating the basis: no `SELECT * FROM board_items` hits at `origin/latest`; the census branch adds no migration; exactly one migration in the range. The stage gate's full-history grep matches the DOWN block => `contains_contract_phase=true` => `stage.sh` would have exited 78 WITHOUT `ENSEMBLE_ROLLBACK_SAFE`; the explicit `=1` is the adjudication.

**The release manifest / provenance (measured).** `manifest.json`: `version` v0.33.18, `binary_version` 0.33.18, `source_commit` `a61a4e3f51f55964f42ab2005442fa09baee39ae`, `scripts_pin_commit` `a61a4e3f51f55964f42ab2005442fa09baee39ae`, `pipeline_scripts_floor_commit` = `pipeline_scripts_rev` = `fd26b10328fc3f8319274c1eab032de01f885ee2`, `rollback_safe` true, `known_schema_gen` `20270102_120000_add_board_quick_ref_columns.sql`, `contains_contract_phase` true, `binary_sha256` `5bbfa5ab7bc3e8c169222ff37fc7c08021bfd5e3f82101768450cb0980d20ff6`, `frontend_tree_sha256` `173135f5c2513dcafdafcbbba9d3acea2067b0ba50eeffbfa3ae936369208c6d`.
- Backend provenance sidecar `dist/ensemble-prod.build-provenance.json`: `git_head` `a61a4e3f51f55964f42ab2005442fa09baee39ae`, `git_dirty` **false**, `artifact_sha256` `5bbfa5ab7bc3e8c169222ff37fc7c08021bfd5e3f82101768450cb0980d20ff6`, `build_at` 2027-01-02T10:23:12Z, `build_tool` `pyinstaller:ensemble.spec`.
- Frontend provenance sidecar `frontend/dist/frontend/browser/index.html.build-provenance.json`: `git_head` `a61a4e3f51f55964f42ab2005442fa09baee39ae`, `git_dirty` **false**, `artifact_sha256` `3b56cfba7c30d7b3adb9d870a3f9a0a4491a0ee3151f12a59276d33959c6a071`, `build_at` 2027-01-02T10:20:41Z, `build_tool` `npm run build:frontend`.
- Stage gates that PASSED: L1 tip-identity (`HEAD == origin/latest == tag`, all `a61a4e3f`), the binary + FE provenance verification, the disk headroom gate (measured avail 22,946,693,120 B vs the 12 GiB floor), the floor/stamp gates (`T6.15` floor-is-ancestor, `W-2/T6.4/D6-8` stamp-resolvable-and-equal, executor-family stamp coverage EMPTY), the prompt-artifact baseline (253 versioned artifacts match `.prompt-artifacts.sha256`), and the plugin-staleness entry check.

**Fences honoured (measured, not asserted).** NO promote, NO arm, NO nonce, NO `.env` write, NO daemon restart, NO DB write, NO migration of its own, NO deletion of any release or worktree of another lane, NO disk-watchdog trigger (a `run_now` today would settle no-op and grow the streak 3->4 — the very trap this cut removes), NO hand-edit under `/home/nea/agents-ensemble/releases/` (the manifest is `stage.sh`'s write), NO `git add -A`, NO `git stash`, NO force-push, NO `git push --tags`.

## What is UNTESTED

- **The `uv sync` leg of the version bump was STUBBED to a no-op.** `/tmp/v03318-nouvstub/uv` (`#!/bin/sh\nexit 0`) was placed FIRST on PATH for `scripts/bump_version.py patch`: no network resolve, no `uv lock`, no `.venv` created in the module worktree. The writer's own regex performed the ONE `uv.lock` version-line edit — the same shape as the v0.33.17 cut's disclosed precedent ("uv lock / uv sync were NEVER run on uv.lock … the lock's ONE version line was hand-edited"; here the writer performed that same one-line edit). **`uv lock` / `uv sync` were NEVER run against `uv.lock`, so its consistency with a freshly-resolved lock is UNVERIFIED by tooling.**
- **The full repository test suite was NOT run by this lane on the merged release tree.** The only test run in the lane was the module's narrow self-check `tests/test_api.py::test_health_check` -> `1 passed in 6.86s` (exit 0), run on the vehicle module's tree with `PYTHONPATH` pinned to that tree and the house per-variable `POSTGRES_*` scrub. **The verify wave (review + test) on the merged tree is the leader's leg and was NOT run here.**
- **The census fix's own untested set (carried from its lane, NOT re-measured here):** never exercised against the live PostgreSQL database or the running daemon (no query plan, no row count, no latency measurement; the `INNER JOIN`, the `content LIKE '%kind=%'` pre-filter and the consumed-status predicate have never run on PostgreSQL); the double-carrier shape (one instance holding BOTH a live receipt and a terminal receipt) has NO committed test; the `paused` case has no test and no support; the precedence conflict is pinned only at the classifier layer (the own-token-beats-hint and live-child-beats-hint legs were closed by an AD-HOC check, not a committed test); rule 6's blindness to a tokenless-commission lane is NOT tested and NOT fixed (by design — gates were out of scope); a lane whose kind is nameable NOWHERE stays unnamed (pre-existing).
- **The staged binary was built and hash-verified but NEVER STARTED.** No daemon boot, no `/healthz`, no live payload check against the staged `dist/ensemble-prod`. The staged release is byte-verified provenance only.
- **The FE artifact was built and shipped but never served**: `npm ci --prefer-offline` + `ng build frontend` + `npm run build:qa-app` ran in the stage tree (the shell gate PASSed, the qa-app payload was staged), but no browser rendered the bundle.
- **The board-quick-ref modules shipped in this release were NOT reviewed or tested by this lane** — they rode in on the trunk (`d8d5217e0`). They are the leader's verify-wave surface.
- **The integration seam of the merge chain itself is untested by any automated check** — the three `--no-ff` merges (vehicle-core, changelog, vehicle) were verified by inspection only (disjoint file sets, no conflict, both parents as recorded above).
- **Pre-existing reds not investigated:** the 3 pre-existing failures in `tests/unit/services/disk_watchdog/` and the 40 in the host-facts/sweep suites are byte-identical on the pristine base `e42b189f` per the census lane — baseline, not caused by this release, and not diagnosed here.
- **The disk-watchdog was NOT triggered at all** — the census path was proven at unit level only; no live lane was dispatched and no reclaim was observed.

## Known risks

- **SLOT CONTENTION — the dominant risk of this release (nest anomaly `ba73dcb4`).** A concurrent lane (`sonic-coder` e3819fbb, parent 15e7952d — NOT this lineage) was dispatched at 10:04:27Z as "board-quick-ref-release-vehicle (v0.33.18)" to cut the SAME slot, with its floor pair pinning `d8d5217e0`. Its brief said "do NOT push, do NOT tag", and the remote carried NO `v0.33.18` tag at this lane's push time, so nothing collided on the remote. **If that lane's integrator pushes a `v0.33.18` tag afterwards, the tag push is REFUSED (a pushed tag is NEVER re-cut) and `origin/latest` would land on a release WITHOUT the census fix.** The content is not in conflict — the board-quick-ref modules are already on the trunk, so this release is a strict SUPERSET of that lane's content, and this release's floor pair names the census content merge (the more correct target for a release carrying the census fix). **LEADER ACTION: stand the board-quick-ref VEHICLE lane down.**
- **`uv.lock` was never re-resolved** (the `uv sync` leg was stubbed — see UNTESTED). Only the `ensemble` package's own version line changed and no dependency changed, so the lock stays consistent by inspection; uv itself never re-validated it.
- **The bump commit's message was amended by hand** (`git commit --amend -m …`) to the house form, as the brief prescribed; the amend changed ONLY the message, and the writer's pre-amend commit `863758e7a` is orphaned.
- **The shared venv's editable install points at a STALE tree** (`/home/nea/ensemble-src-wt-empress-lovely-care-merge`) — NOT this release's tree and NOT the trunk. Any test run that does not pin `PYTHONPATH` to the tree under test will import a DIFFERENT tree's code. **The verify wave MUST pin `PYTHONPATH` to the tree it is verifying.**
- **The floor pair now names a MERGE commit** (`fd26b1032`). That is the house rule (the floor names the merge that introduced the content) and both stage gates passed on it, but any tooling that expects a non-merge floor sha should be checked.
- **Stage-time tool-usage-artifacts DRIFT** was WARNED (informational): the committed dev-mode artifact and the stage-time regeneration differ on the payload key `agents`. The shipped payload is regenerated from the tree being staged, so it is correct by construction; staging continued. The committed artifact was NOT re-blessed by this lane.
- **The FE artifact_sha256 is IDENTICAL to the v0.33.17 stage's** (`3b56cfba…c6a071`) — expected and correct: `git diff 1e24a5f8..M -- frontend/` is EMPTY (0 files), so the FE payload is byte-identical content, not a rebuild of new UI. A reviewer should read the identical sha as confirmation that the UI did not change, NOT as a stale-artifact defect.
- **The release contains TWO independent changes** (the census fix and the board-quick-ref modules). The census fix has been REVIEW-verified and TEST-verified in its own lane; the board-quick-ref modules are NOT verified by this lane. A green verify wave on the merged tree covers both.
- **The stage tree is left in place for the ceremony** (`/home/nea/ensemble-src-wt-stage-v0.33.18`, detached at the tag, carrying both provenance sidecars): it is a release-stage tree, so it is PROTECTED from this lane's Close Gate and is closed by the ceremony lane after the promote (`docs/runbooks/stage-tree-lifecycle.md`). The same holds for the load-bearing v0.33.17 stage tree and any promote-candidate tree — none were touched.
- **`origin/latest` moved DURING this lane** (`6db7dae0` -> `d8d5217e0`, 4 commits, tests/ only). The cut was taken off the ADVANCED trunk (`d8d5217e0` is M's first parent), so the advance is merged IN, never rebased, and the one-migration delta adjudication still holds verbatim (re-measured against `d8d5217e0`: exactly ONE migration in `1e24a5f8..origin/latest`, ZERO on the census branch, zero `SELECT * FROM board_items` readers). The trunk was re-checked immediately before the push and had NOT moved again.

## How to verify

On the MERGED release tree (`a61a4e3f51f55964f42ab2005442fa09baee39ae`; the release tip is named by RECIPE: `git rev-parse v0.33.18^{commit}`), with `PYTHONPATH` PINNED to the tree under test and the house per-variable `POSTGRES_*` scrub (`env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT`):

    # the census behaviour pins — 47 passed (34 pre-existing + 13 new cases)
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/unit/services/disk_watchdog/test_census_carriers.py -q -p no:cacheprovider
    # the whole disk-watchdog package — 806 passed, 3 failed (the 3 are PRE-EXISTING on base e42b189f)
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/unit/services/disk_watchdog/ -q -p no:cacheprovider
    # the version gate
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/test_api.py::test_health_check -q -p no:cacheprovider
    # the release vehicle's invariants
    grep -n '__version__' daemon/__init__.py ; grep -n '^version' pyproject.toml
    grep -n 'version"] ==' tests/test_api.py ; grep -n -A2 'name = "ensemble"' uv.lock | head -4
    grep -n '^PIPELINE_SCRIPTS_FLOOR_COMMIT' daemon/tools/upgrade_tools.py
    grep -n '^PIPELINE_SCRIPTS_REV' scripts/upgrade/lib.sh
    git merge-base --is-ancestor fd26b10328fc3f8319274c1eab032de01f885ee2 HEAD && echo "floor is an ancestor"
    git rev-parse 'v0.33.18^{commit}^1'    # must print fd26b10328fc3f8319274c1eab032de01f885ee2 (the content merge)

    # the pushed refs (readback)
    git ls-remote origin refs/heads/latest
    git ls-remote --tags origin refs/tags/v0.33.18 'refs/tags/v0.33.18^{}'
    # the staged release (read-only; the manifest is stage.sh's write)
    python -c "import json;m=json.load(open('/home/nea/agents-ensemble/releases/v0.33.18/manifest.json'));print(m['version'],m['source_commit'],m['rollback_safe'],m['known_schema_gen'],m['contains_contract_phase'],m['pipeline_scripts_floor_commit'],m['pipeline_scripts_rev'])"
    # no flip was performed
    python -c "import json;print(json.load(open('/home/nea/agents-ensemble/releases/state.json'))['current'])"   # still v0.33.16

## Bash-raises used

**none.** Every command in this lane ran under the 600 s default (the longest were the `git worktree add` checkouts and the merge-chain reads, all well under a minute). The two long legs — the frontend build (`_build_frontend.sh`: npm ci --prefer-offline + ng build + qa-app) and the stage itself (PyInstaller ~146 s + the release assembly + checksum walks) — ran as ONE background process (`proc-b90f0c5d`, `CHAIN_RC=0`), not as a blocking call and not as a raise.

## Complexity self-assessment

**medium** — the verdict assessed at plan-open (before any dispatch; no handover override, no softening). The content merge was pre-verified conflict-free by the leader's merge-tree and re-verified here; the vehicle work is two sanctioned single-writer invocations plus one house-form CHANGELOG entry; but the release path carries real gates (the tip-identity L1 gate, the floor-pair equality + ancestor + executor-family-coverage triple, the prompt-artifact baseline, the plugin-staleness check, the disk headroom floor) AND this is a MIGRATION-BEARING release whose rollback safety required an explicit, operator-approved adjudication rather than a derived default. Two modules with disjoint file sets, merged in slot order with ZERO conflicts; the merge chain was shaped so the tag's first parent is the content merge, preserving the house recipe.
