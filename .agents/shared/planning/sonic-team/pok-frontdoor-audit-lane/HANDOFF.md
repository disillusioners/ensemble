# HANDOFF — pok-frontdoor-audit-lane

**Commission:** Ensemble runtime + doctrine — front-door POK writes, the air-gapped audit lane, the shipped guideline.
**Rounds:** (1) the original 3-module integration, landed as `8349a4822b8def08e7d9851ebbe07d8f28db126d`; (2) **re-dispatch #1** — the reviewer's 8 findings (all adjudicated REAL by sonic-leader), fixed by their owning modules and re-landed on top of `8349a4822`.
**Integration branch:** `feature/pok-frontdoor-audit-lane` (worktree `/Users/nguyenminhkha/All/Code/opensource-projects/agents-ensemble-wt-sonic-pok-frontdoor-audit`).
**Base:** `10f4a0261ae36d4c45f89af8c7006846d11a0e49` (the `origin/latest` of round 1; round 2 was based on the landed `8349a4822`).
**Integration tip (this commit):** `9047b7ee3ff59f6e2e70d19d62efdc9ff172fa00` — the re-land is `land/pok-frontdoor-audit-fix`, built from `origin/latest` and merged `--no-ff` with this branch; the landed merge SHA is recorded in the integration report.
**Landing mechanics (unchanged):** explicit refspec `git push origin land/pok-frontdoor-audit-fix:latest`; no force, no tag, no release cut, no promote, no daemon restart, no `~/agents-ensemble` touch.

## Files touched across modules

**Round 1 — three modules, disjoint file sets, merged `--no-ff` in merge-order slot 1→2→3, no merge conflicts.**

Module A — `pok-explicit-scope` (`923e61ac7` → merge `3d2bcc40a`):
- `daemon/tools/pok.py` — the five POK tools, `_scope()`, docstrings, `CATEGORY_DOC`
- `tests/unit/tools/test_pok_explicit_scope_unit.py` — NEW
- `tests/unit/tools/test_pok_tools_unit.py` — comments only; no assertion weakened
- `tests/unit/tools/test_pok_gate_tool_unit.py` — the tool's exact field-set pin had to admit the new optional `project_id` (outside A's declared set; no other module owns the file)
- `agents/ari/tools_note.md`, `agents/leader/tools_note.md`, `agents/project-manager/tools_note.md`, `agents/devops/tools_note.md`
- `docs/guidelines/guideline-pok-durable-vs-rolling-state.md`

Module B — `security-audit-lane` (`d8749dc83` → merge `07bd7c0f8`):
- `scripts/security-audit/provision.sh`, `mirror-refresh.sh`, `precondition.sh`, `scan-offline.sh`, `README.md` — all NEW
- `docs/runbooks/air-gapped-security-audit.md` — NEW
- `tests/test_security_audit_scripts.sh` — NEW
- `test/packs/security_audit_scripts_test.sh` — NEW
- `.agents/tester/PACKS.md` — one appended registration block (+10); no existing block touched

Module C — `guideline-airgapped-audit` (`cb345a11f` → merge `ddec317f5`):
- `docs/guidelines/guideline-air-gapped-audit-lane.md` — NEW
- `docs/guidelines/README.md` (+1)

Integration-only: `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/HANDOFF.md` — NEW.

**Round 2 — re-dispatch #1: 3 fix branches, disjoint file sets, merged `--no-ff` (A `209fd714b` → B `01e08127a` → C `9047b7ee`), no conflicts.**

