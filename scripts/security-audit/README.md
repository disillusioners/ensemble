# Air-Gapped Security-Audit Lane

Doctrine + tooling for running static security scans of Go modules.
The scanning lane is **HERMETIC BY THE RUNNER'S SETTINGS** — dead proxies
`HTTPS_PROXY/HTTP_PROXY/ALL_PROXY=http://127.0.0.1:9`, `GOPROXY=off`,
`GOFLAGS=-mod=readonly`, `GOTOOLCHAIN=local`, `GOWORK=off`, and govulncheck's
`-db file://…` — and **NO EGRESS IS GRANTED BY DESIGN**. It is **not
enforced by the environment**: the agent bash tool has no network isolation
(`daemon/tools/bash.py:1293`, `daemon/services/spawn_env_policy.py:52-69`), so
the air gap is a discipline the scripts enforce, not an isolation property.
The scanner toolchain and the advisory snapshot are provisioned **host-side**
(by the human, with egress); the audit lane reads only local caches.

Scripts (standalone, bash 3.2 compatible, `set -euo pipefail`):

| Script | Side | Purpose |
|---|---|---|
| `provision.sh` | HOST | probe / install / warm-cache the scanner toolchain |
| `mirror-refresh.sh` | HOST | refresh the OSV + trivy advisory snapshot, write the freshness stamp |
| `precondition.sh` | DISPATCHER | read-only probe run BEFORE dispatching an audit commission |
| `scan-offline.sh` | LANE | the hermetic scan runner (network hard-blocked) |

## The invariant everything rests on

> **The offline result is a SUPERSET of the online one.** The local OSV dump
> carries advisories (notably GHSAs) that the Go vulnerability DB index has
> not yet ingested; measured by the operator on this host on 2026-11-30
> (REPORTED — not reproduced in this lane): proxy-mode offline 65 vs online 41;
> layout-mode offline 61 vs online 38. **A higher offline count is NOT a broken mirror.**
> Consumers must never "re-verify" a higher offline count against the network.

Source-level mechanism (golang.org/x/vuln v1.10.0,
`internal/client/client.go`, `newLocalClient`): given a `file://` DB dir with
**no `index/modules.json`**, the client falls back to `newHybridSource` — "a
flat list of OSV files". The snapshot at `$HOME/.cache/osv-go-db` is exactly
that layout (10,077 `<ID>.json` entries at the 2026-11-30 provisioning).

Empirical proof on this host (dead proxy, no egress — quoted in the runbook):
`govulncheck -version -db file://$HOME/.cache/osv-go-db` prints
`DB: file:///Users/<you>/.cache/osv-go-db`, and a full source scan of a real
Go module with `GOPROXY=off` + all proxies pointed at `127.0.0.1:9` completed
with `rc=3` ("vulnerabilities found") — no network call attempted.

## The exact hermetic recipe (as implemented)

```bash
export HTTPS_PROXY=http://127.0.0.1:9
export HTTP_PROXY=http://127.0.0.1:9
export ALL_PROXY=http://127.0.0.1:9
export GOPROXY=off
export GOFLAGS=-mod=readonly
export GOTOOLCHAIN=local
export GOWORK=off
# govulncheck shells out to `go` via PATH — /usr/local/go/bin is NOT on PATH
export PATH="$(dirname "$SECURITY_AUDIT_GO_BIN"):$PATH"

~/go/bin/govulncheck -db "file://$HOME/.cache/osv-go-db" ./...
/opt/homebrew/bin/gitleaks detect --source <dir> --no-git --redact
/opt/homebrew/bin/trivy fs --cache-dir "$HOME/.cache/trivy-db" \
    --offline-scan --skip-db-update --skip-java-db-update <dir>
```

`scan-offline.sh` encodes this recipe; do not hand-run variants in the lane.

Artifacts written by `scan-offline.sh`: `govulncheck.txt`,
`gitleaks.txt` + `gitleaks.json` (the findings report — gitleaks 8.30 prints
only a "leaks found: N" summary to stdout, so the report file is what carries
the locations) + `gitleaks-summary.txt` (fingerprints), `trivy.json`
(redacted) + `trivy-summary.txt` (fingerprints).

## Corrections to earlier assumptions (verified, don't re-litigate)

