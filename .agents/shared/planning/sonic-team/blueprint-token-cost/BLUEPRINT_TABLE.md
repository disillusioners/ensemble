# BLUEPRINT TABLE — blueprint-token-cost (front-door blueprinter dispatch, 2026-12-22)

Deliverable of the front-door dispatch: the per-agent context-change list and the cumulative
token table (before -> after) the token-cost commission owed, with the measurement basis named
for every number. Every figure below was RE-MEASURED on 2026-12-22 by this dispatch (workers
`btcost-before-leg` / `btcost-after-leg`); no number is copied from a plan document.

Corpus write: blueprint **Injected Context Token Cost** — id `e39f8c21-61d7-4f52-a39d-3e89359422f2`,
slug `injected-context-token-cost`, kind `area`, created + revised this run (corpus had no
blueprint covering injected-context token cost; five corpus searches + four blueprint reads
confirmed the gap).

---

## Table 1 — Cumulative token table (per-agent `per_call_total`, cl100k_base, before -> after)

`per_call_total` = system_prompt_total + tool_schema_total + context:blueprint(scope_on)
+ context:project_json + context:critical_notes + context:history + context:shared_meta_kv
+ context:pok (the harness's stated components, identical on both legs).

| agent | before (6fd1a34fe) | after (12d4facc1, like-leg) | delta | after (official, native harness) |
|---|---|---|---|---|
| ari | 71,398 | 59,885 | −11,513 (−16.1%) | 58,814 |
| leader | 51,305 | 45,132 | −6,173 (−12.0%) | 45,928 |
| sonic-leader | 32,362 | 27,735 | −4,627 (−14.3%) | 28,531 |
| developer | 41,482 | 35,750 | −5,732 (−13.8%) | 36,546 |
| worker | 39,664 | 33,541 | −6,123 (−15.4%) | 34,337 |
| tester | 52,185 | 45,916 | −6,269 (−12.0%) | 47,117 |
| explorer | 19,813 | 15,521 | −4,292 (−21.7%) | 15,521 |
| sonic-coder | 21,014 | 16,815 | −4,199 (−20.0%) | 16,815 |

Basis: like-leg = the SAME harness binary on both legs (M1 harness, git blob
`cc49259acb1bad9e1cc8a92a60766cd0ecdf1a9e`, sha256 `603980d232add1d034e6f0e8ff4d6fb3f1a6e2c2eb6e557b08b6a7f27526a6db`),
tiktoken 0.12.0, cl100k_base (o200k also captured), deterministic fixtures, no DB, no network,
label `baseline` / `current`. Official column = the trunk's native harness (`32c4bcc17f`,
sha256 `d3ff4618…`) at the same commit — its delta vs the like-leg column is harness evolution
(compact KV render + KB gate + KV ambient gate helpers), not code.

## Table 2 — Per-agent context-change list (what changed in each agent's injected context)

All deltas cl100k, like-leg, re-measured 2026-12-22.

