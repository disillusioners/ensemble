# HANDOFF — Sonic Contract Revision v1.3 (C1–C5) — REFRESHED for re-dispatch #1 + addendum-A sweep

**Commission:** five contract edits to the sonic team contract — C1 explore retry-on-timeout = ONE logical call; C2 verdict-vocabulary normalisation; C3 maintenancer as documented deadlock-breaker; C4 knowledge write at the tier that learns (read-only commissions NOT exempt); C5 the re-verify leg mandatory and observable — plus re-derived relay figures and a STAGE-ONLY release (NO live promote).

**Waves:** wave 1 (C1–C5 landed) → re-dispatch #1 (six review findings fixed) → addendum A (the expanded verdict-surface sweep). Task worktree `/home/nea/ensemble-src-wt-sonic-contract-v13r3` · branch `sonic/contract-v13r3` · base `2d3474541` (the v1.3 tip) · **the integration tip is the commit that carries this file; the RELEASE tip is the annotated tag one commit above it (the version bump)** — both are recorded in the release manifest's `source_commit` and in the stage sidecars. **Supersedes v0.32.29** (the failed wave: remote tag retained as the record, release dir disposed, claim row `superseded` + not-promotable) and the interim v0.32.31.

**Release identity (item ②, named explicitly):** the v0.32.32 cut's **integration tip / bump parent = `683849941`** and its **HANDOFF commit = `08634f2f3`**; the release tip is the annotated tag `v0.32.32` = `b13a2362f` (the bump commit, one above `683849941`). This bounded completion cycle continues on the branch `sonic/v1record-remediation` and moves NOTHING: **no tag, no push of `latest`, no stage, no promote** — the five contract edits stay FAIL and v0.32.32 stays exactly as staged.

**Counts (item ②):** at the v0.32.32 cut the pack measured **27 assertions / 97 legs / 33 commission-added legs**; this cycle's pack change moves them to **27 / 98 / 34** (+`A29-drop-v1-header-marker`).

**Bounded completion cycle (the v1 RECORD + five items):** ① the v1 record's false header status REPLACED (`SUPERSEDED — HISTORICAL RECORD, NON-BINDING, REFERENCE-ONLY`) and its `execute this spec top-to-bottom` implementer contract VOIDED, a NON-BINDING banner under the title, pointer markers on the three cited surfaces (`:250` two-token verdict list, `:269` max-1 re-dispatch, `:318` reviewer two-token) and the `:276` §3 marker kept — 12 insertions / 2 deletions, the only deletions being the two authorized header lines; ② the HANDOFF tip names + counts above; ③ the CHANGELOG `v0.32.32` section (staged, not promoted); ④ the maintenancer WHEN clause corrected to "an exhausted NEEDS-REVISION cycle (the one fix attempt spent)" in both leader artifacts and in every record copy (decisions R23, V1-3 §4 + §2 quote, the v1.1 §11.1 C3 row); ⑤ §11.1's C4 row now cites the operative v1.1 spec's `:124` (the developer knowledge-posture row) and `:174–175` (§2.3's "NEVER `experience()`"). Additions B/C: the v0.32.29 sidecars moved out of volatile `/tmp` into `.agents/shared/planning/sonic-team/sonic-contract-v13/v0.32.29-sidecars/` (`ensemble-prod.build-provenance.json` `5d9af6d5b47d`, `index.html.build-provenance.json` `5c942381ea6b`, `manifest.json` `d405f1c2882f` — byte-identical to their `/tmp` sources) and the wave-2 tester receipt folded in byte-identical (`.agents/tester/RESULTS/sonic-contract-v13-wave2-receipt.md`, `fb6d02777cd2`).

