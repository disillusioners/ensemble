# Weight derivation — how the per-tool schema weights were derived

This document is the METHOD record for
`.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json` (schema 2).
It states the formula, the tokenizer, the serialization form, how the fallback
constant is derived, the artifact's schema and fallback semantics, the
completeness gate, the determinism rule, and the activation path.

The producer is `scripts/gen_tool_usage_weights.py`; the proof is under
`proof/` (`real-project-fixture.json`, `weights-table.md`, `before-after.md`).

---

## 1. The formula (frozen)

```
weight(t) = estimate_tokens(json.dumps(convert_to_openai_tool(t),
                                       sort_keys=True, separators=(',',':')))
```

* **Tokenizer** — `daemon/loader.py::estimate_tokens`, i.e. tiktoken
  `cl100k_base`. The house baseline names it the same way:
  `"tokeniser": "tiktoken cl100k_base via daemon/loader.py::estimate_tokens"`
  (`fc9_baselines.json`). The tokenizer works OFFLINE — no cache directory and
  no network are required.
* **Serialization form** — the house baseline's
  `serialization_form_note.fc9_comparison_base_form`
  (`fc9_baselines.json`), verbatim:

  > `sort_keys=True, separators=(',',':')` — i.e.
  > `estimate_tokens(json.dumps(convert_to_openai_tool(t), sort_keys=True, separators=(',',':')))`

  The baseline records both forms and states which one the historical figures
  used: `plane_sync_project` measures **65** schema tokens in the
  sort_keys+compact form and **84** in the plain form, and the historical
  figure only reconciles with the compact form. The frozen formula is
  therefore the compact one.
* **The bytes that are counted** — `convert_to_openai_tool(t)` is reached
  through `daemon/tools/_schema_registry.py::openai_tool_payloads([t])[0]`,
  the house seam that renders the EXACT payload the provider sees (slim
  docstring mode). `openai_tool_payloads` is used rather than a bare
  `convert_to_openai_tool` call because the slim-docstring rendering is part
  of the provider bytes; the two agree under the house slim mode.
* **Cross-validation** — the derived weight of `plane_sync_project` is **65**,
  which reproduces the fc9 single-tool baseline exactly. It is the only tool
  in the artifact whose weight the house baseline had already measured.

## 1.1 What the weight is (and is not)

The weight is the tool's PROMPT-SCHEMA SIZE in tokens — the size of the JSON
schema bytes the provider receives — NOT execution cost. Score = schema weight ×
calls is a schema-exposure ranking, not a runtime cost ranking. spawn_instance
(1365) outranks read_file (88) regardless of what either tool costs to run.

## 2. How 230 is derived, and why it is the fallback

`fc9_baselines.json` carries NO per-tool weight table — only aggregates. The
fallback constant is the PRE-narrowing average of the full tool surface:

* `tool_schema_tokens_sorted_form = 51218` over `resolved_toolset_size = 223`
  (`fc9_baselines.json` lines 134/135, repeated at 151/153)
  → `51218 / 223 = 229.8 ≈ 230` tokens per tool.
* The POST-narrowing average is `19933 / 74 = 269.4` (lines 167/169).

`daemon/services/tool_usage_digest.py` defines `FALLBACK_WEIGHT = 230` (the
pre-narrowing average) and uses it for every tool the artifact does not
carry. The pre-narrowing figure is the right one for a fallback here because
the artifact re-derives the WHOLE surface (283 tools), not a narrowed grant.

**What the fallback is NOT.** 230 is not a measurement of any tool; it is a
constant. A tool on the fallback contributes `230 x calls` to the score, which
is a frequency ranking wearing a cost label. The whole point of the artifact
is that this constant is replaced by per-tool measurements for every tool
that HAS a static schema.

## 3. The artifact schema (schema 2)

