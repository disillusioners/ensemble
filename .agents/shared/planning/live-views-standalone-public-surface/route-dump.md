# Route dump (construction-time) — live-views standalone public surface

HEAD: 56de0a8173c9cf3143c5c4b2dd99c9023c0f0c99  generated: 2026-12-12T14:10:48Z
interpreter: /home/nea/ensemble-src-wt-live-views-standalone-public/.venv/bin/python  python: 3.14.7
daemon: /home/nea/ensemble-src-wt-live-views-standalone-public/daemon/__init__.py
total routes: 276

| idx | class | methods | path | name | public? | pass | endpoint file:line | reg sites |
|---|---|---|---|---|---|---|---|---|
| 0 | Route | GET,HEAD | `/openapi.json` | openapi | True | exact pass _tag_route_classes (daemon/api.py:8302) | .venv/lib/python3.14/site-packages/fastapi/applications.py:1105 | daemon/api.py:7553 |
| 1 | Route | GET,HEAD | `/docs` | swagger_ui_html | True | exact pass _tag_route_classes (daemon/api.py:8302) | .venv/lib/python3.14/site-packages/fastapi/applications.py:1120 | daemon/api.py:7553 |
| 2 | Route | GET,HEAD | `/docs/oauth2-redirect` | swagger_ui_redirect | False | - | .venv/lib/python3.14/site-packages/fastapi/applications.py:1138 | daemon/api.py:7553 |
| 3 | Route | GET,HEAD | `/redoc` | redoc_html | True | exact pass _tag_route_classes (daemon/api.py:8302) | .venv/lib/python3.14/site-packages/fastapi/applications.py:1148 | daemon/api.py:7553 |
| 4 | APIRoute | GET | `/api/health` | health_check | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/api.py:7704 | daemon/api.py:7970 |
| 5 | APIRoute | GET | `/api/info` | get_info | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/api.py:7745 | daemon/api.py:7970 |
| 6 | APIRoute | GET | `/api/agents` | list_agents | False | - | daemon/routers/agents.py:31 | daemon/api.py:7970 |
| 7 | APIRoute | POST | `/api/agents` | create_agent | False | - | daemon/routers/agents.py:64 | daemon/api.py:7970 |
| 8 | APIRoute | DELETE | `/api/agents/{agent_id}` | delete_agent | False | - | daemon/routers/agents.py:160 | daemon/api.py:7970 |
| 9 | APIRoute | POST | `/api/custom-agents` | create_custom_agent | False | - | daemon/auth/decorators.py:328 | daemon/api.py:7970 |
| 10 | APIRoute | GET | `/api/custom-agents` | list_custom_agents | False | - | daemon/auth/decorators.py:432 | daemon/api.py:7970 |
| 11 | APIRoute | GET | `/api/custom-agents/{user_name}` | get_custom_agent | False | - | daemon/auth/decorators.py:446 | daemon/api.py:7970 |
| 12 | APIRoute | DELETE | `/api/custom-agents/{user_name}` | delete_custom_agent | False | - | daemon/auth/decorators.py:469 | daemon/api.py:7970 |
| 13 | APIRoute | POST | `/api/instances` | create_instance | False | - | daemon/routers/instances.py:392 | daemon/api.py:7970 |
| 14 | APIRoute | GET | `/api/instances` | list_instances | False | - | daemon/routers/instances.py:480 | daemon/api.py:7970 |
| 15 | APIRoute | GET | `/api/instances/{instance_id}` | get_instance | False | - | daemon/routers/instances.py:724 | daemon/api.py:7970 |
| 16 | APIRoute | DELETE | `/api/instances/{instance_id}` | terminate_instance | False | - | daemon/routers/instances.py:776 | daemon/api.py:7970 |
| 17 | APIRoute | POST | `/api/instances/{instance_id}/pause` | pause_instance | False | - | daemon/routers/instances.py:869 | daemon/api.py:7970 |
| 18 | APIRoute | POST | `/api/instances/{instance_id}/resume` | resume_instance | False | - | daemon/routers/instances.py:900 | daemon/api.py:7970 |
| 19 | APIRoute | POST | `/api/instances/{instance_id}/watchover` | toggle_watchover | False | - | daemon/routers/instances.py:1141 | daemon/api.py:7970 |
| 20 | APIRoute | POST | `/api/instances/{instance_id}/answer` | answer_questions | False | - | daemon/routers/instances.py:1280 | daemon/api.py:7970 |
| 21 | APIRoute | GET | `/api/instances/{instance_id}/question` | get_pending_question | False | - | daemon/routers/instances.py:1338 | daemon/api.py:7970 |
| 22 | APIRoute | POST | `/api/instances/{instance_id}/question/dismiss` | dismiss_question | False | - | daemon/routers/instances.py:1430 | daemon/api.py:7970 |
| 23 | APIRoute | POST | `/api/instances/{instance_id}/stop` | stop_instance_deprecated | False | - | daemon/routers/instances.py:1516 | daemon/api.py:7970 |
| 24 | APIRoute | GET | `/api/instances/{instance_id}/messages` | get_messages | False | - | daemon/routers/instances.py:1558 | daemon/api.py:7970 |
| 25 | APIRoute | GET | `/api/instances/{instance_id}/commands/active` | get_active_command | False | - | daemon/routers/instances.py:1642 | daemon/api.py:7970 |
| 26 | APIRoute | GET | `/api/instances/{instance_id}/todos` | get_instance_todos | False | - | daemon/routers/instances.py:1735 | daemon/api.py:7970 |
| 27 | APIRoute | GET | `/api/instances/{instance_id}/todos/graph` | get_instance_todo_graph | False | - | daemon/routers/instances.py:1768 | daemon/api.py:7970 |
| 28 | APIRoute | POST | `/api/instances/{instance_id}/todos/edges` | add_todo_edge | False | - | daemon/routers/instances.py:1801 | daemon/api.py:7970 |
| 29 | APIRoute | DELETE | `/api/instances/{instance_id}/todos/edges` | remove_todo_edge | False | - | daemon/routers/instances.py:1861 | daemon/api.py:7970 |
| 30 | APIRoute | POST | `/api/instances/{instance_id}/todos/{node_id}/subtasks` | add_todo_subtask | False | - | daemon/routers/instances.py:1919 | daemon/api.py:7970 |
| 31 | APIRoute | PATCH | `/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id}` | update_todo_subtask | False | - | daemon/routers/instances.py:1992 | daemon/api.py:7970 |
| 32 | APIRoute | DELETE | `/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id}` | remove_todo_subtask | False | - | daemon/routers/instances.py:2080 | daemon/api.py:7970 |
| 33 | APIRoute | POST | `/api/instances/{instance_id}/todos/{node_id}/comment` | set_todo_comment | False | - | daemon/routers/instances.py:2138 | daemon/api.py:7970 |
| 34 | APIRoute | PUT | `/api/instances/{instance_id}/ui-prefs` | set_instance_ui_prefs | False | - | daemon/routers/instances.py:2251 | daemon/api.py:7970 |
| 35 | APIRoute | DELETE | `/api/instances/{instance_id}/ui-prefs` | delete_instance_ui_prefs | False | - | daemon/routers/instances.py:2303 | daemon/api.py:7970 |
| 36 | APIRoute | POST | `/api/instances/{instance_id}/messages` | send_message | False | - | daemon/routers/messages.py:214 | daemon/api.py:7970 |
| 37 | APIRoute | GET | `/api/instances/{instance_id}/injection` | get_pending_injection | False | - | daemon/routers/messages.py:842 | daemon/api.py:7970 |
| 38 | APIRoute | GET | `/api/instances/{instance_id}/messages/{message_id}` | get_message_status | False | - | daemon/routers/messages.py:892 | daemon/api.py:7970 |
| 39 | APIRoute | GET | `/api/instances/{instance_id}/events` | stream_events | False | - | daemon/routers/messages.py:1090 | daemon/api.py:7970 |
| 40 | APIRoute | GET | `/api/sources` | list_sources | False | - | daemon/routers/sources.py:130 | daemon/api.py:7970 |
| 41 | APIRoute | POST | `/api/sources` | create_source | False | - | daemon/routers/sources.py:162 | daemon/api.py:7970 |
| 42 | APIRoute | POST | `/api/sources/test` | test_source | False | - | daemon/routers/sources.py:308 | daemon/api.py:7970 |
| 43 | APIRoute | GET | `/api/sources/{source_id}` | get_source | False | - | daemon/routers/sources.py:351 | daemon/api.py:7970 |
| 44 | APIRoute | PUT | `/api/sources/{source_id}` | update_source | False | - | daemon/routers/sources.py:369 | daemon/api.py:7970 |
| 45 | APIRoute | DELETE | `/api/sources/{source_id}` | delete_source | False | - | daemon/routers/sources.py:464 | daemon/api.py:7970 |
| 46 | APIRoute | POST | `/api/sources/{source_id}/start` | start_source | False | - | daemon/routers/sources.py:508 | daemon/api.py:7970 |
| 47 | APIRoute | POST | `/api/sources/{source_id}/stop` | stop_source | False | - | daemon/routers/sources.py:612 | daemon/api.py:7970 |
| 48 | APIRoute | GET | `/api/sources/{source_id}/mappings` | list_mappings | False | - | daemon/routers/mappings.py:33 | daemon/api.py:7970 |
| 49 | APIRoute | POST | `/api/sources/{source_id}/mappings` | create_mapping | False | - | daemon/routers/mappings.py:67 | daemon/api.py:7970 |
| 50 | APIRoute | DELETE | `/api/sources/{source_id}/mappings/{mapping_id}` | delete_mapping | False | - | daemon/routers/mappings.py:183 | daemon/api.py:7970 |
| 51 | APIRoute | GET | `/api/schedules` | list_schedules | False | - | daemon/routers/schedules.py:126 | daemon/api.py:7970 |
| 52 | APIRoute | POST | `/api/schedules` | create_schedule | False | - | daemon/routers/schedules.py:224 | daemon/api.py:7970 |
| 53 | APIRoute | GET | `/api/schedules/{schedule_id}` | get_schedule_by_id | False | - | daemon/routers/schedules.py:319 | daemon/api.py:7970 |
| 54 | APIRoute | DELETE | `/api/schedules/{schedule_id}` | cancel_schedule | False | - | daemon/routers/schedules.py:398 | daemon/api.py:7970 |
| 55 | APIRoute | PUT | `/api/schedules/{schedule_id}` | update_schedule | False | - | daemon/routers/schedules.py:465 | daemon/api.py:7970 |
| 56 | APIRoute | POST | `/api/schedules/{schedule_id}/trigger` | trigger_schedule | False | - | daemon/routers/schedules.py:712 | daemon/api.py:7970 |
| 57 | APIRoute | POST | `/api/schedules/{schedule_id}/start` | start_schedule | False | - | daemon/routers/schedules.py:807 | daemon/api.py:7970 |
| 58 | APIRoute | POST | `/api/schedules/{schedule_id}/stop` | stop_schedule | False | - | daemon/routers/schedules.py:921 | daemon/api.py:7970 |
| 59 | APIRoute | GET | `/api/schedules/{schedule_id}/executions` | get_schedule_executions | False | - | daemon/routers/schedules.py:988 | daemon/api.py:7970 |
| 60 | APIRoute | POST | `/api/webhooks/{source_id}` | receive_webhook | False | - | daemon/routers/webhooks.py:24 | daemon/api.py:7970 |
| 61 | APIRoute | POST | `/api/jobs` | create_job | False | - | daemon/routers/jobs_crud.py:463 | daemon/api.py:7970 |
| 62 | APIRoute | GET | `/api/jobs/{job_id}` | get_job | False | - | daemon/routers/jobs_crud.py:674 | daemon/api.py:7970 |
| 63 | APIRoute | GET | `/api/jobs` | list_jobs | False | - | daemon/routers/jobs_crud.py:740 | daemon/api.py:7970 |
| 64 | APIRoute | DELETE | `/api/jobs/{job_id}` | delete_job | False | - | daemon/routers/jobs_management.py:94 | daemon/api.py:7970 |
| 65 | APIRoute | POST | `/api/jobs/{job_id}/cancel` | cancel_job_endpoint | False | - | daemon/routers/jobs_management.py:227 | daemon/api.py:7970 |
| 66 | APIRoute | POST | `/api/jobs/{job_id}/restore` | restore_job_endpoint | False | - | daemon/routers/jobs_management.py:356 | daemon/api.py:7970 |
| 67 | APIRoute | POST | `/api/jobs/{job_id}/retry` | retry_job | False | - | daemon/routers/jobs_management.py:442 | daemon/api.py:7970 |
| 68 | APIRoute | GET | `/api/jobs/cleanup/preflight` | cleanup_preflight | False | - | daemon/routers/jobs_management.py:604 | daemon/api.py:7970 |
| 69 | APIRoute | POST | `/api/jobs/cleanup` | cleanup_jobs | False | - | daemon/routers/jobs_management.py:838 | daemon/api.py:7970 |
| 70 | APIRoute | POST | `/api/jobs/defer-holders/{instance_id}/force-complete` | force_complete_defer_holder | False | - | daemon/routers/jobs_management.py:958 | daemon/api.py:7970 |
| 71 | APIRoute | POST | `/api/jobs/defer-holders/{instance_id}/resend-foreground` | resend_deferred_foreground | False | - | daemon/routers/jobs_management.py:1029 | daemon/api.py:7970 |
| 72 | APIRoute | POST | `/api/jobs/{work_id}/answer` | answer_questions_job | False | - | daemon/routers/jobs_management.py:1118 | daemon/api.py:7970 |
| 73 | APIRoute | GET | `/api/jobs/{job_id}/events` | stream_job_events | False | - | daemon/routers/jobs_streaming.py:324 | daemon/api.py:7970 |
| 74 | APIRoute | GET | `/api/work` | list_work | False | - | daemon/routers/work.py:109 | daemon/api.py:7970 |
| 75 | APIRoute | GET | `/api/missions` | list_missions | False | - | daemon/routers/missions.py:198 | daemon/api.py:7970 |
| 76 | APIRoute | GET | `/api/missions/{mission_id}` | get_mission | False | - | daemon/routers/missions.py:298 | daemon/api.py:7970 |
| 77 | APIRoute | POST | `/api/projects` | create_project | False | - | daemon/routers/projects.py:210 | daemon/api.py:7970 |
| 78 | APIRoute | GET | `/api/projects/{project_id}` | get_project | False | - | daemon/routers/projects.py:291 | daemon/api.py:7970 |
| 79 | APIRoute | GET | `/api/projects/{project_id}/vscode-folder` | get_vscode_folder | False | - | daemon/routers/projects.py:325 | daemon/api.py:7970 |
| 80 | APIRoute | GET | `/api/projects` | list_projects | False | - | daemon/routers/projects.py:396 | daemon/api.py:7970 |
| 81 | APIRoute | GET | `/api/projects/` | list_projects_trailing | False | - | daemon/routers/projects.py:431 | daemon/api.py:7970 |
| 82 | APIRoute | PATCH | `/api/projects/{project_id}/queue-status` | set_queue_status | False | - | daemon/routers/projects.py:460 | daemon/api.py:7970 |
| 83 | APIRoute | PUT | `/api/projects/{project_id}/metadata/{key}` | set_project_metadata | False | - | daemon/routers/projects.py:521 | daemon/api.py:7970 |
| 84 | APIRoute | POST | `/api/projects/{project_id}/pause-queue` | pause_queue | False | - | daemon/routers/projects.py:553 | daemon/api.py:7970 |
| 85 | APIRoute | POST | `/api/projects/{project_id}/resume-queue` | resume_queue | False | - | daemon/routers/projects.py:598 | daemon/api.py:7970 |
| 86 | APIRoute | GET | `/api/projects/{project_id}/history` | list_project_history | False | - | daemon/routers/projects.py:646 | daemon/api.py:7970 |
| 87 | APIRoute | POST | `/api/projects/{project_id}/history` | add_project_history | False | - | daemon/routers/projects.py:711 | daemon/api.py:7970 |
| 88 | APIRoute | GET | `/api/projects/{project_id}/history/search` | search_project_history | False | - | daemon/routers/projects.py:779 | daemon/api.py:7970 |
| 89 | APIRoute | DELETE | `/api/projects/{project_id}/history/{entry_id}` | delete_project_history | False | - | daemon/routers/projects.py:833 | daemon/api.py:7970 |
| 90 | APIRoute | DELETE | `/api/projects/{project_id}` | delete_project | False | - | daemon/routers/projects.py:886 | daemon/api.py:7970 |
| 91 | APIRoute | GET | `/api/projects/{project_id}/queues` | list_queues | False | - | daemon/routers/queues.py:159 | daemon/api.py:7970 |
| 92 | APIRoute | POST | `/api/projects/{project_id}/queues/ensure-system` | ensure_system_queues | False | - | daemon/routers/queues.py:189 | daemon/api.py:7970 |
| 93 | APIRoute | POST | `/api/projects/{project_id}/queues` | create_queue | False | - | daemon/routers/queues.py:242 | daemon/api.py:7970 |
| 94 | APIRoute | GET | `/api/projects/{project_id}/queues/{queue_id}` | get_queue | False | - | daemon/routers/queues.py:295 | daemon/api.py:7970 |
| 95 | APIRoute | PATCH | `/api/projects/{project_id}/queues/{queue_id}` | update_queue | False | - | daemon/routers/queues.py:330 | daemon/api.py:7970 |
| 96 | APIRoute | DELETE | `/api/projects/{project_id}/queues/{queue_id}` | delete_queue | False | - | daemon/routers/queues.py:400 | daemon/api.py:7970 |
| 97 | APIRoute | POST | `/api/projects/{project_id}/queues/{queue_id}/start` | start_queue | False | - | daemon/routers/queues.py:460 | daemon/api.py:7970 |
| 98 | APIRoute | POST | `/api/projects/{project_id}/queues/{queue_id}/stop` | stop_queue | False | - | daemon/routers/queues.py:510 | daemon/api.py:7970 |
| 99 | APIRoute | GET | `/api/queues/defer-blocked` | get_defer_blocked | False | - | daemon/routers/queues.py:605 | daemon/api.py:7970 |
| 100 | APIRoute | GET | `/api/skills` | list_skills | False | - | daemon/routers/skills.py:527 | daemon/api.py:7970 |
| 101 | APIRoute | POST | `/api/skills` | create_skill | False | - | daemon/routers/skills.py:595 | daemon/api.py:7970 |
| 102 | APIRoute | GET | `/api/skills/triggers` | list_triggers | False | - | daemon/routers/skills.py:632 | daemon/api.py:7970 |
| 103 | APIRoute | POST | `/api/skills/triggers` | create_trigger | False | - | daemon/routers/skills.py:675 | daemon/api.py:7970 |
| 104 | APIRoute | PUT | `/api/skills/triggers/{trigger_id}` | update_trigger | False | - | daemon/routers/skills.py:704 | daemon/api.py:7970 |
| 105 | APIRoute | DELETE | `/api/skills/triggers/{trigger_id}` | delete_trigger | False | - | daemon/routers/skills.py:743 | daemon/api.py:7970 |
| 106 | APIRoute | GET | `/api/skills/{skill_id}` | get_skill | False | - | daemon/routers/skills.py:768 | daemon/api.py:7970 |
| 107 | APIRoute | GET | `/api/skills/{skill_id}/view` | view_skill | False | - | daemon/routers/skills.py:869 | daemon/api.py:7970 |
| 108 | APIRoute | PUT | `/api/skills/{skill_id}` | update_skill | False | - | daemon/routers/skills.py:904 | daemon/api.py:7970 |
| 109 | APIRoute | DELETE | `/api/skills/{skill_id}` | delete_skill | False | - | daemon/routers/skills.py:982 | daemon/api.py:7970 |
| 110 | APIRoute | POST | `/api/skills/{skill_id}/deactivate` | deactivate_skill | False | - | daemon/routers/skills.py:1018 | daemon/api.py:7970 |
| 111 | APIRoute | POST | `/api/skills/search` | search_skills | False | - | daemon/routers/skills.py:1068 | daemon/api.py:7970 |
| 112 | APIRoute | GET | `/api/skills/{skill_id}/lineage` | get_lineage | False | - | daemon/routers/skills.py:1098 | daemon/api.py:7970 |
| 113 | APIRoute | GET | `/api/skills/{skill_id}/metrics` | get_skill_metrics_endpoint | False | - | daemon/routers/skills.py:1162 | daemon/api.py:7970 |
| 114 | APIRoute | GET | `/api/skills/{skill_id}/usage` | get_usage | False | - | daemon/routers/skills.py:1197 | daemon/api.py:7970 |
| 115 | APIRoute | GET | `/api/skills/{skill_id}/usage-records` | get_usage_records | False | - | daemon/routers/skills.py:1227 | daemon/api.py:7970 |
| 116 | APIRoute | POST | `/api/skills/{skill_id}/feedback` | post_feedback | False | - | daemon/routers/skills.py:1301 | daemon/api.py:7970 |
| 117 | APIRoute | POST | `/api/skills/{skill_id}/fix` | post_fix | False | - | daemon/routers/skills.py:1365 | daemon/api.py:7970 |
| 118 | APIRoute | GET | `/api/skills/{skill_id}/ab-test` | get_ab_test | False | - | daemon/routers/skills.py:1510 | daemon/api.py:7970 |
| 119 | APIRoute | GET | `/api/skills/{skill_id}/ab-test/stats` | get_ab_test_stats | False | - | daemon/routers/skills.py:1555 | daemon/api.py:7970 |
| 120 | APIRoute | POST | `/api/skills/{skill_id}/ab-test/resolve` | resolve_ab_test | False | - | daemon/routers/skills.py:1624 | daemon/api.py:7970 |
| 121 | APIRoute | GET | `/api/skills/ab-tests/stalled` | list_stalled_ab_tests | False | - | daemon/routers/skills.py:1954 | daemon/api.py:7970 |
| 122 | APIRoute | POST | `/api/skills/{skill_id}/share` | share_skill | False | - | daemon/routers/skills.py:1975 | daemon/api.py:7970 |
| 123 | APIRoute | GET | `/api/projects/{project_id}/dlq` | list_dlq | False | - | daemon/routers/dlq.py:246 | daemon/api.py:7970 |
| 124 | APIRoute | POST | `/api/projects/{project_id}/dlq/replay-all` | replay_all_dlq | False | - | daemon/routers/dlq.py:292 | daemon/api.py:7970 |
| 125 | APIRoute | GET | `/api/projects/{project_id}/dlq/{dlq_id}` | get_dlq_item | False | - | daemon/routers/dlq.py:383 | daemon/api.py:7970 |
| 126 | APIRoute | POST | `/api/projects/{project_id}/dlq/{dlq_id}/replay` | replay_dlq_item | False | - | daemon/routers/dlq.py:431 | daemon/api.py:7970 |
| 127 | APIRoute | DELETE | `/api/projects/{project_id}/dlq/{dlq_id}` | delete_dlq_item | False | - | daemon/routers/dlq.py:533 | daemon/api.py:7970 |
| 128 | APIRoute | DELETE | `/api/projects/{project_id}/dlq` | cleanup_dlq | False | - | daemon/routers/dlq.py:600 | daemon/api.py:7970 |
| 129 | APIRoute | GET | `/api/mcp-servers` | list_mcp_servers | False | - | daemon/routers/mcp_servers.py:615 | daemon/api.py:7970 |
| 130 | APIRoute | POST | `/api/mcp-servers/test-connection` | test_mcp_server_connection | False | - | daemon/routers/mcp_servers.py:626 | daemon/api.py:7970 |
| 131 | APIRoute | POST | `/api/mcp-servers` | create_mcp_server | False | - | daemon/routers/mcp_servers.py:764 | daemon/api.py:7970 |
| 132 | APIRoute | GET | `/api/mcp-servers/builtin-templates` | list_builtin_templates | False | - | daemon/routers/mcp_servers.py:834 | daemon/api.py:7970 |
| 133 | APIRoute | POST | `/api/mcp-servers/configure-builtin` | configure_builtin_server | False | - | daemon/routers/mcp_servers.py:849 | daemon/api.py:7970 |
| 134 | APIRoute | GET | `/api/mcp-servers/{server_id}` | get_mcp_server | False | - | daemon/routers/mcp_servers.py:1078 | daemon/api.py:7970 |
| 135 | APIRoute | PUT | `/api/mcp-servers/{server_id}` | update_mcp_server | False | - | daemon/routers/mcp_servers.py:1099 | daemon/api.py:7970 |
| 136 | APIRoute | DELETE | `/api/mcp-servers/{server_id}` | delete_mcp_server | False | - | daemon/routers/mcp_servers.py:1191 | daemon/api.py:7970 |
| 137 | APIRoute | POST | `/api/mcp-servers/{server_id}/reset-builtin` | reset_builtin_server | False | - | daemon/routers/mcp_servers.py:1253 | daemon/api.py:7970 |
| 138 | APIRoute | GET | `/api/notifications/stream` | stream_notifications | False | - | daemon/routers/notifications.py:29 | daemon/api.py:7970 |
| 139 | APIRoute | GET | `/api/migration/availability` | get_availability | False | - | daemon/routers/migration.py:120 | daemon/api.py:7970 |
| 140 | APIRoute | POST | `/api/migration/start` | start_migration | False | - | daemon/routers/migration.py:134 | daemon/api.py:7970 |
| 141 | APIRoute | GET | `/api/migration/status` | get_status | False | - | daemon/routers/migration.py:188 | daemon/api.py:7970 |
| 142 | APIRoute | POST | `/api/migration/cancel` | cancel_migration | False | - | daemon/routers/migration.py:197 | daemon/api.py:7970 |
| 143 | APIRoute | GET | `/api/migration/events` | migration_events | False | - | daemon/routers/migration.py:223 | daemon/api.py:7970 |
| 144 | APIRoute | POST | `/api/database/switch` | switch_database | False | - | daemon/routers/database.py:67 | daemon/api.py:7970 |
| 145 | APIRoute | GET | `/api/settings/language` | get_language | False | - | daemon/routers/settings.py:233 | daemon/api.py:7970 |
| 146 | APIRoute | PUT | `/api/settings/language` | set_language | False | - | daemon/routers/settings.py:242 | daemon/api.py:7970 |
| 147 | APIRoute | GET | `/api/settings/timezone` | get_timezone | False | - | daemon/routers/settings.py:267 | daemon/api.py:7970 |
| 148 | APIRoute | PUT | `/api/settings/timezone` | set_timezone | False | - | daemon/routers/settings.py:281 | daemon/api.py:7970 |
| 149 | APIRoute | GET | `/api/settings/timezones` | list_timezone_options | False | - | daemon/routers/settings.py:319 | daemon/api.py:7970 |
| 150 | APIRoute | GET | `/api/settings/editor` | get_editor | False | - | daemon/routers/settings.py:342 | daemon/api.py:7970 |
| 151 | APIRoute | PUT | `/api/settings/editor` | set_editor | False | - | daemon/routers/settings.py:362 | daemon/api.py:7970 |
| 152 | APIRoute | GET | `/api/settings/editor/status` | get_editor_status | False | - | daemon/routers/settings.py:448 | daemon/api.py:7970 |
| 153 | APIRoute | GET | `/api/settings/vscode/status` | get_vscode_status_alias | False | - | daemon/routers/settings.py:462 | daemon/api.py:7970 |
| 154 | APIRoute | POST | `/api/settings/vscode/start` | post_vscode_start | False | - | daemon/routers/settings.py:468 | daemon/api.py:7970 |
| 155 | APIRoute | POST | `/api/settings/vscode/stop` | post_vscode_stop | False | - | daemon/routers/settings.py:495 | daemon/api.py:7970 |
| 156 | APIRoute | GET | `/api/settings/default-agent-versions` | get_default_agent_versions | False | - | daemon/routers/settings.py:510 | daemon/api.py:7970 |
| 157 | APIRoute | PUT | `/api/settings/default-agent-versions` | set_default_agent_version | False | - | daemon/routers/settings.py:565 | daemon/api.py:7970 |
| 158 | APIRoute | GET | `/api/settings/blueprint-peak-hours` | get_blueprint_peak_hours | False | - | daemon/routers/settings.py:643 | daemon/api.py:7970 |
| 159 | APIRoute | PUT | `/api/settings/blueprint-peak-hours` | set_blueprint_peak_hours | False | - | daemon/routers/settings.py:691 | daemon/api.py:7970 |
| 160 | APIRoute | GET | `/api/settings/plane` | get_plane_config | False | - | daemon/routers/settings.py:727 | daemon/api.py:7970 |
| 161 | APIRoute | GET | `/api/settings/snapshot-create` | get_snapshot_create_preference | False | - | daemon/routers/settings.py:754 | daemon/api.py:7970 |
| 162 | APIRoute | PUT | `/api/settings/snapshot-create` | set_snapshot_create_preference | False | - | daemon/routers/settings.py:768 | daemon/api.py:7970 |
| 163 | APIRoute | GET | `/api/settings/snapshot-usage-metrics` | get_snapshot_usage_metrics_deprecated | False | - | daemon/routers/settings.py:815 | daemon/api.py:7970 |
| 164 | APIRoute | GET | `/api/settings/daemon` | get_daemon_settings | False | - | daemon/routers/settings.py:967 | daemon/api.py:7970 |
| 165 | APIRoute | PUT | `/api/settings/daemon/{key}` | put_daemon_setting | False | - | daemon/routers/settings.py:990 | daemon/api.py:7970 |
| 166 | APIRoute | DELETE | `/api/settings/daemon/{key}` | delete_daemon_setting | False | - | daemon/routers/settings.py:1044 | daemon/api.py:7970 |
| 167 | APIRoute | GET | `/api/settings/ari-managing-empyrea` | get_ari_managing_empyrea | False | - | daemon/routers/settings.py:1078 | daemon/api.py:7970 |
| 168 | APIRoute | GET | `/api/snapshots` | list_snapshots | False | - | daemon/routers/snapshots.py:129 | daemon/api.py:7970 |
| 169 | APIRoute | GET | `/api/snapshots/metrics` | get_snapshot_metrics | False | - | daemon/routers/snapshots.py:257 | daemon/api.py:7970 |
| 170 | APIRoute | GET | `/api/snapshots/{snapshot_id}` | get_snapshot | False | - | daemon/routers/snapshots.py:309 | daemon/api.py:7970 |
| 171 | APIRoute | GET | `/api/resources/live` | get_live | False | - | daemon/routers/resources.py:291 | daemon/api.py:7970 |
| 172 | APIRoute | GET | `/api/resources/history` | get_history | False | - | daemon/routers/resources.py:473 | daemon/api.py:7970 |
| 173 | APIRoute | GET | `/api/resources/self-cost` | get_self_cost | False | - | daemon/routers/resources.py:709 | daemon/api.py:7970 |
| 174 | APIRoute | GET | `/api/resources/traceback` | get_traceback | False | - | daemon/routers/resources.py:998 | daemon/api.py:7970 |
| 175 | APIRoute | GET | `/api/resources/anomalies` | get_anomalies | False | - | daemon/routers/resources.py:1095 | daemon/api.py:7970 |
| 176 | APIRoute | GET | `/api/resources/anomalies/{anomaly_id}/evidence` | get_anomaly_evidence | False | - | daemon/routers/resources.py:1136 | daemon/api.py:7970 |
| 177 | APIRoute | GET | `/api/resources/control-capabilities` | get_control_capabilities | False | - | daemon/routers/resources.py:1214 | daemon/api.py:7970 |
| 178 | APIRoute | POST | `/api/resources/profile` | post_profile | False | - | daemon/routers/resources.py:1340 | daemon/api.py:7970 |
| 179 | APIRoute | GET | `/api/resources/ram-guard` | get_ram_guard_status | False | - | daemon/routers/resources.py:1460 | daemon/api.py:7970 |
| 180 | APIRoute | GET | `/api/skill-bank` | list_items | False | - | daemon/routers/skill_bank.py:91 | daemon/api.py:7970 |
| 181 | APIRoute | POST | `/api/skill-bank` | create_item | False | - | daemon/routers/skill_bank.py:111 | daemon/api.py:7970 |
| 182 | APIRoute | GET | `/api/skill-bank/{item_id}` | get_item | False | - | daemon/routers/skill_bank.py:136 | daemon/api.py:7970 |
| 183 | APIRoute | PUT | `/api/skill-bank/{item_id}` | update_item | False | - | daemon/routers/skill_bank.py:147 | daemon/api.py:7970 |
| 184 | APIRoute | DELETE | `/api/skill-bank/{item_id}` | delete_item | False | - | daemon/routers/skill_bank.py:165 | daemon/api.py:7970 |
| 185 | APIRoute | GET | `/api/projects/{project_id}/blueprints` | list_blueprints | False | - | daemon/routers/blueprints.py:314 | daemon/api.py:7970 |
| 186 | APIRoute | POST | `/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild` | rebuild_single_blueprint | False | - | daemon/routers/blueprints.py:356 | daemon/api.py:7970 |
| 187 | APIRoute | GET | `/api/projects/{project_id}/blueprints/{blueprint_id}` | get_blueprint | False | - | daemon/routers/blueprints.py:472 | daemon/api.py:7970 |
| 188 | APIRoute | POST | `/api/projects/{project_id}/blueprints` | create_blueprint | False | - | daemon/routers/blueprints.py:491 | daemon/api.py:7970 |
| 189 | APIRoute | POST | `/api/projects/{project_id}/blueprints/initialize` | initialize_project_blueprints | False | - | daemon/routers/blueprints.py:529 | daemon/api.py:7970 |
| 190 | APIRoute | POST | `/api/projects/{project_id}/blueprints/rebuild` | rebuild_project_blueprints | False | - | daemon/routers/blueprints.py:601 | daemon/api.py:7970 |
| 191 | APIRoute | POST | `/api/projects/{project_id}/blueprints/update` | update_project_blueprints | False | - | daemon/routers/blueprints.py:690 | daemon/api.py:7970 |
| 192 | APIRoute | POST | `/api/projects/{project_id}/blueprints/scan` | trigger_blueprint_scan | False | - | daemon/routers/blueprints.py:779 | daemon/api.py:7970 |
| 193 | APIRoute | PUT | `/api/projects/{project_id}/blueprints/{blueprint_id}` | update_blueprint | False | - | daemon/routers/blueprints.py:814 | daemon/api.py:7970 |
| 194 | APIRoute | DELETE | `/api/projects/{project_id}/blueprints/{blueprint_id}` | delete_blueprint | False | - | daemon/routers/blueprints.py:868 | daemon/api.py:7970 |
| 195 | APIRoute | GET | `/api/projects/{project_id}/blueprints/{blueprint_id}/revisions` | list_blueprint_revisions | False | - | daemon/routers/blueprints.py:897 | daemon/api.py:7970 |
| 196 | APIRoute | GET | `/api/workspace/{project_id}/tree` | get_file_tree | False | - | daemon/routers/workspace.py:66 | daemon/api.py:7970 |
| 197 | APIRoute | GET | `/api/workspace/{project_id}/file` | get_file_content | False | - | daemon/routers/workspace.py:82 | daemon/api.py:7970 |
| 198 | APIRoute | PUT | `/api/workspace/{project_id}/file` | put_file_content | False | - | daemon/routers/workspace.py:111 | daemon/api.py:7970 |
| 199 | APIRoute | GET | `/api/workspace/{project_id}/diff` | get_file_diff | False | - | daemon/routers/workspace.py:149 | daemon/api.py:7970 |
| 200 | APIRoute | GET | `/api/workspace/{project_id}/events` | stream_file_events | False | - | daemon/routers/workspace.py:166 | daemon/api.py:7970 |
| 201 | APIRoute | POST | `/api/recovery/recover_report_delivery` | recover_report_delivery | False | - | daemon/routers/recovery.py:39 | daemon/api.py:7970 |
| 202 | APIRoute | GET | `/api/maintenance/checkpoint-cleanup/availability` | get_availability | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/routers/maintenance.py:135 | daemon/api.py:7970 |
| 203 | APIRoute | GET | `/api/maintenance/checkpoint-cleanup/status` | get_status | False | - | daemon/routers/maintenance.py:174 | daemon/api.py:7970 |
| 204 | APIRoute | POST | `/api/maintenance/checkpoint-cleanup/dry-run` | post_dry_run | False | - | daemon/routers/maintenance.py:210 | daemon/api.py:7970 |
| 205 | APIRoute | POST | `/api/maintenance/checkpoint-cleanup/execute` | post_execute | False | - | daemon/routers/maintenance.py:251 | daemon/api.py:7970 |
| 206 | APIRoute | GET | `/api/maintenance/checkpoint-cleanup/runs/{run_id}` | get_run | False | - | daemon/routers/maintenance.py:307 | daemon/api.py:7970 |
| 207 | APIRoute | GET | `/api/wedge-captures` | list_captures | False | - | daemon/routers/wedge_capture.py:159 | daemon/api.py:7970 |
| 208 | APIRoute | GET | `/api/wedge-captures/status` | get_status | False | - | daemon/routers/wedge_capture.py:231 | daemon/api.py:7970 |
| 209 | APIRoute | POST | `/api/wedge-captures/capture` | post_capture | False | - | daemon/routers/wedge_capture.py:268 | daemon/api.py:7970 |
| 210 | APIRoute | GET | `/api/wedge-captures/{capture_id}` | get_capture | False | - | daemon/routers/wedge_capture.py:335 | daemon/api.py:7970 |
| 211 | APIRoute | GET | `/api/metrics` | get_metrics | False | - | daemon/routers/metrics.py:158 | daemon/api.py:7970 |
| 212 | APIRoute | GET | `/api/metrics/families` | get_metrics_families | False | - | daemon/routers/metrics.py:649 | daemon/api.py:7970 |
| 213 | APIRoute | GET | `/api/metrics/snapshot` | get_metrics_snapshot | False | - | daemon/routers/metrics.py:706 | daemon/api.py:7970 |
| 214 | APIRoute | GET | `/api/metrics/series` | get_metrics_series | False | - | daemon/routers/metrics.py:784 | daemon/api.py:7970 |
| 215 | APIRoute | GET | `/api/metrics/capture-lane` | get_capture_lane_counters | False | - | daemon/routers/metrics.py:922 | daemon/api.py:7970 |
| 216 | APIRoute | GET | `/api/nest-reports/clusters` | list_nest_report_clusters | False | - | daemon/routers/nest_reports.py:278 | daemon/api.py:7970 |
| 217 | APIRoute | GET | `/api/nest-reports/clusters/{cluster_id}` | get_nest_report_cluster | False | - | daemon/routers/nest_reports.py:365 | daemon/api.py:7970 |
| 218 | APIRoute | GET | `/api/instances/{instance_id}/rooms` | list_instance_rooms | False | - | daemon/routers/rooms.py:222 | daemon/api.py:7970 |
| 219 | APIRoute | GET | `/api/rooms` | list_rooms | False | - | daemon/routers/rooms.py:310 | daemon/api.py:7970 |
| 220 | APIRoute | GET | `/api/rooms/{room_id}/messages` | read_room_messages | False | - | daemon/routers/rooms.py:457 | daemon/api.py:7970 |
| 221 | APIRoute | GET | `/api/tool-usage/summary` | get_tool_usage_summary | False | - | daemon/routers/tool_usage.py:115 | daemon/api.py:7970 |
| 222 | APIRoute | GET | `/api/tool-usage/daily` | get_tool_usage_daily | False | - | daemon/routers/tool_usage.py:167 | daemon/api.py:7970 |
| 223 | APIRoute | GET | `/api/maintenance-reports` | list_maintenance_reports | False | - | daemon/routers/maintenance_reports.py:352 | daemon/api.py:7970 |
| 224 | APIRoute | HEAD | `/api/maintenance-reports` | head_maintenance_reports | False | - | daemon/routers/maintenance_reports.py:381 | daemon/api.py:7970 |
| 225 | APIRoute | POST | `/api/plane/sync/{project_id}` | sync_project | False | - | daemon/routers/plane.py:85 | daemon/api.py:7970 |
| 226 | APIRoute | POST | `/api/tmp_images` | upload_images | False | - | daemon/routers/tmp_images.py:243 | daemon/api.py:7970 |
| 227 | APIRoute | GET | `/api/tmp_images/{image_id_or_ref:path}` | serve_image | False | - | daemon/routers/tmp_images.py:366 | daemon/api.py:7970 |
| 228 | APIRoute | DELETE | `/api/tmp_images/{image_id_or_ref:path}` | delete_image | False | - | daemon/routers/tmp_images.py:448 | daemon/api.py:7970 |
| 229 | APIRoute | GET | `/api/tmp_images` | debug_listing | False | - | daemon/routers/tmp_images.py:479 | daemon/api.py:7970 |
| 230 | APIRoute | GET | `/api/prompts/versions` | list_versions | False | - | daemon/auth/decorators.py:444 | daemon/api.py:7970 |
| 231 | APIRoute | GET | `/api/prompts/versions/{version_id}` | get_version | False | - | daemon/auth/decorators.py:544 | daemon/api.py:7970 |
| 232 | APIRoute | GET | `/api/prompts/versions/{version_id}/diff` | diff_version | False | - | daemon/auth/decorators.py:560 | daemon/api.py:7970 |
| 233 | APIRoute | POST | `/api/prompts/versions/{version_id}/approve` | approve_version | False | - | daemon/auth/decorators.py:616 | daemon/api.py:7970 |
| 234 | APIRoute | POST | `/api/prompts/versions/{version_id}/reject` | reject_version | False | - | daemon/auth/decorators.py:663 | daemon/api.py:7970 |
| 235 | APIRoute | POST | `/api/prompts/versions/{version_id}/submit` | submit_version | False | - | daemon/auth/decorators.py:700 | daemon/api.py:7970 |
| 236 | APIRoute | POST | `/api/prompts/versions/{version_id}/retract` | retract_version | False | - | daemon/auth/decorators.py:735 | daemon/api.py:7970 |
| 237 | APIRoute | POST | `/api/prompts/versions` | create_version | False | - | daemon/auth/decorators.py:801 | daemon/api.py:7970 |
| 238 | APIRoute | POST | `/api/prompts/selections` | set_selection | False | - | daemon/auth/decorators.py:828 | daemon/api.py:7970 |
| 239 | APIRoute | DELETE | `/api/prompts/selections/{agent_id}/{version_tag}/{artifact}` | clear_selection | False | - | daemon/auth/decorators.py:867 | daemon/api.py:7970 |
| 240 | APIRoute | GET | `/api/prompts/effective/{agent_id}/{version_tag}/{artifact}` | get_effective | False | - | daemon/auth/decorators.py:889 | daemon/api.py:7970 |
| 241 | APIRoute | GET | `/api/prompts/audit` | list_audit | False | - | daemon/auth/decorators.py:915 | daemon/api.py:7970 |
| 242 | APIRoute | PATCH | `/api/prompts/versions/{version_id}` | update_version_content | False | - | daemon/auth/decorators.py:991 | daemon/api.py:7970 |
| 243 | APIRoute | DELETE | `/api/prompts/versions/{version_id}` | delete_version | False | - | daemon/auth/decorators.py:1036 | daemon/api.py:7970 |
| 244 | APIRoute | GET | `/api/prompts/pending-count` | pending_count | False | - | daemon/auth/decorators.py:1078 | daemon/api.py:7970 |
| 245 | APIRoute | GET | `/api/memoir/persona/pending` | list_pending_versions | False | - | daemon/auth/decorators.py:122 | daemon/api.py:7970 |
| 246 | APIRoute | POST | `/api/memoir/persona/{version_id}/approve` | approve_persona_version | False | - | daemon/auth/decorators.py:143 | daemon/api.py:7970 |
| 247 | APIRoute | POST | `/api/memoir/persona/{version_id}/reject` | reject_persona_version | False | - | daemon/auth/decorators.py:179 | daemon/api.py:7970 |
| 248 | APIRoute | GET | `/api/engine/jobs` | list_engine_jobs | False | - | daemon/routers/engine.py:201 | daemon/api.py:7970 |
| 249 | APIRoute | GET | `/api/engine/jobs/{job_id}` | get_engine_job | False | - | daemon/routers/engine.py:269 | daemon/api.py:7970 |
| 250 | APIRoute | GET | `/api/engine/events` | list_engine_events | False | - | daemon/routers/engine.py:320 | daemon/api.py:7970 |
| 251 | APIRoute | GET | `/api/mcps-gateway/machines` | list_machines | False | - | daemon/auth/decorators.py:148 | daemon/api.py:7970 |
| 252 | APIRoute | GET | `/api/mcps-gateway/sessions` | list_sessions | False | - | daemon/auth/decorators.py:187 | daemon/api.py:7970 |
| 253 | APIRoute | GET | `/api/mcps-gateway/audit` | list_audit | False | - | daemon/auth/decorators.py:227 | daemon/api.py:7970 |
| 254 | Mount | - | `/api/mcp/kb/sse` | None | False | - | - | daemon/api.py:7992 |
| 255 | Mount | - | `/api/mcp/kb` | None | False | - | - | daemon/api.py:7993 |
| 256 | APIRoute | GET | `/` | serve_ui | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/api.py:7996 | - |
| 257 | APIRoute | GET | `/livez` | liveness_probe | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/api.py:8014 | - |
| 258 | APIRoute | GET | `/readyz` | readiness_probe | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/api.py:8030 | - |
| 259 | APIRoute | GET | `/views/public/interactive/{view_id}/state` | get_interactive_state | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_view_interactive.py:745 | daemon/api.py:8194 |
| 260 | APIRoute | POST | `/views/public/interactive/{view_id}/answer` | save_interactive_answer | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_view_interactive.py:772 | daemon/api.py:8194 |
| 261 | APIRoute | POST | `/views/public/interactive/{view_id}/commit` | commit_interactive_answers | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_view_interactive.py:812 | daemon/api.py:8194 |
| 262 | APIRoute | POST | `/views/public/interactive/{view_id}/notify` | notify_interactive_creator | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_view_interactive.py:869 | daemon/api.py:8194 |
| 263 | APIRoute | GET | `/views/assets/mermaid/mermaid.min.js` | get_mermaid_asset | False | - | daemon/routers/live_views.py:2303 | daemon/api.py:8215 |
| 264 | APIRoute | HEAD | `/views/assets/mermaid/mermaid.min.js` | head_mermaid_asset | False | - | daemon/routers/live_views.py:2326 | daemon/api.py:8215 |
| 265 | APIRoute | GET | `/views/public/assets/mermaid/mermaid.min.js` | get_public_mermaid_asset | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:2447 | daemon/api.py:8215 |
| 266 | APIRoute | HEAD | `/views/public/assets/mermaid/mermaid.min.js` | head_public_mermaid_asset | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:2462 | daemon/api.py:8215 |
| 267 | APIRoute | GET | `/views/public/board/index.html` | get_public_board | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:3224 | daemon/api.py:8215 |
| 268 | APIRoute | HEAD | `/views/public/board/index.html` | head_public_board | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:3254 | daemon/api.py:8215 |
| 269 | APIRoute | GET | `/views/public/{root_name}/{rel_path:path}` | get_public_view | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:3275 | daemon/api.py:8215 |
| 270 | APIRoute | HEAD | `/views/public/{root_name}/{rel_path:path}` | head_public_view | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:3281 | daemon/api.py:8215 |
| 271 | APIRoute | POST | `/views/public/{root_name}/{rel_path:path}` | post_public_verify | True | prefix pass _tag_routes_by_path_public (daemon/api.py:8240) | daemon/routers/live_views.py:3287 | daemon/api.py:8215 |
| 272 | APIRoute | HEAD | `/views/{root_name}/{rel_path:path}` | head_view | False | - | daemon/routers/live_views.py:3293 | daemon/api.py:8215 |
| 273 | APIRoute | GET | `/views/{root_name}/{rel_path:path}` | get_view | False | - | daemon/routers/live_views.py:3431 | daemon/api.py:8215 |
| 274 | APIRoute | GET | `/views/livez` | live_views_livez | True | exact pass _tag_route_classes (daemon/api.py:8302) | daemon/api.py:8242 | - |
| 275 | APIRoute | GET | `/{path:path}` | serve_ui_assets | False | - | daemon/api.py:8266 | - |

