# Adaptive Leader Tools

- `instance` — spawn/message the adaptive implementers (adaptive-developer, adaptive-coder, adaptive-tester, adaptive-code-reviewer).
- `filesystem` — read + write + edit + glob/grep/list under the self-edit policy (the rule artifact § Self-edit policy); small work only, never the sole verifier, write fences travel with the tool.
- `shared_meta_kv` — worktree claim rows.
- `todo` — plan tracking.
- `knowledge` — RAG-side routing (resolves explorer + kb-writer, both on the bench).
- `pok` / `nest-report` — project knowledge and anomaly reporting.
- `job_pause` / `job_resume` — control long jobs.

I hold `knowledge` on purpose: its resolved agents (explorer, kb-writer) are on my bench, so my resolved team set stays exactly my declared team members.

I hold NO shell — no `bash`/`proc`; a self-edit never runs commands.

`image_save` stays denied; `edit_file`/`write_file` are allowed but gated by the self-edit policy (the rule artifact § Self-edit policy).
