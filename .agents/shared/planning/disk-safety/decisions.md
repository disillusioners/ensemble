# Disk-safety commission — decisions

**Companion to `plan-overview.md` (same directory).** These are the rulings the two lanes were built under. Each entry carries the **ruling**, the **reasoning**, and the **consequence**. Where a ruling corrects an earlier instruction, the correction is recorded here and the earlier wording is quoted — not edited out — so the wrong instruction stays visible next to the right one (the house precedent: a wrong claim is corrected by a third statement beside it, never by deleting it).

Cites follow the durable-cite convention (`plan-overview.md` §3; ruling D9 below). No merge commit exists yet: `12caf8d3c4090ec8d061c5239295710896d5ad07` and `193fa1cc63048fd574f0fe7645b3ea19a2493bf6` are **branch tips** of Lane 1 and Lane 2, not merge commits. No job id appears in this file.

---

## D1 — The in-flight predicate is fail-closed

**Ruling.** The HOLD is the DEFAULT, and every exclusion requires positive proof that the row cannot become a destructive pass. `deleted_at IS NULL` is a hard requirement on every exclusion. The claim binds to **OWNER liveness** — the instance that actually runs the lane — not to a state on the job row. Unknown liveness COUNTS as in flight.

**Reasoning.** The gate suppresses a DESTRUCTIVE action, so its two error classes are not symmetric. A false positive blocks a sweep — safe, but a lock. A false negative runs a destructive pass against a live lane — that is the incident. Under that asymmetry the only defensible default is to hold, and to make every release earn its way with positive proof.

*Why the owner, not the row's state.* `admission_state IN ('queued','active')` used to mean LIVE with no age bound and no owner check, so a stuck row held the gate forever; and `done`/`dead` on the row does not mean the lane's instance has stopped. The instance row moves BEFORE the job row in both directions — observed on live rows: a maintenancer lane's instance completed and only then did its job row flip to done; a leader lane's instance was still waiting for children while its job row was already done. The instance leg is the fresher truth.

*Why `deleted_at IS NULL` is a hard requirement.* Every queue selection and recovery query filters on it — the detector's docstring records the anchors (the QUEUED claim path, the ACTIVE recovery path, and `start_job_atomic` relying on exactly that). A tombstone is therefore the one field that is positive proof a row can neither be running now nor be selected again.

*Why the owner is probed FIRST.* Deleting the JOB row does not stop the INSTANCE: `job_delete` has no terminality guard and `soft_delete` writes `deleted_at` with no `admission_state` check. An operator who soft-deletes an ACTIVE cleanup lane's job must not release the gate while the lane is mid-pass (see D3).

**Consequence.** The predicate is two-legged:

```text
LIVE iff  owner probe says LIVE or UNKNOWN
      OR  ( owner DEAD / ABSENT / NONE
            AND deleted_at IS NULL
            AND ( (A) terminal row (done | dead)
                  AND bound instance ENGAGED AND fresh (<= --idle-grace-s, 6 h)
               OR (B) non-terminal row
                  AND bound instance ENGAGED AND fresh ) )
```

<!-- SELF-GENERATED, UNVALIDATED: this diagram (the fail-closed in-flight predicate) was
     written by the plan's author, not by the charter. generate_chart timed out at 600s on
     all three attempts on 2026-12-02 (the initial call + two fresh=True retries; anomaly
     reports ab473608 and 803d2ada). The structure, labels and substance are the author's;
     the Mermaid syntax was NOT charter-validated. If this diagram does not render in your
     viewer, that is why — the prose above and below carries the same content and is
     authoritative. -->
```mermaid
flowchart TD
    ROW["Scoped job row - project + agent filter applied in SQL"]
    OWN{"Owner probe - the bound instance"}
    ROW --> OWN
    OWN -->|"LIVE or UNKNOWN"| HOLD["IN FLIGHT - hold the gate"]
    OWN -->|"DEAD / ABSENT / NONE"| DEL{"deleted_at IS NULL ?"}
    DEL -->|"no - tombstone"| CLEAR["NOT in flight - never re-selected"]
    DEL -->|"yes"| TERM{"admission_state terminal ?"}
    TERM -->|"yes - done / dead"| A{"instance ENGAGED and fresh ?"}
    TERM -->|"no - queued / active"| B{"instance ENGAGED and fresh ?"}
    A -->|"yes - leg A"| HOLD
    A -->|"no"| CLEAR
    B -->|"yes - leg B"| HOLD
    B -->|"no"| CLEAR
```

