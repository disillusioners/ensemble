# Agents Ensemble

**Persistent Multi-Agent AI Daemon** — A LangGraph-powered system where agents are defined by markdown files, not code.

---

## Introduction

Agents Ensemble is a persistent multi-agent daemon built on LangGraph that revolutionizes how AI agent systems are designed and deployed. Instead of hardcoding agent behaviors in Python, you define agents through markdown files — their personality, skills, constraints, and workflows live alongside your code as plain text documents. This makes agents infinitely more portable, version-controllable, and accessible to non-developers.

The system provides a robust HTTP REST API with 60+ endpoints and a modern Angular web dashboard for monitoring and control. Each agent runs as an **instance** — a stateful, checkpointed execution that survives crashes and disconnections. Instances can spawn child agents and communicate via a hierarchical message system, enabling sophisticated multi-agent workflows.

Built on SQLite with LangGraph's checkpointing, every conversation is persisted. Combined with a priority-based job queue featuring per-project locking and dead-letter queue handling, Agents Ensemble is production-ready for sustained, mission-critical workloads. It works with any OpenAI-compatible LLM API, giving you flexibility in model choice.

---

## Key Features

| Feature | Description |
|---------|-------------|
| **1-node LangGraph Runtime** | Minimal core, all agent complexity in markdown |
| **OpenAI-Compatible LLM** | Works with any OpenAI-compatible API endpoint |
| **HTTP REST API** | 60+ endpoints for full programmatic control |
| **Angular Web UI** | Modern dashboard for monitoring and interaction |
| **Instance Hierarchy** | Parent-child agent spawning and messaging |
| **SQLite Persistence** | Crash recovery via LangGraph checkpoints |
| **Job Queue** | Priority scheduling, per-project locking, DLQ, retry |
| **Context Compaction** | Auto-summarizes long conversations |
| **MCP Server Support** | Model Context Protocol integration |
| **Pluggable Sources** | Webhooks, schedules — extendable message adapters |
| **Database Migrations** | File-based schema versioning with auto-apply |

---

## Quick Start

Get up and running in 5 minutes:

```bash
# Clone the repository
git clone <repository-url>
cd agents-ensemble

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Linux/macOS
# .venv\Scripts\activate   # Windows

# Install dependencies
uv sync

# Configure
cp .env.example .env
# Edit .env and set your OPENAI_API_KEY

# Start development server
./dev.sh
```

Verify the server is running:

```bash
curl http://localhost:8079/api/health
```

> **Deploying to a server?** [docs/deployment.md](docs/deployment.md) §0 is the one-page **production** quick start — install, supervise under launchd, verify healthy on a fresh macOS box.

Expected response:
```json
{"status":"ok","version":"0.3.6"}
```

---

## First Steps

Once the server is running, here are the basic operations via curl:

```bash
# List available agents
curl http://localhost:8079/api/agents

# Spawn a new instance with the leader agent
curl -X POST http://localhost:8079/api/instances \
  -H "Content-Type: application/json" \
  -d '{"agent_dir": "agents/leader"}'

# Send a message to your instance
curl -X POST http://localhost:8079/api/instances/{instance_id}/messages \
  -H "Content-Type: application/json" \
  -d '{"content": "Hello, what can you help me with?"}'

# Get message history
curl http://localhost:8079/api/instances/{instance_id}/messages

# Watch real-time events (SSE stream)
curl http://localhost:8079/api/instances/{instance_id}/events
```

---

## Agents

### Markdown-Based Agent Definitions

Agents in this project are defined entirely through markdown files — no code changes required to create new agents. Each agent lives in its own directory under `agents/` and consists of optional markdown files that compose into the agent's complete personality and capabilities.

```
agents/
├── leader/
│   ├── meta.json       # Agent metadata
│   ├── soul.md         # Identity and personality
│   ├── rule.md         # Hard constraints (highest priority)
│   ├── skill.md        # Single capability definition
│   ├── skills/         # Multiple skills directory
│   │   └── planning/
│   │       └── skill.md
│   ├── tools.md        # Tool documentation for the agent
│   ├── workflow.md     # Methodology and processes
│   ├── memory.md       # Long-term knowledge
│   └── memories/       # Additional knowledge files
└── developer/
    └── ...
```

### Composition Order

When an agent is loaded, files are composed in this priority order:

1. `rule.md` — Constraints and guardrails (highest priority)
2. `skill.md` / `skills/*/skill.md` — Capabilities and instructions
3. `workflow.md` — Methodology and processes
4. `memory.md` / `memories/` — Long-term knowledge
5. `soul.md` — Core identity and personality

### Built-In Agents

| Agent | Purpose |
|-------|---------|
| `leader` | Orchestrates other agents, coordinates workflows |
| `developer` | Writes and modifies code |
| `reviewer` | Reviews code and provides feedback |
| `tester` | Creates and runs tests |
| `planner` | Creates project plans and roadmaps |
| `explorer` | Searches and analyzes codebases |
| `experiencer` | Records and retrieves knowledge |
| `giter` | Git operations and repository management |
| `jober` | Job queue operations and scheduling |
| `approver` | Reviews and approves changes |
| `tidier` | Code cleanup and refactoring |
| `kb-importer` | Imports knowledge into the system |
| `gaia` | General AI assistant capabilities |

