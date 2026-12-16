# Disk: SELF-RETIRING release-stage tree retire (Emperor ruling: class RELEASED FROM G3)

## The ruling

The release-stage-tree class is **RELEASED FROM G3**.  A superseded tree is
retired **BY RULE**, not by per-event human ruling.  Two exceptions are
ABSOLUTE: **(a)** the D4 protect class, and **(b)** unpushed commits.
Retirement also carries two POSITIVE requirements that are not exceptions
but gates: the SUCCESSOR-PROMOTED PROOF and the two CENSUS GATES below.

## Creation-site finding (verified)

There is NO code site that creates `ensemble-src-wt-stage-*` trees.  The
creation recipe is an AGENT-RUN command —
`git worktree add --detach /home/nea/ensemble-src-wt-stage-<V> <tag>` —
verified in `.agents/shared/planning/ari-room/phase3-plan.md` (~L180),
`.agents/shared/planning/aegis-security-family/phase6-plan.md` (~L112) and
`.agents/shared/planning/tool-usage-metrics-p1/phase5-plan.md` (~L174).
`grep -rn "worktree add" scripts/ daemon/` → zero hits.  The retire path is
therefore driven by the STANDING RULE below, not by a creation hook.

## Rule set (as implemented)

KEEP SET — by ROLE, not by name.  THREE roles, and keep membership is
expressed by role ONLY — never by pinning a literal version:

| Role | Meaning | Established by |
|---|---|---|
| `current-release` | the tree whose tag IS the current release | `current` symlink or `releases/state.json` `current`; `--current` overrides |
| `rollback-target` | the tree whose tag IS the rollback target | `releases/state.json` `previous`; `--rollback` overrides |
| `staged-release` | the tree whose tag IS the staged, NOT-YET-PROMOTED release | `--staged <tag>` (repeatable) AND/OR auto-detect from the release journal |

THE STAGED ROLE — how it is established:

- **Explicit flag**: a caller which KNOWS the staged tag MUST pass
  `--staged <tag>`.  The authority the ceremony lane writes is the KV claim
  row (`wt.claim.*` with `state: staged` and `stage_tag`) — the executor
  never guesses the tag from it; the caller reads that row and passes the
  tag it names.
- **Auto-detect**: `releases/state.json`'s journal is scanned in order; a
  `staged` event (`release <tag> staged at …`) adds its tag, and a
  SUCCESSFUL promote event (`promote <tag> committed …`) removes it again —
  a staged release that was successfully promoted is no longer staged, it
  is current.  A rollback/abort/failure event proves nothing.
- **NO staged release established is NOT permission to retire** — see the
  successor-promoted requirement below.

ABSOLUTE EXCEPTIONS (hard refusals, never flag-overridable):
- **(a) D4 PROTECT**: the tree's HEAD commit is reachable from NO local
  branch, NO tag, and NO remote-tracking ref — its content exists NOWHERE
  ELSE (`git rev-list --count <head> --not --branches --tags --remotes` > 0).
  NEVER reclaimable by any class until its owning lane pushes or the Emperor
  rules.  The refusal NAMES the tree and the uncovered-commit count.
- **(b) UNPUSHED**: per-tree `git rev-list --count origin/latest..HEAD` > 0.
  PER-TREE truth only — a repo-global count is byte-identical across every
  tree (one shared object store) and is NEVER used.  The refusal NAMES the
  count.

SUCCESSOR-PROMOTED REQUIREMENT (fail closed — "superseded" is PROVEN, never
inferred from "not current and not rollback"): a tree may be retired only
when
- (a) its release tag is neither current, rollback-target nor staged, AND
- (b) there is POSITIVE evidence that a LATER release has been promoted
  successfully: the release journal (`releases/state.json` history) contains
  a successful-promote event naming a release NEWER than the tree's tag.

Absence of that evidence is a named REFUSAL — never a retirement.  The
refusal reasons, each naming the missing proof:
- `successor-unproven(no-release-journal)` — no state file / journal at all;
- `successor-unproven(no-successful-promotion-in-journal)` — the journal
  exists but no successful promote is recorded;
- `successor-unproven(no-promoted-release-newer-than:<tag>)` — promotions
  are recorded, none newer than this tree's tag;
- `successor-unproven(tag-not-version-comparable:<tag>)` — the tree's HEAD
  carries no exact dotted-numeric release tag, so release identity cannot
  be proven (an untagged candidate is refused, not guessed).

A rollback, abort or failure event NEVER proves a promotion; the proof set
is the terminal SUCCESS events only.

