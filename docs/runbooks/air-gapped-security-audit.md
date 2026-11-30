# Runbook: Air-Gapped Security-Audit Lane

Operational runbook for the human operator and the dispatching agent.
Doctrine, script contracts, and the UNVERIFIED markers live in
`scripts/security-audit/README.md`; this document is the step-by-step
operation. Everything here is scripts + documentation only — no daemon
change, no sandbox/allowlist change, no scheduler registration, no new tool.

## Roles

- **HOST** = you, the human operator, at a terminal WITH network egress.
  Only HOST runs `provision.sh install`, `provision.sh warm-cache`, and
  `mirror-refresh.sh`.
- **DISPATCHER** = the agent composing a security-audit commission. Runs
  `precondition.sh` (strictly read-only) BEFORE dispatching.
- **LANE** = the auditing agent's execution context. Runs `scan-offline.sh`
  only. The lane NEVER gains egress — the scripts hard-block it, and nothing
  in this lane may open it.

## First-time provisioning (HOST, egress required)

```bash
cd <repo-worktree>
bash scripts/security-audit/provision.sh probe      # verify-only, offline-safe
bash scripts/security-audit/provision.sh install    # needs egress; exit 3 offline
bash scripts/security-audit/provision.sh warm-cache /path/to/go-module
bash scripts/security-audit/mirror-refresh.sh       # needs egress; UNVERIFIED URL, see below
```

- `install` uses Homebrew for gitleaks + trivy and
  `go install golang.org/x/vuln/cmd/govulncheck@v1.10.0` via
  `/usr/local/go/bin/go` with `GOFLAGS=-mod=readonly GOTOOLCHAIN=local`.
  It never writes inside a git repo and asserts your `./go.mod`/`./go.sum`
  digests are unchanged (exit 4 otherwise). A warm host takes the
  verify-only fast path (idempotent).
- `warm-cache <module-dir>` copies go.mod+go.sum to a temp dir and runs
  `go mod download` THERE — the module itself is never a write target.
- `mirror-refresh.sh` downloads the OSV bundle to a staging dir, validates
  EVERY entry is an `<ID>.json` OSV JSON file, atomically swaps it into
  `~/.cache/osv-go-db`, refreshes the trivy DB, and writes the freshness
  stamp `~/.cache/security-audit/freshness.json`. On ANY failure (no
  egress, implausible bundle, trivy refresh failure) it exits 3 having
  changed nothing — there is never a half-written snapshot.

**UNVERIFIED (read before first refresh):** the default OSV URL
`https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip` was
**measured reachable** on the authoring host (HTTP 200, 2026-11-30) but
**never downloaded** — the authoring lane ran no network command, so the
bundle's flat `<ID>.json` CONTENT layout is unconfirmed against the real
artifact. The refresh validates every entry at runtime and refuses the swap
(exit 3) on mismatch, so a wrong URL cannot silently poison the mirror.
Confirm the bundle location, and override if it differs:

```bash
SECURITY_AUDIT_OSV_URL=<verified-url> bash scripts/security-audit/mirror-refresh.sh
```

**UNTESTED by design:** the mirror download path and the trivy DB refresh
run only on the HOST with egress and were therefore never executed while
authoring this lane (the authoring lane ran no network command — and the
host turned out to HAVE egress, so this was a discipline choice, not an
environmental limit; see the report). The refusal path, validation, swap,
and stamp writing ARE covered by the hermetic pack
(`tests/test_security_audit_scripts.sh`).

## Refresh cadence — a HUMAN GATE

Nothing in this lane registers a recurring schedule: no cron entry, no
launchd plist, no daemon timer. The nightly refresh is a human decision.

For the recurring **precondition probe** (read-only, offline-safe), the
existing daemon scheduling pattern COULD carry it: agent-created schedules
fire a prompt at intervals — the pattern lives in
`daemon/services/scheduling_service.py` with the agent-facing tool in
`daemon/tools/scheduling.py` (an agent would schedule a prompt whose body
runs `bash scripts/security-audit/precondition.sh` and reports the verdict).
This paragraph is DOCUMENTATION ONLY — implementing or registering such a
schedule was explicitly out of scope for this lane.

Re-run `mirror-refresh.sh` when the precondition reports the stamp STALE
(default max age: 168 h, `SECURITY_AUDIT_MAX_AGE_HOURS`).

## Dispatching an audit commission (DISPATCHER)

```bash
bash scripts/security-audit/precondition.sh         # human report
bash scripts/security-audit/precondition.sh --json  # machine-readable
```

