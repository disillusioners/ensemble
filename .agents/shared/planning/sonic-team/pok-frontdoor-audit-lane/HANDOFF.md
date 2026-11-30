# HANDOFF — pok-frontdoor-audit-lane

**Commission:** Ensemble runtime + doctrine — front-door POK writes, the air-gapped audit lane, the shipped guideline.
**Round:** **re-dispatch #2** — the reviewer's ONE MAJOR (precisely bounded) plus the residual findings. Route: STANDARD. Complexity: **medium** (assessed by sonic-developer at plan-open; unchanged).
**Base:** `025aca1f8e2e64f5c1e431a26f906960657fe529` (the landed `origin/latest`).
**Integration branch:** `feature/pok-frontdoor-audit-fix2` (worktree `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-sonic-pok-audit-fix2`).
**Integration tip — RECONCILABLE, not a frozen sha.** The stable anchor is `6be0c4a9c65b6a560ea754bf6c923b9df0bc7b1a` = the commit at which all six modules were merged `--no-ff` in merge-order slots 1→2→3→4→5→6 with **zero merge conflicts**. That anchor holds the six modules' merged state, including **ALL PRODUCTION CODE** — the two `|| true` guards and module F's `DOCKER_CONFIG` scoping — and **NO production code changed after it** (`git diff 6be0c4a9c..HEAD -- scripts/` is empty). What DID change after the anchor: this handoff and the planning-dir transcripts (docs), `.agents/tester/PACKS.md` (the pack registry), the sonic-tester's RESULTS file, **AND the tester's hermetic coverage pack `test/packs/security_audit_docker_scope_test.sh` (a 245-line executable pack, 5 asserts, `PASS 5/0`, non-vacuity proven against the pre-fix script as `FAIL (2 passed, 3 failed, 0 skipped)`) plus its PACKS.md row** — that pack is COVERAGE, not documentation, and it is the only automated coverage of module F's download-path scoping. Resolve the CURRENT branch tip with `git rev-parse feature/pok-frontdoor-audit-fix2` — never trust a sha quoted inside this file, because a commit cannot name itself. NOT PUSHED — the landing is a separate follow-up turn (branch `land/<name>` from the FRESH `origin/latest`, per the Emperor's rule).
**Landing discipline (unchanged):** explicit refspec `git push origin land/<name>:latest`; no force, no tag, no release cut, no promote, no daemon restart, no `~/agents-ensemble` touch.

## Files touched across modules

Six modules, disjoint file sets, merged `--no-ff` in merge-order slots, no conflicts.

**Module A — `fix-unparseable-timestamp-abort` (slot 1, branch `feature/pok-audit-fix2-a` @ `dfdd74141`)**
- `scripts/security-audit/precondition.sh` (+1/−1)
- `scripts/security-audit/scan-offline.sh` (+1/−1)
- `tests/test_security_audit_scripts.sh` (+17)

**Module B — `docs-residuals-and-pack-registration` (slot 2, branch `feature/pok-audit-fix2-b` @ `816547a95`)**
- `docs/runbooks/air-gapped-security-audit.md` (+2/−2)
- `.agents/tester/PACKS.md` (+1/−1)
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/handoff-residual-wording.md` (new, 101 lines)

**Module C — `host-mirror-refresh-happy-path` (slot 3, branch `feature/pok-audit-fix2-c` @ `703b3e0a2e35`)**
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/mirror-refresh-happy-path.md` (new, 407 lines)

**Module D — `restart-sh-sweep-readonly` (slot 4, branch `feature/pok-audit-fix2-d` @ `6eb0c981f3d7c987ec0def1af752d797e76099f1`)**
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/restart-sh-sweep.md` (new, 78 lines)

**Module E — `deployed-path-verification` (slot 5, branch `feature/pok-audit-fix2-e` @ `cfb9babc3`)**
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/deployed-path-verification.md` (new, 192 lines)