## Middleware (app.user_middleware order)

0. HostCaptureMiddleware {}
1. SelectiveAccessLogMiddleware {}
2. ResponseGzipMiddleware {}
3. CORSMiddleware {}

## Registration events (raw)

- include_router site=daemon/routers/jobs.py:44 path=/jobs prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:44 path=/jobs/{job_id} prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:44 path=/jobs prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/{job_id} prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/{job_id}/cancel prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/{job_id}/restore prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/{job_id}/retry prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/cleanup/preflight prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/cleanup prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/defer-holders/{instance_id}/force-complete prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:45 path=/jobs/{work_id}/answer prefix_kw=None router_prefix=/jobs
- include_router site=daemon/routers/jobs.py:46 path=/jobs/{job_id}/events prefix_kw=None router_prefix=/jobs
- add_route site=daemon/api.py:7553 path=/openapi.json prefix_kw=None router_prefix=None
- add_route site=daemon/api.py:7553 path=/docs prefix_kw=None router_prefix=None
- add_route site=daemon/api.py:7553 path=/docs/oauth2-redirect prefix_kw=None router_prefix=None
- add_route site=daemon/api.py:7553 path=/redoc prefix_kw=None router_prefix=None
- include_router site=daemon/api.py:7768 path=/api/agents prefix_kw=None router_prefix=/agents
- include_router site=daemon/api.py:7768 path=/api/agents prefix_kw=None router_prefix=/agents
- include_router site=daemon/api.py:7768 path=/api/agents/{agent_id} prefix_kw=None router_prefix=/agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7770 path=/api/instances prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/pause prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/resume prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/watchover prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/answer prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/question prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/question/dismiss prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/stop prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/commands/active prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/graph prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/subtasks prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/comment prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/injection prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/messages/{message_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/events prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7772 path=/api/sources prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/test prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id}/start prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id}/stop prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7773 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7773 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7773 path=/api/sources/{source_id}/mappings/{mapping_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7774 path=/api/schedules prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/trigger prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/start prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/stop prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/executions prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7775 path=/api/webhooks/{source_id} prefix_kw=None router_prefix=/webhooks
- include_router site=daemon/api.py:7776 path=/api/jobs prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id} prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id} prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/cancel prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/restore prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/retry prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/cleanup/preflight prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/cleanup prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/defer-holders/{instance_id}/force-complete prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{work_id}/answer prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/events prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7777 path=/api/work prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7778 path=/api/missions prefix_kw=None router_prefix=/missions
- include_router site=daemon/api.py:7778 path=/api/missions/{mission_id} prefix_kw=None router_prefix=/missions
- include_router site=daemon/api.py:7779 path=/api/projects prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/vscode-folder prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/ prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/queue-status prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/metadata/{key} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/pause-queue prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/resume-queue prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history/search prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history/{entry_id} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/ensure-system prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id}/start prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id}/stop prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7781 path=/api/queues/defer-blocked prefix_kw=None router_prefix=/queues
- include_router site=daemon/api.py:7782 path=/api/skills prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/view prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/deactivate prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/search prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/lineage prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/metrics prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/usage prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/usage-records prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/feedback prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/fix prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/ab-test prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/ab-test/stats prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/ab-test/resolve prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/ab-tests/stalled prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/share prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/replay-all prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/{dlq_id}/replay prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7784 path=/api/mcp-servers prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/test-connection prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/builtin-templates prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/configure-builtin prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id}/reset-builtin prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7785 path=/api/notifications/stream prefix_kw=None router_prefix=/notifications
- include_router site=daemon/api.py:7786 path=/api/migration/availability prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/start prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/status prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/cancel prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/events prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7787 path=/api/database/switch prefix_kw=None router_prefix=/database
- include_router site=daemon/api.py:7788 path=/api/settings/language prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/language prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/timezone prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/timezone prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/timezones prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/editor prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/editor prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/editor/status prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/vscode/status prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/vscode/start prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/vscode/stop prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/plane prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/snapshot-usage-metrics prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/daemon prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/ari-managing-empyrea prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7789 path=/api/snapshots prefix_kw=None router_prefix=/snapshots
- include_router site=daemon/api.py:7789 path=/api/snapshots/metrics prefix_kw=None router_prefix=/snapshots
- include_router site=daemon/api.py:7789 path=/api/snapshots/{snapshot_id} prefix_kw=None router_prefix=/snapshots
- include_router site=daemon/api.py:7790 path=/api/resources/live prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/history prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/self-cost prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/traceback prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/anomalies prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/anomalies/{anomaly_id}/evidence prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/control-capabilities prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/profile prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/ram-guard prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7791 path=/api/skill-bank prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/initialize prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/rebuild prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/update prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/scan prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id}/revisions prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/tree prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/diff prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/events prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7794 path=/api/recovery/recover_report_delivery prefix_kw=None router_prefix=/recovery
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/availability prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/status prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/dry-run prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/execute prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/runs/{run_id} prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7807 path=/api/wedge-captures prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7807 path=/api/wedge-captures/status prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7807 path=/api/wedge-captures/capture prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7807 path=/api/wedge-captures/{capture_id} prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7813 path=/api/metrics prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/families prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/snapshot prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/series prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/capture-lane prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7827 path=/api/nest-reports/clusters prefix_kw=None router_prefix=/nest-reports
- include_router site=daemon/api.py:7827 path=/api/nest-reports/clusters/{cluster_id} prefix_kw=None router_prefix=/nest-reports
- include_router site=daemon/api.py:7832 path=/api/instances/{instance_id}/rooms prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7832 path=/api/rooms prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7832 path=/api/rooms/{room_id}/messages prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7838 path=/api/tool-usage/summary prefix_kw=None router_prefix=/tool-usage
- include_router site=daemon/api.py:7838 path=/api/tool-usage/daily prefix_kw=None router_prefix=/tool-usage
- include_router site=daemon/api.py:7845 path=/api/maintenance-reports prefix_kw=None router_prefix=/maintenance-reports
- include_router site=daemon/api.py:7845 path=/api/maintenance-reports prefix_kw=None router_prefix=/maintenance-reports
- include_router site=daemon/api.py:7852 path=/api/plane/sync/{project_id} prefix_kw=None router_prefix=/plane
- include_router site=daemon/api.py:7859 path=/api/tmp_images prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7859 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7859 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7859 path=/api/tmp_images prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7875 path=/api/prompts/versions prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/diff prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/approve prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/reject prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/submit prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/retract prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/selections prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/selections/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/effective/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/audit prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/pending-count prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7876 path=/api/memoir/persona/pending prefix_kw=None router_prefix=/memoir/persona
- include_router site=daemon/api.py:7876 path=/api/memoir/persona/{version_id}/approve prefix_kw=None router_prefix=/memoir/persona
- include_router site=daemon/api.py:7876 path=/api/memoir/persona/{version_id}/reject prefix_kw=None router_prefix=/memoir/persona
- include_router site=daemon/api.py:7886 path=/api/engine/jobs prefix_kw=None router_prefix=/engine
- include_router site=daemon/api.py:7886 path=/api/engine/jobs/{job_id} prefix_kw=None router_prefix=/engine
- include_router site=daemon/api.py:7886 path=/api/engine/events prefix_kw=None router_prefix=/engine
- include_router site=daemon/api.py:7925 path=/api/mcps-gateway/machines prefix_kw=None router_prefix=/mcps-gateway
- include_router site=daemon/api.py:7925 path=/api/mcps-gateway/sessions prefix_kw=None router_prefix=/mcps-gateway
- include_router site=daemon/api.py:7925 path=/api/mcps-gateway/audit prefix_kw=None router_prefix=/mcps-gateway
- include_router site=daemon/api.py:7970 path=/api/health prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/info prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents/{agent_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/pause prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/resume prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/watchover prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/answer prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question/dismiss prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/commands/active prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/graph prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/comment prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/injection prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages/{message_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/test prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings/{mapping_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/trigger prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/executions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/webhooks/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/cancel prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/restore prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/retry prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup/preflight prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/force-complete prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{work_id}/answer prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/work prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions/{mission_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/vscode-folder prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/ prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queue-status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/metadata/{key} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/pause-queue prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/resume-queue prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/search prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/{entry_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/ensure-system prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/queues/defer-blocked prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/view prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/deactivate prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/search prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/lineage prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage-records prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/feedback prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/fix prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/stats prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/resolve prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/ab-tests/stalled prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/share prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/replay-all prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id}/replay prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/test-connection prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/builtin-templates prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/configure-builtin prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id}/reset-builtin prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/notifications/stream prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/availability prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/cancel prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/database/switch prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezones prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/plane prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-usage-metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/ari-managing-empyrea prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/{snapshot_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/live prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/history prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/self-cost prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/traceback prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies/{anomaly_id}/evidence prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/control-capabilities prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/profile prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/ram-guard prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/initialize prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/rebuild prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/update prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/scan prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/revisions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/tree prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/diff prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/recovery/recover_report_delivery prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/availability prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/dry-run prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/execute prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/runs/{run_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/capture prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/{capture_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/families prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/snapshot prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/series prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/capture-lane prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters/{cluster_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/rooms prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms/{room_id}/messages prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/summary prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/daily prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/plane/sync/{project_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/diff prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/approve prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/reject prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/submit prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/retract prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections/{agent_id}/{version_tag}/{artifact} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/effective/{agent_id}/{version_tag}/{artifact} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/audit prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/pending-count prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/pending prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/approve prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/reject prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs/{job_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/machines prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/sessions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/audit prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/health prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/info prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents/{agent_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/pause prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/resume prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/watchover prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/answer prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question/dismiss prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/commands/active prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/graph prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/comment prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/injection prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages/{message_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/test prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings/{mapping_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/trigger prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/executions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/webhooks/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/cancel prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/restore prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/retry prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup/preflight prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/force-complete prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{work_id}/answer prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/work prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions/{mission_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/vscode-folder prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/ prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queue-status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/metadata/{key} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/pause-queue prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/resume-queue prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/search prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/{entry_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/ensure-system prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/queues/defer-blocked prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/view prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/deactivate prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/search prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/lineage prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage-records prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/feedback prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/fix prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/stats prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/resolve prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/ab-tests/stalled prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/share prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/replay-all prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id}/replay prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/test-connection prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/builtin-templates prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/configure-builtin prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id}/reset-builtin prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/notifications/stream prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/availability prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/cancel prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/database/switch prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezones prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/plane prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-usage-metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/ari-managing-empyrea prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/{snapshot_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/live prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/history prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/self-cost prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/traceback prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies/{anomaly_id}/evidence prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/control-capabilities prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/profile prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/ram-guard prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/initialize prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/rebuild prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/update prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/scan prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/revisions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/tree prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/diff prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/recovery/recover_report_delivery prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/availability prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/dry-run prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/execute prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/runs/{run_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/capture prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/{capture_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/families prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/snapshot prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/series prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/capture-lane prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters/{cluster_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/rooms prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms/{room_id}/messages prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/summary prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/daily prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/plane/sync/{project_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/diff prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/approve prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/reject prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/submit prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/retract prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/effective/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/audit prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/pending-count prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/pending prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/approve prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/reject prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs/{job_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/machines prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/sessions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/audit prefix_kw=None router_prefix=/api
- mount site=daemon/api.py:7992 path=/api/mcp/kb/sse prefix_kw=None router_prefix=None
- mount site=daemon/api.py:7993 path=/api/mcp/kb prefix_kw=None router_prefix=None
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/state prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/answer prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/commit prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/notify prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/state prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/answer prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/commit prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/notify prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- add_route site=daemon/api.py:7553 path=/openapi.json prefix_kw=None router_prefix=None
- add_route site=daemon/api.py:7553 path=/docs prefix_kw=None router_prefix=None
- add_route site=daemon/api.py:7553 path=/docs/oauth2-redirect prefix_kw=None router_prefix=None
- add_route site=daemon/api.py:7553 path=/redoc prefix_kw=None router_prefix=None
- include_router site=daemon/api.py:7768 path=/api/agents prefix_kw=None router_prefix=/agents
- include_router site=daemon/api.py:7768 path=/api/agents prefix_kw=None router_prefix=/agents
- include_router site=daemon/api.py:7768 path=/api/agents/{agent_id} prefix_kw=None router_prefix=/agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7769 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/custom-agents
- include_router site=daemon/api.py:7770 path=/api/instances prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/pause prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/resume prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/watchover prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/answer prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/question prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/question/dismiss prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/stop prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/commands/active prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/graph prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/subtasks prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/todos/{node_id}/comment prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7770 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/injection prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/messages/{message_id} prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7771 path=/api/instances/{instance_id}/events prefix_kw=None router_prefix=/instances
- include_router site=daemon/api.py:7772 path=/api/sources prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/test prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id}/start prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7772 path=/api/sources/{source_id}/stop prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7773 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7773 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7773 path=/api/sources/{source_id}/mappings/{mapping_id} prefix_kw=None router_prefix=/sources
- include_router site=daemon/api.py:7774 path=/api/schedules prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/trigger prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/start prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/stop prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7774 path=/api/schedules/{schedule_id}/executions prefix_kw=None router_prefix=/schedules
- include_router site=daemon/api.py:7775 path=/api/webhooks/{source_id} prefix_kw=None router_prefix=/webhooks
- include_router site=daemon/api.py:7776 path=/api/jobs prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id} prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id} prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/cancel prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/restore prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/retry prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/cleanup/preflight prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/cleanup prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/defer-holders/{instance_id}/force-complete prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{work_id}/answer prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7776 path=/api/jobs/{job_id}/events prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7777 path=/api/work prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7778 path=/api/missions prefix_kw=None router_prefix=/missions
- include_router site=daemon/api.py:7778 path=/api/missions/{mission_id} prefix_kw=None router_prefix=/missions
- include_router site=daemon/api.py:7779 path=/api/projects prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/vscode-folder prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/ prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/queue-status prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/metadata/{key} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/pause-queue prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/resume-queue prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history/search prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id}/history/{entry_id} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7779 path=/api/projects/{project_id} prefix_kw=None router_prefix=/projects
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/ensure-system prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id}/start prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7780 path=/api/projects/{project_id}/queues/{queue_id}/stop prefix_kw=None router_prefix=/projects/{project_id}/queues
- include_router site=daemon/api.py:7781 path=/api/queues/defer-blocked prefix_kw=None router_prefix=/queues
- include_router site=daemon/api.py:7782 path=/api/skills prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/view prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/deactivate prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/search prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/lineage prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/metrics prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/usage prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/usage-records prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/feedback prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/fix prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/ab-test prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/ab-test/stats prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/ab-test/resolve prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/ab-tests/stalled prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7782 path=/api/skills/{skill_id}/share prefix_kw=None router_prefix=/skills
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/replay-all prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/{dlq_id}/replay prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7783 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/projects/{project_id}/dlq
- include_router site=daemon/api.py:7784 path=/api/mcp-servers prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/test-connection prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/builtin-templates prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/configure-builtin prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7784 path=/api/mcp-servers/{server_id}/reset-builtin prefix_kw=None router_prefix=/mcp-servers
- include_router site=daemon/api.py:7785 path=/api/notifications/stream prefix_kw=None router_prefix=/notifications
- include_router site=daemon/api.py:7786 path=/api/migration/availability prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/start prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/status prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/cancel prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7786 path=/api/migration/events prefix_kw=None router_prefix=/migration
- include_router site=daemon/api.py:7787 path=/api/database/switch prefix_kw=None router_prefix=/database
- include_router site=daemon/api.py:7788 path=/api/settings/language prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/language prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/timezone prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/timezone prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/timezones prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/editor prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/editor prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/editor/status prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/vscode/status prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/vscode/start prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/vscode/stop prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/plane prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/snapshot-usage-metrics prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/daemon prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7788 path=/api/settings/ari-managing-empyrea prefix_kw=None router_prefix=/settings
- include_router site=daemon/api.py:7789 path=/api/snapshots prefix_kw=None router_prefix=/snapshots
- include_router site=daemon/api.py:7789 path=/api/snapshots/metrics prefix_kw=None router_prefix=/snapshots
- include_router site=daemon/api.py:7789 path=/api/snapshots/{snapshot_id} prefix_kw=None router_prefix=/snapshots
- include_router site=daemon/api.py:7790 path=/api/resources/live prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/history prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/self-cost prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/traceback prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/anomalies prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/anomalies/{anomaly_id}/evidence prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/control-capabilities prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/profile prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7790 path=/api/resources/ram-guard prefix_kw=None router_prefix=/resources
- include_router site=daemon/api.py:7791 path=/api/skill-bank prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7791 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/skill-bank
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/initialize prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/rebuild prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/update prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/scan prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7792 path=/api/projects/{project_id}/blueprints/{blueprint_id}/revisions prefix_kw=None router_prefix=/projects/{project_id}/blueprints
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/tree prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/diff prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7793 path=/api/workspace/{project_id}/events prefix_kw=None router_prefix=/workspace
- include_router site=daemon/api.py:7794 path=/api/recovery/recover_report_delivery prefix_kw=None router_prefix=/recovery
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/availability prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/status prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/dry-run prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/execute prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7801 path=/api/maintenance/checkpoint-cleanup/runs/{run_id} prefix_kw=None router_prefix=/maintenance/checkpoint-cleanup
- include_router site=daemon/api.py:7807 path=/api/wedge-captures prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7807 path=/api/wedge-captures/status prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7807 path=/api/wedge-captures/capture prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7807 path=/api/wedge-captures/{capture_id} prefix_kw=None router_prefix=/wedge-captures
- include_router site=daemon/api.py:7813 path=/api/metrics prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/families prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/snapshot prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/series prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7813 path=/api/metrics/capture-lane prefix_kw=None router_prefix=/metrics
- include_router site=daemon/api.py:7827 path=/api/nest-reports/clusters prefix_kw=None router_prefix=/nest-reports
- include_router site=daemon/api.py:7827 path=/api/nest-reports/clusters/{cluster_id} prefix_kw=None router_prefix=/nest-reports
- include_router site=daemon/api.py:7832 path=/api/instances/{instance_id}/rooms prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7832 path=/api/rooms prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7832 path=/api/rooms/{room_id}/messages prefix_kw=None router_prefix=
- include_router site=daemon/api.py:7838 path=/api/tool-usage/summary prefix_kw=None router_prefix=/tool-usage
- include_router site=daemon/api.py:7838 path=/api/tool-usage/daily prefix_kw=None router_prefix=/tool-usage
- include_router site=daemon/api.py:7845 path=/api/maintenance-reports prefix_kw=None router_prefix=/maintenance-reports
- include_router site=daemon/api.py:7845 path=/api/maintenance-reports prefix_kw=None router_prefix=/maintenance-reports
- include_router site=daemon/api.py:7852 path=/api/plane/sync/{project_id} prefix_kw=None router_prefix=/plane
- include_router site=daemon/api.py:7859 path=/api/tmp_images prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7859 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7859 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7859 path=/api/tmp_images prefix_kw=None router_prefix=/tmp_images
- include_router site=daemon/api.py:7875 path=/api/prompts/versions prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/diff prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/approve prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/reject prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/submit prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id}/retract prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/selections prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/selections/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/effective/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/audit prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7875 path=/api/prompts/pending-count prefix_kw=None router_prefix=/prompts
- include_router site=daemon/api.py:7876 path=/api/memoir/persona/pending prefix_kw=None router_prefix=/memoir/persona
- include_router site=daemon/api.py:7876 path=/api/memoir/persona/{version_id}/approve prefix_kw=None router_prefix=/memoir/persona
- include_router site=daemon/api.py:7876 path=/api/memoir/persona/{version_id}/reject prefix_kw=None router_prefix=/memoir/persona
- include_router site=daemon/api.py:7886 path=/api/engine/jobs prefix_kw=None router_prefix=/engine
- include_router site=daemon/api.py:7886 path=/api/engine/jobs/{job_id} prefix_kw=None router_prefix=/engine
- include_router site=daemon/api.py:7886 path=/api/engine/events prefix_kw=None router_prefix=/engine
- include_router site=daemon/api.py:7925 path=/api/mcps-gateway/machines prefix_kw=None router_prefix=/mcps-gateway
- include_router site=daemon/api.py:7925 path=/api/mcps-gateway/sessions prefix_kw=None router_prefix=/mcps-gateway
- include_router site=daemon/api.py:7925 path=/api/mcps-gateway/audit prefix_kw=None router_prefix=/mcps-gateway
- include_router site=daemon/api.py:7970 path=/api/health prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/info prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents/{agent_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/pause prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/resume prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/watchover prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/answer prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question/dismiss prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/commands/active prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/graph prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/comment prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/injection prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages/{message_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/test prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings/{mapping_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/trigger prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/executions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/webhooks/{source_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/cancel prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/restore prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/retry prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup/preflight prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/force-complete prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{work_id}/answer prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/work prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions/{mission_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/vscode-folder prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/ prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queue-status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/metadata/{key} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/pause-queue prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/resume-queue prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/search prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/{entry_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/ensure-system prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/queues/defer-blocked prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/view prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/deactivate prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/search prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/lineage prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage-records prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/feedback prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/fix prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/stats prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/resolve prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/ab-tests/stalled prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/share prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/replay-all prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id}/replay prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/test-connection prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/builtin-templates prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/configure-builtin prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id}/reset-builtin prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/notifications/stream prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/availability prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/cancel prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/database/switch prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezones prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/start prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/stop prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/plane prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-usage-metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/ari-managing-empyrea prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/{snapshot_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/live prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/history prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/self-cost prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/traceback prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies/{anomaly_id}/evidence prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/control-capabilities prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/profile prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/ram-guard prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/initialize prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/rebuild prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/update prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/scan prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/revisions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/tree prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/diff prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/recovery/recover_report_delivery prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/availability prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/dry-run prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/execute prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/runs/{run_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/status prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/capture prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/{capture_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/families prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/snapshot prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/series prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/capture-lane prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters/{cluster_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/rooms prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms/{room_id}/messages prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/summary prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/daily prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/plane/sync/{project_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/diff prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/approve prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/reject prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/submit prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/retract prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections/{agent_id}/{version_tag}/{artifact} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/effective/{agent_id}/{version_tag}/{artifact} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/audit prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/pending-count prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/pending prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/approve prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/reject prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs/{job_id} prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/events prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/machines prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/sessions prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/audit prefix_kw= router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/health prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/info prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/agents/{agent_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/custom-agents/{user_name} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/pause prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/resume prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/watchover prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/answer prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/question/dismiss prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/commands/active prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/graph prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/edges prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/subtasks/{subtask_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/todos/{node_id}/comment prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/ui-prefs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/injection prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/messages/{message_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/test prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/sources/{source_id}/mappings/{mapping_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/trigger prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/schedules/{schedule_id}/executions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/webhooks/{source_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/cancel prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/restore prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/retry prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup/preflight prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/cleanup prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/force-complete prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/defer-holders/{instance_id}/resend-foreground prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{work_id}/answer prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/jobs/{job_id}/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/work prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/missions/{mission_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/vscode-folder prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/ prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queue-status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/metadata/{key} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/pause-queue prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/resume-queue prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/search prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/history/{entry_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/ensure-system prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/queues/{queue_id}/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/queues/defer-blocked prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/triggers/{trigger_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/view prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/deactivate prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/search prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/lineage prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/usage-records prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/feedback prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/fix prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/stats prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/ab-test/resolve prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/ab-tests/stalled prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skills/{skill_id}/share prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/replay-all prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id}/replay prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq/{dlq_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/dlq prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/test-connection prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/builtin-templates prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/configure-builtin prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcp-servers/{server_id}/reset-builtin prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/notifications/stream prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/availability prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/cancel prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/migration/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/database/switch prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/language prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezone prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/timezones prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/editor/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/start prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/vscode/stop prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/default-agent-versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/blueprint-peak-hours prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/plane prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-create prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/snapshot-usage-metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/daemon/{key} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/settings/ari-managing-empyrea prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/snapshots/{snapshot_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/live prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/history prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/self-cost prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/traceback prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/anomalies/{anomaly_id}/evidence prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/control-capabilities prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/profile prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/resources/ram-guard prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/skill-bank/{item_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/rebuild prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/initialize prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/rebuild prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/update prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/scan prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/projects/{project_id}/blueprints/{blueprint_id}/revisions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/tree prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/file prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/diff prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/workspace/{project_id}/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/recovery/recover_report_delivery prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/availability prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/dry-run prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/execute prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance/checkpoint-cleanup/runs/{run_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/status prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/capture prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/wedge-captures/{capture_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/families prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/snapshot prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/series prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/metrics/capture-lane prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/nest-reports/clusters/{cluster_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/instances/{instance_id}/rooms prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/rooms/{room_id}/messages prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/summary prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tool-usage/daily prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/maintenance-reports prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/plane/sync/{project_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images/{image_id_or_ref:path} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/tmp_images prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/diff prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/approve prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/reject prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/submit prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id}/retract prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/selections/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/effective/{agent_id}/{version_tag}/{artifact} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/audit prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/versions/{version_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/prompts/pending-count prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/pending prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/approve prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/memoir/persona/{version_id}/reject prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/jobs/{job_id} prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/engine/events prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/machines prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/sessions prefix_kw=None router_prefix=/api
- include_router site=daemon/api.py:7970 path=/api/mcps-gateway/audit prefix_kw=None router_prefix=/api
- mount site=daemon/api.py:7992 path=/api/mcp/kb/sse prefix_kw=None router_prefix=None
- mount site=daemon/api.py:7993 path=/api/mcp/kb prefix_kw=None router_prefix=None
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/state prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/answer prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/commit prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/notify prefix_kw= router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/state prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/answer prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/commit prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8194 path=/views/public/interactive/{view_id}/notify prefix_kw=None router_prefix=/views/public/interactive
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw= router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/assets/mermaid/mermaid.min.js prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/board/index.html prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/public/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
- include_router site=daemon/api.py:8215 path=/views/{root_name}/{rel_path:path} prefix_kw=None router_prefix=/views
