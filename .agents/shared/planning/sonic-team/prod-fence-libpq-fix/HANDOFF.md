# HANDOFF — prod-fence-libpq-fix (sonic-team)

**Commission:** repair the G8 prod-fence bypass (review finding F2) and the guideline it
contradicted (review finding F1) on `origin/latest`, make it gate-ready, and STAGE it in its
own slot. **STAGE ONLY — NO PROMOTE, NO daemon restart, NO systemd action.**
**This is the RE-LANDED handoff (v0.32.68).** The first cut (v0.32.67, commit `8275e59e5`) was
reviewed by the gate's fresh reviewer (`c22abd74`, `REVIEW: NEEDS-REVISION`): the FENCE CODE
was judged SOUND and is NOT changed; ONE BLOCKING EVIDENCE DEFECT remained — a FALSE ROW in
this handoff's measured table (§0 below). v0.32.67 is IMMUTABLE (never re-cut, never
re-staged); this re-landing corrects the evidence, hardens the unblock-assertion detector, and
takes a NEW slot.

**Base, first landing (plan-open):** `a2347b4e93bdfb0072b71b63c63fdeea7d8c83b6` (= `origin/latest`
at 2026-12-12T08:10Z; the commit the v0.32.65 tag peels to). Concurrent landing folded in
before that push: `bf3fec8d78acff7980e9d0053b368d82d5c4099d` (kingdom-gate G1 = v0.32.66).
**Base, re-landing:** `8275e59e51f6dae2ddad58264554e95811a92278` (the v0.32.67 tip =
`origin/latest` at 2026-12-12T11:14Z).
**Integration branch:** `sonic/prod-fence-libpq-fix` (re-created from `origin/latest`) — the tip
that carries this file is the LAST commit on it (its sha is in the DEVELOPER-REPORT; the tag
`v0.32.68` is placed at that tip).
**Release slot:** `v0.32.68` — re-derived FREE on origin at 2026-12-12T11:32Z (v0.32.67 is this
lane's first cut; v0.32.66 is the G1 lane's). v0.32.61–v0.32.67 are IMMUTABLE.
**Promote pointer, MEASURED (not assumed):** `readlink /home/nea/agents-ensemble/current` →
`releases/v0.32.62` at 2026-12-12T11:14:29Z (the symlink's mtime is 10:53 that day — it was
re-pointed by ANOTHER lane, not by this one). **NO PROMOTE HAPPENED IN THIS LANE**: `current`
was never moved by this lane and the staged slot is NOT promoted. (The first landing's report
said `releases/v0.32.57` — true when measured at 10:31Z, superseded at 10:53Z.)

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
- **pfl-version** (`0d03afce0`) — the four version carriers + `CHANGELOG.md` (v0.32.67).
- **pfl-detector** (`8f242638b`, re-landing) —
  `tests/unit/test_guideline_absent_config_neutral_pins.py` (the hardened detector),
  `.agents/tester/PACKS.md` (the guideline row, 48 → 54 nodes).
- **pfl-version2** (`da4e40c69`, re-landing) — the four version carriers + `CHANGELOG.md`
  (v0.32.68).
- **sonic-developer** (this file, two commits: first landing `8275e59e5`, this correction).

`.agents/tester/PACKS.md` is touched by several modules, each in its OWN table row — disjoint
hunks; every merge was conflict-free.

## What changed

### 0. THE RE-LANDING CORRECTION (dated 2026-12-12) — what was FALSE in the first cut of this handoff

**THE BLOCKING FINDING (reviewer `c22abd74`, verbatim in substance):** the first cut's measured
table carried the row `…/ensemble_dev?service=prod` as `UNRESOLVABLE` / `REFUSE 78
(unresolvable)`. That was FALSE against the merged tree and against the wire, and — the
reviewer is right — it was never produced by any revision of this lane: no service-specific
guard exists in `94f07ac34` / `64415cb32` / `8275e59e5`. It was written by a GENERALISATION
("a DSN carrying `service=` is unresolvable") that is true ONLY for the form that names NO
database, and it was never measured for the form it named. That is this developer's error,
not a coder's.

