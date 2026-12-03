# Audit scripts

Stdlib-only Python 3 scripts that audit the learning-engine plan set. Both
run in CI and in the boot-adjacent audit lane; neither requires third-party
deps.

## Scripts

| Script | Task / Gate | Purpose |
|---|---|---|
| `plan_pointer_check.py` | T5.16 / G5.28 | Extracts every `(file, line, quote)` triple from `architecture-recommendation.md` §5.1's landing table and asserts the cited line contains the quote. Applies the disambiguation clause (resolve by the row's first cell when a quote occurs on more than one line). |
| `plan_set_id_census.py` | T5.15 / G5.27 | Parses the seven row-bearing documents' table rows, applies the id grammar, reports duplicate / fused / orphan findings. (Written by the census lane; see that task for its exact CLI and findings.) |

## Shared CLI contract

Both scripts accept an optional plan-set directory positional argument:

```
scripts/audit/<script>.py [PLAN_SET_DIR]
```

Default `PLAN_SET_DIR` = `.agents/shared/planning/learning-engine`.

Both print a trailing machine-readable summary line as the last line of
stdout:

- `plan_pointer_check.py`: `<total> total / <hold> hold / <fail> FAIL`
  (e.g. `42 total / 42 hold / 0 FAIL`).
- `plan_set_id_census.py`: its own summary line per T5.15's contract
  (`tables=... id_rows=... distinct_ids=... p_labels=... duplicates=...
  fused_declared=... fused_undeclared=... orphans=... resolutions=...
  sweep_unmarked=...`).

## Exit codes

### `plan_pointer_check.py`

- `0` — no FAIL (`fail == 0`). Unresolved ambiguities (a quote occurring on
  more than one line that row-identity cannot definitively resolve) are
  PRINTED for audit but do NOT fail the run.
- `1` — one or more FAIL findings (containment miss, wrong-row case, missing
  cited file, out-of-range line, zero-pointer extraction), or a
  missing/unreadable plan-set directory or architecture file.
- `2` — the §5.1 landing table cannot be located in
  `architecture-recommendation.md`.

Missing-input behavior (hard, non-zero): a missing or unreadable plan-set
directory, a missing `architecture-recommendation.md`, or a missing cited
file is a hard error — it does NOT silently pass. A zero-pointer extraction
(`total == 0`) is refused (non-zero exit).

### `plan_set_id_census.py`

- `0` — iff `duplicate == 0` AND `undeclared-fused == 0` AND `orphan == 0`
  AND ALL pairing assertions hold (every multi-table id on the declared
  list; no id in 3+ tables except the ten declared; each of the ten at or
  below its per-id expected count) AND `superseded-sweep unmarked == 0`.
- non-zero — otherwise (any of the above fails).

### Current state at HEAD

**`plan_pointer_check.py`** — the real set measures `42 total / 42 hold / 0 FAIL`
(exit 0). The spec's "41" is the pre-refresh count: the AMD-11 landing row
carries TWO distinct fragments at `phase2-plan.md:115`
("ONE RECONCILIATION TABLE" and "names enumerated = 19 …"), which reconciles
the +1. One `ADVISORY (emphasis-only)` is printed for
`phase5-plan.md:114` (the landing quote has `**RENDERS**`, the body is
unbolded) and the pointer HOLDS.

**`plan_set_id_census.py`** — at HEAD the census exits `1` SOLELY because of
ONE known orphan, `C18`: it is referenced in `phase5-plan.md` prose (the
T5.15/G5.27 cells) but has no parseable row and no `Brief C18` external
resolution (the commission brief defines only C1–C16). Resolving it (a row, a
`Brief C18` external reference, or rewording the example) is a PLAN-SET
adjudication, NOT a script change. All other measures are clean:
`duplicate=0`, `fused declared=9 undeclared=0`, `pairing PASS`,
`sweep unmarked=0`; `78 tables / 517 id_rows / 335 distinct_ids / 24 P-label rows`.

## Fixtures and packs

Each script has a dedicated pack under `test/packs/`:

- `test/packs/learning_engine_pointer_check_unit_test.sh`
- `test/packs/learning_engine_id_census_unit_test.sh`

Packs use `mktemp -d` fixtures (never the real plan set), assert negative
cases (shifted line, non-substring quote, missing/out-of-range file) are RED
and the positive case is GREEN, then run against the real plan set and print
its counts verbatim. Packs exit 0 iff all fixture assertions pass.

Fixture counts, as each pack's own summary reports them (do not round up):
the census pack reports `11 fixture assertions + 1 real-set check: PASS=12 FAIL=0`
(11 fixtures plus one real-set check), and the pointer pack reports a single
combined `PASS=9 FAIL=0` (its summary does not separate its 7 fixture
assertions from its 2 real-set checks).

Registration status: these packs are NOT yet registered in
`.agents/tester/PACKS.md`. Registration is owned by the tester lane and is
PENDING; an unregistered pack is not yet enforced by the pack registry.
