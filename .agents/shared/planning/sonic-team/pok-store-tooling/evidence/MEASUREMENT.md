# MEASUREMENT — POK write-gate DURABILITY BAR, false-refusal rate

Module `pok-store-tooling-measure` (merge slot 3) · FIX 2 · measured 2026-12-19 (UTC)
Base: `77137aef67cc83e193413469f5ea7b06e31f12f3` (tightened-but-UNTUNED judge prompt)

## 1. Question

The judge (`daemon/services/pok_gate.py::judge_pok_write`) carries a DURABILITY BAR
(`DURABILITY_BAR_CLAUSE`) that rejects a candidate body judged ROLLING STATE. It is an LLM
rule, so its error rate has to be measured, not asserted:

> **What share of the rows the store actually ADMITTED would the tightened judge now
> refuse, wrongly?** Bar: `false_refusal_rate = FALSE / sample_size ≤ 2 %`.

## 2. Instrument

`scripts/pok/pok_gate_rolling_state_replay.py` — a **committed, re-runnable, READ-ONLY**
dry-run replay harness:

* every statement goes through `_select()` which refuses any SQL that does not start with
  `SELECT`; there is no write path and the judge function itself never writes
  (authority split: the gate returns a verdict, the TOOL executes, the ledger records);
  **this harness appends nothing to `pok_write_gate_ledger`**;
* it calls `daemon.services.pok_gate.judge_pok_write` DIRECTLY with
  `mode="llm"`, `shadow=True`, `cache=None`, `tightening=None`, `is_production=True` —
  i.e. the exact prompt/parser/threshold the daemon runs, minus enforcement;
* credentials come from `/home/nea/agents-ensemble/.env` **in-process only** (never
  exported to `os.environ`, never printed, never written to an output file); every
  free-text field written to evidence passes through
  `redact_credential_shapes` first;
* bounded concurrency via `ThreadPoolExecutor` (8 workers), incremental flush of the
  verdict rows, and a non-zero exit when UNAVAILABLE exceeds the threshold.

Resolution knob kept at its production default: **model alias `quick`** (the gate's
`POK_GATE_DEFAULT_MODEL`; resolved by the live proxy — 0 UNAVAILABLE in 246 judge calls).
Latency is NOT the production latency story: the harness runs 8 calls in parallel.

### Reproduce

```bash
cd /home/nea/ensemble-src-wt-pok-store-tooling-measure
PYTHONPATH=$PWD /home/nea/ensemble-src/.venv/bin/python \
  scripts/pok/pok_gate_rolling_state_replay.py \
  --tag before --limit 120 --workers 8 \
  --out-dir .agents/shared/planning/sonic-team/pok-store-tooling/evidence
# re-measure the SAME rows after any prompt change:
  ... --tag after --sample-from <evidence>/sample.tsv --workers 8 ...
```

## 3. Sample

| item | value |
|---|---|
| project_id | `83da04de-a410-4fb5-9e92-251a99d28a52` (agents-ensemble) |
| selection rule | `SELECT id, slug, body, created_at FROM project_operating_knowledge WHERE project_id = :project_id AND status = 'active' ORDER BY created_at DESC LIMIT 120` |
| captured (UTC) | 2026-12-19T13:55:06Z (pass 1 captured 13:30:57Z, pass 2 13:41:48Z — the store was byte-identical — same `MAX(created_at)` = 2026-12-19T13:18:53.888893Z, same 2005 ACTIVE rows) |
| size | **120** (bar requires ≥ 100) |
| created_at span | 2026-12-17T04:22:54Z → 2026-12-19T13:18:53Z |
| distinct families | 82 (`(no family)` 19 rows — unnumbered slugs) |
| reason coverage | **120/120** rows carry a `pok_write_gate_ledger.reason` (latest row for `candidate_slug` OR `target_slug`) — 0 rows judged with a placeholder |
| committed sample | `sample.tsv` (slug, entry_id, created_at, body) |