Fix A (module A's owner, `552a45c81`) — review findings 3 and 4:
- `daemon/tools/pok.py` (+34/−…): `_scope(explicit_project_id=None, tool_name="")` — the tool name is passed explicitly by all five call sites; the `inspect.stack()[1].function` frame introspection is deleted (0 occurrences remain); an empty name renders `tool=unknown`; the INFO/DEBUG level decision is unchanged
- `tests/unit/tools/test_pok_explicit_scope_unit.py` (+32/−1): `test_audit_line` now pins `tool=pok_upsert`; NEW node `test_audit_line_names_the_read_tool` pins `tool=pok_query` and asserts the read line does NOT claim the write tool
- `agents/ari/tools_note.md` (+6/−5): the front-door bullet names BOTH refusals (`pok_no_project` when linked to no project, `pok_default_project` when it resolves to the system-default project)

Fix B (module B's owner, `7a46dbe5`) — review findings 1, 2 and 5:
- `scripts/security-audit/precondition.sh` (+39): the trivy-DB check now reads `NextUpdate` from `db/metadata.json`; a missing field, an unparseable value or a past timestamp FAILS the probe (exit 1) naming the expiry and the cure
- `scripts/security-audit/scan-offline.sh` (+31): the same rule as `die 3` in the PRE-FLIGHT (before any scanner runs), so a completed govulncheck + gitleaks result is never discarded by a later parse error
- `scripts/security-audit/mirror-refresh.sh` (+8): the stamp records `trivy_db_next_update` alongside `trivy_db_updated_at`
- `scripts/security-audit/README.md` (+21/−14): the air gap is stated as HERMETIC BY THE RUNNER'S SETTINGS / no egress granted BY DESIGN (not enforced by the environment, citing `daemon/tools/bash.py:1293` + `daemon/services/spawn_env_policy.py:52-69`); the advisory counts relabelled to the guideline's labels ("proxy-mode offline 65 vs online 41; layout-mode offline 61 vs online 38", provenance REPORTED)
- `tests/test_security_audit_scripts.sh` (+81): NEW pack leg T24 — an expired fixture DB makes the probe exit 1 and the scan exit 3 (proved pre-flight: govulncheck never starts), a missing `NextUpdate` fails, a future `NextUpdate` stays READY

Fix C (module C's owner, `9bd26343`) — review findings 6 and 8:
- `docs/guidelines/guideline-air-gapped-audit-lane.md` (+1/−1): the landing-discipline mitigation now carries the missing **own worktree** element
- `docs/guidelines/README.md` (+4/−4): the new guideline is folded INTO the "Later additions" sentence (renders as one paragraph) and the verification clause is scoped to the three SEED guidelines, with the later additions explicitly excluded

**Totals:** round 1 = 21 files (+3134/−28, incl. this handoff); round 2 = 10 files (+230/−36).

## What changed

Round 1 (unchanged by this re-dispatch):
1. **POK: an optional explicit target project (`project_id`) on all five tools** (`pok_upsert`, `pok_query`, `pok_curate`, `pok_gate_answer`, `pok_census`). The scope was inferred server-side from the calling instance's row, so a **non-scoped front door** could not write at all (`pok_no_project` / `pok_default_project`, AC10). Such a caller now **names** the target project. The implicit path is unchanged; the explicit target is verified against the project repository (it must exist and be a real non-default project), **honoured exactly**, **audited** (`[POK] scope=explicit tool=… project_id=… caller_instance=… caller_project=… by=…`), and bounded by the existing fences — the audience/tier rules are NOT widened, and a project-linked instance may not name a different project (`pok_scope_conflict`). The gate-answer path is pinned to the pending gate's own project (`pok_gate_project_mismatch`; nothing written, the pending gate not consumed). New refusal codes: `pok_project_not_found`, `pok_project_lookup_unavailable`, `pok_scope_conflict`, `pok_gate_project_mismatch`.
2. **Air-gapped audit lane (scripts + doctrine; no daemon change).** `provision.sh` (host-side probe/install + a `warm-cache` that never touches the repo's `go.mod`/`go.sum`), `mirror-refresh.sh` (host-side snapshot refresh: validate → atomic swap → freshness stamp), `precondition.sh` (a strictly read-only **dispatcher-side probe**: toolchain present + snapshot fresh + the trivy DB unexpired, exit 0 READY / 1 NOT READY / `--json`), `scan-offline.sh` (the lane-side hermetic runner: proxies → `127.0.0.1:9`, `GOPROXY=off`, `GOFLAGS=-mod=readonly`, `GOTOOLCHAIN=local`, `GOWORK=off`, govulncheck `-db file://$HOME/.cache/osv-go-db`), a runbook and a hermetic pack. Version pins are explicit and verified; the runner asserts the target repo's `go.mod`/`go.sum` are byte-identical before and after (exit 4) and never prints a secret value.
3. **A shipped doctrine guideline** (`docs/guidelines/guideline-air-gapped-audit-lane.md`, 10/10 TEMPLATE sections) owning: no blanket sandbox egress — provision host-side, scan offline against a local snapshot; the offline ⊇ online invariant; POK project scoping for a non-scoped front door; the fresh-base landing discipline (fetch → branch from `origin/latest` → **own worktree** → merge the fresh base → never push the stale local branch); the anti-silent-degradation precondition rule. It ships automatically in the **next release the operator cuts** (`scripts/upgrade/stage.sh` copies `docs/guidelines` → flat `releases/<VERSION>/guidelines/`, manifests `guidelines_tree_sha256`, refuses exit 78 if the tree is absent, and needs VERSION exactly tagged at HEAD — the cut/stage/promote are the human's acts).

Round 2 (this re-dispatch):
4. **The audit line's `tool=` is no longer derived from a stack frame** — the name is passed explicitly by each tool, so a wrapper refactor cannot silently mislabel the audited target; the label is now pinned by two tests.
5. **The Trivy-DB expiry is enforced by BOTH gates** — the dispatcher probe exits 1 and the lane runner dies 3 *in pre-flight* when `NextUpdate` is past or absent. Before this, the probe reported READY past expiry, the scan died late with a mis-diagnosed "trivy output could not be parsed" and the completed govulncheck + gitleaks results were discarded — the exact silent-degradation class the lane exists to fix. The stamp now carries `trivy_db_next_update`.
6. **The shipped docs no longer overstate the environment.** The README's "zero network access" / "LANE (no egress, ever)" claims are replaced by the truth (hermetic by the runner's settings; no egress granted BY DESIGN — the agent bash tool has no network isolation), matching guideline §4.3 and the runbook; the README's advisory counts now use the guideline's labels so a reader cannot conclude the mirror is broken.
7. **The landing-discipline rule and the guidelines registry were corrected** (own worktree; one-paragraph entry; the seed-set verification count disambiguated).

## What is UNTESTED

- **The new `project_id` parameter is NOT live in the running daemon** (no restart was authorized): there is **no live front-door exercise**. The capability is proven in-repo only, by the 11-node unit pack. The two doctrine entries were therefore written through the **project-scoped implicit path**, not through the new parameter.
- **The mirror-refresh DOWNLOAD path** (download → validate every `<ID>.json` → atomic swap → stamp) was never executed with egress; the refusal, validation, swap and stamp-writing logic is covered by the hermetic pack, the network fetch is not.
- **The trivy DB refresh** (`trivy image --download-db-only` against a live registry) — untested; consequently the stamp's `trivy_db_next_update` **write path is encoded but unexecuted** (the field's read path IS tested — the pack proves an expired/missing `NextUpdate` fails both gates).
- **The OSV bundle's flat `<ID>.json` content layout** — the source URL is reachability-proven (HTTP 200, 2026-11-30); the bundle was never downloaded, so its shape is unproven.
- **`provision.sh install` and `warm-cache` end to end** — both require host egress.
- **The recurring nightly scan schedule** — a **human gate**, documented only (no cron entry, no launchd plist, no daemon timer).
- **The `acl` module** (pinned `gopsutil v2.20.1+incompatible` → `undefined: KinfoProc` on darwin/Go 1.26) and **the `common` module** (go.mod does not declare `github.com/aws/aws-sdk-go` → does not build as committed) remain unscannable — pre-existing load/build failures; the lane's coverage claim is scoped to modules that load.
- **A scan of a module whose dependencies are not in the warm cache** — the cold-cache failure is exercised only via shims.
- **The audit line's per-LEVEL split** (INFO for writes / DEBUG for reads) is exercised only through the DEBUG-level caplog; no test asserts the level itself. **The `tool=unknown` fallback** (an unnamed caller) is unexercised — no such caller exists today.
- **The RFC3339 parse helper** is exercised on whichever `date` implementation the test host provides (GNU `date -d` OR the BSD `date -j -f` fallback); this host exercises the BSD path.
- **The guidelines pack cannot go fully green on this host**: its payload leg aborts on its own **D7 fixture-root guard** (the guard accepts only a fixture root under `/tmp`; macOS `TMPDIR` is `/var/folders/…` and `/tmp` resolves to `/private/tmp`). **Proven RED-AT-BASE** — the identical abort and the identical 5-id failure set reproduce at `10f4a0261` with no module commit.
- **`tests/unit/tools/test_upgrade_executor_systemd_service.py`** raises a pytest INTERNALERROR that aborts the whole suite; it was **excluded from every leg** (base and final) so a real failing-id digest could be taken.
- **The scan's own `-db file://…` selection against the real mirror was re-measured here** (`DB: file:///Users/…/.cache/osv-go-db`), but a full govulncheck scan over a real module with a warm cache was not re-run in this round.

## Known risks

- **The scripts' "no egress" refusals are enforced by the network being unavailable.** On this host the network **is** available (the grounding research confirms agent bash has no network isolation), so `mirror-refresh.sh` would genuinely download and swap the snapshot if run here. The fence that protects the snapshot is **operator discipline** plus the hard-blocked proxy inside `scan-offline.sh` — not an environment property. The README, the runbook and the guideline now state this uniformly.
- **The trivy check is deliberately stricter than "present".** A DB directory without `db/metadata.json`, or with an unparseable/missing `NextUpdate`, now FAILS the probe and dies 3 in the scan. That is the intended behaviour (the presence-only check was the gap), but it will turn a once-working host RED until the refresh runs.
- **The expiry check depends on the local `date`**: GNU `date -d` first, BSD `date -j -f` fallback; a timestamp in a third format would fail closed (unparseable → NOT READY / die 3), never open.
- **The explicit target is accepted only when the caller's implicit scope is unusable.** A project-linked instance still cannot cross-write (`pok_scope_conflict`). If the Emperor wants "honour the explicit target for everyone" (the looser reading), that is a small follow-up — the parameter is already in the schema.
- **The audit line marks scope RESOLUTION, not write success** (the write-gate ledger carries the write outcome); an empty `tool_name` renders `unknown` rather than a plausible-looking label.
- **The commission's `GOVULNDB=file://…` recipe is inert** (x/vuln v1.10.0 reads no such env var — 0 hits in the source; empirically the DB stays `https://vuln.go.dev`). The shipped recipe uses the **`-db` flag**. Anyone following the original commission text verbatim will point the scanner at the live database. The grounding report's own recipe (`GOVULNDB=off`) carries the same latent fall-through and should be corrected at its source.
- **The commission's premise "agent lanes do not have egress" is contradicted** by the grounding commission's POK entry `network-01-bash-tool-has-no-isolation` (agent bash has no network isolation; the 2026-11-27 "no network" was a `GOPROXY=off` install refusal) and by the grounding report's §Q1/§3 ("No network isolation exists on the agent bash path — VERIFIED"). The doctrine is unaffected — the air gap is a discipline — but the human gate "grant sandbox egress to agent lanes" is **moot**: there is nothing to grant.
- **Leg-order flakiness in the tools suite**: `test_critical_notes_lifecycle.py::…test_happy_path_summary_line_shape_and_persistence` fails at base in the full-suite run but passes solo (ordering/import pollution). `test_dbpool_census_families.py` (×2) and `test_inner_soul_compaction.py::…test_update_memory_md_basic` fail at base **and** solo — base-existing reds, not module-caused. **Zero new failing ids** in the final tree (the set-diff against the tester's base leg is empty in BOTH directions).
- **`.agents/tester/PACKS.md` was appended to** by module B; a concurrent upstream edit to the same file would conflict at landing (none occurred).

## How to verify

On the **merged** tree (fresh clone or the integration worktree), with `uv sync --frozen` (2 s on a warm cache) and the worktree's own `.venv`:

```
ENSEMBLE_SELF_ENV=dev bash scripts/run_tests_scrubbed.sh tests/unit/tools/test_pok_explicit_scope_unit.py -q -p no:cacheprovider   # rc 0 — 11 passed (10 in round 1 + the 2 audit-label assertions folded into 1 new node)
ENSEMBLE_SELF_ENV=dev bash scripts/run_tests_scrubbed.sh tests/unit/tools/test_pok_tools_unit.py tests/unit/tools/test_pok_gate_tool_unit.py -q -p no:cacheprovider   # rc 0 — 72 passed
ENSEMBLE_SELF_ENV=dev bash scripts/run_tests_scrubbed.sh tests/unit/tools/test_guidelines_registration.py -q -p no:cacheprovider   # rc 0 — 43 passed
ENSEMBLE_SELF_ENV=dev bash scripts/run_tests_scrubbed.sh tests/unit/tools -q --tb=no -rf --ignore=tests/unit/tools/test_upgrade_executor_systemd_service.py   # rc 1 — 24 failed, 5921 passed, 6 skipped, 1 xfailed; the 24 ids are IDENTICAL to the tester's base leg (set-diff empty both ways)
ENSEMBLE_SELF_ENV=dev bash scripts/run_tests_scrubbed.sh tests/unit/tools/test_prompt_section_reference_integrity.py tests/unit/tools/test_frozen_tool_name_discovery.py tests/unit/tools/test_ens_env_registration.py tests/unit/tools/test_attestation_registration.py -q --tb=no -rf   # rc 1 — 16 failed (pre-existing, identical ids), 1949 passed
bash tests/test_security_audit_scripts.sh                    # rc 0 — RESULT: PASS (61 passed, 0 failed, 0 skipped)
timeout 300 bash test/packs/security_audit_scripts_test.sh    # rc 0 — RESULT: PASS (61 passed, 0 failed, 0 skipped)
TMPDIR=/tmp timeout 300 bash test/packs/guidelines_read_tool_unit_test.sh   # rc 1 — leg 1: 43 passed; leg 2: 44 passed, 5 failed (the RED-AT-BASE D7 ids)
timeout 300 bash test/packs/pok_cap_read_budget_independence_test.sh ; timeout 300 bash test/packs/pok_gate_prompt_mutations_scratch_unit_test.sh   # rc 0 — RESULT: PASS (3 pins) / PASS (5 passed)
```

**Hermetic smoke (no egress from any lane):**
```
bash scripts/security-audit/provision.sh probe ; echo "exit=$?"     # exit 0 — READY (4 checks passed)
bash scripts/security-audit/precondition.sh ; echo "exit=$?"        # exit 1 — NOT READY (6 passed, 1 unmet)
HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 bash scripts/security-audit/mirror-refresh.sh ; echo "exit=$?"   # exit 3 — REFUSAL (no egress); nothing swapped or stamped
```
**Which check is unmet on this host:** exactly one — `freshness-stamp`: `~/.cache/security-audit/freshness.json` does not exist because no refresh has ever run here (the refresh needs HOST egress and is the human's act). The trivy-DB check now **passes** (`NextUpdate=2026-12-01T07:04:32Z`, still in the future). From 2026-12-01T07:04Z the probe will report **two** unmet checks (stamp + expired trivy DB) instead of dispatching a commission as covered — that is the fix's teeth, and it is date-driven.

**Host-state integrity across every leg:** `~/.cache/osv-go-db` 10077 entries before and after; `~/.cache/trivy-db/db/metadata.json` sha256 `73c1345cefbbb7d7…` before and after; the freshness stamp absent before and after. No lane wrote to the host's caches.

**Manual probe of the shipped selector:** `govulncheck -version -db "file://$HOME/.cache/osv-go-db"` must print `DB: file:///…/.cache/osv-go-db`; the same command with `GOVULNDB=file://…` must still print `DB: https://vuln.go.dev` — that is the proof the env var is inert.

**The two doctrine entries** (`security-01-offline-vuln-db-mirror`, `security-02-osv-superset-of-go-vulndb`) were written to this project's POK **through the project-scoped implicit path** (the running daemon does not carry the new parameter — no restart was authorized). They are therefore **not** an end-to-end proof of the new parameter; the in-repo tests are.

## Bash-raises used

**none**, in both rounds. Every bash call stayed within the default ≤ 600 s. The long legs ran as background `proc` jobs, never as blocking bash calls: the round-1 base leg (`proc-6e4bbb95`, 659 s), the round-1 final gates (`proc-db18d130`), and the round-2 re-run (`proc-ae0e61d8`, ~480 s). No `proc` job was force-killed; all exited on their own.

## Complexity self-assessment

**medium** — the verdict assessed at plan-open and unchanged across both rounds. Drivers: module A changes the tool schema and the scope semantics of a surface **every** agent holds (one optional kwarg + four typed refusals, no service-layer change, no new tool names, the KNOWN_TOOL_NAMES pin of 271 untouched); module B is new host-side scripting (four scripts + a runbook + a hermetic pack, no daemon path, no lane-isolation change); module C is doctrine. Round 2 added **one** enforcement surface (the trivy expiry, now two enforcement points — probe exit 1 and runner `die 3` — plus one stamp field) and four wording corrections; it did not change the band. No migration, no boot-path change, no egress change, no release cut, no promote, no daemon restart. The commission's routing note ("the CORE of it is a SMALL RUNTIME CHANGE") was honoured throughout: the POK fix is one parameter plus a resolver branch, and the empirically-corrected facts (the inert `GOVULNDB` env var; the host **having** egress) were carried into the doctrine rather than into a redesign.
