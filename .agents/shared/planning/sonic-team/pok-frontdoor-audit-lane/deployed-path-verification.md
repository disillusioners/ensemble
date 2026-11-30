# Deployed-PATH verification — air-gapped security-audit lane

Module: deployed-path-verification (slot 5). Base ddf17db23. Worktree
`agents-ensemble-wt-pok-audit-fix2-e`, branch `feature/pok-audit-fix2-e`.

## Method

Deployed daemon PATH extracted VERBATIM from the prod plist (never hand-typed):

```
DEPLOYED_PATH="$(/usr/libexec/PlistBuddy -c 'Print :EnvironmentVariables:PATH' \
    "$HOME/Library/LaunchAgents/com.ensemble.prod.plist")"
```

Value:

```
/opt/homebrew/share/google-cloud-sdk/bin:/opt/homebrew/opt/postgresql@14/bin:/Users/nguyenminhkha/.bun/bin:/Users/nguyenminhkha/.nvm/versions/node/v22.21.1/bin:/Users/nguyenminhkha/.antigravity/antigravity/bin:/Users/nguyenminhkha/bin:/Users/nguyenminhkha/.local/bin:/Users/nguyenminhkha/.cargo/bin:/Users/nguyenminhkha/.yarn/bin:/Users/nguyenminhkha/.config/yarn/global/node_modules/.bin:/Users/nguyenminhkha/All/env/sonar-scanner-4.7.0.2747-macosx/bin:/usr/local/opt/libpq/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:/Users/nguyenminhkha/Library/Android/sdk/platform-tools
```

Every run used `env PATH="$DEPLOYED_PATH" HOME="$HOME"` (HOME kept; never `env -i`,
which would drop HOME and break the `$HOME/go/bin/govulncheck` default and cache
paths). Run from the worktree root. No script failed, so no guard leg was added and
the pack count stays at 62 (T24j).

## Resolution evidence (deployed PATH)

Under the deployed PATH, `go` and `govulncheck` are NOT on PATH, while the
scripts' documented explicit defaults DO resolve:

```
$ env PATH="$DEPLOYED_PATH" HOME="$HOME" bash -c 'command -v go || echo NONE'
NONE
$ env PATH="$DEPLOYED_PATH" HOME="$HOME" bash -c 'command -v govulncheck || echo NONE'
NONE
$ env PATH="$DEPLOYED_PATH" HOME="$HOME" bash -c 'command -v gitleaks; command -v trivy'
/opt/homebrew/bin/gitleaks
/opt/homebrew/bin/trivy
$ env PATH="$DEPLOYED_PATH" HOME="$HOME" bash -c 'ls -l /usr/local/go/bin/go $HOME/go/bin/govulncheck /opt/homebrew/bin/gitleaks /opt/homebrew/bin/trivy'
-rwxr-xr-x ... /usr/local/go/bin/go
-rwxr-xr-x ... /Users/nguyenminhkha/go/bin/govulncheck
lrwxr-xr-x ... /opt/homebrew/bin/gitleaks -> ../Cellar/gitleaks/8.30.1/bin/gitleaks
-rwxr-xr-x ... /opt/homebrew/bin/trivy
```

Mechanism: `tool_lookup` (provision.sh/precondition.sh/scan-offline.sh) resolves
`env override > documented default path > PATH`. With no env override, the
defaults win: go -> `/usr/local/go/bin/go`, govulncheck -> `$HOME/go/bin/govulncheck`,
gitleaks -> `/opt/homebrew/bin/gitleaks`, trivy -> `/opt/homebrew/bin/trivy`. All four
scripts report the tool by its explicit path (e.g. `go: /usr/local/go/bin/go`,
`govulncheck: /Users/.../go/bin/govulncheck`), never a bare PATH name.

`scan-offline.sh:270` exports `PATH="$(dirname "$GO_BIN"):$PATH"` so govulncheck's
internal `go` shell-out resolves. Verified:

```
$ env PATH="$DEPLOYED_PATH" HOME="$HOME" bash -c 'command -v go'   # before export
NONE
$ env PATH="$DEPLOYED_PATH" HOME="$HOME" bash -c 'export PATH="$(dirname /usr/local/go/bin/go):$PATH"; command -v go'
/usr/local/go/bin/go
```

The real scan (run 3 below) completed govulncheck with rc=3 (vulns found), which
proves govulncheck successfully invoked `go` via that exported PATH; an unresolved
`go` would have surfaced as a tool error (exit 2) instead.

