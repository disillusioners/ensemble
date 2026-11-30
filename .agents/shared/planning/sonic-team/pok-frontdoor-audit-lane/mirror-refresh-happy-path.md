# Host-side mirror refresh — HAPPY PATH (first real run on this host)

**Module:** `host-mirror-refresh-happy-path` (lane: `pok-frontdoor-audit-lane`, merge slot 3)
**Worktree:** `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-pok-audit-fix2-c`
**Branch:** `feature/pok-audit-fix2-c` @ base `025aca1f8`
**Run at (UTC):** 2026-11-30T11:56:26Z → 2026-11-30T11:56:48Z
**Host:** Darwin 23.4.0 arm64 · user `nguyenminhkha` (uid 501)
**Script under test:** `scripts/security-audit/mirror-refresh.sh` (UNMODIFIED — this module changed no script)

---

## 0. Verdict

**The refresh SUCCEEDED: exit code `0` in 21.975 s.** The default OSV URL is
reachable from this host, the bundle unpacks to the **flat `<ID>.json` layout the
script expects**, every entry validated as JSON, the atomic swap completed and
the freshness stamp was written. The "UNVERIFIED" marker on the default OSV URL
in `scripts/security-audit/README.md`, `docs/runbooks/air-gapped-security-audit.md`
and `docs/guidelines/guideline-air-gapped-audit-lane.md` is now **VERIFIED** for
content layout as well as reachability.

**Two defects surfaced in the run and are REPORTED, NOT FIXED** (see §6):

| # | Finding | Severity |
|---|---|---|
| F1 | The **trivy leg was a silent no-op** — the on-disk DB was still inside its `NextUpdate` window, so nothing was downloaded; the script nevertheless prints `trivy DB updated: <dir>` unconditionally, and the stamp records the *pre-existing* DB timestamps as if they were this run's. | major (misreporting) |
| F2 | The stamp's `tool_versions` are **all four wrong** — a greedy unanchored `sed` mangles every value (`go` records `"64"`, scraped from the string `arm64`). | major (auditability) |

---

## 1. Environment (exactly as briefed — no improvisation)

The deployed daemon `PATH` was extracted **verbatim from the plist** with
`PlistBuddy` (not hand-typed, not copied from a shell):

```bash
DEPLOYED_PATH="$(/usr/libexec/PlistBuddy -c 'Print :EnvironmentVariables:PATH' "$HOME/Library/LaunchAgents/com.ensemble.prod.plist")"
```

```
/opt/homebrew/share/google-cloud-sdk/bin:/opt/homebrew/opt/postgresql@14/bin:/Users/nguyenminhkha/.bun/bin:/Users/nguyenminhkha/.nvm/versions/node/v22.21.1/bin:/Users/nguyenminhkha/.antigravity/antigravity/bin:/Users/nguyenminhkha/bin:/Users/nguyenminhkha/.local/bin:/Users/nguyenminhkha/.cargo/bin:/Users/nguyenminhkha/.yarn/bin:/Users/nguyenminhkha/.config/yarn/global/node_modules/.bin:/Users/nguyenminhkha/All/env/sonar-scanner-4.7.0.2747-macosx/bin:/usr/local/opt/libpq/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:/Users/nguyenminhkha/Library/Android/sdk/platform-tools
```

`HOME` was preserved (`/Users/nguyenminhkha`). `env -i` was **not** used.
`SECURITY_AUDIT_OSV_URL`, `SECURITY_AUDIT_OSV_DIR`, `SECURITY_AUDIT_TRIVY_DB_DIR`,
`SECURITY_AUDIT_STAMP` and `SECURITY_AUDIT_STAGING_DIR` were **not** set —
the default documented paths were the target.

Inherited environment (recorded because it materially affected the run):

| Var | Value | Effect |
|---|---|---|
| `SECURITY_AUDIT_*` | **none set** | defaults were used, as intended |
| `http_proxy` / `https_proxy` / `all_proxy` | **none set** | real egress was available |
| `SSL_CERT_FILE` | `/var/folders/3m/p68dltbj1xv7hjkdxr_gqnc00000gn/T/_MEItZmJ5k/certifi/cacert.pem` | **frozen daemon's PyInstaller temp dir — file EXISTS (272 441 B, mode 600) and TLS verified cleanly.** Had it been missing, curl would have aborted and the refresh would have exited 3 with a misleading "no egress" message. Worth an operator note (§7). |
| `SSL_CERT_DIR` | `/var/folders/3m/p68dltbj1xv7hjkdxr_gqnc00000gn/T/_MEItZmJ5k/certifi` | ditto |