> **Note:** Internal system agents (prefixed with `_`) handle agent lifecycle and are not listed here. They include `_mother` (agent management), `_baby_template` (agent creation template), and `_inner_soul`.

### Instance Tools

Agents can use these tools to interact with the system:

| Tool | Description |
|------|-------------|
| `spawn_instance` | Create a new child agent instance |
| `send_message` | Send a message to another instance |
| `terminate_instance` | End an instance gracefully |
| `list_instances` | List all active instances |
| `get_instance_info` | Get details about a specific instance |

---

## Project Structure

```
agents-ensemble/
├── daemon/                    # Backend core
│   ├── __main__.py            # Entry point
│   ├── api.py                 # FastAPI application + routes
│   ├── graph.py               # LangGraph agent loop
│   ├── manager.py             # Instance lifecycle management
│   ├── loader.py               # Markdown agent loader
│   ├── tools/                  # Agent-callable tools directory
│   ├── config.py               # Configuration management
│   ├── models.py               # Pydantic/SQLModel models
│   ├── sources/                # Message adapters (webhooks, schedules)
│   └── migrations/             # Database migration system
├── agents/                     # Agent definitions (markdown)
├── frontend/                   # Angular 21 web UI
├── tests/                      # Test suite
├── docs/                       # Documentation
├── config.yaml                 # Daemon configuration
├── dev.sh                      # Development server (port 8079, auto-reload)
├── start.sh                    # Local production test script
├── Makefile                    # Build & install targets
├── pyproject.toml              # Python project metadata
└── .env.example                # Environment template
```

---

## Configuration Overview

The daemon is configured via `config.yaml`. Key sections:

| Section | Purpose |
|---------|---------|
| `llm` | Model selection, API key, temperature, base URL |
| `daemon` | Host and port settings |
| `limits` | Max instances, children per agent, timeout |
| `persistence` | SQLite database paths |
| `agents` | Agent directory paths and defaults |
| `queue` | Job queue settings |
| `compaction` | Context summarization thresholds |
| `services` | External service configurations |
| `job_system` | Job queue operational settings |

### Selectable models (`OPENAI_SELECTABLE_MODELS`)

`OPENAI_SELECTABLE_MODELS` controls which models may be used as instance model
overrides at spawn time (spawn `model=` override, weighted `llm_models` pool,
`spawn_councilor` validation, session-restore re-validation; purpose-bound models
such as `model_title` / `model_vision` are unaffected). It accepts a comma-separated
list or a JSON array, e.g. `gpt-4,gpt-4o,gpt-4o-mini,gpt-4-turbo,gpt-3.5-turbo,o1-mini,o1-preview,vision`.

- **Default (when unset):** `agentic,coding,vision,img-gen,decision` — matching
  the shipped `config.yaml` interpolation. When the default applies, the daemon logs a one-shot
  WARNING at startup; set the variable explicitly (even to the default value) to silence it.
- **Strict-when-set:** an explicit list is respected exactly. A model outside the
  list falls back with a WARNING on spawn `model=` override, raises on
  `model_tier=`, and blocks instance creation for agents whose `llm_model` is not
  listed — include `vision`, `img-gen`, and `decision` in any explicit list to
  preserve the defaults' spawn-override coverage (a list missing any of those drops
  the corresponding spawn override for the lifetime of the deployment).
- **Empty/whitespace value = unset** (default applies). Unrestricted mode is
  config.yaml-only: hardcode `allowed_models: []` — there is no env path.
- **Legacy alias** `OPENAI_ALLOWED_MODELS` is still honored when the new name is
  unset (one-shot deprecation warning).