## Four-script table

### 1. provision.sh probe — rc 0 (READY)

Command:

```
env PATH="$DEPLOYED_PATH" HOME="$HOME" bash scripts/security-audit/provision.sh probe
```

Output (excerpt):

```
[OK]   go: /usr/local/go/bin/go (go1.26.1 >= 1.26.1)
[OK]   govulncheck: /Users/nguyenminhkha/go/bin/govulncheck (v1.10.0)
[OK]   gitleaks: /opt/homebrew/bin/gitleaks (8.30.1)
[OK]   trivy: /opt/homebrew/bin/trivy (0.76.2)
READY (4 checks passed)
```

Resolution: all four by EXPLICIT PATH (defaults), none by PATH name.

### 2. precondition.sh — rc 0 (READY, 7 checks)

Command:

```
env PATH="$DEPLOYED_PATH" HOME="$HOME" bash scripts/security-audit/precondition.sh
```

Output (excerpt):

```
[OK]   go: /usr/local/go/bin/go (go1.26.1 >= 1.26.1)
[OK]   govulncheck: /Users/nguyenminhkha/go/bin/govulncheck (v1.10.0)
[OK]   gitleaks: /opt/homebrew/bin/gitleaks (8.30.1)
[OK]   trivy: /opt/homebrew/bin/trivy (0.76.2)
[OK]   osv-snapshot: /Users/nguyenminhkha/.cache/osv-go-db (10077 entries >= 1000)
[OK]   freshness-stamp: /Users/nguyenminhkha/.cache/security-audit/freshness.json fresh (age 0h <= 168h)
[OK]   trivy-db: /Users/nguyenminhkha/.cache/trivy-db/db present (NextUpdate=2026-12-01T07:04:32.377827928Z)
READY (7 checks passed) — safe to dispatch an offline audit commission
```

Resolution: all four scanners by EXPLICIT PATH; OSV/trivy DB checks read the
cache dirs (HOME-dependent, hence HOME kept).

### 3. scan-offline.sh — rc 1 (findings present, correct contract)

Target: copy of `/Users/nguyenminhkha/All/Code/opensource-projects/llm-supervisor-proxy`
(a small real Go module whose deps resolve offline from the local module cache),
copied to `/tmp/scan-copy` (never scanned/mutated in place). Out dir `/tmp/scan-out`.

Command:

```
env PATH="$DEPLOYED_PATH" HOME="$HOME" bash scripts/security-audit/scan-offline.sh \
    /tmp/scan-copy --out /tmp/scan-out
```

Output (excerpt):

```
air-gapped scan of /private/tmp/scan-copy
  recipes: GOPROXY=off GOFLAGS=-mod=readonly GOTOOLCHAIN=local proxies=127.0.0.1:9
  govulncheck DB: file:///Users/nguyenminhkha/.cache/osv-go-db (10077 OSV entries)
  govulncheck ./...            -> rc=3 (0=clean, 3=vulns found)
  gitleaks detect --no-git     -> rc=1 (0=clean, 1=secrets found)
  trivy fs --offline-scan      -> rc=0
  trivy findings: secrets=0 vulns=27 (summary: /tmp/scan-out/trivy-summary.txt)
  gitleaks findings: 29 (summary: /tmp/scan-out/gitleaks-summary.txt)
VERDICT: findings present — artifacts in /tmp/scan-out (...)
```

Final rc = 1 (findings present) — the CORRECT contract outcome for a module
with findings, not a failure. Findings: govulncheck rc=3 (vulns), gitleaks 29
leaks, trivy 27 vulns (0 secrets). Resolution: GO_BIN/govulncheck resolved by
explicit defaults; gitleaks/trivy by explicit defaults; `go` made visible to
govulncheck via the scan-offline.sh:270 PATH export.

### 4. mirror-refresh.sh — rc 0 (happy path)

Command:

```
env PATH="$DEPLOYED_PATH" HOME="$HOME" bash scripts/security-audit/mirror-refresh.sh
```

Output (excerpt):

