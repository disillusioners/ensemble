# HANDOFF — ba-db-grant (sonic lane) — RE-SCOPED CUT: BA's FULL house `db` tool set

Commission `wi-25d0d3c5` follow-up. Scope re-ruled by the Emperor on 2026-12-22 (~09:0xZ, Discord, verbatim):
"Note that BA agent not just read only, they may have write account too. so just let them access DB tools
for first version. We will improve db tools with role, layer, more security in future. Need a work BA
first." — the grant is the FULL `db` category as it exists today (read AND write); no denylist, no scoped
role, no guard in this cut.

**STATUS: the Addendum #5/#6 HARD GATE IS SATISFIED — the cut was re-derived onto the fixed tip.** The SPA
catch-all containment fix landed on `origin/latest` as **`3d9cde7eb` "fix(security): SPA catch-all path
containment in daemon/api.py"** and this cut was re-derived from that tip. PROOF (four outputs, after
`git fetch origin latest`): (1) `git rev-parse origin/latest` → `c42a95268b9091604f5fe961a85b2bf657d2f8a2`;
(2) `git log --format='%h %s' 097237f4a..origin/latest -- daemon/api.py` → `3d9cde7eb fix(security): SPA
catch-all path containment in daemon/api.py` (content-identified, not assumed); (3) the payload at that base:
`serve_ui_assets` now calls `_resolve_spa_asset(path)` → `(candidate, refused)` — the resolver rejects any
`..` segment, any backslash, an absolute path and a drive prefix, then `candidate.is_relative_to(root)`
with fail-closed error handling (a message match alone was NOT accepted as proof); (4) ancestry:
`git merge-base --is-ancestor 3d9cde7eb origin/latest` → **ANCESTOR-YES**, and after the re-derive
`git merge-base --is-ancestor 3d9cde7eb HEAD` → **ANCESTOR-YES** (the fix is IN this cut).
The cut was then re-derived TWICE more over DOCS-ONLY upstream landings (`c42a95268` → `a2f50962d`, a
single file: the fix lane's own HANDOFF; 0 migrations) — the fix commit stayed an ancestor at every step
and every gate was re-run on the final tip. The final tree of this cut carries the containment fix, the
FULL house `db` grant for BA, the doctrine, the pins, the release note and this handoff — and NONE of the
withdrawn guard work.

Branch `feature/ba-db-full-grant` (derived from `origin/latest` `097237f4a`; the earlier fix-round branch
`feature/ba-db-fix` is NOT an ancestor and must never be merged — see Known risks).
Slot derived FRESH at push time from three inputs, never memory: `git ls-remote --tags origin` (newest
`v0.32.130` → `097237f4a`), `releases/` (newest `v0.32.130`), the live journal
`releases/journal-history/*.json` `"event":"staged"` entries (newest `v0.32.114` in the rotated archive)
⇒ **next free = `v0.32.131`** (re-verified at push time).

## Files touched across modules

- **g1** (`feature/ba-db-g1` @ `4190c2cdb` + `7062d6f1f`): `daemon/tools/db_tools.py`,
  `daemon/tools/ens_db_tools.py`, `daemon/tools/instance.py` (all three restored BYTE-IDENTICAL to
  `97f6e5d41^`), `tests/unit/tools/test_db_select_guard_table_denylist.py` (DELETED),
  `test/packs/db_select_guard_table_denylist_unit_test.sh` (DELETED), `.agents/tester/PACKS.md`,
  `agents/ba/meta.json`, `agents/ba/rule.md`, `agents/ba/tools_note.md`, `agents/.prompt-artifacts.sha256`
  (house-generator re-stamp), `tests/unit/agents/test_ba_agent.py`, `test/packs/ba_agent_unit_test.sh`
- **g2** (`feature/ba-db-g2` @ `8d25e6d7d`): `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`,
  `uv.lock` (0.32.130 → 0.32.131), `CHANGELOG.md` (the `## [v0.32.131]` release note)
- **integration**: `.agents/shared/planning/sonic-team/ba-db-grant/HANDOFF.md` (this file)

## What changed

**A1 — the grant is the FULL house `db` tool set.** `agents/ba/meta.json`: `tools.allow` unchanged (it
already carried `db`); `tools.deny` is now `["edit_file"]` ONLY — the `db_conn_add` and `db_conn_delete`
deny entries are REMOVED, so the resolved `db` surface is exactly the five tools
`db_conn_list`, `db_conn_test`, `db_postgres_dml_select`, `db_conn_add`, `db_conn_delete`; meta version
`1.1.0 → 1.2.0`. The pin (`tests/unit/agents/test_ba_agent.py`) now asserts the FULL set and a
NO-NARROWING invariant (the deny list must not name any db tool; planting `db_conn_add` or
`db_conn_delete` as a deny is RED — the old M14 "a write tool must not resolve" assertion is gone and
cannot be reintroduced without a red pin).

**A2 — the guard work is OUT of the payload, both landings.** The upstream guard commit `97f6e5d41`
("feat(db-guard): table denylist in the shared SELECT guard") is removed by restoring the three daemon
files byte-identical to its parent — verified: `git diff 97f6e5d41^ HEAD -- daemon/tools/db_tools.py
daemon/tools/ens_db_tools.py daemon/tools/instance.py` → **EMPTY**. The pin/pack commit `9980a4ef6`'s two
files are deleted and its `PACKS.md` block + row removed. My fix-round guard module (`c64dbdb4a`: the
literal-aware scanner, the F3 legs, the M5 re-baseline, the F5 docstring) and the F2 coverage restatement
(`d0eaf5285`) were **never ancestors of this cut** — this branch is derived from `origin/latest`, which
does not contain them — so none of that content is in the payload (the earlier fix-round HANDOFF texts
that described a guard are superseded by this file). Guard-token grep over `daemon/ tests/ test/ agents/`
for `DenylistedTableError|SQLScanError|TABLE_DENYLIST_EXEMPT_AGENTS|DENYLISTED_TABLES` → **ZERO hits**.
(The token `infra_assets` still appears in 11 PRE-EXISTING infrastructure files — migrations, repository
models, manager bootstrap, their tests — unchanged since `97f6e5d41^`; that is the house's storage table,
not the guard. No legitimate infrastructure was deleted to satisfy a grep.)

**A3 — the exposure is ACCEPTED and stated, not hidden.** Verbatim (in the CHANGELOG release note for
v0.32.131): "BA holds the FULL house `db` tool set (read AND write, the same set other DB-holding agents
hold), by the Emperor's ruling of 2026-12-22. With that grant BA can read `infra_assets.attributes`
(cleartext infrastructure credentials) and can write to the registered databases including
`ensemble_prod` — the same exposure the other DB-holding agents already carry, now extended to one more
agent. This exposure is ACCEPTED for v1; role-scoped access, layered DB-tool security and the
cleartext-credential hardening are a future improvement of the DB TOOLS themselves. Until then BA is
bound by prompt doctrine: analysis is read-first; any write happens only within the commission's explicit
scope; never against the ensemble's own operational tables without the Emperor's explicit instruction."

