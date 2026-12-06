# HANDOFF — Sonic Contract Revision v1.3 (C1–C5) — REFRESHED for re-dispatch #1 / v1.3 re-cut

**Commission:** five contract edits to the sonic team contract — C1 explore retry-on-timeout = ONE logical call; C2 verdict-vocabulary normalisation; C3 maintenancer as documented deadlock-breaker; C4 knowledge write at the tier that learns (read-only commissions NOT exempt); C5 the re-verify leg mandatory and observable — plus re-derived relay figures and a STAGE-ONLY release (NO live promote).

**Re-dispatch #1 (REVIEW: NEEDS-REVISION → six fixes) is MERGED here.** Task worktree `/home/nea/ensemble-src-wt-sonic-contract-v13r2` · branch `sonic/contract-v13r2` · base `2d3474541` (the v1.3 tip) · integration tip `<see report>` · **supersedes v0.32.29** (staged from the defective tip; its tag is never re-cut).

**Revision derivation:** v1.2 is CONSUMED (`V1-1-AMENDMENT.md:5` — "v1.2 is MERGED INTO v1.1: one release, one ceremony"; the spec's §11 table labels the combined content "v1.2 replacement"); no `v1.3` existed anywhere in the planning dir at plan-open → this revision is **v1.3**. Record: `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md`; spec block `## AMENDMENT 2026-12-05` + `### 11.1 v1.3 supersession rows`; ledger rows R21–R25.

**Re-verify status (C5 self-reference — this commission):** `re-dispatch: yes — leader-initiated after the first verification wave (REVIEW: NEEDS-REVISION, six findings); re-verify leg: PENDING the leader's fresh wave on the NEW tip`. Per the rule this commission wrote, the re-verify leg requires a FRESH reviewer instance AND a FRESH tester instance on the new tip (never a reused instance); the leg's identity — reviewer instance id, tester instance id, tip sha — is recorded in the leader's final report, not here. The two events inside the ORIGINAL integration turn were developer→coder CONFLICT BOUNCES (not leader re-dispatches): M1 a stale leader-side prohibition contradicting the landed C4 grant; M2 a §1 heading claiming "exactly ONE knowledge call". **The re-dispatch's own fixes are listed under `## What changed`.**

## Files touched across modules

**Wave 1 (landed at v0.32.29 / 2d3474541):**
**M1 leader-prompts** (slot 1): `agents/sonic-leader/rule.md`, `agents/sonic-leader/workflow.md`
**M2 developer-prompts** (slot 2): `agents/sonic-developer/rule.md`, `agents/sonic-developer/workflow.md`, `agents/sonic-developer/tools_note.md`
**M3 reviewer-prompts** (slot 3): `agents/sonic-reviewer/rule.md`, `agents/sonic-reviewer/workflow.md`
**M4 spec-amendment** (slot 4): `.agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md`, `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md` (NEW), `.agents/shared/planning/sonic-team/decisions.md`
**M5 pack-pins** (slot 5): `test/packs/sonic_agent_defs_checks.py`, `test/packs/sonic_agent_defs_unit_test.sh`, `agents/.prompt-artifacts.sha256`

**Re-dispatch #1 (landed here):**
**M1-r2 leader-prompts** (fix slot 1): `agents/sonic-leader/rule.md`, `agents/sonic-leader/workflow.md` — F1 + F3
**M2-r2 developer-prompts** (fix slot 2): `agents/sonic-developer/workflow.md` — the sweep clause
**M4-r2 spec-amendment** (fix slot 3): `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md` — F3's figure row
**M5-r2 pack-pins** (fix slot 4): `test/packs/sonic_agent_defs_checks.py` — the diagram pins + leg
**M6-r2 tester-artifacts-fold** (fix slot 5): `test/packs/sonic_contract_v13_integration_gate.sh` (NEW), `.agents/tester/PACKS.md` (+13 lines), `.agents/tester/RESULTS/sonic-contract-v13-results.md` (NEW)
**Integration (this lane):** the merges, the baseline regeneration on the merged tree, and this HANDOFF.

**Deliberately NOT touched by the COMMISSION:** every `meta.json`, every `soul.md`, all sonic-tester artifacts, all non-sonic agent dirs, `scripts/`. **F6 correction:** `daemon/` was not touched by the commission's edits — but the RELEASE-BUMP commit does write `daemon/__init__.py`'s version string (0.32.29 → the re-cut version), as the house bump tool always does.

## What changed

- **C1** — the explore bound is unchanged (exactly ONE `explore()` per commission, at plan-open) and now carries the EXPLORE-RETRY GATE in the developer's rule.md + workflow.md and the leader's workflow §1(e): a retry after a timeout counts as ONE logical call against the commission's mandated knowledge-call budget, not two — the timeout is a transport failure of the ONE call, not its consumption.
- **C2** — the reviewer's verdict set is CLOSED at four tokens: `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, `REVIEW: FAIL` (now REACHABLE — the terminal kill verdict), `REVIEW: WITHDRAWN` (a VOID verdict for an unverifiable surface), each with a stated meaning and use-condition. `REVIEW: PASS` carries a mandatory SCOPE BLOCK when the subject is a named defect/claim. `REVIEW: APPROVE` and `REVIEW: DEFECT ABSENT` are DECLARED NON-CONTRACT. Any other first line is a MALFORMED verdict: never aggregated as PASS, the leg is voided and re-run once with fresh instances, and the token-minting is recorded as an anomaly.
- **C3** — the maintenancer (already on the leader's roster) gains its INVOCATION CONTRACT in leader rule.md + workflow.md: WHEN (a wedged lane; an exhausted NEEDS-REVISION/FAIL cycle; a phantom or unverifiable verification surface), WHAT (repair-grade access beyond the sonic loop), NOT (not a verdict authority; not a substitute for the sonic-reviewer verdict; never converts a FAIL into a PASS).
- **C4** — THE REVERSAL: the developer's three `experience()` prohibitions are REMOVED and replaced by the KNOWLEDGE-WRITE CONTRACT (one bounded write at the moment of learning; nothing learned → nothing recorded; read-only commissions NOT exempt). The leader's write-once-at-end is respecified as the leader's OWN learning with NO DUPLICATE WRITE. Pinned in BOTH directions: the grant is required and the old prohibition is prohibited (A12 rewritten).
- **C5** — the re-verify leg is now a gate: a commission that used its max-1 re-dispatch cannot close PASS without a FRESH reviewer instance AND a FRESH tester instance on the new tip (max-1 is a re-dispatch cap, not a re-verify cap; reviewer reuse forbidden); the tester leg must show SENSITIVITY and run a POSITIVE CONTROL; the receipt carries reviewer id + tester id + tip sha + NOT-VERIFIABLES + an explicit re-dispatch statement.
- **Pack** — A12 rewritten + A24–A27 added, 28 new counter-mutation legs; baseline regenerated (217 rows unchanged, 7 sonic shas moved).

**Re-dispatch #1 fixes (the six findings):**
- **F1 (substantive)** — BOTH §3 state-machine diagram lines (STANDARD and FAST) rewritten to the four-token disposition, with C5's fresh-instance rule carried into the diagram itself: `(REVIEW: PASS) REPORT | (REVIEW: NEEDS-REVISION or TEST: FAIL) one re-dispatch → RE-VERIFY on the new tip with a FRESH reviewer instance AND a FRESH tester instance (never a reused instance) → REPORT | (REVIEW: FAIL) TERMINAL — no re-dispatch … | (REVIEW: WITHDRAWN or a MALFORMED verdict) void the leg, re-run the review once on a corrected surface with fresh instances`. The operative flow no longer prescribes a fix attempt for a kill verdict. Sweep performed across every parallel surface (leader rule ↔ diagram ↔ disposition table ↔ developer bounce clause ↔ pack pins); the developer's §8 gained the clause that a fix attempt spends the max-1 CODE re-dispatch and the re-verify leg is a SEPARATE fresh-instance leg. The pack now pins the diagram (four disposition segments ×2, the FRESH segment ×2, the stale strings pinned ABSENT) with a `A25-restore-old-diagram` counter-mutation leg.
- **F2** — the claim that the leader's consumer rules AND state machine handle all four tokens plus MALFORMED is now REPRODUCIBLE from the merged tree (the diagram is the fourth-token surface; the disposition table + REVIEW LEG OUTCOMES + the two-caps paragraph were already correct and are unchanged).
- **F3** — the C5 worked-instance figures are marked **UNVERIFIED RELAY** in the record's §5 table (a row was missing) and in §4 (relay clauses on the C2 live case and the C5 worked instance); the operative prompt's precedent line now reads `Worked precedent (the leg done right — RELAYED, not independently verified):` in both leader artifacts, keeping the teaching shape and demoting the figures from fact.
- **F4** — the handoff's release-evidence command now uses the glob form (`refs/tags/<v>*`), which is the form that actually prints the `^{}` peeled ref.
- **F5** — corrected: the persona-neutrality line shift (`rule.md:19` → `:27`) came from the C2 block inserted inside rule 6, NOT from the C3 insertions (which land at `:28-29`).
- **F6** — qualified: the commission touched no `daemon/` file; the release-bump commit writes the version string.

## What is UNTESTED

- M1/M2/M3: no executable test exercises a live agent consuming the edited prompts — the prompts are text; the pack pins their literals, not their runtime effect.
- M4: records only; no executable surface.
- M5: the pack's `--real` resolver layer and the wrapper's Layer B (`uv run` resolver + `tests/unit/test_ari_pm_terminology_pins.py`) were NOT run — Layer B exercises code this lane did not touch. The wrapper's Layer A SHORT-CIRCUITS on the pre-existing A3/A9 reds, so Layer B is unreachable THROUGH it (both Layer-B commands pass when run directly — the tester measured `--real` PASS + terminology 23/23). Recorded, not fixed.
- **INTEGRATION SEAM (the one that matters):** the base merge of the moved `origin/latest` (a21b1170c → 4d173f652) brought ANOTHER LANE's concurrent edits to the SAME pack file (`test/packs/sonic_agent_defs_checks.py`, 78 lines) and to `agents/sonic-developer/meta.json`, plus a new sibling pack (`test/packs/sonic_model_preflight_*`). Git auto-merged both without conflict; the COMBINED pack was re-verified (26 assertions, 93 legs, static 24 PASS, self-test 93 RED / 0 VACUOUS, per-agent tool pins checked with A3's first-failure masking ruled out). NOT tested: that lane's `sonic_model_preflight` pack behaviour (it passes 17/17 per the tester, but its behavioural interaction with the v1.3 prompts is untested).
- **The tester's new integration gate** (`test/packs/sonic_contract_v13_integration_gate.sh`) PASSES on this tree (L1–L5: tip FAIL set {A3,A9}; 92→93 RED legs; pre-edit RED; restored run byte-identical; base FAIL set == tip FAIL set). Its NOT-VERIFIABLES, volunteered by the tester: live prompt runtime effect; C2 MALFORMED handling and the C4 grant are prompt-enforced, not code-enforced; Layer B unproven AS A WHOLE through the wrapper. **Note:** the pack's registered tip reference names the tree the tester verified (`2d3474541` = v0.32.29), not the tree it ships in (the re-cut tip) — the row's tip reference is the tester's evidence, left verbatim.
- The stage receipt is in the integration report, not here — this file is committed before the cut.

## Known risks

- **A3 + A9 are pre-existing reds, NOT this lane's.** A3 = `sonic-leader`'s `meta.json` allow list carries `room` (another lane's grant) while the pack's FROZEN_TOOLS does not; A9 = the steady-team fence. The pack therefore exits rc=1 on latest until those decisions land. Before/after FAIL set: identical. Per-agent check confirms the ONLY tool drift is the leader's `room` — no masked reviewer/tester/developer drift. **Stated plainly: the pack's rc stays 1 while A3 + A9 are unlanded.**
- **The wrapper's Layer A short-circuits on A3/A9** so Layer B is unreachable through it (both Layer-B commands pass directly). The tester captured POK rows `sonic-verify-01-wrapper-layera-short-circuit` and `sonic-verify-02-stage-tree-artifact-landing`. Recorded, not fixed.
- **Two lanes edited one pack file concurrently** (this lane + the sonic-preflight lane). The merge was clean and the combined pack passes, but a shared pack file is a collision surface.
- **C2 is prompt+pin, not runtime:** a live reviewer that mints a token is caught by the leader's MALFORMED handling (prompt-enforced), not by the pack (which reads repo artifacts). A25's closed-set guard reds a minted token in the ARTIFACTS, and the diagram is now pinned so the disposition cannot drift silently.
- **C4's grant is prompt+pin:** the mechanical `knowledge` allow already existed; a future lane re-adding the prohibition reds A12 in both directions.
- **persona_neutrality pack (another lane's known-red):** its registered violating-file list cites `agents/sonic-leader/rule.md:19`; the C2 block (inserted inside rule 6) moved that line to `:27`. The red is pre-existing and the pack re-scans, but that PACKS.md line reference is now stale — the persona lane's registration; reported, not fixed. The C12 credential literal lives in `.agents/shared/planning/sonic-team/credential-literal-sweep/` — cross-referenced, untouched.
- **A known HISTORICAL instance of the superseded disposition** survives in `phase1-implementation-spec.md:274` (the v1 spec's §3 sketch). That file is the v1 HISTORICAL RECORD, which the v1.1 spec explicitly says "is NOT rewritten"; it is non-operative (the operative authority is the v1.1 spec + §11.1 + the landed prompts). Reported, not edited.
- **Record nuance:** the new §5 row's parenthetical says the prompt-side RELAYED labelling "is NOT yet present at this module's base" — that is a base-relative statement (true at the spec module's base 2d3474541); the labelling DID land in this same fix wave (leader-prompts-r2), so at the merged tree the two halves are both present.
- **Release:** v0.32.29 was pushed AND staged from the defective tip; its tag is immutable and is never re-cut. This re-cut takes the next free slot, derived at cut time. The superseded v0.32.29 release dir + LOCAL tag are DISPOSED per the house precedent (`ari-instance-stop-grant` / v0.30.8: dir removed with sidecars preserved out-of-tree; LOCAL tag disposed; REMOTE tag RETAINED as audit trail), after the successor stage succeeds.
- **Stage-only:** the ceremony (promote) is the user's. The stage worktree is left in place for the ceremony lane.

## How to verify

On the MERGED tree:

```bash
python3 test/packs/sonic_agent_defs_checks.py --static      # 24 PASS; FAIL only A3 + A9 (pre-existing)
python3 test/packs/sonic_agent_defs_checks.py --self-test   # SELF-TEST: PASS; 93 RED legs; 0 VACUOUS
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # rc 0, 217 rows
bash test/packs/sonic_contract_v13_integration_gate.sh      # RESULT: PASS (L1-L5)
```

Mutation proof (pre-edit RED — the commission's mandatory proof, C2 especially):

```bash
git checkout 2d3474541 -- agents/sonic-leader/rule.md agents/sonic-leader/workflow.md \
  agents/sonic-developer/rule.md agents/sonic-developer/workflow.md agents/sonic-developer/tools_note.md \
  agents/sonic-reviewer/rule.md agents/sonic-reviewer/workflow.md \
  .agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md
python3 test/packs/sonic_agent_defs_checks.py --static   # A12, A24, A25, A26, A27 must be RED
git checkout HEAD -- <the same paths>                     # restore; status must be clean
```

The diagram pin's bite: `python3 test/packs/sonic_agent_defs_checks.py --self-test` must print `RED A25-restore-old-diagram` (the leg restores the superseded diagram line and the stale-string guard fires).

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

Plus the stage receipt (sidecar git_head / artifact_sha256 / rollback_safe) in the integration report.

## Bash-raises used

none — every command in this lane ran under the 600 s default; the stage runs as a background proc, not a blocking bash call.

## Complexity self-assessment

**medium** — assessed at plan-open, after explore + plan + module split and BEFORE any coder was dispatched (explore → plan → verdict → dispatch). Five interlocking contract edits, one pin reversal (A12), a mutation-proof layer and a full release cycle; each module was one-shot-able, the pattern is house-proven, and the cross-module coupling was resolved by a dependency-ordered phase split (prompts → spec record → pack) rather than by grinding. The re-dispatch did not change the band: it added one parallel-surface sweep (the §3 diagram), one record row and one pin — the same class of work, not a deeper one. No handover was raised and no override applies.
