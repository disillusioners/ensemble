#!/bin/bash
# wi-1fbee2ec G9 driver — net-new-failure discipline, scoped 108-file corpus, BOTH sides.
# BASE fully first, then HEAD; identical chunks + flags. Every invocation wrapped timeout 300 (-k 15 kill backstop).
set -u
BASE_WT=<worktree>
HEAD_WT=<worktree>
LIST=<scratch>
CH=<scratch>
RUNNER=<scratch>
mkdir -p "$CH"
rm -f "$CH"/chunk-*.txt <scratch> <scratch>*.log <scratch>*.log

# dedup preserving order, then chunk by 8
awk 'NF && !seen[$0]++' "$LIST" > <scratch>
split -l 8 -d -a 2 --additional-suffix=.txt <scratch> "$CH/chunk-"
echo "CHUNKS=$(ls "$CH"/chunk-*.txt | wc -l) FILES=$(wc -l < <scratch>) START=$(date -u '+%FT%TZ')"

run_side() {
  local side="$1" wt="$2" cf base log rc nfiles
  for cf in "$CH"/chunk-*.txt; do
    base=$(basename "$cf" .txt)
    log="<scratch>${side}-${base}.log"
    nfiles=$(wc -l < "$cf")
    echo "### ${side} ${base} START=$(date -u '+%FT%TZ') files=${nfiles}"
    mapfile -t files < "$cf"
    timeout -k 15 300 bash "$RUNNER" "$wt" "${files[@]}" > "$log" 2>&1
    rc=$?
    echo "### ${side} ${base} rc=${rc} END=$(date -u '+%FT%TZ')"
    tail -2 "$log"
    printf '%s\t%s\t%s\n' "$side" "$base" "$rc" >> <scratch>
  done
}

run_side base "$BASE_WT"
run_side head "$HEAD_WT"
echo "ALL DONE=$(date -u '+%FT%TZ')"