**A4 — prompt doctrine, BEHAVIOUR not a cap.** `agents/ba/rule.md` Guideline 10 and the `tools_note.md`
`db` row now state: analysis is read-first; a write happens only within the commission's explicit scope;
the ensemble's own operational tables stay off-limits unless the Emperor's instruction names them; and —
plainly — that no guard narrows this lane (the house's infrastructure records are readable). The false
claims ("the house's SELECT guard refuses…", "the credential-bearing asset table is unreachable", the
read-only framing) are DELETED. The `ens-db` row now reads "The full `db` surface — read and write — is
what I hold instead." Agent POV kept, no system internals, no bare `.md` filename tokens.

**Pins + pack.** The BA pack is 53 nodes / 15 legs; `bash test/packs/ba_agent_unit_test.sh` → **266
passed, 7 deselected → RESULT PASS**; `PACKS.md`'s BA row and the pack header carry the new figures.
The prompt-artifact baseline was regenerated by the HOUSE GENERATOR after every `.md` edit (`--check`
→ "PROMPT-BASELINE: OK — 221 versioned artifact(s) match .prompt-artifacts.sha256").

## What is UNTESTED

- **The cut is NOT pushed, NOT tagged, NOT staged** — the Addendum #5/#6 hard gate is open (the traversal
  fix has not landed). Everything below was measured on the local merged tip `6d8b3ae41`.
- **No live daemon boot, no instance build, no DB connection.** The grant proof resolves the `db`
  category against the registry's static category map; no live `ba` instance was created and no query ran.
- **The full repository pytest suite was NOT run** (lane scope + fleet RAM pressure). Measured: the BA
  pack (266 passed / 7 deselected, PASS) + the three adjacent db suites at the module stage (72 passed /
  2 skipped, PG-conditional).