**MEASURED ON THIS TREE (re-verified by this developer before the correction; synthetic DSNs;
a scratch `pg_service.conf` whose `[pflsvc]` defines `dbname=ensemble_prod`; a scratch
unix-socket listener reading only the startup packet; no TCP, no database, no credentials):**
- `…/ensemble_dev?service=pflsvc` — the fence's views are `ensemble_dev`; the guard ALLOWS.
  libpq SENT `database='ensemble_dev'`: the EXPLICIT connection parameter BEATS the service
  file (also measured with `PGSERVICE=pflsvc` in the environment: SENT `ensemble_dev`). The
  target is a DEV database, not prod.
- `…/?service=pflsvc` (NO database in the DSN) — the fence is UNRESOLVABLE (`no-database`) and
  REFUSES (exit 78). libpq SENT `database='ensemble_prod'` — the service-file default. THAT is
  the dangerous member of the family, and it IS refused.
- `…/ensemble%5Fprod?service=pflsvc` — libpq SENT `database='ensemble_prod'`; the fence's view
  is `ensemble_prod` and the boot is REFUSED by the PROD rule (not the no-database rule).

**WHAT THE SERVICE FAMILY'S SAFETY THEREFORE RESTS ON (NAMED, UNCLOSED, UNPINNED — see Known
risks):** (a) the no-database refusal, and (b) libpq's explicit-parameter-over-service-file
precedence — a libpq rule that NO TEST in this tree pins.

**EVERY OTHER ROW of the table below was RE-MEASURED on this tree in the same run and stands
as written** (the service rows are the only ones the first cut got wrong).

### 1. F2 — the prod-DSN fence now reads the SAME STRING THE POOLS READ, through the parsers that read it

Before: `resolved_postgres_db_name` parsed only `urlparse(POSTGRES_URL).path`. The reviewer's
F2 was CONFIRMED by measurement: a database carried in a QUERY PARAMETER or in a key=value
CONNINFO string evaded the fence while libpq resolved it to `ensemble_prod` — and the psycopg
saver pool (libpq 180000) is the pool that opens FIRST and then runs `saver.setup()`.

After (`daemon/ensemble_config.py` — UNCHANGED by the re-landing; byte-identical to v0.32.67):
- `resolved_postgres_db_names(config)` reads the DSN **through the builder the pools use**
  (`daemon.persistence._build_pg_connection_string(config)` — the builder's own gate is NOT
  duplicated in the fence) and returns EVERY view, each read THROUGH its own parser: the
  **libpq** view (`psycopg.conninfo.conninfo_to_dict`) and the **asyncpg** view
  (`asyncpg.connect_utils._parse_connect_dsn_and_args`, called with the arguments asyncpg's
  own connect path passes). The two parsers DISAGREE, so one view is not enough.
- `assert_prod_dsn_sanctioned` REFUSES when ANY view is `ensemble_prod` (exact match,
  normalized) and **FAILS CLOSED** (exit 78, marker
  `tier=resolved-dsn-unresolvable reason=<class>`) when a view cannot be read: libpq rejects
  the DSN, the DSN names no database, or the asyncpg parser cannot be imported/called. The
  marker names the REASON CLASS only — never any part of the DSN (it can carry a password).
- `resolved_postgres_db_name` stays for its existing callers and PROPAGATES
  `DbResolutionUnresolvable` instead of falling back to an unverified name.
- The same fix closes the SAME defect class on the COMPOSED channel (ambient `POSTGRES_DB`
  carrying `?dbname=` or `%5F`), because the fence reads the composed DSN too.

### 2. THE MEASURED TABLE — AS MEASURED ON THIS TREE (re-landing)

Columns: form | fence view at the first base (`a2347b4e`) | fence views NOW | libpq view |
asyncpg view | what the fence does now. The "NOW" columns were re-measured on the re-landing
tree with the fence's own functions, the two parsers' own functions, and — for the wire — a
scratch unix-socket listener (the database name each client SENT in its startup packet).