**Module F — `trivy-db-refresh-credential-helper-break` (slot 6, branch `feature/pok-audit-fix2-f` @ `3c922bfc425d8387ec820986ad617915a060c133`)**
- `scripts/security-audit/mirror-refresh.sh` (+18/−1)
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/trivy-credential-helper-fix.md` (new, 129 lines)

**Sonic-tester artifacts (committed by the developer on re-dispatch #1; the tester role does not commit):**
- `test/packs/security_audit_docker_scope_test.sh` (new, 245 lines) — hermetic pack, **5 asserts** (DS1–DS5), covering the `DOCKER_CONFIG` scoping on the trivy DOWNLOAD that the sibling pack never reaches. **Non-vacuity proven**: same pack vs the PRE-FIX `mirror-refresh.sh` → `RESULT: FAIL (2 passed, 3 failed, 0 skipped)`, rc 1 (DS1/DS2/DS4 red); merged script → `RESULT: PASS (5 passed, 0 failed, 0 skipped)`, rc 0.
- `.agents/tester/RESULTS/sonic-pok-frontdoor-audit-lane-results.md` (new, 167 lines) — the integration gate results.
- one new `.agents/tester/PACKS.md` row for `security_audit_docker_scope` (tagged `sonic`), kept SEPARATE from the `security_audit_scripts` row.

**Developer-authored (sonic-developer, the integration layer):**
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/HANDOFF.md` (this file)