```json
{
  "schema_version": 2,
  "method": "<one paragraph>",
  "tokenizer": "tiktoken cl100k_base via daemon/loader.py::estimate_tokens",
  "formula": "estimate_tokens(json.dumps(convert_to_openai_tool(t), sort_keys=True, separators=(',',':'))) — the tool's PROMPT-SCHEMA SIZE in tokens (the JSON schema bytes sent to the provider); NOT execution cost.",
  "fallback_weight": 230,
  "fallback_derivation": "51218/223 = 230 tok/tool — the fc9 PRE-narrowing average ...",
  "generated_at": "<ISO>",
  "source_tree": "<git sha>",
  "weights": {"<tool_name>": <int>, ...},
  "unweighable": {"<name>": "<reason>", ...}
}
```

* **Byte form** — `json.dumps(payload, indent=2, sort_keys=True,
  ensure_ascii=False) + "\n"` (the house writer's form, as in
  `scripts/gen_tool_usage_allowlists.py`). The keys are sorted, so the file's
  byte order is canonical and independent of the producer's dict order.
* **`weights`** — a POSITIVE integer per tool. A zero or negative value is
  NOT a weight: the reader treats a non-positive weight as "unweighable", so
  the producer never emits one.
* **`unweighable`** — the tools that carry NO weight, each with a reason.
  The keys of THIS artifact are FAMILY MARKERS, not tool names: the two
  unweighable families have no statically enumerable member names (§5), so
  their members are simply ABSENT from `weights` and inherit the fallback.
* **Fallback semantics** — a tool is on the 230 fallback iff it is ABSENT
  from `weights` (or carries a non-positive weight). Membership is the
  authority; the RENDERED value is not. `skill_resolve_ab` measures exactly
  230 — it is MEASURED, and any reader that classifies by comparing the
  rendered value to 230 misreports it. See `proof/weights-table.md`.
* **`source_tree`** — the sha the measurement ran at (the tree the artifact
  was derived from). It is provenance, not an input to the reader: `--verify`
  compares the SEMANTIC payload only, so re-deriving on a later tree is not
  drift.

## 4. The completeness gate (283 known / 277 + 6 derived / 283 covered)

The vocabulary is the registry's committed name set
(`daemon/tools/_tool_registry.py`): `KNOWN_TOOL_NAMES | DYNAMIC_TOOL_NAMES`
= **283** names — the same union the allow-list generator writes into
`allowlists.json::known_tool_names`.

The surface is enumerated in two parts:

| part | tools | how |
|---|---:|---|
| `create_instance_tools()` with `_apply_tool_filter` patched to the identity | 277 | the filter is applied INSIDE the factory (`daemon/tools/instance.py`, the `_apply_tool_filter` call), so patching the module global to the identity yields the full UNFILTERED surface in one build |
| `create_mother_tools()` | 5 | `agent_create`, `agent_delete`, `agent_list`, `agent_modify`, `agent_read` — factory-built, not reached by the surface above |
| `create_question_tools()` | 1 | `ask_questions` — factory-built, and otherwise gated behind `_is_user_facing_root(parent_id, source_type)`, which is False for an empty `agent_id`/`source_type` |
| **total** | **283** | **283 / 283 of the vocabulary — 100 % covered** |

Two build facts worth recording:

* The manager stand-in used to build the surface must be **NUMERIC**. The
  stock inert manager (`daemon/tools/_schema_registry.py::_InertManager`)
  dies inside `create_pok_tools` at `daemon/tools/pok.py` — `int(active_cap)`
  on an `_Inert` — which aborts the build before the surface is complete.
  (The boot warm swallows that abort; the derivation must not.)
* The six tools that the surface does not reach are built by calling their
  OWN factories — not by relaxing a gate and hoping.

**The gate is fail-closed.** `scripts/gen_tool_usage_weights.py` refuses to
write an artifact in which any vocabulary name carries no measured weight:
the names are printed and the run exits non-zero. A name that cannot be
built is never silently dropped.

