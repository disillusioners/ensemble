# PART 2 MEASUREMENT — cache-pin proof (fake-home-reclaim)

**Question:** does pinning GOMODCACHE/GOCACHE to shared paths stop a fresh fake $HOME from buying a fresh module cache + build cache?

**Workload:** the real Go build behind the leak — `llm-supervisor-proxy` (go.mod = the leaked fingerprint: tiktoken-go, jsonrepair, regexp2, modernc.org/sqlite, golang.org/x/*, jackc/pg*), built from a copy of `/home/nea/Code/opensource-projects/llm-supervisor-proxy` (136,548,802 B) with `go build ./...` at **go1.26.0** — the leaked builds' toolchain.
Toolchain note: the module's bare `go 1.26` line makes `GOTOOLCHAIN=auto` select the *unpublished* toolchain name "go1.26" → "toolchain not available" (attempt-1 evidence: `part2-measurement-attempt1-toolchain-name-failure.log`). Both legs pin `GOTOOLCHAIN=go1.26.0`, so the toolchain is identical and the ONLY variable is the cache pins.
Environment: system go 1.22.2, nproc=16, load ~0.9-1.4 during the run. Shared caches pre: GOMODCACHE 2,070,781,122 B (17 top-level entries), GOCACHE 1,391,584,428 B.

## BEFORE — fresh mktemp HOME, NO pins
| metric | value |
|---|---|
| fake HOME bytes | 0 → **965,274,468 B** (delta **+965,274,468 B** = 920.5 MiB) |
| `go env` inside that env | GOMODCACHE=`$HOME/go/pkg/mod`, GOCACHE=`$HOME/.cache/go-build` (both INSIDE the fake HOME) |
| `go/pkg/mod` in fake HOME | **754,546,412 B** (includes the downloaded toolchain `golang.org/toolchain@v0.0.1-go1.26.0.linux-amd64`) |
| `.cache/go-build` in fake HOME | **210,642,682 B** |
| populated from | **NETWORK** — 19 modules downloaded (tiktoken-go, jsonrepair, pgx/v5, uuid, sqlite, regexp2, go-json-experiment, puddle/v2, pgpassfile, pgservicefile, x/text, x/sync, modernc libc/mathutil/memory, x/sys, x/exp, go-humanize, bigfft) + the go1.26.0 toolchain |
| wall time | **52.94 s** (build rc=0) |

## AFTER — fresh mktemp HOME + PINS (GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build)
| metric | value |
|---|---|
| fake HOME bytes | 0 → **82,110 B** (delta **+82,110 B** = 80.2 KiB) — residue is `.config/go/telemetry` counters + an empty `go/pkg/sumdb` dir, NOT caches |
| `go env` inside that env | GOMODCACHE=`/home/nea/go/pkg/mod`, GOCACHE=`/home/nea/.cache/go-build` — the SHARED paths |
| `go/pkg/mod` in fake HOME | **ABSENT (0 B)** |
| `.cache/go-build` in fake HOME | **ABSENT (0 B)** |
| shared build cache | 1,391,584,428 → 1,412,449,126 B (**+20,864,698 B** — the build artifacts land in the SHARED build cache, which is its job) |
| shared module cache | 2,070,781,122 → 2,070,781,273 B (+151 B bookkeeping); **top-level entries 17 → 17 (UNCHANGED)** |
| wall time | **8.04 s** (build rc=0) |

## Cache-only proof
AFTER + `GOPROXY=off` (network impossible): **rc=0, wall 3.35 s** (warm shared build cache); fake HOME delta unchanged at 82,110 B; entries still 17.

## Verdict
- The pin removes **965,192,358 B (99.99%)** of per-run fake-HOME footprint on this workload: 965,274,468 → 82,110 B.
- The shared module cache did NOT grow in entry count (17 → 17); the shared build cache absorbed the artifacts (+19.9 MiB).
- BEFORE bought 19 modules + a toolchain from the network; AFTER needed none (`GOPROXY=off` rc=0).
- Honest caveats: the residue is Go telemetry counters (not caches) — if a harness must be byte-identical, `GOTELEMETRY=off` removes it; the 8.04 s AFTER wall includes a partially cold shared build cache for this project (warm re-run: 3.35 s).

Raw logs: `part2-measurement.log` (v2) and `part2-measurement-attempt1-toolchain-name-failure.log` (v1). Scratch fake HOMEs and the copied source were removed (trap cleanup); no new fake HOMEs left.
