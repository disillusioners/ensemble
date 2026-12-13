# Proof — the tool-usage digest BEFORE and AFTER the populated weight artifact

**What this proves.** The committed weight artifact was literally `{}`, so
every tool in the digest fell back to `FALLBACK_WEIGHT=230` and the `Score`
column degenerated into `230 x calls` — the ranking was FREQUENCY-ONLY while
looking like a cost analysis. This document renders the SAME frozen ledger
fixture through the SAME digest code with only the artifact swapped, so the
Weight column and the ranking order are the only variables.

**The fixture.** `proof/real-project-fixture.json` — one real project
(`d571bf94-fa7c-428e-bc4c-823e339ea018`), 210 rows, 67 tools, 6 021 calls in
the window 2026-12-06..2026-12-12, captured read-only from the live
`tool_usage_daily` ledger.

**The code.** `daemon/services/tool_usage_digest.py::rollup()` +
`::render_markdown()` — the daemon's own read path. `write_digest()` is NEVER
called (the house driver fences it: its default destination is the LIVE
install). The ledger is a THROWAWAY SQLite file built in a
`TemporaryDirectory` (`SQLModel.metadata.create_all(engine,
tables=[ToolUsageDaily.__table__])`); only SELECTs ever touch it.

**The artifact directory.** `ENSEMBLE_TOOL_USAGE_ARTIFACT_DIR` points at a
SCRATCH directory under `/tmp` — never at the live install. Each scratch
directory carries the committed `allowlists.json` (copied verbatim), so the
allow-list dimension renders "yes" in every leg and the ONLY difference
between the legs is the weight artifact.

## The exact commands

```bash
D=<this worktree>            # agents-ensemble-wt-weights-derive
W=<the parallel disclosure worktree>   # feature/tool-weights-disclose @ 425420e07

# BEFORE — the artifact ABSENT (the brief's control)
mkdir -p /tmp/proof/artifact-before
cp "$D/.agents/shared/planning/tool-usage-metrics-p1/allowlists.json" /tmp/proof/artifact-before/

# BEFORE — the artifact as it was COMMITTED (`{}`)
mkdir -p /tmp/proof/artifact-empty
cp "$D/.agents/shared/planning/tool-usage-metrics-p1/allowlists.json" /tmp/proof/artifact-empty/
printf '{}' > /tmp/proof/artifact-empty/tool-weights.json

# AFTER — the populated artifact
mkdir -p /tmp/proof/artifact-after
cp "$D/.agents/shared/planning/tool-usage-metrics-p1/allowlists.json" /tmp/proof/artifact-after/
cp "$D/.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json" /tmp/proof/artifact-after/

cd "$W" && env -u PYTHONPATH <venv>/bin/python scripts/tool_usage_weight_proof.py \
    --artifact-dir /tmp/proof/artifact-<before|empty|after> \
    --ledger-fixture "$D/.agents/shared/planning/tool-usage-metrics-p1/proof/real-project-fixture.json" \
    --out /tmp/proof/<before|empty|after>.md
```

`scripts/tool_usage_weight_proof.py` is the house proof driver (landed by the
parallel disclosure module). It renders and writes the markdown ITSELF, to
`--out` and nowhere else; it refuses to write inside the live install
(`~/agents-ensemble`); it seeds the throwaway SQLite ledger and calls
`rollup()` + `render_markdown()` — it never calls `write_digest()`.

---

## LEG 1 — BEFORE: the artifact as it was COMMITTED (`{}`)

This is what the daemon renders TODAY (the live release
`~/agents-ensemble/releases/v0.32.57/tool-usage-artifacts/tool-weights.json`
is literally `{}`, 3 bytes — verified read-only).

# Tool Usage Digest — 2026-12-13

Generated at: 2026-12-13T00:00:00+00:00

Window (last-24h): 2026-12-12 (complete UTC day)
Window (cumulative-week): 2026-12-06 .. 2026-12-12 (complete UTC days)

## Project: d571bf94-fa7c-428e-bc4c-823e339ea018