| form | fence@first-base | fence NOW (views) | libpq | asyncpg | fence NOW |
|---|---|---|---|---|---|
| `postgresql://u:p@h:5432/ensemble_prod` | `ensemble_prod` | prod | `ensemble_prod` | `ensemble_prod` | REFUSE 78 (prod) |
| `…/ensemble_dev?dbname=ensemble_prod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| `…/ensemble_dev?dbname=ensemble_dev&dbname=ensemble_prod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` (last wins) | `ensemble_dev` | REFUSE 78 (prod) |
| `…/ensemble_dev?dbname=ensemble%5Fprod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| `…/ensemble_dev?%64bname=ensemble_prod` | `ensemble_dev` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| `host=h dbname=ensemble_prod user=u` (conninfo) | `host=h dbname=…` — **BYPASS** | prod | `ensemble_prod` | REJECTS the DSN | REFUSE 78 (prod) |
| `…/ensemble%5Fprod` | `ensemble_prod` | prod | `ensemble_prod` | `ensemble_prod` | REFUSE 78 (prod) — v0.32.65's leg stays GREEN |
| `…/ensemble_prod?dbname=ensemble_dev` | prod (only by accident of path-only) | dev, prod | `ensemble_dev` | `ensemble_prod` | REFUSE 78 (prod) — the asyncpg view is LOAD-BEARING |
| `…/` (names no database) | the resolver's name | UNRESOLVABLE | `PGDATABASE` env else the user name (measured: `PGDATABASE=ensemble_prod` ⇒ SENT `ensemble_prod`) | `''` | REFUSE 78 (`no-database`) |
| `…/ensemble_dev?dbname=` (empty) | `ensemble_dev` | UNRESOLVABLE (libpq view empty) | the user name (measured on the wire) | `ensemble_dev` | REFUSE 78 (`no-database`) |
| `…/ensemble_dev?service=pflsvc` — the service file defines `dbname=ensemble_prod` | `ensemble_dev` | **`ensemble_dev`** | **`ensemble_dev`** — the EXPLICIT parameter beats the service file (measured on the wire) | `ensemble_dev` | **ALLOW — a DEV target, NOT prod.** The family's safety rests on an UNPINNED libpq rule (Known risks) |
| `…/?service=pflsvc` — a service, NO database in the DSN | the resolver's name | UNRESOLVABLE | the service-file default — measured on the wire: SENT `ensemble_prod` | `''` | REFUSE 78 (`no-database`) |
| `…/ensemble%5Fprod?service=pflsvc` | `ensemble%5fprod` | prod | `ensemble_prod` (measured on the wire) | `ensemble_prod` | REFUSE 78 (prod) |
| libpq-REJECTED (`?database=…`, UPPER-case keys, `db=` alias) | a path-only string | UNRESOLVABLE | REJECTS (no connection attempted) | REJECTS | REFUSE 78 (`libpq-rejected`) |
| nested (`?dbname=dbname%3Densemble_prod`, `?dbname=<uri>`) | `ensemble_dev` | the literal names | SENT the LITERAL string (not expanded, not prod) | `ensemble_dev` | ALLOW — the target is literally that name, not prod |
| composed: `POSTGRES_DB="ensemble_dev?dbname=ensemble_prod"`, no URL | `ensemble_dev?dbname=…` — **BYPASS** | prod, dev | `ensemble_prod` | `ensemble_dev` | REFUSE 78 (prod) |
| composed: `POSTGRES_DB="ensemble%5Fprod"`, no URL | `ensemble%5fprod` — **BYPASS** | prod | `ensemble_prod` | `ensemble_prod` | REFUSE 78 (prod) |
| a dev URL / a dev composed DSN | `ensemble_dev` | dev | `ensemble_dev` | `ensemble_dev` | ALLOW (unchanged) |
| prod + identity `live` | prod | prod | prod | prod | SANCTIONED (INFO), unchanged |

> **CORRECTION RECORD (2026-12-12, re-landing).** The first cut of this table (v0.32.67,
> commit `8275e59e5`, line 87) carried ONE row for the service family —
> `…/ensemble_dev?service=prod | ensemble_dev | UNRESOLVABLE | service-file default | ensemble_dev |
> REFUSE 78 (unresolvable)` — and that row was WRONG. It is kept visible here, quoted, and is
> replaced by the three service rows above, which are measured. No revision of this lane ever
> produced the refusal the quoted row claimed.

### 3. THE REVERT-MUTANT EVIDENCE (teeth proven; installed where the guard READS; same assertion body; RED under the mutant, GREEN after restore)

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
- NOT COVERED BY ANY TEETH: the service family (there is no mutant for it) — see Known risks.

### 4. F1 — the guideline now says what the ruling says