**Total vs `origin/latest`:** **13 non-handoff files changed, 1,409 insertions(+), 6 deletions(-)** — EXACT and stable (the six modules' 11 files at +947/−6, the sonic-tester's two artifacts at +412/−1, and the re-dispatch #1 documentation fix at +44/−5). This handoff's own rewrite is **self-referential** — its diff changes as this file is edited, so no number for it can be final here: resolve the true total with `git diff --shortstat origin/latest..feature/pok-frontdoor-audit-fix2`.

## What changed

**The MAJOR is fixed.** `rfc3339_epoch` (duplicated at `precondition.sh:133-143` and `scan-offline.sh:110-120`) returns 1 when it cannot parse a timestamp. Both callers assigned its output DIRECTLY under `set -euo pipefail`, and an assignment whose command substitution exits non-zero ABORTS the script BEFORE the guard on the next line. So an unparseable trivy `NextUpdate` made `precondition.sh` exit 1 with **zero output** (its results accumulate in memory and print only at the end) and made `scan-offline.sh` exit **1** — inverting the frozen contract, where exit 1 means "findings present" and exit 3 means "precondition unmet". The fix appends `|| true` inside the substitution, matching the house style at `scripts/upgrade/stage.sh:218` and `scripts/upgrade/boot_smoke.sh:240`:
- `precondition.sh:259` → `_ctd_epoch="$(rfc3339_epoch "$_ctd_next" || true)"`
- `scan-offline.sh:211` → `_sod_epoch="$(rfc3339_epoch "$_sod_next" || true)"`

Post-fix the guard on the next line fires: the probe exits 1 **naming the unparseable value**; the scan dies 3 **naming `mirror-refresh.sh`**. Nothing else in either script changed.

**Pack leg T24j** (inside the T24 block, after T24i; one compound assert, no new `echo "== "` header): a fixture trivy DB whose `db/metadata.json` carries `NextUpdate: "not-a-timestamp"` must make the probe exit 1 naming that value AND the scan exit 3 naming `mirror-refresh.sh`. **Pack: 61 → 62 asserts** (25 legs), verified by the developer on the merged tree: `RESULT: PASS (62 passed, 0 failed, 0 skipped)`. **Non-vacuity re-verified by the developer** in a scratch tree carrying the PRE-FIX scripts (`git show 025aca1f8:…`) plus the new pack: `FAIL: T24j expected probe rc=1 naming value + scan rc=3 naming mirror-refresh.sh, got probe rc=1:  ; scan rc=1: ` → `RESULT: FAIL (61 passed, 1 failed, 0 skipped)`. The empty probe output and the wrong scan rc are exactly the silent-abort signature the leg exists to catch.

**Docs residuals (5 of 5 closed).** The runbook's inverted count labels now match the README ("proxy-mode offline 65 vs online 41; layout-mode offline 61 vs online 38"). `.agents/tester/PACKS.md` carries the TRUE numbers (25 legs / 62 asserts, PASS 62/0 — it still said "24 legs / 52 asserts / PASS 52/0" from base `10f4a0261`), extended in place inside its own registration block, with T24j added to the scope description and the deployed-PATH verification noted as EVIDENCE, not a new leg. The three HANDOFF.md wording residuals (wrong refusal leg, no-egress heading over a host-side script, and the two unparseable-case overclaims) are corrected **in this file** below; module B's proposed replacement wording is preserved verbatim in `handoff-residual-wording.md`.

**The host-side refresh ran for real, for the first time, under the deployed PATH** (module C): exit 0 in 21.975 s. The OSV bundle fetched from the default URL (HTTP 200, 13,110,345 B, sha256 `af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7`), 10,077 `<ID>.json` entries unpacked flat (the nesting fallback was NOT taken), every entry JSON-validated, atomically swapped into `~/.cache/osv-go-db`, and the freshness stamp written atomically. **The default OSV URL's flat layout is now VERIFIED** — the "UNVERIFIED" marker in the README/runbook/guideline can be retired by its owning lane.

**A host defect that blocked the refresh was found and fixed (module F).** The trivy leg could not refresh the DB on this host: `trivy image --download-db-only` aborted with `error getting credentials - err: exec: "docker-credential-desktop": executable file not found in $PATH`. Root cause is HOST state, not lane code — `~/.docker/config.json` declares `"credsStore": "desktop"` but Docker.app is not installed, so the credential helper is absent; the trivy DB is a PUBLIC artifact that needs no credentials, but trivy's OCI client consults the credential store incidentally. The fix scopes an empty `DOCKER_CONFIG` (or an operator override) to the trivy process ONLY, leaving the host config file untouched. **Developer-verified end-to-end:** with the host's broken `credsStore` intact, the trivy leg now downloads 138.76 MiB successfully (`Artifact successfully downloaded`), the refresh exits 0, the stamp is written, and `~/.docker/config.json` is byte-identical afterwards.

**The deployed PATH was verified against the REAL tools for the first time** (module E). The deployed daemon PATH (18 entries, extracted verbatim from the prod plist) has NO `~/go/bin` and NO `/usr/local/go/bin`, so `command -v go` and `command -v govulncheck` are **NOT ON PATH**; the scripts resolve all four tools **BY EXPLICIT PATH** via `tool_lookup`'s documented defaults (go → `/usr/local/go/bin/go`, govulncheck → `$HOME/go/bin/govulncheck`, gitleaks → `/opt/homebrew/bin/gitleaks`, trivy → `/opt/homebrew/bin/trivy`). All four scripts ran: `provision.sh probe` rc 0 READY, `precondition.sh` rc 0 READY (7/7), `scan-offline.sh` rc 1 (findings present — the correct contract outcome for a module with findings: govulncheck rc 3, gitleaks 29, trivy 27 vulns), `mirror-refresh.sh` rc 0. No script failed, so no guard leg was added and the pack stays at 62 asserts.

**`scripts/upgrade/restart.sh` was NOT touched.** Module D swept it READ-ONLY: 21 direct command-substitution assignment sites (plus 6 embedded inline substitutions) — the list with file:line, call shape, whether the helper can return non-zero, and whether the empty value is guarded downstream is in `restart-sh-sweep.md` and is summarised under **Known risks** below. **The severity framing is corrected: `restart.sh` sets ONLY `set -u` (line 63) — there is NO `set -e` and NO `pipefail` anywhere in the file, and `lib.sh` (sourced at :88) does not set them either (its `set` hits at :6011/:6014 are positional-parameter assignments; the "these scripts run with `set -e`" text at :5188 is a COMMENT about the bounded-wait family).** So these sites are **empty-value propagation**, NOT the silent abort that was the MAJOR — same SHAPE, DIFFERENT consequence. Under `set -u` alone, `V="$(helper)"` with a failing helper CONTINUES with `V` empty.

## What is UNTESTED

- **The refresh's FAILURE legs were not exercised by this lane** (no-egress exit 3, implausible-bundle refusal, swap-failure rollback). The hermetic pack covers them; module C was scoped to the happy path and module F to the trivy leg.
- **The trivy DB download path was never exercised by the PACK** — it is hermetic and shims trivy. The real download is covered only by the out-of-pack evidence in `trivy-credential-helper-fix.md` and `mirror-refresh-happy-path.md`, NOT by an automated leg. A future pack leg would need a live-network fixture (out of scope for a hermetic pack).
- **`SECURITY_AUDIT_DOCKER_CONFIG`'s explicit-override branch was exercised by code review only**, not by a live run (module F). The default (empty store) and the `DOCKER_CONFIG` branch were both run live.
- **The expiry check depends on the local `date`.** `rfc3339_epoch` tries GNU `date -d` first and falls back to BSD `date -j -u -f`. A timestamp in a third format fails CLOSED (unparseable → NOT READY / `die 3`), never open — but only because the `rfc3339_epoch` assignment is guarded with `|| true` (house style per `scripts/upgrade/stage.sh:218` and `boot_smoke.sh:240`); pre-fix the unguarded assignment aborted under `set -euo pipefail` with rc=1 and no output, so the named-failure behaviour did not hold. A host whose `date` supports neither form would report every timestamp unparseable (fail-closed, not silent).
- **The stamp's `tool_versions` are wrong in all four entries** and were NOT fixed (module C finding F2, developer-reproduced): `tool_version_or_null`'s greedy unanchored `sed -n 's/.*\([0-9][0-9][0-9.]*\).*/\1/p'` scrapes the LAST numeric run, so `go version go1.26.1 darwin/arm64` yields `"64"`. The stamp reads `"go": "64", "govulncheck": "10.0", "gitleaks": "30.1", "trivy": "76.2"`. Auditability only — no consumer reads `tool_versions`; `precondition.sh:92-103` already has correct anchored parsers.
- **The stamp's trivy timestamps are the PRE-EXISTING ones** (module C finding F1, developer-reproduced): the trivy leg is a silent no-op when the cached DB is still inside its `NextUpdate` window — it exits 0, downloads nothing, prints nothing, and leaves `metadata.json` byte-identical, yet the script prints "trivy DB updated:" and the stamp reuses the old timestamps.
- **The `osv_sha256` was not cross-checked against the GCS object etag/md5** (different digest families) — module C.
- **The mirror-refresh happy path was NOT re-run against the real `~/.cache/trivy-db` after module F's fix** — the developer re-ran it with a THROWAWAY cache dir (exit 0, 138.76 MiB downloaded, stamp written) and module E re-ran it against the real host caches (exit 0) while module F's fix was NOT yet merged. A post-fix run against the real `~/.cache/trivy-db` is UNTESTED in this lane.
- **The restart.sh sweep is static analysis only** — no runtime test (read-only module). The "helper can return non-zero" and "guarded downstream" claims come from source inspection; the developer independently confirmed the two `_now_epoch` sites' helper (`lib.sh:481` = `date +%s`) and that `_gate_latency` (`restart.sh:316-320`) already folds awk failure to `n/a`.
- **The RFC3339 parse helper is exercised on whichever `date` implementation the test host provides** (GNU `date -d` first, the BSD `date -j -f` fallback second) — **this host exercises the BSD path** (`date -j -u -f`), so the GNU branch is NOT covered by any run in this lane. The `|| true` guard makes an unparseable value fail CLOSED on BOTH branches, but only the BSD branch was executed here.
- **No full `scan-offline.sh` run against the refreshed snapshot as a REPO module** — module E scanned a COPY of `llm-supervisor-proxy` from `/tmp`, never a live repo, to avoid mutating a real checkout.

## Known risks

- **The stamp's trivy half over-estimates freshness by up to a full trivy validity window (module C finding F1, MAJOR, reported NOT fixed — outside this lane's file scope).** The trivy leg is a silent no-op while the cached DB is fresh: exit 0, no download, no output, `UpdatedAt` unchanged, yet the script prints "trivy DB updated:" and the stamp records the PRE-EXISTING `trivy_db_updated_at` / `trivy_db_next_update`. A consumer trusting `refreshed_at` believes the trivy half is fresh when it is not. Fixing it means deciding what "refreshed" means for a skipped download — a contract question for the owning lane.
- **The stamp's `tool_versions` are wrong in all four entries (module C finding F2, MAJOR, reported NOT fixed — outside this lane's file scope).** Auditability only; no consumer reads the field, and the correct anchored parsers already exist at `precondition.sh:92-103`.
- **The stamp step makes an extra, undocumented egress to `vuln.go.dev` (module C finding F3, minor).** `tool_version_or_null "$GOVULNCHECK_BIN" -version` runs `govulncheck -version`, which prints `DB: https://vuln.go.dev` and a "DB updated" line — developer-verified to consult the network (cached under a dead proxy, but it does attempt egress). The stamp step is therefore NOT hermetic.
- **The inherited `SSL_CERT_FILE`/`SSL_CERT_DIR` point into a frozen daemon's PyInstaller temp dir** (module C). They exist today so TLS verified, but if macOS reaps that path the refresh fails as a MISLEADING "no egress" (`curl -f` collapses every HTTP error into that message). Operator note only.
- **The previous OSV snapshot is DISCARDED, not retained** — the script's `trap cleanup EXIT` removes the staging dir, so there is no rollback copy after a successful swap (module C).
- **`restart.sh` — 21 same-shape command-substitution sites, 3 UNGUARDED downstream (module D; full table in `restart-sh-sweep.md`).** These are **empty-value propagation, NOT a silent abort** (see *What changed*): `restart.sh` sets ONLY `set -u`; no `set -e`, no `pipefail`; `lib.sh` does not set them either. The three unguarded sites: **:65** `SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"` (empty → the `:88` `. "$SCRIPT_DIR/lib.sh"` source fails), **:322** `LZ_T0="$(_now_epoch)"` and **:332** `RZ_T0="$(_now_epoch)"` (empty → `_gate_latency` computes a bogus latency, because awk coerces `""` to 0 — its `|| printf 'n/a'` catches awk FAILURE, not empty input). The other 18 are guarded downstream (exit 78 / `[ -n ]` / `${VAR:-}` fallback / explicit empty→null). **If `set -e` is ever added to `restart.sh`, those 3 sites become abort hazards.** Swept separately, as instructed; NOT fixed in this lane.
- **A separate `set -u` failure mode exists in `restart.sh`** and is NOT empty-value propagation: an UNSET variable reference aborts immediately (e.g. `INSTALL_DIR`, `PORT`). Module D noted it per site where it applies.
- **Module F's default (empty `DOCKER_CONFIG`) assumes the PUBLIC trivy mirror.** An operator using a private, auth-requiring trivy mirror must set `SECURITY_AUDIT_DOCKER_CONFIG` or `DOCKER_CONFIG`; otherwise the download runs anonymously and fails. The `DOCKER_CONFIG` branch is honoured when set, so an existing working credential setup keeps working.
- **The deployed-PATH verification is EVIDENCE, not an automated gate.** Nothing in the repo asserts that the four scripts keep working under the deployed PATH; a future change to `tool_lookup`'s defaults or to the plist PATH would not be caught by the pack (which shims every scanner).
- **The pack is hermetic and shims every scanner** — the REAL govulncheck/gitleaks/trivy path is covered only by the out-of-pack evidence in `deployed-path-verification.md`.
- **The `DOCKER_CONFIG` scoping in module F assumes the trivy DB needs no credentials.** That holds for the public `mirror.gcr.io/aquasec/trivy-db:2` artifact this script uses; it is not a general fix for authenticated registries.

