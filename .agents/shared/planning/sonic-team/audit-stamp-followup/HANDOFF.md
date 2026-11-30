# HANDOFF — audit-stamp-followup (sonic-team, FROZEN [sonic-handoff-v2])

HANDOFF_PATH = .agents/shared/planning/sonic-team/audit-stamp-followup/HANDOFF.md
ABSOLUTE = /Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-sonic-audit-stamp-followup/.agents/shared/planning/sonic-team/audit-stamp-followup/HANDOFF.md

- Commission: `audit-stamp-followup` (STANDARD path), sonic-leader dispatch 2026-11-30T13:11Z; body marker verified intact.
- Base (the origin/latest branched from): `6a44208d0a520eef03b0f8f1a03704a6ad14ba1d` (verified equal to the intake SHA after `git fetch origin`).
- Feature branch: `feature/audit-stamp-followup` — module merges `fd6c37e13` (slot 1, stamp-core ← `eed19c1bd`) and `f2370df91` (slot 2, stamp-docs ← `a7b855339`); this HANDOFF is the next commit on that branch.
- Landing branch: `land/audit-stamp-followup` (created from the FRESH origin/latest at land time; the landed merge SHA is in the completion report — this file is committed before the land merge by construction).
- Local `latest` `2076699d6` (the Emperor's unpublished commit) was never branched from, merged, or pushed; `git merge-base --is-ancestor 2076699d6 origin/latest` = 1 before and after (outputs in the completion report).
- No tag, no release cut, no stage, no promote, no daemon restart, `~/agents-ensemble` untouched (commission override of the default release lane). No schedule registered.

## Files touched across modules

Module **stamp-core** — `feature/audit-stamp-followup-core` @ `eed19c1bd` (worktree `agents-ensemble-wt-stamp-core`), 5 files, +707/−116:
- `scripts/security-audit/mirror-refresh.sh` (+231/−99) — the stamp WRITER (F2 parsers, F1 three-field contract, OSV no-op decision, post-trivy guard, ITEM 3 header)
- `scripts/security-audit/precondition.sh` (+71/−9) — consumer (dispatcher probe): `verified_at` read, `freshness-stamp-tools`, `freshness-stamp-expiry`
- `scripts/security-audit/scan-offline.sh` (+48/−3) — consumer (lane pre-flight): the same three gates as `die 3`
- `tests/test_security_audit_scripts.sh` (+356/−4) — hermetic pack: v2 fixture writer + legs T25–T29
- `.agents/tester/PACKS.md` (+1/−1) — the `security_audit_scripts` registration row ONLY (block `<!-- security-audit-scripts-pack-registration-20261130-begin -->`…`-end -->`); intro paragraph untouched (mutant count still 11)

Module **stamp-docs** — `feature/audit-stamp-followup-docs` @ `a7b855339` (worktree `agents-ensemble-wt-stamp-docs`), 4 files, +66/−39:
- `docs/guidelines/guideline-air-gapped-audit-lane.md` (+3/−3) — §3 step 2 (:36), §6 (:71), §9 honest gap line (:89)
- `scripts/security-audit/README.md` (+27/−18) — :122 env table, "UNVERIFIED" block → "Verified on this host (2026-11-30) — formerly UNVERIFIED", new "## Freshness stamp (schema v2)", exit-contract line
- `docs/runbooks/air-gapped-security-audit.md` (+26/−18) — :4 pointer, :27, :45-56 UNVERIFIED block, :58-64 "UNTESTED by design", :80-81, dated follow-up bullet APPENDED to the :145-157 transcript (observed lines not rewritten)
- `CHANGELOG.md` (+10/−0) — new `## [Unreleased]` → `### Fixed — air-gapped audit lane freshness stamp (commission audit-stamp-followup)`

Integrator: `.agents/shared/planning/sonic-team/audit-stamp-followup/HANDOFF.md` (this file). Union: 9 source/doc files + this handoff; +773/−155 across the nine.

## What changed

**ITEM 1 — F2 (tool_versions poison).** `mirror-refresh.sh`'s greedy `sed -n 's/.*\([0-9][0-9][0-9.]*\).*/\1/p'` (rightmost digit run per line) is REMOVED. The four anchored parsers `go_version_of` / `govulncheck_version_of` / `gitleaks_version_of` / `trivy_version_of` are mirrored verbatim from `precondition.sh:92-103` into the "helpers (mirrored …; scripts stay standalone)" block, and `tool_version_or_null <bin> <kind>` routes through them (`null` on an empty bin or an empty parse). Live proof (ITEM 4): the stamp now reads `"tool_versions": {"go": "1.26.1", "govulncheck": "v1.10.0", "gitleaks": "8.30.1", "trivy": "0.76.2"}` — was `"64" / "10.0" / "30.1" / "76.2"`.

**ITEM 2 — F1 contract (three distinct fields; a skipped download is never "updated").** Stamp schema v2 (pinned in BOTH briefs and in the docs — guideline §6, README "Freshness stamp (schema v2)"):
```
{ "schema_version": 2,
  "verified_at": "<ISO Z>", "verified_at_epoch": <int>,                 // (3) last VERIFIED-FRESH — the ONLY field the stamp-age gate reads
  "osv_source": "<url>", "osv_sha256": "<zip sha256>", "osv_entry_count": <int>,
  "osv_downloaded": true|false,                                          // this run installed a new bundle
  "trivy_db_updated_at": "<ISO>|null",                                   // (1) artifact BUILD time = metadata.json UpdatedAt
  "trivy_db_downloaded_at": "<ISO>|null",                                // (2) last successful DOWNLOAD = metadata.json DownloadedAt (null if trivy wrote none)
  "trivy_db_next_update": "<ISO>|null",                                  // live expiry = metadata.json NextUpdate
  "trivy_db_downloaded": true|false,                                     // true iff metadata.json sha256 changed across the trivy leg
  "tool_versions": {...} }
```
`refreshed_at` / `refreshed_at_epoch` are REMOVED (renamed to `verified_at*`). Every consumer updated in the same change — the renamed-field-with-a-stale-consumer class is closed by leg T29 (a pre-v2 stamp is now REFUSED, not silently accepted via the old mtime fallback, which is also removed from both consumers).
- Writer (`mirror-refresh.sh`): trivy leg still runs FIRST; `sha256(db/metadata.json)` is taken BEFORE and AFTER `trivy image --download-db-only`; `trivy_db_downloaded = (before != after)`; the script NEVER writes metadata.json (a no-op leaves it byte-identical). Messages — exact phrases: `trivy DB: downloaded — …` | `trivy DB: verified, not downloaded — … (metadata.json byte-identical; NextUpdate=…)`; `OSV: downloaded, swapped — …` | `OSV: verified, unchanged — … (sha … matches the previous stamp)`; final line `freshness stamp: … (verified_at …; schema_version 2)`. Header exit comment: a no-op refresh still exits 0 (verified+stamped).
- Defensive post-trivy guard (integrator-pinned addition, not in the dispatch text): `rfc3339_epoch` is mirrored into the refresher; if metadata.json is missing, or NextUpdate is absent/unparseable/≤ now, the refresher `fail3`s ("trivy DB not fresh after the refresh — nothing stamped") — it never writes a stamp its own consumer would refuse. Fires only in the anomalous case (a successful download always carries a future NextUpdate; a no-op implies a fresh DB).
- Consumers: `precondition.sh` `stamp_epoch` = `verified_at_epoch` → parse `verified_at` (GNU, then BSD date) → FAIL (no mtime fallback). Two NEW checks with their own `[FAIL]` names: `freshness-stamp-tools` (stamp `tool_versions` must equal the LIVE versions from the SAME anchored parsers — NOT the pins, because go is a floor; both sets printed on mismatch) and `freshness-stamp-expiry` (the STAMP's `trivy_db_next_update` must be present, parseable, in the future). The ARTIFACT gate `check_trivy_db` is UNCHANGED and keeps deciding on metadata.json's NextUpdate, never on the stamp. READY is now `READY (9 checks passed)`. `scan-offline.sh` mirrors all three as `die 3` (naming `verified_at` / both tool sets / the stamp expiry + `mirror-refresh.sh`); its artifact gate is unchanged.
- **OSV half — DECISION (recorded here as the dispatch asked):** the zip is ALWAYS fetched (the curl IS the egress probe; the exit-3 no-egress refusal is unchanged). `OSV_SHA` is compared to the PREVIOUS stamp's `osv_sha256` (the key exists in both the old and the v2 schema, so the very first v2 run could already compare). sha identical AND `$OSV_DIR` exists with ≥ `MIN_ENTRIES` `*.json` → `osv_downloaded:false`, unpack/validate/swap SKIPPED, message `OSV: verified, unchanged`; otherwise the full unzip → validate-every-entry → atomic-swap path runs, `osv_downloaded:true`, `OSV: downloaded, swapped`.

**ITEM 3 — now-FALSE "flat layout unproven" markers corrected at source.** Every listed carrier now states the proven fact with evidence pointers (`.agents/tester/RESULTS/sonic-pok-frontdoor-audit-lane-results.md:88`/`:119`; `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/mirror-refresh-happy-path.md` §5 — `exit 0 in 21.975 s` at its :14, `content-length 13110345` at its :118/:122): on 2026-11-30 the live host refresh under the deployed prod plist PATH (trivy download leg under the module-F scoped DOCKER_CONFIG) downloaded the DEFAULT URL's bundle, unpacked a FLAT `<ID>.json` layout, validated 10,077 entries and swapped atomically. Corrected: guideline :36, :71 (schema now pinned), :89 (both false clauses removed; the still-true gaps — nightly schedule is a human gate, POK `project_id` not live until rebuild+restart — kept); README :122, :129-146 (both bullets), plus the new schema section and the exit-contract line; runbook :4, :27, :45-56, :58-64, :80-81, and a DATED follow-up bullet appended to the transcript (history not rewritten); `mirror-refresh.sh` header :19-21 and :26. Post-edit grep `UNVERIFIED|unproven|never downloaded|UNTESTED by design` across the three docs → ONE hit: README :129 `## Verified on this host (2026-11-30) — formerly UNVERIFIED` (a true statement, the retitled header).

**ITEM 4 — LIVE REFRESH RUN (fixed script, defaults, this host) — 2026-11-30T13:46:38Z → 13:46:43Z, tree `f2370df91`.**
BEFORE: stamp `refreshed_at 2026-11-30T12:11:35Z`, `refreshed_at_epoch 1796040695`, `osv_sha256 af38a170…bdd7`, `osv_entry_count 10077`, `trivy_db_updated_at 2026-11-30T07:04:32.377828278Z`, `trivy_db_next_update 2026-12-01T07:04:32.377827928Z`, `tool_versions {go "64", govulncheck "10.0", gitleaks "30.1", trivy "76.2"}` · `shasum -a 256 ~/.cache/trivy-db/db/metadata.json` = `73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10` · metadata.json `{"Version":2,"NextUpdate":"2026-12-01T07:04:32.377827928Z","UpdatedAt":"2026-11-30T07:04:32.377828278Z","DownloadedAt":"2026-11-30T07:47:44.37207Z"}` · OSV dir 10077 entries · stamp mtime 19:11:35 local. Env: 0 `SECURITY_AUDIT_*`, 0 `DOCKER_CONFIG` (true defaults; the script's own task-scoped empty DOCKER_CONFIG applied).
RUN (verbatim): `trivy DB: verified, not downloaded — /Users/nguyenminhkha/.cache/trivy-db (metadata.json byte-identical; NextUpdate=2026-12-01T07:04:32.377827928Z)` · `OSV: verified, unchanged — 10077 entries at /Users/nguyenminhkha/.cache/osv-go-db (sha af38a170…bdd7 matches the previous stamp)` · `freshness stamp: /Users/nguyenminhkha/.cache/security-audit/freshness.json (verified_at 2026-11-30T13:46:42Z; schema_version 2)` · **EXIT_CODE=0**.
AFTER (full stamp — no secrets in it):
```
{ "schema_version": 2, "verified_at": "2026-11-30T13:46:42Z", "verified_at_epoch": 1796046402,
  "osv_source": "https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip",
  "osv_sha256": "af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7", "osv_entry_count": 10077, "osv_downloaded": false,
  "trivy_db_updated_at": "2026-11-30T07:04:32.377828278Z", "trivy_db_downloaded_at": "2026-11-30T07:47:44.37207Z",
  "trivy_db_next_update": "2026-12-01T07:04:32.377827928Z", "trivy_db_downloaded": false,
  "tool_versions": {"go": "1.26.1", "govulncheck": "v1.10.0", "gitleaks": "8.30.1", "trivy": "0.76.2"} }
```
trivy metadata sha BEFORE == AFTER (`73c1345c…ec10`; byte-identical, as the no-op path requires); `osv_entry_count` 10077; live expiry `NextUpdate=2026-12-01T07:04:32.377827928Z`; the trivy leg REPORTED "verified, not downloaded" (quoted above) — nothing was downloaded; only `verified_at` moved (12:11:35Z → 13:46:42Z). Staging dir clean (`~/.cache/security-audit/` holds only `freshness.json`). The run is NOT scheduled anywhere.
Live probe arc on this host (read-only probe, same caches): BASE probe + poisoned stamp → `READY (7 checks passed)` rc=0 (the silent acceptance this commission closes) · NEW probe + poisoned stamp (pre-ITEM-4) → `NOT READY (7 passed, 2 unmet)` rc=1 naming `freshness-stamp: … no verified_at(_epoch) — not a v2 stamp` and `freshness-stamp-tools: stamp tool_versions {go=64, govulncheck=10.0, gitleaks=30.1, trivy=76.2} != live {go=1.26.1, …}` · NEW probe + the fixed-writer stamp (post-ITEM-4) → `READY (9 checks passed)` rc=0, `--json` `ready: true`. That last step is the writer→consumer round-trip on REAL data.

**PACK COVERAGE (dispatch ITEM 2 a+b).** `tests/test_security_audit_scripts.sh`: 25 legs/62 asserts → **30 legs / 84 asserts, PASS 84/0 rc=0** (run by the coder AND re-run by the integrator on the core worktree AND on the merged tree). Sibling `test/packs/security_audit_docker_scope_test.sh` **PASS 5/0 rc=0** on the merged tree (its DownloadedAt-less shim proves the `null` emission). New legs: **T25** successful hermetic refresh (shimmed curl serving a local zip, fake HOME, shimmed trivy/go/govulncheck/gitleaks) → exit 0, stamp parses with the v2 shape, `tool_versions` == the four pinned values (F2), `trivy DB: downloaded`, `OSV: downloaded, swapped`, `schema_version 2` line, swapped dir holds the bundle's entries · **T26** NO-OP refresh → exit 0, `verified, not downloaded` + `verified, unchanged`, NO downloaded message, `metadata.json` sha256 before == after, `trivy_db_downloaded:false` / `osv_downloaded:false`, `trivy_db_updated_at` unchanged, `trivy_db_downloaded_at` == the fixture's DownloadedAt, `verified_at_epoch` moved · **T27** poisoned `tool_versions` stamp (go "64") on a READY fixture → probe exit 1 `[FAIL] freshness-stamp-tools` naming BOTH sets; scan exit 3 naming go=64 + mirror-refresh.sh · **T28** past-expiry STAMP on a fixture whose ARTIFACT NextUpdate is 2099 → probe exit 1 `[FAIL] freshness-stamp-expiry` "in the PAST" while the artifact check stays `[OK]` (independence proven); scan exit 3 · **T29** pre-v2 stamp → probe exit 1 naming `verified_at`; scan exit 3. Fixture writer `make_stamp` emits v2 (pinned tool_versions, future expiry); T06b → `READY (9 checks passed)`; T05b's loop includes the two new names; T19b re-stamps its fixture (stamp==live is the contract).
NON-VACUITY (coder-run; scratch detached worktree at origin/latest `6a44208d0`, new pack copied in, PRE-FIX scripts): `RESULT: FAIL (64 passed, 22 failed, 0 skipped)` rc=1 — the 16 NEW-leg reds: T25b/c/d/e, T26b/c/f, T27a–d, T28a/b/d, T29a/b (pre-fix: no v2 fields or messages; probe rc=0 on the poisoned stamp, scan rc=0; pre-v2 stamp accepted); PLUS the EXPECTED fixture-schema cascade T05b×2 / T06b / T07 / T08 / T20 (pre-fix consumers fall back to the stamp MTIME on a v2 fixture — the exact renamed-field class this closes). Same scratch tree + merged scripts → `RESULT: PASS (84 passed, 0 failed, 0 skipped)` rc=0. Recorded in the PACKS.md row; its former "mirror DOWNLOAD path and trivy DB refresh are UNTESTED by design" claim is corrected (T25/T26 cover download + no-op hermetically; what remains untested by the pack is real egress and the real trivy binary).

## What is UNTESTED

- Module stamp-core (reported): real network egress and the real trivy binary in the PACK (both shimmed by design) — the real path is exercised ONLY by the ITEM 4 host run above (which was a no-op for trivy: the live trivy download branch — `trivy_db_downloaded:true` with the real binary — has run on this host only in the 2026-11-30 12:11Z predecessor run under the OLD script; under the NEW script the real-binary "downloaded" branch has NOT executed yet — it will on the first refresh after 2026-12-01T07:04Z).
- Integration seam NOT covered by the pack: the stamp the WRITER produces is never fed back into `precondition.sh` inside the pack (T25/T26 assert the written JSON via python; T27–T29 feed hand-written stamps). It IS proven live (ITEM 4: writer → `READY (9 checks passed)`), but there is no hermetic regression leg for a future writer/consumer format drift. Candidate follow-up: a T30 round-trip leg (refresh into the fixture, then probe → READY).
- The OSV "downloaded, swapped" branch under the NEW script on the real host: not exercised by ITEM 4 (the zip sha matched the previous stamp → unchanged path). Exercised hermetically by T25 (5-entry local zip) and by the pre-fix 12:11Z live run (10,077 entries, atomic swap) — the swap code itself is unchanged by this commission except for being moved under the `else`.
- The post-trivy guard's `fail3` branches (missing / unparseable / past NextUpdate after the leg): not exercised by any pack leg (a shimmed trivy always writes a future NextUpdate). Defensive code; the consumer-side equivalents ARE covered (T24c/T24j/T28).
- Module stamp-docs: docs only — proofread; the cited figures (`21.975 s`, `13110345` B) were verified by the integrator to exist at `mirror-refresh-happy-path.md:14` and `:118/:122`.
- The live `scan-offline.sh` gate was NOT run against a real module with the new stamp (it would run the real scanners); its new `die 3` branches are covered hermetically by T27d/T28d/T29b, and its READY path by T12/T14–T17/T22 on v2 fixtures.

## Known risks

- **READY count changed 7 → 9** (`READY (9 checks passed)`); anything grepping the literal "READY (7 checks passed)" would break — repo grep found none outside the pack (updated).
- **stamp == LIVE toolchain is strict by design:** a toolchain bump (e.g. a go minor upgrade, or a govulncheck re-pin) makes BOTH consumers refuse until `mirror-refresh.sh` re-runs on the HOST. That is the intended contract (the stamp describes the toolchain that was verified), but operators must expect a NOT READY after any scanner upgrade. The `freshness-stamp-tools` FAIL line names both sets, so the cause is visible.
- **Pre-v2 stamps are refused (no mtime fallback).** Any host carrying an old-schema stamp goes NOT READY until a refresh — correct, but it is a behavior change for every host with the old stamp; ITEM 4 did the refresh on THIS host only.
- The OSV "verified, unchanged" path trusts the previous stamp's `osv_sha256` + a directory entry count ≥ MIN_ENTRIES; it does NOT re-validate the on-disk entries' JSON on a no-op. A corrupted snapshot whose dir still has ≥1000 `.json` files and whose previous stamp matches the live zip would be reported "verified, unchanged". The probe's `osv-snapshot` check has the same count-only strength (pre-existing). Low likelihood (the swap is atomic); noted for honesty.
- `trivy_db_downloaded_at` is whatever trivy wrote in `DownloadedAt`; trivy did not write it on the 12:11Z run's metadata until its own download — a host whose metadata lacks the key gets `null` (the docker-scope shim proves the null path). Not an error.
- The docs describe the trivy "downloaded" message only as `trivy_db_downloaded:true` + the phrase list omits `trivy DB: downloaded` — no contradiction with the script (which prints exactly `trivy DB: downloaded — …`), just an omission in the README phrase list.
- Ordering hazards at merge: none — the two modules' file sets are disjoint; both merges were clean `--no-ff` (no conflict, no bounce).
- Host state after ITEM 4: the live stamp is v2 and the probe is READY (9) — but the OSV dir was NOT re-swapped (unchanged), so the on-disk OSV snapshot's provenance is still the 12:11Z run (same sha `af38a170…`).

## How to verify

On the MERGED tree (`feature/audit-stamp-followup`, this commit or later; or the landed `origin/latest`):
```
# 1. the two registered packs (hermetic; ~1 min)
timeout 600 bash test/packs/security_audit_scripts_test.sh      # expect: RESULT: PASS (84 passed, 0 failed, 0 skipped), rc=0
timeout 600 bash test/packs/security_audit_docker_scope_test.sh # expect: RESULT: PASS (5 passed, 0 failed, 0 skipped), rc=0
# 2. bash 3.2 parse of all four scripts (the lane's compatibility floor on this host)
for s in provision.sh mirror-refresh.sh precondition.sh scan-offline.sh; do /bin/bash -n scripts/security-audit/$s && echo "$s OK"; done
# 3. read-only probe on THIS host (live caches) — expect READY (9 checks passed)
bash scripts/security-audit/precondition.sh; echo rc=$?
# 4. the live stamp must be v2 and carry the four correct tool_versions
python3 -c 'import json; d=json.load(open("'"$HOME"'/.cache/security-audit/freshness.json")); assert d["schema_version"]==2 and d["tool_versions"]=={"go":"1.26.1","govulncheck":"v1.10.0","gitleaks":"8.30.1","trivy":"0.76.2"}, d; print("stamp v2 OK")'
# 5. the no-op contract on the live host (HOST only; egress; ~5 s; leaves metadata.json byte-identical)
#    shasum -a 256 ~/.cache/trivy-db/db/metadata.json; bash scripts/security-audit/mirror-refresh.sh; shasum -a 256 ~/.cache/trivy-db/db/metadata.json
#    expect: "trivy DB: verified, not downloaded" (while the cached DB is inside NextUpdate), identical sha before/after, exit 0
# 6. non-vacuity (optional, ~1 min): scratch tree at the PRE-fix base, run the new pack → RESULT: FAIL (64 passed, 22 failed …), rc=1 (16 new-leg reds named above)
# 7. docs: grep -n "UNVERIFIED\|unproven\|never downloaded\|UNTESTED by design" docs/guidelines/guideline-air-gapped-audit-lane.md scripts/security-audit/README.md docs/runbooks/air-gapped-security-audit.md
#    expect exactly ONE hit: README "## Verified on this host (2026-11-30) — formerly UNVERIFIED"
```
Diff under review: `git diff 6a44208d0a520eef03b0f8f1a03704a6ad14ba1d..<integration tip>` (9 files, +773/−155).

## Bash-raises used

none — every command ran under the 600 s default; both packs are wrapped in `timeout 600`; the ITEM 4 live run (4.4 s) ran under `proc` (non-blocking) with its output captured to a log, not as a raised bash call.

## Complexity self-assessment

**medium** — assessed at plan-open after the explore + module split; proceeded (LOW/MEDIUM path). No handover was raised; no override applies. Drivers: one shared schema across writer + two consumers + fixture writer + docs (pinned verbatim in both briefs to avoid negotiation), bash 3.2 standalone-script fence, hermetic pack with non-vacuity, no daemon/DB/CI path, fully reversible (scripts + docs). The stamp-core module was deliberately kept as ONE module (writer, consumers, fixture writer and new legs share one contract; splitting the pack from the scripts would have left a pack its author could not run green in isolation).

---

## Appendix A — D0 inventory (INVENTORY ONLY; nothing deleted or rewritten on the strength of it)

Every executable on `origin/latest` (`6a44208d0`) that can decide an audit's readiness or outcome:

| Path | Role | Exit contract (codes + tokens) | Consumer |
|---|---|---|---|
| `scripts/security-audit/provision.sh` | HOST: probe / install / warm-cache the pinned toolchain | probe 0 READY / 1 NOT READY / 2 usage · install 0 / 1 / 2 / 3 no-egress / 4 repo changed · warm-cache 0 / 2 / 3 / 4. Reads NO stamp, NO NextUpdate. Tokens: tool names + sentences. | HOST (human); pack T02/T21 |
| `scripts/security-audit/mirror-refresh.sh` | HOST: refresh OSV + trivy caches, WRITE the stamp | 0 verified+stamped (no-op still 0) / 2 usage-env / 3 refused, nothing stamped. Tokens: `REFUSAL (exit 3): …`, the leg phrases. | HOST (human); pack T10/T25/T26; docker-scope pack |
| `scripts/security-audit/precondition.sh` | DISPATCHER: READ-ONLY readiness probe (implementation #1 of the gate) | 0 READY / 1 NOT READY (one `[FAIL]` per check) / 2 usage. Check names (the de-facto token set): go, govulncheck, gitleaks, trivy, osv-snapshot, freshness-stamp, freshness-stamp-tools, freshness-stamp-expiry, trivy-db. `--json` `{ready, checks[]}`. | dispatcher (runbook :83-97, guideline §3 step 3 / §5); pack T03/T05–T09/T19/T20/T24/T27–T29 |
| `scripts/security-audit/scan-offline.sh` | LANE: hermetic scan runner; its pre-flight is implementation #2 of the SAME readiness decision, then the scan | 0 completed / 1 findings / 2 usage-or-tool-error / 3 precondition unmet / 4 target mutated. Tokens: `REFUSAL (exit N): …`. | lane (runbook :99-108, guideline §3 step 4); pack T04/T12–T18/T22–T24/T27d/T28d/T29b |
| `tests/test_security_audit_scripts.sh` (wrapper `test/packs/security_audit_scripts_test.sh`) | hermetic pack for the four scripts | 0 PASS / 1 FAIL; 30 legs / 84 asserts | `.agents/tester/PACKS.md` registration; tester |
| `test/packs/security_audit_docker_scope_test.sh` | hermetic pack for the trivy-download DOCKER_CONFIG scoping | 0 PASS / 1 FAIL; 5 asserts | PACKS.md registration; tester |
| `docs/runbooks/air-gapped-security-audit.md` | operator/dispatcher runbook — invokes exactly the four scripts above (probe/install/warm-cache, mirror-refresh, precondition [--json], scan-offline) | n/a (documents the contracts) | humans + dispatching agents |
| `docs/guidelines/guideline-air-gapped-audit-lane.md`, `scripts/security-audit/README.md` | doctrine + contracts | n/a | humans; the guideline ships via `stage.sh` into `guidelines/` |
| `agents/sweeper/skills-template/sast-toolchain.lib.sh` + `sast-toolchain.md` | a DIFFERENT toolchain's installer library + skill body (the sweeper "aegis" SAST suite: semgrep, gitleaks, cppcheck, clang-tidy, trivy under `$AEGIS_TOOLBENCH_ROOT`) — a skill TEMPLATE with placeholder sha256 pins (`pin-before-first-install`) | `aegis_readiness_probe` 0 warm / 1 cold / 2 in-progress-other · `aegis_scan_status_ok` 0 clean / 1 findings (a successful scan) / ≥2 failure · install 0 / verify-fail 1. Function-level contract, not a script exit. | the sweeper skill that sources it; NOT the audit lane |

Census facts: no script sources another (all standalone by design; helpers mirrored); there is NO `reason=` token set anywhere in the lane or the packs (the vocabulary is check names + `REFUSAL (exit N)` lines + sentences); NO daemon/Python, Makefile, or CI reference to the lane (repo-wide grep: only the two docs above point at the scripts).

Comparison against the "earlier implementation" (Ari's decision #2 concern — overwritten by path vs converged by design):
- `d8749dc83` (2026-11-30, feat(security-audit): air-gapped security-audit lane …) and `7a46dbe57` (2026-11-30, fix(security-audit): enforce trivy-DB expiry …) BOTH exist as commits and BOTH are ANCESTORS of `origin/latest` (`git merge-base --is-ancestor` rc=0 / rc=0). Both worktrees still exist (`agents-ensemble-wt-security-audit-lane` @ d8749dc83, `agents-ensemble-wt-fix-audit-trivy-expiry` @ 7a46dbe57).
- `git ls-tree -r --name-only <sha> -- scripts/security-audit/ test/packs/ tests/test_security_audit_scripts.sh agents/sweeper/skills-template/ docs/runbooks/air-gapped-security-audit.md` lists the SAME lane path set at both SHAs as on origin/latest (4 scripts + README + runbook + wrapper + pack + the two aegis template files); NO lane path that existed then is missing now (`git ls-tree -r --name-only <sha> -- scripts/` shows no security-audit path outside `scripts/security-audit/` at either SHA).
- Lane-path deltas are ADDITIVE: `d8749dc83 → origin/latest` 5 files, +201/−15 (T24 legs, `|| true` guards, DOCKER_CONFIG scoping, README fixes); `7a46dbe57 → origin/latest` 5 files, +282/−3 (docker-scope pack +245, T24j +17, the two 2-char `|| true` fixes, mirror-refresh DOCKER_CONFIG +19). Nothing was replaced wholesale.

VERDICT: there is exactly ONE canonical gate family for the air-gapped audit lane — the four standalone scripts — with TWO implementations of the readiness decision (`precondition.sh` for the dispatcher, the inline pre-flight in `scan-offline.sh` for the lane) whose exit contracts differ BY DESIGN and are documented (0/1/2 vs 0/1/2/3/4). They do NOT disagree about the same tree today: on this host both accepted the poisoned stamp before this commission (probe `READY (7)`; the scan pre-flight read the same `refreshed_at_epoch`) and both refuse it after (T27d/T28d/T29b + the live probe). The earlier implementation was CONVERGED BY MERGE, not overwritten by path. The aegis skill-template is a different toolchain with its own contract and shares no state with the lane — adjacent, not competing. PROPOSED (separate commission, NOT started): (1) a differential AGREEMENT leg in the pack — run BOTH gate implementations on one fixture matrix and assert they agree on READY/NOT-READY for every cell (cheap; keeps the standalone fence); (2) optionally, generate the mirrored helper block from a single source at build time to retire the mirror-drift class for good (heavier; touches the standalone doctrine); (3) unrelated debt noticed: the aegis template's placeholder sha256 pins and `8.x-latest-pinned` / `0.x-latest-pinned` versions.

## Appendix B — restart.sh `_now_epoch` classification (REPORT ONLY; NO edits to restart.sh or lib.sh)

Claim under test: 3 unguarded `_now_epoch` sites at `:65`, `:322`, `:332`; an empty `_now_epoch` makes `_gate_latency` (`:316`) print `0.0` rather than `n/a`; classified EMPTY-VALUE PROPAGATION, not abort, because `restart.sh:63` is `set -u` only.

Evidence (origin/latest `6a44208d0`, quoted):
- `scripts/upgrade/restart.sh:63` → `set -u` (the ONLY `set` line in restart.sh: `grep -n '^set -' restart.sh` → exactly `63:set -u`; no `-e`, no `pipefail`).
- `scripts/upgrade/restart.sh:65` → `SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"` — NOT a `_now_epoch` site. The lib sourcing is `:85` → `. "$SCRIPT_DIR/lib.sh"` — also not a `_now_epoch` site. Neither line calls `_now_epoch`.
- `scripts/upgrade/restart.sh:316-319` → `_gate_latency() { awk -v a="$1" -v b="$2" 'BEGIN{printf "%.1f", (b-a)}' 2>/dev/null || printf 'n/a' }`
- `:322` `LZ_T0="$(_now_epoch)"` · `:324` `… latency=$(_gate_latency "$LZ_T0" "$(_now_epoch)")s …` (pass branch) · `:327` same in the fail branch · `:332` `RZ_T0="$(_now_epoch)"` · `:334` / `:337` the readyz equivalents.
- `scripts/upgrade/lib.sh:481` → `_now_epoch() { date +%s; }` — its only failure mode is `date` itself failing to run (e.g. not on PATH → 127, empty stdout) or a clock/locale error; `date +%s` has no argument-parse failure mode.
- `scripts/upgrade/lib.sh` adds NO `-e`: `grep -n 'set -[euo]' lib.sh` finds only two COMMENTS (:4825, :5027) — no `set` statement. So after `. lib.sh` at :85 the script still runs under `set -u` only.
- Site count: `grep -o '_now_epoch' restart.sh | wc -l` = **6** (not 21+6=27; the 47 `_now_epoch` lines are in lib.sh, including its definition and comments). All 6 are in `:322–:337`; 2 are bare assignments (`LZ_T0`, `RZ_T0`), 4 are inline expansions inside `GATE_DETAIL` string assignments. All 6 are unguarded (no `|| true`, no `${:?}`).

Empirical (this host, bash): `awk -v a="" -v b="" 'BEGIN{printf "%.1f", (b-a)}'` → `0.0`, rc=0 — awk coerces the empty strings to 0 and SUCCEEDS, so the `|| printf 'n/a'` guard never fires (it only covers awk itself failing). `bash -c 'set -u; X="$(false)"; echo "continued X=[$X]"'` → `continued X=[]` (the script continues with an empty X; rc of the assignment is nonzero but unused). `bash -c 'set -eu; X="$(false)"; echo continued'` → prints nothing, rc=1 (it WOULD abort under `-e`).

CONFIRMED, with two corrections to the dispatch's statement: the classification **EMPTY-VALUE PROPAGATION, not abort** is correct — because restart.sh is `set -u` only and lib.sh does not add `-e`, a failing `_now_epoch` yields `LZ_T0=""`/`RZ_T0=""` and `_gate_latency "" ""` prints `0.0` (never `n/a`), which the `restart_gate` detail journal then records as a plausible-looking `latency=0.0s`. Corrections: (a) `:65` is `SCRIPT_DIR=…`, not a `_now_epoch` site — the dispatch's ":65 (SCRIPT_DIR→lib.sh sourcing)" does not hold on this tree; the real unguarded sites are the six at `:322–:337` (a failed lib.sh source at `:85` would leave `_now_epoch` undefined → "command not found" → the same empty-value class, but the script would already be broken at `resolve_env`, which is not what the claim describes); (b) the count is 6 sites in restart.sh, not 27 (the "21 direct" figure does not match any file — lib.sh has 47 referencing lines). If a fix is ever wanted it is a one-token change per site (`|| true` + an `${LZ_T0:-}` default, or a `_now_epoch || echo 0` with an explicit `n/a` when either operand is empty) — NOT done here, per the commission.