### Tool resolution under the DEPLOYED path

```
curl        => /usr/bin/curl
unzip       => /usr/bin/unzip
python3     => /opt/homebrew/bin/python3
trivy       => /opt/homebrew/bin/trivy
go          => NOT_ON_PATH          (resolved by the script's absolute default)
gitleaks    => /opt/homebrew/bin/gitleaks
govulncheck => NOT_ON_PATH          (resolved by the script's absolute default)
```

`go` and `govulncheck` do **not** resolve by name under the deployed PATH — they
were picked up by `tool_lookup`'s absolute defaults (`/usr/local/go/bin/go`,
`$HOME/go/bin/govulncheck`). Both exist and are executable, so the toolchain was
complete. Versions observed on the host (matching the README pins):

```
go1.26.1 darwin/arm64 · Scanner: govulncheck@v1.10.0 · 8.30.1 (gitleaks) · Version: 0.76.2 (trivy)
```

---

## 2. BEFORE state (measured, not taken on trust)

| Artifact | BEFORE value |
|---|---|
| `~/.cache/osv-go-db` | **present**, 10 077 `.json` entries at the root, 50 M, e.g. `GHSA-227x-7mh8-3cf6.json`, `GHSA-2286-hxv5-cmp2.json`, `GHSA-228v-wc5r-j8m7.json`, `GHSA-22fx-6r9m-r8h9.json`, `GHSA-22qq-3xwm-r5x4.json` |
| `~/.cache/trivy-db/db/metadata.json` sha256 | `73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10` |
| ↳ `NextUpdate` | `2026-12-01T07:04:32.377827928Z` |
| ↳ `UpdatedAt` | `2026-11-30T07:04:32.377828278Z` |
| ↳ `DownloadedAt` | `2026-11-30T07:47:44.37207Z` |
| ↳ file mtime | `2026-11-30T14:51:39+0700` (= 07:51:39Z) |
| `~/.cache/security-audit/freshness.json` | **ABSENT** — no freshness stamp had ever been written on this host |
| `~/.cache/security-audit/` | existed, **empty** |
| `~/.cache/trivy-db/db/trivy.db` | 1 844 727 808 B, mtime `2026-11-30T14:51:39+0700` |

Full BEFORE `metadata.json`:

```json
{"Version":2,"NextUpdate":"2026-12-01T07:04:32.377827928Z","UpdatedAt":"2026-11-30T07:04:32.377828278Z","DownloadedAt":"2026-11-30T07:47:44.37207Z"}
```

---

## 3. Pre-flight diagnostic (HEAD, no body — NOT part of the one attempt)

Run **before** the refresh so that a 404 vs. a TLS/egress failure could be told
apart without burning the single refresh attempt. It fetched **no body**
(`SIZE_DOWNLOAD=0`) and wrote nothing anywhere:

```bash
env PATH="$DEPLOYED_PATH" HOME="$HOME" curl -sSIL --connect-timeout 15 --max-time 60 \
  -w '\nHTTP_CODE=%{http_code}\nURL_EFFECTIVE=%{url_effective}\nSIZE_DOWNLOAD=%{size_download}\nTIME_TOTAL=%{time_total}\n' \
  'https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip'
```

```
HTTP/2 200
content-type: application/zip
content-length: 13110345
last-modified: Fri, 27 Nov 2026 07:19:02 GMT
etag: "93b740f733b7430155f90c35b3a7b871"
x-goog-generation: 1795763942849664
x-goog-stored-content-length: 13110345
x-goog-hash: md5=k7dA9zO3QwFV+Qw1s6e4cQ==
server: UploadServer

HTTP_CODE=200
URL_EFFECTIVE=https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip
SIZE_DOWNLOAD=0
TIME_TOTAL=0.824380
curl rc=0
```

**Conclusion:** the URL is reachable and serves a 13 110 345 B (12.5 MiB) zip.
The default URL did **not** 404. TLS verification succeeded against the inherited
`SSL_CERT_FILE`.

