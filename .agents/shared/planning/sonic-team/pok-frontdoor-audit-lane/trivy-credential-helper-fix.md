# Trivy credential-helper fix — host-side mirror refresh (pok-frontdoor-audit-lane)

**Module:** `trivy-db-refresh-credential-helper-break` (lane: `pok-frontdoor-audit-lane`, merge slot 6)
**Worktree:** `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-pok-audit-fix2-f`
**Branch:** `feature/pok-audit-fix2-f` @ base `ddf17db23`
**Run at (UTC):** 2026-11-30 (real-host verification)
**Host:** Darwin 23.4.0 arm64 · user `nguyenminhkha` (uid 501) · trivy 0.76.2
**Script under test:** `scripts/security-audit/mirror-refresh.sh` (modified: trivy leg only)

---

## 0. Verdict

The defect is fixed. With the host's `~/.docker/config.json` still carrying
`"credsStore": "desktop"` (helper `docker-credential-desktop` NOT installed),
the trivy leg now **succeeds (exit 0, metadata.json written)** by scoping an
empty `DOCKER_CONFIG` to that single trivy process. The host config file is
untouched. The failure path still fails loudly (exit 3, nothing stamped).

---

## 1. Defect

`trivy image --cache-dir <dir> --download-db-only` (the leg at
`scripts/security-audit/mirror-refresh.sh`) fails on this host with:

```
FATAL Fatal error run error: init error: DB error: failed to download vulnerability DB:
... error getting credentials - err: exec: "docker-credential-desktop": executable file not found in $PATH
```

## 2. Root cause

The trivy OCI pull consults the docker credential store. `~/.docker/config.json`
has `"credsStore": "desktop"`, but Docker.app is NOT installed on this host, so
the `docker-credential-desktop` helper binary does not exist. This is NOT a
network failure and NOT lane code — it is the host's docker config pointing at
a credential helper that is gone. The trivy DB (`mirror.gcr.io/aquasec/trivy-db:2`)
is a PUBLIC artifact and needs NO credentials; the credential lookup is incidental
to the OCI client.

Proof (developer-verified, reproduced here in a THROWAWAY cache dir; host caches
untouched):

- default env (inherits `~/.docker/config.json`) → FAILS with the
  credential-helper error above (rc 1).
- `DOCKER_CONFIG` pointed at an EMPTY throwaway dir → SUCCEEDS:
  "Artifact successfully downloaded repo=mirror.gcr.io/aquasec/trivy-db:2",
  rc 0, `metadata.json` written with
  `NextUpdate=2026-12-01T07:04:32.377827928Z`.

## 3. Fix (minimal, trivy leg only)

In `scripts/security-audit/mirror-refresh.sh`, resolve a `TRIVY_DOCKER_CONFIG`
value:

- `SECURITY_AUDIT_DOCKER_CONFIG` if set (operator override),
- else ambient `DOCKER_CONFIG` if set,
- else a fresh empty scratch dir under the script's staging `WORK`
  (`$WORK/trivy-docker-config`, created empty).

Then invoke trivy as `DOCKER_CONFIG="$TRIVY_DOCKER_CONFIG" "$TRIVY_BIN" image
--cache-dir "$TRIVY_DB_DIR" --download-db-only`, keeping the existing
`if ! ...; then fail3 ...` guard. No change to the atomic swap or stamp
semantics; no change to `~/.docker/config.json`; no Docker install.

## 4. Evidence — BEFORE (default env, broken credsStore)

Command:

```
/opt/homebrew/bin/trivy image --cache-dir /tmp/scratchpad/trivy-test/cache --download-db-only
```

Result: rc=1

```
FATAL Fatal error run error: init error: DB error: failed to download vulnerability DB:
OCI artifact error: ... error getting credentials - err: exec: "docker-credential-desktop":
executable file not found in $PATH
```

## 5. Evidence — AFTER (script run, throwaway cache, host caches untouched)

Command (run from the worktree, default paths redirected into a throwaway dir):

```
SECURITY_AUDIT_TRIVY_DB_DIR=/tmp/scratchpad/verify/trivy-db \
SECURITY_AUDIT_OSV_DIR=/tmp/scratchpad/verify/osv \
SECURITY_AUDIT_STAMP=/tmp/scratchpad/verify/stamp/freshness.json \
SECURITY_AUDIT_STAGING_DIR=/tmp/scratchpad/verify/staging \
  bash scripts/security-audit/mirror-refresh.sh
```

Result: exit code 0 (38.2s). Trivy output:

```
trivy DB refresh: /opt/homebrew/bin/trivy image --download-db-only (cache-dir /tmp/scratchpad/verify/trivy-db)
...
Artifact successfully downloaded  repo="mirror.gcr.io/aquasec/trivy-db:2"
```

`metadata.json` written:

```
{"Version":2,"NextUpdate":"2026-12-01T07:04:32.377827928Z",
 "UpdatedAt":"2026-11-30T07:04:32.377828278Z","DownloadedAt":"2026-11-30T12:16:27.01288Z"}
```

Host `~/.docker/config.json` unchanged (`"credsStore": "desktop"` still present).

## 6. Failure path (loud, nothing stamped)

Forced unreachable download (proxies pointed at 127.0.0.1:9) → script exits 3
with the existing message and writes no stamp:

```
REFUSAL (exit 3): trivy DB refresh failed — no network, or the registry is
unreachable. State unchanged; nothing stamped.
```

(no `freshness.json` created; trivy cache left as a partial/empty dir that the
next run overwrites).

## 7. Pack

`bash test/packs/security_audit_scripts_test.sh` →
`RESULT: PASS (62 passed, 0 failed, 0 skipped)` (bar 61→62 for T24j met; no
new pack leg added, per brief).
