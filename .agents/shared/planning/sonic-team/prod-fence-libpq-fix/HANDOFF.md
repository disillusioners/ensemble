# HANDOFF — prod-fence-libpq-fix (sonic-team)

**Commission:** repair the G8 prod-fence bypass (review finding F2) and the guideline it
contradicted (review finding F1) on `origin/latest`, make it gate-ready, and STAGE it in its
own slot. **STAGE ONLY — NO PROMOTE, NO daemon restart, NO systemd action.**
**Base (plan-open):** `a2347b4e93bdfb0072b71b63c63fdeea7d8c83b6` (= `origin/latest` at
2026-12-12T08:10Z; the commit the v0.32.65 tag peels to).
**Concurrent landing folded in (FINALIZE):** `bf3fec8d78acff7980e9d0053b368d82d5c4099d`
(kingdom-gate G1, release v0.32.66) — merged into the integration branch and every gate
re-run on the merged tree BEFORE the push.
**Integration branch:** `sonic/prod-fence-libpq-fix` — the tip that carries this file is the
LAST commit on it (its sha is in the DEVELOPER-REPORT; the release tag `v0.32.67` is placed
at that tip).
**Release slot:** `v0.32.67` — re-derived FREE on origin at 2026-12-12T10:11Z (the highest
v0.32.x tag on origin was v0.32.66; `git ls-remote --tags origin refs/tags/v0.32.67` empty).
v0.32.61–v0.32.66 are IMMUTABLE and were never re-cut.

## Files touched across modules

- **pfl-fence** (`94f07ac34`, `64415cb32`) — `daemon/ensemble_config.py`,
  `tests/unit/test_db_resolution_guard.py`, `test/packs/port_pkill_dns_pins_unit_test.sh`,
  `.agents/tester/PACKS.md` (row `port_pkill_dns_pins_unit_test` only),
  `tests/bind_race_rogue_containment_mutation_matrix.md` (ONE dated correction note).
- **pfl-guideline** (`a9b14d262`) — `docs/guidelines/guideline-absent-config-neutral.md`,
  `tests/unit/test_guideline_absent_config_neutral_pins.py`,
  `.agents/tester/PACKS.md` (row `guideline_absent_config_neutral_pins_unit_test` only).
- **pfl-g8handoff** (`9f4301511`) —
  `.agents/shared/planning/sonic-team/kingdom-gate-g8-absent-config-neutral/HANDOFF.md`
  (four dated correction notes).