### Tools (sorted by calls 7d, descending — no per-tool schema weights are available; every tool uses the 230-token average fallback, so the weight does not discriminate)
> **Weight disclosure:** the per-tool schema-weight artifact (`tool-weights.json`) is currently empty.
> All tools in this section use the 230-token average fallback (deterministic; `phase3-plan.md` §3.3).
> While the fallback is in effect the Weight column is constant (230) and the ranking is frequency-only.
> ⚠️ Weight artifact state: EMPTY — the artifact carries 0 measured weights; the ranking below is frequency-only, NOT a cost ranking.
> Fallback tools (no measured weight — they inherit the 230-token average): bash, read_file, edit_file, write_file, todo_list_update, send_message, pok_upsert, todo_graph_update, list_directory, proc_run, proc_logs, spawn_instance, pok_query, proc_status, rag_insert_text, report_anomaly, grep_files, shared_meta_kv, todo_graph_create, todo_graph_add_subtask, todo_list_create, subtree_status, proc_stop, todo_graph_update_subtask, rag_query_data, explore, experience, glob_files, list_context, rag_create_entity, todo_graph_add_edge, tool_help, mid_flight_report, get_instance_info, read_context, project_history_add, list_instances, mcp_context7_query-docs, plane_list_work_item_types, plane_list_work_items, proc_list, project_set_metadata, rag_list_docs, time, guidelines_list, mcp_context7_resolve-library-id, plane_create_work_item, plane_list_projects, plane_list_states, plane_retrieve_work_item_by_identifier, project_link, rag_search_labels, terminate_instance, todo_view, blueprint_list, blueprint_search, inner_soul, plane_retrieve_work_item, plane_update_work_item, pok_census, project_cn_list, project_get, project_get_by_directory, project_history_list, project_search, subtree_messages, todo_clear.

| Tool | Weight | Calls 24h | Calls 7d | Score | Allow-listed |
|---|---:|---:|---:|---:|---|
| bash | 230 | 0 | 3311 | 761530 | yes |
| read_file | 230 | 0 | 519 | 119370 | yes |
| edit_file | 230 | 0 | 489 | 112470 | yes |
| write_file | 230 | 0 | 193 | 44390 | yes |
| todo_list_update | 230 | 0 | 177 | 40710 | yes |
| send_message | 230 | 0 | 150 | 34500 | yes |
| pok_upsert | 230 | 0 | 128 | 29440 | yes |
| todo_graph_update | 230 | 0 | 124 | 28520 | yes |
| list_directory | 230 | 0 | 101 | 23230 | yes |
| proc_run | 230 | 0 | 89 | 20470 | yes |
| proc_logs | 230 | 0 | 76 | 17480 | yes |
| spawn_instance | 230 | 0 | 68 | 15640 | yes |
| pok_query | 230 | 0 | 56 | 12880 | yes |
| proc_status | 230 | 0 | 54 | 12420 | yes |
| rag_insert_text | 230 | 0 | 51 | 11730 | yes |
| report_anomaly | 230 | 0 | 50 | 11500 | yes |
| grep_files | 230 | 0 | 46 | 10580 | yes |
| shared_meta_kv | 230 | 0 | 46 | 10580 | yes |
| todo_graph_create | 230 | 0 | 27 | 6210 | yes |
| todo_graph_add_subtask | 230 | 0 | 25 | 5750 | yes |
| todo_list_create | 230 | 0 | 24 | 5520 | yes |
| subtree_status | 230 | 0 | 21 | 4830 | yes |
| proc_stop | 230 | 0 | 15 | 3450 | yes |
| todo_graph_update_subtask | 230 | 0 | 15 | 3450 | yes |
| rag_query_data | 230 | 0 | 14 | 3220 | yes |
| explore | 230 | 0 | 12 | 2760 | yes |
| experience | 230 | 0 | 11 | 2530 | yes |
| glob_files | 230 | 0 | 11 | 2530 | yes |
| list_context | 230 | 0 | 9 | 2070 | yes |
| rag_create_entity | 230 | 0 | 9 | 2070 | yes |
| todo_graph_add_edge | 230 | 0 | 9 | 2070 | yes |
| tool_help | 230 | 0 | 9 | 2070 | yes |
| mid_flight_report | 230 | 0 | 8 | 1840 | yes |
| get_instance_info | 230 | 0 | 7 | 1610 | yes |
| read_context | 230 | 0 | 6 | 1380 | yes |
| project_history_add | 230 | 0 | 4 | 920 | yes |
| list_instances | 230 | 0 | 3 | 690 | yes |
| mcp_context7_query-docs | 230 | 0 | 3 | 690 | unknown |
| plane_list_work_item_types | 230 | 0 | 3 | 690 | yes |
| plane_list_work_items | 230 | 0 | 3 | 690 | yes |
| proc_list | 230 | 0 | 3 | 690 | yes |
| project_set_metadata | 230 | 0 | 3 | 690 | yes |
| rag_list_docs | 230 | 0 | 3 | 690 | yes |
| time | 230 | 0 | 3 | 690 | yes |
| guidelines_list | 230 | 0 | 2 | 460 | yes |
| mcp_context7_resolve-library-id | 230 | 0 | 2 | 460 | unknown |
| plane_create_work_item | 230 | 0 | 2 | 460 | yes |
| plane_list_projects | 230 | 0 | 2 | 460 | yes |
| plane_list_states | 230 | 0 | 2 | 460 | yes |
| plane_retrieve_work_item_by_identifier | 230 | 0 | 2 | 460 | yes |
| project_link | 230 | 0 | 2 | 460 | yes |
| rag_search_labels | 230 | 0 | 2 | 460 | yes |
| terminate_instance | 230 | 0 | 2 | 460 | yes |
| todo_view | 230 | 0 | 2 | 460 | yes |
| blueprint_list | 230 | 0 | 1 | 230 | yes |
| blueprint_search | 230 | 0 | 1 | 230 | yes |
| inner_soul | 230 | 0 | 1 | 230 | yes |
| plane_retrieve_work_item | 230 | 0 | 1 | 230 | yes |
| plane_update_work_item | 230 | 0 | 1 | 230 | yes |
| pok_census | 230 | 0 | 1 | 230 | yes |
| project_cn_list | 230 | 0 | 1 | 230 | yes |
| project_get | 230 | 0 | 1 | 230 | yes |
| project_get_by_directory | 230 | 0 | 1 | 230 | yes |
| project_history_list | 230 | 0 | 1 | 230 | yes |
| project_search | 230 | 0 | 1 | 230 | yes |
| subtree_messages | 230 | 0 | 1 | 230 | yes |
| todo_clear | 230 | 0 | 1 | 230 | yes |