OWNERSHIP CENSUS GATE — the canonical ownership vocabulary
(`OWNED_BY_LIVE_LANE` / `OWNED_BY_DEAD_LANE` / `OWNERSHIP_UNKNOWN` /
`NOT_OWNED` / `NOT_APPLICABLE`) is IMPORTED from
`scripts/maintenance/disk_reclaim_eligibility.py`, never re-declared:

- `OWNED_BY_LIVE_LANE` and `OWNERSHIP_UNKNOWN` ⇒ REFUSE (named, with the
  verdict and the core's own reason string);
- `OWNED_BY_DEAD_LANE`, `NOT_OWNED`, `NOT_APPLICABLE` ⇒ may proceed;
- the census rows come from `--census <file>` (or `$ENSEMBLE_WT_CENSUS`), a
  JSON OBJECT of `wt.active.*` / `wt.claim.*` KV rows (the same shape
  `lane_ownerships_from_kv_rows` consumes);
- a MISSING, UNREADABLE, NON-OBJECT or **EMPTY** census is an INCOMPLETE
  read ⇒ `OWNERSHIP_UNKNOWN` ⇒ REFUSE.  An empty census read is not proof
  that nothing is claimed — "If the census read returns `{}` for your own
  partition, liveness + the 48h filter are the only real protection for
  other lanes' trees — say so in the report rather than implying the census
  covered them" (worktree-reclaim skill);
- the vocabulary import itself is a fail-closed event: if
  `disk_reclaim_eligibility.py` cannot be imported, EVERY non-keep tree is
  refused and `--apply` removes nothing.

PROCESS CENSUS COMPLETENESS (D7 leg a — loud UNKNOWN, fail closed where it counts)

- an UNREADABLE `/proc/<pid>/cwd` is **UNKNOWN-HELD** — never unheld: a
  process you cannot inspect may be holding the tree (on a nea-space probe,
  root-owned processes are exactly this blind spot);
- the scan is classified into exactly THREE states (entries present vs
  entries inspectable, reusing the decision core's `read_process_table` /
  `ProcessTable.complete`):
  * **complete** — every entry inspected: `held=no` (or `held=yes:<pids>`
    when a holder is seen);
  * **partial** — the scan RAN but some entries are blind (the normal state
    on this host: the privileged scan is not granted).  A partial census
    **degrades LOUDLY and never refuses by itself**: the verdict line
    carries `held=unknown(census-partial)` and every RETIRE payload carries
    `;census=partial`.  It is **never pass-shaped**: it must never read as
    "no holders".  Refusing every non-keep tree on a permanently-partial
    census is the `retire=0`-forever state this instrument exists to fix.
  * **unavailable** — the census could not be read AT ALL (nothing was
    scanned): **REFUSE**, fail closed
    (`held=unknown(proc-census-unavailable:<err>)`) — zero evidence is not
    "no holders";
- holders that CAN be seen are refused with their pids named
  (`held=pids:<pids>`); the scanner's own pid is excluded;
- the VOLATILE counters (`inspected=` / `of=` / `unreadable=`) print to
  **stderr**, never stdout — stdout stays byte-identical across runs;
- `--proc-root` exists ONLY as a test seam (fixture injection); never pass
  it in production.

NOTE (2026-12-15): the `--apply` behaviour under a PARTIAL census was not
decided in the instrument lane — a partial census no longer blocks a
DRY-RUN verdict, and `--apply` remains fenced for this lane; the front door
owns that decision.

PER-TREE VERIFICATION — all axes recorded for every candidate:
1. **clean/dirty** — `git status --porcelain`.  A dirty tree is REPORTED as
   dirty and REFUSED by default: dirt may be the only copy of someone's
   work.  Never silently removed.
2. **pushed/unpushed** — the per-tree count, named in the refusal.
3. **held/unheld** — live process cwd under the path (own pid excluded; cwd
   leg only — the exe leg is unreliable for venv interpreters), subject to
   the completeness gate above.  Re-checked immediately before any removal.
4. **D4** — content-exists-elsewhere: yes/no.
5. **ownership** — the census verdict (gate above).
6. **successor** — the promotion proof (gate above).

TAG-LINEAGE PRECEDENT (POK disk-03) STANDS: reachable-from-a-tag IS
exists-elsewhere, so a superseded tree may be retired even if UNMERGED —
the rule NEVER refuses on "unmerged into latest" alone.  A local-only
release tag outlives its branch.

Candidacy: a registered worktree (EXACT porcelain path, never a name/prefix
match) that satisfies the CONTENT PREDICATE — a release stage tree is
(a) **DETACHED at a release tag** AND (b) carrying **BOTH build-provenance
sidecars**: `dist/ensemble-prod.build-provenance.json` AND
`frontend/dist/frontend/browser/index.html.build-provenance.json`.  The FE
sidecar is FIVE levels deep — a shallow sweep misses it.  The canonical
checkout is never a candidate.  The NAME is a HINT, never the definition: a
tree that satisfies the predicate is IN the class whatever it is called, and a
tree that does not is OUT of it whatever it is called.

THE PREDICATE'S TWO LEGS ARE THE SIBLING RUNBOOK'S DECISION POINTS — the
ruling is the Emperor's (the leader's), recorded in
`docs/runbooks/stage-tree-lifecycle.md` §3 "RETIRE-RULE DECISION POINTS":

