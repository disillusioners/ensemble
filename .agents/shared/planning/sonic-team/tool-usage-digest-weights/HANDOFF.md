# SONIC HANDOFF — tool-usage-digest-weights

HANDOFF_PATH      = .agents/shared/planning/sonic-team/tool-usage-digest-weights/HANDOFF.md
ABSOLUTE          = /Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-tool-usage-digest-weights/.agents/shared/planning/sonic-team/tool-usage-digest-weights/HANDOFF.md
BASE              = 8990fffde3db0cda96302e9b3ea10e87de84b6c3   (freshly fetched origin/latest — NOT the stale local `latest`)
BRANCH            = feature/tool-usage-digest-weights   (throwaway; branch-only push)
CODE TIP          = 988e1a8a24fed86e64a01a438e56b068dd71b78a   (both module merges; 098fca578 = merge 1/disclose, 988e1a8a2 = merge 2/derive)
BRANCH HEAD       = one commit above CODE TIP — this handoff commit. `git rev-parse HEAD` on
                    feature/tool-usage-digest-weights is authoritative; the only commit above the code
                    tip is this documentation commit (HANDOFF.md alone).
MODULES           = weights-derive (slot 1) · weights-disclose (slot 2)
MERGE ORDER USED  = disclose → derive. Declared slots were 1=derive, 2=disclose; the integrator
                    inverted them because the derive branch's schema-2 artifact is misread by the
                    BASE flat reader (see Known risks #1). File sets are disjoint; either order merges clean.
COMMISSION CYCLE  = TRIMMED: merge → push branch → Close Gate. NO merge to latest, NO tag, NO stage,
                    NO deploy, NO daemon restart, NO schedule change.

## Files touched across modules

**weights-derive** (scripts + committed data + docs; no source, no tests)
- `scripts/gen_tool_usage_weights.py` — NEW · the derivation producer
- `.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json` — REPLACED `{}` with the populated schema-2 artifact
- `.agents/shared/planning/tool-usage-metrics-p1/weight-derivation.md` — NEW · method doc (+ 230 derivation + activation path)
- `.agents/shared/planning/tool-usage-metrics-p1/proof/real-project-fixture.json` — NEW · frozen real-ledger fixture
- `.agents/shared/planning/tool-usage-metrics-p1/proof/weights-table.md` — NEW · per-tool weight table + rank movers
- `.agents/shared/planning/tool-usage-metrics-p1/proof/before-after.md` — NEW · BEFORE/AFTER digest excerpt

**weights-disclose** (digest source + tests + pack registry + proof)
- `daemon/services/tool_usage_digest.py` — EDIT · schema-2 + legacy reader, distinct states, membership classification, truthful disclosure
- `scripts/tool_usage_weight_proof.py` — NEW · proof driver (`--artifact-dir/--ledger-fixture/--out`)
- `tests/unit/services/test_tool_usage_digest_weights.py` — NEW · 14 nodes
- `tests/unit/services/test_tool_usage_digest_determinism.py` — EDIT · disclosure string pins + hermetic artifact fixture
- `test/packs/tool_usage_pins_unit_test.sh` — EDIT · new file registered, census re-stamped
- `.agents/tester/PACKS.md` — EDIT · new file registered in the shared pack registry
- `.agents/shared/planning/tool-usage-metrics-p1/proof/negative-control.md` — NEW · negative-control + positive-leg excerpt

NOT touched (deliberately): `scripts/upgrade/stage.sh` (payload seam unchanged), any schedule/seeder row,
`daemon/tools/_schema_registry.py`, `daemon/tools/instance.py`, the live install.
(2026-12-13 pre-merge hardening: stage.sh gained a COMMENT-ONLY note that the stage-time drift report covers allow-lists only — see HANDOFF-hardening.md; no behaviour change)

## What changed

**The artifact is populated, deterministically.** `<planning>/tool-usage-metrics-p1/tool-weights.json` goes from
`{}` to a schema-2 object: `schema_version`, `method`, `tokenizer`, `formula`, `fallback_weight`,
`fallback_derivation`, `generated_at`, `source_tree`, `weights`, `unweighable`. Measured: **283 per-tool weights,
189 distinct values, range 32..1478, mean 197.94**, vocabulary coverage **283/283**.

- Derivation form is the frozen house fc9 form: `estimate_tokens(json.dumps(convert_to_openai_tool(t), sort_keys=True, separators=(',',':')))`,
  tokenizer `tiktoken cl100k_base` via `daemon/loader.py::estimate_tokens`, payload from the house seam
  `daemon/tools/_schema_registry.py::openai_tool_payloads` (the exact provider bytes).
- Surface enumeration: `create_instance_tools` builds every category's tools and applies
  `_apply_tool_filter` as a module-global at `instance.py:8024`, so patching that global to identity yields the
  FULL unfiltered surface in ONE build (0.7 s). The stock `_InertManager` dies at `daemon/tools/pok.py:1337`
  (`int(active_cap)`), so the script supplies a numeric stand-in. The remaining 6 names build through their own
  factories: `agent_create, agent_delete, agent_list, agent_modify, agent_read, ask_questions`.
- Independent cross-checks: `plane_sync_project` measures **65**, reproducing the fc9 single-tool baseline;
  `skill_resolve_ab` measures **exactly 230** (see Known risks #8).
- Reproducible: with pinned `--generated-at` and the full `--tree-commit`, regeneration is **byte-identical**
  (`cmp` rc=0). `--verify` compares the SEMANTIC payload only and reports `OK — the committed artifact matches
  the fresh derivation`; on DRIFT `--verify` exits NON-ZERO (per its contract); a structural fault exits 2.
- `unweighable` carries **2 family markers**, not tool names, because their members are not statically
  enumerable: `mcp_<server>_<tool>` (the MCP server list is call-time DB/config state) and `plane_*` (the
  `DYNAMIC_TOOL_PREFIXES` sweep). Both entries state explicitly that static registry tools sharing the
  prefix — `mcp_rpc_command` (108), `mcp_rpc_connect` (109), `mcp_rpc_disconnect` (49), `mcp_rpc_list_machine` (49), `mcp_set_env` (237) — and `plane_sync_project` (65) — carry measured weights.

**The disclosure now tells the truth.** `daemon/services/tool_usage_digest.py`:
- Reader accepts **schema-2 AND the legacy flat map**, with DISTINCT states `absent / unreadable / malformed /
  empty / ok` and a NAMED rejection reason for an unknown schema (the `allowlist_source()` house pattern).
- **Miscount defect fixed**: measured-vs-fallback is decided by MEMBERSHIP in the artifact, never by comparing a
  rendered value to 230. A tool whose real weight IS 230 is MEASURED (renders 230, labelled measured); a tool
  absent from the artifact is on the fallback. The rendered `Weight` column semantics are unchanged.
- New facts surfaced by `rollup()`: `weight_state`, `weight_state_reason`, `weight_schema_version`,
  `weights_loaded`, `unweighable_tools`, `weight_fallback_tools`.
- LOADED disclosure carries `weights loaded: N tools` (the ARTIFACT's count) and **NAMES** the fallback tools per
  section, so nothing silently inherits 230. DEGRADED variants (EMPTY/ABSENT/UNREADABLE/MALFORMED) keep the old
  three lines byte-identical for EMPTY and add a loud `⚠️ Weight artifact state: … — the ranking below is
  frequency-only, NOT a cost ranking.`
- R8 — the digest's own disclosure now carries the truth about what the weight IS (CORE + EXAMPLE), so a
  reader cannot mistake the Score column for a runtime cost: CORE: "The weight is the tool's PROMPT-SCHEMA
  SIZE in tokens — the size of the JSON schema bytes the provider receives — NOT execution cost. Score = schema
  weight × calls is a schema-exposure ranking, not a runtime cost ranking." EXAMPLE: "spawn_instance (1365)
  outranks read_file (88) regardless of what either tool costs to run." The same two sentences now live in the
  LOADED disclosure (appended at its end), the new WEIGHT_HEADING, the derivation doc, and this handoff.

**Proof, on the real ledger (project `d571bf94-fa7c-428e-bc4c-823e339ea018`, 210 fixture rows, 67 tools, 6021 calls).**
BEFORE (artifact removed; `allowlists.json` retained so the allow-list column stays intact):
`bash 230/3311, read_file 230/519, edit_file 230/489, write_file 230/193, todo_list_update 230/177` — every
Weight constant, ranking = pure call count.
AFTER (populated artifact): `bash 200/3311, edit_file 403/489, pok_upsert 1094/128, spawn_instance 1365/68,
send_message 363/150, read_file 88/519, proc_run 312/89, shared_meta_kv 459/46, pok_query 359/56, write_file
89/193` — Weight is non-constant and **61 of 67 rows move**: `spawn_instance` #12→#4, `pok_upsert` #7→#3,
`proc_run` #10→#7, `read_file` #2→#6, `write_file` #4→#10, `todo_list_update` #5→#11, `todo_graph_update`
#8→#13, `list_directory` #9→#16, `proc_logs` #11→#14.
AFTER disclosure: `carries measured weights for 57 of 67 rendered rows in this project section; 10 rows use the
230-token average fallback` + `weights loaded: 283 tools` + the 10 fallback tools NAMED (`mcp_context7_*` ×2,
`plane_*` ×8).
NEGATIVE CONTROL: artifact absent → every Weight 230, heading is the fallback variant, and the disclosure says
`is ABSENT — no artifact was found, so no tool can be weighed.` / `⚠️ … the ranking below is frequency-only, NOT a
cost ranking.` The fallback path is live code, not dead code.

## What is UNTESTED

1. **No pytest covers `scripts/gen_tool_usage_weights.py`.** No test file was assigned to that module. Its
   evidence is behavioural only: `--verify` OK, byte-identical regeneration under pinned stamps, a 283-vs-283
   cross-check against an independent whole-list computation (0 differences), `plane_sync_project`=65 against the
   fc9 baseline, and a fail-closed completeness gate. **This is the single largest review gap.**
2. **PostgreSQL dialect of the digest was never exercised** — 51 skipped nodes in the registered pack (14 in the
   two digest files) are dev-fenced PG legs; the worktree carries no complete `POSTGRES_*` fence. Unchanged from
   base. All claim-bearing proof above is the SQLite leg.
3. **No frozen-mode run.** The digest was never executed as the frozen binary, so
   `_artifact_dir()`'s frozen branch (`Path(sys.executable).parent/tool-usage-artifacts`) and the staged payload
   were never read by a real daemon. Zero daemons were booted, zero restarts.
4. **`write_digest()` coverage is split.** The modules' own proof run never called `write_digest()` — it used
   `rollup()` + `render_markdown()` only. The committed suite DOES exercise the write path
   (`tests/unit/tools/test_tool_usage_digest_registration.py` — the write lands under the digest root;
   `tests/unit/services/test_tool_usage_digest_determinism.py::test_file_write_is_byte_identical_modulo_generated_at`).
   What remains uncovered is `write_digest()` against the REAL committed artifact (the suite uses hermetic
   fixtures); `ENSEMBLE_TOOL_USAGE_DIGEST_ROOT` was never set to the real planning dir in any run.
5. **The payload pack cannot go green on this host.** `test/packs/tool_usage_artifacts_payload_unit_test.sh` is
   **ENVIRONMENTALLY RED on macOS, base-identical**: 66 passed / 21 failed at BOTH the merged tip and base
   `8990fffde`, with a byte-identical failure set apart from mktemp directory names. All 21 are path/manifest
   plumbing (`/tmp` → `/private/tmp` resolution; manifest key declarations). Its two assertions that DO concern
   this artifact — "the payload carries EXACTLY allowlists.json + tool-weights.json" and "the staged
   tool-weights.json is byte-identical to the committed one" — are absent from the failure list, i.e. they PASSED.
   Adjudicated with a throwaway base worktree, not inferred.
6. **The artifact was never re-derived against a daemon's live registry**; it was derived against the worktree
   tree at `8990fffde`, which is what `source_tree` records.
7. **No CI freshness gate for the weights artifact.** `--verify` exists and the drift report in `stage.sh` covers
   allow-lists, but nothing fails a build when a tool schema changes and the committed weights go stale.

## Known risks

1. **MERGE-ORDER HAZARD (measured).** A schema-2 artifact read by the BASE flat `tool_weights()` yields a bogus
   two-entry map `{schema_version, fallback_weight}` — every rendered row still falls back to 230 and the heading
   stays honest, but the disclosure would describe a non-empty artifact. Strictly transient and **never present in
   any pushed ref** (only the final tip is pushed), and eliminated by landing the reader first, which is what was
   done. Recorded so a future cherry-pick that takes ONLY the derive commit knows the hazard exists.
2. **`weights loaded: N tools` is pluralized** (`1 tool` at N=1). A downstream grep for the literal
   `weights loaded: 1 tools` will miss.
3. **Docs drift, not fixed:** `architecture-recommendation-digest-fix.md` §6.1 (and its superseded v1 twin) quote
   the three-line EMPTY disclosure. Still accurate for EMPTY, but they do not describe the new lines. Outside both
   modules' file sets, so untouched.
4. **Census re-stamp:** registries quoting the family as **235** nodes are now stale by design; `PACKS.md` and
   `test/packs/tool_usage_pins_unit_test.sh` are re-stamped to **249 collected** (11 files). Verified on the merged
   tree: **198 passed, 51 skipped, RESULT: PASS**.
5. **`unweighable` holds family markers, not tool names.** A reviewer expecting per-tool names must read
   `weight-derivation.md` §5 / the 16 observed call-time names in the proof.
6. **The weight is a PROMPT-SCHEMA size, not an execution cost — now carried, not residual.** It measures how
   many tokens a tool's schema occupies in every request — so `spawn_instance` (1365) outranks `read_file` (88)
   regardless of what they cost to run. The definition is no longer a residual risk: it is carried by the weight
   artifact (method/formula), the new WEIGHT_HEADING, the LOADED disclosure (appended CORE + EXAMPLE lines),
   the derivation doc, and this handoff. CORE: "The weight is the tool's PROMPT-SCHEMA SIZE in tokens — the size
   of the JSON schema bytes the provider receives — NOT execution cost. Score = schema weight × calls is a
   schema-exposure ranking, not a runtime cost ranking." EXAMPLE: "spawn_instance (1365) outranks read_file (88)
   regardless of what either tool costs to run." 
7. **Derivation is best-effort over the tool surface.** It depends on `create_instance_tools` building against an
   inert manager with `_apply_tool_filter` patched. If a future factory needs real DB/config state at build time,
   that tool silently drops out of `weights` — the completeness gate catches names present in
   `allowlists.json.known_tool_names`, but a brand-new tool absent from BOTH the surface and the vocabulary would
   go unweighed and be named as a fallback row (loud, but not caught at derive time).
8. **`skill_resolve_ab` = exactly 230.** It is the only one of 283 tools whose measured weight equals the fallback
   constant, so it is the standing witness for the membership fix — and the standing trap for any future code that
   reintroduces a value comparison against `FALLBACK_WEIGHT`.
9. **Module 1's first attempt was terminated** after ~30 min stalled on a self-inflicted `find /` (whole-filesystem
   scan). It committed nothing; the replacement landed the module. Reported as anomaly `47b1bbc8`. The stalled
   attempt leaves no trace in the branch, but it is the reason the derivation recipe is now pre-verified in-tree.
10. **Schedule defect left alone by instruction:** the nightly double-fire (two `ari` wakes ~1s apart) is
    `wi-cf627e4d` / `wi-41628ffc`, untouched.

## How to verify

Run from the merged worktree (`/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-tool-usage-digest-weights`).
The worktree has no `.venv`; reuse the main one with `PYTHONPATH` proving the tree (the main venv installs `daemon`
via a path-append `.pth`, so `PYTHONPATH` wins):

```bash
export PY=/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble/.venv/bin/python
PYTHONPATH=$PWD $PY -c "import daemon; print(daemon.__file__)"     # must print a path UNDER this worktree
```

1. **Artifact is populated and reproducible**
   ```bash
   PYTHONPATH=$PWD $PY scripts/gen_tool_usage_weights.py \
     --out .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json --verify
   # expect: "verify: OK — the committed artifact matches the fresh derivation (283 weights, 2 unweighable families)"
   # CONTRACT: `--verify` exits NON-ZERO on DRIFT (do not quote a measured exit number you have not run).
   # regenerate with the committed generated_at + full source_tree → cmp must return 0 (byte-identical)
   ```
2. **Digest unit + regression surface**
   ```bash
   PYTHONPATH=$PWD $PY -m pytest \
     tests/unit/services/test_tool_usage_digest_weights.py \
     tests/unit/services/test_tool_usage_digest_determinism.py -p no:randomly -q
   ```
3. **Registered family pack (the gate that actually runs it)**
   ```bash
   PYTHONPATH=$PWD bash test/packs/tool_usage_pins_unit_test.sh        # expect RESULT: PASS
   ```
4. **Reproduce the BEFORE/AFTER and the negative control** (the proof driver never calls `write_digest()`)
   ```bash
   ART=.agents/shared/planning/tool-usage-metrics-p1
   FIX=$ART/proof/real-project-fixture.json
   # AFTER
   PYTHONPATH=$PWD $PY scripts/tool_usage_weight_proof.py --artifact-dir "$ART" --ledger-fixture "$FIX" --out /tmp/after.md
   # NEGATIVE CONTROL: keep allowlists.json, drop ONLY tool-weights.json (single variable)
   mkdir -p /tmp/negctl && cp $ART/allowlists.json /tmp/negctl/
   PYTHONPATH=$PWD $PY scripts/tool_usage_weight_proof.py --artifact-dir /tmp/negctl --ledger-fixture "$FIX" --out /tmp/before.md
   grep -E 'Weight disclosure|weights loaded|Weight artifact state|Fallback tools' /tmp/after.md /tmp/before.md
   grep -E '^\| (bash|spawn_instance|read_file) ' /tmp/after.md /tmp/before.md     # Weight column: 230 vs measured
   ```
5. **Payload seam** (static check; the pack itself is macOS-red, see UNTESTED #5)
   ```bash
   grep -n 'tool-weights.json' scripts/upgrade/stage.sh      # verbatim cp into releases/<ver>/tool-usage-artifacts/
   ```
6. **The live install was never written**: `/Users/nguyenminhkha/agents-ensemble/releases/v0.32.57/tool-usage-artifacts/tool-weights.json`
   is still a 3-byte `{}` with mtime 2026-12-12 12:38, predating this commission.

## Bash-raises used

**none.** No command exceeded the default 600 s bound; the longest single calls were the pytest runs (~11 s), the
pack runs (~10 s) and one artifact build (~1 s). Client-side `timeout 300/900` wrappers were set on the longer
commands as a guard, not as a rule raise.

## Complexity self-assessment

**medium.** Two bounded, disjoint modules, each inside one sonic-coder turn; no database writes, no schema change,
no deploy, no stage, no tag, no schedule change; the risky surface (enumerating a 277-tool surface and deriving
weights deterministically) was de-risked by pre-verifying the recipe in-tree before re-dispatch. The residual
heaviness is review-side, not change-side: the largest module diff is a 491-line edit to one service file plus a
542-line new test file, and the single genuine coverage gap is the untested derivation script (UNTESTED #1).
No handover was raised and none is suggested by the evidence.

## Activation path (report-only — nothing was deployed)

The artifact is **committed data**, not code, and a repo file alone does not reach the running daemon:

1. `scripts/upgrade/stage.sh:557` copies `.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json`
   **verbatim** into `releases/<ver>/tool-usage-artifacts/tool-weights.json` (the payload carries EXACTLY two
   files; allow-lists are derived at stage time, weights are copied).
2. The digest resolves the artifact dir by `_artifact_dir()`: `ENSEMBLE_TOOL_USAGE_ARTIFACT_DIR` env override →
   (frozen) `Path(sys.executable).parent/"tool-usage-artifacts"` → (source) `<repo>/.agents/shared/planning/tool-usage-metrics-p1`.
3. The live daemon runs `$INSTALL_DIR/launcher.sh`, whose `resolve_binary` prefers
   `$INSTALL_DIR/current/ensemble-prod` (`current` → `releases/v0.32.57`) and falls back to the flat
   `$INSTALL_DIR/ensemble-prod`. The live tree is therefore on the **releases layout**, so the runtime read path is
   `~/agents-ensemble/releases/v0.32.57/tool-usage-artifacts/tool-weights.json` — today a 3-byte `{}`.
   On the flat layout it would be `~/agents-ensemble/tool-usage-artifacts/tool-weights.json`, which does not exist.
4. **What a human must do to activate:** merge/promote a release that carries this artifact (stage → promote →
   restart), or — for a no-restart interim — copy the committed file to the release tree's
   `tool-usage-artifacts/tool-weights.json` (the reader re-reads the file on every digest run; no restart needed for
   the artifact itself, only for a code change). Setting `ENSEMBLE_TOOL_USAGE_ARTIFACT_DIR` to the planning dir is
   the supported override. **None of this was performed.**