See [docs/setup.md](docs/setup.md#selectable-models-openai_selectable_models) for
the full reference, including the v0.16.0 upgrade note on the `vision` requirement.

For full configuration details, see [docs/setup.md](docs/setup.md).

---

## API Overview

### Main Endpoint Groups

| Group | Base Path | Description |
|-------|-----------|-------------|
| Health | `/api/health` | Server health and version |
| Agents | `/api/agents` | List and manage agents |
| Instances | `/api/instances` | Agent instance lifecycle |
| Jobs | `/api/jobs` | Job queue operations |
| Projects | `/api/projects` | Project management |
| Sources | `/api/sources` | Message source adapters |
| Schedules | `/api/schedules` | Scheduled task management |
| MCP Servers | `/api/mcp-servers` | MCP server management |

**Interactive API docs:** http://localhost:8079/docs (Swagger UI)

---

## Documentation

| Guide | Description |
|-------|-------------|
| [Setup Guide](docs/setup.md) | Complete installation and configuration |
| [Deployment Guide](docs/deployment.md) | **Install, supervise, verify, upgrade and roll back the daemon on macOS** — one-page quick start first (fresh box → launchd-supervised, health-checked), then the dev/demo/live topology across Mac and VM, the Linux/VM systemd runbook, and the staged hardening plan |
| [Architecture](docs/architecture.md) | System design and internals |
| [Job Queue](docs/features/job-queue.md) | Priority scheduling and dead-letter queue |
| [Configuration](docs/configuration/rag-configuration.md) | Configuration reference |
| [Skill Evolution](docs/skill-evolution.md) | Native skill evolution system — skills that learn, adapt, and improve from real execution data |

Full documentation is available in the [`docs/`](docs/) directory.

---

## Development

### Running the Dev Server

```bash
# Development server with auto-reload (port 8079)
./dev.sh
```

### Running Tests

```bash
# All tests
python -m pytest tests/ -v

# Specific test file
python -m pytest tests/unit/test_manager.py -v

# With short traceback
python -m pytest tests/ -v --tb=short

# Watch mode (requires pytest-watch)
ptw tests/ -v
```

Scratch hygiene: every pytest session must run with a per-session `--basetemp` under a per-run root (the repo-root `conftest.py` pins this automatically for in-tree runs) — see [docs/development.md](docs/development.md), Running Tests → Scratch hygiene (mandatory).

### Frontend Development

```bash
cd frontend
npm install
npm start
```

The Angular dev server runs on port 4199 with proxy to the backend API.

---

## Production Deployment

> **Start here to deploy:** [docs/deployment.md](docs/deployment.md) opens with a **one-page quick start** that takes a fresh macOS box to a launchd-supervised daemon answering on `127.0.0.1:9797` — install, supervise, verify healthy — then covers upgrade, rollback, and the Linux/VM lane (an operator runbook, not a fresh-box procedure). **The section below is only the three-environment reference for a daemon you have already installed**; it is not an install procedure.

### Three-Environment Topology

Production work on a single host uses three coexisting environments with always-distinct ports and databases:

| Environment | Purpose | Port | Database | Directory |
|-------------|---------|------|----------|-----------|
| **dev** | Repo working tree (never a deploy target) | 8079 | `ensemble_dev` | the repo itself |
| **demo** | Production-shaped rehearsal — auto-restart/upgrade testing | 7979 | `ensemble_demo` | `~/agents-ensemble-demo` |
| **live** | The real running daemon (read-only; requires explicit confirmation) | 9797 | `ensemble_prod` | `~/agents-ensemble` |

Deploying uses `scripts/deploy.sh` (build if needed → stage → ownership-scoped stop → start via `launcher.sh` → `/livez` + `/readyz` health gate):

```bash
make deploy-demo          # deploy to demo (default target)
make stage-demo           # stage demo without starting it
ENSEMBLE_DEPLOY_LIVE=1 make deploy-live   # live requires explicit operator confirmation
scripts/deploy.sh demo --dry-run          # print the plan, no side effects
```

Useful flags: `--dry-run`, `--build` (force PyInstaller rebuild), `--skip-build`, `--no-start`, `--create-db` (demo-only; the live DB is never created/dropped by tooling).

The demo env file (`.env.prod.demo`) is generated on demand from `.env.prod` with `PORT=7979` and `POSTGRES_DB=ensemble_demo` overridden — it contains real keys, is gitignored, and is never committed. When auto-restart work is done, switching rehearsal from demo → live is config-only (`deploy.sh live`) — the future self-restart path lands on the same script.

Exit codes: `0` ok · `78` config refusal (missing env/binary/target, unconfirmed live) · `75` health gate could not reach the daemon after start · `1` generic failure.

### Standard Installation

`INSTALL_DIR` is required — a bare `make install` refuses with exit 78 — and a live-set target additionally needs `ENSEMBLE_INSTALL_LIVE=1`:

```bash
export INSTALL_DIR="$HOME/agents-ensemble" ENSEMBLE_INSTALL_LIVE=1
make install INSTALL_DIR="$INSTALL_DIR"   # stages .env.prod → .env, launcher, plists
```

Then stage the launchd jobs: `make plist-install INSTALL_DIR="$INSTALL_DIR"` and `make watchdog-install INSTALL_DIR="$INSTALL_DIR"` (see the Deployment Guide §0). Never `sudo` the two plist targets. Write the path as `"$HOME/agents-ensemble"` — a leading `~/…` is expanded **once** by the Makefile before the guard sees it (it resolves to the same live path, so it still needs `ENSEMBLE_INSTALL_LIVE=1`), and a path containing **spaces** is **refused** (exit 78), not silently accepted.

This builds the frontend and installs the complete application to `$INSTALL_DIR`.

### Standalone Binary

```bash
make pyinstaller
```

Creates a standalone executable with bundled frontend.

### Data Directories

| Environment | Data Directory |
|-------------|----------------|
| Development | `./data_dev/` |
| Production | `./data/` |

For the one-page quick start and the full deployment guide — install, supervise, verify, upgrade and roll back on macOS and Linux — see [docs/deployment.md](docs/deployment.md) (§0 is the quick start). For local installation and configuration detail, see [docs/setup.md](docs/setup.md).

---

## License

Copyright (C) 2026 disillusioners

This project is licensed under the GNU Affero General Public License v3.0 only (AGPL-3.0-only).
See [LICENSE](LICENSE) for the full license text.