- **DP-1 — criterion (b), the sidecar leg: BOTH sidecars.**  NOT APPLIED:
  at-least-one.  The rejected alternative would admit the FE-only
  `ensemble-src-wt-stage-v0.32.43` and `ensemble-src-wt-stage-v0.32.44` —
  trees carrying NO backend provenance at all.
- **DP-2 — criterion (a), the detachment leg: DETACHED at a release tag.**
  NOT APPLIED: branch-attached-at-the-tag.  The rejected alternative would
  admit `ensemble-src-wt-stage-v0.32.16` — the IN-FLIGHT release's own stage
  tree (HEAD -> `refs/heads/release/v0.32.16`), which must NOT be closed
  before its own promote.

THE CODE WAS WIDER THAN THIS RUNBOOK, AND IS NOW NARROWED TO IT.  Before
v0.32.57 `scripts/maintenance/retire_stage_trees.sh` accepted AT-LEAST-ONE
sidecar and did not require detachment, so this text described a WIDER class
than the shipped code applied and the two operator runbooks disagreed.  The
shipped code now applies EXACTLY the predicate above — both sidecars at their
exact depths, and the porcelain block's own `detached` flag.  Narrowing is the
CONSERVATIVE direction: a narrower class means FEWER removals, never more.

Keep-role trees DISPLAY all axes (a keep-role line may read `held=unknown` or
`ownership=OWNERSHIP_UNKNOWN` — informational only: the role is
dispositive, and a role is never retired).

## Mechanics

- Enumerate: `git worktree list --porcelain` (exact registered paths).
- Remove: `git worktree remove <path>` ONLY — never `rm -rf`, never bare,
  never `git worktree prune`, never `--force`.
- DEFAULT IS DRY-RUN.  `--apply` makes it act.
- Immediately before ANY removal the FULL decision is re-computed FRESH
  (roles, journal, both censuses, all axes) and only a tree the fresh pass
  still says RETIRE about is acted on; anything else is refused with
  `REFUSE(now-…)` and a non-zero exit.

## Self-retiring (Option B — remove-at-stage-success, the structural fix)

The class REGROWS one tree PER PROMOTE (a promote stages a new tree while
superseding the previous one).  A one-time reclaim is undone promote after
promote, so the retire path is drivable BY RULE and BY EVENT:

- the whole-class pass is NON-INTERACTIVE: one invocation applies the full
  rule (keep-set by role + successor proof + D4 + unpushed + dirty + held +
  both censuses) to the entire class;
- `--apply` is still explicit;
- NO ceremony handshake is required to act (`--ceremony-closed` is accepted
  as a legacy no-op) — the PRE-CEREMONY protection is the staged-release
  ROLE plus the successor-promoted PROOF, not a handshake flag; the REAL
  removal-time guard is the fresh re-decision and the held check,
  re-run immediately before each removal.

**EVENT THAT SHOULD CALL IT**: a successful promote that supersedes a tree.
Resolve the outcome with `scripts/maintenance/promote_outcome.py` (the
TERMINAL event — never the last event; Fixture 7) and, on terminal
`commit`, run:

```bash
scripts/maintenance/retire_stage_trees.sh --apply \
    --staged <next-staged-tag-if-any> \
    --census <wt-claim-census.json>
```

> HOST-SCOPING (recorded 2026-12-16, commission de5a9be1): on THIS host `--apply` is NOT admissible until the per-removal occupancy leg refuses on UNKNOWN (Half 2 FAIL — the per-removal leg is /proc-only, uid-unscoped, has no open-file check and does NOT refuse on UNKNOWN); the block above is the general rule — this host runs dry-run only.

A scheduler or the promote-success hook can call exactly that; no human
need remember.

## Usage

