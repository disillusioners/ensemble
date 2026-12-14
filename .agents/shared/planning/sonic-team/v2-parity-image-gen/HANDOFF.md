# HANDOFF-v2 — v2-parity-image-gen

HANDOFF_PATH = .agents/shared/planning/sonic-team/v2-parity-image-gen/HANDOFF.md
Commission: v2/base parity sync — developer twins (write tools + image-gen + line 42) + reviewer[v2] (image-gen) + sonic ABANDON clause.
Authority: Emperor decision 2026-12-14 ("B, grant the tool, no harm"), via Ari front door; the consolidation overrides arrived as task context.
Base: `origin/latest e957d1c7e9d6da3737fd183f145cd420cb7743a3` · Integration branch: `sonic/v2-parity-image-gen` · Module tip: `ec8234f5f` · Branch tip after merge+docs+pin: `4017a71d1` · Review-fix commit: `a73bc0010` · Release: **NONE** (no stage/tag/promote/restart per the commission's fence).
Complexity verdict (integrator, plan-open): **MEDIUM — proceed**.

## Files touched across modules

One module (no split — one worktree was mandated and the pins/baseline depend on every content edit); the coder committed directly on the feature branch:

| File | Change |
|---|---|
| `agents/developer/meta.json` | +1/−1 — `allow` inserts `"image-gen"` immediately after `"image"`; `deny` `["edit_file","write_file"]` → `[]`. Nothing else moves (allow order, `filesystem`, `recursion_limit_multiplier: 7` untouched). |
| `agents/developer/rule.md` | Cardinal 1, the Direct Tool Discipline heading, #14 and #15 reframed to the bounded direct-use discipline (dispatch-first preserved; commits → worker + `git-commit`, merge/Close Gate → leader→giter). |
| `agents/developer/soul.md` | L7 / Core Rule / L19 reframed: "orchestrator, not a bulk coder" + bounded direct edits. |
| `agents/developer/tools_note.md` | Heading L17, L21, the allow/deny table, L9 and delegation row L43 reframed; gains the `## Image Generation — generate_image` section (v2 canonical). |
| `agents/developer/workflow.md` | L5 reframed; L47 (`git` read-only) kept TRUE. |
| `agents/developer[v2]/{rule.md,soul.md,tools_note.md,workflow.md}` | Same edits (byte-identical twins). `meta.json` UNCHANGED — already in the target state (image-gen + `deny: []`). |
| `agents/reviewer[v2]/meta.json` | +1/−1 — `allow` inserts `"image-gen"` after `"image"`. |
| `agents/reviewer[v2]/tools_note.md` | `:= agents/reviewer/tools_note.md` (byte-identical; gains the Image Generation section). |
| `agents/sonic-developer/rule.md` | +ABANDON paragraph (verbatim) immediately after the CLOSE sentence (L66 paragraph). |
| `agents/sonic-developer/workflow.md` | +the same ABANDON paragraph in the Close Gate section — after the `wt-refuse:` line (:117), before the VERBS line (guards → refusals → ABANDON → verbs → receipt). |
| `agents/sonic-leader/rule.md` | +DONE-requires-`wt-stray:` sentence (verbatim) inside rule 7, right after "...one re-dispatch, then an open item).". |
| `agents/sonic-leader/workflow.md` | +`wt-stray:` DONE requirement in the RELEASE-lane paragraph. |
| `agents/.prompt-artifacts.sha256` | Regenerated: 217 rows, exactly 13 moved (the 13 edited prompt artifacts); `--check --tree .` exit 0. |
| `tests/test_chart_image_delivery_e2e.py` | `SEALED_SHA_BASELINES` re-pins: `agents/developer/rule.md` → 7b3fe31f…, `agents/developer[v2]/tools_note.md` → 31557356…, each with a dated comment naming the authorization + the prior value. |
| `tests/unit/tools/test_ephemeral_bash_tripwire.py` | `DESIGN_BASH_ONLY` 12 → 11 (drops `"developer"`); `test_exactly_12_bash_only_writers` → `test_exactly_11_bash_only_writers`; dated re-pin comments. Assertion body unchanged (exact equality). |
| `tests/unit/test_developer_recursion_multiplier.py` | Pin **STRENGTHENED**: `test_the_two_metas_differ_only_in_tools_allow` → `test_the_two_metas_are_identical` (`base == v2` exact meta equality, image-gen adjacency, `deny == []`). |
| `tests/unit/tools/test_image_gen_tool.py` | `CONSUMER_AGENTS` 6 → 8 (`ari, leader, developer, developer[v2], reviewer, reviewer[v2], tester, worker`), dated comment. |
| `.agents/shared/planning/sonic-team/v2-parity-image-gen/{HANDOFF.md,WORKTREE-CLEANUP-AUDIT.md}` | This document + the report-only cleanup audit (docs commit). |

## What changed

- **Developer twins consolidated byte-identical** on all five artifacts (`cmp` 5/5 each). Both metas carry `image-gen` adjacent to `image` and `deny: []`; both prompts describe a **bounded direct-use discipline**: direct `edit_file`/`write_file` for SMALL, BOUNDED tasks, docs and handover; multi-file/architectural work and ALL git operations stay delegated (commits → worker + `git-commit`; branch/PR lifecycle + Close Gate → leader → giter, the base L42 line preserved verbatim). Git-diff-only "read-only" statements were left TRUE.
- **Reviewer twins fully byte-identical**: reviewer[v2] gains `image-gen` and the base's tools_note.
- **Sonic team gains the ABANDON = REPORT-ONLY clause** at four sites: any CLOSE-CANDIDATE that cannot be closed is reported as a `wt-stray: path=<path> tip=<sha8> branch=<branch|none> reason=<guard|dead-lane|occupied>` line for the worktree-reclaim lane; <48 h or census-row strays are REPORTED, not removable; never removed from reconcile; DONE requires the CLOSE receipt per tree AND a `wt-stray:` line for every tree the lane could not close.
- **Pins/baseline** as in the table; the developer-recursion twin pin is now exact-identity (stronger, not weakened).

### Post-change parity table (all five pairs; twins byte-identical — `diff -rq` on each whole pair dir is EMPTY, which also covers `skill-set.yaml` + `skills-template/**`)

| pair | meta.json | rule.md | soul.md | workflow.md | tools_note.md |
|---|---|---|---|---|---|
| approver | ab3295e08b31c3e361010dfa28488343722371fddcf43aa7fb0b949c289aa4d9 | d1b53a60946e8a567c60eef7c3e44f50bfe3703e8153b523acfc937ef743dd59 | 6ae5211f95a6c6f3b4f78bbb7ba19d710b65823aa723c91b2625f672acee582c | 6ecf1349115399e3c0dcb1d67eda00e45a190e4ca1092e010b040ac2bb59c0e6 | a71665b7c91eff2e4ade1698c0be8e84ea27f6847d4650175a482e7ad3431604 |
| developer | 816d1295dd6b38ef0582fe7c1a2a25f0edbcfbf62f5d63d0a5a9f3ab55dcdb23 | 7b3fe31f011b53891b6aca4f08f41fbc2e8b49ee9f88422d189e4d1864e253a9 | ab08d1efc34c0132e21468400f9fe5337c5ada02f6edaab634ed9314492c5b6a | f9bbca0195f734e877dec68f483b05c84ecc4e8a7e431641a8e955e20918733a | 09a8888b00aea125e21f67d063941367455f401d3556957f987555a3e81609de |
| planner | 840e53ffb3c89b46583c3c98ac5d2a44097656747cb643363a9240105e490bec | 1d9da74ef66bf83b84170b8a0da340e760859e9131d5f95c2926d1b6c818d1ed | 8de1543576964686c671491d8e2ef7bec4a767b6f9acca4d49d93b5c8905b5ce | 282b8187963980e388d883716aa16ecdff438df43fcd4fc4cba30e968af913d5 | 113547dcd535656316802ef8b066c6134ea09c36f0caec4f79fc21a1ecb3b31f |
| reviewer | 28f4ea9c536690cee92a1431e0cd6560b2618207bac608ce6b6f66480d4d1f39 | 9bfc10b09cd23ea4ab5c74c0c3daeeb86cab9217cb51f9f1d854c52283b7b308 | 8be2eca0fa67474e1c92ac94aeadc8d4acea545b9335d65edc4db1173ffa57d7 | 3038efbfce3535c79196265c761d5749311ac4bb8dbf24edf2f16cd6071abdc7 | 167f4b90e182ea46c6ca9e165438b9bd7c32f46de75d7a005c593261738a8b6f |
| tidier | b00ffdbe359b25526bf65ea1995e443cbd459610ee69df6ca3ce3a94feb22e43 | 26ad5cadd0bd41d7cae684cace5dcbc91b6587e6d71cb10fa5c9ee2c6396fd37 | b75544ea520d89726193bd377b22de432b345cf1e618b9c4647f6881966ce5e6 | 199ac647113d4654541fff0ea4b84f8cbc660eabb222acb4f83879c6fe83ced9 | 83a0ab012c955a0a5c0193d69ec1a03cd835b2c793cfc36d442c3b56314a0926 |

`meta.json` is not a versioned prompt artifact (never hashed); its value above is the file sha256 (both twins equal in every pair). The four prompt-artifact columns are the post-change `agents/.prompt-artifacts.sha256` values (twins share one hash per artifact).

## What is UNTESTED

- **Runtime daemon behaviour after the meta/prompt change**: no restart/stage/build per the fence. Agent prompt artifacts are DB-versioned — file edits are the source of record and take effect through the versioning/promote lane, not at runtime. The grants are verified STATICALLY (meta.json + resolver/filter pins + the 217-row baseline), never live.
- **A live `generate_image` call as developer / reviewer[v2]**: not exercised.
- **Live `tools.allow` resolution**: the running daemon reads `releases/v0.32.72/agents`; nothing has booted the edited tree.
- The four sonic clause sites were byte-compared to the commissioned texts (all verbatim), but no runtime exercise of the abandon path exists (prompt guidance only).
- The two non-targeted suites (`test_prompt_section_reference_integrity` + `test_coder_developer_migration`): re-measured by the integrator on a `git archive` copy of base — 22 failed / 1930 passed with an **IDENTICAL failure node set** base vs tip; individual failure root causes were NOT investigated (outside this commission).

## Known risks

- **`explain_image` documentation — RESOLVED in the review-fix commit (`a73bc0010`).** The earlier authorized copy had dropped the base paragraph from both twins; the front-door addendum authorized restoration, and both twins now carry the `explain_image` paragraph VERBATIM from `529dd56df` PLUS the Image Generation section, byte-identically (line-level `cmp` vs the base blob OK).
- **Clause-placement note (disclosed by the coder, accepted):** in `agents/sonic-developer/workflow.md` the ABANDON paragraph sits immediately after the `:117` refusal line and BEFORE the VERBS line (guards → refusals → ABANDON → verbs → receipt) per the literal site anchor; coherent (failure routing adjacent to refusals).
- **Node-ID churn**: `test_exactly_12_bash_only_writers` → `test_exactly_11_bash_only_writers`; `test_the_two_metas_differ_only_in_tools_allow` → `test_the_two_metas_are_identical`. Evidence packs citing the old IDs must be updated.
- `daemon/tools/_tool_registry.py:1614` stale "6 consumer agents" comment — FIXED in `a73bc0010` (comment-only: now the 8 consumers incl. `developer` + `reviewer[v2]`; no taxonomy/behaviour change).
- The meta/allow changes are INERT until the prompt/version lane adopts them (same property as the earlier developer[v2] grant d8a00955e).
- Process: the first coder wedged on a tool call (no process, no edits) and was terminated/replaced; the replacement did all the work. Anomalies filed: 0c6756be (RAM saturation), c329e92d (tool-layer wedge).

## How to verify

On the pushed tree (`origin/latest` after the land):

```sh
git fetch origin latest && git merge-base --is-ancestor <tip> origin/latest && echo MERGED
for p in approver developer planner reviewer tidier; do diff -rq agents/$p agents/$p[v2] && echo "$p TREE-IDENTICAL"; done
for f in meta.json rule.md soul.md tools_note.md workflow.md; do cmp agents/developer/$f agents/developer[v2]/$f || echo "DEV $f DIFFERS"; done
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # exit 0, 217 rows
grep -n '"image-gen"' agents/developer/meta.json agents/developer[v2]/meta.json agents/reviewer[v2]/meta.json
grep -n '"deny"' agents/developer/meta.json   # []
python3 -m pytest tests/unit/tools/test_ephemeral_bash_tripwire.py -q                 # green (11-roster)
python3 -m pytest tests/test_chart_image_delivery_e2e.py::TestPhaseDDoesNotModifySealedArtifacts -q  # RED with EXACTLY the 4 pre-existing mismatches
```

Targeted leg (env scrub + `PYTHONPATH=$PWD`, from the tree root): the 5 files → **5 failed / 90 passed / 4 deselected** (same 5 as base). Extra pin files (`test_developer_recursion_multiplier.py`, `test_image_gen_tool.py`) → green.

## Bash-raises used

none — no command exceeded the 600 s default (longest legs: two ~18 s pytest runs, the worktree add, the base-tree `git archive` extraction).

### Composition update (post-merge — origin/latest moved mid-flight)

`origin/latest` advanced from the base `e957d1c7e` to `529dd56df` while this lane worked (upstream devv2-write-grant B1/F6 follow-up). Per FINALIZE the branch was merged onto it — `merge --no-ff` `6f7dc38fc`, **zero conflicts** (disjoint files) — and the gates I ran were re-run on the merged tip: baseline `--check` OK (217), all five pairs tree-identical, the targeted set still the same 5 pre-existing reds, extras green — but that set did NOT include `test_tool_usage_digest_registration.py` / `test_anomaly_report_duty_prompts.py`, which is exactly how review reds 1+2 slipped (Composition update 2 adds them to the gate set, green). The upstream landing also added `tests/unit/tools/test_developer_v2_write_grant_pin.py`, whose base leg pinned the old deny DIVERGENCE — superseded by this commission's grant to both twins, so it was legitimately re-pinned (`4017a71d1`: `test_base_developer_keeps_deny` → `test_base_developer_deny_is_empty`; docstring records the divergence CLOSED and agents-01 holding fully again; the three v2 legs unchanged — never weakened).
Additional flag: `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` (regenerated by the upstream lane for the v2 grant) reflects the PRE-change metas for our fields; it is outside this commission's authorized set and the stage-time payload regenerates from `agents/`, so it is left untouched (report-only).

### Composition update 2 (review-fix cycle — RE-DISPATCH #1, max-1)

Review on `529dd56df..b155a733e`: `REVIEW: NEEDS-REVISION` (reviewer `03b09fc9`) — two deterministic net-new reds, both FIXED in `a73bc0010` (+ this docs refresh):
1. **Derived artifact not regenerated** — `allowlists.json` carried the pre-change rows (developer without `image-gen`, deny `["edit_file","write_file"]`; reviewer[v2] without `image-gen`). FIX: regenerated with the generator as the source of truth (`scripts/gen_tool_usage_allowlists.py --agents-dir agents/ --out …`, VENV python — the gate runs it with pytest's `sys.executable`), 55 agents, never hand-edited; `--verify` rc=0 pre- and post-commit. `test_committed_bundle_equals_generator_output` PASSES (by name).
2. **Second seal-map consumer missed** — the duty-prompts test kept `agents/developer[v2]/tools_note.md` in `SEAL_UNTOUCHED_BASE_VALUES`. FIX: moved to `SEAL_REPINNED_BASE_VALUES`, base value `62882063…` preserved, exactly one set, the NEW FINAL tools_note sha `09a8888b…` pinned in `SEALED_SHA_BASELINES` (NOT the superseded `31557356…`). `test_the_untouched_rows_keep_their_base_values` PASSES (by name).
3. **Front-door content fixes (same class)** — (a) `explain_image` paragraph restored in BOTH twins verbatim from `529dd56df` alongside the Image Generation section; (b) `skills-template/dev-strategy.md:13,15` AND `workflow.md:134,271` flat "never write / always dispatch" claims rewritten to the granted shape (bounded direct edits for SMALL, BOUNDED docs/handover; multi-file/architectural dispatched; commits→worker+`git-commit`, push/merge/Close Gate→leader→giter), twins identical, still-true git/diff statements intact; (c) `_tool_registry.py:1614` comment-only 6→8 consumers.
4. **Consumer sweep** — repo-wide grep on the pinned values/names; dispositions: seal row re-pinned to the final sha; duty row moved; `test_image_gen_tool.py` docstring 6/6→8/8 (edited; runtime packs unaffected); roster/consumer constants already 11/8 (unchanged). Flagged NOT edited: `.agents/shared/planning/sonic-team/devv2-write-grant/HANDOFF.md` still quotes the superseded `31557356…` (another lane's doc).

**Honest gate status (integrator-measured on `a73bc0010`; base leg run WITH git history at `b155a733e`):** 9-file review gate set — base: **5 failed / 269 passed / 4 deselected**; fixed tip: **3 failed / 271 passed / 4 deselected**; **net-new = NONE**; RESOLVED = exactly the two reviewed reds. The 3 remaining failures are the 4 PRE-EXISTING stale seal rows (`daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`) seen through three lenses (Phase-D node; duty `test_every_sealed_row_matches_the_real_bytes`; anomaly `test_the_seal_map_is_zero_stale`) — untouched, out of scope. Baseline `--check`: OK, 217 rows, exactly 4 moved (twins tools_note → `09a8888b`, twins workflow → `f9bbca01`). Targeted 5-file leg at the fixed tip: the same 5 pre-existing reds, net-new 0.

**Remaining open items:** the 4 pre-existing seal rows above (out of scope); the devv2-write-grant HANDOFF's stale sha quote (other lane); POK `agents-02` now stale (front door supersedes after landing). No stage/tag/promote/restart was run.

## Complexity self-assessment

**MEDIUM** (integrator's verdict at plan-open, unchanged). One module; no architectural depth; acceptance mechanical (byte-identity `cmp`, baseline `--check`, exact rosters, net-new 0). The judgment-heavy part was the authored prompt reframing across four artifacts × two twins plus the four sonic clause sites; the multi-file pin coupling (seal + baseline + two rosters) made one careful owner the right shape. The coder's own report assessed "low"; I keep MEDIUM at commission level. No handover was raised.
