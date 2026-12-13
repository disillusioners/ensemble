# Negative control — the weight-fallback path is the safety net, not dead code

**Module:** `weights-disclose` (branch `feature/tool-weights-disclose`)
**Driver:** `scripts/tool_usage_weight_proof.py`
**What it proves:** the digest's weight dimension has TWO honest variants, and the
FALLBACK variant (every tool on the 230-token average) is reachable, LOUD and
self-naming. A reader who sees only the fallback output can tell, without
guessing, that the ranking below it is FREQUENCY-ONLY and not a cost ranking.

**Why this is a NEGATIVE CONTROL and not a demo:** the fallback path is the path
that runs when the artifact is missing. If it were dead code (or silent), the
digest would dress a call-count ranking as a cost analysis — which is exactly
the defect this module closes. The control renders the digest with the artifact
pointed at an EMPTY directory (no `tool-weights.json` at all) and shows that the
output says so, loudly, by name.

---

## 0. The fixture (identical for both legs)

`ledger.json` — three rows, one project, one agent:

```json
{
  "run_date": "2026-11-21",
  "rows": [
    {"day": "2026-11-20", "project_id": "p-demo", "tool_name": "bash", "agent_id": "ari", "call_count": 5},
    {"day": "2026-11-20", "project_id": "p-demo", "tool_name": "read_file", "agent_id": "ari", "call_count": 3},
    {"day": "2026-11-20", "project_id": "p-demo", "tool_name": "grep_files", "agent_id": "ari", "call_count": 2}
  ]
}
```

The driver builds a THROWAWAY SQLite ledger from this fixture
(`SQLModel.metadata.create_all(engine, tables=[ToolUsageDaily.__table__])`), renders
with `rollup()` + `render_markdown()` ONLY, and writes the markdown to `--out`
and nowhere else.

> The `⚠️ ALLOW-LIST DIMENSION DISABLED` banner in both legs below is the
> ALLOW-LIST dimension (a different artifact — `allowlists.json`), not the
> weight dimension. It is disclosed here so no reader mistakes it for a weight
> failure.

---

## 1. NEGATIVE CONTROL — the artifact directory is EMPTY

```bash
python3 scripts/tool_usage_weight_proof.py \
  --artifact-dir "$SCRATCH/empty-artifacts" \      # no tool-weights.json at all
  --ledger-fixture "$SCRATCH/ledger.json" \
  --out "$SCRATCH/negative-control.md"
```

Driver summary:

```
weight state      : absent (the file `tool-weights.json` was not found in the artifact directory)
weights loaded    : 0
fallback tools    : bash, grep_files, read_file
```

