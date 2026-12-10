#!/bin/bash
# PART 2 MEASUREMENT — BEFORE (fresh mktemp HOME, no pins) vs AFTER (fresh mktemp HOME + pins)
# Same real Go build: llm-supervisor-proxy (go.mod matches the leaked fingerprint:
# tiktoken-go, jsonrepair, regexp2, modernc.org/sqlite, golang.org/x/*, jackc/pg*).
# Cleanup trap: remove BOTH measurement fake HOMEs and the copied source (leave no new fake HOMEs).
set -u
M=/tmp/fhr-measure
P=/home/nea/ensemble-src-wt-fake-home-reclaim/.agents/shared/planning/sonic-team/fake-home-reclaim
LOG="$P/part2-measurement.log"
SRC=/home/nea/Code/opensource-projects/llm-supervisor-proxy
H1=""; H2=""
cleanup() {
  [ -n "${H1:-}" ] && rm -rf -- "$H1"
  [ -n "${H2:-}" ] && rm -rf -- "$H2"
  rm -rf -- "$M"
}
trap cleanup EXIT
exec >>"$LOG" 2>&1
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
wall() { awk -v a="$1" -v b="$2" 'BEGIN{printf "%.2f", a-b}'; }
echo "=== $(ts) PART2 MEASUREMENT START ==="
echo "source: $SRC ($(du -sb "$SRC" | cut -f1) B)"
echo "go: $(go version 2>&1)"
echo "shared GOMODCACHE pre: $(du -sb /home/nea/go/pkg/mod | cut -f1) B"
echo "shared GOCACHE pre: $(du -sb /home/nea/.cache/go-build | cut -f1) B"
echo "nproc=$(nproc) load=$(cut -d' ' -f1-3 /proc/loadavg)"
rm -rf "$M"; mkdir -p "$M"
cp -a "$SRC" "$M/src" || { echo "FATAL: source copy failed"; exit 1; }
echo "copied source: $(du -sb "$M/src" | cut -f1) B; go.work present: $([ -e "$M/src/go.work" ] && echo yes || echo no)"

echo ""
echo "### BEFORE LEG — fresh mktemp HOME, NO pins"
H1=$(mktemp -d /tmp/fhr-measure-home-before.XXXXXX)
echo "fake_home=$H1"
echo "pre-build du: $(du -sb "$H1" | cut -f1) B"
echo "go env (inside env):"
( cd "$M/src" && HOME="$H1" go env GOMODCACHE GOCACHE GOPATH GOTOOLCHAIN GOVERSION )
echo "toolchain after switch: $(cd "$M/src" && HOME="$H1" go env GOVERSION 2>&1)"
t0=$(date +%s.%N)
( cd "$M/src" && HOME="$H1" go build ./... ); rc1=$?
t1=$(date +%s.%N)
echo "BEFORE build rc=$rc1 wall=$(wall "$t1" "$t0")s"
echo "post-build du: $(du -sb "$H1" | cut -f1) B"
echo "post-build go/pkg/mod: $(du -sb "$H1/go/pkg/mod" 2>/dev/null | cut -f1 || echo absent) B"
echo "post-build .cache/go-build: $(du -sb "$H1/.cache/go-build" 2>/dev/null | cut -f1 || echo absent) B"
echo "post-build top-level modules: $(ls -1 "$H1/go/pkg/mod" 2>/dev/null | tr '\n' ' ')"
echo "post-build toolchain: $(ls -1d "$H1/go/pkg/mod/golang.org/toolchain@"* 2>/dev/null | tr '\n' ' ')"

echo ""
echo "### AFTER LEG — fresh mktemp HOME + PINS"
H2=$(mktemp -d /tmp/fhr-measure-home-after.XXXXXX)
echo "fake_home=$H2"
echo "pre-build du: $(du -sb "$H2" | cut -f1) B"
echo "go env (inside env):"
( cd "$M/src" && HOME="$H2" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build go env GOMODCACHE GOCACHE GOPATH GOTOOLCHAIN GOVERSION )
echo "toolchain after switch: $(cd "$M/src" && HOME="$H2" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build go env GOVERSION 2>&1)"
t2=$(date +%s.%N)
( cd "$M/src" && HOME="$H2" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build go build ./... ); rc2=$?
t3=$(date +%s.%N)
echo "AFTER build rc=$rc2 wall=$(wall "$t3" "$t2")s"
echo "post-build du: $(du -sb "$H2" | cut -f1) B"
echo "post-build go/pkg/mod: $(du -sb "$H2/go/pkg/mod" 2>/dev/null | cut -f1 || echo absent) B"
echo "post-build .cache/go-build: $(du -sb "$H2/.cache/go-build" 2>/dev/null | cut -f1 || echo absent) B"
echo "post-build fake-HOME contents: $(ls -1 "$H2" 2>/dev/null | tr '\n' ' ')"

echo ""
echo "### AFTER + GOPROXY=off — cache-only proof (no network possible)"
t4=$(date +%s.%N)
( cd "$M/src" && HOME="$H2" GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build GOPROXY=off go build ./... ); rc3=$?
t5=$(date +%s.%N)
echo "AFTER+GOPROXY=off rc=$rc3 wall=$(wall "$t5" "$t4")s"

echo ""
echo "=== $(ts) PART2 MEASUREMENT DONE ==="
echo "shared GOMODCACHE post: $(du -sb /home/nea/go/pkg/mod | cut -f1) B"
echo "shared GOCACHE post: $(du -sb /home/nea/.cache/go-build | cut -f1) B"