`docs/guidelines/guideline-absent-config-neutral.md` asserted an unblock ("OPERATION A IS NO
LONGER BLOCKED ON THE DATA PATH — THE MEASURED EVIDENCE UNBLOCKS IT."). The front door ruled
that wrong. The guideline carries a DATED CORRECTION RECORD (the earlier sentence stays
visible inside it; the Q1–Q4 measurements stay): **"OPERATION A REMAINS BLOCKED. THE BLOCK
NEVER LIFTED."**, the unblock condition is a **REAL, NON-DEGRADED measurement**, and **UNKNOWN
may never authorise**. Row 9's code-site cell was restamped to the merged tree's truth. §8
gained the two DECLARED (NOT closed) homes: the trigger-machinery defect (the 90 → 95.157 %
coverage gap / OPEN ITEM 6) and the main-engine / boot-probe divergence.
**THE GUIDELINE IS UNCHANGED BY THE RE-LANDING** (sha256
`40d53342eea20c085dcfae779fc7e2272f080efe35d1728ba3f6776dd65bfc34`, identical to v0.32.67).

**THE PIN (reviewer N1 — HARDENED in this re-landing):** `detect_unblock_assertions` in
`tests/unit/test_guideline_absent_config_neutral_pins.py`. The first cut exempted a correction
block WITHOUT READING IT (an unblock assertion placed inside a formally valid block yielded no
violations) and missed paraphrases. The hardened detector scans EVERY line INCLUDING the inside
of correction blocks; the ONLY exemption is the FIRST quoted-assertion line of a formally valid
block (dated + says the earlier assertion was WRONG + states the ruling) with a "wrong" label
within the two lines after it; a second quoted assertion in the same block is a violation; and
it reports the paraphrases ("hereby commissioned", "the block is removed", "no longer blocked"
across a sentence boundary, "the block lifts / has lifted / is lifted", "the evidence unblocks
it"). PROOF (in memory, on copies — this developer re-ran the probes independently): the real
guideline → 0 violations; the reviewer's four probes → 1 violation each; the "valid block + a
second quoted assertion" evasion → 1; the block's date removed → reported; the block's "wrong"
label removed → reported; the legitimate sentences ("THE UNBLOCK CONDITION IS EXPLICIT…", "…
a REAL, NON-DEGRADED measurement", "OPERATION A REMAINS BLOCKED. THE BLOCK NEVER LIFTED.",
"Operation A is NOT commissioned by this artifact", "…commissioned SEPARATELY") → 0. The
register's pin count stays 36/36 (the detector is its own leg set, not a register row).

### 5. C — the shipped artifacts that stated something falsified carry DATED corrections

- The G8 handoff gained four dated correction notes (its fence-family agreement claim was FALSE
  for the two DSN forms it never measured; where the fix lives; that the guideline now agrees
  with the handoff's own earlier correction; and that its net-new-reds claim rested on an
  UNNAMED base — now named `d78d8a743`, the G8 tip's parent).
- `.agents/tester/PACKS.md`: the `port_pkill_dns_pins_unit_test` row's tree attribution was
  corrected (DATED) and its census re-stamped 63 → 80 → 82; the guideline row re-stamped
  40 → 48 → 54 (the re-landing's six nodes are the N1 hardening legs).
- `tests/bind_race_rogue_containment_mutation_matrix.md`: ONE dated note for BF-M1's
  predicate literal (its recorded RED sets were NOT re-measured — the note says so).
- THIS handoff: §0 and the correction record under the table (the first cut's false row).

### 6. The release

`v0.32.68` — **NO DAEMON SOURCE CHANGE relative to v0.32.67**: the diff over `daemon/` is ONE
line (`daemon/__init__.py`'s `__version__`); the fence code is byte-identical. The version
carriers (`pyproject.toml`, `daemon/__init__.py`, `uv.lock`'s `ensemble` entry,
`tests/test_api.py`'s `/health` assertion) and a CHANGELOG entry (newest first, above
v0.32.67) carry the slot. NO NEW MIGRATION, no schema change. **STAGE ONLY — no promote is
performed by this release; the promote-safe set stays EMPTY until the leader's gate is clean.**

## What is UNTESTED

- **No daemon boot, no database connection, no network, no `.env` read.** The wire numbers come
  from SYNTHETIC DSNs against a scratch unix-socket listener; the staged binary's runtime
  behaviour is unverified until the ceremony's promote.
- **The libpq explicit-over-service-file precedence is UNPINNED** — no test asserts it (the
  service rows of the table are measured here, not guarded in the suite).
- **The service family has NO revert-mutant** (teeth (a)–(e) cover the query, conninfo,
  encoded, asyncpg-view and no-database forms only).
- **The live install's real DSN shape was never read** (no credential work, no live-DB reads) ⇒
  whether a sanctioned non-live environment carries a `POSTGRES_URL` that names NO database —
  which the fence now REFUSES — is NOT verifiable from here.
- **The 44-node BF mutation-matrix venue was not re-run**; only the in-memory mutant legs and
  the one file-level revert are proven.
- **Boot wall clock NOT measured against the 120 s boot SLO** (the fence imports
  `daemon.persistence`/`daemon.services` on the `__main__` preflight path when not yet
  imported — 3.08 s measured by the module; the same modules load later in the same boot).
- **No test exercises the fence TOGETHER with the concurrent G1 cancel-path landing** (disjoint
  file sets; the merged tree was re-gated).
- **The asyncpg view depends on a PRIVATE asyncpg API**: the surface pin proves the CURRENT
  keyword set (0.31.0) only; a future release's SEMANTICS are unproven (the fail-closed guard
  is the backstop).
- **The hardened detector was proved on the reviewer's named probes and the designed
  evasions, not on an exhaustive paraphrase corpus** — a sufficiently novel phrasing that
  matches none of its patterns would still pass; the positive anchors and the vacuous guard
  bound what that can hide (the ruling sentence must be present and the count is exact).
- **The re-landing's staged binary was not booted** (no boot smoke; the ceremony owns that).

## Known risks

- **NAMED, UNCLOSED DEPENDENCY — libpq's explicit-parameter-over-service-file precedence
  (UNPINNED).** The service family closes via (a) the no-database refusal — a DSN that carries
  `service=` and names NO database is unresolvable ⇒ exit 78 (measured on the wire: libpq then
  sends the service-file default, `ensemble_prod` when the service defines it) — and (b) libpq's
  rule that an EXPLICIT connection parameter beats the service file (measured:
  `postgresql://u:p@h:5432/ensemble_dev?service=pflsvc` SENT `ensemble_dev` against a service defining `dbname=ensemble_prod`).
  NO TEST PINS THAT PRECEDENCE. If a future libpq reversed it, an explicit `dbname=ensemble_dev`
  + a service file defining `dbname=ensemble_prod` could point the pool at prod while the fence
  sees dev. DECLARED, NOT CLOSED. OWED: a pin in `tests/unit/test_db_resolution_guard.py`.
- **BEHAVIOUR CHANGE, UNVERIFIED against a real live DSN (reviewer N3):** a DSN the fence
  cannot resolve now exits 78 AT THE FENCE instead of reaching the connectivity probe (exit
  75). Both are boot failures; the marker differs. The plain live URI is resolvable by
  construction, but the live DSN shape was never read.
- **The G8 handoff's `23 failed / 107 passed` figure stays UNRECONCILED (reviewer N4) and is
  NOT touched by this re-landing.** This lane measures `2 failed / 128 passed` (the same two
  node ids at every base and every merged tree); the `test_disk_sweep_fence.py` failures are
  environment-dependent (they read ambient env/host state). Recorded, not reconciled.
- **The asyncpg view depends on a private API** ⇒ an asyncpg upgrade that renames it fails
  CLOSED at boot (a live-down risk on promote). Mitigated by the surface pin and the
  fail-closed guard; NOT by a semantics proof.
- **The legacy accessor `resolved_postgres_db_name` now RAISES where it used to return a
  name.** No production caller exists (repo-wide grep verified), but third-party/plugin code
  outside this repo's grep would see the change.
- **The pre-existing `daemon.persistence` import cycle** (`daemon/checkpoint_adapter.py` →
  `daemon.services` → `daemon.services.instance_messaging` → `daemon.persistence`) is
  MITIGATED in the fence, NOT FIXED (those files were outside every module's file set).
- **Merge/integration risks:** `.agents/tester/PACKS.md` is touched by several modules in
  different rows; every merge was conflict-free, but PACKS.md is a contended file for
  concurrent lanes. The G1 landing (`bf3fec8d7`) touched none of this lane's files.
- **A cross-worktree import hazard bit this developer during the re-landing (nest anomaly
  713817be):** the shared venv's editable `.pth` points at ANOTHER worktree, so
  `python /path/script.py` run from a worktree can import the WRONG tree. It surfaced
  immediately (`resolved_postgres_db_names` "missing") and was corrected by putting the
  worktree on `PYTHONPATH`; every number in this file comes from a run that printed
  `daemon.__file__` under the intended tree. pytest (cwd/rootdir first) is not affected.
- **OWED (outside every module's file set — listed so nobody reads them as closed):**
  - the MAIN-ENGINE / BOOT-PROBE divergence (`daemon/repositories/factory.py:375-382`,
    `daemon/__main__.py:102`) stays DECLARED, NOT CLOSED — no closure is claimed on any path
    whose two views still diverge;
  - the trigger-machinery defect (90 → 95.157 % coverage gap / OPEN ITEM 6) stays DECLARED,
    NOT CLOSED;
  - `.agents/shared/planning/rogue-containment-p2/component-B-tier1-prod-dsn-fence.md:111`
    (a HISTORICAL plan file's predicate literal) — not updated;
  - the pre-existing import cycle (nest anomaly 0247422c) — mitigated, not fixed.

## How to verify

Run from a clean tree at the tag `v0.32.68` (the stage tree for this slot — its path is in the
DEVELOPER-REPORT — or any checkout at the tag):

```bash
# the fence unit file, the guideline pins, the registered pack
.venv/bin/python -m pytest tests/unit/test_db_resolution_guard.py -q -p no:cacheprovider        # 42 passed
.venv/bin/python -m pytest tests/unit/test_guideline_absent_config_neutral_pins.py -q -p no:cacheprovider   # 54 passed
bash test/packs/port_pkill_dns_pins_unit_test.sh        # RESULT: PASS 82/82 (census 63 -> 80 -> 82)
# the 17-file DB/boot/guideline list and the pre-existing-red list (the pack's per-variable scrub)
bash /home/nea/pfl-scratch/runsuite2.sh <worktree> 17    # 375 passed / 0 failed (first base a2347b4e: 342/0)
bash /home/nea/pfl-scratch/runsuite2.sh <worktree> 3     # 2 failed / 128 passed — the SAME two node ids as every base
# the service rows of the table, measured (fence views + the two parsers; no database)
PYTHONPATH=<worktree> .venv/bin/python /home/nea/pfl-scratch/measure_table.py            # row "11 dev?service=pflsvc" => ALLOW; "11b ?service (no db)" => REFUSE
env -i HOME=/home/nea/pfl-scratch/home .venv/bin/python /home/nea/pfl-scratch/measure_service_wire.py   # the database each client SENT
# the hardened detector against the reviewer's probes (copies only; the real file is never modified)
.venv/bin/python /home/nea/pfl-scratch/probe_detector.py
# the release
grep -n "0\.32\.68" pyproject.toml daemon/__init__.py uv.lock tests/test_api.py   # four carriers
git diff --stat v0.32.67..HEAD -- daemon/                                          # ONE line: daemon/__init__.py's __version__
sha256sum docs/guidelines/guideline-absent-config-neutral.md                       # 40d53342eea20c085dcfae779fc7e2272f080efe35d1728ba3f6776dd65bfc34
readlink /home/nea/agents-ensemble/current                                          # NOT moved by this lane
```

## Bash-raises used

**none — 0 raises consumed, in either landing.** Every long operation (the gate runs, the
merges, the PyInstaller + frontend build, `stage.sh live`) ran as a background `proc`, never as
a blocking bash call. Tool-guard refusals (git path / commit-pairing syntax guards — NOT
admission refusals) are listed in the DEVELOPER-REPORT with their times.

## Complexity self-assessment

**medium** — unchanged by the re-landing. The commission spans four deliverables and a
release+stage cycle, twice; two modules touch a boot-path security surface (the LIVE prod
fence) and one touches a dense guideline plus its pin suite. It was NOT high: the design was
settled by measurement before any code was written, the module split was disjoint, every
module fitted one coder turn, and the re-landing changed NO daemon source. The first cut's
blocking defect was an EVIDENCE defect in this developer's own handoff — a generalisation
written where a measurement belonged — and it is corrected here by measurement, with the
dependency it hid named and left open. No verdict was softened and no handover was raised.