1. **`GOVULNDB` env var does not exist in govulncheck v1.10.0.** Setting the
   env leaves the DB at `https://vuln.go.dev` (verified on this host; grep of
   the x/vuln v1.10.0 source finds no such env). The `-db` FLAG is the only
   selector: always pass `-db file://...`.
2. **`trivy --download-db-only` (bare global form) does not parse** in trivy
   0.76.2 (`Error: unknown flag`). It is a scan-subcommand flag:
   `trivy image --cache-dir <dir> --download-db-only`.
3. **trivy's default cache dir is NOT `~/.cache/trivy-db`** on this host
   (default is `~/Library/Caches/trivy`). The `~/.cache/trivy-db` snapshot
   exists because it was provisioned with an explicit `--cache-dir`. ALWAYS
   pass `--cache-dir "$SECURITY_AUDIT_TRIVY_DB_DIR"`.

## Pins (overridable via env, never silently floated)

| Tool | Pin | Evidence query |
|---|---|---|
| go | >= 1.26.1 | `go version` |
| govulncheck | v1.10.0 | `govulncheck -version` → `Scanner:` line |
| gitleaks | 8.30.1 | `gitleaks version` |
| trivy | 0.76.2 | `trivy --version` → `Version:` line |

The in-repo precedent `agents/sweeper/skills-template/sast-toolchain.lib.sh`
still carries **placeholder sha256 pins** — that weakness is deliberately NOT
copied: versions are pinned in the scripts and verified at probe time.

## Exit-code contract (frozen; quoted by docs + packs)

- `provision.sh`: probe → 0 READY / 1 NOT READY / 2 usage. install → 0 ok /
  1 not ready / 2 usage / 3 no egress / 4 repo go.mod+go.sum changed.
  warm-cache → 0 ok / 2 usage / 3 download failed / 4 repo changed.
- `precondition.sh`: 0 READY / 1 NOT READY (per-check reasons) / 2 usage.
- `scan-offline.sh <module-dir> [--out DIR]`: 0 completed (findings may exist
  in the artifacts — e.g. govulncheck *informational* entries do not change
  the exit) / 1 findings present / 2 usage or tool error / 3 precondition
  unmet / 4 target repo mutated.
- `mirror-refresh.sh`: 0 verified+stamped (a no-op refresh — trivy skips the download when the DB is fresh — still exits 0) / 2 usage-env / 3 refused (no
  egress, implausible snapshot, or trivy refresh failed — nothing swapped,
  no stamp written).

## Environment overrides (no host path is baked in)

```
SECURITY_AUDIT_GO_BIN           default /usr/local/go/bin/go, then PATH
SECURITY_AUDIT_GOVULNCHECK_BIN  default $HOME/go/bin/govulncheck, then PATH
SECURITY_AUDIT_GITLEAKS_BIN     default /opt/homebrew/bin/gitleaks, then PATH
SECURITY_AUDIT_TRIVY_BIN        default /opt/homebrew/bin/trivy, then PATH
SECURITY_AUDIT_OSV_DIR          default $HOME/.cache/osv-go-db
SECURITY_AUDIT_TRIVY_DB_DIR     default $HOME/.cache/trivy-db
SECURITY_AUDIT_STAMP            default $HOME/.cache/security-audit/freshness.json
SECURITY_AUDIT_OSV_URL          default https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip (proven 2026-11-30; flat <ID>.json, 10,077 entries)
SECURITY_AUDIT_STAGING_DIR      default $HOME/.cache/security-audit (refresh staging)
SECURITY_AUDIT_MIN_OSV_ENTRIES  default 1000
SECURITY_AUDIT_MAX_AGE_HOURS    default 168
SECURITY_AUDIT_PIN_{GITLEAKS,TRIVY,GOVULNCHECK,GO_MIN}
```

## Verified on this host (2026-11-30) — formerly UNVERIFIED

- **The default OSV URL
  `https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip` is VERIFIED
  for content as well as reachability.** Measured 2026-11-30 on the host: the
  URL is REACHABLE (`curl` → HTTP 200, 13,110,345 B) AND the bundle was
  downloaded under the deployed prod plist PATH: it unpacks to a FLAT
  `<ID>.json` layout, 10,077 entries, every entry parsed as JSON, atomic swap
  completed. Evidence: `.agents/tester/RESULTS/sonic-pok-frontdoor-audit-lane-results.md:88`
  and `:119`; `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/mirror-refresh-happy-path.md` §5.
  The runtime validation + exit-3 refusal on mismatch STAYS as the safety net
  for a future URL change (override `SECURITY_AUDIT_OSV_URL` if the bundle
  location differs).