---

## 4. THE RUN — one attempt, no retry

**Timing method used: BACKGROUND `proc` job with `timeout=0` (no auto-kill)** —
*not* a blocking bash call and *not* a raise to the 1800 s tool cap. Process
`proc-6f8f998b`, pid 98279, started 2026-11-30T11:56:26.560Z. A kill of that
process could therefore never leave the host caches half-refreshed.

The runner (`/tmp/mirror-refresh-runner.sh`, outside the repo) executed exactly:

```bash
cd /Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-pok-audit-fix2-c
DEPLOYED_PATH="$(/usr/libexec/PlistBuddy -c 'Print :EnvironmentVariables:PATH' "$HOME/Library/LaunchAgents/com.ensemble.prod.plist")"
env PATH="$DEPLOYED_PATH" HOME="$HOME" bash scripts/security-audit/mirror-refresh.sh
```

### Full transcript (verbatim, stdout+stderr interleaved)

```
trivy DB refresh: /opt/homebrew/bin/trivy image --download-db-only (cache-dir /Users/nguyenminhkha/.cache/trivy-db)
OSV bundle download: https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip
  validated 10077 OSV JSON entries
snapshot refreshed: 10077 OSV entries -> /Users/nguyenminhkha/.cache/osv-go-db
trivy DB updated: /Users/nguyenminhkha/.cache/trivy-db
freshness stamp: /Users/nguyenminhkha/.cache/security-audit/freshness.json (osv_sha256 af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7)
```

```
--- RUN RESULT ---
exit_code  : 0
wall_ms    : 21975
wall_secs  : 21.9
finished_at: 2026-11-30T11:56:48Z
```

### Per-leg outcome

| Leg | Script line | Outcome |
|---|---|---|
| **1. trivy DB refresh** | `mirror-refresh.sh:114` | **NO-OP.** `trivy image --cache-dir ~/.cache/trivy-db --download-db-only` exited 0 but produced **no output at all** and **downloaded nothing** — the on-disk DB's `NextUpdate` (2026-12-01) was still in the future, so trivy skipped it. Proven by `metadata.json` being byte-identical before/after and `find -newermt` showing **nothing** under `~/.cache/trivy-db` touched in the run window. → **F1** |
| **2. OSV bundle download** | `:123` | **SUCCESS.** HTTP 200 from `https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip`; the zip's sha256 is `af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7` (the script's own recorded value). The `-f` flag means a 404/5xx would have raised curl exit 22 and the script would have exited 3 with the "no egress" message — it did not. |
| **3. unpack + validate** | `:137-205` | **SUCCESS.** `unzip -q` extracted cleanly. Layout was **FLAT** — 10 077 `<ID>.json` files at the archive root, so the `$_n_json -eq 0 && $_n_dirs -eq 1` nesting fallback was **not** taken. Every entry passed the `[A-Za-z]*.json` name check and every entry parsed as JSON under `python3` (script output: `validated 10077 OSV JSON entries`). Count 10 077 ≥ `SECURITY_AUDIT_MIN_OSV_ENTRIES` (1000). |
| **4. atomic swap** | `:209-217` | **SUCCESS.** The old snapshot was moved aside to `$STAGING_BASE/refresh.XXXXXX/osv-previous` and the validated tree moved into `~/.cache/osv-go-db`. Corroborated by the new directory's `birth=2026-11-30T18:56:30+0700` / `mtime=18:56:32+0700` / `inode=566101206` (i.e. a freshly renamed-in directory, not the old inode). The trap then removed the staging tree, so the previous snapshot was **discarded, not retained** — no `osv-previous` and no `refresh.*` leftovers exist anywhere. |
| **5. freshness stamp** | `:221-261` | **SUCCESS.** Written atomically (`$STAMP.tmp.$$` → `mv`) to `~/.cache/security-audit/freshness.json`, 506 B. `refreshed_at_epoch` 1796039806 = `2026-11-30T11:56:46Z` (verified via `date -u -r`). |

---

## 5. The freshness stamp — full path and full contents

**Path:** `/Users/nguyenminhkha/.cache/security-audit/freshness.json`
(the default `SECURITY_AUDIT_STAMP` = `$HOME/.cache/security-audit/freshness.json`)