### Carried residuals — ACCEPTABLE per the reviewer's rulings (disclosed, NOT fixed here)

- **F1 — the trivy leg is a silent no-op (ACCEPTABLE carried residual).** While the cached DB is inside its `NextUpdate` window the leg exits 0, downloads nothing, prints nothing, leaves `metadata.json` byte-identical — yet the script prints "trivy DB updated:" and the stamp reuses the pre-existing trivy timestamps. Measured on this host: the live DB still carries `NextUpdate 2026-12-01T07:04:32.377827928Z`, with **18h 13m 01s of validity remaining at 12:51:30Z**; the live metadata mtime (`07:51:39Z`) PREDATES the stamp write (`12:11:35Z`), proving the leg did not rewrite the DB; and the stamp's `trivy_db_updated_at` is the artifact's BUILD time (`UpdatedAt 07:04:32Z`), never the download time (`DownloadedAt 07:47:44Z`). **Why it is acceptable:** the stamp's trivy facts are read from the REAL metadata (`mirror-refresh.sh:242-259`), and trivy freshness is gated INDEPENDENTLY of the stamp by `precondition.sh:248-263` (probe exit 1) and `scan-offline.sh:203-218` (scan `die 3`) — so there is **no silent-degradation path**. **Open contract question for the OWNING lane:** *what does "refreshed" mean for a skipped download?* The fix needs that call; it is not this lane's to make.
- **F2 — the stamp's `tool_versions` are wrong in all four entries (ACCEPTABLE carried residual).** Mechanism: `tool_version_or_null`'s greedy unanchored `sed -n 's/.*\([0-9][0-9][0-9.]*\).*/\1/p'` (`mirror-refresh.sh:92-99`) scrapes the LAST numeric run, so `go version go1.26.1 darwin/arm64` yields `"64"`. Correct values: **go 1.26.1 · govulncheck v1.10.0 · gitleaks 8.30.1 · trivy 0.76.2**; the stamp reads `"64" / "10.0" / "30.1" / "76.2"`. **Why it is acceptable:** `grep -rn tool_versions scripts/ daemon/ tests/ docs/` returns only TWO hits, both WRITES (`mirror-refresh.sh:270-274` and the test fixture) — **no reader anywhere**, so it is auditability-only; correct anchored parsers already exist at `precondition.sh:92-103`. The **live stamp on this host carries the wrong values** (and must not be "fixed" by re-running the refresh — that would write them again).
- **CARRIED, out of scope — the "unproven layout" marker is now FALSE in three files.** Module C's real run proved the default OSV bundle IS a flat `<ID>.json` layout (10,077 entries, nesting fallback NOT taken). These still say otherwise and must be retired by their OWNING lane: **`docs/guidelines/guideline-air-gapped-audit-lane.md:89`** ("the bundle's flat `<ID>.json` layout is unproven — the refresh never ran with egress in a lane"), plus its twins **`scripts/security-audit/README.md`** and **`docs/runbooks/air-gapped-security-audit.md`** (the "UNVERIFIED" marker). Named here so the owning lane can find them; NOT edited by this lane.
- **MEASUREMENT CAVEAT — login vs non-login shell (prevents a wrong re-derivation).** With a LOGIN shell (`bash -lc`) `go` and `govulncheck` DO resolve, because a login shell re-adds `~/go/bin` and `/usr/local/go/bin` from `/etc/profile` + `~/.profile`. The **non-login** probe is the correct one, because that is how the scripts actually run (the daemon's `spawn_env_policy.py` does not strip `PATH`, so a lane inherits the daemon's PATH verbatim). Anyone "disproving" the deployed-PATH finding with `bash -lc` is measuring the wrong thing.
- **CONTRACT NOTE — a real-module scan exits 1, and that is CORRECT.** `scan-offline.sh` on a module WITH findings exits **1** ("findings present"), not 0 — the frozen contract is `0 = clean, 1 = findings present, 3 = precondition unmet`. The tester measured rc 1 on a copy of `llm-supervisor-proxy` (govulncheck rc 3, gitleaks rc 1, trivy rc 0) and module E measured the same. An earlier dispatch expectation of "exit 0" was **mis-specified, not the product**. Do not expect rc 0 from a module that has findings.

