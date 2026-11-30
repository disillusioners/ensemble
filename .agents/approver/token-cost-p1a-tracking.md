# Tracking: Token Cost Optimization — Phase 1a (Blueprint scope-trimming)

## Iteration 001 — APPROVED (final) (2026-11-30)
**Slug:** `token-cost-p1a` · **Artifact:** `phase1a-plan.md` @ `cc9f2097a` · **Base:** `10f4a0261`
**Hygiene commit (same artifact line):** `6aa712926` — "docs(token-cost): Phase 1a plan amendment — hygiene round"
**Verdict:** APPROVED (final) — **0 blocking / 6 notes + 2 unverified-as-notes**

### Blocking Issues
None — 0 blocking.

### Key Notes (non-blocking, all applied in the hygiene round `6aa712926`)
1. **N1 — §12 S4 stale claim** — `tests/benchmarks/__init__.py` **IS** tracked (added in Phase 0 commit `d9172c718`); the "lacks `__init__.py`" claim is struck; the harness `--baseline` writes-into-the-repo point is kept (R2 in T1, output-path option, AC16).
2. **N2 — empty-allow ⇒ all-tools cite** — `daemon/tools/instance.py:487` is a blank line; corrected to `daemon/tools/instance.py:484-489`.
3. **N3 — MEMOIR_FALSY_VALUES cite** — corrected to `daemon/config.py:4096`.
4. **N4 — compact-index row is a LIVE measurement** — 1,671 ch / 512 tok o200k_base / 519 tok cl100k_base is a live figure (VR §5 `:161`) and must be re-measured against the live tree for the live number; the committed fixture reproduces it exactly **because it carries the row `id` values** (an id-less fixture would render 1,634 ch / 411 / 418). **No figure changed.**
5. **N5 — helper-migration scope** — stays pinned to the six Phase 0 wrappers (§9); 13 same-shape pre-existing copies + ≥ 5 supersets untouched.
6. **N6 — `tests/benchmarks/fixtures/task_texts/` does not exist yet** — it is a T1 deliverable (**N >= 20**); §8(c) now says so, so a reader does not flag it as missing.

### Unverified, recorded as notes (2)
1. **Core render measurement** — 4,913 chars / 1,096 tok o200k_base / 1,087 tok cl100k_base (frozen-template header + Core body + Core `For more detail read:` line, excluding omitted-index lines) — measured by the reviewer against the real renderer + the committed fixture; the approver did not independently re-measure it. It feeds rule 8's threshold (3,452 − 1,096 = 2,356 tok o200k_base).
2. **Id-less fixture render** — 1,634 ch / 411 / 418 — the counterfactual id-less fixture figure quoted in N4; not re-measured by the approver.

### Artifact pins
- Committed real-set fixture `tests/benchmarks/fixtures/blueprints/real-matched-set.json` @ sha256 `1bb0b335a9ca14749594fdf69901bc1cbe9da7bddf91d743bfbbaa219336d8fd` (36,774 B, row_count 5, content 22,691 ch, scrub `tc-p1a-fixture-scrub-v1` 2026-11-30: **9 replaced, 0 remaining**, 5 distinct `<blueprint-id-N>` placeholders) — pinned in **AC17** and **§8(b)** only.
- Re-pin commit: see git log (docs(token-cost): Phase 1a plan amendment — re-pin)
- Phase 0 receipts (AC10, unchanged): `phase0_baseline_tokens.json` sha256 `faa029a1fe84d0eb6f9cb295c08c5277abc33e808b920a52bb3986be7cabe748`; `phase0_current_tokens.json` sha256 `54ca0c071750cc64857bf29eca53b222872aea8b360fa5f97c2675645c9abbec`; synthetic harness-file pin `a6814a58fbfd9a00157b75f24bee0ebacc064461d40a23b053654385e2543e68` @ `10f4a0261`.
- Acceptance set unchanged by this round: AC1–AC17 (`phase1a-plan.md` §7).