- **pfl-version** (`0d03afce0`) — `pyproject.toml`, `daemon/__init__.py`, `uv.lock` (the
  `ensemble` entry's version line only), `tests/test_api.py`, `CHANGELOG.md`.
- **sonic-developer** (this file) —
  `.agents/shared/planning/sonic-team/prod-fence-libpq-fix/HANDOFF.md`.

`.agents/tester/PACKS.md` is touched by two modules, in two DIFFERENT table rows (line 554 and
line 71) — disjoint hunks; the merge was conflict-free (verified: no conflict marker, both
rows present after the merge).

## What changed

### 1. F2 — the prod-DSN fence now reads the SAME STRING THE POOLS READ, through the parsers that read it

Before: `resolved_postgres_db_name` parsed only `urlparse(POSTGRES_URL).path`. The reviewer's
F2 was CONFIRMED by my own read and by measurement: a database carried in a QUERY PARAMETER or
in a key=value CONNINFO string evaded the fence while libpq resolved it to `ensemble_prod` —
and the psycopg saver pool (libpq 180000) is the pool that opens FIRST and then runs
`saver.setup()`.

After (`daemon/ensemble_config.py`):
- `resolved_postgres_db_names(config)` reads the DSN **through the builder the pools use**
  (`daemon.persistence._build_pg_connection_string(config)` — the builder's own gate is NOT
  duplicated in the fence) and returns EVERY view, each read THROUGH its own parser: the
  **libpq** view (`psycopg.conninfo.conninfo_to_dict`) and the **asyncpg** view
  (`asyncpg.connect_utils._parse_connect_dsn_and_args`, called with the arguments asyncpg's
  own connect path passes). The two parsers DISAGREE, so one view is not enough.
- `assert_prod_dsn_sanctioned` REFUSES when ANY view is `ensemble_prod` (exact match,
  normalized) and **FAILS CLOSED** (exit 78, marker
  `tier=resolved-dsn-unresolvable reason=<class>`) when a view cannot be read: libpq rejects
  the DSN, the DSN names no database (libpq then targets a connect-time default — the
  `PGDATABASE` env, else the user name), or the asyncpg parser cannot be imported/called.
  The marker names the REASON CLASS only — never any part of the DSN (it can carry a
  password).
- `resolved_postgres_db_name` stays for its existing callers and now PROPAGATES
  `DbResolutionUnresolvable` instead of falling back to an unverified name.
- The same fix closes the SAME defect class on the COMPOSED channel (ambient `POSTGRES_DB`
  carrying `?dbname=` or `%5F`), because the fence now reads the composed DSN too.

### 2. THE MEASURED TABLE (form | fence view at the base | fence views after | libpq (wire) | asyncpg (wire) | what the fence does now)

Wire numbers = the database name each client SENT in its PostgreSQL startup packet, captured
by a scratch unix-socket listener under `/tmp` (synthetic DSNs, empty env, no TCP, no
database). Parser views = `conninfo_to_dict` / asyncpg's own parser; they agreed with the
wire in every connect-capable form measured.

| form | fence@base (a2347b4e) | fence after | libpq | asyncpg | fence now |
|---|---|---|---|---|---|
| `postgresql://u:p@h:5432/ensemble_prod` | `ensemble_prod` | prod, prod | `ensemble_prod` | `ensemble_prod` | REFUSE 78 (prod) |
| `…/ensemble_dev?dbname=ensemble_prod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| `…/ensemble_dev?dbname=ensemble_dev&dbname=ensemble_prod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` (last wins) | `ensemble_dev` | REFUSE 78 (prod) |
| `…/ensemble_dev?dbname=ensemble%5Fprod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| `…/ensemble_dev?%64bname=ensemble_prod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| `host=h dbname=ensemble_prod user=u` (conninfo) | `host=h dbname=…` — **BYPASS** | prod | `ensemble_prod` | REJECTS the DSN | REFUSE 78 (prod) |
| `…/ensemble%5Fprod` | `ensemble_prod` | prod, prod | `ensemble_prod` | `ensemble_prod` | REFUSE 78 (prod) — v0.32.65's leg stays GREEN |
| `…/ensemble_prod?dbname=ensemble_dev` | prod (only by accident of path-only) | dev, prod | `ensemble_dev` | `ensemble_prod` | REFUSE 78 (prod) — the asyncpg view is LOAD-BEARING |
| `…/` (names no database) | `ensemble` (resolver name) | UNRESOLVABLE | `PGDATABASE` env else the user name (measured: `PGDATABASE=ensemble_prod` ⇒ sent `ensemble_prod`) | `''` | REFUSE 78 (unresolvable, `reason=no-database`) |
| `…/ensemble_dev?dbname=` (empty) | `ensemble_dev` | UNRESOLVABLE (libpq) | the user name | `ensemble_dev` | REFUSE 78 (unresolvable) |
| `…/ensemble_dev?service=prod` | `ensemble_dev` | UNRESOLVABLE | service-file default | `ensemble_dev` | REFUSE 78 (unresolvable) |
| libpq-REJECTED (`?database=…`, UPPER-case keys, `db=` alias) | a path-only string | UNRESOLVABLE | REJECTS (no connection attempted) | REJECTS | REFUSE 78 (`reason=libpq-rejected`) |
| nested (`?dbname=dbname%3Densemble_prod`, `?dbname=<uri>`) | `ensemble_dev` | the literal names | SENT the LITERAL string (not expanded, not prod) | `ensemble_dev` | ALLOW — the target is literally that name, not prod |
| composed: `POSTGRES_DB="ensemble_dev?dbname=ensemble_prod"`, no URL | `ensemble_dev?dbname=…` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| composed: `POSTGRES_DB="ensemble%5Fprod"`, no URL | `ensemble%5fprod` — **BYPASS** | prod | `ensemble_prod` | `ensemble_prod` | REFUSE 78 (prod) |
| a dev URL / a dev composed DSN | `ensemble_dev` | dev | `ensemble_dev` | `ensemble_dev` | ALLOW (unchanged) |
| prod + identity `live` | prod | prod | prod | prod | SANCTIONED (INFO), unchanged |

### 3. THE REVERT-MUTANT EVIDENCE (teeth proven, each installed where the guard READS; same assertion body; RED under the mutant, GREEN after restore)

- (a) the BASE body (`urlparse` path + `unquote` + silent fallback) → the query-form,
  the conninfo-form and the composed-channel refusal legs all went RED with
  `DID NOT RAISE SystemExit`.
- (b) a libpq-ONLY view (the asyncpg view dropped) → the asyncpg-view leg went RED.
- (c) a silent fallback (unresolvable ⇒ the resolver's name) → the no-database leg went
  RED, and with an ambient `PGDATABASE=ensemble_prod` the mutant ALLOWED the boot.
- (d) the re-derived B2 (both views blind to `%XX`, the faithful no-unquote revert) → B1 went
  RED; its MEANING (teeth against the no-unquote revert) is unchanged and carries a dated
  re-derivation note.
- (e) a LIVE FILE-LEVEL revert was run: `daemon/ensemble_config.py` patched so both views read
  the RAW path → `test_b1_encoded_prod_dsn_fence_refuses` FAILED with
  `Failed: DID NOT RAISE <class 'SystemExit'>` (1 failed); the file was restored byte-identical
  (sha256 `492de45f299a7cc18b02937acc2e61f4ffa4b39d43ebe40d232ba11680552a7a` before == after)
  and B1 was GREEN again. HONEST DETAIL: a SINGLE-view revert left B1 GREEN — the other parser
  still decodes `%XX`; the faithful no-unquote revert must blind BOTH views.

### 4. F1 — the guideline now says what the ruling says

`docs/guidelines/guideline-absent-config-neutral.md` asserted an unblock ("OPERATION A IS NO
LONGER BLOCKED ON THE DATA PATH — THE MEASURED EVIDENCE UNBLOCKS IT.", and "Operation A IS
UNBLOCKED. … commissioned WITH THAT QUESTION RESOLVED"). The front door ruled that wrong. The
guideline now carries a DATED CORRECTION RECORD (the earlier sentence stays visible inside it;
the Q1–Q4 measurements stay — they were real work, the CONCLUSION they supported was not):
**"OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED."**, the unblock condition is explicit
— **a REAL, NON-DEGRADED measurement** — and **UNKNOWN may never authorise**. Row 9's
code-site cell was restamped to the merged tree's truth (`resolve_postgres_settings` IS in the
tree). §8 gained the two DECLARED (NOT closed) homes it lacked: the trigger-machinery defect
(the 90 → 95.157 % coverage gap / OPEN ITEM 6) and the main-engine / boot-probe divergence.
**NEW PIN:** `detect_unblock_assertions` in
`tests/unit/test_guideline_absent_config_neutral_pins.py` — a detector for unblock ASSERTIONS
(exemption only for a dated correction record that says the earlier assertion was WRONG and
states the ruling), with positive anchors ("OPERATION A REMAINS BLOCKED. THE BLOCK NEVER
LIFTED.", the non-degraded-measurement condition, "UNKNOWN may never authorise"), five
mutation legs (M-A1…M-A5) proved RED in memory on COPIES and a restore control, and a
vacuous-verdict guard (the real guideline must yield ZERO violations). The register's pin
count stays 36/36 (the new detector is its own leg set, not a register row — stated, not
silent).

### 5. C — the shipped artifacts that stated something falsified now carry DATED corrections

- The G8 handoff (`.agents/shared/planning/sonic-team/kingdom-gate-g8-absent-config-neutral/HANDOFF.md`)
  gained four dated correction notes: its fence-family agreement claim ("the fence's view and
  the connection's view agree", "the dangerous instance is contained") was FALSE for the two
  DSN forms it never measured; where the fix lives (the `pfl-fence` successor, and this
  handoff); that the guideline now agrees with the handoff's own earlier correction; and that
  its net-new-reds claim rested on an UNNAMED base (now named: `d78d8a743`, the G8 tip's
  parent), with the historic red counts marked as history.
- `.agents/tester/PACKS.md`: the `port_pkill_dns_pins_unit_test` row's tree attribution was
  corrected (DATED): `f15696d87` is the v0.32.62 version-bump merge, v0.32.65 is the tag at
  `a2347b4e9`, and "the g8-final-code tree" is a MODULE BRANCH, not a sha; the census is now
  re-stamped 63 → 80 → 82 with the measured tree named.
- `tests/bind_race_rogue_containment_mutation_matrix.md`: ONE dated note for BF-M1's
  predicate literal (the matrix's recorded RED sets were NOT re-measured — the note says so).

### 6. The release

`v0.32.67` — the version carriers (`pyproject.toml`, `daemon/__init__.py`, `uv.lock`'s
`ensemble` entry, `tests/test_api.py`'s `/health` assertion) and a CHANGELOG entry (newest
first, above v0.32.66). NO NEW MIGRATION, no schema change. **STAGE ONLY — no promote is
performed by this release; the promote-safe set stays EMPTY until the leader's gate is clean.**

## What is UNTESTED

- **No daemon boot, no database connection, no network, no `.env` read.** The wire numbers
  above come from SYNTHETIC DSNs against a scratch unix-socket listener under `/tmp`; the
  staged binary's runtime behaviour is unverified until the ceremony's promote.
- **The live install's real DSN shape was never read** (no credential work, no live-DB
  reads) ⇒ whether a sanctioned non-live environment carries a `POSTGRES_URL` that names NO
  database — which the fence now REFUSES — is NOT verifiable from here.
- **The 44-node BF mutation-matrix venue was not re-run**; only the in-memory mutant legs and
  the one file-level revert above are proven. The matrix row's recorded RED set is unchanged
  and not re-measured (its dated note says so).
- **Boot wall clock NOT measured against the 120 s boot SLO.** The fence now imports
  `daemon.persistence` (⇒ `daemon.services`) on the `__main__` preflight path when it is not
  yet imported — 3.08 s measured by the module; the same modules are imported later in the
  same boot, so the TOTAL should be unchanged — UNVERIFIED.
- **No test exercises the fence TOGETHER with the concurrent G1 cancel-path landing**
  (v0.32.66): the two file sets are disjoint (no shared file), and the merged tree was
  re-gated (pack 82/82, guideline pins 48/48, the 17-file list 369/0) — but there is no joint
  test of the two features.
- **The asyncpg view depends on a PRIVATE asyncpg API.** The new surface pin proves the
  CURRENT keyword set (0.31.0); it cannot prove the SEMANTICS of a future release, and the
  pin's own mutant direction ("a parser that no longer accepts a fence keyword") was not
  executed as a negative control.
- **The `PostgresDsnUnresolvable`/`DbResolutionUnresolvable` class is new to the boot path**:
  no test covers a daemon boot whose DSN is unresolvable end to end (only the fence's own
  exit-78 legs).

## Known risks

- **NEW refusal class (behaviour change, fail-closed direction):** a DSN the fence cannot
  resolve now exits 78 AT THE FENCE instead of reaching the connectivity probe (exit 75).
  Both are boot failures; the marker differs. Not verifiable against a real live DSN.
- **The asyncpg view depends on a private API** ⇒ an asyncpg upgrade that renames it fails
  CLOSED at boot (a live-down risk on promote). Mitigated by the surface pin (CI-visible) and
  by the fail-closed guard; NOT by a semantics proof.
- **The legacy accessor `resolved_postgres_db_name` now RAISES where it used to return a
  name.** No production caller exists (repo-wide grep verified), but third-party/plugin code
  outside this repo's grep would see the change.
- **The pre-existing `daemon.persistence` import cycle** (`daemon/checkpoint_adapter.py` →
  `daemon.services` → `daemon.services.instance_messaging` → `daemon.persistence`) is
  MITIGATED in the fence (the fence imports `daemon.services` first, the order the daemon
  itself uses) — it is NOT FIXED; those files were outside the module's file set.
- **Merge/integration risks:** `.agents/tester/PACKS.md` was touched by two modules in two
  different rows (line 71 and line 554) — the merge was conflict-free and both rows were
  verified present after it, but PACKS.md is a contended file for concurrent lanes. The
  concurrent kingdom-gate G1 landing (`bf3fec8d7`, v0.32.66) touched none of this lane's
  files; it was folded in BEFORE the re-gate and the gates were re-run on the merged tree.
- **Environment-dependent pre-existing reds:** the `test_disk_sweep_fence.py` /
  `test_persona_neutrality.py` failures depend on the ambient env/host state — this lane
  measured 2 failed / 128 passed (identical node ids at the base and at the merged tree), the
  G8 handoff recorded 23/107, and the pfl-g8handoff module measured 23/107 in its worktree.
  The discrepancy is RECORDED, not reconciled.
- **OWED (outside the modules' file sets, listed so nobody reads them as closed):**
  - the MAIN-ENGINE / BOOT-PROBE divergence (`daemon/repositories/factory.py:375-382`,
    `daemon/__main__.py:102`) stays DECLARED, NOT CLOSED — no closure is claimed on any path
    whose two views still diverge;
  - the trigger-machinery defect (90 → 95.157 % coverage gap / OPEN ITEM 6) stays DECLARED,
    NOT CLOSED;
  - `.agents/shared/planning/rogue-containment-p2/component-B-tier1-prod-dsn-fence.md:111`
    (the plan document's predicate literal) is a HISTORICAL plan file — not updated (it had
    already drifted once, with a re-derivation note in the test suite);
  - the shared venv's editable `.pth` points at another worktree ⇒ a lane measuring with
    `python /tmp/script.py` can import the WRONG tree (nest anomaly 713817be) — house-level,
    not this lane's;
  - the pre-existing import cycle (nest anomaly 0247422c) — mitigated, not fixed.

## How to verify

Run from the MERGED tree (the branch tip; the stage tree is the clean, tag-pinned tree a
verifier should use):

```bash
cd /home/nea/ensemble-src-wt-prod-fence-libpq-fix        # or the stage tree at the tag
# the two REGISTERED packs / suites this merge touches
bash test/packs/port_pkill_dns_pins_unit_test.sh          # RESULT: PASS 82/82 (census 63 -> 80 -> 82)
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_guideline_absent_config_neutral_pins.py -q -p no:cacheprovider
#   => 48 passed (the guideline pin suite; the new unblock-assertion legs included)
# the 17-file DB/boot/guideline list (pack's per-variable scrub)
bash /home/nea/pfl-scratch/runsuite2.sh /home/nea/ensemble-src-wt-prod-fence-libpq-fix 17
#   => 369 passed / 0 failed at this tree (the base a2347b4e measured 342 passed / 0 failed; +27 new nodes)
# the pre-existing reds — IDENTICAL node ids at the base and at this tree => net-new reds = 0
bash /home/nea/pfl-scratch/runsuite2.sh /home/nea/ensemble-src-wt-prod-fence-libpq-fix 3
#   => 2 failed / 128 passed: test_disk_sweep_fence.py::test_lane_disk_sweep_marker_integrity
#      + test_persona_neutrality.py::test_the_shipped_trees_carry_no_persona_lore_titles (both PRE-EXISTING)
# the persona-neutrality guard: no NEW violating path (file-level diff, not a count)
comm -13 /home/nea/pfl-scratch/persona_base.txt /home/nea/pfl-scratch/persona_merged.txt   # MUST PRINT NOTHING
# the fence's own surface
grep -n "resolved_postgres_db_names\|DbResolutionUnresolvable\|tier=resolved-dsn-unresolvable" daemon/ensemble_config.py
grep -n "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED." docs/guidelines/guideline-absent-config-neutral.md
grep -n "detect_unblock_assertions" tests/unit/test_guideline_absent_config_neutral_pins.py
# the release
grep -n "0\.32\.67" pyproject.toml daemon/__init__.py uv.lock tests/test_api.py   # four carriers
git log --oneline -1                                                            # the tip that carries this handoff
```

## Bash-raises used

**none — 0 raises consumed.** The frozen `[sonic-bash-rule-v1]` ≤600 s default was never
exceeded: every long operation (the base/merged gate runs, the merges, and the release
assembly) ran as a background `proc`, monitored with `proc_status`/`proc_logs`, never as a
blocking bash call. Refusals encountered are recorded in the DEVELOPER-REPORT (one
tool-guard refusal, a git-path syntax guard — not an admission refusal; one git-guard
refusal inside the pfl-fence module, `git_commit_paired_index_mutation` — staged and
committed as separate calls; **no RAM admission refusal occurred at any point**).

## Complexity self-assessment

**medium** — the commission spans four deliverables (a boot-path security fence, its tests,
a 541-line dense guideline plus its 987-line pin suite, a shipped-artifact correction pass)
AND a release+stage cycle, and two of the four modules touch a boot-path surface
(`daemon/ensemble_config.py` is the LIVE prod fence; the guideline is the durable,
gate-verifiable statement of a front-door ruling). It was NOT high: the design was settled by
measurement before any code was written (the DSN-form table is measured, not assumed), the
module split was disjoint, every module fitted one coder turn, and no coupling forced a
handover. No handover suggestion was raised and no verdict was softened.