- **The doctrine prose is byte-pinned only** (the baseline digest) — no test asserts its wording.
- **`tests/test_api.py`'s version assertion was not executed** (the bump module verified it by grep only).
- **The merge order is load-bearing and untested by construction**: merging `feature/ba-db-fix` after this
  branch would re-introduce the withdrawn guard work (see Known risks).
- **The Addendum #5 traversal exposure is FIXED IN THIS CUT** (`3d9cde7eb` is an ancestor of the cut tip;
  the resolver's containment + `..` rejection are in the payload at the new base). The exposure remains
  live on the RUNNING v0.32.114 until the ceremony promotes this cut — that is the promote's job, not this
  lane's.

## Known risks

- **THE ACCEPTED EXPOSURE (the Emperor's ruling of 2026-12-22, stated not hidden):** BA can read
  `infra_assets.attributes` (cleartext infrastructure credentials) and can write to the registered
  databases including `ensemble_prod`. The same exposure the other DB-holding agents already carry, now
  extended to one more agent. Tracked for the later role-scoped / layered DB-tool hardening commission.
- **THE GUARD REMOVAL IS GLOBAL, NOT BA-SCOPED.** The denylist lived in the SHARED `_validate_select_only`
  (the `db` AND `ens-db` seams), so removing it re-opens the table/indirect-function fence for EVERY
  db-holding agent — the maintenancer's `ens-db` surface included. The ruling was BA-scoped; the removal
  is house-wide. Flagged, not softened.
- **`db_conn_add` / `db_conn_delete` are granted; the only brake is behavioural doctrine** — no
  enforcement layer stands behind the prompt rule.
- **MERGE-ORDER HAZARD:** `feature/ba-db-fix` (14 commits, the withdrawn fix-round work: the scanner
  `ab15c1df8`/`b6ab03216`, the now-false read-only restatement `3c74ead3f`, their merges `c64dbdb4a` /
  `d0eaf5285`) must NEVER be merged after this branch — the guard, the deleted pin/pack and the read-only
  wording would all return and this cut would be undone. The branch is kept ONLY as diff evidence.
- **RETAINED EVIDENCE for the later hardening commission (measured, no-DB, on the withdrawn v0.32.128
  guard):** `SELECT '--' AS c, attributes FROM infra_assets` was ALLOWED — the guard's normalization
  stripped comments before literals with a literal-blind regex (`--[^\n]*`), so the scan saw `select '`;
  the same blind strip let `SELECT '--' ; DROP TABLE x` pass the SELECT-only checks; and NO DB-level
  read-only backstop exists in `daemon/services/db_pool_manager.py` (no READ ONLY / SET TRANSACTION READ
  ONLY). With the guard now REMOVED, those shapes are not merely unguarded — there is no guard at all;
  the exposure above is the accepted state until the DB-tool hardening commission lands.
- **THE TRAVERSAL EXPOSURE (Addendum #5) IS CLOSED IN THE PAYLOAD** by the fix lane's `3d9cde7eb` (an
  ancestor of this cut): the SPA catch-all now refuses unsafe shapes and serves only contained files. It
  stays open on the live v0.32.114 until the ceremony promotes this cut.
- **The tip-identity race** (five hops in this commission: v0.32.125 → .127 → .128 → .129 → .130 → .131):
  a lane landing between the push and the stage forces a re-cut at the next slot; a pushed tag is never
  re-cut.
- **Fleet RAM pressure** refused bash calls repeatedly (anomalies 816f8fd7, aab35d0a); the background
  process channel is unusable (`proc_run` counts TRACKED processes toward its cap: 10 tracked / 0 running).

## How to verify

```bash
cd <repo> && PYTHON_BIN=<venv>/bin/python bash test/packs/ba_agent_unit_test.sh     # RESULT: PASS (266 passed, 7 deselected)
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .      # OK — 221
python3 -c "import json;m=json.load(open('agents/ba/meta.json'));print(m['version'], m['tools']['deny'])"   # 1.2.0 ['edit_file']
git grep -n "DenylistedTableError\|SQLScanError\|TABLE_DENYLIST_EXEMPT_AGENTS\|DENYLISTED_TABLES" -- daemon/ tests/ test/ agents/   # no hits
git diff 97f6e5d41^ HEAD -- daemon/tools/db_tools.py daemon/tools/ens_db_tools.py daemon/tools/instance.py   # EMPTY
git diff --stat dbd3b64a9..<tip>          # the commission range
git diff --stat 6f5857b77..<tip>          # the delta vs the withdrawn fix-round work
git merge-base --is-ancestor 1418b5bf2 <tip> && git grep -n "MAX_REASON_DETAIL_CHARS = " <tip> -- daemon   # gate E
git merge-base --is-ancestor a83d630e16b9b4e65e8b58de30508cbef1 <tip> && echo "traversal fix IS in the cut"   # the hard gate
```

**Tree ledger (Addendum #3).** RETIRED on merge — clean, merged, no archive needed (nothing
uncommitted/untracked): `/home/nea/ensemble-src-wt-ba-db-g1` (g1, tip `7062d6f1f`),
`/home/nea/ensemble-src-wt-ba-db-g2` (g2, tip `8d25e6d7d`), `/home/nea/ensemble-src-wt-ba-db-fixb`
(fix-bump, `d7547cdce`), `/home/nea/ensemble-src-wt-ba-db-fixb2` (fix-bump2, `e6be99c9e`),
`/home/nea/ensemble-src-wt-ba-db-fixb3` (fix-bump3, `ef99deec5`). RETIRED WITH ARCHIVE:
`/home/nea/ensemble-src-wt-stage-v0.32.129` (the withdrawn v0.32.129 tag's tree) — its FE provenance
sidecar + dist archived to `/home/nea/agents-ensemble/archives/v0.32.129` (8.5M, `MANIFEST.sha256`,
108 entries) before `git worktree remove` (rc=0). KEPT: `/home/nea/ensemble-src-wt-ba-db-fix` (this
integration tree, branch `feature/ba-db-full-grant`, holding the prepared cut) and the release-stage
trees `-v0.32.125`, `-v0.32.127`, `-v0.32.128` (G3-protected: detached at a release tag and carrying
build-provenance sidecars; closed by the CEREMONY lane after the promote, so reported, never removed).
BRANCHES KEPT AS EVIDENCE (never merge): `feature/ba-db-fix` @ `6f5857b77` and its module branches
(`-fix-core`, `-fix-docs`, `-fix-bump`, `-fix-bump2`, `-fix-bump3`) — they carry the WITHDRAWN guard
work and are the diff base for "what was dropped".

**Census rows (shared KV).** Stage trees: `wt.claim.ba-db-stage-v032125` / `-v032127` / `-v032128`
(`state=superseded`, each carrying `release_version` + `stage_tag` as written fields),
`wt.claim.ba-db-stage-v032129` (`state=retired`, the archive path in its note). The live stage tree for
THIS cut (`v0.32.131`) does not exist yet — its row is written at stage time, with `release_version` and
`stage_tag` as written fields (the ceremony's S2 leg reads exactly those). Module rows (`ba-db-g1`,
`ba-db-g2`, `ba-db-fixb*`) are deleted as each tree is retired; `wt.claim.ba-db-fix` +
`wt.active.feature/ba-db-full-grant.*` are deleted when this integration tree closes.

## Bash-raises used

none of the explicit-raise kind: long operations ran inside the bash tool own MemoryMax unit; the
release stage is a FOREGROUND call at the 1800 s tool-layer hard max (proc_run is capped at 10 tracked /
0 running, anomaly aab35d0a; a detached systemd-run unit is refused unit-spawn-refused, anomaly
816f8fd7). No --allow-stale-stage; no scripts/bump-pipeline-floor.sh.

## Complexity self-assessment

**medium** — one meta.json grant change plus a full-set/no-narrowing pin, a byte-identical restore of
three daemon files plus two file deletions and a registry-row removal, two prompt files plus the house
baseline re-stamp, one release bump plus a CHANGELOG note, and a staged release. No schema, no migration
(the delta v0.32.130..<tip> = 0 files, so rollback_safe=true), no new tool category, no privilege
grant beyond the db category itself. The residual exposure is the Emperor ACCEPTED ruling and is stated
in What changed / Known risks and in the release note.

**Merge note (integrator-resolved DOCS conflict, disclosed).** The re-derive merge onto `c42a95268`
conflicted in `.agents/tester/PACKS.md` ONLY: upstream ADDED the spa-catchall registration block at the
file head while this lane had DELETED the db-guard denylist block. Resolution: the upstream block was
kept verbatim AND this lane's deletion preserved (no source file was touched by hand — a registry
documentation add-vs-delete, not a code conflict). Every other file auto-merged.