```json
{
  "refreshed_at": "2026-11-30T11:56:46Z",
  "refreshed_at_epoch": 1796039806,
  "osv_source": "https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip",
  "osv_sha256": "af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7",
  "osv_entry_count": 10077,
  "trivy_db_updated_at": "2026-11-30T07:04:32.377828278Z",
  "trivy_db_next_update": "2026-12-01T07:04:32.377827928Z",
  "tool_versions": {
    "go": "64",
    "govulncheck": "10.0",
    "gitleaks": "30.1",
    "trivy": "76.2"
  }
}
```

Note that `trivy_db_updated_at` / `trivy_db_next_update` are **4 h 52 min older
than `refreshed_at`** — they are the *pre-existing* DB's timestamps, read back
from `metadata.json` (see F1). The `tool_versions` block is **wrong in all four
entries** (see F2).

---

## 6. Findings (reported, NOT fixed — no script was edited)

### F1 — The trivy leg is a silent no-op, and the script reports it as a success

`mirror-refresh.sh:114` runs `trivy image --download-db-only`. Trivy skips the
download when the cached DB's `NextUpdate` is still in the future. That was the
case here (`NextUpdate=2026-12-01T07:04:32Z`, run at 2026-11-30T11:56Z, so ~19 h
of validity remained), so:

* nothing was downloaded — `metadata.json` sha256 **unchanged**
  (`73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10` before and
  after), mtime unchanged (`2026-11-30T14:51:39+0700`), and
  `find ~/.cache/trivy-db -newermt '2026-11-30 18:50:00'` returned **nothing**;
* trivy printed **no output whatsoever** on stdout or stderr;
* the script nonetheless printed the unconditional
  `trivy DB updated: /Users/nguyenminhkha/.cache/trivy-db` — **misleading**;
* the stamp then recorded the *old* DB timestamps under
  `trivy_db_updated_at` / `trivy_db_next_update`, so a reader of the stamp
  cannot tell that this run did not refresh the DB.

**Impact:** the stamp's `refreshed_at` says the whole snapshot was refreshed at
11:56:46Z, but the trivy half was last updated 07:04:32Z. A consumer that
trusts `refreshed_at` alone will over-estimate the trivy half's freshness by
the whole `NextUpdate - UpdatedAt` window (trivy publishes a 24 h validity
window, so the skew can reach ~24 h).

**Resulting DB expiry (the brief's "new NextUpdate"):** **UNCHANGED** —
`2026-12-01T07:04:32.377827928Z` (i.e. still valid at run time; expires in
~19 h from the run). The trivy DB is *valid*, just not *refreshed*.

### F2 — The stamp's `tool_versions` are wrong in all four entries

`mirror-refresh.sh:92-99` extracts versions with an **unanchored, greedy** sed:

```bash
_tv_v="$("$_tv_bin" "$@" 2>/dev/null | sed -n 's/.*\([0-9][0-9][0-9.]*\).*/\1/p' | head -n 1)"
```

The leading `.*` is greedy and the group must start with **two digits**, so the
first component of every version is swallowed — and for `go` it lands on an
unrelated number in the platform string. Reproduced deterministically with the
exact captured tool outputs (no egress):

| Tool | Real output line | Sed captures | Stamp records | Truth |
|---|---|---|---|---|
| go | `go version go1.26.1 darwin/arm64` | `64` | `"64"` | `1.26.1` |
| govulncheck | `Scanner: govulncheck@v1.10.0` | `10.0` | `"10.0"` | `v1.10.0` |
| gitleaks | `8.30.1` | `30.1` | `"30.1"` | `8.30.1` |
| trivy | `Version: 0.76.2` | `76.2` | `"76.2"` | `0.76.2` |

All four stamp values reproduce the mangled capture exactly, so the defect is
proven, not inferred. `go` is the worst case: `"64"` is scraped from the
`arm64` of `darwin/arm64` and has nothing to do with the Go version.

**Mitigating context:** `precondition.sh` (same directory) already has four
correct **anchored** parsers — `go_version_of` (`s/^go version go\([0-9][0-9.]*\) .*/\1/p`),
`govulncheck_version_of`, `gitleaks_version_of`, `trivy_version_of`
(`precondition.sh:92-103`) — and the probe correctly reports `go1.26.1`,
`v1.10.0`, `8.30.1`, `0.76.2`. So the correct implementation already exists in
the repo; only `mirror-refresh.sh` uses the greedy form.

**Impact:** the stamp's `tool_versions` cannot be trusted for audit or pin
verification. It is **not** load-bearing today: `precondition.sh` and
`scan-offline.sh` read only `refreshed_at` / `refreshed_at_epoch` from the
stamp, and they resolve tool versions themselves (verified in §8). So this is
an auditability/attestation defect, not a functional gate break.

### F3 — (minor, note only) The stamp step performs an extra, undocumented egress

`tool_version_or_null "$GOVULNCHECK_BIN" -version` makes `govulncheck` print a
`DB: https://vuln.go.dev` / `DB updated: …` pair, which requires fetching the
remote latest-timestamp. So the refresh touches **three** network endpoints, not
the two the script's own log lines advertise (trivy registry + OSV bucket +
`vuln.go.dev`). Harmless for a HOST-side refresh (egress is allowed there), but
the endpoint set is undocumented.

