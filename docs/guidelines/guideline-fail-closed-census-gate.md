# guideline-fail-closed-census-gate

**Status:** draft
**Feature:** documentation-only — the fail-closed census-gate doctrine binding the
disk-sweep registration fence (`scripts/maintenance/disk_sweep_fence.sh`) and the
disk in-flight detector (`scripts/maintenance/disk_inflight_detector.py`), written
against the tree at base commit `69427d1eab9632e832b3bc32bbd0a093184c65bd`. No
code changes and no release version in this commission; every pin in the §10
register was machine-verified line-by-line at that base, and RE-DERIVED against
the current origin/latest tip `dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7` on
2026-12-12 (see §9).
**Audience:** both

---

## 1. Purpose & doctrine

Two instruments guard destructive disk work, and this guideline states the ONE
contract they share: **a census that guards a destructive action may CLEAR only
when it actually read the population it clears against.** The fence
(`scripts/maintenance/disk_sweep_fence.sh`) runs before any delete verdict and
refuses candidates whose surroundings it could not prove safe; the detector
(`scripts/maintenance/disk_inflight_detector.py`) reports whether a reclaim lane
is in flight. Neither instrument is ever allowed to turn "I could not look" into
"nothing in flight".

**The doctrine sentences, carried verbatim:**

- THE FENCE'S DEFAULT ON ANY DOUBT IS REFUSED, NEVER FENCE_OK
  (`scripts/maintenance/disk_sweep_fence.sh:25`); its header names this clause
  FAIL-CLOSED (`scripts/maintenance/disk_sweep_fence.sh:36`).
- An empty candidate set is "an enumeration error (exit 3), never exit 0"
  (`scripts/maintenance/disk_sweep_fence.sh:102`).
- Detector exit `2` is "failure / refusal (JSON on stdout with `error`; the
  census fields … are NULL and `measurement` is `"degraded"` — never a
  pass-shaped `[]` / `false` / `0.0`)"
  (`scripts/maintenance/disk_inflight_detector.py:429`).
- The ari consumer rule: "consumers MUST gate on `measurement == "ok"`
  (degraded `in_flight` is UNKNOWN-IN-FLIGHT, never a population)"
  (`agents/ari/skill-set.yaml:7`).
- The giter read contract: an absent token, a degraded/capture token, or a null
  `in_flight` is "UNKNOWN-IN-FLIGHT: refuse to act and report it as
  unknown-in-flight"
  (`agents/giter/skills-template/worktree-reclaim.md:462`).

**Scope rule — the weekly sweep is FENCE-ONLY.** The weekly class-rule disk
sweep (schedule `34464b40`) NEVER invokes `disk_inflight_detector`; its only
path is `scripts/maintenance/disk_sweep_fence.sh` under the binding fail-closed
exit codes (non-zero ⇒ DELETE NOTHING). The detector's readers are DIFFERENT
consumers: the ari threshold skill
(`agents/ari/skills-template/resource-threshold-response.md`) and the giter
reclaim skill (`agents/giter/skills-template/worktree-reclaim.md`). Durable
pointer: POK slug `sweep-path-01-weekly-sweep-fence-only` (confirmed ACTIVE
2026-12-06).

## 2. States — the two instruments' read states

The fence's verdict/exit model (what a consumer sees on stdout/stderr):

| Exit | State | What it looks like | What is INERT in that state |
|---|---|---|---|
| **0 — clear** | every candidate cleared after a REAL enumeration; nothing failed, nothing was empty | receipt with `# fence_ok>0`, no error tokens | nothing inert — only here may a delete verdict proceed |
| **3 — enumeration error** | the run could not even enumerate its inputs. This state is NOT one shape: it has FIVE distinct causes, each carrying its OWN token and its OWN receipt outcome — the per-cause table below is the authoritative breakdown (masking them behind a single "empty candidate set" token is exactly the defect this table exists to prevent: **a census failure is a DISTINCT TOKEN**) | per-cause — see the table below; what the causes SHARE is only this: the fence refuses, and "nothing was checked" is never "everything is clear" | **DELETE NOTHING** — "nothing was checked", never "everything is clear" |
| **4 — refusal** | at least one candidate REFUSED (`reason=` tokens, `scripts/maintenance/disk_sweep_fence.sh:1266-1329`) | per-candidate refusal rows | **DELETE NOTHING** — a refusal is the safe hard stop |
| **non-zero, any** | binding mapping: `HAS_ENUM_ERROR` ⇒ `exit 3`, `HAS_REFUSAL` ⇒ `exit 4`, else `exit 0` (`scripts/maintenance/disk_sweep_fence.sh:1616-1620`) | — | **DELETE NOTHING** — the exit codes are the contract, not advisory |

**The exit-3 causes, ONE ROW PER CAUSE** — each cause names its OWN token; the
receipt outcome DIFFERS by cause (two of the five produce NO RECEIPT AT ALL):