---

## LEG 2 — BEFORE: the artifact ABSENT (the control)

The brief's control leg: an artifact directory with NO `tool-weights.json`.
The digest reports the artifact state ABSENT and the ranking is frequency-only
for the same reason.

# Tool Usage Digest — 2026-12-13

Generated at: 2026-12-13T00:00:00+00:00

Window (last-24h): 2026-12-12 (complete UTC day)
Window (cumulative-week): 2026-12-06 .. 2026-12-12 (complete UTC days)

## Project: d571bf94-fa7c-428e-bc4c-823e339ea018

### Tools (sorted by calls 7d, descending — no per-tool schema weights are available; every tool uses the 230-token average fallback, so the weight does not discriminate)
> **Weight disclosure:** the per-tool schema-weight artifact (`tool-weights.json`) is ABSENT — no artifact was found, so no tool can be weighed.
> All tools in this section use the 230-token average fallback (deterministic; `phase3-plan.md` §3.3).
> While the fallback is in effect the Weight column is constant (230) and the ranking is frequency-only.
> ⚠️ Weight artifact state: ABSENT — the file `tool-weights.json` was not found in the artifact directory; the ranking below is frequency-only, NOT a cost ranking.
> Fallback tools (no measured weight — they inherit the 230-token average): bash, read_file, edit_file, write_file, todo_list_update, send_message, pok_upsert, todo_graph_update, list_directory, proc_run, proc_logs, spawn_instance, pok_query, proc_status, rag_insert_text, report_anomaly, grep_files, shared_meta_kv, todo_graph_create, todo_graph_add_subtask, todo_list_create, subtree_status, proc_stop, todo_graph_update_subtask, rag_query_data, explore, experience, glob_files, list_context, rag_create_entity, todo_graph_add_edge, tool_help, mid_flight_report, get_instance_info, read_context, project_history_add, list_instances, mcp_context7_query-docs, plane_list_work_item_types, plane_list_work_items, proc_list, project_set_metadata, rag_list_docs, time, guidelines_list, mcp_context7_resolve-library-id, plane_create_work_item, plane_list_projects, plane_list_states, plane_retrieve_work_item_by_identifier, project_link, rag_search_labels, terminate_instance, todo_view, blueprint_list, blueprint_search, inner_soul, plane_retrieve_work_item, plane_update_work_item, pok_census, project_cn_list, project_get, project_get_by_directory, project_history_list, project_search, subtree_messages, todo_clear.

