# Approver Tracking — token-cost-optimization

Plan: Token Cost Optimization & Reduction
Artifact: /home/nea/ensemble-src-wt-token-cost-optimization/.agents/shared/planning/token-cost-optimization/plan-overview.md (+ architecture-recommendation.md, investigation.md, approach-comparison.md)
Worktree: /home/nea/ensemble-src-wt-token-cost-optimization
Mode: Plan Approval (1 worker: approve-worker-plan, plan-approval skill)

## Iteration 001 — 2026-11-29 — REJECTED (3 blocking)

Worker:
- approve-worker-plan (4d39ec96-9f4e-46b1-8fea-1a4bcef0c3e8) — REJECTED (3 blocking, 4 notes)

### Blocking (aggregated: 3)
1. **Adopted hybrid design label contradiction across plan set ("Option B" vs "Approach D")**
   - References: `plan-overview.md` §1 L19, §4.2 L146; `investigation.md` §1.2 L52, §4.4 L225 vs `approach-comparison.md` §2.2–2.3 L40–51; `architecture-recommendation.md` §1.2 L32, §6.1 L601
   - Expected: The adopted two-tier design has ONE stable label across all four documents, and the label used is not one a companion assigns to a rejected option.
   - Found: Primary plan and investigation designate the adopted hybrid design as "Option B". However, `approach-comparison.md` explicitly defines "Approach B" as the REJECTED "Fixed Static Split" ("Sub-optimal… bootstrap only", L49) and ADOPTS "Approach D: Hybrid Static Seed + 7-Day Telemetry" (L51); `architecture-recommendation.md` likewise terms it "Option D hybrid". An implementer following the primary plan's "Option B" builds the explicitly rejected static design.
   - Required change: Unify the label across all four documents so the adopted hybrid architecture is consistently identified (e.g., as Option D or Approach D) without colliding with rejected alternatives.

2. **Contradictory tier-ranking ordering and predicate definition**
   - References: `plan-overview.md` §4.2 L147; `investigation.md` §4.3 L221 vs `architecture-recommendation.md` §2.6 L216–224
   - Expected: A single, unambiguous tier-ranking ordering, with the pinned predicate string identical character-for-character across all documents.
   - Found: `plan-overview.md` and `investigation.md` pin a "strict lexicographic pair ordered weight-then-frequency, NOT any scalar product" (schema weight is primary key). Conversely, `architecture-recommendation.md` §2.6 specifies "Frequency Priority (Hot Tools)" as rule #1, where hot tools "remain in Tier 1 regardless of schema weight". A tool that is both high-weight and high-frequency is routed to Tier 2 under the primary plan's rule but retained in Tier 1 under the architecture doc's rule, rendering the tier assignment non-deterministic.
   - Required change: Reconcile the tier-ranking rule to a single deterministic predicate and ensure verbatim agreement across `plan-overview.md`, `investigation.md`, and `architecture-recommendation.md`.

3. **Cache invariant Invariant #4 contradicts frozen-prefix architecture and self-contradicts**
   - References: `plan-overview.md` Invariant #4 L164; `investigation.md` §5.1 L252 vs `architecture-recommendation.md` §5.2 L530–546, §6.4 L695
   - Expected: Invariant #4 cleanly separates stable cached components from runtime-varying components, matching the frozen-prefix architecture specification.
   - Found: Invariant #4 lists "skills" in both the stable-prefix list ("project, shared-context, skills") and the runtime-dependent list ("…platform, skills, allowed-models, injection-defense") within the same sentence. Additionally, it lists `injection-defense` as runtime-dependent / excluded from the base-prompt cache, whereas `architecture-recommendation.md` §5.2 and §6.4 explicitly state that `injection-defense` is constant and the ONLY appender retained in the byte-frozen `SystemMessage` (inside the cached prefix), while the Turn Runtime block holds the other runtime-varying elements.
   - Required change: Correct Invariant #4 so that "skills" appears only once in its designated role, and align `injection-defense` placement with the frozen-prefix architecture in §5.2/§6.4.

### Notes (non-blocking)
- N1: `plan-overview.md` Phase 1 Task 6 (L133) omits the additive DB migration specified in `architecture-recommendation.md` §4.5 (L441–456) and §7.1 (L726): `audience` column on `project_blueprints`, `20261130_000001_add_blueprint_audience.sql`, and the PG mirror in `manager.py::_ensure_postgres_columns`. Cross-link this task in the primary plan.
- N2: `investigation.md` §2.4 L133 / §7.1 L367 / §7.2 L378 reference a kill switch `ENSEMBLE_BASH_TAIL_PRESERVE` that the text says must "NEVER be implemented." It is an anti-pattern guard rather than an actual toggle, and is absent from the architecture kill-switch table (§6.3). Clarify or rename to avoid confusion.
- N3: Eight "Decisions Requested (Emperor)" (§10 L247–256) remain open while several are referenced as already settled (e.g., QW5 supersession in §2 L77 and Invariant discussion). Confirm explicit ratification before implementation.
- N4: "Option B" is additionally overloaded in `approach-comparison.md` Decision 2 (native rtk binary, rejected), compounding the Finding-1 ambiguity.