| cause | exit | ITS OWN token | receipt? |
|---|---|---|---|
| the candidate file held NO candidate (empty candidate set) | 3 (`scripts/maintenance/disk_sweep_fence.sh:1616`) | `enumeration_error=empty_candidate_set` printed IN the receipt (`scripts/maintenance/disk_sweep_fence.sh:1418`) + a loud stderr line (`scripts/maintenance/disk_sweep_fence.sh:1417`) | YES |
| the candidate file is MISSING or UNREADABLE | 3 (`scripts/maintenance/disk_sweep_fence.sh:787`) | NO receipt token — a loud stderr line ONLY (`scripts/maintenance/disk_sweep_fence.sh:786`); the run dies before the receipt (the receipt starts at `scripts/maintenance/disk_sweep_fence.sh:1421`) | NO |
| a census file/path is unreadable or unresolved | 3 (`scripts/maintenance/disk_sweep_fence.sh:1616`) | per-candidate `reason="enumeration_error:census_unreadable"` (`scripts/maintenance/disk_sweep_fence.sh:1273`) / `reason="enumeration_error:census_unresolved"` (`scripts/maintenance/disk_sweep_fence.sh:1277`) + the receipt's per-reason counter (`scripts/maintenance/disk_sweep_fence.sh:1423`) | YES |
| the derived REPO SET is empty | 3 (`scripts/maintenance/disk_sweep_fence.sh:1616`) | per-candidate `reason="enumeration_error:no_repo_set"` (`scripts/maintenance/disk_sweep_fence.sh:1266`) + the receipt's per-reason counter (`scripts/maintenance/disk_sweep_fence.sh:1423`) | YES |
| a repo listing failed in `--repos` mode | 3 (`scripts/maintenance/disk_sweep_fence.sh:1204`) | NO `empty_candidate_set` token — `--repos` exits 3 on the enumeration error itself (`scripts/maintenance/disk_sweep_fence.sh:1204`) | NO receipt in `--repos` mode |

The detector's `measurement` token model (what a consumer reads FIRST in the
stdout JSON):

| Token | Meaning | What is INERT in that state |
|---|---|---|
| `"ok"` (`scripts/maintenance/disk_inflight_detector.py:3283`, `scripts/maintenance/disk_inflight_detector.py:442`) | EXCLUSIVE to a REAL read: the dispatch ledger was queried AND rows were scanned | nothing inert — this token alone may clear an in-flight gate |
| `"capture"` (`scripts/maintenance/disk_inflight_detector.py:444`, `scripts/maintenance/disk_inflight_detector.py:3109`) | the `--dump-fixture` path: ledger WAS read, NO census verdict (`suppression_reason: "not_a_census"`) | no census verdict exists — cannot authorise a census-gated action |
| `"degraded"` (`scripts/maintenance/disk_inflight_detector.py:448`, `scripts/maintenance/disk_inflight_detector.py:2975`) | EVERY blind path — no ledger read, failed read, or failed disk measurement; census fields NULL | the payload CAN ONLY SUPPRESS, NEVER AUTHORISE; exit is `EXIT_FAILURE = 2` (`scripts/maintenance/disk_inflight_detector.py:646`) |
| *(absent)* | impossible by construction: `emit` fails closed — `payload.setdefault("measurement", "degraded")` (`scripts/maintenance/disk_inflight_detector.py:2950`) | an emit site that forgets to label itself is treated as NOT a measurement |

## 3. EXACT enablement steps

There is nothing to enable: this gate is always-on code, and "enablement" means
invoking it EXACTLY in its envelope forms. The order below must not be
reordered.

1. **Weekly sweep (fence-only path):** run the fence's classify/actions-lines
   mode over an enumerated candidates file, read the receipt and the exit code,
   and let the sweep act ONLY on `exit 0`. The documented Reason values (the
   `enumeration_error:*` clauses incl. `enumeration_error:root_discovery_failed`,
   `scripts/maintenance/disk_sweep_fence.sh:351`) are the vocabulary refusal
   rows use — grep for THESE tokens, never for a bare "ERROR".
2. **Detector (ari/giter consumers):** invoke ONLY through the wrapper
   `scripts/maintenance/run_disk_inflight_detector.sh` (an existence pin in the
   §10 register), never the bare detector. The wrapper's NO-DB MODE asserts the
   payload is degraded before emitting its coverage line
   (`scripts/maintenance/run_disk_inflight_detector.sh:196-197`) — read the JSON
   AND honour the non-zero rc on that path.
3. **Consumer gate (the one that matters):** read `measurement` FIRST
   (`agents/ari/skill-set.yaml:7`), then branch on the POSITIVE token — proceed
   only on `measurement == "ok"` with `in_flight` a real empty list
   (`agents/giter/skills-template/worktree-reclaim.md:462`); anything else is
   UNKNOWN-IN-FLIGHT: refuse and report.
4. **Env/keys:** none — the instruments carry no enablement env; the knobs they
   do have (discovery timeout, thresholds) bound or tune the measurement and are
   documented in the sources, never in this guideline.

**What NOT to do:**

