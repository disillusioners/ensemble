#!/bin/bash
# PART 2 MEASUREMENT v2 — BEFORE (fresh mktemp HOME, no pins) vs AFTER (fresh mktemp HOME + pins)
# Toolchain pinned to go1.26.0 in BOTH legs (the leaked builds' toolchain): the module's bare
# `go 1.26` line makes GOTOOLCHAIN=auto select the unpublished name "go1.26" -> "toolchain not
# available" (attempt-1 evidence). Identical toolchain in both legs => the only variable is the pins.
set -u
M=/tmp/fhr-measure
P=/home/nea/ensemble-src-wt-fake-home-reclaim/.agents/shared/planning/sonic-team/fake-home-reclaim
LOG="$P/part2-measurement.log"
SRC=/home/nea/Code/opensource-projects/llm-supervisor-proxy
GT=go1.26.0
H1=""; H2=""
cleanup() {
  for d in "${H1:-}" "${H2:-}" "$M"; do
    [ -n "$d" ] || continue
    chmod -R u+w -- "$d" 2>/dev/null
    rm -rf -- "$d" 2>/dev/null
  done
}
trap cleanup EXIT
exec >>"$LOG" 2>&1
ts() { date -u +%Y-%m-%dT%H:%M:%SZ; }
wall() { awk -v a="$1" -v b="$2" 'BEGIN{printf "%.2f", a-b}'; }
echo "=== $(ts) PART2 MEASUREMENT v2 START ==="
echo "source: $SRC ($(du -sb "$SRC" | cut -f1) B)"
echo "go: $(go version 2>&1); GOTOOLCHAIN pin: $GT (both legs)"
echo "shared GOMODCACHE pre: $(du -sb /home/nea/go/pkg/mod | cut -f1) B; entries=$(ls /home/nea/go/pkg/mod | wc -l)"
echo "shared GOCACHE pre: $(du -sb /home/nea/.cache/go-build | cut -f1) B"
echo "nproc=$(nproc) load=$(cut -d' ' -f1-3 /proc/loadavg)"
rm -rf "$M"; mkdir -p "$M"
cp -a "$SRC" "$M/src" || { echo "FATAL: source copy failed"; exit 1; }
echo "copied source: $(du -sb "$M/src" | cut -f1) B; go.work present: $([ -e "$M/src/go.work" ] && echo yes || echo no)"

echo ""
echo "### BEFORE LEG — fresh mktemp HOME, NO pins, GOTOOLCHAIN=$GT"
H1=$(mktemp -d /tmp/fhr-measure-home-before.XXXXXX)
b0=$(du -sb "$H1" | cut -f1)
echo "fake_home=$H1 pre_bytes=$b0"
( cd "$M/src" && HOME="$H1" GOTOOLCHAIN=$GT go env GOMODCACHE GOCACHE GOPATH GOVERSION )
t0=$(date +%s.%N)
( cd "$M/src" && HOME="$H1" GOTOOLCHAIN=$GT go build ./... ); rc1=$?
t1=$(date +%s.%N)
b1=$(du -sb "$H1" | cut -f1)
echo "BEFORE build rc=$rc1 wall=$(wall "$t1" "$t0")s"
echo "BEFORE fake_home_bytes: pre=$b0 post=$b1 delta=$((b1-b0))"
echo "BEFORE go/pkg/mod: $(du -sb "$H1/go/pkg/mod" 2>/dev/null | cut -f1 || echo absent) B"
echo "BEFORE .cache/go-build: $(du -sb "$H1/.cache/go-build" 2>/dev/null | cut -f1 || echo absent) B"
echo "BEFORE toolchain: $(ls -1d "$H1/go/pkg/mod/golang.org/toolchain@"* 2>/dev/null | tr '\n' ' ')"
echo "BEFORE top-level modules: $(ls -1 "$H1/go/pkg/mod" 2>/dev/null | tr '\n' ' ')"

echo ""
echo "### AFTER LEG — fresh mktemp HOME + PINS (GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build), GOTOOLCHAIN=$GT"
H2=$(mktemp -d /tmp/fhr-measure-home-after.XXXXXX)
a0=$(du -sb "$H2" | cut -f1)
echo "fake_home=$H2 pre_bytes=$a0"
( cd "$M/src" && HOME="$H2" GOTOOLCHAIN=$GT GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build go env GOMODCACHE GOCACHE GOPATH GOVERSION )
t2=$(date +%s.%N)
( cd "$M/src" && HOME="$H2" GOTOOLCHAIN=$GT GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build go build ./... ); rc2=$?
t3=$(date +%s.%N)
a1=$(du -sb "$H2" | cut -f1)
echo "AFTER build rc=$rc2 wall=$(wall "$t3" "$t2")s"
echo "AFTER fake_home_bytes: pre=$a0 post=$a1 delta=$((a1-a0))"
echo "AFTER go/pkg/mod in fake HOME: $(du -sb "$H2/go/pkg/mod" 2>/dev/null | cut -f1 || echo absent) B"
echo "AFTER .cache/go-build in fake HOME: $(du -sb "$H2/.cache/go-build" 2>/dev/null | cut -f1 || echo absent) B"
echo "AFTER fake-HOME contents: $(ls -A "$H2" 2>/dev/null | tr '\n' ' ')"
echo "AFTER fake-HOME full listing (depth 3):"; find "$H2" -maxdepth 3 2>/dev/null | head -20
echo "shared modcache entries post-AFTER: $(ls /home/nea/go/pkg/mod | wc -l)"
echo "shared GOMODCACHE post-AFTER: $(du -sb /home/nea/go/pkg/mod | cut -f1) B"
echo "shared GOCACHE post-AFTER: $(du -sb /home/nea/.cache/go-build | cut -f1) B"

echo ""
echo "### AFTER + GOPROXY=off — cache-only proof (network impossible)"
t4=$(date +%s.%N)
( cd "$M/src" && HOME="$H2" GOTOOLCHAIN=$GT GOMODCACHE=/home/nea/go/pkg/mod GOCACHE=/home/nea/.cache/go-build GOPROXY=off go build ./... ); rc3=$?
t5=$(date +%s.%N)
a2=$(du -sb "$H2" | cut -f1)
echo "AFTER+GOPROXY=off rc=$rc3 wall=$(wall "$t5" "$t4")s fake_home_post_bytes=$a2 delta_vs_pre=$((a2-a0))"
echo "shared modcache entries final: $(ls /home/nea/go/pkg/mod | wc -l)"

echo ""
echo "=== $(ts) PART2 MEASUREMENT v2 DONE ==="
