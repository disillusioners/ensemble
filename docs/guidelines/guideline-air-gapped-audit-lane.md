# guideline-air-gapped-audit-lane

**Status:** draft
**Feature:** the air-gapped security-audit lane, POK project scoping (the explicit `project_id` argument), the fresh-base landing discipline, and the anti-silent-degradation precondition rule — doctrine + docs for the `pok-frontdoor-audit` commission (2026-11-30).
**Audience:** both

---

## 1. Purpose & doctrine

This guideline owns the standing doctrine of four things that ship together in the `pok-frontdoor-audit` commission and cannot be read off the code alone: (a) the **air-gapped audit capability** — provision the toolchain host-side, hold a local advisory snapshot, and scan offline, with no network egress granted to the lane; (b) **POK project scoping** — a non-scoped front door names its target project explicitly, or dispatches a project-scoped lane; (c) the **landing discipline** — branch from the fresh `origin/latest`, own worktree, merge the fresh base immediately before merging, never land on a stale base; and (d) the **anti-silent-degradation rule** — probe preconditions BEFORE dispatching an audit commission.

**The doctrine sentence:** **no blanket sandbox egress — provision host-side, scan offline against a local snapshot.** The offline result is a SUPERSET of the online one; a higher offline count is not a broken mirror.

**POK is project-scoped:** the scope is the calling instance's project. **The landing discipline:** never land on a stale base. **The anti-silent-degradation rule:** a commission whose lane cannot meet its preconditions must NOT be dispatched as if it were covered — run the precondition probe first, and a non-zero exit is a stop, not a warning.

## 2. States

| State | How it is reached | What it looks like from outside | What is INERT in that state |
|---|---|---|---|
| **Toolchain COLD** | scanners not installed at their pinned paths; Go not reachable | `provision.sh` probe reports missing tools | `scan-offline.sh` cannot run; no advisory resolution happens at all |
| **Toolchain WARM** | `provision.sh` install has landed | govulncheck / gitleaks / trivy present; Go at `/usr/local/go/bin/go` (NOT on PATH) | nothing inert — offline scanning is possible |
| **Snapshot ABSENT** | `~/.cache/osv-go-db` missing | offline scan has no advisory source | advisory resolution silently yields nothing — the degradation shape of §8 |
| **Snapshot STALE** | freshness stamp past its acceptable window | refresh is due | scan results are not trustworthy until refreshed; refresh is a HOST act |
| **Snapshot FRESH** | `mirror-refresh.sh` has refreshed the local snapshot | stamp current | nothing inert |
| **Precondition READY** | `precondition.sh` exits 0 | all preconditions hold | nothing inert — the commission may be dispatched |
| **Precondition NOT READY** | `precondition.sh` exits non-zero | one or more preconditions fail | **dispatch is forbidden** — the lane must not claim coverage; no scan is run as if covered |

The **toolchain** and **snapshot** axes feed the **precondition verdict**: a cold toolchain or an absent/stale snapshot is what makes the verdict NOT READY. The verdict is the only gate that authorizes dispatch.

## 3. EXACT enablement steps

Run in this order; do not reorder.