- never hand-write a truthiness gate over the payload — see §4 rules 1–2;
- never treat `exit 3` as "no candidates, so clear" — see §4 rule 4;
- never cite a PACKS.md line number — pack rows rot; cite the pack NAME (§10);
- never re-derive or shift a pin — the §10 register is the only line-number
  source of truth this guideline owns.

## 4. The rules that bite

1. **Wrong move:** branch on `not in_flight and not action_needed`
   (`agents/ari/skills-template/resource-threshold-response.md:41`). **Silent
   consequence:** `not None` is True in Python, so the bare predicate is TRUE on
   a degraded payload — it cannot distinguish "measured empty" from "could not
   measure" (`scripts/maintenance/disk_inflight_detector.py:3227-3230` is that
   shape in the detector's own trigger code, kept correct there by its
   measurement token, not by the field shapes). **Signal:** none in the payload
   — the ONLY signal is the `measurement` token; mitigation is the consumer
   rule (`agents/ari/skill-set.yaml:7`).
2. **Wrong move:** gate a shell consumer on the jq twin
   `jq '.in_flight | length == 0'`
   (`tests/unit/test_disk_inflight_detector_degraded_measurement.py:352`).
   **Silent consequence:** jq's `length` of `null` is `0`, so the jq shape is
   TRUE on the degraded payload (`tests/unit/test_disk_inflight_detector_degraded_measurement.py:639`
   pins the hazard) AND on a shape-reverted one — **a jq twin over the payload
   is DOCUMENTATION, not a control**
   (`tests/unit/test_disk_inflight_detector_degraded_measurement.py:49`). **Signal:**
   none — the twin evaluates identically on the degraded truth and the mutant.
