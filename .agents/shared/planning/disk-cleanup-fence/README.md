# Disk-cleanup-fence — the weekly disk-sweep ceremony envelope's plan home

**What this directory is.** The plan home for the **weekly disk-sweep ceremony ENVELOPE** — the
message-level artifact that makes the weekly central-maintenance sweep run the registration fence
**before any delete verdict**, and that binds the fence's bytes to a commit.

**What it is NOT.** It is not the fence. The fence is code —
`scripts/maintenance/disk_sweep_fence.sh`, on `refs/heads/feature/disk-cleanup-skills`. This
directory is the *reasoning* that travels next to it in the tree.

**Scope rule (ONE-STORE).** The engineering facts — **the fence blob, the NEEDS-REVISION verdict,
the merge order and the composed cite** — LIVE in the sibling lane's directory
`.agents/shared/planning/disk-safety/`, which already names this directory as the envelope's home
("the envelope + ceremony readiness lives in `.agents/shared/planning/disk-cleanup-fence/`").
This directory **CITES them; it does not re-derive them.** Cross-reference, do not merge.

**Files in this directory:**

| File | What it carries |
|---|---|
| `README.md` (this file) | what this lane is, its CURRENT STATE, its boundary facts |
| `investigation.md` | the forensics — what the fence is, what it refuses, how it fails, and **where its guarantee stops** |
| `decisions.md` | the six envelope rulings, each with its reasoning and consequence |
| `history-check.md` | the lane's history, the count-free lesson, and **what a reader must verify before trusting this page** |
| `FINALIZE-RUNBOOK.md` | the **four procedural steps** the envelope never defined: **(1)** the merge-selection tie-break, **(2)** the write mechanics (single-row guarded `jsonb_set` UPDATE, pre-write dump, post-write proof, `UPDATE 1`), **(3)** token scope + post-condition, **(4)** authorization and fences — each with the command and its output. Also names **where this plan home lives** and why a fresh reader cannot find it. |
| `evidence/post-flip-message-2026-12-04.txt` |
| `evidence/post-substitution-message-2026-12-05.txt` | the **archived POST-SUBSTITUTION envelope message** (2026-12-05, Ari-directed emergency): the 8 `<PENDING-FINALIZE>` template slots — 7 in executable `git cat-file` / `git show` commands (STEP 1, STEP 2 delivery, L2 re-verify) + 1 in the STEP 2 expected-value prose — substituted with the BOUND values (`MERGE_SHA=<PENDING-FINALIZE>` → the bare anchor sha; `EXPECTED_BLOB_SHA256=<PENDING-FINALIZE>` → the bound digest, label kept). Post-write body sha256 `8798b455c9bac0388a639bdb18a96d14a905ecb0c21255903d702098130654ac`, 0 placeholders, L303/L304 byte-identical (a template substitution, NOT a re-bind). Carries the 7+1 line table, the acceptance-test outputs and a line-number-exact re-verify recipe. The 2026-12-04 artifact above is the pre-substitution history. | the **archived post-flip envelope message**, verbatim, under a provenance header (captured-at UTC, source row id + name, body sha256 `0a8824ed06e13d68584f8c44f52764ac9eeb4c17ec12b2c949983a598ecb05e4`, the L303/L304 lines quoted). It makes the finalize's byte-identity post-condition **self-evidencing from the tree alone** — a reader extracts the body, sha256s it, and reads lines 303/304 without touching the database (`FINALIZE-RUNBOOK.md` §3). |

---

## 1. CURRENT STATE — COMPLETE AND VERIFIED, DELIBERATELY UNBOUND