### F4 — (resolved, positive) The default OSV URL and its flat layout are now VERIFIED

The README / runbook / guideline all carry an `UNVERIFIED` marker on the
default OSV URL's **content** layout ("the bundle was never downloaded"). This
run downloaded it: 10 077 entries, **flat** `<ID>.json` at the archive root,
every one parsed as JSON, ID prefixes `5152 GHSA`, `4904 GO`, `20 MAL`,
`1 OSV`, and 0 non-`.json` entries. The script's nesting fallback was **not**
needed. The marker can be retired by the owning lane.

---

## 7. AFTER artifacts

| Artifact | BEFORE | AFTER |
|---|---|---|
| `~/.cache/osv-go-db` entry count (`.json` at root) | 10 077 | **10 077** (identical) |
| ↳ non-`.json` entries | 0 | **0** |
| ↳ size | 50 M | **50 M** |
| ↳ dir inode / birth / mtime | (not recorded) | inode `566101206`, birth `2026-11-30T18:56:30+0700`, mtime `18:56:32+0700` |
| ↳ content digest (sorted `sha256 name` over all entries, then sha256) | (not recorded) | **`ed59534f5d7c1efdbb13019bd5dbc104027cd836c9e01dc08a4c92ff51a28d33`** |
| `~/.cache/trivy-db/db/metadata.json` sha256 | `73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10` | **UNCHANGED** `73c1345cefbbb7d7779d643c3aab0287102a77964bda88efc7b21fcd5df6ec10` |
| ↳ `NextUpdate` (resulting DB expiry) | `2026-12-01T07:04:32.377827928Z` | **UNCHANGED** `2026-12-01T07:04:32.377827928Z` |
| ↳ `UpdatedAt` | `2026-11-30T07:04:32.377828278Z` | **UNCHANGED** `2026-11-30T07:04:32.377828278Z` |
| ↳ file mtime | `2026-11-30T14:51:39+0700` | **UNCHANGED** `2026-11-30T14:51:39+0700` |
| `~/.cache/security-audit/freshness.json` | **ABSENT** | **PRESENT**, 506 B, contents in §5 |
| `~/.cache/security-audit/` | empty | contains only `freshness.json` (staging tree cleaned by the trap) |

**Filesystem write audit** — everything under `~/.cache` with an mtime inside
the run window (18:56:20 → 18:57:00 +0700):

```
/Users/nguyenminhkha/.cache
/Users/nguyenminhkha/.cache/security-audit
/Users/nguyenminhkha/.cache/security-audit/freshness.json
/Users/nguyenminhkha/.cache/osv-go-db
```

Exactly the script's own contract (OSV dir, stamp dir, staging dir under
`~/.cache/security-audit`). Nothing else was written.

---

## 8. Scoped self-test — the dispatcher-side consumer of the stamp

The refresh's output artifact is consumed by the read-only dispatcher probe.
Run under the same deployed PATH (read-only, offline-safe, writes nothing):

```bash
env PATH="$DEPLOYED_PATH" HOME="$HOME" bash scripts/security-audit/precondition.sh
```

