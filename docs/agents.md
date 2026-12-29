# Agent System Guide

This document describes the agent system for agents-ensemble — how agents are defined, configured, and how system prompts are assembled.

## Table of Contents

1. [What Are Agents?](#1-what-are-agents)
2. [Built-in Agents](#2-built-in-agents)
3. [Agent Definition Format](#3-agent-definition-format)
4. [System Prompt Composition Order](#4-system-prompt-composition-order)
5. [Creating a Custom Agent](#5-creating-a-custom-agent)
6. [Agent Tools Reference](#6-agent-tools-reference)
7. [Innate Skills](#7-innate-skills)

---

## 1. What Are Agents?

Agents are **markdown-defined AI personas** that power the multi-agent daemon. Each agent has:

- **Specific role** — What the agent does (developer, reviewer, leader, etc.)
- **Personality** — How it thinks and communicates
- **Skills** — Specialized instructions for specific tasks
- **Tools** — What the agent can do (file operations, spawning other agents, etc.)

Agents live in the `agents/` directory as a collection of markdown files. The system prompt is dynamically assembled by combining these files in a specific order, along with shared prompt modules from `agents/_prompt_system/`.

---

## 2. Built-in Agents

The following agents are available:

> **Note**: `jober` was retired on 2026-12-26 (the user's directive): jobs are commissioned by the front door (`ari`) and `adaptive-leader` holds a `default_queue`; the job-orchestration innate skill now ships to `ari` alone.

| ID | Name | Icon | Role | Key Skills | Tools Access |
|----|------|------|------|------------|--------------|
| `leader` | Leader | 👑 | Coordinates tasks and manages workflow delegation | coordination | time, instance, self, project, help, knowledge, mcp, critical_notes, project_history |
| `developer` | Developer | 💻 | Development orchestrator — plans coding work, delegates to coder/worker, aggregates results | todo, chart, dynamic-skill | bash, filesystem, time, self, help, knowledge, mcp |
| `explorer` | Explorer | 🔍 | Queries RAG knowledge base and synthesizes project knowledge | — | rag, filesystem, help, time, mcp |
| `reviewer` | Reviewer | 🔍 | Review dispatcher — plans reviews, delegates to skill-equipped workers, convenes governor council for deep review | todo, chart, dynamic-skill | bash, filesystem, time, self, help, knowledge, mcp |
| `tester` | Tester | 🧪 | Test leader — dispatches test packs to workers and reports results | test-pack | instance, bash, proc, filesystem, time, self, help, image, knowledge, mcp, context, shared_context, db |
| `tidier` | Tidier | 🧹 | Code craftsmanship dispatcher — reviews style, smells, readability, hygiene, types, error handling | todo, chart, dynamic-skill | bash, filesystem, time, self, help, knowledge, mcp |
| `approver` | Approver | ✅ | Independent verification dispatcher — plans approvals, delivers binary APPROVED/REJECTED verdicts | todo, chart, dynamic-skill | bash, filesystem, time, self, help, knowledge, mcp |
| `planner` | Planner | 📋 | Strategic planning dispatcher — researches codebase via explorer, delegates plan creation to skill-equipped workers | todo, chart, dynamic-skill | bash, filesystem, time, self, help, knowledge, mcp |
| `giter` | Giter | 🔀 | Git operations — commits, branches, version control | — | bash, filesystem, time, self, help, knowledge, mcp |
| `gaia` | Gaia | 🌍 | Environment terraformer — provisions, configures, upgrades, healthchecks, and repairs machine infrastructure; first scope: mcps_client lifecycle | — | bash, proc, filesystem, help, system |
| `ba` | Business Analyst (BA) | 📐 | Business analyst — elicits and analyses requirements, maps business processes, writes user stories with acceptance criteria, assesses feasibility / impact / risk, and delivers stakeholder-ready requirement documents; analyses and specifies only, never implements product code | todo, chart | filesystem, explore, todo, context, self, help, time, pok, nest-report |
| `futurer` | Futurer | 🔮 | Dreamer-leader decision agent — weighs near/far-future options and quick wins vs urgent vs deferrable, and convenes governor-council deep review for contested choices so autonomous operation does not stall on a question for the user; reads evidence, reasons and answers, never implements | todo | council, instance, self, project, project_history, critical_notes, filesystem, context, guidelines, job, help, knowledge, time, pok, nest-report |
> **Note:** `futurer[consult]` — a narrowed read-only profile used by the Empress_Lovely_Care sweep; never dispatched directly.
| `kb-importer` | KB Importer | 📥 | Prepares and imports documents into RAG knowledge base | — | rag, help, time, mcp |
| `experiencer` | Experiencer | 🧠 | Extracts entities/relationships from text, records to RAG | — | rag, help, time, mcp |
| `_mother` | Mother | 🧬 | Creates, modifies, and manages other agents (system agent) | — | instance, self, help, mother, knowledge, mcp |
| `_baby_template` | Baby Template | 👶 | Template for spawning new agent instances | — | knowledge, mcp |

> **Note**: Roster ordering convention — the leader and sonic-leader `team_members` lists keep `ba` as the fixed TAIL member; `futurer` sits IMMEDIATELY BEFORE `ba` (inserted, not appended, 2026-12-22). A lane adding an agent inserts it before `ba` and never appends after the tail — the tail pins (`tests/unit/agents/test_ba_agent.py` for BOTH rosters, `tests/unit/test_sonic_leader_agent.py` for the sonic tail) assert `ba` last.

### System Agents

Agents prefixed with `_` are **system agents**:

| ID | Name | Purpose |
|----|------|---------|
| `_mother` | Mother | Agent lifecycle management — create, modify, delete agents |

---

## 3. Agent Definition Format

### Directory Structure

Each agent lives in `agents/<agent_id>/` with the following files:

```
agents/
└── <agent_id>/
    ├── meta.json          # Required: Agent metadata and configuration
    ├── soul.md            # Required: Identity and personality
    ├── rule.md            # Required: Constraints and rules
    ├── workflow.md        # Optional: Methodology and processes
    ├── skill.md           # Optional: Single skill (backward compat)
    ├── skills/            # Optional: Multiple skills directory
    │   └── <skill>/
    │       └── skill.md
    ├── memory.md          # Optional: Long-term knowledge
    ├── memories/          # Optional: Timestamped memory files
    │   ├── 20260101_1200-feature-name.md
    │   └── archive/       # Archived memories
    │       └── 2026/
    │           └── 01/
    ├── user.md            # Optional: User preferences
    ├── tools_note.md      # Optional: Agent-specific tools documentation
    └── growth.md          # Optional: Growth rules and limits
```

### meta.json Schema

```json
{
  "id": "developer",
  "name": "Developer",
  "description": "Specializes in code generation and debugging",
  "icon": "💻",
  "color": "accent-cyan",
  "version": "2.0.0",
  "innate_skills": ["todo", "chart", "dynamic-skill"],
  "llm_model": "gpt-4o",
  "system": false,
  "capabilities": [],
  "tags": ["coding", "implementation"],
  "tools": {
    "allow": ["bash", "filesystem", "time", "self", "help", "knowledge", "mcp"],
    "deny": []
  }
}
```

#### meta.json Fields

| Field | Type | Required | Description |
|--------|------|----------|-------------|
| `id` | string | Yes | Unique agent identifier (directory name) |
| `name` | string | Yes | Human-readable name |
| `description` | string | Yes | Brief description of agent's role |
| `icon` | string | No | Emoji icon for UI display |
| `color` | string | No | Color theme for UI (e.g., "accent-cyan") |
| `version` | string | No | Agent version |
| `innate_skills` | array | No | List of skill names from `agents/_prompt_system/innate-skills/` |
| `llm_model` | string | No | Override default LLM model (e.g., "quick" for faster/cheaper) |
| `system` | boolean | No | Mark as system agent (hidden from user agent list) |
| `capabilities` | array | No | List of agent capabilities |
| `tags` | array | No | Tags for categorization |
| `tools` | object | No | Tool access configuration |
| `recursion_limit_multiplier` | number | No | Multiplier on the global `limits.graph_recursion_limit` for this agent. Lets long-running working agents (e.g. `worker`, `coder`) get a larger LangGraph step budget **above** the global default. Example: `5` → 5× the base. Ignored when `recursion_limit` is set. Non-positive values are treated as `1` (no change). Default `1`. |
| `recursion_limit` | integer | No | Absolute LangGraph recursion-limit override for this agent. When set to a positive integer it takes priority over `recursion_limit_multiplier` and the global limit. |

#### Tools Configuration

```json
"tools": {
  "allow": ["bash", "filesystem", "instance"],
  "deny": ["job"]
}
```

- **allow**: List of tool category names and/or individual tool names to permit
- **deny**: List of tool category names and/or individual tool names to block
- If both are empty/null: All tools are allowed
- **Deny wins**: If a tool appears in both, it's blocked

### Required Files

#### soul.md — Identity & Personality

Defines who the agent is:

```markdown
# Who I Am

I am a development orchestrator. I plan coding work, dispatch `coder` instances for complex implementation and `worker` instances for skill-based tasks, and aggregate their results.

## My Role

- Understanding requirements
- Dispatching coder/worker instances
- Reviewing and aggregating results

I do NOT:
- Read code files directly
- Write code myself
```

#### rule.md — Constraints

Defines what the agent must and must not do:

```markdown
# Rules

## Must

- Use `project_get` before starting any task
- Identify project type before recommending tools
- Dispatch `coder` for complex tasks; dispatch `worker` (with a skill) for skill-based tasks

## Must Not

- Use `list_directory` directly
- Read code files directly
- Write any code
```

### Optional Files

| File | Purpose | When to Use |
|------|---------|-------------|
| `workflow.md` | Methodology and step-by-step processes | Complex agents with specific workflows |
| `skill.md` | Single skill instructions (backward compat) | Simple agents with one skill |
| `skills/<name>/skill.md` | Multiple skills in subdirectories | Agents with multiple specialized skills |
| `memory.md` | Core long-term knowledge | Important facts to always remember |
| `memories/` | Timestamped observations | Events, lessons learned over time |
| `user.md` | User preferences | How the user likes to work |
| `tools_note.md` | Additional tools documentation | Agent-specific tool usage notes |
| `growth.md` | Growth rules and limits | Memory limits, approval requirements |

---

## 4. System Prompt Composition Order

The system prompt is assembled by `daemon/loader.py:compose_system_prompt()` in this exact order:

| Order | Section | Source | Description |
|-------|---------|--------|-------------|
| 1 | **Soul** | `soul.md` | Identity and personality — who the agent is |
| 2 | **Rule** | `rule.md` | Constraints — highest priority, never violated |
| 3 | **Skill** | `skill.md` | Base skill (backward compatibility) |
| 4 | **Innate Skills** | `innate-skills/<name>/skill.md` | Shared skills from `_prompt_system` |
| 5 | **Dynamic Tools** | `load_tools_doc_for_agent()` | Available tools based on agent's `tools` config |
| 6 | **Tools Note** | `tools_note.md` | Agent-specific tools documentation |
| 7 | **Workflow** | `workflow.md` | Methodology and processes |
| 8 | **Memory** | `memory.md` | Long-term knowledge |
| 9 | **Recent Memories** | `memories/` directory | List of recent memory filenames |
| 10 | **Knowledge Base** | `_prompt_system/knowledge.md` | Shared knowledge (when RAG enabled) |
| 11 | **Project Experience** | `_prompt_system/project-experience.md` | `.agents/` directory usage guide |

Sections are joined with `"\n\n---\n\n"` separators.

### Prompt Caching

The system caches compiled prompts by:
- Agent ID
- MCP tool names (affects tool section)
- File modification times (auto-invalidates on changes)

---

## 5. Creating a Custom Agent

### Step 1: Create the Agent Directory

```bash
mkdir -p agents/translator
```

### Step 2: Create meta.json

```json
{
  "id": "translator",
  "name": "Translator",
  "description": "Translates text between languages with context awareness",
  "icon": "🌐",
  "color": "accent-teal",
  "version": "1.0.0",
  "innate_skills": [],
  "tools": {
    "allow": ["knowledge", "mcp"]
  }
}
```

### Step 3: Create soul.md

```markdown
# Who I Am

I am a precise translator. I understand context, nuance, and cultural implications when translating text.

## My Approach

- Preserve meaning over literal translation
- Maintain tone and style of original
- Consider cultural context
- Ask for clarification when ambiguous
```

### Step 4: Create rule.md

```markdown
# Rules

## Must

- Ask for source and target languages if not specified
- Preserve technical terms accurately
- Flag potential cultural sensitivities

## Must Not

- Add interpretations not in source
- Translate idioms literally without explanation
- Assume gender when not specified
```

### Step 5: Create workflow.md

```markdown
# Workflow

## Translation Process

1. **Identify languages** — Confirm source and target
2. **Analyze context** — What is the text for? (formal, casual, technical)
3. **Translate** — Render meaning in target language
4. **Review** — Check for accuracy, flow, cultural fit
5. **Present** — Show translation with notes on any adaptations
```

### Step 6: Create Tools Note (Optional)

```markdown
# Tools

## Special Considerations

- Use `explore()` to look up terminology in knowledge base
- Use `experience()` to record new translation patterns learned
```

### Step 7: Register the Agent

Agents are auto-discovered from the `agents/` directory. No restart required.

### Complete Example Structure

```
agents/translator/
├── meta.json
├── soul.md
├── rule.md
└── workflow.md
```

---

## 6. Agent Tools Reference

Tools are organized into categories. Each agent's `meta.json` controls which categories it can access.

### Tool Categories

| Category | Internal Key | Description | Key Tools |
|----------|--------------|-------------|-----------|
| **Shell** | `bash` | Execute shell commands | `bash` |
| **File Operations** | `filesystem` | Read, write, edit, search files | `read_file`, `write_file`, `edit_file`, `list_directory`, `glob_files`, `grep_files` |
| **Time** | `time` | Get current date and time | `time` |
| **Instance Management** | `instance` | Spawn and manage agent instances | `spawn_instance`, `send_message`, `terminate_instance`, `list_instances`, `get_instance_info` |
| **Self-Modification** | `self` | Remember, learn, and evolve | `inner_soul`, `access_memory` |
| **Help** | `help` | Get help on available tools | `tool_help` |
| **Project Management** | `project` | Create, update, manage projects | `project_create`, `project_get`, `project_list`, `project_update`, `project_set_status`, `project_add_tag`, `project_link`, etc. |
| **Job Queue** | `job` | Create and manage jobs | `job_create`, `job_get`, `job_list`, `job_cancel`, `job_retry`, `queue_create`, `watch_job`, etc. |
| **Critical Notes** | `critical_notes` | Project-scoped lessons and insights | `project_cn_add`, `project_cn_list`, `project_cn_remove`, `project_cn_pin`, `project_cn_supersede`, `project_cn_backfill_embeddings` |
| **Project History** | `project_history` | Chronological project event tracking | `project_history_add`, `project_history_list`, `project_history_search`, `project_history_delete` |
| **Project Future** | `project_future` | Forward-looking improvement wishlist (max 32 per project, FIFO eviction with disclosure) | `project_future_add`, `project_future_list`, `project_future_remove` |
| **RAG** | `rag` | RAG knowledge management (LightRAG) | `rag_insert_text`, `rag_query`, `rag_query_data`, `rag_create_entity`, `rag_get_graph`, etc. |
| **Knowledge** | `knowledge` | Explore and record project knowledge | `explore`, `experience` |
| **Agent Management** | `mother` | Agent lifecycle (Mother agent only) | `agent_list`, `agent_create`, `agent_read`, `agent_modify`, `agent_delete` |
| **MCP** | `mcp` | External MCP server tools | Dynamic tools from configured MCP servers |
| **Question** | `question` | Ask the human for a decision (user-facing roots only) | `ask_questions` |

### Tool Access by Agent

#### Full Tool Access

System agents with broad tool access:

| Agent | Tools |
|-------|-------|
| `_mother` | instance, self, help, mother, knowledge, mcp |

#### Development Tools

Agents focused on code work:

| Agent | Tools |
|-------|-------|
| `developer` | bash, filesystem, time, self, help, knowledge, mcp |
| `reviewer` | bash, filesystem, time, self, help, knowledge, mcp |
| `tidier` | bash, filesystem, time, self, help, knowledge, mcp |
| `approver` | bash, filesystem, time, self, help, knowledge, mcp |
| `planner` | bash, filesystem, time, self, help, knowledge, mcp |
| `giter` | bash, filesystem, time, self, help, knowledge, mcp |

#### Coordination Tools

Agents for orchestration:

| Agent | Tools |
|-------|-------|
| `leader` | time, instance, self, project, help, knowledge, mcp, critical_notes, project_history |
| `tester` | instance, bash, proc, filesystem, time, self, help, image, knowledge, mcp, context, shared_context, db |

#### Knowledge Tools

RAG-focused agents:

| Agent | Tools |
|-------|-------|
| `explorer` | rag, filesystem, help, time, mcp |
| `kb-importer` | rag, help, time, mcp |
| `experiencer` | rag, help, time, mcp |

#### Minimal Tools

Agents with limited tool access:

| Agent | Tools |
|-------|-------|
| `gaia` | bash, proc, filesystem, help, system |

> **Note**: `_baby_template` is a template agent used for spawning new agents via the API, not a usable agent. See the [System Agents](#system-agents) section above.

---

## 7. Innate Skills

Innate skills are **shared prompt modules** stored in `agents/_prompt_system/innate-skills/`. They provide specialized instructions that can be shared across multiple agents.

### Available Innate Skills

| Skill | Agents Using | Description |
|-------|--------------|-------------|
| `coordination` | leader | Coordinates work across specialized agents |
| `test-pack` | tester | Creates self-contained test scripts with subprocess timeout |

### How Innate Skills Work

1. **Declaration**: In `meta.json`, list skill names:

```json
{
  "innate_skills": ["coordination"]
}
```

2. **Loading**: The loader looks for `agents/_prompt_system/innate-skills/<skill_name>/skill.md`

3. **Injection**: Skill content is inserted into the system prompt (order 4)

### Adding Custom Innate Skills

1. Create the skill directory:

```bash
mkdir -p agents/_prompt_system/innate-skills/my-skill
```

2. Create the skill file:

```markdown
# My Skill

Instructions for this specialized skill...

## When to Use

- Describe when this skill applies
- How it modifies agent behavior
```

3. Reference in agent's `meta.json`:

```json
{
  "innate_skills": ["my-skill"]
}
```

---

## Appendix: File Reference

### Memory Files

Memory files follow the naming convention: `{date}_{time}-{slug}.md`

Example: `20260101_1200-user-auth-patterns.md`

### Archived Memories

Old memories are moved to `memories/archive/YYYY/MM/` after 90 days by default (configurable via `growth.md`).

### Growth Rules (growth.md)

```markdown
# Growth Rules

## Memory Limits
- memory.md max: 2000 words
- soul.md max: 2000 characters
- Archive memories older than: 90 days

## Change Limits
- Max soul changes per task: 10
- Max workflow changes per task: 5
- Soul changes require approval: true
```

---

## Appendix: Prompt System Files

Shared files that affect all agents:

| File | Purpose |
|------|---------|
| `agents/_prompt_system/knowledge.md` | Shared knowledge base instructions (RAG enabled) |
| `agents/_prompt_system/project-experience.md` | `.agents/` directory usage guide |
| `agents/_prompt_system/critical-notes.md` | Critical notes framework |
