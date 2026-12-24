#!/usr/bin/env bash
# BY-ID comparator — the house verdict form for a whole-tree differential.
# Usage: by_id_diff.sh <base_failed_ids> <tip_failed_ids> <outdir> [base_label] [tip_label]
#
# WHAT IT FIXES (anomaly 10f2f5c9, house rule gate-01-by-id-common-zero-means-prefix):
#   The comparator that shipped in a lane scratch (scratch-t6-v142/by_id_diff.sh)
#   compares the RAW failure-id sets, and the shard runner collects ABSOLUTE node
#   ids — a base-tree id reads "base2/tests/..." while a tip-tree id reads
#   "tip-lane/tests/..." => `comm` compares DIRECTORY NAMES, not test ids. The
#   signature of that broken comparison is: a NON-EMPTY set on both sides sharing
#   ZERO ids. Read raw it reports "NET_NEW=50" where the truth is an empty set.
#   Its own vacuousness guard CANNOT see it: it fires only when one side is EMPTY.
#
#   => 1. NORMALIZATION: ids are stripped of any leading tree-basename prefix
#         BEFORE sort/comm, so `comm` compares TEST ids.
#   => 2. NON-VACUITY GUARD: if BOTH sides are non-empty and COMMON == 0, the
#         comparison never happened -> FAIL as a FALSE RED, naming the defect.
#         A PASS REQUIRES COMMON > 0.
#   => 3. A PREFIX-REMAINANT check (an id still carrying a tree prefix means the
#         normalization missed something; the comparison is not trustworthy).
#
# BEST PRACTICE (what makes defect 1 unreachable rather than merely repaired):
#   run each leg with its OWN TREE as CWD, so pytest emits REPO-RELATIVE node
#   ids and no tree basename is ever part of an id.
set -uo pipefail

BASE="$1"; TIP="$2"; OUT="$3"; BL="${4:-base}"; TL="${5:-tip}"
mkdir -p "$OUT"

: > "$OUT/base.raw"; : > "$OUT/tip.raw"; : > "$OUT/base.ids"; : > "$OUT/tip.ids"

# --- normalization: strip a leading tree-basename prefix if present -------------
for f in "$BASE" "$TIP"; do
  grep -E '^[^[:space:]]+::' "$f" >> "$OUT/$(basename "$f" | sed 's/\.txt$//').raw" 2>/dev/null || true
done
cp "$OUT/$(basename "$BASE" | sed 's/\.txt$//').raw" "$OUT/base.raw" 2>/dev/null || cp "$BASE" "$OUT/base.raw"
cp "$OUT/$(basename "$TIP"  | sed 's/\.txt$//').raw" "$OUT/tip.raw"  2>/dev/null || cp "$TIP"  "$OUT/tip.raw"

LC_ALL=C sed -E 's#^[^/]+/##' "$OUT/base.raw" | grep -E '^[^[:space:]]+::' | LC_ALL=C sort -u > "$OUT/base.ids"
LC_ALL=C sed -E 's#^[^/]+/##' "$OUT/tip.raw"  | grep -E '^[^[:space:]]+::' | LC_ALL=C sort -u > "$OUT/tip.ids"

NB=$(wc -l < "$OUT/base.ids"); NT=$(wc -l < "$OUT/tip.ids")

LC_ALL=C comm -23 "$OUT/tip.ids"  "$OUT/base.ids" > "$OUT/net_new.ids"
LC_ALL=C comm -13 "$OUT/tip.ids"  "$OUT/base.ids" > "$OUT/fixed.ids"
LC_ALL=C comm -12 "$OUT/tip.ids"  "$OUT/base.ids" > "$OUT/common.ids"

NN=$(wc -l < "$OUT/net_new.ids"); FX=$(wc -l < "$OUT/fixed.ids"); CM=$(wc -l < "$OUT/common.ids")

echo "VERDICT[FORM=repo_relative_id] BASE=$BL TIP=$TL BASE_FAILED_IDS=$NB TIP_FAILED_IDS=$NT COMMON=$CM NET_NEW=$NN FIXED=$FX"
echo "--- NET_NEW (fail@tip minus fail@base) ---"; cat "$OUT/net_new.ids"
echo "--- FIXED (fail@base minus fail@tip) ---"; cat "$OUT/fixed.ids"

# PREFIX REMNANT CHECK — an id that still carries a tree prefix means the
# normalization missed something and the comparison is NOT trustworthy.
PREFIX_REMNANTS=$(grep -c -E '^(base|base2|tip|tip-lane|base-side|tip-side)/' "$OUT/base.ids" "$OUT/tip.ids" 2>/dev/null | awk -F: '{s+=$2} END{print s+0}')
echo "PREFIX_REMNANTS=$PREFIX_REMNANTS (must be 0)"

EMPTY_SHA=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
DB=$(sha256sum "$OUT/base.ids" | cut -d' ' -f1)
DT=$(sha256sum "$OUT/tip.ids"  | cut -d' ' -f1)
echo "DIGEST[base]=$DB"; echo "DIGEST[tip]=$DT"

if [ "$DB" = "$EMPTY_SHA" ] || [ "$DT" = "$EMPTY_SHA" ]; then
  echo "VERDICT: VACUOUS (empty failure set on one side) — NEVER a pass"; exit 2
fi
if [ "$PREFIX_REMNANTS" -ne 0 ]; then
  echo "VERDICT: FAIL — tree-prefix remnants present ($PREFIX_REMNANTS): the comparison compared DIRECTORY NAMES, not test ids"; exit 3
fi
if [ "$CM" -eq 0 ]; then
  echo "VERDICT: FAIL — FALSE RED by defect: both sides non-empty but COMMON=0, so no id was ever compared"; exit 4
fi
if [ "$NN" -eq 0 ]; then
  echo "VERDICT: PASS — net-new by id = EMPTY SET (non-vacuous: COMMON=$CM > 0)"; exit 0
fi
echo "VERDICT: FAIL — net-new by id = $NN node(s); adjudicate each in isolation"; exit 1