*Reading the diagram.* The HOLD is the default and every path to CLEAR carries a positive proof. The owner probe's verdict is leg-dependent for an ABSENT owner (UNKNOWN on a non-terminal row → holds; DEAD on a terminal row), and `paused` is LIVE whatever its stamp says. The only path to CLEAR that does not pass through a DEAD/NOT-ENGAGED owner is the never-started-husk ceiling described in the bullets below.

- ENGAGED = `running` / `waiting_children` / `idle` / `paused`. `paused` is LIVE whatever its stamp says: a paused instance's `last_activity_at` freezes at pause time, and the house's Pause-First-Then-Quiesce pattern makes a forgotten pause a VISIBLE, human-clearable lock (terminate the instance) — the safe direction. Clearing it would be the false-negative class: the sweep runs, and the paused lane runs its own pass on resume.
- `running` with a frozen stamp (older than the pre-existing 6 h window — not an invented window) is DEAD: the house's wedge tell. It is the ONE staleness-based exclusion in the DEAD set — a deliberate trade.
- `waiting_children` / `idle` with a stale stamp is NOT positive proof of death (a waiting owner may have children mid-pass; an idle owner with a non-terminal row is a never-started shape) → UNKNOWN → holds, plus a warning naming the row.
- A TERMINAL instance (`completed` / `terminated` / `error` / `failed`) → DEAD. NOT ENGAGED (`waiting` / `queued`) → running nothing → does not count. UNREADABLE / unrecognised → UNKNOWN → holds, plus a warning.
- Scope is applied in SQL before anything is touched (project + agent set); a non-scoped row is never fetched and never influences the verdict in either direction.
- A permanent lock is possible and is the ACCEPTED failure mode: visible and human-clearable, never a silent destructive pass. The only age-based release is the never-started-husk ceiling (45 minutes, only for a row that never bound an instance, and only when NEITHER persisted pause level holds — the project queue pause and the row's own queue pause are both honoured, and an UNREADABLE pause state is treated as PAUSED). The detector's docstring names that ceiling a bounded-loss trade, not a proof: a queued row stalled by scheduler-down or backpressure still clears after the window.

---

## D2 — Cross-kind suppression is INTENDED POLICY, kept as a ruling, not "fixed"

**Ruling.** There is deliberately NO kind filter. A live `disk-cleanup` row suppresses a reclaim trigger, and vice versa. This is intended policy; it is kept as a ruling and not "fixed".

**Reasoning.** Both kinds are destructive passes over the same disk. The invariant is "never two destructive passes at once" — not "never two of the same kind". A kind filter would re-open the false-negative class with the labels merely changed: a reclaim sweeping worktrees while a disk lane is mid-sweep is the incident, whatever the two rows call themselves. The failure mode is bounded by liveness: a row whose owner is DEAD does not hold the gate — so cross-kind suppression cannot become a permanent lock on its own. It is bounded by exactly the same predicate as D1.

**Consequence.** `in_flight` is a list across kinds. Both `action_needed` and `relay_needed` keep the `in_flight == []` conjunct: the human-relay gate is deliberately SEPARATE from the action gate (a higher bar for paging a human than for queueing a cleanup task), but it shares the conjunct, and changing that is a semantics change needing its own round. The `kind` reported per row (`reclaim` / `disk` / `unknown`) is a REPORT for the operator, never a filter. An operator who wants a reclaim while a disk lane is running must wait for it or terminate its instance — never work around the gate.

---

## D3 — A soft-deleted row HOLDS when its owner is live or unknown

**Ruling.** Deleting the job row does not stop the instance. A tombstone releases the gate only on positive proof that the row can neither be running now nor be selected again. **This corrects an earlier instruction** that said a soft-deleted row must never hold the gate — taken literally, that was unsafe.

**Reasoning.** The earlier instruction conflated two different facts. "This row will never be dispatched again" is true of a tombstone: every selection query filters `deleted_at IS NULL`. "This lane is not running" does NOT follow: `job_delete` has no terminality guard and `soft_delete` writes `deleted_at` with no `admission_state` check, so an operator can tombstone an ACTIVE cleanup lane's job while its instance is mid-pass. Releasing the gate on the first fact alone would have manufactured the exact false negative the detector exists to prevent — and would have turned the *remedy* for a stuck row (soft-delete it) into a trigger for a destructive sweep against a live lane.

**Consequence.** The owner probe is evaluated BEFORE the tombstone. A tombstone whose owner is LIVE or UNKNOWN HOLDS, plus a warning naming the row. The tombstone rule applies only in the owner DEAD / ABSENT / NONE branch, where it is a hard requirement. The release paths for a soft-deleted live row are the same as for any live row: the instance reaches a terminal state, or an operator terminates it. The earlier wording is quoted here rather than edited out, so the unsafe instruction stays visible next to its correction.

---

## D4 — An absent owner on a NON-TERMINAL row holds

**Ruling.** A bound `instance_id` with no `instances` row is LEG-DEPENDENT: on a NON-TERMINAL job row it HOLDS; on a TERMINAL job row it is proof of death.

**Reasoning.** The absence is a transient shape, not a death certificate. The daemon stamps `instance_id` in the same UPDATE that makes the job ACTIVE and creates the instance row only afterwards; its recovery path treats the shape as RE-SPAWNABLE. A non-terminal row with an absent owner WILL become a live lane — clearing it would be the false-negative class, in the exact window between "claimed" and "spawned". On a terminal row the daemon's recovery selection is `admission_state == 'active'` only, so a terminal job is never re-spawned — an absent owner there is proof of death.

**Consequence.** The probe reports UNKNOWN for an absent owner on a non-terminal row (→ holds, plus a warning) and DEAD on a terminal row. RESIDUAL, named and not fixed: a non-terminal row whose re-spawn keeps failing holds the gate until the daemon dead-letters the job (→ `dead` → leg A → cleared) or an operator cancels / soft-deletes it. The blast radius is bounded by the daemon's own dead-letter policy, and it lies in the safe direction.

---

## D5 — The `kind=` token is recognised ONLY as the bare final non-empty line

**Ruling.** The grammar is `^kind=([a-z][a-z-]*)$`, matched with a full match against `lines[-1].rstrip()` after dropping trailing blank lines — and there is NO `lstrip`. The mid-string form is silently non-matching. The skills must render the token UNINDENTED, as the final non-empty line of the commission text.

**Reasoning.** The earlier shape embedded the token mid-string (`COMMISSION — kind=worktree-reclaim — <rest of the commission>`): the one shape that can never work. Until 18:49Z both of the threshold row's dispatch templates did exactly that, so the row's own check had never been able to see the lanes the row itself dispatched. The anchor lives ONCE, in `extract_kind_token` — a second copy of the pattern is a second place for the grammar to drift. The token is lowercase letters and hyphens only (no digits, underscores or dots); the colon form (`kind: worktree-reclaim`) and spaces around `=` are not tokens. And the token is read from the row's OWN commission only, NEVER from the instance-scoped event stream: the ruling's own text contains `kind=worktree-reclaim` at a line start, and a parse over the event stream would classify the lane that merely received the ruling as a RECLAIM lane — the inverse of the ruling.

**Consequence.** A four-space-indented token does not match, and a test that strips before parsing CANNOT see this. The dispatch-grammar test therefore extracts the skill's documented example RAW (not stripped), asserts it is a bare line with no leading whitespace, and that no indented `kind=` form exists anywhere in the skill; then it feeds the example RAW to the real parser (Part 2 — decisive only on the merged tree, where the detector is importable). A miss after the adoption boundary (`2026-12-01T05:52:43.970991Z`) makes the row invisible to the detector FOREVER: the legacy fallback is gated to rows created BEFORE the boundary. Trailing prose after the token, or the token on any line but the last non-empty one, is a miss. Writers copy what the skill shows — which is why the skill text itself is pinned, and why "a text-presence grep" is not an acceptable proof.

---

## D6 — The executor-family census is a SHIPPED-SET census, not an invocation census

**Ruling.** The family list enumerates what SHIPS. The gate asks "does it ship at commit X" (`--stamp-coverage`), never "is it invoked".

**Reasoning.** "Is it invoked" is not a stable property of a file. It rots the moment a promote names a script in a warning string — a string mention looks like an invocation to a grep, while a real invocation assembled from a variable looks like nothing. "Does it ship" is stable: the list is the ONE definition, sourced by the payload assembler (`stage.sh`), the installer CLI, the manifest and the stamp-coverage gate, so the shipped set cannot have two answers. The layout pin test is hermetic by construction — mktemp fixtures, the REAL shipping function (not a re-implementation), a synthetic git repository for the coverage gate, and `make -n install` as a dry run — and the live install is never read or written.

**Consequence.** Adding a script to the family is adding a line to the list; the test then requires the path to exist in the repository and to land at its canonical payload-relative path with its mode preserved, and forbids any `.plist` in a payload. This lane also tightened the copy: it EXCLUDES `__pycache__/` and `*.pyc` (build noise, and a small supply-chain surface) and stays FAIL-CLOSED — a partial enumeration aborts with the path named, so a short payload never ships. The promote-halt class that motivated the family (no packaging lane shipped `scripts/`; `make install` shipped only the watchdog watcher; the stop step's sibling script resolved to nothing → rc 127 before the flip) is closed on the SHIPPING side by this census. The detector and wrapper are pinned by a different mechanism (Lane 1's wrapper); the fence travels with the family.

---

## D7 — The envelope's BOUND check is RELATIONAL, never literal-count-based

**Ruling.** Collect N in the same invocation; run to give P passed / F failed / S skipped; assert `F == 0` AND `P + S == N` AND every skip enumerated with its reason AND no deselection. A scoped guard must also be shown to still bite.

**Reasoning.** Any literal count is stale by the time it is read. The detector's own docstring records the proof: a dedupe commit claimed "3 tests x2 -> x1"; the true figures at that commit were 103 definitions / 95 unique names / 8 duplicated, the dedupe removed 6 duplicate copies and NO test name; and a later note saying "2 duplicated pairs remain" was true at one commit, false at HEAD, and 0 once the AST duplicate-name census guard landed. Counts are HISTORICAL, COMMIT-ANCHORED facts only; a present-state count is not a fact. The relational form cannot drift, because N, P, F and S come from one invocation and must agree with each other.

**Consequence.** A receipt cites N / P / F / S together with the skip reasons; a bare number with no relation is not evidence. "No deselection" rules out `-k` / `-m` shrinking N silently. "Every skip enumerated" makes a skip a stated fact rather than a gap — on the Lane 2 branch alone, the grammar test's Part 2 skips with a loud reason naming the missing module; on the merged tree it runs and the skip disappears. "Still bites" is the complement: run a deliberately-failing leg against the gate and show it goes red, because a guard that has never been seen red proves nothing about its own teeth.

---

## D8 — Do not archive a live security rule "to make room"

**Ruling.** Freeing a storage slot is not among the sanctioned reasons to retire a rule.

**Reasoning.** A security rule's entire value is that it is enforced NOW. The fence's protected set, its registration clauses, its fail-closed default, the detector's hold-default — each is live. Retiring one to free a slot (a knowledge cap, a family cap, a list length) trades a destructive-pass risk for a storage convenience, and the asymmetry rule from D1 applies with full force: a rule retired by mistake is a false clear. Retirement is legitimate only under a RULED basis — a surviving row already carries the fact, the fact moved to another home, the rule is now false, or the write gate rejected it — never on age, never for room.

**Consequence.** A rule may be superseded (same identity, new content, lineage kept) or archived under a ruled basis; "to make room" is recorded as a refusal reason, not a basis. When a cap binds, the cure is archiving DEAD rules or changing the capacity — the project's operating-knowledge cap was raised 1024 → 2048 as a managed setting — never retiring a live one. The same logic forbids weakening a fence clause to reduce refusals: a fence that cries wolf is fixed by fixing its census, not by narrowing its clauses.

---

## D9 — The durable-cite convention

**Ruling (verbatim; canonical home `plan-overview.md` §3).**

> For anything this lane records in another tree or artifact, the cite is **composed**, in this order:
>
> - **PRIMARY — the merge commit SHA on `origin/latest`.** Durable; resolves in every clone, including trees that never had the feature branch.
> - **ARTIFACT-LEVEL — the artifact's sha256** (content-addressed, and the same value the envelope pins, so the ceremony receipt and the merge receipt speak about the same bytes).
> - **POINTER — the plan directory path** (this directory), present in the tree itself so a reader in any clone can find the reasoning.
>
> **The job id does NOT belong in a cross-tree artifact** — it names a dispatch event and evaporates when the queue prunes it. It stays on the board and in session records, which are dispatch-scoped by design.
>
> ⛔ **TIMING CAVEAT, and it matters:** the merge commit does not exist yet. **Until it does, cite the BRANCH TIP and say explicitly that it is a branch tip** — a cite for a sha that does not exist yet is the same defect in a different costume.

**Reasoning.** Three different lifetimes meet in a receipt. A merge commit on the integration line is durable and resolves in every clone, including ones that never had the branch. An artifact digest is content-addressed: it names BYTES, so the ceremony receipt and the merge receipt can be checked to speak about the same thing even after a file moves. The plan directory is the reasoning — present in the tree so a reader in any clone can find out WHY, not only WHAT. A job id names a dispatch event; the queue prunes it, and a cite that resolves only while a row still exists is not a cite. And a sha that does not exist yet is not a cite either — labelling a branch tip as exactly what it is is the honest form until the merge lands.

**Consequence.** Every cross-tree record this lane writes follows the order PRIMARY → ARTIFACT-LEVEL → POINTER. Until the merges, the PRIMARY slot carries the branch tip **labelled as a branch tip** (Lane 1 `12caf8d3c4090ec8d061c5239295710896d5ad07`; Lane 2 `193fa1cc63048fd574f0fe7645b3ea19a2493bf6`) and the merge SHA is left to be filled at merge time. Job ids stay on the board and in session records; none appear in this directory.

---

## D10 — The corrected wedged-charter recovery ladder (recorded 2026-12-02)

*Provenance: this is NOT a lane engineering ruling. It is a chart-tool health ruling that arose while this directory was being produced; the orchestrator accepted the evidence and asked for it recorded here, because a ruling in the plan directory is found by a reader who opens the directory and travels with the tree, whereas a knowledge-base entry is recalled only on demand. Both matter; this is the one that ships with the repository.*

**Ruling. THE CORRECTED WEDGED-CHARTER RECOVERY LADDER** (2026-12-02, from three spawns timing out at 600 s each: one initial + two `fresh=True` retries; anomaly reports `ab473608` and `803d2ada`).

- **Rung 1** (*"`fresh=True` escapes discovery"*) — **REFUTED:** both fresh spawns **did** escape discovery and the charters **still never returned**.
- **Rung 2** (*"terminate the orphan"*) — **REFUTED AS A CURE:** the hung instances **were** terminated (orchestrator-executed) and the charter **still has not returned** — no spawn after termination has been shown to come back. Termination stops wasted turns; **it does not restore the charter.**
- ⇒ **The stall is in EVERY charter spawn itself** (its model turn or its render bootstrap), **not** in discovery reuse and **not** in an orphan. **`fresh=True` is not the cure; terminating orphans is not the cure.**
- ⇒ **The honest default when the charter cannot validate: use a SELF-GENERATED diagram that SAYS IT IS UNVALIDATED** — a provenance comment above the fence, prose authoritative. **That is honest degradation, and it is better than a diagram that pretends to be validated.**
- ⇒ **Do NOT retry the charter** — a retry burns 600 s per attempt and does not converge. **Report it as a house-wide chart-tool health fact.**
- **NOTE:** the ladder text lives in the **leader's prompt artifacts, which are DB-versioned with a HUMAN-SESSION-ONLY approval lane** (contract `agent-prompt-versioning`), so **this correction cannot be applied by an agent at runtime — it must go through that lane.**

**Reasoning.** Three independent spawns — the original and two deliberately fresh ones — each timed out at the same 600 s bound. Each escape hatch the old ladder offered was exercised and each failed: `fresh=True` provably escaped discovery (a fresh charter wins discovery deterministically) and still never returned; terminating the hung orphans reclaimed the wasted turns and still did not make a spawn come back. When every variant of the caller-side remedy fails identically, the common factor is the spawn itself — its model turn or its render bootstrap — and the honest conclusion is that no caller-side action converges. A retry then has a known cost (600 s per attempt) and a demonstrated non-convergence, so the correct move is to stop retrying, degrade honestly, and report the health fact rather than to spend the critical path on a tool that is down.

**Consequence.** The two diagrams in this directory are the worked example: each carries a provenance comment above its fence stating it is self-generated and unvalidated, with the prose declared authoritative. A future retry is legitimate only once the charter is healthy — an operator concern, not a caller-side one. And the ladder correction itself cannot be applied by an agent at runtime: the text lives in the leader's DB-versioned prompt artifacts behind the human-session-only approval lane (`agent-prompt-versioning`), so it must go through that lane; this entry is the record the approver can cite.