| Tool | Weight | Calls 24h | Calls 7d | Score | Allow-listed |
|---|---:|---:|---:|---:|---|
| bash | 230 | 0 | 3311 | 761530 | yes |
| read_file | 230 | 0 | 519 | 119370 | yes |
| edit_file | 230 | 0 | 489 | 112470 | yes |
| write_file | 230 | 0 | 193 | 44390 | yes |
| todo_list_update | 230 | 0 | 177 | 40710 | yes |
| send_message | 230 | 0 | 150 | 34500 | yes |
| pok_upsert | 230 | 0 | 128 | 29440 | yes |
| todo_graph_update | 230 | 0 | 124 | 28520 | yes |
| list_directory | 230 | 0 | 101 | 23230 | yes |
| proc_run | 230 | 0 | 89 | 20470 | yes |
| proc_logs | 230 | 0 | 76 | 17480 | yes |
| spawn_instance | 230 | 0 | 68 | 15640 | yes |
| pok_query | 230 | 0 | 56 | 12880 | yes |
| proc_status | 230 | 0 | 54 | 12420 | yes |
| rag_insert_text | 230 | 0 | 51 | 11730 | yes |
| report_anomaly | 230 | 0 | 50 | 11500 | yes |
| grep_files | 230 | 0 | 46 | 10580 | yes |
| shared_meta_kv | 230 | 0 | 46 | 10580 | yes |
| todo_graph_create | 230 | 0 | 27 | 6210 | yes |
| todo_graph_add_subtask | 230 | 0 | 25 | 5750 | yes |
| todo_list_create | 230 | 0 | 24 | 5520 | yes |
| subtree_status | 230 | 0 | 21 | 4830 | yes |
| proc_stop | 230 | 0 | 15 | 3450 | yes |
| todo_graph_update_subtask | 230 | 0 | 15 | 3450 | yes |
| rag_query_data | 230 | 0 | 14 | 3220 | yes |
| explore | 230 | 0 | 12 | 2760 | yes |
| experience | 230 | 0 | 11 | 2530 | yes |
| glob_files | 230 | 0 | 11 | 2530 | yes |
| list_context | 230 | 0 | 9 | 2070 | yes |
| rag_create_entity | 230 | 0 | 9 | 2070 | yes |
| todo_graph_add_edge | 230 | 0 | 9 | 2070 | yes |
| tool_help | 230 | 0 | 9 | 2070 | yes |
| mid_flight_report | 230 | 0 | 8 | 1840 | yes |
| get_instance_info | 230 | 0 | 7 | 1610 | yes |
| read_context | 230 | 0 | 6 | 1380 | yes |
| project_history_add | 230 | 0 | 4 | 920 | yes |
| list_instances | 230 | 0 | 3 | 690 | yes |
| mcp_context7_query-docs | 230 | 0 | 3 | 690 | unknown |
| plane_list_work_item_types | 230 | 0 | 3 | 690 | yes |
| plane_list_work_items | 230 | 0 | 3 | 690 | yes |
| proc_list | 230 | 0 | 3 | 690 | yes |
| project_set_metadata | 230 | 0 | 3 | 690 | yes |
| rag_list_docs | 230 | 0 | 3 | 690 | yes |
| time | 230 | 0 | 3 | 690 | yes |
| guidelines_list | 230 | 0 | 2 | 460 | yes |
| mcp_context7_resolve-library-id | 230 | 0 | 2 | 460 | unknown |
| plane_create_work_item | 230 | 0 | 2 | 460 | yes |
| plane_list_projects | 230 | 0 | 2 | 460 | yes |
| plane_list_states | 230 | 0 | 2 | 460 | yes |
| plane_retrieve_work_item_by_identifier | 230 | 0 | 2 | 460 | yes |
| project_link | 230 | 0 | 2 | 460 | yes |
| rag_search_labels | 230 | 0 | 2 | 460 | yes |
| terminate_instance | 230 | 0 | 2 | 460 | yes |
| todo_view | 230 | 0 | 2 | 460 | yes |
| blueprint_list | 230 | 0 | 1 | 230 | yes |
| blueprint_search | 230 | 0 | 1 | 230 | yes |
| inner_soul | 230 | 0 | 1 | 230 | yes |
| plane_retrieve_work_item | 230 | 0 | 1 | 230 | yes |
| plane_update_work_item | 230 | 0 | 1 | 230 | yes |
| pok_census | 230 | 0 | 1 | 230 | yes |
| project_cn_list | 230 | 0 | 1 | 230 | yes |
| project_get | 230 | 0 | 1 | 230 | yes |
| project_get_by_directory | 230 | 0 | 1 | 230 | yes |
| project_history_list | 230 | 0 | 1 | 230 | yes |
| project_search | 230 | 0 | 1 | 230 | yes |
| subtree_messages | 230 | 0 | 1 | 230 | yes |
| todo_clear | 230 | 0 | 1 | 230 | yes |