1. **Provision (probe, then install):** `scripts/security-audit/provision.sh` — probe first, install the pinned toolchain on the HOST. Pinned tools: govulncheck v1.10.0 (`~/go/bin`), gitleaks 8.30.1, trivy 0.76.2 (`/opt/homebrew/bin`), Go 1.26.1 at `/usr/local/go/bin/go` (**NOT on PATH** — invoke by absolute path). Trivy DB lives at `~/.cache/trivy-db/db`.
2. **Refresh the advisory snapshot (HOST egress — the HUMAN's act):** `scripts/security-audit/mirror-refresh.sh`. This is the ONLY leg that may use network egress, and it runs on the HOST, never inside the lane. The refresh **refuses rather than acquiring egress** if it cannot reach its source. On 2026-11-30 the refresh ran to completion under the deployed prod plist PATH (exit 0, 21.975 s): it downloaded `https://osv-vulnerabilities.storage.googleapis.com/Go/all.zip` (zip sha256 `af38a17002c6cab2b3b556a361dfaadfcf8c42251776c56b91a4efb54074bdd7`), unpacked a FLAT `<ID>.json` layout, validated 10,077 entries, and swapped atomically; the trivy leg ran under the module-F scoped DOCKER_CONFIG. Live stamp: osv_entry_count 10077, osv_sha256 af38a170..., written 2026-11-30T12:11:35Z. Evidence: `.agents/tester/RESULTS/sonic-pok-frontdoor-audit-lane-results.md:88` and `:119`; `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/mirror-refresh-happy-path.md` (§5). The refresh is the HUMAN's host act; its output shape is verified by the refresh's own validation step.
3. **Probe before dispatch:** `scripts/security-audit/precondition.sh`. Non-zero exit ⇒ do NOT dispatch the commission as covered (§4, §8). Freshness stamp: `${SECURITY_AUDIT_STAMP:-$HOME/.cache/security-audit/freshness.json}` (override via env).
4. **Scan offline:** `scripts/security-audit/scan-offline.sh`. The govulncheck invocation is the offline recipe, verbatim:

   `HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 GOPROXY=off GOFLAGS=-mod=readonly GOTOOLCHAIN=local GOWORK=off govulncheck -db "file://$HOME/.cache/osv-go-db" ./...`

   Mechanism: the SELECTOR is the `-db` FLAG — govulncheck v1.10.0 (x/vuln) has NO `GOVULNDB` environment variable; setting one is silently IGNORED and the DB stays `https://vuln.go.dev` (a live fetch — the silent fall-through this doctrine forbids). With `-db file://…` the client reads the flat OSV dir when `index/modules.json` is absent (x/vuln v1.10.0 `internal/client/client.go` `newLocalClient` → `newHybridSource`). The snapshot is `~/.cache/osv-go-db`, **flat `<ID>.json` OSV files, 10,077 entries**. The dead proxy ports are deliberate — they force fail-closed, not a silent fall-through to the network.

**Restart requirements:** none for the four scripts (they are host-side processes, read at call time). The POK explicit `project_id` parameter is different: it becomes live **only after the daemon is rebuilt + restarted** — a running daemon does not have the new tool argument.

**What NOT to do:** do not grant the lane blanket sandbox egress (the refresh is the human's host act); do not skip step 3 because the toolchain "looks warm"; do not treat an online count as the reference for an offline scan (§4).

**How this guideline reaches an operator (VERIFIED).** `scripts/upgrade/stage.sh` copies the repo's `docs/guidelines` tree verbatim into the FLAT `guidelines/` directory at the release root (`$INSTALL_DIR/releases/<VERSION>/guidelines/`), records `guidelines_tree_sha256` + the per-file `guidelines_manifest` in manifest.json, re-hashes the staged tree locally (fail-closed), and REFUSES to stage (exit 78) when `docs/guidelines/` is missing. VERSION discipline (ADR-009 D3): the stage needs an explicit VERSION whose tag is exactly at HEAD (`git describe --tags --exact-match`), else exit 78 — so cutting + staging + promoting a release is the HUMAN's act, never the lane's. The runtime reader (`daemon/tools/guidelines.py`) resolves `<exe-dir>/guidelines`. Consequence for THIS guideline: because the whole tree is staged, it ships AUTOMATICALLY in the NEXT release the operator cuts from a tip that includes this merge (the tree is at v0.31.68 today; the next version number is the operator's choice) — no version number is claimed here as if it had been cut.

## 4. The rules that bite

1. **Offline ⊇ online.** **Wrong move:** treat a higher offline advisory count as a broken mirror and re-scan online. **Silent consequence:** none if you hold the rule — the offline set legitimately carries advisories the Go vuln DB index has not ingested. Measured by the operator on this host on 2026-11-30 (REPORTED — not independently reproduced in this lane): proxy-mode offline 65 vs online 41; layout-mode offline 61 vs online 38. The OFFLINE count is the higher one in each pair, and it is the expected superset. **Signal:** the count difference itself; it is expected, not a defect.
2. **Three known gaps** (each is a coverage hole, not a scanner failure):
   - `acl` pins `gopsutil v2.20.1+incompatible` → `undefined: KinfoProc` on darwin / Go 1.26 — **unscannable until the dep is bumped**;
   - `common/go.mod` does not declare `github.com/aws/aws-sdk-go` → the module **does not build as committed**;
   - gitleaks' DEFAULT ruleset misses password/secret fields in JSON/YAML (it missed the `.vscode/launch.json` credentials) → **needs a project `.gitleaks.toml`**.
   **Signal:** these show up as clean scans of unscannable material — no signal at all without the rule; mitigation is the precondition + explicit gap disclosure, never "scan passed".
3. **No egress for lanes.** **Wrong move:** let the lane fetch its own advisories — and note the baseline truth: the agent bash tool has NO network isolation (`bash.py:1293`, `spawn_env_policy.py:52-69`), so a lane is not blocked by the environment; the air gap is a DISCIPLINE the scripts enforce (hard-blocked proxy + `GOPROXY=off` + `-db file://…`), not an isolation property. **Silent consequence:** an egress-capable lane defeats the air gap. **Signal:** the refresh refuses; a lane that "acquired egress" has violated the doctrine.
4. **POK default-project refusal + the explicit parameter + `pok_scope_conflict`.** The optional `project_id` argument exists on `pok_upsert`, `pok_query`, `pok_curate`, `pok_gate_answer`, `pok_census` (`daemon/tools/pok.py`). The scope is the calling instance's project; a **NON-SCOPED front door names the target project explicitly**. The system-default project refuses BOTH ways (AC10) — refusal codes `pok_no_project`, `pok_default_project`. A project-linked instance naming a DIFFERENT project refuses with `pok_scope_conflict` — dispatch a lane on the target project instead. Other refusal codes in this family: `pok_project_not_found`, `pok_project_lookup_unavailable`, `pok_gate_project_mismatch`. The explicit target is honoured exactly and audited (§6). **The audience/tier rules are NOT widened:** `pok_curate` / `pok_census` stay leader/project-manager, and `source_tier: curated` stays leader/project-manager. **Signal:** the typed refusal envelope — loud by design.
5. **Never land on a stale base — the local `latest` trap.** A stale local branch `latest` can also carry UNPUSHED local commits. **Wrong move:** branch from a bare `latest` and push that branch. **Silent consequence:** the landing carries commits that were never on the remote, or merges onto a base the commission never reviewed. **Signal:** none at branch time. **Mitigation:** fetch first; branch from `origin/latest` **explicitly** — never from a bare `latest`; work in your OWN worktree; merge the fresh base immediately before the merge; and never push the stale local branch.

## 5. Verification & probe

- **Audit-lane probe:** `scripts/security-audit/precondition.sh` — exit 0 = READY, non-zero = NOT READY (stop, do not dispatch). This is the gate for every audit commission; it is the check whose absence caused §8's incident.
- **Audit-lane pack (sibling module of this commission):** `timeout 600 bash test/packs/security_audit_scripts_test.sh` — the pack that exercises the four scripts hermetically; it lands with the audit-lane module, so in a tree that predates that module the path is absent (that is a version artifact, not a missing check).
- **Guideline-ships probe (registered pack):** `timeout 600 bash test/packs/guidelines_read_tool_unit_test.sh` — its `tests/test_guidelines_payload.sh` leg compares the STAGED guidelines file set/count with the SOURCE `docs/guidelines/`, so this new file must be counted; the registration leg parses every file for a Status line and its sections.
- **What an unrun check MEANS:** a skipped probe is an **open risk, not a pass**. "No scanner complaint" is not evidence of coverage — a scan can be clean precisely because the toolchain was cold or the snapshot absent (§4.2). Record the probe's exit and the stamp, not just the scan output. On macOS the guidelines pack's payload leg aborts on its own D7 fixture-root guard (it accepts only a fixture root under /tmp, while the macOS TMPDIR is /var/folders/... and /tmp resolves to /private/tmp) — a pre-existing harness artifact of the pack, unrelated to this guideline's content; the content legs pass.

## 6. Evidence discipline

- **Freshness stamp:** `${SECURITY_AUDIT_STAMP:-$HOME/.cache/security-audit/freshness.json}` records the snapshot/toolchain freshness metadata used by the precondition verdict. Schema v2 (pinned; implemented by `scripts/security-audit/mirror-refresh.sh`): `{"schema_version":2,"verified_at":"<ISO Z>","verified_at_epoch":<int>,"osv_source":"<url>","osv_sha256":"<zip sha256>","osv_entry_count":<int>,"osv_downloaded":true|false,"trivy_db_updated_at":"<ISO>|null","trivy_db_downloaded_at":"<ISO>|null","trivy_db_next_update":"<ISO>|null","trivy_db_downloaded":true|false,"tool_versions":{"go":"1.26.1","govulncheck":"v1.10.0","gitleaks":"8.30.1","trivy":"0.76.2"}}`. Three distinct times: (1) `trivy_db_updated_at` = artifact BUILD time (trivy metadata.json UpdatedAt); (2) `trivy_db_downloaded_at` = last successful DOWNLOAD (metadata.json DownloadedAt, trivy-written, null if absent); (3) `verified_at`/`verified_at_epoch` = last VERIFIED-FRESH — the ONLY field the stamp-age gate reads (no mtime fallback). `trivy_db_next_update` = live expiry (metadata.json NextUpdate); the artifact expiry gate decides on the ARTIFACT's NextUpdate, never the stamp; the stamp gate additionally refuses a stamp whose recorded expiry is past, and a stamp whose `tool_versions` differ from the live tools (`freshness-stamp-tools`, `freshness-stamp-expiry` — precondition exit 1, scan-offline exit 3). A no-op refresh (trivy skips download when DB fresh — metadata.json byte-identical) prints `trivy DB: verified, not downloaded` and moves ONLY `verified_at`; `trivy_db_downloaded:false`. OSV half: zip always fetched (egress probe); sha identical to previous stamp -> `OSV: verified, unchanged` (no swap); sha differs -> `OSV: downloaded, swapped`. `refreshed_at`/`refreshed_at_epoch` are REMOVED (renamed). Exit contract of mirror-refresh.sh unchanged: 0 verified+stamped (no-op still 0) / 2 usage-env / 3 refused, nothing stamped.
- **Scan artifacts:** the offline scan's output plus the advisory counts (offline vs online) and the freshness stamp; gap disclosures for the three known gaps in §4.2 are part of the evidence, not footnotes.
- **POK explicit-scope audit line:** the explicit target is audited as `[POK] scope=explicit tool=... project_id=... caller_instance=... caller_project=... by=...` — carries the tool, the named project, the caller instance and its project, and the actor.
- **Deliberately NOT recorded:** no secret values — gitleaks runs with `--redact`; evidence is content-free provenance (hashes, paths, counts, verdicts), never the credential itself.

## 7. Rollback

Zero migration. Rollback = delete the four scripts, the runbook, and this guideline; no schema, no DB rows, no config state to unwind. The POK `project_id` parameter is **additive**: an old binary ignores the extra argument, and a new binary that lacks the parameter refuses exactly as before (the pre-parameter behaviour is unchanged). No operator act beyond re-deploying the old release is required.

## 8. First real use

- **2026-11-30 — host proof (the capability):** on this Mac host, three scanners ran offline against the local snapshot (10,077 OSV advisories in `~/.cache/osv-go-db`); the offline-superset measurement was taken (proxy-mode offline 65 vs online 41; layout-mode offline 61 vs online 38 — operator-reported on 2026-11-30, not independently reproduced in this lane). This proved the air-gapped path works with the network hard-blocked.
- **2026-11-27 — the incident this doctrine exists for:** a ydbackend scan **silently degraded to manual review** because the lane had no egress; the missing coverage class was noticed only at delivery. No precondition probe had been run before dispatch. This is the anti-silent-degradation rule's motivating case: without the probe, "done" hid "not covered".

## 9. Status

`draft` — 2026-11-30; no second reader has verified it (not reviewed, not canonical). It ships automatically in the next release the operator cuts from a tip that includes its merge (§3) — no version is asserted as cut.

Honest gap line: the mirror-download source URL and its flat `<ID>.json` layout are now proven (2026-11-30 live refresh; see §3 and §6, schema v2 pinned in §6 and implemented by `scripts/security-audit/mirror-refresh.sh`); the nightly refresh schedule is a **human gate**, not an automated lane; and the POK explicit `project_id` parameter is **not live in the running daemon until a rebuild + restart** (§3). The four scripts, the runbook, and the integration record are landed by sibling modules in this commission; this guideline states their contracted shape, not a claim that they were present in the authoring worktree.

## 10. Source-of-truth pointers

- `scripts/security-audit/provision.sh`
- `scripts/security-audit/mirror-refresh.sh`
- `scripts/security-audit/precondition.sh`
- `scripts/security-audit/scan-offline.sh`
- `docs/runbooks/air-gapped-security-audit.md`
- `daemon/tools/pok.py`
- `daemon/services/pok_service.py`
- `daemon/tools/guidelines.py`
- `scripts/upgrade/stage.sh`
- `docs/guidelines/TEMPLATE.md`
- `.agents/shared/planning/sonic-team/pok-frontdoor-audit-lane/HANDOFF.md` (written by sonic-developer at integration time)