**Revision derivation:** v1.2 is CONSUMED (`V1-1-AMENDMENT.md:5` — "v1.2 is MERGED INTO v1.1: one release, one ceremony"; the spec's §11 table labels the combined content "v1.2 replacement"); no `v1.3` existed anywhere in the planning dir at plan-open → this revision is **v1.3**. Record: `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md` (incl. `## 7. Verdict-surface sweep`); spec block `## AMENDMENT 2026-12-05` + `### 11.1 v1.3 supersession rows`; ledger rows R21–R25.

**Re-verify status (C5 self-reference — this commission):** `re-dispatch: yes — leader-initiated after the first verification wave (REVIEW: NEEDS-REVISION, six findings)`; `re-verify leg: PENDING the leader's fresh wave on the NEW tip`. The rule this commission wrote binds this commission: the re-verify leg requires a FRESH reviewer instance AND a FRESH tester instance on the new tip (never a reused instance); the leg's identity — reviewer instance id, tester instance id, tip sha — is recorded in the leader's final report, not here. Inside the original integration turn there were two developer→coder CONFLICT BOUNCES (not leader re-dispatches): M1 a stale leader-side prohibition contradicting the landed C4 grant; M2 a §1 heading claiming "exactly ONE knowledge call".

## Files touched across modules

**Wave 1 (C1–C5):**
**M1 leader-prompts**: `agents/sonic-leader/rule.md`, `agents/sonic-leader/workflow.md`
**M2 developer-prompts**: `agents/sonic-developer/rule.md`, `agents/sonic-developer/workflow.md`, `agents/sonic-developer/tools_note.md`
**M3 reviewer-prompts**: `agents/sonic-reviewer/rule.md`, `agents/sonic-reviewer/workflow.md`
**M4 spec-amendment**: `.agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md`, `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md` (NEW), `.agents/shared/planning/sonic-team/decisions.md`
**M5 pack-pins**: `test/packs/sonic_agent_defs_checks.py`, `test/packs/sonic_agent_defs_unit_test.sh`, `agents/.prompt-artifacts.sha256`

**Re-dispatch #1 (the six findings):**
**M1-r2 leader-prompts**: `agents/sonic-leader/rule.md`, `agents/sonic-leader/workflow.md`
**M2-r2 developer-prompts**: `agents/sonic-developer/workflow.md`
**M4-r2 spec-amendment**: `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md`
**M5-r2 pack-pins**: `test/packs/sonic_agent_defs_checks.py`
**M6-r2 tester-artifacts-fold**: `test/packs/sonic_contract_v13_integration_gate.sh` (NEW), `.agents/tester/PACKS.md` (+13 lines), `.agents/tester/RESULTS/sonic-contract-v13-results.md` (NEW)

**Addendum A (the expanded verdict-surface sweep):**
**M1-r3 leader-soul**: `agents/sonic-leader/soul.md` (item 5 only, +1/−1)
**M4-r3 spec-sweep**: `.agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md` (+2), `.agents/shared/planning/sonic-team/phase1-implementation-spec.md` (+2, the v1 record), `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md` (+28, the `## 7` sweep record)
**M5-r3 pack-sweep**: `test/packs/sonic_agent_defs_checks.py` (+136), `agents/.prompt-artifacts.sha256` (regenerated)
**Integration (this lane):** the merges, the baseline regeneration on the merged tree, and this HANDOFF.

**Deliberately NOT touched by the COMMISSION:** every `meta.json`, every `soul.md` except the leader's item 5 (the sweep's only soul-level defect), all sonic-tester artifacts, all non-sonic agent dirs, `scripts/`. **F6 correction:** the COMMISSION touched no `daemon/` file — the RELEASE-BUMP commit writes `daemon/__init__.py`'s version string.

## What changed