3. **Wrong move:** write a pin/assertion that only checks EXCLUSION ("the
   destructive text is absent", "no `rm` in the payload"). **Silent consequence:**
   it passes on the WRONG path — a fence or payload that never says anything at
   all satisfies an exclusion-only assertion. **Signal:** none from the
   assertion itself; **mitigation:** assert the POSITIVE refusal text — the
   exact `reason=` tokens
   (`scripts/maintenance/disk_sweep_fence.sh:1266-1329`), the loud stderr line
   (`scripts/maintenance/disk_sweep_fence.sh:1417`), or the receipt token
   (`scripts/maintenance/disk_sweep_fence.sh:1418`).
4. **Wrong move:** read `# candidates=0` / an empty candidates file as "all
   clear". **Silent consequence:** nothing was checked; the fence refuses with
   `HAS_ENUM_ERROR=1` and a loud stderr line in BOTH modes
   (`scripts/maintenance/disk_sweep_fence.sh:1416-1418`,
   `scripts/maintenance/disk_sweep_fence.sh:1610-1611`) — "an enumeration error
   (exit 3), never exit 0" (`scripts/maintenance/disk_sweep_fence.sh:102`).
   **Signal:** the stderr line plus the receipt token — loud by design.
5. **Wrong move:** treat an unreadable census or an empty repo set as a smaller
   (still usable) candidate set. **Silent consequence:** a census failure must
   not narrow the set SILENTLY — the fence refuses every candidate it could not
   evaluate: unreadable candidates file
   (`scripts/maintenance/disk_sweep_fence.sh:785`), empty repo set
   (`scripts/maintenance/disk_sweep_fence.sh:1173` →
   `reason="enumeration_error:no_repo_set"`,
   `scripts/maintenance/disk_sweep_fence.sh:1266`), unreadable census
   (`scripts/maintenance/disk_sweep_fence.sh:1273`), unresolved census
   (`scripts/maintenance/disk_sweep_fence.sh:1277`), missing git
   (`scripts/maintenance/disk_sweep_fence.sh:1311`), unattributed root
   (`scripts/maintenance/disk_sweep_fence.sh:1316`), failed enumeration
   (`scripts/maintenance/disk_sweep_fence.sh:1327`), failed root discovery
   (`scripts/maintenance/disk_sweep_fence.sh:1329`). **Signal:** the per-row
   `reason=` token — the reason NAMES the census clause precisely so it cannot
   be masked by a generic one.
6. **Wrong move:** treat a non-zero fence exit as advisory. **Silent
   consequence:** non-zero ⇒ DELETE NOTHING — the mapping is binding
   (`scripts/maintenance/disk_sweep_fence.sh:1616-1620`), and `--repos` mode
   must not exit 0 when a repo listing failed
   (`scripts/maintenance/disk_sweep_fence.sh:1204`). **Signal:** the exit code
   itself; a reader that swallows it has no second signal.
7. **Wrong move:** assume an unlabelled detector payload defaults to clean, or
   that `"capture"` is a census. **Silent consequence:** `emit` fails CLOSED to
   `"degraded"` (`scripts/maintenance/disk_inflight_detector.py:2932`,
   `scripts/maintenance/disk_inflight_detector.py:2950`); `"capture"` carried
   the same pass-shaped lie once and now emits null census fields with
   `suppression_reason: "not_a_census"`
   (`scripts/maintenance/disk_inflight_detector.py:3109`); `"ok"` is EXCLUSIVE
   to the real-read path (`scripts/maintenance/disk_inflight_detector.py:3283`).
   **Signal:** the token; a consumer that refuses on
   `measurement != "ok"` (`scripts/maintenance/disk_inflight_detector.py:456`)
   is contract-conformant.
8. **Wrong move:** trust the fence "saw everything" without proof. **Silent
   consequence:** the fence's refusal set is bounded by its own discovery — a
   reader cannot distinguish BOUND from PRESENT without the digest. **Signal:**
   the candidate-set digest — computed over the normalised candidate set
   (`scripts/maintenance/disk_sweep_fence.sh:1229`) and printed as a receipt
   line (`scripts/maintenance/disk_sweep_fence.sh:1433`) — which is what makes
   "saw exactly this set" provable AT THE READER LAYER.

## 5. Verification & probe

**The suites that guard this surface** (existence pins; run from a worktree,
dev self-env, per the pack rows' recorded commands):

- `tests/unit/test_disk_sweep_fence.py` — the fence's asymmetric contract, the
  empty-set refusal, the reason-enum equality pin, the receipt digest; the pack
  row records its measured node count at its own stamped tip.
- `tests/unit/test_disk_inflight_detector.py` — the detector's behavioural
  suite.
- `tests/unit/test_disk_inflight_census_caller_contract.py` — the caller-side
  fail-closed census contract (the giter read-side gate).
- `tests/unit/test_disk_inflight_detector_degraded_measurement.py` — THE
  negative control: the contract-conformant consumer
  `sweep_may_proceed` (`tests/unit/test_disk_inflight_detector_degraded_measurement.py:323`)
  stays False on a degraded payload while the hazard predicates are pinned TRUE
  beside it (`tests/unit/test_disk_inflight_detector_degraded_measurement.py:331`,
  `tests/unit/test_disk_inflight_detector_degraded_measurement.py:349`); its
  docstring states the hazard predicates "are DOCUMENTATION"
  (`tests/unit/test_disk_inflight_detector_degraded_measurement.py:49`) and its
  mutation legs turn RED on a shape revert or a token lie.

**The two probes that prove the doctrine live** (shape; placeholders in
angle brackets):

- **Fence empty-set probe:** pipe the fence into `sh -s -- classify
  <candidates-file> --root <root>` with a ZERO-candidate candidates file;
  EXPECT rc 3, stderr `disk_sweep_fence: candidates file is EMPTY - nothing was
  checked (refusing)` (`scripts/maintenance/disk_sweep_fence.sh:1417`), and the
  receipt token `# enumeration_error=empty_candidate_set`
  (`scripts/maintenance/disk_sweep_fence.sh:1418`). Any rc 0 here is a RED
  probe.
- **Detector degraded probe:** invoke the wrapper in its no-DB form; EXPECT a
  non-zero rc and a stdout payload with `"measurement": "degraded"`; the
  wrapper's NO-DB MODE stderr coverage line fires only when the payload is
  degraded (`scripts/maintenance/run_disk_inflight_detector.sh:196-197`).

**What an unrun check MEANS:** an unrun probe is an OPEN RISK, not a pass —
there is no derived, inferred, or inherited green. If the probes above have not
run against the current bytes, the gate's state is UNKNOWN and a destructive
lane must not lean on it.

## 6. Evidence discipline

- **Fence stdout receipt** (self-describing, after the rows): per-source
  counters, `# timestamp=`, `# candidates-file=`, the
  `# candidate-set-digest=%s` line (`scripts/maintenance/disk_sweep_fence.sh:1433`,
  digest computed at `scripts/maintenance/disk_sweep_fence.sh:1229`), `#
  sources: …`, `# discovery-timeout=`, `# flags: …`, and the
  `enumeration_error=empty_candidate_set` token when the set was empty
  (`scripts/maintenance/disk_sweep_fence.sh:253` documents the token's
  receipt placement). The digest line is the ONLY reader-layer proof that the
  fence saw exactly the candidate set a consumer bound.
- **Fence stderr:** the run-level enumeration errors surface as THREE loud
  stderr lines, named individually — `scripts/maintenance/disk_sweep_fence.sh:786`
  (candidate file missing/unreadable), `scripts/maintenance/disk_sweep_fence.sh:1417`
  (empty candidate set, classify mode), `scripts/maintenance/disk_sweep_fence.sh:1611`
  (empty candidate set, actions-lines mode). This is NOT one loud refusal line
  per enumeration error — and the census failures are NOT per-candidate on
  stderr either: the PER-CANDIDATE artifacts of a census failure are ONLY the
  `reason=` rows (`scripts/maintenance/disk_sweep_fence.sh:1273`,
  `scripts/maintenance/disk_sweep_fence.sh:1277`) and the receipt's per-reason
  counter (`scripts/maintenance/disk_sweep_fence.sh:1423`), while the STDERR
  diagnostics for those same failures are granulated DIFFERENTLY — PER CENSUS
  FILE (`scripts/maintenance/disk_sweep_fence.sh:938` census unreadable,
  `scripts/maintenance/disk_sweep_fence.sh:970` census yields no parseable
  paths) and PER PATH (`scripts/maintenance/disk_sweep_fence.sh:989` relative
  census path) — so one unreadable census file yields ONE stderr line however
  many candidates that failure refuses. The `--repos` listing failure exits 3
  on the error itself (`scripts/maintenance/disk_sweep_fence.sh:1204`) with no
  receipt. A silent exit 0 with `# candidates=0` is false-clear-adjacent and is
  exactly what the fence refuses to be.
- **Fence refusal rows:** one `reason="enumeration_error:<clause>"` token per
  refused candidate (`scripts/maintenance/disk_sweep_fence.sh:1266-1329`) — the
  machine-readable verdict vocabulary, deliberately NOT a bare "ERROR" so the
  documented grep finds it.
- **Detector stdout:** ONE JSON payload; `measurement` and `suppression_reason`
  are ALWAYS present — even on error paths (`emit`'s contract,
  `scripts/maintenance/disk_inflight_detector.py:2932`). The degraded emit
  shape is NULL census fields + `"measurement": "degraded"`
  (`scripts/maintenance/disk_inflight_detector.py:2975`).
- **Detector stderr:** scrubbed, escaped diagnostic lines; a
  credential-shaped exception message never reaches stdout.
- **What is deliberately NOT recorded:** the fence writes NO file and performs
  NO deletion — it is read-only by construction, and its only output channels
  are stdout and stderr; the detector records no payload contents beyond the
  census fields and tokens above.

## 7. Rollback

This guideline is documentation-only: zero migration delta, no schema, no data
written, nothing to preserve — deleting the file rolls it back completely. The
ENFORCEMENT this guideline documents lives in code and suites (the §10
existence pins), so losing the file loses the write-up, not the guard
(fix-loss-only, and only the write-up is lost).

One coupling to respect: the fence is invoked in ENVELOPE form — its bytes are
bound to a pinned blob sha256 that the envelope pre-check compares before
piping. Rolling the FENCE back to older bytes invalidates a bound envelope; the
re-bind procedure is the plan home's `FINALIZE-RUNBOOK.md` (§10), not an edit
to this guideline.

## 8. First real use

- **The founding incident** (the fence header's PURPOSE clause): `/tmp/wt-base-c2`,
  2026-12-01 — a REGISTERED, DIRTY worktree deleted by a class rule that
  carried NO git-worktree-registration membership check. The fence exists as
  the only structural defence against a repeat.
- **The envelope's first real exercises:** the archived post-flip
  (2026-12-04) and post-substitution (2026-12-05) envelope messages in the plan
  home's `evidence/` — the byte-identity post-condition made self-evidencing
  from the tree alone.
- **The fence's live registry sweep proof:** recorded in the pack row
  `disk_sweep_fence_unit_test` (§10) — every registered worktree refused, `FENCE_OK`
  count 0, candidates enumerated independently of the fence's own discovery.
- **The detector consumer contract's first genuine field exercise** — a REAL
  degraded reading refused in production by the ari/giter read contracts — HAS
  NOT happened yet as far as this guideline can verify from the tree: the
  contract is tested (the negative control) and the wrapper's NO-DB MODE
  exercises the degraded path, but a documented production refusal is not on
  record here. The consumer contracts must not be relied upon as field-proven
  until it does.

## 8a. What actually ships — dated correction (2026-12-12)

**The pass-shaped behaviour critical note `135dec36b` names was REAL, it was
FIXED, and the fix is VERSION-SCOPED.** This section states exactly what
ships. It is dated 2026-12-12 and is written against the origin/latest tip
`dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7`.

- **It was real for payloads up to and including v0.32.33.** The deployed
  release payloads still on disk on this host — the v0.32.26 and v0.32.33
  payloads — emitted the pass-shaped shape on their blind paths: an empty
  `in_flight` list, `action_needed: False`, and a `disk_pct` of `0.0` where
  nothing was measured. That is the pass-shaped lie the note names. The note
  is NOT wrong about that history.
- **It was FIXED by commit `00fda63df`** ("fix(disk-mgmt): a blind
  disk-inflight measurement can never read clean", 2026-12-05 22:11:53
  +0000), first shipped in v0.32.35. Since that commit the degraded path
  emits NULL census fields together with `"measurement": "degraded"` — the
  degraded emit's measurement token is pinned at
  `scripts/maintenance/disk_inflight_detector.py:2975` — and `emit()` FAILS
  CLOSED to that token for any emit site that forgets to label itself
  (`scripts/maintenance/disk_inflight_detector.py:2950`); the contract text
  names every blind path as `"degraded"`
  (`scripts/maintenance/disk_inflight_detector.py:448`).
- **The CURRENT SOURCE and the CURRENT LIVE ARTIFACT are both honest.** The
  origin/latest source carries those NULL emissions, and the live v0.32.57
  release payload is BYTE-IDENTICAL to that source (byte-for-byte diff of the
  two detector files, 2026-12-12). cn `135dec36b` is therefore STALE for the
  current source AND for the current live artifact.
- **BUT the guarantee is VERSION-SCOPED, and that is the operative
  consequence.** Pre-v0.32.35 release payloads are still on disk on this host
  — the v0.32.26 and v0.32.33 payloads among them — and they DO emit the
  pass-shaped values. Those payloads are ROLLBACK TARGETS, not history: a
  rollback onto one of them RE-INTRODUCES the lie exactly as the note
  describes it. So a consumer's `measurement == "ok"` gate
  (`agents/ari/skill-set.yaml:7`) is MANDATORY on ANY artifact, whatever its
  version — the token gate is the only part of this contract that survives a
  rollback.
- **What this correction does NOT upgrade.** §8's last bullet stands
  unchanged: the detector consumer contract is still NOT field-proven. The
  correction above is about what the BYTES emit, not about a production
  refusal having been observed; the two claims are independent and only the
  first of them moved.

## 9. Status

**draft** — 2026-12-06 — authored by sonic module `census-gate-doc`, revised by
sonic module `census-gate-doc-r2` (sonic-developer commission), revised again by
sonic module `census-gate-doc-r3` (sonic-developer commission), and revised on
2026-12-12 by sonic module `g8-census` (sonic-developer commission, the
kingdom-gate-g8 deliverable-3 commission): the §8a dated correction added and
the pins re-derived at the origin/latest tip
`dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7` (re-derivation date 2026-12-12).
No ratification yet; reviewer + tester own promotion to reviewed/canonical.

**Honest gap line:**

- Every pin in the §10 register was machine-verified against this tree: the
  register was RE-DERIVED at the origin/latest tip
  `dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7` on 2026-12-12 (66 pins — 58 line
  pins byte-matched at their exact lines; 6 existence pins present; 2 pack names
  found in `.agents/tester/PACKS.md`; 0 unresolved). The register was FIRST
  re-derived at the tip `69427d1eab9632e832b3bc32bbd0a093184c65bd`; the
  2026-12-12 re-derivation moved FIVE pins whose targets had drifted by a
  uniform +2 lines — the four negative-control pins and the jq-twin assertion
  in `tests/unit/test_disk_inflight_detector_degraded_measurement.py`, which
  now resolve at `:323`, `:331`, `:349`, `:352` and `:639` respectively — with
  the ANCHORS unchanged (the same lines of
  code, re-located); the pin COUNT stayed at 66 and no pin was added or
  dropped. Revision round 2 CHANGED
  the register by design, per the reviewer's findings — the register went from
  59 to 63 pins THEN (the missing/unreadable-candidates-file pins
  `scripts/maintenance/disk_sweep_fence.sh:786`
  / `scripts/maintenance/disk_sweep_fence.sh:787` and the receipt pins
  `scripts/maintenance/disk_sweep_fence.sh:1421` /
  `scripts/maintenance/disk_sweep_fence.sh:1423` ADDED; the OLD `--repos` pin
  — which sat on a comment line, not the behaviour — REPLACED by the
  `scripts/maintenance/disk_sweep_fence.sh:1204` behaviour pin; `:1610`/`:1611`
  regrouped) — a
  deliberate change, not drift. Revision round 3 CHANGED it again by design,
  per the reviewer's granulation finding — the register went from 63 to 66 pins
  (the three census
  stderr granulation pins `scripts/maintenance/disk_sweep_fence.sh:938`,
  `scripts/maintenance/disk_sweep_fence.sh:970` and
  `scripts/maintenance/disk_sweep_fence.sh:989` ADDED) — likewise a deliberate
  change, not drift. NO pin is left UNVERIFIED.
- §8's last bullet is the guideline's one UNVERIFIED claim area: field-proven
  detector-consumer refusal is not evidenced from the tree. The §8a dated
  correction does NOT upgrade that claim — it states which BYTES ship, not
  that a production refusal has been observed.
- `agents/maintenancer/skills-template/lane-disk-sweep.md` was deliberately NOT
  edited: its destructive-path rules are owned by job `2d66d40b`, NOT this
  commission. This guideline cites it as a pointer only (§10). If that skill
  needs an edit, the leader decides — this lane does not.

## 10. Source-of-truth pointers

- Plan home: `.agents/shared/planning/disk-cleanup-fence/` — `README.md` (lane
  state + boundary facts), `investigation.md` (what the fence refuses, where its
  guarantee stops), `decisions.md` (the six envelope rulings),
  `history-check.md` (what a reader must verify before trusting the page),
  `FINALIZE-RUNBOOK.md` (merge-selection tie-break, write mechanics, token
  scope, authorization/fences).
- POK slug: `sweep-path-01-weekly-sweep-fence-only` — the weekly sweep is
  fence-only and NEVER invokes the detector (ACTIVE 2026-12-06).
- Skill pointers (pointer only — owned elsewhere):
  `agents/maintenancer/skills-template/lane-disk-sweep.md` (destructive-path
  rules owned by job `2d66d40b`);
  `agents/ari/skills-template/resource-threshold-response.md` +
  `agents/giter/skills-template/worktree-reclaim.md` (the two detector readers).
- PACKS rows (BY NAME — never by line number, rows rot):
  `disk_sweep_fence_unit_test`,
  `disk_inflight_degraded_measurement_negative_control`, and — registering via
  this commission's module B — `guideline_fail_closed_census_gate_pins_unit_test`
  (the pack that guards THIS guideline's own pin register) in
  `.agents/tester/PACKS.md`.
- CHANGELOG: none — this is a docs-only addition and carries NO CHANGELOG
  entry, stated plainly per the template's pointer discipline.
- Primary sources: `scripts/maintenance/disk_sweep_fence.sh`,
  `scripts/maintenance/disk_inflight_detector.py`,
  `scripts/maintenance/run_disk_inflight_detector.sh`.
- **Pin register** — this file's own line-number source of truth, embedded
  verbatim below. Every ATOMIC `file:line` cite in this document IS one of
  these pins. The tree the pins were re-derived against is the origin/latest
  tip `dbd16a9bd9b0e339a2c04964b13ab39f5d57c5f7` (re-derived 2026-12-12;
  66 pins — 58 line pins,
  6 existence pins, 2 pack-name pins; 0 unresolved). SIX cites are RANGES —
  `disk_sweep_fence.sh:1416-1418`,
  `disk_sweep_fence.sh:1610-1611`, `disk_sweep_fence.sh:1266-1329`,
  `disk_sweep_fence.sh:1616-1620`, `disk_inflight_detector.py:3227-3230`,
  `run_disk_inflight_detector.sh:196-197` — and for those six RANGE cites only
  the ENDPOINTS are pins (the interior lines are pinned only where the register
  lists them individually). If a pin looks wrong, KEEP it and raise the doubt
  in §9 — never silently change it.
- **Existence-pin honesty (the six):** the SIX EXISTENCE pins assert
  EXISTENCE, NOT IDENTITY — `tests/unit/test_disk_inflight_detector.py`,
  `tests/unit/test_disk_inflight_census_caller_contract.py`,
  `tests/unit/test_disk_sweep_fence.py`,
  `agents/maintenancer/skills-template/lane-disk-sweep.md`,
  `scripts/maintenance/run_disk_inflight_detector.sh` and
  `.agents/shared/planning/disk-cleanup-fence/README.md` are proven PRESENT,
  so a file that still exists but whose CONTENT has drifted is NOT caught by
  an existence pin — the content-drift exposure sits in exactly those six.

<!-- pin-register: begin -->
# --- fence: doctrine header + asymmetry ---
scripts/maintenance/disk_sweep_fence.sh:25 :: THE FENCE'S DEFAULT ON ANY DOUBT IS REFUSED, NEVER FENCE_OK
scripts/maintenance/disk_sweep_fence.sh:36 :: FAIL-CLOSED
scripts/maintenance/disk_sweep_fence.sh:102 :: an enumeration error (exit 3), never exit 0
# --- fence: the DOCUMENTED enum in the HELP text (NOT an emission site) ---
scripts/maintenance/disk_sweep_fence.sh:253 :: enumeration_error=empty_candidate_set
scripts/maintenance/disk_sweep_fence.sh:351 :: enumeration_error:root_discovery_failed
# --- fence: a MISSING/UNREADABLE candidate file — loud line + exit 3, NO receipt ---
scripts/maintenance/disk_sweep_fence.sh:785 :: [ ! -r "$CANDIDATES_FILE" ]
scripts/maintenance/disk_sweep_fence.sh:786 :: candidates file missing or unreadable
scripts/maintenance/disk_sweep_fence.sh:787 :: exit 3
# --- fence: empty repo set + the --repos listing failure (behaviour line, not the comment) ---
scripts/maintenance/disk_sweep_fence.sh:1173 :: NO_REPO_SET=1
scripts/maintenance/disk_sweep_fence.sh:1204 :: exit 3
# --- fence: the reason= EMISSION sites (classify mode) ---
scripts/maintenance/disk_sweep_fence.sh:1266 :: reason="enumeration_error:no_repo_set"
scripts/maintenance/disk_sweep_fence.sh:1273 :: reason="enumeration_error:census_unreadable"
scripts/maintenance/disk_sweep_fence.sh:1277 :: reason="enumeration_error:census_unresolved"
scripts/maintenance/disk_sweep_fence.sh:1311 :: reason="enumeration_error:git_missing"
scripts/maintenance/disk_sweep_fence.sh:1316 :: reason="enumeration_error:not_root_attributed"
scripts/maintenance/disk_sweep_fence.sh:1327 :: reason="enumeration_error:enumeration_failed"
scripts/maintenance/disk_sweep_fence.sh:1329 :: reason="enumeration_error:root_discovery_failed"
# --- fence: census stderr diagnostics are PER CENSUS FILE / PER PATH, not per candidate (granulation pins) ---
scripts/maintenance/disk_sweep_fence.sh:938 :: census unreadable: %s
scripts/maintenance/disk_sweep_fence.sh:970 :: census yields no parseable paths
scripts/maintenance/disk_sweep_fence.sh:989 :: census path is relative
# --- fence: the empty-candidate-set token (both modes) ---
scripts/maintenance/disk_sweep_fence.sh:1416 :: HAS_ENUM_ERROR=1
scripts/maintenance/disk_sweep_fence.sh:1417 :: candidates file is EMPTY - nothing was checked (refusing)
scripts/maintenance/disk_sweep_fence.sh:1418 :: # enumeration_error=empty_candidate_set
# --- fence: the receipt (its FIRST line) + its per-reason counter ---
scripts/maintenance/disk_sweep_fence.sh:1421 :: # candidates=%s
scripts/maintenance/disk_sweep_fence.sh:1423 :: refused_by_reason:
# --- fence: candidate-set digest + the binding exit-code mapping ---
scripts/maintenance/disk_sweep_fence.sh:1229 :: CAND_SET_DIGEST="sha256:
scripts/maintenance/disk_sweep_fence.sh:1433 :: # candidate-set-digest=%s
scripts/maintenance/disk_sweep_fence.sh:1610 :: HAS_ENUM_ERROR=1
scripts/maintenance/disk_sweep_fence.sh:1611 :: candidates file is EMPTY - nothing was checked (refusing)
scripts/maintenance/disk_sweep_fence.sh:1616 :: exit 3
scripts/maintenance/disk_sweep_fence.sh:1618 :: exit 4
scripts/maintenance/disk_sweep_fence.sh:1620 :: exit 0
# --- detector: the measurement-token contract + exit codes ---
scripts/maintenance/disk_inflight_detector.py:428 :: ``measurement: "ok"``
scripts/maintenance/disk_inflight_detector.py:429 :: 2  failure / refusal
scripts/maintenance/disk_inflight_detector.py:442 :: a REAL read
scripts/maintenance/disk_inflight_detector.py:444 :: "capture"
scripts/maintenance/disk_inflight_detector.py:448 :: EVERY blind path
scripts/maintenance/disk_inflight_detector.py:456 :: measurement != "ok"
scripts/maintenance/disk_inflight_detector.py:646 :: EXIT_FAILURE = 2
# --- detector: the emissions (degraded default, capture, clean) ---
scripts/maintenance/disk_inflight_detector.py:2932 :: def emit(
scripts/maintenance/disk_inflight_detector.py:2950 :: payload.setdefault("measurement", "degraded")
scripts/maintenance/disk_inflight_detector.py:2975 :: "measurement": "degraded"
scripts/maintenance/disk_inflight_detector.py:3109 :: "measurement": "capture"
scripts/maintenance/disk_inflight_detector.py:3283 :: "measurement": "ok",
# --- detector: the naive truthiness predicate (the trap) ---
scripts/maintenance/disk_inflight_detector.py:3227 :: action_needed = bool(
scripts/maintenance/disk_inflight_detector.py:3229 :: ) and not in_flight
scripts/maintenance/disk_inflight_detector.py:3230 :: relay_needed = bool(
# --- wrapper: the NO-DB MODE degraded contract ---
scripts/maintenance/run_disk_inflight_detector.sh:196 :: == 'degraded'
scripts/maintenance/run_disk_inflight_detector.sh:197 :: NO-DB MODE
# --- readers: the giter read contract + the ari skill + the ari skill-set ---
agents/giter/skills-template/worktree-reclaim.md:462 :: UNKNOWN-IN-FLIGHT: refuse to act and report it as unknown-in-flight
agents/ari/skill-set.yaml:7 :: consumers MUST gate on
agents/ari/skills-template/resource-threshold-response.md:41 :: not in_flight and not action_needed
# --- the jq twin + the naive predicates: DOCUMENTATION, never a control ---
tests/unit/test_disk_inflight_detector_degraded_measurement.py:49 :: are DOCUMENTATION
tests/unit/test_disk_inflight_detector_degraded_measurement.py:323 :: def sweep_may_proceed
tests/unit/test_disk_inflight_detector_degraded_measurement.py:331 :: def bare_truthiness_predicate
tests/unit/test_disk_inflight_detector_degraded_measurement.py:349 :: def jq_length_predicate
tests/unit/test_disk_inflight_detector_degraded_measurement.py:352 :: jq '.in_flight | length == 0'
tests/unit/test_disk_inflight_detector_degraded_measurement.py:639 :: assert jq_length_predicate(sample) is True
# --- the suites that guard this surface (existence pins) ---
tests/unit/test_disk_inflight_detector.py
tests/unit/test_disk_inflight_census_caller_contract.py
tests/unit/test_disk_sweep_fence.py
agents/maintenancer/skills-template/lane-disk-sweep.md
scripts/maintenance/run_disk_inflight_detector.sh
.agents/shared/planning/disk-cleanup-fence/README.md
# --- pack registry: pack NAMES only (PACKS.md line numbers rot) ---
.agents/tester/PACKS.md :: `disk_sweep_fence_unit_test`
.agents/tester/PACKS.md :: `disk_inflight_degraded_measurement_negative_control`
<!-- pin-register: end -->