```
trivy DB refresh: /opt/homebrew/bin/trivy image --download-db-only (cache-dir /Users/.../.cache/trivy-db)
OSV bundle download: https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip
  validated 10077 OSV JSON entries
snapshot refreshed: 10077 OSV entries -> /Users/.../.cache/osv-go-db
trivy DB updated: /Users/.../.cache/trivy-db     # <-- the SCRIPT'S OWN SUCCESS MESSAGE.
#     NOT evidence the DB was rewritten — see "The trivy leg was a NO-OP" below.
#     (trivy prints "Artifact successfully downloaded" on every real pull; this
#     excerpt has no such line.)
freshness stamp: /Users/.../.cache/security-audit/freshness.json (osv_sha256 af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7)
```

Resolution: trivy by explicit default `/opt/homebrew/bin/trivy`; go/govulncheck/
gitleaks looked up (defaults) for the stamp's tool_versions. Per leg:
trivy leg — **NO-OP** (the cached DB was still inside its `NextUpdate` window;
nothing was downloaded, nothing was rewritten); OSV bundle — re-downloaded,
unpacked flat and validated (10077 entries); atomic swap into the OSV cache dir;
freshness stamp re-written. **Idempotent: same OSV bundle, same trivy DB
WINDOW** — not "same trivy DB": the DB itself is untouched while it is still
fresh, and the stamp reuses the pre-existing trivy timestamps.

**The trivy leg was a NO-OP** (see `mirror-refresh-happy-path.md` §6, finding F1).
Three independent measurements prove the DB was NOT rewritten by any of the
11:56Z / 12:11Z / 12:16Z runs:

1. **The excerpt above has no `Artifact successfully downloaded` line.** trivy
   prints that line on every REAL pull (verified on this host during module F's
   fix verification, where the same leg DID download 138.76 MiB and printed it).
   Its absence here means no download happened.
2. **The live `~/.cache/trivy-db/db/metadata.json` mtime (`2026-11-30T07:51:39Z`)
   PREDATES the stamp write (`2026-11-30T12:11:35Z`).** A leg that rewrote the DB
   would have moved that mtime forward; it did not.
3. **A repeat run against an already-fresh throwaway dir printed NO download and
   left `metadata.json` BYTE-IDENTICAL (`9c57b162…` on both runs) while still
   stamping** — reproduced host-safe by the sonic-tester during the integration
   gate.

The live DB still carries `UpdatedAt 2026-11-30T07:04:32.377828278Z` /
`NextUpdate 2026-12-01T07:04:32.377827928Z`, sha256
`73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10` — untouched.

**Why this matters for the stamp.** The stamp's `trivy_db_updated_at` is the
artifact's **BUILD time** (`UpdatedAt`, 07:04:32Z) — **NEVER the download time**
(`DownloadedAt`, `2026-11-30T07:47:44.37207Z` in the LIVE host cache — measured on this
host, not inferred). So the field cannot be used to infer when the DB was last
fetched, and in a no-op run it carries a value that is older than `refreshed_at`
by hours. A consumer reading `refreshed_at`
alone over-estimates the trivy half's freshness by up to a full trivy validity
window (~24 h). This is finding **F1**, an ACCEPTABLE carried residual: trivy
freshness is gated INDEPENDENTLY of the stamp by `precondition.sh:248-263`
(probe exit 1) and `scan-offline.sh:203-218` (scan `die 3`), so there is no
silent-degradation path — but the open contract question for the OWNING lane is
**"what does 'refreshed' mean for a skipped download?"**

## Fixes applied

None. No script failed under the deployed PATH, so no edit to
`scripts/security-audit/*.sh` was required and no guard leg was added to the
pack. The deployed-PATH verification is recorded here as evidence, not as a new
pack leg (pack count stays 62 / T24j).

## Pack count

`bash test/packs/security_audit_scripts_test.sh` → `RESULT: PASS (62 passed,
0 failed, 0 skipped)` (rc 0). Unchanged from module A's 61->62.

## Operator notes (not acted on)

- Host symlinks (e.g. `~/bin/go`, `~/bin/govulncheck`) are NOT created by this
  lane; the scripts resolve via explicit defaults, which is the sanctioned
  mechanism. If an operator prefers PATH resolution, the exact commands would be
  `ln -s /usr/local/go/bin/go ~/bin/go` and
  `ln -s $HOME/go/bin/govulncheck ~/bin/govulncheck` (HOME already on the
  deployed PATH via `/Users/.../bin`), but this is unnecessary and was not done.
- No daemon restart, no `make install/uninstall/deploy-*`, no changes to
  `~/agents-ensemble`, no symlinks created anywhere.