---

## LEG 3 — AFTER: the populated artifact

The same ledger, the same code, the same allow-lists — only the weight
artifact changed. The state is now `ok` with **283 weights loaded**, 57 of
the 67 rendered rows carry a MEASURED weight, and the remaining 10 are the
call-time families (MCP-provided + `plane_` sweep) that have no static
schema to measure.

# Tool Usage Digest — 2026-12-13

Generated at: 2026-12-13T00:00:00+00:00

Window (last-24h): 2026-12-12 (complete UTC day)
Window (cumulative-week): 2026-12-06 .. 2026-12-12 (complete UTC days)

## Project: d571bf94-fa7c-428e-bc4c-823e339ea018

### Tools (sorted by prompt-schema tokens × calls 7d, descending — the weight is the PROMPT-SCHEMA SIZE in tokens, NOT execution cost)
> **Weight disclosure:** the per-tool schema-weight artifact (`tool-weights.json`) carries measured weights for 57 of 67 rendered rows in this project section; 10 rows use the 230-token average fallback (deterministic; `phase3-plan.md` §3.3).
> weights loaded: 283 tools (the artifact's measured per-tool weights).
> Fallback tools (no measured weight — they inherit the 230-token average): mcp_context7_query-docs, plane_list_work_item_types, plane_list_work_items, mcp_context7_resolve-library-id, plane_create_work_item, plane_list_projects, plane_list_states, plane_retrieve_work_item_by_identifier, plane_retrieve_work_item, plane_update_work_item.
> Rows on the fallback carry a constant Weight (230); their ranking contribution is frequency-only.
> **What the Weight column IS:** the tool's PROMPT-SCHEMA SIZE in tokens — the size of the JSON schema bytes the provider receives — NOT execution cost.
> Score = schema weight × calls is a schema-exposure ranking, not a runtime cost ranking: spawn_instance (1365) outranks read_file (88) regardless of what either tool costs to run.

| Tool | Weight | Calls 24h | Calls 7d | Score | Allow-listed |
|---|---:|---:|---:|---:|---|
| bash | 200 | 0 | 3311 | 662200 | yes |
| edit_file | 403 | 0 | 489 | 197067 | yes |
| pok_upsert | 1094 | 0 | 128 | 140032 | yes |
| spawn_instance | 1365 | 0 | 68 | 92820 | yes |
| send_message | 363 | 0 | 150 | 54450 | yes |
| read_file | 88 | 0 | 519 | 45672 | yes |
| proc_run | 312 | 0 | 89 | 27768 | yes |
| shared_meta_kv | 459 | 0 | 46 | 21114 | yes |
| pok_query | 359 | 0 | 56 | 20104 | yes |
| write_file | 89 | 0 | 193 | 17177 | yes |
| todo_list_update | 83 | 0 | 177 | 14691 | yes |
| report_anomaly | 282 | 0 | 50 | 14100 | yes |
| todo_graph_update | 99 | 0 | 124 | 12276 | yes |
| proc_logs | 150 | 0 | 76 | 11400 | yes |
| rag_insert_text | 207 | 0 | 51 | 10557 | yes |
| list_directory | 78 | 0 | 101 | 7878 | yes |
| rag_query_data | 469 | 0 | 14 | 6566 | yes |
| grep_files | 140 | 0 | 46 | 6440 | yes |
| todo_graph_add_subtask | 241 | 0 | 25 | 6025 | yes |
| proc_status | 108 | 0 | 54 | 5832 | yes |
| todo_graph_create | 179 | 0 | 27 | 4833 | yes |
| mid_flight_report | 330 | 0 | 8 | 2640 | yes |
| todo_graph_update_subtask | 170 | 0 | 15 | 2550 | yes |
| proc_stop | 162 | 0 | 15 | 2430 | yes |
| list_context | 253 | 0 | 9 | 2277 | yes |
| todo_list_create | 94 | 0 | 24 | 2256 | yes |
| subtree_status | 105 | 0 | 21 | 2205 | yes |
| explore | 180 | 0 | 12 | 2160 | yes |
| experience | 143 | 0 | 11 | 1573 | yes |
| tool_help | 173 | 0 | 9 | 1557 | yes |
| rag_create_entity | 148 | 0 | 9 | 1332 | yes |
| glob_files | 99 | 0 | 11 | 1089 | yes |
| read_context | 140 | 0 | 6 | 840 | yes |
| todo_graph_add_edge | 91 | 0 | 9 | 819 | yes |
| rag_list_docs | 238 | 0 | 3 | 714 | yes |
| mcp_context7_query-docs | 230 | 0 | 3 | 690 | unknown |
| plane_list_work_item_types | 230 | 0 | 3 | 690 | yes |
| plane_list_work_items | 230 | 0 | 3 | 690 | yes |
| project_history_add | 158 | 0 | 4 | 632 | yes |
| mcp_context7_resolve-library-id | 230 | 0 | 2 | 460 | unknown |
| plane_create_work_item | 230 | 0 | 2 | 460 | yes |
| plane_list_projects | 230 | 0 | 2 | 460 | yes |
| plane_list_states | 230 | 0 | 2 | 460 | yes |
| plane_retrieve_work_item_by_identifier | 230 | 0 | 2 | 460 | yes |
| get_instance_info | 55 | 0 | 7 | 385 | yes |
| pok_census | 356 | 0 | 1 | 356 | yes |
| plane_retrieve_work_item | 230 | 0 | 1 | 230 | yes |
| plane_update_work_item | 230 | 0 | 1 | 230 | yes |
| time | 76 | 0 | 3 | 228 | yes |
| proc_list | 74 | 0 | 3 | 222 | yes |
| project_set_metadata | 68 | 0 | 3 | 204 | yes |
| rag_search_labels | 101 | 0 | 2 | 202 | yes |
| inner_soul | 161 | 0 | 1 | 161 | yes |
| project_link | 73 | 0 | 2 | 146 | yes |
| subtree_messages | 145 | 0 | 1 | 145 | yes |
| blueprint_search | 137 | 0 | 1 | 137 | yes |
| project_history_list | 134 | 0 | 1 | 134 | yes |
| todo_view | 67 | 0 | 2 | 134 | yes |
| blueprint_list | 127 | 0 | 1 | 127 | yes |
| list_instances | 40 | 0 | 3 | 120 | yes |
| terminate_instance | 54 | 0 | 2 | 108 | yes |
| project_get | 102 | 0 | 1 | 102 | yes |
| guidelines_list | 45 | 0 | 2 | 90 | yes |
| project_search | 61 | 0 | 1 | 61 | yes |
| project_get_by_directory | 54 | 0 | 1 | 54 | yes |
| project_cn_list | 53 | 0 | 1 | 53 | yes |
| todo_clear | 32 | 0 | 1 | 32 | yes |

---

## The delta

| | BEFORE (leg 1/2) | AFTER (leg 3) |
|---|---|---|
| weight artifact state | `empty` / `absent` | `ok` |
| weights loaded | 0 | 283 |
| rows with a measured weight | 0 of 67 | 57 of 67 |
| rows on the 230 fallback | 67 of 67 | 10 of 67 |
| Weight column | constant 230 | 32..1365 in this section |
| ranking key | `230 x calls` (frequency only) | `weight x calls` |
| top of the table | bash, read_file, edit_file, write_file, todo_list_update | bash, edit_file, pok_upsert, spawn_instance, send_message |

The tools whose rank MOVES are named one by one in `proof/weights-table.md`
(61 of the 67 rows move). The largest movers in this section:

| Tool | Weight | Calls 7d | Rank by calls | Rank by score | Move |
|---|---:|---:|---:|---:|---|
| `spawn_instance` | 1365 | 68 | 12 | 4 | ▲8 |
| `pok_upsert` | 1094 | 128 | 7 | 3 | ▲4 |
| `proc_run` | 312 | 89 | 10 | 7 | ▲3 |
| `read_file` | 88 | 519 | 2 | 6 | ▼4 |
| `write_file` | 89 | 193 | 4 | 10 | ▼6 |
| `todo_list_update` | 83 | 177 | 5 | 11 | ▼6 |
| `todo_graph_update` | 99 | 124 | 8 | 13 | ▼5 |
| `list_directory` | 78 | 101 | 9 | 16 | ▼7 |
| `proc_logs` | 150 | 76 | 11 | 14 | ▼3 |

`bash` (weight 200, 3 311 calls) is the only tool that keeps rank 1 — and it
is the one the flat ranking over-weighted: 55 % of all calls in this project
belong to a tool whose schema is 200 tokens, so the call-count ranking is a
`bash` ranking.

## Annotation — which tree rendered these excerpts, and what the prose is

* **The renders were produced by the POST-MERGE reader**, i.e.
  `daemon/services/tool_usage_digest.py` at `feature/tool-weights-disclose`
  commit `425420e07` ("make the weight disclosure truthful"), which is the
  schema-2-aware reader (`_parse_weight_artifact`). Its state vocabulary is
  `absent / unreadable / malformed / empty / ok`, and it accepts BOTH the
  schema-2 envelope and the legacy flat map.
* **This branch's own base reader** (`8990fffde`) is FLAT-ONLY: it reads the
  artifact as `{name: int}` and cannot read a schema-2 envelope. A BEFORE
  and an AFTER leg rendered on the base reader would therefore be
  INDISTINGUISHABLE (both all-230). That is why the excerpts come from the
  post-merge reader — it is the code the merged daemon will run, and the
  Weight column and the ranking are the evidence under test, not the prose.
* **The disclosure wording in the excerpts is the DISCLOSURE module's
  wording** (landed separately, in the parallel module). The base tree's
  pre-change wording ("the per-tool schema-weight artifact
  (`tool-weights.json`) is currently empty") is the wording of the PRE-change
  tree; leg 1 above reproduces that state through the newer reader, which
  words the same condition as `empty` instead.
* **The per-agent breakdown and the zero/near-zero section** continue below
  the excerpt in each leg (the BEFORE legs render 661 lines — 86 header lines
  + 292 per-agent + 279 zero/near-zero + 4 notes — and the AFTER leg 660:
  85 header lines + the same 292 + 279 + 4). The per-agent CONTENT is
  identical in every leg; only the ORDER of the sections follows the
  score-sorted tool list.

## The interim state between merge 1 and merge 2 (read this before merging)

This module is merge order 1; the disclosure module (which carries the
schema-2 reader) is merge order 2. In the window between the two merges the
daemon holds the FLAT reader and a SCHEMA-2 artifact: the flat reader keeps
only the envelope's scalar members (`schema_version`, `fallback_weight`) and
finds NO tool weight, so every row stays on the 230 fallback. That state is
honest (the disclosure counts 0 measured rows and keeps the
frequency-only heading) but the artifact is inert until merge 2 lands.
