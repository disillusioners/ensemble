# Makefile for agents-ensemble
# Build and install production version alongside dev

# Installation settings
# PROD_PORT was retired per ADR-014 (D1 FINAL): prod port comes from
# .env.prod staged to INSTALL_DIR/.env (PORT=9797 canonical); the broken
# config.yaml sed is gone (see install target). Operator-facing stop/start
# echo+kill paths use PROD_PORT_FALLBACK (defined below, AFTER ENV_PROD_FILE
# so the := shell expansion actually sees the file name), sourced from .env.prod.
#
# INSTALL_DIR — INERT BY DEFAULT (incident 2026-11-09). The old default
# `?= $(HOME)/agents-ensemble` made the LIVE production install the target
# of every bare make invocation (uninstall = ungated rm -rf of live;
# install = kills the live daemon first). There is NO default anymore:
# every mutating target runs scripts/install-dir-guard.sh as its first
# recipe side effect and refuses with guidance when INSTALL_DIR is empty.
# Explicit INSTALL_DIR resolving to a live dir ($HOME/agents-ensemble,
# /opt/ensemble, plus ENSEMBLE_LIVE_INSTALL_DIRS entries) additionally
# requires ENSEMBLE_INSTALL_LIVE=1; the demo dir ($HOME/agents-ensemble-
# demo) requires ENSEMBLE_INSTALL_DEMO=1. See the guard script header for
# the full contract (sudo form, sanctioned deploy/upgrade lanes).
INSTALL_DIR ?=
# TILDE NORMALIZATION (cross-lane fix 2026-11-09; D3 2026-11-10). The recipes
# now QUOTE $(INSTALL_DIR), so the shell no longer expands a leading `~` —
# the recipe would consume the literal `~/x` while the guard verifies
# `$HOME/x`, a guard/recipe divergence (the F-01 class). Expand the tilde
# ONCE, here, so both sides see the same string. `override` is REQUIRED: a
# command-line `INSTALL_DIR=~/x` beats a makefile assignment (command-line
# variables win), so without `override` the most common spelling would stay
# unexpanded.
# FORM (D3): the naive `patsubst ~/%,$(HOME)/%,$(INSTALL_DIR)` is WRONG —
# `%` in a patsubst REPLACEMENT is the stem specifier, so a literal `%`
# inside $HOME is consumed (HOME=/x%y + '~/z' expands to /xzy/z). This form
# keeps $(HOME) OUT of any replacement: `filter` detects the `~/` prefix,
# `patsubst` strips ONLY that prefix, and $(HOME) is concatenated outside —
# a `%` in HOME is literal. Only `~/` is rewritten; `~user/x` and a bare `~`
# pass through untouched (the guard's unverifiable-spelling refusal keeps
# working), and the empty inert default stays empty.
override INSTALL_DIR := $(if $(filter ~/%,$(INSTALL_DIR)),$(HOME)/$(patsubst ~/%,%,$(INSTALL_DIR)),$(INSTALL_DIR))
export INSTALL_DIR

# DEFAULT GOAL = help (contract g, P0 hotfix 2026-11-09).
# Before this, the FIRST target defined in the file was `install-dir-guard`,
# so a bare `make` ran the guard with an EMPTY target name and died with
# "make <unknown>: REFUSING" (exit 2). The default goal must be a DISPLAY
# target: `help` prints and mutates nothing. `.DEFAULT_GOAL := help` moves NO
# target and adds NO rule, so the structural pins (guard-as-first-prereq,
# guard-as-first-recipe-line, target headers at column 0) are untouched.
.DEFAULT_GOAL := help

# Project structure
BACKEND_DIRS = daemon agents data
CONFIG_FILE = config.yaml
ENV_PROD_FILE = .env.prod
FRONTEND_DIR = frontend
FRONTEND_DIST = frontend/dist/frontend/browser

# Live/demo confirm gate for ALL mutating targets — the single shared
# mechanism (incident 2026-11-09). Reads INSTALL_DIR from the environment
# (exported above, so env-set and command-line forms both arrive); exit 78
# refuses BEFORE any side-effecting recipe line. One implementation, zero
# per-target drift.
GUARD_SCRIPT = scripts/install-dir-guard.sh
.PHONY: install-dir-guard
install-dir-guard:
	@bash $(GUARD_SCRIPT) --target "$(ENS_GUARD_TARGET)"