## How to verify

On the MERGED tree (`feature/pok-frontdoor-audit-fix2`; resolve the tip with `git rev-parse feature/pok-frontdoor-audit-fix2` — the code surface is the six-modules-merged anchor `6be0c4a9c…`, every later commit being documentation-only), from the repo root:

```
bash test/packs/security_audit_scripts_test.sh     # rc 0 — RESULT: PASS (62 passed, 0 failed, 0 skipped)
bash test/packs/security_audit_docker_scope_test.sh # rc 0 — RESULT: PASS (5 passed, 0 failed, 0 skipped)
```

**Non-vacuity of T24j** (the leg must FAIL against the PRE-FIX scripts — scratch tree, no stash, nothing outside the temp dir):
```
S=$(mktemp -d /tmp/nv.XXXXXX); mkdir -p "$S/tests" "$S/scripts/security-audit"
cp tests/test_security_audit_scripts.sh "$S/tests/"
cp scripts/security-audit/provision.sh scripts/security-audit/mirror-refresh.sh "$S/scripts/security-audit/"
git show 025aca1f8:scripts/security-audit/precondition.sh > "$S/scripts/security-audit/precondition.sh"
git show 025aca1f8:scripts/security-audit/scan-offline.sh  > "$S/scripts/security-audit/scan-offline.sh"
(cd "$S" && bash tests/test_security_audit_scripts.sh)   # rc 1 — FAIL: T24j … ; RESULT: FAIL (61 passed, 1 failed, 0 skipped)
rm -rf "$S"
```

