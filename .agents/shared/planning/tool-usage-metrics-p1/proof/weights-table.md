# Proof — the per-tool weight table for one REAL project

**The project.** `d571bf94-fa7c-428e-bc4c-823e339ea018` — one of the nine projects in the
frozen ledger window 2026-12-06..2026-12-12 (fixture:
`proof/real-project-fixture.json`; 210 rows, 67 tools, 6 021 calls).

**Why this project.** Two properties, and a proof needs both:

1. its weighted ranking provably differs from its call-count ranking —
   **61 of 67 rows move** (only 6 keep their rank), and the moves are not
   cosmetic: `spawn_instance` climbs from #12 to #4 while `list_directory`
   falls from #9 to #16, so the two orderings disagree about the shape of the
   work;
2. it carries members of BOTH unweighable families — 2 MCP-provided tools
   (`mcp_context7_query-docs`, `mcp_context7_resolve-library-id`) and 8
   `plane_` sweep members — i.e. 10 of the 16 distinct call-time tool names
   observed anywhere in the window — so ONE section shows the measured rows
   AND the rows that legitimately inherit the 230 fallback.

   (Of the other eight projects: `ace8eb31` carries 12 `plane_` members but
   no MCP member; `14ea1f7c` carries 1 MCP + 7 `plane_`; `71931ae0` carries
   1 MCP only; the remaining five carry none.)

**The numbers.** `weight` comes from the committed artifact
(`.agents/shared/planning/tool-usage-metrics-p1/tool-weights.json`,
schema 2); `calls_7d` is the sum of the fixture rows over the window;
`score = weight x calls_7d` is the digest's own sort key. Rows whose tool is
NOT in the artifact (the call-time families) carry the 230 fallback and are
marked as such by their Δ column being computed on the fallback weight.

## Artifact statistics (the whole artifact, not this project)

| Statistic | Value |
|---|---:|
| tools measured | 283 |
| vocabulary coverage | 283/283 (every `known_tool_names` entry carries a weight) |
| distinct weight values | 189 |
| minimum weight | 32 (`todo_clear`) |
| maximum weight | 1478 (`view_link`) |
| MEAN weight (the measured surface) | 197.94 tokens |
| median weight | 129 tokens |
| the fallback constant | 230 tokens |
| **weighed mean vs the fallback** | **197.94 vs 230 — the fallback OVERSTATES the measured mean by 32.06 tokens (16.2 %)** |

The five heaviest tools: `view_link` (1478), `spawn_instance` (1365), `pok_upsert` (1094), `image_save` (983), `compare_images` (981).
The five lightest: `todo_clear` (32), `language_skip_check` (35), `list_instances` (40), `guidelines_list` (45), `system_health` (45).

For THIS project: 57 of 67 rows carry a measured weight
(mean 197.67 tokens over the measured rows,
202.49 tokens over all 67 rows
including the 10 fallback rows).

## THE `skill_resolve_ab` WITNESS — why "the rendered value is 230" is NOT a membership test

`skill_resolve_ab` measures **exactly 230 tokens** — the
same number as the fallback constant, and it is the ONLY tool in the whole
283-tool artifact whose weight equals 230 (every other tool differs). It is
a MEASURED weight that happens to coincide with the average.

The consequence is a trap in the reader: a digest that classifies a row as
"measured" by comparing its RENDERED value to 230 would report
`skill_resolve_ab` as a fallback row. It is not — the artifact carries a
positive weight for it, and membership in the artifact is the authority
(weight 230 == the fallback constant BY COINCIDENCE).
The parallel disclosure module landed exactly that fix
(`_measured_weight()` decides by MEMBERSHIP, not by the rendered value), and
this artifact is the real-data witness for it: a value-comparison reader
miscounts this tool on every digest it renders.

`skill_resolve_ab` does not appear in this project's window (it is a
per-skill resolution probe), so it does not appear in the table below — it is
the witness for the CLASSIFIER, not for this project.

## The table