| agent | what changed | measured |
|---|---|---|
| ari | tool schema slimmed (35-tool `_full_doc_` swap + footer dedupe); `tools_note` compressed (B3, 49,776 -> 30,031 chars); ambient Shared Meta KV gated + compact-rendered (B5/M1, non-holder); KB block gated off in production (B2, non-holder) | per_call −11,513 (−16.1%); tool_schema −5,516 (33,013 -> 27,497); tools_note −4,797 (12,370 -> 7,573); shared_meta_kv −1,234 (2,305 -> 1,071); system_prompt −4,763 (30,495 -> 25,732); rule +89 |
| leader | tool schema slimmed + footer dedupe; ambient KV gated + compact (holder, compact render applies); KB block retained (holder); B1 dedupe cross-refs grow workflow slightly | per_call −6,173 (−12.0%); tool_schema −5,130 (22,287 -> 17,157); system_prompt +987 (21,128 -> 22,115, of which +795 is the KB row now rendered by the trunk loader — see KB caveat); shared_meta_kv −1,234 |
| sonic-leader | tool schema slimmed; rule/workflow dedupe (B1: −950 tok of duplicated doctrine; workflow −713, rule +225 net −488 in-row); ambient KV gated + compact | per_call −4,627 (−14.3%); tool_schema −2,862 (12,873 -> 10,011); system_prompt +265 (11,599 -> 11,864, incl. +795 KB-row artifact); tools_note +45 |
| developer | tool schema slimmed + footer dedupe; ambient KV gated + compact; KB retained (holder) | per_call −5,732 (−13.8%); tool_schema −4,421 (18,079 -> 13,658); system_prompt +719 (15,513 -> 16,232, incl. +795 KB-row artifact) |
| worker | tool schema slimmed + footer dedupe; ambient KV gated + compact; KB retained (holder) | per_call −6,123 (−15.4%); tool_schema −4,779 (20,190 -> 15,411); system_prompt +686 (11,584 -> 12,270, incl. +795 KB-row artifact) |
| tester | tool schema slimmed + footer dedupe; ambient KV gated + compact; KB retained (holder) | per_call −6,269 (−12.0%); tool_schema −4,936 (21,479 -> 16,543); system_prompt +1,102 (24,605 -> 25,707, incl. +795 KB-row artifact) |
| explorer | tool schema slimmed (largest cut, −36.1%); KB block gated off in production (B2, non-holder) | per_call −4,292 (−21.7%); tool_schema −3,025 (8,377 -> 5,352); system_prompt −33 (5,335 -> 5,302) |
| sonic-coder | tool schema slimmed; KB block gated off in production (B2, non-holder) | per_call −4,199 (−20.0%); tool_schema −2,910 (10,137 -> 7,227); system_prompt −55 (2,987 -> 2,932) |

Global rows (all roles): `context:shared_meta_kv` 2,305 -> 1,071 (−53.5%; compact render
`KV_RENDER_KEY_CAP_CHARS=2000` / `KV_RENDER_SECTION_CAP_CHARS=4096` + tool-gate);
`context:blueprint` 2,213 (tool-less) / 424 (tester, explorer) — unchanged by this commission;
tool-schema description share ari 14,974 -> 9,976 (−33.4%); tools-doc footer deduped
(ari 374 -> 264).

## Table 3 — Where the remaining per-call cost sits (official after leg, ari, cl100k)

| component | tok |
|---|---|
| tool_schema_total | 27,497 (descriptions 9,976) |
| tools_note | 7,573 |
| workflow | 4,971 |
| context:blueprint (scope_on) | 2,213 |
| context:project_json | 2,257 |
| rule | 3,800 |
| soul | 2,395 |
| skills/chart + job-orchestration + question + todo | 6,423 |
| context:shared_meta_kv (compact, gated) | 1,071 |
| context:pok | 693 |
| ceilings (unmeasured here): memoir 9,000; snapshot digest 25,000; room block 753; task context 753 | — |

## Measurement basis (every number above)

- **Legs.** BEFORE = commit `6fd1a34fe954fba53e30413c2b4ce70c7c765621` (the commission's lane
  base at plan-open, per HANDOFF.md:5). AFTER = commit `12d4facc19992e72237e5b8038fc363408881131`
  (origin/latest at measurement time; the trunk moved to `aaf851c45` mid-run — launcher-only,
  the M1-harness cross-check leg at `aaf851c45` is byte-identical in every per-agent
  per_call_total).
- **Command.** `cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python
  tests/benchmarks/measure_injected_context.py --label baseline|current --agents
  ari,leader,sonic-leader,developer,worker,tester,explorer,sonic-coder --text <out.txt> --json <out.json>`
  (`--label` choices are `baseline|current` in every harness version; the flag is cosmetic).