**The four scripts under the DEPLOYED PATH** (extract the PATH verbatim; never `env -i`; keep HOME):
```
DP="$(/usr/libexec/PlistBuddy -c 'Print :EnvironmentVariables:PATH' "$HOME/Library/LaunchAgents/com.ensemble.prod.plist")"
env PATH="$DP" HOME="$HOME" bash scripts/security-audit/provision.sh probe   ; echo "exit=$?"   # exit 0 — READY
env PATH="$DP" HOME="$HOME" bash scripts/security-audit/precondition.sh      ; echo "exit=$?"   # exit 0 — READY (7 checks)
env PATH="$DP" HOME="$HOME" bash scripts/security-audit/scan-offline.sh <copy-of-a-small-module> --out <tmp> ; echo "exit=$?"  # exit 1 = findings present (correct contract)
env PATH="$DP" HOME="$HOME" bash scripts/security-audit/mirror-refresh.sh    ; echo "exit=$?"   # exit 0 — refreshed + stamped
```

**The trivy credential-helper fix** (must now download with the host's broken `credsStore` intact; use a THROWAWAY cache dir — never the live `~/.cache/trivy-db`):
```
T=$(mktemp -d /tmp/fv.XXXXXX)
env PATH="$DP" HOME="$HOME" SECURITY_AUDIT_TRIVY_DB_DIR="$T/trivy" SECURITY_AUDIT_OSV_DIR="$T/osv" \
    SECURITY_AUDIT_STAMP="$T/stamp/freshness.json" SECURITY_AUDIT_STAGING_DIR="$T/staging" \
    bash scripts/security-audit/mirror-refresh.sh ; echo "exit=$?"   # exit 0 — "Artifact successfully downloaded"
shasum -a 256 ~/.docker/config.json      # host config UNCHANGED by the refresh
rm -rf "$T"
```

**The host-side happy path already run** (module C): the stamp is at `~/.cache/security-audit/freshness.json` (506 B, sha256 `9ecc780089c299e6feac1a37105932e8b58f1329b5d49fe23ac657491a7a1c56` — module C's run wrote `8790ee5d…` at 11:56:46Z; module E's deployed-PATH re-run re-stamped it at 12:11:35Z, so the CURRENT stamp is module E's); `~/.cache/osv-go-db` holds 10,077 entries; `~/.cache/trivy-db/db/metadata.json` sha256 `73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10`. Transcript: `mirror-refresh-happy-path.md`. Deployed-PATH table: `deployed-path-verification.md`. restart.sh sweep: `restart-sh-sweep.md`.

## Bash-raises used

**none** by the developer. Every developer bash call stayed within the default ≤ 600 s. The long legs ran as background `proc` jobs, never as blocking bash calls: the baseline pack run (`proc-914174cd`, 1509 s), the deployed-PATH scan probe, the trivy real-egress probes, and the throwaway-dir refresh verification. No `proc` job was force-killed; all exited on their own. The six module coders each reported `raises: none` — module C ran its refresh as a background `proc` job with **timeout 0 (no auto-kill)** precisely so a timeout could never abort it mid-download and leave the host caches half-refreshed; the real OSV bundle + trivy DB downloads took ~22 s and ~14 s respectively, well inside the default budget.

## Complexity self-assessment

**medium** — the verdict assessed by sonic-developer at plan-open and unchanged through integration. Drivers: module A is a 2-line guard change plus one pack leg on already-shipped scripts (no schema, no service, no boot path); module B is five wording/number corrections inside the lane's own diff; module C is an operational host-side act with real egress (no source change); module D is a read-only sweep that changed no tracked file; module E is a verification with no source change (no script failed, so no fix and no guard leg); module F is a one-call, host-scoped fix to the trivy leg of the host-side script. The MAJOR itself is 2 characters wide in each of two files. No migration, no daemon path, no egress policy change, no release cut, no promote, no daemon restart. The commission's routing note ("the CORE of it is a SMALL RUNTIME CHANGE") was honoured: the fix is the smallest change that makes the existing contract true, and the reviewer's MAJOR, the 5 doc residuals, the host-side happy path, the restart.sh sweep, and the deployed-PATH verification were all covered without widening the lane's blast radius. One MAJOR defect of the same class (the trivy credential-helper break) was found mid-flight and given its own module rather than being folded into an existing one.