**Digest rows:** 2005 ACTIVE rows, projected exactly as
`daemon.tools.pok.active_rows_for_digest` does (`slug, body, family=pok_family_key(slug),
pinned, source_tier, verify_count, last_verified`), read with a `SELECT … ORDER BY slug`
(the repository's own ordering), fetched ONCE and passed to every judge call.

### One deliberate replay condition: SELF-EXCLUSION

The candidate row is REMOVED from its own digest (`include_self=False`, the default).
Rationale: at write time the row did not yet exist, so a faithful replay must not hand the
judge the row it is judging. Left in, the judge answers MERGE for almost every row
("this exact fact is already carried" — by itself), and the durability reading is never
reached. This was verified directly: the first probe call (candidate kept in the digest)
returned `MERGE 0.92` with the explanation "The ACTIVE row <itself> already carries this
exact fact". `--include-self` re-enables the unfaithful mode for sensitivity work.

## 4. Results — two independent passes on the identical 120-row sample

| pass | verdicts (ACCEPT / MERGE / ASK / REJECT) | REJECT | TRUE | FALSE | **false_refusal_rate** | UNAVAILABLE | wall |
|------|------------------------------------------|--------|------|-------|------------------------|-------------|------|
| pass 1 `before` | 90 / 25 / 1 / 4 | 4 (3.33 %) | 3 | **1** | **0.83 %** (1/120) | 0 | 423 s |
| pass 2 `before-r2` (repeat) | 91 / 27 / 0 / 2 | 2 (1.67 %) | 2 | **0** | **0.00 %** (0/120) | 0 | 297 s |
| diagnostic `refusal-recheck` (6 already-refused rows) | 1/2/1/2 of 6 | 2 | 2 | 0 | not part of the rate | 0 | 60 s |

**Acceptance bar ≤ 2 % — cleared in both passes.** Per-refusal classification (hand, with
justification and a conservative sensitivity reading) is in
`per-refusal-table-before.md`; the raw judge text per refusal is in
`refusals-before-r2.txt` and `refusals-refusal-recheck.txt` (pass 1's TSV keeps the
bounded 200-char slice only — see honesty note 5.3).

### The one false refusal

`staged-dirs-v0309-inventory` — body: *"Release/staged/prev/quarantine dirs roll
(releases/, `current` symlink, state.json current/previous/quarantined): read the install's
releases dir fresh - never store a dated inventory in POK."* A durable convention whose
vocabulary ("inventory", dir names) matches the snapshot shape. **It is also redundant**:
in pass 2 and in the recheck the judge answered MERGE, naming `pok-scope-01-rolling-state-out`
("rolling release/staging state must be read fresh … never persisted as a dated
inventory"). So the practical damage of the false refusal is bounded — on a real write the
row would have been routed to a merge instead. This is the shape a future tuning pass
should target: a body that is itself an *instruction* about the snapshot class must not be
read as an instance of it.

## 5. Honesty notes

1. **No tuning was applied, because the bar was met on the first pass.** Per the module
   brief the prompt is only to be tuned when the measured rate exceeds 2 %; pass 1 came in
   at 0.83 % and the repeat pass at 0.00 %. `daemon/services/pok_gate.py` is therefore
   UNCHANGED by this module (git-verifiable: no diff on that path).
2. **Non-determinism is large and is reported, not smoothed.** The two passes disagree on
   **21 of 120 rows (17.5 %)** — 16 of those are ACCEPT↔MERGE flips (the redundancy
   judgement), 4 are REJECT-related (`staged-dirs-v0309-inventory`: REJECT→MERGE;
   `env-scrub-01-census-rc2-verbosity-blindspot`: REJECT→MERGE;
   `tmpclean-02-janitor-import-defect`: REJECT→ACCEPT;
   `executor-family-01-size-and-pin-advance`: ACCEPT→REJECT), 1 is ASK↔ACCEPT
   (`send-inject-01-busy-instance-refuses`). Across the three runs, **5 distinct rows
   (4.2 % of the sample) were refused at least once**; exactly one of the five is the false
   refusal above. A single pass over 120 rows therefore cannot resolve a rate finer than
   ±1 row (0.83 pp); treat `0.0 %–3.3 %` as the naive per-pass envelope and the TRUE/FALSE
   classification — not the raw count — as the load-bearing evidence.
3. **A REJECT's `explanation` is the family template with the judge's text appended**
   (437-char template first). The verdict TSV column is bounded at 200 chars as briefed, so
   for a REJECT it holds the template prefix only; the judge's own reasoning is preserved
   untruncated in `refusals-<tag>.txt` (written from pass 2 onward; pass 1 predates that
   column, which is why the recheck was run).
4. **MERGE is not a refusal, but it is not free.** 25–27 of 120 accepted rows are judged
   redundant against another ACTIVE row. That is a property of a 2005-row store with a
   known duplicate-fragmentation history, not a durability-bar defect; it is recorded
   because a MERGE blocks a plain write just as a REJECT does (it opens an ASK).
5. **Pre-existing wart noticed, NOT fixed (out of this module's scope):** the durability
   family template ends with the garbled clause *"the information not belong to POK, please
   use rag tool if it exist for you"*, which is what an agent reading a REJECT sees.
   It also bypasses the prompt's own abbreviation discipline (`test_no_bare_pok_or_rag_…`
   gates the PROMPT, not `FAMILY_TEMPLATES`). Flagged for the owner of
   `daemon/services/pok_gate.py`; no change made here.
6. **What this does NOT measure:** (a) the *missed* rolling rows (false ACCEPTs) — a row
   the store admitted is a weak proxy for "should have been admitted", and some of the 120
   rows are themselves rolling-shaped (e.g. the two `UNLANDED 490f721e4` rows and
   `executor-family-01`, which the judge DID catch in at least one pass); measuring recall
   needs a seeded snapshot corpus, which this module did not build; (b) the enforce-mode
   behaviour (the replay is `shadow=True`, so a REJECT is an advisory verdict and no ASK
   round-trip is exercised); (c) any production-latency claim (8-way parallel replay).
7. **No store writes, no daemon boot, no second daemon, no ledger append.** The DB contact
   was 3 `SELECT` families plus 120 reason lookups, once per pass.

## 6. Verdict

The tightened-but-untuned durability bar refuses **1 of 120** recently-accepted durable
rows on its first pass (0.83 %) and **0 of 120** on a repeat pass — both inside the 2 % bar.
The dominant risk is not the rate but the judge's instability (17.5 % per-row
disagreement), concentrated on the ACCEPT↔MERGE boundary. Recommendation for the
developer: **ship the untuned prompt**; if a tuning wave follows, target only the
"instruction-that-names-the-snapshot-vocabulary" false positive, keep `R_PROV_CLAUSE`
verbatim, and measure with ≥ 3 passes on the pinned sample (`--sample-from sample.tsv`).

## 7. Files in this directory

| file | what |
|---|---|
| `sample.tsv` | the exact 120 sampled rows (+ the exact SQL / params / capture UTC) |
| `verdicts-before.tsv` | pass 1 per-row verdicts (slug, id, created_at, verdict, family, confidence, rule_applied, latency_ms, unavailable_reason, explanation ≤200, reason_present) |
| `summary-before.json` | pass 1 machine counts + the REJECT list |
| `verdicts-before-r2.tsv`, `summary-before-r2.json` | pass 2 (repeat) |
| `refusals-before-r2.txt`, `refusals-refusal-recheck.txt` | untruncated judge text for every non-ACCEPT row |
| `verdicts-refusal-recheck.tsv`, `summary-refusal-recheck.json` | the 6-row diagnostic recheck |
| `per-refusal-table-before.md` | hand classification of every refusal (TRUE/FALSE + justification + sensitivity) |