- **The mirror download path and the trivy DB refresh WERE executed on the host
  2026-11-30** and are covered hermetically by the pack's new legs (successful
  refresh T25, no-op refresh T26). What the pack still cannot exercise: real
  egress and the real trivy binary (both shimmed).

## Freshness stamp (schema v2)

```json
{ "schema_version": 2, "verified_at": "<ISO Z>", "verified_at_epoch": <int>, "osv_source": "<url>", "osv_sha256": "<zip sha256>", "osv_entry_count": <int>, "osv_downloaded": true|false, "trivy_db_updated_at": "<ISO>|null", "trivy_db_downloaded_at": "<ISO>|null", "trivy_db_next_update": "<ISO>|null", "trivy_db_downloaded": true|false, "tool_versions": {"go":"1.26.1","govulncheck":"v1.10.0","gitleaks":"8.30.1","trivy":"0.76.2"} }
```

Three distinct times: (1) `trivy_db_updated_at` = artifact BUILD time (trivy metadata.json UpdatedAt); (2) `trivy_db_downloaded_at` = last successful DOWNLOAD (metadata.json DownloadedAt, trivy-written, null if absent); (3) `verified_at`/`verified_at_epoch` = last VERIFIED-FRESH — the only field the stamp-age gate reads (no mtime fallback). `trivy_db_next_update` = live expiry (metadata.json NextUpdate); the artifact expiry gate decides on the ARTIFACT's NextUpdate, never the stamp; the stamp gate additionally refuses a stamp whose recorded expiry is past, and a stamp whose `tool_versions` differ from the live tools (`freshness-stamp-tools`, `freshness-stamp-expiry` — precondition exit 1, scan-offline exit 3). A no-op refresh (trivy skips the download when the DB is fresh — metadata.json byte-identical) prints `trivy DB: verified, not downloaded` and moves only `verified_at`; `trivy_db_downloaded:false`. OSV half: the zip is always fetched (the egress probe); sha identical to the previous stamp -> `OSV: verified, unchanged` (no swap); sha differs -> `OSV: downloaded, swapped`. `refreshed_at`/`refreshed_at_epoch` are REMOVED (renamed). Exit contract of mirror-refresh.sh is unchanged: 0 verified+stamped (a no-op still exits 0) / 2 usage-env / 3 refused, nothing stamped.

Message phrases: `trivy DB: verified, not downloaded`; `OSV: verified, unchanged`; `OSV: downloaded, swapped`.

## Known module-load failures (documented, NOT tool bugs)

1. **`acl` module**: pins `gopsutil v2.20.1+incompatible` →
   `undefined: KinfoProc` on darwin/Go 1.26 → unscannable until the dep is
   bumped. Expect govulncheck to fail on it; do not "fix" the scanner.
2. **`common` module**: `common/go.mod` does not declare
   `github.com/aws/aws-sdk-go` → does not build as committed → unscannable.
3. **gitleaks' DEFAULT ruleset misses password/secret fields in JSON/YAML**
   (it missed `.vscode/launch.json` credentials on this repo). A project
   `.gitleaks.toml` is REQUIRED for JSON/YAML coverage; `scan-offline.sh`
   does not force one — gitleaks auto-loads the target's own `.gitleaks.toml`
   when present (`-c/--config` overrides). Never claim "no secrets" from a
   default-ruleset gitleaks run alone.

## What runs where

```
 HOST (human, egress allowed)          DISPATCHER                LANE (hermetic BY THE RUNNER's settings — no egress granted BY DESIGN)
 provision.sh install                  precondition.sh           scan-offline.sh <dir>
 provision.sh warm-cache <dir>         (read-only; run BEFORE    artifacts -> --out
 mirror-refresh.sh                      dispatch; exit 1 = do
 (freshness stamp)                      not dispatch)
```

Recurring nightly refresh is a **HUMAN GATE**: nothing in this lane creates a
cron entry, launchd plist, or daemon timer. See
`docs/runbooks/air-gapped-security-audit.md` for how the existing daemon
scheduling pattern would carry the recurring *probe* (documentation only).
