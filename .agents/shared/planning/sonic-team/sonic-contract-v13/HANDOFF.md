# HANDOFF — Sonic Contract Revision v1.3 (C1–C5)

**Commission:** five contract edits to the sonic team contract — C1 explore retry-on-timeout = ONE logical call; C2 verdict-vocabulary normalisation; C3 maintenancer as documented deadlock-breaker; C4 knowledge write at the tier that learns (read-only commissions NOT exempt); C5 the re-verify leg mandatory and observable — plus re-derived relay figures and a STAGE-ONLY release (NO live promote).

**Task worktree:** `/home/nea/ensemble-src-wt-sonic-contract-v13` · **Branch:** `sonic/contract-v13` · **Base:** `a3c10b9ce` (origin/latest at commission open) · **Integration tip (pre-handoff):** `1111d4f8a`

**Revision derivation:** v1.2 is CONSUMED (`V1-1-AMENDMENT.md:5` — "v1.2 is MERGED INTO v1.1: one release, one ceremony"; the spec's §11 table labels the combined content "v1.2 replacement"); no `v1.3` existed anywhere in the planning dir at plan-open → this revision is **v1.3**. Record: `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md`; spec block `## AMENDMENT 2026-12-05` + `### 11.1 v1.3 supersession rows`; ledger rows R21–R25.

**Re-verify status (C5 self-reference — this commission):** `re-dispatch: none`. This commission did NOT use the leader's max-1 re-dispatch — no `REVIEW: NEEDS-REVISION` / `TEST: FAIL` verdict was ever issued against it. What DID happen inside the integration turn were two developer→coder CONFLICT BOUNCES (M1: a stale leader-side prohibition that contradicted the landed C4 grant; M2: a §1 heading claiming "exactly ONE knowledge call"), each resolved by the OWNING coder in its own module branch — the developer's bounce-and-refresh path, not a leader re-dispatch. No re-verify leg therefore applies to this commission yet: the leader's verification wave on this tip is the FIRST verification. When it runs, its receipt must carry `re-verify: reviewer=<id> tester=<id> tip=<sha>` per the new C5 contract.

## Files touched across modules

**M1 leader-prompts** (slot 1): `agents/sonic-leader/rule.md`, `agents/sonic-leader/workflow.md`
**M2 developer-prompts** (slot 2): `agents/sonic-developer/rule.md`, `agents/sonic-developer/workflow.md`, `agents/sonic-developer/tools_note.md`
**M3 reviewer-prompts** (slot 3): `agents/sonic-reviewer/rule.md`, `agents/sonic-reviewer/workflow.md`
**M4 spec-amendment** (slot 4): `.agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md`, `.agents/shared/planning/sonic-team/V1-3-AMENDMENT.md` (NEW), `.agents/shared/planning/sonic-team/decisions.md`
**M5 pack-pins** (slot 5): `test/packs/sonic_agent_defs_checks.py`, `test/packs/sonic_agent_defs_unit_test.sh`, `agents/.prompt-artifacts.sha256`
**Integration (this lane):** the five `merge --no-ff` module merges, the base merge of the moved `origin/latest`, and this HANDOFF.
**Deliberately NOT touched:** every `meta.json`, every `soul.md`, all sonic-tester artifacts, all non-sonic agent dirs, `scripts/`, `daemon/`.

## What changed

- **C1** — the explore bound is unchanged (exactly ONE `explore()` per commission, at plan-open) and now carries the EXPLORE-RETRY GATE in the developer's rule.md + workflow.md and the leader's workflow §1(e): a retry after a timeout counts as ONE logical call against the commission's mandated knowledge-call budget, not two — the timeout is a transport failure of the ONE call, not its consumption.
- **C2** — the reviewer's verdict set is CLOSED at four tokens: `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, `REVIEW: FAIL` (now REACHABLE — the terminal kill verdict), `REVIEW: WITHDRAWN` (a VOID verdict for an unverifiable surface), each with a stated meaning and use-condition. `REVIEW: PASS` carries a mandatory SCOPE BLOCK when the subject is a named defect/claim, so a scoped-absence claim stays expressible without minting a token. `REVIEW: APPROVE` and `REVIEW: DEFECT ABSENT` are DECLARED NON-CONTRACT. Any other first line is a MALFORMED verdict: never aggregated as PASS, the leg is voided and re-run once with fresh instances, and the token-minting is recorded as an anomaly. The leader's consumer rules and state machine handle all four tokens plus MALFORMED, with the max-1 CODE re-dispatch cap and the review-leg retry cap stated as distinct and non-sharing.
- **C3** — the maintenancer (already on the leader's roster) gains its INVOCATION CONTRACT in leader rule.md + workflow.md: WHEN (a wedged lane; an exhausted NEEDS-REVISION/FAIL cycle; a phantom or unverifiable verification surface), WHAT (repair-grade access beyond the sonic loop), NOT (not a verdict authority; not a substitute for the sonic-reviewer verdict; never converts a FAIL into a PASS).
- **C4** — THE REVERSAL: the developer's three `experience()` prohibitions are REMOVED and replaced by the KNOWLEDGE-WRITE CONTRACT (one bounded write at the moment of learning; nothing learned → nothing recorded; read-only commissions NOT exempt). The leader's write-once-at-end is respecified as the leader's OWN learning with NO DUPLICATE WRITE. Pinned in BOTH directions: the grant is required and the old prohibition is prohibited (A12 rewritten).
- **C5** — the re-verify leg is now a gate: a commission that used its max-1 re-dispatch cannot close PASS without a FRESH reviewer instance AND a FRESH tester instance on the new tip (max-1 is a re-dispatch cap, not a re-verify cap; reviewer reuse forbidden); the tester leg must show SENSITIVITY and run a POSITIVE CONTROL; the receipt carries reviewer id + tester id + tip sha + NOT-VERIFIABLES + an explicit re-dispatch statement.
- **Pack** — A12 rewritten + A24–A27 added, 28 new counter-mutation legs; baseline regenerated (217 rows unchanged, 7 sonic shas moved).

## What is UNTESTED

- M1/M2/M3: no executable test exercises a live agent consuming the edited prompts — the prompts are text; the pack pins their literals, not their runtime effect.
- M4: records only; no executable surface.
- M5: the pack's `--real` resolver layer and the wrapper's Layer B (`uv run` resolver + `tests/unit/test_ari_pm_terminology_pins.py`) were NOT run — Layer B exercises code this lane did not touch.
- INTEGRATION SEAM (the one that matters): the base merge of the moved `origin/latest` (a21b1170c → 4d173f652) brought ANOTHER LANE's concurrent edits to the SAME pack file (`test/packs/sonic_agent_defs_checks.py`, 78 lines) and to `agents/sonic-developer/meta.json`, plus a new sibling pack (`test/packs/sonic_model_preflight_*`). Git auto-merged both without conflict; the COMBINED pack was re-verified (26 assertions, 92 legs, static 24 PASS, self-test 92 RED / 0 VACUOUS, per-agent tool pins checked with A3's first-failure masking ruled out). NOT tested: the other lane's `sonic_model_preflight` pack itself (registered in PACKS.md; not run by this lane), and any behavioural interaction between their preflight service and the v1.3 prompts.
- The stage receipt is in the integration report, not here — this file is committed before the cut.

## Known risks

- **A3 + A9 are pre-existing reds, NOT this lane's.** A3 = `sonic-leader`'s `meta.json` allow list carries `room` (another lane's grant) while the pack's FROZEN_TOOLS does not; A9 = the steady-team fence. The pack therefore exits rc=1 on latest until those decisions land. Before/after FAIL set: identical. Per-agent check confirms the ONLY tool drift is the leader's `room` — no masked reviewer/tester/developer drift.
- **Two lanes edited one pack file concurrently** (this lane + the sonic-preflight lane). The merge was clean and the combined pack passes, but a shared pack file is a collision surface.
- **C2 is prompt+pin, not runtime:** a live reviewer that mints a token is caught by the leader's MALFORMED handling (prompt-enforced), not by the pack (which reads repo artifacts). A25's closed-set guard reds a minted token in the ARTIFACTS.
- **C4's grant is prompt+pin:** the mechanical `knowledge` allow already existed; a future lane re-adding the prohibition reds A12 in both directions.
- **persona_neutrality pack (another lane's known-red):** its registered violating-file list cites `agents/sonic-leader/rule.md:19`; this lane's C3 insertions moved that line to `:27`. The red is pre-existing and the pack re-scans, but that PACKS.md line reference is now stale — reported, not fixed (not this lane's pack).
- **Release slot:** v0.32.28 was consumed mid-commission by another lane (bump commit `4d173f652` + pushed tag `v0.32.28` with its `^{}` ref; not yet staged). This release therefore takes **v0.32.29**, re-derived at cut time; no other lane's slot was taken.
- **Stage-only:** the ceremony (promote) is the user's. The stage worktree is left in place for the ceremony lane.

## How to verify

On the MERGED tree:

```bash
python3 test/packs/sonic_agent_defs_checks.py --static      # 24 PASS; FAIL only A3 + A9 (pre-existing)
python3 test/packs/sonic_agent_defs_checks.py --self-test   # SELF-TEST: PASS; 92 RED legs; 0 VACUOUS
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # rc 0, 217 rows
```

Mutation proof (pre-edit RED — the commission's mandatory proof, C2 especially):

```bash
git checkout a3c10b9ce -- agents/sonic-leader/rule.md agents/sonic-leader/workflow.md \
  agents/sonic-developer/rule.md agents/sonic-developer/workflow.md agents/sonic-developer/tools_note.md \
  agents/sonic-reviewer/rule.md agents/sonic-reviewer/workflow.md \
  .agents/shared/planning/sonic-team/phase1-implementation-spec-v1.1.md
python3 test/packs/sonic_agent_defs_checks.py --static   # A12, A24, A25, A26, A27 must be RED
git checkout HEAD -- <the same paths>                     # restore; status must be clean
```

Literal spot-checks:

```bash
grep -c "EXPLORE-RETRY GATE" agents/sonic-developer/rule.md agents/sonic-developer/workflow.md agents/sonic-leader/workflow.md
grep -c "REVIEW: WITHDRAWN" agents/sonic-reviewer/rule.md agents/sonic-reviewer/workflow.md agents/sonic-leader/rule.md agents/sonic-leader/workflow.md
grep -rn "NEVER writes experience\|never writes experience" agents/sonic-*/   # must be EMPTY
```

Release evidence:

```bash
git ls-remote --tags origin refs/tags/v0.32.29     # both the annotated object and its ^{} peeled ref
```

Plus the stage receipt (sidecar git_head / artifact_sha256 / rollback_safe) in the integration report.

## Bash-raises used

none — every command in this lane ran under the 600 s default; the stage runs as a background proc, not a blocking bash call.

## Complexity self-assessment

**medium** — assessed at plan-open, after explore + plan + module split and BEFORE any coder was dispatched (explore → plan → verdict → dispatch). Five interlocking contract edits, one pin reversal (A12), a 28-leg mutation proof and a full release cycle; each module was one-shot-able, the pattern is house-proven (A15–A23 landed the same way), and the cross-module coupling was resolved by a dependency-ordered phase split (prompts → spec record → pack) rather than by grinding. No handover was raised and no override applies.
