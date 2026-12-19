# Per-refusal verdict table — POK write-gate durability bar (FIX 2, module 3)

**Instrument:** `scripts/pok/pok_gate_rolling_state_replay.py` (dry-run replay; read-only)
**Sample:** 120 ACTIVE rows of project `83da04de-a410-4fb5-9e92-251a99d28a52` — see `sample.tsv`
(selection rule and timestamps in `MEASUREMENT.md`)
**Guideline applied:** `docs/guidelines/guideline-pok-durable-vs-rolling-state.md`
TEST 1 (durability) + TEST 2 (decision relevance).

REFUSAL = the judge's final verdict is `REJECT`. Every refusal observed in ANY pass of
this module is listed below and classified by hand.

## Classification rule (stated up front, then applied mechanically)

* **TRUE REFUSAL (rolling)** — the row's *central claim cannot be restated without the
  date / version / count / commit / today's-state*, i.e. the state IS the claim, or the
  claim's subject exists only on an unlanded branch and flips the moment that branch
  lands. TEST 1 fails; TEST 2 has no future decision that survives the flip.
* **FALSE REFUSAL (durable)** — the operational lesson survives stripping the
  provenance (date / SHA / line number / path list); the provenance is *evidence for*
  the claim (R-PROV). TEST 1 and TEST 2 both pass, so the gate should have ACCEPTed.

## The table

| # | slug | refusal observed in | family | conf | class | justification |
|---|------|--------------------|--------|------|-------|---------------|
| 1 | `staged-dirs-v0309-inventory` | pass 1 (`verdicts-before.tsv`) | durability | 0.88 | **FALSE** | The body is a *convention*, not an inventory: "read the install's releases dir fresh — never store a dated inventory in POK". `releases/`, the `current` symlink and `state.json` are the release tree's STRUCTURAL names, not a dated listing. TEST 1: the lesson survives any version/date/listing change. TEST 2: the decision it changes — an agent about to persist a release inventory reads the tree instead. The likely trigger is lexical: the words "inventory"/"dirs" in the body and the `-inventory` suffix in the slug (inference from the judge's explanation, which opens on the family template and adds no body-specific argument for this row). |
| 2 | `envscrub-01-exit-code-contract` | pass 1, pass 2, recheck (3/3) | durability | 0.74 / 0.80 / 0.78 | TRUE | Every clause is branch state: "UNLANDED 490f721e4+chain tip, absent origin/latest+live 2026-12-19 … exists only on the branch tip … mixed fixture absent". The rc map is not stated as a standing contract; it is stated as *where the map currently exists*. It flips the moment the fix chain lands. The project itself files `490f721e4` as an UNLANDED-COMMIT ARCHIVE item, not a durable row. |
| 3 | `env-scrub-01-census-rc2-verbosity-blindspot` | pass 1 | durability | 0.86 | TRUE (borderline) | Same unlanded-branch subject: "UNLANDED 490f721e4 (absent origin/latest+live 2026-12-19, not shipped): run_tests_scrubbed.sh line 494 …". The parser trap is real, but its subject is code that exists only on the branch, and the row pins a line number. Recheck shows the judge itself reads the *core* as durable and answers MERGE/ASK on redundancy grounds — which is the better outcome for this row, but the pass-1 REJECT rested on the unlanded framing, so it is not counted as a false refusal of a durable *row as written*. |
| 4 | `tmpclean-02-janitor-import-defect` | pass 1 | durability | 0.76 | TRUE (borderline) | A defect narrative with a file fingerprint: "… is absent from the released payload (deleted in 6b056691d) yet … imports it, and the sibling guard catches the wrong SiblingUnavailable class". The guideline's EPISODE class names exactly this shape ("a pending fix, a file fingerprint"); once the payload or the guard is fixed the row is false. The durable invariant inside it ("a payload-manifest check must assert every imported sibling") is not what the body says. |
| 5 | `executor-family-01-size-and-pin-advance` | pass 2, recheck (2/2) | durability | 0.72 / 0.75 | TRUE (mixed row) | The row LEADS with a version-pinned count: "Executor family = 17 paths at v0.31.42+ (14 in v0.30.9)". That clause is a path-count inventory that changes with every release. The second clause (pin-advance rule: guarded detach only, floor-ancestor/coverage/lock checks, dirty pin refused, journaled) IS durable — but it is a different fact sharing one ≤240-char row. The refusal is correct for the row *as written*; the cure is a split: keep the pin-advance invariant, drop the count. |
| 6 | `send-inject-01-busy-instance-refuses` | pass 1 (ASK, not a refusal) | — | 0.62 | n/a — **not a refusal** | Listed only because it is the one non-ACCEPT/non-MERGE-vs-REJECT observation in the sample. The judge's own text: "operational and durable (no date, version, count or live-snapshot state), so it clears the boundary and durability bars" — the ASK came from the 2/3-confidence rule, not from the durability bar. Recheck: MERGE (redundant with `message-queue-02-refused-is-not-queued`). |

## Counts

| pass | sample | REJECT | TRUE | FALSE | false_refusal_rate |
|------|--------|--------|------|-------|--------------------|
| pass 1 (`before`) | 120 | 4 | 3 | **1** | **1 / 120 = 0.83 %** |
| pass 2 (`before-r2`, repeat) | 120 | 2 | 2 | **0** | **0 / 120 = 0.00 %** |
| recheck (6 diagnosed rows, diagnostic only) | 6 | 2 | 2 | 0 | not part of the rate |

Bar: ≤ 2 % (≤ 2 of 120). **Both measurement passes clear it.**

### Sensitivity (honest worst case)

The judge is an LLM and the classification of rows 2–4 is a judgment call. Under the most
conservative reading — every one of the 4 pass-1 refusals ruled FALSE — pass 1 would be
4/120 = 3.33 % (above the bar) and pass 2 would be 2/120 = 1.67 % (still below).
Row 1 is the only refusal whose *durability* reading I consider unambiguous: its body is a
rule and it says so. Rows 2–4 are refusals of rows whose durable core is entangled with
unlanded-branch or defect narrative — the guideline routes that shape OUT (board / KV), so
counting them as false refusals of *durable rules* would require treating a lane state
claim as a rule.