**The anti-silent-degradation rule:** run the probe BEFORE dispatch. Exit
0 → dispatch the lane. Exit 1 → do NOT dispatch; the `[FAIL]` lines name
the gap (missing tool, stale stamp, cold trivy DB). Never dispatch an audit
commission onto a degraded toolchain "and see what it finds" — a scan
against a stale mirror produces confidently wrong verdicts.

The probe is strictly read-only: it installs nothing, downloads nothing,
writes nothing.

## Running the scan (LANE)

```bash
bash scripts/security-audit/scan-offline.sh <module-dir> [--out DIR]
```

Exit codes: `0` completed (findings may still exist in artifacts —
govulncheck *informational* entries do not move the exit code), `1`
findings present, `2` usage/tool error, `3` precondition unmet, `4` the
target repo was mutated (never expected — investigate immediately).

Artifacts (default: a fresh temp dir OUTSIDE the scanned module):
`govulncheck.txt`, `gitleaks.txt` (gitleaks' own console output),
`gitleaks.json` (the FINDINGS report — gitleaks 8.30 prints only a
"leaks found: N" summary to stdout, so the report file is what carries the
locations), `gitleaks-summary.txt` (rule id + file:line fingerprints),
`trivy.json` (REDACTED), `trivy-summary.txt` (rule id + file:line only — no
secret values are kept or printed).

Secret-reading discipline: `gitleaks` runs with `--redact`; `trivy` runs
`--format json` and its secret match lines are redacted out of every
artifact before the script returns. Findings are reported by fingerprint
(rule id + location), never by value.

The runner hard-blocks the network itself: proxies → `127.0.0.1:9`,
`GOPROXY=off`, `GOFLAGS=-mod=readonly`, `GOTOOLCHAIN=local`, `GOWORK=off`,
and the advisory DB is `file://$HOME/.cache/osv-go-db` passed via the
`-db` FLAG. It asserts `go.mod`/`go.sum` digests unchanged across the run.

## Known module-load failures (pre-existing, not lane defects)

| Module | Symptom | Cause |
|---|---|---|
| `acl` | govulncheck cannot load it (build error) | pins `gopsutil v2.20.1+incompatible` → `undefined: KinfoProc` on darwin/Go 1.26; unscannable until the dep is bumped |
| `common` | does not build as committed | `common/go.mod` does not declare `github.com/aws/aws-sdk-go` |
| any (JSON/YAML secrets) | gitleaks default ruleset misses password/secret fields in JSON/YAML | needs a project `.gitleaks.toml`; gitleaks auto-loads the target's own config when present |

Do not file these against the lane; do not "fix" the scanners.

## Interpreting offline counts

The offline result is a **superset** of the online one (the OSV dump carries
GHSAs the Go vuln DB index has not ingested; measured proxy-mode offline 65 vs online 41,
layout-mode offline 61 vs online 38). A higher offline count is NOT a broken mirror — never
re-verify it against the network.

## Verification transcript (2026-11-30, this host, offline)

- `provision.sh probe` → exit 0, READY (go1.26.1, govulncheck v1.10.0,
  gitleaks 8.30.1, trivy 0.76.2).
- `precondition.sh` → exit 1, NOT READY only on the missing freshness stamp
  (the refresh needs HOST egress) — the expected pre-refresh host state.
- `mirror-refresh.sh` → exit 3, loud "no egress" refusal, nothing swapped.
  NOTE: this host turned out to HAVE egress (measured), so the refusal was
  demonstrated with the download target pointed at an unreachable host
  (`SECURITY_AUDIT_OSV_URL=http://127.0.0.1:9/...`), the trivy leg
  shimmed, and every cache dir redirected to a temp dir — the real
  `~/.cache/osv-go-db` and `~/.cache/trivy-db` were never touched and the
  download path was never executed (lane fence: no network command).
- `scan-offline.sh .../mcps_client` → completed offline against the file://
  mirror; govulncheck rc=3 (26 vulnerabilities), go.mod/go.sum unchanged.
- `govulncheck -version -db file://$HOME/.cache/osv-go-db` (dead proxy) →
  `DB: file:///Users/<you>/.cache/osv-go-db` — the flat OSV dir IS the DB.
- Hermetic pack: `timeout 600 bash test/packs/security_audit_scripts_test.sh`.

## Fences this runbook restates (do not negotiate)

- NEVER open network egress for an agent lane. The mirror refresh is
  HOST-side and refuses without egress rather than acquiring it.
- Never run `provision.sh install` / `warm-cache` / `mirror-refresh.sh`
  from inside a lane.
- The nightly schedule is a human gate; no timer is registered by this lane.
