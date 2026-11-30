# HANDOFF — pok-frontdoor-audit-lane

**Commission:** Ensemble runtime + doctrine — front-door POK writes, the air-gapped audit lane, the shipped guideline.
**Integration branch:** `feature/pok-frontdoor-audit-lane` (worktree `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-sonic-pok-frontdoor-audit`).
**Base:** `10f4a0261ae36d4c45f89af8c7006846d11a0e49` (= `origin/latest` at branch time and at landing time; unchanged).
**Integration tip (pre-landing):** `ddec317f514b66366489c55619ddbbea251087ab` (merge of C over B over A).
**Landing:** a local `landing/pok-frontdoor-audit` branch built from `origin/latest`, `--no-ff` merge of the integration branch, pushed as `refs/heads/latest` (explicit refspec, no force, no tag, no release cut, no promote).

## Files touched across modules

Three modules, **disjoint** file sets; every module branch merged `--no-ff` in merge-order slot 1→2→3. No merge conflicts on any slot.

**Module A — `pok-explicit-scope` (branch `feature/pok-explicit-scope` @ `923e61ac7`, merge `3d2bcc40a`)**
- `daemon/tools/pok.py` — the five POK tools, `_scope()`, docstrings, `CATEGORY_DOC` (+199/−28 of the module's 538 insertions)
- `tests/unit/tools/test_pok_explicit_scope_unit.py` — NEW (344)
- `tests/unit/tools/test_pok_tools_unit.py` (7 — comments only; no assertion weakened)
- `tests/unit/tools/test_pok_gate_tool_unit.py` (2) — **outside A's declared file set**: required, because the tool's exact field-set pin had to admit the new optional `project_id`. No other module owns this file, so disjointness held.
- `agents/ari/tools_note.md` (+6), `agents/leader/tools_note.md` (+2), `agents/project-manager/tools_note.md` (+2), `agents/devops/tools_note.md` (+2)
- `docs/guidelines/guideline-pok-durable-vs-rolling-state.md` (+2)

**Module B — `security-audit-lane` (branch `feature/security-audit-lane` @ `d8749dc83`, merge `07bd7c0f8`)**
- `scripts/security-audit/provision.sh` — NEW (359)
- `scripts/security-audit/mirror-refresh.sh` — NEW (257)
- `scripts/security-audit/precondition.sh` — NEW (291)
- `scripts/security-audit/scan-offline.sh` — NEW (435)
- `scripts/security-audit/README.md` — NEW (168)
- `docs/runbooks/air-gapped-security-audit.md` — NEW (170)
- `tests/test_security_audit_scripts.sh` — NEW (685)
- `test/packs/security_audit_scripts_test.sh` — NEW (16)
- `.agents/tester/PACKS.md` (+10 — one appended registration block; no existing block touched)

**Module C — `guideline-airgapped-audit` (branch `feature/guideline-airgapped-audit` @ `cb345a11f`, merge `ddec317f5`)**
- `docs/guidelines/guideline-air-gapped-audit-lane.md` — NEW (103)
- `docs/guidelines/README.md` (+1 — the "Later additions" line)

**Integration-only (this file):** `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/HANDOFF.md` — NEW.

**Total:** 21 files, +3033/−28 (20 module files) plus this handoff.

## What changed

1. **POK: an optional explicit target project (`project_id`) on all five tools** (`pok_upsert`, `pok_query`, `pok_curate`, `pok_gate_answer`, `pok_census`). The scope was previously inferred server-side from the calling instance's row, so a **non-scoped front door** (no project, or the system-default project) could not write at all (`pok_no_project` / `pok_default_project`, AC10). Now such a caller **names** the target project. The implicit path is unchanged; the explicit target is (a) verified against the project repository — it must exist and be a real non-default project, (b) **honoured exactly** (never merged with or overridden by the implicit scope), (c) **audited** with a `[POK] scope=explicit tool=… project_id=… caller_instance=… caller_project=… by=…` line, and (d) bounded by the existing fences: the audience/tier rules are **not** widened (`pok_curate`/`pok_census` stay leader/project-manager; `source_tier: curated` stays leader/project-manager), and a **project-linked instance may not name a different project** (`pok_scope_conflict` — dispatch a lane on the target project instead). The gate-answer path is pinned: a pending gate may only be answered for the project it was minted under (`pok_gate_project_mismatch`; nothing written, the pending gate not consumed). New refusal codes: `pok_project_not_found`, `pok_project_lookup_unavailable`, `pok_scope_conflict`, `pok_gate_project_mismatch`.
2. **Air-gapped audit lane (scripts + doctrine; no daemon change).** `provision.sh` (host-side probe/install + a `warm-cache` that never touches the repo's `go.mod`/`go.sum`), `mirror-refresh.sh` (host-side advisory-snapshot refresh with validate → atomic swap → freshness stamp), `precondition.sh` (a strictly read-only **dispatcher-side probe**: toolchain present + snapshot fresh, exit 0 READY / 1 NOT READY / `--json`), `scan-offline.sh` (the lane-side hermetic runner: proxies → `127.0.0.1:9`, `GOPROXY=off`, `GOFLAGS=-mod=readonly`, `GOTOOLCHAIN=local`, `GOWORK=off`, govulncheck `-db file://$HOME/.cache/osv-go-db`), plus a runbook and a hermetic pack. Version pins are explicit and verified (govulncheck v1.10.0, gitleaks 8.30.1, trivy 0.76.2, go ≥ 1.26.1); the runner asserts the target repo's `go.mod`/`go.sum` are byte-identical before and after (exit 4 on mutation) and never prints a secret value.
3. **A shipped doctrine guideline** (`docs/guidelines/guideline-air-gapped-audit-lane.md`, all 10 TEMPLATE sections) owning: no blanket sandbox egress — provision host-side, scan offline against a local snapshot; the offline ⊇ online invariant; POK project scoping for a non-scoped front door; the fresh-base landing discipline; the anti-silent-degradation precondition rule. It ships automatically in the **next release the operator cuts** (`scripts/upgrade/stage.sh` copies `docs/guidelines` → flat `releases/<VERSION>/guidelines/`, manifests `guidelines_tree_sha256`, refuses exit 78 if the tree is absent, and needs VERSION exactly tagged at HEAD — the cut/stage/promote is the human's act).

## What is UNTESTED

- **The new `project_id` parameter is NOT live in the running daemon** (no restart was authorized), so there is **no live front-door exercise**. The capability is proven in-repo only, by the 10 new unit tests. The two doctrine entries were therefore written through the **project-scoped implicit path** (see *How to verify*), not through the new parameter.
- **The mirror-refresh DOWNLOAD path** (download → validate every `<ID>.json` → atomic swap → stamp) was **never executed with egress**. The refusal, validation, swap and stamp-writing logic is covered by the hermetic pack; the network fetch itself is not.
- **The trivy DB refresh** (`trivy image --cache-dir … --download-db-only` against a live registry) — untested.
- **The OSV bundle's flat `<ID>.json` content layout** — the source URL is **reachability-proven** (HTTP 200, 2026-11-30) but the bundle was never downloaded, so its shape is unproven.
- **`provision.sh install` and `warm-cache` end to end** — both require host egress.
- **The recurring nightly scan schedule** — a **human gate**, documented only (no cron entry, no launchd plist, no daemon timer was created).
- **The `acl` module** (pinned `gopsutil v2.20.1+incompatible` → `undefined: KinfoProc` on darwin/Go 1.26) and **the `common` module** (go.mod does not declare `github.com/aws/aws-sdk-go` → does not build as committed) remain unscannable — pre-existing load/build failures, not lane defects; the lane's coverage claim is scoped to modules that load.
- **A scan of a module whose dependencies are not in the warm cache** — the cold-cache failure is exercised only via shims.
- **The guidelines pack cannot go fully green on this host**: its payload leg aborts on its own **D7 fixture-root guard** (the guard accepts only a fixture root under `/tmp`; macOS `TMPDIR` is `/var/folders/…` and `/tmp` resolves to `/private/tmp`). **Proven RED-AT-BASE** — the identical abort and the identical 5-id failure set reproduce at `10f4a0261` without any module commit.
- **`tests/unit/tools/test_upgrade_executor_systemd_service.py`** raises a pytest INTERNALERROR that aborts the whole suite; it was **excluded from both legs** (base and final) so a real failing-id digest could be taken.

## Known risks

- **The audit line derives the tool name from the caller frame** (`inspect.stack()[1].function`): a direct internal `_scope` call logs `tool=unknown`, and the line marks **scope resolution**, not write success (the write-gate ledger carries the write outcome). Accepted from module A with this note rather than a further coder turn.
- **The explicit target is accepted only when the caller's implicit scope is unusable.** A project-linked instance still cannot cross-write (`pok_scope_conflict`). If the Emperor wants "honour the explicit target for everyone" (the looser reading), that is a small follow-up — the parameter is already in the schema.
- **The scripts' "no egress" refusals are enforced by the network being unavailable.** On this host the network **is** available (the grounding research confirms agent bash has no network isolation), so `mirror-refresh.sh` would genuinely download and swap the snapshot if run here. The fence that protects the snapshot is **operator discipline** plus the hard-blocked proxy inside `scan-offline.sh` — not an environment property.
- **Module B's README ASCII diagram** labels the lane "no egress, ever" while the runbook states the truth (the host has egress; the air gap is a discipline). A wording inconsistency between two files, no code impact.
- **The commission's `GOVULNDB=file://…` recipe is inert**: govulncheck v1.10.0 has no such env var, so it leaves the DB at `https://vuln.go.dev` — a silent fall-through to the live database. The shipped recipe uses the **`-db` flag** (module C's revision bundle 2 corrected the guideline). Anyone following the original commission text verbatim will point the scanner at the network.
- **The commission's premise "agent lanes do not have egress" is contradicted** by the grounding commission's POK entry `network-01-bash-tool-has-no-isolation` (agent bash has no network isolation; the 2026-11-27 "no network" was a `GOPROXY=off` install refusal). The doctrine is unaffected — the air gap is a discipline — but the human gate "grant sandbox egress to agent lanes" is **moot**: there is nothing to grant.
- **Leg-order flakiness in the tools suite**: `test_critical_notes_lifecycle.py::…test_happy_path_summary_line_shape_and_persistence` fails at base in the full-suite run but passes solo (ordering/import pollution). `test_dbpool_census_families.py` (×2) and `test_inner_soul_compaction.py::…test_update_memory_md_basic` fail at base **and** fail solo in the final tree — base-existing reds, not module-caused. **Zero new failing ids** in the final tree.
- **`.agents/tester/PACKS.md` was appended to** by module B; a concurrent upstream edit to the same file would conflict at landing (none occurred here).
- **Module C touched only doctrine**; its facts are the sibling modules' contract, and it states the contracted shape rather than claiming presence in its own base tree.

## How to verify

On the **merged** tree (fresh clone or the integration worktree), with `uv sync --frozen` (2 s on a warm cache) and the worktree's own `.venv`:

```
.venv/bin/python -m pytest tests/unit/tools/test_pok_explicit_scope_unit.py -q -p no:cacheprovider   # 10 passed  (the new capability)
.venv/bin/python -m pytest tests/unit/tools/test_pok_*.py tests/unit/services/test_pok_*.py tests/unit/test_pok_*.py -q -p no:cacheprovider   # 538 passed
.venv/bin/python -m pytest tests/unit/test_maintenancer_agent.py -q -p no:cacheprovider   # 3 failed, 70 passed — the 3 are RED-AT-BASE (memory.md prompt file)
.venv/bin/python -m pytest tests/unit/tools -q -p no:cacheprovider --ignore=tests/unit/tools/test_upgrade_executor_systemd_service.py   # 24 failed, 5920 passed, 6 skipped, 1 xfailed (base: 25/5908/7/1 — ZERO new failing ids)
.venv/bin/python -m pytest tests/unit/tools/test_guidelines_registration.py -q -p no:cacheprovider   # 43 passed
bash tests/test_security_audit_scripts.sh                                # RESULT: PASS (52 passed, 0 failed, 0 skipped)
timeout 600 bash test/packs/security_audit_scripts_test.sh                # RESULT: PASS
TMPDIR=/tmp timeout 600 bash test/packs/guidelines_read_tool_unit_test.sh  # 44 passed, 5 failed — the 5 are the RED-AT-BASE D7 guard (macOS /tmp → /private/tmp)
bash scripts/security-audit/provision.sh probe ; echo "exit=$?"           # exit 0 — READY on this host (4 checks)
bash scripts/security-audit/precondition.sh ; echo "exit=$?"              # exit 1 — NOT READY (no freshness stamp yet) => do NOT dispatch
bash scripts/security-audit/mirror-refresh.sh ; echo "exit=$?"            # exit 3 — loud "no egress" refusal (run it WITH the proxy blocked; on this host the network is open)
```

**Base legs for comparison (scratch worktree at `10f4a0261`):** POK+maintenancer selection → 598 passed / 3 failed; `tests/unit/tools` (minus the INTERNALERROR file) → 25 failed / 5908 passed / 7 skipped / 1 xfailed; guidelines pack (`TMPDIR=/tmp`) → 44 passed / 5 failed with the **identical** D7 ids; guidelines pack (default `TMPDIR`) → up-front D7 abort, exit 1.

**Manual probes of the shipped capability:** `govulncheck -version -db "file://$HOME/.cache/osv-go-db"` must print `DB: file:///…/.cache/osv-go-db` (and the same command with `GOVULNDB=file://…` must still print `DB: https://vuln.go.dev` — that is the proof the env var is inert). The precondition probe must print `NOT READY` until a human runs the refresh with egress, which writes the stamp.

**The two doctrine entries** (`security-01-offline-vuln-db-mirror`, `security-02-osv-superset-of-go-vulndb`) were written to this project's POK **through the project-scoped implicit path** (the running daemon does not carry the new parameter — no restart was authorized). They are therefore **not** an end-to-end proof of the new parameter; the in-repo tests are.

## Bash-raises used

**none.** Every bash call stayed within the default ≤ 600 s. The two long legs (the base `tests/unit/tools` leg, 659 s, and the final gates, ~7–8 min) ran as background `proc` jobs (`proc-6e4bbb95`, `proc-db18d130`), not as blocking bash calls. No `proc` job was force-killed; both exited on their own.

## Complexity self-assessment

**medium** — the verdict assessed at plan-open and unchanged by the integration. Drivers: module A changes the tool schema and the scope semantics of a surface **every** agent holds (one optional kwarg + four typed refusals, no service-layer change, no new tool names, the KNOWN_TOOL_NAMES pin of 271 untouched); module B is new host-side scripting (four scripts + a runbook + a hermetic pack, no daemon path, no lane-isolation change); module C is doctrine. No migration, no boot-path change, no egress change, no release cut, no promote, no daemon restart. The commission's own routing note ("the CORE of it is a SMALL RUNTIME CHANGE") was honoured: the POK fix is one parameter plus a resolver branch, and the two empirically-corrected facts (the inert `GOVULNDB` env var; the host **having** egress) were carried into the doctrine rather than into a redesign.