# Port actually in use by the installed prod daemon: read from .env.prod
# (PORT=…) — the real port source per ADR-014. Defined AFTER ENV_PROD_FILE on
# purpose: := expands immediately, so the ordering is load-bearing. Empty-safe
# (fresh clone, no .env.prod yet → falls back to the canonical 9797).
# `tr -d '\r'` — .env.prod written on Windows/editors with CRLF leaves a
# trailing \r on the PORT= line; sed `s/^PORT=//p` keeps it and the \r then
# breaks lsof (`lsof -ti:9797\r`) and every echoed URL (review m7).
PROD_PORT_FALLBACK := $(shell sed -n 's/^PORT=//p' $(ENV_PROD_FILE) 2>/dev/null | tr -d '\r' | head -1)
PROD_PORT_FALLBACK := $(if $(PROD_PORT_FALLBACK),$(PROD_PORT_FALLBACK),9797)

# PyInstaller settings
PYINSTALLER_SPEC = ensemble.spec
# Binary name
BINARY_NAME = ensemble-prod
BACKUP_NAME = backup-$(BINARY_NAME)-$(shell date +%Y%m%d-%H%M%S).bak
DATA_BACKUP_DIR = data-backup/data-$(shell date +%Y%m%d-%H%M%S)

# Colors for output
GREEN := \033[0;32m
YELLOW := \033[1;33m
RED := \033[0;31m
NC := \033[0m

.PHONY: build install install-deps clean uninstall help sync stop stop-by-port start dev pyinstaller pyinstaller-clean ensure-latest plist-install watchdog-install deploy-demo deploy-live stage-demo upgrade-stage upgrade-promote upgrade-rollback upgrade-status install-dir-guard

help:
	@echo "Available targets:"
	@echo "  make build           - Build the frontend"
	@echo "  make pyinstaller     - Build binary (dist/ensemble-prod, clears dist first)"
	@echo "  make install         - Build and install to INSTALL_DIR (REQUIRED; refuses without it)"
	@echo "                         Live dirs need ENSEMBLE_INSTALL_LIVE=1, demo ENSEMBLE_INSTALL_DEMO=1"
	@echo "  make plist-install   - Copy staged plist to ~/Library/LaunchAgents (prints launchctl hint)"
	@echo "  make watchdog-install - Install the watchdog-watcher launchd agent (m3)"
	@echo "  make install-deps    - Install Python dependencies in INSTALL_DIR"
	@echo "  make sync            - Install dependencies with uv sync"
	@echo "  make start           - Start the daemon (dev flow: stop + start.sh)"
	@echo "  make stop            - Stop ONLY processes owned by INSTALL_DIR (ownership-scoped; never port-based)"
	@echo "  make stop-by-port    - OPT-IN legacy port kill (unsafe on coexistence hosts)"
	@echo "  make deploy-demo     - Deploy to the DEMO env (~/agents-ensemble-demo, :7979, ensemble_demo)"
	@echo "  make deploy-live     - Deploy to LIVE (~/agents-ensemble, :9797) — needs ENSEMBLE_DEPLOY_LIVE=1"
	@echo "  make upgrade-stage|promote|rollback|status - Release pipeline thin wrappers (scripts/upgrade/, P2.1) — pass TARGET=[demo|live|sandbox] + env"
	@echo "  make stage-demo      - Deploy to demo WITHOUT starting it (stage only)"
	@echo "  make dev             - stop + sync + start"
	@echo "  make clean           - Remove build artifacts"
	@echo "  make pyinstaller-clean - Remove PyInstaller build files"
	@echo "  make uninstall       - Remove the install at INSTALL_DIR (REQUIRED; refuses without it)"
	@echo ""
	@echo "REFUSAL NOTE:"
	@echo "  make start  - REFUSES: it inherits the 'stop' prerequisite's guard line,"
	@echo "                which requires INSTALL_DIR (plus the matching confirm var for a"
	@echo "                live/demo dir). It never reaches start.sh until that guard opens."
	@echo "  make dev    - REFUSES the same way via its 'stop' prerequisite; under -j (make >= 3.82)"
	@echo "                the 'sync' step (uv sync in THIS repo) may still run before the refusal"
	@echo "                lands - it touches only this repo, never an install dir."
	@echo ""
	@echo "Variables:"
	@echo "  INSTALL_DIR=$(INSTALL_DIR)  (REQUIRED for install/uninstall/install-deps/stop/stop-by-port/plist-install/watchdog-install)"
	@echo '  ENSEMBLE_INSTALL_LIVE=1   confirm actions on a live dir ($$HOME/agents-ensemble, /opt/ensemble,'
	@echo "                            or ENSEMBLE_LIVE_INSTALL_DIRS entries)"
	@echo '  ENSEMBLE_INSTALL_DEMO=1   confirm actions on $$HOME/agents-ensemble-demo (incl. the deploy/upgrade demo lanes)'
	@echo "  ENSEMBLE_LIVE_INSTALL_DIRS  extra live dirs (colon-separated) added to the protected set"
	@echo "  PROD_PORT_FALLBACK=$(PROD_PORT_FALLBACK) (read from $(ENV_PROD_FILE); real port source is .env.prod per ADR-014)"

# Sync dependencies with uv
sync:
	@echo "$(GREEN)Syncing dependencies (incl. dev group for pytest-timeout)...$(NC)"
	uv sync
	@echo "$(GREEN)Dependencies synced!$(NC)"

# Stop the daemon — OWNERSHIP-SCOPED (incident fix, 2026-08-16).
# `make stop` used to SIGTERM whatever listened on the prod port; on this
# dev+prod coexistence host that is structurally unsafe (it killed the real
# prod — the port is even shared with unrelated clients like Chrome's
# network service). Now ALL stopping is delegated to
# scripts/stop-ensemble.sh, which only ever signals processes OWNED by
# $(INSTALL_DIR):
#   * anchored <INSTALL_DIR>/launcher.sh / ensemble-prod /
#     current/ensemble-prod command-line paths, or
#   * an ensemble-shaped process whose cwd IS the install dir (the
#     relative `./ensemble-prod` start form).
# Port lookups are reporting hints only. Legacy port-kill remains behind
# an explicit opt-in (STOP_BY_PORT=1 make stop) with a loud warning.
# The ownership script also prefers stopping the LAUNCHER first — a
# supervisor that receives SIGTERM forwards it to the daemon child and
# exits with its real exit code, so a stop is never classified as a
# crash and nothing bounces back up (review m5, ownership-redesigned).
STOP_SCRIPT = scripts/stop-ensemble.sh
stop:
	@bash $(GUARD_SCRIPT) --target stop
	@bash $(STOP_SCRIPT) "$(INSTALL_DIR)" "$(PROD_PORT_FALLBACK)"

.PHONY: stop-by-port
# STOP-BY-PORT port source: the TARGET install dir's own staged PORT
# ($(INSTALL_DIR)/.env) — NOT the repo's .env.prod. The legacy port kill is
# gated on the INSTALL_DIR axis (the guard line below), so taking the port
# from an unrelated file DECOUPLED the kill from the gated dir: a sandbox
# INSTALL_DIR passed the guard while the kill still landed on the live prod
# port 9797 (incident 2026-11-09 analysis — the correct live spelling is
# refused, the sandbox spelling reaches the live daemon).
# Fail-closed when the dir has no staged PORT — an unscoped port kill is
# exactly the hazard this gate closes. Silent when INSTALL_DIR is unset or
# empty (2>/dev/null: a stray sed error must never print on unrelated make
# invocations).
STOP_PORT := $(shell sed -n 's/^PORT=//p' "$(INSTALL_DIR)/.env" 2>/dev/null | tr -d '\r' | head -1)
stop-by-port:
	@bash $(GUARD_SCRIPT) --target stop-by-port
	@if [ -z "$(STOP_PORT)" ]; then \
		echo "$(RED)REFUSING — no resolvable PORT in $(INSTALL_DIR)/.env — the legacy port kill cannot be scoped to this install dir.$(NC)"; \
		echo "  Use the ownership-scoped stop instead:  make stop INSTALL_DIR='$(INSTALL_DIR)'"; \
		exit 78; \
	fi
	@echo "$(RED)STOP_BY_PORT: killing by port $(STOP_PORT) can terminate UNRELATED listeners$(NC)"
	@echo "$(RED)(dev+prod coexistence hosts share ports with clients — e.g. browsers). You opted in.$(NC)"
	STOP_BY_PORT=1 bash $(STOP_SCRIPT) "$(INSTALL_DIR)" "$(STOP_PORT)"

# Start the daemon
start: stop
	./start.sh

# Development workflow
dev: stop sync start

# Ensure we are on the latest branch before any build/install
ensure-latest:
	@echo "$(YELLOW)Switching to latest branch...$(NC)"
	git checkout latest
	@if git pull; then \
		echo "$(GREEN)Remote sync OK.$(NC)"; \
	else \
		echo "$(YELLOW)remote sync skipped/failed — proceeding with local latest$(NC)"; \
	fi

# Build frontend
# D4c (qna-angular-spa): corepack + `npm ci --prefer-offline` replace the
# floating `npm install` — installs EXACTLY package-lock.json under the npm
# version pinned by package.json `packageManager` (npm@10.9.4; Node pinned by
# frontend/.nvmrc). `npm run build` itself is UNCHANGED (it is
# `ng build frontend && npm run build:qa-app`, incl. the qa-app post-build
# stable-entry step). Both added steps are fatal — an unpinned toolchain is
# not a reproducible build.
# D7b/E7: the delivery-time disk re-check (12 GiB floor, fail-closed, exit 78)
# lives in the release-lane wrapper scripts/upgrade/_build_frontend.sh — the
# path stage.sh's own refusal text tells the operator to run. It is
# deliberately NOT duplicated here: this dev target hangs off `ensure-latest`
# (which would yank a feature branch), and a second copy of the floor
# constant is the duplicated-machinery shape the plan rules out.
build: ensure-latest
	@echo "$(GREEN)Building frontend...$(NC)"
	cd $(FRONTEND_DIR) && corepack enable && npm ci --prefer-offline && npm run build
	@echo "$(GREEN)Build complete!$(NC)"

# Install Python dependencies in production directory
install-deps:
	@bash $(GUARD_SCRIPT) --target install-deps
	@echo "$(GREEN)Installing Python dependencies in $(INSTALL_DIR)...$(NC)"
	@if [ ! -d "$(INSTALL_DIR)" ]; then \
		echo "$(RED)Error: $(INSTALL_DIR) does not exist. Run 'make install' first.$(NC)"; \
		exit 1; \
	fi
	cd "$(INSTALL_DIR)" && \
	if command -v uv >/dev/null 2>&1; then \
		echo "$(GREEN)Using uv to sync dependencies...$(NC)"; \
		uv sync; \
	else \
		echo "$(GREEN)Using pip to create venv and install dependencies...$(NC)"; \
		python3 -m venv .venv && .venv/bin/pip install -e .; \
	fi
	@echo "$(GREEN)Dependencies installed!$(NC)"

# Install production version.
# GUARD ORDERING (incident 2026-11-09): the confirm gate is BOTH the first
# PREREQ (so a refusal fires before the pyinstaller → build → ensure-latest
# chain — ensure-latest does `git checkout latest`, which must never run on
# an unconfirmed invocation) AND the first recipe line (belt against `-j`
# reordering; the recipe line precedes stop-ensemble.sh, the first
# side-effecting line).
# `-j` BOUND (contract i): the guard is a PREREQ and the install RECIPE's
# first line, and every `$(INSTALL_DIR)` mutation lives in that recipe —
# which never runs after a failed prereq — so under `-j` the destructive
# exposure is BOUNDED. The guard prereq PRECEDES the whole pyinstaller →
# build → ensure-latest chain (ensure-latest is transitive, not a sibling),
# so a refusal aborts BEFORE the toolchain chain and `git checkout latest`
# never runs (verified end-to-end with a live-shaped target). On this host
# (make 3.81) the invocation is fully serial anyway (see the .NOTPARALLEL
# note below). (The old "~10ms" figure was a scheduling argument, not a
# measurement — measured guard cost is 20-40 ms; it bounds nothing, the
# prereq/recipe ordering above does.)
# `.NOTPARALLEL: install` (below) serialises the install prerequisite chain
# — with an explicit VERSION SCOPE, because the two forms differ:
#   * GNU Make 3.81 and OLDER: the directive is NOT target-scoped; the
#     legacy semantics serialise the WHOLE invocation (measured 4.20s/4.35s
#     against 2.23s for the same two-goal build). That is a superset of the
#     intended effect, so the bound above still holds — at the cost of
#     parallelism.
#   * GNU Make 3.82 and NEWER: target-scoped to `install`.
# RESIDUAL (disclosed in the help text, Makefile:119-121, and ACCEPTED):
# the directive does NOT cover `make -j dev` (`dev: stop sync start`). On
# make >= 3.82 its scope is `install` only, so dev's `sync` step (`uv sync`,
# which mutates THIS repo's .venv — repo-scoped, never an install dir) can
# still run before the refusal lands. On 3.81 the accidental global
# serialisation happens to cover `dev` as well.
.NOTPARALLEL: install
install: ENS_GUARD_TARGET = install
install: install-dir-guard pyinstaller
	@bash $(GUARD_SCRIPT) --target install
	@echo "$(GREEN)Installing to $(INSTALL_DIR)...$(NC)"
	
	# Stop only what THIS install owns — ownership-scoped, never port-based
	# (incident fix 2026-08-16; see scripts/stop-ensemble.sh). A foreign
	# daemon on the same port (dev+prod coexistence) is reported, not killed.
	@echo "$(YELLOW)Stopping processes owned by $(INSTALL_DIR) (ownership-scoped)...$(NC)"
	@bash $(STOP_SCRIPT) "$(INSTALL_DIR)" "$(PROD_PORT_FALLBACK)" || true
	
	# Clean up old backups (keep only 2 most recent)
	@echo "$(YELLOW)Cleaning up old backups...$(NC)"; \
	cd "$(INSTALL_DIR)" && { \
		ls -dt backup-$(BINARY_NAME)-*.bak 2>/dev/null | tail -n +3 | xargs rm -f 2>/dev/null || true; \
		ls -dt data-backup/data-* 2>/dev/null | tail -n +3 | xargs rm -rf 2>/dev/null || true; \
	}; \
	echo "$(GREEN)Cleanup complete.$(NC)"
	
	# Backup existing binary if present
	@if [ -f "$(INSTALL_DIR)/$(BINARY_NAME)" ]; then \
		echo "$(YELLOW)Backing up existing $(BINARY_NAME)...$(NC)"; \
		mv "$(INSTALL_DIR)/$(BINARY_NAME)" "$(INSTALL_DIR)/$(BACKUP_NAME)"; \
		echo "$(GREEN)Backed up to $(BACKUP_NAME)$(NC)"; \
	else \
		echo "$(GREEN)No existing binary to backup.$(NC)"; \
	fi
	
	# Backup only what is needed from the existing data directory.
	# PostgreSQL holds the real state (instances + checkpoints) when
	# ensemble.json selects "postgres"; the on-disk SQLite DBs there are
	# stale, so copying them (especially checkpoints.db, often many GB)
	# is wasteful. We always back up ensemble.json (backend selector +
	# runtime config). In sqlite mode we additionally back up
	# instances.db and checkpoints.db with their WAL/SHM sidecars.
	@if [ -d "$(INSTALL_DIR)/data" ] && [ "$$(ls -A "$(INSTALL_DIR)/data" 2>/dev/null)" ]; then \
		echo "$(YELLOW)Backing up existing data directory (selective)...$(NC)"; \
		mkdir -p "$(INSTALL_DIR)/$(DATA_BACKUP_DIR)"; \
		if command -v python3 >/dev/null 2>&1 && [ -f "$(INSTALL_DIR)/data/ensemble.json" ]; then \
			BACKEND=$$(python3 -c "import json,sys; print(json.load(open('$(INSTALL_DIR)/data/ensemble.json')).get('database','sqlite'))" 2>/dev/null || echo sqlite); \
		else \
			BACKEND=sqlite; \
		fi; \
		echo "  detected backend: $$BACKEND"; \
		FILES="ensemble.json"; \
		if [ "$$BACKEND" = "sqlite" ]; then \
			FILES="$$FILES instances.db instances.db-wal instances.db-shm checkpoints.db checkpoints.db-wal checkpoints.db-shm"; \
		fi; \
		for f in $$FILES; do \
			if [ -f "$(INSTALL_DIR)/data/$$f" ]; then \
				cp -p "$(INSTALL_DIR)/data/$$f" "$(INSTALL_DIR)/$(DATA_BACKUP_DIR)/"; \
				echo "  backed up $$f"; \
			fi; \
		done; \
		echo "$(GREEN)Backed up to $(DATA_BACKUP_DIR)$(NC)"; \
	else \
		echo "$(GREEN)No existing data to backup.$(NC)"; \
	fi
	
	# Create installation directory
	mkdir -p "$(INSTALL_DIR)"
	mkdir -p "$(INSTALL_DIR)/data"
	
	# Copy binary
	@echo "$(YELLOW)Installing $(BINARY_NAME)...$(NC)"
	cp dist/$(BINARY_NAME) "$(INSTALL_DIR)/$(BINARY_NAME)"
	chmod +x "$(INSTALL_DIR)/$(BINARY_NAME)"
	
	# Remove daemon folder if exists (binary is self-contained, local daemon would shadow bundled code)
	@if [ -d "$(INSTALL_DIR)/daemon" ]; then \
		echo "$(YELLOW)Removing old daemon folder (binary is self-contained)...$(NC)"; \
		rm -rf "$(INSTALL_DIR)/daemon"; \
	fi
	
	# Copy agents directory (clean copy)
	@echo "$(YELLOW)Copying agents...$(NC)"
	rm -rf "$(INSTALL_DIR)/agents"
	cp -r $(CURDIR)/agents "$(INSTALL_DIR)/agents"
	
	# Copy config.yaml AS-IS (no port munging — the old sed targeting
	# 'port: ${PORT:-8079}' never matched the actual 'port: ${PORT:-8088}'
	# default and is retired per ADR-014: the prod port comes from .env.prod
	# staged to INSTALL_DIR/.env, which config.yaml's ${PORT:-…} interpolation
	# resolves from the exported environment)
	@echo "$(YELLOW)Copying config.yaml (unmodified)...$(NC)"
	cp $(CONFIG_FILE) "$(INSTALL_DIR)/$(CONFIG_FILE)"
	
	# Stage env: repo .env.prod → INSTALL_DIR/.env — the single canonical
	# prod env source (ADR-014). No .env / .env.example fallback anymore:
	# staging a dev env into prod silently was a misconfiguration risk;
	# prod requires explicit intent. Override knob: ENV_PROD_FILE.
	@echo "$(YELLOW)Staging $(ENV_PROD_FILE) → $(INSTALL_DIR)/.env...$(NC)"
	@if [ ! -f "$(ENV_PROD_FILE)" ]; then \
		echo "$(RED)Error: $(ENV_PROD_FILE) not found in repo root.$(NC)"; \
		echo "$(RED)Prod install requires an explicit prod env file (ADR-014).$(NC)"; \
		echo "$(RED)Create it from the tracked template:  cp .env.prod.example .env.prod$(NC)"; \
		echo "$(RED)then set PORT=9797 (canonical prod port) and your prod values.$(NC)"; \
		exit 1; \
	fi
	cp $(ENV_PROD_FILE) "$(INSTALL_DIR)/.env"
	
	# Stage the launchd plist with the real install path substituted
	# (template lives in scripts/com.ensemble.prod.plist with placeholders).
	# Literal substitution (review m8): the old `sed 's|…|$(INSTALL_DIR)|g'`
	# — and equally an `awk -v rep=…` + gsub form — deliberately NOT used —
	# reinterprets `&` (expands to the matched placeholder) and `\` in
	# INSTALL_DIR. This awk uses ENVIRON (no -v unescaping) + index/substr
	# splicing, which is byte-literal. Proven with INSTALL_DIR='/tmp/a&b\|c'
	# → placeholder replaced by exactly that string. The redirect is quoted
	# for the same reason (shell split/glob safety).
	@echo "$(YELLOW)Staging launcher + plist...$(NC)"
	cp $(CURDIR)/launcher.sh "$(INSTALL_DIR)/launcher.sh"
	chmod +x "$(INSTALL_DIR)/launcher.sh"
	mkdir -p "$(INSTALL_DIR)/data"
	INSTALL_DIR='$(INSTALL_DIR)' awk 'BEGIN { rep = ENVIRON["INSTALL_DIR"]; p = "INSTALL_DIR_PLACEHOLDER"; lp = length(p) } { while ((i = index($$0, p)) > 0) $$0 = substr($$0, 1, i - 1) rep substr($$0, i + lp); print }' scripts/com.ensemble.prod.plist \
		> "$(INSTALL_DIR)/data/com.ensemble.prod.plist"
	# Watchdog-watcher (m3): stage the script + its launchd-agent plist
	# (same literal-substitution awk as above — no sed `&` hazards).
	mkdir -p "$(INSTALL_DIR)/scripts"
	cp $(CURDIR)/scripts/watchdog-watcher.sh "$(INSTALL_DIR)/scripts/watchdog-watcher.sh"
	chmod +x "$(INSTALL_DIR)/scripts/watchdog-watcher.sh"
	INSTALL_DIR='$(INSTALL_DIR)' awk 'BEGIN { rep = ENVIRON["INSTALL_DIR"]; p = "INSTALL_DIR_PLACEHOLDER"; lp = length(p) } { while ((i = index($$0, p)) > 0) $$0 = substr($$0, 1, i - 1) rep substr($$0, i + lp); print }' scripts/com.ensemble.watchdog.plist \
		> "$(INSTALL_DIR)/data/com.ensemble.watchdog.plist"
	# D3: ship the EXECUTOR SCRIPT FAMILY into the install dir at the
	# canonical payload-relative paths (scripts/upgrade/* +
	# scripts/stop-ensemble.sh + scripts/install-dir-guard.sh). Until this,
	# the install dir carried ONLY watchdog-watcher.sh under scripts/ — the
	# promote stop step resolves its stop script as the SIBLING one level up
	# of the calling script's dir (lib.sh stop_via_stop_script:
	# <scripts_dir>/../stop-ensemble.sh — the W4 single source of truth; the
	# old $(pwd)/scripts fallback is deleted) and a missing sibling => rc=127 =>
	# the promote aborted before the flip (the v0.29.16 halt class). The
	# canonical list + the placement primitives live in
	# scripts/upgrade/executor_family.sh — the SAME file the release payload
	# assembler uses, so the payload and the flat install cannot drift.
	@echo "$(YELLOW)Installing executor script family (scripts/upgrade + stop-ensemble + install-dir-guard)...$(NC)"
	@bash $(CURDIR)/scripts/upgrade/executor_family.sh --install "$(CURDIR)" "$(INSTALL_DIR)" || { \
		echo "$(RED)Error: executor script family install FAILED — refusing an install that carries no executor scripts (the promote stop step would resolve no stop script).$(NC)"; \
		exit 1; \
	}
	
	# Copy frontend build (preserve frontend/dist/frontend/browser structure)
	@echo "$(YELLOW)Copying frontend...$(NC)"
	rm -rf "$(INSTALL_DIR)/frontend/dist"
	mkdir -p "$(INSTALL_DIR)/frontend/dist/frontend/browser"
	cp -r $(FRONTEND_DIST)/* "$(INSTALL_DIR)/frontend/dist/frontend/browser/" || echo "$(YELLOW)Warning: Frontend not built. Run 'make build' first.$(NC)"
	
	@echo "$(GREEN)Installation complete!$(NC)"
	@echo ""
	@echo "Production version installed to: $(INSTALL_DIR)"
	@echo "Binary: ensemble-prod"
	@echo "Port: $(PROD_PORT_FALLBACK) (from $(ENV_PROD_FILE) → $(INSTALL_DIR)/.env, ADR-014)"
	@echo ""
	@echo "To start (launchd):  make plist-install   # then bootstrap per its hint"
	@echo "To start (manual):   cd $(INSTALL_DIR) && ./launcher.sh"
	@echo "API Docs: http://localhost:$(PROD_PORT_FALLBACK)/docs"
	@echo "UI:       http://localhost:$(PROD_PORT_FALLBACK)"
	@echo "Health:   http://localhost:$(PROD_PORT_FALLBACK)/livez and /readyz"
	@echo ""
	@echo "Required files in working directory:"
	@echo "  - config.yaml"
	@echo "  - .env"
	@echo "  - agents/"
	@echo "  - frontend/dist/"
	@echo "  - data/"

# Copy the staged plist (INSTALL_DIR/data/com.ensemble.prod.plist, path already
# sed'd by `make install`) into ~/Library/LaunchAgents and print the
# bootstrap hint. Convenience only — the operator runs launchctl by hand.
plist-install:
	@bash $(GUARD_SCRIPT) --target plist-install --require-live
	@if [ ! -f "$(INSTALL_DIR)/data/com.ensemble.prod.plist" ]; then \
		echo "$(RED)Error: $(INSTALL_DIR)/data/com.ensemble.prod.plist not found — run 'make install' first.$(NC)"; \
		exit 1; \
	fi
	mkdir -p "$(HOME)/Library/LaunchAgents"
	cp "$(INSTALL_DIR)/data/com.ensemble.prod.plist" "$(HOME)/Library/LaunchAgents/com.ensemble.prod.plist"
	@echo "$(GREEN)Plist installed: $(HOME)/Library/LaunchAgents/com.ensemble.prod.plist$(NC)"
	@echo ""
	@echo "To load it (macOS launchd):"
	@echo "  launchctl bootstrap gui/$$(id -u) $(HOME)/Library/LaunchAgents/com.ensemble.prod.plist"
	@echo ""
	@echo "To unload:"
	@echo "  launchctl bootout gui/$$(id -u)/com.ensemble.prod"
	@echo ""
	@echo "Logs: $(INSTALL_DIR)/data/launcher.log (stdout) + launcher.err.log (stderr)"

# Watchdog-watcher launchd AGENT (Auto-Restart Phase 1, m3): stages the
# plist with the real path (if missing) and copies it to
# ~/Library/LaunchAgents. Watches /livez every 300s; notifies when the
# daemon has been absent >600s. Observation only — never restarts.
# Demo-env variant: hand-duplicate the plist with Label
# com.ensemble.watchdog.demo + the demo INSTALL_DIR (see the template's
# DEMO USAGE note) — same convention as com.ensemble.prod.plist. The file
# NAME must be label-verbatim: com.ensemble.watchdog.demo.plist. The
# 2026-11-14 hand-back halt (docs/incidents/2026-11-14-macos-launchd-
# handback-halt.md §7b) ratified plist filename == job label as a pipeline
# invariant — the hand-back resolver's deterministic fallback derives the
# path from the label, so a mis-named plist (e.g. the legacy host file
# ensemble-demo.plist, label com.ensemble.demo) breaks resolution.
watchdog-install:
	@bash $(GUARD_SCRIPT) --target watchdog-install --require-live
	@if [ ! -f "$(INSTALL_DIR)/data/com.ensemble.watchdog.plist" ]; then \
		if [ -f "$(INSTALL_DIR)/scripts/watchdog-watcher.sh" ]; then \
			INSTALL_DIR='$(INSTALL_DIR)' awk 'BEGIN { rep = ENVIRON["INSTALL_DIR"]; p = "INSTALL_DIR_PLACEHOLDER"; lp = length(p) } { while ((i = index($$0, p)) > 0) $$0 = substr($$0, 1, i - 1) rep substr($$0, i + lp); print }' $(CURDIR)/scripts/com.ensemble.watchdog.plist > "$(INSTALL_DIR)/data/com.ensemble.watchdog.plist"; \
		else \
			echo "$(RED)Error: $(INSTALL_DIR)/scripts/watchdog-watcher.sh not found — run 'make install' first.$(NC)"; \
			exit 1; \
		fi; \
	fi
	mkdir -p "$(HOME)/Library/LaunchAgents"
	cp "$(INSTALL_DIR)/data/com.ensemble.watchdog.plist" "$(HOME)/Library/LaunchAgents/com.ensemble.watchdog.plist"
	@echo "$(GREEN)Watchdog-watcher agent installed: $(HOME)/Library/LaunchAgents/com.ensemble.watchdog.plist$(NC)"
	@echo ""
	@echo "To load it (macOS launchd):"
	@echo "  launchctl bootstrap gui/$$(id -u) $(HOME)/Library/LaunchAgents/com.ensemble.watchdog.plist"
	@echo ""
	@echo "To unload:"
	@echo "  launchctl bootout gui/$$(id -u)/com.ensemble.watchdog"
	@echo ""
	@echo "Logs: $(INSTALL_DIR)/data/watchdog.log (notifies after 600s of /livez absence)"

# Deploy targets (Auto-Restart Phase 1, 3-env topology: dev 8079 / demo 7979 /
# live 9797). Thin wrappers over scripts/deploy.sh — all logic (config table,
# guards, ownership-scoped stop, health gate, live-PID assertion) lives there.
# deploy-live additionally demands ENSEMBLE_DEPLOY_LIVE=1 (deploy.sh refuses
# otherwise — live is the running orchestrator, read-only until the feature
# is done). Extra flags pass through, e.g.: make deploy-demo ARGS="--build".
DEPLOY_SCRIPT = scripts/deploy.sh
deploy-demo:
	bash $(DEPLOY_SCRIPT) demo $(ARGS)

deploy-live:
	bash $(DEPLOY_SCRIPT) live $(ARGS)

stage-demo:
	bash $(DEPLOY_SCRIPT) demo --no-start $(ARGS)

# Upgrade pipeline targets (Self-Restart/Self-Upgrade Phase 2, P2.1 T9) —
# THIN WRAPPERS ONLY: every script under scripts/upgrade/ owns ALL pipeline
# logic (env table, live guard, journal, lock, integrity, gate, rollback —
# ADR-018). The release path NEVER auto-pulls: it builds from the LOCAL
# checkout only (ADR-009 D3 — explicit VERSION, fail-if-not-at-tag, no
# `git pull`/`git fetch` anywhere in scripts/upgrade/), and these wrappers
# must NEVER invoke make build/pyinstaller/install (the ensure-latest chain
# would yank the feature branch — deploy.sh:19-22 rationale).
# Usage: make upgrade-stage TARGET=sandbox INSTALL_DIR=/tmp/ens-sbx PORT=8377 \
#            VERSION=v1 ARGS="--skip-build ./stub"
#        make upgrade-promote TARGET=demo VERSION=v0.10.6
#        make upgrade-rollback TARGET=sandbox ARGS="--to v3"
#        make upgrade-status TARGET=sandbox INSTALL_DIR=/tmp/ens-sbx PORT=8377
# TARGET/INSTALL_DIR/PORT/POSTGRES_DB/VERSION pass through the environment
# (command-line make variables are exported to the recipe).
upgrade-stage:
	@bash scripts/upgrade/stage.sh $(TARGET) $(ARGS)

upgrade-promote:
	@bash scripts/upgrade/promote.sh $(TARGET) $(ARGS)

upgrade-rollback:
	@bash scripts/upgrade/rollback.sh $(TARGET) $(ARGS)

upgrade-status:
	@bash scripts/upgrade/status.sh $(TARGET) $(ARGS)

# Clean build artifacts
clean:
	@echo "$(GREEN)Cleaning build artifacts...$(NC)"
	rm -rf $(FRONTEND_DIR)/dist
	rm -rf $(FRONTEND_DIR)/.angular
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	@echo "$(GREEN)Clean complete!$(NC)"

# PyInstaller build targets
pyinstaller-clean:
	@echo "$(GREEN)Cleaning PyInstaller artifacts...$(NC)"
	rm -rf build/ dist/
	@echo "$(GREEN)PyInstaller clean complete!$(NC)"

pyinstaller: build
	@echo "$(GREEN)Building production binary with PyInstaller...$(NC)"
	@echo "$(YELLOW)Clearing build and dist directories...$(NC)"
	rm -rf build/ dist/
	uv run python -m PyInstaller $(PYINSTALLER_SPEC)
	@echo "$(GREEN)Binary built: dist/$(BINARY_NAME)$(NC)"

# Uninstall production version.
# GUARD FIRST (incident 2026-11-09): this recipe is a bare ungated
# `rm -rf $(INSTALL_DIR)` — the guard line above it is what stands between
# a stray make invocation and the live tree. With INSTALL_DIR unset the
# guard refuses (inert default); with a live/demo dir it demands the
# per-path confirm var. Stop-free recipe (echo/rm -rf/echo only — no
# script calls), which is why uninstall is the make-level proceed-proof
# target in tests.
uninstall:
	@bash $(GUARD_SCRIPT) --target uninstall
	@echo "$(YELLOW)Removing $(INSTALL_DIR)...$(NC)"
	rm -rf "$(INSTALL_DIR)"
	@echo "$(GREEN)Uninstall complete!$(NC)"