```
security-audit precondition probe (READ-ONLY):
[OK]   go: /usr/local/go/bin/go (go1.26.1 >= 1.26.1)
[OK]   govulncheck: /Users/nguyenminhkha/go/bin/govulncheck (v1.10.0)
[OK]   gitleaks: /opt/homebrew/bin/gitleaks (8.30.1)
[OK]   trivy: /opt/homebrew/bin/trivy (0.76.2)
[OK]   osv-snapshot: /Users/nguyenminhkha/.cache/osv-go-db (10077 entries >= 1000)
[OK]   freshness-stamp: /Users/nguyenminhkha/.cache/security-audit/freshness.json fresh (age 0h <= 168h)
[OK]   trivy-db: /Users/nguyenminhkha/.cache/trivy-db/db present (NextUpdate=2026-12-01T07:04:32.377827928Z)
READY (7 checks passed) — safe to dispatch an offline audit commission
precondition rc=0
```

**`precondition rc=0`, READY, 7/7 OK.** The stamp written by this run is
parsed correctly by its consumer (`refreshed_at_epoch` → age `0h`), the snapshot
passes the entry-count check, and the trivy DB is still unexpired. This is the
end-to-end proof that the refresh's output is usable by the dispatcher.

---

## 9. Fence compliance

| Fence | Status |
|---|---|
| Exactly ONE new file in the repo | ✅ this transcript only; no script, doc, pack or test was edited |
| No `SECURITY_AUDIT_*` override of OSV URL / dirs / stamp / staging | ✅ all defaults used |
| `HOME` preserved, no `env -i` | ✅ |
| Deployed PATH extracted verbatim via PlistBuddy | ✅ |
| One attempt, no retry loop | ✅ exactly one invocation of `mirror-refresh.sh` (+ one body-less HEAD diagnostic) |
| Background proc, `timeout=0`, no auto-kill | ✅ `proc-6f8f998b` |
| No default changed to work around a problem | ✅ nothing needed working around; the URL did **not** 404 and the layout **did** match |
| Nothing scheduled (cron / launchd / daemon timer) | ✅ none created |
| Nothing swapped outside the script's contract | ✅ write audit in §7 |
| No symlinks created in `~/bin` or elsewhere | ✅ `~/bin` audited — only pre-existing regular files, newest mtime `May 30 2026`; nothing added |
| `~/agents-ensemble` untouched | ✅ mtime `Nov 30 12:52` (pre-run) |
| No `make install` / `uninstall` / `deploy-*` | ✅ |
| No daemon restart, tag, release or promote | ✅ |
| Work only in the assigned worktree | ✅ `…-wt-pok-audit-fix2-c`, branch `feature/pok-audit-fix2-c` @ `025aca1f8` |
| Pathspec-limited `git add`, no `-A`, no push, no merge | ✅ |

---

## 10. Operator notes (not actions taken here)

1. **`SSL_CERT_FILE` points into a frozen daemon's PyInstaller temp dir**
   (`/var/folders/…/_MEItZmJ5k/certifi/cacert.pem`). It exists today, so the run
   was clean. But macOS reaps `/var/folders/…/T/` — if that path disappears
   before a future refresh, curl aborts on TLS setup and `mirror-refresh.sh`
   reports it as **"no egress"** (the `-f` flag makes any HTTP error collapse
   into the same message). The daemon's own env, not the script, is the lever.
2. **The trivy half of the stamp can lag `refreshed_at` by up to a full
   trivy validity window (~24 h)** — see F1. If a consumer needs "the trivy DB
   was refreshed in THIS run", the stamp must carry a separate trivy-refresh
   timestamp, not reuse the OSV one.
3. **The previous snapshot is discarded, not kept.** The swap moves the old tree
   into the staging dir and the `EXIT` trap `rm -rf`s it. There is no
   rollback copy after a successful run. (The script restores the old tree only
   if the *second* `mv` fails — `:212-217`.)
4. The `osv-go-db` content digest recorded in §7
   (`ed59534f5d7c1efdbb13019bd5dbc104027cd836c9e01dc08a4c92ff51a28d33`) is
   offered as a cheap future "did the bundle actually change?" probe — the entry
   count alone (10 077) does **not** distinguish "refreshed" from "re-downloaded
   the identical bundle".
5. **This run does not change the refresh cadence.** Nothing was scheduled; the
   recurring refresh remains a HUMAN GATE per
   `docs/runbooks/air-gapped-security-audit.md`.