## 5. The unweighable families (named, with reasons)

Only two families have no static schema to measure, because their MEMBER
NAMES are call-time state:

| family marker | why it cannot be weighed |
|---|---|
| `mcp_<server>_<tool>` | The MCP server list is read from the DB/config when the tools are built; the tool objects (and therefore their schemas) do not exist at build time. |
| `plane_*` | The `plane_` prefix sweep is discovered at runtime (`DYNAMIC_TOOL_PREFIXES` in `daemon/tools/_tool_registry.py`); same story — the member set is call-time state. |

Both markers are recorded in the artifact's `unweighable` map with their
reasons. Two boundaries matter and are stated in the artifact itself:

* The **static** registry tools `mcp_rpc_command`, `mcp_rpc_connect`,
  `mcp_rpc_disconnect`, `mcp_rpc_list_machine` and `mcp_set_env` are NOT
  members of the MCP-provided family: they are registered tools with static
  schemas and they carry measured weights (108, 109, 49, 49, 237). The
  digest's `is_mcp_shaped` NAME-SHAPE heuristic is coarser than this
  artifact's rule — it matches any `mcp_*_*` name, including the static
  ones. The weight dimension is decided by "does a static schema exist", not
  by the name shape.
* The **static** registry tool `plane_sync_project` is NOT a swept member:
  it has a static schema and carries its measured weight (65, which
  reproduces the fc9 baseline). The `plane_*` marker covers the swept,
  call-time set.

**Live evidence that the families are real.** The frozen ledger window
(2026-12-06..2026-12-12, 1 601 rows over 9 projects) contains **16 distinct
call-time tool names** that are NOT in the static vocabulary — 3 MCP-provided
(`mcp_context7_query-docs`, `mcp_context7_resolve-library-id`,
`mcp_zai_web_reader_webReader`) and 13 `plane_` sweep members
(`plane_count_work_items`, `plane_create_work_item`,
`plane_create_work_item_comment`, `plane_list_cycles`, `plane_list_projects`,
`plane_list_states`, `plane_list_work_item_comments`,
`plane_list_work_item_types`, `plane_list_work_items`,
`plane_retrieve_work_item`, `plane_retrieve_work_item_by_identifier`,
`plane_search_work_items`, `plane_update_work_item`). Every one of them
inherits the 230 fallback, exactly as the artifact's semantics require. The
16 names are NOT listed in the artifact because they are not derivable from
the tree — they are observations, and they belong to the proof
(`proof/before-after.md` renders 10 of them as named fallback rows).

## 6. The determinism rule

* The digest reads the **COMMITTED artifact**, never the live registry
  (`phase3-plan.md` §3.3 and §3.4). A live registry read at digest time
  would make the digest's output depend on the running tree — the
  determinism invariant forbids it.