> **2026-12-04 — STATUS UPDATE: the finalize HAS bound both values.** `MERGE_SHA` =
> `8406f49474b73a7ae030fd81eb1a0a24aa45e0e4` (parents `c23c28ca` + `82c00c38`, on
> `origin/latest`'s first-parent chain) and `EXPECTED_BLOB_SHA256` =
> `01a50e77e8e53b9e9d07d7a2d44c0cd466a31c17f1600e5685f59af5e47858a0` (70672 bytes) — bound
> TOGETHER from that same commit and re-verified against its tree. The pre-bind ruling below is
> **retained intact as the historical record** of why the envelope shipped unbound; it is no
> longer a statement about the current state. The delete path still opens **only** on a run-time
> re-verification of the bound values, and 8 command-template slots in the envelope still carry
> the literal `<PENDING-FINALIZE>` token (`FINALIZE-RUNBOOK.md` §5) — binding those was fenced
> out of the finalize. A bound envelope is **not a licence**: `FENCE_OK` remains necessary and
> never sufficient.

The weekly disk-sweep ceremony envelope is **COMPLETE AND VERIFIED**. Its five bound legs are
written, its invocation is pinned, its count-free rules are in force. It is **DELIBERATELY
UNBOUND**, and it ships **DEGRADED-UNTIL-FINALIZE**.

Two fields are **UNRESOLVED PLACEHOLDERS**:

| Field | State | What it will hold when the finalize lands |
|---|---|---|
| `MERGE_SHA` | **UNRESOLVED PLACEHOLDER** | the merge commit on `origin/latest` that carries the fence |
| `EXPECTED_BLOB_SHA256` | **UNRESOLVED PLACEHOLDER** | the fence blob's sha256 **at that commit** |

**Why they are placeholders, and why that is a RULING and not an oversight.** The skill lane's
final gate came back **NEEDS-REVISION**, and **the fence blob WILL MOVE**. A pinned digest is a
claim about bytes; bytes that are still moving cannot honestly be pinned to a digest that is
already written down. Writing today's digest into the message would produce a message that
**looks** bound and is not — and the failure that buys is in the dangerous direction: a
bound-looking envelope whose byte check is stale, in a lane whose whole contract is that a false
clear is the failure mode. So the envelope carries the placeholders, says so plainly, and stops.

**The delete path opens ONLY when a finalize binds a real commit AND a real digest at that
commit, re-verified against the tree.** Until then the envelope **REPORTS and STOPS**.

**What "degraded" means concretely.** The bytes leg cannot pass — an unresolved placeholder is
**not** the pinned digest — so the run is **DEGRADED** with `actions_taken: none`. **If the row
fires before the finalize, NOTHING DESTRUCTIVE HAPPENS — the sweep reports and stops.** That is
the entire point of the interim path, and it is a ruling, not a lucky side effect
(`decisions.md` D6).

---

## 2. BOUNDARY FACTS

1. **The envelope never deletes. Neither does the fence.** The fence is **read-only by
   construction**; the envelope is a *message*. The delete path belongs to the weekly sweep, and
   it opens only on a fence verdict of `FENCE_OK` **and** every other gate the sweep applies
   (recency, liveness, cleanliness, protected set, dirty-tree policy, archive-first).
2. **`FENCE_OK` is NOT a deletion licence.** It is a verdict about the fence's own gates only —
   protected, enumeration error, linked worktree, registered worktree. Passing the fence is
   necessary; it is never sufficient.
3. **The envelope's immutable base is the operator's pre-existing weekly message**, captured
   verbatim — sha256 `9f3d85966abc86e2a94524bbb79c835d8a86c1d8a816789daabd1e5937a39144`. The
   envelope's legs live below that **frozen head**; the head is never rewritten.
4. **The ceremony row is `34464b40-d1c1-42c7-9fee-78fed75610a5`** — the ceremony's **SUBJECT**
   (the armed weekly `central-maintenance-weekly-v2` row), **not a dispatch event**. The row
   persists in the daemon's DB. It is therefore a legitimate durable cite, unlike a job id, which
   names a dispatch event and evaporates when the queue prunes it.
5. **Completeness is the OPERATOR'S, not the fence's.** The fence's refusal set is bounded by its
   discovery. The envelope's ground-truth leg is the operator's **INDEPENDENT ENUMERATION**
   (`decisions.md` D1, leg L3). The fence's own header says exactly this; it is repeated here so
   a reader who opens **only** the envelope still has it.
6. **The envelope RUNS the fence; it does not copy it.** The fence is the **only** artifact the
   envelope pins bytes for (`decisions.md` D3).
7. **Counts are READ FROM THE RUN AND RECORDED. A count written by a human is a hazard**
   (`decisions.md` D2).
8. **A cite for a sha that does not exist yet is the same defect in a different costume**
   (`decisions.md` D4).
9. **The merge GATE is cited by its RECEIPT — the recorded verdict at a named sha — never by its
   digest** (`decisions.md` D3).

---

## 3. HOW TO READ THIS DIRECTORY

- To know **what the fence does, and where its guarantee stops** → `investigation.md`.
- To know **what the envelope decided, and why** → `decisions.md`.
- To know **what is measured, what is historic, and what you must re-verify before trusting any
  of it** → `history-check.md`.
- To know **the FOUR undefined procedural steps** — the merge-selection tie-break, the write
  mechanics, the token scope and post-condition, and the authorization/fences — plus **where
  this directory lives and why a fresh reader cannot find it** → `FINALIZE-RUNBOOK.md`.
- To know **the fence's blob, the NEEDS-REVISION verdict, the merge order and the composed cite**
  → `.agents/shared/planning/disk-safety/` — **not here**.