Rendered output (excerpt — the full document is the driver's `--out`):

```
### Tools (sorted by calls 7d, descending — no per-tool schema weights are available; every tool uses the 230-token average fallback, so the weight does not discriminate)
> **Weight disclosure:** the per-tool schema-weight artifact (`tool-weights.json`) is ABSENT — no artifact was found, so no tool can be weighed.
> All tools in this section use the 230-token average fallback (deterministic; `phase3-plan.md` §3.3).
> While the fallback is in effect the Weight column is constant (230) and the ranking is frequency-only.
> ⚠️ Weight artifact state: ABSENT — the file `tool-weights.json` was not found in the artifact directory; the ranking below is frequency-only, NOT a cost ranking.
> Fallback tools (no measured weight — they inherit the 230-token average): bash, read_file, grep_files.

| Tool | Weight | Calls 24h | Calls 7d | Score | Allow-listed |
|---|---:|---:|---:|---:|---|
| bash | 230 | 5 | 5 | 1150 | unknown |
| read_file | 230 | 3 | 3 | 690 | unknown |
| grep_files | 230 | 2 | 2 | 460 | unknown |
```

**What the control establishes**

| claim | evidence in the excerpt |
|---|---|
| every Weight is 230 | all three rows render `230` |
| the ranking is frequency-only, and says so | `the ranking is frequency-only, NOT a cost ranking` |
| the fallback is LOUD | `⚠️ Weight artifact state: ABSENT — …` |
| the absence is NAMED, not generic | `the file \`tool-weights.json\` was not found in the artifact directory` |
| the fallback tools are NAMED (never a silent 230) | `Fallback tools (…): bash, read_file, grep_files.` |
| the heading does not claim a weight sort | `sorted by calls 7d, descending — no per-tool schema weights are available` |

---

## 2. POSITIVE LEG — a small synthetic POPULATED artifact

Same ledger, same driver, a different `--artifact-dir` carrying a deterministic
synthetic schema-2 artifact (`{"bash": 500, "read_file": 120}` — a fixture, NOT
the derivation module's output):

```json
{
  "schema_version": 2,
  "method": "SYNTHETIC PROOF FIXTURE (not the derivation module's output)",
  "tokenizer": "synthetic",
  "formula": "synthetic",
  "fallback_weight": 230,
  "fallback_derivation": "synthetic",
  "generated_at": "2026-11-21T00:00:00+00:00",
  "source_tree": "0000000000000000000000000000000000000000",
  "weights": {"bash": 500, "read_file": 120},
  "unweighable": {}
}
```

Driver summary:

```
weight state      : ok (—)
weights loaded    : 2
fallback tools    : grep_files
```

Rendered output (excerpt):

```
### Tools (sorted by prompt-schema tokens × calls 7d, descending — the weight is the PROMPT-SCHEMA SIZE in tokens, NOT execution cost)
> **Weight disclosure:** the per-tool schema-weight artifact (`tool-weights.json`) carries measured weights for 2 of 3 rendered rows in this project section; 1 row uses the 230-token average fallback (deterministic; `phase3-plan.md` §3.3).
> weights loaded: 2 tools (the artifact's measured per-tool weights).
> Fallback tools (no measured weight — they inherit the 230-token average): grep_files.
> Rows on the fallback carry a constant Weight (230); their ranking contribution is frequency-only.
> **What the Weight column IS:** the tool's PROMPT-SCHEMA SIZE in tokens — the size of the JSON schema bytes the provider receives — NOT execution cost.
> Score = schema weight × calls is a schema-exposure ranking, not a runtime cost ranking: spawn_instance (1365) outranks read_file (88) regardless of what either tool costs to run.

| Tool | Weight | Calls 24h | Calls 7d | Score | Allow-listed |
|---|---:|---:|---:|---:|---|
| bash | 500 | 5 | 5 | 2500 | unknown |
| grep_files | 230 | 2 | 2 | 460 | unknown |
| read_file | 120 | 3 | 3 | 360 | unknown |
```

Note the ORDER change: `bash` (500 × 5 = 2500) now outranks `read_file`
(120 × 3 = 360), which the frequency-only leg could not express at all — the
fallback leg ranks `bash` first only because it also has the most calls.

---

## 3. The two variants side by side

| | NEGATIVE CONTROL (artifact absent) | POSITIVE LEG (artifact populated) |
|---|---|---|
| heading | `sorted by calls 7d, descending — no per-tool schema weights are available …` | `sorted by prompt-schema tokens × calls 7d, descending — the weight is the PROMPT-SCHEMA SIZE in tokens, NOT execution cost` |
| state line | `⚠️ Weight artifact state: ABSENT — the file \`tool-weights.json\` was not found …` | (none — the artifact is loaded) |
| loaded count | (not emitted — the artifact carries none) | `weights loaded: 2 tools (the artifact's measured per-tool weights).` |
| measured / fallback counts | (the whole section is on the fallback) | `measured weights for 2 of 3 rendered rows … 1 row uses the 230-token average fallback` |
| fallback tools NAMED | `bash, read_file, grep_files` | `grep_files` |
| every Weight | `230` | `500`, `230`, `120` |
| ranking meaning | frequency-only | weight × calls |

**The reader's verdict is unambiguous in both legs**: the control says "this is
not a cost ranking", the positive leg says "2 weights were loaded, here is how
many".

---

## 4. The fences the driver itself demonstrates

| fence | how it was exercised | result |
|---|---|---|
| the driver NEVER calls `write_digest()` | the driver replaces `tud.write_digest` with a raising stub for the whole run | any call would abort the run |
| the driver writes ONLY `--out` | the throwaway SQLite ledger lives in a `TemporaryDirectory` (removed at exit); the only persistent write is the markdown at `--out` | verified by inspection of the single `write_text` call |
| the LIVE install is never written | `--out /Users/nguyenminhkha/agents-ensemble/digest-proof.md` | `PROOF REFUSED: refusing to write inside the live install: /Users/nguyenminhkha/agents-ensemble/digest-proof.md` (rc=2) |
| the render is DETERMINISTIC | two runs over the same fixture | `cmp` → BYTE-IDENTICAL (the `generated_at` header defaults to the run date at midnight UTC — no clock read) |
| the ledger is READ-ONLY in the daemon | the driver seeds its own throwaway SQLite file and the rollup issues SELECTs only | no daemon DB, no live install, no network |

---

## 5. What this proof does NOT establish

* It does not prove the REAL (derivation-module) artifact renders correctly —
  that artifact is owned by the parallel `weights-derive` module, and the
  reader's schema-2 contract is pinned by
  `tests/unit/services/test_tool_usage_digest_weights.py`, not by this proof.
* It does not exercise the PostgreSQL dialect — the proof uses a throwaway
  SQLite ledger (the digest's SQL is dialect-independent for this surface).
* It does not prove the ABSENT state is the state a production install sees —
  it proves the state is REACHABLE and self-naming when it happens.