```bash
# dry-run (default) — whole-class verdicts, removes nothing
scripts/maintenance/retire_stage_trees.sh

# explicit roles (overrides install-root auto-detection) + explicit staged tag
scripts/maintenance/retire_stage_trees.sh \
    --current <CURRENT_TAG> --rollback <ROLLBACK_TAG> --staged <STAGED_TAG>

# with the ownership census (JSON object of wt.active.* / wt.claim.* rows)
scripts/maintenance/retire_stage_trees.sh --census <census.json>

# act (promote-success event / scheduler) — NOT admissible on this host (see HOST-SCOPING above); dry-run only
scripts/maintenance/retire_stage_trees.sh --apply --census <census.json>

# machine-readable verdicts
scripts/maintenance/retire_stage_trees.sh --json
```

Each verdict line records the axes:

```
<VERDICT> <path> role=<r|-> tag=<t> head=<sha> dirty=<n>
    unpushed=<n|unknown> held=<no|yes:pids|unknown(census-partial)|
    unknown(census-unavailable:<err>)>
    d4=<elsewhere|nowhere-else> ownership=<verdict|unavailable>
    reasons=<comma-separated named reasons>
    [retire-proof=successor=<tag>;event=<name>;ts=<journal ts>;
     source=<journal file>;head=<full sha>;tag=<tag>;census=<proc state>]
```