* The producer therefore runs at **BUILD/COMMIT time**
  (`scripts/gen_tool_usage_weights.py`), not at digest time. The recorded
  commands:

  ```bash
  # regenerate
  python3 scripts/gen_tool_usage_weights.py \
      --out .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json

  # check the committed artifact against a fresh derivation
  python3 scripts/gen_tool_usage_weights.py --verify \
      --out .agents/shared/planning/tool-usage-metrics-p1/tool-weights.json
  ```

  `--verify` compares the SEMANTIC payload (`weights` + `unweighable`) only.
  A DRIFT now exits **1** — the artifact is NOT regenerated at build time:
  `stage.sh` copies it VERBATIM (`stage.sh:557`) and the stage-time drift
  report covers the allow-lists ONLY, so a stale weights artifact ships with
  NO stage-time signal and its freshness is enforced by the committed pytest
  freshness gate, not by the stage. A STRUCTURAL problem — an unreadable
  file, a `schema_version` other than 2, a non-object
  `weights`/`unweighable`, a non-positive weight — exits **2**. (This now
  matches the allow-list generator's `--verify`, which exits 1 on drift.)
* The derivation itself is deterministic: the same tree produces the same
  283 weights byte for byte (the only volatile fields are `generated_at` and
  `source_tree`, both overridable with `--generated-at` / `--tree-commit` for
  a byte-reproducible rebuild).

## 7. The activation path (verified in this tree)

### 7.1 How the artifact reaches a release

`scripts/upgrade/stage.sh` builds the `tool-usage-artifacts/` payload beside
the other release trees (the spec comment is at `stage.sh` lines 500-512):

* `releases/<ver>/tool-usage-artifacts/allowlists.json` — the allow-lists are
  **DERIVED at stage time** from the tree being staged
  (`scripts/gen_tool_usage_allowlists.py`); they are never copied, because a
  stale committed file must never reach a release. If the generator is
  missing or the generation fails, staging REFUSES (exit 78).
* `releases/<ver>/tool-usage-artifacts/tool-weights.json` — the weight
  artifact is copied **VERBATIM** (`stage.sh` line 557:
  `cp "$weights" "$payload_dir/tool-weights.json"`); it is data, not derived.
  A missing weight artifact refuses the stage (exit 78).

The payload dir carries EXACTLY those two files — no third payload file, no
`digests/`, no scratch, no writable output. (The digest's WRITE side lives
under the install root's `.agents/`, a different subtree.)

### 7.2 How the digest reads it

`daemon/services/tool_usage_digest.py::_artifact_dir()` (line 128):

1. `ENSEMBLE_TOOL_USAGE_ARTIFACT_DIR` if set (the documented test seam);
2. otherwise, in a FROZEN build: `Path(sys.executable).parent / "tool-usage-artifacts"`;
3. otherwise, in source mode: `<repo>/.agents/shared/planning/tool-usage-metrics-p1`
   — i.e. the committed artifact's own directory.

### 7.3 Which layout the live tree uses — and what that makes the read path

The live daemon is started by `$INSTALL_DIR/launcher.sh`. `resolve_binary()`
(live `launcher.sh` lines 4337-4343) prefers
`$INSTALL_DIR/current/ensemble-prod` and falls back to the flat
`$INSTALL_DIR/ensemble-prod`.

Verified read-only on the live install:

* `~/agents-ensemble/current` is a **symlink to `releases/v0.32.57`**;
* the RUNNING daemon process is
  `/Users/nguyenminhkha/agents-ensemble/current/ensemble-prod` (pid 33128,
  started 2026-12-12 20:12) — i.e. the **releases/ layout**, not the flat one;
* `~/agents-ensemble/releases/v0.32.57/tool-usage-artifacts/` exists and
  holds exactly `allowlists.json` (41 317 bytes) and `tool-weights.json`
  (**3 bytes — literally `{}`**, the defect this module fixes);
* the flat `~/agents-ensemble/ensemble-prod` still exists (flat layout) but
  has **no** `tool-usage-artifacts/` sibling — so a daemon started from the
  flat binary would find NO artifact at all (the ABSENT state), which is a
  second reason the releases/ layout is the one that matters.

Therefore the runtime read path of the live daemon is:

```
~/agents-ensemble/releases/v0.32.57/tool-usage-artifacts/tool-weights.json
```

which is exactly where `stage.sh` writes the payload — the release layout and
the reader agree.

### 7.4 The zero-deploy constraint

**A repo file alone does NOT reach the deployed daemon.** The committed
artifact in this tree becomes live only when it is (a) staged into a release
payload by `scripts/upgrade/stage.sh`, (b) that release is PROMOTED, and (c)
the daemon is RESTARTED against it. This module does NONE of those: no
staging, no promotion, no tag, no release, no restart, and no write of any
kind to `~/agents-ensemble` (the live install was inspected READ-ONLY).

This module's deliverable is therefore the ARTIFACT + the PROOF. Activation
is the deployer's step, and it is gated on the release pipeline that this
module does not touch.