| # | Tool | Weight | Calls 7d | Score | Rank by score | Rank by calls | Δ rank |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | `bash` | 200 | 3311 | 662200 | 1 | 1 | — |
| 2 | `edit_file` | 403 | 489 | 197067 | 2 | 3 | ▲1 |
| 3 | `pok_upsert` | 1094 | 128 | 140032 | 3 | 7 | ▲4 |
| 4 | `spawn_instance` | 1365 | 68 | 92820 | 4 | 12 | ▲8 |
| 5 | `send_message` | 363 | 150 | 54450 | 5 | 6 | ▲1 |
| 6 | `read_file` | 88 | 519 | 45672 | 6 | 2 | ▼4 |
| 7 | `proc_run` | 312 | 89 | 27768 | 7 | 10 | ▲3 |
| 8 | `shared_meta_kv` | 459 | 46 | 21114 | 8 | 18 | ▲10 |
| 9 | `pok_query` | 359 | 56 | 20104 | 9 | 13 | ▲4 |
| 10 | `write_file` | 89 | 193 | 17177 | 10 | 4 | ▼6 |
| 11 | `todo_list_update` | 83 | 177 | 14691 | 11 | 5 | ▼6 |
| 12 | `report_anomaly` | 282 | 50 | 14100 | 12 | 16 | ▲4 |
| 13 | `todo_graph_update` | 99 | 124 | 12276 | 13 | 8 | ▼5 |
| 14 | `proc_logs` | 150 | 76 | 11400 | 14 | 11 | ▼3 |
| 15 | `rag_insert_text` | 207 | 51 | 10557 | 15 | 15 | — |
| 16 | `list_directory` | 78 | 101 | 7878 | 16 | 9 | ▼7 |
| 17 | `rag_query_data` | 469 | 14 | 6566 | 17 | 25 | ▲8 |
| 18 | `grep_files` | 140 | 46 | 6440 | 18 | 17 | ▼1 |
| 19 | `todo_graph_add_subtask` | 241 | 25 | 6025 | 19 | 20 | ▲1 |
| 20 | `proc_status` | 108 | 54 | 5832 | 20 | 14 | ▼6 |
| 21 | `todo_graph_create` | 179 | 27 | 4833 | 21 | 19 | ▼2 |
| 22 | `mid_flight_report` | 330 | 8 | 2640 | 22 | 33 | ▲11 |
| 23 | `todo_graph_update_subtask` | 170 | 15 | 2550 | 23 | 24 | ▲1 |
| 24 | `proc_stop` | 162 | 15 | 2430 | 24 | 23 | ▼1 |
| 25 | `list_context` | 253 | 9 | 2277 | 25 | 29 | ▲4 |
| 26 | `todo_list_create` | 94 | 24 | 2256 | 26 | 21 | ▼5 |
| 27 | `subtree_status` | 105 | 21 | 2205 | 27 | 22 | ▼5 |
| 28 | `explore` | 180 | 12 | 2160 | 28 | 26 | ▼2 |
| 29 | `experience` | 143 | 11 | 1573 | 29 | 27 | ▼2 |
| 30 | `tool_help` | 173 | 9 | 1557 | 30 | 32 | ▲2 |
| 31 | `rag_create_entity` | 148 | 9 | 1332 | 31 | 30 | ▼1 |
| 32 | `glob_files` | 99 | 11 | 1089 | 32 | 28 | ▼4 |
| 33 | `read_context` | 140 | 6 | 840 | 33 | 35 | ▲2 |
| 34 | `todo_graph_add_edge` | 91 | 9 | 819 | 34 | 31 | ▼3 |
| 35 | `rag_list_docs` | 238 | 3 | 714 | 35 | 43 | ▲8 |
| 36 | `mcp_context7_query-docs` | 230 | 3 | 690 | 36 | 38 | ▲2 |
| 37 | `plane_list_work_item_types` | 230 | 3 | 690 | 37 | 39 | ▲2 |
| 38 | `plane_list_work_items` | 230 | 3 | 690 | 38 | 40 | ▲2 |
| 39 | `project_history_add` | 158 | 4 | 632 | 39 | 36 | ▼3 |
| 40 | `mcp_context7_resolve-library-id` | 230 | 2 | 460 | 40 | 46 | ▲6 |
| 41 | `plane_create_work_item` | 230 | 2 | 460 | 41 | 47 | ▲6 |
| 42 | `plane_list_projects` | 230 | 2 | 460 | 42 | 48 | ▲6 |
| 43 | `plane_list_states` | 230 | 2 | 460 | 43 | 49 | ▲6 |
| 44 | `plane_retrieve_work_item_by_identifier` | 230 | 2 | 460 | 44 | 50 | ▲6 |
| 45 | `get_instance_info` | 55 | 7 | 385 | 45 | 34 | ▼11 |
| 46 | `pok_census` | 356 | 1 | 356 | 46 | 60 | ▲14 |
| 47 | `plane_retrieve_work_item` | 230 | 1 | 230 | 47 | 58 | ▲11 |
| 48 | `plane_update_work_item` | 230 | 1 | 230 | 48 | 59 | ▲11 |
| 49 | `time` | 76 | 3 | 228 | 49 | 44 | ▼5 |
| 50 | `proc_list` | 74 | 3 | 222 | 50 | 41 | ▼9 |
| 51 | `project_set_metadata` | 68 | 3 | 204 | 51 | 42 | ▼9 |
| 52 | `rag_search_labels` | 101 | 2 | 202 | 52 | 52 | — |
| 53 | `inner_soul` | 161 | 1 | 161 | 53 | 57 | ▲4 |
| 54 | `project_link` | 73 | 2 | 146 | 54 | 51 | ▼3 |
| 55 | `subtree_messages` | 145 | 1 | 145 | 55 | 66 | ▲11 |
| 56 | `blueprint_search` | 137 | 1 | 137 | 56 | 56 | — |
| 57 | `project_history_list` | 134 | 1 | 134 | 57 | 64 | ▲7 |
| 58 | `todo_view` | 67 | 2 | 134 | 58 | 54 | ▼4 |
| 59 | `blueprint_list` | 127 | 1 | 127 | 59 | 55 | ▼4 |
| 60 | `list_instances` | 40 | 3 | 120 | 60 | 37 | ▼23 |
| 61 | `terminate_instance` | 54 | 2 | 108 | 61 | 53 | ▼8 |
| 62 | `project_get` | 102 | 1 | 102 | 62 | 62 | — |
| 63 | `guidelines_list` | 45 | 2 | 90 | 63 | 45 | ▼18 |
| 64 | `project_search` | 61 | 1 | 61 | 64 | 65 | ▲1 |
| 65 | `project_get_by_directory` | 54 | 1 | 54 | 65 | 63 | ▼2 |
| 66 | `project_cn_list` | 53 | 1 | 53 | 66 | 61 | ▼5 |
| 67 | `todo_clear` | 32 | 1 | 32 | 67 | 67 | — |