- **C1** — the explore bound is unchanged (exactly ONE `explore()` per commission, at plan-open) and now carries the EXPLORE-RETRY GATE in the developer's rule.md + workflow.md and the leader's workflow §1(e): a retry after a timeout counts as ONE logical call against the commission's mandated knowledge-call budget, not two — the timeout is a transport failure of the ONE call, not its consumption.
- **C2** — the reviewer's verdict set is CLOSED at four tokens: `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, `REVIEW: FAIL` (now REACHABLE — the terminal kill verdict), `REVIEW: WITHDRAWN` (a VOID verdict for an unverifiable surface), each with a stated meaning and use-condition. `REVIEW: PASS` carries a mandatory SCOPE BLOCK when the subject is a named defect/claim. `REVIEW: APPROVE` and `REVIEW: DEFECT ABSENT` are DECLARED NON-CONTRACT. Any other first line is a MALFORMED verdict: never aggregated as PASS, the leg is voided and re-run once with fresh instances, and the token-minting is recorded as an anomaly.
- **C3** — the maintenancer (already on the leader's roster) gains its INVOCATION CONTRACT in leader rule.md + workflow.md: WHEN (a wedged lane; an exhausted NEEDS-REVISION cycle (the one fix attempt spent); a phantom or unverifiable verification surface), WHAT (repair-grade access beyond the sonic loop), NOT (not a verdict authority; not a substitute for the sonic-reviewer verdict; never converts a FAIL into a PASS).
- **C4** — THE REVERSAL: the developer's three `experience()` prohibitions are REMOVED and replaced by the KNOWLEDGE-WRITE CONTRACT (one bounded write at the moment of learning; nothing learned → nothing recorded; read-only commissions NOT exempt). The leader's write-once-at-end is respecified as the leader's OWN learning with NO DUPLICATE WRITE. Pinned in BOTH directions (A12 rewritten): the grant required, the old prohibition prohibited.
- **C5** — the re-verify leg is now a gate: a commission that used its max-1 re-dispatch cannot close PASS without a FRESH reviewer instance AND a FRESH tester instance on the new tip (max-1 is a re-dispatch cap, not a re-verify cap; reviewer reuse forbidden); the tester leg must show SENSITIVITY and run a POSITIVE CONTROL; the receipt carries reviewer id + tester id + tip sha + NOT-VERIFIABLES + an explicit re-dispatch statement.
- **Pack** — A12 rewritten + A24–A27 + A29 added; 32 new counter-mutation legs; baseline regenerated (217 rows unchanged).

**Re-dispatch #1 fixes (six findings):** **F1** both §3 state-machine diagram lines (STANDARD and FAST) rewritten to the four-token disposition with C5's fresh-instance rule carried into the diagram; the pack pins the diagram (four disposition segments ×2, the FRESH segment ×2, the stale strings pinned ABSENT) with `A25-restore-old-diagram`. **F2** the state-machine claim is now reproducible from the merged tree. **F3** the C5 worked-instance figures are marked UNVERIFIED RELAY in the record's §5 table (a row was missing) and in §4; the operative prompt's precedent line now reads `Worked precedent (the leg done right — RELAYED, not independently verified):` in both leader artifacts. **F4** the release-evidence command uses the glob form. **F5** the persona-neutrality line shift came from the C2 block in rule 6, not the C3 insertions. **F6** `daemon/` qualified (the commission touched none; the release-bump commit writes the version).

**Addendum A — the expanded verdict-surface sweep (the load-bearing one):** every artifact that can INSTRUCT an agent was swept, not just the diagram the reviewer found. **Three prescriptive surfaces disagreed and were corrected:** (1) `agents/sonic-leader/soul.md` item 5 — "A failing change gets exactly one fix attempt…" prescribed a fix attempt for a terminal `REVIEW: FAIL` and named no fresh-instance re-verify; it now separates FAIL (terminal, no re-dispatch) / NEEDS-REVISION + TEST: FAIL (the ONE fix attempt) / WITHDRAWN + malformed (void the leg, one re-run with fresh instances) and names the fresh-instance leg; (2) the v1.1 spec's §6 two-token verdict-format sentence — pointer-style SUPERSEDED marker added, body untouched; (3) the v1 spec's §3 state-machine sketch — pointer-style SUPERSEDED marker added, the v1 record NOT rewritten (32 insertions, zero deleted lines). **Everything else agrees** and is recorded as such in `V1-3-AMENDMENT.md §7`: the sonic reviewer/leader/developer/tester surfaces, the historical records (decisions, plan-overview, MORNING-REPORT, tester RESULTS, the ari handoff — they quote the old phrasing only as what the BASE said), and the DIFFERENT CONTRACTS (aegis's finding-state "re-verify", the coder/wanderer worker-pool re-dispatch cap, the designer's pinned-SHA verdicts, the expert team's own flows, the general prompt-writing doctrine) — untouched, per the steady-team fence. **Pins so they cannot drift again:** the new check **A29** (the leader's soul's two pinned sentences required, the superseded soul sentence prohibited, both spec markers required) with four anti-drift legs — `A29-restore-soul-old-rule`, `A29-drop-v11-marker`, `A29-drop-v1-marker`, `A29-restore-old-v1-diagram`.

## What is UNTESTED

- M1/M2/M3: no executable test exercises a live agent consuming the edited prompts — the prompts are text; the pack pins their literals, not their runtime effect.
- M4: records only; no executable surface.
- M5: the pack's `--real` resolver layer and the wrapper's Layer B were NOT run — Layer B exercises code this lane did not touch. The wrapper's Layer A SHORT-CIRCUITS on the pre-existing A3/A9 reds, so Layer B is unreachable THROUGH it (both Layer-B commands pass directly: `--real` PASS + terminology 23/23). Recorded, not fixed.
- **INTEGRATION SEAM:** the base merges of the moved `origin/latest` (twice — a21b1170c→4d173f652 and 91f99cdbd) brought ANOTHER LANE's concurrent edits to the SAME pack file and to `agents/sonic-developer/meta.json`, plus a sibling pack. Both merged without conflict; the COMBINED pack was re-verified each time (26 assertions, 96 legs, static 25 PASS, self-test 96 RED / 0 VACUOUS, per-agent tool pins checked with A3's first-failure masking ruled out). NOT tested: that lane's preflight pack behaviour (it passes 17/17 per the tester, but its interaction with the v1.3 prompts is untested).
- **The tester's integration gate** (`test/packs/sonic_contract_v13_integration_gate.sh`) PASSES (L1–L5). Its NOT-VERIFIABLES, volunteered by the tester: live prompt runtime effect; C2 MALFORMED handling and the C4 grant are prompt-enforced, not code-enforced; Layer B unproven AS A WHOLE through the wrapper. The pack's registered tip reference names the tree the tester verified (`2d3474541`), not the tree it ships in — the row is the tester's evidence, left verbatim.
- **A29's residual (honest):** the v1 spec's §3 disposition string still PRESCRIBES the old flow on its face; it is neutralised by the pointer marker immediately after it. A29 catches a DROPPED MARKER, not a drift of the §3 text itself. An absence-guard there would be permanently RED against the amend-forward record. The commission owner may accept the marker-as-neutraliser contract or commission a v1-record rewrite (the house rule is "NOT rewritten").
- The stage receipt is in the integration report, not here.

## Known risks

- **v0.32.32 IS NOT PROMOTABLE — two independent axes (carried, not this cycle's to fix).** (i) The failed verification: the five v1.3 edits are FAIL and are not reopened. (ii) The inherited event-loop blocker on the re-pin lane's authority, which the tip's range DOES carry: `daemon/manager.py:12463` — an async method whose own docstring reads "Async spawn … 2. Calls sync spawn_instance()" — calls the sync `spawn_instance()` DIRECTLY with no `await asyncio.to_thread`; `daemon/services/instance_lifecycle.py:1826` is sync and `:82`/`:2284` call `run_sonic_preflight` UN-OFFLOADED on the spawn path; `daemon/services/sonic_preflight.py:1211` is sync and reaches `httpx.Client(...).post(...)` at `:957`/`:993`, with ZERO `to_thread`/`run_in_executor`/`async def` in the module (measured 0/0/0); `config.yaml` enables the gate (`sonic_preflight.enabled: true`) and the module is bundled into the staged `ensemble-prod`. Captured in POK as `preflight-01-sync-hook-blocks-event-loop` (not duplicated here). This cycle touched none of it.
- **A3 + A9 are pre-existing reds, NOT this lane's.** A3 = `sonic-leader`'s `meta.json` allow list carries `room` (another lane's grant) while the pack's FROZEN_TOOLS does not; A9 = the steady-team fence. The pack exits rc=1 on latest until those decisions land. Before/after FAIL set: identical. Per-agent check confirms the ONLY tool drift is the leader's `room`. **Stated plainly: the pack's rc stays 1 while A3 + A9 are unlanded.**
- **The wrapper's Layer A short-circuits on A3/A9** (both Layer-B commands pass directly). POK rows `sonic-verify-01-wrapper-layera-short-circuit` and `sonic-verify-02-stage-tree-artifact-landing`. Recorded, not fixed.
- **Two lanes edited one pack file concurrently** (this lane + the sonic-preflight lane). Both merges were clean and the combined pack passes, but a shared pack file is a collision surface.
- **C2 is prompt+pin, not runtime:** a live reviewer that mints a token is caught by the leader's MALFORMED handling (prompt-enforced), not by the pack (which reads repo artifacts).
- **C4's grant is prompt+pin:** the mechanical `knowledge` allow already existed; a future lane re-adding the prohibition reds A12 in both directions.
- **persona_neutrality pack (another lane's known-red):** its registered violating-file list cites `agents/sonic-leader/rule.md:19`; the C2 block (inserted inside rule 6) moved that line to `:27` — the persona lane's registration; reported, not fixed. The C12 credential literal lives in `.agents/shared/planning/sonic-team/credential-literal-sweep/` — cross-referenced, untouched.
- **A known HISTORICAL instance** of the superseded disposition survives in `phase1-implementation-spec.md:274` — the v1 HISTORICAL RECORD, which the v1.1 spec says "is NOT rewritten"; neutralised by the pointer marker at `:276` and pinned by A29.
- **Record nuance:** the new §5 row's parenthetical says the prompt-side RELAYED labelling "is NOT yet present at this module's base" — a base-relative statement (true at that module's base); the labelling landed in the same fix wave, so at the merged tree both halves are present.
- **Release hygiene:** v0.32.29 stands as the failed-wave record (remote tag retained; release dir disposed with sidecars + manifest preserved out-of-tree under `/tmp/v0329-sidecars-preserved-20261206-002226/`; claim row `superseded` + not-promotable; its stage tree refused `guard=G3 successor-unproven` because the retire rule fails closed until a successor is PROMOTED). The interim v0.32.31 is superseded by this cut on the same precedent (dir disposed, LOCAL tag disposed, REMOTE tag retained). **No promote** — the ceremony is the commission owner's; no nonce will be minted for the failed wave.
- **Payload profile (addendum C):** the cut must carry the SAME `scripts_tree_sha256` as v0.32.29/v0.32.27 (`01f7669493767665400b25d120a0265c64860c1a4288ba4234c4faa9e2952dbe`), NO `__pycache__`/`.pyc` anywhere in the staged tree, and `agents/ari/skills-template/resource-threshold-response.md` still v1.3.0. The six fixes + the sweep touch nothing under `scripts/maintenance` or `agents/ari/skills-template`, so the profile is inherited — VERIFIED in the stage receipt (the integration report).

## How to verify

On the MERGED tree:

```bash
python3 test/packs/sonic_agent_defs_checks.py --static      # 25 PASS; FAIL only A3 + A9 (pre-existing)
python3 test/packs/sonic_agent_defs_checks.py --self-test   # SELF-TEST: PASS; 96 RED legs; 0 VACUOUS
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # rc 0, 217 rows
bash test/packs/sonic_contract_v13_integration_gate.sh      # RESULT: PASS (L1-L5)
```

The sweep pins, and their bite:

```bash
grep -c "A \`REVIEW: FAIL\` verdict is TERMINAL" agents/sonic-leader/soul.md            # 1
grep -c "A failing change gets exactly one fix attempt" agents/sonic-leader/soul.md       # 0
grep -c "SUPERSEDED by AMENDMENT 2026-12-05 / §11.1" .agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md
grep -c "SUPERSEDED (v1 record" .agents/shared/planning/sonic-team/phase1-implementation-spec.md
```
and in `--self-test` output: `RED A29-restore-soul-old-rule`, `RED A29-drop-v11-marker`, `RED A29-drop-v1-marker`, `RED A29-restore-old-v1-diagram`.

Mutation proof (pre-edit RED — the commission's mandatory proof, C2 especially):

```bash
git checkout 2d3474541 -- agents/sonic-leader/rule.md agents/sonic-leader/workflow.md \
  agents/sonic-developer/rule.md agents/sonic-developer/workflow.md agents/sonic-developer/tools_note.md \
  agents/sonic-reviewer/rule.md agents/sonic-reviewer/workflow.md \
  .agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md
python3 test/packs/sonic_agent_defs_checks.py --static   # A12, A24, A25, A26, A27 must be RED
git checkout HEAD -- <the same paths>                     # restore; status must be clean
```

Literal spot-checks:

```bash
grep -c "RE-VERIFY on the new tip with a FRESH reviewer instance AND a FRESH tester instance" agents/sonic-leader/workflow.md   # 2 (both diagram lines)
grep -cF "(NEEDS-REVISION/FAIL) one re-dispatch" agents/sonic-leader/workflow.md                                              # 0
grep -rn "NEVER writes experience\|never writes experience" agents/sonic-*/                                                  # must be EMPTY
```

Release evidence (glob form — the exact-refspec form never prints the peeled ref):

```bash
git ls-remote --tags origin 'refs/tags/<version>*'     # both the annotated object and its ^{} peeled ref
```

Plus the stage receipt (sidecar git_head / artifact_sha256 / rollback_safe / scripts_tree_sha256 / __pycache__ scan) in the integration report.

## Bash-raises used

none — every command in this lane ran under the 600 s default; the stage runs as a background proc, not a blocking bash call.

## Complexity self-assessment

**medium** — assessed at plan-open, after explore + plan + module split and BEFORE any coder was dispatched (explore → plan → verdict → dispatch). Five interlocking contract edits, one pin reversal, a mutation-proof layer, an expanded verdict-surface sweep and a full release cycle; each module was one-shot-able, the pattern is house-proven, and the cross-module coupling was resolved by dependency-ordered phase splits (prompts → spec record → pack; then the sweep's prompts + spec → its pins) rather than by grinding. The re-dispatch and the sweep did not change the band: both added the same class of work — a parallel-surface sweep plus its pins — not a deeper one. No handover was raised and no override applies.