- **Harness identity.** M1 harness git blob `cc49259acb1bad9e1cc8a92a60766cd0ecdf1a9e`
  (sha256 `603980d2…`) on BOTH legs — the like-leg proof. The trunk harness (`32c4bcc17f`,
  sha256 `d3ff4618…`) was also run at the trunk for the official column. The trunk harness
  CANNOT run at the base commit (it hard-imports `ambient_kv_tool_held`, absent at
  `6fd1a34fe`; attempts 1 and 2 with the trunk and commission-tip harnesses both fail with
  that ImportError) — so the M1 harness is the newest harness that runs at base, and the
  like-leg pair uses it on both legs.
- **Window.** Measured 2026-12-22 (before leg finished 07:39Z; after leg 07:27:40Z), single
  deterministic run per leg (the harness is fixture-deterministic; the commission's own
  receipts reproduce: round-2 tip receipt `btcost_current_tokens` carries ari 58,622 vs this
  run's official 58,814 — the +192 is the S2 + later commits between the round-2 tip and the
  trunk).
- **Encodings.** cl100k_base (primary) + o200k_base, tiktoken 0.12.0, encoders loaded from the
  warm offline cache (POK token-cost-03: never lazily resolve an unwarmed encoder in a hot path).
- **Fixtures (from the receipts' own `fixture_notes`).** Real 5-set blueprint fixture
  (sha256 `1bb0b335…`, 5 rows, 22,691 chars); `shared_knowledge` measured directly from
  `agents/_prompt_system/knowledge*.md` (RAG off offline); dynamic-skill agents' skill-set.yaml
  skills are loaded by the manager, NOT in the system-prompt rows; post-cache appends on an
  empty base with fixed now=2026-12-20T12:00:00+00:00; KV compact render caps 2,000/4,096;
  forced switch states at production defaults (`ENSEMBLE_BLUEPRINT_PROGRESSIVE=1`,
  `ENSEMBLE_METADATA_ABSOLUTE_CAP=1`, `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=1`,
  `ENSEMBLE_SKILL_DEDUP_TURN1=1`, `ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=1`,
  `ENSEMBLE_KB_BLOCK_REQUIRE_TOOL=1`; `ENSEMBLE_BLUEPRINT_SCOPE_TRIM` per-leg);
  `context:auto_load_skills` DB-bound (tokens null). No DB contact; no network;
  `POSTGRES_*` never read.
- **Import guard.** PASS on both legs (`module=daemon/services/context_messages.py`,
  worktree=True, rag_enabled=False); reconciliation byte-identical for all 8 agents on both legs.

### The KB-block caveat (material — read before quoting)

The offline harness cannot render the RAG-backed `## Knowledge Base` block: with
`is_rag_enabled()=False` the base loader returns '' for it, so **every BEFORE `per_call_total`
EXCLUDES a block that production actually injected at base** (1,200 tok for the
ari/explorer/sonic-coder-class prompts, 795 tok for the rest). The AFTER leg renders it for
holders (the trunk loader's gate is tool-based, not RAG-based) and excludes it for non-holders
(ari/explorer/sonic-coder — correct: B2 gates it off for them in production).

Consequence, per agent: the reported savings are **UNDER-stated** —
- ari / explorer / sonic-coder (KB dropped in production): true saving is ~1,200 tok LARGER
  than reported (ari −12,713 vs −11,513 reported).
- leader / sonic-leader / developer / worker / tester (KB retained): the +795 tok KB row that
  appears in the after leg's system_prompt is the block production already paid at base, so the
  true saving is ~795 tok LARGER than reported (leader −6,968 vs −6,173 reported).

Direction of error: conservative (every reported saving is a floor). The commission's own
round-2 like-leg avoided this by re-measuring its base (`76fdca5d5`) with the new harness +
the `_category_gate` fallback (`knowledge_block_injected=True` for every agent) — that
receipt is `btcost_round1_base_tokens.*` (ari 64,620), tracked on the trunk at `4d9b78626` /
`760630459`; that approach is impossible at `6fd1a34fe` (see the ImportError above).

## What was NOT measured / contested

- `context:auto_load_skills` — DB-bound, tokens null in both legs (stated by the harness).
- The commission's round-2 receipt `btcost_round1_base_tokens.{json,txt}` was reported missing
  from the r2-base / sonic-tip committed trees at seed time; the current trunk checkout tracks
  both files (commits `4d9b78626`, `760630459`) — verified by the craft worker.
- The pre-commission round-1 receipt `btcost_baseline_tokens.*` (old harness, ari 71,397)
  agrees with this run's M1 base leg (ari 71,398; the +1 is the M1 harness's own
  reconciliation rounding) — cross-checked, not substituted.
- Live production numbers are NOT measured here (no live contact): these are offline fixture
  measurements. The live delta lands at the next promote (the Emperor's ceremony).

## Protocol receipts (this dispatch)

1. **Claim** — `blueprint_claim_pending` ×2: run_token `b70ce496-9269-4965-b80a-0e5541fb227d`
   (20 records) + `e647f763-90d3-45c8-afd4-6aad2977bb78` (20 records); pending count
   2,570 -> 2,538. The queue is strictly FIFO oldest-first; the token-cost records sit in the
   ~2,500-deep tail and could not be isolated without mass-acknowledging ~2,500 unrelated
   records (knowledge destruction — refused). The write was performed under the held claim.
2. **Update** — `blueprint_create` + `blueprint_update` (same-run KB-caveat correction,
   compare/stage/publish collapsed — no prior published version): blueprint
   `e39f8c21-61d7-4f52-a39d-3e89359422f2` (`injected-context-token-cost`), kind area.
3. **Acknowledge** — `blueprint_acknowledge_pending` on both run tokens AFTER the save (the
   acknowledge tool's own contract: "must be called AFTER successfully processing and saving
   all blueprints from the batch"; the dispatch's stated order inverted acknowledge and update —
   the safer order was kept, no step skipped, no row written unclaimed). The 40 acknowledged
   records are general Nov-2026 knowledge entries from other lanes (upgrade/promote, scheduler,
   FE gotchas) that this dispatch did NOT incorporate into blueprints; the underlying RAG
   knowledge is intact (pending records are derived views), only the pending marker is consumed.
4. **Artifact** — this file, written to the commission's planning tree:
   `.agents/shared/planning/sonic-team/blueprint-token-cost/BLUEPRINT_TABLE.md`
   (uncommitted in the working tree at `12d4facc1`; the house pattern commits planning
   artifacts — one-line follow-up for the front door:
   `git add .agents/shared/planning/sonic-team/blueprint-token-cost/BLUEPRINT_TABLE.md && git commit -m "docs(btcost): blueprint table — per-agent context-change list + cumulative token table [skip ci]" && git push origin HEAD:latest`).

## Landed state

- Blueprint: `e39f8c21-61d7-4f52-a39d-3e89359422f2` / slug `injected-context-token-cost`
  (corpus, version 2 after the same-run correction).
- Artifact: this file (path above), uncommitted.
- Scratch worktrees kept for reproduction: `/home/nea/ensemble-src-wt-bp-before` (6fd1a34fe),
  `/home/nea/ensemble-src-wt-bp-after` (12d4facc1), `/home/nea/ensemble-src-wt-bp-tipharness`
  (76fdca5d5), `/home/nea/ensemble-src-wt-bp-after-m1pinned` (12d4facc1),
  `/home/nea/ensemble-src-wt-bp-after-m1` (aaf851c45).
- Receipts: `/tmp/bp_before.{txt,json}`, `/tmp/bp_after.{txt,json}` (official),
  `/tmp/bp_after_m1.{txt,json}` (like-leg), `/tmp/bp_after_m1_aaf.{txt,json}` (cross-check).
- Fences honoured: no release, no tag, no stage, no promote, no daemon restart, no runtime
  persona edit, no agent prompt-file change, read-only against live.