## EVERY tool whose rank MOVES (61 of 67)

Rank by score vs rank by calls, side by side. `▲` = the weighted ranking
promotes it, `▼` = the weighted ranking demotes it.

- `edit_file` — weight 403, 489 calls, score 197067: rank 3 by calls → rank 2 by score (▲1)
- `pok_upsert` — weight 1094, 128 calls, score 140032: rank 7 by calls → rank 3 by score (▲4)
- `spawn_instance` — weight 1365, 68 calls, score 92820: rank 12 by calls → rank 4 by score (▲8)
- `send_message` — weight 363, 150 calls, score 54450: rank 6 by calls → rank 5 by score (▲1)
- `read_file` — weight 88, 519 calls, score 45672: rank 2 by calls → rank 6 by score (▼4)
- `proc_run` — weight 312, 89 calls, score 27768: rank 10 by calls → rank 7 by score (▲3)
- `shared_meta_kv` — weight 459, 46 calls, score 21114: rank 18 by calls → rank 8 by score (▲10)
- `pok_query` — weight 359, 56 calls, score 20104: rank 13 by calls → rank 9 by score (▲4)
- `write_file` — weight 89, 193 calls, score 17177: rank 4 by calls → rank 10 by score (▼6)
- `todo_list_update` — weight 83, 177 calls, score 14691: rank 5 by calls → rank 11 by score (▼6)
- `report_anomaly` — weight 282, 50 calls, score 14100: rank 16 by calls → rank 12 by score (▲4)
- `todo_graph_update` — weight 99, 124 calls, score 12276: rank 8 by calls → rank 13 by score (▼5)
- `proc_logs` — weight 150, 76 calls, score 11400: rank 11 by calls → rank 14 by score (▼3)
- `list_directory` — weight 78, 101 calls, score 7878: rank 9 by calls → rank 16 by score (▼7)
- `rag_query_data` — weight 469, 14 calls, score 6566: rank 25 by calls → rank 17 by score (▲8)
- `grep_files` — weight 140, 46 calls, score 6440: rank 17 by calls → rank 18 by score (▼1)
- `todo_graph_add_subtask` — weight 241, 25 calls, score 6025: rank 20 by calls → rank 19 by score (▲1)
- `proc_status` — weight 108, 54 calls, score 5832: rank 14 by calls → rank 20 by score (▼6)
- `todo_graph_create` — weight 179, 27 calls, score 4833: rank 19 by calls → rank 21 by score (▼2)
- `mid_flight_report` — weight 330, 8 calls, score 2640: rank 33 by calls → rank 22 by score (▲11)
- `todo_graph_update_subtask` — weight 170, 15 calls, score 2550: rank 24 by calls → rank 23 by score (▲1)
- `proc_stop` — weight 162, 15 calls, score 2430: rank 23 by calls → rank 24 by score (▼1)
- `list_context` — weight 253, 9 calls, score 2277: rank 29 by calls → rank 25 by score (▲4)
- `todo_list_create` — weight 94, 24 calls, score 2256: rank 21 by calls → rank 26 by score (▼5)
- `subtree_status` — weight 105, 21 calls, score 2205: rank 22 by calls → rank 27 by score (▼5)
- `explore` — weight 180, 12 calls, score 2160: rank 26 by calls → rank 28 by score (▼2)
- `experience` — weight 143, 11 calls, score 1573: rank 27 by calls → rank 29 by score (▼2)
- `tool_help` — weight 173, 9 calls, score 1557: rank 32 by calls → rank 30 by score (▲2)
- `rag_create_entity` — weight 148, 9 calls, score 1332: rank 30 by calls → rank 31 by score (▼1)
- `glob_files` — weight 99, 11 calls, score 1089: rank 28 by calls → rank 32 by score (▼4)
- `read_context` — weight 140, 6 calls, score 840: rank 35 by calls → rank 33 by score (▲2)
- `todo_graph_add_edge` — weight 91, 9 calls, score 819: rank 31 by calls → rank 34 by score (▼3)
- `rag_list_docs` — weight 238, 3 calls, score 714: rank 43 by calls → rank 35 by score (▲8)
- `mcp_context7_query-docs` — weight 230, 3 calls, score 690: rank 38 by calls → rank 36 by score (▲2)
- `plane_list_work_item_types` — weight 230, 3 calls, score 690: rank 39 by calls → rank 37 by score (▲2)
- `plane_list_work_items` — weight 230, 3 calls, score 690: rank 40 by calls → rank 38 by score (▲2)
- `project_history_add` — weight 158, 4 calls, score 632: rank 36 by calls → rank 39 by score (▼3)
- `mcp_context7_resolve-library-id` — weight 230, 2 calls, score 460: rank 46 by calls → rank 40 by score (▲6)
- `plane_create_work_item` — weight 230, 2 calls, score 460: rank 47 by calls → rank 41 by score (▲6)
- `plane_list_projects` — weight 230, 2 calls, score 460: rank 48 by calls → rank 42 by score (▲6)
- `plane_list_states` — weight 230, 2 calls, score 460: rank 49 by calls → rank 43 by score (▲6)
- `plane_retrieve_work_item_by_identifier` — weight 230, 2 calls, score 460: rank 50 by calls → rank 44 by score (▲6)
- `get_instance_info` — weight 55, 7 calls, score 385: rank 34 by calls → rank 45 by score (▼11)
- `pok_census` — weight 356, 1 calls, score 356: rank 60 by calls → rank 46 by score (▲14)
- `plane_retrieve_work_item` — weight 230, 1 calls, score 230: rank 58 by calls → rank 47 by score (▲11)
- `plane_update_work_item` — weight 230, 1 calls, score 230: rank 59 by calls → rank 48 by score (▲11)
- `time` — weight 76, 3 calls, score 228: rank 44 by calls → rank 49 by score (▼5)
- `proc_list` — weight 74, 3 calls, score 222: rank 41 by calls → rank 50 by score (▼9)
- `project_set_metadata` — weight 68, 3 calls, score 204: rank 42 by calls → rank 51 by score (▼9)
- `inner_soul` — weight 161, 1 calls, score 161: rank 57 by calls → rank 53 by score (▲4)
- `project_link` — weight 73, 2 calls, score 146: rank 51 by calls → rank 54 by score (▼3)
- `subtree_messages` — weight 145, 1 calls, score 145: rank 66 by calls → rank 55 by score (▲11)
- `project_history_list` — weight 134, 1 calls, score 134: rank 64 by calls → rank 57 by score (▲7)
- `todo_view` — weight 67, 2 calls, score 134: rank 54 by calls → rank 58 by score (▼4)
- `blueprint_list` — weight 127, 1 calls, score 127: rank 55 by calls → rank 59 by score (▼4)
- `list_instances` — weight 40, 3 calls, score 120: rank 37 by calls → rank 60 by score (▼23)
- `terminate_instance` — weight 54, 2 calls, score 108: rank 53 by calls → rank 61 by score (▼8)
- `guidelines_list` — weight 45, 2 calls, score 90: rank 45 by calls → rank 63 by score (▼18)
- `project_search` — weight 61, 1 calls, score 61: rank 65 by calls → rank 64 by score (▲1)
- `project_get_by_directory` — weight 54, 1 calls, score 54: rank 63 by calls → rank 65 by score (▼2)
- `project_cn_list` — weight 53, 1 calls, score 53: rank 61 by calls → rank 66 by score (▼5)

## The rows that keep their rank (6)

- `bash` (rank 1, weight 200, 3311 calls)
- `rag_insert_text` (rank 15, weight 207, 51 calls)
- `rag_search_labels` (rank 52, weight 101, 2 calls)
- `blueprint_search` (rank 56, weight 137, 1 calls)
- `project_get` (rank 62, weight 102, 1 calls)
- `todo_clear` (rank 67, weight 32, 1 calls)
