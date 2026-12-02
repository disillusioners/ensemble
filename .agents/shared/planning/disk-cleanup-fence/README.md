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

---

## 1. CURRENT STATE — COMPLETE AND VERIFIED, DELIBERATELY UNBOUND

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
- To know **the fence's blob, the NEEDS-REVISION verdict, the merge order and the composed cite**
  → `.agents/shared/planning/disk-safety/` — **not here**.