A RETIRE verdict carries the `retire-proof=` trailer: the proving promote
EVENT, the journal SOURCE FILE it was read from (the live
`releases/state.json` window OR a rotated
`releases/journal-history/*.json` archive), the git ancestry (full HEAD
sha + the tree's tag) and the PROC-census state at decision time
(`complete|partial|unavailable`).

### Census provenance — what the ownership census IS and how to produce it

TWO CENSUSES, TWO LEDGERS.  The ownership census (below) answers "which lane
owns this checkout"; the PROCESS census answers "does a live process hold
it" and is a TWO-LEDGER read of its own: the dispatch ledger is
`job_queue_items` PLUS the live `message_queue` rows (status
pending/ready/processing/retrying), because a `send_message(load_skill=...)`
dispatch appends a `<meta>` trailer after its typed kind token and the child
dispatch is where that token survives.  A DB role without SELECT on
`message_queue` degrades the WHOLE census — fail-closed: `measurement:
degraded`, `in_flight: null`, `suppression_reason: ledger_read_failed`,
EXIT_FAILURE.  A blind census must never read as "nothing in flight".

The operational ownership census is the **shared meta KV** written by the
git lane's Worktree Mode: the `wt.active.<branch>.<task-id>` and
`wt.claim.<slug>` rows (each carries `path`, `slug`, `state` — `active` =
a LIVE claim, `closed|released|done|retired|merged` = a dead lane, anything
else = UNKNOWN ⇒ REFUSE).  There are exactly two ways to get those rows into
the file the script takes:

```bash
# (a) the executor's own tool lane (preferred — the same rows the fence reads)
#     dump the shared-meta-KV state to a JSON object; the value is already the
#     `{key: row}` shape the script consumes.
#     CAVEAT (N2, 2026-12-15): `shared_meta_kv` returns ONE partition (the
#     tree-root instance's).  A single-partition read is NOT a complete census
#     on its own — the script REQUIRES the scope marker "whole-table", so a
#     bare partition read is refused (census_scope_partition).  The operational
#     census is the WHOLE-TABLE read over shared_context_metadata (route (b)).
#     The tool lane is useful to INSPECT one lane's claim, never as the census.
shared_meta_kv            # read-only list — inspection only

# (b) the DB directly (read-only), when the tool lane is unavailable: the KV
#     rows live in `shared_context_metadata` (context_key / meta_key /
#     meta_value JSONB — daemon/repositories/shared_meta_kv/models.py:49).
#     FILTER TO THE CLAIM SHAPE: object-valued rows that carry `path`.  The
#     wt.* key space also holds SCALAR provenance sub-keys (e.g.
#     `wt.claim.<slug>.head` = a sha string); those are not claims, and a
#     raw dump would count them as SKIPPED -> the W4 completeness rule would
#     (correctly) refuse everything.
# N2: emit the scope marker so the script accepts the read as complete.
#     The `rows` object is the claim-shape dump; `scope` is the literal
#     "whole-table" (anything else — or a bare object — is refused).
#     THE MARKER IS A TRUSTED PRODUCER DECLARATION: the script is DB-free
#     by design and cannot verify the read covered the whole table — only
#     THIS whole-table read-only SELECT may produce the marker.  Wrapping a
#     `shared_meta_kv` partition read in the marker is forbidden and is
#     exactly the fail-open the marker exists to prevent.
# R1 READING (front door, 2026-12-16 — commission de5a9be1).  Both halves stand.
# HALF 1 — R1's "--apply REQUIRES a complete whole-table census" names the
#   OWNERSHIP census: the artifact must carry scope: whole-table AND a
#   complete(rows=N) assertion that SURVIVES duplicate keys across
#   (context_key, meta_key) partitions — i.e. aggregate by the COMPOSITE key
#   (context_key || '|' || meta_key) and emit row_count = count(*) in the SAME
#   statement, then assert `jq -e '.row_count == (.rows | length)'` BEFORE the
#   gate runs.  A plain json_object_agg(meta_key, …) collapses a key present in
#   several partitions (last wins) and would label a LOSSY read `complete`.
#   TRUST BOUNDARY: the scope marker is taken from the envelope by the DB-free
#   tool, which cannot verify coverage — the PRODUCER carries the completeness
#   burden.  (The census recipe immediately below implements this; Block A /
#   Block B / Block C follow it.)
# HALF 2 — the PROCESS census is NOT an apply fence.  The literal
#   `census=partial` token in the retire-proof string is the PROCESS census and
#   on this host it is partial BY DESIGN (no privileged /proc scan; D2 was never
#   granted) — CONDITIONAL on the per-removal occupancy re-read being mandatory
#   and refusing on UNKNOWN: /proc + lsof, path-resolved, our own uid's
#   processes, immediately before EACH removal; a tree whose leg cannot be
#   completed is REFUSED.  RECORDED 2026-12-16 (front door, commission
#   de5a9be1): Half 2 is a FAIL on this host — the per-removal leg is
#   /proc-only, uid-unscoped, has no open-file check and does NOT refuse on
#   UNKNOWN.  --apply is NOT admissible here until that leg refuses on UNKNOWN;
#   the fix is commissioned as a separate lane.
# THE CENSUS RECIPE (composite-key + tripwires; SUPERSEDES the lossy
#     meta_key-only json_object_agg that C1 proved fail-open).  Requires
#     public.worktree_claims (Block A / Block B / Block C below).  READ_ONLY_DSN
#     is the ensemble_prod_ro DSN — never the dev .env's.  The census is passed
#     as --census, never exported (sibling readers take a bare rows object).
#     Produce and consume in ONE invocation — the gate re-reads the census at
#     apply (:1082-1105).  Dry-run by default: never pass --apply on this host
#     (Half 2 FAIL, above).
( set -euo pipefail; umask 077; unset ENSEMBLE_WT_CENSUS
for a in "$@"; do case "$a" in --apply*) echo "REFUSED: --apply not admissible on this host (Half 2 FAIL, R1)" >&2; exit 2;; esac; done
census="$(mktemp)"; trap 'rm -f "$census" "$census.tmp"' EXIT
PGOPTIONS='-c default_transaction_read_only=on' psql "$READ_ONLY_DSN" -X -q -A -t -v ON_ERROR_STOP=1 --single-transaction -c "
SELECT jsonb_build_object('scope','whole-table','db',current_database(),'server',coalesce(inet_server_addr()::text,'local'),
'row_count',count(*),'rows',coalesce(jsonb_object_agg(context_key||'|'||meta_key,meta_value),'{}'::jsonb),
'sep_conflicts',(SELECT count(*) FROM public.worktree_claims WHERE context_key LIKE '%|%' OR meta_key LIKE '%|%'))
FROM public.worktree_claims" > "$census.tmp"
jq -e '(.scope=="whole-table") and ((.rows|type)=="object") and (.row_count==(.rows|length)) and (.sep_conflicts==0) and (.db=="ensemble_prod")' "$census.tmp" >/dev/null
mv "$census.tmp" "$census"
bash scripts/maintenance/retire_stage_trees.sh --census "$census" "$@" )
# set -euo pipefail aborts on psql exit 3 (ON_ERROR_STOP) and jq -e 1/2/4; >
#     truncates so no stale content survives; .server is recorded for the
#     operator — record the observed value.  Produce and consume in ONE
#     invocation — the gate re-reads the census at apply (:1082-1105).
# NOTE (measured 2026-12-16, commission de5a9be1): on the registered
#     ensemble_prod connection inet_server_addr() reported 10.42.3.59, NOT
#     10.44.0.2 — read the live value and record it.  EMPTY read: the
#     coalesce yields rows {} with row_count 0; the jq assert passes (0 == 0)
#     and the GATE refuses it as incomplete(empty-read) — an empty read is not
#     proof that nothing is claimed.

# SCOPE MATTERS, and the census reports it honestly.  Two shapes were
# measured on the live host (2026-12-15):
#   * the CURRENT tree-root context (what `shared_meta_kv` returns) — the
#     live lane claims of THIS dispatch tree: 2 rows -> retire=14;
#   * the whole table (all historical contexts) — 206 claim rows, of which 56
#     still carry `state: active` from long-finished lanes.  A historical
#     `active` row is READ AS A LIVE CLAIM (that is the fail-closed rule):
#     the trees it names REFUSE with
#     `ownership=OWNED_BY_LIVE_LANE(live_lane_owns_candidate:kv_census:…)`,
#     so the whole-table run retires only 3.  That is the gate doing its job
#     on stale claims — the cure is CLOSING those claims (giter's Worktree
#     Mode), never narrowing the gate.  (These are the 2026-12-15 PRE-fix
#     figures, recorded for provenance; the POST-fix whole-table figures are
#     pending the final gate's read-only run — do not quote them as current.)
```

### The privilege seam (R2): `public.worktree_claims` — Block A → Block B → Block C

The census recipe above reads `public.worktree_claims`: a FILTERED VIEW of the
worktree-claim rows (`wt.active.%` / `wt.claim.%`, claim shape) granted to
`ensemble_prod_ro` — NEVER a grant on `public.shared_context_metadata`, which
also holds agents' shared-context notes.  These blocks are the exact, reviewable
text an owner runs ONCE; nothing in this runbook applies them.  Run them in
order and stop at the first expectation that fails.

**Block A (run as `ensemble`, BEFORE Block B).**

```sql
SELECT to_regclass('public.worktree_claims') IS NULL AS name_free_must_be_true;
SELECT defaclobjtype,defaclacl FROM pg_default_acl WHERE defaclrole='ensemble'::regrole;  -- W6: expect 0 rows
SELECT count(*) AS rows_total, count(DISTINCT context_key||'|'||meta_key) AS distinct_composite
  FROM public.shared_context_metadata
 WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
   AND jsonb_typeof(meta_value)='object' AND meta_value ? 'path';      -- C1: must be equal; rows_total > 0 expected or explained
SELECT context_key,meta_key,jsonb_typeof(meta_value) FROM public.shared_context_metadata
 WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
   AND (jsonb_typeof(meta_value)='object' AND meta_value ? 'path') IS NOT TRUE  -- W5: exact complement of the view predicate (SQL NULL included)
   AND NOT (meta_key ~ '\.head$' AND coalesce(jsonb_typeof(meta_value),'null') IN ('string','number','boolean'));  -- W5 exemption: documented sub-key suffix AND scalar value type together (Q-C strict)
SELECT r.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.roleid JOIN pg_roles x ON x.oid=m.member
 WHERE x.rolname='ensemble_prod_ro';                                   -- MUST be 0 rows
SELECT rolsuper,rolcreaterole,rolcreatedb,rolbypassrls,rolcanlogin FROM pg_roles WHERE rolname='ensemble_prod_ro';
SELECT has_table_privilege('ensemble_prod_ro','public.shared_context_metadata','SELECT') AS must_be_false,
       has_table_privilege('ensemble_prod_ro','public.shared_context_metadata','INSERT') AS must_be_false,
       has_table_privilege('ensemble_prod_ro','public.shared_context_metadata','UPDATE') AS must_be_false,
       has_table_privilege('ensemble_prod_ro','public.shared_context_metadata','DELETE') AS must_be_false,
       has_schema_privilege('ensemble','public','CREATE') AS must_be_true;
SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='public.shared_context_metadata'::regclass;  -- both false
SELECT current_setting('server_version_num')::int >= 150000 AS invoker_supported_must_be_true;
SELECT coalesce(substring(meta_key from '(\.[^.]*)$'), '<none>') AS key_suffix,
       count(*) AS rows,
       string_agg(DISTINCT coalesce(jsonb_typeof(meta_value),'sql-null'), ',' ORDER BY coalesce(jsonb_typeof(meta_value),'sql-null')) AS value_types,
       min(meta_key) AS example_key
  FROM public.shared_context_metadata
 WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
   AND (jsonb_typeof(meta_value)='object' AND meta_value ? 'path') IS NOT TRUE
 GROUP BY 1 ORDER BY 1;   -- W5 COMPANION measurement (Q-C): every listed suffix must be on the documented exemption list; any unlisted suffix => NO-GO
SELECT coalesce(substring(meta_key from '^(wt\.[^.]+)'), '<none>') AS top_segment, count(*) AS rows, count(*) FILTER (WHERE jsonb_typeof(meta_value)='object' AND meta_value ? 'path') AS claim_shaped FROM public.shared_context_metadata WHERE meta_key LIKE 'wt.%' GROUP BY 1 ORDER BY 1;  -- any top_segment ≠ wt.active/wt.claim with claim_shaped>0 must be adjudicated before the run
```

W5 DECISION RULE: ANY row returned => NO-GO (SQL-NULL, scalar, object without path). Exemption requires BOTH the documented sub-key KEY suffix AND a scalar value type — neither alone exempts (a `.head` row with a SQL-NULL or non-scalar value is NO-GO); the suffix list MUST be confirmed complete against the writers before the run — an unlisted or unconfirmed suffix fails closed.

W5 COMPANION (last query in Block A): every listed suffix must be on the documented exemption list (KEY suffix `.head` AND a scalar value type — Q-C, strict); any unlisted suffix => NO-GO.

**Block B — ONE invocation as owner.**

```bash
psql "$OWNER_DSN" -X -q -v ON_ERROR_STOP=1 --single-transaction -f blockB.sql
```

`blockB.sql`:

```sql
CREATE VIEW public.worktree_claims WITH (security_barrier=true, security_invoker=false) AS
SELECT context_key, meta_key, meta_value FROM public.shared_context_metadata
WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%')
AND jsonb_typeof(meta_value)='object' AND meta_value ? 'path';
ALTER VIEW public.worktree_claims OWNER TO ensemble;
GRANT SELECT ON public.worktree_claims TO ensemble_prod_ro;
DO $assert$
DECLARE v_rel oid:='public.worktree_claims'::regclass; v_owner oid; v_ro oid; v_kind text;
v_n int; v_pub int; v_for int; v_rorows int; v_rook int; v_bad int;
BEGIN
SELECT c.relkind::text,c.relowner INTO v_kind,v_owner FROM pg_class c WHERE c.oid=v_rel;
IF v_kind IS DISTINCT FROM 'v' THEN RAISE EXCEPTION 'not a view: %',v_kind; END IF;
IF v_owner IS DISTINCT FROM (SELECT oid FROM pg_roles WHERE rolname='ensemble') THEN RAISE EXCEPTION 'owner % not ensemble',v_owner; END IF;
IF NOT (coalesce((SELECT reloptions FROM pg_class WHERE oid=v_rel),'{}') @> ARRAY['security_barrier=true']) THEN RAISE EXCEPTION 'security_barrier missing'; END IF;
IF coalesce((SELECT reloptions FROM pg_class WHERE oid=v_rel),'{}') @> ARRAY['security_invoker=true'] THEN RAISE EXCEPTION 'security_invoker=true set'; END IF;
SELECT oid INTO v_ro FROM pg_roles WHERE rolname='ensemble_prod_ro';
IF v_ro IS NULL THEN RAISE EXCEPTION 'role ensemble_prod_ro missing'; END IF;
SELECT count(*), count(*) FILTER (WHERE a.grantee=0),
count(*) FILTER (WHERE a.grantee<>0 AND a.grantee<>v_owner AND a.grantee<>v_ro),
count(*) FILTER (WHERE a.grantee=v_ro),
count(*) FILTER (WHERE a.grantee=v_ro AND a.privilege_type='SELECT' AND NOT a.is_grantable),
count(*) FILTER (WHERE a.grantee=v_owner AND a.is_grantable)
INTO v_n,v_pub,v_for,v_rorows,v_rook,v_bad
FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) a WHERE c.oid=v_rel;
IF v_n=0 THEN RAISE EXCEPTION 'relacl IS NULL: GRANT did not land'; END IF;
IF v_pub<>0 OR v_for<>0 OR v_rorows<>1 OR v_rook<>1 OR v_bad<>0 THEN
RAISE EXCEPTION 'ACL fail n=% pub=% for=% rorows=% rook=% own_grantopt=%',v_n,v_pub,v_for,v_rorows,v_rook,v_bad; END IF;
END $assert$;
DO $proof$
DECLARE v_shape text[]; v_vo bigint; v_bo bigint;
BEGIN
SELECT array_agg(a.attname||':'||a.atttypid||':'||a.atttypmod ORDER BY a.attnum) INTO v_shape
FROM pg_attribute a WHERE a.attrelid='public.worktree_claims'::regclass AND a.attnum>0 AND NOT a.attisdropped;
IF v_shape IS DISTINCT FROM (
SELECT array_agg(b.attname::text||':'||b.atttypid||':'||b.atttypmod ORDER BY array_position(ARRAY['context_key','meta_key','meta_value'],b.attname::text))
FROM pg_attribute b WHERE b.attrelid='public.shared_context_metadata'::regclass AND b.attnum>0 AND NOT b.attisdropped
AND b.attname::text=ANY(ARRAY['context_key','meta_key','meta_value']))
THEN RAISE EXCEPTION 'projection is %',v_shape; END IF;
SELECT count(*) INTO v_vo FROM (SELECT context_key,meta_key,meta_value FROM public.worktree_claims
EXCEPT ALL SELECT context_key,meta_key,meta_value FROM public.shared_context_metadata
WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%') AND jsonb_typeof(meta_value)='object' AND meta_value ? 'path') d;
SELECT count(*) INTO v_bo FROM (SELECT context_key,meta_key,meta_value FROM public.shared_context_metadata
WHERE (meta_key LIKE 'wt.active.%' OR meta_key LIKE 'wt.claim.%') AND jsonb_typeof(meta_value)='object' AND meta_value ? 'path'
EXCEPT ALL SELECT context_key,meta_key,meta_value FROM public.worktree_claims) d;
IF v_vo<>0 OR v_bo<>0 THEN RAISE EXCEPTION 'view/predicate mismatch vo=% bo=% (bo>0=view DROPS rows)',v_vo,v_bo; END IF;
END $proof$;
```

**Block C (run as `ensemble_prod_ro`, AFTER Block B commits).**

```sql
SELECT has_schema_privilege('ensemble_prod_ro','public','USAGE') AS t,
       has_table_privilege('ensemble_prod_ro','public.worktree_claims','SELECT') AS t,
       has_table_privilege('ensemble_prod_ro','public.worktree_claims','INSERT') AS f,
       has_table_privilege('ensemble_prod_ro','public.worktree_claims','UPDATE') AS f,
       has_table_privilege('ensemble_prod_ro','public.worktree_claims','DELETE') AS f;
SELECT count(*) FROM public.worktree_claims;   -- must succeed
SELECT has_table_privilege('ensemble_prod_ro','public.shared_context_metadata','SELECT') AS f;
```

Owner-side after commit: `\dp public.worktree_claims` -> only `ensemble_prod_ro=r` beyond the owner.

THE REPRODUCTION COMMAND (real registry, read-only, dry-run — the exact
shape used by the instrument lane's D7 proof):

```bash
scripts/maintenance/retire_stage_trees.sh --census <census-file-produced-by-THE-CENSUS-RECIPE-above>
# -> current=<tag> rollback=<tag> staged=<tag> staged-source=journal
#    apply=False candidates=N keep=3 refuse=K retire=R
#    proc-census=partial
#    ownership-census=complete(rows=2,skipped=0,scope=whole-table) ...
```

Without `--census` the ownership gate is `unavailable(no-census-source)`
and every non-keep tree REFUSES (`retire=0`) — that is the DEFAULT
invocation's shape, and it is correct: a missing census is an incomplete
read.  `retire>0` therefore REQUIRES a census produced by THE CENSUS RECIPE above — never a fixed path.

W4 (census completeness): completeness is **ALL ROWS PARSED**, not
"non-empty".  A row that is not an object, or that carries no usable
`path`, is counted as SKIPPED — the census summary prints
`complete(rows=N,skipped=0)` (or `incomplete(unparsed-rows=K/of=N)`), and
ANY skipped row makes the read INCOMPLETE ⇒ `OWNERSHIP_UNKNOWN` ⇒ REFUSE
(the unparseable row may be the very claim that owns the candidate).

## Protection model

| Protection | Basis | Direction |
|---|---|---|
| tag == CURRENT | by ROLE (auto or `--current`) | KEEP, never retired |
| tag == ROLLBACK TARGET | by ROLE (auto or `--rollback`) — beats dirty | KEEP, never retired |
| tag == STAGED, NOT promoted | by ROLE (`--staged` and/or journal auto-detect) | KEEP until proven promoted |
| successor promotion proven | POSITIVE journal evidence (successful promote NEWER than the tree) | REQUIRED to retire; absence ⇒ named REFUSE |
| ownership census LIVE / UNKNOWN | canonical vocabulary, imported | REFUSE, named |
| census missing / unreadable / empty | INCOMPLETE read ⇒ `OWNERSHIP_UNKNOWN` | REFUSE, named |
| `/proc` entry unreadable | UNKNOWN-HELD — never unheld | REFUSE, named |
| process census partial | loud UNKNOWN (`held=unknown(census-partial)`, `;census=partial`) | verdict stands; never pass-shaped |
| process census unavailable | nothing scanned (fail closed) | REFUSE, named |
| commits exist nowhere else | D4 — ABSOLUTE, not overridable | REFUSE, named |
| unpushed > 0 | per-tree push truth — ABSOLUTE, not overridable | REFUSE, named |
| dirty > 0 | REPORTED + refused by default | REFUSE, named |
| process cwd under path (visible) | held — refused, re-checked pre-removal | REFUSE, named |
